# Test and regression record

Execution date 2026-12-13. Host and isolated venv use CPython 3.12.16, Linux x86_64, SQLite 3.53.1. Host audit environment used rpds-py 2026.6.3. The locked Linux venv used 2026.9.1 plus all eight other exact pins. The hash-enforced install exited 0 and pip check reported no broken requirements.

Input identity: baseline archive hashes and Git commit/tree in BASELINE_SELECTION_DECISION.md and HISTORICAL_SOURCE_AND_ARCHIVE_RECONCILIATION.md. Engineering source and test-file hashes in CHANGE_MANIFEST_SHA256.txt. Tests use the contents of the corresponding extracted tree and synthetic fixture data from the test sources; no external ERP or customer data. Audit-wheel SHA-256 values are listed in DEPENDENCY_AND_LICENSE_VERIFICATION_REPORT.md.

Commands from each extracted package root:

- Standard units: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime python -m unittest discover -s runtime/tests -v`. For locked runs use `<scratch>/mp/work/locked-env/bin/python` instead of host python.
- Defect baseline: from the corrected package root, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime python -m unittest discover -s ../../engineering/runtime/tests -p test_foundation_reconciliation.py -v`. Runtime remains the frozen baseline.
- Offline environment: `work/locked-env/bin/python -m pip install --force-reinstall --no-index --find-links work/wheels --require-hashes -r work/locked-wheels.requirements.txt`, followed by `pip check`. Each wheel is bound to the digest of the downloaded artifact.
- Verifiers: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime <interpreter> verification/<script>.py`, using each interpreter above.

| ID | Source | Environment | Expected | Actual | Exit | Raw output SHA-256 |
|---|---|---|---|---|---|---|
| U-ORIG | Original v0.9 | host | all collected assertions pass | 46/46 | 0 | `b74a4af8e18ec62a00d67152b7575236e9c730fc396be9c069fc276357279f42` |
| U-CORR | Corrected v0.9 | host | all collected assertions pass | 46/46 | 0 | `b3290568adfec943350a7c74a498cca8f35adf189e0e26e7bf2a17ef01d5b4ba` |
| U-R2 | R2 | host | all collected assertions pass | 48/48 | 0 | `ce3ec1fd7b6bbab959cdc6095e478b9f550bc5f2e114b27dd7a43fef1b95e3fd` |
| D-BEFORE | Corrected v0.9, new test source only | host | three assertion failures revealing missing behavior | 0/3, all 3 reproduced the defects | 1 | `e1709c2aa919f82724936b6b13627e5dade92e79f63d90a103962eadc8fc652a` |
| U-AFTER | Engineering deltas | host | all collected assertions pass | 49/49 | 0 | `5ee72da1364e8b7469deb8faa5da311750251b2240a3f85a855e086c67976326` |
| L-BEFORE | Corrected v0.9 | isolated exact pin | all collected assertions pass | 46/46 | 0 | `a54ff07921afd30a8612dc1c21f6ca275b2730996b35b2930733ac126a54fd19` |
| L-AFTER | Engineering deltas | isolated exact pin | all collected assertions pass | 49/49 | 0 | `b39416015b32dccf8bd08bc376903a98c58930c9ca5f4f1fc78c8405ffab25d2` |
| V-H-01 | Engineering `verification/verify_runtime.py` | host | contract fixture exits 0 | PASS | 0 | `ace363de095d0dfbdcea198a218362aa0bd071a91864a00a16d19beab0a2f974` |
| V-H-02 | Engineering `verification/verify_workflow_cli.py` | host | contract fixture exits 0 | PASS | 0 | `5523e30000adf31cd0a99520888b347d7fd7a22f58b29ef8483cd80e6e9046c2` |
| V-H-03 | Engineering `verification/verify_cli_learning.py` | host | contract fixture exits 0 | PASS | 0 | `74a36aabf8344af16a337e28a6fbd7acec744a856d04ef6704d439fb927d0a51` |
| V-H-04 | Engineering `verification/verify_forecast_cli.py` | host | contract fixture exits 0 | PASS | 0 | `1959bfc640301d65f7a8e0d0553115c0fd4d501e8fac9842fd2744994b04bf75` |
| V-H-05 | Engineering `verification/verify_signed_source_cli.py` | host | contract fixture exits 0 | PASS | 0 | `78850535cc5c977656b1a891b18680c6ee0752997637bfe9ae92626a5dcfdcd6` |
| V-H-06 | Engineering `verification/verify_representative_integration.py` | host | contract fixture exits 0 | PASS | 0 | `b0dbfd89ed3d2963f9c21879d787b2d2c56b6635e983aff4fef35dc77abe5766` |
| V-L-01 | Engineering `verification/verify_runtime.py` | isolated exact pin | contract fixture exits 0 | PASS | 0 | `0c18697ed9a0352a99e99508a15b3e19d3998b7fe8160ed68cb5682fa8e471bc` |
| V-L-02 | Engineering `verification/verify_workflow_cli.py` | isolated exact pin | contract fixture exits 0 | PASS | 0 | `5523e30000adf31cd0a99520888b347d7fd7a22f58b29ef8483cd80e6e9046c2` |
| V-L-03 | Engineering `verification/verify_cli_learning.py` | isolated exact pin | contract fixture exits 0 | PASS | 0 | `711c435c3cd6951099bb2a5363a0d643a26bcead6c704d82c8bc2b99a82d8f4d` |
| V-L-04 | Engineering `verification/verify_forecast_cli.py` | isolated exact pin | contract fixture exits 0 | PASS | 0 | `1959bfc640301d65f7a8e0d0553115c0fd4d501e8fac9842fd2744994b04bf75` |
| V-L-05 | Engineering `verification/verify_signed_source_cli.py` | isolated exact pin | contract fixture exits 0 | PASS | 0 | `25562c1768cf5d0e5d4264f3ff89ed19840bb2ab08a9fdf46ed745ad4be9cc84` |
| V-L-06 | Engineering `verification/verify_representative_integration.py` | isolated exact pin | contract fixture exits 0 | PASS | 0 | `b0dbfd89ed3d2963f9c21879d787b2d2c56b6635e983aff4fef35dc77abe5766` |

Per-test identifiers and actual output are in [TEST_EXECUTION_EVIDENCE.log](TEST_EXECUTION_EVIDENCE.log).

Count across the named suites: **296 PASS executions** (284 unit case executions plus 12 fixture verifiers), **3 FAIL** on the pre-change negative control and **0 post-change failures**. Counts include reruns across candidates and environments, not unique tests. The standalone 3-case development smoke run is outside these totals.

**PARTIAL:** exact locked artifact testing verifies this Linux environment; upstream provenance and other platforms are open. **NOT_TESTED / blocked inputs:** fresh exact V4/V6/V7/V8/Overlay and standalone security harness, live providers, Windows runtime, Model A deployment/restore, trusted release and all nine acceptance items. The representative fixtures and unit runs do not confer independent or deployment acceptance.
