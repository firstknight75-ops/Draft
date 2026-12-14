"""D12 market-intelligence build tests. Deliberately not run in the build phase."""
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

from rc3.independent.analytics import Analytics
from rc3.independent.data import TYPES
from rc3.independent.market_intelligence import MarketIntelligence
from rc3.independent.store import Brain


class MarketIntelligenceBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.brain = Brain(self.directory, {"op": "operator", "aud": "auditor"},
                           initialize=True, company="C1")
        self.addCleanup(self.brain.db.close)
        self.market = MarketIntelligence(self.brain)
        self.today = date.today()
        self.as_of = self.today.isoformat()

    def row(self, seller_type, seller, price, offset=0, **changes):
        day = (self.today - timedelta(days=offset)).isoformat()
        return {"company": "C1", "product": "SKU-1", "day": day,
                "seller_type": seller_type, "seller": seller, "price": str(price),
                "currency": "IQD", "region": "BAGHDAD", "channel": "WHOLESALE",
                "unit": "CASE", "pack_size": "12", **changes}

    def ingest(self, row, kind="market_observation"):
        optional = {"observed_at", "received_at"}
        mapping = {key: key for key in TYPES[kind] if key not in optional}
        return self.brain.ingest("op", kind, "fixture-market-source", [row], mapping,
                                 self.as_of)["records"][0]["id"]

    def evidence(self):
        return [
            self.ingest(self.row("COMPANY", "C1", "100")),
            self.ingest(self.row("COMPETITOR", "A", "90")),
            self.ingest(self.row("COMPETITOR", "B", "110")),
            self.ingest(self.row("COMPETITOR", "C", "105")),
        ]

    def position(self, ids):
        return self.market.market_position("aud", "C1", "SKU-1", ids, self.as_of,
                                           "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")

    def test_position_uses_homogeneous_competitors_and_decimal_statistics(self):
        ids = self.evidence()
        result = self.position(ids)["result"]
        self.assertEqual(result["competitor_count"], 3)
        self.assertEqual(result["market_statistics"]["low"], "90")
        self.assertEqual(result["market_statistics"]["high"], "110")
        self.assertEqual(result["market_statistics"]["median"], "105")
        self.assertEqual(result["price_gap"]["absolute_vs_median"], "-5")
        self.assertEqual(result["price_gap"]["rank_ascending_in_comparison_set"], 2)
        self.assertNotIn("recommendation", result)

    def test_currency_region_channel_unit_and_pack_size_mismatches_are_excluded(self):
        ids = self.evidence()
        ids.extend([
            self.ingest(self.row("COMPETITOR", "USD", "80", currency="USD")),
            self.ingest(self.row("COMPETITOR", "NORTH", "80", region="NORTH")),
            self.ingest(self.row("COMPETITOR", "RETAIL", "80", channel="RETAIL")),
            self.ingest(self.row("COMPETITOR", "EACH", "80", unit="EACH", pack_size="1")),
            self.ingest(self.row("COMPETITOR", "PACK", "80", pack_size="24")),
        ])
        result = self.position(ids)["result"]
        self.assertEqual(result["competitor_count"], 3)
        self.assertEqual(result["excluded_records"]["dimension_mismatch"], 5)

    def test_competitor_series_direction_and_market_index(self):
        ids = [
            self.ingest(self.row("COMPETITOR", "A", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "A", "110", offset=2)),
            self.ingest(self.row("COMPETITOR", "B", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "B", "90", offset=2)),
        ]
        trend = self.market.market_competitors(
            "aud", "C1", "SKU-1", ids, (self.today-timedelta(days=4)).isoformat(), self.as_of,
            "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")
        self.assertEqual([x["direction"] for x in trend["result"]["sellers"]], ["UP", "DOWN"])
        index = self.market.market_index(
            "aud", "C1", "SKU-1", ids, (self.today-timedelta(days=4)).isoformat(), self.as_of,
            (self.today-timedelta(days=4)).isoformat(), "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")
        self.assertEqual(index["result"]["periods"][0]["index"], "100")
        self.assertEqual(index["result"]["periods"][0]["competitor_count"], 2)

    def test_company_comparison_preserves_dimensions_in_competitor_series(self):
        ids = [
            self.ingest(self.row("COMPANY", "C1", "100", offset=4)),
            self.ingest(self.row("COMPANY", "C1", "105", offset=2)),
            self.ingest(self.row("COMPETITOR", "A", "90", offset=4)),
            self.ingest(self.row("COMPETITOR", "A", "95", offset=2)),
        ]
        result = self.market.market_competitors(
            "aud", "C1", "SKU-1", ids, (self.today-timedelta(days=4)).isoformat(), self.as_of,
            "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")["result"]
        self.assertEqual(result["dimensions"]["pack_size"], "12")
        self.assertIsNotNone(result["company_change_percent"])
        competitor = next(item for item in result["sellers"] if item["seller_type"] == "COMPETITOR")
        self.assertIn("change_vs_company_percentage_points", competitor)

    def test_signals_are_deterministic_and_do_not_recommend_pricing(self):
        ids = [
            self.ingest(self.row("COMPETITOR", "A", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "A", "125", offset=1)),
            self.ingest(self.row("COMPETITOR", "B", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "B", "125", offset=1)),
            self.ingest(self.row("COMPETITOR", "C", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "C", "125", offset=1)),
        ]
        args = ("aud", "C1", "SKU-1", ids, (self.today-timedelta(days=4)).isoformat(),
                self.as_of, "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")
        first = self.market.market_signals(*args)
        second = self.market.market_signals(*args[:3], list(reversed(ids)), *args[4:])
        self.assertEqual(first["version"], second["version"])
        self.assertTrue(any(s["type"] == "BROAD_MARKET_MOVEMENT" for s in first["result"]["signals"]))
        self.assertNotIn("recommendation", first["result"])

    def test_snapshot_read_is_immutable_and_reports_new_evidence(self):
        ids = self.evidence()
        stored = self.position(ids)
        self.ingest(self.row("COMPETITOR", "D", "95"))
        read = self.market.read("aud", stored["version"])
        self.assertTrue(read["freshness"]["data_changed_since_analysis"])
        self.assertEqual(read["result"]["competitor_count"], 3)

    def test_ingestion_marks_same_identity_price_conflict_without_selecting_a_winner(self):
        first = self.ingest(self.row("COMPETITOR", "A", "100", offset=2))
        conflict = self.brain.ingest(
            "op", "market_observation", "second-market-source",
            [self.row("COMPETITOR", "A", "101", offset=2)],
            {key: key for key in TYPES["market_observation"] if key not in {"observed_at", "received_at"}},
            self.as_of)["records"][0]
        self.assertEqual(conflict["status"], "INSUFFICIENT")
        self.assertEqual(conflict["issues"]["entity"], "CONFLICTING_PRIOR_BATCH")
        stored = self.brain.db.one("SELECT body FROM evidence WHERE id=?", (first,))
        self.assertEqual(json.loads(stored["body"])["data"]["price"], "100")

    def test_signed_evidence_policy_blocks_unsigned_market_intake(self):
        scoped = Brain(self.directory / "signed", {"op": "operator"}, initialize=True,
                       company="C1", require_signed_evidence=True)
        self.addCleanup(scoped.db.close)
        row = self.row("COMPETITOR", "A", "100")
        mapping = {key: key for key in TYPES["market_observation"]
                   if key not in {"observed_at", "received_at"}}
        with self.assertRaises(PermissionError):
            scoped.ingest("op", "market_observation", "unsigned", [row], mapping, self.as_of)

    def test_index_reports_coverage_change_between_periods(self):
        ids = [
            self.ingest(self.row("COMPETITOR", "A", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "B", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "A", "110", offset=1)),
        ]
        result = self.market.market_index(
            "aud", "C1", "SKU-1", ids, (self.today-timedelta(days=4)).isoformat(), self.as_of,
            (self.today-timedelta(days=4)).isoformat(), "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")
        self.assertEqual(result["result"]["coverage_change_competitors"], -1)
        self.assertEqual([p["competitor_count"] for p in result["result"]["periods"]], [2, 1])

    def test_historical_mad_outlier_is_explained_with_evidence(self):
        ids = [
            self.ingest(self.row("COMPETITOR", "A", "100", offset=5)),
            self.ingest(self.row("COMPETITOR", "A", "100", offset=4)),
            self.ingest(self.row("COMPETITOR", "A", "100", offset=3)),
            self.ingest(self.row("COMPETITOR", "A", "150", offset=1)),
        ]
        result = self.market.market_signals(
            "aud", "C1", "SKU-1", ids, (self.today-timedelta(days=5)).isoformat(), self.as_of,
            "IQD", "BAGHDAD", "WHOLESALE", "CASE", "12")
        signal = next(s for s in result["result"]["signals"] if s["type"] == "HISTORICAL_PRICE_OUTLIER")
        self.assertEqual(signal["historical_median"], "100")
        self.assertTrue(signal["evidence_ids"])

    def test_stale_observations_are_retained_as_history_but_excluded_from_position(self):
        own = self.ingest(self.row("COMPANY", "C1", "100"))
        old = [self.ingest(self.row("COMPETITOR", name, "90", offset=45)) for name in ("A", "B", "C")]
        result = self.position([own, *old])["result"]
        self.assertEqual(result["competitor_count"], 0)
        self.assertEqual(result["excluded_records"]["STALE"], 3)

    def test_legacy_market_trend_remains_available(self):
        mapping = {key: key for key in TYPES["market"]}
        first_day = (self.today-timedelta(days=2)).isoformat()
        second_day = (self.today-timedelta(days=1)).isoformat()
        first = self.brain.ingest("op", "market", "legacy", [{
            "company": "C1", "product": "SKU-1", "day": first_day,
            "competitor": "A", "price": "100", "currency": "IQD"}], mapping, self.as_of)["records"][0]["id"]
        second = self.brain.ingest("op", "market", "legacy", [{
            "company": "C1", "product": "SKU-1", "day": second_day,
            "competitor": "A", "price": "105", "currency": "IQD"}], mapping, self.as_of)["records"][0]["id"]
        self.assertEqual(Analytics(self.brain).market_trend("aud", [first, second])["direction"], "UP")
        same_day = self.as_of
        comparison_ids = []
        for seller, price in (("A", "100"), ("B", "110")):
            comparison_ids.append(self.brain.ingest("op", "market", "legacy", [{
                "company": "C1", "product": "SKU-1", "day": same_day,
                "competitor": seller, "price": price, "currency": "IQD"}],
                mapping, self.as_of)["records"][0]["id"])
        self.assertEqual(Analytics(self.brain).compare("aud", "market", comparison_ids)["low"], "100")


if __name__ == "__main__":
    unittest.main()
