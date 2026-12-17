# 02E Handler Semantics Review — Source-Level Classification

**Overall status: PARTIAL SOURCE REVIEW. This is not runtime acceptance.**

This review distinguishes the shared CLI boundary, handler-level checks, durable
state transitions, and effects that cross the SQLite transaction boundary.
Only behavior directly visible in the current source is described. Unreviewed
routes remain unresolved; no generated inventory field is promoted to PASS by
this document.

## 1. Shared CLI boundary

The CLI entry point verifies the configured principal token, binds the principal
to the deployment company, checks entitlements for non-governance operations,
enforces configured MFA, opens the company-bound Brain, and verifies the local
trust workspace before dispatch. Protected operations are blocked by
`Governance.protected` unless invoked through the governed execution path.

These are outer controls. They do not replace handler-level role checks,
company checks, evidence eligibility, source authority, revision validation,
or transaction semantics.

## 2. Reviewed high-impact route families

| Route family | Handler-level controls | Evidence / integrity | Transaction and state boundary | Classification |
|---|---|---|---|---|
| Recommendation | Operator role; company-bound Brain; current decision and policy dependencies. | Evidence scope, source authority where required, policy/current-object checks. Idempotent replay validates actor/scope/request fingerprint/decision checksum/journal receipt. | Decision, journal event and schema-18 idempotency receipt commit together. | SOURCE-REVIEWED |
| Performance analysis | Operator, reviewer, auditor via `Intelligence._scope`. | Distinct evidence IDs, performance kind, company, eligibility and source authority. | Snapshot calculation and persistence in a DB transaction. | SOURCE-REVIEWED |
| Forecast creation | Operator. | Forecast series kind, company, evidence/source authority, date continuity, model/window/horizon and publication selection. | Forecast persistence, event and recalculation attestation share a DB transaction. | SOURCE-REVIEWED |
| Portfolio evaluation | Operator, reviewer, auditor via inherited intelligence scope. | Revalidates decision evidence, value/time contracts, resources, dependencies, current context and strategic-scenario provenance. | Evaluation and snapshot publication are transactional; allocation eligibility remains gated by policy approval and decision constraints. | SOURCE-REVIEWED |
| Schedule evaluation | Operator, reviewer, auditor via inherited intelligence scope. | Revalidates initiative evidence; supplied portfolio must match company, context, initiative set and decision values/resources/evidence/dependencies. | Search and snapshot persistence are transactional. A schedule is not an execution authorization. | SOURCE-REVIEWED |
| Evidence-impact review | Reviewer; company-bound audited storage at schema 9 or later. | Exact correction/object relationship, current replacement evidence, valid output fingerprint/kind, dependency edge, calculation scope and post-request generation receipt. | Review/idempotency journal events are transactional. This handler records review; it does not generate the replacement calculation. | SOURCE-REVIEWED |
| Decision workflow | Role determined by transition; draft is operator-only, supersede reviewer-only. | Exact payload/revision, company-scoped current evidence, source authority; execution evidence is bound to decision checksum when required; outcome requires a closed measured case. | Public apply method wraps event, state transition and journal receipt in one DB transaction. Event replay is fingerprint-bound. | SOURCE-REVIEWED |
| Management queue | Enqueue role is derived from the action registry; worker is auditor-only; action role is rechecked by Management.apply. | Company-bound queue, bounded payload, event digest, predecessor same-company/same-issue, issue/decision integrity, current dependencies and action-specific evidence. | Queue event, issue transition and journal event share SQLite transaction/savepoint boundaries, except filesystem publication described below. | SOURCE-REVIEWED WITH EXTERNAL-BOUNDARY QUALIFICATION |

## 3. Management lifecycle action-by-action review

The action registry defines the following roles and transitions:

