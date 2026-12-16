"""Exercise exact input integrity through persisted requests and real calculations."""
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.intelligence import Intelligence
from rc3.independent.reconciliation import Reconciliation, clock
from rc3.independent.store import Brain

import test_02i_recalculation_ordering as ordering


class ExactInputs(TestCase):
    principals = ordering.RecalculationOrderingTests.principals
    setUp = ordering.RecalculationOrderingTests.setUp
    ingest = ordering.RecalculationOrderingTests.ingest
    corrected_evidence = ordering.RecalculationOrderingTests.corrected_evidence

    def other(self, product):
        row = {"company": "ACME", "product": product, "day": self.day, "site": "HQ",
               "channel": "retail", "currency": "IQD", "units": "10", "planned_units": "15",
               "revenue": "800", "planned_revenue": "150", "cost": "60", "planned_cost": "60"}
        return self.brain.ingest("op", "performance", "other", [row],
                                 {key: key for key in row}, "2026-12-13")["records"][0]["id"]

    def review(self, correction, original, action, key, output=None):
        return self.service.review_impact("rev", correction, key, original, action, "AUTH", output)

    def count(self, action):
        return self.brain.db.one("SELECT COUNT(*) FROM journal WHERE action=?", (action,))[0]

    def test_additional_evidence_rejected_without_attestation_or_receipt(self):
        correction, replacement, original = self.corrected_evidence()
        self.review(correction, original, "request_recalculation", "request")
        other = self.other("UNRELATED")
        count = self.count("recalculation_generated")
        output = Intelligence(self.brain).performance("aud", "ACME", [replacement, other], ["site"])
        self.assertEqual(self.count("recalculation_generated"), count)
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "exact authorized"):
            self.review(correction, original, "record_recalculation", "record", output["version"])
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        output = Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])
        self.assertEqual(self.review(correction, original, "record_recalculation", "record",
                                     output["version"])["replacement_output_id"], output["version"])

    def test_nested_location_order_and_multiplicity(self):
        original = self.ingest()["id"]
        keep, extra = self.other("KEEP"), self.other("EXTRA")
        engine = Intelligence(self.brain)
        strategy = {"metric": {"unit": "IQD", "horizon": "day", "direction": "maximize",
                               "reference": "0", "scale": "1", "weight": "1", "priority": 0,
                               "minimum": None, "maximum": None}}

        def calculate(a, b, effect="1"):
            return engine.evaluate("aud", "ACME", strategy, {
                "a": {"effects": {"metric": effect}, "evidence_ids": a, "assumptions": ["a"]},
                "b": {"effects": {"metric": "2"}, "evidence_ids": b, "assumptions": ["b"]},
            })["version"]

        prior = calculate([original, keep], [original])
        conflict = self.ingest(revenue="120", source="challenger")["conflict_id"]
        self.service.transition("rev", conflict, "review", "review", "checked", "AUTH", 0)
        selected = self.service.read("aud", conflict)["submissions"][0]["submission_id"]
        corrected = self.service.transition("aud", conflict, "resolve", "supersede", "checked",
                                            "AUTH", 1, effective_at=self.day + "T00:00:00Z", selection=selected)
        correction, replacement = corrected["correction_id"], corrected["replacement_id"]
        self.review(correction, prior, "request_recalculation", "request")
        cases = {
            "additional": ([replacement, keep, extra], [replacement], "1"),
            "removed unchanged": ([replacement], [replacement], "1"),
            "removed replacement": ([keep], [replacement], "1"),
            "unauthorized replacement": ([replacement, extra], [replacement], "1"),
            "wrong replacement everywhere": ([extra, keep], [extra], "1"),
            "moved reference": ([replacement], [replacement, keep], "1"),
            "reordered": ([keep, replacement], [replacement], "1"),
            "other input": ([replacement, keep], [replacement], "3"),
        }
        for name, (a, b, effect) in cases.items():
            with self.subTest(name=name):
                count = self.count("recalculation_generated")
                output = calculate(a, b, effect)
                self.assertEqual(self.count("recalculation_generated"), count)
                before = checkpoint(self.brain, "aud")
                with self.assertRaises(ValueError):
                    self.review(correction, prior, "record_recalculation", "record", output)
                self.assertEqual(checkpoint(self.brain, "aud"), before)
        before = checkpoint(self.brain, "aud")
        for invalid in ([replacement, replacement], replacement, {"evidence_ids": [replacement]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculate(invalid, [replacement])
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        with self.assertRaisesRegex(ValueError, "invalid alternative contract"):
            engine.evaluate("aud", "ACME", strategy, {
                "a": {"effects": {}, "evidence_ids": [replacement, keep],
                      "evidence_id": extra, "assumptions": ["a"]},
                "b": {"effects": {}, "evidence_ids": [replacement], "assumptions": ["b"]},
            })
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        output = calculate([replacement, keep], [replacement])
        receipt = self.review(correction, prior, "record_recalculation", "record", output)
        self.assertEqual(receipt["replacement_output_id"], output)

    def test_legacy_request_requires_reissue_and_recalculation(self):
        correction, replacement, original = self.corrected_evidence()
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "rev", "evidence_impact_review", correction, {
                "object_id": original, "action": "request_recalculation", "actor": "rev",
                "authorization_reference": "LEGACY", "recorded_at": clock(),
                "replacement_output_id": None})
        engine = Intelligence(self.brain)
        output = engine.performance("aud", "ACME", [replacement], ["site"])["version"]
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "legacy recalculation request is unbound"):
            self.review(correction, original, "record_recalculation", "record", output)
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        self.review(correction, original, "request_recalculation", "new")
        with self.assertRaisesRegex(ValueError, "after the latest"):
            self.review(correction, original, "record_recalculation", "record", output)
        self.assertEqual(engine.performance("aud", "ACME", [replacement], ["site"])["version"], output)
        self.assertEqual(self.review(correction, original, "record_recalculation", "record", output)
                         ["replacement_output_id"], output)

    def test_simultaneous_registrations_accept_once(self):
        correction, replacement, original = self.corrected_evidence()
        self.review(correction, original, "request_recalculation", "request")
        output = Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])["version"]
        gate = Barrier(2)

        def run(key):
            other = Brain(self.brain.db.path.parent, self.principals, company="ACME")
            try:
                gate.wait(10)
                return Reconciliation(other).review_impact("rev", correction, key, original,
                                                            "record_recalculation", "AUTH", output)
            except ValueError as error:
                return str(error)
            finally:
                other.db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, ("first", "second")))
        self.assertEqual(sum(isinstance(row, dict) for row in results), 1)
        self.assertIn("latest recalculation request already recorded", results)
        self.assertEqual([row["action"] for row in self.service.impacts("aud", correction)["review_history"]],
                         ["request_recalculation", "record_recalculation"])
        checkpoint(self.brain, "aud")

    def test_manifest_and_receipt_write_failures_roll_back(self):
        correction, replacement, original = self.corrected_evidence()
        conn = self.brain.db.connection
        for action, key in [("request_recalculation", "request"), ("record_recalculation", "record")]:
            output = (Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])["version"]
                      if action == "record_recalculation" else None)
            before = checkpoint(self.brain, "aud")
            fail_action = "evidence_impact_review" if action == "request_recalculation" else "evidence_request"
            conn.execute(f"""CREATE TEMP TRIGGER injected_error BEFORE INSERT ON journal
                         WHEN NEW.action = '{fail_action}'
                         BEGIN SELECT RAISE(ABORT, 'test write failure'); END""")
            try:
                with self.assertRaisesRegex(sqlite3.IntegrityError, "test write failure"):
                    self.review(correction, original, action, key, output)
            finally:
                conn.execute("DROP TRIGGER injected_error")
            self.assertEqual(checkpoint(self.brain, "aud"), before)
            self.review(correction, original, action, key, output)
        rows = self.brain.db.all("SELECT details FROM journal WHERE action='evidence_impact_review' ORDER BY sequence")
        request, receipt = [json.loads(row["details"]) for row in rows]
        self.assertEqual(request["input_manifest"]["substitutions"][0]["replacement"], replacement)
        self.assertIn("generation_sequence", receipt)

    def test_commit_failure_rolls_back_manifest_and_releases_connection(self):
        correction, _, original = self.corrected_evidence()
        conn = self.brain.db.connection
        conn.execute("CREATE TEMP TABLE fixture_parent(id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TEMP TABLE fixture_child(id REFERENCES fixture_parent(id) "
                     "DEFERRABLE INITIALLY DEFERRED)")
        conn.execute("""CREATE TEMP TRIGGER fail_commit AFTER INSERT ON journal
                      WHEN NEW.action='evidence_impact_review'
                      BEGIN INSERT INTO fixture_child VALUES (1); END""")
        before = checkpoint(self.brain, "aud")
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
                self.review(correction, original, "request_recalculation", "request")
            self.assertFalse(conn.in_transaction)
            self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM fixture_child")[0], 0)
            self.assertEqual(checkpoint(self.brain, "aud"), before)
        finally:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            conn.execute("DROP TRIGGER fail_commit")
        self.review(correction, original, "request_recalculation", "request")

    def test_competing_manifests_and_identical_content_under_two_writers(self):
        original = self.ingest()["id"]
        engine = Intelligence(self.brain)
        first = engine.performance("aud", "ACME", [original], ["site"])["version"]
        second = engine.performance("aud", "ACME", [original], ["product"])["version"]
        conflict = self.ingest(revenue="120", source="challenger")["conflict_id"]
        self.service.transition("rev", conflict, "review", "review", "checked", "AUTH", 0)
        selected = self.service.read("aud", conflict)["submissions"][0]["submission_id"]
        result = self.service.transition("aud", conflict, "resolve", "supersede", "checked",
                                         "AUTH", 1, effective_at=self.day + "T00:00:00Z", selection=selected)
        correction, replacement = result["correction_id"], result["replacement_id"]
        self.review(correction, first, "request_recalculation", "first")
        self.review(correction, second, "request_recalculation", "second")
        other_evidence = self.other("OTHER")

        def race(arguments):
            gate = Barrier(2)
            def calculate(arg):
                brain = Brain(self.brain.db.path.parent, self.principals, company="ACME")
                try:
                    gate.wait(10)
                    return Intelligence(brain).performance("aud", "ACME", *arg)["version"]
                finally:
                    brain.db.close()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(calculate, arguments))

        valid, invalid = race((([replacement], ["site"]), ([replacement, other_evidence], ["product"])))
        self.assertEqual(self.count("recalculation_generated"), 1)
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "exact authorized"):
            self.review(correction, second, "record_recalculation", "second-result", invalid)
        with self.assertRaisesRegex(ValueError, "calculation scope"):
            self.review(correction, second, "record_recalculation", "second-result", valid)
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        pair = race((([replacement], ["site"]), ([replacement], ["site"])))
        self.assertEqual(pair, [valid, valid])
        self.assertEqual(self.count("recalculation_generated"), 1)
        self.review(correction, first, "record_recalculation", "first-result", valid)
        actual = engine.performance("aud", "ACME", [replacement], ["product"])["version"]
        self.review(correction, second, "record_recalculation", "second-result", actual)

    def test_exact_comparison_failure_leaves_receipt_key_available(self):
        correction, replacement, original = self.corrected_evidence()
        self.review(correction, original, "request_recalculation", "request")
        version = Intelligence(self.brain).performance("aud", "ACME", [replacement], ["site"])["version"]
        before = checkpoint(self.brain, "aud")
        with patch("rc3.independent.reconciliation._expected_inputs", side_effect=RuntimeError("comparison failed")):
            with self.assertRaisesRegex(RuntimeError, "comparison failed"):
                self.review(correction, original, "record_recalculation", "record", version)
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        self.assertEqual(self.review(correction, original, "record_recalculation", "record", version)
                         ["replacement_output_id"], version)
