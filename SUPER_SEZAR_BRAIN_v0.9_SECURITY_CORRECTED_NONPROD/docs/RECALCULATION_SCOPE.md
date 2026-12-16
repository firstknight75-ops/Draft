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

## Acceptance boundary

This implementation strengthens the recalculation review path. It does not by itself close the remaining 02E applicability conditions or establish production acceptance.

**Verification status: NOT RUN on the current migration branch.**