| Action | Required role | Handler-level guard / resulting effect |
|---|---|---|
| open | operator | Reads a company-bound analytical snapshot; validates classification, severity, dimensions, dates and evidence coverage; creates the issue. |
| propose | operator | Requires a same-company strategic scenario, explicit inaction alternative, matching evidence and measurement contract; optional forecast and integrated conflict/portfolio/schedule lineage are checked. Creates an immutable decision proposal and revision. |
| approve | reviewer | Reviewer must differ from proposer; decision hash must match; integrated strategy/conflict/portfolio/schedule must remain current and eligible; interest conflicts are screened when configured. |
| reject | reviewer | Reviewer must differ from proposer; decision hash must match; records rejection and clears the active decision link. |
| assign | reviewer | Requires an approved decision, unconflicted reviewer when configured, a valid operator owner, nonempty bounded responsibilities and deadline not preceding approval. |
| request | operator (assigned owner) | Requires assigned owner, supported file-outbox adapter and unexpired assignment; persists immutable request and execution row. |
| dispatch | auditor | Revalidates decision alternatives and interest declarations, checks deadline, publishes the immutable request file, then records dispatch time. |
| acknowledge | operator (assigned owner) | Verifies signed executor receipt, request/decision binding, chronology, issuer authority and deadline. |
| claim | operator (assigned owner) | Verifies signed executor claim, chronology and continuity of external reference. |
| corroborate | operator (assigned owner) | Requires a distinct observer key and observation reference from both executor phases. |
| measure | operator (assigned owner) | Requires the complete receipt chain, signed responsibility-level execution report and independent confirmation for the new lifecycle; checks actual evidence, period, subject, unit, external-factor evidence and portfolio lineage. |
| close | reviewer | Requires current measured outcome and records the outcome review; interest screening applies when configured. |
| learn | operator (assigned owner) | Requires the exact reviewed outcome, current outcome evidence and (for integrated decisions) a matching decision-quality input snapshot. Creates an advisory proposal, not an automatic policy change. |
| approve_learning | reviewer | Must differ from proposer; validates exact outcome/review chain, quality snapshot integrity and outcome evidence. |
| publish_learning | reviewer | Revalidates proposal, approval, evidence and prior active-lesson baseline before changing the active advisory lesson. |
| rollback_learning | reviewer | Only rolls back the currently active proposal and restores its recorded predecessor or removes the active lesson. |

## 4. Filesystem outbox: exact transaction semantics and remaining condition

`FileOutbox.publish` writes a canonical request to a private directory using a
temporary file, file `fsync`, atomic hard-link creation and directory `fsync`.
The target filename is derived from the immutable request ID. If the file
already exists, the implementation checks that its bytes exactly match the
same canonical envelope and returns the original file timestamp. A conflicting
file fails closed.

The publication is a filesystem side effect and is **not rolled back by a
SQLite rollback**. This is intentionally recoverable at the publisher boundary:
if a worker is interrupted after the file is created but before the database
transaction commits, a retry with the same request ID and exact envelope
reuses the existing file rather than creating a second file.

This is not a distributed atomic commit and does not prove exactly-once
consumption by an external executor. The external consumer must deduplicate by
request ID and reject a different payload for an already-seen ID. The current
source review does not establish that a deployed consumer implements this
contract, nor does it provide a crash-injection acceptance result. Therefore
the external dispatch path remains **AT-LEAST-ONCE PUBLICATION WITH
IDEMPOTENT REQUEST ID**, not an exactly-once execution guarantee.

The queue retries dispatch `OSError` failures up to its configured attempt
limit. Other validation/permission failures become terminal queue outcomes.
A source-level test already exercises retry after an unavailable outbox
directory, but no tests have been run in this workstream.

## 5. CLI dispatch reconciliation boundary

The public CLI contract contains 100 declared operation names. The entry point
routes them through direct branches, operation maps, prefix-specific handler
maps, or the generic operation map. The special `event_submit` route is a
lambda branch and must be recognized as such by route analysis; a simplistic
regular-expression scan of direct `if operation == ...` and dictionary entries
will falsely report it missing. The `evidence_*` and `detection_*` families
also require prefix-map inspection rather than direct-branch matching.

This review does not claim a complete 100/100 handler audit. The route catalogue
and generated inventory remain the authoritative discovery artefacts; each
route's handler-level semantics must be separately classified before the
remaining unresolved inventory fields can be closed.

## 6. Remaining 02E gaps

1. Complete the handler-level review for all declared CLI operations and all
   dynamic registry routes, including read-only and mutating routes.
2. Review management side effects with a crash point after durable file
   publication and before SQLite commit; verify external consumer request-ID
   deduplication and conflicting-payload rejection.
3. Reconcile route declarations, direct dispatch, prefix dispatch and
   operation-map targets against current source using the 02E/02G generator
   after explicit authorization to execute it.
4. Keep authority, evidence applicability, transaction and side-effect fields
   unresolved where source evidence is insufficient. A route link alone is not
   proof of handler behavior.
5. Obtain current-source generated outputs and separately authorized tests,
   negative-case runs and CI before acceptance.

**Result: PARTIAL SOURCE REVIEW.** No test, generator, `--check`, CI, merge,
or production action is represented as completed by this document.


## 6. Additional security and operational route families

### Governance policy and authorization

