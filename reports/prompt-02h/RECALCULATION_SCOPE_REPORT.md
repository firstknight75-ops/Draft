# Prompt 02H — Recalculation Scope Integrity

## Disposition

**IMPLEMENTED — RUNTIME VERIFIED; FINAL EVIDENCE RE-CHECK PENDING**

## Defect addressed

The prior snapshot check compared only company and kind. A replacement snapshot using different dimensions or other calculation inputs could be associated with an affected historical snapshot. Forecast scope also needed one explicit, centralized contract including model publication and the exact ordered forecast-day sequence.

## Implemented rule

A deterministic calculation_scope(body, kind) helper is used by Reconciliation.review_impact.

### Snapshot

Compare company, snapshot kind, and the complete normalized inputs object. Only evidence_id and evidence_ids are removed recursively. Dimensions, strategy parameters, alternatives, and every other input remain scope-defining.

### Forecast

Compare subject, series kind, training end, window, model, model publication selection/version, and exact ordered forecast-day sequence. History evidence IDs and forecast values may change because corrected evidence is expected to change the calculation.

### Atomic rejection and retry

A failed scope comparison raises before the review/audit event and request receipt are written. The same request ID can then be retried with a valid replacement output.

## Tests added

- Nested evidence-ID normalization while preserving non-evidence snapshot parameters.
- Snapshot dimension and non-evidence parameter mismatch rejection.
- Forecast publication/version and exact forecast-day sequence are scope-defining.
- End-to-end mismatch rejection, unchanged audit checkpoint/review history, and successful idempotent retry.

## Verification

GitHub Actions Run 43, commit 0801a214dc4f9d8265ed068e95a5b00ff1f8a93:

- Runtime regression: 118/118 passed.
- Operational route catalog tests: 5/5 passed.
- Deterministic CLI verification scripts: 3/3 passed.
- CSV persistence tests: 5/5 passed.
- Generated 02E snapshot check after regeneration: PASS.
- Required CSV files: non-empty.
- Package SHA256 manifest: PASS.
- The final committed-evidence precheck correctly detected that the operational entry-point inventory had become stale after the new helper was added.

The gated refresh job ran only after all runtime, route, CLI, CSV, snapshot, and manifest checks succeeded. It committed the regenerated OPERATIONAL_ENTRYPOINT_INVENTORY.csv (323 data records; previously 321). The applicability matrix was unchanged (798 data rows). No production logic was changed by this evidence refresh.

A new CI run is required to verify the refreshed committed inventory with the final fail-closed precheck. Until that run succeeds, final evidence acceptance remains pending.

## Acceptance boundary

This change does not close the remaining 02E applicability conditions, historical database compatibility, Model A two-deployment acceptance, or independent review. It does not authorize production.

**Gate A OPEN · Production LOCKED · Prompt 03 BLOCKED**
