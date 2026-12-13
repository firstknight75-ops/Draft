"""A company-scoped durable inbox for the managed decision workflow."""
import json
import sqlite3

from rc3.util import now_iso
from .data import fingerprint, stable
from .workflow import DecisionWorkflow, TRANSITIONS
from .event_contracts import validate_envelope
from .forecast import Forecasts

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
                "INSERT INTO workflow_inbox(event_id,actor,company,predecessor_id,priority,request,digest,state,"
                "event_type,schema_version,idempotency_key,correlation_id,causation_id,created_at)"
                " VALUES(?,?,?,?,?,?,?,'QUEUED','DecisionWorkflowAction',1,?,?,?,?)",
                (event_id, actor, self.brain.company, predecessor_id, PRIORITY.get(action, 2), stable(request),
                 digest, event_id, workflow_id, predecessor_id, now_iso()))
            self.brain.event(conn, actor, "inbox_enqueue", event_id, {"predecessor_id": predecessor_id})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone())

    def enqueue_typed(self, actor, envelope):
        """Validate and durably enqueue a versioned event without executing it."""
        if self.brain.company is None:
            raise PermissionError("the inbox requires company-bound deployment")
        role = self.brain.principals.get(actor)
        digest = validate_envelope(envelope, self.brain.company, actor, role)
        event_id = envelope["event_id"]
        idem = envelope["idempotency_key"]
        predecessor_id = envelope.get("causation_id")
        correlation_id = envelope.get("correlation_id")
        if predecessor_id is not None and (not isinstance(predecessor_id, str) or not predecessor_id.strip()):
            raise ValueError("invalid causal predecessor")
        priority = envelope.get("priority", 2)
        with self.brain.db.transaction() as conn:
            prior = conn.execute(
                "SELECT * FROM workflow_inbox WHERE idempotency_key=?", (idem,)
            ).fetchone()
            if prior is not None:
                if prior["company"] != self.brain.company or prior["digest"] != digest:
                    raise ValueError("idempotency key already used for different event content")
                return self._result(prior)
            duplicate = conn.execute(
                "SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)
            ).fetchone()
            if duplicate is not None:
                raise ValueError("event identifier already in use")
            if predecessor_id:
                parent = conn.execute(
                    "SELECT company FROM workflow_inbox WHERE event_id=?", (predecessor_id,)
                ).fetchone()
                if parent is None or parent["company"] != self.brain.company:
                    raise ValueError("enqueue the causal predecessor first")
            conn.execute(
                "INSERT INTO workflow_inbox(event_id,actor,company,predecessor_id,priority,request,digest,state,"
                "event_type,schema_version,idempotency_key,correlation_id,causation_id,created_at) "
                "VALUES(?,?,?,?,?,?,?,'QUEUED',?,?,?,?,?,?)",
                (event_id, actor, self.brain.company, predecessor_id, priority, stable(envelope),
                 digest, envelope["event_type"], envelope["schema_version"], idem,
                 correlation_id, predecessor_id, envelope.get("received_at") or now_iso()))
            self.brain.event(conn, actor, "typed_event_enqueue", event_id,
                             {"event_type": envelope["event_type"], "correlation_id": correlation_id,
                              "causation_id": predecessor_id, "idempotency_key": idem})
            return self._result(conn.execute(
                "SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)
            ).fetchone())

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
            if row["event_type"] == "DecisionWorkflowAction":
                integrity_value = [row["company"], row["actor"], row["predecessor_id"], body]
            else:
                # Typed submissions are fingerprinted as the complete canonical envelope.
                # Cross-check its security-critical identity fields against the immutable
                # inbox columns before trusting the stored digest.
                if (not isinstance(body, dict)
                        or body.get("event_id") != row["event_id"]
                        or body.get("company_id") != row["company"]
                        or body.get("actor_id") != row["actor"]
                        or body.get("causation_id") != row["predecessor_id"]
                        or body.get("event_type") != row["event_type"]
                        or body.get("schema_version") != row["schema_version"]
                        or body.get("idempotency_key") != row["idempotency_key"]
                        or body.get("correlation_id") != row["correlation_id"]):
                    raise ValueError("event integrity check failed")
                validate_envelope(body, row["company"], row["actor"],
                                  self.brain.principals.get(row["actor"]))
                integrity_value = body
            if fingerprint(integrity_value) != row["digest"]:
                raise ValueError("event integrity check failed")
            receipt, reason = None, None
            if row["predecessor_id"] and row["prior_state"] != "COMPLETED":
                state, reason = "BLOCKED", "PREDECESSOR_FAILED"
            elif row["event_type"] == "ForecastRequested":
                conn.execute("SAVEPOINT inbox_work")
                try:
                    payload = body["payload"]
                    receipt = Forecasts(self.brain)._create(
                        conn, row["actor"], payload["evidence_ids"], payload["window"],
                        payload["horizon"], payload.get("model", "moving-average-daily/v1"),
                        payload.get("kind", "demand_actual"))
                    receipt = {"event_id": row["event_id"], "event_type": row["event_type"],
                               "forecast_version": receipt["version"], "result": receipt}
                except (ValueError, PermissionError, TypeError, KeyError, sqlite3.IntegrityError) as exc:
                    conn.execute("ROLLBACK TO inbox_work")
                    state, reason = "FAILED", str(exc)
                else:
                    state = "COMPLETED"
                finally:
                    conn.execute("RELEASE inbox_work")
            elif row["event_type"] != "DecisionWorkflowAction":
                state, reason = "BLOCKED", "TYPED_HANDLER_NOT_YET_REGISTERED"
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
            conn.execute("UPDATE workflow_inbox SET state=?,receipt=?,reason=?,attempts=attempts+1,"
                         "started_at=?,processed_at=? WHERE event_id=?",
                         (state, stable(receipt) if receipt else None, reason, now_iso(), now_iso(), row["event_id"]))
            self.brain.event(conn, actor, "inbox_processed", row["event_id"],
                             {"sequence": row["sequence"], "state": state})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (row["event_id"],)).fetchone())


    def status(self, actor, event_id):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        row = self.brain.db.one("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,))
        if row is None or row["company"] != self.brain.company:
            raise ValueError("unknown event in this company")
        if self.brain.principals.get(actor) == "operator" and row["actor"] != actor:
            raise PermissionError("operators may read only their own events")
        return self._result(row)

    def history(self, actor, workflow_id=None):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        if workflow_id is not None and (not isinstance(workflow_id, str) or not workflow_id.strip()):
            raise ValueError("invalid workflow identifier")
        rows = self.brain.db.all("SELECT * FROM workflow_inbox WHERE company=? ORDER BY sequence",
                                 (self.brain.company,))
        result = []
        for row in rows:
            body = json.loads(row["request"])
            if workflow_id is None or body.get("workflow_id") == workflow_id:
                if self.brain.principals.get(actor) != "operator" or row["actor"] == actor:
                    result.append(self._result(row))
        return result

    def retry(self, actor, event_id):
        self.brain.require(actor, "auditor")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone()
            if row is None or row["company"] != self.brain.company:
                raise ValueError("unknown event in this company")
            if row["state"] not in ("FAILED", "BLOCKED"):
                raise ValueError("only failed or blocked events can be retried")
            if row["predecessor_id"]:
                parent = conn.execute("SELECT state,company FROM workflow_inbox WHERE event_id=?",
                                      (row["predecessor_id"],)).fetchone()
                if parent is None or parent["company"] != self.brain.company or parent["state"] != "COMPLETED":
                    raise ValueError("causal predecessor must be completed before retry")
            conn.execute("UPDATE workflow_inbox SET state='QUEUED',receipt=NULL,reason=NULL WHERE event_id=?",
                         (event_id,))
            self.brain.event(conn, actor, "inbox_retry", event_id, {"previous_state": row["state"]})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone())

    def cancel(self, actor, event_id):
        self.brain.require(actor, "auditor")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone()
            if row is None or row["company"] != self.brain.company:
                raise ValueError("unknown event in this company")
            if row["state"] not in ("QUEUED", "WAITING_FOR_EVIDENCE", "WAITING_FOR_DEPENDENCY"):
                raise ValueError("event is not cancellable in its current state")
            conn.execute("UPDATE workflow_inbox SET state='CANCELLED',reason='CANCELLED_BY_AUDITOR' WHERE event_id=?",
                         (event_id,))
            self.brain.event(conn, actor, "inbox_cancel", event_id, {"previous_state": row["state"]})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (event_id,)).fetchone())

    def replay(self, actor, event_id):
        result = self.status(actor, event_id)
        if result["state"] == "COMPLETED":
            return {"event_id": event_id, "replayed": True, "receipt": result["receipt"]}
        return {"event_id": event_id, "replayed": False, "state": result["state"], "reason": result["reason"]}

    def pending(self, actor):
        self.brain.require(actor, "reviewer", "auditor")
        rows = self.brain.db.all(
            "SELECT * FROM workflow_inbox WHERE company=? AND state IN "
            "('QUEUED','RUNNING','WAITING_FOR_EVIDENCE','WAITING_FOR_DEPENDENCY') ORDER BY priority,sequence",
            (self.brain.company,))
        return [self._result(row) for row in rows]

    @staticmethod
    def _result(row):
        return {"event_id": row["event_id"], "event_type": row["event_type"],
                "schema_version": row["schema_version"], "state": row["state"],
                "sequence": row["sequence"], "priority": row["priority"],
                "attempts": row["attempts"], "created_at": row["created_at"],
                "started_at": row["started_at"], "processed_at": row["processed_at"],
                "reason": row["reason"], "receipt": json.loads(row["receipt"]) if row["receipt"] else None}