The governed-operation path checks a company-bound deployment, principal role,
client-supplied tenant/company claims, a unique active policy, effective/expiry
time, required role, resource/input eligibility, active scoped grants and fresh
MFA when required. A request stores a fingerprint bound to company, actor,
operation, resource, input and policy version/hash. Approval is separate from
the requester, policy-role constrained, grant constrained, time bounded and
fingerprint checked. Multiple required approvals are counted by distinct
approver rows. Execution is restricted to the original requester, re-runs
authorization, checks policy identity and request fingerprint, validates all
approval evidence, and rechecks entitlements before invoking the governed
operation. Governance authorization events are hash-linked and audit reads
verify the chain.

**Source correction made:** request cancellation by its original requester
records state `CANCELLED`, while auditor revocation records `REVOKED`. The
response previously returned `REVOKED` for both branches. The handler now
returns the actual terminal state, and a regression test covers both cases.
The test is authored but not run.

### Detection policy and candidate lifecycle

- Configuration is reviewer-only, company-bound and requires schema 9+.
  Thresholds are bounded by currency and the active policy update uses an
  expected-active compare-and-swap guard.
- Performance snapshot creation queues a detection event only when an active
  policy exists.
- The auditor worker verifies policy/event fingerprints, current snapshot
  dependencies and current performance evidence before deriving candidates.
- Candidate confirmation/rejection is reviewer-only and revision-bound.
  Confirmation requires a designated operator and opens an issue through the
  management lifecycle; detection does not itself approve or execute a
  management decision.

### Enterprise context and source mapping

Context creation is limited to operator/reviewer roles and company scope.
Approval requires a reviewer different from the creator. Publication is
auditor-only, requires an actor different from both creator and approver, and
uses expected active revision plus contiguous revision checks. The active
pointer, publication event and revision record are written in one transaction.
Completeness assessment requires an explicit nonempty requirements list; it
does not infer mandatory dimensions. Source mapping profiles are
company-scoped, revisioned, reject duplicate canonical targets and are
integrity-checked when read.

### Workflow inbox and worker execution

The legacy and typed enqueue paths require company scope, role-validated action
or envelope, bounded identifiers, request digest/idempotency checks and
same-company causal predecessor. The auditor worker validates the stored event
against immutable inbox columns and the canonical digest before execution.
Worker claims use bounded leases. Worker processing binds the lease token and
worker identity, checks the company/event execution key, and records the effect
ledger receipt and completed state in the same SQLite transaction. A retry
after an effect commit can return the prior verified receipt rather than
re-executing the handler. Expired leases are recovered with attempt limits.
This is a stronger idempotency boundary than merely re-enqueuing the event.

### Decision quality and conflicts of interest

Decision-time quality review is reviewer-only, six-dimension and immutable,
and must precede execution. Realized outcome measurement is auditor-only and
requires the closed/measured outcome, frozen decision-time review, evidence
for external factors and (when supplied) a fully matched forecast horizon.
Decision-interest declarations are reviewer/auditor-only, bound to exact
decision checksum and company. A disclosed interest permanently recuses that
principal for that decision; later lifecycle gates require a current
unconflicted declaration when the deployment policy enables this control.

### Market evidence

Market intelligence routes are operator/auditor-only, company-bound, and load
source-authorized market observations with a bounded freshness window and
explicit product/currency/region/channel/unit/pack-size dimensions. The
position output is descriptive, discloses evidence sufficiency and limitations,
and does not itself issue a pricing recommendation.

## 7. Current review boundary after this expansion

The source review now covers the selected route families above in addition to
the 16 management lifecycle actions and the full static CLI dispatch map.
It still does not claim a handler-level PASS for every declared operation or
every dynamic/internal registry. In particular, typed event handlers, all
reconciliation transition branches, the complete quality/forecast governance
surface, and remaining read/mutation routes still need exhaustive
method-by-method classification and negative-case evidence.

No tests, generators, `--check`, or CI were run. The source correction and
regression test are not considered verified until execution is separately
authorized and the results are reviewed.


## 8. Evidence reconciliation and typed-event handler review

### Evidence reconciliation routes

All reconciliation methods require a company-bound deployment and schema 9+
audited storage. Read/list/eligibility/impact routes permit operator, reviewer
or auditor roles. Precedence-policy registration is auditor-only and verifies
that every issuer is registered for the company and evidence kind. Conflict
review is reviewer-only; disposition actions are auditor-only. A submitter
cannot adjudicate its own conflict, and disposition requires a separate actor
from the reviewer who reviewed the current submission set. Revision checks
and request-ID fingerprints make transitions stale-safe and idempotent.

