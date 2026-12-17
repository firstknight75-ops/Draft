# Management Effectiveness Public Contract v1

D11 is a deterministic read/measurement capability over existing Brain records. It does not approve decisions, execute work, change policy, or infer causality.

## CLI operations

All operations use the existing `brain.cli/v1` request envelope and the existing authenticated, deployment-bound principal. D11 report operations require the `reviewer` or `auditor` role.

### `management_effectiveness`

Required input:
- `company`: exact deployment company.
- `period_start`, `period_end`: inclusive ISO calendar dates.
- `as_of`: ISO calendar date at or after period end.
- `request_id`: caller-supplied idempotency key, unique per company.

Optional input:
- `department`, `owner`: exact scope filters.
- `context_version`: `CURRENT` (default) or the exact current context-revision digest.
- `policy_version`: currently `management-effectiveness/v1`.

The service captures legacy accountable cases and general-management issues/artifacts already stored in Brain, validates their integrity and currently eligible evidence authority, and saves the captured inputs, source lineage and deterministic result as an immutable `ManagementEffectiveness/v1` snapshot. The context version is the fingerprint of the latest company-scoped context revisions; a caller-supplied digest must match the current digest. A repeated request with the same request ID and identical parameters returns the same snapshot; reusing the ID with different parameters is rejected.

### `management_effectiveness_read`

Input: `version`, the 64-character snapshot identifier.

Output: the stored historical report. The service verifies the snapshot hash and company scope. It does not query current case or outcome state.

### `management_effectiveness_replay`

Input: `version`.

Output: deterministic replay hash comparison using only the frozen inputs embedded in the historical snapshot.

### `management_accountability`

Input: `version` and optional `dimension` (`department` or `owner`).

Output: the corresponding department/owner accountability groups from the stored snapshot.

### `management_period_compare`

Input: `company`, `first_version`, and `second_version`.

The reports must belong to the same company and use identical department/owner scope, context revision and calculation policy; periods must not overlap. Commitment count deltas are descriptive. Target-achievement rate deltas are returned only when both periods contain the same metric, unit and direction definition. If definitions differ, comparison is rejected; if either period has no eligible KPI definition, the KPI rate delta is unavailable.

## Output semantics

- `planned`: general-management issues opened in the selected period.
- `assigned`: legacy cases plus general-management issues with a recorded responsibility assignment.
- `approved`: commitments with an approval state/artifact.
- `executed`: case workflow/execution state or a recorded general-management execution receipt. Approval alone is not execution.
- `measured`: an outcome measurement exists within the cut-off and is valid.
- `achieved` / `missed`: only outcomes with a declared MINIMUM/MAXIMUM direction and compatible target are classified.
- `overdue`: an open, nonterminal commitment is past its recorded due date at the report cut-off.
- KPI observations include actual, target, signed absolute variance, relative variance (when target is nonzero), unit, direction, evidence identifiers and available source lineage.
- Target-achievement rates are suppressed when KPI definitions are mixed; a minimum sample of five eligible outcomes is disclosed before the result is labelled sufficient for classification.
- Department and owner groups show separate execution and target-achievement rates with denominators and KPI comparability metadata. Recorded external factors and uncertainty are displayed as evidence, not as proof of causation.
- `not_measurable`: an outcome exists but the direction/target contract is insufficient.
- `insufficient_evidence`: a referenced outcome cannot be validated.
- `unmeasured`: no eligible outcome was captured. Missing evidence is not counted as failure.

Plan execution rate and target achievement rate are separate. No overall composite effectiveness score is emitted because no approved weighting policy exists. Owner/department distributions include counts and sample sizes; they are not personnel rankings. Causality is `not established` absent independently reviewed causal evidence.

## Historical and event semantics

Snapshots preserve captured records, evidence references and source lineage, context revision digest, policy version, period, cut-off and result hash. Legacy case states are reconstructed from append-only journal events at the report cut-off where available; incomplete histories are flagged. Later outcome, case or responsibility changes do not mutate old snapshots. The existing `OutcomeRecorded` event changes the governed case record; subsequent evaluations with a new request ID read the changed record and create a new snapshot. `ContextVersionChanged` changes the context digest and is pinned into the next report. There is no report cache or global recomputation: evaluation reads only the requested company, period and optional department/owner scope.

The current data model does not provide a common KPI identifier or an objective direction for every general-management measurement. A composite management score is therefore deliberately withheld; plan-execution and target-achievement rates remain separate. Such observations remain visible but are not combined into a false KPI score. Historical causal attribution and time-to-completion are shown only where the source artifacts provide sufficient evidence.
