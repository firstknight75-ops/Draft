# Operational inventory — PARTIAL

The generated CSV scans all non-test Python modules under runtime. It records
source candidates, contract commands and registry actions separately. CLI
contract operations are cross-referenced to the exact dispatch map in the 02G
route catalog; the CSV records the resolved handler, dispatch mechanism and
source location. Management, workflow and reconciliation registry actions are
also linked by exact 02G route IDs, carrying the source-derived handler chain,
required role, evidence-gate label and transaction boundary. A missing match
remains explicitly unresolved. These links resolve route classification only:
they do not prove that action-specific evidence requirements or side effects
are behaviorally complete or accepted. An AST function or a command alias
does not by itself establish an independent consumer. Exact counts and source
checks are in ENTRYPOINT_INVENTORY_VALIDATION.json. Read-only/mutating
classifications, worker topology and route-to-action applicability remain
incomplete.

Manually checked boundaries: DecisionWorkflow.apply opens a transaction and
delegates to apply_event; apply_event uses the caller's transaction.
WorkflowInbox.step is a separate caller. GovernanceQueue.enqueue persists an
authorized command; GovernanceQueue.step calls Management.apply inside a
savepoint. Detection.step is a separate worker. Portfolio.evaluate and
Scheduling.evaluate write snapshots; Intelligence.read does not publish.
These paths cannot share credit simply because they reuse a helper.


## Selected handler-level review

A separate [selected high-impact handler semantics review](HANDLER_SEMANTICS_REVIEW.md)
now records source-level authority, evidence/integrity gates, transaction
boundaries and known action-specific limitations for recommendation,
performance analysis, forecasting, portfolio, scheduling, evidence impact
review, decision workflow, and management queue routes. This is a partial
manual review only. It does not change the generated inventory's unresolved
CLI fields, replace current-source regeneration, or establish behavioral
acceptance.


## Expanded handler-level semantics review

The [02E handler semantics review](HANDLER_SEMANTICS_REVIEW.md) now includes
the management lifecycle action matrix, filesystem outbox transaction semantics,
and explicit limitations around at-least-once external publication. It also
records why a direct-branch/dictionary-only scan falsely misses the special
`event_submit` lambda and why prefix-dispatched families require separate
inspection. This remains a partial source review; no generated classification
has been promoted to PASS.


## Complete static CLI dispatch map

The [CLI dispatch coverage reconciliation](CLI_DISPATCH_COVERAGE.md) maps all
100 operation names declared by `brain.cli/v1` to a direct branch, operation
map, prefix map, or the typed/legacy `event_submit` lambda. This is a
dispatch-surface reconciliation only. It does not close the handler-level
authorization, evidence, transaction, side-effect or runtime evidence fields.
