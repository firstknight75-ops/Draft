from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.data import TYPES
from rc3.independent.forecast import Forecasts
from rc3.independent.reconciliation import Reconciliation
from rc3.independent.store import Brain


class GovernedEvidence(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.brain = Brain(Path(folder.name), {"op": "operator", "rev": "reviewer", "aud": "auditor"},
                           initialize=True, company="ACME")
        self.addCleanup(self.brain.db.close)
        self.r = Reconciliation(self.brain)

    def demand(self, units, source="A", day="2026-12-11", product="P"):
        row = {"company": "ACME", "product": product, "day": day, "units": units}
        mapping = {f: f for f in TYPES["demand_actual"]}
        return self.brain.ingest("op", "demand_actual", source, [row], mapping,
                                 "2026-12-12")["records"][0]

    def act(self, key, kind, rev, actor=None, request=None, **kw):
        return self.r.transition(actor or ("rev" if kind == "review" else "aud"), key,
                                 request or key + kind, kind, "Fixture justification", "review-record",
                                 rev, **kw)

    def stage(self):
        original = self.demand("2")["id"]
        key = self.demand("3", "B")["conflict_id"]
        self.act(key, "review", 0)
        selected = self.r.read("aud", key)["submissions"][0]["submission_id"]
        return original, key, selected

    def test_revision_review_multiple_sources_and_idempotent_resolution(self):
        original, key, _ = self.stage()
        self.assertEqual(self.demand("3", "B")["conflict_id"], key)
        self.demand("4", "C")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.act(key, "retain", 1, selection=original)
        with self.assertRaises(PermissionError):
            self.act(key, "retain", 2, selection=original)
        with self.assertRaises(PermissionError):
            self.act(key, "review", 2, actor="op")
        self.act(key, "review", 2, request="second-review")
        saved = self.act(key, "retain", 3, selection=original)
        self.assertEqual(saved["state"], "RESOLVED")
        self.assertEqual(saved, self.act(key, "retain", 3, selection=original))
        self.assertEqual(self.r.read("aud", key)["conflicting_values"]["units"], ["2", "3", "4"])
        self.assertEqual(self.demand("3", "B")["conflict_id"], key)
        self.assertNotEqual(self.demand("5", "D")["conflict_id"], key)

    def test_as_of_supersession_withdrawal_and_re_admission(self):
        original, key, selected = self.stage()
        seen = self.r.read("aud", key)["detected_at"]
        result = self.act(key, "supersede", 1, selection=selected, effective_at="2026-12-11T00:00:00Z")
        current = result["replacement_id"]
        self.assertEqual(self.r.inspect("aud", current, "demand_actual", recorded_at=seen)["eligibility"],
                         "NOT_YET_RECORDED")
        self.assertEqual(self.r.inspect("aud", original, "demand_actual", recorded_at=seen)["eligibility"],
                         "CONFLICTED")
        self.assertEqual(self.r.inspect("aud", original, "demand_actual")["eligibility"], "SUPERSEDED")
        followup = self.demand("5", "C")["conflict_id"]
        self.act(followup, "review", 0)
        self.act(followup, "withdraw", 1, effective_at="2026-12-12T00:00:00Z")
        self.assertEqual(self.r.inspect("aud", current, "demand_actual")["eligibility"], "WITHDRAWN")
        self.assertEqual(self.r.inspect("aud", current, "demand_actual",
                                        recorded_at=result["recorded_at"])["eligibility"], "ELIGIBLE")
        self.assertEqual(self.demand("8", "D")["status"], "INSUFFICIENT")

    def test_forecast_impact_and_historical_output(self):
        earlier = self.demand("1", day="2026-12-10")["id"]
        original = self.demand("2")["id"]
        forecasts = Forecasts(self.brain)
        old = forecasts.create("op", [earlier, original], 1, 1)
        _, key, selected = self.stage()
        with self.assertRaisesRegex(ValueError, "unresolved"):
            forecasts.create("op", [earlier, original], 1, 1)
        unrelated = self.demand("2", product="OTHER")["id"]
        self.assertEqual(self.r.inspect("aud", unrelated, "demand_actual")["eligibility"], "ELIGIBLE")
        result = self.act(key, "supersede", 1, selection=selected, effective_at="2026-12-11T00:00:00Z")
        cid = result["correction_id"]
        impact = next(o for o in self.r.impacts("aud", cid)["objects"] if o["object_id"] == old["version"])
        self.assertTrue(impact["recalculation_required"])
        new = forecasts.create("op", [earlier, result["replacement_id"]], 1, 1)
        self.assertEqual(new["forecast"][0]["units"], "3")
        self.r.review_impact("rev", cid, "recalc-request", old["version"], "request_recalculation", "approval")
        self.r.review_impact("rev", cid, "recalc-result", old["version"], "record_recalculation", "approval",
                             new["version"])
        self.assertEqual(forecasts.read("aud", old["version"]), old)
        self.assertEqual(len(self.r.impacts("aud", cid)["review_history"]), 2)

    def test_interruption_rolls_back_evidence_audit_and_impact(self):
        _, key, selected = self.stage()
        before = checkpoint(self.brain, "aud")
        with patch("rc3.independent.reconciliation.dependencies", side_effect=RuntimeError("interruption")):
            with self.assertRaisesRegex(RuntimeError, "interruption"):
                self.act(key, "supersede", 1, selection=selected, effective_at="2026-12-11T00:00:00Z")
        self.assertEqual(before, checkpoint(self.brain, "aud"))
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM evidence")[0], 1)
        self.assertEqual(self.r.read("aud", key)["state"], "UNDER_REVIEW")

    def test_legacy_conflict_requires_no_fabricated_candidate(self):
        original = self.demand("2")["id"]
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "ingest_conflict", "historic-id",
                             {"kind": "demand_actual", "existing_evidence": [original]})
        record, = self.r.list("aud")
        self.assertIsNone(record["submissions"][0]["candidate"])
        key = record["conflict_id"]
        self.act(key, "review", 0)
        result = self.act(key, "reject", 1)
        self.assertEqual(result["state"], "REJECTED")
        self.assertEqual(self.r.inspect("aud", original, "demand_actual")["eligibility"], "ELIGIBLE")
        self.assertEqual(self.brain.db.one("PRAGMA user_version")[0], 9)

    def test_recalculation_receipt_requires_same_forecast_horizon(self):
        earlier = self.demand("1", day="2026-12-10")["id"]
        original = self.demand("2")["id"]
        forecasts = Forecasts(self.brain)
        prior = forecasts.create("op", [earlier, original], 1, 2)
        _, key, selected = self.stage()
        correction = self.act(key, "supersede", 1, selection=selected,
                              effective_at="2026-12-11T00:00:00Z")
        inputs = [earlier, correction["replacement_id"]]
        shorter = forecasts.create("op", inputs, 1, 1)
        matching = forecasts.create("op", inputs, 1, 2)
        cid = correction["correction_id"]
        version = prior["version"]
        self.r.review_impact("rev", cid, "request", version, "request_recalculation", "approval")
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "replacement output must match calculation scope"):
            self.r.review_impact("rev", cid, "receipt", version, "record_recalculation",
                                 "approval", shorter["version"])
        self.assertEqual(before, checkpoint(self.brain, "aud"))
        self.assertEqual(len(self.r.impacts("aud", cid)["review_history"]), 1)
        self.assertEqual(forecasts.read("aud", version), prior)
        accepted = self.r.review_impact("rev", cid, "receipt", version, "record_recalculation",
                                        "approval", matching["version"])
        self.assertEqual(accepted["replacement_output_id"], matching["version"])
        self.assertEqual(accepted, self.r.review_impact(
            "rev", cid, "receipt", version, "record_recalculation", "approval", matching["version"]))
