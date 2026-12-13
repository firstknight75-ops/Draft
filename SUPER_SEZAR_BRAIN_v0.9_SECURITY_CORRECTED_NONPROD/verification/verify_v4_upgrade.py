"""Rehearse a pinned prior database migration, historical replay, and backup rollback."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile

V4_SHA256 = "f4df64c37399671a5ebbf962218aa7572d610d0ae5e6edd45d487dee78881a02"


BASELINES = {
    8: ("2381b847a8ece00042bd645cb35be3999ef3dd032e9480edb8649185060379d5",
        "SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.8"),
    4: (V4_SHA256, "SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING_V4"),
    6: ("b4e6dc482aa2c3234d4aaee6380249209a188c1e36b102d93964d89b831bb1cb",
        "SUPER_SEZAR_BRAIN_UNIFIED_CANDIDATE_NONPROD"),
    7: ("c197081e1c128e7683ae39a6b7603f48fb5eb98b283eabf1d778497f5195bc5b",
        "SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.7"),
}


def verify(archive, prior=4):
    digest, package_root = BASELINES[prior]
    if sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("wrong baseline archive")

    current = Path(__file__).resolve().parents[1] / "runtime"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with zipfile.ZipFile(archive) as package:
            package.extractall(root)
        previous = root / package_root / "runtime"
        target = root / "deployment"
        target.mkdir(mode=0o700)
        tokens = {name: secrets.token_urlsafe(48) for name in ("operator", "auditor")}
        config = target / "principals.json"
        config.write_text(json.dumps({name: {"role": name, "company": "A",
                    "token_sha256": sha256(token.encode()).hexdigest()} for name, token in tokens.items()}))
        config.chmod(0o600)
        scope = target / "deployment.json"
        scope.write_text('{"company":"A"}')
        scope.chmod(0o600)

        def invoke(runtime, directory, actor, operation, data=None, *flags):
            response = subprocess.run([sys.executable, "-m", "rc3.independent", "--directory", str(directory),
                        "--actor", actor, *flags], cwd=runtime, check=True, text=True,
                    input=json.dumps({"contract": "brain.cli/v1", "operation": operation, "input": data or {}}),
                    capture_output=True, env={**os.environ, "SEZAR_BRAIN_TOKEN": tokens[actor]}, timeout=10)
            return json.loads(response.stdout)["result"]

        before = invoke(previous, target, "auditor", "health", {}, "--initialize")
        assert before["schema"] == prior
        row = {"company": "A", "product": "BOX", "day": "2026-12-10", "on_hand": "25",
               "average_daily_demand": "10", "demand_sd_daily": "2", "lead_time_days": "2"}
        imported = invoke(previous, target, "operator", "ingest",
                          {"kind": "inventory", "source": "prior release fixture", "rows": [row],
                           "mapping": {key: key for key in row}, "as_of": "2026-12-12"})
        evidence_id = imported["records"][0]["id"]
        recommendation = invoke(previous, target, "operator", "recommend", {"evidence_id": evidence_id})
        reference = {"decision_id": recommendation["decision_id"]}
        invoke(previous, target, "auditor", "backup", {"name": "before-upgrade.sqlite"})
        after = invoke(current, target, "auditor", "health", {}, "--initialize")
        assert after["schema"] == 10
        assert invoke(current, target, "auditor", "replay", reference) == recommendation["trace"]
        repeat = invoke(current, target, "operator", "recommend", {"evidence_id": evidence_id})
        assert repeat["checksum"] == recommendation["checksum"]
        recovered = root / "recovery"
        recovered.mkdir(mode=0o700)
        shutil.copy2(config, recovered / "principals.json")
        shutil.copy2(scope, recovered / "deployment.json")
        shutil.copy2(target / "before-upgrade.sqlite", recovered / "brain.sqlite")
        assert invoke(previous, recovered, "auditor", "health")["schema"] == prior
        assert invoke(previous, recovered, "auditor", "replay", reference) == recommendation["trace"]
        return {"original_sha256": digest, "schema_before": prior, "schema_after": 10,
                "historical_replay_equal": True, "new_decision_same_fingerprint": True,
                "prior_backup_running_in_separate_directory": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v4_zip", type=Path)
    parser.add_argument("--from-schema", type=int, choices=BASELINES, default=4)
    args = parser.parse_args()
    print(json.dumps(verify(args.v4_zip, args.from_schema), indent=2))
