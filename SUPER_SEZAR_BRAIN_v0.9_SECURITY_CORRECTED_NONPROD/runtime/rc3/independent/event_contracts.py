"""Versioned typed event envelope contracts for the durable Brain inbox."""
from .data import fingerprint

EVENTS = {
    "ForecastRequested": ("operator", {"evidence_ids", "window", "horizon"}, {"model", "kind"}),
    "CaseSubmitted": ("operator", {"decision_id", "owner", "department", "due_day", "objective", "target"}, set()),
    "PolicyConflictDetected": ("reviewer", {"conflict_id"}, {"reason"}),
    "DataRequired": ("operator", {"requirement_id", "entity_type", "entity_id", "evidence_kind"}, {"details"}),
    "DataArrived": ("operator", {"requirement_id", "evidence_id", "evidence_kind"}, set()),
    "ContextVersionChanged": ("reviewer", {"dimension", "revision"}, {"entity_type", "entity_id", "reason"}),
    "DependencyChanged": ("reviewer", {"dependency_id", "status", "dependent_event_id"}, {"reason"}),
    "OutcomeRecorded": ("operator", {"decision_id", "case_id", "outcome_id"}, set()),
    "DecisionDrafted": ("operator", {"workflow_id", "expected_revision", "evidence_id", "kind"}, set()),
    "DecisionEvaluated": ("operator", {"workflow_id", "expected_revision"}, set()),
    "DecisionRecommended": ("operator", {"workflow_id", "expected_revision"}, set()),
    "DecisionApproved": ("reviewer", {"workflow_id", "expected_revision"}, set()),
    "DecisionRejected": ("reviewer", {"workflow_id", "expected_revision"}, {"reason"}),
    "DecisionExecuted": ("operator", {"workflow_id", "expected_revision", "execution_ref"}, {"execution_evidence_id"}),
    "DecisionOutcomeMeasured": ("reviewer", {"workflow_id", "expected_revision", "case_id"}, set()),
    "DecisionSuperseded": ("reviewer", {"workflow_id", "expected_revision", "replacement_id"}, set()),
    "EvidenceConflictDetected": ("reviewer", {"conflict_id"}, {"reason"}),
}
COMMON = {"event_id", "event_type", "schema_version", "company_id", "actor_id",
          "idempotency_key", "correlation_id", "causation_id", "entity_type",
          "entity_id", "entity_revision", "priority", "occurred_at", "received_at", "payload"}

def validate_envelope(envelope, company, actor, role):
    if not isinstance(envelope, dict) or set(envelope) - COMMON:
        raise ValueError("invalid event envelope fields")
    required = {"event_id", "event_type", "schema_version", "company_id",
                "actor_id", "idempotency_key", "payload"}
    if not required.issubset(envelope):
        raise ValueError("event envelope is missing required fields")
    for key in ("event_id", "event_type", "company_id", "actor_id", "idempotency_key"):
        value = envelope[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ValueError("invalid event envelope identifier")
    if envelope["event_type"] not in EVENTS:
        raise ValueError("unsupported event type")
    if type(envelope["schema_version"]) is not int or envelope["schema_version"] != 1:
        raise ValueError("unsupported event schema version")
    if envelope["company_id"] != company:
        raise PermissionError("company boundary")
    if envelope["actor_id"] != actor:
        raise PermissionError("event actor must match authenticated principal")
    required_role, payload_required, payload_optional = EVENTS[envelope["event_type"]]
    if role != required_role and role != "auditor":
        raise PermissionError("event actor role is not permitted")
    payload = envelope["payload"]
    if not isinstance(payload, dict) or not payload_required.issubset(payload) or set(payload) - payload_required - payload_optional:
        raise ValueError("event payload does not match its registered contract")
    if "priority" in envelope and (type(envelope["priority"]) is not int or not 0 <= envelope["priority"] <= 9):
        raise ValueError("invalid event priority")
    if "entity_revision" in envelope and (type(envelope["entity_revision"]) is not int or envelope["entity_revision"] < 0):
        raise ValueError("invalid entity revision")
    return fingerprint(envelope)
