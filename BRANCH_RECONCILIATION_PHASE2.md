# Historical Branch Reconciliation — Phase 2 Semantic Findings

**Repository:** `firstknight75-ops/Draft`  
**Audit branch:** `reconciliation/historical-branch-audit-v1`  
**Primary integration candidate:** `migration/02e-02i-reconciliation`  
**Comparison snapshot:** 2026-12-16  
**Scope:** semantic review of the Prompt 02F–02I stack and the later Exact Input / Correction Lineage / R3 branches.  
**Execution policy:** source and document inspection only. No tests, CI, generators, `--check`, migrations, merges, rebases, retargeting, or branch cleanup.

## 1. Executive finding

The migration branch contains meaningful ports and in several places expanded regression coverage for the older 02F/02H/02I stack. However, it does **not** contain the later exact-input manifest and multi-correction lineage implementation found on the separate 02I-R / R2 / R3 branches.

This is a material semantic gap. The migration branch's recalculation attestation checks the affected evidence dependency and calculation scope, but its `reconciliation.py` does not implement the immutable input manifest that binds each authorized predecessor identity to its exact typed input path, exact replacement, correction chain, and expected post-correction calculation input structure.

The separate R/R2/R3 branches must therefore be preserved as source material. Their changes cannot be merged wholesale: they were developed against the older schema-10 line, while migration has moved the current line through schema 18 and 19 and has stronger SQLite runtime initialization controls. The correct action is a selective, evidence-driven port and reconciliation, not a branch merge or cherry-pick campaign.

## 2. Branches and captured heads

| Branch | Captured head | Relationship to current migration work |
|---|---|---|
| `engineering/prompt-02f-recommendation-idempotency` | `cf0d97d363c7706d766d6e8f9eae5ec6aa7d3904` | Stacked legacy implementation; core port adapted to schema 18 |
| `engineering/prompt-02g-operational-route-catalog` | `ed3367e509ad6be2b414286668f1f76db8ab9dd7` | Generator source ported; current outputs intentionally not generated |
| `engineering/prompt-02h-recalculation-scope-integrity` | `9942bb993725fc8ff7157453413db1390367ac88` | Scope behavior ported and tests expanded |
| `engineering/prompt-02i-recalculation-ordering-closure` | `de29cac50d9e4eba819c6841cb695df4397c7425` | Ordering behavior ported and tests expanded |
| `engineering/prompt-02i-r-exact-input-integrity` | `014be96dcca9ff5c254948e691f759a11a906139` | Separate follow-up; exact-input manifest and adversarial test suite not ported |
| `engineering/prompt-02i-r2-correction-lineage` | `f3f22cf32b953a416071ababa66bf02c9efd38c9` | Separate follow-up; multi-correction lineage and manifest identity binding not ported |
| `engineering/prompt-02i-r3-design-and-test-closure` | `e7171c027e4cb3edbd85c3a5e3c0ef06b8f848d4` | Separate follow-up; three-step lineage, coalescence, transaction recovery and review evidence not ported |
| `migration/02e-02i-reconciliation` | `b045d08780070133908d655fce27548813abb3ec` | Current integration candidate; PR #13 OPEN / DRAFT / unmerged |

PR #6–#10 remain OPEN / DRAFT and stacked. The three separate follow-up branches (Exact Input, R2, R3) do not appear as heads of any PR in the current repository PR list. They have no recorded review/merge path in that list. Preserve them.

## 3. 02F — Recommendation idempotency

### Historical contract

The 02F closure report describes an optional caller-supplied key, actor/company scope, request fingerprint, immutable receipt, same-request replay, rejection of same-key/different-request reuse, and one SQLite transaction for decision + journal + receipt. It also documents the compatibility limitation that calls without a key retain the old non-idempotent behavior.

The original branch used schema 10. The migration branch correctly avoids colliding with the current UIA schema-10 migration and ports the receipt table as schema 18. The migration branch's schema-18 SQL is additive and the report records the additional legacy-decision preservation regression.

### File-level comparison

| Artifact | Legacy branch | Migration branch | Finding |
|---|---|---|---|
| `store.py` | blob `18991327b2f4f8b0f8f504850f0b982a135c7f18` | blob `b5ed2d7476597e1723fd2d6d2aae6bd92e2b4aff` | Not byte-identical; migration includes current-line changes |
| `schema_v10.sql` | blob `2fcc3434fbf2af8374f9a333317abd8c7de8bbbd` | blob `3baff10e74eed7a0d4c3d0190e1681fe9fe9f50b` at same path | Not byte-identical; migration schema sequence is remapped |
| `test_02f_recommendation_idempotency.py` | 10 test methods | 11 test methods | Migration version includes schema-17→18 and legacy-decision preservation/replay coverage |

