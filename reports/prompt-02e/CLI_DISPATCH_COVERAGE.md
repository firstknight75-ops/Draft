# CLI Dispatch Coverage — brain.cli/v1

**Scope:** static reconciliation of the 103 operation names declared in
`contracts/brain.cli.v1.schema.json` against the dispatch code in
`runtime/rc3/independent/__main__.py`.

**Result:** 103/103 declared operations have an identified dispatch target in the current source. This is dispatch-surface coverage only; it does not prove handler authorization, evidence applicability, transaction behavior, side effects, negative-case behavior, or runtime success.

| Public operation | Current dispatch target | Dispatch classification |
|---|---|---|
| `evidence_conflicts` | Reconciliation.list | DISPATCH TARGET IDENTIFIED |
| `evidence_conflict_read` | Reconciliation.read | DISPATCH TARGET IDENTIFIED |
| `evidence_conflict_transition` | Reconciliation.transition | DISPATCH TARGET IDENTIFIED |
| `evidence_precedence_policy` | Reconciliation.register_policy | DISPATCH TARGET IDENTIFIED |
| `evidence_eligibility` | Reconciliation.inspect | DISPATCH TARGET IDENTIFIED |
| `evidence_impacts` | Reconciliation.impacts | DISPATCH TARGET IDENTIFIED |
| `evidence_impact_review` | Reconciliation.review_impact | DISPATCH TARGET IDENTIFIED |
| `forecast_read` | Forecasts(brain).read | DISPATCH TARGET IDENTIFIED |
| `health` | direct branch | DISPATCH TARGET IDENTIFIED |
| `ingest` | direct branch | DISPATCH TARGET IDENTIFIED |
| `recommend` | direct branch | DISPATCH TARGET IDENTIFIED |
| `explain` | direct branch | DISPATCH TARGET IDENTIFIED |
| `replay` | direct branch | DISPATCH TARGET IDENTIFIED |
| `propose` | direct branch | DISPATCH TARGET IDENTIFIED |
| `learning_proposal_read` | direct branch | DISPATCH TARGET IDENTIFIED |
| `learning` | direct branch | DISPATCH TARGET IDENTIFIED |
| `monitor` | direct branch | DISPATCH TARGET IDENTIFIED |
| `compare` | direct branch | DISPATCH TARGET IDENTIFIED |
| `scenarios` | direct branch | DISPATCH TARGET IDENTIFIED |
| `backup` | direct branch | DISPATCH TARGET IDENTIFIED |
| `trust` | direct branch | DISPATCH TARGET IDENTIFIED |
| `ingest_csv` | direct branch | DISPATCH TARGET IDENTIFIED |
| `case_create` | direct branch | DISPATCH TARGET IDENTIFIED |
| `case_change` | direct branch | DISPATCH TARGET IDENTIFIED |
| `case_summary` | direct branch | DISPATCH TARGET IDENTIFIED |
| `market_trend` | direct branch | DISPATCH TARGET IDENTIFIED |
| `forecast_create` | direct branch | DISPATCH TARGET IDENTIFIED |
| `forecast_score` | direct branch | DISPATCH TARGET IDENTIFIED |
| `catalog_create` | direct branch | DISPATCH TARGET IDENTIFIED |
| `catalog_change` | direct branch | DISPATCH TARGET IDENTIFIED |
| `catalog_retrieve` | direct branch | DISPATCH TARGET IDENTIFIED |
| `skill_promote` | direct branch | DISPATCH TARGET IDENTIFIED |
| `ingest_signed_csv` | direct branch | DISPATCH TARGET IDENTIFIED |
| `workflow_event` | direct branch | DISPATCH TARGET IDENTIFIED |
| `performance_analyze` | intelligence.performance | DISPATCH TARGET IDENTIFIED |
| `strategic_evaluate` | intelligence.evaluate | DISPATCH TARGET IDENTIFIED |
| `policy_approve` | intelligence.approve_policy | DISPATCH TARGET IDENTIFIED |
| `conflict_evaluate` | ConflictEngine(brain).evaluate | DISPATCH TARGET IDENTIFIED |
| `portfolio_evaluate` | Portfolio(brain).evaluate | DISPATCH TARGET IDENTIFIED |
| `portfolio_explain` | Portfolio(brain).explain | DISPATCH TARGET IDENTIFIED |
| `conflict_explain` | ConflictEngine(brain).explain | DISPATCH TARGET IDENTIFIED |
| `intelligence_snapshot` | intelligence.read | DISPATCH TARGET IDENTIFIED |
| `quality_review` | Quality(brain).review | DISPATCH TARGET IDENTIFIED |
| `quality_measure` | Quality(brain).measure | DISPATCH TARGET IDENTIFIED |
| `quality_report` | Quality(brain).report | DISPATCH TARGET IDENTIFIED |
| `quality_review_decision` | Quality(brain).review_decision | DISPATCH TARGET IDENTIFIED |
| `quality_measure_decision` | Quality(brain).measure_decision | DISPATCH TARGET IDENTIFIED |
| `quality_report_decision` | Quality(brain).report_decision | DISPATCH TARGET IDENTIFIED |
| `workflow_enqueue` | WorkflowInbox(brain).enqueue | DISPATCH TARGET IDENTIFIED |
| `workflow_step` | WorkflowInbox(brain).step | DISPATCH TARGET IDENTIFIED |
| `event_submit` | WorkflowInbox.enqueue_typed (envelope) / enqueue (legacy payload) | DISPATCH TARGET IDENTIFIED |
| `event_process` | WorkflowInbox(brain).step | DISPATCH TARGET IDENTIFIED |
| `event_worker_claim` | WorkflowInbox(brain).worker_claim | DISPATCH TARGET IDENTIFIED |
| `event_worker_process` | WorkflowInbox(brain).worker_process | DISPATCH TARGET IDENTIFIED |
| `event_worker_recover` | WorkflowInbox(brain).worker_recover | DISPATCH TARGET IDENTIFIED |
| `worker_claim` | WorkflowInbox(brain).worker_claim | DISPATCH TARGET IDENTIFIED |
| `worker_process` | WorkflowInbox(brain).worker_process | DISPATCH TARGET IDENTIFIED |
| `worker_recover` | WorkflowInbox(brain).worker_recover | DISPATCH TARGET IDENTIFIED |
| `context_revision` | WorkflowInbox(brain).context_revision | DISPATCH TARGET IDENTIFIED |
| `dependency_inspect` | WorkflowInbox(brain).dependency_inspect | DISPATCH TARGET IDENTIFIED |
| `event_status` | WorkflowInbox(brain).status | DISPATCH TARGET IDENTIFIED |
| `event_retry` | WorkflowInbox(brain).retry | DISPATCH TARGET IDENTIFIED |
| `event_cancel` | WorkflowInbox(brain).cancel | DISPATCH TARGET IDENTIFIED |
| `event_replay` | WorkflowInbox(brain).replay | DISPATCH TARGET IDENTIFIED |
| `event_history` | WorkflowInbox(brain).history | DISPATCH TARGET IDENTIFIED |
| `pending_intelligence` | WorkflowInbox(brain).pending | DISPATCH TARGET IDENTIFIED |
| `forecast_model_propose` | ForecastGovernance(brain).propose | DISPATCH TARGET IDENTIFIED |
| `forecast_model_change` | ForecastGovernance(brain).change | DISPATCH TARGET IDENTIFIED |
| `forecast_operational` | ForecastGovernance(brain).operational | DISPATCH TARGET IDENTIFIED |
| `strategic_explain` | intelligence.explain | DISPATCH TARGET IDENTIFIED |
| `management_enqueue` | direct branch | DISPATCH TARGET IDENTIFIED |
| `management_step` | direct branch | DISPATCH TARGET IDENTIFIED |
| `management_read` | direct branch | DISPATCH TARGET IDENTIFIED |
| `audit_checkpoint` | direct branch | DISPATCH TARGET IDENTIFIED |
| `operations_status` | direct branch | DISPATCH TARGET IDENTIFIED |
| `detection_configure` | Detection.configure | DISPATCH TARGET IDENTIFIED |
| `detection_step` | Detection.step | DISPATCH TARGET IDENTIFIED |
| `detection_review` | Detection.review | DISPATCH TARGET IDENTIFIED |
| `detection_list` | Detection.list | DISPATCH TARGET IDENTIFIED |
| `schedule_evaluate` | Scheduling(brain).evaluate | DISPATCH TARGET IDENTIFIED |
| `schedule_explain` | Scheduling(brain).explain | DISPATCH TARGET IDENTIFIED |
| `management_effectiveness` | direct branch | DISPATCH TARGET IDENTIFIED |
| `management_effectiveness_read` | direct branch | DISPATCH TARGET IDENTIFIED |
| `management_effectiveness_replay` | direct branch | DISPATCH TARGET IDENTIFIED |
| `management_period_compare` | direct branch | DISPATCH TARGET IDENTIFIED |
| `management_accountability` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_policy_create` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_policy_submit` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_policy_approve` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_policy_read` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_grant` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_grant_approve` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_authorize` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_request` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_approve` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_reject` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_execute` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_revoke` | direct branch | DISPATCH TARGET IDENTIFIED |
| `governance_audit_read` | direct branch | DISPATCH TARGET IDENTIFIED |
| `confidence_assess` | Confidence(brain).assess | DISPATCH TARGET IDENTIFIED |
| `execution_outbox_drain` | ExecutionOutbox(brain).drain | DISPATCH TARGET IDENTIFIED |
| `execution_outbox_status` | ExecutionOutbox(brain).status | DISPATCH TARGET IDENTIFIED |
| `execution_outbox_retry` | ExecutionOutbox(brain).retry_failed | DISPATCH TARGET IDENTIFIED |

