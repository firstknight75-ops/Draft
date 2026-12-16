# Exact Input & Correction Lineage Port — Implementation Status

**Branch:** `reconciliation/exact-input-lineage-port-v1`  
**Base:** `migration/02e-02i-reconciliation` at `b045d08780070133908d655fce27548813abb3ec`  
**Audit/design PR:** #15 remains OPEN / DRAFT / unmerged.  
**Implementation status:** SOURCE PORT DRAFT — NOT TESTED — NOT ACCEPTED.

## 1. Current branch delta

The branch is more than twenty commits ahead of the migration base and contains five changed paths:

| File | Change | Purpose |
|---|---|---|
| `runtime/rc3/independent/reconciliation.py` | Modified | Exact input manifests, typed evidence paths, correction lineage, affected calculation tracing, manifest-bound generation and receipt |
| `runtime/rc3/db.py` | Modified | Guarded transaction failure cleanup while preserving SQLite validation/security PRAGMAs and nested savepoints |
| `runtime/tests/test_02i_r_exact_inputs.py` | Added | Eight historical Exact Input adversarial/concurrency/rollback tests |
| `runtime/tests/test_02i_recalculation_lineage_r3.py` | Added | Nine R3 lineage, multi-predecessor, ordering and transaction recovery tests |

No schema file or migration was changed. Schema 18 and schema 19 remain untouched.

## 2. Implemented source changes (not yet validated by execution)

### Reconciliation
- Added current-line calculation-input extraction for snapshots and forecasts.
- Added typed evidence-location enumeration for the currently implemented calculation contracts.
- Added content-identity and company checks for lineage evidence.
- Added correction-event and impact-record validation, including predecessor/replacement matching and timestamp parsing.
- Added correction-chain resolution, cycle/ambiguity/withdrawal rejection, and pending-correction handling while its impact record is being assembled.
- Added affected-calculation discovery with original path and correction-edge references.
- Added immutable input manifests and deterministic reconstruction of expected inputs.
- Added manifest fingerprint, company, correction, object, kind, predecessor and replacement checks.
- Added generation-event binding to the manifest fingerprint.
- Added global latest-request lookup per calculation object and receipt checks against the latest request.
- Added exact dependency verification for every manifest terminal.
- Added persisted calculation-owner checks for snapshots and forecasts before an affected calculation is included.
- Authored explicit typed-path coverage for performance, market intelligence, strategic scenario, portfolio and period schedule input contracts; `portfolio_outcome/v1` and learning/context snapshots are not treated as automatically recalculable evidence-input calculations.
- Made the set of automatically recalculable snapshot contracts explicit. Unsupported snapshots remain visible as review-required objects across later correction chains rather than being silently omitted or labeled as automatically recalculable.
- Corrected a tenant-attribution branch in `_effective_lineage`: a single valid impact record for the current company is now accepted; malformed company attribution fails closed, while a valid foreign-company record is skipped. Added an integration regression case for the previously rejected single-impact path.
- Review-history scans now consult a valid company-scoped impact record before parsing the review payload, so malformed foreign-tenant review events cannot poison another company's recalculation lookup. Missing or ambiguous attribution remains fail-closed.
- Generation receipt lookup now rejects a matching receipt with a different manifest digest and rejects duplicate receipts for the same request/output instead of silently accepting the first or issuing a replacement.
- Bound forecast subject company to the correction company.
- Bound request output kind, manifest kind, replacement and object identity before treating a request as a current manifest-bearing request.
- Scoped latest-request selection to recalculation requests before validating the associated company impact.

### Transaction handling
- Preserved SQLite minimum-version and JSON1 probes.
- Preserved `trusted_schema=OFF`, `secure_delete=ON`, and `temp_store=MEMORY`.
- Preserved the re-entrant lock and nested savepoints.
- Moved COMMIT/RELEASE under guarded cleanup.
- Added rollback-or-discard handling with fallback direct connection close and cleanup diagnostics.

## 3. Authored tests (NOT RUN)

The Exact Input suite adds eight cases (copied from the historical branch; current-line compatibility is not yet established):
- additional evidence rejection;
- nested location/order/multiplicity;
- legacy unbound request rejection;
- simultaneous registrations;
- manifest/receipt rollback;
- commit-failure recovery;
- competing manifests and identical content under concurrent writers;
- exact-comparison failure and retry-key availability.

The R3 lineage suite adds fourteen cases (nine preserved historical cases plus tenant/manifest binding, typed-path coverage, single-impact attribution, foreign malformed-review isolation, and generation-receipt integrity/uniqueness cases; current-line compatibility is not yet established):
- three successive corrections and preserved intermediate identities;
- controlled multi-predecessor coalescence;
- multiple forecast corrections with calendar inputs preserved;
- fresh complete manifest requirement;
- foreign-company calculation ownership and mismatched request/manifest kind rejection;
- typed evidence-path coverage for the five currently supported snapshot contracts;
- acceptance of a single valid company-scoped impact record by the lineage reader;
- foreign malformed review events skipped only when an intact impact record establishes a different company;
- generation receipt manifest mismatch and duplicate receipt rejection;
- connection-close fallback;
- commit/rollback failure recovery;
- precomputed output rejection;
- newer request invalidation;
- generation failure rollback and retry.

These are copied/adapted from the preserved historical branch snapshots. They are authored source only. No tests have been executed and no claim of passing is made.

## 4. Explicit unresolved review items

This is a first source port, not final acceptance. Before requesting test authorization or treating the code as complete, review:

1. Correction-event compatibility: source-level comparison against the migration-base and `dev` implementations confirms the historical correction writer already emitted `contract`, `conflict_id`, `predecessor_ids`, `replacement_id`, `effective_at`, `recorded_at`, and `disposition`, and its impact writer emitted the company/correction/predecessor/replacement fields consumed here. This is not a substitute for inspecting the actual retained journal rows; older deployed databases and malformed historical rows remain unverified.
2. Tenant filtering: whether malformed correction events can be safely attributed to a company without allowing a cross-tenant record to poison unrelated operations.
3. Correction disposition semantics: confirm RESOLVED/SUPERSEDED/withdrawn/rejected behavior against every transition and historical state.
4. Typed path coverage: currently enumerated contracts must be reconciled with every snapshot-producing engine and its exact persisted input schema. Unknown contracts fail closed; do not assume this list is complete.
5. Set coalescence: verify only the documented set-valued strategic-scenario collection coalesces; ordered forecast histories and other arrays retain order/multiplicity.
6. Pending-correction impact sequencing: ensure the temporary pending impact is identical to the impact event ultimately persisted.
7. Latest request semantics: confirm all legacy and current request event shapes and ensure malformed newer requests cannot be bypassed.
8. Generation and receipt lifecycle: receipt lookup now rejects manifest-digest mismatches and duplicate matching receipts. Transactional emission after output persistence, rollback/retry behavior, and latest-request binding still require authorized execution of the authored failure-injection tests.
9. Transaction manager: review outer COMMIT, nested RELEASE, rollback failure, wrapper close failure and direct-handle disposal paths.
10. Historical data: confirm old requests without manifests remain unbound and cannot be silently upgraded.
11. Cross-tenant malformed history: correction and review-history readers now use intact company-scoped impact records before parsing foreign payloads. Missing, duplicate, malformed, or mixed-company impact attribution still fails closed because ownership cannot be established safely.
12. Correction-event compatibility: `_effective_lineage` currently requires exactly one impact record for each established correction and the current contract marker. Verify this against the full retained journal history before considering backward compatibility closed.
13. Calculation-owner enforcement is now explicit for snapshots and forecasts, but it has not been exercised against the full production-shaped dependency graph. The new test is authored only.
14. The supported snapshot contract list now includes `market_intelligence/v1`. `decision_quality/v1`, `decision_learning_input/v1`, `enterprise_context_completeness/v1`, and `portfolio_outcome/v1` remain review-only pending a separate, explicit recalculation contract and owner-approved policy.
15. Unsupported snapshots are retained in impact review across correction chains without `lineage_references`; they cannot receive an automatic recalculation receipt under this contract. Verify that impact consumers display this distinction clearly.
19. Typed evidence-path tests now cover performance, market intelligence, strategic scenario, portfolio and period schedule structures. Confirm these structures against all active producers and persisted historical versions; `portfolio_outcome/v1` remains intentionally outside the manifest contract pending a decision about whether it should be recalculated or human-reviewed.
20. Forecast subject structure and legacy forecast versions must be checked against every retained model/series contract before declaring company attribution complete.
21. Authored test modules are copied from historical branches and may require import/path adaptation to the current test discovery conventions. They have not been run.

