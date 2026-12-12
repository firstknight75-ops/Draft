# 13 — Frozen Baseline Preservation & File-by-File Diff Attestation

## 1. Summary Metrics (Unpacked v3 Baseline vs Final Release Candidate)
- **Baseline Raw Files**: `985` (`772` source/evidence files + `213` stripped `.pyc`/`__pycache__`/`.pytest_cache` files)
- **Final Release Candidate Files**: `809` (`0` `.pyc`/`__pycache__`/`.pytest_cache` files)
- **Non-Volatile Frozen Baseline Files Verified Byte-Identical**: `647` / `647` (`100%`)
- **Added Production & Test Files**: `37` files (`10422` lines)
- **Modified Engineered Files**: `15` files (+ `6` regenerated Phase 9 run-record JSONs)
- **Removed Source Files**: `0` (`0`)

## 2. Added Files (`37`)
| Path | Lines | Bytes | SHA-256 (Prefix) |
|---|---:|---:|---|
| `rc3/analytics/__init__.py` | 4 | 148 | `3e8788a2e2eb1428...` |
| `rc3/analytics/engine.py` | 404 | 17664 | `48a3f9bf8d6b371b...` |
| `rc3/backup.py` | 128 | 4827 | `f9a0eb283b1087fc...` |
| `rc3/cases/__init__.py` | 16 | 315 | `5e0182fa11f467da...` |
| `rc3/cases/manager.py` | 369 | 19552 | `b1a7421cd0345518...` |
| `rc3/data/__init__.py` | 12 | 254 | `4a9b7dae7bee3a6c...` |
| `rc3/data/understanding.py` | 597 | 27263 | `48fe5113fc3c80e1...` |
| `rc3/decision/engine.py` | 668 | 31371 | `0a43724ce43f5bf1...` |
| `rc3/edksl/signing.py` | 122 | 5372 | `d9e6e48139f36aa7...` |
| `rc3/evidence/__init__.py` | 14 | 290 | `1a84bbb866077485...` |
| `rc3/evidence/engine.py` | 436 | 20725 | `8d9d58b7ce071db8...` |
| `rc3/forecast/engine.py` | 438 | 19971 | `56be764a4235e7b8...` |
| `rc3/governance/__init__.py` | 16 | 355 | `a1b8ae7250baa43b...` |
| `rc3/governance/admin.py` | 467 | 22653 | `e266b8cba90cc8e7...` |
| `rc3/learning/operational.py` | 732 | 35548 | `683d61fe2901f895...` |
| `rc3/management/__init__.py` | 4 | 184 | `9338947cb2c17a9a...` |
| `rc3/management/effectiveness.py` | 314 | 15445 | `cc5747e1e7e308b3...` |
| `rc3/market/__init__.py` | 12 | 257 | `2cf339e0aebe07ef...` |
| `rc3/market/intelligence.py` | 348 | 15746 | `bc9bd175ad56ff21...` |
| `rc3/migrations/rollback/0009_brain_completion.down.sql` | 64 | 2253 | `087379afb65a9ada...` |
| `rc3/migrations/sql/0009_brain_completion.sql` | 627 | 20827 | `3992f31ca281f4dd...` |
| `rc3/orchestration/__init__.py` | 4 | 153 | `9f6cdc3731c6b092...` |
| `rc3/orchestration/unified.py` | 492 | 21081 | `005c91de31165ec3...` |
| `rc3/security/__init__.py` | 14 | 526 | `2e3dd90fb5a3100b...` |
| `rc3/security/auth.py` | 263 | 12080 | `862bdd3b4a512dc8...` |
| `rc3/security/licensing.py` | 261 | 11482 | `bd2eaf55c89c0997...` |
| `rc3/security/vault.py` | 134 | 5928 | `3712c2bad9506708...` |
| `rc3/trust/__init__.py` | 18 | 474 | `9f2f001917adc4ec...` |
| `rc3/trust/workspace.py` | 696 | 31721 | `5dee51272ebb8629...` |
| `tests/test_phase1_d01_d02_d03_d04.py` | 413 | 18271 | `76e09570cf5e8406...` |
| `tests/test_phase1_d05_d06_d07_d08_d09.py` | 373 | 15893 | `98ee12960a124e59...` |
| `tests/test_phase1_d10_operational_learning.py` | 456 | 20884 | `cca434bf7080de73...` |
| `tests/test_phase1_d11_d12_d13.py` | 321 | 12724 | `8a94597da9524025...` |
| `tests/test_phase1_d14_security_and_trust.py` | 393 | 17116 | `d627fbb5814b92e3...` |
| `tests/test_phase1_unified_e2e_and_ops.py` | 541 | 24405 | `9ecef7a9bc283cd5...` |
| `var/verification/acceptance_replay.json` | 236 | 7162 | `21f375e19fa277d8...` |
| `var/verification/portable_offers_verification.json` | 15 | 555 | `727108d3e3b1b9ab...` |

