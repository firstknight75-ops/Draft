# Portfolio Outcome Review — NONPROD

## Scope

Reviewed the portfolio allocation, conflict diagnostics, dependency handling,
opportunity-cost calculations, and outcome roll-up on
`engineering/uia02-uia03-acceptance`. This was a source review and corrective
edit only. No test, runtime verification, CI, migration, or acceptance command
was executed.

## Findings and corrections

### 1. Missing JSON import in the outcome roll-up

`runtime/rc3/independent/portfolio.py` called `json.loads` while loading
persisted `OutcomeMeasurement/v1` artifacts, but the module did not import
`json`. Calling `Portfolio.outcomes()` therefore raised `NameError` before
artifact reconciliation could complete.

Correction: added the module-level `import json`.

### 2. Decision-revision identity in outcome lineage

The artifact's `decision_id` is the immutable management decision revision
identifier. The portfolio-context `recommendation` is a portfolio candidate
key (for example, an action label), not that revision identifier. These are
different namespaces and must not be compared to each other.

Correction: the outcome query joins the immutable `decisions` revision record
using the artifact's stored `decision_id`. It verifies the decision trace
checksum, revision ID, issue ID, recommendation, and the exact portfolio,
strategy, and conflict snapshot IDs. It deliberately does not compare against
the issue's current decision pointer, because later revisions must not
invalidate a historical outcome linked to an earlier immutable revision.

### 3. Conflict diagnostics were not bound to the exact portfolio inputs

Before correction, portfolio evaluation checked the conflict snapshot's
company, context revision, horizon, strategy source, and some aggregate
capacity values. It did not prove that the conflict snapshot was computed
from the same decision set or the same per-decision values and resource
demands. Two snapshots could therefore share the same overall capacity and
context while describing different decision-level inputs.

Correction: when a conflict snapshot is supplied, portfolio evaluation now
requires:
- an identical resource-capacity key set and numeric capacity values;
- an identical decision identifier set;
- identical per-decision objective values and resource demands; and
- identical strategic objective links when a strategy snapshot is used.

A negative regression test was added for a missing decision and a changed
per-decision resource demand.

### 4. Empty selected portfolio caused a coverage division by zero

The exact subset search can return an empty selected set when no decision can
be feasibly included without reducing the objective below the empty baseline.
The outcome roll-up previously divided measured decisions by selected
decisions unconditionally.

Correction: define the coverage ratio as the string `"0"` when the selected
decision count is zero. The status remains `NO_OUTCOMES`; no synthetic
measurement or coverage claim is created.

## Algorithm review

### Exact allocation and dependencies

- The selector enumerates all subsets for a bounded portfolio of 1–16
  decisions, so the declared subset search is exhaustive within that bound.
- It rejects subsets that violate hard blocks, prerequisites, mutual
  exclusions, or resource capacities.
- A dependency cycle blocks the allocation rather than allowing a partial
  result that could omit a prerequisite.
- Deterministic tie-breaking compares the full sorted decision-key tuple.

These are source-level observations, not runtime-verified claims.

### Opportunity cost

For each candidate, the implementation computes the best feasible portfolio
with that candidate and the best feasible portfolio without it. It reports
the two bundles, the signed net value of inclusion, displaced/additional
decisions, and a nonnegative opportunity-cost figure. The existing
`test_uia03_03_opportunity_cost_60_vs_90` covers a basic one-resource
substitution example. More regression coverage is still warranted for
prerequisite bundles, mutual exclusions, equal-value ties, and negative-value
candidates.

### Strategic alignment and soft trade-offs — unresolved design point

The exact subset objective currently maximizes the sum of decision
`value`. Strategic priority and alignment are calculated and exposed as
separate rankings/scores; soft trade-offs are also exposed as diagnostics.
They are not currently part of the subset objective or a weighted penalty.

