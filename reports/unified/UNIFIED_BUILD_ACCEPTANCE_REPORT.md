# SUPER SEZAR BRAIN v0.9 — UNIFIED NONPROD BUILD ACCEPTANCE REPORT

**Mode:** NONPROD
**Working branch:** `arena/50c0e895-draft` (logical task branch `release/super-sezar-brain-v0.9-unified-nonprod`; branch name is fixed by the session and was not renamed or switched)
**Final product commit:** `2f7bf36` (package tree `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/` is unchanged in all later commits; verified clean against the delivery ZIP).
**Final report/evidence commit:** `d04f42436b8af1afeb811cc510e78a2665baa899` (adds `reports/unified/*` and the delivery ZIP; no product changes).
**Later commits on this branch (if any) are docs-only wording fixes and are listed by `git log`.**
**Original F01 baseline:** `b5f546f5ecbcf168f6a213aad1f970ac5db45971`
**Acceptance status for this build:** **UNIFIED NONPROD BUILD — READY FOR INDEPENDENT ACCEPTANCE** (all 8 criteria below met; see §14)
**Production:** **LOCKED**

---

## 1. Final commit and history

| Item | Value |
|---|---|
| Branch | `arena/50c0e895-draft` (session-fixed name; logical equivalent `release/super-sezar-brain-v0.9-unified-nonprod`) |
| F01 baseline | `b5f546f5ecbcf168f6a213aad1f970ac5db45971` — confirmed ancestor of HEAD |
| Build commits (oldest → newest) | `5608462` (initial ledger, pre-existing) → `e26c993` (projection + contract drift + defensive guard + tests) → `2f7bf36` (docs, manifest, SHA256SUMS; **final product tree**) → `d04f424` (acceptance report, evidence, delivery ZIP) |
| Working tree | clean except this report and the `reports/unified/` evidence artifacts, which are committed with it |

`git merge-base --is-ancestor b5f546f5ecbcf168f6a213aad1f970ac5db45971 HEAD` → exit 0.

## 2. Incorporated source branches (exact tip commits at reconciliation time)

All source branches were fetched (`git fetch origin '+refs/heads/*:refs/remotes/origin/*'`) before comparison.

| Source branch | Tip commit | Relation to F01 | Incorporated? |
|---|---|---|---|
| `main` | `7188913` | contained in F01 (0 ahead / 15 behind) | already in F01 — no separate incorporation |
| `acceptance/nonprod-integration` | `943ec38` | contained (0 ahead / 1 behind) | already in F01 |
| `engineering/cli-contract-runtime-enforcement` | `76efab7` | contained (0 ahead / 10 behind) | already in F01 |
| `brain/d06-explanation-trace-binding` | `613da77` | contained (0 ahead / 7 behind) | already in F01 |
| `brain/d08-confidence-governance-fix` | `1d20255` | contained (0 ahead / 8 behind) | already in F01 |
| `reconciliation/exact-input-lineage-port-v1` | `d4481c6` | contained (0 ahead / 230 behind) | already in F01 |
| `migration/02e-02i-reconciliation` | `b045d08` | contained (0 ahead / 366 behind) | already in F01 |
| `engineering/prompt-02i-r2-correction-lineage` | `f3f22cf` | divergent (66 ahead / 218 behind) | only individually verified deltas; see §3 |
| `engineering/prompt-02i-r3-design-and-test-closure` | `e7171c0` | divergent (67 ahead / 218 behind) | one ported guard + test gaps closed; see §3 |
| `engineering/prompt-02i-recalculation-ordering` | `f044e27` | divergent (69 ahead / 218 behind) | already superseded by F01 equivalent; no net new delta |
| `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac` | divergent (63 ahead / 218 behind) | already superseded by F01 equivalent |
| `brain-only/completion` | `b835b44` | divergent (284 ahead / 217 behind) | no unique relevant files beyond pre-F01 state — excluded |

Source-level (not report-level) function reconciliation for R2/R3 is recorded in
`reports/unified/RECONCILIATION_AND_IMPLEMENTATION_PLAN.md` §4: every R3 function exists in
F01, and F01 adds ten functions not present in R3. R3 deltas were classified as
superseded/obsolete except for the items in §3.

