"""Exercise the public D11 management effectiveness CLI in fresh processes."""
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
        principals = Path(directory, "principals.json")
        principals.write_text(json.dumps({name: {"role": name, "company": "A",
            "token_sha256": sha256(token.encode()).hexdigest()} for name, token in tokens.items()}))
        principals.chmod(0o600)
        deployment = Path(directory, "deployment.json")
        deployment.write_text('{"company":"A"}')
        deployment.chmod(0o600)

        def call(operation, data=None, *, allow=True, initialize=False):
            flags = ["--initialize"] if initialize else []
            process = subprocess.run(
                [sys.executable, "-m", "rc3.independent", "--directory", directory,
                 "--actor", "auditor", *flags],
                input=json.dumps({"contract": "brain.cli/v1", "operation": operation, "input": data or {}}),
                cwd=runtime, capture_output=True, text=True, timeout=15,
                env={**os.environ, "SEZAR_BRAIN_TOKEN": tokens["auditor"]})
            response = json.loads(process.stdout)
            assert response["ok"] is allow, response
            assert process.returncode == (0 if allow else 1), response
            return response.get("result")

        assert call("health", initialize=True)["schema"] == 13
        first_input = {"company": "A", "period_start": "2026-11-01", "period_end": "2026-11-30",
                       "as_of": "2026-12-01", "request_id": "D11-CLI-1"}
        first = call("management_effectiveness", first_input)
        assert first["contract"] == "ManagementEffectiveness/v1"
        assert first["result"]["counts"]["assigned"] == 0
        assert call("management_effectiveness", first_input)["id"] == first["id"]
        assert call("management_effectiveness_read", {"version": first["id"]})["id"] == first["id"]
        assert call("management_effectiveness_replay", {"version": first["id"]})["reproduced"]
        assert call("management_accountability", {"version": first["id"], "dimension": "owner"})["groups"] == {}

        second = call("management_effectiveness", {
            "company": "A", "period_start": "2026-12-01", "period_end": "2026-12-31",
            "as_of": "2027-01-01", "request_id": "D11-CLI-2"})
        comparison = call("management_period_compare", {
            "company": "A", "first_version": first["id"], "second_version": second["id"]})
        assert comparison["compatible_scope"] and comparison["counts_delta"]["assigned"] == 0
        call("management_effectiveness", {**first_input, "company": "B"}, allow=False)
        call("management_effectiveness", {**first_input, "department": "finance"}, allow=False)
        print("PASS D11 public CLI: schema migration, evaluate, idempotency, read, replay, accountability, period comparison, tenant scope")


if __name__ == "__main__":
    verify()
