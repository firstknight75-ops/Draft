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
