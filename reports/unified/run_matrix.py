#!/usr/bin/env python3
"""Execute the 16-item unified verification matrix and record exact evidence.

For each item writes:
  reports/unified/evidence/matrix/<item>.log
  reports/unified/evidence/matrix/summary.json  (command, exit code, counts, duration)

The caller supplies PYTHONPATH via the `PYTHONPATH` environment variable
(shim + runtime + runtime/tests).  Tests for the full-suite item are executed
separately by run_tests.py (sharded) and merged into the summary by
`--merge` invocation.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
OUT = ROOT / "reports/unified/evidence/matrix"

def _absolute_pythonpath() -> str:
    parts = []
    for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep):
        if not entry:
            continue
        # Interpret relative entries against the original caller cwd captured at import.
        parts.append(str(Path(entry).resolve()) if os.path.isabs(entry) else str((Path(sys.argv[0]).resolve().parents[2] / entry).resolve()))
    return os.pathsep.join(dict.fromkeys(parts))


ENV = {
    **os.environ,
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONPATH": _absolute_pythonpath(),
}

ITEMS = {
    "01_f01_regression": ["-m", "unittest", "tests.test_f01_precision_policy"],
    "03_correction_lineage": ["-m", "unittest", "tests.test_02i_recalculation_lineage_r3"],
    "04_recalculation_ordering_scope": ["-m", "unittest", "tests.test_02i_recalculation_ordering",
                                        "tests.test_02h_recalculation_scope"],
    "05_exact_input_lineage": ["-m", "unittest", "tests.test_02i_r_exact_inputs"],
    "07_cli_contract_enforcement": ["-m", "unittest", "tests.test_cli_contract"],
    "08_d06_trace_binding": ["-m", "unittest", "tests.test_d06_explanation",
                             "tests.test_d06_explanation_contract",
                             "tests.test_d06_explanation_integration"],
    "09_d08_confidence_governance": ["-m", "unittest", "tests.test_d08_confidence"],
    "10_recommendation_idempotency": ["-m", "unittest", "tests.test_02f_recommendation_idempotency"],
    "11_db_migration": ["-m", "unittest", "tests.test_governance_migration"],
    "12_schema_validation": ["-m", "unittest", "tests.test_sqlite_runtime_requirements",
                             "tests.test_event_contracts"],
    "13_transaction_rollback_cleanup": ["-m", "unittest",
        "tests.test_02i_recalculation_lineage_r3.RecalculationOrderingTests.test_close_wrapper_failure_falls_back_to_closing_sqlite_handle",
        "tests.test_02i_recalculation_lineage_r3.RecalculationOrderingTests.test_failed_commit_and_rollback_discard_connection_and_release_lock",
        "tests.test_02i_r_exact_inputs.ExactInputs.test_commit_failure_rolls_back_manifest_and_releases_connection",
        "tests.test_02e_workflow_transactions"],
    "14_concurrency_replay": ["-m", "unittest",
        "tests.test_02i_r_exact_inputs.ExactInputs.test_simultaneous_registrations_accept_once",
        "tests.test_02i_r_exact_inputs.ExactInputs.test_competing_manifests_and_identical_content_under_two_writers",
        "tests.test_02i_unified_lineage_projection.ReconstructedScenarioTests.test_concurrent_same_request_key_accepts_once",
        "tests.test_02i_recalculation_ordering.RecalculationOrderingTests.test_multiple_corrections_and_objects_attest_same_output_independently"],
    "15_tamper_detection_fail_closed": ["-m", "unittest", "tests.test_d14_trust_security"],
    "16_package_manifest_integrity": None,  # handled specially
}


def parse_counts(output: str) -> dict:
    match = re.search(r"Ran (\d+) tests? in", output)
    ran = int(match.group(1)) if match else None
    ok = "OK" in output.splitlines()[-1] if output.strip() else False
    failures = len(re.findall(r"^(?:FAIL|ERROR): ", output, re.M))
    return {"ran": ran, "ok": bool(ok), "failures_or_errors": failures}


def run_item(name: str, argv: list[str] | None) -> dict:
    log_path = OUT / f"{name}.log"
    if name == "16_package_manifest_integrity":
        cmd = ["sha256sum", "--strict", "-c", "SHA256SUMS"]
        started = time.time()
        result = subprocess.run(cmd, cwd=PACKAGE, capture_output=True, text=True)
        log = (result.stdout or "") + (result.stderr or "")
        log_path.write_text(f"COMMAND={' '.join(cmd)}\nCWD={PACKAGE}\n" + log, encoding="utf-8")
        entries = len([l for l in log.splitlines() if l.endswith(": OK")])
        failures = len([l for l in log.splitlines() if "FAILED" in l])
        return {"item": name, "command": " ".join(cmd), "cwd": str(PACKAGE),
                "exit_code": result.returncode, "entries_ok": entries,
                "failures": failures, "duration_s": round(time.time() - started, 1),
                "status": "PASS" if result.returncode == 0 else "FAIL",
                "log": str(log_path.relative_to(ROOT))}
    cmd = [sys.executable, *argv]
    started = time.time()
    result = subprocess.run(cmd, cwd=PACKAGE, env=ENV, capture_output=True, text=True)
    log = (result.stdout or "") + (result.stderr or "")
    log_path.write_text(f"COMMAND={' '.join(cmd)}\nCWD={PACKAGE}\nEXIT={result.returncode}\n" + log,
                        encoding="utf-8")
    counts = parse_counts(log)
    status = "PASS" if result.returncode == 0 else "FAIL"
    return {"item": name, "command": " ".join(cmd), "cwd": str(PACKAGE),
            "exit_code": result.returncode, **counts,
            "duration_s": round(time.time() - started, 1), "status": status,
            "log": str(log_path.relative_to(ROOT))}


def merge_full_suite() -> dict:
    logdir = ROOT / "reports/unified/evidence/unified-full"
    data = json.loads((logdir / "summary.json").read_text(encoding="utf-8"))
    codes = data.get("exit_codes", {})
    exit_code = 0 if all(value == 0 for value in codes.values()) else 1
    failures = 0
    for shard in sorted(logdir.glob("shard-*.log")):
        text = shard.read_text(encoding="utf-8", errors="replace")
        failures += len(re.findall(r"^(?:FAIL|ERROR): ", text, re.M))
    return {"item": "02_full_runtime_regression",
            "command": "SHARDS=2 python3 reports/unified/run_tests.py reports/unified/evidence/unified-full",
            "cwd": str(PACKAGE),
            "exit_code": exit_code,
            "ran": data.get("tests"), "shards": data.get("shards"),
            "ok": exit_code == 0 and failures == 0,
            "failures": failures,
            "duration_s": data.get("duration_seconds"),
            "status": "PASS" if exit_code == 0 and failures == 0 else "FAIL",
            "log": "reports/unified/evidence/unified-full/"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--merge", action="store_true")
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    summary_file = OUT / "summary.json"
    summary = json.loads(summary_file.read_text()) if summary_file.exists() else {}
    if args.merge:
        summary["02_full_runtime_regression"] = merge_full_suite()
    else:
        selected = args.only or [k for k in ITEMS if k != "16_package_manifest_integrity"]
        for name in selected:
            row = run_item(name, ITEMS[name])
            summary[name] = row
            print(name, row["status"], row.get("exit_code"))
    if (OUT / "summary.json").exists() and args.merge:
        pass
    summary_file.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