## 5. Safety status

- Runtime source modified: **YES — on this isolated implementation branch only**.
- Source on `migration/02e-02i-reconciliation`, `dev`, `verify`, or `main`: **NOT MODIFIED**.
- Tests authored: **YES**.
- Tests run: **NO**.
- CI: **NOT RUN**.
- Generators / `--check`: **NOT RUN**.
- Migrations: **NOT RUN**.
- Schema 18/19: **UNCHANGED**.
- PR #13: **UNCHANGED / OPEN / DRAFT / UNMERGED**.
- Branches deleted, archived, renamed, rebased or force-updated: **NONE**.
- Independent acceptance: **NOT PERFORMED**.

The implementation branch is a review candidate only. PR #16 is OPEN / DRAFT / unmerged and targets the migration branch; it is stacked on PR #13 and must not be merged independently. Do not merge it into the migration branch until the unresolved review items are closed and the user explicitly authorizes the required test execution and acceptance process.


## 6. Follow-up source review — request/receipt lifecycle and transaction manager

**Review date:** 2026-12-16  
**Status:** SOURCE REVIEW UPDATED — TESTS NOT RUN — NOT ACCEPTED.

### Request / generation / receipt lifecycle

Source review confirms the intended atomic boundaries:

- A recalculation request writes the manifest-bearing `evidence_impact_review` event and idempotency `evidence_request` event in one `Rc3Database.transaction()`.
- Snapshot and forecast generation call `attest_recalculation` from their existing calculation transaction. The calculation row, normal generation event, and `recalculation_generated` attestation therefore share the same SQLite transaction.
- Recording the recalculation receipt validates the latest request, manifest digest, exact reconstructed inputs, persisted output identity, and generation event, then writes the review receipt and idempotency event in one transaction.
- `BEGIN IMMEDIATE` serializes writers across separate SQLite connections. A newer request committed after a calculation makes that calculation ineligible for receipt because latest-request selection is repeated when recording.
- Historical requests without manifests remain unbound and cannot be used as a current receipt.

### Transaction manager finding and correction

The review found a failure-path gap: if a nested savepoint rollback failed and the caller caught the nested exception inside the outer transaction, the connection could be discarded while the outer scope remained active. A later access through the wrapper could then create a new connection, silently breaking the original transaction boundary.

The manager now marks the thread-local transaction as broken when a connection is discarded, refuses to reconnect while transaction depth is nonzero, prevents further nested transactions in that state, and makes the outer scope abort rather than attempting COMMIT or a second cleanup on a discarded handle. The original exception remains primary when cleanup itself fails.

### Transaction path review

| Path | Source disposition |
|---|---|
| Outer BEGIN failure | Occurs before transaction depth is incremented; no body has run |
| Outer body exception | One rollback attempt; discard on rollback failure |
| Outer COMMIT failure | Guarded cleanup; rollback if still in transaction, otherwise retain connection |
| Nested SAVEPOINT body exception | Roll back to savepoint and release it |
| Nested RELEASE failure | Attempt rollback/release cleanup; discard and poison enclosing transaction if cleanup fails |
| Rollback failure | Discard connection; preserve original exception and attach cleanup diagnostics |
| Wrapper close failure | Detach thread-local handle and attempt direct sqlite handle close |
| Caught nested cleanup failure | Explicitly poison outer transaction; reconnect is blocked until outer scope exits |
| Concurrent writers | Serialized by SQLite write transaction plus wrapper lock; no test execution performed |

### Additional authored regression

Added `test_nested_cleanup_failure_poisoning_prevents_reconnect_inside_outer_transaction` to exercise the caught-inner-failure case and assert that neither outer nor inner journal writes survive. This test is authored only and **NOT RUN**.

### Remaining pre-test review items

- Review all active snapshot producers against the supported typed-path registry and historical persisted versions.
- Inspect historical journal event samples/fixtures for legacy request and correction shapes; source writers alone do not prove retained database compatibility.
- Complete the end-to-end source review of request idempotency and receipt replay semantics, including same-key/different-payload and stale replay behavior.
- Verify test discovery/import conventions by source inspection only; do not execute discovery or tests.
- Independent review and authorized test execution remain outstanding.


## 7. Idempotency, stale replay, and producer-path review

**Status:** SOURCE REVIEW COMPLETE FOR THE CURRENT REQUEST/RECEIPT IMPLEMENTATION; REGRESSION AUTHORED — NOT RUN.

### Idempotency findings

- `_replay()` is called inside the same `BEGIN IMMEDIATE` transaction as the new operation. The journal lookup by request ID returns the saved result for an identical digest and rejects reuse of the same ID with a different digest.
- Competing receipt attempts with distinct request IDs are serialized by the SQLite write transaction. The second writer re-reads the latest request and sees the already-recorded receipt for that request.
- Replaying an earlier receipt key after a newer recalculation request returns the original saved result without appending a new review or idempotency event. This is stable idempotency replay, not a new authorization of the stale calculation.
- A different payload under the same request ID is rejected before any journal mutation.
- Request creation, receipt creation, and their idempotency records are each written atomically. The existing exact-input tests inject failures at both event-write points and at commit.

### Historical compatibility findings

- The source deliberately classifies requests without a manifest as legacy/unbound. It does not synthesize a manifest or promote those events into valid receipts.
- The exact-input suite contains a legacy-request regression proving a historical unbound request cannot be used to record a recalculation receipt.
- The lineage reader filters foreign-company review history using the associated impact's company attribution before parsing the review payload. Ambiguous or malformed ownership is rejected rather than guessed.
- No production database or representative historical journal export was available in this source-only review. Compatibility with every deployed historical event shape is therefore **NOT PROVEN**.

### Producer-path review

- Snapshot generation in `intelligence.py` calls `attest_recalculation` before leaving the same database transaction that persists the snapshot and normal generation event.
- Forecast generation in `forecast.py` follows the same transaction-bound attestation pattern for persisted forecast versions.
- This establishes the inspected producer paths; it does not establish coverage for future or uninspected producers. Any new producer of recalculation-eligible output must use the same transaction and attestation contract.

### Additional authored regression

Added `test_receipt_replay_remains_idempotent_after_newer_request`, covering:
1. same request ID with a changed payload is rejected without writes;
2. replay of an already-recorded receipt after a newer request returns the saved result without adding history;
3. the newer request can still be satisfied by a fresh output and a new receipt key.

This test is authored only and **NOT RUN**.

### Review disposition

- Request/receipt idempotency: SOURCE REVIEWED; targeted test authored.
- Concurrent duplicate receipt: SOURCE REVIEWED; existing regression authored, not run.
- Stale receipt replay: behavior explicitly characterized as stable idempotency replay; targeted regression authored.
- Historical event compatibility: PARTIAL — legacy behavior covered by authored test; deployed-history sampling unavailable.
- Producer atomicity: SOURCE REVIEWED for snapshot and forecast producers.
- Transaction manager: SOURCE PATCHED for nested cleanup poisoning; full behavioral verification remains pending authorized test execution.


## 8. Calculation-kind and producer coverage matrix

**Review status:** SOURCE INVENTORY COMPLETE FOR THE INSPECTED RECONCILIATION / INTELLIGENCE / FORECAST MODULES. TEST EXECUTION NOT AUTHORIZED AND NOT PERFORMED.

### Snapshot evidence contracts

| Snapshot kind | Typed evidence path | Manifest support | Authored location test | Disposition |
|---|---|---:|---:|---|
| `performance/v1` | `inputs.evidence_ids[]` | Yes | Yes | Supported |
| `market_intelligence/v1` | `inputs.evidence_ids[]` | Yes | Yes | Contract supported; producer not located in the two inspected producer modules |
| `strategic_scenario/v1` | `inputs.alternatives[name].evidence_ids[]` | Yes | Yes | Supported; deterministic key ordering and same-correction merge behavior covered |
| `portfolio/v1` | `inputs.decisions[name].evidence_ids[]` | Yes | Yes | Supported |
| `period_schedule/v1` | `inputs.initiatives[name].evidence_ids[]` | Yes | Yes | Supported |
| `portfolio_outcome/v1` | No snapshot evidence contract | No | Explicitly asserts no automatic locations | Excluded from automatic snapshot recalculation |
| `decision_learning_input/v1` | No snapshot evidence contract | No | Explicitly asserts no automatic locations | Excluded from automatic snapshot recalculation |