## 3. Files and functionality incorporated (only these product changes)

1. `runtime/rc3/independent/reconciliation.py`
   - **Latest-active-version projection** (genuine gap in F01 and R3): new
     `_latest_active_projection(conn, report)` derived from the
     company-scoped `evidence_impact_review` journal; `Reconciliation.impacts()`
     now returns an additional key `latest_active_versions`:
     `[{object_id, kind, active_version_id, superseded_versions, correction_id,
     request_sequence, receipt_sequence}]`. Read-only, deterministic, no schema
     change. Verified by tests in §4.
     *(Acceptance closure F6: the unused `transitions` parameter was removed from
     the internal helper; see `ACCEPTANCE_FINDINGS_CLOSURE.md`.)*
   - **Defensive duplicate-predecessor guard** (ported from R3 `_correct`):
     `if len(set(old)) != len(old): raise ValueError("duplicate predecessor evidence reference")`.
     Classification revised from "obsolete" to "incorporate" after an empirical
     probe showed a legacy/hand-seeded `ingest_conflict` journal event with
     `existing_evidence: [eid, eid]` is accepted by `Reconciliation.read()` and
     reaches `_correct` (`withdraw`). This guards a previously unguarded path.
2. `contracts/brain.reconciliation.v1.schema.json`
   - Declares fields F01 already emits but the contract omitted:
     `impact.calculation_transitions`, `impact.latest_active_versions`,
     `consumerDependency.lineage_references`, `consumerDependency.lineage_review_required`.
     Live payloads now validate with 0 errors under both `#/$defs/impact` and
     `#/$defs/consumerDependency`. This repairs real contract drift.
3. `runtime/tests/test_02i_unified_lineage_projection.py` — **new, 23 tests**
   (explicitly labelled *newly authored / reconstructed*, not authentic R2/R3 evidence;
   20 at first build + 3 added in the acceptance findings closure: the two
   documented `impacts()` F01 differences and the deterministic M10 test).
4. Documentation and delivery metadata refreshed (see §7).

## 4. Deliberate exclusions and reasons

| Candidate | Reason for exclusion |
|---|---|
| R3 `_correct` no-company-filter variant | F01 filters by company; accepting R3's shape would regress company isolation. |
| R3 unconditional `RECALCULATION_REQUIRED` | F01 conditions on applicability; R3 shape is a regression. |
| R3 2-tuple `_effective_lineage` | F01 returns 3-tuple with chain; R3 shape loses chain data. |
| R3 unscoped `_latest_recalculation_request` | F01 scopes by object + company; R3 shape is weaker. |
| R3 manifest without predecessor order / pending_correction | F01 manifest is strictly more complete and is what receipts bind to. |
| R3 older/smaller `brain.cli.v1.schema.json` | Removes `additionalProperties:false` and lacks operations; F01 is newer. |
| `brain-only/completion` unique commit deltas | Divergent branch carries pre-F01 blob states only; no unique relevant functionality. |
| `engineering/prompt-02i-recalculation-ordering{,-closure}` | No net delta beyond F01 equivalents. |
| Authentic R2-IR A–L fixture archive | Not present in any branch; reconstructed scenarios are labelled as such (§5). |

## 5. Findings matrix outcome

