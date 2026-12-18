#!/usr/bin/env python3
"""M01-M13 mutation validation against the unified NONPROD source.

The original literal selectors were authored against the R2/R3 source shape.
This harness maps each original mutation definition to the equivalent guard in
the unified source, verifies the selector matches exactly once, applies the
mutation in an isolated copy, and runs the focused regression set.  Every row
records: original selector, recovered selector, match count, status, exit code.

Statuses:
  DETECTED       tests failed with the mutation applied
  NOT_DETECTED   tests passed with the mutation applied
  NOT_EXECUTED   recovered selector did not match exactly once
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
RECON = "runtime/rc3/independent/reconciliation.py"
DB = "runtime/rc3/db.py"
TESTS = [
    "tests.test_02i_recalculation_lineage_r3",
    "tests.test_02i_recalculation_ordering",
    "tests.test_02i_r_exact_inputs",
    "tests.test_02i_unified_lineage_projection",
    "tests.test_02h_recalculation_scope",
]

# name: (file, original_selector, recovered_selector_in_unified_source, replacement)
MUTATIONS = {
    "M01_receipt_exact_compare": (
        RECON,
        'if not _manifest_matches(request, obj["kind"], newer, correction_id):',
        'if not _manifest_matches(conn, self.brain.company, request, obj["kind"], newer, correction_id):',
        "if False:",
    ),
    "M02_generation_exact_compare": (
        RECON,
        'if not _manifest_matches(details, kind, body, key[0]):',
        'if not _manifest_matches(conn, brain.company, details, kind, body, row["reference"]):',
        "if False:",
    ),
    "M03_manifest_sha_in_proof": (
        RECON,
        'json.loads(row["details"]).get("input_manifest_sha256") ==\n                                  request["input_manifest_sha256"]), None)',
        'if manifest_sha256 is not None and details.get("input_manifest_sha256") != manifest_sha256:',
        "if False:",
    ),
    "M04_manifest_self_hash": (
        RECON,
        'fingerprint(manifest) == details.get("input_manifest_sha256")',
        'and fingerprint(manifest) == details.get("input_manifest_sha256")',
        "and True",
    ),
    "M05_manifest_identity_binding": (
        RECON,
        'manifest["correction_id"] == correction_id and manifest["object_id"] == details["object_id"]',
        'and manifest.get("correction_id") == correction_id\n            and manifest.get("object_id") == details.get("object_id")',
        "and True",
    ),
    "M06_legacy_guard": (
        RECON,
        'if "input_manifest" not in request:',
        'raise ValueError("legacy recalculation request is unbound; reissue and calculate after the latest recalculation request")',
        "raise SystemExit(0)",
    ),
    "M07_proof_request_sequence": (
        RECON,
        'json.loads(row["details"]).get("request_sequence") == latest["sequence"] and',
        'and details["request_sequence"] == request_sequence',
        "and True",
    ),
    "M08_single_receipt": (
        RECON,
        'raise ValueError("latest recalculation request already recorded")',
        'raise ValueError("latest recalculation request already recorded")',
        "pass  # mutation: duplicate receipt allowed",
    ),
    "M09_commit_inside_try": (
        DB,
        '                connection.execute("COMMIT")\n            except BaseException:',
        '                if depth == 0:\n                    connection.execute("COMMIT")',
        '                if depth == 0:\n                    pass  # mutation: no commit',
    ),
    "M10_performance_sort": (
        RECON,
        'inputs["evidence_ids"] = sorted(inputs["evidence_ids"])',
        'inputs["evidence_ids"] = sorted(inputs["evidence_ids"])',
        "pass  # mutation: unsorted evidence",
    ),
    "M11_manifest_duplicate_refs": (
        RECON,
        'raise ValueError("duplicate calculation evidence reference")',
        'raise ValueError("duplicate calculation evidence reference")',
        "pass  # mutation: duplicates allowed",
    ),
    "M12_original_content_identity": (
        RECON,
        'raise ValueError("original calculation content does not match its identity")',
        'raise ValueError("original calculation content does not match its identity")',
        "pass  # mutation: identity not checked",
    ),
    "M13_attest_latest_request_only": (
        RECON,
        'if object_id not in latest:\n            latest[object_id] = row["sequence"]',
        'if object_id not in latest:\n            latest[object_id] = row["sequence"]',
        'latest[object_id] = row["sequence"]',
    ),
}

def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports/unified/evidence/mutation"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (rel, original, recovered, replacement) in MUTATIONS.items():
        target = PACKAGE / rel
        source = target.read_text(encoding="utf-8")
        count = source.count(recovered)
        row = {"id": name, "file": rel, "original_selector": original,
               "recovered_selector": recovered, "replacement": replacement,
               "selector_matches": count}
        if count != 1:
            row.update(status="NOT_EXECUTED", exit_code="",
                       detail=f"recovered selector matched {count} times")
            rows.append(row)
            print(name, "NOT_EXECUTED", count)
            continue
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "package"
            shutil.copytree(PACKAGE / "runtime", copy / "runtime")
            shutil.copytree(PACKAGE / "contracts", copy / "contracts")
            assert source.count(recovered) == 1, (name, source.count(recovered))
            mutated = source.replace(recovered, replacement)
            if replacement.strip() == "pass":
                for suffix in ("\n", "\n\n"):
                    if mutated == source.replace(recovered, "pass" + suffix):
                        mutated = source.replace(recovered, replacement)
                        break
            (copy / rel).write_text(mutated, encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": f"/tmp/sqlshim:{copy / 'runtime'}:{copy / 'runtime' / 'tests'}",
                   "PYTHONDONTWRITEBYTECODE": "1"}
            result = subprocess.run([sys.executable, "-m", "unittest", *TESTS],
                                    cwd=copy, env=env, capture_output=True, text=True)
            row.update(status="DETECTED" if result.returncode else "NOT_DETECTED",
                       exit_code=result.returncode, detail=result.stderr.strip()[-1500:])
            rows.append(row)
            print(name, row["status"], result.returncode)
    with (out_dir / "mutation_results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "file", "original_selector",
                                                    "recovered_selector", "replacement",
                                                    "selector_matches", "status", "exit_code", "detail"])
        writer.writeheader()
        writer.writerows(rows)
    summary = {row["id"]: row["status"] for row in rows}
    (out_dir / "mutation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
