# 10 — Enterprise AI Trust Workspace Verification (`D14`)

## 1. Security & Privacy Guarantees Verified (`tests/test_phase1_d14_security_and_trust.py`)
1. **Local Offline Operation**: Runs 100% locally inside `rc3/trust/workspace.py` backed by SQLite (`rc3_trust_entities`, `rc3_trust_calls`, `rc3_trust_audit`) and `AES-256-GCM` + `HMAC-SHA256` derived via `HKDF-SHA256` from `RC3_VAULT_MASTER_HEX`.
2. **Zero-Digit Deterministic Tokenization**: Protected entities (`COMPANY`, `CUSTOMER`, `SUPPLIER`, `EMPLOYEE`, `PRODUCT`, `BRAND`, `BRANCH`, `PROJECT`, `BANK_ACCOUNT`, `CONTRACT`) encode to `[[TRUST_<TYPE>_<6ALPHA>]]` (e.g., `[[TRUST_CUSTOMER_AAAAAA]]`) containing **zero digits**, eliminating regex/numeric collisions with business quantities, currency amounts, percentages, or ISO dates.
3. **Multilingual Entity & Prefix Handling**: Verified across **Arabic** (`شركة النور للتجارة`, morphological prefixes `ال`/`و`/`ب`/`ل`), **Kurdish Sorani** (`کۆمپانیای ئاسۆ سلێمانی`), **English** (`Zagros Pharmaceutical Distribution`), and mixed-language JSON payloads + registered aliases.
4. **Strict Structural, Numeric & Date Invariants**: `_extract_invariants` verifies that every numeric literal, percentage, ISO date, and JSON key/shape outside protected names is 100% preserved across `encode()` and `restore()`.
5. **Authorized Restoration Gate**: Callers lacking `trust:restore` (`analyst`, `outsider`, cross-tenant users, or unverified-MFA sessions) raise `TrustRestorationForbiddenError` (`HTTP 403`) and record a hash-chained denial event containing zero raw entity names.
6. **Fail-Closed Tamper & Leak Rejection**:
   - Missing vault key, unavailable mapping store, or tampered ciphertext -> `TrustFailClosedError` (`HTTP 503`).
   - External AI response mutating any numeric value (`125000.50` -> `129000.50`) or leaking any protected real name -> `TrustFailClosedError` (`external_ai_numeric_tamper` / `external_ai_name_leak`).
   - Core Brain engines (`UnifiedBrainOrchestrator`) catch `TrustFailClosedError`, mark `external_ai_assist={"status": "skipped_fail_closed"}`, and complete deterministic local forecasting, decisioning, explanation, and case creation uninterrupted.
7. **Static Anti-Bypass Proof**: `verify_no_external_ai_bypass()` scanned all `129` Python files across `rc3/` and `brain/` -> `{"ok": true, "scanned_files": 129, "violations": []}`.
