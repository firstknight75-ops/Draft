"""Recalculation outputs must be created after the latest review request."""
import tempfile
import unittest
from pathlib import Path

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.intelligence import Intelligence
from rc3.independent.reconciliation import Reconciliation
from rc3.independent.store import Brain


class RecalculationOrderingTests(unittest.TestCase):
    principals = {"op": "operator", "rev": "reviewer", "aud": "auditor"}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.brain = Brain(Path(temporary.name), self.principals, company="ACME", initialize=True)
        self.addCleanup(self.brain.db.close)
        self.service = Reconciliation(self.brain)
        self.day = "2026-12-12"

    def ingest(self, *, revenue="100", source="original"):
        row = {
            "company": "ACME", "product": "P", "day": self.day, "site": "HQ",
            "channel": "retail", "currency": "IQD", "units": "10", "planned_units": "15",
            "revenue": revenue, "planned_revenue": "150", "cost": "60", "planned_cost": "60",
        }
        return self.brain.ingest("op", "performance", source, [row],
                                 {key: key for key in row}, "2026-12-13")["records"][0]

    def test_precomputed_output_cannot_be_retroactively_recorded_as_recalculation(self):
        original = self.ingest()
        original_snapshot = Intelligence(self.brain).performance(
            "aud", "ACME", [original["id"]], ["site"])
        conflict = self.ingest(revenue="120", source="challenger")
        conflict_id = conflict["conflict_id"]
        self.service.transition("rev", conflict_id, "review-1", "review", "Review source conflict",
                                "AUTH-REVIEW", 0)
        item = self.service.read("aud", conflict_id)
        selected = item["submissions"][0]["submission_id"]
        correction = self.service.transition(
            "aud", conflict_id, "resolve-1", "supersede", "Select validated replacement",
            "AUTH-SUPERSEDE", 1, effective_at=self.day + "T00:00:00Z", selection=selected)
        correction_id = correction["correction_id"]
        replacement_id = correction["replacement_id"]
        object_id = original_snapshot["version"]

        # This output depends on the corrected evidence but exists before the reviewer requests recalculation.
        precomputed = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement_id], ["site"])
        self.service.review_impact("rev", correction_id, "order-request", object_id,
                                   "request_recalculation", "AUTH-REQUEST")
        before = checkpoint(self.brain, "aud")

        with self.assertRaisesRegex(ValueError, "after the latest recalculation request"):
            self.service.review_impact("rev", correction_id, "retroactive-record", object_id,
                                       "record_recalculation", "AUTH-RECORD",
                                       replacement_output_id=precomputed["version"])

        self.assertEqual(checkpoint(self.brain, "aud"), before)
        history = self.service.impacts("aud", correction_id)["review_history"]
        self.assertEqual([row["action"] for row in history], ["request_recalculation"])


    def test_newer_recalculation_request_invalidates_output_from_earlier_request(self):
        original = self.ingest()
        original_snapshot = Intelligence(self.brain).performance(
            "aud", "ACME", [original["id"]], ["site"])
        conflict = self.ingest(revenue="120", source="challenger")
        conflict_id = conflict["conflict_id"]
        self.service.transition("rev", conflict_id, "review-1", "review", "Review source conflict",
                                "AUTH-REVIEW", 0)
        item = self.service.read("aud", conflict_id)
        selected = item["submissions"][0]["submission_id"]
        correction = self.service.transition(
            "aud", conflict_id, "resolve-1", "supersede", "Select validated replacement",
            "AUTH-SUPERSEDE", 1, effective_at=self.day + "T00:00:00Z", selection=selected)
        correction_id = correction["correction_id"]
        replacement_id = correction["replacement_id"]
        object_id = original_snapshot["version"]

        self.service.review_impact("rev", correction_id, "first-request", object_id,
                                   "request_recalculation", "AUTH-REQUEST-1")
        output_after_first_request = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement_id], ["site"], recalculation_request_id="first-request")
        self.service.review_impact("rev", correction_id, "second-request", object_id,
                                   "request_recalculation", "AUTH-REQUEST-2")
        before = checkpoint(self.brain, "aud")

        with self.assertRaisesRegex(ValueError, "after the latest recalculation request"):
            self.service.review_impact("rev", correction_id, "record-between-requests", object_id,
                                       "record_recalculation", "AUTH-RECORD",
                                       replacement_output_id=output_after_first_request["version"])

        self.assertEqual(checkpoint(self.brain, "aud"), before)
        history = self.service.impacts("aud", correction_id)["review_history"]
        self.assertEqual([row["action"] for row in history],
                         ["request_recalculation", "request_recalculation"])

        output_after_second_request = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement_id], ["site"], recalculation_request_id="second-request")
        # Content-addressed persistence reuses the same immutable output ID;
        # the second calculation_run event must still prove a fresh invocation.
        self.assertEqual(output_after_second_request["version"], output_after_first_request["version"])
        accepted = self.service.review_impact(
            "rev", correction_id, "record-after-second-request", object_id,
            "record_recalculation", "AUTH-RECORD-2",
            replacement_output_id=output_after_second_request["version"])
        self.assertEqual(accepted["replacement_output_id"], output_after_second_request["version"])


if __name__ == "__main__":
    unittest.main()
