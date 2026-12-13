"""Regression coverage for archive-preserving ingestion reconciliation."""
import tempfile
import unittest
from pathlib import Path

from rc3.independent.data import TYPES
from rc3.independent.forecast import Forecasts
from rc3.independent.intelligence import Intelligence
from rc3.independent.store import Brain


class FoundationReconciliation(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.brain = Brain(Path(directory.name), {"op": "operator", "aud": "auditor"},
                           company="ACME", initialize=True)
        self.addCleanup(self.brain.db.close)

    def ingest(self, kind, row, source="original"):
        return self.brain.ingest("op", kind, source, [row],
                                 {name: name for name in TYPES[kind]}, "2026-12-12")

    def test_equivalent_submission_preserves_first_evidence_and_new_lineage(self):
        row = {"company": "ACME", "product": "P", "day": "2026-12-12", "units": "2"}
        initial = self.ingest("demand_actual", row)["records"][0]
        self.assertEqual(self.ingest("demand_actual", row)["records"][0], initial)
        repeated = {**row, "units": "2.00"}
        for _ in range(2):
            result = self.ingest("demand_actual", repeated, "later-export")
            self.assertEqual(result["records"][0], initial)
            notice, = result["duplicate_submissions"]
            self.assertEqual(notice["evidence_id"], initial["id"])
            self.assertEqual(notice["lineage"]["units"]["source"], "later-export")
            self.assertNotEqual(notice["source_digest"], initial["source_digest"])
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM evidence")[0], 1)
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) FROM journal WHERE action='ingest_duplicate'")[0], 1)

    def test_current_performance_blocks_conflict_and_preserves_prior_snapshot(self):
        row = {key: "1" for key in TYPES["performance"]}
        row.update(company="ACME", product="P", day="2026-12-12",
                   site="S", channel="retail", currency="IQD")
        original = self.ingest("performance", row)["records"][0]
        engine = Intelligence(self.brain)
        snapshot = engine.performance("aud", "ACME", [original["id"]], ["site"])
        conflict = self.ingest("performance", {**row, "units": "2"}, "later-export")["records"][0]
        self.assertEqual(conflict["issues"]["entity"], "CONFLICTING_PRIOR_BATCH")
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            engine.performance("aud", "ACME", [original["id"]], ["site"])
        self.assertEqual(engine.read("aud", snapshot["version"]), snapshot)
        unrelated = self.ingest("performance", {**row, "product": "OTHER"})["records"][0]
        self.assertEqual(engine.performance("aud", "ACME", [unrelated["id"]], ["site"])["company"], "ACME")

    def test_conflicted_observation_blocks_current_forecast(self):
        row = {"company": "ACME", "product": "P", "day": "2026-12-12", "units": "2"}
        original = self.ingest("demand_actual", row)["records"][0]
        self.ingest("demand_actual", {**row, "units": "3"}, "later-export")
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            Forecasts(self.brain).create("op", [original["id"]], 1, 1)