Unknown snapshot kinds do not receive inferred evidence paths. In `_affected_calculations`, unsupported affected snapshots are retained for human review rather than silently dropped or offered an automatic receipt.

### Forecast contract

Forecast inputs use the persisted ordered `history[]` as their evidence-location contract. The inspected producer accepts three series kinds:

- `demand_actual` (default);
- `business_actual`;
- `entity_observation`.

The source review confirms all three pass through the same ordered history persistence and `attest_recalculation` call. However, the current R3 correction test explicitly exercises the default demand-actual path only. Dedicated correction/recalculation cases for `business_actual` and `entity_observation` remain **AUTHORED-TEST GAP / NOT PROVEN**.

### Producer boundary

The inspected `Intelligence.performance()` and `Forecasts._create()` producers persist the calculation and call `attest_recalculation` within the same transaction. The source review did not identify a `market_intelligence/v1` producer in those two modules. This is not a repository-wide proof that no other producer exists; the producer inventory remains scoped to the files inspected on this branch.

### Readiness decision

Do not widen the snapshot contract to `portfolio_outcome/v1` or `decision_learning_input/v1` merely because their names appear in downstream evidence or learning flows. Their exclusion is intentional until a dedicated input contract and lifecycle semantics are specified.

Before test authorization, add or explicitly disposition:
1. forecast recalculation coverage for `business_actual`;
2. forecast recalculation coverage for `entity_observation`;
3. repository-wide identification of any additional recalculation-eligible producers, including the actual producer (if any) for `market_intelligence/v1`;
4. a documented decision on whether unsupported affected snapshots remain human-review-only in every correction disposition.


## 9. Repository producer inventory and expanded authored coverage

The earlier Section 8 producer note is refined by a repository-tree review and direct source inspection:

| Producer / path | Output kind | Shared persistence path | Recalculation attestation |
|---|---|---|---|
| `Intelligence.performance()` | `performance/v1` | `intelligence.snapshot()` | Yes |
| `Intelligence` strategic-scenario calculation | `strategic_scenario/v1` | `intelligence.snapshot()` | Yes |
| `MarketIntelligence` operations (position, competitors, index, signals) | `market_intelligence/v1` | `market_intelligence._save()` → `intelligence.snapshot()` | Yes |
| `Portfolio` decision portfolio | `portfolio/v1` | `intelligence.snapshot()` | Yes |
| `Portfolio` outcome publication | `portfolio_outcome/v1` | `intelligence.snapshot()` | Yes, but automatic recalculation is intentionally unsupported |
| `Scheduling` period schedule | `period_schedule/v1` | `intelligence.snapshot()` | Yes |
| `Forecasts._create()` | forecast version | direct `forecast_versions` persistence | Yes |

The shared snapshot helper inserts the immutable version and calls `attest_recalculation` inside the caller's transaction. Forecast uses its own persistence path and invokes the same attestation function in that transaction.

`decision_learning_input/v1` is validated as an optional quality-input snapshot by the learning proposal path in `store.py`; this review did not find a producer for that kind in the inspected runtime source. It remains explicitly unsupported for automatic correction-driven recalculation. Do not infer a producer or typed evidence contract from the consumer-side validation alone.

### New authored tests (not run)

Added to `test_02i_recalculation_lineage_r3.py`:

- `test_market_intelligence_producer_uses_exact_input_attestation`: creates a market-position snapshot, corrects one source observation, requests recalculation, generates a fresh snapshot through the market-intelligence producer, and records its receipt.
- `test_forecast_recalculation_supports_business_and_entity_series`: exercises both non-default forecast series kinds, rejects a pre-request calculation as a stale receipt, then records a fresh post-request forecast.

These cases extend the suite's producer coverage beyond the existing performance and demand-actual forecast flows. They are authored only; no execution result is claimed.

### Correction-disposition source review

The lineage resolver accepts only a unique, unambiguous chain. Historical correction journal records with a replacement and disposition `RESOLVED` or `SUPERSEDED` advance the chain. Correction records with `WITHDRAWN` or `REJECTED`, or without a usable replacement, terminate automatic recalculation. In the current public transition API, `supersede` creates a replacement correction; `withdraw` creates a correction without a replacement; `reject` rejects the challenger submission and preserves the existing evidence (it is not an evidence-withdrawal correction); `retain` likewise does not manufacture a replacement edge. Cycles, multiple competing edges, malformed impact ownership, missing evidence and ambiguous history are rejected.

**Remaining review gap:** tests should explicitly exercise the public transition path for withdrawal and rejection when a previously affected calculation exists, proving that no later request/receipt can make the old evidence executable again. Existing source logic blocks these dispositions; public-path regression coverage is not yet demonstrated here.

### Readiness update

- Producer inventory: materially expanded and direct source paths checked; no claim of proof for future or external producers.
- Snapshot kind coverage: five explicit contracts; two explicitly excluded.
- Forecast kind coverage: three accepted kinds, with newly authored recalculation cases for the two non-default kinds.
- Correction disposition: source reviewed; public-path withdrawal/rejection regression cases remain to be authored.
- Tests / CI: NOT RUN.


## 10. Withdrawal classification defect corrected

### Finding

The public `withdraw` path creates an evidence-correction event with `replacement_id = null`. Before this change, impact classification marked every forecast and every supported snapshot kind as `RECALCULATION_REQUIRED`, regardless of whether a replacement existed. The later request path necessarily failed because a valid exact-input manifest cannot be built without replacement evidence. This exposed a misleading and non-completable workflow.

### Source correction

Impact classification now marks a forecast or supported snapshot as `RECALCULATION_REQUIRED` only when the correction has a non-null replacement evidence ID. A withdrawal with no replacement is classified `REVIEW_REQUIRED`, remains `review_required = true`, and may be acknowledged, but cannot enter the automatic recalculation request/receipt path. Historical calculation records remain retained.

### Authored regression case (not run)

Added `test_withdrawn_evidence_routes_affected_snapshot_to_human_review` and `test_withdrawn_evidence_routes_affected_forecast_to_human_review` to `test_02i_recalculation_lineage_r3.py`. They exercise public withdrawal transitions for both output kinds, verify human-review-only classification and refusal of automatic recalculation requests; the snapshot case also verifies explicit acknowledgement remains available.

### Current readiness

This closes the source-level classification inconsistency for withdrawn evidence. It does not establish runtime behavior until the authored regression suite is run with explicit authorization. A matching forecast-withdrawal test remains desirable to ensure both output kinds share the same rule.


## 11. Successive correction chronology and prior-receipt invalidation

**Status:** SOURCE REVIEW COMPLETE FOR THE INSPECTED CORRECTION / REQUEST / RECEIPT PATHS; TARGETED REGRESSION AUTHORED — NOT RUN.

### Chronology and lineage findings

- A correction to a replacement evidence record is permitted as a later edge in the same lineage. _correct() rejects a second correction of an already-corrected predecessor and rejects a successor whose effective time predates the earlier replacement's correction.
- _effective_lineage() resolves the original evidence through the complete unique chain, not merely the most recent edge. Cycles, competing outgoing edges, withdrawn/rejected edges, missing evidence, and ambiguous company attribution remain fail-closed.
- _affected_calculations() walks backward from the newly corrected evidence through earlier replacement edges, so a calculation that still references the root predecessor remains in scope for a later correction of a descendant.
- _input_manifest() resolves every typed input location to the current terminal replacement. A request for a later correction therefore binds the complete chain and exact output inputs, rather than only substituting the most recent predecessor.
- Receipt recording rechecks current evidence eligibility and reconstructs the manifest from the current correction journal. Once a later correction supersedes the earlier replacement, a new receipt attempt against the earlier correction fails; the prior replacement cannot be made current again by reusing its old output.
- Replaying the original idempotency key returns the original stored receipt result without appending a new review event. This is historical idempotency replay, not a new receipt authorization. A different request key is evaluated against current lineage and is rejected when the old replacement is superseded.

### New authored regression (not run)

Added test_later_correction_invalidates_new_receipt_for_prior_replacement. It exercises the public transition and review APIs through:
1. first correction, exact-input request, output generation, and receipt;
2. a second correction that supersedes the first replacement;
3. replay of the first receipt key, asserting no journal/checkpoint change;
4. a new receipt key against the first correction/output, asserting rejection and no journal/checkpoint change;
5. a fresh request, output, and receipt for the second correction.

The regression is authored only. It has NOT BEEN RUN.