## 3. Modified Files (`21`)
| Path | Category | Baseline Bytes | Final Bytes | Final SHA-256 (Prefix) |
|---|---|---:|---:|---|
| `LOCALIZATION_COVERAGE.md` | `engineered_update` | 43771 | 43281 | `72567cf6ce4284ff...` |
| `rc3/cli.py` | `engineered_update` | 5613 | 7396 | `3dd13f24a22db534...` |
| `rc3/decision/explanation.py` | `engineered_update` | 13024 | 21619 | `2e4388793ac2e7e0...` |
| `rc3/edksl/execution.py` | `engineered_update` | 6632 | 7519 | `3b4a5cd8f7f3bf06...` |
| `rc3/edksl/methods.py` | `engineered_update` | 5742 | 9989 | `91a52d7311d24be1...` |
| `rc3/edksl/registry.py` | `engineered_update` | 11762 | 17401 | `50f7858e1d87d4b4...` |
| `rc3/forecast/record.py` | `engineered_update` | 8660 | 8813 | `496c57b1848a5a8c...` |
| `rc3/knowledge/library.py` | `engineered_update` | 22303 | 32206 | `1943ea00b866674c...` |
| `rc3/learning/__init__.py` | `engineered_update` | 436 | 608 | `56bc5aceda97af6b...` |
| `rc3/rules/hierarchy.py` | `engineered_update` | 9182 | 10147 | `b4c051eb0af06ee6...` |
| `rc3/service.py` | `engineered_update` | 24183 | 38796 | `d4c78aaf0289a830...` |
| `tests/test_phase1_integration.py` | `engineered_update` | 5523 | 5619 | `8b1d276c150a0135...` |
| `tests/test_phase1_learning.py` | `engineered_update` | 12048 | 12092 | `8c45734424875400...` |
| `tests/test_phase1_migrations.py` | `engineered_update` | 5298 | 5854 | `3a38605fee3a237d...` |
| `tests/test_phase1_no_change.py` | `engineered_update` | 5182 | 5775 | `72db86835a9c1152...` |
| `verification/phase9/baseline_verification.json` | `volatile_run_record` | 94436 | 91670 | `533e45a06251f283...` |
| `verification/phase9/equivalence_report.json` | `volatile_run_record` | 2204 | 2107 | `b54fb36f61c40fb8...` |
| `verification/phase9/interface_golden.json` | `volatile_run_record` | 1269 | 1221 | `c6ace5074f330113...` |
| `verification/phase9/results.json` | `volatile_run_record` | 9532 | 11287 | `44431d1992945c0d...` |
| `verification/phase9/security_scan.json` | `volatile_run_record` | 2189 | 2189 | `a8a96eab17d47b84...` |
| `verification/phase9/worker_golden.json` | `volatile_run_record` | 728 | 692 | `0eb13b8be4fc2a44...` |