The original report `reports/prompt-02f/RECOMMENDATION_IDEMPOTENCY_CLOSURE.md` is absent from the migration tree. Preserve it as historical evidence; do not copy it as a current acceptance report because its schema-10 and CI run claims belong to the legacy branch context.

**Disposition:** core behavior PORTED / ADAPTED; test coverage EXPANDED; historical report PRESERVE; current behavior NOT ACCEPTED by this audit.

## 4. 02G — Operational route catalog

- `reports/prompt-02g/route_inventory.py` is byte-identical across the 02G branch and migration branch (blob `b513299b21d261502e33c88bfc580e59dfb6a6ba`).
- `tests/test_route_inventory.py` is not byte-identical. Both versions contain five test methods; the migration version is an adapted current-line test.
- Migration adds 02E route-linkage source and tests, and deliberately does not copy the old generated CSV/JSON/report outputs because the current runtime and CLI differ.
- The old 02G branch has a bounded 85-route output and validation report. Those outputs are historical evidence for the old source snapshot, not current-source outputs.
- The 02G report explicitly limits its claim to 55 declared CLI operations plus 30 registered dynamic routes. It does not establish every public Python method, handler authorization, evidence eligibility, side-effect correctness, or complete concurrency/recovery behavior.

**Disposition:** generator PORTED (same blob); test suite ADAPTED; old catalog CSV/JSON/report PRESERVE as historical evidence; current catalog output NOT GENERATED and must not be represented as current.

## 5. 02H — Recalculation scope integrity

The legacy 02H report defines snapshot scope as company + snapshot kind + all normalized non-evidence inputs, and forecast scope as subject, series kind, training cutoff, window, model/publication and exact ordered forecast horizon.

The migration version of `test_02h_recalculation_scope.py` has nine test methods versus three in the original 02H branch. The migration additions include malformed/incomplete forecast and snapshot envelopes, publication identifiers, measure/temporal basis, and recursive/cycle-safe dependency traversal.

The legacy report `reports/prompt-02h/RECALCULATION_SCOPE_REPORT.md` is absent from the migration tree. Its CI evidence is tied to its old code commit and must remain historical, not be reused as proof for the adapted migration implementation.

**Disposition:** scope behavior PORTED / ADAPTED; tests EXPANDED; old report PRESERVE; current test status NOT RUN.

## 6. 02I — Recalculation ordering

The migration branch contains a materially expanded `test_02i_recalculation_ordering.py` (nine methods) compared with the original ordering branch (three methods). The migration version adds malformed journal/request/sequence fail-closed cases and multiple correction/object attestation cases.

However, the R3 branch's version of the same test file is a different nine-method suite. It covers:
- three successive corrections while preserving original and intermediate calculation identities;
- multi-predecessor public strategy correction coalescence;
- two forecast corrections while preserving calendar inputs;
- complete fresh-manifest requirements;
- close-wrapper fallback and failed commit/rollback connection handling;
- the original precomputed-output and newer-request ordering cases.

These test sets are complementary, not duplicates. Both must be preserved and reviewed together. The R3 test blob is `c096bd04ba4b4de0a10ed89e64f264187468219b`; migration test blob is `0ca071a9ff4f676d3cf372d48cd5247947457d8c`.

**Disposition:** ordering core PORTED; migration-specific malformed-event tests PRESERVE; R3 tests NOT PORTED and must be reconciled into a unified current-line suite.

## 7. 02I-R — Exact input integrity: critical missing port

The separate Exact Input Integrity branch adds `runtime/tests/test_02i_r_exact_inputs.py` (blob `34f65a061fc3a2df9d9822b9b123f1cee6d6e1e7`, eight test methods). This file is absent from the migration branch (GitHub contents lookup returned NOT_FOUND at the migration ref).

The test suite covers:
- rejecting additional or unrelated evidence without attestation or receipt;
- preserving nested input locations, order and multiplicity;
- rejecting moved, removed, duplicated, unauthorized, or substituted evidence references;
- rejecting changes to non-evidence calculation parameters;
- requiring reissue and fresh calculation for legacy unbound requests;
- concurrent registration and competing manifests;
- rollback on manifest/receipt and commit failures;
- preserving request-key availability after exact-comparison failure.