## Interpretation and limits

- Direct operation branches, the generic `operations` map, the
  `evidence_*` prefix map, and the `detection_*` prefix map are distinct
  dispatch mechanisms and must all be inspected.
- `event_submit` is a lambda route that chooses typed-envelope submission or
  the legacy enqueue form. A scan limited to direct equality branches and
  ordinary dictionary values will incorrectly report it as missing.
- A dispatch target is not a handler-level PASS. The handler still needs a
  separate review of role checks, company scope, evidence/source authority,
  input contract, idempotency, transaction boundary and side effects.
- `event_history`, `event_status`, `event_retry`, `event_cancel`,
  `event_replay`, worker operations and pending-intelligence reads are
  distinct public operations even where they share one WorkflowInbox class.
- This document was extended for the three schema-19 execution outbox operations. Their dispatch targets are identified; this does not prove their recovery semantics or consumer-side deduplication. No route generator, test,
  `--check`, or CI command was run.

## Remaining work

1. Complete handler-level semantic classification for all declared routes,
   not just dispatch target identification.
2. Review dynamic registry routes separately from the static CLI operation set.
3. Regenerate current-source evidence artifacts only after explicit execution
   authorization, then reconcile every unresolved field against source.
4. Obtain separately authorized test and negative-case execution before
   acceptance.

No declared operation was left without a dispatch target by this static reconciliation.