### Disposition

No source defect was established in the inspected successive-correction path, so no runtime source change was made in this review step. The new regression is intended to lock the reviewed behavior. This is source-level evidence only; it does not prove runtime correctness until tests are explicitly authorized and executed.

Historical deployed-journal compatibility remains unproven without representative retained database fixtures. No tests, CI, migrations, generators, or --check commands were run.


## 12. Reject stale recalculation requests after a successor correction

**Status:** SOURCE DEFECT IDENTIFIED AND CORRECTED; REGRESSION AUTHORED — NOT RUN.

### Finding

When a later correction superseded the replacement evidence of an earlier correction, the earlier correction's impact remained historically readable. The request path rebuilt its manifest through the full lineage, but did not require the earlier correction's own replacement evidence to remain current. Consequently, a new request could be journaled against a superseded correction even though receipt validation would later reject that replacement as ineligible. This created a non-completable pending request and could distort the latest-request ordering for the calculation object.

### Correction

The exact-input manifest builder now requires the correction's declared replacement evidence to be current before constructing a new manifest. A request against a correction whose replacement has since been superseded, withdrawn, or otherwise made ineligible is rejected at request creation. The check is also re-applied when validating a manifest for receipt, preserving fail-closed behavior if lineage changes after the request.

### Regression authored (not run)

Extended test_later_correction_invalidates_new_receipt_for_prior_replacement to attempt a new recalculation request against the first correction after the second correction supersedes its replacement. The test expects rejection and verifies that the journal checkpoint is unchanged. The existing fresh request/output/receipt path for the second correction remains in the same regression.

### Limits

This is source-reviewed and regression-authored only. No tests, CI, migrations, generators, or --check commands were run. The change does not delete historical impact records or prior receipts; it prevents new requests from being created against stale correction replacements.


## 13. Multi-predecessor alias coalescence across typed snapshot evidence sets

**Status:** SOURCE DEFECT IDENTIFIED AND CORRECTED; CROSS-CONTRACT REGRESSION AUTHORED — NOT RUN.

### Finding

The exact-input reconstruction already coalesced two predecessor references that resolve to the same replacement through the same correction edge, but it permitted this only for strategic_scenario/v1. The other supported snapshot contracts also model their typed evidence_ids collections as distinct evidence sets: performance/v1 and market_intelligence/v1 use a flat evidence_ids set; portfolio/v1 uses per-decision evidence_ids sets; period_schedule/v1 uses per-initiative evidence_ids sets. A multi-predecessor correction could therefore be valid in lineage but fail exact-input reconstruction for these contracts because two original positions resolve to the same replacement.

### Correction

Coalescence is now permitted for every explicitly supported typed snapshot evidence contract, but only within the same evidence_ids collection and only when the terminal replacement and terminal correction edge are identical. Different correction edges converging on one terminal remain rejected. Separate decision, initiative, or alternative collections remain separate because coalescence is grouped by the containing collection path. Forecast history remains ordered and is not included in this set-coalescence rule.

### Regression authored (not run)

Added test_multi_predecessor_aliases_coalesce_within_every_typed_evidence_set. It covers all five supported snapshot contracts and confirms same-edge aliases reduce to one terminal evidence ID within each collection. It also verifies that different correction edges converging on the same terminal are rejected. The existing public multi-predecessor strategic-scenario test remains in place.

### Limits

Source-level review and test authoring only. Tests, CI, migrations, generators, and --check were not run. This does not establish runtime correctness until execution is explicitly authorized.


## 14. Derived-snapshot dependency gating for recalculation eligibility

**Status:** SOURCE DEFECT IDENTIFIED AND CORRECTED; REGRESSION AUTHORED — NOT RUN.

### Finding

The dependency graph recursively discovers downstream snapshots and forecasts through exact persisted references. However, the impact classifier previously marked every supported snapshot kind as RECALCULATION_REQUIRED merely because it appeared in that dependency closure. Exact recalculation manifests, by contrast, authorize only explicit typed evidence locations in the calculation's own inputs. A portfolio that depends on an affected strategic-scenario or conflict snapshot, or a schedule that depends on an affected portfolio snapshot, can therefore be transitively affected without having a direct typed evidence lineage path for the correction. Such an object could be advertised as automatically recalculable even though request creation must reject it. More seriously, a downstream calculation that also has direct evidence inputs could be recalculated while retaining an affected upstream snapshot identifier.

### Correction

Added `_recalculation_eligible`. Automatic recalculation now requires (1) a direct lineage record with non-empty typed evidence `lineage_references`, (2) a supported snapshot evidence contract where applicable, and (3) no other affected snapshot/forecast identifier embedded in the snapshot's persisted inputs. This keeps direct evidence recalculation available while routing transitive-only or stale-upstream-dependent calculations to REVIEW_REQUIRED. Forecasts also require direct lineage references. The full affected dependency closure remains visible in the impact report; only automatic recalculation eligibility is narrowed.

### Regression authored (not run)

Added `test_recalculation_requires_direct_lineage_and_no_affected_snapshot_parent`, covering direct supported evidence, transitive-only dependency, a portfolio with an affected strategy parent, a schedule with an affected portfolio parent, unsupported snapshot kinds, and direct forecast history.

### Limits

Source review and test authoring only. No tests, CI, migrations, generators, or --check were run. Runtime behavior and full producer-level integration remain unverified pending explicit test authorization.


## 15. Active snapshot consumption must reject transitively ineligible evidence

**Status:** SOURCE DEFECT IDENTIFIED AND CORRECTED; REGRESSION AUTHORED — NOT RUN.

### Finding

The active-snapshot guard previously checked only the explicit `decision_snapshot_superseded` journal marker. Evidence correction changes predecessor eligibility, and the dependency graph can identify snapshots and downstream artifacts that still depend on that now-ineligible evidence. However, active consumers such as Portfolio and Scheduling rely on `require_current_snapshot` before consuming strategy, conflict, portfolio, or schedule snapshots. Without a transitive evidence-eligibility check in that guard, an old strategic scenario or portfolio snapshot could remain consumable after its underlying evidence had been superseded.

### Correction

`require_current_snapshot` now performs both checks: explicit snapshot supersession and `require_objects_current(conn, version)`, which traverses exact persisted dependencies and rejects any object that depends on ineligible evidence. Existing active consumers inherit this guard without adding divergent per-engine checks. Historical `read` remains available for audit; the guard applies where a caller explicitly requires a current snapshot.

### Regression authored (not run)

Added `test_current_snapshot_guard_rejects_transitive_ineligible_evidence`. It creates a real evidence correction against an existing performance snapshot and verifies that the snapshot cannot pass the active-current guard afterward.

### Limits

Source review and test authoring only. No tests, CI, migrations, generators, or --check were run. The broader active-consumer call graph still requires review to ensure every execution/approval entry point uses the current-snapshot guard where appropriate.


**Consumer call-site completion:** `Scheduling.evaluate` now explicitly applies the strengthened current-snapshot guard to its consumed portfolio snapshot before reading its allocation; its existing guard on the linked conflict snapshot also inherits transitive evidence validation. `Portfolio.evaluate` already applies the guard to its strategy and conflict snapshots. These are source-level call-site changes only; no runtime test was run.


## 14. Portfolio, schedule, and downstream decision lineage review

**Status:** SOURCE REVIEW COMPLETED FOR THE INSPECTED PATHS; NO SOURCE DEFECT CONFIRMED; ADDITIONAL REGRESSION AUTHORED — NOT RUN.

### Reviewed propagation path

Evidence correction impact is expanded through exact persisted references. The dependency traversal parses structured JSON references and follows the resulting graph; it does not rely on substring matches. Portfolio snapshots retain their decision evidence collections and explicit strategy/conflict snapshot references. Period schedule snapshots retain initiative evidence collections and explicit portfolio and prior-schedule references. Decision, execution, case, workflow, outcome, and related records are separately typed in the dependency inventory.

### Recalculation boundary

Automatic recalculation eligibility requires direct typed evidence lineage. For snapshots, it is also denied when any consumed upstream snapshot identifier appears in the affected snapshot set. This prevents a schedule from being automatically recalculated while its consumed portfolio, conflict, strategy, or prior-schedule parent remains affected. A directly affected downstream snapshot without an affected parent can remain eligible, subject to the exact-input manifest and generation/receipt checks. Downstream decisions are classified for human reconsideration; execution history is retained rather than silently rewritten.

### Exact-input and producer checks

