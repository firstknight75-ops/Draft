"""D07 forecast governance: MAE/RMSE/MAPE are all promotion acceptance conditions.

Spec §5 (D07) and §6 model change path require walk-forward backtesting gated on
MAE/RMSE/MAPE versus the active baseline. These tests prove the MAPE criterion is
enforced, that a genuinely better model still promotes, and that degenerate scoring
windows cannot be promoted.
"""
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from rc3.independent.__main__ import invoke
from rc3.independent.store import Brain


class ForecastGovernance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Brain(Path(tmp.name), {"op": "operator", "rev": "reviewer",
                                            "audit": "auditor"}, initialize=True, company="A")
        self.addCleanup(self.brain.db.close)

    def call(self, operation, actor="op", **kwargs):
        return invoke(self.brain, actor, operation, kwargs, _governed=True)

    def demand(self, units):
        return [self.call("ingest", kind="demand_actual", source="fixture",
                          rows=[{"company": "A", "product": "P", "day": f"2026-12-{i + 1:02d}",
                                 "units": str(u)}],
                          mapping={"company": "company", "product": "product",
                                   "day": "day", "units": "units"},
                          as_of="2026-12-31")["records"][0]["id"]
                for i, u in enumerate(units)]

    def test_mape_gate_rejects_challenger_that_only_beats_mae(self):
        # moving-average baseline vs linear-trend challenger on the same backtest actuals:
        # challenger improves MAE (8.56<10.44) and RMSE but its MAPE is worse (85.0>62.78).
        ids = self.demand([1, 1, 2, 1, 20, 20])
        baseline = self.call("forecast_operational", evidence_ids=ids, window=3, horizon=1)
        challenger = self.call("forecast_create", evidence_ids=ids, window=3, horizon=1,
                               model="linear-trend-daily/v1")
        self.assertLess(Decimal(challenger["backtest"]["mae"]), Decimal(baseline["backtest"]["mae"]))
        self.assertLess(Decimal(baseline["backtest"]["mape_percent"]),
                        Decimal(challenger["backtest"]["mape_percent"]))
        with self.assertRaises(ValueError) as caught:
            self.call("forecast_model_propose", baseline_version=baseline["version"],
                      challenger_version=challenger["version"])
        self.assertIn("MAPE", str(caught.exception))

    def test_genuinely_better_model_still_promotes(self):
        ids = self.demand([10, 20, 30, 40, 50, 60, 70])
        baseline = self.call("forecast_operational", evidence_ids=ids, window=3, horizon=2)
        challenger = self.call("forecast_create", evidence_ids=ids, window=3, horizon=2,
                               model="linear-trend-daily/v1")
        proposal = self.call("forecast_model_propose", baseline_version=baseline["version"],
                             challenger_version=challenger["version"])["proposal"]
        self.call("forecast_model_change", "rev", proposal=proposal, action="approve")
        self.call("forecast_model_change", "rev", proposal=proposal, action="publish")
        after = self.call("forecast_operational", evidence_ids=ids, window=3, horizon=2)
        self.assertEqual(after["model"], "linear-trend-daily/v1")
        self.assertEqual(after["model_publication"], proposal)

    def test_degenerate_zero_actual_backtest_cannot_be_promoted(self):
        ids = self.demand([0, 0, 0, 0, 0, 0])
        baseline = self.call("forecast_operational", evidence_ids=ids, window=3, horizon=1)
        challenger = self.call("forecast_create", evidence_ids=ids, window=3, horizon=1,
                               model="linear-trend-daily/v1")
        self.assertIsNone(challenger["backtest"]["mape_percent"])
        with self.assertRaises(ValueError):
            self.call("forecast_model_propose", baseline_version=baseline["version"],
                      challenger_version=challenger["version"])

    def test_incomparable_baseline_and_challenger_are_rejected(self):
        ids = self.demand([10, 20, 30, 40, 50, 60, 70])
        baseline = self.call("forecast_operational", evidence_ids=ids, window=3, horizon=2)
        same = self.call("forecast_create", evidence_ids=ids, window=3, horizon=2,
                         model="moving-average-daily/v1")
        with self.assertRaises(ValueError):
            self.call("forecast_model_propose", baseline_version=baseline["version"],
                      challenger_version=same["version"])

    def test_only_reviewer_may_change_and_operator_proposal_is_not_self_approvable(self):
        ids = self.demand([10, 20, 30, 40, 50, 60, 70])
        baseline = self.call("forecast_operational", evidence_ids=ids, window=3, horizon=2)
        challenger = self.call("forecast_create", evidence_ids=ids, window=3, horizon=2,
                               model="linear-trend-daily/v1")
        proposal = self.call("forecast_model_propose", baseline_version=baseline["version"],
                             challenger_version=challenger["version"])["proposal"]
        with self.assertRaises(PermissionError):
            self.call("forecast_model_change", proposal=proposal, action="publish")
