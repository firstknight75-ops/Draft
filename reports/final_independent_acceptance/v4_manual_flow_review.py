#!/usr/bin/env python3
"""Reviewer-side independent reproduction of the V4 upgrade manual flow.

Mirrors the flow of the packaged `verification/verify_v4_upgrade.py` but with
current-runtime expectations (schema 21; historical replay preserved;
current-runtime recommendation repeats deterministic).  The packaged script is
NOT modified and is not claimed to pass.  Run with the pinned CPython 3.12
environment against the authentic V4 archive whose SHA-256 must equal
f4df64c37399671a5ebbf962218aa7572d610d0ae5e6edd45d487dee78881a02.
"""
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from hashlib import sha256
from pathlib import Path

V4_SHA256 = "f4df64c37399671a5ebbf962218aa7572d610d0ae5e6edd45d487dee78881a02"
PACKAGE_ROOT = Path(__file__).resolve().parents[2]
CURRENT_RUNTIME = PACKAGE_ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD" / "runtime"
EXPECTED_CURRENT_SCHEMA = 21
PRIOR_SCHEMA = 4
PACKAGE_DIR = "SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING_V4"


def main() -> int:
    archive = Path(sys.argv[1])
    observed = sha256(archive.read_bytes()).hexdigest()
    assert observed == V4_SHA256, f"wrong archive: {observed}"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with zipfile.ZipFile(archive) as package:
            package.extractall(root)
        previous = root / PACKAGE_DIR / "runtime"
        target = root / "deployment"
        target.mkdir(mode=0o700)
        tokens = {name: secrets.token_urlsafe(48)
                  for name in ("operator", "auditor")}
        config = target / "principals.json"
        config.write_text(json.dumps({
            name: {"role": name, "company": "A",
                   "token_sha256": sha256(token.encode()).hexdigest()}
            for name, token in tokens.items()}))
        config.chmod(0o600)
        scope = target / "deployment.json"
        scope.write_text('{"company":"A"}')
        scope.chmod(0o600)

        def invoke(runtime, directory, actor, operation, data=None, *flags):
            response = subprocess.run(
                [sys.executable, "-m", "rc3.independent", "--directory",
                 str(directory), "--actor", actor, *flags],
                cwd=runtime, check=True, text=True,
                input=json.dumps({"contract": "brain.cli/v1",
                                  "operation": operation,
                                  "input": data or {}}),
                capture_output=True, env={**os.environ,
                                          "SEZAR_BRAIN_TOKEN": tokens[actor]},
                timeout=30)
            return json.loads(response.stdout)["result"]

        before = invoke(previous, target, "auditor", "health", {}, "--initialize")
        assert before["schema"] == PRIOR_SCHEMA, before
        row = {"company": "A", "product": "BOX", "day": "2026-12-10",
               "on_hand": "25", "average_daily_demand": "10",
               "demand_sd_daily": "2", "lead_time_days": "2"}
        imported = invoke(previous, target, "operator", "ingest",
                          {"kind": "inventory",
                           "source": "prior release fixture", "rows": [row],
                           "mapping": {key: key for key in row},
                           "as_of": "2026-12-12"})
        evidence_id = imported["records"][0]["id"]
        recommendation = invoke(previous, target, "operator", "recommend",
                                {"evidence_id": evidence_id})
        reference = {"decision_id": recommendation["decision_id"]}
        invoke(previous, target, "auditor", "backup",
               {"name": "before-upgrade.sqlite"})

        after = invoke(CURRENT_RUNTIME, target, "auditor", "health", {},
                       "--initialize")
        assert after["schema"] == EXPECTED_CURRENT_SCHEMA, after

        replayed = invoke(CURRENT_RUNTIME, target, "auditor", "replay", reference)
        assert replayed == recommendation["trace"], "historical replay not equal"

        repeat1 = invoke(CURRENT_RUNTIME, target, "operator", "recommend",
                         {"evidence_id": evidence_id})
        repeat2 = invoke(CURRENT_RUNTIME, target, "operator", "recommend",
                         {"evidence_id": evidence_id})
        assert repeat1["checksum"] == repeat2["checksum"], \
            "current runtime repeat not deterministic"
        v4_checksum = recommendation["checksum"]
        current_checksum = repeat1["checksum"]
        cross_equal = current_checksum == v4_checksum
        trace_has_conf = "confidence_assessment" in repeat1.get("trace", {})
        v4_trace_has_conf = "confidence_assessment" in recommendation["trace"]

        recovered = root / "recovery"
        recovered.mkdir(mode=0o700)
        shutil.copy2(config, recovered / "principals.json")
        shutil.copy2(scope, recovered / "deployment.json")
        shutil.copy2(target / "before-upgrade.sqlite",
                     recovered / "brain.sqlite")
        prior_health = invoke(previous, recovered, "auditor", "health")
        assert prior_health["schema"] == PRIOR_SCHEMA, prior_health
        prior_replay = invoke(previous, recovered, "auditor", "replay", reference)
        assert prior_replay == recommendation["trace"], "backup replay not equal"

        result = {
            "reviewer": "independent final acceptance review (v4 manual flow)",
            "archive_sha256": observed,
            "expected_sha256": V4_SHA256,
            "python": sys.version.split()[0],
            "schema_before": before["schema"],
            "schema_after": after["schema"],
            "expected_current_schema": EXPECTED_CURRENT_SCHEMA,
            "historical_replay_equal": True,
            "current_repeat_deterministic": True,
            "cross_version_checksum_equal_to_v4": cross_equal,
            "current_trace_has_confidence_assessment": trace_has_conf,
            "v4_trace_has_confidence_assessment": v4_trace_has_conf,
            "prior_backup_schema": prior_health["schema"],
            "backup_replay_equal": True,
            "v4_checksum": v4_checksum,
            "current_checksum": current_checksum,
        }
        print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