The source implementation adds helpers absent from migration's `reconciliation.py`, including `_calculation_inputs`, `_evidence_locations`, `_effective_lineage`, `_input_manifest`, `_expected_inputs`, `_manifest_matches`, `_manifest_dependencies`, and `attest_recalculation`.

Migration's `reconciliation.py` blob is `c989c6bc84c9b9be1d0203ebceacfa1f450d5619`; the Exact Input branch blob is `a0998735c3dc5539d4d14511eb7f1e7278397dcc`; R3 is `8027ece2e11a2c1863d74ef3624cc5e1ff47daec`. Migration's source has no `input_manifest`, `input_manifest_sha256`, or `_input_manifest` implementation.

The Exact Input report explains the core invariant: only explicitly authorized evidence paths may be replaced, and the expected calculation inputs must match the exact original structure after those authorized substitutions. A calculation with extra evidence can still create its own snapshot, but it cannot attest or record that snapshot as the authorized recalculation.

**Disposition:** NOT PORTED — CRITICAL. Preserve branch, test file, remediation report, adversarial matrix, reproduction commands and logs. A source-level port into the current migration architecture is required before recalculation lineage can be considered complete.

## 8. 02I-R2 / R3 — Multi-correction lineage and proof integrity

### R2 additions

R2 extends the exact-input manifest to resolve active correction chains at each typed input path, preserve original inputs and each authorized edge, and bind the resulting exact structure to the original impact. It states that generation and receipt validate the frozen manifest against current lineage. The R2 report identifies remaining gaps, including full independent mutation sensitivity, a dedicated multi-correction forecast test, the full manifest identity mismatch matrix, public multiple-predecessor coverage, and the complete A–L scenario matrix. The reviewer multiprocess harness could not create its local manager socket.

### R3 additions

R3 extends the source with:
- walking authorized evidence edges back to earlier evidence identities;
- tracing three successive corrections and two completed intermediate recalculations;
- allowing distinct predecessor slots in one collection to coalesce only when authorized edges converge at the same terminal through the same final correction;
- preserving original slot records and unrelated inputs/order;
- rejecting duplicate original references and duplicate submitted replacement identities;
- reporting calculation transition links and affected calculation IDs;
- transaction cleanup hardening for rollback/connection-close failure.

R3's `reconciliation.py` includes `_affected_calculations` in addition to the manifest/lineage helpers. The R3 `test_02i_recalculation_ordering.py` is a separate expanded suite, not equivalent to the migration test suite.

### Acceptance and evidence limitations

R3 is explicitly **PARTIAL**, not accepted. Its closure matrix records F-01 through F-05 as PARTIAL; N-01 NOT TESTED; N-02 and N-03 PARTIAL. The report says the latest-active-version projection remains open, the original mutation campaign remains partial, a native SQLite close failure was not tested, and the later R2-IR evidence package was not available for independent hash verification. It explicitly requires a fresh independent review.

**Disposition:** R2/R3 behavior NOT PORTED; preserve all branches and evidence. Do not represent R3 as accepted or fully verified.

## 9. Conflicting transaction-wrapper implementations — do not replace wholesale

The current migration `runtime/rc3/db.py` (blob `760b25631e5a4554660aeea7c4eb806fd8260772`) includes security/runtime controls absent from the R3 version:
- minimum SQLite version check;
- JSON1 capability probe;
- `PRAGMA trusted_schema = OFF`;
- `PRAGMA secure_delete = ON`;
- `PRAGMA temp_store = MEMORY`;
- re-entrant lock and nested savepoint support.

The R3 `db.py` (blob `92f3834eadcae1ccc791dc0cd828d323e898eec4`) contains stronger failure cleanup around COMMIT/ROLLBACK and connection disposal, but lacks those runtime validation/PRAGMA controls and does not preserve the migration wrapper's nested savepoint structure.

The migration wrapper executes COMMIT in the context manager's `else` branch, outside the `try` body that catches exceptions from the yielded operation. Therefore a COMMIT failure is not handled by the same rollback path. R3's wrapper puts COMMIT inside the guarded try and attempts rollback/connection disposal on failure.

This is a real conflict:
- Do not copy the R3 `db.py` over migration's file.
- Preserve migration's runtime security checks and nested transaction behavior.
- Port and review the COMMIT-failure/rollback/connection-disposal semantics into the current wrapper as a targeted change.
- Retain tests for both the migration wrapper's security initialization and R3 failure recovery.
- Do not execute these tests without explicit authorization.

## 10. Schema and architecture incompatibility

The 02F/Exact Input/R2/R3 branches are based on the older schema-10 package line. Migration has moved recommendation idempotency to schema 18 to avoid collision with the current UIA schema-10 through schema-17 sequence, and it adds schema 19 for the durable execution outbox.

