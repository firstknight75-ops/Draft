# Operational inventory — PARTIAL

The generated CSV scans all non-test Python modules under runtime. It records
source candidates, contract commands and registry actions separately. CLI
contract operations are cross-referenced to the exact dispatch map in the 02G
route catalog; the CSV records the resolved handler, dispatch mechanism and
source location. This resolves dispatch mapping only. Handler authorization,
evidence applicability, side effects and handler-level transaction semantics
remain separate acceptance questions. An AST function or a command alias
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
