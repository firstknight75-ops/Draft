# BRAIN GAP AND IMPLEMENTATION REGISTER

Every row is a change that exists in this artifact and is proven by an executed test.
No requirement is marked complete because a class or document exists.

Legend — **Status**: `IMPLEMENTED` (code + test), `PARTIAL`, `BLOCKED`, `OPEN` (needs authorization).

## Stage B — Core intelligence

| ID | Gap observed in v1 | Implementation | Acceptance criterion | Tests | Rollback | Status |
|---|---|---|---|---|---|---|
| RC3-BRAIN-01 | `schema.sql` created v1 only on an empty file and rejected any other version, so knowledge/case/forecast tables were unreachable for a running deployment | `migrate.py`, `schema_v2.sql`; v1 → v2 in place, idempotent, journal chain backfilled | fresh DB is v2; a v1 DB upgrades and re-upgrades cleanly; unknown version rejected | `SchemaMigrationTests` (3) | drop v2 tables, `PRAGMA user_version=1` | IMPLEMENTED |
| RC3-BRAIN-02 | no knowledge store; decisions could not consume a governing rule | `knowledge.py`; versioned documents, DRAFT/APPROVED/RETIRED, four-eyes approval, contextual applicability, expiry, conflict detection, provenance | draft never governs; only approved + in-force + in-context applies; conflicting approved versions fail closed | `KnowledgeTests` (7), `DecisionExplanationTests`, `CliOperationTests` | retire documents; delete `knowledge` rows | IMPLEMENTED |
| RC3-BRAIN-03 | journal was append-only but not tamper-evident | `audit.py`; per-row `prev_hash`/`entry_hash` chain, `verify()`, migration backfill | chain verifies; a forged row is detected by recomputation | `AuditChainTests` (2) | drop hash columns | IMPLEMENTED |
| RC3-BRAIN-04 | duplicate ingest journalled an event it did not perform | `store.ingest` journals `ingest` only on a real insert, `ingest_duplicate` otherwise | 3 identical ingests → 1 `ingest` + 2 `ingest_duplicate` | `AuditChainTests.test_ingest_duplicates_are_not_double_journalled` | n/a | IMPLEMENTED |
| RC3-BRAIN-05 | trace carried a fixed confidence string; no sufficiency gate | `confidence.py`; derived score with auditable components, `CORROBORATED` ceiling, staleness banded INSUFFICIENT | fresh evidence sufficient, stale evidence not; score decomposed; VERIFIED unattainable | `ConfidenceTests` (2), `DataUnderstandingTests` | revert to constant string | IMPLEMENTED |
| RC3-BRAIN-06 | replay recomputed with whatever skill was deployed; no drift detection | `engine.skill_identity`, trace records `skill_version`/`skill_digest`, replay raises `SKILL_VERSION_DRIFT` | recorded skill version present; simulated drift is refused with a named error | `DecisionExplanationTests.test_replay_detects_changed_engine_and_skill_drift` | ignore the recorded identity | IMPLEMENTED |
| RC3-BRAIN-07 | regression gate accepted the proposer's own expectations and could not fail a no-op | `_regress` executes baseline and candidate, records `changed`, returns `discriminating`; `NO_BEHAVIOURAL_EFFECT` is a non-passing state | a proposal that changes nothing does not adopt; a real change reports which case changed | `GovernedLearningTests` (3) | accept previous gate | IMPLEMENTED |
| RC3-BRAIN-08 | on-hand vs reorder point compared as binary floats (42 of 189 sampled inputs inverted at the boundary) | `engine.evaluate` uses `Decimal` at `prec=50`; skill result cross-checked against exact arithmetic | boundary case returns REPLENISH where float said HOLD; trace records `exact decimal (prec=50)` | `DecisionExplanationTests.test_boundary_arithmetic_is_exact` | restore float conversion | IMPLEMENTED |
| RC3-BRAIN-09 | unknown `kind` returned success with zero records | `data.intake` returns `validation_error`; `store.ingest` raises | typo'd kind is an error, zero evidence rows written | `DataUnderstandingTests.test_unknown_kind_is_rejected_not_silently_dropped` | return UNCLASSIFIED silently | IMPLEMENTED |
| RC3-BRAIN-10 | recommendation state was not separated from execution | trace carries `execution: PROHIBITED`; explanation states required approvals | every trace and explanation records PROHIBITED | `ConfidenceTests`, `DecisionExplanationTests` | n/a | IMPLEMENTED |
| RC3-BRAIN-11 | `explain()` was a thin 6-key view | `engine.explain` renders 23 sections including sufficiency, applied knowledge, decision rule, alternatives, risks, assumptions, approvals | all required sections present; reproducible from the trace | `DecisionExplanationTests` (3) | restore thin view | IMPLEMENTED |
| RC3-BRAIN-12 | proposal could not name the knowledge it derives from | proposal artifact records `origin_knowledge`, `baseline_policy` | artifact carries origin knowledge | `GovernedLearningTests` | n/a | IMPLEMENTED |

