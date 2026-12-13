"""Reproduce learning A–E exclusively through the installed Brain CLI."""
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
        roles = ("operator", "reviewer", "auditor")
        tokens = {role: secrets.token_urlsafe(48) for role in roles}
        config = Path(directory, "principals.json")
        config.write_text(json.dumps({
            role: {"role": role, "token_sha256": sha256(tokens[role].encode()).hexdigest()}
            for role in roles
        }))
        config.chmod(0o600)

        def call(actor, operation, params=None, initialize=False, strict=True, rejection=False):
            command = [sys.executable, "-m", "rc3.independent", "--directory", directory,
                       "--actor", actor]
            if strict:
                command.append("--require-closed-case")
            if initialize:
                command.append("--initialize")
            response = subprocess.run(command, cwd=runtime, check=not rejection, text=True,
                                       input=json.dumps({"contract": "brain.cli/v1",
                                                         "operation": operation,
                                                         "input": params or {}}),
                                       capture_output=True, env={**os.environ,
                                                                  "SEZAR_BRAIN_TOKEN": tokens[actor]})
            body = json.loads(response.stdout)
            if rejection:
                assert response.returncode == 1 and body.get("error") == "PermissionError"
                return body
            return body["result"]

        def ingest(kind, row):
            return call("operator", "ingest", {"kind": kind, "source": "synthetic fixture",
                        "rows": [row], "mapping": {k: k for k in row},
                        "as_of": "2026-12-12"})["records"][0]["id"]

        assert call("auditor", "health", initialize=True)["database"] == "ok"
        sample = {"company": "C1", "product": "P1", "day": "2026-12-01", "on_hand": 25,
                  "average_daily_demand": 10, "demand_sd_daily": 2, "lead_time_days": 2}
        first = ingest("inventory", sample)
        control = ingest("inventory", {**sample, "product": "P2", "on_hand": 100})
        before = call("operator", "recommend", {"evidence_id": first})
        outcome = ingest("outcome", {"company": "C1", "product": "P1", "day": "2026-12-09",
                                     "expected": 10, "actual": 8})
        draft = {
            "decision_id": before["decision_id"], "observed_id": outcome,
            "policy": {"service_level_z": "2", "review_period_days": "1"},
            "checks": [{"evidence_id": first, "candidate": "REPLENISH"},
                       {"evidence_id": control, "candidate": "HOLD"}],
        }
        legacy = call("operator", "propose", draft, strict=False)["version"]
        for step in ("review", "approve", "publish"):
            call("reviewer", "learning", {"version": legacy, "action": step}, strict=False)
        case = call("operator", "case_create", {
            "decision_id": before["decision_id"], "owner": "operator", "department": "Supply",
            "due_day": "2026-12-08", "target": "10", "objective": "MINIMUM",
        })["case_id"]
        for actor, action, payload in (("reviewer", "approve", {}),
                                       ("operator", "measure", {"outcome_id": outcome}),
                                       ("reviewer", "close", {})):
            call(actor, "case_change", {"case_id": case, "action": action, **payload})
        call("reviewer", "learning", {"version": legacy, "action": "adopt"},
             strict=False, rejection=True)
        version = call("operator", "propose", {**draft, "case_id": case})["version"]
        for step in ("review", "approve", "publish"):
            call("reviewer", "learning", {"version": version, "action": step})
        adopted = call("reviewer", "learning", {"version": version, "action": "adopt"})
        after = call("operator", "recommend", {"evidence_id": first})
        control_result = call("operator", "recommend", {"evidence_id": control})
        replay = call("auditor", "replay", {"decision_id": before["decision_id"]})
        explanation = call("auditor", "explain", {"decision_id": after["decision_id"]})
        monitoring = call("auditor", "monitor", {"version": version})
        call("reviewer", "learning", {"version": version, "action": "rollback"})
        restored = call("operator", "recommend", {"evidence_id": first})
        assert adopted["regression"]["passed"] and monitoring["active"]
        assert before["trace"]["recommended"] == "HOLD"
        assert after["trace"]["recommended"] == "REPLENISH"
        assert control_result["trace"]["recommended"] == "HOLD"
        assert replay == before["trace"] and restored["checksum"] == before["checksum"]
        assert explanation["policy_version"] == version
        return {"case_id": case, "closed_case_required": True, "unlinked_legacy_adoption_refused": True, "baseline": before["trace"]["recommended"],
                "after": after["trace"]["recommended"], "approved_version": version,
                "control": control_result["trace"]["recommended"],
                "candidate_engine_executed": adopted["regression"],
                "rollback": restored["trace"]["recommended"],
                "historical_trace_matches": True, "rollback_digest_matches": True,
                "before_point": before["trace"]["calculation"]["reorder_point"],
                "after_point": after["trace"]["calculation"]["reorder_point"]}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