Retain requires selection of the single original. Supersede requires a
validated submitted replacement, current identity consistency, effective-time
checks, source-authority validation and preservation of signed-evidence
requirements. Corrections and impact records are journaled in the same
transaction. Affected derived snapshots/forecasts are classified for
recalculation; decision and execution descendants are retained for
reconsideration/review rather than silently rewritten.

### Typed event envelope and handler routes

The typed envelope contract binds event ID, type, schema version, company,
authenticated actor, idempotency key and payload. It validates the event type's
registered role and required/optional payload fields, company/actor identity,
timestamps, causation, priority and entity revision. Typed enqueue persists the
canonical envelope and digest before execution. The inbox worker revalidates
the envelope against immutable inbox columns and the stored digest before
calling the handler.

Reviewed handler behavior:

- `ForecastRequested`: calls the existing forecast engine within the worker
  transaction; forecast evidence and model validations remain in the engine.
- `CaseSubmitted`: uses the existing case-creation path and its decision,
  current-dependency and owner checks.
- `PolicyConflictDetected` / `EvidenceConflictDetected`: read an existing
  open company-scoped conflict; they do not adjudicate it.
- `DataRequired`: creates a company-scoped requirement and can place a
  pending same-company dependent event into `WAITING_FOR_EVIDENCE`.
- `DataArrived`: checks current evidence integrity, company, kind and entity
  identity before fulfilling the requirement and waking linked events. It does
  not itself call the source-authority verifier; downstream decision/forecast
  handlers must still perform their own authority gate. Requirement fulfillment
  must not be interpreted as an independent source-authority attestation.
- `ContextVersionChanged`: records a contiguous context revision notification
  and invalidates queued work explicitly bound to a different entity revision.
  When the active context pointer does not already show the supplied revision,
  the handler's fallback records the next revision notification without
  independently proving a published context snapshot. This notification path
  remains a review item; active context use must continue to rely on the
  separately approved/published context store.
- `DependencyChanged`: restricts terminal dependency states, checks
  same-company event identities and rejects self/cyclic dependencies before
  updating the dependency edge.
- `OutcomeRecorded`: delegates to the existing case measurement path, which
  validates case/decision linkage and outcome evidence authority.
- Decision lifecycle typed events delegate to `DecisionWorkflow.apply_event`,
  preserving its role, revision, current-evidence and transition guards.

The worker's event-effect ledger is company/event keyed and commits with the
effect and inbox completion, enabling replay of a committed receipt without
re-running the handler.

### Explicit follow-up items

1. Decide whether `DataArrived` should require source authority at fulfillment
   time or whether its current role is intentionally limited to recording
   evidence presence; document the policy boundary and add a negative test.
2. Tighten or explicitly constrain the `ContextVersionChanged` fallback so
   that an unbacked notification cannot be mistaken for an approved active
   context revision. Add tests for missing, stale, unapproved and cross-company
   context records.
3. Complete method-by-method review of the remaining typed handler branches
   and all dynamic/internal action registries.


## 32. Context-version event is notification-only — 2026-12-16

The typed `ContextVersionChanged` handler previously had a fallback that could append a
`context_revisions` row when the active context pointer did not match the event revision.
That allowed an inbox notification to synthesize publication history independently of
`EnterpriseContext.publish`.

The handler now fails closed unless the requested revision is already the active revision,
the active pointer joins to the matching immutable context snapshot, the corresponding
publication-history row exists, and the snapshot's latest context event is `PUBLISHED`.
It no longer inserts context history. The event can only invalidate queued work bound to
an older revision after those publication facts are verified.

The event contract now rejects unsupported dimensions, zero/negative revisions, and
partial entity identity pairs. Regression tests were authored for successful notification
without duplicate history, rejection of a not-yet-published revision without state mutation,
and malformed context event payloads.

**Status: SOURCE + TESTS AUTHORED — NOT RUN.** No tests, generators, `--check`, or CI
were executed. This change does not establish independent acceptance.


## 33. Data-arrival fulfilment now respects source-authority policy — 2026-12-16

The `DataArrived` handler previously checked evidence integrity, current status, company,
kind and entity identity before fulfilling a data requirement, but it did not invoke the
shared source-authority gate. In deployments with mandatory signed evidence, an
unauthorized yet structurally valid record could therefore close the requirement and wake
dependent work before the downstream calculation rejected that evidence.

