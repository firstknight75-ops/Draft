# Prompt 02H — Recalculation Scope Integrity

## Disposition

**IMPLEMENTED — CI VERIFIED — INDEPENDENT REVIEW REQUIRED**

## Defect addressed

The prior recalculation receipt check compared only partial scope fields. For snapshots it checked company and kind, allowing a replacement snapshot calculated with different dimensions or other non-evidence inputs to be attached to an affected historical snapshot. For forecasts it checked selected fields and forecast days but did not consistently centralize the full calculation-scope contract.

A recalculation receipt must not associate outputs that are merely the same type. It must preserve the original calculation scope while allowing the corrected evidence identities and resulting values to change.

## Implemented rule

A new deterministic `calculation_scope(body, kind)` helper is used by `Reconciliation.review_impact`.

### Snapshot

Compare:
- company;
- snapshot kind;
- complete normalized `inputs` object.

Only `evidence_id` and `evidence_ids` are removed recursively. Dimensions, strategy parameters, alternatives, and every other input remain scope-defining.

### Forecast

Compare:
- subject;
- series kind;
- training end;
- window;
- model;
- model publication selection/version;
- exact ordered forecast-day sequence.

History evidence IDs and forecast values may change because corrected evidence is expected to change the calculation.

### Atomic rejection and retry

A failed scope comparison raises before the review/audit event and request receipt are written. The same request ID can then be retried with a valid replacement output.

## Tests added

- Evidence-ID normalization preserves all other nested snapshot parameters.
- Snapshot dimensions and non-evidence parameter changes are rejected as different scopes.
- Forecast publication/version and exact forecast-day sequence are scope-defining.
- End-to-end replacement snapshot with different dimensions is rejected.
- Rejected attempt leaves the audit checkpoint and review history unchanged.
- The same request ID is accepted with a valid same-scope output and replays idempotently.

## Verification status

GitHub Actions: [Run 37 — 02E Evidence Persistence Validation](https://github.com/firstknight75-ops/Draft/actions/runs/49128536198)

- Recalculation-scope tests are included in the full runtime suite.
- Full runtime regression: **118/118 passed**.
- Route-catalog tests: **5/5 passed**.
- Deterministic CLI verification scripts: **3/3 passed**.
- CSV persistence regression: **5/5 passed**.
- 02E committed evidence pre-check: **PASS**.
- 02E evidence regeneration and `evidence.py --check`: **PASS**.
- Both required 02E CSV artifacts: present and non-empty.
- Package `SHA256SUMS`: **98/98 entries verified**.
- Evidence-validation and catalog-publication jobs: **SUCCESS**.

The generated route catalog and evidence artifacts were committed to the branch after successful validation. A subsequent CI run is being added to enforce both committed-artifact pre-checks before regeneration.

## Scope limits

This change does not close the 02E applicability matrix, historical database compatibility, Model A two-deployment acceptance, or independent review. It does not authorize production.

**Gate A OPEN · Production LOCKED · Prompt 03 BLOCKED**
