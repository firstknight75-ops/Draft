# 12 — Test Execution & Coverage Verification Report

## 1. Master Test Execution Summary
- **Full Repository Pytest Log**: `/home/user/Draft/engineering_reports/final_full_pytest_run.log`
- **Phase 1 + Coverage Log**: `/home/user/Draft/engineering_reports/phase1_suites_and_coverage.log`
- **Coverage JSON**: `/home/user/Draft/engineering_reports/rc3_coverage.json`
- **Full Repository Result**: **`673 passed, 0 failed, 3 skipped`** (plus `159` unittest subtests) in `455.23s` (`EXIT_CODE=0`).
- **Phase 1 & Stage G Brain Suites (`26` suites)**: **`214 passed, 0 failed, 1 skipped`**.
- **Static Security Gate (`security_scan.py`)**: **`11/11 PASS`**.
- **Frozen Baseline Integrity (`test_phase1_no_change.py`)**: **`8/8 PASS`**.
- **Environment-Blocked Skips Disclosed**: Exactly `3` Playwright browser tests (`test_phase1_ui.py`, `test_phase11h2_browser.py`, `test_rc2_localization_browser.py`) skipped because no Chromium/Chrome binary is installed in the air-gapped Linux container. All underlying HTTP/UI server endpoints are tested directly via Python HTTP tests.

## 2. Coverage Rollup
| Scope | Line Coverage | Branch Coverage | Combined Coverage |
|---|---:|---:|---:|
| **Brain Domains (`D01`–`D14` + Orchestration + Backup + DB + Migrations)** | **87.2%** | **69.16%** | **82.94%** |
| **Entire `rc3/` Package (including legacy UI/verify_stack/CLI)** | **81.15%** | **65.93%** | **77.64%** |

## 3. Per-Module Coverage Breakdown (`rc3/`)
| Module | Statements | Covered Lines | Branches | Covered Branches | Combined % |
|---|---:|---:|---:|---:|---:|
| `rc3/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/analytics/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/analytics/engine.py` | 175 | 155 | 52 | 33 | **82.8%** |
| `rc3/backup.py` | 84 | 77 | 20 | 13 | **86.5%** |
| `rc3/cases/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/cases/manager.py` | 149 | 135 | 22 | 16 | **88.3%** |
| `rc3/ci/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/ci/pipeline.py` | 64 | 33 | 12 | 1 | **44.7%** |
| `rc3/cli.py` | 155 | 96 | 48 | 22 | **58.1%** |
| `rc3/confidence/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/confidence/assess.py` | 55 | 51 | 32 | 28 | **90.8%** |
| `rc3/data/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/data/understanding.py` | 299 | 232 | 164 | 111 | **74.1%** |
| `rc3/db.py` | 48 | 43 | 6 | 4 | **87.0%** |
| `rc3/decision/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/decision/contracts.py` | 116 | 111 | 42 | 37 | **93.7%** |
| `rc3/decision/engine.py` | 245 | 212 | 84 | 58 | **82.1%** |
| `rc3/decision/explanation.py` | 125 | 122 | 28 | 21 | **93.5%** |
| `rc3/decision/intelligence.py` | 52 | 51 | 28 | 26 | **96.2%** |
| `rc3/deploy/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/deploy/ops.py` | 220 | 198 | 48 | 31 | **85.4%** |
| `rc3/edksl/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/edksl/dependencies.py` | 23 | 22 | 8 | 7 | **93.5%** |
| `rc3/edksl/execution.py` | 88 | 69 | 38 | 25 | **74.6%** |
| `rc3/edksl/manifest.py` | 5 | 5 | 0 | 0 | **100.0%** |
| `rc3/edksl/matching.py` | 27 | 22 | 8 | 5 | **77.1%** |
| `rc3/edksl/methods.py` | 165 | 134 | 48 | 27 | **75.6%** |
| `rc3/edksl/registry.py` | 211 | 182 | 78 | 54 | **81.7%** |
| `rc3/edksl/schema.py` | 82 | 79 | 34 | 30 | **94.0%** |
| `rc3/edksl/signing.py` | 68 | 51 | 24 | 13 | **69.6%** |
| `rc3/evidence/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/evidence/engine.py` | 203 | 174 | 80 | 57 | **81.6%** |
| `rc3/forecast/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/forecast/engine.py` | 209 | 179 | 52 | 40 | **83.9%** |
| `rc3/forecast/hierarchy.py` | 78 | 69 | 30 | 22 | **84.3%** |
| `rc3/forecast/record.py` | 91 | 86 | 18 | 14 | **91.7%** |
| `rc3/governance/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/governance/admin.py` | 162 | 150 | 34 | 27 | **90.3%** |
| `rc3/identity/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/identity/gateway.py` | 41 | 26 | 8 | 1 | **55.1%** |
| `rc3/integration/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/integration/contracts.py` | 73 | 72 | 16 | 11 | **93.3%** |
| `rc3/knowledge/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/knowledge/library.py` | 350 | 307 | 116 | 85 | **84.1%** |
| `rc3/learning/__init__.py` | 3 | 3 | 0 | 0 | **100.0%** |
| `rc3/learning/loop.py` | 270 | 235 | 38 | 18 | **82.1%** |
| `rc3/learning/operational.py` | 302 | 260 | 72 | 45 | **81.6%** |
| `rc3/management/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/management/effectiveness.py` | 130 | 108 | 44 | 23 | **75.3%** |
| `rc3/market/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/market/intelligence.py` | 146 | 130 | 38 | 25 | **84.2%** |
| `rc3/migrations/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/migrations/runner.py` | 138 | 126 | 32 | 24 | **88.2%** |
| `rc3/orchestration/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/orchestration/unified.py` | 112 | 109 | 20 | 11 | **90.9%** |
| `rc3/rules/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/rules/hierarchy.py` | 127 | 118 | 74 | 65 | **91.0%** |
| `rc3/rules/pilot.py` | 15 | 15 | 2 | 2 | **100.0%** |
| `rc3/rules/shadow.py` | 107 | 100 | 34 | 26 | **89.4%** |
| `rc3/security/__init__.py` | 4 | 4 | 0 | 0 | **100.0%** |
| `rc3/security/auth.py` | 165 | 137 | 54 | 30 | **76.3%** |
| `rc3/security/licensing.py` | 154 | 115 | 70 | 36 | **67.4%** |
| `rc3/security/vault.py` | 84 | 74 | 20 | 12 | **82.7%** |
| `rc3/seed.py` | 50 | 21 | 2 | 0 | **40.4%** |
| `rc3/service.py` | 416 | 256 | 146 | 91 | **61.7%** |
| `rc3/trust/__init__.py` | 2 | 2 | 0 | 0 | **100.0%** |
| `rc3/trust/workspace.py` | 348 | 296 | 90 | 66 | **82.6%** |
| `rc3/ui/__init__.py` | 0 | 0 | 0 | 0 | **100.0%** |
| `rc3/ui/server.py` | 221 | 77 | 48 | 11 | **32.7%** |
| `rc3/util.py` | 17 | 14 | 0 | 0 | **82.4%** |
| `rc3/verify_stack.py` | 114 | 0 | 16 | 0 | **0.0%** |
