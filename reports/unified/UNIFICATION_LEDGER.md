# SUPER SEZAR BRAIN v0.9 — Unified NONPROD Reconciliation Ledger

**Status:** UNIFIED NONPROD BUILD — CONDITIONALLY ACCEPTED — NONPROD (independent review verdict on `67afc2e`; findings closure in `ACCEPTANCE_FINDINGS_CLOSURE.md`; build record only, not a production sign-off)  
**Working branch:** `arena/50c0e895-draft` (session-fixed name; logical branch `release/super-sezar-brain-v0.9-unified-nonprod`)  
**Baseline commit:** `b5f546f5ecbcf168f6a213aad1f970ac5db45971`  
**Baseline branch:** `arena/8ccf5031-draft`  
**Environment:** NONPROD

## 1. Purpose and controls

This branch is the controlled workspace for producing one unified candidate from F01 plus only those independently verified improvements that are not already present and do not regress F01 behavior.

This ledger does not authorize production promotion, merging into `main`, closing pull requests, or deleting source branches. Source branches remain intact until the unified candidate, its verification evidence, and a branch-retention/deletion list have been reviewed.

## 2. Baseline

F01 is the sole starting point for this work. Its source commit is preserved as the parent of this branch. Existing F01 acceptance status remains **CONDITIONALLY ACCEPTED — F01 NONPROD**; this does not confer acceptance on the unified candidate.

## 3. Reconciliation findings recorded so far

### R3 recalculation / correction lineage

The R3 branch contains source changes and test coverage not shown in the corresponding F01 test module. The following R3 test methods were observed in `runtime/tests/test_02i_recalculation_ordering.py` and were not present in the F01 version of that file:

- `test_three_successive_corrections_trace_original_and_accepted_versions`
- `test_public_multi_predecessor_strategy_correction_coalesces_exactly`
- `test_two_forecast_corrections_preserve_all_calendar_inputs`
- `test_multiple_corrections_require_a_fresh_complete_manifest`
- `test_close_wrapper_failure_falls_back_to_closing_sqlite_handle`
- `test_failed_commit_and_rollback_discard_connection_and_release_lock`

The R3 source also differs materially in `reconciliation.py` and `store.py`. File presence and historical test logs are not proof that the R3 implementation can be transplanted safely into F01.

R3's own remediation report states **PARTIAL — SPECIFIC REMEDIATION GAPS REMAIN**. Its closure matrix leaves F-01 through F-05 partial, N-01 not tested, N-02 partial, and N-03 partial. It also identifies open latest-active-version projection, incomplete mutation coverage, unavailable authentic historical fixture, and untested native SQLite close failure.

**Disposition:** do not wholesale merge or cherry-pick R3. Perform function-level reconciliation against F01, preserve F01 behavior, port only individually justified deltas, and add the missing tests to the unified candidate. Re-run all affected and full regression tests in the target Arena environment.

### Other candidate lines

- `work/brain-learning-recovery-20261217`: comparison reports it behind F01; no unique ahead commits in that comparison.
- `engineering/uia02-uia03-acceptance`: comparison reports it behind F01; no unique ahead commits in that comparison.
- `engineering/cli-contract-runtime-enforcement`: comparison reports it behind F01; no unique ahead commits in that comparison.
- `acceptance/v4-evidence-verification`: one commit ahead of F01, adding `SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING_V4.zip`; treat as evidence/archive input, not source-code integration.
- `engineering/prompt-02i-r2-correction-lineage` and `engineering/prompt-02i-r3-design-and-test-closure`: retain for focused functional/evidence reconciliation. Their branch histories are divergent from F01; ancestry counts alone do not establish code equivalence.

These are point-in-time comparisons and must be refreshed before final branch cleanup.

## 4. Required work before candidate acceptance

