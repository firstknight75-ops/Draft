#!/usr/bin/env python3
"""M01-M13 mutation validation against the unified NONPROD source (closure revision).

The original literal selectors were authored against the R2/R3 source shape.
This harness maps each original mutation definition to the equivalent guard in
the unified source, verifies the selector matches exactly once, applies the
mutation in an isolated copy, compiles the mutated module, and runs the focused
regression set.

Revision note (acceptance findings closure F1): the previous harness counted a
mutation as DETECTED iff the test process exit code was non-zero.  That rule
could not distinguish a syntax error, an import/setup failure or a deliberate
process exit from a genuine behavioral failure.  This revision:

  * compiles the mutated module before running tests and records a
    ``syntax_error`` mutation as INVALID, never as DETECTED;
  * enumerates the FAIL/ERROR test ids from the unittest output;
  * records ``detected_by_expected_test`` by matching the ids against the
    behavioural tests expected to cover each guard;
  * flags artifact-prone detections (``SystemExit`` in the output, or an
    ImportError/ModuleNotFoundError at collection time);
  * excludes the structural selector-presence test from behavioural detection,
    so a mutation is only DETECTED when a real behavioural assertion fails;
  * records ``detection_kind`` as ``behavioral``, ``broad_blast`` (many tests
    fail through one shared mechanism), ``structural_only``, ``process_exit``,
    ``collection_failure`` or ``syntax_error``.

Classification rule (rows with ``selector_matches == 1``):

  DETECTED      the mutation compiles and at least one behavioural test FAILS or
                ERRORS an assertion other than the structural selector-presence
                check, with no SystemExit/collection artifact
  NOT_DETECTED  the mutation compiles and every focused test passes
  INVALID       the mutated module does not compile (no test could run)
  ARTIFACT      the only failure was the structural selector-presence test, a
                SystemExit, or a collection error
  NOT_EXECUTED  the recovered selector did not match exactly once

The recovered selectors are *reconstructed* for the unified source shape and are
not the original literal R2/R3 selectors; reconstructed selectors do not
establish the authenticity of the original R2/R3 mutation definitions.
"""
from __future__ import annotations

import csv
import json
import os
import py_compile
import re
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
HEADER = re.compile(r"^(FAIL|ERROR): (\S+) \(([^)]+)\)", re.M)
STRUCTURAL_TEST = ("tests.test_02i_unified_lineage_projection.MutationSurvivorTests."
                   "test_m01_m02_m06_m07_m09_m10_selectors_exist_in_unified_source")

# An M09 mutation that moves COMMIT inside the try body so that a commit failure
# is rolled back (the original R3 shape moved COMMIT after `except`).  Keeping
# COMMIT inside the try but dropping the rollback is a valid behavioral change.
M09_SELECTOR = (
    '            try:\n'
    '                yield connection\n'
    '                if getattr(self._local, "transaction_broken", False):\n'
    '                    raise RuntimeError("transaction was aborted after nested cleanup failure")\n'
    '                if depth == 0:\n'
    '                    connection.execute("COMMIT")\n'
    '                else:\n'
    '                    connection.execute(f"RELEASE SAVEPOINT {savepoint}")\n'
    '            except BaseException as error:\n'
    '                # Once cleanup has discarded the connection, the enclosing transaction\n'
    '                # is poisoned. Do not retry cleanup on the closed handle or reconnect.\n'
    '                if not getattr(self._local, "transaction_broken", False):\n'
    '                    self._rollback_or_discard(\n'
    '                        connection, error, None if depth == 0 else savepoint\n'
    '                    )\n'
    '                raise\n'
    '            finally:\n'
)
M09_REPLACEMENT = (
    '            try:\n'
    '                yield connection\n'
    '                if getattr(self._local, "transaction_broken", False):\n'
    '                    raise RuntimeError("transaction was aborted after nested cleanup failure")\n'
    '                if depth != 0:\n'
    '                    connection.execute(f"RELEASE SAVEPOINT {savepoint}")\n'
    '            except BaseException as error:\n'
    '                # Once cleanup has discarded the connection, the enclosing transaction\n'
    '                # is poisoned. Do not retry cleanup on the closed handle or reconnect.\n'
    '                if not getattr(self._local, "transaction_broken", False):\n'
    '                    self._rollback_or_discard(\n'
    '                        connection, error, None if depth == 0 else savepoint\n'
    '                    )\n'
    '                raise\n'
    '            else:\n'
    '                if depth == 0:\n'
    '                    connection.execute("COMMIT")\n'
    '            finally:\n'
)

