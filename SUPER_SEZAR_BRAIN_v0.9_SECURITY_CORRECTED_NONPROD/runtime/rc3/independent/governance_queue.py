"""Durable, company-bound commands spanning management issue and execution stages."""
import json
import sqlite3

from .data import fingerprint, stable
from .management import Management, STEPS
from .execution_adapter import ExecutionOutbox


class GovernanceQueue:
    def __init__(self, brain):
        self.brain = brain

    def _company(self):
        if not self.brain.company:
            raise PermissionError("general lifecycle requires a company-bound deployment")
        return self.brain.company

    def _submit(self, actor, event):
        self.brain.require(actor, STEPS[event["action"]][2])
        return [self._company(), actor, event]

    @staticmethod
    def _read(conn, identifier):
        return conn.execute("SELECT * FROM governance_events WHERE id=?", (identifier,)).fetchone()

    @staticmethod
    def _record(row):
        return {"contract": "GovernanceEvent/v1", "event_id": row["id"], "issue_id": row["issue_id"],
                "sequence": row["sequence"], "state": row["state"], "attempts": row["attempts"],
                "reason": row["reason"], "result": json.loads(row["result"]) if row["result"] else None}

    def enqueue(self, actor, event_id, issue_id, action, expected_revision, payload=None, predecessor_id=None):
        identifiers = (event_id, issue_id) if predecessor_id is None else (event_id, issue_id, predecessor_id)
        if any(not isinstance(v, str) or not v.strip() or len(v) > 128 for v in identifiers):
            raise ValueError("invalid event/issue identifiers")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("invalid expected revision")
        if not isinstance(action, str) or action not in STEPS:
            raise ValueError("unknown management action")
        if payload is None:
            payload = {}
        if not isinstance(payload, dict) or len(stable(payload).encode()) > 200_000:
            raise ValueError("invalid event payload")
        event = {"event_id": event_id, "issue_id": issue_id, "action": action,
                 "expected_revision": expected_revision, "payload": payload, "predecessor_id": predecessor_id}
        digest = fingerprint(self._submit(actor, event))
        with self.brain.db.transaction() as conn:
            existing = self._read(conn, event_id)
            if existing:
                if existing["digest"] != digest:
                    raise ValueError("event identifier already used")
                return self._record(existing)
            if predecessor_id is not None:
                previous = self._read(conn, predecessor_id)
                if previous is None or previous["company"] != self._company() or previous["issue_id"] != issue_id:
                    raise ValueError("invalid predecessor for this issue")
            conn.execute("INSERT INTO governance_events"
                         "(id,company,issue_id,actor,action,expected_revision,predecessor_id,digest,payload,state)"
                         " VALUES (?,?,?,?,?,?,?,?,?,'QUEUED')",
                         (event_id, self._company(), issue_id, actor, action, expected_revision,
                          predecessor_id, digest, stable(payload)))
            self.brain.event(conn, actor, "management_enqueue", issue_id, {"event_id": event_id, "action": action})
            return self._record(self._read(conn, event_id))

    def step(self, actor):
        self.brain.require(actor, "auditor")
        outbox = ExecutionOutbox(self.brain)
        # Recover already committed delivery intents before processing new work.
        recovered = outbox.drain(actor, limit=20)
        with self.brain.db.transaction() as conn:
            row = conn.execute(
                "SELECT e.*, p.state AS prior_state FROM governance_events e"
                " LEFT JOIN governance_events p ON e.predecessor_id=p.id"
                " WHERE e.company=? AND e.state IN ('QUEUED','RETRY')"
                " AND (e.predecessor_id IS NULL OR p.state IN ('COMPLETED','DEAD','BLOCKED'))"
                " ORDER BY (e.state='RETRY'),e.sequence LIMIT 1", (self._company(),)).fetchone()
            if row is None:
                record = {"state": "IDLE"}
            else:
                result = None
                reason = None
                attempts = row["attempts"] + 1
                if row["predecessor_id"] is not None and row["prior_state"] != "COMPLETED":
                    state, reason = "BLOCKED", "predecessor did not complete"
                else:
                    state, reason, result = self._process(conn, row, attempts)
                conn.execute("UPDATE governance_events SET state=?,attempts=?,result=?,reason=? WHERE id=?",
                             (state, attempts, stable(result) if result is not None else None, reason, row["id"]))
                self.brain.event(conn, actor, "management_step", row["issue_id"],
                                 {"event_id": row["id"], "state": state, "attempts": attempts})
                record = self._record(self._read(conn, row["id"]))
        if row is not None and row["action"] == "dispatch" and record["state"] == "COMPLETED":
            artifact = (record.get("result") or {}).get("artifact") or {}
            request_id = artifact.get("id")
            if request_id:
                record["outbox_delivery"] = outbox.drain(actor, request_id=request_id, limit=1)
        elif recovered["count"]:
            record["outbox_recovery"] = recovered
        return record

    def _process(self, conn, row, attempts):
        event = {"event_id": row["id"], "issue_id": row["issue_id"], "action": row["action"],
                 "expected_revision": row["expected_revision"], "payload": json.loads(row["payload"]),
                 "predecessor_id": row["predecessor_id"]}
        if fingerprint([row["company"], row["actor"], event]) != row["digest"]:
            return "DEAD", "event integrity check failed", None
        conn.execute("SAVEPOINT management_work")
        try:
            result = Management(self.brain).apply(conn, row["actor"], row["issue_id"],
                                                  row["action"], row["expected_revision"], event["payload"])
        except PermissionError as exc:
            conn.execute("ROLLBACK TO management_work")
            return "DEAD", str(exc), None
        except OSError as exc:
            conn.execute("ROLLBACK TO management_work")
            if row["action"] == "dispatch":
                return ("RETRY" if attempts < 3 else "DEAD"), type(exc).__name__, None
            return "DEAD", type(exc).__name__, None
        except (ValueError, TypeError, AttributeError, KeyError, sqlite3.IntegrityError) as exc:
            conn.execute("ROLLBACK TO management_work")
            return "DEAD", str(exc), None
        finally:
            conn.execute("RELEASE management_work")
        return "COMPLETED", None, result
