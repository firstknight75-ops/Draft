"""Collect operational API entry points and transaction/call evidence from source."""
import ast
import csv
from pathlib import Path

REPORTS = Path(__file__).resolve().parent
SOURCE = Path.cwd() / "runtime/rc3/independent"
targets = {
    "governance_queue": "GovernanceQueue", "orchestration": "WorkflowInbox",
    "management": "Management", "detection": "Detection", "workflow": "DecisionWorkflow",
    "engine": "", "analytics": "Analytics", "intelligence": "Intelligence",
    "portfolio": "Portfolio", "scheduling": "Scheduling", "store": "Brain",
    "operations": "Cases", "forecast": "Forecasts", "model_governance": "ForecastGovernance",
    "reconciliation": "Reconciliation", "catalog": "Catalog", "quality": "Quality",
}
details = {
    "GovernanceQueue.enqueue": ("CLI management_enqueue", "STEPS actions; eligibility deferred to execution",
                               "role from STEPS", "governance_events/management_enqueue",
                               "event ID+digest; same request replays"),
    "GovernanceQueue.step": ("CLI management_step", "STEPS actions plus predecessor state",
                            "auditor; Management.apply rechecks actor", "savepoint; governance_events/management_step",
                            "dispatch OSError retry bounded to 3; terminal event not rerun"),
    "WorkflowInbox.enqueue": ("CLI workflow_enqueue", "workflow action payload",
                              "see inbox authorization", "workflow inbox event and journal",
                              "persisted event identifier and payload"),
    "WorkflowInbox.step": ("CLI workflow_step", "delegates to DecisionWorkflow.apply_event",
                           "auditor", "workflow inbox outcome and journal", "queue state and prior receipt"),
    "Detection.step": ("CLI detection_step", "eligible performance snapshot, pinned policy",
                       "auditor", "findings/candidates or DEAD receipt; detection_step audit",
                       "terminal event excluded from next step"),
    "DecisionWorkflow.apply": ("CLI workflow_event", "action-specific; see TRANSITIONS and draft/supersede",
                               "transition role and owner separation", "workflow/events and journal",
                               "event ID+digest; same request replays"),
    "Brain.recommend": ("CLI recommend", "eligible evidence and current active policy",
                        "operator", "new decision row and recommend audit",
                        "no request key; successful repetitions produce new IDs"),
    "Portfolio.evaluate": ("CLI portfolio_evaluate", "eligible evidence for each candidate",
                           "company-bound scoped actor", "snapshot and journal if new",
                           "content-addressed snapshot, revalidation on every call"),
    "Scheduling.evaluate": ("CLI schedule_evaluate", "eligible evidence for each initiative",
                            "company-bound scoped actor", "snapshot and journal if new",
                            "content-addressed snapshot, revalidation on every call"),
    "Reconciliation.review_impact": ("CLI evidence_impact_review", "request_recalculation / acknowledge / record_recalculation",
                                     "reviewer", "impact review and request journal events",
                                     "request ID+digest; matching receipt replays"),
}
receipt = {"GovernanceQueue.step": "test_02d_queued_approval_rechecks_after_conflict_and_replays_terminal_event",
           "GovernanceQueue.enqueue": "same queued approval test; terminal replay, not enqueue-time evidence screening",
           "Detection.step": "test_02a_risk_detection_blocks_affected_snapshot (historical, rerun)",
           "Portfolio.evaluate": "test_portfolio_conflict_commits_first",
           "Scheduling.evaluate": "test_scheduling_conflict_commits_first; test_scheduling_commits_before_conflict",
           "Brain.recommend": "test_recommend_successful_retry_creates_distinct_audited_decisions"}
rows = []
for module, wanted in targets.items():
    if not wanted:
        continue
    path = SOURCE / f"{module}.py"
    source = path.read_text()
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == wanted)
    for fn in node.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name.startswith("_"):
            continue
        name = f"{wanted}.{fn.name}"
        body = ast.get_source_segment(source, fn)
        caller, conditions, role, side, retries = details.get(name, (
            "See __main__.invoke or internal dispatch", "See action and guards in source",
            "See role/actor checks in source", "See SQL and event calls in source",
            "Contract unresolved in 02D"))
        rows.append(dict(entry_id=name, code=f"{path}:{fn.lineno}",
                         visibility="internal dispatch" if wanted == "Management" and fn.name != "read" else "public method",
                         caller=caller, actions_and_evidence=conditions, authorization=role,
                         transaction="opens transaction" if ".db.transaction()" in body else "caller-owned or direct read; inspect source",
                         persistent_and_audit_effects=side, retry_contract=retries,
                         evidence=receipt.get(name, "No new route-specific receipt"),
                         outstanding="Full action and evidence-state closure not established"))
with (REPORTS / "CONSUMER_ENTRY_POINT_MATRIX.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
print(f"{len(rows)} public-named methods in {len(targets)-1} selected source modules")
