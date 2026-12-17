# Branch Migration Reconciliation — Status

**Working branch:** `migration/02e-02i-reconciliation`  
**Base:** `dev` at `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`  
**Status:** IN PROGRESS — NONPROD  
**Tests / CI:** NOT RUN

## 1. Source-history facts

The active UIA development line is 518 commits ahead of `main` and 230 commits ahead of `engineering/baseline-v16-repair`. The Prompt 02E–02I stack shares merge base `cc300e3ff4973cd29ef5b3bb88a5255695c631fb` with UIA but does not contain the later UIA history.

| PR | Branch | Commits after common base | Changed files against UIA comparison | Current disposition |
|---:|---|---:|---:|---|
| #6 | `fix/02e-csv-evidence-persistence` | 7 | 4 | Evidence outputs/workflow need current regeneration and workflow redesign |
| #7 | `engineering/prompt-02f-recommendation-idempotency` | 24 | 20 | Core behavior ported onto current schema sequence |
| #8 | `engineering/prompt-02g-operational-route-catalog` | 41 | 26 | Catalog must be regenerated against current CLI/runtime; not imported |
| #9 | `engineering/prompt-02h-recalculation-scope-integrity` | 59 | 32 | Scope logic ported onto current reconciliation implementation |
| #10 | `engineering/prompt-02i-recalculation-ordering-closure` | 63 | 60 | Generation attestation and ordering logic ported |

All source branches and original PRs remain unchanged.

## 2. Schema collision resolved in working branch

The legacy Prompt 02F migration names its recommendation receipt migration `schema_v10.sql`. The current UIA line already uses schema 10 for a different `workflow_inbox` migration and continues through schema 17. Importing the old file would collide with the established migration chain.

The recommendation receipt is therefore introduced as **schema 18**. The ordered migration map now advances version 17 to `schema_v18.sql`, and supported schema versions include 18. Existing schemas 1–17 retain their existing migration path.

## 3. Changes currently ported

- Recommendation idempotency: optional bounded key, actor/company scope, request fingerprint, replay of immutable decision receipt, audit linkage, and transactional persistence.
- Schema 18: immutable `recommendation_requests` table with update/delete rejection triggers.
- Recalculation scope: full normalized snapshot inputs and forecast model/publication/horizon scope.
- Recalculation ordering: generated-output attestation tied to the latest review request; pre-request outputs cannot be retroactively accepted.
- Generation hooks: performance snapshots and forecasts attest generated outputs within their existing database transaction.
- Regression tests added for 02F, 02H, and 02I; not executed.
- Documentation updated and package SHA256 manifest refreshed for the current working files.

## 4. Not yet reconciled

- 02E CSV artifacts are generated from source. The old branch's CSVs were not copied because the current UIA runtime and CLI have changed. Current artifacts need generation against the exact current source, followed by `--check` and independent review.
- 02E workflow still references the legacy branch and needs a deliberate DEV/VERIFY PR-based design. No workflow has been executed.
- 02G route-catalog generator and dynamic tests are ported. The old 55-operation CSV/JSON and CI report were deliberately not copied. Current outputs must be generated from the current schema/runtime and reviewed.
- Recalculation tests have been ported from the stacked branch and still need compatibility review against current UIA test fixtures and lifecycle behavior.
- CLI contract documentation and release notes need final review.
- Independent acceptance, CI execution, branch protection, and PR-source enforcement remain pending.

## 5. Safety rules

No tests or CI have been run. No legacy branch or PR has been deleted, retargeted, rebased, or merged. No changes have been made to `main`. This branch is a reconciliation work branch, not an accepted release.


## 6. Latest working-branch implementation

The migration branch now contains a source-level port of 02F, 02H, and 02I:
- recommendation request idempotency is integrated as schema 18, preserving the current schema 10–17 history;
- calculation-scope normalization and post-request recalculation generation attestations are integrated into reconciliation, snapshot, and forecast paths;
- focused 02F/02H/02I regression tests are present but remain NOT RUN;
- 02G's source-derived route catalog generator and adaptable tests are present; generated catalog artifacts are intentionally absent until current-source generation;
- package SHA256SUMS entries have been recalculated for all modified/new package files. This is a source-manifest update, not a verified runtime integrity check.

The next safe step is a draft PR to DEV for review, followed by explicit authorization to execute the focused tests and the full acceptance matrix. No merge to DEV or promotion to VERIFY is implied by the draft PR.


## 7. Development review handoff