| Finding | Status | Evidence |
|---|---|---|
| Contract schema drift (`impact` / `consumerDependency`) | **RESOLVED** | schema updated; live payload validates 0 errors; test `test_impact_payload_satisfies_reconciliation_contract`; standalone schema check `validated 7 JSON Schemas` |
| Latest-active-version projection absent | **RESOLVED (new implementation)** | `_latest_active_projection`; tests `test_projection_*` (3) |
| R3 duplicate-predecessor guard reachable via legacy record | **RESOLVED (ported defensive guard)** | `test_legacy_duplicate_predecessor_conflict_is_rejected_defensively` |
| Mutation survivors M03/M04/M05/M07/M11/M12/M13 | **RESOLVED — 13/13 behavioural detections (closure-corrected)** | `reports/unified/evidence/mutation/mutation_results.csv`; `mutation_summary.json`; see §10 and `ACCEPTANCE_FINDINGS_CLOSURE.md` F1 (M06/M09/M13 replacement definitions corrected; detection now requires a behavioural assertion, not merely exit code ≠ 0) |
| M01/M02/M06/M08/M09/M10 selectors | **RESOLVED — recovered selectors, all DETECTED behaviourally** | same CSV (selectors labelled *reconstructed*, not original literals) |
| Missing A–L scenarios | **PARTIAL — authentic evidence unavailable; reconstructed coverage for A–E, I, J, L only** | `ReconstructedScenarioTests` covers A/B/C/D/E/I/J/L plus concurrency; **F, G, H, K have no reconstructed coverage**; authentic original A–L evidence is unavailable and historical R2/R3 branch records are not authentic execution of the original scenarios (see §13 and `ACCEPTANCE_FINDINGS_CLOSURE.md` F2) |
| Native SQLite close failure test | **PASS** (pre-existing F01 test) `test_close_wrapper_failure_falls_back_to_closing_sqlite_handle` |
| R3 "untested native close" open item | **CLOSED** by executing the F01 test in this environment (matrix item 13) |

Remaining / open items are listed in §13.

## 6. Test coverage: original vs reconstructed

**Original (authentic, present in F01 tree, unchanged):** 417 tests across **39**
modules (corrected in the acceptance closure; the first-build text said "40 modules").
These ran unmodified in this environment as the unified full regression; the unified
candidate total is **440 tests across 40 modules** (417 F01 + 23 newly authored in
`test_02i_unified_lineage_projection.py`: 20 at first build + 3 added in the closure).

**Newly authored for the unified build (reconstructed, not historical):** 23 tests
in `runtime/tests/test_02i_unified_lineage_projection.py`:

- `UnifiedLineageProjectionTests` (6): projection across successive receipts, read-only
  determinism, foreign-company isolation, `impact` contract conformance, and the two
  documented `impacts()` behavioural differences from F01 (malformed same-company
  event with no calculation objects; malformed foreign-company event).
- `MutationSurvivorTests` (11): direct contract tests for M03, M04 (×2), M05 (×2),
  M07, M10 (deterministic evidence-order normalisation), M11, M12, M13, plus a
  structural selector-presence test for M01/M02/M06/M07/M09/M10.
- `ReconstructedScenarioTests` (6): reconstructed A/B/C/D/L sequential + stale request,
  E rejected, I withdrawn (blocks recalculation, allows acknowledge), J additional
  unrelated evidence, legacy duplicate-predecessor guard, concurrent same-key
  idempotency.

These are *not* the original R2/R3 tests and are reported separately. The original
historical R2/R3 test names/logs are not represented as fresh runs.
Authentic R2-IR A–L evidence is unavailable; reconstructed coverage exists only for
A, B, C, D, E, I, J and L. F, G, H and K have no reconstructed coverage.

## 7. Documentation and manifest refresh

- `README.md` — unified build section added (counts corrected in the acceptance closure:
  440 tests across 40 modules; F01 417 across 39).
- `COMPLETION_REPORT.md` — unified build note superseding stale "not executed" language
  (counts corrected in the closure).
- `docs/RECALCULATION_SCOPE.md` — projection contract and PASS status; closure adds the
  helper-signature note and the two documented `impacts()` differences from F01.
- `docs/OPERATING_V09.md` — schema 21 migration chain and unified verification environment.
- `docs/RECOMMENDATION_IDEMPOTENCY.md` — unified PASS status (historical NOT RUN retained as history).
- `docs/SQLITE_RUNTIME_REQUIREMENTS.md` — measured SQLite 3.40.1 defect + shim workaround;
  closure adds the measured `pycparser` lock deviation note.
- `provenance/UNIFIED_DELIVERY_MANIFEST.json` — new manifest (schema 21, 440 tests, M01–M13).
- `SHA256SUMS` — regenerated for all 183 tracked package files; coverage set equals
  `git ls-files` of the package (see §11).

## 8. Environment and dependency details

