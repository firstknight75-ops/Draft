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

        assert call("auditor", "health", initialize=True)["schema"] == 10
        evidence = ingest("inventory", {"company": "A", "product": "P", "day": "2026-12-01",
                          "on_hand": "12", "average_daily_demand": "5",
                          "demand_sd_daily": "1", "lead_time_days": "3"})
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
