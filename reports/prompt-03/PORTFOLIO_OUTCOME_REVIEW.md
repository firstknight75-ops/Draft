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
