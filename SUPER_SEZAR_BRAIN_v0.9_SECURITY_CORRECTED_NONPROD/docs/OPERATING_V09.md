# v0.9 NONPROD operations

Start from a pinned v0.8 archive. Back up the SQLite database before the additive
schema 9 migration. Run the existing auditor health command with
`--initialize` to migrate and verify the resulting version. To roll back,
restore the v0.8 backup into a separate location and use the verified v0.8
runtime. New schema-9 state stays in the later database.

## Performance event detection

In a company-bound deployment a reviewer invokes `detection_configure` with
positive absolute profit-variance `thresholds` keyed by currency, an
`escalation` recurrence count (2–100), and the previously active
`expected_active` policy ID for changes. Configuration applies to subsequent
performance snapshots. Snapshot insertion and event insertion are atomic.
There is no automatic decision or execution authority.

An auditor invokes `detection_step` for one queued event. Data inconsistencies
produce a visible terminal error. An interrupted SQLite transaction rolls
back, allowing retry by another step. Findings retain evidence, period,
direction and policy through their source event. Distinct evidence sets are
correlated by company, direction, dimensions excluding day, and currency;
older observations never replace newer candidate evidence. Reviewer/auditor
uses `detection_list` to inspect candidates. The reviewer can reject a pending
candidate or confirm it at the exact revision, naming the operator and subject.
Confirmation records an OPEN issue without a decision. The existing approval
and assignment rules apply from that point.

This is a performance-specific trigger. Forecast, raw export, outcome and
infrastructure events are not automatic triggers in this release. Closed
candidate scopes are retained to suppress repeated issues. Cross-domain
escalation policies and administrator-driven rearming remain open.

## Entity observation and measurement

The signed or ordinary intake kind `entity_observation` accepts
`company, entity_type, entity_id, day, observed_at, metric, unit, currency,
observed_value`. A UTC timestamp binds time of observation. Use `NONE` when
currency is inapplicable. A measurement plan extends the v0.8 plan with
`entity_type`, `currency` and `aggregation` (sum, mean or last).
The unchanged `subject` is the entity identifier. This path expects one
observation for every inclusive calendar day in the frozen plan, at most
366 days and after independent corroboration. Submit a list of `evidence_ids`
in the measure command. Wrong units, currencies, entities, times and missing
days fail before deltas are calculated. Signed evidence enforcement follows
the existing company policy. Outcome evidence is revalidated at learning
approval and publication. Values may be negative, but are exact decimals
limited by the intake format. Qualitative scoring, asynchronous revisions and
causal attribution remain outside this increment.

## Multi-period schedule

`schedule_evaluate` accepts `company`, ordered period identifiers, capacities
by period, initiative definitions and optional `node_budget`. Each initiative
declares value in a common business unit, priority 0–100, earliest/latest
periods, duration, concurrent resource consumption, prerequisites, conflicts
and evidence IDs. Prerequisites finish before a dependent starts. A plan may
defer initiatives when value, conflict, timing or capacity warrants it.
The objective is lexicographic: maximize total value, then total priority.
The deterministic search reports OPTIMAL only when exhausted or pruned with
valid bounds. BOUNDED_FEASIBLE includes the incumbent and a conservative
upper value bound; DEPENDENCY_CYCLE identifies the blocked graph. The
standalone earlier opportunity-cost calculation remains available.

## Audit chain and diagnostics

Schema 9 links existing journal entries during migration. The historical
prefix attests to bytes observed at migration; it cannot retrospectively prove
the legacy history. Subsequent links commit with their business event.
`audit_checkpoint` (auditor) checks the entire local chain and returns a
versioned checkpoint body. A witness can independently sign the canonical
JSON (UTF-8, sorted keys, compact separators, no ASCII escaping) using
Ed25519. Keep the signed checkpoint and trusted raw public key off the Brain
host. Verify by passing `anchor`, base64 `signature` and
`trusted_public_key` (a separately pinned raw key, base64). The check accepts a
valid historical prefix and rejects a changed or truncated prefix. An attacker
with access to the full local SQLite state could rewrite and recompute a chain
after the most recent external checkpoint. Routine checkpoint storage,
key rotation, revocation and witness separation need deployment controls.

`operations_status` is auditor-only and provides scoped counts by queue
and candidate state, schema and the SQLite quick check status without exposing
customer payloads. It is not a distributed monitoring or alerting system.
The default standalone execution exchange remains a local fixture-compatible
file outbox. No live external ERP or independently hosted provider accepted
this release in the verification environment.

## D08 — Evidence confidence assessment (NONPROD)

The independent runtime exposes `confidence_assess` and embeds a deterministic confidence assessment in each new inventory/credit decision trace. The assessment is categorical, not a probability: `SUPPORTED` requires a currently eligible, complete, fresh record with a verified registered issuer signature; `LIMITED` means the record is structurally complete and current but its source was only declared at intake; `INSUFFICIENT` covers missing/invalid/stale evidence, ineligible evidence, or unauthorized/revoked source authority.

The report identifies missing and invalid fields, freshness, current eligibility, source-authority state, and limitations. A valid signature proves issuer identity and content integrity, not the truth of the source's assertions. No numeric confidence percentage is fabricated. Historical decision traces retain their recorded assessment; new assessments use current eligibility and issuer status.

This is a NONPROD implementation. It does not establish calibration against outcomes, certify source truth, or authorize production use.


## Schema 18 — recommendation request idempotency (NONPROD)

Schema 18 adds the immutable `recommendation_requests` receipt table. A caller may provide an optional `idempotency_key` to the `recommend` operation (nonblank string, maximum 128 characters). The request key is derived from the company scope, authenticated actor, and caller key; the request fingerprint binds it to the operation, evidence ID, and evidence kind. Repeating an identical request returns the original decision receipt without creating a second decision or journal event. Reusing the key for a different request is rejected. The receipt is committed atomically with the decision and its audit event and cannot be updated or deleted through SQL.

Calls that omit `idempotency_key` retain the existing behavior. Existing schema versions 1–17 migrate through the current ordered migration chain to schema 18; the historical Prompt 02F schema-10 migration is not reused because schema 10 already has a different meaning in this branch. This change is NONPROD and remains unverified until the migration and regression tests are explicitly run.


## SQLite runtime compatibility

The independent runtime requires SQLite 3.31.0 or newer and the JSON1 functions
`json_valid`, `json_extract`, and `json_each`. Each new connection performs
a fail-closed feature probe; see [SQLite runtime requirements](SQLITE_RUNTIME_REQUIREMENTS.md).
Record the exact Python and SQLite versions and the successful probe as part of
on-premise deployment acceptance. The guard and its regression tests are
authored but have not been executed.
