"""Deterministic, company-scoped management effectiveness snapshots.

This service composes the existing governed case and general-management artifacts.
It does not infer execution from approval or causality from temporal association.
"""
from datetime import date
from decimal import Decimal, localcontext
import json

from rc3.util import now_iso
from .data import fingerprint, stable
from .management import Management
from .measurement import validate_evidence
from .engine import DECISIONS, decision_kind
from .operations import Cases


ROLES = ("reviewer", "auditor")
TERMINAL = {"CLOSED", "REJECTED", "LEARNING_ACTIVE", "LEARNING_ROLLED_BACK"}
MIN_CLASSIFICATION_SAMPLE = 5


class ManagementEffectiveness:
    def __init__(self, brain):
        self.brain = brain

    @staticmethod
    def _day(value):
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("expected ISO calendar date")
        return value

    def _scope(self, actor, company):
        self.brain.require(actor, *ROLES)
        if not isinstance(company, str) or not company.strip():
            raise ValueError("company is required")
        if self.brain.company is None:
            raise PermissionError("management effectiveness requires a company-bound deployment")
        self.brain.check_company(company)

    @staticmethod
    def _case_history(history, as_of):
        """Reconstruct case lifecycle from dated journal rows only."""
        ordered = sorted((dict(event) for event in history),
                         key=lambda event: (event["recorded_at"], event.get("sequence", 0)))
        visible = [event for event in ordered if event["recorded_at"][:10] <= as_of]
        future = [event for event in ordered if event["recorded_at"][:10] > as_of]
        state_map = {"case_assign": "ASSIGNED", "case_approve": "APPROVED",
                     "case_reject": "REJECTED", "case_measure": "MEASURED",
                     "case_close": "CLOSED"}
        known = [event for event in visible if event["action"] in state_map]
        first = next((event for event in ordered if event["action"] in state_map), None)
        assigned_event = next((event for event in visible if event["action"] == "case_assign"), None)
        approved = any(event["action"] == "case_approve" for event in visible)
        measured_events = [event for event in visible if event["action"] == "case_measure"]
        completed_event = next((event for event in reversed(known)
                                if event["action"] == "case_close"), None)
        if known:
            state = state_map[known[-1]["action"]]
            complete = first is not None and first["action"] == "case_assign"
        elif first and first["action"] == "case_assign":
            state, complete = "NOT_YET_OCCURRED", True
        elif first:
            state, complete = "UNKNOWN_HISTORY", False
        else:
            state, complete = "UNKNOWN_HISTORY", False
        if known and not complete:
            state = "HISTORY_INCOMPLETE"
        measured = measured_events[-1] if measured_events else None
        try:
            measured_details = json.loads(measured.get("details", "{}")) if measured else {}
        except (TypeError, ValueError):
            measured_details = {}
            complete = False
            state = "HISTORY_INCOMPLETE"
        return {
            "state": state, "complete": complete,
            "assigned": assigned_event is not None, "approved": approved,
            "assigned_at": assigned_event["recorded_at"] if assigned_event else None,
            "completed_at": completed_event["recorded_at"] if completed_event else None,
            "measurement_event": measured,
            "outcome_id": measured_details.get("outcome_id") if measured else None,
            "has_future_events": bool(future),
        }

    @staticmethod
    def _latest_event_at_cutoff(events, as_of):
        eligible = [dict(event) for event in events if event["recorded_at"][:10] <= as_of]
        return max(eligible, key=lambda event: (event["recorded_at"], event.get("sequence", 0)),
                   default=None)

    @staticmethod
    def _artifact_event_map(events, as_of):
        mapped = {}
        for event in events:
            if event["recorded_at"][:10] > as_of:
                continue
            try:
                details = json.loads(event["details"])
            except (TypeError, ValueError):
                continue
            artifact_id = details.get("artifact")
            if artifact_id:
                mapped.setdefault(artifact_id, []).append(dict(event))
        return mapped

    def _capture(self, conn, company, start, end, as_of, department, owner):
        cases, issues = [], []
        case_rows = conn.execute(
            "SELECT c.*,d.trace,d.checksum FROM management_cases c "
            "JOIN decisions d ON d.id=c.decision_id "
            "WHERE json_extract(d.trace,'$.evidence.data.company')=? "
            "AND c.due_day BETWEEN ? AND ? ORDER BY c.id",
            (company, start, end)).fetchall()
        case_service = Cases(self.brain)
        for row in case_rows:
            item = dict(row)
            trace = json.loads(item["trace"])
            if fingerprint(trace) != item["checksum"]:
                raise ValueError("decision trace integrity failure in management report")
            history = conn.execute(
                "SELECT sequence,action,reference,details,recorded_at FROM journal "
                "WHERE reference=? AND action IN "
                "('case_assign','case_approve','case_reject','case_measure','case_close') "
                "ORDER BY recorded_at,sequence", (item["id"],)).fetchall()
            reconstructed = self._case_history(history, as_of)
            if department and item["department"] != department:
                continue
            if owner and item["owner"] != owner:
                continue

            workflow = conn.execute(
                "SELECT id FROM decision_workflows WHERE decision_id=?",
                (item["decision_id"],)).fetchone()
            executed_event = None
            if workflow:
                # Apply the cutoff in SQL before selecting the latest qualifying receipt.
                execution_history = conn.execute(
                    "SELECT sequence,recorded_at FROM journal "
                    "WHERE action='workflow_record_execution' AND reference=? "
                    "ORDER BY sequence", (workflow["id"],)).fetchall()
                executed_event = self._latest_event_at_cutoff(execution_history, as_of)
            executed_at = executed_event["recorded_at"] if executed_event else None

            outcome_id = reconstructed["outcome_id"]
            outcome = outcome_error = None
            outcome_lineage = {}
            measurement_event = reconstructed["measurement_event"]
            if outcome_id and measurement_event:
                try:
                    outcome = case_service._outcome(conn, item, outcome_id, verify_authority=True)
                    if outcome["day"] > as_of:
                        outcome = None
                    else:
                        evidence_kind = DECISIONS[decision_kind(trace)][3]
                        source_record = self.brain.evidence(
                            conn, outcome_id, evidence_kind, historical=True)
                        outcome_lineage[outcome_id] = source_record.get("lineage")
                except (ValueError, PermissionError, KeyError, TypeError) as exc:
                    outcome_error = type(exc).__name__
                    outcome = None

            cases.append({
                "id": item["id"], "decision_id": item["decision_id"], "owner": item["owner"],
                "department": item["department"], "due_day": item["due_day"], "target": item["target"],
                "objective": item["objective"], "state": reconstructed["state"],
                "state_at_cutoff": reconstructed["state"],
                "state_history_complete": reconstructed["complete"],
                "assigned": reconstructed["assigned"], "approved": reconstructed["approved"],
                "outcome_id": outcome_id, "outcome": outcome, "outcome_error": outcome_error,
                "outcome_lineage": outcome_lineage, "executed_at": executed_at,
                "assigned_at": reconstructed["assigned_at"], "completed_at": reconstructed["completed_at"],
                "unit": outcome.get("unit") if outcome else None,
                "metric": outcome.get("metric", "decision_target") if outcome else None,
            })

        manager = Management(self.brain)
        issue_rows = conn.execute(
            "SELECT * FROM management_issues WHERE company=? ORDER BY id", (company,)).fetchall()
        for row in issue_rows:
            body = json.loads(row["body"])
            if (fingerprint(body) != row["body_hash"] or body.get("company") != company
                    or body.get("snapshot_id") != row["snapshot_id"]):
                raise ValueError("management issue integrity failure in management report")
            if body["end"] < start or body["start"] > end:
                continue

            journal_events = [dict(event) for event in conn.execute(
                "SELECT sequence,action,reference,details,recorded_at FROM journal "
                "WHERE reference=? AND action LIKE 'management_%' ORDER BY recorded_at,sequence",
                (row["id"],)).fetchall()]
            visible_events = [event for event in journal_events
                              if event["recorded_at"][:10] <= as_of]
            open_events = [event for event in journal_events if event["action"] == "management_open"]
            if open_events and open_events[0]["recorded_at"][:10] > as_of:
                continue
            if not open_events:
                historical_state = "UNKNOWN_HISTORY"
            else:
                historical_state = "OPEN"
                for event in visible_events:
                    try:
                        details = json.loads(event["details"])
                    except (TypeError, ValueError):
                        continue
                    if details.get("stage"):
                        historical_state = details["stage"]

            artifact_events = self._artifact_event_map(journal_events, as_of)
            artifact_rows = conn.execute(
                "SELECT a.id FROM general_artifacts a JOIN general_artifact_sequence s ON s.artifact_id=a.id "
                "WHERE a.issue_id=? ORDER BY s.sequence", (row["id"],)).fetchall()
            eligible = []
            action_by_kind = {
                "Approval/v1": {"management_approve"},
                "ResponsibilityAssignment/v1": {"management_assign"},
                "ExecutionRequest/v1": {"management_request"},
                "ExecutionReceipt/v1": {"management_acknowledge", "management_claim",
                                         "management_corroborate"},
                "OutcomeMeasurement/v1": {"management_measure"},
                "DecisionRejection/v1": {"management_reject"},
            }
            for artifact_row in artifact_rows:
                artifact = manager.artifact(conn, artifact_row["id"])
                events = [event for event in artifact_events.get(artifact["id"], [])
                          if event["action"] in action_by_kind.get(artifact["kind"], set())]
                if not events:
                    continue
                event = events[-1]
                artifact_body = artifact["body"]
                # Artifact-specific timestamps are an additional eligibility check;
                # event time remains the authoritative record of when it entered the journal.
                timestamp = None
                if artifact["kind"] == "Approval/v1":
                    timestamp = artifact_body.get("approved_at")
                elif artifact["kind"] == "ExecutionReceipt/v1":
                    timestamp = (artifact_body.get("receipt") or {}).get("occurred_at")
                elif artifact["kind"] == "OutcomeMeasurement/v1":
                    timestamp = artifact_body.get("observed_on")
                if timestamp and timestamp[:10] > as_of:
                    continue
                eligible.append((event["sequence"], artifact))
            eligible.sort(key=lambda pair: pair[0])
            by_kind = {}
            for _, artifact in eligible:
                by_kind[artifact["kind"]] = artifact

            dimensions = body.get("dimensions", {})
            dept = dimensions.get("department", "UNSPECIFIED")
            assignment = by_kind.get("ResponsibilityAssignment/v1", {}).get("body")
            if department and dept != department:
                continue
            if owner and (not assignment or assignment.get("owner") != owner):
                continue

            decision = None
            if row["decision_id"]:
                decision_row = conn.execute(
                    "SELECT trace,checksum FROM decisions WHERE id=?", (row["decision_id"],)).fetchone()
                if decision_row:
                    decision = json.loads(decision_row["trace"])
                    if fingerprint(decision) != decision_row["checksum"]:
                        raise ValueError("management decision integrity failure")

            receipt_artifact = by_kind.get("ExecutionReceipt/v1")
            # Acknowledgement and claim are not independent proof of execution.
            corroborated = (receipt_artifact and
                            receipt_artifact["body"].get("status") ==
                            "INDEPENDENT_SIGNED_CORROBORATION" and
                            receipt_artifact["body"].get("receipt", {}).get("phase") == "corroboration")
            executed_at = (receipt_artifact["body"].get("receipt", {}).get("occurred_at")
                           if corroborated else None)

            outcome_artifact = by_kind.get("OutcomeMeasurement/v1")
            outcome = outcome_artifact["body"] if outcome_artifact else None
            outcome_error, outcome_lineage = None, {}
            if outcome:
                measured_on = outcome.get("observed_on")
                if not measured_on or measured_on > as_of:
                    outcome = None
                else:
                    try:
                        validate_evidence(self.brain, conn, outcome)
                        evidence_kind = outcome.get("evidence_kind", "business_actual")
                        evidence_ids = outcome.get("evidence_ids") or [outcome["evidence_id"]]
                        for evidence_id in evidence_ids:
                            source_record = self.brain.evidence(
                                conn, evidence_id, evidence_kind, historical=True)
                            outcome_lineage[evidence_id] = source_record.get("lineage")
                    except (ValueError, PermissionError, KeyError, TypeError) as exc:
                        outcome = None
                        outcome_error = type(exc).__name__

            due = assignment.get("deadline")[:10] if assignment and assignment.get("deadline") else None
            approval = by_kind.get("Approval/v1")
            issues.append({
                "id": row["id"], "decision_id": row["decision_id"], "department": dept,
                "owner": assignment.get("owner") if assignment else None, "due_day": due,
                "state": historical_state, "assigned": assignment is not None,
                "approved": approval is not None, "executed": bool(corroborated),
                "executed_at": executed_at, "assigned_at": (
                    next((event["recorded_at"] for event in visible_events
                          if event["action"] == "management_assign"), None)),
                "completed_at": None, "outcome": outcome,
                "outcome_id": outcome_artifact["id"] if outcome_artifact else None,
                "outcome_error": outcome_error, "outcome_lineage": outcome_lineage,
                "objective": (decision or {}).get("measurement", {}).get("objective"),
                "target": (decision or {}).get("measurement", {}).get("target"),
                "unit": (decision or {}).get("measurement", {}).get("unit"),
                "metric": (decision or {}).get("measurement", {}).get("metric"),
                "classification": body.get("classification"),
                "evidence_ids": sorted(set(body.get("evidence_ids", []) +
                    (outcome.get("evidence_ids", []) if outcome else []))),
                "causality": "not established",
            })
        return {"cases": cases, "issues": issues}

    @staticmethod
    def _compute(inputs):
        start, end, as_of = inputs["period_start"], inputs["period_end"], inputs["as_of"]
        rows = []
        def assert_not_future(value, label):
            if value and value[:10] > as_of:
                raise ValueError(f"future {label} is not eligible in a historical management snapshot")
        for item in inputs["captured"]["cases"]:
            for field in ("assigned_at", "executed_at", "completed_at"):
                assert_not_future(item.get(field), field)
            if item.get("outcome"):
                assert_not_future(item["outcome"].get("day"), "outcome observation")
            state = item.get("state_at_cutoff", item.get("state", "UNKNOWN_HISTORY"))
            measured = item["outcome"] is not None
            outcome = item["outcome"] or {}
            achieved = None
            actual_value = target_value = absolute_variance = relative_variance = None
            relative_variance_reason = None
            if measured:
                actual, expected = Decimal(outcome["actual"]), Decimal(outcome["expected"])
                achieved = actual >= expected if item["objective"] == "MINIMUM" else actual <= expected
                actual_value, target_value = str(actual), str(expected)
                absolute_variance = str(actual - expected)
                relative_variance = (str(((actual - expected) / expected * 100).quantize(Decimal("0.01")))
                                     if expected != 0 else None)
                if expected == 0:
                    relative_variance_reason = "ZERO_TARGET"
            rows.append({
                "id": item["id"], "source": "management_case", "department": item["department"],
                "owner": item["owner"], "state": state,
                "assigned": bool(item.get("assigned", False)),
                "state_history_complete": item.get("state_history_complete", False),
                "approved": bool(item.get("approved", False)),
                "executed": item.get("executed_at") is not None,
                "measured": measured, "achieved": achieved,
                "actual_value": actual_value, "target_value": target_value,
                "absolute_variance": absolute_variance, "relative_variance_percent": relative_variance,
                "relative_variance_reason": relative_variance_reason,
                "overdue": bool(item["due_day"] < as_of and
                    (not item.get("executed_at") or item["executed_at"][:10] > item["due_day"])),
                "due_day": item["due_day"], "target": item["target"], "unit": item["unit"],
                "objective": item["objective"], "metric": item["metric"],
                "evidence_ids": [item["outcome_id"]] if measured else [],
                "evidence_lineage": item.get("outcome_lineage", {}),
                "external_factors": [], "uncertainty": "NOT_RECORDED",
                "reason": item["outcome_error"] or ("OUTCOME_NOT_RECORDED" if not measured else None),
                "decision_id": item["decision_id"], "causality": "not established",
                "executed_at": item.get("executed_at"), "assigned_at": item["assigned_at"],
                "completed_at": item["completed_at"],
            })
        for item in inputs["captured"]["issues"]:
            for field in ("assigned_at", "executed_at", "completed_at"):
                assert_not_future(item.get(field), field)
            outcome = item["outcome"] or {}
            if outcome:
                assert_not_future(outcome.get("observed_on"), "outcome observation")
            measured = bool(outcome)
            achieved = None
            reason = item.get("outcome_error")
            actual_value = target_value = absolute_variance = relative_variance = None
            relative_variance_reason = None
            if measured and item["objective"] in ("MINIMUM", "MAXIMUM") and item["target"] is not None:
                actual, target = Decimal(outcome["observed_value"]), Decimal(item["target"])
                achieved = actual >= target if item["objective"] == "MINIMUM" else actual <= target
                actual_value, target_value = str(actual), str(target)
                absolute_variance = str(actual - target)
                relative_variance = (str(((actual - target) / target * 100).quantize(Decimal("0.01")))
                                     if target != 0 else None)
                if target == 0:
                    relative_variance_reason = "ZERO_TARGET"
            elif measured:
                reason = "OBJECTIVE_DIRECTION_OR_TARGET_NOT_DEFINED"
            rows.append({
                "id": item["id"], "source": "general_management_issue", "department": item["department"],
                "owner": item["owner"], "state": item["state"], "assigned": item["assigned"],
                "approved": item["approved"], "executed": item["executed"],
                "measured": measured, "achieved": achieved,
                "actual_value": actual_value, "target_value": target_value,
                "absolute_variance": absolute_variance, "relative_variance_percent": relative_variance,
                "relative_variance_reason": relative_variance_reason,
                "overdue": bool(item["due_day"] and item["due_day"] < as_of
                                and (not item.get("executed_at")
                                     or item["executed_at"][:10] > item["due_day"])),
                "due_day": item["due_day"], "target": item["target"], "unit": item["unit"],
                "objective": item["objective"], "metric": item["metric"],
                "evidence_ids": item["evidence_ids"], "evidence_lineage": item.get("outcome_lineage", {}),
                "external_factors": outcome.get("external_factors", []),
                "uncertainty": outcome.get("uncertainty", "NOT_RECORDED"),
                "reason": reason or (None if measured else "OUTCOME_NOT_RECORDED"),
                "decision_id": item["decision_id"], "causality": item["causality"],
                "assigned_at": item.get("assigned_at"), "executed_at": item.get("executed_at"),
                "completed_at": item.get("completed_at"),
            })
        counts = {
            "planned": len(rows),
            "planned_cases": len(inputs["captured"]["cases"]),
            "planned_issues": len(inputs["captured"]["issues"]),
            "assigned": sum(row["assigned"] for row in rows),
            "approved": sum(row["approved"] for row in rows),
            "executed": sum(row["executed"] for row in rows),
            "measured": sum(row["measured"] for row in rows),
            "achieved": sum(row["achieved"] is True for row in rows),
            "missed": sum(row["achieved"] is False for row in rows),
            "overdue": sum(row["overdue"] for row in rows),
            "not_measurable": sum(row["reason"] == "OBJECTIVE_DIRECTION_OR_TARGET_NOT_DEFINED" for row in rows),
            "insufficient_evidence": sum(row["reason"] not in (None, "OUTCOME_NOT_RECORDED",
                "OBJECTIVE_DIRECTION_OR_TARGET_NOT_DEFINED") for row in rows),
            "unmeasured": sum(not row["measured"] for row in rows),
            "state_history_incomplete": sum(row.get("state_history_complete") is False
                                            for row in rows if row["source"] == "management_case"),
            "unknown_historical_state": sum(row["state"] in ("UNKNOWN_HISTORY", "HISTORY_INCOMPLETE") for row in rows),
        }
        denominator = counts["assigned"]
        plan_execution = (str((Decimal(counts["executed"]) / denominator * 100).quantize(Decimal("0.01")))
                          if denominator else None)
        eligible = counts["achieved"] + counts["missed"]
        metric_definitions = sorted({
            (row.get("metric") or "UNSPECIFIED", row.get("unit") or "UNSPECIFIED", row.get("objective") or "UNSPECIFIED")
            for row in rows if row["achieved"] is not None
        })
        target_achievement = (str((Decimal(counts["achieved"]) / eligible * 100).quantize(Decimal("0.01")))
                              if eligible and len(metric_definitions) == 1 else None)
        def group_by(field):
            groups, members = {}, {}
            for row in rows:
                key = row[field] or "UNASSIGNED"
                bucket = groups.setdefault(key, {"commitments": 0, "approved": 0, "executed": 0,
                    "overdue": 0, "measured": 0, "achieved": 0, "missed": 0, "unmeasured": 0})
                members.setdefault(key, []).append(row)
                bucket["commitments"] += int(row["assigned"])
                for metric in ("approved", "executed", "overdue", "measured"):
                    bucket[metric] += int(row[metric])
                bucket["achieved"] += int(row["achieved"] is True)
                bucket["missed"] += int(row["achieved"] is False)
                bucket["unmeasured"] += int(not row["measured"])
            for key, bucket in groups.items():
                assigned = bucket["commitments"]
                eligible_group = bucket["achieved"] + bucket["missed"]
                definitions = sorted({
                    (row.get("metric") or "UNSPECIFIED", row.get("unit") or "UNSPECIFIED",
                     row.get("objective") or "UNSPECIFIED")
                    for row in members[key] if row["achieved"] is not None
                })
                bucket["execution_rate_percent"] = (
                    str((Decimal(bucket["executed"]) / assigned * 100).quantize(Decimal("0.01")))
                    if assigned else None)
                bucket["target_achievement_percent"] = (
                    str((Decimal(bucket["achieved"]) / eligible_group * 100).quantize(Decimal("0.01")))
                    if eligible_group and len(definitions) == 1 else None)
                bucket["eligible_results"] = eligible_group
                bucket["metric_definitions"] = [list(item) for item in definitions]
                bucket["sample_adequacy"] = ("SUFFICIENT" if eligible_group >= MIN_CLASSIFICATION_SAMPLE
                                             else "INSUFFICIENT_SAMPLE")
            return {key: groups[key] for key in sorted(groups)}
        delays = {}
        for row in rows:
            if row["overdue"]:
                key = row["owner"] or "UNASSIGNED"
                delays[key] = delays.get(key, 0) + 1
        missed_by_owner = {}
        for row in rows:
            if row["achieved"] is False:
                key = row["owner"] or "UNASSIGNED"
                missed_by_owner[key] = missed_by_owner.get(key, 0) + 1
        repeated = ([{"owner": key, "overdue_count": value, "observation": "repeated overdue commitments"}
                     for key, value in sorted(delays.items()) if value >= 2]
                    + [{"owner": key, "missed_count": value, "observation": "repeated missed targets"}
                       for key, value in sorted(missed_by_owner.items()) if value >= 2])
        bottlenecks = {
            "awaiting_approval": sum(row["state"] == "PROPOSED" for row in rows),
            "awaiting_assignment": sum(row["approved"] and not row["assigned"] for row in rows),
            "awaiting_execution": sum(row["assigned"] and row["approved"] and not row["executed"] for row in rows),
            "awaiting_measurement": sum(row["executed"] and not row["measured"] for row in rows),
            "insufficient_or_missing_evidence": counts["unmeasured"] + counts["insufficient_evidence"],
        }
        cycle_days = []
        for row in rows:
            if row["assigned_at"] and row["completed_at"]:
                from datetime import datetime
                try:
                    delta = datetime.fromisoformat(row["completed_at"].replace("Z", "+00:00")) - datetime.fromisoformat(
                        row["assigned_at"].replace("Z", "+00:00"))
                    if delta.total_seconds() >= 0:
                        cycle_days.append(str((Decimal(str(delta.total_seconds())) / Decimal(86400)).quantize(Decimal("0.01"))))
                except ValueError:
                    pass
        return {
            "period": {"start": start, "end": end, "as_of": as_of,
                       "status": "COMPLETE" if as_of >= end else "INCOMPLETE"},
            "counts": counts, "plan_vs_execution": {"execution_rate_percent": plan_execution,
                "definition": "executed commitments / assigned commitments; separate from target achievement"},
            "target_achievement": {"rate_percent": target_achievement, "eligible_measured": eligible,
                "sample_adequacy": "SUFFICIENT" if eligible >= MIN_CLASSIFICATION_SAMPLE else "INSUFFICIENT_SAMPLE",
                "minimum_sample": MIN_CLASSIFICATION_SAMPLE,
                "metric_definitions": [list(item) for item in metric_definitions],
                "comparability": "COMPATIBLE" if len(metric_definitions) == 1 else
                    "NO_ELIGIBLE_KPI" if not metric_definitions else "MIXED_KPI_DEFINITIONS",
                "definition": "achieved / (achieved + missed); not a task completion rate"},
            "accountability_by_department": group_by("department"),
            "accountability_by_owner": group_by("owner"),
            "overdue_commitments": [row for row in rows if row["overdue"]],
            "unmeasured_or_insufficient": [row for row in rows if not row["measured"] or row["reason"]],
            "repeated_deviations": repeated,
            "critical_management_bottlenecks": bottlenecks,
            "completion_cycle_days": {"sample": len(cycle_days), "values": cycle_days,
                "mean": (str((sum(map(Decimal, cycle_days), Decimal(0)) / len(cycle_days)).quantize(Decimal("0.01")))
                         if cycle_days else None)},
            "overall_effectiveness": None,
            "overall_effectiveness_reason": "no approved composite weighting policy; component rates are reported separately",
            "observations": rows,
            "causality": "not established unless an independently reviewed causal artifact exists",
            "limitations": [
                "No composite management score is emitted.",
                "Legacy case records do not define an explicit KPI identifier or unit; only outcome-provided units are displayed.",
                "General management outcomes without an explicit MINIMUM/MAXIMUM objective and target are not assessed for achievement.",
                "Missing outcome evidence is not treated as failure.",
                "Case states are reconstructed only from dated journal events; legacy rows without sufficient history remain UNKNOWN_HISTORY or HISTORY_INCOMPLETE and are never replaced with current state.",
                "Execution is counted only from a qualifying pre-cutoff execution event or independently corroborated execution receipt; approval, closure and measurement are separate states.",
                "Associations between owners, decisions and outcomes do not establish causality."
            ],
        }

    def evaluate(self, actor, company, period_start, period_end, as_of, request_id,
                 department=None, owner=None, context_version="CURRENT", policy_version="management-effectiveness/v1"):
        self._scope(actor, company)
        start, end, cut = self._day(period_start), self._day(period_end), self._day(as_of)
        if start > end or cut < start:
            raise ValueError("period must be ordered and the cut-off must not precede its start")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise ValueError("bounded request_id is required for idempotency")
        for value in (department, owner, context_version, policy_version):
            if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 256):
                raise ValueError("invalid management report scope or version")
        if policy_version != "management-effectiveness/v1":
            raise ValueError("unsupported management effectiveness policy version")
        with self.brain.db.transaction() as conn:
            revisions = [dict(row) for row in conn.execute(
                "SELECT dimension,entity_type,entity_id,MAX(revision) AS revision "
                "FROM context_revisions WHERE company=? GROUP BY dimension,entity_type,entity_id "
                "ORDER BY dimension,entity_type,entity_id", (company,)).fetchall()]
            current_context = fingerprint(revisions)
            if context_version == "CURRENT":
                context_version = current_context
            elif context_version != current_context:
                raise ValueError("stale management effectiveness context revision")
            request = {"company": company, "period_start": start, "period_end": end, "as_of": cut,
                       "department": department, "owner": owner, "context_version": context_version,
                       "policy_version": policy_version}
            request_hash = fingerprint(request)
            existing = conn.execute(
                "SELECT id,request_hash,body FROM management_effectiveness_snapshots "
                "WHERE company=? AND request_id=?", (company, request_id)).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    raise ValueError("request_id already used with different management report inputs")
                body = json.loads(existing["body"])
                if fingerprint(body) != existing["id"]:
                    raise ValueError("historical management report integrity failure")
                return {"id": existing["id"], **body}
            captured = self._capture(conn, company, start, end, cut, department, owner)
            captured["context_revisions"] = revisions
            inputs = {**request, "captured": captured, "captured_at": now_iso()}
            result = self._compute(inputs)
            body = {"contract": "ManagementEffectiveness/v1", "company": company,
                    "inputs": inputs, "result": result}
            identifier = fingerprint(body)
            conn.execute("INSERT INTO management_effectiveness_snapshots "
                "(id,company,request_id,request_hash,period_start,period_end,as_of,context_version,policy_version,body,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (identifier, company, request_id, request_hash, start, end, cut, context_version,
                 policy_version, stable(body), inputs["captured_at"]))
            self.brain.event(conn, actor, "management_effectiveness_snapshot", identifier,
                             {"period_start": start, "period_end": end, "request_id": request_id})
            return {"id": identifier, **body}

    def read(self, actor, version):
        self.brain.require(actor, *ROLES)
        if self.brain.company is None:
            raise PermissionError("management effectiveness requires a company-bound deployment")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM management_effectiveness_snapshots WHERE id=?", (version,)).fetchone()
            if row is None:
                raise ValueError("unknown management effectiveness snapshot")
            self.brain.check_company(row["company"])
            body = json.loads(row["body"])
            if fingerprint(body) != row["id"]:
                raise ValueError("management effectiveness snapshot integrity failure")
            return {"id": row["id"], **body}

    def replay(self, actor, version):
        body = self.read(actor, version)
        reproduced = self._compute(body["inputs"])
        return {"version": version, "reproduced": fingerprint(reproduced) == fingerprint(body["result"]),
                "result_hash": fingerprint(reproduced), "stored_result_hash": fingerprint(body["result"])}

    def compare(self, actor, company, first_version, second_version):
        self._scope(actor, company)
        first, second = self.read(actor, first_version), self.read(actor, second_version)
        for body in (first, second):
            if body["company"] != company:
                raise PermissionError("period comparison company mismatch")
        a, b = first["inputs"], second["inputs"]
        if (a["department"], a["owner"], a["policy_version"], a["context_version"]) != (
                b["department"], b["owner"], b["policy_version"], b["context_version"]):
            raise ValueError("period comparison requires identical scope and policy/context versions")
        if a["period_end"] >= b["period_start"] and b["period_end"] >= a["period_start"]:
            raise ValueError("periods must not overlap")
        if (first["result"]["period"]["status"] != "COMPLETE"
                or second["result"]["period"]["status"] != "COMPLETE"):
            raise ValueError("period comparison is unavailable while either period is incomplete")
        from calendar import monthrange
        def full_month(period):
            first_day, last_day = date.fromisoformat(period["period_start"]), date.fromisoformat(period["period_end"])
            return first_day.day == 1 and last_day.day == monthrange(last_day.year, last_day.month)[1]
        same_calendar_month_shape = full_month(a) and full_month(b)
        same_duration = (date.fromisoformat(a["period_end"]) - date.fromisoformat(a["period_start"])) == (
            date.fromisoformat(b["period_end"]) - date.fromisoformat(b["period_start"]))
        if not (same_calendar_month_shape or same_duration):
            raise ValueError("period comparison requires equal-duration or complete-calendar-month periods")
        first_metrics = first["result"]["target_achievement"]["metric_definitions"]
        second_metrics = second["result"]["target_achievement"]["metric_definitions"]
        if first_metrics and second_metrics and first_metrics != second_metrics:
            raise ValueError("period comparison rejected: KPI metric, unit or direction definitions differ")
        metric_compatible = bool(first_metrics and second_metrics and first_metrics == second_metrics)
        keys = ("assigned", "approved", "executed", "measured", "achieved", "missed", "overdue", "unmeasured")
        delta = {key: second["result"]["counts"][key] - first["result"]["counts"][key] for key in keys}
        return {"company": company, "first": first_version, "second": second_version,
                "compatible_scope": True, "counts_delta": delta,
                "execution_rate_delta_pp": self._rate_delta(first["result"]["plan_vs_execution"]["execution_rate_percent"],
                                                             second["result"]["plan_vs_execution"]["execution_rate_percent"]),
                "target_achievement_delta_pp": (self._rate_delta(first["result"]["target_achievement"]["rate_percent"],
                                                                second["result"]["target_achievement"]["rate_percent"])
                                                    if metric_compatible else None),
                "metric_compatible": metric_compatible,
                "limitations": ["Counts are compared only under the same company, scope, context and policy versions.",
                                "Rate deltas are unavailable where either period has no eligible denominator."]}

    @staticmethod
    def _rate_delta(first, second):
        if first is None or second is None:
            return None
        return str((Decimal(second) - Decimal(first)).quantize(Decimal("0.01")))
