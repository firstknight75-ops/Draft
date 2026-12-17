"""Keep pre-execution review and post-execution measurements independent."""
from decimal import Decimal, localcontext
import json

from .reconciliation import require_objects_current
from .data import fingerprint
from .intelligence import Intelligence, snapshot
from .operations import Cases
from .interests import DecisionInterests

RUBRIC = {"evidence", "assumptions", "alternatives", "risk", "policy", "traceability"}
RATINGS = {"ADEQUATE", "WEAK", "UNKNOWN", "NOT_ASSESSABLE"}


class Quality(Intelligence):
    def review(self, actor, workflow_id, ratings, rationale):
        self.brain.require(actor, "reviewer")
        if (not isinstance(ratings, dict) or ratings.keys() != RUBRIC
                or any(value not in RATINGS for value in ratings.values())
                or not isinstance(rationale, str) or not rationale.strip()):
            raise ValueError("review requires six independent ratings and rationale")
        with self.brain.db.transaction() as conn:
            row = self._workflow(conn, workflow_id)
            require_objects_current(conn, row["decision_id"])
            if row["state"] not in ("RECOMMENDED", "APPROVED"):
                raise ValueError("quality snapshot must be recorded before execution")
            decision = conn.execute("SELECT checksum,trace FROM decisions WHERE id=?", (row["decision_id"],)).fetchone()
            trace = json.loads(decision["trace"])
            if fingerprint(trace) != decision["checksum"]:
                raise ValueError("decision integrity check failed")
            company = trace["evidence"]["data"]["company"]
            if self.brain.require_interest_declaration:
                DecisionInterests(self.brain).require_unconflicted(
                    conn, actor, row["decision_id"], decision["checksum"], company)
            self._scope(actor, company)
            if conn.execute("SELECT 1 FROM decision_quality_reviews WHERE decision_id=?",
                            (row["decision_id"],)).fetchone():
                raise ValueError("quality snapshot already recorded")
            result = snapshot(self.brain, conn, actor, "decision_quality/v1", company,
                              {"workflow_id": workflow_id, "decision_checksum": decision["checksum"],
                               "rubric": "decision-quality-six-dimensions/v1", "reviewer": actor},
                              {"ratings": ratings, "rationale": rationale})
            conn.execute("INSERT INTO decision_quality_reviews VALUES (?,?)", (row["decision_id"], result["version"]))
            return result

    def measure(self, actor, workflow_id, request_id, external_factors, attribution,
                rationale, forecast_version=None, actual_evidence_ids=None):
        """Append an immutable realized-outcome receipt; never revise decision-time quality."""
        self.brain.require(actor, "auditor")
        if (not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128
                or not isinstance(rationale, str) or not rationale.strip()
                or attribution not in ("RESOLVED", "UNRESOLVED", "UNKNOWN")
                or not isinstance(external_factors, list) or len(external_factors) > 50):
            raise ValueError("invalid realized-outcome measurement contract")
        if (forecast_version is None) != (actual_evidence_ids is None):
            raise ValueError("forecast version and actual evidence must be supplied together")
        if attribution == "RESOLVED" and not external_factors:
            raise ValueError("resolved attribution requires documented external factors")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            row = self._workflow(conn, workflow_id)
            if row["state"] != "OUTCOME_EVALUATED" or not row["case_id"]:
                raise ValueError("measured decision outcome is required before quality assessment")
            frozen_quality = conn.execute(
                "SELECT snapshot_id FROM decision_quality_reviews WHERE decision_id=?",
                (row["decision_id"],)).fetchone()
            if frozen_quality is None:
                raise ValueError("decision-time quality review is required before outcome measurement")
            decision = conn.execute("SELECT checksum,trace FROM decisions WHERE id=?",
                                    (row["decision_id"],)).fetchone()
            trace = json.loads(decision["trace"])
            if fingerprint(trace) != decision["checksum"]:
                raise ValueError("decision integrity check failed")
            require_objects_current(conn, row["decision_id"])
            company = trace["evidence"]["data"]["company"]
            self._scope(actor, company)
            if self.brain.require_interest_declaration:
                DecisionInterests(self.brain).require_unconflicted(
                    conn, actor, row["decision_id"], decision["checksum"], company)
            case = conn.execute("SELECT * FROM management_cases WHERE id=?", (row["case_id"],)).fetchone()
            outcome = Cases(self.brain)._outcome(conn, case, case["outcome_id"], verify_authority=True)
            factors = []
            for item in external_factors:
                if (not isinstance(item, dict) or item.keys() != {"factor", "evidence_ids"}
                        or not isinstance(item["factor"], str) or not item["factor"].strip()
                        or len(item["factor"]) > 512
                        or not isinstance(item["evidence_ids"], list) or not item["evidence_ids"]
                        or len(item["evidence_ids"]) > 100
                        or len(item["evidence_ids"]) != len(set(item["evidence_ids"]))):
                    raise ValueError("each external factor requires bounded, unique supporting evidence")
                records = self._evidence(conn, item["evidence_ids"])
                if any(record["data"]["company"] != company for record in records):
                    raise PermissionError("external factor evidence belongs to another company")
                factors.append({"factor": item["factor"], "evidence_ids": sorted(item["evidence_ids"])})
            factors.sort(key=lambda item: (item["factor"], item["evidence_ids"]))
            forecast_accuracy = {"status": "NOT_ASSESSABLE", "reason": "NO_LINKED_FORECAST"}
            if forecast_version is not None:
                from .forecast import Forecasts
                forecasts = Forecasts(self.brain)
                forecast = forecasts.read(actor, forecast_version)
                source = trace["evidence"]["data"]
                if forecast["subject"][:2] != [source.get("company"), source.get("product")]:
                    raise ValueError("forecast subject does not match the decision subject")
                scored = forecasts._score(conn, forecast_version, actual_evidence_ids)
                if scored["unmatched_forecast_days"] != 0:
                    raise ValueError("actual evidence must cover the complete forecast horizon")
                forecast_accuracy = {"status": "ASSESSABLE", "forecast_version": forecast_version,
                                      "actual_evidence_ids": sorted(actual_evidence_ids),
                                      "metrics": scored["metrics"],
                                      "unit": "units", "horizon": len(forecast["forecast"])}
            execution_evidence_id = (row["execution_evidence_id"]
                                      if "execution_evidence_id" in row.keys() else None)
            result = {
                "decision_id": row["decision_id"], "decision_checksum": decision["checksum"],
                "outcome_evidence_id": case["outcome_id"],
                "expected_target": outcome["expected"], "actual": outcome["actual"],
                "target_delta": str(Decimal(outcome["actual"]) - Decimal(outcome["expected"])),
                "execution": {"reference": row["execution_ref"],
                             "signed_evidence_id": execution_evidence_id,
                             "status": "SIGNED_SOURCE_VERIFIED" if execution_evidence_id else
                             ("OPERATOR_ATTESTED" if row["execution_ref"] else "NOT_RECORDED")},
                "forecast_accuracy": forecast_accuracy, "external_factors": factors,
                "attribution": attribution, "rationale": rationale,
                "learning_input": {"decision_id": row["decision_id"],
                                   "decision_checksum": decision["checksum"],
                                   "target_delta": str(Decimal(outcome["actual"]) - Decimal(outcome["expected"])),
                                   "execution_reference": row["execution_ref"],
                                   "execution_evidence_id": execution_evidence_id,
                                   "forecast_accuracy": forecast_accuracy,
                                   "external_factors": factors, "attribution": attribution,
                                   "learning_policy_publication": "NOT_AUTHORIZED"}
            }
            learning_body = result["learning_input"]
            learning_snapshot = snapshot(
                self.brain, conn, actor, "decision_learning_input/v1", company,
                {"workflow_id": workflow_id, "decision_checksum": decision["checksum"],
                 "outcome_evidence_id": case["outcome_id"]}, learning_body)
            result["learning_input"] = {
                "snapshot_id": learning_snapshot["version"],
                "state": "AWAITING_LEARNING_REVIEW",
                "policy_publication": "NOT_AUTHORIZED"
            }
            digest = fingerprint([row["decision_id"], request_id, result])
            saved = conn.execute("SELECT details FROM journal WHERE action='decision_quality_outcome' "
                                 "AND reference=? ORDER BY sequence", (row["decision_id"],)).fetchall()
            for entry in saved:
                body = json.loads(entry["details"])
                if body.get("request_id") == request_id:
                    if body.get("digest") != digest:
                        raise ValueError("quality request identifier reused with different input")
                    return body["result"]
            if saved:
                raise ValueError("realized outcome quality is immutable once recorded")
            self.brain.event(conn, actor, "learning_proposal_input", row["decision_id"],
                             {"snapshot_id": learning_snapshot["version"],
                              "state": "AWAITING_LEARNING_REVIEW",
                              "policy_publication": "NOT_AUTHORIZED"})
            self.brain.event(conn, actor, "decision_quality_outcome", row["decision_id"],
                             {"request_id": request_id, "digest": digest, "result": result})
            return result

    def report(self, actor, workflow_id):
        self.brain.require(actor, "reviewer", "auditor")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            row = self._workflow(conn, workflow_id)
            selected = conn.execute("SELECT snapshot_id FROM decision_quality_reviews WHERE decision_id=?",
                                    (row["decision_id"],)).fetchone()
            outcome = None
            if row["state"] == "OUTCOME_EVALUATED":
                case = conn.execute("SELECT * FROM management_cases WHERE id=?", (row["case_id"],)).fetchone()
                actual = Cases(self.brain)._outcome(conn, case, case["outcome_id"])
                self._scope(actor, actual["company"])
                outcome = {"expected": actual["expected"], "actual": actual["actual"],
                           "delta": str(Decimal(actual["actual"]) - Decimal(actual["expected"])),
                           "evidence_id": case["outcome_id"], "external_factors": "UNKNOWN",
                           "attribution": "UNRESOLVED",
                           "forecast_accuracy": {"status": "NOT_ASSESSABLE",
                                                 "reason": "NO_LINKED_FORECAST"}}
                measured = conn.execute(
                    "SELECT details FROM journal WHERE action='decision_quality_outcome' "
                    "AND reference=? ORDER BY sequence DESC LIMIT 1", (row["decision_id"],)).fetchone()
                if measured:
                    receipt = json.loads(measured["details"])
                    if fingerprint([row["decision_id"], receipt["request_id"], receipt["result"]]) != receipt["digest"]:
                        raise ValueError("realized outcome quality integrity check failed")
                    outcome = receipt["result"]
            keys = row.keys()
            receipt = row["execution_evidence_id"] if "execution_evidence_id" in keys else None
            return {"quality_at_decision": self.read(actor, selected["snapshot_id"]) if selected else None,
                    "outcome": outcome, "execution": {"reference": row["execution_ref"],
                    "signed_evidence_id": receipt, "status": "SIGNED_SOURCE_VERIFIED" if receipt else
                    ("OPERATOR_ATTESTED" if row["execution_ref"] else "NOT_RECORDED")}}

    def review_decision(self, actor, decision_id, ratings, rationale):
        """Freeze decision-time quality for a general management decision."""
        self.brain.require(actor, "reviewer")
        if (not isinstance(ratings, dict) or ratings.keys() != RUBRIC
                or any(value not in RATINGS for value in ratings.values())
                or not isinstance(rationale, str) or not rationale.strip()):
            raise ValueError("review requires six independent ratings and rationale")
        with self.brain.db.transaction() as conn:
            row = conn.execute(
                "SELECT d.checksum,d.trace,r.proposer,i.company,i.stage FROM decisions d "
                "JOIN general_decision_revisions r ON r.id=d.id "
                "JOIN management_issues i ON i.id=r.issue_id WHERE d.id=?", (decision_id,)).fetchone()
            if row is None or row["stage"] not in ("PROPOSED", "APPROVED"):
                raise ValueError("management decision quality must be frozen before execution")
            trace = json.loads(row["trace"])
            if (fingerprint(trace) != row["checksum"] or trace.get("contract") != "DecisionRevision/v1"
                    or trace.get("decision_id") != decision_id or trace.get("company") != row["company"]):
                raise ValueError("management decision trace integrity failure")
            require_objects_current(conn, decision_id)
            if actor == row["proposer"]:
                raise PermissionError("independent reviewer required")
            self._scope(actor, row["company"])
            if self.brain.require_interest_declaration:
                DecisionInterests(self.brain).require_unconflicted(
                    conn, actor, decision_id, row["checksum"], row["company"])
            for alternative in trace.get("alternatives", {}).values():
                self._evidence(conn, alternative.get("evidence_ids", []))
            if conn.execute("SELECT 1 FROM decision_quality_reviews WHERE decision_id=?",
                            (decision_id,)).fetchone():
                raise ValueError("decision-time quality snapshot already recorded")
            result = snapshot(self.brain, conn, actor, "decision_quality/v1", row["company"],
                              {"decision_id": decision_id, "decision_checksum": row["checksum"],
                               "rubric": "decision-quality-six-dimensions/v1",
                               "reviewer": actor, "workflow": "management"},
                              {"ratings": ratings, "rationale": rationale})
            conn.execute("INSERT INTO decision_quality_reviews VALUES (?,?)",
                         (decision_id, result["version"]))
            return result

    def measure_decision(self, actor, decision_id, request_id, external_factors, attribution, rationale):
        """Measure a management outcome without revising its frozen decision-time quality."""
        self.brain.require(actor, "auditor")
        if (not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128
                or not isinstance(rationale, str) or not rationale.strip()
                or attribution not in ("RESOLVED", "UNRESOLVED", "UNKNOWN")
                or not isinstance(external_factors, list) or len(external_factors) > 50):
            raise ValueError("invalid management realized-outcome measurement contract")
        if attribution == "RESOLVED" and not external_factors:
            raise ValueError("resolved attribution requires documented external factors")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            row = conn.execute(
                "SELECT d.checksum,d.trace,r.issue_id,i.company,i.stage FROM decisions d "
                "JOIN general_decision_revisions r ON r.id=d.id "
                "JOIN management_issues i ON i.id=r.issue_id WHERE d.id=?", (decision_id,)).fetchone()
            if row is None or row["stage"] not in (
                    "MEASURED", "CLOSED", "LEARNING_PROPOSED", "LEARNING_APPROVED", "LEARNING_ACTIVE"):
                raise ValueError("management outcome must be measured before quality assessment")
            trace = json.loads(row["trace"])
            if (fingerprint(trace) != row["checksum"] or trace.get("contract") != "DecisionRevision/v1"
                    or trace.get("decision_id") != decision_id or trace.get("company") != row["company"]):
                raise ValueError("management decision trace integrity failure")
            require_objects_current(conn, decision_id)
            self._scope(actor, row["company"])
            if self.brain.require_interest_declaration:
                DecisionInterests(self.brain).require_unconflicted(
                    conn, actor, decision_id, row["checksum"], row["company"])
            if conn.execute("SELECT 1 FROM decision_quality_reviews WHERE decision_id=?",
                            (decision_id,)).fetchone() is None:
                raise ValueError("decision-time quality must be frozen before outcome measurement")
            from .management import Management
            manager = Management(self.brain)
            issue = manager.issue(conn, row["issue_id"])
            outcome = manager._latest(conn, issue, "OutcomeMeasurement/v1")
            outcome_body = outcome["body"]
            if outcome_body.get("measurement") != trace.get("measurement"):
                raise ValueError("measured outcome does not match the approved decision measurement")
            evidence_ids = outcome_body.get("evidence_ids") or [outcome_body.get("evidence_id")]
            evidence_ids = [item for item in evidence_ids if item]
            if not evidence_ids:
                raise ValueError("measured outcome lacks source evidence")
            evidence_kind = outcome_body.get("evidence_kind", "business_actual")
            self._evidence(conn, evidence_ids, evidence_kind)
            factors = []
            for item in external_factors:
                if (not isinstance(item, dict) or item.keys() != {"factor", "evidence_ids"}
                        or not isinstance(item["factor"], str) or not item["factor"].strip()
                        or not isinstance(item["evidence_ids"], list) or not item["evidence_ids"]):
                    raise ValueError("each external factor requires supporting evidence")
                records = self._evidence(conn, item["evidence_ids"])
                if any(record["data"]["company"] != row["company"] for record in records):
                    raise PermissionError("external factor evidence belongs to another company")
                factors.append({"factor": item["factor"], "evidence_ids": sorted(item["evidence_ids"])})
            factors.sort(key=lambda item: (item["factor"], item["evidence_ids"]))
            execution_row = conn.execute(
                "SELECT request_id,acknowledgement_id,claim_id,corroboration_id "
                "FROM management_execution WHERE issue_id=?", (row["issue_id"],)).fetchone()
            if execution_row is None or not execution_row["corroboration_id"]:
                raise ValueError("independently corroborated execution is required")
            corroboration = manager.artifact(conn, execution_row["corroboration_id"])
            execution_reference = corroboration["body"]["receipt"]["external_reference"]
            expected = Decimal(outcome_body["measurement"]["expected"])
            actual = Decimal(outcome_body["observed_value"])
            delta = actual - expected
            forecast_accuracy = {"status": "NOT_ASSESSABLE",
                                 "reason": "NO_LINKED_MULTI_PERIOD_FORECAST"}
            forecast_version = trace.get("forecast_version")
            if forecast_version is not None:
                from .forecast import Forecasts

                forecasts = Forecasts(self.brain)
                forecast = forecasts.read(actor, forecast_version)
                scored = forecasts._score(conn, forecast_version, evidence_ids)
                if scored["unmatched_forecast_days"]:
                    forecast_accuracy = {"status": "NOT_ASSESSABLE", "reason": "INCOMPLETE_HORIZON",
                                         "forecast_version": forecast_version}
                else:
                    forecast_accuracy = {"status": "ASSESSABLE", "forecast_version": forecast_version,
                                         "actual_evidence_ids": scored["actual_evidence_ids"],
                                         "metrics": scored["metrics"], "unit": trace["measurement"]["unit"],
                                         "horizon": len(forecast["forecast"])}
            learning_body = {
                "decision_id": decision_id, "decision_checksum": row["checksum"],
                "outcome_artifact_id": outcome["id"], "outcome_evidence_ids": evidence_ids,
                "expected": str(expected), "actual": str(actual), "target_delta": str(delta),
                "execution_reference": execution_reference,
                "execution_corroboration_id": execution_row["corroboration_id"],
                "forecast_accuracy": forecast_accuracy, "external_factors": factors,
                "attribution": attribution, "learning_policy_publication": "NOT_AUTHORIZED"
            }
            learning_snapshot = snapshot(
                self.brain, conn, actor, "decision_learning_input/v1", row["company"],
                {"decision_id": decision_id, "decision_checksum": row["checksum"],
                 "outcome_artifact_id": outcome["id"]}, learning_body)
            result = {
                "decision_id": decision_id, "decision_checksum": row["checksum"],
                "outcome_artifact_id": outcome["id"], "outcome_evidence_ids": evidence_ids,
                "expected": str(expected), "actual": str(actual), "target_delta": str(delta),
                "execution": {"reference": execution_reference,
                              "corroboration_artifact_id": execution_row["corroboration_id"],
                              "status": "INDEPENDENTLY_CORROBORATED"},
                "forecast_accuracy": forecast_accuracy, "external_factors": factors,
                "attribution": attribution, "rationale": rationale,
                "learning_input": {"snapshot_id": learning_snapshot["version"],
                                   "state": "AWAITING_LEARNING_REVIEW",
                                   "policy_publication": "NOT_AUTHORIZED"}
            }
            digest = fingerprint([decision_id, request_id, result])
            saved = conn.execute(
                "SELECT details FROM journal WHERE action='decision_quality_outcome' "
                "AND reference=? ORDER BY sequence", (decision_id,)).fetchall()
            for entry in saved:
                previous = json.loads(entry["details"])
                if previous.get("request_id") == request_id:
                    if previous.get("digest") != digest:
                        raise ValueError("quality request identifier reused with different input")
                    return previous["result"]
            if saved:
                raise ValueError("realized decision quality is immutable once recorded")
            self.brain.event(conn, actor, "learning_proposal_input", decision_id,
                             {"snapshot_id": learning_snapshot["version"],
                              "state": "AWAITING_LEARNING_REVIEW",
                              "policy_publication": "NOT_AUTHORIZED"})
            self.brain.event(conn, actor, "decision_quality_outcome", decision_id,
                             {"request_id": request_id, "digest": digest, "result": result})
            return result

    def report_decision(self, actor, decision_id):
        self.brain.require(actor, "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            row = conn.execute(
                "SELECT d.checksum,d.trace,i.company FROM decisions d "
                "JOIN general_decision_revisions r ON r.id=d.id "
                "JOIN management_issues i ON i.id=r.issue_id WHERE d.id=?", (decision_id,)).fetchone()
            if row is None:
                raise ValueError("unknown management decision")
            trace = json.loads(row["trace"])
            if fingerprint(trace) != row["checksum"]:
                raise ValueError("management decision trace integrity failure")
            self._scope(actor, row["company"])
            selected = conn.execute(
                "SELECT snapshot_id FROM decision_quality_reviews WHERE decision_id=?", (decision_id,)).fetchone()
            measured = conn.execute(
                "SELECT details FROM journal WHERE action='decision_quality_outcome' "
                "AND reference=? ORDER BY sequence DESC LIMIT 1", (decision_id,)).fetchone()
            outcome = None
            if measured:
                receipt = json.loads(measured["details"])
                if fingerprint([decision_id, receipt["request_id"], receipt["result"]]) != receipt["digest"]:
                    raise ValueError("realized decision quality integrity failure")
                outcome = receipt["result"]
            return {"decision_id": decision_id,
                    "quality_at_decision": self.read(actor, selected["snapshot_id"]) if selected else None,
                    "outcome": outcome}

    @staticmethod
    def _workflow(conn, key):
        row = conn.execute("SELECT * FROM decision_workflows WHERE id=?", (key,)).fetchone()
        if row is None or row["decision_id"] is None:
            raise ValueError("unknown evaluated workflow")
        return row
