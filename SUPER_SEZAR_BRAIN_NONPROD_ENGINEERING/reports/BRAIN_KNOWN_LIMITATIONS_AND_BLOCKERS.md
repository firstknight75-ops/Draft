# BRAIN_KNOWN_LIMITATIONS_AND_BLOCKERS

Updated for the completion artifact. Everything listed here is true of the code in this
repository; nothing is deferred silently.

## Blockers requiring an owner decision

| ID | Blocker | Why it blocks acceptance | What is needed |
|---|---|---|---|
| AUTH-BASE | `LOCALIZATION_COVERAGE.md` freeze mismatch (490 CRLF vs expected LF) | the archive-wide byte-identity gate can never go green while packaging rewrites line endings | authorize canonical-LF packaging and re-freeze, or exempt the file in writing |
| AUTH-C01 | no asymmetric signing key | `SHA256SUMS` proves integrity, not authorship; the license is a symmetric HMAC | assign key custodian and signing ceremony |
| AUTH-A01 | anchor-date governance in legacy worker | outside this artifact; legacy suite is blocked anyway | legacy authorization |
| AUTH-OPS | Trust provider not contracted | external AI path is fail-closed with no provider to accept | provider contract and test credentials |
| 0/4 | governance approvals | production remains LOCKED regardless of engineering | governance bodies |

## Legacy regression — BLOCKED, not passed

`verification/verify_overlay.sh` requires
`SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` with sha256 `2ff5c711c986af010e79de51d63ac707f5150301deba39ba957d51f9cb20bdf9`.
That archive is absent from this repository and is not fetchable, so the script exits 2 and the
664-test suite cannot run. The v1 report's "663/664" is therefore **not reproducible here** and
is reclassified BLOCKED. No test was skipped or excluded to make this look better — the suite
simply cannot be started.

## Functional limitations that remain

1. **One decision engine.** The intelligence cycle is demonstrated end to end for inventory
   replenishment (`brain.replenishment/v1`). No second engine proves the architecture
   generalizes.
2. **Skills are not loaded from packages.** `rc3/edksl/methods.py` holds two pure methods.
   `assert_pure_methods()` and `METHOD_VERSIONS` exist and the decision trace records skill
   version and digest, but nothing calls `assert_pure_methods()` during load, and there is no
   signed skill package or promotion path.
3. **Insufficient rows are not persisted.** Stale/invalid rows are returned to the caller with
   their `issues` and are not written to `evidence`, so the *gap itself* is not retained as
   auditable evidence. Recorded in the register, not fixed.
4. **Analytical depth.** Variance and market comparison are exact and evidence-backed; there is
   no trend decomposition, root-cause analysis or impact model, and the code says so in the
   returned `interpretation` field rather than inventing attribution.
5. **Confidence is a heuristic.** The score weights freshness, completeness, history depth and
   declared source authority. The weights are documented and every component is reported, but
   they are not empirically calibrated. The ceiling is `CORROBORATED`; `VERIFIED` is
   unattainable because provenance is operator-declared.
6. **Market intelligence is internal only.** Comparison works over ingested market evidence;
   there is no market feed, and none is fabricated when absent.
7. **Forecasting** offers four deterministic methods with walk-forward backtest. No seasonal,
   causal or ML model. MAPE is `None` when an actual is zero rather than reported as a number.

## Security limitations

1. **MFA is enforced, not mandated.** A reviewer/auditor who declares `totp_secret_b32` cannot
   act without a valid code (tested). A principal without one is reported as *unenrolled* in
   `health` but is still able to authenticate. Mandating enrolment is a governance decision.
2. **Two tokens can be one person.** `principals.json` proves possession of two secrets, not
   that two humans were involved. `actor != owner` is a governance check, not a cryptographic
   one.
3. **License is symmetric.** HMAC-SHA256 over canonical JSON with a deployment secret. It proves
   issuance by a secret holder offline; it does not prove authorship to a third party.
4. **Trust mapping crash window.** The reversible name mapping is written at `state='sent'` and
   wiped on success or caught failure. A process killed in that window leaves the mapping in
   `trust_requests`, which `Brain.backup` copies. No TTL or startup sweep exists yet.
5. **POSIX owner is inside the trusted base.** The service account can read storage and edit
   configuration; `_private()` enforces 0700/0600 and rejects symlinks, but cannot defend
   against the owner.
6. **No independent security review.** Controls are unit-verified only.
7. **`SEZAR_BRAIN_TOKEN` travels in the environment**, readable via `/proc` by the same UID and
   inherited by children. A `--token-file` path should replace it (not yet implemented).

## Environment caveat

The whole suite was executed on **Python 3.11.2 / SQLite 3.40.1**, the interpreter available in
this environment. The README documents 3.12. No 3.12-only syntax is used and the floor is
stated as 3.11, but **3.12 re-verification has not been performed** and is a release task.

## Out of scope by mandate

Application development, application integration, application interfaces, and application UI.
Nothing in this artifact integrates with SUPER SEZAR, and no application import exists in
`rc3/` (`IsolationTests` asserts this).
