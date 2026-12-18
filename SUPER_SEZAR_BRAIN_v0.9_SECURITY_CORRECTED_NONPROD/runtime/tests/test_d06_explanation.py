"""D06 explanation contract: trace-bound, read-only, and deterministic.

Spec section 4 step 7, section 4.1 ExplanationResult, and section 5 row D06.
"""
from pathlib import Path
import tempfile
import unittest

from rc3.independent.__main__ import invoke
from rc3.independent.data import TYPES, fingerprint
from rc3.independent.explanation import build_explanation
from rc3.independent.store import Brain


class ExplanationContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Brain(Path(tmp.name),
                          {"op": "operator", "rev": "reviewer",
                           "aud": "auditor", "wrong": "ai_operator"},
                          initialize=True, company="ACME")
        self.addCleanup(self.brain.db.close)

    def ingest(self, kind, row, as_of="2026-12-12"):
        return self.brain.ingest("op", kind, "fixture", [row],
                                 {field: field for field in TYPES[kind]},
                                 as_of)["records"][0]["id"]

    def inventory(self, on_hand="10", product="SKU-1"):
        return self.ingest("inventory", {
            "company": "ACME", "product": product, "day": "2026-12-01",
            "on_hand": on_hand, "average_daily_demand": "10",
            "demand_sd_daily": "2", "lead_time_days": "2",
        })

    def explain(self, decision_id, actor="aud"):
        return invoke(self.brain, actor, "explain",
                      {"decision_id": decision_id}, _governed=True)

    def test_legacy_explanation_is_trace_bound_and_read_only(self):
        evidence_id = self.inventory()
        decision = self.brain.recommend("op", evidence_id)
        before = (
            self.brain.db.one("SELECT COUNT(*) FROM decisions")[0],
            self.brain.db.one("SELECT COUNT(*) FROM journal")[0],
        )
        result = self.explain(decision["decision_id"])
        after = (
            self.brain.db.one("SELECT COUNT(*) FROM decisions")[0],
            self.brain.db.one("SELECT COUNT(*) FROM journal")[0],
        )
        self.assertEqual(before, after)
        self.assertEqual(result["contract"], "ExplanationResult/v1")
        self.assertEqual(result["decision_id"], decision["decision_id"])
        self.assertEqual(result["trace_hash"], decision["checksum"])
        self.assertEqual(result["trace_hash"], fingerprint(decision["trace"]))
        self.assertEqual(result["recommendation"],
                         decision["trace"]["recommended"])
        self.assertEqual(self.brain.replay("aud", decision["decision_id"]),
                         decision["trace"])
        self.assertEqual(fingerprint(self.brain.replay(
            "aud", decision["decision_id"])), decision["checksum"])
        self.assertIn(f"evidence_id={evidence_id}", result["facts"])
        self.assertIn(f"recommendation={result['recommendation']}",
                      result["facts"])
        self.assertTrue(any(item.startswith("calculation_")
                            for item in result["reasons"]))
        self.assertEqual(result["assumptions"], [])
        self.assertIsNone(result["confidence_limits"]["probability"])
        self.assertEqual(result["confidence_limits"]["level"], "LIMITED")
        self.assertIn("SOURCE_AUTHORITY_NOT_AUTHENTICATED",
                      result["confidence_limits"]["reasons"])
        self.assertTrue(result["confidence_limits"]["limitations"])
        self.assertTrue(result["evidence_gaps"]["recorded_assessment"])
        self.assertEqual(result["evidence_gaps"]["reasons"],
                         result["confidence_limits"]["reasons"])
        self.assertTrue(result["risks"])
        self.assertEqual(result["ai_source"], "NONE_LOCAL_DETERMINISTIC")

    def test_explanation_does_not_reselect_current_policy(self):
        focus = self.inventory("25", "SKU-1")
        control = self.inventory("100", "SKU-2")
        baseline = self.brain.recommend("op", focus)
        outcome = self.ingest("outcome", {
            "company": "ACME", "product": "SKU-1", "day": "2026-12-09",
            "expected": "10", "actual": "8",
        })
        version = self.brain.propose(
            "op", baseline["decision_id"], outcome,
            {"service_level_z": "2", "review_period_days": "1"},
            [{"evidence_id": focus, "candidate": "REPLENISH"},
             {"evidence_id": control, "candidate": "HOLD"}])
        for action in ("review", "approve", "publish", "adopt"):
            self.brain.change("rev", version, action)
        changed = self.brain.recommend("op", focus)
        self.assertEqual(changed["trace"]["policy_version"], version)
        old = self.explain(baseline["decision_id"])
        new = self.explain(changed["decision_id"])
        self.assertEqual(old["trace_hash"], baseline["checksum"])
        self.assertEqual(old["policy_version"],
                         baseline["trace"]["policy_version"])
        self.assertEqual(old["calculation"],
                         baseline["trace"]["calculation"])
        self.assertNotEqual(new["trace_hash"], old["trace_hash"])
        self.assertEqual(new["policy_version"], version)
        self.assertEqual(old["assumptions"],
                         self.explain(baseline["decision_id"])["assumptions"])

    def test_explanation_enforces_role_and_unknown_decision(self):
        evidence_id = self.inventory()
        decision = self.brain.recommend("op", evidence_id)
        with self.assertRaises(PermissionError):
            self.explain(decision["decision_id"], "wrong")
        with self.assertRaises(ValueError):
            self.explain("missing-decision")

    def test_credit_explanation_reports_recorded_credit_reasons(self):
        evidence_id = self.ingest("credit", {
            "company": "ACME", "customer": "C-1", "day": "2026-12-01",
            "currency": "IQD", "balance": "100", "overdue": "30",
            "credit_limit": "80",
        })
        decision = self.brain.recommend("op", evidence_id, kind="credit")
        result = self.explain(decision["decision_id"])
        self.assertEqual(result["contract"], "ExplanationResult/v1")
        self.assertEqual(result["trace_hash"], decision["checksum"])
        self.assertEqual(result["recommendation"],
                         decision["trace"]["recommended"])
        self.assertIn("calculation_over_credit_limit=True",
                      result["reasons"])
        self.assertIn("calculation_overdue_threshold_met=True",
                      result["reasons"])
        self.assertTrue(result["evidence_gaps"]["recorded_assessment"])
        self.assertIsNone(result["confidence_limits"]["probability"])
        self.assertEqual(fingerprint(self.brain.replay(
            "aud", decision["decision_id"])), decision["checksum"])

    def test_decision_revision_explanation_contract_from_trace(self):
        trace = {
            "contract": "DecisionRevision/v1", "decision_id": "D1",
            "issue_id": "I1", "revision": 2, "strategy_snapshot_id": "S1",
            "conflict_snapshot_id": None, "portfolio_snapshot_id": None,
            "integration_status": "COMPLETE", "recommendation": "a",
            "uncertainty": "scenario impacts are supplied estimates, not attributed causal effects",
            "alternatives": {
                "a": {"assumptions": ["demand stable"], "evidence_ids": ["E1"]},
                "b": {"assumptions": ["capacity fixed"], "evidence_ids": ["E2"]},
            },
            "measurement": {
                "subject": "subject", "metric": "contribution", "unit": "IQD",
                "baseline": "40", "target": "60", "expected": "65",
                "start": "2026-12-01", "end": "2026-12-02",
            },
            "evaluation": {
                "status": "REVIEW_REQUIRED", "ranking": ["a"],
                "policy_approval_status": "APPROVED",
                "recommendation_eligible": True,
                "alternatives": [
                    {"alternative": "a", "missing": ["m"], "violations": []},
                ],
            },
        }
        rendered = {"recommendation": "a", "version": "S1"}
        result = build_explanation(trace, rendered, decision_id="D1")
        self.assertEqual(result["contract"], "ExplanationResult/v1")
        self.assertEqual(result["decision_id"], "D1")
        self.assertEqual(result["issue_id"], "I1")
        self.assertEqual(result["trace_contract"], "DecisionRevision/v1")
        self.assertEqual(result["trace_hash"], fingerprint(trace))
        self.assertEqual(result["recommendation"], "a")
        self.assertIn("issue_id=I1", result["facts"])
        self.assertIn("measurement_subject=subject", result["facts"])
        self.assertNotIn(trace["uncertainty"], result["assumptions"])
        self.assertIn("a: demand stable", result["assumptions"])
        self.assertIn("evaluation_status=REVIEW_REQUIRED", result["reasons"])
        self.assertEqual(result["evidence_gaps"]["reasons"],
                         ["MISSING_EFFECT:m"])
        self.assertFalse(result["evidence_gaps"]["recorded_assessment"])
        self.assertIsNone(result["confidence_limits"]["probability"])
        self.assertIsNone(result["confidence_limits"]["level"])
        self.assertIn(trace["uncertainty"], result["confidence_limits"]["limitations"])
        self.assertIn("evaluation: MISSING_EFFECT:m", result["risks"])
        self.assertEqual(result["ai_source"], "NONE_LOCAL_DETERMINISTIC")
        self.assertNotIn("contract", rendered)
        self.assertEqual(fingerprint(trace), result["trace_hash"])
        with self.assertRaises(ValueError):
            build_explanation(trace, rendered, decision_id="D2")
        with self.assertRaises(ValueError):
            build_explanation({"recommended": "HOLD"}, {}, decision_id=None)
        with self.assertRaises(ValueError):
            build_explanation([], {}, decision_id="D1")


if __name__ == "__main__":
    unittest.main()
