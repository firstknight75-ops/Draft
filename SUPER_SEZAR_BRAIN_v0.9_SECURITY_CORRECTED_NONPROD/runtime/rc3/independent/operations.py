"""Read-only source intake, decision follow-up, and accountable outcome reporting."""

from datetime import date
from decimal import Decimal
import json
from uuid import uuid4

from .reconciliation import require_objects_current
from .authority import require_authority
from .data import csv_rows, decimal_string, entity_fields, fingerprint
from .engine import DECISIONS, decision_kind


def ingest_csv(brain, actor, kind, source, content, mapping, as_of):
    brain.require(actor, "operator")
    report = brain.ingest(actor, kind, source, csv_rows(content, mapping), mapping, as_of)
    report["export_digest"] = fingerprint(content)
    return report


class Cases:
    def __init__(self, brain):
        self.brain = brain

    def create(self, actor, decision_id, owner, department, due_day, objective, target):
        with self.brain.db.transaction() as connection:
            return self._create(connection, actor, decision_id, owner, department, due_day, objective, target)

    def _create(self, connection, actor, decision_id, owner, department, due_day, objective, target):
        self.brain.require(actor, "operator")
        self.brain.require(owner, "operator")
        if not isinstance(department, str) or not department.strip():
            raise ValueError("department is required")
        target = decimal_string(target)
        if objective not in ("MINIMUM", "MAXIMUM"):
            raise ValueError("objective must be MINIMUM or MAXIMUM")
        if date.fromisoformat(due_day).isoformat() != due_day:
            raise ValueError("expected ISO calendar date")
        trace = self.brain.replay(actor, decision_id)
        if trace.get("contract") == "DecisionRevision/v1":
            raise ValueError("use the general management lifecycle for this decision")
        if due_day < trace["evidence"]["data"]["day"]:
            raise ValueError("due date precedes decision evidence")
        case_id = str(uuid4())
        require_objects_current(connection, decision_id)
        connection.execute(
            "INSERT INTO management_cases(id,decision_id,owner,department,due_day,objective,target,state)"
            " VALUES (?,?,?,?,?,?,?,'ASSIGNED')",
            (case_id, decision_id, owner, department.strip(), due_day, objective, target))
        self.brain.event(connection, actor, "case_assign", case_id, {"owner": owner})
        return {"case_id": case_id, "state": "ASSIGNED"}

    def change(self, actor, case_id, action, outcome_id=None):
        with self.brain.db.transaction() as connection:
            return self._change(connection, actor, case_id, action, outcome_id)

    def _change(self, connection, actor, case_id, action, outcome_id=None):
        permission = "operator" if action == "measure" else "reviewer"
        self.brain.require(actor, permission)
        transitions = {"approve": ("ASSIGNED", "APPROVED"), "reject": ("ASSIGNED", "REJECTED"),
                       "measure": ("APPROVED", "MEASURED"), "close": ("MEASURED", "CLOSED")}
        if action not in transitions or (action != "measure" and outcome_id is not None):
            raise ValueError("invalid case action")
        initial, target = transitions[action]
        row = connection.execute("SELECT * FROM management_cases WHERE id=?", (case_id,)).fetchone()
        if row is None or row["state"] != initial:
            raise ValueError("case is missing or cannot enter this state")
        schema = connection.execute("PRAGMA user_version").fetchone()[0]
        workflow = (connection.execute(
            "SELECT state FROM decision_workflows WHERE decision_id=?", (row["decision_id"],)
        ).fetchone() if schema >= 6 else None)
        if workflow is not None:
            required = {"approve": "APPROVED", "reject": "REJECTED",
                        "measure": "EXECUTED", "close": "EXECUTED"}
            if workflow["state"] != required[action]:
                raise ValueError("linked decision is not in the required workflow state")
        if action == "approve":
            require_objects_current(connection, row["decision_id"])
        if action == "measure":
            if actor != row["owner"]:
                raise PermissionError("only the assigned case owner can record results")
            self._outcome(connection, row, outcome_id, verify_authority=True)
        if action == "close":
            self._outcome(connection, row, row["outcome_id"], verify_authority=True)
        reviewer = actor if action in ("approve", "reject") else row["reviewer"]
        connection.execute(
            "UPDATE management_cases SET state=?,reviewer=?,outcome_id=COALESCE(?,outcome_id) WHERE id=?",
            (target, reviewer, outcome_id, case_id))
        self.brain.event(connection, actor, "case_" + action, case_id,
                         {"from": initial, "to": target, "outcome_id": outcome_id})
        return {"case_id": case_id, "state": target}

    def _outcome(self, connection, row, outcome_id, verify_authority=False):
        decision = connection.execute("SELECT trace,checksum FROM decisions WHERE id=?",
                                      (row["decision_id"],)).fetchone()
        trace = json.loads(decision["trace"])
        if fingerprint(trace) != decision["checksum"]:
            raise ValueError("decision integrity check failed")
        kind = DECISIONS[decision_kind(trace)][3]
        record = self.brain.evidence(connection, outcome_id, kind, historical=not verify_authority)
        if verify_authority:
            require_authority(self.brain, connection, record, kind)
        outcome = record["data"]
        original = trace["evidence"]["data"]
        if (outcome["day"] <= original["day"] or any(
                outcome[field] != original[field] for field in entity_fields(kind) if field != "day")):
            raise ValueError("outcome must follow the decision and match its entity")
        if Decimal(outcome["expected"]) != Decimal(row["target"]):
            raise ValueError("reported target differs from the approved case target")
        return outcome

    def summary(self, actor, as_of):
        self.brain.require(actor, "reviewer", "auditor")
        if date.fromisoformat(as_of).isoformat() != as_of:
            raise ValueError("expected ISO calendar date")
        departments = {}
        with self.brain.db.transaction() as connection:
            query = ("SELECT c.* FROM management_cases c JOIN decisions d ON d.id=c.decision_id "
                     "ORDER BY c.rowid")
            parameters = ()
            if self.brain.company is not None:
                query = ("SELECT c.* FROM management_cases c JOIN decisions d ON d.id=c.decision_id "
                         "WHERE json_extract(d.trace,'$.evidence.data.company')=? ORDER BY c.rowid")
                parameters = (self.brain.company,)
            for row in connection.execute(query, parameters):
                metrics = departments.setdefault(row["department"], {
                    "assigned": 0, "approved": 0, "rejected": 0, "measured": 0, "closed": 0,
                    "open_overdue": 0, "outcomes_evaluated": 0, "targets_met": 0})
                metrics[row["state"].lower()] += 1
                if row["state"] in ("ASSIGNED", "APPROVED", "MEASURED") and row["due_day"] < as_of:
                    metrics["open_overdue"] += 1
                if row["outcome_id"]:
                    outcome = self._outcome(connection, row, row["outcome_id"])
                    if outcome["day"] <= as_of:
                        metrics["outcomes_evaluated"] += 1
                        actual, expected = Decimal(outcome["actual"]), Decimal(outcome["expected"])
                        target_met = actual >= expected if row["objective"] == "MINIMUM" else actual <= expected
                        metrics["targets_met"] += int(target_met)
        return {"as_of": as_of, "departments": departments,
                "basis": "current case states; outcomes measured through as_of",
                "causality": "not established"}
