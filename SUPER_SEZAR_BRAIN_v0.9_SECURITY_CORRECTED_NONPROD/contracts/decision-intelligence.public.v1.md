# Decision Intelligence Public Contract v1

This contract documents the deterministic, company-scoped public CLI operations added or completed for BRAIN-03. All calls use the existing `brain.cli/v1` envelope. The CLI's `input` object is operation-specific; the JSON Schema validates the outer contract and operation name.

## Strategic alignment

### `strategic_evaluate`

Input:
- `company`: deployment company.
- `strategy`: objective map. Each objective declares `unit`, `horizon`, `direction`, `reference`, positive `scale`, non-negative `weight`, integer `priority`, and optional `minimum`/`maximum`. Optional scope fields are `scope`, `department`, `parent_objective`, and `alignment`.
- `alternatives`: named alternatives with `effects`, `evidence_ids`, and explicit `assumptions`.
- `constraints`: optional list of mandatory or advisory unit/horizon-bound constraints.
- `policy_version`: approved strategic policy version. Without an approved matching policy, output remains review-only.
- `context_version`: pinned context revision.

Output:
- Immutable `strategic_scenario/v1` snapshot identifier.
- Raw and normalized objective contributions, constraint checks, per-horizon scores and rankings, objective relationships, policy status, and recommendation eligibility.
- Multiple horizons remain independently ranked. A global recommendation is ineligible when there is no single-horizon ordering.

Errors and escalation:
- Invalid units, horizons, objective relationships, weights, evidence, or policy contracts return a validation error.
- Missing critical effects mark the affected alternative `INSUFFICIENT`; mandatory constraint violations mark it `INFEASIBLE`.
- Unapproved policy, insufficient evidence, or divergent horizon rankings cannot produce an approval-eligible global recommendation.

### `strategic_explain`

Input: `version` of a saved strategic snapshot.

Output: Reads the saved snapshot and its result. It does not recalculate the recommendation.

## Conflict and dependency intelligence

### `conflict_evaluate`

Input:
- `company`, `horizon`, non-negative `capacity`, and bounded `issues`.
- Versioned `relationships` with `relationship_id`, `type`, `classification`, `source`, `version`, `scope`, validity dates, and left/right issue identifiers.
- Approved `policy_version`, nonblank `context_version`, and optional `strategy_snapshot_id`.

Supported relationship types are `POLICY_CONFLICT`, `RESOURCE_COMPETITION`, `PREREQUISITE`, and `ISSUE_IMPACT`. Classification is `HARD` or `SOFT`.

Output:
- Immutable `conflict_diagnostics/v1` snapshot.
- Dependency order or the explicit cycle path, hard policy conflicts, soft trade-offs, resource totals and capacity conflicts, affected strategic objectives, blocked issues, and unresolved reasons.
- Greedy resource diagnostics are explicitly marked non-optimal.

Errors and escalation:
- Cross-company relationships, invalid validity periods, duplicate identifiers, mismatched strategy/context revisions, or invalid resource contracts are rejected.
- Dependency cycles and unresolved hard blockers remain visible and prevent affected work from being treated as ready.
- Resource-capacity diagnostics do not claim a globally optimal resolution; portfolio allocation must resolve the feasible subset.

### `conflict_explain`

Input: `version` of a saved conflict snapshot.

Output: Reads the persisted diagnostics, cycle path, blocked issues, trade-offs, and unresolved reasons without recomputation.

## Portfolio and scheduling

### `portfolio_evaluate`

Input:
- `company`, `horizon`, common value `unit`, resource `capacity`, and 1–16 `decisions`.
- Each decision includes `value`, legacy scalar `attention`, `resources`, `requires`, and `evidence_ids`.
- Approval-eligible priority of attention additionally requires normalized `attention_factors`: `impact`, `expected_loss`, `risk`, `urgency`, `dependency_impact`, and `confidence`, all in [0,1].
- Optional mutually exclusive `conflicts`, approved `conflict_snapshot_id`, `policy_version`, `attention_policy_version`, and matching `context_version`.

Output:
- Immutable `portfolio/v1` snapshot with separate priority of attention, execution readiness, and feasible allocation.
- Exact exhaustive subset allocation, inclusion/exclusion bundles for each decision, signed net value of inclusion, non-negative opportunity cost, tie-break order, deferred reasons, and conflict-resolution status.
- The exact-search limit remains 16 decisions. Legacy scalar attention is retained for compatibility but cannot produce an approval-eligible portfolio.
- Soft trade-offs and issue/resource relationships remain visible. Conflicts resolved by selection are distinguished from conflicts still unresolved.

Errors and escalation:
- Mismatched conflict context/capacity, unapproved conflict policy, invalid prerequisites, cycles, or malformed resource demands are rejected or blocked.
- A decision with no feasible inclusion allocation receives an explicit reason and no fabricated opportunity-cost comparison.
- A portfolio without complete attention factors or an approved matching policy remains review-only.

### `portfolio_explain`

Input: `version` of a saved portfolio snapshot.

Output: Reads the saved attention, readiness, allocation, opportunity-cost, and conflict-resolution results.

### `schedule_evaluate`

Input:
- `company`, ordered `periods` (1–104), per-period `capacities`, and 1–250 `initiatives`.
- `node_budget` (1–200000), priority policy version, optional context version, and approved `policy_version`.

Output:
- Immutable `period_schedule/v1` snapshot with priority of attention, readiness, selected schedule, deferred items, deterministic branch-and-bound method, search limit, and exactness flag.

