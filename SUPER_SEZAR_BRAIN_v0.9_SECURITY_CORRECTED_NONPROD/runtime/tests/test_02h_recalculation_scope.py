"""Recalculation receipts must preserve the original calculation scope."""
import json
import tempfile
import unittest
from pathlib import Path

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.intelligence import Intelligence
from rc3.independent.reconciliation import Reconciliation, calculation_scope, dependencies
from rc3.independent.store import Brain


class RecalculationScopeTests(unittest.TestCase):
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
        return original_snapshot, correction

    def test_snapshot_scope_ignores_replaced_evidence_ids_but_preserves_dimensions(self):
        original = {
            "company": "ACME", "kind": "performance/v1",
            "inputs": {"evidence_ids": ["old-id"], "dimensions": ["site"],
                       "parameters": {"evidence_id": "old-nested", "threshold": "0.15"}},
        }
        replacement_same_scope = {
            "company": "ACME", "kind": "performance/v1",
            "inputs": {"evidence_ids": ["replacement-id"], "dimensions": ["site"],
                       "parameters": {"evidence_id": "new-nested", "threshold": "0.15"}},
        }
        replacement_other_scope = {
            "company": "ACME", "kind": "performance/v1",
            "inputs": {"evidence_ids": ["replacement-id"], "dimensions": ["product"],
                       "parameters": {"evidence_id": "new-nested", "threshold": "0.15"}},
        }
        self.assertEqual(calculation_scope(original, "snapshot"),
                         calculation_scope(replacement_same_scope, "snapshot"))
        self.assertNotEqual(calculation_scope(original, "snapshot"),
                            calculation_scope(replacement_other_scope, "snapshot"))
        changed_parameter = {
            **replacement_same_scope,
            "inputs": {**replacement_same_scope["inputs"],
                       "parameters": {"evidence_id": "new-nested", "threshold": "0.20"}},
        }
        self.assertNotEqual(calculation_scope(original, "snapshot"),
                            calculation_scope(changed_parameter, "snapshot"))

    def test_forecast_scope_includes_model_publication_and_exact_horizon(self):
        original = {
            "subject": ["ACME", "P"], "series_kind": None, "training_end": self.day,
            "window": 7, "model": "moving-average-daily/v1", "model_publication": {"version": "v1"},
            "forecast": [{"day": "2026-12-13", "units": "10"}, {"day": "2026-12-14", "units": "10"}],
        }
        same_scope_new_evidence = {**original, "history": ["replacement-evidence"]}
        other_model = {**original, "model_publication": {"version": "v2"}}
        other_horizon = {**original, "forecast": original["forecast"][:1]}
        self.assertEqual(calculation_scope(original, "forecast"),
                         calculation_scope(same_scope_new_evidence, "forecast"))
        self.assertNotEqual(calculation_scope(original, "forecast"),
                            calculation_scope(other_model, "forecast"))
        self.assertNotEqual(calculation_scope(original, "forecast"),
                            calculation_scope(other_horizon, "forecast"))

    def test_record_recalculation_rejects_different_snapshot_dimensions_and_replays_correct_scope(self):
        original_snapshot, correction = self.corrected_evidence()
        correction_id = correction["correction_id"]
        object_id = original_snapshot["version"]
        replacement_id = correction["replacement_id"]
        self.service.review_impact("rev", correction_id, "request-recalc", object_id,
                                   "request_recalculation", "AUTH-REQUEST")

        wrong_scope = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement_id], ["product"])
        audit_before_rejection = checkpoint(self.brain, "aud")
        history_before_rejection = self.service.impacts("aud", correction_id)["review_history"]
        with self.assertRaisesRegex(ValueError, "calculation scope"):
            self.service.review_impact("rev", correction_id, "record-recalc", object_id,
                                       "record_recalculation", "AUTH-RECORD",
                                       replacement_output_id=wrong_scope["version"])
        self.assertEqual(checkpoint(self.brain, "aud"), audit_before_rejection)
        self.assertEqual(self.service.impacts("aud", correction_id)["review_history"],
                         history_before_rejection)

        # The rejected attempt must not reserve the request ID or append an audit event.
        correct_scope = Intelligence(self.brain).performance(
            "aud", "ACME", [replacement_id], ["site"])
        accepted = self.service.review_impact("rev", correction_id, "record-recalc", object_id,
                                              "record_recalculation", "AUTH-RECORD",
                                              replacement_output_id=correct_scope["version"])
        replay = self.service.review_impact("rev", correction_id, "record-recalc", object_id,
                                            "record_recalculation", "AUTH-RECORD",
                                            replacement_output_id=correct_scope["version"])
        self.assertEqual(replay, accepted)
        self.assertEqual(accepted["replacement_output_id"], correct_scope["version"])
        history = self.service.impacts("aud", correction_id)["review_history"]
        self.assertEqual([row["action"] for row in history],
                         ["request_recalculation", "record_recalculation"])


    def test_forecast_scope_accepts_registered_publication_identifier(self):
        body = {
            "subject": ["ACME", "P"], "series_kind": None, "training_end": "2026-12-12",
            "window": 7, "model": "moving-average-daily/v1",
            "model_publication": "a" * 64,
            "forecast": [{"day": "2026-12-13", "units": "10"}],
        }
        self.assertIsNotNone(calculation_scope(body, "forecast"))

    def test_calculation_scope_rejects_malformed_or_incomplete_forecast_bodies(self):
        valid = {
            "subject": ["ACME", "P"], "series_kind": None, "training_end": "2026-12-12",
            "window": 7, "model": "moving-average-daily/v1", "model_publication": None,
            "forecast": [{"day": "2026-12-13", "units": "10"},
                         {"day": "2026-12-14", "units": "11"}],
        }
        malformed = [
            None,
            {},
            {**valid, "forecast": []},
            {**valid, "forecast": [{"day": "2026-12-13"}]},
            {**valid, "forecast": [{"day": "2026-12-14", "units": "10"}]},
            {**valid, "forecast": [{"day": "not-a-date", "units": "10"}]},
            {**valid, "forecast": [{"day": "2026-12-13", "units": "NaN"}]},
            {**valid, "forecast": [{"day": "2026-12-13", "units": "not-a-number"}]},
            {**valid, "series_kind": []},
            {**valid, "window": True},
        ]
        for body in malformed:
            with self.subTest(body=body):
                self.assertIsNone(calculation_scope(body, "forecast"))

    def test_dependency_traversal_is_recursive_and_cycle_safe(self):
        root = self.ingest()["id"]
        conn = self.brain.db.connection
        first_body = {
            "company": "ACME", "kind": "synthetic/v1",
            "inputs": {"nested": [{"evidence_ids": [root, "derived-b"]}]},
        }
        second_body = {
            "company": "ACME", "kind": "synthetic/v1",
            "inputs": {"nested": {"evidence_id": "derived-a"}},
        }
        conn.execute("INSERT INTO intelligence_snapshots(id,company,kind,body) VALUES (?,?,?,?)",
                     ("derived-a", "ACME", "synthetic/v1", json.dumps(first_body)))
        conn.execute("INSERT INTO intelligence_snapshots(id,company,kind,body) VALUES (?,?,?,?)",
                     ("derived-b", "ACME", "synthetic/v1", json.dumps(second_body)))
        found = {item["object_id"] for item in dependencies(conn, [root])}
        self.assertEqual(found, {"derived-a", "derived-b"})

    def test_dependency_traversal_rejects_malformed_json_reference(self):
        root = self.ingest()["id"]
        conn = self.brain.db.connection
        conn.execute("INSERT INTO intelligence_snapshots(id,company,kind,body) VALUES (?,?,?,?)",
                     ("malformed-derived", "ACME", "synthetic/v1", "{not-json"))
        with self.assertRaisesRegex(ValueError, "malformed JSON dependency reference"):
            dependencies(conn, [root])

    def test_forecast_scope_preserves_measure_and_temporal_basis(self):
        original = {
            "subject": ["ACME", "warehouse", "WH-1", "stock", "available", "cases", "IQD"],
            "series_kind": "entity_observation", "training_end": "2026-12-12",
            "window": 7, "model": "moving-average-daily/v1",
            "model_publication": {"version": "v1"},
            "forecast": [{"day": "2026-12-13", "units": "10"}],
        }
        changed_unit = {**original, "subject": original["subject"][:-2] + ["pallets", "IQD"]}
        changed_currency = {**original, "subject": original["subject"][:-1] + ["USD"]}
        changed_metric = {**original, "subject": original["subject"][:-3] + ["reserved", "cases", "IQD"]}
        changed_training_period = {**original, "training_end": "2026-12-13"}
        for changed in (changed_unit, changed_currency, changed_metric, changed_training_period):
            with self.subTest(subject=changed["subject"], training_end=changed["training_end"]):
                self.assertNotEqual(
                    calculation_scope(original, "forecast"),
                    calculation_scope(changed, "forecast"),
                )


    def test_snapshot_scope_rejects_malformed_or_incomplete_envelopes(self):
        valid = {
            "company": "ACME",
            "kind": "performance/v1",
            "inputs": {"evidence_ids": ["e-1"], "dimensions": ["site"]},
        }
        malformed = (
            None,
            {},
            {"company": "ACME", "kind": "performance/v1"},
            {"company": "", "kind": "performance/v1", "inputs": {}},
            {"company": "ACME", "kind": "", "inputs": {}},
            {"company": "ACME", "kind": "performance/v1", "inputs": []},
            {"company": "ACME", "kind": "performance/v1", "inputs": None},
        )
        self.assertIsNotNone(calculation_scope(valid, "snapshot"))
        for body in malformed:
            with self.subTest(body=body):
                self.assertIsNone(calculation_scope(body, "snapshot"))

if __name__ == "__main__":
    unittest.main()