Portfolio evaluation requires current strategy/conflict snapshots when those inputs are supplied. Scheduling with a portfolio requires a current eligible portfolio and current conflict snapshot, validates the same company/context, and checks initiative alignment with allocated decisions before saving the schedule. Snapshot persistence and recalculation attestation are performed in the producer transaction for the reviewed snapshot producers. The exact manifest then verifies the reconstructed full calculation inputs, while the dependency check confirms the generated output is linked to each terminal replacement evidence record.

### Additional regression authored (not run)

Expanded test_recalculation_requires_direct_lineage_and_no_affected_snapshot_parent to cover a multi-hop affected parent set (strategy, conflict, portfolio, and schedule) and the contrasting case where the schedule's upstream parents are not affected. This is source-level regression coverage only; no tests were executed.

### Remaining boundary

This review does not establish that every possible management workflow producer or deployment-specific historical record has been exercised. Historical database compatibility still requires representative journal/database fixtures or a controlled exported dataset. Tests, CI, migrations, generators, and --check remain unrun.

## 15. Follow-up source review — decision, execution and outcome lifecycle

**Review date:** 2026-12-16  
**Status:** SOURCE REVIEW UPDATED — TESTS NOT RUN — NOT ACCEPTED.

### Decision revision immutability

- Management decision proposals persist a new immutable `decisions` row and a matching `general_decision_revisions` row. The issue points to the current revision; prior decision traces are not overwritten.
- `_decision()` verifies the decision checksum and binds the trace to the issue, company and exact decision ID.
- Approval binds to the exact decision checksum and revalidates the linked strategy, conflict, portfolio, optional forecast and schedule dependencies. It also verifies that the recommendation remains in the approved feasible allocation.
- The dependency graph includes decision traces and revision rows. A corrected source evidence record therefore reaches the affected decision and classifies it as `HUMAN_RECONSIDERATION`; its historical status remains `RETAINED`, and current status becomes `AFFECTED`.
- Subsequent management actions that authorize or advance execution (approval, assignment, request, dispatch, acknowledgement, claim and corroboration) invoke `require_objects_current` against the issue and decision lineage. Affected decisions cannot continue through those authorization steps as if still current.

### Execution history and outcome measurement

- The impact writer explicitly classifies affected execution records as `EXECUTION_HISTORY_RETAINED`; it does not rewrite or erase dispatch, acknowledgement, claim or corroboration history.
- The management measurement step is intentionally not treated as a new execution authorization. It can preserve a historically completed execution and its subsequent actual measurement. Its immutable outcome artifact remains linked to the issue and decision revision, the execution corroboration, measured evidence, and (when integrated) the exact strategy/conflict/portfolio snapshot IDs.
- Closing an issue and publishing learning both call current-object checks over the outcome lineage. This prevents a historical outcome that is now affected by a correction from silently becoming a closed, approved learning basis.
- Portfolio outcome roll-up independently checks the portfolio, strategy and conflict snapshots are current; checks each outcome artifact's content identity; verifies the linked management decision trace checksum and its exact issue/decision identity; and requires the decision trace to match the exact portfolio, strategy, conflict and recommendation context. The roll-up is non-causal and preserves individual measurement records rather than summing across unlike subjects.

### Separate workflow lifecycle

- The independent decision workflow binds approval and execution to the stored decision checksum and recomputes the current trace before recommendation, approval and execution.
- Outcome evaluation occurs after execution and is intentionally distinct from pre-execution authorization. It requires a closed case and a verified outcome for the same decision. This path needs an explicit regression proving that a post-execution evidence correction preserves the historical execution/outcome record but does not permit a stale decision to be newly authorized or treated as current.
- The review did not identify a confirmed source defect in these paths. The remaining uncertainty is behavioral: no tests have been run, and the post-execution correction boundary must be covered by a focused adversarial regression before acceptance.

### Required next regression coverage (authored specification only; not run)

1. Create and approve a decision against a known evidence set; preserve its exact decision ID, revision and checksum.
2. Record execution authorization and immutable execution receipts.
3. Correct one evidence input used by the decision after execution.
4. Assert the impact report retains the original decision and execution objects, classifies the decision for human reconsideration and execution history as retained, and does not mutate the original decision trace/checksum or receipt history.
5. Assert a fresh pre-execution authorization/dispatch attempt against the affected decision is rejected until a newly evaluated and explicitly approved current decision exists.
6. Permit historical outcome capture only with the exact original decision and execution chain; assert closure/learning cannot promote affected historical outcome evidence into current learning without the required current review.
7. Assert a new decision revision references current replacement evidence and does not rewrite the old revision or retroactively change the old decision's information set.
8. Assert portfolio outcome roll-up keeps the exact portfolio/strategy/conflict IDs and exact management decision revision linkage for every measurement, including multiple cases for one portfolio allocation.

No source code was changed during this review section. The test cases above are a required coverage plan, not tests executed or a claim of passing.

## 16. Decision-quality freshness after evidence correction

**Review date:** 2026-12-16  
**Status:** SOURCE DEFECT FIXED IN BRANCH — REGRESSIONS AUTHORED — TESTS NOT RUN — NOT ACCEPTED.

### Confirmed defect

Source review found three decision-quality entry points that could create a new quality/learning-input record without first checking whether the decision remained current after an evidence correction:

1. `Quality.review_decision()` could freeze a new decision-time quality snapshot for a management decision whose source lineage had become affected.
2. `Quality.measure()` could create a new `decision_learning_input/v1` snapshot for a completed independent workflow whose decision lineage had since become affected.
3. `Quality.measure_decision()` could create a new `decision_learning_input/v1` snapshot for a measured management decision whose source lineage had since become affected.

The existing generic management lifecycle guards prevent learning proposal/approval/publication from advancing on affected issue/decision objects, but they do not substitute for freshness checks at these direct quality service entry points. The workflow pre-execution `Quality.review()` already had the correct current-object guard; the three methods above were inconsistent with it.

### Implemented correction

- Added `require_objects_current(conn, decision_id)` to `review_decision()` after decision identity/checksum validation and before recording the frozen quality snapshot.
- Added `require_objects_current(conn, row["decision_id"])` to workflow `measure()` after validating the workflow, frozen review and decision checksum, before generating a learning-input snapshot.
- Added `require_objects_current(conn, decision_id)` to management `measure_decision()` after validating the management decision trace, before generating a learning-input snapshot.
- The guards reject new quality/learning-input records for decisions whose dependency lineage is no longer eligible. They do not rewrite frozen historical decision-quality snapshots, existing outcome artifacts, or execution history. A corrected decision must be re-evaluated and approved as a new current decision revision before a new quality/learning input can be produced.

### Authored regressions (not executed)

Added `QualityCorrectionGuardTests` to `runtime/tests/test_02i_recalculation_lineage_r3.py`:

- `test_decision_time_review_checks_current_lineage`
- `test_workflow_outcome_quality_measurement_checks_current_lineage`
- `test_management_outcome_quality_measurement_checks_current_lineage`

These focused tests inject an affected-lineage rejection at the shared guard and assert that each entry point invokes it with the exact decision identity before proceeding. They are authored tests only; no test, CI, migration, generator or check command was run.

### Remaining review boundary

The fix closes the identified direct quality-entry gap at source level. It does not establish production acceptance, and it does not prove that all external learning consumers or historical databases contain representative correction histories. The full correction-to-learning lifecycle still requires the broader integration and adversarial regression pass after the test freeze is lifted.


## 16. Learning lifecycle integrity — stale predecessor rollback

**Review date:** 2026-12-16  
**Status:** SOURCE DEFECT IDENTIFIED AND PATCHED — REGRESSION AUTHORED — TESTS NOT RUN — NOT ACCEPTED.

### Scope reviewed

Reviewed the learning lifecycle in `runtime/rc3/independent/management.py`, including issue-time advisory selection, proposal creation, approval, publication, active lesson pointer updates, and rollback. Also reviewed the correction dependency registry and the existing management lifecycle regression suite.

### Findings

