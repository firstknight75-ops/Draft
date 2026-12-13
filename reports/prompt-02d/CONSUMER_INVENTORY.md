# Operational inventory — PARTIAL

The coverage vocabulary has 32 consumer IDs, of which 31 have applicable
matrix rows. C25 catalog lifecycle is a real operation group with only N/A
rows for operational evidence conditions. The AST-derived entry-point index
records 77 public-named methods in 16 selected modules. These are source
candidates, not 77 distinct consumers. Some methods are utilities or internal
dispatch actions. The CLI dispatcher and dynamic actions in management.STEPS,
workflow.TRANSITIONS and Reconciliation are additional routing evidence.

GovernanceQueue.enqueue/step and WorkflowInbox.enqueue/step are separate APIs,
even where a worker calls a shared business handler. Management.apply is
internal to its queue transaction; DecisionWorkflow.apply opens a separate
public transaction and apply_event can use a caller-owned transaction.
Detection.step uses a separate queue and savepoint. Portfolio and Scheduling
each evaluate and store a snapshot at the same entry point, and
Intelligence.read reads historical snapshots independently of current
eligibility. Forecast governance and outcomes have their own action and
authority requirements.

The index provides exact source locations and explicit metadata for reviewed
priority APIs. Other entries still require action-level classification,
including lower-level routes, CLI aliases, contract inventories, authorization
and per-action eligibility. No cancellation/rescheduling API was established
for Scheduling.evaluate; the plan returned by the solver is not evidence of
an external scheduling lifecycle.
