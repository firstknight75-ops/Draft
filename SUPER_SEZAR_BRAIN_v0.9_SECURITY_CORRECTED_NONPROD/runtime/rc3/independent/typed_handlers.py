"""Typed event handlers backed by existing Brain engines and governed records."""
import json

from rc3.util import now_iso
from .data import stable
from .authority import require_authority
from .forecast import Forecasts
from .operations import Cases
from .reconciliation import Reconciliation
from .workflow import DecisionWorkflow


class TypedEventHandlers:
    """Execute typed events transactionally; never acknowledge an unperformed effect."""

    def __init__(self, brain):
        self.brain = brain

    def execute(self, conn, row, envelope):
        kind, payload, actor = row["event_type"], envelope["payload"], row["actor"]
        if kind == "ForecastRequested":
            result = Forecasts(self.brain)._create(
                conn, actor, payload["evidence_ids"], payload["window"], payload["horizon"],
                payload.get("model", "moving-average-daily/v1"),
                payload.get("kind", "demand_actual"))
            return {"event_id": row["event_id"], "event_type": kind,
                    "forecast_version": result["version"], "result": result}
        if kind == "CaseSubmitted":
            result = Cases(self.brain)._create(conn, actor, **payload)
            return {"event_id": row["event_id"], "event_type": kind, **result}
        if kind in ("PolicyConflictDetected", "EvidenceConflictDetected"):
            reconciliation = Reconciliation(self.brain)
            reconciliation._scope(actor, "operator", "reviewer", "auditor")
            conflict = reconciliation._read(conn, payload["conflict_id"])
            if conflict["state"] not in ("DETECTED", "UNDER_REVIEW"):
                raise ValueError("conflict is no longer open")
            return {"event_id": row["event_id"], "event_type": kind,
                    "conflict_id": conflict["conflict_id"], "state": conflict["state"],
                    "revision": conflict["revision"]}
        if kind == "DataRequired":
            for field in ("requirement_id", "entity_type", "entity_id", "evidence_kind"):
                value = payload[field]
                if not isinstance(value, str) or not value.strip() or len(value) > 128:
                    raise ValueError("invalid data requirement identifier")
            details = payload.get("details", {})
            if not isinstance(details, dict):
                raise ValueError("data requirement details must be an object")
            dependent_id = details.get("dependent_event_id")
            if dependent_id is not None and (
                    not isinstance(dependent_id, str) or not dependent_id.strip() or len(dependent_id) > 128):
                raise ValueError("invalid dependent event identifier")
            if dependent_id:
                if dependent_id == row["event_id"]:
                    raise ValueError("data requirement event cannot wait on itself")
                dependent = conn.execute(
                    "SELECT company,state FROM workflow_inbox WHERE event_id=?", (dependent_id,)).fetchone()
                if (dependent is None or dependent["company"] != row["company"]
                        or dependent["state"] not in ("QUEUED", "WAITING_FOR_EVIDENCE")):
                    raise ValueError("dependent event must be pending in the same company")
            conn.execute(
                "INSERT INTO data_requirements(requirement_id,company,entity_type,entity_id,evidence_kind,"
                "details,requested_by,requested_at,state) VALUES(?,?,?,?,?,?,?,?, 'OPEN')",
                (payload["requirement_id"], row["company"], payload["entity_type"],
                 payload["entity_id"], payload["evidence_kind"],
                 stable(details), actor, now_iso()))
            if dependent_id:
                conn.execute("UPDATE workflow_inbox SET state='WAITING_FOR_EVIDENCE',reason=? "
                             "WHERE event_id=?",
                             ("DATA_REQUIRED:" + payload["requirement_id"], dependent_id))
            self.brain.event(conn, actor, "data_required", payload["requirement_id"],
                             {"entity_type": payload["entity_type"], "entity_id": payload["entity_id"],
                              "evidence_kind": payload["evidence_kind"],
                              "dependent_event_id": dependent_id})
            return {"event_id": row["event_id"], "requirement_id": payload["requirement_id"],
                    "dependent_event_id": dependent_id, "state": "OPEN"}
        if kind == "DataArrived":
            requirement = conn.execute(
                "SELECT * FROM data_requirements WHERE requirement_id=? AND company=?",
                (payload["requirement_id"], row["company"])).fetchone()
            if requirement is None or requirement["state"] != "OPEN":
                raise ValueError("open company-scoped data requirement not found")
            evidence = self.brain.evidence(conn, payload["evidence_id"], payload["evidence_kind"])
            self.brain.check_company(evidence["data"]["company"])
            # A matching, current evidence record is not sufficient when the
            # deployment requires registered source authority.
            require_authority(self.brain, conn, evidence, payload["evidence_kind"])
            if requirement["evidence_kind"] != payload["evidence_kind"]:
                raise ValueError("arrived evidence kind does not satisfy requirement")
            identity_fields = {"product": "product", "customer": "customer",
                               "supplier": "supplier", "warehouse": "warehouse",
                               "region": "region", "representative": "representative"}
            identity_field = identity_fields.get(requirement["entity_type"])
            if identity_field is None or evidence["data"].get(identity_field) != requirement["entity_id"]:
                raise ValueError("arrived evidence does not match required entity")
            conn.execute("UPDATE data_requirements SET state='FULFILLED',evidence_id=? "
                         "WHERE requirement_id=? AND state='OPEN'",
                         (payload["evidence_id"], payload["requirement_id"]))
            waiting = conn.execute(
                "SELECT event_id,request,reason FROM workflow_inbox WHERE company=? "
                "AND state='WAITING_FOR_EVIDENCE'",
                (row["company"],)).fetchall()
            awakened = []
            for candidate in waiting:
                waiting_body = json.loads(candidate["request"])
                if (candidate["reason"] == "DATA_REQUIRED:" + payload["requirement_id"]
                        or waiting_body.get("payload", {}).get("requirement_id") == payload["requirement_id"]):
                    conn.execute("UPDATE workflow_inbox SET state='QUEUED',reason=NULL WHERE event_id=?",
                                 (candidate["event_id"],))
                    awakened.append(candidate["event_id"])
            return {"event_id": row["event_id"], "requirement_id": payload["requirement_id"],
                    "evidence_id": payload["evidence_id"], "state": "FULFILLED",
                    "awakened_event_ids": awakened}
        if kind == "ContextVersionChanged":
            entity_type = payload.get("entity_type") or ""
            entity_id = payload.get("entity_id") or ""
            published = conn.execute(
                "SELECT a.revision,a.snapshot_id,s.revision AS snapshot_revision "
                "FROM active_enterprise_context a JOIN enterprise_context_snapshots s "
                "ON s.company=a.company AND s.id=a.snapshot_id "
                "WHERE a.company=? AND a.dimension=? AND a.entity_type=? AND a.entity_id=?",
                (row["company"], payload["dimension"], entity_type, entity_id)).fetchone()
            if (published is None or published["revision"] != payload["revision"]
                    or published["snapshot_revision"] != payload["revision"]):
                raise ValueError("context version change must reference an actively published revision")
            revision_record = conn.execute(
                "SELECT 1 FROM context_revisions WHERE company=? AND dimension=? "
                "AND entity_type=? AND entity_id=? AND revision=? AND event_id=?",
                (row["company"], payload["dimension"], entity_type, entity_id,
                 payload["revision"], published["snapshot_id"])).fetchone()
            if revision_record is None:
                raise ValueError("active context revision has no publication history")
            publication = conn.execute(
                "SELECT action FROM enterprise_context_events WHERE company=? AND snapshot_id=? "
                "ORDER BY sequence DESC LIMIT 1",
                (row["company"], published["snapshot_id"])).fetchone()
            if publication is None or publication["action"] != "PUBLISHED":
                raise ValueError("active context snapshot is not in published state")
            # This event is notification-only: EnterpriseContext.publish owns the
            # immutable revision history and active pointer. Never synthesize either here.
            # Invalidate only queued work explicitly bound to this exact context entity.
            rows = conn.execute(
                "SELECT event_id,request FROM workflow_inbox WHERE company=? AND event_id!=? "
                "AND state IN ('QUEUED','WAITING_FOR_EVIDENCE','WAITING_FOR_DEPENDENCY')",
                (row["company"], row["event_id"])).fetchall()
            invalidated = []
            for candidate in rows:
                body = json.loads(candidate["request"])
                if (body.get("entity_type") == entity_type and body.get("entity_id") == entity_id
                        and body.get("entity_revision") != payload["revision"]):
                    conn.execute("UPDATE workflow_inbox SET state='WAITING_FOR_DEPENDENCY',"
                                 "reason='CONTEXT_REVISION_CHANGED' WHERE event_id=?",
                                 (candidate["event_id"],))
                    invalidated.append(candidate["event_id"])
            self.brain.event(conn, actor, "context_revision_changed", row["event_id"],
                             {"dimension": payload["dimension"], "revision": payload["revision"],
                              "invalidated": invalidated})
            return {"event_id": row["event_id"], "revision": payload["revision"],
                    "invalidated_event_ids": invalidated}
        if kind == "DependencyChanged":
            dependency_id = payload["dependency_id"]
            if payload["status"] not in ("COMPLETED", "FAILED", "CANCELLED"):
                raise ValueError("dependency target state must be terminal")
            dependent_id = payload.get("dependent_event_id")
            dependency = conn.execute(
                "SELECT company,state FROM workflow_inbox WHERE event_id=?", (dependency_id,)).fetchone()
            if dependency is None or dependency["company"] != row["company"]:
                raise ValueError("dependency must exist in the same company")
            if dependent_id:
                if dependent_id == row["event_id"]:
                    raise ValueError("dependency event cannot depend on itself")
                dependent = conn.execute(
                    "SELECT company,state,reason FROM workflow_inbox WHERE event_id=?",
                    (dependent_id,)).fetchone()
                if dependent is None or dependent["company"] != row["company"]:
                    raise ValueError("dependent event must exist in the same company")
                if (dependent["state"] not in ("QUEUED", "WAITING_FOR_DEPENDENCY")
                        or (dependent["state"] == "WAITING_FOR_DEPENDENCY"
                            and dependent["reason"] != "DEPENDENCY_NOT_SATISFIED")):
                    raise ValueError("dependent event must be pending before dependency changes")
                if dependent_id == dependency_id:
                    raise ValueError("dependency cycle")
                # Dependency edges and causal predecessor links are both
                # prerequisite relationships. Detect cycles across their union;
                # checking event_dependencies alone misses mixed-edge deadlocks.
                cycle = conn.execute(
                    "WITH RECURSIVE prerequisite_edges(event_id,prerequisite_id) AS ("
                    "SELECT event_id,dependency_id FROM event_dependencies WHERE company=? "
                    "UNION ALL SELECT event_id,predecessor_id FROM workflow_inbox "
                    "WHERE company=? AND predecessor_id IS NOT NULL), "
                    "reach(id) AS (SELECT prerequisite_id FROM prerequisite_edges WHERE event_id=? "
                    "UNION SELECT e.prerequisite_id FROM prerequisite_edges e "
                    "JOIN reach r ON e.event_id=r.id) "
                    "SELECT 1 FROM reach WHERE id=? LIMIT 1",
                    (row["company"], row["company"], dependency_id, dependent_id)).fetchone()
                if cycle:
                    raise ValueError("dependency cycle")
                conn.execute(
                    "INSERT INTO event_dependencies(event_id,dependency_id,company,required_state,created_at) "
                    "VALUES(?,?,?,?,?) ON CONFLICT(event_id,dependency_id) DO UPDATE SET "
                    "required_state=excluded.required_state",
                    (dependent_id, dependency_id, row["company"], payload["status"], now_iso()))
                invalid_reference = conn.execute(
                    "SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                    "ON dep.event_id=d.dependency_id WHERE d.event_id=? "
                    "AND (d.company!=? OR dep.event_id IS NULL OR dep.company!=d.company) LIMIT 1",
                    (dependent_id, row["company"])).fetchone()
                terminal_mismatch = conn.execute(
                    "SELECT 1 FROM event_dependencies d JOIN workflow_inbox dep "
                    "ON dep.event_id=d.dependency_id WHERE d.event_id=? AND d.company=? "
                    "AND dep.state IN ('COMPLETED','FAILED','CANCELLED') "
                    "AND dep.state!=d.required_state LIMIT 1",
                    (dependent_id, row["company"])).fetchone()
                unsatisfied = conn.execute(
                    "SELECT 1 FROM event_dependencies d LEFT JOIN workflow_inbox dep "
                    "ON dep.event_id=d.dependency_id WHERE d.event_id=? "
                    "AND (d.company!=? OR dep.event_id IS NULL OR dep.company!=d.company "
                    "OR dep.state!=d.required_state) LIMIT 1",
                    (dependent_id, row["company"])).fetchone()
                if invalid_reference:
                    conn.execute("UPDATE workflow_inbox SET state='BLOCKED',"
                                 "reason='DEPENDENCY_REFERENCE_INVALID' WHERE event_id=?",
                                 (dependent_id,))
                elif terminal_mismatch:
                    conn.execute("UPDATE workflow_inbox SET state='BLOCKED',"
                                 "reason='DEPENDENCY_TERMINAL_MISMATCH' WHERE event_id=?",
                                 (dependent_id,))
                elif unsatisfied:
                    conn.execute("UPDATE workflow_inbox SET state='WAITING_FOR_DEPENDENCY',"
                                 "reason='DEPENDENCY_NOT_SATISFIED' WHERE event_id=? "
                                 "AND state IN ('QUEUED','WAITING_FOR_DEPENDENCY')",
                                 (dependent_id,))
                else:
                    conn.execute("UPDATE workflow_inbox SET state='QUEUED',reason=NULL "
                                 "WHERE event_id=? AND state='WAITING_FOR_DEPENDENCY' "
                                 "AND reason='DEPENDENCY_NOT_SATISFIED'", (dependent_id,))
            return {"event_id": row["event_id"], "dependency_id": dependency_id,
                    "dependent_event_id": dependent_id, "dependency_state": dependency["state"]}
        if kind == "OutcomeRecorded":
            case = conn.execute("SELECT decision_id FROM management_cases WHERE id=?",
                                (payload["case_id"],)).fetchone()
            if case is None or case["decision_id"] != payload["decision_id"]:
                raise ValueError("outcome event decision does not match its case")
            result = Cases(self.brain)._change(conn, actor, payload["case_id"], "measure", payload["outcome_id"])
            return {"event_id": row["event_id"], "decision_id": payload["decision_id"], **result}
        if kind in ("DecisionDrafted", "DecisionEvaluated", "DecisionRecommended",
                    "DecisionApproved", "DecisionRejected", "DecisionExecuted",
                    "DecisionOutcomeMeasured", "DecisionSuperseded"):
            actions = {"DecisionDrafted": "draft", "DecisionEvaluated": "evaluate",
                       "DecisionRecommended": "recommend", "DecisionApproved": "approve",
                       "DecisionRejected": "reject", "DecisionExecuted": "record_execution",
                       "DecisionOutcomeMeasured": "evaluate_outcome",
                       "DecisionSuperseded": "supersede"}
            action = actions[kind]
            action_payload = ({"evidence_id": payload["evidence_id"], "kind": payload["kind"]}
                              if kind == "DecisionDrafted" else
                              {"execution_ref": payload["execution_ref"],
                               **({"execution_evidence_id": payload["execution_evidence_id"]}
                                  if "execution_evidence_id" in payload else {})}
                              if kind == "DecisionExecuted" else
                              {"case_id": payload["case_id"]} if kind == "DecisionOutcomeMeasured" else
                              {"replacement_id": payload["replacement_id"]} if kind == "DecisionSuperseded" else {})
            result = DecisionWorkflow(self.brain).apply_event(
                conn, actor, row["event_id"], payload["workflow_id"],
                payload["expected_revision"], action, action_payload)
            receipt = {"event_id": row["event_id"], "event_type": kind, "workflow": result}
            if kind == "DecisionRejected" and payload.get("reason"):
                receipt["rejection_reason"] = payload["reason"]
            return receipt
        raise ValueError("no typed event handler registered")
