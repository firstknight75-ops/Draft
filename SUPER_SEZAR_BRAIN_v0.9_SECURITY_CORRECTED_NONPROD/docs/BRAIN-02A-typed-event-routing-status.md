# BRAIN-02A Typed Event Routing — Incremental Status

This increment extends the existing Schema 10 `workflow_inbox`; it does not add a second event store.

## Implemented in this increment

- A version-1 typed event envelope registry covering all 13 names in the BRAIN-02A request.
- Required and optional payload-key validation per registered event type.
- Authenticated actor identity, company binding, role checks, schema-version checks, priority bounds, and entity-revision bounds at submission.
- A distinct `idempotency_key` on typed submissions. An identical envelope submitted again returns its original receipt; reusing the key with different content is rejected.
- Public `event_submit` now accepts `input.envelope`; the CLI JSON Schema documents that envelope.
- Typed events are not passed to the legacy DecisionWorkflowAction handler.
- `ForecastRequested` invokes the existing Forecasts engine within the inbox processing transaction and records the forecast version in its receipt.
- Event types without an implemented handler remain BLOCKED with `TYPED_HANDLER_NOT_YET_REGISTERED`; they are never falsely marked completed.
- Stored replay remains read-only.

## Explicitly incomplete

This is not acceptance of BRAIN-02A. The following are not yet implemented:

- Real handlers for CaseSubmitted, PolicyConflictDetected, DataRequired, DataArrived, ContextVersionChanged, DependencyChanged, OutcomeRecorded, DecisionApproved, DecisionRejected, DecisionExecuted, DecisionOutcomeMeasured, and EvidenceConflictDetected.
- A migration that separates idempotency uniqueness by company and stores the complete typed envelope metadata in dedicated columns.
- Durable worker claim/lease identity, staged execution/commit, lease expiry, crash recovery, and protection against duplicate side effects across a crash boundary.
- Context revision storage and selective invalidation.
- Full typed-event causality graph validation, cycle detection, waiting-state wakeups, and downstream event emission.
- Public CLI operations for context revision, dependency inspection, and authorized worker maintenance.
- End-to-end public CLI tests for all 13 event-to-engine paths.

## Safety behavior

The existing legacy workflow path remains unchanged. Unsupported typed handlers are blocked, not executed through an unrelated engine and not reported as completed. No production authorization, merge, or application integration is implied.