## Stage C — Learning lifecycle

| ID | Gap | Implementation | Acceptance | Tests | Status |
|---|---|---|---|---|---|
| Tests A–E | lifecycle existed as statuses only | full A–E executed through `store` and separately through the CLI (`verification/verify_cli_learning.py`) | baseline HOLD → adopt → REPLENISH → rollback → HOLD; replay reproduces the old trace | `GovernedLearningTests.test_full_lifecycle_A_to_E` | IMPLEMENTED |

## Stage D — Enterprise and management intelligence

| ID | Gap | Implementation | Acceptance | Tests | Status |
|---|---|---|---|---|---|
| RC3-BRAIN-13 | only constant-demand projection; no metrics, no backtest, no forecast/actual separation | `forecast.py`; NAIVE/MEAN/MOVING_AVERAGE/LINEAR_TREND, AUTO by walk-forward MAE, MAE/RMSE/bias/MAPE, separate `forecast_actuals` table | forecast never stored as actual; MAPE `None` when an actual is zero; AUTO picks lowest backtest error | `ForecastTests` (4) | IMPLEMENTED |
| RC3-BRAIN-14 | no case concept; identifying ≠ resolving was inexpressible | `cases.py`; OPEN→TRIAGED→ACTIONED→RESOLVED→CLOSED, append-only `case_events`, evidence validated on open and on resolve | cannot action an untriaged case, cannot close an unresolved case, history immutable | `CaseTests` (3) | IMPLEMENTED |
| RC3-BRAIN-15 | KPI movement alone was indistinguishable from effectiveness | `effectiveness.py`; objectives require context evidence, measures bounded by period, assessment separates observation/outcome/attribution | target reached → SUPPORTED; improving but below target → NOT_ESTABLISHED | `EffectivenessTests` (3) | IMPLEMENTED |
| RC3-BRAIN-18 | no validated configuration store; admin changes unaudited | `admin.py`; typed schema, reviewer-only, journals previous value, `effective()` merges defaults, `health()` snapshot | each type rejects invalid input; change is journalled with the prior value | `AdministrationTests`, `ConfigValidationTests` (4) | IMPLEMENTED |

## Stage E — Trust and security

| ID | Gap | Implementation | Acceptance | Tests | Status |
|---|---|---|---|---|---|
| RC3-BRAIN-16 | no license enforcement | `security.py`; HMAC-signed offline license (`brain.license/v1`), fail-closed verification, `--directory/license.json`, `SEZAR_LICENSE_SECRET` | valid license verifies; wrong secret, expiry, wrong customer, tampered payload all refused | `SecurityTests.test_license_round_trip_and_tamper`, `CliContractTests.test_unlicensed_vs_licensed_reporting` | IMPLEMENTED (symmetric; asymmetric release signing OPEN — AUTH-C01) |
| RC3-BRAIN-17 | no MFA | `security.totp`/`verify_totp` (RFC 6238, ±1 step); enforced for reviewer/auditor that declare `totp_secret_b32`; posture reported in `health` | enrolled reviewer cannot call the CLI without a valid code; posture lists unenrolled principals | `SecurityTests.test_totp_verification_and_skew`, `CliContractTests.test_mfa_is_enforced_for_enrolled_reviewer` | PARTIAL — MFA is enforced when provisioned; mandating enrolment for every deployment needs a governance decision |
| RC3-BRAIN-19 | errors were bare class names (`"error": "TypeError"`) | `__main__.error_code` maps exceptions to stable codes plus a message | malformed registry reports `INVALID_REQUEST` naming `token_sha256` | `CliContractTests` (3) | IMPLEMENTED |
| RC3-BRAIN-20 | malformed `principals.json` surfaced as `TypeError`/`KeyError` | `load_registry` validates every field with a named error | bad digest, bad role, missing key all produce actionable messages | `CliContractTests` (3) | IMPLEMENTED |
| RC3-BRAIN-21 | `--initialize` did not create the directory; README quickstart failed | `main()` creates the 0700 directory; missing registry explains the required setup; missing DB says to initialise | fresh directory initialises from the CLI | `IsolationTests.test_cli_entrypoint_creates_its_own_directory` | IMPLEMENTED |

## Still OPEN or BLOCKED — not claimed as complete

| Item | Why not closed | Owner action |
|---|---|---|
| Legacy 664-test regression | Baseline archive absent and unfetchable | Supply the archive or a checksum-verifiable URL |
| `LOCALIZATION_COVERAGE.md` freeze reconciliation | CRLF/LF packaging decision, AUTH-BASE | Authorize canonical-LF packaging |
| Four-eyes on the same human | Requires identity attestation beyond a token file | Define identity/attestation policy |
| Asymmetric release signing | Needs key custody, AUTH-C01 | Assign custodian and signing key |
| MFA mandatory for all deployments | Governance decision; enforced-when-provisioned today | Ratify policy, then enforce |
| Trust provider acceptance | No enterprise provider available here | Provider contract + test credentials |
| Application integration | Out of scope by mandate | Separate phase |