1. Complete a source-level reconciliation of R2 and R3 against F01, including `reconciliation.py`, `store.py`, `forecast.py`, exact-input handling, recalculation ordering, and all associated tests.
2. Resolve every original finding and mutation-test survivor that affects the selected behavior; distinguish unrecoverable historical evidence from reproducible product defects.
3. Verify the latest-active-version projection and all relevant calculation variants.
4. Run focused tests, the complete runtime regression, package/catalog checks, CLI verifiers, and manifest verification in the intended Arena runtime. Preserve exact commands, environment versions, exit codes, and raw logs.
5. Update stale delivery manifests, source package references, schema/version declarations, test counts, and SHA-256 inventories from the final tree.
6. Produce a clean export ZIP and independently verify its contents, file count, and SHA-256.
7. Conduct an independent acceptance review of the exact final commit and archive.

## 5. Current gate

**UNIFIED CANDIDATE: CONDITIONALLY ACCEPTED — NONPROD** (independent review verdict on the first-build commit `67afc2e`; findings closure recorded in `ACCEPTANCE_FINDINGS_CLOSURE.md`)  
**FUNCTIONAL RECONCILIATION: COMPLETE** (source-level R2/R3 reconciliation recorded in `RECONCILIATION_AND_IMPLEMENTATION_PLAN.md` §4)  
**FULL TEST SUITE: PASS — 440 runtime tests across 40 modules (F01 baseline 417 across 39), 2 shards, exit 0** (`reports/unified/evidence/unified-full/`)  
**MUTATION VALIDATION: PASS — M01–M13 = 13/13 behavioural DETECTED** (closure-corrected harness; reconstructed selectors; M06/M09/M13 replacement definitions corrected)  
**PACKAGE EXPORT: CREATED & VERIFIED** — `SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip`, 184 members, SHA-256 recorded in `reports/unified/evidence/zip_integrity.json` (see `ACCEPTANCE_FINDINGS_CLOSURE.md` for the closure build digest), reproducible  
**INDEPENDENT ACCEPTANCE: COMPLETED — CONDITIONALLY ACCEPTED — NONPROD** (external report `INDEPENDENT_ACCEPTANCE_REVIEW.md`, not in this repository; original verdict preserved)  
**FINDINGS CLOSURE: COMPLETED** (F1–F6; see `ACCEPTANCE_FINDINGS_CLOSURE.md`)  
**PRODUCTION: LOCKED**

## 6. Incorporated changes (source-verified only)

1. `runtime/rc3/independent/reconciliation.py` — `_latest_active_projection()` and
   `latest_active_versions` key in `Reconciliation.impacts()` (new, genuine gap in F01/R3).
2. `runtime/rc3/independent/reconciliation.py` — ported R3 defensive duplicate-predecessor
   guard in `_correct` (reachable via legacy hand-seeded `ingest_conflict` records;
   classification revised from obsolete to incorporate after empirical probe).
3. `contracts/brain.reconciliation.v1.schema.json` — repaired drift: declared
   `calculation_transitions`, `latest_active_versions`, `lineage_references`,
   `lineage_review_required`.
4. `runtime/tests/test_02i_unified_lineage_projection.py` — 23 newly authored
   (reconstructed, labelled) tests (20 at first build + 3 closure tests: two
   `impacts()` F01-difference tests and the deterministic M10 test).
5. Docs/manifests refreshed; `SHA256SUMS` regenerated (183 entries, coverage == `git ls-files`).
   Acceptance-closure updates are listed in `ACCEPTANCE_FINDINGS_CLOSURE.md` (F1–F6).

All other R2/R3 deltas were classified as already implemented in F01, superseded,
obsolete, or incompatible→redesign (details in `RECONCILIATION_AND_IMPLEMENTATION_PLAN.md` §4–5).
No test result from a source branch is represented here as a fresh run on this branch;
see `UNIFIED_BUILD_ACCEPTANCE_REPORT.md` §9–§10 for exact commands, counts, exit codes and logs.
