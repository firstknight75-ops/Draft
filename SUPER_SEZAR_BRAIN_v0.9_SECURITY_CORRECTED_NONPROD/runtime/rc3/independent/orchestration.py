"""A company-scoped durable inbox for the managed decision workflow."""
import json
import sqlite3

from .data import fingerprint, stable
from .workflow import DecisionWorkflow, TRANSITIONS

ACTIONS = {action: role for action, (_, _, role) in TRANSITIONS.items()}
ACTIONS.update({"draft": "operator", "supersede": "reviewer"})
PRIORITY = {"supersede": 0, "reject": 0, "approve": 1,
            "record_execution": 1, "evaluate_outcome": 1}


class WorkflowInbox:
    def __init__(self, brain):
        self.brain = brain

    def enqueue(self, actor, event_id, workflow_id, action, expected_revision, payload=None, predecessor_id=None):
        if self.brain.company is None:
            raise PermissionError("the inbox requires company-bound deployment")
        role = ACTIONS.get(action)
        if role is None:
            raise ValueError("unsupported action")
        self.brain.require(actor, role)
        identifiers = [event_id, workflow_id]
        if predecessor_id is not None:
            identifiers.append(predecessor_id)
        if any(not isinstance(x, str) or not x.strip() or len(x) > 128 for x in identifiers):
            raise ValueError("invalid event identifiers")
        if event_id == predecessor_id:
            raise ValueError("an event cannot depend on itself")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("invalid expected revision")
        if payload is not None and not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        request = {"event_id": event_id, "workflow_id": workflow_id, "action": action,
                   "expected_revision": expected_revision, "payload": payload}
        digest = fingerprint([self.brain.company, actor, predecessor_id, request])
        with self.brain.db.transaction() as conn:
            entry = conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone()
            if entry:
                if entry["digest"] != digest:
                    raise ValueError("event identifier already in use")
                return self._result(entry)
            if predecessor_id:
                parent = conn.execute("SELECT company FROM workflow_inbox WHERE event_id=?", (predecessor_id,)).fetchone()
                if parent is None or parent["company"] != self.brain.company:
                    raise ValueError("enqueue the causal predecessor first")
            conn.execute(
                "INSERT INTO workflow_inbox(event_id,actor,company,predecessor_id,priority,request,digest,state)"
                " VALUES(?,?,?,?,?,?,?,'QUEUED')",
                (event_id, actor, self.brain.company, predecessor_id, PRIORITY.get(action, 2), stable(request), digest))
            self.brain.event(conn, actor, "inbox_enqueue", event_id, {"predecessor_id": predecessor_id})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone())

    def step(self, actor):
        self.brain.require(actor, "auditor")
        if self.brain.company is None:
            raise PermissionError("the inbox requires company-bound deployment")
        with self.brain.db.transaction() as conn:
            row = conn.execute(
                "SELECT entry.*, parent.state AS prior_state FROM workflow_inbox AS entry"
                " LEFT JOIN workflow_inbox AS parent ON entry.predecessor_id=parent.event_id"
                " WHERE entry.company=? AND entry.state='QUEUED'"
                " AND (entry.predecessor_id IS NULL OR parent.state!='QUEUED')"
                " ORDER BY entry.priority,entry.sequence LIMIT 1", (self.brain.company,)).fetchone()
            if row is None:
                return {"state": "IDLE"}
            body = json.loads(row["request"])
            if fingerprint([row["company"], row["actor"], row["predecessor_id"], body]) != row["digest"]:
                raise ValueError("event integrity check failed")
            receipt, reason = None, None
            if row["predecessor_id"] and row["prior_state"] != "COMPLETED":
                state, reason = "BLOCKED", "PREDECESSOR_FAILED"
            else:
                conn.execute("SAVEPOINT inbox_work")
                try:
                    receipt = DecisionWorkflow(self.brain).apply_event(conn, row["actor"], **body)
                except (ValueError, PermissionError, TypeError, KeyError, sqlite3.IntegrityError) as exc:
                    conn.execute("ROLLBACK TO inbox_work")
                    state, reason = "FAILED", str(exc)
                else:
                    state = "COMPLETED"
                finally:
                    conn.execute("RELEASE inbox_work")
            conn.execute("UPDATE workflow_inbox SET state=?,receipt=?,reason=? WHERE event_id=?",
                         (state, stable(receipt) if receipt else None, reason, row["event_id"]))
            self.brain.event(conn, actor, "inbox_processed", row["event_id"],
                             {"sequence": row["sequence"], "state": state})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (row["event_id"],)).fetchone())

    @staticmethod
    def _result(row):
        return {"event_id": row["event_id"], "state": row["state"], "sequence": row["sequence"],
                "priority": row["priority"], "reason": row["reason"],
                "receipt": json.loads(row["receipt"]) if row["receipt"] else None}
