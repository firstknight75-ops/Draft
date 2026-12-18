"""Controlled NONPROD F01 precision, replay, and state-integrity contract."""
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from rc3.edksl.methods import reorder_point_v1
from rc3.independent.data import fingerprint, stable
from rc3.independent.store import Brain, InventoryPrecisionError


class F01PrecisionPolicyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.roles = {"op": "operator", "rev": "reviewer", "aud": "auditor"}
        self.brain = Brain(self.root, self.roles, initialize=True, company="LAB")
        self.addCleanup(self.brain.db.close)
        self._sequence = 0

    def inventory(self, *, product=None, day="2026-12-01", on_hand="10",
                  average_daily_demand="2", demand_sd_daily="1", lead_time_days="3"):
        self._sequence += 1
        row = {
            "company": "LAB",
            "product": product or f"SKU-{self._sequence}",
            "day": day,
            "on_hand": str(on_hand),
            "average_daily_demand": str(average_daily_demand),
            "demand_sd_daily": str(demand_sd_daily),
            "lead_time_days": str(lead_time_days),
        }
        result = self.brain.ingest(
            "op", "inventory", "f01-fixture", [row],
            {field: field for field in row}, "2026-12-18")
        return result["records"][0]["id"]

    def outcome(self, product, day="2026-12-10"):
        row = {"company": "LAB", "product": product, "day": day,
               "expected": "10", "actual": "8"}
        result = self.brain.ingest(
            "op", "outcome", "f01-fixture", [row],
            {field: field for field in row}, "2026-12-18")
        return result["records"][0]["id"]

    def learning_proposal(self, *, focus, product, checks, policy=None, outcome_day="2026-12-10"):
        decision = self.brain.recommend("op", focus)
        observed = self.outcome(product, outcome_day)
        version = self.brain.propose(
            "op", decision["decision_id"], observed,
            policy or {"service_level_z": "2", "review_period_days": "1"}, checks)
        self.brain.change("rev", version, "review")
        self.brain.change("rev", version, "approve")
        return version

    def state_snapshot(self):
        db = self.brain.db
        return {
            "decisions": tuple(tuple(row) for row in db.all(
                "SELECT id,trace,checksum FROM decisions ORDER BY id")),
            "requests": tuple(tuple(row) for row in db.all(
                "SELECT request_key,scope,actor,request_fingerprint,decision_id,created_at "
                "FROM recommendation_requests ORDER BY request_key")),
            "proposals": tuple(tuple(row) for row in db.all(
                "SELECT id,state,regression,predecessor FROM proposals ORDER BY id")),
            "active": tuple(tuple(row) for row in db.all(
                "SELECT company,proposal FROM active_policy ORDER BY company")),
            "journal": tuple(tuple(row) for row in db.all(
                "SELECT sequence,actor,action,reference,details,recorded_at FROM journal ORDER BY sequence")),
        }

    def _trace(self, evidence_id, policy):
        with self.brain.db.transaction() as connection:
            evidence = self.brain.evidence(connection, evidence_id, "inventory")
            return self.brain._evaluate(connection, "inventory", evidence, None, policy=policy)

    def test_integer_boundaries_and_rejection_leave_no_partial_recommendation(self):
        n = 2**53
        safe = self.inventory(on_hand=n, average_daily_demand=n,
                              demand_sd_daily="0", lead_time_days="1")
        result = self.brain.recommend("op", safe)
        self.assertEqual(result["trace"]["recommended"], "REPLENISH")

        exactly_representable = self.inventory(on_hand=n + 2, average_daily_demand=n,
                                               demand_sd_daily="0", lead_time_days="1")
        result = self.brain.recommend("op", exactly_representable)
        self.assertEqual(result["trace"]["recommended"], "HOLD")

        rejected = [
            self.inventory(on_hand=n + 1, average_daily_demand=n,
                           demand_sd_daily="0", lead_time_days="1"),
            self.inventory(on_hand="1000000.000000000001", average_daily_demand="1000000",
                           demand_sd_daily="0", lead_time_days="1"),
        ]
        for index, evidence_id in enumerate(rejected):
            with self.subTest(evidence_id=evidence_id):
                before = self.state_snapshot()
                with self.assertRaises(InventoryPrecisionError):
                    self.brain.recommend("op", evidence_id,
                                         idempotency_key=f"rejected-{index}")
                self.assertEqual(self.state_snapshot(), before)

    def test_every_derived_precision_boundary_is_rejected_before_skill(self):
        n = 2**53
        unit = (n + 1) // 3
        cases = (
            ("period", {"average_daily_demand": "1", "demand_sd_daily": "0",
                        "lead_time_days": str(n)},
             {"service_level_z": "0", "review_period_days": "1"}),
            ("demand", {"average_daily_demand": str(unit), "demand_sd_daily": "0",
                        "lead_time_days": "3"},
             {"service_level_z": "0", "review_period_days": "0"}),
            ("scale", {"average_daily_demand": "0", "demand_sd_daily": "3",
                       "lead_time_days": "1"},
             {"service_level_z": str(unit), "review_period_days": "0"}),
            ("safety_stock", {"average_daily_demand": "0", "demand_sd_daily": "1",
                              "lead_time_days": "9"},
             {"service_level_z": str(unit), "review_period_days": "0"}),
            ("reorder_point", {"average_daily_demand": str(n), "demand_sd_daily": "1",
                               "lead_time_days": "1"},
             {"service_level_z": "1", "review_period_days": "0"}),
            ("safety_stock", {"average_daily_demand": "0", "demand_sd_daily": "1",
                              "lead_time_days": "2"},
             {"service_level_z": str(n), "review_period_days": "0"}),
        )
        with patch("rc3.independent.engine.reorder_point_v1",
                   side_effect=AssertionError("rejected input reached the skill")) as skill:
            for field, values, policy in cases:
                evidence_id = self.inventory(on_hand="0", **values)
                with self.subTest(field=field, values=values), self.brain.db.transaction() as connection:
                    evidence = self.brain.evidence(connection, evidence_id, "inventory")
                    with self.assertRaisesRegex(InventoryPrecisionError, field):
                        self.brain._evaluate(connection, "inventory", evidence, None, policy=policy)
        skill.assert_not_called()

    def test_idempotency_key_remains_available_after_precision_rejection(self):
        invalid = self.inventory(on_hand="1000000.000000000001", average_daily_demand="1000000",
                                 demand_sd_daily="0", lead_time_days="1")
        valid = self.inventory(on_hand="10", average_daily_demand="2",
                               demand_sd_daily="0", lead_time_days="1")
        with self.assertRaises(InventoryPrecisionError):
            self.brain.recommend("op", invalid, idempotency_key="retry-after-denial")
        success = self.brain.recommend("op", valid, idempotency_key="retry-after-denial")
        repeat = self.brain.recommend("op", valid, idempotency_key="retry-after-denial")
        self.assertEqual(success["decision_id"], repeat["decision_id"])
        self.assertEqual(success["checksum"], repeat["checksum"])
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM decisions")[0], 1)
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM recommendation_requests")[0], 1)

    def test_evaluator_has_no_caller_selectable_history_or_signature_bypass(self):
        evidence_id = self.inventory()
        with self.brain.db.transaction() as connection:
            evidence = self.brain.evidence(connection, evidence_id, "inventory")
            for keyword in ({"historical": True}, {"verify_signature": False}, {"context": {}}):
                with self.subTest(keyword=keyword), self.assertRaises(TypeError):
                    self.brain._evaluate(connection, "inventory", evidence, None, **keyword)

    def test_precision_rejection_precedes_skill_execution(self):
        evidence_id = self.inventory(on_hand="1000000.000000000001",
                                     average_daily_demand="1000000",
                                     demand_sd_daily="0", lead_time_days="1")
        context = {"knowledge": [], "skill": {"body": {"manifest": {
            "entry_point": "reorder_point_v1",
            "outputs": ["reorder_point", "reorder_required", "safety_stock"],
        }}}}
        with patch("rc3.independent.store.Catalog.context", return_value=context), \
                patch.object(self.brain, "verify_skill") as verify, \
                patch("rc3.independent.engine.reorder_point_v1",
                      side_effect=AssertionError("unsafe skill call")) as skill:
            with self.assertRaises(InventoryPrecisionError):
                self.brain.recommend("op", evidence_id)
        verify.assert_called_once()
        skill.assert_not_called()
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM decisions")[0], 0)
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) FROM journal WHERE action='recommend'")[0], 0)

    def test_normal_signed_skill_verification_remains_mandatory(self):
        evidence_id = self.inventory()
        context = {"knowledge": [], "skill": {"body": {"manifest": {
            "entry_point": "reorder_point_v1",
            "outputs": ["reorder_point", "reorder_required", "safety_stock"],
        }}}}
        with patch("rc3.independent.store.Catalog.context", return_value=context), \
                patch.object(self.brain, "verify_skill", side_effect=PermissionError("invalid signature")) as verify, \
                patch("rc3.independent.engine.reorder_point_v1",
                      side_effect=AssertionError("unverified skill call")) as skill:
            with self.assertRaisesRegex(PermissionError, "invalid signature"):
                self.brain.recommend("op", evidence_id)
        verify.assert_called_once()
        skill.assert_not_called()
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM decisions")[0], 0)

    def test_rounding_ties_and_neighbors_preserve_existing_skill_behavior(self):
        cases = (
            (0.0078125, (0.007812, 0.007812, 0.007813)),
            (0.0234375, (0.023437, 0.023438, 0.023438)),
        )
        for tie, expected in cases:
            values = (math.nextafter(tie, -math.inf), tie,
                      math.nextafter(tie, math.inf))
            with self.subTest(tie=tie):
                for value, rounded in zip(values, expected):
                    result = reorder_point_v1({
                        "on_hand": 0.0,
                        "average_daily_demand": value,
                        "demand_sd_daily": 0.0,
                        "lead_time_days": 1.0,
                        "service_level_z": 0.0,
                        "review_period_days": 0.0,
                    })
                    self.assertEqual(result["reorder_point"], rounded)

        # End-to-end accepted decimal neighbors around a tie use the full Brain path.
        for value, expected in (("0.007812499999", 0.007812),
                                ("0.0078125", 0.007812),
                                ("0.007812500001", 0.007813),
                                ("0.023437499999", 0.023437),
                                ("0.0234375", 0.023438),
                                ("0.023437500001", 0.023438)):
            evidence_id = self.inventory(on_hand="0", average_daily_demand=value,
                                         demand_sd_daily="0", lead_time_days="1")
            with self.subTest(value=value):
                trace = self.brain.recommend("op", evidence_id)["trace"]
                self.assertEqual(trace["calculation"]["reorder_point"], expected)

    def test_on_hand_below_equal_and_above_rounded_threshold(self):
        cases = (("0.007811999999", "REPLENISH"),
                 ("0.007812", "REPLENISH"),
                 ("0.007812000001", "HOLD"))
        for on_hand, expected in cases:
            evidence_id = self.inventory(on_hand=on_hand, average_daily_demand="0.0078125",
                                         demand_sd_daily="0", lead_time_days="1")
            with self.subTest(on_hand=on_hand):
                result = self.brain.recommend("op", evidence_id)
                self.assertEqual(result["trace"]["calculation"]["reorder_point"], 0.007812)
                self.assertEqual(result["trace"]["recommended"], expected)

    def test_fractional_derived_thresholds_and_irrational_root(self):
        exact_fraction = self.inventory(on_hand="0.109375", average_daily_demand="0.125",
                                        demand_sd_daily="0.25", lead_time_days="0.25")
        trace = self._trace(exact_fraction, {
            "service_level_z": "0.5", "review_period_days": "0.125"})
        self.assertEqual(trace["calculation"]["safety_stock"], 0.0625)
        self.assertEqual(trace["calculation"]["reorder_point"], 0.109375)
        self.assertTrue(trace["calculation"]["reorder_required"])

        double_round = self.inventory(on_hand="0.007813", average_daily_demand="0.0000004",
                                      demand_sd_daily="1", lead_time_days="1")
        trace = self._trace(double_round, {
            "service_level_z": "0.0078125", "review_period_days": "0"})
        self.assertEqual(trace["calculation"]["safety_stock"], 0.007812)
        self.assertEqual(trace["calculation"]["reorder_point"], 0.007813)
        self.assertTrue(trace["calculation"]["reorder_required"])

        irrational = self.inventory(on_hand="0.801777", average_daily_demand="0.25",
                                    demand_sd_daily="0.25", lead_time_days="2")
        trace = self._trace(irrational, {
            "service_level_z": "0.5", "review_period_days": "0.5"})
        self.assertEqual(trace["calculation"]["safety_stock"], 0.176777)
        self.assertEqual(trace["calculation"]["reorder_point"], 0.801777)
        self.assertTrue(trace["calculation"]["reorder_required"])

    def test_replay_requires_existing_checksum_and_recommendation_receipt_and_is_read_only(self):
        evidence_id = self.inventory()
        decision = self.brain.recommend("op", evidence_id)
        before = self.state_snapshot()
        replayed = self.brain.replay("aud", decision["decision_id"])
        self.assertEqual(replayed, decision["trace"])
        self.assertEqual(self.state_snapshot(), before)

        orphan_id = "orphan-" + uuid4().hex
        with self.brain.db.transaction() as connection:
            connection.execute("INSERT INTO decisions VALUES (?,?,?)",
                               (orphan_id, stable(decision["trace"]), fingerprint(decision["trace"])))
        with self.assertRaisesRegex(ValueError, "recommendation receipt mismatch"):
            self.brain.replay("aud", orphan_id)
        with self.assertRaises(TypeError):
            self.brain.replay("aud", decision["decision_id"], evidence=decision["trace"]["evidence"])

    def test_candidate_policy_precision_is_checked_before_publish(self):
        unit = (2**53 + 1) // 3
        focus = self.inventory(product="CANDIDATE-POLICY", on_hand="100",
                               average_daily_demand="1", demand_sd_daily="3",
                               lead_time_days="1")
        version = self.learning_proposal(
            focus=focus, product="CANDIDATE-POLICY",
            checks=[{"evidence_id": focus, "candidate": "HOLD"}],
            policy={"service_level_z": str(unit), "review_period_days": "0"})
        before = self.state_snapshot()
        with patch("rc3.independent.engine.reorder_point_v1",
                   side_effect=AssertionError("candidate admission must not execute skill")) as skill:
            with self.assertRaisesRegex(InventoryPrecisionError, "scale"):
                self.brain.change("rev", version, "publish")
        skill.assert_not_called()
        self.assertEqual(self.state_snapshot(), before)
        self.assertEqual(self.brain.proposal_read("aud", version)["state"], "APPROVED")

    def test_precision_rejection_in_publish_leaves_proposal_and_all_state_unchanged(self):
        focus = self.inventory(product="LEARN-P", on_hand="25", average_daily_demand="10",
                               demand_sd_daily="2", lead_time_days="2")
        unsafe = self.inventory(product="LEARN-UNSAFE", day="2026-12-02",
                                on_hand="1000000.000000000001", average_daily_demand="1000000",
                                demand_sd_daily="0", lead_time_days="1")
        version = self.learning_proposal(
            focus=focus, product="LEARN-P",
            checks=[{"evidence_id": focus, "candidate": "REPLENISH"},
                    {"evidence_id": unsafe, "candidate": "HOLD"}])
        before = self.state_snapshot()
        with patch("rc3.independent.engine.reorder_point_v1",
                   side_effect=AssertionError("publish admission must not execute skill")) as skill:
            with self.assertRaises(InventoryPrecisionError):
                self.brain.change("rev", version, "publish")
        skill.assert_not_called()
        self.assertEqual(self.state_snapshot(), before)
        proposal = self.brain.db.one("SELECT state,regression FROM proposals WHERE id=?", (version,))
        self.assertEqual((proposal["state"], proposal["regression"]), ("APPROVED", None))

    def test_precision_rejection_in_adoption_is_atomic_for_legacy_published_proposal(self):
        focus = self.inventory(product="LEGACY-P", on_hand="25", average_daily_demand="10",
                               demand_sd_daily="2", lead_time_days="2")
        unsafe = self.inventory(product="LEGACY-UNSAFE", day="2026-12-02",
                                on_hand="1000000.000000000001", average_daily_demand="1000000",
                                demand_sd_daily="0", lead_time_days="1")
        version = self.learning_proposal(
            focus=focus, product="LEGACY-P",
            checks=[{"evidence_id": focus, "candidate": "REPLENISH"},
                    {"evidence_id": unsafe, "candidate": "HOLD"}])
        # Model a proposal already published by the pre-F01 runtime. This exercises
        # the adoption-side guard without weakening the new publish-time gate.
        with self.brain.db.transaction() as connection:
            connection.execute("UPDATE proposals SET state='PUBLISHED' WHERE id=?", (version,))
            self.brain.event(connection, "rev", "publish", version,
                             {"state": "PUBLISHED", "regression": None})
        before = self.state_snapshot()
        with patch("rc3.independent.engine.reorder_point_v1",
                   side_effect=AssertionError("rejected regression must preflight first")) as skill:
            with self.assertRaises(InventoryPrecisionError):
                self.brain.change("rev", version, "adopt")
        skill.assert_not_called()
        self.assertEqual(self.state_snapshot(), before)
        proposal = self.brain.db.one("SELECT state,regression FROM proposals WHERE id=?", (version,))
        self.assertEqual((proposal["state"], proposal["regression"]), ("PUBLISHED", None))
        self.assertIsNone(self.brain.active(self.brain.db.connection, "LAB", "inventory"))

    def test_failed_publish_does_not_corrupt_active_policy_or_rollback_state(self):
        focus = self.inventory(product="ROLLBACK-P", on_hand="25", average_daily_demand="10",
                               demand_sd_daily="2", lead_time_days="2")
        first = self.learning_proposal(
            focus=focus, product="ROLLBACK-P",
            checks=[{"evidence_id": focus, "candidate": "REPLENISH"}])
        self.brain.change("rev", first, "publish")
        adopted = self.brain.change("rev", first, "adopt")
        self.assertTrue(adopted["regression"]["passed"])
        self.assertEqual(self.brain.active(self.brain.db.connection, "LAB", "inventory"), first)

        unsafe = self.inventory(product="ROLLBACK-UNSAFE", day="2026-12-02",
                                on_hand="1000000.000000000001", average_daily_demand="1000000",
                                demand_sd_daily="0", lead_time_days="1")
        # A fresh decision binds the next proposal to the active predecessor.
        decision = self.brain.recommend("op", focus)
        outcome = self.outcome("ROLLBACK-P", "2026-12-11")
        second = self.brain.propose(
            "op", decision["decision_id"], outcome,
            {"service_level_z": "2", "review_period_days": "1"},
            [{"evidence_id": focus, "candidate": "REPLENISH"},
             {"evidence_id": unsafe, "candidate": "HOLD"}])
        self.brain.change("rev", second, "review")
        self.brain.change("rev", second, "approve")
        active_before = self.brain.active(self.brain.db.connection, "LAB", "inventory")
        with self.assertRaises(InventoryPrecisionError):
            self.brain.change("rev", second, "publish")
        self.assertEqual(self.brain.active(self.brain.db.connection, "LAB", "inventory"), active_before)
        self.assertEqual(self.brain.proposal_read("aud", second)["state"], "APPROVED")

        rolled_back = self.brain.change("rev", first, "rollback")
        self.assertEqual(rolled_back["state"], "ROLLED_BACK")
        self.assertIsNone(self.brain.active(self.brain.db.connection, "LAB", "inventory"))
        self.assertEqual(self.brain.proposal_read("aud", second)["state"], "APPROVED")


if __name__ == "__main__":
    unittest.main()