- Draft PR: [#13 — Reconcile Prompt 02E–02I work onto current UIA development line](https://github.com/firstknight75-ops/Draft/pull/13).
- Source branch: `migration/02e-02i-reconciliation`.
- Target: `dev`.
- That earlier read-back was superseded by subsequent documentation and 02E source-linkage commits; see the latest read-back in Section 12.
- Disposition: OPEN / DRAFT. It is not merged and no acceptance is claimed.
- No tests or CI have been executed.

The repository's branch protection/ruleset endpoints were readable, but no branch-protection write capability is available through the connected GitHub integration. Therefore branch protection is still pending and must be configured with an admin-capable GitHub session before the repository can rely on technical enforcement.


## 8. Integrity-manifest coverage correction

A read-only comparison of the current Git tree against `SHA256SUMS` found two pre-existing UIA files omitted from the manifest: `runtime/rc3/independent/value_time.py` and `runtime/tests/test_value_time_contract.py`. Both entries have now been added. The current tree contains 147 tracked Brain files excluding the manifest itself, and the manifest now contains exactly 147 entries with no missing or stale paths. All 13 package files changed/added in this migration were individually hash-checked against their manifest entries; the two newly added legacy-omission entries were calculated from the exact current file contents.

This is static manifest coverage and targeted hash verification only. The full package test suite and the CI integrity job remain NOT RUN.


## 9. Read-back correction — 2026-12-16

The latest GitHub read-back confirms:
- `dev`: `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`.
- `migration/02e-02i-reconciliation`: `2ded29d1ce89db6df33002bcea9ef3e42c760c75`.
- Comparison: 25 commits ahead, 0 behind; merge base equals the current `dev` head.
- PR #13: OPEN / DRAFT, 18 changed files, GitHub mergeable state `clean` at read-back.
- No tests or CI were run. No branch was merged or retargeted.

The 02E workflow remains intentionally unchanged: its existing push trigger targets the legacy `fix/02e-csv-evidence-persistence` branch. Re-targeting or enabling automated PR validation would cause CI execution and therefore requires separate owner authorization under `BRANCHING.md`.


## 10. Post-documentation read-back — 2026-12-16

- This earlier read-back preceded the 02E ↔ 02G source-linkage changes and is superseded by Section 12.

## 11. 02E ↔ 02G source linkage and static review — 2026-12-16

### 02E entry-point inventory enhancement

The 02E generator now imports the 02G route catalog builder and cross-references every CLI contract operation against the exact dispatch map. Its inventory rows carry:
- dispatch status (RESOLVED / UNRESOLVED);
- exact handler expression and dispatch mechanism;
- source reference;
- the route catalog's transaction-boundary classification.

The generator deliberately retains authorization, evidence applicability, and side-effect semantics as unresolved. CLI handler-level transaction semantics remain NOT_CLASSIFIED_AT_HANDLER_LEVEL; this is a route cross-reference, not a behavioral acceptance claim.

Added:
- `reports/prompt-02e/route_linkage.py`
- `reports/prompt-02e/tests/test_route_linkage.py`

Updated:
- `reports/prompt-02e/evidence.py`
- `reports/prompt-02e/ENTRYPOINT_DISCOVERY_METHODOLOGY.md`
- `reports/prompt-02e/OPERATIONAL_ENTRYPOINT_INVENTORY.md`
- `reports/prompt-02g/README.md`

The current-source CSV/JSON/Markdown evidence outputs have **not** been generated or checked. The 02E and 02G generator/tests/CI remain NOT RUN.

### Static source review — 02F / 02H / 02I

- **02F / Schema 18:** the migration chain maps version 17 to `schema_v18.sql`; the new receipt table is unique by request key, references the persisted decision, and rejects updates/deletes. The keyed recommendation path writes decision, journal event and receipt in one database transaction; replay validates scope, actor, request fingerprint, decision checksum and corresponding journal receipt. This is source inspection only; concurrency, migration and rollback tests remain NOT RUN.
- **02H:** snapshot scope retains company, kind and non-evidence calculation inputs; forecast scope retains subject, series kind, training cutoff, window, model/publication and exact forecast days. Evidence identity references are excluded recursively. Scope mismatch is rejected before a review receipt is committed. Test execution remains NOT RUN.
- **02I:** generation attestation is invoked from snapshot and forecast creation paths. It binds a newly generated output to the latest matching recalculation request and replacement evidence dependency; recording the recalculation additionally checks output kind, scope, journal ordering and single-record semantics. Concurrency and failure-path tests remain NOT RUN.

These static findings do not constitute test results or independent acceptance. Historical compatibility and complete legacy-record coverage remain unverified.

### Current evidence state

02E remains PARTIAL. The route linkage closes a source-mapping weakness in the generator but does not close the operational entry-point classification, mutating-operation idempotency coverage, or the outstanding 599 NOT_TESTED combinations reported in the existing 02E baseline. No generated current-source evidence is claimed.

## 12. Live PR state and read-back policy — 2026-12-16

- PR #13 remains the authoritative live source for its current head SHA, base SHA, changed-file count, ahead/behind count and mergeability. Those values are intentionally not frozen in this report because every report update itself advances the migration branch.
- At the last API read-back before this report revision, PR #13 was OPEN / DRAFT with 24 changed files; GitHub returned mergeability UNKNOWN (`mergeable=null`, `mergeable_state=unknown`).
- `dev` was unchanged at `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`; the comparison showed no commits behind `dev`.
- No tests, generators, check commands, or CI were run. No branches were merged or retargeted.

## 13. Follow-up source review — 2026-12-16

### 02E / 02G linkage review

A read-only review of the current source confirms that:
- `evidence.py` runs the route-catalog builder against the explicitly supplied current package root; its own inventory scan and CLI schema reads are rooted in the documented package-root working directory.
- `route_linkage.py` indexes only exact `CLI` routes by their declared `public_operation`; it copies the exact handler, mechanism, source reference and transaction-boundary label without upgrading `NOT_CLASSIFIED_AT_HANDLER_LEVEL` into a verified transaction claim.
- The focused linkage test checks full set equality between current CLI contract operations and catalog operations, verifies the exact unclassified transaction label, and keeps unknown operations explicitly unresolved.
- The generator output files have not been regenerated. The checked-in `ENTRYPOINT_INVENTORY_VALIDATION.json` is therefore still a prior baseline snapshot (32 runtime files / 321 records / 55 CLI declarations), not evidence that the newly linked generator has run against this branch's current source.

### 02F deeper review

- The current SQLite transaction wrapper starts outer transactions with `BEGIN IMMEDIATE`; this serializes competing writers before the idempotency receipt lookup and decision creation.
- The idempotency key digest is scoped by company and actor; a separate request fingerprint binds the operation, evidence ID and kind. Reuse by the same actor/company for a different request is rejected.
- Decision row, recommendation journal event and immutable request receipt are written under the same outer transaction. Receipt-insert failure should roll back the decision and journal event.
- The focused 02F test module contains authored cases for concurrent same-key calls across independent Brain instances, rollback/retry, persistence across reopen, conflicting evidence after first decision, immutable receipts, invalid keys, distinct keys and schema 17-to-18 migration. These are test definitions only: none have been executed in this review.

### 02I ordering review

- The attestation hook records a `recalculation_generated` journal event only when output kind, normalized calculation scope and replacement-evidence dependency match a recalculation request.
- The scan considers only the latest request for each correction/object pair; the recording path separately requires the latest request sequence, a generation event strictly after it, matching scope and a single recorded result.
- This is source-level reasoning only. Multi-request interleavings, duplicate output generation, missing dependencies and rollback behavior remain unverified by execution.

### Baseline count verification

The 599 `NOT_TESTED` count is supported by the existing `reports/prompt-02e/MATRIX_RECONCILIATION.json` and the preserved 02D baseline `reports/prompt-02d/logs/matrix.json`. The count is inherited unchanged across the 02E before/after matrix snapshot; it is not a new test result and does not mean 599 tests were run.

### Current GitHub read-back

At this follow-up read:
- PR #13 is OPEN / DRAFT; GitHub reports `mergeable=true` and `mergeable_state=clean`.
- The head is `53eebb56c40e26f3995e3940e4f96a8521117d80`; `dev` remains `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`.
- Compare reports 38 commits ahead, 0 behind; merge base equals the current `dev` head. PR reports 24 changed files.
- This clean mergeability result is not a code review, test result, acceptance, or authorization to merge.

No tests, generators, `--check` commands or CI were run. No branch was merged, deleted, archived or retargeted.

## 14. Migration-chain and historical-compatibility review — 2026-12-16

### Schema migration chain

A source-only inspection of `Brain.__init__` and the migration scripts confirms a contiguous migration map from schema 0 through schema 18:
- Schema 0 uses the base `schema.sql`; versions 1 through 17 map one-to-one to `schema_v2.sql` through `schema_v18.sql`.
- Each inspected migration script declares exactly its expected next `PRAGMA user_version` (2 through 18), and each script contains its own `BEGIN IMMEDIATE` / `COMMIT` wrapper.
- The runner executes the migration scripts inside the outer `Rc3Database.transaction()`, strips each script's explicit transaction boundary, and advances by reading the resulting `user_version`. Audit-integrity initialization is invoked at the 8-to-9 transition.
- Schema 18 is additive: it creates the recommendation request receipt table and immutability triggers, then sets version 18. It does not rewrite existing evidence, decisions, or journal rows.

This confirms migration-chain wiring by source inspection only. It does not prove that every historical database shape migrates successfully or that every legacy record remains replayable.

### Historical compatibility gap retained

The current 02F migration test creates evidence, removes the new receipt table, resets the schema marker to 17, and verifies that reopening creates schema 18. It does **not** create a pre-existing decision before the simulated upgrade, nor assert preservation and replay of a legacy decision and its journal history after migration.

The schema change is additive and no destructive transformation is visible in the inspected v18 SQL, but historical decision preservation/replay remains an explicit acceptance gap. A follow-up test should create a legacy decision before the 17-to-18 upgrade, preserve its ID/checksum/journal receipt, reopen the database, replay the old decision, and verify no additional decision or journal mutation occurred. This test is not authored or run in this pass.

### 02H / 02I semantic review

- Snapshot calculation scope recursively removes only exact `evidence_id` and `evidence_ids` keys while retaining the remaining calculation inputs, including nested parameters. Forecast scope retains subject, series kind, training cutoff, window, model publication and ordered forecast-day horizon; forecast history/evidence identities are not included in that scope.
- The dependency traversal follows exact persisted references across known object tables and checks that the replacement output is reachable from the selected replacement evidence. This is conservative source-level lineage validation, not proof that every handler emits complete dependency edges.
- The 02I content-addressed output behavior is intentional: a recalculation can reproduce the same version ID. The separate `recalculation_generated` journal event is the temporal attestation; it must be after the latest matching request. The existing 02I test explicitly covers the same-ID case and a newer request racing an in-flight calculation.
- These behaviors remain unverified by test execution. Unit semantics, malformed legacy journal payloads, SQLite JSON1 availability, and full dependency coverage remain in the execution/acceptance backlog.

No source runtime code was changed in this pass. No tests, generators, `--check` commands or CI were run.

## 15. Legacy decision migration regression authored — 2026-12-16

A focused 02F regression test has been added to `runtime/tests/test_02f_recommendation_idempotency.py`:

- Create a recommendation using the pre-idempotency API and preserve its decision ID, stored trace, checksum, original `recommend` journal row, and audit checkpoint.
- Simulate an existing schema-17 database by removing only the schema-18 receipt table and setting `user_version=17`; the legacy decision and journal remain intact.
- Reopen through the normal Brain migration path and require schema 18.
- Assert the legacy decision trace/checksum and original journal row are unchanged.
- Assert the audit checkpoint is unchanged by migration.
- Replay the historical decision as auditor and assert the replay equals the original trace.
- Assert replay adds no decision, request receipt, or recommendation journal event.

The Brain package `SHA256SUMS` entry for this test was recalculated and updated after the source change. The SHA-256 implementation used for that calculation was checked against the standard SHA-256 digest of the string `abc`; this was a hash calculation only, not a project test or integrity-suite run.

**Test status: AUTHORED — NOT RUN.** This closes the identified test-design omission at source level only; compatibility and behavior remain unverified until explicitly authorized test execution.

## 16. Forecast scope dimensional review — 2026-12-16

A further 02H regression test was authored to prove that forecast calculation scope changes when any of the following changes: entity metric, measurement unit, currency, or training-period cutoff. The source review confirms that `subject` carries these dimensions for `entity_observation` forecasts, while `training_end`, `window`, model/publication, series kind and the exact forecast-day sequence are separately included in forecast scope. Demand forecasts retain their company/product subject and daily unit convention.

The new test is recorded in `runtime/tests/test_02h_recalculation_scope.py`, and its SHA256SUMS entry was refreshed. This is test authoring and source inspection only; no test or manifest-check command was run.

Remaining 02H review points: malformed or legacy forecast bodies, overlapping requests against the same output, and dependency traversal edge cases still require explicit regression coverage. 02I journal JSON parsing/JSON1 availability and multi-request interleavings beyond the current concurrency fixture also remain unverified.

## 17. 02E duplicate-dispatch fail-closed guard and 02I ordering review — 2026-12-16

### 02E / 02G linkage hardening

Static review found that `build_dispatch_index` previously built a dictionary comprehension keyed by `public_operation`. If the 02G catalog ever emitted duplicate CLI rows for one operation, a later row silently overwrote an earlier row. The exact-set test could still pass, masking an ambiguous dispatch catalog.

The linkage now builds the index explicitly and raises `ValueError` on a duplicate CLI `public_operation`. A focused regression test was authored for that fail-closed behavior. This does not claim that the catalog has been regenerated or that the test has been run.

### 02I source review

The attestation path executes inside the snapshot/forecast database transaction. The transaction uses the repository's existing SQLite write-serialization model (`BEGIN IMMEDIATE`); a later recalculation request cannot commit between output persistence and its generation-attestation event. The same deterministic output ID can receive a separate generation event for a later request because the request sequence, rather than the output content ID alone, is the attestation discriminator. The existing authored 02I tests cover precomputed-output rejection, a newer request racing an in-flight calculation, and rollback/retry when generation-event insertion fails.

SQLite JSON1 is already a runtime dependency of the reconciliation implementation (including `json_each` and `json_extract` in existing evidence eligibility and review queries); this is not a new dependency introduced by 02I. Deployment acceptance must still establish the minimum supported SQLite build and verify JSON1 availability in the target on-premise environment.

Remaining source/test-design gaps: malformed or structurally incomplete historical `recalculation_generated` journal details are not covered by a focused regression; multi-correction/multi-object request interleavings are not covered beyond the existing same-object newer-request race; and no runtime test has been executed. These remain open rather than being treated as accepted.

**Execution status:** no tests, generators, `--check` commands, or CI were run in this review pass.


## 18. 02I malformed generation-receipt fail-closed guard — 2026-12-16

A source-level defect was identified in the generation attestation lookup: it decoded each matching `recalculation_generated` journal row and indexed `request_sequence` without validating JSON shape or required fields. A malformed or incomplete historical receipt could therefore escape as an incidental `JSONDecodeError` / `KeyError`, rather than a deliberate integrity rejection.

The working branch now validates every matching generation receipt before using it as proof. JSON decoding errors, non-object payloads, missing/invalid positive integer request sequences (including booleans), or missing/blank correction/object/replacement identifiers raise the stable error `malformed recalculation generation journal event`. A receipt counts only when all four identity fields match the pending request. The validation remains inside the existing output-generation transaction, so an invalid receipt prevents the attempted output write from committing.

Two focused regression tests were authored: missing `request_sequence`, and boolean `request_sequence`. Both assert rejection and unchanged output count/audit checkpoint. The Brain package manifest entries for the modified runtime source and test file were recalculated from their exact UTF-8 contents.

**Status: SOURCE + TESTS AUTHORED — NOT RUN.** No test, generator, `--check`, CI, or merge was performed. Multi-correction/multi-object interleavings remain an open source-review item.


## 19. 02I request integrity and multi-correction interleaving — 2026-12-16

The recalculation review was extended beyond generation receipts. A request parser now rejects malformed request JSON, non-object payloads, missing/blank object or replacement evidence IDs, unsupported output kinds, empty/non-object calculation scopes, invalid sequence values, and blank correction references with the stable error `malformed recalculation request journal event`. This prevents incomplete historical requests from being silently skipped or being treated as a valid target.

Generation lookup is now centralized and requires a structurally valid receipt, exact correction/object/replacement identity, matching request sequence, and a journal sequence strictly later than the request. The record-recalculation path uses the same validator rather than indexing raw JSON fields directly. Dependency JSON parsing now rejects malformed JSON and scalar JSON values before type-specific reference extraction, while retaining dictionary/list traversal.

Two additional regression tests were authored: malformed request receipt rejection with unchanged output/audit checkpoint, and two independent corrections affecting two distinct original snapshot objects whose replacement evidence is recalculated together into one content-addressed output. The latter asserts two separately bound generation receipts and successful independent recording against each correction/object pair.

The package manifest entries for the modified source and test module were recalculated from their exact UTF-8 content. SHA-256 calculation self-check was compared with the standard digest of `abc`; no project test or manifest verification command was run.

**Status: SOURCE + TESTS AUTHORED — NOT RUN.** The multi-correction scenario is a test definition only and has not been executed. No tests, generators, `--check`, CI, or merge were performed.


## 20. 02I review-event parsing correction — 2026-12-16

The prior request lookup filtered journal rows through SQLite `json_extract` before validating their payloads. That could cause malformed or non-object review rows to be silently excluded or rejected by SQLite before the intended domain-level validation. Both the attestation scan and latest-request lookup now read the bounded review-event stream first, parse each event in application code, reject malformed review records, and then select request actions. This ensures request selection and generation attestation share the same fail-closed parsing contract.

The Brain source manifest entry for `runtime/rc3/independent/reconciliation.py` was refreshed from the exact UTF-8 source content. This remains source/hash maintenance only; no project checks or tests were run.


## 21. 02I malformed request and multi-object regression design — 2026-12-16

The 02I test module now includes a malformed request receipt case and a two-correction/two-object interleaving case. The latter uses two distinct product identities and their respective original snapshots, issues independent recalculation requests, recalculates both replacement evidence records together into one deterministic performance snapshot, and asserts that two distinct generation receipts bind to the correct correction/object/replacement triples. It then records the same output independently against both impact records. The test is authored only and has not been executed.

Dependency traversal now parses JSON-bearing object fields defensively: invalid JSON and scalar JSON values are rejected with a stable domain error rather than reaching dictionary-only operations or being treated as reference collections. Dictionary and list reference traversal remains supported.

The package manifest entries for the reconciliation source and 02I test module were recalculated from their exact UTF-8 contents. No project test, generator, `--check`, CI, or merge was performed.

**Status: SOURCE + TESTS AUTHORED — NOT RUN.**


## 22. 02E dynamic-action route classification linkage — 2026-12-16

The 02E inventory previously reconstructed registry rows independently and used generic labels such as `Caller action boundary` or `See transition actor guard`. That did not preserve the more specific source-derived role, handler chain, evidence-gate classification and transaction boundary already present in the 02G route catalog.

The linkage now builds two separate exact indexes from the same 02G catalog: CLI public operations and dynamic action route IDs. Duplicate dynamic route IDs fail closed. For each management, workflow and reconciliation registry entry, 02E now resolves the corresponding 02G route and carries its handler chain, source reference, mechanism, required authority, evidence-gate label and transaction boundary into the inventory. An unmatched registry row remains explicitly UNRESOLVED; the linkage does not convert ACTION_SPECIFIC_REVIEW_REQUIRED into PASS or imply that route mapping proves the handler's complete business semantics.

Two focused tests were authored for dynamic route metadata preservation and duplicate dynamic route rejection. No evidence generator, CSV/JSON output, `--check`, or test was run. Existing generated evidence artifacts remain snapshots from the earlier baseline until separately authorized generation.

**Status: SOURCE + TESTS AUTHORED — NOT RUN.**


## 23. 02H forecast-body and dependency-graph hardening — 2026-12-16

Calculation-scope extraction now rejects malformed snapshot envelopes and incomplete forecast artifacts. Forecast scope requires a nonempty subject, supported model, valid bounded window, valid optional publication object or immutable publication ID, supported series kind, ISO training cutoff, and a nonempty contiguous daily horizon with units present. This prevents a partial or malformed historical forecast body from producing a misleading scope identity.

Before a recalculation can be recorded, both the original and replacement output rows must exist and their content fingerprints must match their stored IDs. Missing or tampered output rows now fail with explicit errors instead of raising an incidental indexing exception or comparing untrusted bodies.

The 02H test module now includes authored cases for malformed forecast bodies, recursive nested dependency discovery, cycle-safe traversal, and malformed JSON dependency rejection. These tests are definitions only and have not been executed.

The Brain package manifest entries for the changed reconciliation source and 02H test module were recalculated from their exact UTF-8 contents. No tests, generators, `--check`, CI, or merge were performed.

**Status: SOURCE + TESTS AUTHORED — NOT RUN.**


## 24. 02H forecast numeric-domain guard — 2026-12-16

Forecast calculation-scope validation now also rejects nonnumeric and non-finite forecast quantities. The 02H malformed-body cases include `NaN` and nonnumeric text in forecast units. This prevents structurally plausible but numerically invalid forecast artifacts from receiving a valid recalculation scope.

The reconciliation source and 02H test manifest entries were refreshed from exact UTF-8 content. The changes remain unexecuted source and test definitions.


## 25. 02H model-publication compatibility correction — 2026-12-16

A static cross-check against `ForecastModelGovernance` confirmed that an approved model publication is stored in forecast bodies as its immutable publication ID string, not necessarily as the expanded artifact object. Forecast scope validation now accepts either that nonempty publication ID or a publication object, while retaining the publication identity in the scope. A focused regression definition covers the string-ID form.

The source and test manifest entries were recalculated. No tests or project checks were run.


## 26. SQLite runtime compatibility and malformed 02I receipt coverage — 2026-12-16

### SQLite deployment prerequisite

The independent RC3 database connector now rejects SQLite runtimes older than 3.31.0 because the security baseline relies on `PRAGMA trusted_schema = OFF`. Every newly opened connection also probes the required JSON1 functions `json_valid`, `json_extract`, and `json_each`; a missing function or unexpected probe result fails startup with a specific `RuntimeError`. The probe is feature-based rather than assuming that a vendor-built SQLite library includes JSON1 solely from its version number.

A focused test module was added for the version floor, missing JSON1 support, and the supported-feature path. Deployment documentation now requires recording the exact Python/SQLite versions, successful target-host probe, and SQLite package provenance before on-premise acceptance.

### 02I historical generation receipt validation

The 02I ordering test module now also covers a JSON-array generation receipt and a receipt with a blank correction identifier. Both are expected to fail closed rather than being accepted as evidence that a recalculation was generated after the request.

### Manifest and execution boundary

The package SHA256SUMS entries were refreshed for the database connector, the new SQLite test module, the updated 02I test module, and both SQLite deployment documents. Hashes were calculated from the exact fetched UTF-8 file contents; this was manifest authoring, not a full manifest verification.

**Status: SOURCE + TESTS + DOCUMENTATION AUTHORED — NOT RUN.** No tests, generators, `--check` commands, CI, or merge were performed. PR #13 remains OPEN / DRAFT and unmerged.


## 27. GitHub read-back after SQLite hardening — 2026-12-16

- PR #13 remains OPEN / DRAFT / unmerged; its head is `27936b97c778c8c537fe93a202ecb0a2f7312fc4`.
- The current compare against `dev` reports 97 commits ahead and 0 behind, with merge base equal to `dev` at `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`.
- PR metadata reports 27 changed files. GitHub currently reports `mergeable=false`; the reason is not established by this read and must not be treated as a confirmed source conflict or as resolved.
- Targeted SHA-256 comparisons for the SQLite connector, SQLite test module, SQLite deployment document, operations guide, and expanded 02I test module all match their current `SHA256SUMS` entries.
- No tests, generators, `--check`, CI, merges, branch deletions, or archive operations were performed.


## 28. Selected 02E handler-level source review — 2026-12-16

A new manual source review was added at `reports/prompt-02e/HANDLER_SEMANTICS_REVIEW.md` and linked from the operational entry-point inventory. It classifies selected high-impact routes: recommendation, performance analysis, forecasting, portfolio evaluation, schedule evaluation, evidence-impact review, decision workflow, and management queue. The review records handler-level role checks, company/evidence/integrity gates, transaction boundaries, and action-specific limitations.

The review deliberately does not change generated CLI classifications from `UNRESOLVED` to PASS. It does not claim complete 02E coverage; management side effects and the remaining CLI/dynamic routes still require per-action review. No generator, `--check`, test, or CI was run.

### GitHub read-back before this report-only commit

- PR #13 was OPEN / DRAFT / unmerged; GitHub reported `mergeable=true`.
- The branch compared as 100 commits ahead and 0 behind `dev`; merge base remained `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`.
- GitHub reported 27 changed files at that read-back. The report update itself is a further documentation-only commit, so refresh branch counts/head before any promotion decision.


## 29. Expanded 02E dispatch coverage and 02H/02I malformed-input coverage — 2026-12-16

### 02E static CLI dispatch reconciliation

Added `reports/prompt-02e/CLI_DISPATCH_COVERAGE.md`. Static source reconciliation maps all 100 operations declared in `brain.cli/v1` to direct branches, the generic operation map, evidence/detection prefix maps, or the special `event_submit` lambda. This closes the dispatch-name mapping exercise only. It does not establish handler-level authorization/evidence/transaction/side-effect acceptance for all 100 operations. The operational inventory links both this map and the expanded handler review.

### Management lifecycle and outbox review

Expanded `HANDLER_SEMANTICS_REVIEW.md` to cover all 16 management lifecycle actions and their role, evidence, revision and state guards. The filesystem outbox was examined directly: it uses immutable request IDs, canonical bytes, atomic hard-link publication, file and directory fsync, and same-content collision checks. Publication is not part of the SQLite atomic commit. The source supports retrying the same immutable request after interruption, but does not establish exactly-once consumption by an external executor. Consumer-side request-ID deduplication and crash-injection acceptance remain open.

### 02H and 02I authored test additions

- 02H: added malformed/incomplete snapshot-envelope cases to `test_02h_recalculation_scope.py`.
- 02I: added malformed historical generation-receipt cases for boolean/zero sequence, blank object/replacement identifiers, missing fields, and non-JSON string payloads to `test_02i_recalculation_ordering.py`.
- Targeted SHA-256 read-back for both modified test files matches the current `SHA256SUMS` entries.

**Execution boundary:** these are authored tests only. No tests, generators, `--check`, or CI were run.

### GitHub read-back before this report-only commit

- PR #13: OPEN / DRAFT / unmerged; GitHub reported `mergeable=false` (reason not established).
- Head SHA: `0d774cc1a95d6ad936f8eb44b62c61452be106ca`.
- Compare against `dev`: 107 ahead / 0 behind; merge base remains `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`.
- Changed files: 29.
- No changes to `dev`, `verify`, or `main`; no branch deletion/archive.


## 30. Governance cancellation response correction and expanded route review — 2026-12-16

### Governance response defect corrected

Source review found that `Governance.revoke` correctly persisted `CANCELLED` when the original requester cancelled their own pending request, but always returned response status `REVOKED`. The method now returns the actual persisted state. Added a regression test covering both owner cancellation and auditor revocation, including the stored latest event state.

Affected files:
- `runtime/rc3/independent/governance.py`
- `runtime/tests/test_governance.py`

The corresponding `SHA256SUMS` entries were refreshed. The new test has not been executed.

### Additional source review

Expanded `reports/prompt-02e/HANDLER_SEMANTICS_REVIEW.md` to include:
- Governance policy, grant, request, four-eyes approval, execution revalidation and hash-linked audit.
- Detection policy configuration, auditor processing and reviewer-confirmed issue creation.
- Enterprise context create/approve/publish separation and active-revision compare-and-swap.
- Typed event envelope and worker effect-ledger behavior.
- Evidence conflict transitions, precedence policy and correction impact semantics.
- Decision-quality and conflict-of-interest controls.
- Explicit typed-event limitations: DataArrived verifies evidence integrity/current company/entity binding but does not itself attest source authority; ContextVersionChanged has a notification path separate from active context publication and requires a clarified policy boundary.

**Execution boundary:** source and test changes authored only; no tests, generators, `--check`, or CI were run.


## 31. GitHub read-back immediately before this report correction — 2026-12-16

- PR #13 was OPEN / DRAFT / unmerged.
- Head SHA: `7bb8688452ccc1a221e39bf5605b707bec5d49c6`.
- GitHub reported `mergeable=false`; the reason was not established.
- Compare against `dev`: 115 commits ahead / 0 behind; merge base remained `8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273`.
- Changed files: 31.
- Targeted SHA-256 read-back matched current `SHA256SUMS` entries for `governance.py`, `test_governance.py`, `test_02h_recalculation_scope.py`, and `test_02i_recalculation_ordering.py`.
- No tests, generators, `--check`, CI, merge, branch deletion, or archive operations were performed.


## 32. Dependency lifecycle closure and transactional execution outbox — 2026-12-16

### Dependency lifecycle source reconciliation

- Hardened both synchronous step and worker-claim readiness against missing, cross-company, and terminal causal predecessor references.
- Hardened explicit dependency readiness against missing/cross-company targets, including malformed legacy rows.
- Retry now refuses explicit dependencies that have already reached a terminal state different from the required state; valid nonterminal unmet dependencies remain waiting.
- DependencyChanged insertion and causal predecessor recovery preserve terminal explicit-dependency conflicts as BLOCKED / DEPENDENCY_TERMINAL_MISMATCH rather than requeueing or masking them.
- Added regression tests for late terminal mismatch, retry rejection, and conflict persistence through causal failure/retry/recovery.
- Added package document docs/DEPENDENCY_LIFECYCLE_REVIEW.md.

### Transactional execution outbox

- Added schema 19 execution_outbox with immutable request/artifact/company binding, canonical envelope digest, bounded publisher leases, constrained state transitions, no-delete protection, and immutable published receipts.
- Management dispatch now records a durable outbox intent inside the governance SQLite transaction. The final filesystem file is published only after that transaction commits.
- GovernanceQueue.step drains pending requests after commit and attempts recovery of pending or expired claims before processing new governance work.
- Added auditor-only CLI operations execution_outbox_drain, execution_outbox_status, and execution_outbox_retry, with input validation in brain.cli/v1.
- Added stale private staging-file cleanup and a crash-recovery regression that interrupts after the file is durably published but before SQLite records PUBLISHED, then verifies recovery reuses the same file and completes the acknowledgement.
- Added docs/EXECUTION_OUTBOX_RECOVERY.md and updated SQLite runtime requirements.
- Delivery remains at-least-once. Exactly-once external execution is not claimed; external consumer request-ID deduplication and receipt retry remain required and are not implemented or independently accepted by this PR.

### Evidence and acceptance boundary

- CLI schema now declares 103 unique operations; static dispatch coverage is updated to 103/103 identified dispatch targets. This is not handler-level acceptance.
- 02G catalog artifacts have not been regenerated. No route generator, --check, tests, CI, migration execution, or filesystem crash simulation has been run.
- SHA256SUMS was refreshed and read back for the affected package files; the targeted current entries match.
- No tests have been executed. Source, schema, documentation, and regression tests are authored only.

### GitHub read-back after this work

- PR #13: OPEN / DRAFT / unmerged; latest GitHub read-back currently reports mergeable=false (an earlier read-back briefly reported true, so mergeability is not treated as stable).
- Head SHA immediately before this status-report update: 37addb9e25d406be2073247e6c72747750baed94.
- Compare against dev at that point: 218 commits ahead / 0 behind; merge base remains 8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273. This status-report update itself adds one commit to the migration branch.
- Changed files: 45.
- PR description updated with dependency lifecycle, schema 19 outbox, CLI routes, and acceptance limits.
- No changes to dev, verify, or main; no legacy branch deletion or archive.


## 33. Outbox lease precision and stale-worker fencing — 2026-12-16

A deeper source review identified and corrected two Outbox lease concerns on the migration branch:

- Lease cutoff and expiry values now use fixed-width UTC microsecond timestamps, avoiding mixed-width ISO text ordering in SQLite's lexicographic lease comparisons.
- The publisher exception path now checks whether its lease-token-guarded update changed exactly one row. A worker whose lease was reclaimed reports LEASE_LOST instead of reporting a PENDING/FAILED transition it did not perform.
- Added an authored regression for fixed-width whole-second/fractional-second timestamp ordering. It is NOT RUN.
- Updated EXECUTION_OUTBOX_RECOVERY.md and HANDLER_SEMANTICS_REVIEW.md section 43.

This does not establish multi-process concurrency correctness or filesystem crash durability. No tests, CI, generators, --check commands, or migrations were run. External consumer persistent request-ID deduplication and durable retry of premature signed receipts remain consumer-side requirements, not implemented behavior in this repository.


## 34. Outbox lease hardening and pre-report GitHub read-back — 2026-12-16

### Source changes

- execution_adapter.py now formats lease comparison timestamps as fixed-width UTC microseconds and fences the exception/release result on the exact lease token. A stale worker reports LEASE_LOST when its conditional update affects no row.
- test_general_management_lifecycle.py contains an authored whole-second/fractional-second lexical-order regression.
- EXECUTION_OUTBOX_RECOVERY.md and HANDLER_SEMANTICS_REVIEW.md section 43 document the changes and their limits.
- SHA256SUMS was refreshed for the two changed package files. A targeted read-back confirmed both manifest entries match the SHA-256 values calculated from the exact current source contents; the standard abc known vector also matched.

### Explicit verification boundary

The new regression is NOT RUN. No tests, CI, generators, --check commands, schema migrations, or filesystem crash simulations were run. This is not independent acceptance. Consumer-side persistent request-ID deduplication and retry of early signed receipts remain external integration obligations.

### GitHub read-back immediately before this report update

- PR #13: OPEN / DRAFT / unmerged; GitHub mergeable=false.
- Head before this report commit: a98d61461752ae2be132815a61fa627f5d28a32f.
- Target: dev; compare: 226 commits ahead, 0 behind; merge base 8f4b1fb9d6f75afdec7a725d40ba43b59e3ba273.
- Changed files: 45.
- dev, verify and main were not modified. No merge, rebase, branch deletion, or archival was performed.

These are pre-report-update values; the report update itself advances the migration branch. The PR remains a draft and must not be merged on the basis of this source review.
