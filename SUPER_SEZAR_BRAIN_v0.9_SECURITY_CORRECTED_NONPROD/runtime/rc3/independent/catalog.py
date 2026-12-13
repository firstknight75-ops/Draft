"""Versioned local knowledge and release manifests for curated executable skills."""
from datetime import date
from hashlib import sha256
from pathlib import Path
from decimal import Decimal
import json
from uuid import uuid4

from .authority import require_authority
from .data import decimal_string, fingerprint, stable

KNOWLEDGE_TYPES = {"rule", "principle", "case_study", "lesson", "decision_pattern"}
SKILL_CONTRACTS = {
    "inventory": {"entry_point": "reorder_point_v1", "engine": "brain.replenishment/v1",
                  "inputs": ["on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days",
                             "service_level_z", "review_period_days"],
                  "outputs": ["reorder_point", "reorder_required", "safety_stock"], "dependencies": []},
    "credit": {"entry_point": "credit_threshold_v1", "engine": "brain.credit-review/v1",
               "inputs": ["balance", "overdue", "credit_limit", "currency", "overdue_percent_limit"],
               "outputs": ["over_credit_limit", "overdue_percent", "overdue_threshold_met", "currency"],
               "dependencies": []},
}
POLICY_FIELDS = {"inventory": {"service_level_z", "review_period_days"}, "credit": {"overdue_percent_limit"}}


def skill_manifest(company, kind, version):
    implementation = (Path(__file__).with_name("engine.py") if kind == "credit" else
                      Path(__file__).resolve().parents[1] / "edksl" / "methods.py")
    return {**SKILL_CONTRACTS[kind], "company": company, "kind": kind, "version": version,
            "contract": "brain.skill/v1", "engine_source_sha256": sha256(
                Path(__file__).with_name("engine.py").read_bytes()).hexdigest(),
            "implementation_sha256": sha256(implementation.read_bytes()).hexdigest()}


def calendar_day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected an ISO calendar date")
    return value


def verified_entry(row):
    body = json.loads(row["body"])
    value = {"category": row["category"], "company": row["company"], "kind": row["kind"],
             "owner": row["owner"], "body": body}
    if fingerprint(value) != row["checksum"]:
        raise ValueError("catalog integrity failure")
    return {"id": row["id"], "checksum": row["checksum"], **value}