The handler now calls the same `require_authority` gate used by forecast observation
selection before changing the requirement state or waking dependent events. A denied
authority leaves the requirement OPEN and its evidence reference unset. A focused
regression test was authored with an authority-denial injection to assert no fulfilment.

**Status: SOURCE + TEST AUTHORED — NOT RUN.** No tests, generators, `--check`, or CI
were executed.


## 34. Execution outbox filename boundary — 2026-12-16

Static review found that `FileOutbox.publish` interpolated its request identifier into
a filesystem path without validating the identifier. The production caller currently
passes a content-addressed management artifact ID, but the adapter itself did not enforce
that contract and could be misused with path separators by another caller.

The adapter now accepts only the lowercase 64-character SHA-256 hexadecimal identifier
format used by immutable management artifact IDs, before constructing the target path.
A regression test was authored for traversal strings, absolute paths, invalid hex,
uppercase hex and incorrect lengths.

This closes the adapter's request-filename traversal surface at the API boundary. It does
not solve the separate outbox/SQLite dual-write problem or prove exactly-once consumption;
consumer-side deduplication and crash-injection acceptance remain open.

**Status: SOURCE + TEST AUTHORED — NOT RUN.** No tests, generators, `--check`, or CI
were executed.


## 35. Typed-event registry test drift corrected — 2026-12-16

The registry currently declares 17 typed event kinds, while an older test still asserted a count of 13 and checked only one member. The stale assertion was replaced with an exact-set assertion covering all 17 registered event names. This makes future additions, removals or renames explicit rather than relying on an obsolete count.

The updated test's SHA-256 entry in the package manifest was refreshed from the exact UTF-8 content. The source and test remain unexecuted; this is a source/test consistency correction only.

**Status: TEST DEFINITION + MANIFEST ENTRY UPDATED — NOT RUN.** No tests, generators, `--check`, or CI were executed.


## 36. Multi-prerequisite readiness is evaluated as a complete set — 2026-12-16

The typed `DependencyChanged` handler previously toggled a dependent event based only on the dependency in the current event. When a dependent was already waiting on an unsatisfied prerequisite, a later satisfied prerequisite could incorrectly move it back to `QUEUED` even though another prerequisite remained unsatisfied. The worker claim query would still prevent execution, but the persisted state and pending-work view became misleading.

The handler now evaluates all dependency rows for the dependent event after each change. It remains `WAITING_FOR_DEPENDENCY` while any prerequisite is absent, cross-company, or not in its required state, and is re-queued only when the complete prerequisite set is satisfied. A regression test deliberately registers the unsatisfied dependency first and the satisfied dependency second, asserting that the dependent remains waiting with both relationships preserved.

Source, test, and manifest entries were updated. No tests or runtime checks were executed; behavior remains unverified until the authorized test run.

**Status: SOURCE + REGRESSION TEST + MANIFEST UPDATED — NOT RUN.**


## 37. Terminal dependency resolution and retry reopening — 2026-12-16

Dependency resolution previously ran only when a prerequisite completed. That left dependents waiting indefinitely when their required terminal state was `FAILED` or `CANCELLED`, and did not distinguish an impossible required state from a still-pending prerequisite.

The inbox now resolves dependent rows after completion, execution failure, cancellation, and terminal lease exhaustion. It re-evaluates the full prerequisite set: all satisfied prerequisites re-queue the dependent; a terminal prerequisite in a different state blocks it with `DEPENDENCY_TERMINAL_MISMATCH`; and unresolved nonterminal prerequisites keep it waiting. Retrying a prerequisite reopens dependents blocked solely by that terminal mismatch back to `WAITING_FOR_DEPENDENCY`.

Regression tests were authored for matching FAILED, matching CANCELLED, mismatching terminal state, and retry reopening. No tests or runtime checks were executed.

**Status: SOURCE + REGRESSION TESTS + MANIFEST UPDATED — NOT RUN.**


### 37A. Worker terminal paths included in dependency resolution — 2026-12-16

The terminal-resolution integration was extended to the durable worker paths as well: a worker execution failure now resolves dependents immediately, and lease expiry that exhausts the attempt limit does the same during claim-time recovery. This closes the distinction between the synchronous inbox step and the worker execution model. A dedicated worker-path regression test was added for a prerequisite whose required terminal state is `FAILED`.

Source and test manifest digests were refreshed. These changes remain unexecuted and are not yet runtime-verified.


### 38. Mixed causal/dependency cycle detection — 2026-12-16

