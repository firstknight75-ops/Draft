# Executive intelligence operations — schema 7

Run these operations through the existing authenticated JSON CLI. Company scope
comes from the server-side deployment configuration. Start with a private backup
and run the auditor health command using `--initialize` to migrate. Existing
database snapshots remain usable with the old executable in separate storage.

| Operation | Input |
|---|---|
| performance_analyze | company, evidence_ids for performance observations, dimensions selected from product/site/channel/day |
| strategic_evaluate | company, strategy objective map, alternatives map |
| strategic_explain | version of a strategic evaluation |
| portfolio_evaluate | company, common value unit, horizon, capacity by resource, decisions by ID, mutually exclusive decision pairs |
| intelligence_snapshot | version |
| quality_review | workflow_id, ratings named evidence/assumptions/alternatives/risk/policy/traceability, rationale |
| quality_report | workflow_id |
| workflow_enqueue | workflow event fields and optional predecessor_id of an already-enqueued event |
| workflow_step | empty input, auditor dispatcher |
| forecast_model_propose | baseline_version, challenger_version |
| forecast_model_change | proposal, action (approve/publish/rollback) |
| forecast_operational | evidence_ids, window, horizon, optional kind |

## Data and calculation

`performance` observations use company, product, day, site, channel, currency,
units, planned_units, revenue, planned_revenue, cost, planned_cost. Each measure
is an exact decimal string or an integer. Profit is revenue less cost. Segments
rank by absolute profit variance. The revenue bridge reports row-level price,
volume and interaction effects, unallocatable zero-volume rows, and rounding.
Reports preserve separate currencies and evidence IDs. Risk and opportunity are
directional signals from accounting variance; attribution remains descriptive.

A strategic objective supplies `unit`, `horizon`, `direction` (maximize or
minimize), `reference`, `scale`, `weight`, `priority` (0 is highest), and
nullable `minimum` and `maximum`. Weights in each priority group sum to one.
Alternatives supply named `effects`, `evidence_ids` and explicit
`assumptions`. Inputs are scenario estimates. A violated mandatory constraint
blocks the alternative; a missing effect is reported as insufficient. Ranking
uses group scores in priority order, then alternative ID. Explanation reads
the immutable snapshot and displays ranks, constraints, missing effects,
assumptions and evidence links. The scenario recommendation requires human review.

Portfolio decisions supply `value`, `attention`, `resources`, `requires`
and `evidence_ids`. Exact search supports up to 16 decisions in one resource
envelope. Values are supplied on a common additive basis. The output separates
attention ranking from the selected bundle and prerequisite order. It compares
the best feasible bundles with and without each decision. Dependency cycles
block selection and are reported. Shared benefits must be allocated once in
the supplied values. Capacity is aggregate over the horizon.

`forecast_create` accepts optional `model` and `kind`. Models are
`moving-average-daily/v1`, `linear-trend-daily/v1` (at least two days per
window), and `weekly-seasonal-naive/v1` (window 7). Series kinds are the
existing `demand_actual` and `business_actual` (company, product, day,
metric, unit, units). Business values currently represent nonnegative series.
All models use prior-only one-step backtesting. A forecast publication requires
identical observations, window, horizon and series, at least three backtest
origins, lower MAE and RMSE at most the baseline's. An operator proposes and a
reviewer approves and publishes. The approved model and window apply only to
the matching operational series. Rollback restores the prior selection.

## Workflow and independent evidence

The inbox orders ready events by server-set priority and insertion sequence,
honors causal predecessors, and records a failed or blocked result. Transition
and receipt are durable and atomic. The reviewer queues approvals, rejects or
supersessions; the auditor dispatcher uses the origin actor for execution checks.
Retry submission with the same identity and input returns prior state. A terminal
failed event needs a corrected event with a distinct ID.

An execution receipt can be ingested through the existing signed evidence
protocol. Register a scoped Ed25519 evidence issuer for `execution_receipt`.
Its CSV fields are `company,day,decision_checksum,execution_ref`. Pass the
returned evidence ID as `execution_evidence_id` in the `record_execution`
payload. The decision checksum, company, reference and minimum evidence date
are checked. In strict signed mode it is required. This verifies the registered
source's signature and binding, and distinguishes the receipt from an operator
attestation. External execution itself remains under the source's control.

Reviewer ratings (`ADEQUATE`, `WEAK`, `UNKNOWN`) are fixed before execution.
Outcome reporting adds measured evidence later without changing ratings.
Causality and undocumented external factors are explicitly unresolved.