M06_SELECTOR = (
    '                if not isinstance(manifest, dict) or manifest.get("lineage_version") != 1:\n'
    '                    raise ValueError("legacy recalculation request is unbound; reissue and calculate after the latest recalculation request")'
)
M06_REPLACEMENT = (
    '                if False:  # mutation: legacy guard disabled\n'
    '                    raise ValueError("legacy recalculation request is unbound; reissue and calculate after the latest recalculation request")'
)

M13_SELECTOR = (
    '        if object_id not in latest:\n'
    '            latest[object_id] = row["sequence"]\n'
    '            requests.append((row, details))'
)
M13_REPLACEMENT = (
    '        latest[object_id] = row["sequence"]\n'
    '        requests.append((row, details))'
)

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
        'if not replacement or not _manifest_matches(details, kind, body, key[0]):',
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
        M06_SELECTOR,
        M06_REPLACEMENT,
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
        M09_SELECTOR,
        M09_REPLACEMENT,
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
        '        if key in seen:\n            continue\n',
        M13_SELECTOR,
        M13_REPLACEMENT,
    ),
}

# Behavioural tests expected to detect each guard.  Several guards are covered
# only by the newly authored MutationSurvivorTests; the original F01 tests exit
# 0 under M04/M05/M07/M11/M12 (recorded in the reviewer's recheck too).
EXPECTED_TESTS = {
    "M01_receipt_exact_compare": [
        "tests.test_02i_recalculation_lineage_r3.RecalculationOrderingTests.test_multiple_corrections_require_a_fresh_complete_manifest",
        "tests.test_02i_r_exact_inputs.ExactInputs.test_additional_evidence_rejected_without_attestation_or_receipt",
    ],
    "M02_generation_exact_compare": [
        "tests.test_02i_r_exact_inputs.ExactInputs.test_additional_evidence_rejected_without_attestation_or_receipt",
        "tests.test_02i_r_exact_inputs.ExactInputs.test_competing_manifests_and_identical_content_under_two_writers",
    ],
    "M03_manifest_sha_in_proof": [
        "tests.test_02i_recalculation_lineage_r3.RecalculationOrderingTests.test_generation_receipt_rejects_manifest_mismatch_and_duplicates",
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m03_proof_binds_stored_manifest_hash",
    ],
    "M04_manifest_self_hash": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m04_manifest_digest_field_must_match_its_manifest",
    ],
    "M05_manifest_identity_binding": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m05_manifest_object_binding_must_match_request",
    ],
    "M06_legacy_guard": [
        "tests.test_02i_r_exact_inputs.ExactInputs.test_legacy_request_requires_reissue_and_recalculation",
    ],
    "M07_proof_request_sequence": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m07_generation_receipt_is_bound_to_the_named_request_sequence",
    ],
    "M08_single_receipt": [
        "tests.test_02i_recalculation_lineage_r3.RecalculationOrderingTests.test_precomputed_output_cannot_be_retroactively_recorded_as_recalculation",
        "tests.test_02i_r_exact_inputs.ExactInputs.test_simultaneous_registrations_accept_once",
    ],
    "M09_commit_inside_try": [
        "tests.test_02i_r_exact_inputs.ExactInputs.test_commit_failure_rolls_back_manifest_and_releases_connection",
        "tests.test_02i_recalculation_lineage_r3.RecalculationOrderingTests.test_failed_commit_and_rollback_discard_connection_and_release_lock",
    ],
    "M10_performance_sort": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m10_expected_inputs_normalizes_evidence_order",
        "tests.test_02i_recalculation_ordering.RecalculationOrderingTests.test_multiple_corrections_and_objects_attest_same_output_independently",
    ],
    "M11_manifest_duplicate_refs": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m11_duplicate_calculation_evidence_reference_is_rejected",
    ],
    "M12_original_content_identity": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m12_tampered_stored_calculation_body_is_rejected",
    ],
    "M13_attest_latest_request_only": [
        "tests.test_02i_unified_lineage_projection.MutationSurvivorTests.test_m13_attestation_is_bound_to_latest_request_per_object",
    ],
}