The dependency-cycle guard previously traversed only `event_dependencies`. A mixed cycle could therefore escape detection when one edge was a `causation_id`/`predecessor_id` relationship and the other was a declared state dependency. The recursive traversal now builds one prerequisite-edge relation from both sources and rejects a new dependency edge if its prerequisite closure reaches the dependent event. The edge insertion remains inside the typed event transaction, so a rejected cycle leaves no dependency row behind.

A regression test was authored for the mixed-cycle shape: child causally follows parent, while a proposed dependency would make parent wait for child. Test not run.

**Status: SOURCE + REGRESSION TEST + REVIEW RECORD UPDATED — NOT RUN.**


## 39. Causal-child retry recovery gap — OPEN

A source-level review found an uncovered lifecycle gap in the interaction between
`predecessor_id` and `event_dependencies`. If a causal predecessor fails, a
queued child can be moved to `BLOCKED / PREDECESSOR_FAILED` by the worker-claim
path. Retrying the predecessor changes the predecessor back to `QUEUED`, but
the retry path only reopens dependents registered in `event_dependencies`.
When the predecessor later completes successfully, the current completion
resolution also updates only explicit `event_dependencies` rows. The causal
child can therefore remain `BLOCKED / PREDECESSOR_FAILED` indefinitely.

Required correction:
1. Add transaction-scoped causal-child resolution keyed by
   `workflow_inbox.predecessor_id`.
2. On predecessor failure/cancellation, block eligible queued causal children
   with a specific reason without allowing a worker claim.
3. On predecessor completion, reopen only children blocked for that causal
   reason; preserve `WAITING_FOR_DEPENDENCY` when any explicit prerequisite
   remains unsatisfied.
4. Apply the resolver consistently to synchronous processing, worker success,
   worker failure, lease recovery/exhaustion, and effect-ledger replay.
5. Add a regression covering failure → child blocked → predecessor retry →
   predecessor success → child becomes eligible, plus a case where another
   explicit dependency remains unsatisfied.

**Status: SOURCE DEFECT IDENTIFIED — CORRECTION AND REGRESSION TEST NOT YET
COMMITTED.** No tests, generators, `--check`, or CI were run.


## 40. Causal predecessor recovery — source correction and regression coverage

Added a transaction-scoped `_resolve_causal_dependents` routine alongside the
existing explicit dependency resolver. When a predecessor becomes failed,
cancelled, or blocked, eligible direct causal children are marked
`BLOCKED / PREDECESSOR_FAILED`. When that predecessor completes, only children
blocked for that reason are reconsidered; they return to `QUEUED` only if all
explicit dependencies are already satisfied, otherwise they remain
`WAITING_FOR_DEPENDENCY`.

The resolver is wired into synchronous processing, worker success/failure,
effect-ledger replay, lease exhaustion in both claim and recovery paths,
retry-limit exhaustion during step, and cancellation. These transitions share
the enclosing database transaction, so a worker claim cannot interleave between
the predecessor state change and child reconciliation.

Two regression tests were authored: predecessor failure → child blocked →
predecessor retry → predecessor completion → child queued; and the same recovery
while a separate explicit dependency remains unsatisfied. Tests have not been run.


## 41. Fail-closed prerequisite readiness — legacy reference integrity

Confirmed that `Rc3Database.transaction()` starts outer writes with
`BEGIN IMMEDIATE`, enables SQLite foreign keys, and applies a bounded busy
timeout. This serializes dependency-edge insertion with worker claims and
synchronous processing on the same database.

A separate readiness defect remained: the synchronous `step` selector did
not explicitly require the causal predecessor to belong to the same company
and be `COMPLETED`. In addition, inner joins in prerequisite readiness checks
could omit a dangling historical dependency row and therefore fail to treat it
as unsatisfied.

The inbox now runs a shared preflight before both synchronous selection and
worker claiming. It blocks queued events whose causal predecessor is missing or
cross-company, blocks events whose causal predecessor is terminal but not
completed, and blocks events with missing/cross-company explicit dependency
targets. Both readiness selectors use left joins and require same-company
completed causal predecessors plus every explicit required state. The
DependencyChanged handler also treats a missing dependency target as
unsatisfied.

Two regressions were authored for cross-company causal predecessor references
and orphaned explicit dependency rows. Tests have not been run. The orphan
fixture temporarily disables foreign-key enforcement only while constructing
the deliberately corrupted historical row, then restores it before exercising
the production paths.

**Status: SOURCE + REGRESSION TESTS + MANIFEST + REVIEW RECORD UPDATED — NOT RUN.**


### 41A. Preflight covers causal children already waiting on explicit prerequisites

