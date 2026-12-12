# 01 — Baseline Forensic Audit Report

## 1. Archive Provenance & Cryptographic Identity
- **Source Archive**: `/home/user/Draft/SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip`
- **Source Size**: `12,233,799` bytes
- **Source SHA-256**: `ae084ffdfd5977a522f4351d64ab72b6b39f05828d5d8310e9932b27960ce188`
- **Read-Only Audit Extraction**: `/tmp/sezar_audit/extracted_workspace/` (`chmod -R a-w`, `1,020` raw files)
- **Active Working Copy**: `/home/user/Draft/working_copy/SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3/SUPER_SEZAR_RC3_PHASE1/`
- **Git Branch & Base Commit**: `arena/a9335c70-draft` @ `765709ed6a7e51d14c43e702f037552bee8addb2`

## 2. Baseline Pytest Measurement (Before Any Code Changes)
- **Raw Log**: `/home/user/Draft/engineering_reports/baseline_pytest_run.log`
- **Collected**: `654` items (`650 passed, 1 failed, 3 skipped, 149 subtests passed` in `436.95s`)
- **Single Baseline Failure Identified & Root-Caused**:
  1. `tests/test_phase1_no_change.py::test_every_baseline_file_is_byte_identical`:
     - `LOCALIZATION_COVERAGE.md` shipped in v3 with CRLF (`\r\n`) line endings (`SHA-256 97fa...`) instead of the frozen LF (`\n`) digest (`72567cf6ce4284ff2fb3d4e7f1b0c63b08f0d02cb5a2a02b85ca076e7ac215fd`) caused by `scripts/localization_coverage.py` running on Windows prior to packaging.
     - `verification/phase9/security_scan.json` is rewritten with a fresh UTC timestamp every time `verification/phase9/security_scan.py` executes, yet was omitted from `VOLATILE_RUN_RECORDS` in `tests/test_phase1_no_change.py`.
- **3 Baseline Skips Identified**:
  - `tests/test_phase1_ui.py` (1 browser test), `tests/test_phase11h2_browser.py` (1 test), `tests/test_rc2_localization_browser.py` (1 test): Legitimately skipped via `SkipTest: no Chromium/Chrome executable on PATH` in the air-gapped Linux sandbox.

## 3. Baseline Hygiene & Architectural Findings
1. **Bytecode & Cache Contamination**: The v3 archive shipped `213` `.pyc` / `__pycache__` / `.pytest_cache` files inside the delivery tree (`1,020` raw files -> `807` clean source/evidence files once stripped).
2. **Incomplete Brain Domains (`D01`–`D14`)**: Baseline `rc3/` implemented foundational contracts (migrations `0001`–`0008`, 5 knowledge kinds, 2 pure EDKSL methods, basic decision record store, L1 4-part explanation, basic forecast record/reconcile, and metadata-only learning proposals) without full `D01` data understanding, `D02` multi-dimensional/causal analytics, `D05` end-to-end decision engine, `D06` independent 13-part explanation engine, `D07` probabilistic/scenario/drift forecast engine, `D08` evidence/conflict engine, `D09` operational case manager, `D10` live engine-executing operational learning, `D11` exogenous-adjusted management effectiveness, `D12` licensed market intelligence, `D13` RBAC/config/workflow/hash-chained governance, `D14` AES-GCM vault + standalone auth/TOTP + offline Ed25519 licensing + multilingual Trust Workspace, or unified standalone orchestration/backup.
3. **Frozen Host Security Findings (Governed by `PHASE1_BASELINE_FREEZE_V2.json`)**:
   - `scripts/localization_coverage.py`: Writes OS-dependent line endings (`CR-L10N-01`).
   - `host/governance/licensing/verify_license.js`: Contains a dev fallback public key when `LICENSE_PUBLIC_KEY` is unset (`CR-SEC-01`).
   - `host/security/server.js`: Uses simulated MFA check in the legacy RC2 host (`CR-SEC-MFA`).
   - All `653` files in `phase1_docs/PHASE1_BASELINE_FREEZE_V2.json` were strictly preserved byte-for-byte, while Standalone Brain (`rc3/security/*`) implements zero-fallback Ed25519 licensing and real RFC 6238 TOTP MFA with zero runtime dependency on `host/`.
