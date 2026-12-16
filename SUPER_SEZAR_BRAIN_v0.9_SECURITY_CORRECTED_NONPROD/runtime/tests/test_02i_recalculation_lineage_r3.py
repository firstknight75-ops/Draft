"""Recalculation outputs must be created after the latest review request."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from pathlib import Path

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.intelligence import Intelligence, require_current_snapshot
from rc3.independent.data import fingerprint, stable
from rc3.independent.forecast import Forecasts
from rc3.independent.reconciliation import Reconciliation, _calculation_company, _effective_lineage, _evidence_locations, _expected_inputs, _recalculation_eligible, _recalculation_generation_event, _recalculation_request_details, _snapshot_recalculation_supported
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

    def test_generation_receipt_rejects_manifest_mismatch_and_duplicates(self):
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "evidence_impact_review", "correction-mismatch", {
                "action": "request_recalculation", "object_id": "calculation-mismatch",
            })
            request_sequence = conn.execute(
                "SELECT sequence FROM journal WHERE action='evidence_impact_review' "
                "AND reference='correction-mismatch'"
            ).fetchone()["sequence"]
            self.brain.event(conn, "op", "recalculation_generated", "version-mismatch", {
                "request_sequence": request_sequence, "correction_id": "correction-mismatch",
                "object_id": "calculation-mismatch", "replacement_evidence_id": "replacement",
                "input_manifest_sha256": "wrong-digest",
            })
            with self.assertRaisesRegex(ValueError, "manifest mismatch"):
                _recalculation_generation_event(
                    conn, "version-mismatch", request_sequence, "correction-mismatch",
                    "calculation-mismatch", "replacement", "expected-digest",
                )

            self.brain.event(conn, "op", "evidence_impact_review", "correction-duplicate", {
                "action": "request_recalculation", "object_id": "calculation-duplicate",
            })
            duplicate_sequence = conn.execute(
                "SELECT sequence FROM journal WHERE action='evidence_impact_review' "
                "AND reference='correction-duplicate'"
            ).fetchone()["sequence"]
            receipt = {
                "request_sequence": duplicate_sequence, "correction_id": "correction-duplicate",
                "object_id": "calculation-duplicate", "replacement_evidence_id": "replacement",
                "input_manifest_sha256": "expected-digest",
            }
            self.brain.event(conn, "op", "recalculation_generated", "version-duplicate", receipt)
            self.brain.event(conn, "op", "recalculation_generated", "version-duplicate", receipt)
            with self.assertRaisesRegex(ValueError, "duplicate recalculation generation"):
                _recalculation_generation_event(
                    conn, "version-duplicate", duplicate_sequence, "correction-duplicate",
                    "calculation-duplicate", "replacement", "expected-digest",
                )

    def test_foreign_review_history_is_attributed_before_payload_validation(self):
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "evidence_impact", "foreign-correction", {
                "correction_id": "foreign-correction", "company": "OTHER",
                "original_evidence_ids": ["foreign-evidence"], "replacement_id": None, "objects": [],
            })
            self.brain.event(conn, "op", "evidence_impact_review", "foreign-correction", {})
            self.assertIsNone(
                self.service._latest_recalculation_request(conn, "foreign-object", "ACME")
            )

            self.brain.event(conn, "op", "evidence_impact", "current-correction", {
                "correction_id": "current-correction", "company": "ACME",
                "original_evidence_ids": ["current-evidence"], "replacement_id": None, "objects": [],
            })
            self.brain.event(conn, "op", "evidence_impact_review", "current-correction", {})
            with self.assertRaisesRegex(ValueError, "malformed recalculation review"):
                self.service._latest_recalculation_request(conn, "current-object", "ACME")

    def test_single_company_impact_record_is_accepted_by_lineage_reader(self):
        original = self.ingest()["id"]
        Intelligence(self.brain).performance("aud", "ACME", [original], ["site"])
        conflict = self.ingest(revenue="120", source="lineage-single-impact")[ "conflict_id" ]
        self.service.transition("rev", conflict, "lineage-review", "review", "Review", "AUTH", 0)
        selection = self.service.read("aud", conflict)["submissions"][0]["submission_id"]
        correction = self.service.transition(
            "aud", conflict, "lineage-correct", "supersede", "Correct", "AUTH", 1,
            effective_at=self.day + "T00:00:00Z", selection=selection)
        with self.brain.db.transaction() as conn:
            resolved = _effective_lineage(conn, [(("inputs", "evidence_ids", 0), original)], "ACME")
        self.assertEqual(resolved[0][0], correction["replacement_id"])
        self.assertEqual(len(resolved[0][1]), 1)
        self.assertEqual(resolved[0][1][0]["correction_id"], correction["correction_id"])

    def test_three_successive_corrections_trace_original_and_accepted_versions(self):
        calculate = Intelligence(self.brain).performance
        original = self.ingest()["id"]
        originals = [calculate("aud", "ACME", [original], ["site"])["version"]]
        evidence = original
        for step in range(1, 4):
            conflict = self.ingest(revenue=str(100 + step), source=f"source-{step}")["conflict_id"]
            self.service.transition("rev", conflict, f"review-{step}", "review", "Reviewed", "AUTH", 0)
            selection = self.service.read("aud", conflict)["submissions"][0]["submission_id"]
            correction = self.service.transition("aud", conflict, f"fix-{step}", "supersede", "Corrected",
                                                 "AUTH", 1, effective_at=self.day + "T00:00:00Z",
                                                 selection=selection)
            key = correction["correction_id"]
            report = self.service.impacts("aud", key)
            objects = {obj["object_id"]: obj for obj in report["objects"]}
            self.assertTrue(all(identifier in objects for identifier in originals))
            root = objects[originals[0]]["lineage_references"][0]
            self.assertEqual(root["evidence_id"], original)
            self.assertEqual(len(root["edges"]), step)
            self.assertEqual(root["edges"][-1]["predecessor"], evidence)
            self.assertEqual(len(report["calculation_transitions"]), step - 1)
            self.service.review_impact("rev", key, f"request-{step}", originals[-1],
                                       "request_recalculation", "AUTH")
            evidence = correction["replacement_id"]
            output = calculate("aud", "ACME", [evidence], ["site"])["version"]
            self.service.review_impact("rev", key, f"receipt-{step}", originals[-1],
                                       "record_recalculation", "AUTH", output)
            originals.append(output)

    def test_public_multi_predecessor_strategy_correction_coalesces_exactly(self):
        first = self.ingest()
        # A synthetic earlier admission of the same business observation. The current
        # ingest API deliberately deduplicates this, so seed only the legacy precondition.
        second = {key: value for key, value in first.items() if key != "id"}
        second["source"] = "earlier-admission"
        second_id = fingerprint({"kind": "performance", "record": second})
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO evidence VALUES (?,?,?)",
                         (second_id, "performance", stable({**second, "id": second_id})))
            self.brain.event(conn, "op", "ingest", second_id, {"kind": "performance"})
        engine = Intelligence(self.brain)
        objective = {"m": {"unit": "IQD", "horizon": "day", "direction": "maximize",
                           "reference": "0", "scale": "1", "weight": "1", "priority": 0,
                           "minimum": None, "maximum": None}}

        def calculate(ids):
            return engine.evaluate("aud", "ACME", objective, {
                "evidence_id": {"effects": {"m": "1"}, "evidence_ids": ids, "assumptions": ["x"]},
                "b": {"effects": {"m": "2"}, "evidence_ids": ids, "assumptions": ["y"]},
            })["version"]

        original = calculate([first["id"], second_id])
        conflict = self.ingest(revenue="120", source="replacement")["conflict_id"]
        self.service.transition("rev", conflict, "review", "review", "Reviewed", "AUTH", 0)
        view = self.service.read("aud", conflict)
        self.assertCountEqual(view["existing_evidence"], [first["id"], second_id])
        correction = self.service.transition("aud", conflict, "fix", "supersede", "Corrected", "AUTH", 1,
                                             effective_at=self.day + "T00:00:00Z",
                                             selection=view["submissions"][0]["submission_id"])
        key, replacement = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "request", original, "request_recalculation", "AUTH")
        before = checkpoint(self.brain, "aud")
        with self.assertRaises(ValueError):
            calculate([replacement, replacement])
        with self.assertRaises(ValueError):
            calculate([replacement, second_id])
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        output = calculate([replacement])
        receipt = self.service.review_impact("rev", key, "receipt", original, "record_recalculation",
                                             "AUTH", output)
        self.assertEqual(receipt["replacement_output_id"], output)

    def test_two_forecast_corrections_preserve_all_calendar_inputs(self):
        forecast = Forecasts(self.brain)

        def ingest(day, units, source):
            row = {"company": "ACME", "product": "F", "day": day, "units": units}
            return self.brain.ingest("op", "demand_actual", source, [row], {k: k for k in row},
                                     "2026-12-13")["records"][0]

        days = [f"2026-12-{index:02d}" for index in range(1, 6)]
        history = [ingest(day, "10", "original")["id"] for day in days]
        current = list(history)
        original = forecast.create("op", history, 2, 3)["version"]
        corrections = []
        for index in (3, 1):
            conflict = ingest(days[index], "20", "challenger")["conflict_id"]
            self.service.transition("rev", conflict, f"review-{index}", "review", "Reviewed", "AUTH", 0)
            selection = self.service.read("aud", conflict)["submissions"][0]["submission_id"]
            correction = self.service.transition("aud", conflict, f"fix-{index}", "supersede",
                                                 "Corrected", "AUTH", 1, days[index] + "T00:00:00Z", selection)
            current[index] = correction["replacement_id"]
            corrections.append(correction["correction_id"])
        for step, correction in enumerate(corrections):
            self.service.review_impact("rev", correction, f"request-{step}", original,
                                       "request_recalculation", "AUTH")
            mixed = current.copy()
            mixed[1] = history[1]
            before = checkpoint(self.brain, "aud")
            with self.assertRaisesRegex(ValueError, "SUPERSEDED"):
                forecast.create("op", mixed, 2, 3)
            self.assertEqual(checkpoint(self.brain, "aud"), before)
            output = forecast.create("op", current, 2, 3)
            self.assertEqual(output["history"], current)
            self.service.review_impact("rev", correction, f"receipt-{step}", original,
                                       "record_recalculation", "AUTH", output["version"])

    def test_multiple_corrections_require_a_fresh_complete_manifest(self):
        originals = [self.ingest(product=product)["id"] for product in ("P", "Q")]
        calculate = Intelligence(self.brain).performance
        snapshot = calculate("aud", "ACME", originals, ["site"])["version"]

        def correct(product):
            conflict = self.ingest(product=product, revenue="120", source="challenger")["conflict_id"]
            self.service.transition("rev", conflict, f"review-{product}", "review", "Reviewed", "AUTH", 0)
            selected = self.service.read("aud", conflict)["submissions"][0]["submission_id"]
            return self.service.transition("aud", conflict, f"resolve-{product}", "supersede",
                                           "Validated", "AUTH", 1, effective_at=self.day + "T00:00:00Z",
                                           selection=selected)

        def request(correction, key):
            return self.service.review_impact("rev", correction, key, snapshot, "request_recalculation", "AUTH")

        def record(correction, key, version):
            return self.service.review_impact("rev", correction, key, snapshot, "record_recalculation",
                                              "AUTH", version)

        first = correct("P")
        request(first["correction_id"], "first-request")
        second = correct("Q")
        corrected = [first["replacement_id"], second["replacement_id"]]
        stale = calculate("aud", "ACME", corrected, ["site"])["version"]
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "exact authorized"):
            record(first["correction_id"], "stale-receipt", stale)
        self.assertEqual(checkpoint(self.brain, "aud"), before)

        request(second["correction_id"], "second-request")
        with self.assertRaisesRegex(ValueError, "after the latest"):
            record(second["correction_id"], "fresh-receipt", stale)
        with self.assertRaisesRegex(ValueError, "recorded request required"):
            record(first["correction_id"], "stale-receipt", stale)
        unrelated = self.ingest(product="R")["id"]
        invalid = calculate("aud", "ACME", [*corrected, unrelated], ["site"])["version"]
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "exact authorized"):
            record(second["correction_id"], "extra-receipt", invalid)
        self.assertEqual(checkpoint(self.brain, "aud"), before)

        fresh = calculate("aud", "ACME", corrected, ["site"])["version"]
        self.assertEqual(fresh, stale)
        receipt = record(second["correction_id"], "fresh-receipt", fresh)
        self.assertEqual(receipt["replacement_output_id"], fresh)
        request(first["correction_id"], "third-request")
        before = checkpoint(self.brain, "aud")
        self.assertEqual(record(second["correction_id"], "fresh-receipt", fresh), receipt)
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        with self.assertRaisesRegex(ValueError, "after the latest"):
            record(first["correction_id"], "third-receipt", fresh)

    def test_close_wrapper_failure_falls_back_to_closing_sqlite_handle(self):
        damaged = self.brain.db.connection
        before = checkpoint(self.brain, "aud")
        damaged.set_authorizer(lambda action, operation, *_:
                               sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION
                               and operation == "ROLLBACK" else sqlite3.SQLITE_OK)
        with patch.object(self.brain.db, "close", side_effect=OSError("close wrapper failure")):
            with self.assertRaisesRegex(ValueError, "abort write") as caught:
                with self.brain.db.transaction() as conn:
                    self.brain.event(conn, "aud", "rollback_probe", "test", {})
                    raise ValueError("abort write")
        self.assertIn("Connection close failed", " ".join(caught.exception.__notes__))
        with self.assertRaises(sqlite3.ProgrammingError):
            damaged.execute("SELECT 1")
        other = Brain(self.brain.db.path.parent, self.principals, company="ACME")
        self.addCleanup(other.db.close)
        self.assertEqual(checkpoint(other, "aud"), before)
        with other.db.transaction() as conn:
            self.assertTrue(conn.in_transaction)

    def test_failed_commit_and_rollback_discard_connection_and_release_lock(self):
        damaged = self.brain.db.connection
        other = Brain(self.brain.db.path.parent, self.principals, company="ACME")
        self.addCleanup(other.db.close)
        other.db.connection
        before = checkpoint(self.brain, "aud")
        damaged.set_authorizer(lambda action, operation, *_:
                               sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION
                               and operation in {"COMMIT", "ROLLBACK"} else sqlite3.SQLITE_OK)
        with self.assertRaises(sqlite3.DatabaseError) as caught:
            with self.brain.db.transaction() as conn:
                self.brain.event(conn, "aud", "rollback_probe", "test", {})
        self.assertIn("Rollback failed", caught.exception.__notes__[0])
        with self.assertRaises(sqlite3.ProgrammingError):
            damaged.execute("SELECT 1")
        self.assertIsNot(self.brain.db.connection, damaged)
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        with other.db.transaction() as conn:
            other.event(conn, "aud", "rollback_probe", "retry", {})
        self.assertNotEqual(checkpoint(self.brain, "aud"), before)

    def test_nested_cleanup_failure_poisoning_prevents_reconnect_inside_outer_transaction(self):
        damaged = self.brain.db.connection
        other = Brain(self.brain.db.path.parent, self.principals, company="ACME")
        self.addCleanup(other.db.close)
        before = checkpoint(other, "aud")

        with self.assertRaisesRegex(RuntimeError, "aborted after nested cleanup failure"):
            with self.brain.db.transaction() as outer:
                self.brain.event(outer, "aud", "nested_poison_probe", "outer", {})
                try:
                    with self.brain.db.transaction() as inner:
                        self.brain.event(inner, "aud", "nested_poison_probe", "inner", {})
                        damaged.set_authorizer(
                            lambda action, operation, *_:
                            sqlite3.SQLITE_DENY
                            if action == sqlite3.SQLITE_SAVEPOINT and operation == "ROLLBACK"
                            else sqlite3.SQLITE_OK
                        )
                        raise ValueError("force nested rollback failure")
                except ValueError:
                    pass
                with self.assertRaisesRegex(RuntimeError, "active transaction is aborted"):
                    _ = self.brain.db.connection

        with self.assertRaises(sqlite3.ProgrammingError):
            damaged.execute("SELECT 1")
        self.assertEqual(checkpoint(other, "aud"), before)
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) FROM journal WHERE action='nested_poison_probe'"
        )[0], 0)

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

    def test_receipt_replay_remains_idempotent_after_newer_request(self):
        correction, replacement, original = self.corrected_evidence()
        self.service.review_impact("rev", correction, "request-1", original,
                                   "request_recalculation", "AUTH-1")
        first_output = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement], ["site"]
        )["version"]
        first_receipt = self.service.review_impact(
            "rev", correction, "receipt-1", original, "record_recalculation",
            "AUTH-RECEIPT-1", first_output
        )
        before_replay = checkpoint(self.brain, "aud")

        with self.assertRaisesRegex(ValueError, "request ID already used for different input"):
            self.service.review_impact(
                "rev", correction, "receipt-1", original, "record_recalculation",
                "CHANGED-AUTH", first_output
            )
        self.assertEqual(checkpoint(self.brain, "aud"), before_replay)

        self.service.review_impact("rev", correction, "request-2", original,
                                   "request_recalculation", "AUTH-2")
        before_stale_replay = checkpoint(self.brain, "aud")
        self.assertEqual(first_receipt, self.service.review_impact(
            "rev", correction, "receipt-1", original, "record_recalculation",
            "AUTH-RECEIPT-1", first_output
        ))
        self.assertEqual(checkpoint(self.brain, "aud"), before_stale_replay)
        history = self.service.impacts("aud", correction)["review_history"]
        self.assertEqual([item["action"] for item in history],
                         ["request_recalculation", "record_recalculation", "request_recalculation"])

        second_output = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement], ["site"]
        )["version"]
        self.service.review_impact(
            "rev", correction, "receipt-2", original, "record_recalculation",
            "AUTH-RECEIPT-2", second_output
        )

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


    def test_withdrawn_evidence_routes_affected_forecast_to_human_review(self):
        forecasts = Forecasts(self.brain)
        days = [f"2026-12-{index:02d}" for index in range(1, 6)]

        def ingest(day, units, source):
            row = {"company": "ACME", "product": "WD", "day": day, "units": units}
            return self.brain.ingest(
                "op", "demand_actual", source, [row], {key: key for key in row}, "2026-12-13"
            )["records"][0]

        originals = [ingest(day, "10", "withdraw-forecast-original")["id"] for day in days]
        forecast = forecasts.create("op", originals, 2, 2)
        conflict = ingest(days[2], "20", "withdraw-forecast-challenger")
        conflict_id = conflict["conflict_id"]
        self.service.transition("rev", conflict_id, "withdraw-forecast-review", "review",
                                "Reviewed", "AUTH", 0)
        correction = self.service.transition(
            "aud", conflict_id, "withdraw-forecast-correction", "withdraw", "Evidence withdrawn",
            "AUTH", 1, effective_at=days[2] + "T00:00:00Z",
        )
        affected = next(
            item for item in self.service.impacts("aud", correction["correction_id"])["objects"]
            if item["object_id"] == forecast["version"]
        )
        self.assertEqual(affected["classification"], "REVIEW_REQUIRED")
        self.assertFalse(affected["recalculation_required"])
        with self.assertRaisesRegex(ValueError, "outside the applicable review scope"):
            self.service.review_impact(
                "rev", correction["correction_id"], "withdraw-forecast-request",
                forecast["version"], "request_recalculation", "AUTH",
            )

    def test_withdrawn_evidence_routes_affected_snapshot_to_human_review(self):
        original = self.ingest()
        snapshot = Intelligence(self.brain).performance("aud", "ACME", [original["id"]], ["site"])
        conflict = self.ingest(revenue="120", source="withdraw-challenger")
        conflict_id = conflict["conflict_id"]
        self.service.transition("rev", conflict_id, "withdraw-review", "review",
                                "Reviewed", "AUTH", 0)
        correction = self.service.transition(
            "aud", conflict_id, "withdraw-correction", "withdraw", "Evidence withdrawn",
            "AUTH", 1, effective_at=self.day + "T00:00:00Z",
        )
        self.assertIsNone(correction["replacement_id"])
        impact = self.service.impacts("aud", correction["correction_id"])
        affected = next(item for item in impact["objects"] if item["object_id"] == snapshot["version"])
        self.assertEqual(affected["classification"], "REVIEW_REQUIRED")
        self.assertFalse(affected["recalculation_required"])
        self.assertTrue(affected["review_required"])
        with self.assertRaisesRegex(ValueError, "outside the applicable review scope"):
            self.service.review_impact(
                "rev", correction["correction_id"], "withdraw-request", snapshot["version"],
                "request_recalculation", "AUTH",
            )
        acknowledged = self.service.review_impact(
            "rev", correction["correction_id"], "withdraw-acknowledge", snapshot["version"],
            "acknowledge", "AUTH",
        )
        self.assertEqual(acknowledged["action"], "acknowledge")

    def test_market_intelligence_producer_uses_exact_input_attestation(self):
        from rc3.independent.market_intelligence import MarketIntelligence

        market = MarketIntelligence(self.brain)
        mapping = {key: key for key in (
            "company", "product", "day", "seller_type", "seller", "price", "currency",
            "region", "channel", "unit", "pack_size",
        )}

        def ingest(seller_type, seller, price, source):
            row = {"company": "ACME", "product": "MKT", "day": self.day,
                   "seller_type": seller_type, "seller": seller, "price": price,
                   "currency": "IQD", "region": "BAGHDAD", "channel": "WHOLESALE",
                   "unit": "CASE", "pack_size": "12"}
            return self.brain.ingest(
                "op", "market_observation", source, [row], mapping, "2026-12-13"
            )["records"][0]

        own = ingest("COMPANY", "ACME", "100", "market-own")
        competitor_a = ingest("COMPETITOR", "A", "90", "market-a")
        competitor_b = ingest("COMPETITOR", "B", "110", "market-b")
        original_ids = [own["id"], competitor_a["id"], competitor_b["id"]]

        def calculate(ids):
            return market.market_position(
                "aud", "ACME", "MKT", ids, "2026-12-13", "IQD",
                "BAGHDAD", "WHOLESALE", "CASE", "12",
            )

        original = calculate(original_ids)
        conflict = ingest("COMPETITOR", "A", "95", "market-a-correction")
        self.assertIsNotNone(conflict["conflict_id"])
        self.service.transition("rev", conflict["conflict_id"], "market-review",
                                "review", "Reviewed", "AUTH", 0)
        selection = self.service.read("aud", conflict["conflict_id"])["submissions"][0]["submission_id"]
        correction = self.service.transition(
            "aud", conflict["conflict_id"], "market-correct", "supersede", "Corrected",
            "AUTH", 1, effective_at=self.day + "T00:00:00Z", selection=selection,
        )
        corrected_ids = [own["id"], correction["replacement_id"], competitor_b["id"]]
        self.service.review_impact(
            "rev", correction["correction_id"], "market-request", original["version"],
            "request_recalculation", "AUTH",
        )
        fresh = calculate(corrected_ids)
        receipt = self.service.review_impact(
            "rev", correction["correction_id"], "market-receipt", original["version"],
            "record_recalculation", "AUTH", fresh["version"],
        )
        self.assertEqual(receipt["replacement_output_id"], fresh["version"])
        self.assertEqual(fresh["kind"], "market_intelligence/v1")

    def test_forecast_recalculation_supports_business_and_entity_series(self):
        forecasts = Forecasts(self.brain)
        cases = ("business_actual", "entity_observation")
        for kind in cases:
            with self.subTest(series_kind=kind):
                days = [f"2026-12-{index:02d}" for index in range(1, 6)]

                def ingest(day, value, source):
                    if kind == "business_actual":
                        row = {"company": "ACME", "product": "P-" + kind, "day": day,
                               "metric": "sales_units", "unit": "each", "units": value}
                    else:
                        row = {"company": "ACME", "entity_type": "warehouse", "entity_id": "W-" + kind,
                               "day": day, "observed_at": day + "T12:00:00Z",
                               "metric": "throughput", "unit": "cases", "currency": "NONE",
                               "observed_value": value}
                    return self.brain.ingest(
                        "op", kind, source, [row], {key: key for key in row}, "2026-12-13"
                    )

                originals = [ingest(day, "10", "original-" + kind)["records"][0]["id"] for day in days]
                original_forecast = forecasts.create("op", originals, 2, 2, kind=kind)
                conflict = ingest(days[2], "20", "challenger-" + kind)["records"][0]
                self.assertIsNotNone(conflict["conflict_id"])
                conflict_id = conflict["conflict_id"]
                self.service.transition("rev", conflict_id, "review-" + kind, "review",
                                        "Reviewed", "AUTH", 0)
                selection = self.service.read("aud", conflict_id)["submissions"][0]["submission_id"]
                correction = self.service.transition(
                    "aud", conflict_id, "correct-" + kind, "supersede", "Corrected", "AUTH", 1,
                    effective_at=days[2] + "T00:00:00Z", selection=selection,
                )
                corrected = list(originals)
                corrected[2] = correction["replacement_id"]

                # A calculation created before the request cannot satisfy that later request.
                pre_request = forecasts.create("op", corrected, 2, 2, kind=kind)
                self.service.review_impact(
                    "rev", correction["correction_id"], "request-" + kind,
                    original_forecast["version"], "request_recalculation", "AUTH",
                )
                with self.assertRaisesRegex(ValueError, "after the latest"):
                    self.service.review_impact(
                        "rev", correction["correction_id"], "stale-receipt-" + kind,
                        original_forecast["version"], "record_recalculation", "AUTH",
                        pre_request["version"],
                    )

                fresh = forecasts.create("op", corrected, 2, 2, kind=kind)
                receipt = self.service.review_impact(
                    "rev", correction["correction_id"], "fresh-receipt-" + kind,
                    original_forecast["version"], "record_recalculation", "AUTH",
                    fresh["version"],
                )
                self.assertEqual(receipt["replacement_output_id"], fresh["version"])
                self.assertEqual(fresh.get("series_kind"), kind)

    def test_typed_evidence_locations_cover_supported_snapshot_contracts(self):
        cases = [
            ("performance/v1", {"evidence_ids": ["p1", "p2"]}, [
                (("inputs", "evidence_ids", 0), "p1"),
                (("inputs", "evidence_ids", 1), "p2"),
            ]),
            ("market_intelligence/v1", {"evidence_ids": ["m1", "m2"]}, [
                (("inputs", "evidence_ids", 0), "m1"),
                (("inputs", "evidence_ids", 1), "m2"),
            ]),
            ("strategic_scenario/v1", {"alternatives": {
                "B": {"evidence_ids": ["b1"]}, "A": {"evidence_ids": ["a1", "a2"]},
            }}, [
                (("inputs", "alternatives", "A", "evidence_ids", 0), "a1"),
                (("inputs", "alternatives", "A", "evidence_ids", 1), "a2"),
                (("inputs", "alternatives", "B", "evidence_ids", 0), "b1"),
            ]),
            ("portfolio/v1", {"decisions": {
                "D2": {"evidence_ids": ["d2"]}, "D1": {"evidence_ids": ["d1"]},
            }}, [
                (("inputs", "decisions", "D1", "evidence_ids", 0), "d1"),
                (("inputs", "decisions", "D2", "evidence_ids", 0), "d2"),
            ]),
            ("period_schedule/v1", {"initiatives": {
                "I2": {"evidence_ids": ["i2"]}, "I1": {"evidence_ids": ["i1"]},
            }}, [
                (("inputs", "initiatives", "I1", "evidence_ids", 0), "i1"),
                (("inputs", "initiatives", "I2", "evidence_ids", 0), "i2"),
            ]),
        ]
        for contract, inputs, expected in cases:
            with self.subTest(contract=contract):
                self.assertEqual(list(_evidence_locations(inputs, contract)), expected)
        self.assertEqual(list(_evidence_locations({"evidence_ids": ["ignored"]}, "portfolio_outcome/v1")), [])
        self.assertEqual(list(_evidence_locations({"evidence_ids": ["ignored"]}, "decision_learning_input/v1")), [])
        self.assertTrue(_snapshot_recalculation_supported("market_intelligence/v1"))
        self.assertFalse(_snapshot_recalculation_supported("decision_learning_input/v1"))
        self.assertFalse(_snapshot_recalculation_supported("portfolio_outcome/v1"))

    def test_multi_predecessor_aliases_coalesce_within_every_typed_evidence_set(self):
        cases = {
            "performance/v1": {"evidence_ids": ["old-a", "old-b"]},
            "market_intelligence/v1": {"evidence_ids": ["old-a", "old-b"]},
            "strategic_scenario/v1": {"alternatives": {"A": {"evidence_ids": ["old-a", "old-b"]}}},
            "portfolio/v1": {"decisions": {"D": {"evidence_ids": ["old-a", "old-b"]}}},
            "period_schedule/v1": {"initiatives": {"I": {"evidence_ids": ["old-a", "old-b"]}}},
        }
        for kind, inputs in cases.items():
            with self.subTest(kind=kind):
                path = {
                    "performance/v1": ["inputs", "evidence_ids"],
                    "market_intelligence/v1": ["inputs", "evidence_ids"],
                    "strategic_scenario/v1": ["inputs", "alternatives", "A", "evidence_ids"],
                    "portfolio/v1": ["inputs", "decisions", "D", "evidence_ids"],
                    "period_schedule/v1": ["inputs", "initiatives", "I", "evidence_ids"],
                }[kind]
                lineage = [{
                    "correction_id": "same-correction", "predecessor": old,
                    "replacement": "replacement", "disposition": "RESOLVED",
                } for old in ("old-a", "old-b")]
                manifest = {
                    "kind": "snapshot", "inputs": {"kind": kind, "company": "ACME", "inputs": inputs},
                    "substitutions": [
                        {"path": [*path, index], "original": old, "replacement": "replacement",
                         "lineage": [lineage[index]]}
                        for index, old in enumerate(("old-a", "old-b"))
                    ],
                }
                expected = _expected_inputs(manifest)
                target = expected["inputs"]
                for segment in path[1:]:
                    target = target[segment]
                self.assertEqual(target, ["replacement"])

        # A shared terminal reached through different correction edges is not a
        # legitimate coalescence and must remain fail-closed.
        manifest = {
            "kind": "snapshot",
            "inputs": {"kind": "performance/v1", "company": "ACME",
                       "inputs": {"evidence_ids": ["old-a", "old-b"]}},
            "substitutions": [
                {"path": ["inputs", "evidence_ids", 0], "original": "old-a",
                 "replacement": "replacement", "lineage": [{"correction_id": "corr-a",
                 "predecessor": "old-a", "replacement": "replacement"}]},
                {"path": ["inputs", "evidence_ids", 1], "original": "old-b",
                 "replacement": "replacement", "lineage": [{"correction_id": "corr-b",
                 "predecessor": "old-b", "replacement": "replacement"}]},
            ],
        }
        with self.assertRaisesRegex(ValueError, "ambiguous merged evidence"):
            _expected_inputs(manifest)

    def test_current_snapshot_guard_rejects_transitive_ineligible_evidence(self):
        correction_id, replacement_id, original_snapshot = self.corrected_evidence()
        self.assertTrue(correction_id)
        self.assertTrue(replacement_id)
        with self.brain.db.transaction() as conn:
            with self.assertRaisesRegex(ValueError, "current operation depends on ineligible evidence"):
                require_current_snapshot(conn, original_snapshot)

    def test_recalculation_requires_direct_lineage_and_no_affected_snapshot_parent(self):
        direct = {"portfolio": {"lineage_references": [{"path": ["inputs", "decisions", "D", "evidence_ids", 0]}]}}
        indirect = {"portfolio": {"lineage_references": []}}
        self.assertTrue(_recalculation_eligible(
            "portfolio", "snapshot", "portfolio/v1", direct, {"portfolio"}, {"decisions": {}}
        ))
        self.assertFalse(_recalculation_eligible(
            "portfolio", "snapshot", "portfolio/v1", indirect, {"portfolio"}, {"decisions": {}}
        ))
        self.assertFalse(_recalculation_eligible(
            "portfolio", "snapshot", "portfolio/v1", direct, {"strategy-old", "portfolio"},
            {"strategy_snapshot_id": "strategy-old"}
        ))
        schedule_lineage = {
            "schedule": {"lineage_references": [
                {"path": ["inputs", "initiatives", "I", "evidence_ids", 0]}
            ]}
        }
        # A schedule can be directly affected by evidence and still must not be
        # automatically recalculated while any consumed upstream snapshot is affected.
        self.assertFalse(_recalculation_eligible(
            "schedule", "snapshot", "period_schedule/v1", schedule_lineage,
            {"strategy", "conflict", "portfolio", "schedule"},
            {"portfolio_snapshot_id": "portfolio", "previous_version": "schedule-prior"}
        ))
        self.assertTrue(_recalculation_eligible(
            "schedule", "snapshot", "period_schedule/v1", schedule_lineage,
            {"schedule"}, {"portfolio_snapshot_id": "portfolio", "previous_version": "schedule-prior"}
        ))
        self.assertFalse(_recalculation_eligible(
            "conflict", "snapshot", "data_conflict/v1",
            {"conflict": {"lineage_references": [{"path": ["inputs", "evidence_ids", 0]}]}},
            {"conflict"}, {"evidence_ids": ["old"]}
        ))
        self.assertTrue(_recalculation_eligible(
            "forecast", "forecast", None,
            {"forecast": {"lineage_references": [{"path": ["history", 0]}]}},
            {"forecast"}, {"history": ["replacement"]}
        ))

    def test_calculation_owner_and_request_kind_are_bound_to_persisted_identity(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        connection.execute(
            "CREATE TABLE intelligence_snapshots(id TEXT PRIMARY KEY, company TEXT, kind TEXT, body TEXT)"
        )
        connection.execute(
            "CREATE TABLE forecast_versions(id TEXT PRIMARY KEY, body TEXT, created_at TEXT)"
        )

        foreign_snapshot = {
            "kind": "performance/v1", "company": "OTHER",
            "inputs": {"evidence_ids": ["evidence-from-ACME"]}, "result": {},
        }
        snapshot_id = fingerprint(foreign_snapshot)
        connection.execute(
            "INSERT INTO intelligence_snapshots VALUES (?,?,?,?)",
            (snapshot_id, "OTHER", "performance/v1", stable(foreign_snapshot)),
        )
        self.assertEqual(_calculation_company(connection, snapshot_id, "snapshot"), "OTHER")

        foreign_forecast = {
            "subject": ["OTHER", "PRODUCT"], "training_end": "2026-12-12",
            "history": ["evidence-from-ACME"], "forecast": [],
        }
        forecast_id = fingerprint(foreign_forecast)
        connection.execute(
            "INSERT INTO forecast_versions VALUES (?,?,?)",
            (forecast_id, stable(foreign_forecast), "2026-12-13T00:00:00Z"),
        )
        self.assertEqual(_calculation_company(connection, forecast_id, "forecast"), "OTHER")

        tampered_id = fingerprint(foreign_snapshot)
        connection.execute(
            "INSERT INTO intelligence_snapshots VALUES (?,?,?,?)",
            (tampered_id + "-tampered", "ACME", "performance/v1", stable(foreign_snapshot)),
        )
        with self.assertRaisesRegex(ValueError, "identity or company mismatch"):
            _calculation_company(connection, tampered_id + "-tampered", "snapshot")

        manifest = {
            "lineage_version": 1, "kind": "forecast", "replacement": "replacement",
            "object_id": "calculation",
        }
        request = {
            "action": "request_recalculation", "object_id": "calculation",
            "replacement_evidence_id": "replacement", "output_kind": "snapshot",
            "input_manifest": manifest, "input_manifest_sha256": fingerprint(manifest),
        }
        row = {"details": stable(request), "sequence": 1, "reference": "correction"}
        with self.assertRaisesRegex(ValueError, "malformed recalculation input manifest"):
            _recalculation_request_details(row)


    def test_later_correction_invalidates_new_receipt_for_prior_replacement(self):
        correction1, replacement1, original = self.corrected_evidence()
        self.service.review_impact("rev", correction1, "chain-request-1", original,
                                   "request_recalculation", "AUTH-REQUEST-1")
        output1 = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement1], ["site"]
        )["version"]
        receipt1 = self.service.review_impact(
            "rev", correction1, "chain-receipt-1", original,
            "record_recalculation", "AUTH-RECEIPT-1", output1,
        )

        # A subsequent correction supersedes the evidence used by the first receipt.
        conflict2 = self.ingest(revenue="130", source="second-generation-challenger")
        conflict_id2 = conflict2["conflict_id"]
        self.service.transition("rev", conflict_id2, "chain-review-2", "review",
                                "Review second correction", "AUTH-REVIEW-2", 0)
        selection2 = self.service.read("aud", conflict_id2)["submissions"][0]["submission_id"]
        correction2 = self.service.transition(
            "aud", conflict_id2, "chain-correction-2", "supersede",
            "Supersede prior replacement", "AUTH-SUPERSEDE-2", 1,
            effective_at=self.day + "T00:00:00Z", selection=selection2,
        )
        replacement2 = correction2["replacement_id"]

        # Replaying the original idempotency key returns only its historical result.
        before_replay = checkpoint(self.brain, "aud")
        self.assertEqual(
            receipt1,
            self.service.review_impact(
                "rev", correction1, "chain-receipt-1", original,
                "record_recalculation", "AUTH-RECEIPT-1", output1,
            ),
        )
        self.assertEqual(checkpoint(self.brain, "aud"), before_replay)

        # A new receipt key cannot re-authorize the now-superseded first replacement.
        before_stale = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "SUPERSEDED"):
            self.service.review_impact(
                "rev", correction1, "chain-stale-receipt", original,
                "record_recalculation", "AUTH-STALE", output1,
            )
        self.assertEqual(checkpoint(self.brain, "aud"), before_stale)

        before_stale_request = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "SUPERSEDED"):
            self.service.review_impact(
                "rev", correction1, "chain-stale-request", original,
                "request_recalculation", "AUTH-STALE-REQUEST",
            )
        self.assertEqual(checkpoint(self.brain, "aud"), before_stale_request)

        self.service.review_impact(
            "rev", correction2["correction_id"], "chain-request-2", original,
            "request_recalculation", "AUTH-REQUEST-2",
        )
        output2 = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement2], ["site"]
        )["version"]
        receipt2 = self.service.review_impact(
            "rev", correction2["correction_id"], "chain-receipt-2", original,
            "record_recalculation", "AUTH-RECEIPT-2", output2,
        )
        self.assertEqual(receipt2["replacement_output_id"], output2)


if __name__ == "__main__":
    unittest.main()

class QualityCorrectionGuardTests(unittest.TestCase):
    """A corrected decision must not produce a fresh decision-quality learning input."""

    class Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class Connection:
        def __init__(self, decision_row):
            self.decision_row = decision_row

        def execute(self, query, parameters=()):
            if "SELECT snapshot_id FROM decision_quality_reviews" in query:
                return QualityCorrectionGuardTests.Cursor({"snapshot_id": "frozen-quality"})
            if "SELECT d.checksum,d.trace,r.proposer,i.company,i.stage" in query:
                return QualityCorrectionGuardTests.Cursor(self.decision_row)
            if "SELECT d.checksum,d.trace,r.issue_id,i.company,i.stage" in query:
                return QualityCorrectionGuardTests.Cursor(self.decision_row)
            if "SELECT checksum,trace FROM decisions" in query:
                return QualityCorrectionGuardTests.Cursor(self.decision_row)
            raise AssertionError("unexpected SQL before current-dependency guard: " + query)

    class Transaction:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self):
            return self.connection

        def __exit__(self, exc_type, exc, traceback):
            return False

    class Database:
        def __init__(self, connection):
            self.connection = connection

        def transaction(self):
            return QualityCorrectionGuardTests.Transaction(self.connection)

    class Brain:
        require_interest_declaration = False

        def __init__(self, connection):
            self.db = QualityCorrectionGuardTests.Database(connection)

        @staticmethod
        def require(actor, *roles):
            return None

    def setUp(self):
        from rc3.independent.data import fingerprint
        self.trace = {"contract": "DecisionRevision/v1", "decision_id": "decision-1", "company": "ACME"}
        self.row = {
            "checksum": fingerprint(self.trace), "trace": __import__("json").dumps(self.trace),
            "proposer": "proposer", "company": "ACME", "stage": "PROPOSED",
            "issue_id": "issue-1",
        }
        self.connection = self.Connection(self.row)
        self.brain = self.Brain(self.connection)
        from rc3.independent.quality import Quality
        self.quality = Quality(self.brain)

    def assert_current_guard_rejects(self, operation):
        with patch("rc3.independent.quality.require_objects_current",
                   side_effect=ValueError("corrected decision is no longer current")) as guard:
            with self.assertRaisesRegex(ValueError, "no longer current"):
                operation()
            guard.assert_called_once_with(self.connection, "decision-1")

    def test_decision_time_review_checks_current_lineage(self):
        ratings = dict.fromkeys(("evidence", "assumptions", "alternatives", "risk", "policy", "traceability"),
                                "ADEQUATE")
        self.assert_current_guard_rejects(
            lambda: self.quality.review_decision("reviewer", "decision-1", ratings, "Independent review"))

    def test_workflow_outcome_quality_measurement_checks_current_lineage(self):
        with patch.object(self.quality, "_workflow", return_value={
                "state": "OUTCOME_EVALUATED", "case_id": "case-1", "decision_id": "decision-1"}):
            self.assert_current_guard_rejects(
                lambda: self.quality.measure("auditor", "workflow-1", "request-1", [],
                                              "UNKNOWN", "Historical outcome review"))

    def test_management_outcome_quality_measurement_checks_current_lineage(self):
        self.row["stage"] = "MEASURED"
        self.assert_current_guard_rejects(
            lambda: self.quality.measure_decision("auditor", "decision-1", "request-1", [],
                                                  "UNKNOWN", "Historical outcome review"))
