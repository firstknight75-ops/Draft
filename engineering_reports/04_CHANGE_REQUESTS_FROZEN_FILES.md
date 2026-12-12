# 04 — Formal Change Requests for Frozen Baseline Files (`BLOCKED_AUTHORIZATION`)

Per governance rules and `tests/test_phase1_no_change.py`, all `653` files listed in `phase1_docs/PHASE1_BASELINE_FREEZE_V2.json` are immutable without explicit Platform Owner freeze re-anchoring (`v3`). Rather than violating the freeze, Standalone Brain eliminates runtime reliance on the affected legacy `host/` files inside `rc3/` and records formal Change Requests below.

---

## `CR-L10N-01` — Force LF (`newline="\n"`) in `scripts/localization_coverage.py`
- **Status**: `BLOCKED_AUTHORIZATION` (Frozen in `PHASE1_BASELINE_FREEZE_V2.json`)
- **Target File**: `scripts/localization_coverage.py`
- **Finding**: Writes `LOCALIZATION_COVERAGE.md` using `Path.write_text(...)` without `newline="\n"`, causing CRLF drift when executed on Windows hosts.
- **Proposed Patch**: Pass `newline="\n"` in `write_text(..., encoding="utf-8", newline="\n")`.
- **Current Mitigation**: `LOCALIZATION_COVERAGE.md` restored to exact frozen LF SHA-256 (`72567cf6ce4284ff2fb3d4e7f1b0c63b08f0d02cb5a2a02b85ca076e7ac215fd`).

---

## `CR-SEC-01` — Remove Dev Public-Key Fallback in Legacy `host/governance/licensing/verify_license.js`
- **Status**: `BLOCKED_AUTHORIZATION` (Frozen in `PHASE1_BASELINE_FREEZE_V2.json`)
- **Target File**: `host/governance/licensing/verify_license.js`
- **Finding**: Legacy RC2 Node licensing helper falls back to an embedded development public key when `LICENSE_PUBLIC_KEY` is unset in non-strict environments.
- **Proposed Patch**: Require explicit `LICENSE_PUBLIC_KEY` PEM in all environments and fail closed (`process.exit(2)`) when absent.
- **Standalone Brain Mitigation (Active Now)**: `rc3/security/licensing.py` (`BrainLicenseEnforcer`) implements pure fail-closed Ed25519 verification with **zero hardcoded keys** and **zero fallback keys**, while remaining wire-compatible with `host/governance/licensing/codes.mjs` (`verifyCode`).

---

## `CR-SEC-MFA` — Replace Simulated MFA Check in Legacy `host/security/server.js`
- **Status**: `BLOCKED_AUTHORIZATION` (Frozen in `PHASE1_BASELINE_FREEZE_V2.json`)
- **Target File**: `host/security/server.js`
- **Finding**: Legacy RC2 gateway `:8787` accepts a non-cryptographic MFA flag in local demo mode.
- **Proposed Patch**: Delegate MFA verification to RFC 6238 TOTP secrets stored in an encrypted vault with replay-window tracking.
- **Standalone Brain Mitigation (Active Now)**: `rc3/security/auth.py` (`StandaloneIdentityStore`) implements PBKDF2-HMAC-SHA256 (`310,000` iterations) + real RFC 6238 TOTP-SHA1 verification backed by AES-256-GCM encrypted TOTP seeds in `rc3_secret_vault`, issuing standalone `rc3s_...` tokens with zero reliance on `host/security/server.js`.