Extended invalid/missing and terminal causal-predecessor preflight to include
events already in `WAITING_FOR_DEPENDENCY`, not only `QUEUED`. This prevents
legacy rows with a second outstanding explicit dependency from masking a
missing, cross-company, or failed causal predecessor. The causal prerequisite
is independently mandatory regardless of the child's explicit-dependency
state.

Source and manifest updated. No tests run.


## 42. Transactional execution outbox — commit boundary and crash recovery

The previous `Management.dispatch` path published the final exchange file
inside the governance SQLite transaction. A rollback or process interruption
after the filesystem link became durable but before the SQLite commit could
leave an externally visible request without a committed local dispatch record.

The dispatch handler now validates the private exchange directory and inserts
an immutable, company- and issue-bound execution request into schema 19 within
the governance transaction. Enqueue verifies the request identifier, decision
lineage, artifact kind, company scope, and exact serialized envelope against
the immutable management request artifact. It does not publish the file.

After the governance transaction commits, `GovernanceQueue.step` drains the
outbox. The drain claims rows with bounded leases, validates the envelope
digest and company scope, publishes the exact request ID and bytes, then records
`PUBLISHED` and `management_execution.sent_at` in one subsequent SQLite
transaction. Expired `PUBLISHING` rows are reclaimable. A crash after file
publication but before the database acknowledgement republishes the same
request; `FileOutbox.publish` verifies and reuses the existing file rather
than replacing it.

Schema 19 adds immutable request fields, a constrained state-transition
trigger, published-receipt immutability, and no-delete protection. Recovery
operations are exposed as auditor-only CLI routes:
`execution_outbox_drain`, `execution_outbox_status`, and
`execution_outbox_retry`. The ordinary management step also drains pending
requests before processing new governance work. Stale private staging files
older than 24 hours are removed after path checks.

A crash-recovery regression was authored for interruption after the file is
durable but before SQLite records publication. It verifies that recovery
reuses the same file, advances the attempt count, records `PUBLISHED`, and
sets the management execution timestamp. The test has not been run.

**Important boundary:** delivery is at-least-once, not exactly-once. The
external consumer must durably deduplicate side effects by request ID and
retry its signed receipt if it races the local publication acknowledgement.
No consumer implementation or external deduplication acceptance is claimed.

**Status: SOURCE + SCHEMA 19 + CLI CONTRACT + REGRESSION + REVIEW RECORD UPDATED — NOT RUN.**


## 43. Execution outbox lease fencing and timestamp ordering — 2026-12-16

A further source review identified a timestamp-ordering edge case in SQLite lease comparisons. The claim query compares ISO-8601 timestamp text lexicographically; Python's default ISO formatter can omit the fractional component when it is zero. Mixed-width values can therefore sort incorrectly at a whole-second boundary. Lease timestamps are now emitted in fixed-width UTC microsecond form for both the current-time cutoff and expiry value.

The publisher exception path now checks the conditional lease-token update's affected-row count. If another worker reclaimed the lease, the stale publisher reports LEASE_LOST and does not claim that it returned the row to PENDING or FAILED.

An authored regression checks fixed-width lexical ordering at whole-second and fractional-second values. This is source and test-definition review only; the regression has NOT RUN. Competing-worker scheduling, actual process interruption at each filesystem durability boundary, and real filesystem behavior remain unverified.

---

# Appendix — Original main-branch review

Preserved verbatim from the main branch during conflict resolution. The detailed work-branch review above is also preserved verbatim.

# 02E Handler Semantics Review — Selected High-Impact Routes

**Status: SOURCE REVIEW — PARTIAL; NO GENERATED INVENTORY ACCEPTANCE**

This review examines selected high-impact routes at the CLI dispatch and handler
layers. It is deliberately narrower than the full CLI contract and does not
convert the 02E inventory's remaining `UNRESOLVED` or
`ACTION_SPECIFIC_REVIEW_REQUIRED` classifications into PASS.

## Shared CLI boundary

The CLI entry point authenticates the configured principal token, binds the
principal to the deployment company, applies entitlement authorization to
non-governance operations, enforces MFA when configured, opens the company-bound
Brain, and calls the local trust verification before dispatch. The `invoke`
function also blocks operations marked protected by Governance unless reached
through the governed request/approval/execution path.

These are shared outer controls. They do not replace each handler's own role,
company, evidence, revision, or transaction checks.

## Reviewed handlers

