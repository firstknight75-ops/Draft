"""Run the versioned independent Brain JSON command contract."""
import argparse
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import sqlite3
import sys

from .analytics import Analytics
from .market_intelligence import MarketIntelligence
from .authority import ingest_signed
from .catalog import Catalog
from .deployment import consume_mfa, mfa_counter, settings
from .engine import explain
from .explanation import build_explanation
from .confidence import Confidence
from .forecast import Forecasts
from .entitlement import authorize
from .operations import Cases, ingest_csv
from .store import Brain
from .trust import MappingCipher, TrustError, TrustWorkspace, https_transport

from .workflow import DecisionWorkflow
from .intelligence import Intelligence
from .portfolio import Portfolio
from .quality import Quality
from .interests import DecisionInterests
from .orchestration import WorkflowInbox
from .model_governance import ForecastGovernance
from .governance_queue import GovernanceQueue
from .execution_adapter import ExecutionOutbox
from .management import Management
from .execution_results import ExecutionResults
from .management_effectiveness import ManagementEffectiveness
from .audit_integrity import checkpoint
from .detection import Detection, operations_status
from .scheduling import Scheduling

from .reconciliation import Reconciliation
from .context import EnterpriseContext
from .conflict import ConflictEngine
from .governance import Governance
from .trust_boundary import read_private, verify_local
from .cli_contract import validate_request

CONTRACT = "brain.cli/v1"