Escalation:
- `OPTIMAL` is the only exact completion status. Search-budget exhaustion or dependency cycles are surfaced and are not reported as optimal.
- Scheduled items remain pending human approval.

### `schedule_explain`

Input: `version` of a saved schedule snapshot. Output reads the stored schedule and search status.

## Management decision lifecycle

The existing `management_enqueue`, `management_step`, and `management_read` operations remain the public interface. They operate on the existing governance queue and management artifacts.

A proposal may be created from a strategic snapshot alone for compatibility, but its trace is marked `INCOMPLETE` and it cannot be human-approved. An integrated proposal supplies all of:
- `strategy_snapshot_id`
- `conflict_snapshot_id`
- `portfolio_snapshot_id`

A proposal may pin an existing `forecast_version` on its immutable decision trace. For the business-actual measurement contract, the forecast must match company, subject, metric, unit and the entire approved measurement period. Entity-observation forecasts require an entity-aware plan and an exact company, entity type, identifier, metric, unit, currency and horizon match. The nonnegative linear model is unavailable for these potentially signed observations.

The three snapshots must be same-company, use the same context revision, have approved policies, and the portfolio's feasible allocation must contain the recommendation. The immutable `DecisionRevision/v1` trace records all three identifiers. Approval revalidates the linked snapshots and requires a different reviewer from the proposer.

The lifecycle remains:
`Recommendation → Management Decision → Approval → Execution → Measured Outcome → Learning Proposal → Reviewed Publication`.

Execution is not inferred from approval. The existing `file-outbox/v1` request and independently signed executor/observer receipts must complete before measurement. Learning proposals require a separate review before publication; publication is not automatic.

## Decision quality

The following operations accept a general management `decision_id`:

### `quality_review_decision`

Input: `decision_id`, six independent ratings (`evidence`, `assumptions`, `alternatives`, `risk`, `policy`, `traceability`) with values `ADEQUATE`, `WEAK`, `UNKNOWN`, or `NOT_ASSESSABLE`), and rationale.

Output: Immutable `decision_quality/v1` snapshot bound to the decision checksum. It must be recorded before execution and cannot be overwritten.

### `quality_measure_decision`

Input: `decision_id`, unique `request_id`, evidence-backed `external_factors`, attribution (`RESOLVED`, `UNRESOLVED`, or `UNKNOWN`), and rationale.

Output:
- Immutable realized-outcome receipt bound to the decision checksum and measured outcome artifact.
- Expected versus actual value and delta, independently corroborated execution reference, external factors, and forecast accuracy status.
- Forecast accuracy is `NOT_ASSESSABLE` unless a compatible forecast/evidence horizon is available.
- The learning input records forecast metrics when the proposal pinned a compatible business forecast and the measured evidence covers its complete horizon. Historical decisions without a link remain readable and report `NOT_ASSESSABLE`.

Errors and escalation:
- Measurement is rejected if decision-time quality was not frozen, execution lacks independent corroboration, outcome evidence does not match the approved measurement, or external-factor evidence is invalid.
- Reusing a request identifier with different content is rejected. A second, different realized-outcome measurement cannot overwrite the first.
- Attribution may remain `UNKNOWN` or `UNRESOLVED`; no causal conclusion is inferred.

### `quality_report_decision`

Input: `decision_id`.

Output: Returns the frozen decision-time quality snapshot and, when present, the separately stored realized-outcome receipt. Later outcomes never rewrite the earlier quality snapshot.

A learning action may include `quality_input_snapshot_id`. For an integrated decision this snapshot is required and is checked against the decision checksum and exact outcome artifact before inclusion in the learning proposal.

## Authorization and tenancy

All operations use the existing Brain CLI authentication and company-bound deployment. Company scope is checked when snapshots are read and when linked across engines. Reviewer, auditor, and operator responsibilities remain distinct. Permission failures, validation failures, stale revisions, missing prerequisites, and incomplete evidence are returned as errors or explicit blocked/waiting statuses; they are not converted into successful recommendations.

## R1 reevaluation and schedule sensitivity

`conflict_evaluate` accepts `previous_version` for the same verified company and horizon.
The result records the originating snapshot and which resource diagnostics were reused or
recomputed. Dependency diagnostics are partitioned into weakly connected components. Verified prior component results are reused when their membership and prerequisites match. Older snapshots without sufficient per-component results require a one-time recomputation for those components. The comparison does not replace policy
approval or context validation.

`schedule_evaluate` optionally accepts `opportunity_node_budget`, also present in the approved
policy definition. The solver reserves an equal first-pass share for both comparisons per initiative and redistributes unused nodes to bounded searches. The output counts all visited nodes, including retries. The upper bound pools each resource across the planning periods and relaxes windows, dependencies and conflicts. Each search
retains the same capacities, periods, prerequisites and exclusions. A numeric cost is emitted
only when both searches prove optimal bundles. The signed difference is the inclusion value
minus the exclusion value. The cost is the positive part of the reverse difference. A bounded
or infeasible comparison returns a reason and null cost. `schedule_explain` reads these stored results.

 Mandatory-inclusion searches visit the initiative and its transitive prerequisites before optional work.

An approved conflict or schedule evaluation can explicitly replace its predecessor through
`previous_version`. The replacement and supersession event commit in one write transaction.
Historical reads remain available. Portfolio construction and linked management proposal and
approval reject superseded inputs. Independent snapshots outside that lineage retain their status.

A scheduled management proposal accepts `schedule_snapshot_id`. Its schedule must identify the
same approved portfolio and context and actually schedule the recommended initiative. The
reference is part of the immutable decision fingerprint and is checked again at human approval.
