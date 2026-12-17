"""A company-scoped durable inbox for the managed decision workflow."""
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from rc3.util import now_iso
from .data import fingerprint, stable
from .workflow import DecisionWorkflow, TRANSITIONS
from .event_contracts import validate_envelope
from .forecast import Forecasts
from .typed_handlers import TypedEventHandlers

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

    @staticmethod
    def _resolve_dependents(conn, dependency_event_id):
        # A terminal dependency can satisfy, or permanently contradict, the
        # required state. Resolve only after considering the complete edge set.
        conn.execute(
            "UPDATE workflow_inbox SET state='BLOCKED',reason='DEPENDENCY_TERMINAL_MISMATCH' "
            "WHERE state IN ('QUEUED','WAITING_FOR_DEPENDENCY') " "AND (reason IS NULL OR reason='DEPENDENCY_NOT_SATISFIED') "
            "AND event_id IN (SELECT event_id FROM event_dependencies "
            "WHERE dependency_id=? AND company=workflow_inbox.company) "
            "AND EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
            "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
            "AND d.company=workflow_inbox.company AND dep.company=d.company "
            "AND dep.state IN ('COMPLETED','FAILED','CANCELLED') "
            "AND dep.state!=d.required_state)",
            (dependency_event_id,))
        conn.execute(
            "UPDATE workflow_inbox SET state='QUEUED',reason=NULL "
            "WHERE state='WAITING_FOR_DEPENDENCY' AND reason='DEPENDENCY_NOT_SATISFIED' "
            "AND event_id IN (SELECT event_id FROM event_dependencies "
            "WHERE dependency_id=? AND company=workflow_inbox.company) "
            "AND NOT EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
            "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
            "AND d.company=workflow_inbox.company "
            "AND (dep.event_id IS NULL OR dep.company!=d.company OR dep.state!=d.required_state))",
            (dependency_event_id,))

    @staticmethod
    def _resolve_causal_dependents(conn, predecessor_event_id):
        """Reconcile causal children atomically with their predecessor transition."""
        parent = conn.execute(
            "SELECT company,state FROM workflow_inbox WHERE event_id=?",
            (predecessor_event_id,)).fetchone()
        if parent is None:
            return
        company, state = parent["company"], parent["state"]
        if state in ("FAILED", "CANCELLED", "BLOCKED"):
            conn.execute(
                "UPDATE workflow_inbox SET state='BLOCKED',reason='PREDECESSOR_FAILED' "
                "WHERE company=? AND predecessor_id=? "
                "AND state IN ('QUEUED','WAITING_FOR_DEPENDENCY') "
                "AND (reason IS NULL OR reason='DEPENDENCY_NOT_SATISFIED')",
                (company, predecessor_event_id))
        elif state == "COMPLETED":
            conn.execute(
                "UPDATE workflow_inbox SET "
                "state=CASE "
                "WHEN EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND (d.company!=workflow_inbox.company OR dep.event_id IS NULL OR dep.company!=d.company)) "
                "THEN 'BLOCKED' "
                "WHEN EXISTS (SELECT 1 FROM event_dependencies d JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND d.company=workflow_inbox.company AND dep.state IN ('COMPLETED','FAILED','CANCELLED') "
                "AND dep.state!=d.required_state) THEN 'BLOCKED' "
                "WHEN EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND d.company=workflow_inbox.company "
                "AND (dep.event_id IS NULL OR dep.company!=d.company OR dep.state!=d.required_state)) "
                "THEN 'WAITING_FOR_DEPENDENCY' ELSE 'QUEUED' END, "
                "reason=CASE "
                "WHEN EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND (d.company!=workflow_inbox.company OR dep.event_id IS NULL OR dep.company!=d.company)) "
                "THEN 'DEPENDENCY_REFERENCE_INVALID' "
                "WHEN EXISTS (SELECT 1 FROM event_dependencies d JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND d.company=workflow_inbox.company AND dep.state IN ('COMPLETED','FAILED','CANCELLED') "
                "AND dep.state!=d.required_state) THEN 'DEPENDENCY_TERMINAL_MISMATCH' "
                "WHEN EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND d.company=workflow_inbox.company "
                "AND (dep.event_id IS NULL OR dep.company!=d.company OR dep.state!=d.required_state)) "
                "THEN 'DEPENDENCY_NOT_SATISFIED' ELSE NULL END "
                "WHERE company=? AND predecessor_id=? AND state='BLOCKED' "
                "AND reason='PREDECESSOR_FAILED'",
                (company, predecessor_event_id))

    @staticmethod
    def _block_invalid_prerequisites(conn, company):
        """Fail closed on missing or cross-company prerequisite references."""
        conn.execute(
            "UPDATE workflow_inbox SET state='BLOCKED',reason='PREDECESSOR_UNAVAILABLE' "
            "WHERE company=? AND state IN ('QUEUED','WAITING_FOR_DEPENDENCY') AND predecessor_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM workflow_inbox p "
            "WHERE p.event_id=workflow_inbox.predecessor_id AND p.company=workflow_inbox.company)",
            (company,))
        conn.execute(
            "UPDATE workflow_inbox SET state='BLOCKED',reason='PREDECESSOR_FAILED' "
            "WHERE company=? AND state IN ('QUEUED','WAITING_FOR_DEPENDENCY') AND predecessor_id IN "
            "(SELECT event_id FROM workflow_inbox WHERE company=? "
            "AND state IN ('FAILED','BLOCKED','CANCELLED'))",
            (company, company))
        conn.execute(
            "UPDATE workflow_inbox SET state='BLOCKED',reason='DEPENDENCY_REFERENCE_INVALID' "
            "WHERE company=? AND (state='QUEUED' OR "
            "(state='WAITING_FOR_DEPENDENCY' AND reason='DEPENDENCY_NOT_SATISFIED')) "
            "AND EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
            "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
            "AND d.company=workflow_inbox.company "
            "AND (d.company!=workflow_inbox.company OR dep.event_id IS NULL OR dep.company!=d.company))",
            (company,))

    def step(self, actor):
        self.brain.require(actor, "auditor")
        if self.brain.company is None:
            raise PermissionError("the inbox requires company-bound deployment")
        with self.brain.db.transaction() as conn:
            self._block_invalid_prerequisites(conn, self.brain.company)
            exhausted = conn.execute(
                "SELECT event_id FROM workflow_inbox WHERE company=? AND state='QUEUED' "
                "AND attempts>=max_attempts", (self.brain.company,)).fetchall()
            for item in exhausted:
                conn.execute("UPDATE workflow_inbox SET state='FAILED',reason='RETRY_LIMIT_EXHAUSTED' "
                             "WHERE event_id=? AND company=?", (item["event_id"], self.brain.company))
                self._resolve_dependents(conn, item["event_id"])
                self._resolve_causal_dependents(conn, item["event_id"])
            row = conn.execute(
                "SELECT entry.*, parent.state AS prior_state FROM workflow_inbox AS entry"
                " LEFT JOIN workflow_inbox AS parent ON entry.predecessor_id=parent.event_id"
                " WHERE entry.company=? AND entry.state='QUEUED' AND entry.attempts<entry.max_attempts"
                " AND (entry.predecessor_id IS NULL OR "
                "(parent.company=entry.company AND parent.state='COMPLETED'))"
                " AND NOT EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=entry.event_id "
                "AND d.company=entry.company "
                "AND (dep.event_id IS NULL OR dep.company!=entry.company OR dep.state!=d.required_state))"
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
            elif row["event_type"] != "DecisionWorkflowAction":
                conn.execute("SAVEPOINT inbox_work")
                try:
                    receipt = TypedEventHandlers(self.brain).execute(conn, row, body)
                except (ValueError, PermissionError, TypeError, KeyError, sqlite3.IntegrityError) as exc:
                    conn.execute("ROLLBACK TO inbox_work")
                    state, reason = "FAILED", str(exc)
                else:
                    state = "COMPLETED"
                finally:
                    conn.execute("RELEASE inbox_work")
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
            if state in ("COMPLETED", "FAILED", "CANCELLED"):
                self._resolve_dependents(conn, row["event_id"])
                self._resolve_causal_dependents(conn, row["event_id"])
            self.brain.event(conn, actor, "inbox_processed", row["event_id"],
                             {"sequence": row["sequence"], "state": state})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?", (row["event_id"],)).fetchone())


    def worker_claim(self, actor, worker_id, lease_seconds=60):
        """Atomically claim one ready event and persist a bounded worker lease."""
        self.brain.require(actor, "auditor")
        if self.brain.company is None:
            raise PermissionError("worker operations require company scope")
        if (not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128
                or type(lease_seconds) is not int or not 5 <= lease_seconds <= 3600):
            raise ValueError("invalid worker identity or lease duration")
        now = datetime.now(UTC)
        now_text = now.isoformat().replace("+00:00", "Z")
        expires = (now + timedelta(seconds=lease_seconds)).isoformat().replace("+00:00", "Z")
        with self.brain.db.transaction() as conn:
            self._block_invalid_prerequisites(conn, self.brain.company)
            conn.execute(
                "UPDATE workflow_inbox SET state='QUEUED',reason=NULL WHERE company=? "
                "AND state='WAITING_FOR_DEPENDENCY' AND reason='DEPENDENCY_NOT_SATISFIED' "
                "AND NOT EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=workflow_inbox.event_id "
                "AND (d.company!=workflow_inbox.company OR dep.event_id IS NULL OR dep.company!=workflow_inbox.company OR dep.state!=d.required_state))",
                (self.brain.company,))
            conn.execute(
                "UPDATE workflow_inbox SET state='BLOCKED',reason='PREDECESSOR_FAILED' WHERE company=? "
                "AND state='QUEUED' AND predecessor_id IN "
                "(SELECT event_id FROM workflow_inbox WHERE company=? AND state IN ('FAILED','BLOCKED','CANCELLED'))",
                (self.brain.company, self.brain.company))
            expired = conn.execute(
                "SELECT event_id,attempts,max_attempts FROM workflow_inbox WHERE company=? "
                "AND state='RUNNING' AND lease_expires_at IS NOT NULL AND lease_expires_at<=?",
                (self.brain.company, now_text)).fetchall()
            for item in expired:
                next_state = "QUEUED" if item["attempts"] < item["max_attempts"] else "FAILED"
                conn.execute("UPDATE workflow_inbox SET state=?,worker_id=NULL,attempt_id=NULL,"
                             "lease_token=NULL,lease_expires_at=NULL,reason=? WHERE event_id=?",
                             (next_state, "LEASE_EXPIRED_RECOVERED", item["event_id"]))
                if next_state == "FAILED":
                    self._resolve_dependents(conn, item["event_id"])
                    self._resolve_causal_dependents(conn, item["event_id"])
            row = conn.execute(
                "SELECT e.* FROM workflow_inbox e LEFT JOIN workflow_inbox p "
                "ON e.predecessor_id=p.event_id WHERE e.company=? AND e.state='QUEUED' "
                "AND e.attempts<e.max_attempts "
                "AND (e.predecessor_id IS NULL OR (p.company=e.company AND p.state='COMPLETED')) "
                "AND NOT EXISTS (SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=e.event_id "
                "AND (d.company!=e.company OR dep.event_id IS NULL OR dep.company!=e.company OR dep.state!=d.required_state)) "
                "ORDER BY e.priority,e.sequence LIMIT 1", (self.brain.company,)).fetchone()
            if row is None:
                return {"state": "IDLE"}
            attempt_id, lease_token = str(uuid4()), str(uuid4())
            updated = conn.execute(
                "UPDATE workflow_inbox SET state='RUNNING',worker_id=?,attempt_id=?,lease_token=?,"
                "lease_expires_at=?,attempts=attempts+1,started_at=?,reason=NULL "
                "WHERE event_id=? AND company=? AND state='QUEUED'",
                (worker_id, attempt_id, lease_token, expires, now_text, row["event_id"], self.brain.company))
            if updated.rowcount != 1:
                return {"state": "IDLE"}
            self.brain.event(conn, actor, "inbox_worker_claim", row["event_id"],
                             {"worker_id": worker_id, "attempt_id": attempt_id,
                              "lease_expires_at": expires})
            return {"state": "CLAIMED", "event_id": row["event_id"],
                    "worker_id": worker_id, "attempt_id": attempt_id,
                    "lease_token": lease_token, "lease_expires_at": expires,
                    "attempt": row["attempts"] + 1}

    def worker_process(self, actor, event_id, worker_id, lease_token):
        """Execute a previously committed claim; effects and completion commit atomically."""
        self.brain.require(actor, "auditor")
        if self.brain.company is None:
            raise PermissionError("worker operations require company scope")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM workflow_inbox WHERE event_id=? AND company=?",
                               (event_id, self.brain.company)).fetchone()
            if (row is None or row["state"] != "RUNNING" or row["worker_id"] != worker_id
                    or row["lease_token"] != lease_token):
                raise PermissionError("worker lease is not owned by this worker")
            now = datetime.now(UTC)
            if not row["lease_expires_at"] or datetime.fromisoformat(
                    row["lease_expires_at"].replace("Z", "+00:00")) <= now:
                raise PermissionError("worker lease expired")
            execution_key = row["company"] + ":" + row["event_id"]
            if row["execution_key"] not in (None, execution_key):
                raise ValueError("event execution key integrity check failed")
            saved = conn.execute("SELECT * FROM event_effects WHERE execution_key=?",
                                 (execution_key,)).fetchone()
            if saved:
                receipt = json.loads(saved["receipt"])
                if (saved["event_id"] != event_id or saved["company"] != row["company"]
                        or fingerprint(receipt) != saved["effect_digest"]):
                    raise ValueError("event effect ledger integrity check failed")
                conn.execute("UPDATE workflow_inbox SET state='COMPLETED',receipt=?,reason=NULL,"
                             "processed_at=?,worker_id=NULL,attempt_id=NULL,lease_token=NULL,"
                             "lease_expires_at=NULL,execution_key=? WHERE event_id=?",
                             (saved["receipt"], now.isoformat().replace("+00:00", "Z"),
                              execution_key, event_id))
                self._resolve_dependents(conn, event_id)
                self._resolve_causal_dependents(conn, event_id)
                return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?",
                                                  (event_id,)).fetchone())
            body = json.loads(row["request"])
            if row["event_type"] == "DecisionWorkflowAction":
                if fingerprint([row["company"], row["actor"], row["predecessor_id"], body]) != row["digest"]:
                    raise ValueError("event integrity check failed")
            else:
                if (not isinstance(body, dict) or body.get("event_id") != row["event_id"]
                        or body.get("company_id") != row["company"] or body.get("actor_id") != row["actor"]
                        or body.get("causation_id") != row["predecessor_id"]
                        or body.get("event_type") != row["event_type"]
                        or body.get("schema_version") != row["schema_version"]
                        or body.get("idempotency_key") != row["idempotency_key"]
                        or body.get("correlation_id") != row["correlation_id"]):
                    raise ValueError("event integrity check failed")
                validate_envelope(body, row["company"], row["actor"],
                                  self.brain.principals.get(row["actor"]))
                if fingerprint(body) != row["digest"]:
                    raise ValueError("event integrity check failed")
            conn.execute("SAVEPOINT worker_effect")
            try:
                if row["event_type"] == "DecisionWorkflowAction":
                    receipt = DecisionWorkflow(self.brain).apply_event(conn, row["actor"], **body)
                else:
                    receipt = TypedEventHandlers(self.brain).execute(conn, row, body)
                encoded = stable(receipt)
                conn.execute("INSERT INTO event_effects(execution_key,event_id,company,effect_type,"
                             "effect_digest,receipt,created_at) VALUES(?,?,?,?,?,?,?)",
                             (execution_key, event_id, row["company"], row["event_type"],
                              fingerprint(receipt), encoded, now_iso()))
            except (ValueError, PermissionError, TypeError, KeyError, sqlite3.IntegrityError) as exc:
                conn.execute("ROLLBACK TO worker_effect")
                conn.execute("RELEASE worker_effect")
                conn.execute("UPDATE workflow_inbox SET state='FAILED',reason=?,processed_at=?,"
                             "worker_id=NULL,attempt_id=NULL,lease_token=NULL,lease_expires_at=NULL "
                             "WHERE event_id=?", (str(exc), now_iso(), event_id))
                self.brain.event(conn, actor, "inbox_worker_failed", event_id,
                                 {"worker_id": worker_id, "attempt_id": row["attempt_id"]})
                self._resolve_dependents(conn, event_id)
                self._resolve_causal_dependents(conn, event_id)
                return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?",
                                                  (event_id,)).fetchone())
            conn.execute("RELEASE worker_effect")
            conn.execute("UPDATE workflow_inbox SET state='COMPLETED',receipt=?,reason=NULL,"
                         "processed_at=?,worker_id=NULL,attempt_id=NULL,lease_token=NULL,"
                         "lease_expires_at=NULL,execution_key=? WHERE event_id=?",
                         (encoded, now_iso(), execution_key, event_id))
            self._resolve_dependents(conn, event_id)
            self._resolve_causal_dependents(conn, event_id)
            self.brain.event(conn, actor, "inbox_worker_completed", event_id,
                             {"worker_id": worker_id, "attempt_id": row["attempt_id"],
                              "execution_key": execution_key})
            return self._result(conn.execute("SELECT * FROM workflow_inbox WHERE event_id=?",
                                              (event_id,)).fetchone())

    def worker_recover(self, actor):
        """Recover expired leases without duplicating committed event effects."""
        self.brain.require(actor, "auditor")
        if self.brain.company is None:
            raise PermissionError("worker operations require company scope")
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        recovered = []
        with self.brain.db.transaction() as conn:
            rows = conn.execute(
                "SELECT event_id,attempts,max_attempts FROM workflow_inbox WHERE company=? "
                "AND state='RUNNING' AND lease_expires_at IS NOT NULL AND lease_expires_at<=?",
                (self.brain.company, now)).fetchall()
            for row in rows:
                state = "QUEUED" if row["attempts"] < row["max_attempts"] else "FAILED"
                conn.execute("UPDATE workflow_inbox SET state=?,reason='LEASE_EXPIRED_RECOVERED',"
                             "worker_id=NULL,attempt_id=NULL,lease_token=NULL,lease_expires_at=NULL "
                             "WHERE event_id=?", (state, row["event_id"]))
                if state == "FAILED":
                    self._resolve_dependents(conn, row["event_id"])
                    self._resolve_causal_dependents(conn, row["event_id"])
                recovered.append({"event_id": row["event_id"], "state": state})
            if recovered:
                self.brain.event(conn, actor, "inbox_worker_recovery", self.brain.company,
                                 {"recovered": recovered})
        return {"recovered": recovered, "count": len(recovered)}

    def context_revision(self, actor, dimension, entity_type=None, entity_id=None):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        if not isinstance(dimension, str) or not dimension.strip():
            raise ValueError("context dimension is required")
        if (entity_type is None) != (entity_id is None):
            raise ValueError("entity type and identifier must be supplied together")
        rows = self.brain.db.all(
            "SELECT dimension,entity_type,entity_id,revision,event_id,reason,created_at "
            "FROM context_revisions WHERE company=? AND dimension=? "
            "AND (? IS NULL OR entity_type=?) AND (? IS NULL OR entity_id=?) "
            "ORDER BY entity_type,entity_id,revision",
            (self.brain.company, dimension, entity_type, entity_type, entity_id, entity_id))
        return [dict(row) for row in rows]

    def dependency_inspect(self, actor, event_id):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        event = self.brain.db.one(
            "SELECT event_id,state,company FROM workflow_inbox WHERE event_id=?", (event_id,))
        if event is None or event["company"] != self.brain.company:
            raise ValueError("unknown event in this company")
        dependencies = self.brain.db.all(
            "SELECT d.dependency_id,d.required_state,e.state FROM event_dependencies d "
            "JOIN workflow_inbox e ON e.event_id=d.dependency_id "
            "WHERE d.event_id=? AND d.company=? ORDER BY d.dependency_id",
            (event_id, self.brain.company))
        dependents = self.brain.db.all(
            "SELECT d.event_id,d.required_state,e.state FROM event_dependencies d "
            "JOIN workflow_inbox e ON e.event_id=d.event_id "
            "WHERE d.dependency_id=? AND d.company=? ORDER BY d.event_id",
            (event_id, self.brain.company))
        return {"event_id": event_id, "state": event["state"],
                "dependencies": [dict(row) for row in dependencies],
                "dependents": [dict(row) for row in dependents]}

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
            if row["attempts"] >= row["max_attempts"]:
                raise ValueError("event retry limit exhausted")
            if row["predecessor_id"]:
                parent = conn.execute("SELECT state,company FROM workflow_inbox WHERE event_id=?",
                                      (row["predecessor_id"],)).fetchone()
                if parent is None or parent["company"] != self.brain.company or parent["state"] != "COMPLETED":
                    raise ValueError("causal predecessor must be completed before retry")
            invalid_dependency = conn.execute(
                "SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=? "
                "AND (d.company!=? OR dep.event_id IS NULL OR dep.company!=d.company) LIMIT 1",
                (event_id, self.brain.company)).fetchone()
            if invalid_dependency:
                raise ValueError("explicit dependency reference is missing or cross-company")
            terminal_mismatch = conn.execute(
                "SELECT 1 FROM event_dependencies d JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=? AND d.company=? "
                "AND dep.state IN ('COMPLETED','FAILED','CANCELLED') "
                "AND dep.state!=d.required_state LIMIT 1",
                (event_id, self.brain.company)).fetchone()
            if terminal_mismatch:
                raise ValueError("a terminal explicit dependency cannot satisfy the required state")
            unsatisfied_dependency = conn.execute(
                "SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                "ON dep.event_id=d.dependency_id WHERE d.event_id=? AND d.company=? "
                "AND (dep.event_id IS NULL OR dep.company!=d.company OR dep.state!=d.required_state) LIMIT 1",
                (event_id, self.brain.company)).fetchone()
            conn.execute("UPDATE workflow_inbox SET state=?,receipt=NULL,reason=?,"
                         "worker_id=NULL,attempt_id=NULL,lease_token=NULL,lease_expires_at=NULL WHERE event_id=?",
                         ("WAITING_FOR_DEPENDENCY" if unsatisfied_dependency else "QUEUED",
                          "DEPENDENCY_NOT_SATISFIED" if unsatisfied_dependency else None, event_id))
            # A retried prerequisite is no longer terminal; dependent events
            # blocked solely by its prior terminal mismatch must wait again.
            conn.execute("UPDATE workflow_inbox SET state='WAITING_FOR_DEPENDENCY',"
                         "reason='DEPENDENCY_NOT_SATISFIED' WHERE state='BLOCKED' "
                         "AND reason='DEPENDENCY_TERMINAL_MISMATCH' AND event_id IN "
                         "(SELECT event_id FROM event_dependencies WHERE dependency_id=? "
                         "AND company=workflow_inbox.company)",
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
            self._resolve_dependents(conn, event_id)
            self._resolve_causal_dependents(conn, event_id)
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