Therefore:
- no wholesale merge of R/R2/R3 into migration;
- no replacement of migration schema files with legacy schema-10 files;
- no cherry-pick until source dependencies and schema assumptions are mapped;
- exact-input and lineage behavior should be ported at the source/API level, then adapted to the current schema 18/19 architecture;
- preserve the distinction between the schema-18 recommendation receipt and schema-19 execution outbox.

## 11. Historical evidence and report artifacts

The following legacy report paths are absent from the migration tree and should remain retrievable from their source branches:
- `reports/prompt-02f/RECOMMENDATION_IDEMPOTENCY_CLOSURE.md`
- `reports/prompt-02g/OPERATIONAL_ROUTE_CATALOG.csv`
- `reports/prompt-02g/ROUTE_CATALOG_REPORT.md`
- `reports/prompt-02g/ROUTE_CATALOG_VALIDATION.json`
- `reports/prompt-02h/RECALCULATION_SCOPE_REPORT.md`
- `reports/prompt-02i-r/ADVERSARIAL_INPUT_MATRIX.csv`
- `reports/prompt-02i-r/EXACT_INPUT_INTEGRITY_REMEDIATION_REPORT.md`
- the complete `reports/prompt-02i-r2/` report/evidence directory;
- the complete `reports/prompt-02i-r3/` report/evidence directory.

These are not automatically safe to copy into the current migration branch as current reports. Their code commits, test runs, manifests and environment details belong to the historical branch snapshots. Preserve them as historical evidence and create new current-line evidence only after an explicitly authorized execution and independent review.

## 12. Consolidated disposition matrix

| Capability / artifact | Current migration status | Required action | Cleanup status |
|---|---|---|---|
| 02F recommendation idempotency | PORTED / schema 18 adaptation | Review source and authored tests; retain legacy migration regression | KEEP legacy branch and report |
| 02G route generator | Generator blob identical; test adapted | Retain generator/test; generate current outputs only when authorized | KEEP branch and old outputs |
| 02H calculation scope | PORTED / expanded tests | Review semantics and later lineage interaction | KEEP legacy report |
| 02I generation ordering | PORTED / expanded but different test set | Combine migration tests with R3-specific cases | KEEP all 02I variants |
| 02I-R exact input manifest | NOT PORTED | Port to current architecture; include exact-input tests | KEEP |
| 02I-R2 multi-correction lineage | NOT PORTED | Port correction-chain resolution and manifest binding | KEEP |
| 02I-R3 multi-predecessor coalescence | NOT PORTED | Port selectively; preserve original slot identity and order | KEEP |
| R3 transaction failure recovery | NOT PORTED / conflicts with migration db.py | Targeted integration with migration security controls | KEEP |
| 02F/02G/02H/R/R2/R3 historical reports | Absent from migration tree | Preserve as branch evidence; do not relabel as current | KEEP |
| Schema 18/19 migration line | Current migration architecture | Retain; no legacy schema overwrite | KEEP |

## 13. Required next engineering sequence

1. Treat exact-input integrity as a blocking missing capability for the migration candidate.
2. Produce a focused port design mapping legacy exact-input manifest concepts to the current migration branch's reconciliation, snapshot, forecast, and journal contracts.
3. Port R2 correction-chain semantics and R3 multi-predecessor coalescence only after the exact-input contract is mapped.
4. Reconcile the R3 transaction recovery changes into the current `Rc3Database` without dropping SQLite runtime security controls or nested savepoints.
5. Merge the complementary 02I test cases into one current-line suite, retaining both malformed-journal tests from migration and R3 lineage/concurrency/transaction tests.
6. Preserve old reports and logs as historical evidence. Do not copy historical generated outputs into current-source locations.
7. After source work, request explicit authorization before running any tests, CI, generators, or `--check` commands.
8. Conduct independent review of the current-line code and evidence. R3's own report remains PARTIAL and does not satisfy this acceptance step.

## 14. Final safety status

- Branches deleted/archived/renamed: **NONE**.
- PRs merged/closed/retargeted: **NONE**.
- Runtime source modified by this audit: **NONE**.
- Tests executed: **NO**.
- CI executed: **NO**.
- Generators / `--check`: **NO**.
- Migrations executed: **NO**.
- Independent acceptance: **NOT PERFORMED**.

This phase establishes a semantic no-loss map and identifies a critical unported capability. It is not permission to merge PR #13, merge any stacked PR, or clean up any branch.
