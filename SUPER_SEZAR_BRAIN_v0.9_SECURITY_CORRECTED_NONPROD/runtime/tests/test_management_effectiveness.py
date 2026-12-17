from pathlib import Path
import sqlite3
import tempfile
import unittest

from rc3.independent.management_effectiveness import ManagementEffectiveness
from rc3.independent.orchestration import WorkflowInbox
from rc3.independent.data import fingerprint, stable
from rc3.util import now_iso
from rc3.independent.store import Brain


class ManagementEffectivenessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.brain = Brain(Path(temporary.name), {
            "operator": "operator", "reviewer": "reviewer", "auditor": "auditor"
        }, initialize=True, company="A")
        self.addCleanup(self.brain.db.close)
        self.service = ManagementEffectiveness(self.brain)

    @staticmethod
    def case(identifier, *, actual=None, state="CLOSED", objective="MINIMUM"):
        return {
            "id": identifier, "decision_id": "decision-" + identifier, "owner": "owner-1",
            "department": "sales", "due_day": "2026-11-20", "target": "100",
            "objective": objective, "state": state, "assigned": True,
            "approved": state in ("APPROVED", "MEASURED", "CLOSED"),
            "executed_at": "2026-11-18T12:00:00Z" if state in ("MEASURED", "CLOSED") else None,
            "outcome_id": "evidence-" + identifier if actual is not None else None,
            "outcome": ({"actual": str(actual), "expected": "100", "day": "2026-11-19",
                         "unit": "units"} if actual is not None else None),
            "outcome_error": None, "workflow_state": "EXECUTED",
            "assigned_at": None, "completed_at": None, "unit": "units", "metric": "target"
        }

    def test_me01_separates_commitments_from_eight_measured_results(self):
        cases = [self.case("C-%02d" % index, actual=value)
                 for index, value in enumerate((110, 105, 100, 99, 80, 120, 130, 90), 1)]
        for item in cases:
            item["executed_at"] = "2026-11-18T12:00:00Z"
        pending = [self.case("C-09", state="APPROVED"), self.case("C-10", state="APPROVED")]
        for item in pending:
            item["workflow_state"] = "APPROVED"
        cases.extend(pending)
        inputs = {"period_start": "2026-11-01", "period_end": "2026-11-30",
                  "as_of": "2026-12-01", "captured": {"cases": cases, "issues": []}}
        result = self.service._compute(inputs)
        self.assertEqual(result["counts"]["planned"], 10)
        self.assertEqual(result["counts"]["planned_cases"], 10)
        self.assertEqual(result["counts"]["assigned"], 10)
        self.assertEqual(result["counts"]["measured"], 8)
        self.assertEqual(result["counts"]["achieved"], 5)
        self.assertEqual(result["counts"]["missed"], 3)
        self.assertEqual(result["counts"]["unmeasured"], 2)
        self.assertEqual(result["plan_vs_execution"]["execution_rate_percent"], "80.00")
        self.assertEqual(result["target_achievement"]["rate_percent"], "62.50")
        self.assertEqual(len(result["unmeasured_or_insufficient"]), 2)

    def test_closed_or_measured_without_execution_receipt_is_not_counted_as_executed(self):
        item = self.case("CLOSED-NO-RECEIPT", actual="110", state="CLOSED")
        item["executed_at"] = None
        result = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": [item], "issues": []}})
        self.assertTrue(result["observations"][0]["measured"])
        self.assertFalse(result["observations"][0]["executed"])
        self.assertEqual(result["counts"]["executed"], 0)

    def test_me02_direction_units_and_zero_denominators(self):
        cases = [
            self.case("MIN-OK", actual="110", objective="MINIMUM"),
            self.case("MIN-MISS", actual="90", objective="MINIMUM"),
            self.case("MAX-OK", actual="90", objective="MAXIMUM"),
            self.case("MAX-MISS", actual="110", objective="MAXIMUM"),
            self.case("ZERO", actual="0", objective="MINIMUM"),
        ]
        result = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": cases, "issues": []}})
        self.assertEqual(result["counts"]["achieved"], 2)
        self.assertEqual(result["counts"]["missed"], 3)
        empty = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": [], "issues": []}})
        self.assertIsNone(empty["plan_vs_execution"]["execution_rate_percent"])
        self.assertIsNone(empty["target_achievement"]["rate_percent"])

    def test_me05_outcome_success_and_external_factor_do_not_prove_causality(self):
        successful = {"id": "I-SUCCESS", "decision_id": "a" * 64, "department": "sales", "owner": "owner-1",
            "state": "CLOSED", "assigned": True, "approved": True, "executed": True,
            "due_day": "2026-11-20",
            "outcome": {"observed_value": "110", "observed_on": "2026-11-19",
                        "external_factors": [{"description": "documented market shock",
                                              "evidence_ids": ["external-evidence-1"]}],
                        "uncertainty": "market conditions changed"},
            "outcome_id": "artifact-success", "outcome_error": None,
            "objective": "MINIMUM", "target": "100", "unit": "units", "metric": "sales",
            "classification": "opportunity", "evidence_ids": ["external-evidence-1"],
            "causality": "not established"}
        insufficient = {"id": "I-INSUFFICIENT", "decision_id": "b" * 64, "department": "finance", "owner": "owner-2",
            "state": "CLOSED", "assigned": True, "approved": True, "executed": True,
            "due_day": "2026-11-20", "outcome": None, "outcome_id": "artifact-missing",
            "outcome_error": "ValueError", "objective": "MAXIMUM", "target": "10",
            "unit": "IQD", "metric": "cost", "classification": "risk",
            "evidence_ids": [], "causality": "not established"}
        result = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": [], "issues": [successful, insufficient]}})
        self.assertEqual(result["counts"]["achieved"], 1)
        self.assertEqual(result["counts"]["insufficient_evidence"], 1)
        self.assertEqual(result["observations"][0]["causality"], "not established")
        self.assertEqual(result["observations"][0]["external_factors"][0]["description"],
                         "documented market shock")

    def test_me06_new_current_snapshot_does_not_mutate_historical_report(self):
        trace = {"engine": "brain.replenishment/v1",
                 "evidence": {"data": {"company": "A", "product": "P", "day": "2026-12-01"}}}
        decision_id = "decision-history-1"
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO decisions(id,trace,checksum) VALUES(?,?,?)",
                         (decision_id, stable(trace), fingerprint(trace)))
            conn.execute("INSERT INTO management_cases VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("case-history-1", decision_id, "owner-1", "sales", "2026-12-20",
                          "100", "MINIMUM", "ASSIGNED", None, None))
            self.brain.event(conn, "operator", "case_assign", "case-history-1", {})
        first = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                      "2026-12-31", "D11-HISTORY-1")
        self.assertEqual(first["result"]["counts"]["assigned"], 1)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.brain.db.transaction() as conn:
                conn.execute("UPDATE management_effectiveness_snapshots SET body='{}' WHERE id=?",
                             (first["id"],))
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE management_cases SET state='APPROVED' WHERE id='case-history-1'")
            self.brain.event(conn, "reviewer", "case_approve", "case-history-1", {})
        second = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                        "2026-12-31", "D11-HISTORY-2")
        self.assertEqual(second["result"]["counts"]["assigned"], 1)
        self.assertEqual(second["result"]["counts"]["approved"], 1)
        self.assertEqual(first["result"]["counts"]["approved"], 0)
        self.assertEqual(self.service.read("auditor", first["id"])["result"], first["result"])
        self.assertTrue(self.service.replay("auditor", first["id"])["reproduced"])

    def test_me07_outcome_event_refreshes_only_a_new_snapshot_and_is_idempotent(self):
        trace = {"engine": "brain.replenishment/v1",
                 "evidence": {"data": {"company": "A", "product": "P", "day": "2026-12-01"}}}
        decision_id = "decision-event-1"
        outcome = self.brain.ingest("operator", "outcome", "D11 event fixture", [{
            "company": "A", "product": "P", "day": "2026-12-10", "expected": "100", "actual": "110"
        }], {"company": "company", "product": "product", "day": "day",
             "expected": "expected", "actual": "actual"}, "2026-12-14")["records"][0]["id"]
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO decisions(id,trace,checksum) VALUES(?,?,?)",
                         (decision_id, stable(trace), fingerprint(trace)))
            conn.execute("INSERT INTO management_cases VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("case-event-1", decision_id, "operator", "sales", "2026-12-20",
                          "100", "MINIMUM", "APPROVED", "reviewer", None))
            self.brain.event(conn, "operator", "case_assign", "case-event-1", {})
            self.brain.event(conn, "reviewer", "case_approve", "case-event-1", {})
        before = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                       "2026-12-31", "D11-EVENT-BEFORE")
        self.assertEqual(before["result"]["counts"]["measured"], 0)
        inbox = WorkflowInbox(self.brain)
        stamp = now_iso()
        envelope = {
            "event_id": "D11-OUTCOME-EVENT-1", "event_type": "OutcomeRecorded", "schema_version": 1,
            "company_id": "A", "actor_id": "operator", "idempotency_key": "D11-OUTCOME-IDEM-1",
            "correlation_id": "D11-CORR-1", "causation_id": None, "entity_type": "case",
            "entity_id": "case-event-1", "entity_revision": 1, "priority": 2,
            "occurred_at": stamp, "received_at": stamp,
            "payload": {"decision_id": decision_id, "case_id": "case-event-1", "outcome_id": outcome}
        }
        submitted = inbox.enqueue_typed("operator", envelope)
        duplicate = inbox.enqueue_typed("operator", envelope)
        self.assertEqual(submitted["event_id"], duplicate["event_id"])
        processed = inbox.step("auditor")
        self.assertEqual(processed["state"], "COMPLETED")
        after = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                      "2026-12-31", "D11-EVENT-AFTER")
        self.assertEqual(after["result"]["counts"]["measured"], 1)
        self.assertEqual(after["result"]["counts"]["achieved"], 1)
        self.assertEqual(self.service.read("auditor", before["id"])["result"]["counts"]["measured"], 0)

    def test_incomplete_period_is_reported_and_future_case_state_is_not_leaked(self):
        trace = {"engine": "brain.replenishment/v1",
                 "evidence": {"data": {"company": "A", "product": "P", "day": "2026-12-01"}}}
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO decisions(id,trace,checksum) VALUES(?,?,?)",
                         ("decision-future-state", stable(trace), fingerprint(trace)))
            conn.execute("INSERT INTO management_cases VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("case-future-state", "decision-future-state", "owner-1", "sales",
                          "2026-12-20", "100", "MINIMUM", "APPROVED", "reviewer", None))
            self.brain.event(conn, "reviewer", "case_approve", "case-future-state", {},
                             recorded_at="2026-12-20T12:00:00Z")
        report = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                       "2026-12-14", "D11-INCOMPLETE-PERIOD")
        self.assertEqual(report["result"]["period"]["status"], "INCOMPLETE")
        self.assertEqual(report["result"]["counts"]["planned"], 1)
        self.assertEqual(report["result"]["counts"]["assigned"], 0)
        self.assertEqual(report["result"]["counts"]["unknown_historical_state"], 1)
        self.assertEqual(report["result"]["observations"][0]["state"], "UNKNOWN_HISTORY")


    def test_r1_01_execution_before_cutoff_survives_later_event(self):
        events = [{"recorded_at": "2026-12-10T10:00:00Z", "action": "workflow_record_execution"},
                  {"recorded_at": "2026-12-20T10:00:00Z", "action": "workflow_record_execution"}]
        selected = self.service._latest_event_at_cutoff(events, "2026-12-14")
        self.assertEqual(selected["recorded_at"], "2026-12-10T10:00:00Z")

    def test_r1_02_execution_only_after_cutoff_is_not_visible(self):
        events = [{"recorded_at": "2026-12-20T10:00:00Z", "action": "workflow_record_execution"}]
        self.assertIsNone(self.service._latest_event_at_cutoff(events, "2026-12-14"))

    def test_r1_03_approval_after_cutoff_is_not_approved(self):
        history = [{"sequence": 1, "action": "case_assign", "recorded_at": "2026-12-10T10:00:00Z", "details": "{}"},
                   {"sequence": 2, "action": "case_approve", "recorded_at": "2026-12-20T10:00:00Z", "details": "{}"}]
        state = self.service._case_history(history, "2026-12-14")
        self.assertTrue(state["assigned"])
        self.assertFalse(state["approved"])
        self.assertEqual(state["state"], "ASSIGNED")

    def test_r1_04_measurement_after_cutoff_is_excluded(self):
        history = [{"sequence": 1, "action": "case_assign", "recorded_at": "2026-12-10T10:00:00Z", "details": "{}"},
                   {"sequence": 2, "action": "case_measure", "recorded_at": "2026-12-20T10:00:00Z",
                    "details": '{"outcome_id":"future-outcome"}'}]
        state = self.service._case_history(history, "2026-12-14")
        self.assertIsNone(state["measurement_event"])
        self.assertIsNone(state["outcome_id"])
        leaked = self.case("FUTURE-OUTCOME", actual="110")
        leaked["outcome"]["day"] = "2026-12-20"
        with self.assertRaisesRegex(ValueError, "future outcome observation"):
            self.service._compute({"period_start": "2026-12-01", "period_end": "2026-12-31",
                "as_of": "2026-12-14", "captured": {"cases": [leaked], "issues": []}})

    def test_r1_05_close_after_cutoff_does_not_hide_overdue(self):
        history = [{"sequence": 1, "action": "case_assign", "recorded_at": "2026-12-01T10:00:00Z", "details": "{}"},
                   {"sequence": 2, "action": "case_close", "recorded_at": "2026-12-20T10:00:00Z", "details": "{}"}]
        state = self.service._case_history(history, "2026-12-14")
        item = self.case("CLOSE-AFTER-CUTOFF", actual=None, state="ASSIGNED")
        item.update({"state_at_cutoff": state["state"], "assigned": state["assigned"],
                     "approved": state["approved"], "executed_at": None,
                     "completed_at": state["completed_at"], "due_day": "2026-12-10"})
        result = self.service._compute({"period_start": "2026-12-01", "period_end": "2026-12-31",
            "as_of": "2026-12-14", "captured": {"cases": [item], "issues": []}})
        self.assertTrue(result["observations"][0]["overdue"])

    def test_r1_06_incomplete_legacy_history_is_unknown_not_current_state(self):
        state = self.service._case_history([], "2026-12-14")
        self.assertEqual(state["state"], "UNKNOWN_HISTORY")
        self.assertFalse(state["complete"])
        self.assertFalse(state["assigned"])

    def test_r1_07_general_artifact_requires_pre_cutoff_journal_event(self):
        events = [{"sequence": 1, "action": "management_approve", "recorded_at": "2026-12-20T10:00:00Z",
                   "details": '{"artifact":"approval-future"}'}]
        eligible = self.service._artifact_event_map(events, "2026-12-14")
        self.assertNotIn("approval-future", eligible)
        events.append({"sequence": 2, "action": "management_approve", "recorded_at": "2026-12-12T10:00:00Z",
                       "details": '{"artifact":"approval-before-cutoff"}'})
        eligible = self.service._artifact_event_map(events, "2026-12-14")
        self.assertIn("approval-before-cutoff", eligible)

    def test_r1_08_execution_without_measurement_is_independent(self):
        item = self.case("EXEC-NO-MEASURE", actual=None, state="APPROVED")
        item["executed_at"] = "2026-12-10T10:00:00Z"
        result = self.service._compute({"period_start": "2026-12-01", "period_end": "2026-12-31",
            "as_of": "2026-12-14", "captured": {"cases": [item], "issues": []}})
        observation = result["observations"][0]
        self.assertTrue(observation["executed"])
        self.assertFalse(observation["measured"])
        self.assertIsNone(observation["achieved"])

    def test_r1_09_measurement_without_execution_receipt(self):
        item = self.case("MEASURE-NO-EXEC", actual="110", state="APPROVED")
        item["executed_at"] = None
        result = self.service._compute({"period_start": "2026-12-01", "period_end": "2026-12-31",
            "as_of": "2026-12-14", "captured": {"cases": [item], "issues": []}})
        observation = result["observations"][0]
        self.assertFalse(observation["executed"])
        self.assertTrue(observation["measured"])
        self.assertTrue(observation["achieved"])

    def test_r1_10_closure_without_execution_receipt(self):
        item = self.case("CLOSE-NO-EXEC", actual="110", state="CLOSED")
        item["executed_at"] = None
        result = self.service._compute({"period_start": "2026-12-01", "period_end": "2026-12-31",
            "as_of": "2026-12-14", "captured": {"cases": [item], "issues": []}})
        self.assertFalse(result["observations"][0]["executed"])

    def test_r1_11_full_lifecycle_does_not_infer_stages(self):
        history = [
            {"sequence": 1, "action": "case_assign", "recorded_at": "2026-12-01T10:00:00Z", "details": "{}"},
            {"sequence": 2, "action": "case_approve", "recorded_at": "2026-12-02T10:00:00Z", "details": "{}"},
            {"sequence": 3, "action": "case_measure", "recorded_at": "2026-12-04T10:00:00Z",
             "details": '{"outcome_id":"outcome-1"}'},
            {"sequence": 4, "action": "case_close", "recorded_at": "2026-12-05T10:00:00Z", "details": "{}"},
        ]
        state = self.service._case_history(history, "2026-12-03")
        self.assertTrue(state["assigned"])
        self.assertTrue(state["approved"])
        self.assertIsNone(state["measurement_event"])
        self.assertEqual(state["state"], "APPROVED")
        item = self.case("R1-FULL-LIFECYCLE", actual=None, state="APPROVED")
        item.update({"state_at_cutoff": state["state"], "assigned": state["assigned"],
                     "approved": state["approved"], "executed_at": "2026-12-03T11:00:00Z",
                     "assigned_at": state["assigned_at"], "completed_at": None})
        result = self.service._compute({"period_start": "2026-12-01", "period_end": "2026-12-31",
            "as_of": "2026-12-03", "captured": {"cases": [item], "issues": []}})
        observation = result["observations"][0]
        self.assertTrue(observation["assigned"])
        self.assertTrue(observation["approved"])
        self.assertTrue(observation["executed"])
        self.assertFalse(observation["measured"])
        self.assertIsNone(observation["achieved"])

    def test_r1_12_snapshot_replay_remains_stable_after_future_journal_event(self):
        trace = {"engine": "brain.replenishment/v1",
                 "evidence": {"data": {"company": "A", "product": "P", "day": "2026-12-01"}}}
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO decisions(id,trace,checksum) VALUES(?,?,?)",
                         ("decision-r1-snapshot", stable(trace), fingerprint(trace)))
            conn.execute("INSERT INTO management_cases VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("case-r1-snapshot", "decision-r1-snapshot", "owner-1", "sales",
                          "2026-12-20", "100", "MINIMUM", "ASSIGNED", None, None))
            self.brain.event(conn, "operator", "case_assign", "case-r1-snapshot", {},
                             recorded_at="2026-12-10T10:00:00Z")
        first = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                      "2026-12-14", "R1-SNAPSHOT")
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "reviewer", "case_approve", "case-r1-snapshot", {},
                             recorded_at="2026-12-20T10:00:00Z")
        self.assertEqual(self.service.read("auditor", first["id"])["result"], first["result"])
        self.assertTrue(self.service.replay("auditor", first["id"])["reproduced"])

    def test_me06_snapshot_is_immutable_idempotent_and_replayable(self):
        first = self.service.evaluate("auditor", "A", "2026-11-01", "2026-11-30",
                                      "2026-12-01", "d11-empty-1")
        duplicate = self.service.evaluate("auditor", "A", "2026-11-01", "2026-11-30",
                                          "2026-12-01", "d11-empty-1")
        self.assertEqual(first["id"], duplicate["id"])
        self.assertEqual(self.service.read("auditor", first["id"]), first)
        self.assertTrue(self.service.replay("auditor", first["id"])["reproduced"])
        with self.assertRaisesRegex(ValueError, "different management report inputs"):
            self.service.evaluate("auditor", "A", "2026-11-01", "2026-11-30",
                                  "2026-12-01", "d11-empty-1", department="finance")
        second = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                       "2027-01-01", "d11-empty-2")
        comparison = self.service.compare("auditor", "A", first["id"], second["id"])
        self.assertTrue(comparison["compatible_scope"])
        self.assertEqual(comparison["counts_delta"]["assigned"], 0)

    def test_me04_context_revision_prevents_incompatible_period_comparison(self):
        first = self.service.evaluate("auditor", "A", "2026-11-01", "2026-11-30",
                                      "2026-12-01", "D11-CONTEXT-1")
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO context_revisions(company,dimension,entity_type,entity_id,revision,event_id,reason,created_at) "
                         "VALUES(?,?,?,?,?,?,?,?)",
                         ("A", "department", "department", "sales", 1, "context-event-1",
                          "department responsibility changed", now_iso()))
        second = self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                       "2027-01-01", "D11-CONTEXT-2")
        with self.assertRaisesRegex(ValueError, "identical scope and policy/context"):
            self.service.compare("auditor", "A", first["id"], second["id"])
        with self.assertRaisesRegex(ValueError, "stale management effectiveness context"):
            self.service.evaluate("auditor", "A", "2026-12-01", "2026-12-31",
                                  "2027-01-01", "D11-CONTEXT-3", context_version="CURRENT-OLD")

    def test_me02_mixed_kpi_units_do_not_produce_a_combined_target_rate(self):
        first = self.case("UNIT-1", actual="110")
        second = self.case("UNIT-2", actual="110")
        second["unit"] = "IQD"
        second["outcome"]["unit"] = "IQD"
        second["metric"] = "revenue"
        result = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": [first, second], "issues": []}})
        self.assertIsNone(result["target_achievement"]["rate_percent"])
        self.assertEqual(result["target_achievement"]["comparability"], "MIXED_KPI_DEFINITIONS")

    def test_me03_accountability_is_partitioned_by_department_and_owner(self):
        sales = self.case("SALES-1", state="APPROVED")
        sales["owner"] = "owner-sales"
        sales["department"] = "sales"
        finance = self.case("FIN-1", actual="110", state="CLOSED")
        finance["owner"] = "owner-finance"
        finance["department"] = "finance"
        finance2 = self.case("FIN-2", state="APPROVED")
        finance2["owner"] = "owner-finance"
        finance2["department"] = "finance"
        result = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": [sales, finance, finance2], "issues": []}})
        departments = result["accountability_by_department"]
        owners = result["accountability_by_owner"]
        self.assertEqual(departments["sales"]["commitments"], 1)
        self.assertEqual(departments["finance"]["commitments"], 2)
        self.assertEqual(owners["owner-sales"]["commitments"], 1)
        self.assertEqual(owners["owner-finance"]["commitments"], 2)
        self.assertEqual(sum(x["commitments"] for x in departments.values()), 3)
        self.assertEqual(sum(x["commitments"] for x in owners.values()), 3)
        self.assertEqual(departments["finance"]["execution_rate_percent"], "50.00")
        self.assertEqual(departments["finance"]["target_achievement_percent"], "100.00")
        self.assertIsNone(departments["sales"]["target_achievement_percent"])

    def test_me04_period_comparison_rejects_incompatible_kpi_definitions(self):
        def save_snapshot(period_start, period_end, metric, unit, request_id):
            inputs = {"company": "A", "period_start": period_start, "period_end": period_end,
                      "as_of": period_end, "department": None, "owner": None,
                      "context_version": "same-context", "policy_version": "management-effectiveness/v1"}
            result = {"period": {"start": period_start, "end": period_end, "as_of": period_end, "status": "COMPLETE"},
                      "counts": {"assigned": 1, "approved": 1, "executed": 1, "measured": 1,
                      "achieved": 1, "missed": 0, "overdue": 0, "unmeasured": 0},
                      "plan_vs_execution": {"execution_rate_percent": "100.00"},
                      "target_achievement": {"rate_percent": "100.00",
                          "metric_definitions": [[metric, unit, "MINIMUM"]]}}
            body = {"contract": "ManagementEffectiveness/v1", "company": "A",
                    "inputs": inputs, "result": result}
            identifier = fingerprint(body)
            with self.brain.db.transaction() as conn:
                conn.execute("INSERT INTO management_effectiveness_snapshots "
                    "(id,company,request_id,request_hash,period_start,period_end,as_of,context_version,policy_version,body,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (identifier, "A", request_id, fingerprint(inputs), period_start, period_end, period_end,
                     "same-context", "management-effectiveness/v1", stable(body), now_iso()))
            return identifier
        first = save_snapshot("2026-10-01", "2026-10-31", "sales", "units", "ME04-A")
        second = save_snapshot("2026-11-01", "2026-11-30", "revenue", "IQD", "ME04-B")
        with self.assertRaisesRegex(ValueError, "KPI metric, unit or direction definitions differ"):
            self.service.compare("auditor", "A", first, second)

    def test_me03_company_scope_and_invalid_period(self):
        with self.assertRaises(PermissionError):
            self.service.evaluate("auditor", "B", "2026-11-01", "2026-11-30",
                                  "2026-12-01", "foreign-company")
        with self.assertRaisesRegex(ValueError, "period must be ordered"):
            self.service.evaluate("auditor", "A", "2026-12-01", "2026-11-30",
                                  "2026-12-01", "bad-period")

    def test_me05_general_outcome_without_direction_is_not_assumed(self):
        issue = {"id": "I-1", "decision_id": "c" * 64, "department": "sales", "owner": "owner-1",
                 "state": "CLOSED", "assigned": True, "approved": True, "executed": True,
                 "due_day": "2026-11-20",
                 "outcome": {"observed_value": "120", "observed_on": "2026-11-19"},
                 "outcome_id": "artifact-1", "objective": None, "target": "100", "unit": "units",
                 "metric": "sales", "classification": "opportunity", "evidence_ids": ["evidence-1"],
                 "causality": "not established"}
        result = self.service._compute({"period_start": "2026-11-01", "period_end": "2026-11-30",
            "as_of": "2026-12-01", "captured": {"cases": [], "issues": [issue]}})
        self.assertEqual(result["counts"]["measured"], 1)
        self.assertEqual(result["counts"]["not_measurable"], 1)
        self.assertEqual(result["counts"]["achieved"], 0)
        self.assertEqual(result["observations"][0]["causality"], "not established")


if __name__ == "__main__":
    unittest.main()
