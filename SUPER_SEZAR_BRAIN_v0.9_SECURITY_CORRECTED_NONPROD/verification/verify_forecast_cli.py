"""Replay the independent forecast commands against a deterministic temporary fixture."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from governed_cli import governed_cli_call


def verify():
    runtime = Path(__file__).resolve().parents[1] / "runtime"
    with tempfile.TemporaryDirectory() as directory:
        roles = {"operator": "operator", "reviewer": "reviewer",
                 "auditor": "auditor", "auditor2": "auditor"}
        tokens = {actor: secrets.token_urlsafe(48) for actor in roles}
        config = Path(directory, "principals.json")
        config.write_text(json.dumps({actor: {"role": roles[actor], "company": "C",
                                      "token_sha256": sha256(token.encode()).hexdigest()}
                                      for actor, token in tokens.items()}))
        config.chmod(0o600)
        deployment = Path(directory, "deployment.json")
        deployment.write_text('{"company":"C"}')
        deployment.chmod(0o600)

        def call(actor, operation, payload, *flags):
            result = governed_cli_call(runtime, directory, tokens, roles, actor, operation,
                                       payload, flags=flags)
            assert result.get("ok") is True, result
            return result["result"]

        assert call("auditor", "health", {}, "--initialize")["schema"] == 16
        rows = [{"company": "C", "product": "A", "day": f"2026-12-0{day}", "units": units}
                for day, units in enumerate(("2", "4", "6", "8", "0"), 1)]
        intake = call("operator", "ingest", {"kind": "demand_actual", "source": "synthetic",
                      "rows": rows, "mapping": {key: key for key in rows[0]}, "as_of": "2026-12-12"})
        ids = [row["id"] for row in intake["records"]]
        options = {"evidence_ids": ids[:3], "window": 2, "horizon": 2}
        created = call("operator", "forecast_create", options)
        repeat = call("operator", "forecast_create", {**options, "evidence_ids": ids[2::-1]})
        assert repeat == created
        scored = call("auditor", "forecast_score", {"version": created["version"], "evidence_ids": ids[3:]})
        assert created["backtest"]["mae"] == "3"
        assert scored["metrics"]["mae"] == "4" and scored["metrics"]["mape_count"] == 1
        return {"fixture": "synthetic", "forecast": created, "actual_comparison": scored,
                "same_version_on_reordered_evidence": repeat["version"] == created["version"]}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
