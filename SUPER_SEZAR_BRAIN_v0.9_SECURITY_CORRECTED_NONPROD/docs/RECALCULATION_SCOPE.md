# Recalculation Scope Integrity

## Rule

A recalculation receipt is valid only when the replacement output belongs to the same calculation scope as the affected historical output. Matching the output type, company, or forecast horizon alone is insufficient.

## Snapshot scope

For an affected snapshot, compare company, snapshot kind, and the complete normalized `inputs` object. Normalization removes only `evidence_id` and `evidence_ids` recursively because those identifiers are expected to change when corrected evidence replaces prior evidence. All other calculation inputs remain in scope, including dimensions, strategy, alternatives, and non-evidence parameters. The snapshot result is not compared because changed results are the purpose of recalculation.

## Forecast scope

For an affected forecast, compare subject, series kind, training end, window, model, model publication selection/version, and the exact ordered forecast-day sequence. History evidence identifiers and forecasted values are not compared because evidence identities and calculated values may change after correction. The replacement forecast must still be current and present in the dependency graph of the current replacement evidence.

## Required review sequence

1. A reviewer records `request_recalculation` for the affected object.
2. The replacement evidence must be current.
3. The replacement output must depend on that evidence and have the same object kind.
4. Its normalized calculation scope must equal the historical output's scope.
5. The output must carry a generation attestation created after the latest recalculation request.
6. Only then may `record_recalculation` be committed with its audit event and idempotent request receipt.

A failed scope or ordering check must leave no review event or request receipt, so a caller may retry the same request ID with a valid output.

## Latest-active-version projection (unified NONPROD v0.9)

`Reconciliation.impacts()` now returns `latest_active_versions`, a deterministic,
read-only projection derived from the same company-scoped `evidence_impact_review`
journal the review path already validates:

```
latest_active_versions: [
  {
    "object_id": <affected object>, "kind": "snapshot" | "forecast" | ...,
    "active_version_id": <current version>,
    "superseded_versions": [<ordered earlier versions>],
    "correction_id": <latest accepted receipt correction or null>,
    "request_sequence": <latest accepted request sequence or null>,
    "receipt_sequence": <latest accepted receipt sequence or null>
  }, ...
]
```

Rules: one entry per object in the impact report; for each object the most recent
accepted `record_recalculation` receipt (by journal sequence) defines its successor;
following those edges yields the active version; every intermediate version is
retained in `superseded_versions` in receipt order; foreign-company review records
are excluded using `_foreign_impact_review_event`; nothing is written to storage.
Zero configuration changes and no schema change are required.

## Acceptance boundary

This implementation strengthens the recalculation review path. It does not by itself close the remaining 02E applicability conditions or establish production acceptance.

**Verification status: PASS in the unified NONPROD environment (CPython 3.11.2 / SQLite 3.51.1 via pysqlite3-binary 0.5.4.post2 shim).** See `reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md` in the repository root reports directory. Production acceptance remains LOCKED.
