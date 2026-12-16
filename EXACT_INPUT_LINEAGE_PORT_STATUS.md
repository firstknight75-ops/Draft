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