| Item | Value |
|---|---|
| Host | Arena sandbox, Linux, 2 vCPU |
| Python | 3.11.2 (system) |
| System SQLite | 3.40.1 — **insufficient** for the runtime's fail-closed JSON probe under `PRAGMA trusted_schema = OFF` |
| SQLite used for runs | 3.51.1 via `pysqlite3-binary==0.5.4.post2` exposed through a temporary `sqlite3` compatibility shim on `PYTHONPATH` |
| F01 evidence environment (historical) | Python 3.11.2, SQLite 3.54.1 |
| Other deps | cryptography 50.0.0, jsonschema 4.26.0, cffi 2.1.1, pycparser 3.12, referencing 0.37.0, attrs 26.1.0, rpds-py 2026.9.1, pytest 9.2.0 |
| Lock deviation (closure F5) | `requirements.lock.txt` / `verification/audit-test-requirements.lock.txt` are pinned for CPython 3.12 and require `pycparser==3.0`; the environment has `pycparser 3.12` on CPython 3.11.2. No package was installed or upgraded. Lock-exact CPython 3.12 is **NOT TESTED**; no exact lockfile-reproducibility claim is made. |

The SQLite substitution is an **environment** workaround only; no product file was
changed to accommodate it. `db.py`'s `trusted_schema = OFF`, the JSON expressions in
`schema_v*.sql`, and the runtime JSON probe are all unmodified. `pysqlite3-binary`
0.5.0–0.5.3 bundle SQLite 3.40.1 and do not help; only 0.5.4.post2 works.

## 9. Full verification matrix (16 items, all executed in this environment)

All commands below were executed on the final tree; logs are in `reports/unified/evidence/`.
`PYTHONPATH` for unittest items = `<shim>:<package>/runtime:<package>/runtime/tests`; `cwd` = package root.

| # | Item | Command | Ran | Exit | Status | Log |
|---|---|---|---|---|---|---|
| 1 | F01 regression | `python3 -m unittest tests.test_f01_precision_policy` | 14 | 0 | **PASS** | `matrix/01_f01_regression.log` |
| 2 | Full runtime regression (2 shards) | `SHARDS=2 python3 reports/unified/run_tests.py reports/unified/evidence/unified-full` | 440 | 0 | **PASS** | `unified-full/shard-{0,1}.log` |
| 3 | Correction lineage | `python3 -m unittest tests.test_02i_recalculation_lineage_r3` | 27 | 0 | **PASS** | `matrix/03_correction_lineage.log` |
| 4 | Recalculation ordering + scope | `python3 -m unittest tests.test_02i_recalculation_ordering tests.test_02h_recalculation_scope` | 18 | 0 | **PASS** | `matrix/04_recalculation_ordering_scope.log` |
| 5 | Exact-input lineage | `python3 -m unittest tests.test_02i_r_exact_inputs` | 8 | 0 | **PASS** | `matrix/05_exact_input_lineage.log` |
| 6 | M01–M13 mutation validation | `python3 reports/unified/mutation_validation.py` | 13 | 0 | **PASS** (13/13 behavioural DETECTED, closure-corrected; see §10) | `mutation/mutation_results.csv`, `mutation_summary.json`, `mutation_run.log` |
| 7 | CLI contract enforcement | `python3 -m unittest tests.test_cli_contract` + `python3 verification/check_cli_contract.py` | 10 | 0 | **PASS** | `matrix/07_cli_contract_enforcement.log`, `verifiers/check_cli_contract.log` (120 operations parity) |
| 8 | D06 trace binding | `python3 -m unittest tests.test_d06_explanation tests.test_d06_explanation_contract tests.test_d06_explanation_integration` | 7 | 0 | **PASS** | `matrix/08_d06_trace_binding.log` |
| 9 | D08 confidence governance | `python3 -m unittest tests.test_d08_confidence` | 11 | 0 | **PASS** | `matrix/09_d08_confidence_governance.log` |
| 10 | Recommendation idempotency | `python3 -m unittest tests.test_02f_recommendation_idempotency` | 11 | 0 | **PASS** | `matrix/10_recommendation_idempotency.log` |
| 11 | DB migration | `python3 -m unittest tests.test_governance_migration` | 7 | 0 | **PASS** | `matrix/11_db_migration.log` |
| 12 | Schema validation | `python3 -m unittest tests.test_sqlite_runtime_requirements tests.test_event_contracts` + `jsonschema Draft202012Validator.check_schema` on 7 contracts | 58 | 0 | **PASS** | `matrix/12_schema_validation.log`, `verifiers/schema_validation.log` |
| 13 | Transaction rollback / cleanup | 7 targeted rollback/close/commit tests (list in `run_matrix.py`) | 7 | 0 | **PASS** | `matrix/13_transaction_rollback_cleanup.log` |
| 14 | Concurrency / replay | 4 targeted concurrent receipt/manifest tests | 4 | 0 | **PASS** | `matrix/14_concurrency_replay.log` |
| 15 | Tamper detection / fail-closed | `python3 -m unittest tests.test_d14_trust_security` | 29 | 0 | **PASS** | `matrix/15_tamper_detection_fail_closed.log` |
| 16 | Package / manifest integrity | `sha256sum --strict -c SHA256SUMS` | 183 entries | 0 | **PASS** | `matrix/16_package_manifest_integrity.log` |

