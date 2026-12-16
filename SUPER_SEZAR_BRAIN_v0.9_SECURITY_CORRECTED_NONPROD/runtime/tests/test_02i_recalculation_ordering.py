"""Recalculation outputs must be created after the latest review request."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import tempfile
from threading import Event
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

    def corrected_evidence(self):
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

        return correction_id, replacement_id, object_id

    def test_precomputed_output_cannot_be_retroactively_recorded_as_recalculation(self):
        correction_id, replacement_id, object_id = self.corrected_evidence()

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

        recomputed = Intelligence(self.brain).performance("aud", "ACME", [replacement_id], ["site"])
        self.assertEqual(recomputed["version"], precomputed["version"])
        receipt = self.service.review_impact("rev", correction_id, "retroactive-record", object_id,
                                             "record_recalculation", "AUTH-RECORD",
                                             replacement_output_id=recomputed["version"])
        self.assertEqual(receipt["replacement_output_id"], recomputed["version"])

        before_replay = checkpoint(self.brain, "aud")
        self.assertEqual(receipt, self.service.review_impact(
            "rev", correction_id, "retroactive-record", object_id, "record_recalculation",
            "AUTH-RECORD", replacement_output_id=recomputed["version"]))
        with self.assertRaisesRegex(ValueError, "already recorded"):
            self.service.review_impact("rev", correction_id, "duplicate", object_id,
                                       "record_recalculation", "AUTH-RECORD",
                                       replacement_output_id=recomputed["version"])
        self.assertEqual(checkpoint(self.brain, "aud"), before_replay)

    def test_newer_concurrent_request_invalidates_earlier_calculation(self):
        correction, replacement, original = self.corrected_evidence()
        self.service.review_impact("rev", correction, "first", original,
                                   "request_recalculation", "AUTH-REQUEST")
        worker_ready, calculating, request_begin = Event(), Event(), Event()
        ordering = []

        def calculate():
            other = Brain(self.brain.db.path.parent, self.principals, company="ACME")
            conn = other.db.connection
            try:
                def trace(sql):
                    if sql == "COMMIT":
                        calculating.set()
                        ordering.append((conn.in_transaction, request_begin.wait(10)))
                conn.set_trace_callback(trace)
                worker_ready.set()
                return Intelligence(other).performance("aud", "ACME", [replacement], ["site"])
            finally:
                other.db.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(calculate)
            conn = self.brain.db.connection
            try:
                self.assertTrue(worker_ready.wait(10))
                self.assertTrue(calculating.wait(10))
                conn.set_trace_callback(lambda sql: request_begin.set() if sql == "BEGIN IMMEDIATE" else None)
                self.service.review_impact("rev", correction, "second", original,
                                           "request_recalculation", "AUTH-REQUEST")
            finally:
                request_begin.set()
                conn.set_trace_callback(None)
            old = future.result(timeout=15)
        self.assertEqual(ordering, [(True, True)])
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "after the latest recalculation request"):
            self.service.review_impact("rev", correction, "record", original,
                                       "record_recalculation", "AUTH-RECORD", old["version"])
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        new = Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        result = self.service.review_impact("rev", correction, "record", original,
                                            "record_recalculation", "AUTH-RECORD", new["version"])
        self.assertEqual(result["replacement_output_id"], old["version"])

    def test_malformed_generation_journal_event_fails_closed(self):
        correction, replacement, original = self.corrected_evidence()
        candidate = Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        self.service.review_impact("rev", correction, "request", original,
                                   "request_recalculation", "AUTH-REQUEST")
        conn = self.brain.db.connection
        self.brain.event(conn, "aud", "recalculation_generated", candidate["version"], {
            "correction_id": correction, "object_id": original,
            "replacement_evidence_id": replacement,
        })
        before = checkpoint(self.brain, "aud")
        count = self.brain.db.one("SELECT COUNT(*) FROM intelligence_snapshots")[0]
        with self.assertRaisesRegex(ValueError, "malformed recalculation generation journal event"):
            Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM intelligence_snapshots")[0], count)
        self.assertEqual(checkpoint(self.brain, "aud"), before)

    def test_invalid_generation_sequence_type_fails_closed(self):
        correction, replacement, original = self.corrected_evidence()
        candidate = Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        self.service.review_impact("rev", correction, "request", original,
                                   "request_recalculation", "AUTH-REQUEST")
        conn = self.brain.db.connection
        self.brain.event(conn, "aud", "recalculation_generated", candidate["version"], {
            "request_sequence": True, "correction_id": correction, "object_id": original,
            "replacement_evidence_id": replacement,
        })
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "malformed recalculation generation journal event"):
            Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        self.assertEqual(checkpoint(self.brain, "aud"), before)

    def test_generation_failure_rolls_back_output_and_allows_retry(self):
        correction, replacement, original = self.corrected_evidence()
        scope = Intelligence(self.brain)
        candidate = scope.performance("aud", "ACME", [replacement], ["product"])
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "recorded request required"):
            self.service.review_impact("rev", correction, "record", original,
                                       "record_recalculation", "AUTH-RECORD", candidate["version"])
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        self.service.review_impact("rev", correction, "request", original,
                                   "request_recalculation", "AUTH-REQUEST")
        before = checkpoint(self.brain, "aud")
        count = self.brain.db.one("SELECT COUNT(*) FROM intelligence_snapshots")[0]
        conn = self.brain.db.connection
        conn.execute("""CREATE TEMP TRIGGER fail_generation BEFORE INSERT ON journal
                        WHEN NEW.action = 'recalculation_generated'
                        BEGIN SELECT RAISE(ABORT, 'fixture generation failure'); END""")
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture generation failure"):
                scope.performance("aud", "ACME", [replacement], ["site"])
        finally:
            conn.execute("DROP TRIGGER fail_generation")
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM intelligence_snapshots")[0], count)
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        new = scope.performance("aud", "ACME", [replacement], ["site"])
        output = self.service.review_impact("rev", correction, "record", original,
                                            "record_recalculation", "AUTH-RECORD", new["version"])
        self.assertEqual(output["replacement_output_id"], new["version"])


if __name__ == "__main__":
    unittest.main()