def _classify(name: str, output: str, returncode: int) -> dict:
    """Classify a completed test run into a genuine behavioral detection."""
    failures = [(kind, full) for kind, _short, full in HEADER.findall(output)]
    behavioral = [(kind, full) for kind, full in failures if full != STRUCTURAL_TEST]
    failed_ids = [full for _kind, full in behavioral]
    expected = EXPECTED_TESTS.get(name, [])
    expected_hits = [test for test in expected if test in failed_ids]
    system_exit = "SystemExit" in output
    collection_error = ("ImportError: " in output or "ModuleNotFoundError: " in output
                        or "IndentationError" in output or "SyntaxError" in output)
    if returncode == 0:
        return {"status": "NOT_DETECTED", "detection_kind": "none", "failed_tests": [],
                "expected_test_hits": [], "expected_detected_by": None,
                "exit": returncode, "failures": 0, "errors": 0, "artifact": ""}
    if collection_error:
        kind = "collection_failure"
    elif system_exit:
        kind = "process_exit"
    elif not behavioral:
        kind = "structural_only"
    elif len(behavioral) >= 20:
        kind = "broad_blast"
    else:
        kind = "behavioral"
    detected_by = expected_hits[0] if expected_hits else (failed_ids[0] if failed_ids else None)
    return {
        "status": "DETECTED" if kind in {"behavioral", "broad_blast"} else "ARTIFACT",
        "detection_kind": kind,
        "failed_tests": failed_ids,
        "expected_test_hits": expected_hits,
        "expected_detected_by": detected_by,
        "exit": returncode,
        "failures": sum(1 for k, _ in behavioral if k == "FAIL"),
        "errors": sum(1 for k, _ in behavioral if k == "ERROR"),
        "artifact": "SystemExit observed in output" if system_exit else "",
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
            row.update(status="NOT_EXECUTED", exit_code="", detection_kind="selector_mismatch",
                       expected_detected_by="", detection_detail=f"recovered selector matched {count} times",
                       detail=f"recovered selector matched {count} times")
            rows.append(row)
            print(name, "NOT_EXECUTED", count)
            continue
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "package"
            shutil.copytree(PACKAGE / "runtime", copy / "runtime")
            shutil.copytree(PACKAGE / "contracts", copy / "contracts")
            mutated = source.replace(recovered, replacement)
            (copy / rel).write_text(mutated, encoding="utf-8")
            try:
                py_compile.compile(str(copy / rel), doraise=True)
                compile_error = ""
            except Exception as error:  # noqa: BLE001 - compile failure is a result, not a crash
                compile_error = str(error)
            if compile_error:
                row.update(status="INVALID", exit_code="", detection_kind="syntax_error",
                           expected_detected_by="", detection_detail=compile_error[-300:],
                           detail=compile_error[-1500:])
                rows.append(row)
                print(name, "INVALID", compile_error[-120:])
                continue
            env = {**os.environ, "PYTHONPATH": f"/tmp/sqlshim:{copy / 'runtime'}:{copy / 'runtime' / 'tests'}",
                   "PYTHONDONTWRITEBYTECODE": "1"}
            result = subprocess.run([sys.executable, "-m", "unittest", "-v", *TESTS],
                                    cwd=copy, env=env, capture_output=True, text=True)
            output = (result.stderr or "") + (result.stdout or "")
            classification = _classify(name, output, result.returncode)
            row.update(status=classification["status"], exit_code=result.returncode,
                       detection_kind=classification["detection_kind"],
                       expected_detected_by=classification["expected_detected_by"] or "",
                       detection_detail=json.dumps({
                           "failed_tests": classification["failed_tests"][:12],
                           "expected_test_hits": classification["expected_test_hits"][:4],
                           "failures": classification["failures"],
                           "errors": classification["errors"],
                           "artifact": classification["artifact"],
                       }, sort_keys=True),
                       detail=output.strip()[-1500:])
            rows.append(row)
            print(name, row["status"], row["detection_kind"], result.returncode,
                  f"{classification['failures']}F/{classification['errors']}E")
    with (out_dir / "mutation_results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "file", "original_selector",
                                                    "recovered_selector", "replacement",
                                                    "selector_matches", "status", "exit_code",
                                                    "detection_kind", "expected_detected_by",
                                                    "detection_detail", "detail"])
        writer.writeheader()
        writer.writerows(rows)
    summary = {row["id"]: {"status": row["status"], "detection_kind": row.get("detection_kind", ""),
                           "expected_detected_by": row.get("expected_detected_by", "")}
               for row in rows}
    (out_dir / "mutation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
