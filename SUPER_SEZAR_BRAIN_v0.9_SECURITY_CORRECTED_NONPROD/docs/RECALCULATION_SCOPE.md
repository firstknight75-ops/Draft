# Recalculation Scope Integrity

## Rule

A recalculation receipt is valid only when the replacement output belongs to the same calculation scope as the affected historical output. Matching the output type, company, or forecast horizon alone is insufficient.

## Snapshot scope

For an affected snapshot, compare:

- company;
- snapshot kind;
- the complete normalized `inputs` object.

The normalization removes only `evidence_id` and `evidence_ids` recursively. Those identifiers are expected to change when corrected evidence replaces prior evidence. All other calculation inputs remain part of scope, including dimensions, strategy, alternatives, and non-evidence parameters.

The snapshot result is not compared because changed results are the purpose of recalculation.

## Forecast scope

For an affected forecast, compare:

- subject;
- series kind;
- training end;
- window;
- model;
- model publication selection/version;
- exact ordered forecast-day sequence.

The history evidence identifiers and forecasted values are not compared: evidence identities and calculated values may change after correction. The replacement forecast must nevertheless be current and must be present in the dependency graph of the current replacement evidence.

## Required review sequence

1. A reviewer records `request_recalculation` for the affected object.
2. The replacement evidence must be current.
3. The proposed replacement output must depend on that replacement evidence and have the same object kind.
4. The output-generation call must carry the current `recalculation_request_id`, producing a request-bound calculation-run event even when immutable content-addressed storage reuses an existing output ID.
5. Its normalized calculation scope must equal the historical output's scope.
5. Only then is `record_recalculation` committed with its audit event and idempotent request receipt.

A failed scope or ordering check must leave no review event or request receipt, so a caller may retry the same request ID with a valid output.

## Acceptance boundary

This rule strengthens the `record_recalculation` path. It does not close the remaining C32 conditions or change the 02E applicability matrix by itself.
