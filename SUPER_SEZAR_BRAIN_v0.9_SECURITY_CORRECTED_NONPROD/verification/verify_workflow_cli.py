"""Run the managed decision lifecycle through fresh CLI processes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile


def verify():
    runtime = Path(__file__).resolve().parents[1] / "runtime"
    with tempfile.TemporaryDirectory() as directory:
        tokens = {name: secrets.token_urlsafe(48) for name in ("operator", "reviewer", "auditor")}
        config = Path(directory, "principals.json")
        config.write_text(json.dumps({name: {"role": name, "company": "A",
            "token_sha256": sha256(token.encode()).hexdigest()} for name, token in tokens.items()}))
        config.chmod(0o600)
        settings = Path(directory, "deployment.json")
        settings.write_text('{"company":"A"}')
        settings.chmod(0o600)

        def call(actor, operation, data=None, *, initialize=False, allow=True):
            flags = ["--initialize"] if initialize else []
            result = subprocess.run(
                [sys.executable, "-m", "rc3.independent", "--directory", directory,
                 "--actor", actor, "--require-closed-case", *flags],
                input=json.dumps({"contract": "brain.cli/v1", "operation": operation, "input": data or {}}),
                cwd=runtime, capture_output=True, text=True, timeout=10,
                env={**os.environ, "SEZAR_BRAIN_TOKEN": tokens[actor]})
            response = json.loads(result.stdout)
            assert response["ok"] == allow and result.returncode == (0 if allow else 1), response
            return response.get("result")

        def ingest(kind, fields):
            return call("operator", "ingest", {"kind": kind, "source": "representative fixture",
                        "rows": [fields], "mapping": {key: key for key in fields},
                        "as_of": "2026-12-12"})["records"][0]["id"]

        def event(action, revision, actor="operator", payload=None, allow=True):
            return call(actor, "workflow_event", {"workflow_id": "D-1", "event_id": action,
                        "action": action, "expected_revision": revision, "payload": payload}, allow=allow)

        assert call("auditor", "health", initialize=True)["schema"] == 12
        evidence = ingest("inventory", {"company": "A", "product": "P", "day": "2026-12-01",
                          "on_hand": "12", "average_daily_demand": "5",
                          "demand_sd_daily": "1", "lead_time_days": "3"})

        def objective(horizon):
            return {"unit": "index points", "horizon": horizon, "direction": "maximize",
                    "reference": "0", "scale": "1", "weight": "1", "priority": 0,
                    "minimum": None, "maximum": None}

        def alternative(**effects):
            return {"effects": effects, "evidence_ids": [evidence], "assumptions": ["CLI regression fixture"]}

        single = call("operator", "strategic_evaluate", {
            "company": "A", "strategy": {"annual": objective("2027")},
            "alternatives": {"A": alternative(annual="1"), "B": alternative(annual="2")}})
        single_explanation = call("operator", "strategic_explain", {"version": single["version"]})
        assert single_explanation["recommendation"] == "B"
        assert single_explanation["cross_horizon_precedence_policy"] == "NOT_APPLICABLE_SINGLE_HORIZON"
        assert {item["alternative"]: item["rank"] for item in single_explanation["alternatives"]} == {"A": 2, "B": 1}
        historical = call("operator", "intelligence_snapshot", {"version": single["version"]})
        assert historical["version"] == single["version"]

        multi = call("operator", "strategic_evaluate", {
            "company": "A", "strategy": {
                "annual": objective("2027"), "long_term": objective("2030")},
            "alternatives": {
                "A": alternative(annual="2", long_term="80"),
                "B": alternative(annual="1", long_term="120")}})
        multi_explanation = call("operator", "strategic_explain", {"version": multi["version"]})
        assert multi_explanation["recommendation"] is None
        assert multi_explanation["recommendations_by_horizon"] == {"2027": "A", "2030": "B"}
        assert multi_explanation["cross_horizon_precedence_policy"] == "NONE_APPROVED"
        assert "No approved cross-horizon precedence policy exists" in multi_explanation["cross_horizon_precedence_explanation"]
        assert all(item["rank"] is None for item in multi_explanation["alternatives"])
        assert multi_explanation["alternatives"][0]["ranks_by_horizon"] == {"2027": 1, "2030": 2}
        queued = call("operator", "event_submit", {
            "event_id": "Q-1", "workflow_id": "Q-1", "action": "draft",
            "expected_revision": 0, "payload": {"kind": "inventory", "evidence_id": evidence}})
        assert queued["state"] == "QUEUED"
        assert call("operator", "event_status", {"event_id": "Q-1"})["event_id"] == "Q-1"
        processed = call("auditor", "event_process")
        assert processed["event_id"] == "Q-1" and processed["state"] == "COMPLETED"
        replayed = call("operator", "event_replay", {"event_id": "Q-1"})
        assert replayed["replayed"] is True and replayed["receipt"]["state"] == "DRAFT"
        assert call("auditor", "event_history", {"workflow_id": "Q-1"})[0]["event_id"] == "Q-1"
        call("operator", "event_submit", {
            "event_id": "Q-2", "workflow_id": "Q-2", "action": "draft",
            "expected_revision": 0, "payload": {"kind": "inventory", "evidence_id": evidence}})
        assert call("auditor", "event_cancel", {"event_id": "Q-2"})["state"] == "CANCELLED"
        assert call("auditor", "pending_intelligence") == []

        typed = {
            "event_id": "CLI-DATA-1", "event_type": "DataRequired", "schema_version": 1,
            "company_id": "A", "actor_id": "operator", "idempotency_key": "CLI-DATA-KEY",
            "correlation_id": "CLI-DATA-CORR", "causation_id": None,
            "entity_type": "product", "entity_id": "P-CLI", "entity_revision": 1,
            "priority": 1, "occurred_at": "2026-12-13T10:00:00Z",
            "received_at": "2026-12-13T10:00:01Z",
            "payload": {"requirement_id": "CLI-REQ-1", "entity_type": "product",
                        "entity_id": "P-CLI", "evidence_kind": "demand_actual", "details": {}}
        }
        assert call("operator", "event_submit", {"envelope": typed})["state"] == "QUEUED"
        claim = call("auditor", "event_worker_claim", {"worker_id": "cli-worker", "lease_seconds": 30})
        assert claim["state"] == "CLAIMED" and claim["event_id"] == "CLI-DATA-1"
        processed = call("auditor", "event_worker_process", {
            "event_id": claim["event_id"], "worker_id": claim["worker_id"],
            "lease_token": claim["lease_token"]})
        assert processed["state"] == "COMPLETED"
        assert call("auditor", "event_worker_recover")["count"] == 0
        assert call("auditor", "context_revision", {"dimension": "pricing"}) == []
        assert call("auditor", "dependency_inspect", {"event_id": "CLI-DATA-1"})["dependencies"] == []

        event("draft", 0, payload={"kind": "inventory", "evidence_id": evidence})
        event("evaluate", 1)
        recommendation = event("recommend", 2)
        execution = {"execution_ref": "FIXTURE-ORDER-1"}
        event("record_execution", 3, payload=execution, allow=False)
        event("approve", 3, "reviewer")
        case = call("operator", "case_create", {"decision_id": recommendation["decision_id"],
                    "owner": "operator", "department": "operations", "due_day": "2026-12-11",
                    "objective": "MINIMUM", "target": "10"})["case_id"]
        call("reviewer", "case_change", {"case_id": case, "action": "approve"})
        assert event("record_execution", 4, payload=execution) == event("record_execution", 4, payload=execution)
        outcome = ingest("outcome", {"company": "A", "product": "P", "day": "2026-12-10",
                                    "expected": "10", "actual": "12"})
        call("operator", "case_change", {"case_id": case, "action": "measure", "outcome_id": outcome})
        call("reviewer", "case_change", {"case_id": case, "action": "close"})
        assert event("evaluate_outcome", 5, "reviewer", {"case_id": case})["state"] == "OUTCOME_EVALUATED"
        learning = {"decision_id": recommendation["decision_id"], "observed_id": outcome,
                    "case_id": case, "policy": {"service_level_z": "0", "review_period_days": "1"},
                    "checks": [{"evidence_id": evidence, "candidate": "REPLENISH"}]}
        assert call("operator", "propose", learning)["version"]
        return {"status": "PASSED", "fixture": "representative", "revision": 6,
                "premature_execution_denied": True, "duplicate_event_idempotent": True,
                "linked_learning_proposal_created": True}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
