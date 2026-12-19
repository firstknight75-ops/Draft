"""Rehearse a pinned prior database migration, historical replay, and backup rollback.

Corrected verification contract (final NONPROD closure):

* The post-migration schema assertion is the runtime's actual migration target
  (``EXPECTED_POST_MIGRATION_SCHEMA``), not the obsolete schema-10 expectation.
* Cross-version recommendation checksums are NOT expected to be equal: since
  schema 11 (D08) the current runtime attaches ``confidence_assessment`` to
  every decision trace.  The script now proves the difference is *exactly*
  that field (current trace minus ``confidence_assessment`` equals the pinned
  v4 trace byte-for-byte) and that current-runtime repeats are deterministic.
* Migration (prior -> current), historical replay, and prior-backup recovery
  remain asserted with full strength.

The pinned V4 archive identity (``V4_SHA256``) is unchanged.
``runtime/tests/test_v4_verification_contract.py`` binds the expected schema
constant to a freshly initialised runtime so this script cannot silently drift
from the runtime again.
"""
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

# Actual current-runtime migration target (schema_v21 chain; docs/OPERATING_V09.md).
# Bound to a freshly initialised runtime by test_v4_verification_contract.py.
EXPECTED_POST_MIGRATION_SCHEMA = 21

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
        tokens = {name: secrets.token_urlsafe(48)
                  for name in ("operator", "auditor")}
        config = target / "principals.json"
        config.write_text(json.dumps({name: {"role": name, "company": "A",
                    "token_sha256": sha256(token.encode()).hexdigest()}
                    for name, token in tokens.items()}))
        config.chmod(0o600)
        scope = target / "deployment.json"
        scope.write_text('{"company":"A"}')
        scope.chmod(0o600)

        def invoke(runtime, directory, actor, operation, data=None, *flags):
            response = subprocess.run([sys.executable, "-m", "rc3.independent", "--directory", str(directory),
                        "--actor", actor, *flags], cwd=runtime, check=True, text=True,
                    input=json.dumps({"contract": "brain.cli/v1", "operation": operation, "input": data or {}}),
                    capture_output=True, env={**os.environ, "SEZAR_BRAIN_TOKEN": tokens[actor]}, timeout=30)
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
        assert after["schema"] == EXPECTED_POST_MIGRATION_SCHEMA

        # Historical replay of the pinned v4 decision stays byte-identical.
        replayed = invoke(current, target, "auditor", "replay", reference)
        assert replayed == recommendation["trace"]

        # Current-runtime recommendations are deterministic within the runtime.
        repeat = invoke(current, target, "operator", "recommend", {"evidence_id": evidence_id})
        repeat_again = invoke(current, target, "operator", "recommend", {"evidence_id": evidence_id})
        assert repeat["checksum"] == repeat_again["checksum"]

        # Cross-version checksum equality is intentionally superseded by D08:
        # prove the ONLY trace difference is confidence_assessment.
        v4_trace = recommendation["trace"]
        current_trace = repeat["trace"]
        assert repeat["checksum"] != recommendation["checksum"]
        assert "confidence_assessment" in current_trace
        assert "confidence_assessment" not in v4_trace
        stripped = {key: value for key, value in current_trace.items()
                    if key != "confidence_assessment"}
        assert stripped == v4_trace

        recovered = root / "recovery"
        recovered.mkdir(mode=0o700)
        shutil.copy2(config, recovered / "principals.json")
        shutil.copy2(scope, recovered / "deployment.json")
        shutil.copy2(target / "before-upgrade.sqlite", recovered / "brain.sqlite")
        assert invoke(previous, recovered, "auditor", "health")["schema"] == prior
        assert invoke(previous, recovered, "auditor", "replay", reference) == recommendation["trace"]
        return {"original_sha256": digest, "schema_before": prior,
                "schema_after": EXPECTED_POST_MIGRATION_SCHEMA,
                "historical_replay_equal": True,
                "current_repeat_deterministic": True,
                "cross_version_checksum_equal": False,
                "checksum_difference_is_exactly_confidence_assessment": True,
                "prior_backup_running_in_separate_directory": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v4_zip", type=Path)
    parser.add_argument("--from-schema", type=int, choices=BASELINES, default=4)
    args = parser.parse_args()
    print(json.dumps(verify(args.v4_zip, args.from_schema), indent=2))