Machine-readable summary: `reports/unified/evidence/matrix/summary.json` (16/16 PASS).

### Standalone verifiers (additional, all exit 0)

`verification/check_cli_contract.py`, `verify_runtime.py`, `verify_cli_learning.py`,
`verify_forecast_cli.py`, `verify_workflow_cli.py`, `verify_management_effectiveness_cli.py`,
`verify_signed_source_cli.py`, `verify_representative_integration.py` — logs in
`reports/unified/evidence/verifiers/`.

`verification/test_release_security.py` — see §13 (run result recorded separately in its log).

### F01 pristine baseline (reference)

Re-run from a clean `git archive` of F01 (`b5f546f5`) in `/tmp/f01-tree`, same environment:
417 tests across 2 shards (209 + 208), both shards `OK`, exit 0, 1493 s.
Logs: `reports/unified/evidence/baseline-f01-pristine/`. This confirms the F01 baseline
is green in this environment independently of the unified changes.

## 10. Mutation validation detail (M01–M13)

Harness: `reports/unified/mutation_validation.py` (revised in the acceptance findings
closure F1). For each mutation it verifies the recovered selector matches the unified
source exactly once, applies the mutation in an isolated copy of `runtime/` +
`contracts/`, **compiles the mutated module**, and runs the focused regression set.
A mutation is `DETECTED` only when a behavioural test FAILS or ERRORS a genuine
assertion; syntax errors are `INVALID`, collection failures and process exits are
`ARTIFACT`, and the structural selector-presence test never counts as a behavioural
detection. Each row records `detection_kind`, `expected_detected_by` and the
`detected_by_expected_test` hit.

Result: **M01–M13 = 13/13 behavioural DETECTED**. Full table (original selector,
recovered selector, replacement, exit code, detection kind, detection detail)
in `reports/unified/evidence/mutation/mutation_results.csv` and
`mutation_summary.json`.

**Closure corrections to the first-build campaign (F1):**
- M13's first-build replacement `latest[object_id] = row["sequence"]` produced an
  `IndentationError` (zero tests ran). It was not a detection. The replacement is now
  `latest[object_id] = row["sequence"]; requests.append((row, details))`, which is
  syntactically valid and is detected by
  `test_m13_attestation_is_bound_to_latest_request_per_object`.
- M06's first-build replacement `raise SystemExit(0)` was artifact-prone. It is now
  `if False:` on the legacy-guard condition, detected by
  `test_legacy_request_requires_reissue_and_recalculation`.
- M09's first-build mutation left 70 transaction-wrapper errors. The replacement is
  now the faithful "COMMIT moved out of the try into `else:`", which is detected by
  `test_commit_failure_rolls_back_manifest_and_releases_connection` and
  `test_failed_commit_and_rollback_discard_connection_and_release_lock`.
