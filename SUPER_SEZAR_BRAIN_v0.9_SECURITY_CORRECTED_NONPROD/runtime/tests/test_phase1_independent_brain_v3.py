import json
import tempfile
from pathlib import Path
import unittest

from rc3.independent.data import TYPES
from rc3.independent.forecast import Forecasts
from rc3.independent.operations import Cases
from rc3.independent.store import Brain


class IndependentV3(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.brain = Brain(Path(fixture.name), {"op": "operator", "rev": "reviewer", "aud": "auditor"},
                           initialize=True, require_closed_case=True)
        self.addCleanup(self.brain.db.close)

    def load(self, kind, rows):
        return [record["id"] for record in self.brain.ingest(
            "op", kind, "fixture", rows, {key: key for key in TYPES[kind]}, "2026-12-12"
        )["records"]]

    def test_closed_case_changes_decision_with_control_and_verified_rollback(self):
        inventory = {"company": "C", "product": "A", "day": "2026-12-01", "on_hand": "25",
                     "average_daily_demand": "10", "demand_sd_daily": "2", "lead_time_days": "2"}
        evidence, control = self.load("inventory", [inventory, {**inventory, "product": "B", "on_hand": "100"}])
        outcome, substitute = self.load("outcome", [
            {"company": "C", "product": "A", "day": f"2026-12-{day}", "expected": "10", "actual": val}
            for day, val in (("09", "8"), ("10", "9"))])
        before = self.brain.recommend("op", evidence)
        case_service = Cases(self.brain)
        case = case_service.create("op", before["decision_id"], "op", "Supply", "2026-12-08",
                                   "MINIMUM", "10")["case_id"]
        policy = {"service_level_z": "2", "review_period_days": "1"}
        checks = [{"evidence_id": evidence, "candidate": "REPLENISH"},
                  {"evidence_id": control, "candidate": "HOLD"}]
        with self.assertRaises(PermissionError):
            self.brain.propose("op", before["decision_id"], outcome, policy, checks, case)
        for actor, action, measured in (("rev", "approve", None), ("op", "measure", outcome),
                                        ("rev", "close", None)):
            case_service.change(actor, case, action, measured)
        for invalid_id, invalid_outcome in ((None, outcome), (case, substitute)):
            with self.assertRaises(PermissionError):
                self.brain.propose("op", before["decision_id"], invalid_outcome, policy, checks, invalid_id)
        version = self.brain.propose("op", before["decision_id"], outcome, policy, checks, case)
        artifact = json.loads(self.brain.proposal(self.brain.db.connection, version)["artifact"])
        self.assertEqual(artifact["case"]["id"], case)
        for action in ("review", "approve", "publish"):
            self.brain.change("rev", version, action)
        adopted = self.brain.change("rev", version, "adopt")
        self.assertTrue(adopted["regression"]["passed"])
        self.assertEqual(adopted["regression"]["cases"][1]["before"], "HOLD")
        self.assertEqual(self.brain.recommend("op", evidence)["trace"]["policy_version"], version)
        self.assertEqual(self.brain.recommend("op", evidence)["trace"]["recommended"], "REPLENISH")
        self.assertEqual(self.brain.replay("aud", before["decision_id"]), before["trace"])
        self.brain.change("rev", version, "rollback")
        self.assertEqual(self.brain.recommend("op", evidence)["checksum"], before["checksum"])

    def test_forecast_uses_past_only_and_scores_named_version(self):
        ids = self.load("demand_actual", [{"company": "C", "product": "A", "day": f"2026-12-0{day}",
                                          "units": value}
                                         for day, value in enumerate(("2", "4", "6", "8", "0"), 1)])
        forecasts = Forecasts(self.brain)
        created = forecasts.create("op", ids[:3], 2, 2)
        self.assertEqual(created["backtest"]["mae"], "3")
        self.assertEqual([row["units"] for row in created["forecast"]], ["5", "5"])
        self.assertEqual(created, forecasts.create("op", ids[2::-1], 2, 2))
        score = forecasts.score("aud", created["version"], ids[3:])
        self.assertEqual(score["metrics"]["mae"], "4")
        self.assertEqual(score["metrics"]["mape_percent"], "37.500")
        self.assertEqual(score["metrics"]["mape_count"], 1)
        with self.assertRaises(ValueError):
            forecasts.score("aud", created["version"], ids[:1])
        with self.assertRaises(ValueError):
            forecasts.create("op", [ids[0], ids[2], ids[3]], 1, 2)
