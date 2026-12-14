from pathlib import Path
import tempfile
import unittest

from rc3.independent.management_effectiveness import ManagementEffectiveness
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
            "objective": objective, "state": state,
            "outcome_id": "evidence-" + identifier if actual is not None else None,
            "outcome": ({"actual": str(actual), "expected": "100", "day": "2026-11-19",
                         "unit": "units"} if actual is not None else None),
            "outcome_error": None, "workflow_state": "EXECUTED",
            "assigned_at": None, "completed_at": None, "unit": "units", "metric": "target"
        }

    def test_me01_separates_commitments_from_eight_measured_results(self):
        cases = [self.case("C-%02d" % index, actual=value)
                 for index, value in enumerate((110, 105, 100, 99, 80, 120, 130, 90), 1)]
        pending = [self.case("C-09", state="APPROVED"), self.case("C-10", state="APPROVED")]
        for item in pending:
            item["workflow_state"] = "APPROVED"
        cases.extend(pending)
        inputs = {"period_start": "2026-11-01", "period_end": "2026-11-30",
                  "as_of": "2026-12-01", "captured": {"cases": cases, "issues": []}}
        result = self.service._compute(inputs)
        self.assertEqual(result["counts"]["assigned"], 10)
        self.assertEqual(result["counts"]["measured"], 8)
        self.assertEqual(result["counts"]["achieved"], 5)
        self.assertEqual(result["counts"]["missed"], 3)
        self.assertEqual(result["counts"]["unmeasured"], 2)
        self.assertEqual(result["plan_vs_execution"]["execution_rate_percent"], "80.00")
        self.assertEqual(result["target_achievement"]["rate_percent"], "62.50")
        self.assertEqual(len(result["unmeasured_or_insufficient"]), 2)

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

    def test_me03_company_scope_and_invalid_period(self):
        with self.assertRaises(PermissionError):
            self.service.evaluate("auditor", "B", "2026-11-01", "2026-11-30",
                                  "2026-12-01", "foreign-company")
        with self.assertRaisesRegex(ValueError, "period must be ordered"):
            self.service.evaluate("auditor", "A", "2026-12-01", "2026-11-30",
                                  "2026-12-01", "bad-period")

    def test_me05_general_outcome_without_direction_is_not_assumed(self):
        issue = {"id": "I-1", "department": "sales", "owner": "owner-1",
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
