"""Transactional decision lifecycle with actor-scoped idempotent events."""
import json

from .authority import require_authority
from .data import entity_fields, fingerprint, stable
from .engine import DECISIONS
from .operations import Cases
from .interests import DecisionInterests

TRANSITIONS = {
    "evaluate": ("DRAFT", "EVALUATED", "operator"),
    "recommend": ("EVALUATED", "RECOMMENDED", "operator"),
    "approve": ("RECOMMENDED", "APPROVED", "reviewer"),
    "reject": ("RECOMMENDED", "REJECTED", "reviewer"),
    "record_execution": ("APPROVED", "EXECUTED", "operator"),
    "evaluate_outcome": ("EXECUTED", "OUTCOME_EVALUATED", "reviewer"),
}
INPUT_FIELDS = {
    "draft": {"evidence_id", "kind"},
    "record_execution": {"execution_ref"},
    "evaluate_outcome": {"case_id"},
    "supersede": {"replacement_id"},
}


class DecisionWorkflow:
    def __init__(self, brain):
        self.brain = brain

    def apply(self, actor, event_id, workflow_id, expected_revision, action, payload=None):
        with self.brain.db.transaction() as connection:
            return self.apply_event(connection, actor, event_id, workflow_id, expected_revision, action, payload)

    def apply_event(self, connection, actor, event_id, workflow_id, expected_revision, action, payload=None):
        for identifier in (event_id, workflow_id):
            if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 128:
                raise ValueError("expected a bounded, nonblank event and workflow identifier")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("expected a nonnegative integer revision")
        if action not in TRANSITIONS and action not in ("draft", "supersede"):
            raise ValueError("unknown workflow action")
        role = {"draft": "operator", "supersede": "reviewer"}.get(action)
        self.brain.require(actor, role or TRANSITIONS[action][2])
        data = {} if payload is None else payload
        valid_fields = INPUT_FIELDS.get(action, set())
        if action == "record_execution" and isinstance(data, dict) and "execution_evidence_id" in data:
            valid_fields = valid_fields | {"execution_evidence_id"}
        if not isinstance(data, dict) or data.keys() != valid_fields:
            raise ValueError("unexpected event fields")
        if any(not isinstance(value, str) or not value.strip() or len(value) > 512 for value in data.values()):
            raise ValueError("invalid event field value")
        digest = fingerprint([actor, workflow_id, expected_revision, action, data])
        saved = connection.execute("SELECT * FROM decision_workflow_events WHERE id=?", (event_id,)).fetchone()
        if saved is not None:
            if saved["fingerprint"] != digest:
                raise ValueError("event identifier already used for a different request")
            return json.loads(saved["receipt"])
        item = connection.execute("SELECT * FROM decision_workflows WHERE id=?", (workflow_id,)).fetchone()
        if (item["revision"] if item is not None else 0) != expected_revision:
            raise ValueError("stale workflow revision")
        if self.brain.require_interest_declaration and action in ("approve", "reject", "supersede", "evaluate_outcome"):
            if item is None or not item["decision_id"]:
                raise ValueError("decision required for interest screening")
            decision = connection.execute("SELECT checksum,trace FROM decisions WHERE id=?",
                                          (item["decision_id"],)).fetchone()
            if decision is None:
                raise ValueError("decision integrity record missing")
            trace = json.loads(decision["trace"])
            if fingerprint(trace) != decision["checksum"]:
                raise ValueError("decision integrity check failed")
            company = trace.get("company") or trace.get("evidence", {}).get("data", {}).get("company")
            DecisionInterests(self.brain).require_unconflicted(
                connection, actor, item["decision_id"], decision["checksum"], company)
        if action == "draft":
            if item is not None or data["kind"] not in DECISIONS:
                raise ValueError("invalid new workflow")
            evidence = self.brain.evidence(connection, data["evidence_id"], data["kind"])
            self.brain.check_company(evidence["data"]["company"])
            require_authority(self.brain, connection, evidence, data["kind"])
            connection.execute(
                "INSERT INTO decision_workflows(id,owner,evidence_id,kind,state,revision)"
                " VALUES (?,?,?,?,'DRAFT',1)",
                (workflow_id, actor, data["evidence_id"], data["kind"]))
        else:
            if item is None:
                raise ValueError("unknown workflow")
            self._advance(connection, actor, item, action, data)
        receipt = dict(connection.execute("SELECT * FROM decision_workflows WHERE id=?", (workflow_id,)).fetchone())
        connection.execute("INSERT INTO decision_workflow_events VALUES (?,?,?,?,?)",
                           (event_id, workflow_id, receipt["revision"], digest, stable(receipt)))
        self.brain.event(connection, actor, "workflow_" + action, workflow_id,
                         {"event_id": event_id, "revision": receipt["revision"], "state": receipt["state"]})
        return receipt

    def _advance(self, connection, actor, item, action, data):
        values = dict(item)
        if action == "supersede":
            target = "SUPERSEDED"
            replacement = connection.execute("SELECT * FROM decision_workflows WHERE id=?",
                                             (data["replacement_id"],)).fetchone()
            if (item["state"] not in ("RECOMMENDED", "APPROVED") or replacement is None
                    or replacement["id"] == item["id"] or replacement["state"] != "APPROVED"
                    or replacement["kind"] != item["kind"]):
                raise ValueError("approved replacement required")
            old = self.brain.evidence(connection, item["evidence_id"], item["kind"], historical=True)["data"]
            new = self.brain.evidence(connection, replacement["evidence_id"], item["kind"])["data"]
            if any(old[key] != new[key] for key in entity_fields(item["kind"]) if key != "day"):
                raise ValueError("replacement must concern the same entity")
            self._require_current(connection, replacement)
            values["replacement_id"] = replacement["id"]
        else:
            current, target, role = TRANSITIONS[action]
            if item["state"] != current:
                raise ValueError("transition is not valid from the current state")
            if (role == "operator") != (actor == item["owner"]):
                raise PermissionError("transition requires the owner or a separate reviewer")
            if action == "evaluate":
                decision = self.brain._record_decision(connection, actor, item["evidence_id"], item["kind"])
                values["decision_id"] = decision["decision_id"]
            if action in ("recommend", "approve", "record_execution"):
                self._require_current(connection, item)
            if action == "record_execution":
                signed = data.get("execution_evidence_id")
                if self.brain.require_signed_evidence and not signed:
                    raise PermissionError("signed execution evidence is required")
                if signed:
                    record = self.brain.evidence(connection, signed, "execution_receipt")
                    require_authority(self.brain, connection, record, "execution_receipt", mandatory=True)
                    execution = record["data"]
                    checksum = connection.execute("SELECT checksum FROM decisions WHERE id=?",
                                                  (item["decision_id"],)).fetchone()["checksum"]
                    source = self.brain.evidence(connection, item["evidence_id"], item["kind"])["data"]
                    if (execution["decision_checksum"] != checksum or execution["company"] != source["company"]
                            or execution["execution_ref"] != data["execution_ref"] or execution["day"] < source["day"]):
                        raise ValueError("execution evidence does not bind to this decision")
                    connection.execute("UPDATE decision_workflows SET execution_evidence_id=? WHERE id=?",
                                       (signed, item["id"]))
                values["execution_ref"] = data["execution_ref"]
            if action == "evaluate_outcome":
                case = connection.execute("SELECT * FROM management_cases WHERE id=?", (data["case_id"],)).fetchone()
                if case is None or case["state"] != "CLOSED" or case["decision_id"] != item["decision_id"]:
                    raise ValueError("closed and measured case for this decision required")
                Cases(self.brain)._outcome(connection, case, case["outcome_id"], verify_authority=True)
                values["case_id"] = case["id"]
        values["state"] = target
        connection.execute(
            "UPDATE decision_workflows SET state=:state, revision=revision+1, decision_id=:decision_id,"
            " execution_ref=:execution_ref, case_id=:case_id, replacement_id=:replacement_id WHERE id=:id",
            values)

    def _require_current(self, connection, item):
        original = connection.execute("SELECT checksum FROM decisions WHERE id=?",
                                      (item["decision_id"],)).fetchone()
        trace = self.brain._current_trace(connection, item["evidence_id"], item["kind"])
        if original is None or original["checksum"] != fingerprint(trace):
            raise ValueError("decision evaluation is stale")