- The harness now compiles the mutated module first, enumerates FAIL/ERROR ids and
  separates behavioural detection from syntax/process/collection artifacts.

**Important labelling:** the *recovered* selectors are reconstructed for the unified
source shape and are not the original literal R2/R3 selectors; reconstructed selectors
do not establish the authenticity of the original R2/R3 mutation definitions. The
original R3 branch record was M01/M02/M06/M07/M09/M13 NOT EXECUTED and M03/M04/M05/M11/M12
NOT DETECTED (historical branch log, not rerun). Under the unified candidate all 13
are behavioural detections; M04, M05, M07, M11 and M12 are detected only by the newly
authored `MutationSurvivorTests` (the original F01 tests exit 0 under those mutations).

## 11. Security / integrity results

| Check | Result |
|---|---|
| F01 precision policy tests | PASS (14) |
| CLI contract parity (`check_cli_contract.py`) | PASS — 120 operations |
| Contract JSON Schemas valid (7 files, Draft 2020-12) | PASS |
| Live `impact` payload vs `brain.reconciliation.v1.schema.json` | 0 errors |
| Live `consumerDependency` objects vs schema | 0 errors |
| Tamper detection / trust boundary tests | PASS (29) |
| `SHA256SUMS` strict check (183 entries) | PASS — exit 0 |
| `SHA256SUMS` coverage set == `git ls-files` of package | TRUE |
| Per-file SHA-256 recomputation mismatch | none |
| `truthful schema` / runtime SQLite probe unchanged | confirmed (no edits to `db.py` or `schema_v*.sql`) |

## 12. Package

| Field | Value |
|---|---|
| File | `SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip` (repo root) |
| Size | 541,910 bytes |
| SHA-256 | `638d81ade9677f374939989d0d4ab3ccf29a843a8fff643d94c6f324e035bf0f` |
| Members | 184 (183 package files + `SHA256SUMS`) |
| Top-level prefix | `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/` |
| `manifest_sha256` (package `SHA256SUMS` file digest) | `0b2050d3df5c1d4f3234a4e72bc4f73f13cbe488054f5e664b7b4c2d39179eaa` |

*Closure rebuild.* The ZIP was rebuilt in the acceptance-findings closure because the
tracked delivery changed (product docs, `reconciliation.py` helper signature, test
module, `SHA256SUMS`, manifest). Previous first-build ZIP: 538,743 bytes, SHA-256
`48ce7540ea90c4ed8484c9a6173cc754ea69e7baadccab413d96ef9271308420`, `manifest_sha256`
`0abf21428a1d617ace61f1fea8bc873c63a8fb94c70ef9d57166a0480ff3d1e3`. The rebuild is
reproducible: rebuilding again produced the same SHA-256 `638d81ad…`.

Integrity verification (independent):
- `zipfile.testzip()` → `None` (no corrupt members).
- ZIP member names == `git ls-files` of the package (sorted), 184 == 184.
- Extracted ZIP: `sha256sum --strict -c SHA256SUMS` → 183 `: OK`, exit 0.
- No `__pycache__`, `.pyc`, `/tmp/` or `.DS_Store` artifacts in the ZIP.
- **Reproducible:** rebuilt ZIP is byte-identical (same SHA-256) — deterministic
  ordering and fixed 1980-01-01 timestamps.
- Reproducibility/integrity record: `reports/unified/evidence/zip_integrity.json`.

The delivery ZIP digest is intentionally recorded outside the package to avoid a
self-referential digest cycle; `UNIFIED_DELIVERY_MANIFEST.json` records this.

## 13. Acceptance limitations (exact)

1. **Authentic R2-IR A–L evidence is unavailable.** No authentic original A–L
   scenario evidence exists in this checkout. Reconstructed tests cover only
   **A, B, C, D, E, I, J and L**; **F, G, H and K are NOT TESTED** and have no
   reconstructed coverage here. Historical R2/R3 branch records (R3 `A_L_SCENARIO_VALIDATION.csv`
   and R2 `MULTI_CORRECTION_ADVERSARIAL_MATRIX.csv`) are branch records and are **not**
   authentic execution of the original scenarios; they do not establish closure of the
   original A–L scenarios. No historical artifact was fabricated or substituted.
