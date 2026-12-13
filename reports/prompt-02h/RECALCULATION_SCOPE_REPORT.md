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

GitHub Actions [Run 45](https://github.com/firstknight75-ops/Draft/actions/runs/49129882865), validated code commit `4aaec7f36f69074f1dac708f2e1da41d4ce8a438`:

- Runtime regression: **118/118 passed**.
- Operational route catalog tests: **5/5 passed**.
- Deterministic CLI verification scripts: **3/3 passed**.
- CSV persistence tests: **5/5 passed**.
- Generated 02E snapshot check after regeneration: **PASS**.
- Required CSV files: non-empty.
- Route-catalog committed pre-check: **PASS**.
- Package SHA256 manifest: **98/98 entries verified**.

The committed 02E evidence pre-check detected stale generated evidence: `ENTRYPOINT_INVENTORY_VALIDATION.json` no longer matched the inventory after source changes. The evidence-validation job therefore failed its final fail-closed gate, while the dedicated `refresh-stale-02e-evidence` recovery job ran only after all runtime, route, CLI, CSV, snapshot, and manifest checks had passed.

The recovery job regenerated and committed all six outputs emitted by `reports/prompt-02e/evidence.py`:

- `OPERATIONAL_ENTRYPOINT_INVENTORY.csv`
- `ENTRYPOINT_INVENTORY_VALIDATION.json`
- `APPLICABILITY_AND_EVIDENCE_MATRIX.csv`
- `MATRIX_RECONCILIATION.json`
- `EVIDENCE_RECONCILIATION.json`
- `APPLICABILITY_AND_EVIDENCE_MATRIX.md`

The refreshed inventory contains **323 data records** (previously 321). The applicability matrix remains at **798 data rows**, with 59 PASS, 599 NOT_TESTED, and 40 N/A. The matrix classifications were not upgraded by this evidence refresh.

Final committed-artifact verification completed in [Run 47](https://github.com/firstknight75-ops/Draft/actions/runs/49130155803), code/report commit `4fb13cac07bf80482286a113938cef5e7ffe4b01`:

- Committed 02E evidence pre-check: **PASS**.
- Committed operational route-catalog pre-check: **PASS**.
- Runtime regression: **118/118 passed**.
- Route-catalog tests: **5/5 passed**.
- CLI verification: **3/3 passed**.
- CSV persistence tests: **5/5 passed**.
- Regenerated evidence snapshot and `evidence.py --check`: **PASS**.
- Package SHA256 manifest: **98/98 verified**.
- Evidence-validation and route-catalog publication jobs: **SUCCESS**.
- The stale-evidence refresh job was correctly skipped because all six generated artifacts were already current.

The final committed-evidence and route-catalog gates now pass. The matrix classifications remain unchanged.
 
## Acceptance boundary

This change does not close the remaining 02E applicability conditions, historical database compatibility, Model A two-deployment acceptance, or independent review. It does not authorize production.

**Gate A OPEN · Production LOCKED · Prompt 03 BLOCKED**