1. **Historical learning is append-only.** Proposals, approvals, publications and rollback records are immutable general artifacts. The rollback path changes the active pointer; it does not delete prior learning artifacts or rewrite their bodies.
2. **Publication uses compare-before-update semantics.** A proposal captures the active lesson it intends to replace. Publication checks that the active pointer still equals that captured predecessor before updating it. This prevents a stale competing proposal from overwriting a newer active lesson.
3. **New issue advisory use is guarded.** Issue creation calls `require_objects_current` for the selected active lesson. The dependency registry includes learning proposals and their artifact/predecessor references, allowing correction-affected lessons to be rejected rather than silently used as current advice.
4. **Rollback defect confirmed.** The prior implementation restored `lesson["replaces"]` directly, without revalidating that predecessor's exact outcome/review chain and evidence eligibility. A predecessor that became stale after the successor was published could therefore be reactivated.
5. **Successive lesson conflicts.** The active pointer compare in publication prevents two proposals based on the same old active lesson from both publishing sequentially. The second publication fails after the first changes the pointer. Rollback must not bypass this guard by reviving an invalid predecessor.

### Source correction

Rollback now validates a predecessor before restoring it:
- verifies artifact identity, learning contract, track, classification and company;
- revalidates the predecessor's exact outcome/review chain through `_learning_chain`;
- rechecks dependency currentness and source evidence validity;
- requires an immutable publication artifact for the predecessor.

If any of these checks fails, rollback clears the active pointer rather than reactivating a stale lesson. The prior lesson remains in immutable history. The rollback artifact records `restore_status=PREVIOUS_LESSON_NOT_CURRENT` and `restored=null`; valid predecessors are restored with `PREVIOUS_LESSON_RESTORED`. With no predecessor, it records `NO_PREDECESSOR`.

### Regression authored

Added `test_rollback_does_not_reactivate_superseded_learning_basis` to `runtime/tests/test_general_management_lifecycle.py`. It models a predecessor whose learning chain has become non-current and asserts that rollback clears the active pointer while preserving a rollback artifact that records the reason/status. This test is authored only and **NOT RUN**.

### Remaining boundaries

- No test execution, CI, generators, `--check`, migrations or production database inspection was performed.
- The new regression covers the stale-predecessor rollback branch; successful predecessor restoration remains covered by the existing lifecycle scenario but has not been executed in this work.
- The learning dependency graph is source-reviewed. Runtime proof that every historical producer and every old persisted artifact shape is represented remains outstanding.
- Learning proposal, approval, publication and rollback are not an independent acceptance of the full learning subsystem.


## 17. Active learning pointer versus immutable publication/rollback ledger

**Review date:** 2026-12-16  
**Status:** SOURCE DEFECT IDENTIFIED AND PATCHED — LONG-CHAIN REGRESSIONS AUTHORED — TESTS NOT RUN.

### Review scope

Reviewed the active lesson index `active_issue_lessons`, proposal predecessor links, publication and rollback artifacts, correction dependency traversal, and the transition sequence for successive lessons and repeated rollback across different issue records.

### Findings

1. Publication and rollback update the active index and append immutable lifecycle artifacts in the same caller transaction. The normal transition path therefore has atomic write semantics.
2. Publication uses the proposal's captured predecessor as a compare-and-set baseline. A competing proposal based on an earlier active lesson cannot overwrite a later publication.
3. A successor rollback may restore its predecessor only after the predecessor's exact outcome/review chain, evidence eligibility, company/classification and publication existence are revalidated. If correction has invalidated that predecessor, rollback clears the active pointer instead.
4. A remaining integrity gap existed: `_active` trusted the mutable index row without reconstructing the expected state from immutable publication/rollback artifacts. A drifted or manually inconsistent pointer could therefore be accepted as the baseline for a later proposal, or used as the comparison target during publication/rollback.

### Source correction

`Management._active` now reconstructs the expected pointer in artifact row order for the requested company and classification:
- every publication must extend the currently reconstructed predecessor;
- every rollback must target the currently reconstructed active proposal;
- rollback targets must be the proposal's declared predecessor or null;
- restoration status must agree with the restored pointer;
- referenced proposals must exist, belong to the same company, and use the supported advisory track.

The reconstructed pointer is compared with `active_issue_lessons`. Any mismatch or malformed lifecycle link fails closed with a `ValueError`; the code does not silently repair or rewrite history. Since proposal creation, publication and rollback all use `_active`, the consistency check applies at each transition boundary.

### Regression authored

Added `test_active_learning_index_matches_long_publication_rollback_ledger`. It constructs a three-lesson chain, publishes all three, rolls back twice, and checks the resulting pointer. It also injects (in the isolated test fixture) an index mismatch and a rollback event that points to a non-predecessor; both must be rejected. The test is authored only and **NOT RUN**.

The earlier `test_rollback_does_not_reactivate_superseded_learning_basis` remains in place for the correction-interleaved stale-predecessor case.

### Remaining limits

- No tests, CI, migrations, generators, or `--check` were run.
- The new ledger reconstruction is source-reviewed; persisted historical databases and older artifact variants have not been runtime-replayed.
- The ordering contract currently relies on SQLite insertion order (`rowid`) for immutable `general_artifacts` records. If the schema later changes to a storage model without stable insertion order, the ledger needs an explicit monotonic lifecycle sequence.
- This is not independent acceptance of the learning subsystem or production readiness.


## 18. Learning publication/rollback concurrency and serialization

**Review date:** 2026-12-16  
**Status:** SOURCE REVIEW COMPLETE — NO ADDITIONAL SOURCE DEFECT CONFIRMED — CONCURRENCY REGRESSION AUTHORED — TESTS NOT RUN.

### Execution path traced

Traced the production command path:
`management_step` → `GovernanceQueue.step` → `Rc3Database.transaction` → `GovernanceQueue._process` → `Management.apply` → `publish_learning` / `rollback_learning`.

The governance queue selects the next queued event and processes it inside one database transaction. The same transaction includes issue revision validation, active lesson ledger validation, pointer mutation, lifecycle artifact insertion, and governance event completion.

### Concurrency controls confirmed in source

1. The outer transaction begins with SQLite `BEGIN IMMEDIATE`. This obtains the write reservation before queue selection and lifecycle processing, serializing competing writers across database connections/processes.
2. A second queue worker cannot select/process against the pre-commit state while the first writer is processing. After the first commit, the next worker reads the committed lifecycle ledger and active index.
3. `Management.apply` checks the issue stage and expected revision before executing a lifecycle transition. Duplicate or stale commands for the same issue cannot advance the same revision twice.
4. Governance event identifiers are idempotent: the same identifier and digest return the existing event; reuse with a different digest is rejected.
5. Publication performs a compare against the proposal's captured predecessor through `_active`. A competing proposal based on an older predecessor is rejected after the winner commits.
6. Rollback verifies that the lesson being rolled back is still the active lesson. A concurrent publication that wins first makes the rollback stale; a rollback that wins first makes a competing proposal based on the displaced lesson stale.
7. Lifecycle pointer updates and publication/rollback artifacts are part of the same transaction. A failure before commit rolls back both, avoiding a committed index-only or ledger-only transition.
8. A lifecycle conflict is returned through the governance processor as a terminal validation failure (`DEAD`), not silently retried against a different baseline. A database lock/busy failure is not converted into a successful transition; transaction cleanup is delegated to the database transaction manager.

### Regression authored

Added `test_competing_learning_publications_serialize_and_reject_stale_baseline`:
- uses two independent SQLite connections to the same temporary database;
- holds a first `BEGIN IMMEDIATE` writer while a competing publisher attempts its transaction;
- commits the first publication;
- verifies the second transaction observes the newly active lesson and cannot use its stale captured predecessor;
- then repeats the schedule with a rollback holding the write transaction while a competing successor publication waits;
- verifies the successor observes the restored predecessor and cannot publish against the displaced lesson.

This is a deterministic concurrency schedule, not a stress/load test. It is authored only and **NOT RUN**.

### Review limits

- No tests, CI, migrations, generators, `--check`, stress tests, or production database replay were run.
- This confirms serialization through the governed queue path. Direct callers that bypass `GovernanceQueue` and invoke `Management.apply` with an unmanaged connection are outside the production command path reviewed here and must preserve the caller-owned transaction contract.
- Cross-process lock timeout behavior and retry policy should be validated in the later authorized test phase on the supported deployment filesystem/database configuration.
- No additional source change was required in this review.


## 19. Learning lifecycle crash recovery and backup/restore integrity

**Review date:** 2026-12-16  
**Status:** SOURCE REVIEW COMPLETE — RECOVERY GUARD IMPLEMENTED — REGRESSION TESTS AUTHORED — TESTS NOT RUN.

### Crash-window review

The governed learning transition is executed inside `GovernanceQueue.step`'s outer `Rc3Database.transaction()` (`BEGIN IMMEDIATE`). Within that transaction:
- the selected governance event is read;
- `Management.apply` performs the requested lifecycle transition;
- publication/rollback updates `active_issue_lessons` and appends the immutable lifecycle artifact;
- the governance event state, attempt count, result and audit event are updated;
- the outer transaction commits.