This is not safe to change by inventing weights or penalties. The product
policy must explicitly define whether strategic alignment and soft
trade-offs are:
1. hard eligibility gates,
2. lexicographic optimization criteria, or
3. advisory information for human approval.

Until that policy is approved and versioned, the engine should continue to
label its allocation objective accurately as value maximization rather than
claiming that the chosen subset is globally optimal across all strategic
criteria.

## Existing and added regression coverage

- Existing: `test_operational_portfolio_from_allocation_to_governed_learning`.
- Existing: `test_uia03_03_opportunity_cost_60_vs_90`.
- Added: `test_portfolio_rejects_conflict_snapshot_with_different_decision_or_resource_inputs`.
- Added: `test_portfolio_outcomes_reject_tampered_historical_decision_revision`.

No tests were run in this work session, as execution was not authorized.

## Current limitations

- The source changes and test additions have not been executed.
- Original historical customer databases were not available for migration,
  restore, or historical-record verification.
- Strategic-alignment/soft-tradeoff optimization semantics remain an explicit
  policy decision, not an assumed implementation.
- No merge to `main`, production release, or deployment action was performed.

## Changed implementation

- `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime/rc3/independent/portfolio.py`
- `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime/tests/test_general_management_lifecycle.py`

## Extended source review — value semantics, horizon semantics, and bundle opportunity cost

### 5. Value-unit contract is declared, not independently established

`Portfolio.evaluate` requires one nonblank portfolio `unit` and parses every candidate value as a decimal, but candidate rows do not carry a value-unit identifier, value basis, valuation timestamp, or source-period identifier. The common unit is therefore a caller-supplied assertion. The exact allocator can prove arithmetic consistency only after that assertion; it cannot prove that candidate values are dimensionally comparable or valued on the same basis.

No conversion, normalization, or time-value adjustment is performed. The allocation objective must consequently be interpreted as the sum of caller-normalized values within one declared horizon and unit, not as a verified enterprise-wide financial total. A stronger contract requires an explicit product decision on whether each candidate must carry a versioned value definition (unit, basis, currency where relevant, valuation period, and evidence lineage). No implicit conversion or invented weighting was introduced.

### 6. Horizon identifiers and relationship validity are not a coherent typed contract

The portfolio and conflict APIs accept `horizon` as an arbitrary nonblank string. Conflict relationships also carry `valid_from` and `valid_to` strings, and the conflict engine compares those values lexicographically with `horizon`. This is only chronologically sound if all three fields use one canonical, order-preserving representation. Existing fixtures use labels such as `day` and `same-day`, which are not comparable calendar dates.

This is an unresolved contract gap, not a safe local patch: the product must decide whether a horizon is (a) a canonical date/interval, (b) a named planning bucket with separately supplied effective-at date, or (c) a versioned horizon object. Until then, do not describe relationship validity checks as calendar-time validation. A follow-up regression must cover a relationship whose validity interval includes/excludes a selected horizon and reject mixed representations.

### 7. Opportunity-cost calculation with nested prerequisites and overlapping conflicts

The exhaustive subset algorithm computes each candidate's best feasible bundle with and without that candidate. The calculation is bundle-aware: prerequisites are included in feasibility, all pairwise exclusions apply together, and resource limits constrain the whole subset. The new regression test `test_portfolio_opportunity_cost_with_nested_prerequisites_and_overlapping_conflicts` encodes:
- `A` requires `P`;
- `B` conflicts with both `A` and `C`;
- a shared resource capacity constrains the complete bundles;
- the best bundle without `B` is `P + A + C` (130 IQD);
- the best bundle with `B` is `P + B` (110 IQD).

Expected opportunity cost for `B` is 20 IQD, net value of inclusion is -20 IQD, with `A` and `C` displaced and `B` added. The test was added to source but was not executed. Its assertions are intended regression expectations, not a verified runtime result.

### 8. Execution, responsibility, and measured-outcome lineage

