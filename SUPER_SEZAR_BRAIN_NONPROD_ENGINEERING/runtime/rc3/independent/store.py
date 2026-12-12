"""Independent, locally operated Brain database and governed decisions."""
from decimal import Decimal, localcontext
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from rc3.db import Rc3Database
from rc3.util import now_iso
from . import audit, migrate
from .confidence import assess
from .data import decimal_string, fingerprint, intake, stable
from .engine import DEFAULT_POLICY, SkillDriftError, evaluate, skill_identity

ROLES = {"operator", "reviewer", "auditor", "ai_operator"}
ALTERNATIVES = {"REPLENISH", "HOLD"}
SCHEMA = Path(__file__).with_name("schema.sql")
# Freshness window applied at decision time.  Ingest preserves stale rows as
# INSUFFICIENT evidence (never silently discarded); the decision gate is where
# staleness actually blocks a recommendation.
EVIDENCE_MAX_AGE_DAYS = 30
HISTORY_LOOKBACK = 10


class Brain:
    def __init__(self, directory, principals, *, initialize=False):
        directory = Path(directory)
        if initialize:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._private(directory, directory=True)
        path = directory / "brain.sqlite"
        if initialize and not path.exists():
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            except FileExistsError:
                pass
        if not path.exists() and not initialize:
            raise FileNotFoundError(
                f"{path} does not exist: run once with --initialize as an auditor "
                "to create the database")
        self._private(path, directory=False)
        if not isinstance(principals, dict) or any(
            not isinstance(name, str) or not name.strip() or role not in ROLES
            for name, role in principals.items()
        ):
            raise ValueError("invalid trusted operator registry")
        self.principals = dict(principals)
        # Populated by the CLI once the registry has been fully validated.
        self.mfa_posture_value = {"unenrolled": [], "compliant": True, "source": "unknown"}
        self.db = Rc3Database(path)
        # RC3-BRAIN-01: create v1 then migrate to v2; idempotent on restart.
        migrate.ensure(self.db, initialize=initialize)
        version = migrate.version(self.db)
        if version != migrate.TARGET:
            raise ValueError(f"unsupported independent schema version: {version}")

    @staticmethod
    def _private(path, *, directory):
        if os.name != "posix":
            raise OSError("independent runtime requires POSIX owner permissions")
        stat = path.lstat()
        valid_kind = path.is_dir() if directory else path.is_file()
        if path.is_symlink() or not valid_kind or stat.st_uid != os.getuid() or stat.st_mode & 0o077:
            raise PermissionError("storage must be private and owned by the service account")

    def require(self, actor, *roles):
        if self.principals.get(actor) not in roles:
            raise PermissionError("operation not permitted")

    @staticmethod
    def event(connection, actor, action, reference, details):
        """Append one hash-chained journal entry (RC3-BRAIN-03)."""
        return audit.append(connection, actor, action, reference, stable(details), now_iso())

    def _now(self):
        return now_iso()

    @staticmethod
    def uid():
        return str(uuid4())

    @staticmethod
    def stable(value):
        return stable(value)

    def mfa_posture(self):
        return dict(self.mfa_posture_value)

    def audit_chain(self, actor):
        """Auditor-facing chain verification (RC3-BRAIN-03)."""
        self.require(actor, "auditor", "reviewer")
        return audit.verify(self.db.connection)

    def journal_integrity(self):
        """Verify the tamper-evident audit chain end to end."""
        return audit.verify(self.db.connection)

    def ingest(self, actor, kind, source, rows, mapping, as_of):
        self.require(actor, "operator")
        result = intake(kind, source, rows, mapping, as_of)
        if result.get("validation_error"):
            # RC3-BRAIN-09: an unrecognised kind is a caller error, never a
            # successful no-op that silently drops a batch.
            raise ValueError(result["validation_error"])
        stored = 0
        with self.db.transaction() as connection:
            for record in result["records"]:
                if record["status"] == "VALIDATED":
                    record["as_of"] = as_of
                    key = fingerprint({"kind": kind, "record": record})
                    record["id"] = key
                    # RC3-BRAIN-04: only journal an entry when a row is actually
                    # written.  A duplicate ingest is recorded as a skip, so the
                    # append-only journal cannot be inflated by retries.
                    cursor = connection.execute(
                        "INSERT OR IGNORE INTO evidence VALUES (?,?,?)",
                        (key, kind, stable(record)))
                    if cursor.rowcount:
                        stored += 1
                        self.event(connection, actor, "ingest", key,
                                   {"kind": kind, "as_of": as_of})
                    else:
                        self.event(connection, actor, "ingest_duplicate", key,
                                   {"kind": kind, "as_of": as_of})
        result["stored"] = stored
        result["duplicates"] = sum(1 for r in result["records"]
                                   if r["status"] == "VALIDATED") - stored
        result["insufficient"] = sum(1 for r in result["records"]
                                     if r["status"] == "INSUFFICIENT")
        return result

    @staticmethod
    def evidence(connection, evidence_id, kind):
        row = connection.execute("SELECT * FROM evidence WHERE id=? AND kind=?",
                                 (evidence_id, kind)).fetchone()
        if row is None:
            raise ValueError(f"validated {kind} evidence required")
        record = json.loads(row["body"])
        if record.pop("id", None) != evidence_id or fingerprint(
            {"kind": kind, "record": record}
        ) != evidence_id:
            raise ValueError("evidence integrity check failed")
        return {**record, "id": evidence_id}

    @staticmethod
    def proposal(connection, version):
        row = connection.execute("SELECT * FROM proposals WHERE id=?", (version,)).fetchone()
        if row is None:
            raise ValueError("unknown learning version")
        if fingerprint(json.loads(row["artifact"])) != row["artifact_hash"]:
            raise ValueError("learning artifact integrity check failed")
        return row

    @staticmethod
    def active(connection, company):
        row = connection.execute("SELECT proposal FROM active_policy WHERE company=?",
                                 (company,)).fetchone()
        return row["proposal"] if row else None

    def policy(self, connection, company, version):
        if version is None:
            return DEFAULT_POLICY
        row = self.proposal(connection, version)
        if row["company"] != company:
            raise ValueError("company scope mismatch")
        return json.loads(row["artifact"])["policy"]

    def resolve_policy(self, connection, company, product=None, kind="inventory",
                       version=None, on=None):
        """Compose the effective policy from the active learning version and
        approved, in-force, contextually applicable knowledge (RC3-BRAIN-02).

        Knowledge is evaluated against the company/product context before it can
        influence anything.  Two approved documents that disagree on the same
        policy key fail closed rather than being silently resolved.
        """
        from .knowledge import Knowledge

        base = self.policy(connection, company, version) if version else dict(DEFAULT_POLICY)
        docs = Knowledge(self).applicable(
            {"company": company, "product": product, "kind": kind} if product else
            {"company": company, "kind": kind}, on=on)
        proposed = {}
        for doc in docs:
            for key, value in doc["effect"].get("policy", {}).items():
                proposed.setdefault(key, []).append((doc, value))
        resolved = dict(base)
        sources = {key: {"base": base.get(key)} for key in base}
        for key, entries in sorted(proposed.items()):
            values = {value for _, value in entries}
            if len(values) > 1:
                raise ValueError(
                    f"conflicting approved knowledge for policy '{key}': "
                    + ", ".join(f"{doc['doc_id']}@{doc['version']}={value}"
                                for doc, value in entries))
            resolved[key] = entries[0][1]
            sources[key] = {"base": base.get(key),
                            "knowledge": [{"id": doc["id"], "doc_id": doc["doc_id"],
                                           "version": doc["version"], "title": doc["title"]}
                                          for doc, _ in entries]}
        return {"policy": resolved, "base_policy": base,
                "knowledge": [{k: doc[k] for k in
                               ("id", "doc_id", "version", "kind", "title", "provenance")}
                              for doc in docs],
                "policy_sources": sources}

    def _history_depth(self, connection, company, product):
        rows = connection.execute(
            "SELECT body FROM evidence WHERE kind='inventory' ORDER BY rowid DESC").fetchall()
        depth = 0
        for row in rows:
            if depth >= HISTORY_LOOKBACK:
                break
            body = json.loads(row["body"])
            data = body.get("data", {})
            if data.get("company") == company and data.get("product") == product:
                depth += 1
        return depth

    def recommend(self, actor, evidence_id):
        self.require(actor, "operator")
        with self.db.transaction() as connection:
            evidence = self.evidence(connection, evidence_id, "inventory")
            data = evidence["data"]
            company, product = data["company"], data["product"]
            version = self.active(connection, company)
            # RC3-BRAIN-05: evidence must be sufficient before any decision is
            # produced.  Staleness blocks here rather than silently at ingest.
            sufficiency = assess(evidence, as_of=self._now()[:10],
                                 max_age_days=EVIDENCE_MAX_AGE_DAYS,
                                 history_depth=self._history_depth(connection,
                                                                   company, product))
            if not sufficiency["sufficient"]:
                raise ValueError(
                    "evidence is insufficient for a recommendation: "
                    f"{sufficiency['verdict']} ({sufficiency['confidence_band']})")
            resolved = self.resolve_policy(connection, company, product, "inventory",
                                           version)
            trace = evaluate(evidence, resolved["policy"], version,
                             knowledge=resolved["knowledge"],
                             sufficiency=sufficiency,
                             policy_sources=resolved["policy_sources"],
                             base_policy=resolved["base_policy"])
            decision_id = str(uuid4())
            checksum = fingerprint(trace)
            connection.execute("INSERT INTO decisions VALUES (?,?,?)",
                               (decision_id, stable(trace), checksum))
            self.event(connection, actor, "recommend", decision_id,
                       {"checksum": checksum, "policy_version": version,
                        "knowledge": [doc["id"] for doc in resolved["knowledge"]]})
        return {"decision_id": decision_id, "checksum": checksum, "trace": trace}

    def replay(self, actor, decision_id):
        """Reproduce a historical decision from its own recorded inputs.

        RC3-BRAIN-06: replay must reproduce the *trace*, not only the verdict,
        and it must refuse rather than silently disagree when the deployed skill
        differs from the one that produced the decision.
        """
        self.require(actor, "operator", "auditor")
        row = self.db.one("SELECT * FROM decisions WHERE id=?", (decision_id,))
        if row is None:
            raise ValueError("unknown decision")
        old = json.loads(row["trace"])
        if fingerprint(old) != row["checksum"]:
            raise ValueError("historical replay verification failed: trace checksum mismatch")
        current = skill_identity(old.get("skill", "reorder_point_v1"))
        recorded = {"version": old.get("skill_version"), "digest": old.get("skill_digest")}
        if any(recorded.values()) and current != recorded:
            raise SkillDriftError(
                f"skill version drift: decision {decision_id} was produced by "
                f"{recorded['version']}/{recorded['digest']} but {current['version']}/"
                f"{current['digest']} is deployed")
        replayed = evaluate(old["evidence"], old["policy"], old["policy_version"],
                            knowledge=old.get("knowledge"),
                            sufficiency=old.get("sufficiency"),
                            policy_sources=old.get("policy_sources"),
                            base_policy=old.get("base_policy"),
                            skill=old.get("skill", "reorder_point_v1"))
        if fingerprint(replayed) != row["checksum"]:
            raise ValueError(
                "historical replay verification failed: replay does not reproduce the "
                "recorded trace (evidence, policy or engine behaviour changed)")
        return replayed

    def propose(self, actor, decision_id, observed_id, policy, checks):
        self.require(actor, "operator")
        if not isinstance(policy, dict) or policy.keys() != DEFAULT_POLICY.keys():
            raise ValueError("invalid policy schema")
        policy = {k: decimal_string(v) for k, v in policy.items()}
        if not isinstance(checks, list) or not checks or any(
            not isinstance(c, dict) or c.keys() != {"evidence_id", "candidate"}
            or not isinstance(c["evidence_id"], str) or c["candidate"] not in ALTERNATIVES
            for c in checks
        ) or len({c["evidence_id"] for c in checks}) != len(checks):
            raise ValueError("expected distinct executable regression cases")
        trace = self.replay(actor, decision_id)
        with self.db.transaction() as connection:
            observed = self.evidence(connection, observed_id, "outcome")
            company = trace["evidence"]["data"]["company"]
            original = trace["evidence"]["data"]
            if any(original[key] != observed["data"][key] for key in ("company", "product")):
                raise ValueError("outcome does not match the decision entity")
            if observed["data"]["day"] <= original["day"]:
                raise ValueError("outcome must follow decision evidence")
            if trace["policy_version"] != self.active(connection, company):
                raise ValueError("proposal baseline is no longer active")
            if not any(c["evidence_id"] == trace["evidence"]["id"] for c in checks):
                raise ValueError("regression must include original decision evidence")
            with localcontext() as context:
                context.prec = 50
                variance = Decimal(observed["data"]["actual"]) - Decimal(observed["data"]["expected"])
            # RC3-BRAIN-12: a proposal must state which governing knowledge it
            # derives from, so adoption can be attributed to an approved rule.
            origin = trace.get("knowledge") or []
            artifact = {"policy": policy, "checks": checks, "outcome": observed_id,
                        "analysis": {"variance": str(variance), "attribution": "not established"},
                        "origin_knowledge": [{"id": d.get("id"), "doc_id": d.get("doc_id"),
                                              "version": d.get("version")} for d in origin],
                        "baseline_policy": trace.get("policy"),
                        "decision": decision_id}
            for check in checks:
                record = self.evidence(connection, check["evidence_id"], "inventory")
                if record["data"]["company"] != company:
                    raise ValueError("regression case outside proposal company")
            version = str(uuid4())
            connection.execute("INSERT INTO proposals VALUES (?,?,?,?,?,'PROPOSED',?,NULL)",
                               (version, company, actor, stable(artifact), fingerprint(artifact),
                                trace["policy_version"]))
            self.event(connection, actor, "propose", version, artifact)
        return version

    def change(self, actor, version, action):
        self.require(actor, "reviewer")
        with self.db.transaction() as connection:
            row = self.proposal(connection, version)
            if actor == row["owner"]:
                raise PermissionError("four-eyes approval required")
            company = row["company"]
            artifact = json.loads(row["artifact"])
            baseline = self.active(connection, company)
            regression = None
            transitions = {"review": ("PROPOSED", "REVIEWED"),
                           "approve": ("REVIEWED", "APPROVED"),
                           "publish": ("APPROVED", "PUBLISHED"),
                           "adopt": ("PUBLISHED", "ADOPTED"),
                           "rollback": ("ADOPTED", "ROLLED_BACK")}
            if action not in transitions or row["state"] != transitions[action][0]:
                raise ValueError("illegal learning transition")
            state = transitions[action][1]
            if action == "adopt":
                if baseline != row["predecessor"]:
                    raise ValueError("publication requires rebasing on the active version")
                regression = self._regress(connection, company, row, artifact, baseline)
                # RC3-BRAIN-07: a gate that cannot distinguish baseline from
                # candidate has not validated anything, so it does not pass.
                if not regression["passed"]:
                    state = "REGRESSION_FAILED"
                elif not regression.get("discriminating", True):
                    state = "NO_BEHAVIOURAL_EFFECT"
                else:
                    connection.execute("INSERT INTO active_policy VALUES (?,?) "
                                       "ON CONFLICT(company) DO UPDATE SET proposal=excluded.proposal",
                                       (company, version))
            if action == "rollback":
                if baseline != version:
                    raise ValueError("only the active version can be rolled back")
                if row["predecessor"] is None:
                    connection.execute("DELETE FROM active_policy WHERE company=?", (company,))
                else:
                    connection.execute("UPDATE active_policy SET proposal=? WHERE company=?",
                                       (row["predecessor"], company))
            connection.execute("UPDATE proposals SET state=?, regression=COALESCE(?,regression) "
                               "WHERE id=?", (state, stable(regression) if regression else None, version))
            self.event(connection, actor, action, version, {"state": state, "regression": regression})
        return {"state": state, "regression": regression}

    def _regress(self, connection, company, row, artifact, baseline):
        """Execute the candidate engine against the declared regression cases.

        RC3-BRAIN-07: the gate must exercise the engine twice (baseline policy
        and candidate policy) and must prove it actually discriminates, rather
        than accepting a set of self-declared expectations.
        """
        results = []
        for check in artifact["checks"]:
            evidence = self.evidence(connection, check["evidence_id"], "inventory")
            before = evaluate(evidence, self.policy(connection, company, baseline), baseline)
            after = evaluate(evidence, artifact["policy"], row["id"])
            results.append({"evidence_id": check["evidence_id"],
                            "before": before["recommended"], "after": after["recommended"],
                            "before_hash": fingerprint(before),
                            "after_hash": fingerprint(after),
                            "changed": before["recommended"] != after["recommended"],
                            "passed": after["recommended"] == check["candidate"]})
        passed = all(result["passed"] for result in results)
        discriminating = any(result["changed"] for result in results)
        return {"passed": passed,
                "discriminating": discriminating,
                "cases": results,
                "gate": "PASSED" if passed and discriminating else
                        ("NO_BEHAVIOURAL_EFFECT" if passed else "FAILED")}

    def monitor(self, actor, version):
        self.require(actor, "reviewer", "auditor")
        with self.db.transaction() as connection:
            row = self.proposal(connection, version)
            records = connection.execute("SELECT trace, checksum FROM decisions ORDER BY rowid")
            decisions = []
            for record in records:
                trace = json.loads(record["trace"])
                if trace["policy_version"] == version:
                    if fingerprint(trace) != record["checksum"]:
                        raise ValueError("monitoring could not verify decision history")
                    decisions.append({"checksum": record["checksum"],
                                      "recommended": trace["recommended"]})
            return {"state": row["state"], "active": self.active(connection, row["company"]) == version,
                    "regression": json.loads(row["regression"]) if row["regression"] else None,
                    "decisions": decisions}

    def backup(self, actor, name):
        self.require(actor, "auditor")
        if not isinstance(name, str) or not name.endswith(".sqlite") or Path(name).name != name:
            raise ValueError("backup requires a file name in private storage")
        target = self.db.path.with_name(name)
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            destination = sqlite3.connect(target)
            try:
                self.db.connection.backup(destination)
                if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("backup failed integrity check")
            finally:
                destination.close()
        except BaseException:
            target.unlink()
            raise
        return target