Therefore, a process interruption before commit must roll back the lesson pointer, lifecycle artifact, issue revision and governance event state together. The durable event remains `QUEUED` (or its prior durable state) and can be processed after restart. An interruption after commit leaves the event `COMPLETED`; replaying the same queue step must not apply the lifecycle transition again.

The existing execution-outbox recovery contract remains separate: filesystem publication is recoverable from its durable outbox intent and lease protocol. This review does not claim exactly-once external execution.

### Backup/restore finding and correction

The existing `Brain.backup` uses SQLite's online `Connection.backup()` API and verifies the destination database before accepting the backup. SQLite's online backup preserves the database's rowids; this matters because the learning lifecycle reconstruction currently orders immutable publication/rollback artifacts by `general_artifacts.rowid`.

The previous backup verifier checked SQLite integrity and other audit chains, but did not check that the mutable `active_issue_lessons` index agreed with the immutable `LearningPublication/v1` / `LearningRollback/v1` history. A structurally valid database with a logically drifted learning pointer could therefore be backed up without this specific inconsistency being detected.

Implemented in `trust_boundary.verify_database` for schema version 8 and later:
- enumerate every company/classification represented by either the active index or an issue-advisory learning proposal;
- reconstruct each expected active pointer through `Management._active`;
- reject malformed, broken, cross-company or inconsistent publication/rollback history;
- reject any mismatch between reconstructed history and the stored active index.

Since `Brain.backup` verifies both the source and the SQLite online-backup destination, the backup boundary now checks learning lifecycle consistency on both sides.

### Regressions authored

1. `test_learning_rollback_replays_after_precommit_process_interruption`
   - queues a rollback command;
   - performs its management transition inside a transaction, then raises a simulated process-interruption exception before commit;
   - checks that the transaction leaves the event queued, attempts unchanged, no rollback artifact, and the published lesson still active;
   - reopens the normal command path, processes the event once, then confirms a subsequent worker step is idle and the rollback artifact count is exactly one;
   - validates the recovered lifecycle ledger and active index.

2. `test_active_learning_backup_restore_revalidates_publication_ledger`
   - backs up a database while a lesson is actively published;
   - restores the SQLite backup into a separate private directory;
   - verifies database integrity and reconstructs the same active lesson from the immutable ledger;
   - deliberately drifts the restored active index and confirms verification fails closed.

The existing full-lifecycle backup/restore regression remains in place. The new test preserves an active lesson across backup/restore rather than testing only a post-rollback empty pointer.



### Additional unresolved ordering risk — SQLite rowid is not a permanent sequence

The online backup API preserves rowids in the backup copy, so the tested backup/restore path retains the current ordering. However, `general_artifacts.id` is a TEXT primary key, not an `INTEGER PRIMARY KEY`. SQLite does not guarantee that an implicit rowid remains stable across operations such as `VACUUM` for tables without an INTEGER PRIMARY KEY. Since `Management._active` (and `Management._latest`) currently use `ORDER BY rowid`, a database rebuild/VACUUM could reorder lifecycle history and make a valid long publication/rollback chain appear broken or, in an adverse ordering, be reconstructed incorrectly.

This is not fixed by the current backup verifier. The safe architectural correction is an explicit immutable monotonic artifact/lifecycle sequence persisted in the schema and used by lifecycle reconstruction and latest-artifact selection, with a migration that backfills legacy rows deterministically and verifies the resulting chain before activation. The PR's current no-schema-change scope is preserved; this item remains an explicit blocker for durable recovery across database rebuilds and must not be represented as closed.

### Recovery boundaries and limitations

- No dedicated restore CLI/API exists in the reviewed command dispatcher. The current regression restores the SQLite online-backup artifact into a private deployment directory and retains the matching principals/deployment configuration. A supported operator-facing restore workflow remains to be specified before production use.
- The backup is the SQLite database, not a complete deployment bundle. External execution-outbox files, key material, principals, deployment configuration, and other private assets require their own coordinated backup/restore policy. Do not treat a database-only backup as a complete disaster-recovery package.
- No tests, CI, migrations, generators, `--check`, or actual process-kill / power-loss simulation were run.
- The crash regression models the pre-commit interruption by raising inside the transaction and verifies rollback/replay; it is not an OS-level kill test.
- No production backup was restored. These are source changes and authored regressions only, not operational recovery acceptance.



## 20. Learning lifecycle integrity — long-chain ordering and stale lesson restoration

**Review date:** 2026-12-16  
**Status:** SOURCE REVIEW COMPLETE — NO TESTS RUN — ORDERING DEFECT CONFIRMED — SCHEMA-LEVEL CORRECTION REQUIRED.

### Lifecycle path reviewed

Reviewed `Management.apply`, `learn`, `approve_learning`, `publish_learning`, `rollback_learning`, `_learning_chain`, `_active`, the learning dependency registration and currentness traversal, and the database verification hook.

The source currently enforces several important controls:
- Learning proposal creation requires the latest measured outcome and a review bound to that exact outcome.
- Approval revalidates the proposal's outcome chain, reviewer separation, quality-snapshot integrity, and outcome evidence.
- Publication rechecks the proposal/outcome chain, exact approval-to-proposal binding, reviewer separation, evidence, and the captured predecessor baseline.
- Publication and rollback update the active index and append their immutable lifecycle artifact in the same caller-owned transaction.
- Rollback only considers the immediate predecessor. It checks predecessor identity, company, classification, current outcome/review chain, dependency currentness, evidence validity, and existence of a publication record. A predecessor that fails those checks is not reactivated; the rollback records an empty restored pointer and `PREVIOUS_LESSON_NOT_CURRENT`.
- The active pointer is reconstructed from publication/rollback history and compared with the mutable `active_issue_lessons` index. Backup verification invokes that reconstruction.

### Confirmed ordering defect

The lifecycle reconstruction in `Management._active` orders publication/rollback artifacts by `general_artifacts.rowid`. The generic `Management._latest` selector also orders artifacts by `rowid DESC`; it selects the latest learning proposal, approval, outcome measurement and other artifact kinds.

The schema uses a TEXT artifact identifier rather than an `INTEGER PRIMARY KEY` rowid alias (the artifact insert contract is `INSERT OR IGNORE INTO general_artifacts VALUES (?,?,?,?,?)`). SQLite does not guarantee preservation of an implicit rowid as a durable application-level sequence for tables without an INTEGER PRIMARY KEY. Operations such as `VACUUM` or a table rebuild may change rowids.

Consequences:
1. A valid multi-publication / multi-rollback chain may be replayed in a different order and falsely fail as a broken predecessor chain.
2. More seriously, if the reordered events happen to satisfy the chain checks differently, the reconstructed active lesson can be wrong.
3. `_latest` may select a different proposal, approval or outcome measurement after a rebuild, changing which learning artifact the lifecycle treats as current.
4. The online SQLite backup path preserving rowids does not solve the independent VACUUM/rebuild ordering problem.

This means the current backup verifier is useful for detecting index drift against the order it sees, but cannot prove that the implicit rowid order is the historically correct lifecycle order after a database rebuild.

### Required correction before lifecycle acceptance

Do not patch this by sorting on timestamps, artifact IDs, lexical hashes, or JSON fields; none is a proven total causal order.

The durable correction requires an explicit immutable monotonic artifact sequence (or a dedicated lifecycle event sequence with an equivalent ordering guarantee), assigned transactionally at artifact creation and used by:
- `Management._active` for publication/rollback replay;
- `Management._latest` for selecting latest artifacts;
- management artifact history presentation where chronological order is claimed;
- backup/restore verification and any replay/rebuild tooling.

A schema migration must backfill existing artifacts in a deterministic legacy order, validate every reconstructed learning chain and active pointer, and fail closed if the legacy database cannot establish an unambiguous order. New writes must allocate the sequence atomically under the existing transaction/locking contract. The migration and compatibility behavior need dedicated authored regressions before any test execution is requested.

### Other lifecycle observations

- No source path was found that reactivates an invalid immediate predecessor during rollback; invalid predecessors are intentionally left inactive.
- Proposal publication uses compare-and-set semantics against the captured predecessor, so competing stale proposals are rejected when they reach the serialized transition.
- The current code does not recursively restore an older ancestor if the immediate predecessor is stale. This is the safer behavior; silently skipping ancestors would invent a new learning baseline.
- The stale-lesson checks are based on currentness of the predecessor proposal and its linked outcome/review plus evidence validation. This review did not establish an independent, complete semantic re-evaluation of whether the lesson's recommendation remains beneficial under every changed business context; that remains a separate policy/quality question, not a reason to weaken the current fail-closed rollback rule.

