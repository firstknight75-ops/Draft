"""General decision lifecycle using the existing analytic, evidence and decision spine."""
from datetime import date
from decimal import Decimal, localcontext
import json

from .reconciliation import require_objects_current
from .authority import require_authority
from .data import fingerprint, stable
from .entitlement import utc
from .execution_adapter import ExecutionOutbox, FileOutbox, check_receipt, new_timestamp, verify_historical_receipt
from .intelligence import Intelligence, number
from .measurement import PLAN_FIELDS, collect, validate_plan, validate_evidence
from .interests import DecisionInterests

STEPS = {
    "open": (None, "OPEN", "operator"),
    "propose": ("OPEN", "PROPOSED", "operator"),
    "approve": ("PROPOSED", "APPROVED", "reviewer"),
    "reject": ("PROPOSED", "OPEN", "reviewer"),
    "assign": ("APPROVED", "ASSIGNED", "reviewer"),
    "request": ("ASSIGNED", "REQUESTED", "operator"),
    "dispatch": ("REQUESTED", "DISPATCHED", "auditor"),
    "acknowledge": ("DISPATCHED", "ACKNOWLEDGED", "operator"),
    "claim": ("ACKNOWLEDGED", "CLAIMED", "operator"),
    "corroborate": ("CLAIMED", "CORROBORATED", "operator"),
    "measure": ("CORROBORATED", "MEASURED", "operator"),
    "close": ("MEASURED", "CLOSED", "reviewer"),
    "learn": ("CLOSED", "LEARNING_PROPOSED", "operator"),
    "approve_learning": ("LEARNING_PROPOSED", "LEARNING_APPROVED", "reviewer"),
    "publish_learning": ("LEARNING_APPROVED", "LEARNING_ACTIVE", "reviewer"),
    "rollback_learning": ("LEARNING_ACTIVE", "LEARNING_ROLLED_BACK", "reviewer"),
}
CLASSIFICATIONS = {"deviation", "risk", "opportunity", "data_conflict"}
FIELDSETS = {
    "open": "snapshot_id classification severity subject dimensions start end",
    "propose": "strategy_snapshot_id measurement",
    "approve": "decision_hash",
    "reject": "decision_hash reason",
    "assign": "owner responsibilities deadline",
    "request": "adapter",
    "acknowledge": "receipt signature",
    "claim": "receipt signature",
    "corroborate": "receipt signature",
    "measure": "evidence_id external_factors uncertainty",
    "learn": "lesson priority",
}


def check_fields(data, fields):
    if not isinstance(data, dict) or data.keys() != set(fields.split()):
        raise ValueError("invalid fields for the versioned contract")


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError("expected a nonblank bounded string")
    return value


def day(value):
    value = label(value)
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected ISO calendar day")
    return value


def build_learning_basis(outcome_body, outcome_id, review_id, quality_snapshot_id=None):
    """Project current or historical outcome artifacts without inventing execution lineage."""
    diagnosis = outcome_body.get("outcome_diagnosis") or {}
    execution = outcome_body.get("execution_assessment") or {}
    estimation = diagnosis.get("estimation_error") or {}
    basis = {
        "outcome_id": outcome_id,
        "review_id": review_id,
        "quality_snapshot_id": quality_snapshot_id,
        "causal_attribution_status": estimation.get("causal_attribution", "NOT_ESTABLISHED"),
    }
    optional = {
        "diagnosis_classification": diagnosis.get("classification"),
        "execution_failure_assessment": execution.get("execution_failure_assessment"),
        "estimation_error_status": estimation.get("status"),
        "execution_result_id": execution.get("execution_result_id"),
        "execution_result_verification_id": execution.get("execution_result_verification_id"),
    }
    basis.update({key: value for key, value in optional.items() if value is not None})
    return basis