def invoke(brain, actor, operation, data, *, _governed=False, mfa_verified=False, entitlement_check=None):
    governance = Governance(brain)
    if governance.protected(operation) and not _governed:
        raise PermissionError("sensitive operation requires governance_request and governance_execute")
    if operation == "governance_policy_create":
        return governance.policy_create(actor, **data)
    if operation == "governance_policy_submit":
        return governance.policy_submit(actor, **data)
    if operation == "governance_policy_approve":
        return governance.policy_approve(actor, **data)
    if operation == "governance_policy_read":
        return governance.policy_read(actor, **data)
    if operation == "governance_grant":
        return governance.grant(actor, **data)
    if operation == "governance_grant_approve":
        return governance.grant_approve(actor, **data)
    if operation == "governance_authorize":
        return governance.authorize(actor, data["operation"], data.get("input", {}), mfa_verified)
    if operation == "governance_request":
        return governance.request(actor, data["operation"], data.get("input", {}),
                                  data.get("correlation_id"), mfa_verified)
    if operation == "governance_approve":
        return governance.approve(actor, data["request_id"], data["reason"], mfa_verified)
    if operation == "governance_reject":
        return governance.reject(actor, data["request_id"], data["reason"], mfa_verified)
    if operation == "governance_execute":
        return governance.execute(
            actor, data["request_id"],
            lambda governed_operation, governed_input: invoke(
                brain, actor, validate_request({"contract": CONTRACT, "operation": governed_operation,
                                                "input": governed_input})["operation"],
                validate_request({"contract": CONTRACT, "operation": governed_operation,
                                  "input": governed_input})["input"], _governed=True,
                mfa_verified=mfa_verified, entitlement_check=entitlement_check),
            mfa_verified=mfa_verified,
            entitlement_check=lambda op, required: entitlement_check(op, required) if entitlement_check else None)
    if operation == "governance_revoke":
        target = data.get("target_type")
        if target == "request":
            return governance.revoke(actor, data["target_id"], data["reason"])
        if target == "policy":
            return governance.policy_revoke(actor, data["policy_id"], data["version"], data["reason"])
        if target == "grant":
            return governance.grant_revoke(actor, data["target_id"], data["reason"])
        raise ValueError("target_type must be request, policy or grant")
    if operation == "governance_audit_read":
        return governance.audit_read(actor, data.get("after_sequence", 0), data.get("limit", 100))
    intelligence = Intelligence(brain)
    operations = {
        "forecast_read": Forecasts(brain).read,
        "confidence_assess": Confidence(brain).assess,
        "performance_analyze": intelligence.performance,
        "strategic_evaluate": intelligence.evaluate,
        "policy_approve": intelligence.approve_policy,
        "conflict_evaluate": ConflictEngine(brain).evaluate,
        "strategic_explain": intelligence.explain,
        "portfolio_evaluate": Portfolio(brain).evaluate,
        "portfolio_explain": Portfolio(brain).explain,
        "portfolio_outcomes": Portfolio(brain).outcomes,
        "conflict_explain": ConflictEngine(brain).explain,
        "schedule_evaluate": Scheduling(brain).evaluate,
        "schedule_explain": Scheduling(brain).explain,
        "intelligence_snapshot": intelligence.read,
        "context_create": EnterpriseContext(brain).create,
        "context_approve": EnterpriseContext(brain).approve,
        "context_publish": EnterpriseContext(brain).publish,
        "context_read": EnterpriseContext(brain).get,
        "context_completeness_assess": EnterpriseContext(brain).assess_completeness,
        "context_mapping_create": EnterpriseContext(brain).create_mapping,
        "context_mapping_read": EnterpriseContext(brain).get_mapping,
        "quality_review": Quality(brain).review,
        "quality_measure": Quality(brain).measure,
        "quality_report": Quality(brain).report,
        "quality_review_decision": Quality(brain).review_decision,
        "quality_measure_decision": Quality(brain).measure_decision,
        "quality_report_decision": Quality(brain).report_decision,
        "interest_declare": DecisionInterests(brain).declare,
        "interest_read": DecisionInterests(brain).read,
        "workflow_enqueue": WorkflowInbox(brain).enqueue,
        "workflow_step": WorkflowInbox(brain).step,
        "event_submit": lambda actor, **data: (WorkflowInbox(brain).enqueue_typed(actor, data["envelope"]) if "envelope" in data else WorkflowInbox(brain).enqueue(actor, **data)),
        "event_process": WorkflowInbox(brain).step,
        "event_status": WorkflowInbox(brain).status,
        "event_retry": WorkflowInbox(brain).retry,
        "event_cancel": WorkflowInbox(brain).cancel,
        "event_replay": WorkflowInbox(brain).replay,
        "event_history": WorkflowInbox(brain).history,
        "pending_intelligence": WorkflowInbox(brain).pending,
        "event_worker_claim": WorkflowInbox(brain).worker_claim,
        "event_worker_process": WorkflowInbox(brain).worker_process,
        "event_worker_recover": WorkflowInbox(brain).worker_recover,
        "worker_claim": WorkflowInbox(brain).worker_claim,
        "worker_process": WorkflowInbox(brain).worker_process,
        "worker_recover": WorkflowInbox(brain).worker_recover,
        "context_revision": WorkflowInbox(brain).context_revision,
        "dependency_inspect": WorkflowInbox(brain).dependency_inspect,
        "forecast_model_propose": ForecastGovernance(brain).propose,
        "forecast_model_change": ForecastGovernance(brain).change,
        "forecast_operational": ForecastGovernance(brain).operational,
    }
    if operation.startswith("evidence_"):
        reconciliation = Reconciliation(brain)
        handler = {
            "evidence_conflicts": reconciliation.list,
            "evidence_conflict_read": reconciliation.read,
            "evidence_conflict_transition": reconciliation.transition,
            "evidence_precedence_policy": reconciliation.register_policy,
            "evidence_eligibility": reconciliation.inspect,
            "evidence_impacts": reconciliation.impacts,
            "evidence_impact_review": reconciliation.review_impact,
        }.get(operation)
        if handler:
            return handler(actor, **data)
    if operation == "management_enqueue":
        return GovernanceQueue(brain).enqueue(actor, **data)
    if operation == "management_step":
        return GovernanceQueue(brain).step(actor, **data)
    if operation == "management_read":
        return Management(brain).read(actor, **data)
    if operation == "execution_outbox_drain":
        return ExecutionOutbox(brain).drain(actor, **data)
    if operation == "execution_outbox_status":
        return ExecutionOutbox(brain).status(actor, **data)
    if operation == "execution_outbox_retry":
        return ExecutionOutbox(brain).retry_failed(actor, **data)
    if operation == "execution_result_report":
        return ExecutionResults(brain).report(actor, **data)
    if operation == "execution_result_verify":
        return ExecutionResults(brain).verify(actor, **data)
    if operation == "management_effectiveness":
        return ManagementEffectiveness(brain).evaluate(actor, **data)
    if operation == "management_effectiveness_read":
        return ManagementEffectiveness(brain).read(actor, **data)
    if operation == "management_effectiveness_replay":
        return ManagementEffectiveness(brain).replay(actor, **data)
    if operation == "management_period_compare":
        return ManagementEffectiveness(brain).compare(actor, **data)
    if operation == "management_accountability":
        report = ManagementEffectiveness(brain).read(actor, data["version"])
        dimension = data.get("dimension", "department")
        if dimension not in ("department", "owner"):
            raise ValueError("dimension must be department or owner")
        key = "accountability_by_" + dimension
        return {"version": report["id"], "dimension": dimension, "groups": report["result"][key],
                "period": report["result"]["period"], "limitations": report["result"]["limitations"]}
    if operation == "audit_checkpoint":
        return checkpoint(brain, actor, **data)
    if operation == "operations_status":
        return operations_status(brain, actor, **data)
    if operation.startswith("detection_"):
        detection = Detection(brain)
        handler = {"detection_configure": detection.configure, "detection_step": detection.step,
                   "detection_list": detection.list, "detection_review": detection.review}.get(operation)
        if handler is not None:
            return handler(actor, **data)
    if operation in operations:
        return operations[operation](actor, **data)
    if operation == "workflow_event":
        return DecisionWorkflow(brain).apply(actor, **data)
    if operation == "health":
        brain.require(actor, "operator", "reviewer", "auditor", "ai_operator")
        return {"schema": brain.db.one("PRAGMA user_version")[0], "database": brain.db.one("PRAGMA quick_check")[0],
                "mode": "NONPROD"}
    if operation == "ingest":
        return brain.ingest(actor, **data)
    if operation == "ingest_signed_csv":
        return ingest_signed(brain, actor, **data)
    if operation == "ingest_csv":
        return ingest_csv(brain, actor, **data)
    if operation == "case_create":
        return Cases(brain).create(actor, **data)
    if operation == "case_change":
        return Cases(brain).change(actor, **data)
    if operation == "case_summary":
        return Cases(brain).summary(actor, **data)
    if operation == "catalog_create":
        return Catalog(brain).create(actor, **data)
    if operation == "catalog_change":
        return Catalog(brain).change(actor, **data)
    if operation == "catalog_retrieve":
        return Catalog(brain).retrieve(actor, **data)
    if operation == "skill_promote":
        return Catalog(brain).promote_skill(actor, **data)
    if operation == "recommend":
        return brain.recommend(actor, **data)
    if operation == "replay":
        return brain.replay(actor, **data)
    if operation == "explain":
        trace = brain.explanation_trace(actor, **data)
        if trace.get("contract") == "DecisionRevision/v1":
            rendered = {**intelligence.explain(actor, trace["strategy_snapshot_id"]),
                        "issue_id": trace["issue_id"]}
        else:
            rendered = explain(trace)
            if "catalog" in trace:
                rendered["catalog"] = trace["catalog"]
        return build_explanation(trace, rendered, decision_id=data["decision_id"])
    if operation == "propose":
        return {"version": brain.propose(actor, **data)}
    if operation == "learning_proposal_read":
        return brain.proposal_read(actor, **data)
    if operation == "learning":
        return brain.change(actor, **data)
    if operation == "monitor":
        return brain.monitor(actor, **data)
    if operation == "backup":
        return {"name": brain.backup(actor, **data).name}
    if operation == "market_position":
        return MarketIntelligence(brain).market_position(actor, **data)
    if operation == "market_competitors":
        return MarketIntelligence(brain).market_competitors(actor, **data)
    if operation == "market_index":
        return MarketIntelligence(brain).market_index(actor, **data)
    if operation == "market_signals":
        return MarketIntelligence(brain).market_signals(actor, **data)
    if operation == "market_intelligence_read":
        return MarketIntelligence(brain).read(actor, **data)
    if operation == "market_trend":
        return Analytics(brain).market_trend(actor, **data)
    if operation == "compare":
        return Analytics(brain).compare(actor, **data)
    if operation == "forecast_create":
        return Forecasts(brain).create(actor, **data)
    if operation == "forecast_score":
        return Forecasts(brain).score(actor, **data)
    if operation == "scenarios":
        return Analytics(brain).scenarios(actor, **data)
    if operation == "trust":
        endpoint = os.environ.get("SEZAR_TRUST_ENDPOINT")
        transport = https_transport(endpoint, os.environ.get("SEZAR_TRUST_TOKEN")) if endpoint else None
        key_file = os.environ.get("SEZAR_TRUST_MAPPING_KEY_FILE")
        cipher = None
        if key_file:
            path = Path(key_file)
            Brain._private(path, directory=False)
            cipher = MappingCipher(read_private(path, max_bytes=64))
        elif endpoint:
            raise TrustError("external Trust requires an encryption key for the local identity map")
        return TrustWorkspace(brain, transport, cipher).request(actor, **data)
    raise ValueError("unknown operation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--require-license", action="store_true")
    parser.add_argument("--require-closed-case", action="store_true")
    args = parser.parse_args()
    brain = None
    request = None
    try:
        Brain._private(args.directory, directory=True)
        config = args.directory / "principals.json"
        Brain._private(config, directory=False)
        principals = json.loads(read_private(config, max_bytes=262144).decode("utf-8"))
        principal = principals.get(args.actor)
        token = os.environ.get("SEZAR_BRAIN_TOKEN", "")
        if not principal or len(token) < 32 or not hmac.compare_digest(
            principal["token_sha256"], sha256(token.encode()).hexdigest()
        ):
            raise PermissionError("authentication failed")
        deployment = settings(args.directory, Brain._private)
        company = deployment.get("company")
        if not isinstance(company, str) or not company.strip():
            raise PermissionError("service deployment must prove a company scope")
        if principal.get("company") != company:
            raise PermissionError("principal is not scoped to this deployment company")
        request = validate_request(json.load(sys.stdin))
        if not request["operation"].startswith("governance_"):
            authorize(args.directory, request["operation"], args.require_license, Brain._private)
        counter = None
        if deployment.get("require_mfa"):
            mfa_key = args.directory / "mfa_storage_key"
            Brain._private(mfa_key, directory=False)
            counter = mfa_counter(args.directory, args.actor, os.environ.get("SEZAR_BRAIN_TOTP"),
                                  Brain._private, MappingCipher(mfa_key.read_bytes()))
        brain = Brain(args.directory, {name: entry["role"] for name, entry in principals.items()},
                      initialize=args.initialize and principal["role"] == "auditor",
                      require_closed_case=args.require_closed_case, company=company,
                      skill_key_sha256=deployment.get("skill_key_sha256"),
                      require_signed_evidence=deployment.get("require_signed_evidence", False),
                      require_enterprise_context=deployment.get("require_enterprise_context", False),
                      require_interest_declaration=deployment.get("require_interest_declaration", False))
        brain.require_mfa = deployment.get("require_mfa", False)
        verify_local(brain)
        if counter is not None:
            consume_mfa(brain, args.actor, counter)
        payload = invoke(
            brain, args.actor, request["operation"], request.get("input", {}),
            mfa_verified=counter is not None,
            entitlement_check=lambda op, required: authorize(
                args.directory, op, args.require_license or required, Brain._private))
        print(json.dumps({"contract": CONTRACT, "ok": True, "result": payload}, ensure_ascii=False))
        return 0
    except (ValueError, PermissionError, OSError, KeyError, TypeError, AttributeError,
            TrustError, sqlite3.Error, ImportError) as exc:
        if brain is not None and request is not None:
            Governance(brain).record_denial(args.actor, request.get("operation", "unknown"),
                                            request.get("input", {}), type(exc).__name__)
        print(json.dumps({"contract": CONTRACT, "ok": False, "error": type(exc).__name__}))
        return 1
    finally:
        if brain is not None:
            brain.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