### Verification boundary

- Source review only. No tests, CI, migrations, generators, `--check`, VACUUM, database rebuild, or production database operation was run.
- No schema migration was made in this pass because the current branch's additive RC3 database wrapper does not own the base schema bootstrap; a safe correction must be designed against the actual migration runner and existing deployed schema versions, not improvised in the application layer.
- Learning lifecycle is **NOT ACCEPTED** until the explicit sequence migration, legacy backfill, replay validation, and authorized regression execution are completed.


## 21. Permanent artifact sequence migration — design completed

**Review date:** 2026-12-16  
**Status:** DESIGN DOCUMENTED — SCHEMA 20 FOUNDATION IDENTIFIED — APPLICATION CUTOVER NOT IMPLEMENTED — NO TESTS RUN.

### Important source correction

Further inspection found that the current branch already contains schema 20's `general_artifact_sequence` table, AUTOINCREMENT sequence, legacy `rowid` backfill, AFTER INSERT allocator trigger, and no-update/no-delete triggers. The earlier Section 20 wording that a sequence table still needed to be introduced is superseded: the table exists. The unresolved defect is that management readers still use `rowid` and do not consume the persisted sequence.

### Design decision

Use the existing `general_artifact_sequence` as the sole chronology source for every `general_artifacts` reader. Do not create a parallel sequence or renumber schema-20 values.

The design is recorded in `LEARNING_SEQUENCE_MIGRATION_DESIGN.md` and specifies:
- schema 21 adoption/validation and immutable migration attestation;
- exact artifact-stream and learning-state equivalence proofs;
- separate paths for live pre-schema-20 databases and databases already at schema 20;
- conversion of `_active`, `_latest`, history and execution-result selectors;
- fail-closed handling for missing/orphaned mappings, broken chains, pointer drift and altered triggers;
- regression coverage including long publication/rollback chains, concurrent inserts, backup/restore, VACUUM and table-rebuild simulation.

### Evidence limitation

For a database already at schema 20 without an independently retained pre-migration export/attestation, schema 21 can verify the persisted sequence's integrity and its agreement with the current learning ledger/index. It cannot manufacture an independent pre-schema-20 snapshot after the fact. The migration report must state this limitation rather than overclaim a before/after proof.

### Execution boundary

No schema migration, source reader cutover, tests, CI, VACUUM, table rebuild, or database operation was performed. This pass is a design and source-inspection result only. Implementation remains pending; learning lifecycle ordering remains NOT ACCEPTED.


## 22. Schema 21 durable artifact sequence — implementation and authored regressions

**Review date:** 2026-12-16  
**Status:** IMPLEMENTED IN WORKING BRANCH — REGRESSIONS AUTHORED — TESTS NOT RUN — NOT ACCEPTED.

### Implementation

- Added `runtime/rc3/independent/schema_v21.sql` with immutable `general_artifact_sequence_attestation` and update/delete guards.
- Extended the migration runner to upgrade schema 20 → 21. Existing schema-20 sequence values are adopted, not renumbered.
- For a live schema-19 → 20 → 21 migration, the runner captures the legacy artifact stream in rowid order before schema 20, then compares the exact ordered identity/content digest and active learning index after the schema-20 backfill, all within the existing outer write transaction.
- Added a schema-21 migration attestation containing the baseline artifact count, last sequence ordinal, ordered artifact digest, learning projection digest, and source schema.
- Runtime verification checks the sequence/artifact bijection, positive ordinals, immutable attested prefix, trigger presence and definitions, and current learning publication/rollback replay against the active index.
- The attested artifact digest covers only the migration-time prefix through `last_sequence`; normal future artifacts append beyond that boundary and do not invalidate the historical attestation. Current learning state is replayed and checked independently.
- Converted the chronology-sensitive `Management` readers: issue artifact history, latest artifact selection, execution result/verification selection, and publication/rollback replay now join to `general_artifact_sequence`.
- Updated hand-built lifecycle test fixtures to allocate sequence rows through an insert trigger and changed the remaining lifecycle test selector to use the sequence.
- Updated the management lifecycle test's expected runtime schema from 19 to 21.

### Authored regressions — not run

- Schema 19 legacy rowid stream → schema 20 backfill exact ordered identity/content equivalence.
- Schema 21 attestation and append-after-attestation prefix stability.
- Physical rebuild of the artifact table in reverse rowid order while preserving sequence order; long publication/rollback chain must reconstruct the same active lesson.
- VACUUM followed by latest-artifact selection and backup/restore verification.
- Sequence and attestation update/delete rejection.
- Backup verifier rejects a missing/replaced sequence allocator trigger.

These are authored regression cases only. No tests, CI, migration, VACUUM, database rebuild, or backup/restore operation was run.

### Remaining review boundaries

- Existing schema-20 databases have no independent pre-schema-20 baseline unless one was retained externally. The schema-21 attestation therefore adopts and validates their persisted sequence rather than claiming a retroactive independent before/after proof.
- Source review still needs a final repository-wide inventory of every query touching `general_artifacts`, including any non-management modules, before acceptance.
- The branch remains NONPROD and unaccepted. Do not merge or clean up historical branches.


### Section 22 amendment — complete chronology-reader inventory

A repository-wide source inventory of all 39 Python modules under `runtime/rc3/independent` found two additional chronology readers outside `management.py`:
- `management_effectiveness.py` artifact history selection;
- `portfolio.py` outcome-measurement aggregation.

Both now join `general_artifact_sequence` and order by its sequence. The remaining `rowid` use on `general_artifacts` is intentionally confined to the one-time schema-19 legacy capture immediately before schema-20 backfill. Other `rowid` occurrences found in the runtime concern unrelated tables.

Schema 21 also adds a no-replacement insert guard to prevent `INSERT OR REPLACE` from silently replacing an existing sequence mapping. Runtime verification checks the AUTOINCREMENT table definition and the exact required trigger definitions, not merely trigger names. Added regression coverage adopts pre-existing schema-20 ordinals without renumbering and verifies append-only additions preserve the migration-time attested prefix.

The final source inventory is complete for the 39 independent runtime Python modules; test fixtures and test-only physical rebuild queries are reviewed separately.


### Section 22 final source-review closure

The final chronology-reader inventory across all 39 independent runtime Python modules is complete. All chronology-sensitive `general_artifacts` readers in `management.py`, `management_effectiveness.py`, and `portfolio.py` now use `general_artifact_sequence`. The only remaining `general_artifacts` `rowid` ordering in runtime code is the deliberate pre-migration capture in `store.py` at schema 19, used solely to prove that schema 20 backfills the same legacy order. No chronology-sensitive reader remains on `rowid`.

The authored test additions now include both migration entry paths: schema 19 legacy backfill and schema 20 existing-ordinal adoption without renumbering. The schema-19 fixture also verifies that later append-only artifacts do not change the migration-time attested prefix. The schema-20 fixture preserves deliberately non-contiguous existing ordinals.


### Section 22 migration atomicity hardening

The migration attestation path now validates the sequence table DDL and the exact allocator/immutability trigger contracts before inserting the attestation, while the schema migration's outer transaction is still open. A missing or altered schema-20 sequence trigger therefore aborts the migration transaction rather than committing schema 21 and failing only during subsequent runtime open.


### Section 22 final hardening — immutable attestation and exact DDL verification

Two source-review findings were closed:
1. Added `general_artifact_sequence_attestation_no_replace`, preventing `INSERT OR REPLACE` from replacing the migration attestation despite update/delete guards.
2. Replaced fragment-based trigger checks with exact normalized SQL comparisons for the sequence table, attestation table, and all seven required triggers. A trigger that retains the expected statement fragments but adds a restrictive or bypassing condition is now rejected.

Added authored regression coverage for attestation replacement and for a weakened allocator trigger. The test verifies that the backup/database verifier fails closed on a trigger whose SQL differs from the approved definition.

**Current gate:** source implementation and test authoring are complete for this scope. Tests have not been executed. Therefore migration correctness, SQLite DDL compatibility, VACUUM behavior, and backup/restore behavior remain unverified at runtime. Final acceptance is blocked pending explicit authorization to execute the authored regression suite and review its results.
