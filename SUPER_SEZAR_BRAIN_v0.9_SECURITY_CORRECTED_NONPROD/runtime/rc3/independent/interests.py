"""Immutable conflict-of-interest declarations and reviewer recusal gates."""
import json

from rc3.util import now_iso
from .data import fingerprint, stable
from .intelligence import Intelligence


class DecisionInterests(Intelligence):
    @staticmethod
    def _verify_row(row):
        evidence_ids = json.loads(row["evidence_ids"])
        expected = fingerprint(["DecisionInterestDeclaration/v1", row["company"], row["decision_id"],
                                row["decision_checksum"], row["principal"], row["revision"],
                                row["declaration"], row["interest_type"], row["description"], sorted(evidence_ids)])
        if expected != row["id"]:
            raise ValueError("decision interest declaration integrity check failed")
        return {**dict(row), "evidence_ids": evidence_ids}

    def declare(self, actor, decision_id, decision_checksum, declaration,
                description, interest_type=None, evidence_ids=None):
        self.brain.require(actor, "reviewer", "auditor")
        if (not isinstance(decision_id, str) or not decision_id.strip()
                or not isinstance(decision_checksum, str) or len(decision_checksum) != 64
                or declaration not in ("NO_CONFLICT", "INTEREST_DISCLOSED")
                or not isinstance(description, str) or not description.strip() or len(description) > 2000):
            raise ValueError("invalid decision interest declaration")
        evidence_ids = [] if evidence_ids is None else evidence_ids
        if not isinstance(evidence_ids, list) or len(evidence_ids) > 100:
            raise ValueError("interest evidence must be a bounded list")
        if declaration == "NO_CONFLICT":
            if interest_type is not None or evidence_ids:
                raise ValueError("no-conflict declaration cannot include an interest or evidence")
        else:
            if (not isinstance(interest_type, str) or not interest_type.strip()
                    or len(interest_type) > 128 or not evidence_ids
                    or any(not isinstance(item, str) or not item.strip() for item in evidence_ids)
                    or len(evidence_ids) != len(set(evidence_ids))):
                raise ValueError("disclosed interest requires a type and unique supporting evidence")
        with self.brain.db.transaction() as conn:
            decision = conn.execute("SELECT checksum,trace FROM decisions WHERE id=?", (decision_id,)).fetchone()
            if decision is None:
                raise ValueError("decision not found")
            trace = json.loads(decision["trace"])
            if fingerprint(trace) != decision["checksum"] or decision["checksum"] != decision_checksum:
                raise ValueError("decision checksum is invalid or stale")
            company = trace.get("company") or trace.get("evidence", {}).get("data", {}).get("company")
            if not isinstance(company, str) or not company:
                raise ValueError("decision has no verified company scope")
            self._scope(actor, company)
            if declaration == "INTEREST_DISCLOSED":
                records = self._evidence(conn, evidence_ids)
                if any(record["data"].get("company") != company for record in records):
                    raise PermissionError("interest evidence belongs to another company")
            history = conn.execute(
                "SELECT * FROM decision_interest_declarations WHERE decision_id=? AND principal=? ORDER BY revision",
                (decision_id, actor)).fetchall()
            if history:
                for prior in history:
                    self._verify_row(prior)
                latest = history[-1]
                same = (latest["declaration"] == declaration
                        and latest["interest_type"] == interest_type
                        and latest["description"] == description
                        and json.loads(latest["evidence_ids"]) == sorted(evidence_ids))
                if same:
                    return self._verify_row(latest)
                if any(prior["declaration"] == "INTEREST_DISCLOSED" for prior in history):
                    raise PermissionError("a disclosed interest permanently recuses this principal for this decision")
                if latest["declaration"] != "NO_CONFLICT" or declaration != "INTEREST_DISCLOSED":
                    raise ValueError("a no-conflict declaration cannot be replaced by another attestation")
                revision = latest["revision"] + 1
            else:
                revision = 1
            identifier = fingerprint(["DecisionInterestDeclaration/v1", company, decision_id,
                                      decision_checksum, actor, revision, declaration, interest_type,
                                      description, sorted(evidence_ids)])
            conn.execute(
                "INSERT INTO decision_interest_declarations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (identifier, company, decision_id, decision_checksum, actor, revision, declaration,
                 interest_type, description, stable(sorted(evidence_ids)), now_iso()))
            self.brain.event(conn, actor, "decision_interest_declaration", decision_id,
                             {"declaration_id": identifier, "declaration": declaration,
                              "principal": actor, "decision_checksum": decision_checksum})
            return {"id": identifier, "company": company, "decision_id": decision_id,
                    "decision_checksum": decision_checksum, "principal": actor, "revision": revision,
                    "declaration": declaration, "interest_type": interest_type,
                    "description": description, "evidence_ids": sorted(evidence_ids)}

    def require_unconflicted(self, connection, actor, decision_id, decision_checksum, company):
        self._scope(actor, company)
        rows = connection.execute(
            "SELECT * FROM decision_interest_declarations WHERE decision_id=? AND principal=? ORDER BY revision",
            (decision_id, actor)).fetchall()
        if not rows:
            raise PermissionError("reviewer must declare decision-specific conflict-of-interest status")
        for row in rows:
            if row["company"] != company or row["decision_checksum"] != decision_checksum:
                raise PermissionError("interest declaration does not match the current decision revision")
            self._verify_row(row)
        if any(row["declaration"] == "INTEREST_DISCLOSED" for row in rows):
            raise PermissionError("reviewer is recused because an interest was disclosed")
        return dict(rows[-1])

    def read(self, actor, decision_id):
        self.brain.require(actor, "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            decision = conn.execute("SELECT checksum,trace FROM decisions WHERE id=?", (decision_id,)).fetchone()
            if decision is None:
                raise ValueError("decision not found")
            trace = json.loads(decision["trace"])
            if fingerprint(trace) != decision["checksum"]:
                raise ValueError("decision integrity check failed")
            company = trace.get("company") or trace.get("evidence", {}).get("data", {}).get("company")
            self._scope(actor, company)
            rows = conn.execute(
                "SELECT * FROM decision_interest_declarations WHERE company=? AND decision_id=? ORDER BY principal,revision",
                (company, decision_id)).fetchall()
            declarations = []
            for row in rows:
                if row["decision_checksum"] != decision["checksum"]:
                    raise ValueError("stale decision interest declaration")
                declarations.append(self._verify_row(row))
            return {"decision_id": decision_id, "decision_checksum": decision["checksum"],
                    "declarations": declarations}