class Catalog:
    def __init__(self, brain):
        self.brain = brain

    def create(self, actor, category, company, kind, body):
        self.brain.require(actor, "operator")
        self.brain.check_company(company)
        if kind not in POLICY_FIELDS or not isinstance(company, str) or not company.strip():
            raise ValueError("invalid catalog scope")
        if category == "knowledge":
            body = self._knowledge(kind, body)
        elif category == "skill":
            self.brain.verify_skill(company, kind, body)
        else:
            raise ValueError("unknown catalog category")
        entry_id = str(uuid4())
        checksum = fingerprint({"category": category, "company": company, "kind": kind,
                                "owner": actor, "body": body})
        with self.brain.db.transaction() as connection:
            connection.execute("INSERT INTO catalog_entries VALUES (?,?,?,?,?,?,?,'DRAFT')",
                               (entry_id, category, company, kind, actor, stable(body), checksum))
            self.brain.event(connection, actor, "catalog_create", entry_id, {"checksum": checksum})
        return {"id": entry_id, "checksum": checksum}

    @staticmethod
    def _knowledge(kind, body):
        fields = {"type", "text", "provenance", "valid_from", "valid_until", "applies_to", "policy"}
        if not isinstance(body, dict) or body.keys() != fields or body["type"] not in KNOWLEDGE_TYPES:
            raise ValueError("invalid knowledge record")
        if any(not isinstance(body[key], str) or not body[key].strip() or len(body[key]) > 4000
               for key in ("text", "provenance")):
            raise ValueError("text and provenance required")
        if calendar_day(body["valid_from"]) > calendar_day(body["valid_until"]):
            raise ValueError("invalid validity interval")
        subject = "product" if kind == "inventory" else "customer"
        context = body["applies_to"]
        allowed = {subject} if kind == "inventory" else {subject, "currency"}
        if not isinstance(context, dict) or context.keys() - allowed or any(
                not isinstance(v, str) or not v.strip() for v in context.values()):
            raise ValueError("invalid applicability context")
        policy = body["policy"]
        if policy is not None:
            if body["type"] not in ("rule", "decision_pattern") or not isinstance(policy, dict) or policy.keys() != POLICY_FIELDS[kind]:
                raise ValueError("invalid actionable knowledge policy")
            policy = {key: decimal_string(value) for key, value in policy.items()}
            if kind == "credit" and not 0 < Decimal(policy["overdue_percent_limit"]) <= 100:
                raise ValueError("invalid overdue threshold")
        return {**body, "policy": policy}

    def change(self, actor, entry_id, action):
        self.brain.require(actor, "reviewer")
        transitions = {"approve": ("DRAFT", "APPROVED"), "publish": ("APPROVED", "PUBLISHED"),
                       "retire": ("PUBLISHED", "RETIRED")}
        if action not in transitions:
            raise ValueError("unknown catalog transition")
        initial, target = transitions[action]
        with self.brain.db.transaction() as connection:
            row = connection.execute("SELECT * FROM catalog_entries WHERE id=?", (entry_id,)).fetchone()
            if row is None or row["state"] != initial:
                raise ValueError("invalid catalog transition")
            entry = verified_entry(row)
            if actor == entry["owner"]:
                raise PermissionError("independent catalog reviewer required")
            if entry["category"] == "skill":
                self.brain.verify_skill(entry["company"], entry["kind"], entry["body"])
                if action == "retire" and connection.execute(
                        "SELECT 1 FROM active_skills WHERE entry_id=?", (entry_id,)).fetchone():
                    raise ValueError("switch the active skill before retiring it")
            elif action == "publish":
                self._reject_conflict(connection, entry)
            connection.execute("UPDATE catalog_entries SET state=? WHERE id=?", (target, entry_id))
            self.brain.event(connection, actor, "catalog_" + action, entry_id, {"state": target})
        return {"id": entry_id, "state": target}

    @staticmethod
    def _reject_conflict(connection, entry):
        new = entry["body"]
        if new["policy"] is None:
            return
        for row in connection.execute(
                "SELECT * FROM catalog_entries WHERE category='knowledge' AND company=? AND kind=? AND state='PUBLISHED'",
                (entry["company"], entry["kind"])):
            old = verified_entry(row)["body"]
            if (old["policy"] is not None
                    and max(new["valid_from"], old["valid_from"]) <= min(new["valid_until"], old["valid_until"])
                    and all(old["applies_to"].get(key, value) == value for key, value in new["applies_to"].items())):
                raise ValueError("overlapping published actionable knowledge; retire or narrow the older rule")

    def promote_skill(self, actor, entry_id, expected_active):
        self.brain.require(actor, "reviewer")
        with self.brain.db.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM catalog_entries WHERE id=? AND category='skill' AND state='PUBLISHED'",
                (entry_id,)).fetchone()
            if row is None:
                raise ValueError("published skill required")
            entry = verified_entry(row)
            if actor == entry["owner"]:
                raise PermissionError("independent skill promoter required")
            self.brain.verify_skill(entry["company"], entry["kind"], entry["body"])
            scope = (entry["company"], entry["kind"])
            active = connection.execute("SELECT entry_id FROM active_skills WHERE company=? AND kind=?", scope).fetchone()
            actual = active[0] if active else None
            if actual != expected_active:
                raise ValueError("active skill changed; refresh before promotion")
            connection.execute("INSERT INTO active_skills VALUES (?,?,?) "
                               "ON CONFLICT(company,kind) DO UPDATE SET entry_id=excluded.entry_id",
                               (*scope, entry_id))
            self.brain.event(connection, actor, "skill_promote", entry_id, {"previous": actual})
        return {"active": entry_id, "previous": actual}

    @staticmethod
    def context(connection, kind, evidence):
        if connection.execute("PRAGMA user_version").fetchone()[0] < 4:
            return {}
        data = evidence["data"]
        anchor = evidence["as_of"]
        knowledge = []
        for row in connection.execute(
                "SELECT * FROM catalog_entries WHERE category='knowledge' AND company=? AND kind=? "
                "AND state='PUBLISHED' ORDER BY id", (data["company"], kind)):
            entry = verified_entry(row)
            rule = entry["body"]
            if (rule["valid_from"] <= anchor <= rule["valid_until"]
                    and all(data.get(key) == value for key, value in rule["applies_to"].items())):
                knowledge.append(entry)
        if sum(entry["body"]["policy"] is not None for entry in knowledge) > 1:
            raise ValueError("ambiguous published knowledge")
        row = connection.execute(
            "SELECT c.* FROM active_skills a JOIN catalog_entries c ON a.entry_id=c.id "
            "WHERE a.company=? AND a.kind=? AND c.state='PUBLISHED'", (data["company"], kind)).fetchone()
        result = {"knowledge": knowledge}
        if row:
            result["skill"] = verified_entry(row)
        return result if knowledge or row else {}

    def retrieve(self, actor, kind, evidence_id):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as connection:
            evidence = self.brain.evidence(connection, evidence_id, kind)
            require_authority(self.brain, connection, evidence, kind)
            return self.context(connection, kind, evidence)