| Route | Handler-level authority | Evidence / integrity gate | Transaction and state effects | Classification |
|---|---|---|---|---|
| `recommend` | Operator only. | Company-bound evidence lookup; current evidence required by the decision path; registered source authority checked, mandatory for signed receipts; active policy and dependent objects revalidated. Idempotent replay verifies scope, actor, request fingerprint, decision checksum, and original journal receipt. | Both keyed and unkeyed paths run in a DB transaction. New decisions and journal events commit atomically; keyed calls also persist the immutable schema-18 request receipt. | **SOURCE-REVIEWED** |
| `performance_analyze` | Operator, reviewer, or auditor through the shared company-bound `Intelligence._scope`. | Distinct evidence IDs, performance kind, current eligibility, company match, and source authority are checked by `Intelligence._evidence`. | Snapshot calculation and persistence run inside a DB transaction. | **SOURCE-REVIEWED** |
| `forecast_create` | Operator only. | Evidence kind is constrained by the selected series; observations are loaded through Brain evidence validation, company scope, and source-authority checks. Date continuity, subject identity, model, window, and horizon are validated. | Forecast persistence, creation event, and recalculation attestation execute in the same DB transaction. | **SOURCE-REVIEWED** |
| `portfolio_evaluate` | Operator, reviewer, or auditor through inherited `Intelligence._scope`; company-bound. | Each decision's evidence is revalidated. Value/time contract, resource and dependency constraints, current context assessment, and any supplied strategic scenario's company, horizon eligibility, approval state, and objective provenance are checked. | Evaluation and snapshot publication run in one DB transaction. Allocation eligibility remains false unless the required policy approval and attention factors are present. | **SOURCE-REVIEWED** |
| `schedule_evaluate` | Operator, reviewer, or auditor through inherited `Intelligence._scope`; company-bound. | Each initiative's evidence is revalidated. The optional portfolio input must be eligible, same-company, same-context, and exactly reconciled to the initiative set and decision values/resources/evidence/dependencies. Policy approval is evaluated separately. | Search and snapshot persistence run inside one DB transaction. Scheduled items are marked ready for human approval, not automatically executed. | **SOURCE-REVIEWED** |
| `evidence_impact_review` | Reviewer only; `Reconciliation._scope` also requires company-bound audited storage at schema 9 or later. | The object must belong to the correction impact. A recorded recalculation must use current replacement evidence, a present and fingerprint-valid output of the right kind, an exact dependency edge, matching calculation scope, and a generation receipt after the latest request. | Review and idempotency journal receipts are written in one DB transaction. This handler records review; it does not itself create the replacement calculation. | **SOURCE-REVIEWED** |
| `workflow_event` | Role comes from the workflow transition registry; draft is operator-only and supersede is reviewer-only. | Exact payload fields and revision are enforced. Draft requires current company-scoped evidence and source authority. Recommend/approve/execution paths revalidate current decision evidence; signed execution evidence is separately bound to the decision when supplied or required by policy. | Public `DecisionWorkflow.apply` wraps `apply_event` in one DB transaction. Event IDs are idempotent only for the same request fingerprint. | **SOURCE-REVIEWED** |
| `management_enqueue` / `management_step` | Enqueue checks the action role from the management `STEPS` registry; worker step is auditor-only; `Management.apply` rechecks the action role. | Revision and action payload are checked. Current object dependencies are revalidated for the specified decision-bearing lifecycle actions; issue opening validates the analytical snapshot and its evidence/period/dimensions. | Enqueue persists the governed queue event transactionally. Auditor step processes the event inside a transaction and the handler uses a savepoint. External dispatch/outbox behavior remains action-specific. | **SOURCE-REVIEWED WITH ACTION-SPECIFIC GAPS** |

## Boundaries that remain open

1. This is not a complete review of every operation in the CLI schema or every
   action in the dynamic registries.
2. The 02E generator still correctly leaves CLI `authority`, `evidence_gate`,
   `transaction`, and `side_effect` fields unresolved unless separately
   classified. This manual document does not silently alter generated CSV/JSON
   snapshots.
3. Management actions need a per-action side-effect review, especially the
   dispatch/outbox and execution-result paths. The generic queue transaction
   does not prove an external side effect is completed or independently verified.
4. Dynamic route links prove how a route reaches a handler; they do not prove
   business-level evidence applicability, complete negative-case coverage, or
   operational deployment.
5. Full 02E closure still requires a current-source generated inventory and
   separately authorized evidence/test execution. No generator, `--check`,
   test, or CI was run for this review.

**Overall result: PARTIAL SOURCE REVIEW.** No acceptance or production-readiness
claim is made.
