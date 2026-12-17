"""Recalculation outputs must be created after the latest review request."""
from concurrent.futures import ThreadPoolExecutor
import json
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

    def ingest(self, *, revenue="100", source="original", product="P"):
        row = {
            "company": "ACME", "product": product, "day": self.day, "site": "HQ",
            "channel": "retail", "currency": "IQD", "units": "10", "planned_units": "15",
            "revenue": revenue, "planned_revenue": "150", "cost": "60", "planned_cost": "60",
        }
        return self.brain.ingest("op", "performance", source, [row],
                                 {key: key for key in row}, "2026-12-13")["records"][0]

    def corrected_evidence(self, product="P", *, original=None, companions=()):
        original = original or self.ingest(product=product)
        original_snapshot = Intelligence(self.brain).performance(
            "aud", "ACME", [original["id"], *companions], ["site"])
        conflict = self.ingest(revenue="120", source="challenger", product=product)
        conflict_id = conflict["conflict_id"]
        self.service.transition("rev", conflict_id, f"review-{product}", "review", "Review source conflict",
                                "AUTH-REVIEW", 0)
        item = self.service.read("aud", conflict_id)
        selected = item["submissions"][0]["submission_id"]
        correction = self.service.transition(
            "aud", conflict_id, f"resolve-{product}", "supersede", "Select validated replacement",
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

    def test_malformed_recalculation_request_fails_closed(self):
        correction, replacement, original = self.corrected_evidence()
        conn = self.brain.db.connection
        self.brain.event(conn, "rev", "evidence_impact_review", correction, {
            "action": "request_recalculation", "object_id": original,
            "output_kind": "snapshot", "scope": {"company": "ACME", "kind": "performance/v1"},
        })
        before = checkpoint(self.brain, "aud")
        count = self.brain.db.one("SELECT COUNT(*) FROM intelligence_snapshots")[0]
        with self.assertRaisesRegex(ValueError, "malformed recalculation request journal event"):
            Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM intelligence_snapshots")[0], count)
        self.assertEqual(checkpoint(self.brain, "aud"), before)

    def test_multiple_corrections_and_objects_attest_same_output_independently(self):
        # Both historical calculations must authorize the same complete input set.
        q = self.ingest(product="Q")
        correction_a, replacement_a, original_a = self.corrected_evidence("P", companions=[q["id"]])
        correction_b, replacement_b, original_b = self.corrected_evidence(
            "Q", original=q, companions=[replacement_a])
        self.service.review_impact("rev", correction_a, "request-a", original_a,
                                   "request_recalculation", "AUTH-REQUEST-A")
        self.service.review_impact("rev", correction_b, "request-b", original_b,
                                   "request_recalculation", "AUTH-REQUEST-B")
        combined = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement_a, replacement_b], ["site"])
        conn = self.brain.db.connection
        rows = list(conn.execute(
            "SELECT details FROM journal WHERE action='recalculation_generated' AND reference=?",
            (combined["version"],)))
        parsed = [json.loads(row["details"]) for row in rows]
        self.assertEqual({
            (item["correction_id"], item["object_id"], item["replacement_evidence_id"])
            for item in parsed
        }, {
            (correction_a, original_a, replacement_a),
            (correction_b, original_b, replacement_b),
        })
        self.assertEqual(len(parsed), 2)
        for suffix, correction, original in (
            ("a", correction_a, original_a), ("b", correction_b, original_b)
        ):
            recorded = self.service.review_impact(
                "rev", correction, "record-" + suffix, original, "record_recalculation",
                "AUTH-RECORD-" + suffix, replacement_output_id=combined["version"])
            self.assertEqual(recorded["replacement_output_id"], combined["version"])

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


    def test_non_object_and_blank_generation_receipts_fail_closed(self):
        malformed_receipts = (
            ["not", "an", "object"],
            {"request_sequence": 1, "correction_id": " ", "object_id": "old",
             "replacement_evidence_id": "replacement"},
        )
        for index, details in enumerate(malformed_receipts):
            with self.subTest(index=index):
                correction, replacement, original = self.corrected_evidence(f"P{index}")
                candidate = Intelligence(self.brain).performance(
                    "aud", "ACME", [replacement], ["site"])
                self.service.review_impact("rev", correction, f"request-{index}", original,
                                           "request_recalculation", "AUTH-REQUEST")
                self.brain.event(self.brain.db.connection, "aud", "recalculation_generated",
                                 candidate["version"], details)
                before = checkpoint(self.brain, "aud")
                with self.assertRaisesRegex(
                    ValueError, "malformed recalculation generation journal event"
                ):
                    Intelligence(self.brain).performance(
                        "aud", "ACME", [replacement], ["site"])
                self.assertEqual(checkpoint(self.brain, "aud"), before)

    def test_generation_receipts_reject_missing_blank_and_non_integer_fields(self):
        malformed_receipts = (
            {"request_sequence": True, "correction_id": "c", "object_id": "o",
             "replacement_evidence_id": "r"},
            {"request_sequence": 0, "correction_id": "c", "object_id": "o",
             "replacement_evidence_id": "r"},
            {"request_sequence": 1, "correction_id": "c", "object_id": " ",
             "replacement_evidence_id": "r"},
            {"request_sequence": 1, "correction_id": "c", "object_id": "o",
             "replacement_evidence_id": ""},
            {"request_sequence": 1, "correction_id": "c", "object_id": "o"},
            "{not-json",
        )
        for index, details in enumerate(malformed_receipts):
            with self.subTest(index=index):
                correction, replacement, original = self.corrected_evidence(f"EDGE-{index}")
                candidate = Intelligence(self.brain).performance(
                    "aud", "ACME", [replacement], ["site"])
                self.service.review_impact("rev", correction, f"edge-request-{index}", original,
                                           "request_recalculation", "AUTH-REQUEST")
                self.brain.event(self.brain.db.connection, "aud", "recalculation_generated",
                                 candidate["version"], details)
                before = checkpoint(self.brain, "aud")
                with self.assertRaisesRegex(
                    ValueError, "malformed recalculation generation journal event"
                ):
                    Intelligence(self.brain).performance(
                        "aud", "ACME", [replacement], ["site"])
                self.assertEqual(checkpoint(self.brain, "aud"), before)

if __name__ == "__main__":
    unittest.main()
