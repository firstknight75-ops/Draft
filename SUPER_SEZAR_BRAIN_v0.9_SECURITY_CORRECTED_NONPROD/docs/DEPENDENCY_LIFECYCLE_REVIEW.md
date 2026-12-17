# Dependency Lifecycle Review — 2026-12-16

## Scope

Static source review and targeted implementation changes for causal
predecessors, explicit event dependencies, retry, cancellation, and recovery.
No tests, CI, generators, or runtime checks were executed.

## Findings and changes

1. **Terminal explicit dependency mismatch at edge creation.**
   A DependencyChanged event could add an edge to a dependency that was already
   terminal in a state different from the required state, then leave the
   dependent waiting indefinitely. The handler now classifies that condition
   immediately as BLOCKED / DEPENDENCY_TERMINAL_MISMATCH. Missing or
   cross-company targets are classified as BLOCKED /
   DEPENDENCY_REFERENCE_INVALID.

2. **Retry must not requeue an impossible dependency.**
   Retry now checks explicit dependency references and terminal outcomes before
   resetting the event. Invalid references and terminal mismatches are rejected;
   nonterminal unmet requirements return to WAITING_FOR_DEPENDENCY; fully
   satisfied requirements may return to QUEUED. The causal predecessor must
   still be same-company and COMPLETED.

3. **Causal predecessor recovery must preserve independent conflicts.**
   When a failed causal predecessor is retried and completes, its children are
   reconciled against their complete explicit dependency set. A terminal
   mismatch remains BLOCKED / DEPENDENCY_TERMINAL_MISMATCH instead of being
   overwritten as a generic wait or incorrectly made QUEUED.

4. **Readiness parity and tenant integrity.**
   The synchronous and worker readiness paths now treat a dependency row whose
   company scope differs from its dependent event as invalid. The worker's
   queued/waiting reconciliation and claim predicate include this check.
   Terminal mismatch resolution also covers legacy QUEUED dependents.

5. **Regression coverage authored.**
   Added cases for adding a dependency after its target is already terminal in
   the wrong state, rejecting a retry that cannot satisfy the dependency, and
   preserving a terminal explicit-dependency conflict across causal
   predecessor failure, retry, and successful recovery.

## State semantics

- QUEUED: eligible for processing only when all causal and explicit
  prerequisites are satisfied.
- WAITING_FOR_DEPENDENCY: at least one valid prerequisite is nonterminal and
  not yet in its required state.
- BLOCKED / DEPENDENCY_TERMINAL_MISMATCH: a prerequisite reached a terminal
  state that cannot satisfy the required state.
- BLOCKED / DEPENDENCY_REFERENCE_INVALID: a prerequisite reference is missing
  or violates company scope.
- BLOCKED / PREDECESSOR_FAILED: the causal predecessor is terminal without
  successful completion.

## Acceptance status

Source and regression tests have been authored and recorded in SHA256SUMS.
Tests have **not** been run. This is not test-pass evidence, independent
acceptance, or production-readiness approval.

## Next review

Proceed to the durable Outbox boundary: atomicity between database commit and
file publication, crash windows, replay/idempotency, consumer-side
request-ID deduplication, and recovery after partial publication.