Source review confirms that the integrated management path:
- requires the recommendation to belong to the exact approved portfolio allocation and to share strategy/conflict snapshot lineage;
- freezes portfolio identifiers, selected decisions, opportunity-cost counterfactual, displaced/additional decisions, and objective traceability into the outcome context;
- requires the signed execution result to cover every assigned responsibility and link evidence at responsibility and report level;
- requires an independently authorized verifier to confirm the exact report fingerprint before a newly governed outcome can be measured;
- binds the outcome to the approved measurement subject, metric, unit, and period, and preserves the independent corroboration chain;
- retains immutable decision-revision identity when portfolio outcomes are rolled up, including after later decision revisions;
- reports multiple measurements separately and avoids cross-subject summation; causal attribution and direct strategic-objective measurement remain explicitly unestablished unless separately evidenced.

This is a strong lineage design at source level. It does not establish that an external executor semantically completed the work; that claim depends on the signed responsibility report and independent verification evidence. Nor does it establish causality between a decision and observed KPI movement.

### 9. Remaining review limits and required decisions

- Common value-unit comparability is not proven by the current input schema.
- Horizon and relationship-validity semantics need a typed, canonical contract.
- Strategic alignment and soft trade-offs remain outside the value-maximization objective pending an approved policy definition.
- Authentic historical database compatibility remains unverified because no authorized original database was available.
- The new composite opportunity-cost regression is written but not run.

No test, runtime suite, CI, migration, or acceptance command was executed. No merge, production release, or deployment action was performed.

## 10. Implemented source change — explicit UTC value-period contract

A shared contract helper was added at
`SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime/rc3/independent/value_time.py`.
When explicit period metadata is supplied, it requires:
- `period_start`, `period_end`, and `effective_at` together;
- ISO-8601 timestamps with an explicit UTC offset, normalized to UTC;
- a non-empty half-open period where `period_start < period_end` and
  `period_start <= effective_at < period_end`;
- a three-letter uppercase currency code; and
- `value_basis = NET_INCREMENTAL_VALUE`.

Portfolio decisions must then repeat the same `value_unit`, `value_basis`,
and named `value_period` as the portfolio contract. The portfolio rejects a
conflict snapshot whose recorded value-period contract differs, and checks
that the conflict issue rows carry the same per-decision value semantics.

Conflict diagnostics accept the same period metadata and record its normalized
contract in snapshot inputs and policy definition. With an explicit contract,
relationship `valid_from` and `valid_to` are parsed as UTC instants and
checked against `effective_at`; legacy named-horizon comparisons remain only
for calls that omit explicit period metadata.

The CLI schema now exposes the period fields and the fixed value-basis
identifier for both evaluation operations. Legacy calls without period
metadata remain accepted. Policy approval fingerprints retain their prior
shape for legacy calls; the new contract is included when supplied.

## 11. Added tests and verification status

Added source-only tests in
`runtime/tests/test_value_time_contract.py` for UTC normalization, partial
period rejection, half-open interval boundaries, naive timestamp rejection,
per-decision semantic matching, and legacy-call compatibility.

These tests have **not** been executed. The requested integrated acceptance
case using a three-level prerequisite chain and multiple cross-conflicts
originating from one conflict snapshot is still outstanding; the existing
nested-bundle test continues to use caller-supplied conflict pairs and does
not satisfy that snapshot-origin requirement. No claim of runtime correctness
is made for the new contract.

## 12. Remaining work before this area can be called complete

- Add the integrated conflict-snapshot regression for a three-level
  prerequisite chain and multiple intersecting hard conflicts.
- Confirm the full policy-approval input contract for both evaluation paths
  with the new metadata present.
- Review all external CLI callers and schemas for the added optional fields.
- Add mismatch regressions for period, effective instant, currency, and basis.
- Execute the new and existing tests only after explicit authorization.
- Continue the wider Brain feature inventory; this change does not complete
  the product or establish production readiness.