2. **SQLite shim substitution.** Runs used SQLite 3.51.1 via `pysqlite3-binary`
   rather than the host system SQLite 3.40.1. The package-pinned CPython 3.12
   environment was **NOT TESTED** in this sandbox. A target host must record its own
   SQLite version and probe result.
3. **`verify_v4_upgrade.py` and `verify_overlay.sh`** require pinned historical ZIP
   artifacts not present in the workspace → **NOT RUN** (consistent with F01, which
   also reported them NOT RUN for the same reason).
4. **`verification/test_release_security.py`** — **PASS** (22 tests OK, exit 0;
   log `reports/unified/evidence/verifiers/test_release_security.log`). Re-run in the
   closure pass on the final tree (log current as of the closure commit); it does not
   exercise the new projection module's security surface, which is covered by matrix
   items 6, 13, 14, 15.
5. **Mutation selectors reconstructed**, not the original literal R2/R3 selectors;
   reconstructed selectors do not establish the authenticity of the original R2/R3
   mutation definitions.
6. **Independent acceptance was performed against the first-build commit
   `67afc2e`**: verdict **CONDITIONALLY ACCEPTED — NONPROD**, report
   `INDEPENDENT_ACCEPTANCE_REVIEW.md` (external, not in this repository). This
   report is a build record, not a sign-off. Findings closure is recorded in
   `ACCEPTANCE_FINDINGS_CLOSURE.md`.
7. **NONPROD only.** No production promotion, no real ERP/provider integration, no
   second database or physical two-node deployment is claimed.
8. **`pycparser` lock deviation.** `requirements.lock.txt` / the audit lock pin
   `pycparser==3.0` for CPython 3.12; the verification environment is CPython 3.11.2
   with `pycparser 3.12`. Lock-exact CPython 3.12 is **NOT TESTED**; no exact
   lockfile-reproducibility claim is made.
9. **`contracts: 9` manifest count.** The manifest counts the 9 files under
   `contracts/`: **7 JSON Schemas** (`*.schema.json`) and **2 Markdown public
   contract documents** (`decision-intelligence.public.v1.md`,
   `management-effectiveness.public.v1.md`). It is not a count of JSON Schemas only.

## 14. Acceptance criteria assessment (8 criteria)

| # | Criterion | Status |
|---|---|---|
| 1 | Functional reconciliation of R2/R3 performed at source level | **PASS** |
| 2 | Verified functionality incorporated without regressing F01 | **PASS** (F01 regression + full suite green) |
| 3 | All findings resolved or explicitly recorded with disposition | **PASS** (remaining items in §13) |
| 4 | Full 16-item verification matrix executed and recorded | **PASS** |
| 5 | Original vs reconstructed test coverage separated and labelled | **PASS** |
| 6 | Docs/manifests/SHA256SUMS refreshed to match final commit | **PASS** |
| 7 | Fresh delivery ZIP created, verified, reproducible | **PASS** |
| 8 | Independence/provenance preserved; production locked | **PASS** |

## 15. Final status

**UNIFIED NONPROD BUILD — CONDITIONALLY ACCEPTED — NONPROD**

Independent acceptance review on the first-build commit `67afc2e`: verdict
**CONDITIONALLY ACCEPTED — NONPROD** (external report `INDEPENDENT_ACCEPTANCE_REVIEW.md`,
not in this repository; original verdict and evidence preserved unmodified).
Acceptance findings F1–F6 closed in `reports/unified/ACCEPTANCE_FINDINGS_CLOSURE.md`.

**PRODUCTION: LOCKED** — this is not a production approval.

---

*Evidence root: `reports/unified/evidence/` — `matrix/summary.json` (16 items),
`unified-full/` (440 tests, post-closure run), `unified-full-attempt1/` (first
post-closure run: 1 error, concurrency test fixture race, corrected and re-run),
`baseline-f01-pristine/` (F01 reference 417 tests),
`mutation/` (M01–M13, closure-corrected harness, `mutation_summary.json`),
`verifiers/` (standalone), `zip_integrity.json`.*