class Management:
    def __init__(self, brain):
        self.brain = brain

    def read(self, actor, issue_id):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            issue = self.issue(conn, issue_id)
            records = conn.execute("SELECT a.id FROM general_artifacts a JOIN general_artifact_sequence s ON s.artifact_id=a.id WHERE a.issue_id=? ORDER BY s.sequence",
                                   (issue_id,)).fetchall()
            revisions = conn.execute("SELECT id,issue_revision,proposer FROM general_decision_revisions"
                                     " WHERE issue_id=? ORDER BY issue_revision", (issue_id,)).fetchall()
            events = conn.execute("SELECT id,sequence,action,state,attempts,reason FROM governance_events"
                                  " WHERE issue_id=? AND company=? ORDER BY sequence",
                                  (issue_id, issue["company"])).fetchall()
            return {"issue": {**dict(issue), "body": json.loads(issue["body"])},
                    "artifacts": [self.artifact(conn, row["id"]) for row in records],
                    "revisions": [dict(row) for row in revisions], "events": [dict(row) for row in events]}

    def issue(self, conn, issue_id):
        row = conn.execute("SELECT * FROM management_issues WHERE id=?", (issue_id,)).fetchone()
        if row is None or fingerprint(json.loads(row["body"])) != row["body_hash"]:
            raise ValueError("unknown or invalid issue")
        self.brain.check_company(row["company"])
        body = json.loads(row["body"])
        if body["snapshot_id"] != row["snapshot_id"] or body["company"] != row["company"]:
            raise ValueError("issue identity mismatch")
        return row

    def artifact(self, conn, artifact_id):
        row = conn.execute("SELECT * FROM general_artifacts WHERE id=?", (artifact_id,)).fetchone()
        if row is None:
            raise ValueError("unknown management artifact")
        body = json.loads(row["body"])
        if fingerprint([row["issue_id"], row["decision_id"], row["kind"], body]) != artifact_id:
            raise ValueError("management artifact integrity check failed")
        if row["kind"] == "ExecutionReceipt/v1":
            verify_historical_receipt(body)
        if row["kind"] in ("ExecutionResultReport/v1", "ExecutionResultVerification/v1"):
            from .execution_results import verify_stored_execution_result
            verify_stored_execution_result(body)
        return {**dict(row), "body": body}

    def _save(self, conn, issue, kind, body):
        body = {"contract": kind, **body}
        identifier = fingerprint([issue["id"], issue["decision_id"], kind, body])
        conn.execute("INSERT OR IGNORE INTO general_artifacts VALUES (?,?,?,?,?)",
                     (identifier, issue["id"], issue["decision_id"], kind, stable(body)))
        return {"id": identifier, "body": body}

    def _latest(self, conn, issue, kind):
        row = conn.execute("SELECT a.id FROM general_artifacts a JOIN general_artifact_sequence s ON s.artifact_id=a.id WHERE a.issue_id=? AND a.kind=? ORDER BY s.sequence DESC LIMIT 1",
                           (issue["id"], kind)).fetchone()
        if row is None:
            raise ValueError("required artifact not recorded")
        return self.artifact(conn, row["id"])

    def apply(self, conn, actor, issue_id, action, revision, payload):
        current, target, role = STEPS[action]
        self.brain.require(actor, role)
        if action == "measure" and "evidence_ids" in payload:
            check_fields(payload, "evidence_ids external_factors uncertainty")
        elif action == "propose":
            base = {"strategy_snapshot_id", "measurement"}
            integrated = base | {"conflict_snapshot_id", "portfolio_snapshot_id"}
            if not isinstance(payload, dict) or payload.keys() - {"forecast_version", "schedule_snapshot_id"} not in (base, integrated):
                raise ValueError("proposal requires strategy and measurement, with both conflict and portfolio snapshots when integrated")
        elif action == "learn":
            base = {"lesson", "priority"}
            integrated = base | {"quality_input_snapshot_id"}
            if not isinstance(payload, dict) or payload.keys() not in (base, integrated):
                raise ValueError("learning requires lesson and priority, with an optional verified decision-quality snapshot")
        else:
            check_fields(payload, FIELDSETS.get(action, ""))
        if action == "open":
            if revision != 0:
                raise ValueError("new issue revision must be zero")
            if conn.execute("SELECT 1 FROM management_issues WHERE id=?", (issue_id,)).fetchone():
                raise ValueError("issue already exists")
            result = self.open(conn, actor, issue_id, payload)
        else:
            issue = self.issue(conn, issue_id)
            if issue["stage"] != current or issue["revision"] != revision:
                raise ValueError("stale revision or lifecycle transition out of order")
            decision = self._decision(conn, issue) if issue["decision_id"] else None
            if action in {"approve", "assign", "request", "dispatch", "acknowledge", "claim",
                          "corroborate", "learn", "approve_learning", "publish_learning"}:
                require_objects_current(conn, issue["id"], issue["decision_id"])
            result = getattr(self, action)(conn, actor, issue, decision, payload)
            conn.execute("UPDATE management_issues SET stage=?,revision=? WHERE id=?",
                         (target, revision + 1, issue_id))
        self.brain.event(conn, actor, "management_" + action, issue_id,
                         {"stage": target, "revision": revision + 1, "artifact": result.get("id")})
        return {"stage": target, "revision": revision + 1, "artifact": result}

    def open(self, conn, actor, issue_id, data):
        bundle = Intelligence(self.brain).read(actor, data["snapshot_id"])
        if data["classification"] not in CLASSIFICATIONS or data["severity"] not in ("low", "medium", "high"):
            raise ValueError("unknown issue type or severity")
        if (bundle["kind"] == "data_conflict/v1") != (data["classification"] == "data_conflict"):
            raise ValueError("data conflicts require an unresolved intake snapshot")
        if not isinstance(data["dimensions"], dict):
            raise ValueError("dimensions must be an object")
        for key, value in data["dimensions"].items():
            label(key)
            label(value)
        start, end = day(data["start"]), day(data["end"])
        if start > end:
            raise ValueError("issue period reversed")
        ids = bundle["inputs"].get("evidence_ids", [])
        if bundle["kind"] in ("strategic_scenario/v1", "portfolio/v1", "period_schedule/v1"):
            fields = {"strategic_scenario/v1":"alternatives","portfolio/v1":"decisions","period_schedule/v1":"initiatives"}
            field = fields[bundle["kind"]]
            ids = sorted({key for alt in bundle["inputs"][field].values() for key in alt["evidence_ids"]})
        if not ids and bundle["kind"] != "data_conflict/v1":
            raise ValueError("analytical snapshot lacks evidence")
        if bundle["kind"] == "performance/v1":
            groups = [group for group in bundle["result"]["groups"] if all(
                (group["currency"] if key == "currency" else group["segment"].get(key)) == value
                for key, value in data["dimensions"].items())]
            if len(groups) != 1:
                raise ValueError("use issue dimensions that identify one performance group and currency")
            group = groups[0]
            ids = sorted(set(group["evidence_ids"]))
        records = (Intelligence(self.brain)._evidence(conn, ids)
                   if ids and bundle["kind"] != "data_conflict/v1" else [])
        if records and not any(start <= item["data"]["day"] <= end for item in records):
            raise ValueError("no evidence within the issue period")
        if bundle["kind"] == "data_conflict/v1" and not start <= bundle["result"]["record_day"] <= end:
            raise ValueError("conflicting input does not match the issue period")
        finding = {"analysis_kind": bundle["kind"], "basis": bundle["version"]}
        if bundle["kind"] == "performance/v1":
            variance = Decimal(group["profit_variance"])
            if not variance or (data["classification"] == "risk" and variance >= 0) or (
                    data["classification"] == "opportunity" and variance <= 0):
                raise ValueError("issue classification does not match the detected performance variance")
            if not records or any(not start <= item["data"]["day"] <= end for item in records):
                raise ValueError("issue period must cover the evidence for the selected group")
            finding.update({"metric": "profit_variance", "value": group["profit_variance"],
                            "unit": group["currency"], "signal": group["signal"]})
        active = self._active(conn, bundle["company"], data["classification"])
        require_objects_current(conn, active)
        lesson = self.artifact(conn, active) if active else None
        body = {"contract": "ManagementIssue/v1", "company": bundle["company"], **data,
                "execution_result_policy": "REQUIRED_INDEPENDENT_V1",
                "subject": label(data["subject"]), "evidence_ids": sorted(set(ids)), "finding": finding,
                "lineage": {r["id"]: r["lineage"] for r in records},
                "confidence_limitations": "analytical association or declared scenario; causation unverified",
                "conflict_details": bundle["result"] if bundle["kind"] == "data_conflict/v1" else None,
                "advisory_lesson": lesson}
        conn.execute("INSERT INTO management_issues VALUES (?,?,?,?,?,?,?, ?,NULL)",
                     (issue_id, bundle["company"], data["snapshot_id"], actor, 1, "OPEN", stable(body), fingerprint(body)))
        return {"id": issue_id, "body": body}

    def _validate_decision_intelligence(self, conn, actor, company, strategy_version,
                                        conflict_version, portfolio_version, recommendation, schedule_version=None):
        from .conflict import ConflictEngine
        from .portfolio import Portfolio
        from .intelligence import require_current_snapshot
        require_current_snapshot(conn, conflict_version)
        strategy = Intelligence(self.brain).read(actor, strategy_version)
        conflict = ConflictEngine(self.brain).read(actor, conflict_version)
        portfolio = Portfolio(self.brain).read(actor, portfolio_version)
        if (strategy["kind"] != "strategic_scenario/v1" or strategy["company"] != company
                or not strategy["result"].get("recommendation_eligible")
                or not strategy["result"].get("ranking")):
            raise ValueError("decision requires an eligible same-company strategic recommendation")
        context_version = strategy["inputs"].get("context_version")
        blocking_reasons = [
            reason for reasons in conflict["result"].get("blocked_issues", {}).values()
            for reason in reasons if reason.get("type") != "RESOURCE_CAPACITY"
        ]
        if (conflict["kind"] != "conflict_diagnostics/v1" or conflict["company"] != company
                or conflict["inputs"].get("strategy_snapshot_id") != strategy_version
                or conflict["inputs"].get("context_version") != context_version
                or conflict["result"].get("policy_approval_status") != "APPROVED"
                or conflict["result"].get("dependency_cycle") or blocking_reasons):
            raise ValueError("decision requires approved conflict analysis without unresolved dependency blockers on the same strategy and context")
        allocation = portfolio["result"].get("feasible_portfolio_allocation")
        if (portfolio["kind"] != "portfolio/v1" or portfolio["company"] != company
                or portfolio["inputs"].get("strategy_snapshot_id") != strategy_version
                or portfolio["inputs"].get("conflict_snapshot_id") != conflict_version
                or portfolio["inputs"].get("context_version") != context_version
                or portfolio["result"].get("policy_approval_status") != "APPROVED"
                or not portfolio["result"].get("allocation_eligible") or not allocation
                or recommendation not in allocation.get("decisions", [])):
            raise ValueError("decision requires an approved feasible portfolio allocation containing the recommendation")
        if schedule_version is not None:
            require_current_snapshot(conn, schedule_version)
            require_objects_current(conn, schedule_version)
            schedule = Intelligence(self.brain).read(actor, schedule_version)
            if (schedule["kind"] != "period_schedule/v1" or schedule["company"] != company
                    or schedule["inputs"].get("portfolio_snapshot_id") != portfolio_version
                    or schedule["inputs"].get("context_version") != context_version
                    or not schedule["result"].get("schedule_eligible")
                    or recommendation not in schedule["result"].get("schedule", {})):
                raise ValueError("decision requires a current approved schedule allocating the recommendation")
        return {"strategy": strategy, "conflict": conflict, "portfolio": portfolio}

    def propose(self, conn, actor, issue, previous, data):
        context = json.loads(issue["body"])
        require_objects_current(conn, issue["id"], data["strategy_snapshot_id"])
        strategy = Intelligence(self.brain).read(actor, data["strategy_snapshot_id"])
        if strategy["kind"] != "strategic_scenario/v1" or strategy["company"] != issue["company"]:
            raise ValueError("a same-company strategic evaluation is required")
        result, inputs = strategy["result"], strategy["inputs"]
        alternatives = inputs["alternatives"]
        if not result["ranking"] or "inaction" not in alternatives:
            raise ValueError("a feasible recommendation and explicit inaction alternative are required")
        issue_evidence = set(context["evidence_ids"])
        for option in alternatives.values():
            if issue_evidence and not issue_evidence.intersection(option["evidence_ids"]):
                raise ValueError("every alternative must reference issue evidence")
            Intelligence(self.brain)._evidence(conn, option["evidence_ids"])
        m = data["measurement"]
        if isinstance(m,dict) and PLAN_FIELDS.intersection(m):
            check_fields(m, "subject metric unit baseline target expected start end entity_type currency aggregation")
            validate_plan(m)
        else:
            check_fields(m, "subject metric unit baseline target expected start end")
        for field in ("subject", "metric", "unit"):
            label(m[field])
        if m["subject"] != context["subject"] or day(m["start"]) <= context["end"] or m["start"] > day(m["end"]):
            raise ValueError("measurement must bind to the issue subject and a later period")
        for field in ("baseline", "target", "expected"):
            number(m[field],signed=bool(PLAN_FIELDS.intersection(m)))
        forecast_link = {}
        if "forecast_version" in data:
            from .forecast import Forecasts

            version = label(data["forecast_version"])
            require_objects_current(conn, version)
            forecast = Forecasts(self.brain).read(actor, version)
            if PLAN_FIELDS.intersection(m):
                kind = "entity_observation"
                subject = [issue["company"], m["entity_type"], m["subject"], m["metric"], m["unit"], m["currency"]]
            else:
                kind = "business_actual"
                subject = [issue["company"], m["subject"], m["metric"], m["unit"]]
            if (forecast.get("series_kind") != kind or forecast["subject"] != subject
                    or forecast["forecast"][0]["day"] != m["start"]
                    or forecast["forecast"][-1]["day"] != m["end"]):
                raise ValueError("forecast must match the approved observation subject, metric, unit and period")
            forecast_link["forecast_version"] = version
        conflict_version = data.get("conflict_snapshot_id")
        portfolio_version = data.get("portfolio_snapshot_id")
        if (conflict_version is None) != (portfolio_version is None):
            raise ValueError("conflict and portfolio snapshots must be supplied together")
        if conflict_version is not None:
            require_objects_current(conn, issue["id"], strategy["version"], conflict_version, portfolio_version)
        schedule_link = {}
        if "schedule_snapshot_id" in data:
            if conflict_version is None:
                raise ValueError("linked schedule requires conflict and portfolio evidence")
            schedule_link["schedule_snapshot_id"] = label(data["schedule_snapshot_id"])
        integration = (self._validate_decision_intelligence(
            conn, actor, issue["company"], strategy["version"], conflict_version,
            portfolio_version, result["ranking"][0], schedule_link.get("schedule_snapshot_id")) if conflict_version is not None else None)
        proposal = self._save(conn, {**dict(issue), "decision_id": None}, "DecisionProposal/v1",
                              {"issue_id": issue["id"], "strategy_snapshot_id": strategy["version"],
                               "conflict_snapshot_id": conflict_version,
                               "portfolio_snapshot_id": portfolio_version,
                               "integration_status": "COMPLETE" if integration else "INCOMPLETE",
                               "recommendation": result["ranking"][0], "measurement": m, **forecast_link, **schedule_link})
        identifier = fingerprint([issue["id"], issue["revision"], proposal["id"]])
        trace = {"contract": "DecisionRevision/v1", "company": issue["company"], "decision_id": identifier,
                 "issue_id": issue["id"], "revision": issue["revision"] + 1, "proposal_id": proposal["id"],
                 "snapshot_id": issue["snapshot_id"], "strategy_snapshot_id": strategy["version"],
                 "conflict_snapshot_id": conflict_version, "portfolio_snapshot_id": portfolio_version,
                 "integration_status": "COMPLETE" if integration else "INCOMPLETE",
                 "alternatives": alternatives, "evaluation": result, "objectives": inputs["strategy"],
                 "recommendation": result["ranking"][0], "measurement": m, **forecast_link, **schedule_link,
                 "uncertainty": "scenario impacts are supplied estimates, not attributed causal effects"}
        conn.execute("INSERT INTO decisions VALUES (?,?,?)", (identifier, stable(trace), fingerprint(trace)))
        conn.execute("INSERT INTO general_decision_revisions VALUES (?,?,?,?)",
                     (identifier, issue["id"], trace["revision"], actor))
        conn.execute("UPDATE management_issues SET decision_id=? WHERE id=?", (identifier, issue["id"]))
        return {"id": identifier, "decision_hash": fingerprint(trace), "body": trace}

    def _decision(self, conn, issue):
        row = conn.execute("SELECT d.trace,d.checksum,r.proposer FROM decisions d JOIN general_decision_revisions r"
                           " ON r.id=d.id WHERE d.id=? AND r.issue_id=?",
                           (issue["decision_id"], issue["id"])).fetchone()
        if row is None:
            raise ValueError("unlinked decision revision")
        trace = json.loads(row["trace"])
        if (fingerprint(trace) != row["checksum"] or trace["company"] != issue["company"]
                or trace["issue_id"] != issue["id"] or trace["decision_id"] != issue["decision_id"]):
            raise ValueError("decision trace integrity check failed")
        return {"trace": trace, "hash": row["checksum"], "proposer": row["proposer"]}

    def approve(self, conn, actor, issue, decision, data):
        if actor == decision["proposer"] or data["decision_hash"] != decision["hash"]:
            raise PermissionError("reviewer or decision checksum invalid")
        trace = decision["trace"]
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, trace["decision_id"], decision["hash"], issue["company"])
        if trace.get("integration_status") != "COMPLETE":
            raise PermissionError("human approval requires linked strategic, conflict and portfolio snapshots")
        require_objects_current(conn, issue["id"], trace["strategy_snapshot_id"],
                                 trace["conflict_snapshot_id"], trace["portfolio_snapshot_id"])
        if "forecast_version" in trace:
            require_objects_current(conn, trace["forecast_version"])
        self._validate_decision_intelligence(
            conn, actor, issue["company"], trace["strategy_snapshot_id"], trace["conflict_snapshot_id"],
            trace["portfolio_snapshot_id"], trace["recommendation"], trace.get("schedule_snapshot_id"))
        for alternative in decision["trace"]["alternatives"].values():
            Intelligence(self.brain)._evidence(conn, alternative["evidence_ids"])
        return self._save(conn, issue, "Approval/v1", {"reviewer": actor, "decision_hash": decision["hash"],
                                                     "approved_at": new_timestamp()})

    def reject(self, conn, actor, issue, decision, data):
        if actor == decision["proposer"] or data["decision_hash"] != decision["hash"]:
            raise PermissionError("reviewer or decision checksum invalid")
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        result = self._save(conn, issue, "DecisionRejection/v1",
                            {"reviewer": actor, "reason": label(data["reason"]), "decision_hash": decision["hash"]})
        conn.execute("UPDATE management_issues SET decision_id=NULL WHERE id=?", (issue["id"],))
        return result

    def assign(self, conn, actor, issue, decision, data):
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        self.brain.require(data["owner"], "operator")
        if (not isinstance(data["responsibilities"], list) or not data["responsibilities"]
                or len(data["responsibilities"]) > 20):
            raise ValueError("responsibilities must be a bounded nonempty list")
        deadline = utc(data["deadline"])
        approved = self._latest(conn, issue, "Approval/v1")
        if deadline < utc(approved["body"]["approved_at"]):
            raise ValueError("deadline precedes the approval")
        return self._save(conn, issue, "ResponsibilityAssignment/v1",
                          {"owner": data["owner"], "responsibilities": list(map(label, data["responsibilities"])),
                           "deadline": data["deadline"], "assigned_by": actor,
                           "approval_id": approved["id"], "required_evidence": ["acknowledgement", "claim", "corroboration", "measurement"]})

    def _assigned(self, conn, issue, actor):
        assignment = self._latest(conn, issue, "ResponsibilityAssignment/v1")
        if assignment["body"]["owner"] != actor:
            raise PermissionError("assigned owner required")
        return assignment

    def request(self, conn, actor, issue, decision, data):
        assignment = self._assigned(conn, issue, actor)
        if data["adapter"] != "file-outbox/v1":
            raise ValueError("unknown execution adapter")
        release = new_timestamp()
        if utc(release) > utc(assignment["body"]["deadline"]):
            raise ValueError("execution assignment has expired")
        request = self._save(conn, issue, "ExecutionRequest/v1",
                             {"company": issue["company"], "decision_hash": decision["hash"], "adapter": data["adapter"],
                              "released_at": release, "assignment_id": assignment["id"],
                              "deadline": assignment["body"]["deadline"],
                              "alternative": decision["trace"]["recommendation"],
                              "alternative_inputs": decision["trace"]["alternatives"][decision["trace"]["recommendation"]],
                              "responsibilities": assignment["body"]["responsibilities"],
                              "subject": decision["trace"]["measurement"]["subject"]})
        conn.execute("INSERT INTO management_execution(request_id,issue_id) VALUES (?,?)", (request["id"], issue["id"]))
        return request

    def dispatch(self, conn, actor, issue, decision, data):
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        request = self._latest(conn, issue, "ExecutionRequest/v1")
        for alternative in decision["trace"]["alternatives"].values():
            Intelligence(self.brain)._evidence(conn, alternative["evidence_ids"])
        if utc(new_timestamp()) > utc(request["body"]["deadline"]):
            raise ValueError("execution authorization expired before dispatch")
        try:
            # Fail before committing the lifecycle transition when the exchange
            # is not provisioned. Actual publication happens only after the
            # database transaction commits, through the durable outbox worker.
            FileOutbox(self.brain).ensure_ready()
        except PermissionError as exc:
            raise OSError("execution outbox is temporarily unavailable") from exc
        envelope = {"id": request["id"], "body": request["body"]}
        ExecutionOutbox.enqueue(
            conn, company=issue["company"], issue_id=issue["id"],
            request_id=request["id"], envelope=envelope)
        return {"id": request["id"], "status": "OUTBOX_QUEUED"}

    def acknowledge(self, conn, actor, issue, decision, data):
        return self._receive(conn, actor, issue, data, "acknowledgement", "acknowledgement_id")

    def claim(self, conn, actor, issue, decision, data):
        return self._receive(conn, actor, issue, data, "claim", "claim_id")

    def corroborate(self, conn, actor, issue, decision, data):
        return self._receive(conn, actor, issue, data, "corroboration", "corroboration_id")

    def _receive(self, conn, actor, issue, data, phase, column):
        self._assigned(conn, issue, actor)
        row = conn.execute("SELECT * FROM management_execution WHERE issue_id=?", (issue["id"],)).fetchone()
        request = self.artifact(conn, row["request_id"])
        if not row["sent_at"]:
            raise ValueError("execution request has not been dispatched")
        previous_id = row["claim_id"] or row["acknowledgement_id"]
        previous = self.artifact(conn, previous_id)["body"] if previous_id else None
        earliest = previous["receipt"]["occurred_at"] if previous else row["sent_at"]
        verified = check_receipt(self.brain, data["receipt"], data["signature"], phase=phase,
                                 request=request, earliest=earliest)
        if phase in ("acknowledgement", "claim") and utc(verified["receipt"]["occurred_at"]) > utc(request["body"]["deadline"]):
            raise ValueError("execution phase missed the authorized deadline")
        if previous and previous["receipt"]["external_reference"] != verified["receipt"]["external_reference"]:
            raise ValueError("execution reference changed across phases")
        if phase == "corroboration":
            acknowledgement = self.artifact(conn, row["acknowledgement_id"])["body"]
            if (verified["issuer_key"] in {previous["issuer_key"], acknowledgement["issuer_key"]}
                    or verified["receipt"]["observation_reference"] in {
                        previous["receipt"]["observation_reference"], acknowledgement["receipt"]["observation_reference"]}):
                raise PermissionError("an independent issuer key and observation reference are required")
        status = {"acknowledgement": "ACKNOWLEDGED", "claim": "SIGNED_EXECUTOR_CLAIM",
                  "corroboration": "INDEPENDENT_SIGNED_CORROBORATION"}[phase]
        result = self._save(conn, issue, "ExecutionReceipt/v1", {**verified, "status": status})
        conn.execute(f"UPDATE management_execution SET {column}=? WHERE issue_id=?", (result["id"], issue["id"]))
        return result

    def measure(self, conn, actor, issue, decision, data):
        self._assigned(conn, issue, actor)
        trace = decision["trace"]
        measurement = trace["measurement"]
        portfolio_context = None
        if trace.get("integration_status") == "COMPLETE":
            from .portfolio import Portfolio
            strategy_version = trace.get("strategy_snapshot_id")
            conflict_version = trace.get("conflict_snapshot_id")
            portfolio_version = trace.get("portfolio_snapshot_id")
            if not all(isinstance(item, str) and item for item in
                       (strategy_version, conflict_version, portfolio_version)):
                raise ValueError("integrated outcome requires complete strategy, conflict and portfolio lineage")
            require_objects_current(conn, strategy_version, conflict_version, portfolio_version)
            portfolio = Portfolio(self.brain).read(actor, portfolio_version)
            allocation = portfolio["result"].get("feasible_portfolio_allocation")
            recommendation = trace["recommendation"]
            opportunities = portfolio["result"].get("opportunities", {})
            if (portfolio["kind"] != "portfolio/v1" or portfolio["company"] != issue["company"]
                    or portfolio["inputs"].get("strategy_snapshot_id") != strategy_version
                    or portfolio["inputs"].get("conflict_snapshot_id") != conflict_version
                    or not portfolio["result"].get("allocation_eligible")
                    or not isinstance(allocation, dict)
                    or recommendation not in allocation.get("decisions", [])
                    or not isinstance(opportunities.get(recommendation), dict)):
                raise ValueError("outcome cannot be linked to a stale or inconsistent approved portfolio")
            opportunity = opportunities[recommendation]
            portfolio_context = {
                "strategy_snapshot_id": strategy_version,
                "conflict_snapshot_id": conflict_version,
                "portfolio_snapshot_id": portfolio_version,
                "recommendation": recommendation,
                "selected_decisions": list(allocation["decisions"]),
                "objective_traceability": portfolio["result"].get(
                    "strategic_objective_traceability", {}).get(recommendation, {}),
                "modeled_opportunity_cost": opportunity.get("opportunity_cost"),
                "net_value_of_inclusion": opportunity.get("net_value_of_inclusion"),
                "displaced_decisions": opportunity.get("displaced_decisions", []),
                "additional_decisions": opportunity.get("additional_decisions", []),
                "opportunity_cost_basis": "EX_ANTE_FEASIBLE_ALLOCATION_COUNTERFACTUAL",
                "objective_measurement_status": "NOT_DIRECTLY_MEASURED",
                "causal_attribution_status": "NOT_ESTABLISHED"
            }
        execution = conn.execute(
            "SELECT request_id,acknowledgement_id,claim_id,corroboration_id,sent_at "
            "FROM management_execution WHERE issue_id=?", (issue["id"],)).fetchone()
        if execution is None or not all(execution[key] for key in
                                        ("request_id", "acknowledgement_id", "claim_id",
                                         "corroboration_id", "sent_at")):
            raise ValueError("complete execution receipt chain is required before outcome diagnosis")
        request = self.artifact(conn, execution["request_id"])["body"]
        acknowledgement = self.artifact(conn, execution["acknowledgement_id"])["body"]
        executor_claim = self.artifact(conn, execution["claim_id"])["body"]
        corroboration_artifact = self.artifact(conn, execution["corroboration_id"])
        corroboration = corroboration_artifact["body"]
        after = corroboration["receipt"]["occurred_at"]
        result_row = conn.execute("SELECT a.id FROM general_artifacts a JOIN general_artifact_sequence s ON s.artifact_id=a.id WHERE a.issue_id=? AND a.kind='ExecutionResultReport/v1' ORDER BY s.sequence DESC LIMIT 1",(issue["id"],)).fetchone()
        result_assessment={"report_status":"NOT_REPORTED","verification_status":"NOT_VERIFIED","result_id":None,"verification_id":None,"execution_failure_assessment":"NOT_DETERMINABLE_FROM_POSITIVE_RECEIPTS"}
        if result_row is not None:
            result_body=self.artifact(conn,result_row["id"])["body"]
            verification_row=conn.execute("SELECT a.id FROM general_artifacts a JOIN general_artifact_sequence s ON s.artifact_id=a.id WHERE a.issue_id=? AND a.kind='ExecutionResultVerification/v1' ORDER BY s.sequence DESC LIMIT 1",(issue["id"],)).fetchone()
            result_assessment.update({"report_status":result_body["status"],"result_id":result_row["id"]})
            if verification_row is not None:
                verification_body=self.artifact(conn,verification_row["id"])["body"]
                if verification_body["result_id"]!=result_row["id"] or verification_body["report_fingerprint"]!=fingerprint([result_row["id"],result_body]): raise ValueError("execution result verification is not bound to exact report")
                result_assessment.update({"verification_status":verification_body["status"],"verification_id":verification_row["id"],"execution_failure_assessment":("INDEPENDENTLY_CONFIRMED_"+result_body["status"] if verification_body["status"]=="CONFIRMED" else "INDEPENDENTLY_REJECTED_RESULT")})
        if json.loads(issue["body"]).get("execution_result_policy") == "REQUIRED_INDEPENDENT_V1":
            if result_assessment["result_id"] is None:
                raise ValueError("new decision lifecycle requires a signed responsibility-level execution result before measurement")
            if result_assessment["verification_id"] is None:
                raise ValueError("new decision lifecycle requires independent verification of the exact execution result before measurement")
            if result_assessment["verification_status"] != "CONFIRMED":
                raise ValueError("new decision lifecycle cannot measure an independently rejected execution result")
        execution_assessment = {
            "dispatch_status": "OUTBOX_PUBLISHED",
            "acknowledgement_status": acknowledgement["status"],
            "executor_claim_status": executor_claim["status"],
            "independent_corroboration_status": corroboration["status"],
            "dispatch_at": execution["sent_at"],
            "acknowledged_at": acknowledgement["receipt"]["occurred_at"],
            "executor_claim_at": executor_claim["receipt"]["occurred_at"],
            "independently_corroborated_at": corroboration["receipt"]["occurred_at"],
            "deadline": request["deadline"],
            "acknowledgement_and_claim_within_deadline": (
                utc(acknowledgement["receipt"]["occurred_at"]) <= utc(request["deadline"])
                and utc(executor_claim["receipt"]["occurred_at"]) <= utc(request["deadline"])),
            "execution_completion_semantics": ("INDEPENDENTLY_VERIFIED_EXECUTION_RESULT" if result_assessment["verification_status"] == "CONFIRMED" else "NOT_VERIFIED_BY_RECEIPT_CONTRACT"),
            "execution_failure_assessment": result_assessment["execution_failure_assessment"],
            "result_report_status": result_assessment["report_status"],
            "result_verification_status": result_assessment["verification_status"],
            "execution_result_id": result_assessment["result_id"],
            "execution_result_verification_id": result_assessment["verification_id"]
        }
        is_general = "entity_type" in measurement
        if is_general:
            value, observations = collect(self.brain,conn,measurement,data.get("evidence_ids"),issue["company"],after)
            measured = {"observed_value":str(value),"observed_on":observations[-1]["day"],
                        "evidence_ids":[r["evidence_id"] for r in observations],
                        "evidence_kind":"entity_observation","observations":observations,
                        "data_sufficiency":"ALL_REQUIRED_DAYS_OBSERVED"}
        else:
            record = self.brain.evidence(conn, data["evidence_id"], "business_actual")
            require_authority(self.brain, conn, record, "business_actual")
            actual = record["data"]
            if (actual["company"] != issue["company"] or actual["product"] != measurement["subject"]
                    or actual["metric"] != measurement["metric"] or actual["unit"] != measurement["unit"]
                    or not measurement["start"] <= actual["day"] <= measurement["end"]):
                raise ValueError("observed actual does not match the approved subject, metric, unit or period")
            if actual["day"] < utc(after).date().isoformat():
                raise ValueError("measurement precedes corroborated execution")
            value = Decimal(actual["units"])
            measured = {"observed_value":actual["units"],"observed_on":actual["day"],"evidence_id":record["id"]}
        if not isinstance(data["external_factors"], list) or len(data["external_factors"]) > 20:
            raise ValueError("external factors must be an explicit list")
        external_factor_evidence = []
        for factor in data["external_factors"]:
            check_fields(factor, "description evidence_ids")
            label(factor["description"])
            if not isinstance(factor["evidence_ids"], list) or not factor["evidence_ids"]:
                raise ValueError("each declared external factor requires linked evidence")
            records = Intelligence(self.brain)._evidence(conn, factor["evidence_ids"])
            external_factor_evidence.append({
                "description": factor["description"],
                "evidence_ids": list(factor["evidence_ids"]),
                "evidence_count": len(records),
                "evidence_linked": True,
                "impact_attribution": "NOT_ESTABLISHED"
            })
        with localcontext() as context:
            context.prec = 64
            deltas = {field: str(value - number(measurement[field],signed=is_general)) for field in ("baseline", "target", "expected")}
        expected_delta = value - number(measurement["expected"], signed=is_general)
        if result_assessment["verification_status"] == "CONFIRMED" and expected_delta != 0:
            deviation_classification = "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_" + result_assessment["report_status"]
        elif result_assessment["verification_status"] == "CONFIRMED":
            deviation_classification = "NO_EXPECTED_VALUE_DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_" + result_assessment["report_status"]
        elif expected_delta == 0:
            deviation_classification = "NO_EXPECTED_VALUE_DEVIATION"
        elif external_factor_evidence:
            deviation_classification = "DEVIATION_WITH_EXTERNAL_FACTOR_EVIDENCE"
        else:
            deviation_classification = "DEVIATION_WITHOUT_EXTERNAL_FACTOR_EVIDENCE"
        diagnosis = {
            "classification": deviation_classification,
            "observed_minus_expected": str(expected_delta),
            "execution": execution_assessment,
            "external_factor_evidence": external_factor_evidence,
            "estimation_error": {
                "status": ("NOT_ISOLATED_CONFIRMED_EXECUTION" if result_assessment["verification_status"] == "CONFIRMED" and result_assessment["report_status"] in ("FAILED", "NOT_EXECUTED", "DELAYED", "PARTIALLY_COMPLETED") else "CANDIDATE_ONLY" if expected_delta != 0 else "NO_DEVIATION_OBSERVED"),
                "interpretation": ("A deviation coincides with independently confirmed execution failure, delay or partial completion; estimation error is not isolated." if result_assessment["verification_status"] == "CONFIRMED" and result_assessment["report_status"] in ("FAILED", "NOT_EXECUTED", "DELAYED", "PARTIALLY_COMPLETED") else "A deviation from the estimate is observed; estimation error is not isolated from execution or external effects." if expected_delta != 0 else "Observed value matches the expected value."),
                "causal_attribution": "NOT_ESTABLISHED"
            },
            "evidence_limitations": [
                "Signed execution receipts prove receipt-chain assertions, not semantic completion of assigned responsibilities.",
                "External-factor evidence establishes a documented factor, not its quantified causal contribution.",
                "A forecast deviation alone does not establish model error."
            ]
        }
        return self._save(conn, issue, "OutcomeMeasurement/v1",
                          {"measurement": measurement, **measured, "corroboration_id": execution["corroboration_id"],
                           "deltas": deltas, "external_factors": data["external_factors"],
                           "external_factor_evidence": external_factor_evidence,
                           "execution_assessment": execution_assessment,
                           "outcome_diagnosis": diagnosis,
                           "uncertainty": label(data["uncertainty"]), "attributed_impact": None,
                           "portfolio_context": portfolio_context})

    def close(self, conn, actor, issue, decision, data):
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        outcome = self._latest(conn, issue, "OutcomeMeasurement/v1")
        require_objects_current(conn, outcome["id"])
        return self._save(conn, issue, "OutcomeReview/v1", {"reviewer": actor, "measurement_id": outcome["id"]})

    @staticmethod
    def _active(conn, company, classification, *, through_sequence=None,
                verify_current=True):
        """Replay the immutable learning ledger at the requested sequence."""
        if through_sequence is not None and (
            type(through_sequence) is not int or through_sequence < 0
        ):
            raise ValueError("learning replay sequence limit is invalid")

        expected = None
        limit_sql = "" if through_sequence is None else " AND s.sequence<=?"
        args = (company,) if through_sequence is None else (
            company, through_sequence
        )

        events = conn.execute(
            "SELECT a.id,a.kind,a.body,s.sequence "
            "FROM general_artifacts a "
            "JOIN management_issues i ON i.id=a.issue_id "
            "JOIN general_artifact_sequence s ON s.artifact_id=a.id "
            "WHERE i.company=? AND a.kind IN "
            "('LearningPublication/v1','LearningRollback/v1')" +
            limit_sql + " ORDER BY s.sequence",
            args,
        ).fetchall()

        for event in events:
            try:
                body = json.loads(event["body"])
                if not isinstance(body, dict):
                    raise ValueError("invalid lifecycle event body")

                proposal_id = body["proposal_id"]
                if not isinstance(proposal_id, str) or not proposal_id:
                    raise ValueError("invalid proposal reference")

                proposal = conn.execute(
                    "SELECT a.body,i.company,s.sequence "
                    "FROM general_artifacts a "
                    "JOIN management_issues i ON i.id=a.issue_id "
                    "JOIN general_artifact_sequence s ON s.artifact_id=a.id "
                    "WHERE a.id=? AND a.kind='LearningProposal/v1'",
                    (proposal_id,),
                ).fetchone()

                if (proposal is None or proposal["company"] != company
                        or proposal["sequence"] >= event["sequence"]):
                    raise ValueError("unknown, foreign or future proposal")

                lesson = json.loads(proposal["body"])
                if not isinstance(lesson, dict):
                    raise ValueError("invalid proposal body")
                if lesson.get("track") != "issue_advisory/v1":
                    raise ValueError("unsupported lesson track")
                if lesson.get("classification") != classification:
                    continue

                if event["kind"] == "LearningPublication/v1":
                    if lesson.get("replaces") != expected:
                        raise ValueError("broken publication predecessor chain")
                    expected = proposal_id
                    continue

                restored = body.get("restored")
                status = body.get("restore_status")
                predecessor = lesson.get("replaces")

                if expected != proposal_id:
                    raise ValueError("rollback does not target active lesson")
                if status not in (
                    "PREVIOUS_LESSON_RESTORED",
                    "PREVIOUS_LESSON_NOT_CURRENT",
                    "NO_PREDECESSOR",
                ):
                    raise ValueError("unknown rollback restoration status")

                if status == "PREVIOUS_LESSON_RESTORED":
                    if predecessor is None or restored != predecessor:
                        raise ValueError("restored lesson is a non-predecessor")
                elif status == "PREVIOUS_LESSON_NOT_CURRENT":
                    if predecessor is None or restored is not None:
                        raise ValueError("non-current predecessor status is inconsistent")
                elif predecessor is not None or restored is not None:
                    raise ValueError("no-predecessor status is inconsistent")

                expected = restored

            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                raise ValueError("malformed learning lifecycle ledger") from exc

        if not verify_current:
            return expected

        row = conn.execute(
            "SELECT lesson_id FROM active_issue_lessons "
            "WHERE company=? AND classification=?",
            (company, classification),
        ).fetchone()
        actual = row["lesson_id"] if row else None

        if actual != expected:
            raise ValueError(
                "active learning index disagrees with immutable lifecycle ledger"
            )
        return actual


    def _learning_chain(self, conn, issue, proposal):
        body = proposal["body"]
        outcome = self.artifact(conn, body["outcome_id"])
        review = self.artifact(conn, body["review_id"])
        basis = body.get("learning_basis")
        if (outcome["kind"] != "OutcomeMeasurement/v1"
                or review["kind"] != "OutcomeReview/v1"
                or outcome["issue_id"] != issue["id"]
                or review["issue_id"] != issue["id"]
                or outcome["decision_id"] != issue["decision_id"]
                or review["decision_id"] != issue["decision_id"]
                or review["body"].get("measurement_id") != outcome["id"]
                or (basis is not None and (
                    not isinstance(basis, dict)
                    or basis.get("outcome_id") != outcome["id"]
                    or basis.get("review_id") != review["id"]))):
            raise ValueError("learning proposal must reference the exact reviewed outcome for this issue")
        latest_outcome = self._latest(conn, issue, "OutcomeMeasurement/v1")
        if latest_outcome["id"] != outcome["id"]:
            raise ValueError("learning proposal outcome is no longer the current measured outcome")
        return outcome, review

    def learn(self, conn, actor, issue, decision, data):
        self._assigned(conn, issue, actor)
        if data["priority"] not in ("low", "medium", "high"):
            raise ValueError("invalid advisory priority")
        outcome = self._latest(conn, issue, "OutcomeMeasurement/v1")
        require_objects_current(conn, outcome["id"])
        review = self._latest(conn, issue, "OutcomeReview/v1")
        if (review["issue_id"] != issue["id"]
                or review["decision_id"] != outcome["decision_id"]
                or review["body"].get("measurement_id") != outcome["id"]):
            raise ValueError("learning requires an outcome review bound to the exact measured outcome")
        classification = json.loads(issue["body"])["classification"]
        quality_assessment = None
        quality_snapshot_id = data.get("quality_input_snapshot_id")
        if decision["trace"].get("integration_status") == "COMPLETE" and quality_snapshot_id is None:
            raise ValueError("integrated decisions require measured decision-quality evidence before learning")
        if quality_snapshot_id is not None:
            saved = conn.execute("SELECT body FROM intelligence_snapshots WHERE id=?",
                                 (quality_snapshot_id,)).fetchone()
            if saved is None:
                raise ValueError("unknown decision quality learning snapshot")
            quality_body = json.loads(saved["body"])
            if (fingerprint(quality_body) != quality_snapshot_id
                    or quality_body.get("kind") != "decision_learning_input/v1"
                    or quality_body.get("company") != issue["company"]
                    or quality_body.get("inputs", {}).get("decision_id") != decision["trace"]["decision_id"]
                    or quality_body.get("inputs", {}).get("decision_checksum") != decision["hash"]
                    or quality_body.get("inputs", {}).get("outcome_artifact_id") != outcome["id"]):
                raise ValueError("decision quality snapshot does not match this management outcome")
            quality_assessment = {"snapshot_id": quality_snapshot_id,
                                  "snapshot_hash": fingerprint(quality_body),
                                  "body": quality_body["result"]}
        return self._save(conn, issue, "LearningProposal/v1",
                          {"proposer": actor, "track": "issue_advisory/v1", "classification": classification,
                           "outcome_id": outcome["id"], "review_id": review["id"], "lesson": label(data["lesson"]),
                           "priority": data["priority"], "replaces": self._active(conn, issue["company"], classification),
                           "portfolio_context": outcome["body"].get("portfolio_context"),
                           "learning_basis": build_learning_basis(
                               outcome["body"], outcome["id"], review["id"], quality_snapshot_id
                           ),
                           "quality_assessment": quality_assessment})

    def approve_learning(self, conn, actor, issue, decision, data):
        proposal = self._latest(conn, issue, "LearningProposal/v1")
        if actor == proposal["body"]["proposer"]:
            raise PermissionError("separate learning reviewer required")
        outcome, review = self._learning_chain(conn, issue, proposal)
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        quality = proposal["body"].get("quality_assessment")
        if quality is not None:
            saved = conn.execute("SELECT body FROM intelligence_snapshots WHERE id=?",
                                 (quality["snapshot_id"],)).fetchone()
            if (saved is None or fingerprint(json.loads(saved["body"])) != quality["snapshot_hash"]
                    or quality["snapshot_hash"] != quality["snapshot_id"]):
                raise ValueError("learning quality evidence snapshot integrity failure")
        validate_evidence(self.brain,conn,outcome["body"])
        return self._save(conn, issue, "LearningApproval/v1",
                          {"proposal_id": proposal["id"], "reviewer": actor, "validation": "closed-outcome-evidence/v1"})

    def publish_learning(self, conn, actor, issue, decision, data):
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        proposal = self._latest(conn, issue, "LearningProposal/v1")
        approval = self._latest(conn, issue, "LearningApproval/v1")
        lesson = proposal["body"]
        outcome, review = self._learning_chain(conn, issue, proposal)
        if (approval["kind"] != "LearningApproval/v1"
                or approval["issue_id"] != issue["id"]
                or approval["decision_id"] != proposal["decision_id"]
                or approval["body"].get("proposal_id") != proposal["id"]
                or not isinstance(approval["body"].get("reviewer"), str)
                or not approval["body"]["reviewer"]
                or approval["body"]["reviewer"] == lesson["proposer"]
                or approval["body"].get("validation") != "closed-outcome-evidence/v1"
                or self._active(conn, issue["company"], lesson["classification"]) != lesson["replaces"]):
            raise ValueError("learning approval, proposal or active lesson baseline is inconsistent")
        validate_evidence(self.brain,conn,outcome["body"])
        conn.execute("INSERT INTO active_issue_lessons VALUES (?,?,?) ON CONFLICT(company,classification)"
                     " DO UPDATE SET lesson_id=excluded.lesson_id",
                     (issue["company"], lesson["classification"], proposal["id"]))
        return self._save(conn, issue, "LearningPublication/v1", {"proposal_id": proposal["id"], "publisher": actor})

    def rollback_learning(self, conn, actor, issue, decision, data):
        if self.brain.require_interest_declaration:
            DecisionInterests(self.brain).require_unconflicted(
                conn, actor, decision["trace"]["decision_id"], decision["hash"], issue["company"])
        proposal = self._latest(conn, issue, "LearningProposal/v1")
        lesson = proposal["body"]
        if self._active(conn, issue["company"], lesson["classification"]) != proposal["id"]:
            raise ValueError("advisory lesson no longer active")
        restored = lesson["replaces"]
        restore_status = "NO_PREDECESSOR"
        if restored:
            try:
                previous = self.artifact(conn, restored)
                if (previous["kind"] != "LearningProposal/v1"
                        or previous["body"].get("track") != "issue_advisory/v1"
                        or previous["body"].get("classification") != lesson["classification"]):
                    raise ValueError("previous lesson identity or classification mismatch")
                previous_issue = self.issue(conn, previous["issue_id"])
                if previous_issue["company"] != issue["company"]:
                    raise ValueError("previous lesson belongs to another company")
                previous_outcome, _ = self._learning_chain(conn, previous_issue, previous)
                require_objects_current(conn, restored)
                validate_evidence(self.brain, conn, previous_outcome["body"])
                published = conn.execute(
                    "SELECT 1 FROM general_artifacts WHERE issue_id=? AND kind='LearningPublication/v1' "
                    "AND json_extract(body, '$.proposal_id')=? LIMIT 1",
                    (previous["issue_id"], restored),
                ).fetchone()
                if published is None:
                    raise ValueError("previous lesson has no publication record")
            except (ValueError, PermissionError):
                # A historical lesson remains immutable, but an invalid predecessor
                # must never be reactivated by rollback.
                restored = None
                restore_status = "PREVIOUS_LESSON_NOT_CURRENT"
            else:
                restore_status = "PREVIOUS_LESSON_RESTORED"
        if restored:
            conn.execute("UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
                         (restored, issue["company"], lesson["classification"]))
        else:
            conn.execute("DELETE FROM active_issue_lessons WHERE company=? AND classification=?",
                         (issue["company"], lesson["classification"]))
        return self._save(conn, issue, "LearningRollback/v1",
                          {"proposal_id": proposal["id"], "restored": restored,
                           "restore_status": restore_status, "reviewer": actor})
