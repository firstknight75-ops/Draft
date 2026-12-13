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
        with self.assertRaisesRegex(ValueError, "after the latest recalculation request"):
            self.r.review_impact("rev", cid, "recalc-result", old["version"], "record_recalculation",
                                 "approval", new["version"])
        self.assertEqual(forecasts.create("op", [earlier, result["replacement_id"]], 1, 1), new)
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
        self.assertEqual(self.brain.db.one("PRAGMA user_version")[0], 10)

    def test_02a_forecast_score_rejects_affected_forecast_without_writing(self):
        earlier = self.demand("1", day="2026-12-10")["id"]
        initial = self.demand("2")["id"]
        actual = self.demand("4", day="2026-12-12")["id"]
        forecasts = Forecasts(self.brain)
        old = forecasts.create("op", [earlier, initial], 1, 1)
        self.assertTrue(forecasts.score("op", old["version"], [actual])["metrics"])
        self.demand("5", "B")
        audit = checkpoint(self.brain, "aud")
        count = self.brain.db.one("SELECT COUNT(*) FROM forecast_versions")[0]
        with self.assertRaisesRegex(ValueError, "ineligible"):
            forecasts.score("op", old["version"], [actual])
        self.assertEqual(checkpoint(self.brain, "aud"), audit)
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM forecast_versions")[0], count)
        self.assertEqual(forecasts.read("aud", old["version"]), old)
        clear = [self.demand("1", day=day, product="CLEAR")["id"]
                 for day in ("2026-12-10", "2026-12-11", "2026-12-12")]
        other = forecasts.create("op", clear[:2], 1, 1)
        self.assertTrue(forecasts.score("op", other["version"], clear[2:])["metrics"])

    def test_02a_effective_and_recorded_boundaries(self):
        from datetime import timedelta
        from rc3.independent.entitlement import utc

        initial, key, selected = self.stage()
        effective = "2026-12-11T12:00:00Z"
        saved = self.act(key, "supersede", 1, selection=selected, effective_at=effective)
        replacement = saved["replacement_id"]
        tick = timedelta(microseconds=1)

        def offset(value, delta):
            return (utc(value) + delta).isoformat().replace("+00:00", "Z")

        for delta, expected in [(-tick, "NOT_YET_EFFECTIVE"), (timedelta(0), "ELIGIBLE"), (tick, "ELIGIBLE")]:
            self.assertEqual(self.r.inspect("aud", replacement, "demand_actual",
                effective_at=offset(effective, delta), recorded_at=saved["recorded_at"])["eligibility"], expected)
        for delta, expected in [(-tick, "NOT_YET_RECORDED"), (timedelta(0), "ELIGIBLE"), (tick, "ELIGIBLE")]:
            self.assertEqual(self.r.inspect("aud", replacement, "demand_actual", effective_at=effective,
                recorded_at=offset(saved["recorded_at"], delta))["eligibility"], expected)
        self.assertEqual(self.r.inspect("aud", initial, "demand_actual",
                                       effective_at=effective)["eligibility"], "SUPERSEDED")

    def test_02a_restore_and_separate_instance_boundaries(self):
        from hashlib import sha256
        from shutil import copy2

        initial, key, selected = self.stage()
        saved = self.act(key, "supersede", 1, selection=selected, effective_at="2026-12-11T00:00:00Z")
        audit = checkpoint(self.brain, "aud")
        parent = self.brain.db.path.parent
        backup = self.brain.backup("aud", "verified.sqlite")
        digest = sha256(backup.read_bytes()).hexdigest()
        restored_path = parent / "restore"
        restored_path.mkdir(mode=0o700)
        copy2(backup, restored_path / "brain.sqlite")
        roles = {"op": "operator", "aud": "auditor"}
        copy = Brain(restored_path, roles, initialize=True, company="ACME")
        self.addCleanup(copy.db.close)
        self.assertEqual(checkpoint(copy, "aud"), audit)
        self.assertEqual(Reconciliation(copy).inspect("aud", initial, "demand_actual")["eligibility"],
                         "SUPERSEDED")
        self.assertEqual(Reconciliation(copy).impacts("aud", saved["correction_id"]),
                         self.r.impacts("aud", saved["correction_id"]))
        self.assertEqual(sha256(backup.read_bytes()).hexdigest(), digest)
        with self.assertRaises(PermissionError):
            Brain(restored_path, roles, company="OTHER")
        other = Brain(parent / "other-instance", roles, initialize=True, company="OTHER")
        self.addCleanup(other.db.close)
        remote = Reconciliation(other)
        isolated_audit = checkpoint(other, "aud")
        with self.assertRaisesRegex(ValueError, "unknown conflict"):
            remote.read("aud", key)
        with self.assertRaisesRegex(ValueError, "unknown impact"):
            remote.impacts("aud", saved["correction_id"])
        with self.assertRaisesRegex(ValueError, "validated"):
            remote.inspect("aud", saved["replacement_id"], "demand_actual")
        self.assertEqual(checkpoint(other, "aud"), isolated_audit)

    def test_02a_dependency_exact_ids_duplicates_cycles_and_missing_objects(self):
        from rc3.independent.data import stable
        from rc3.independent.reconciliation import dependencies

        # A synthetic graph, deliberately independent of real archived records.
        with self.brain.db.transaction() as conn:
            for key, value in [
                ("first", {"inputs": {"evidence_ids": ["root", "root", "missing"], "cycle": "child"}}),
                ("child", {"inputs": ["first"]}),
                ("unrelated", {"inputs": ["root-suffix", "prefix-root"]}),
                ("other-branch", {"inputs": ["elsewhere"]}),
            ]:
                conn.execute("INSERT INTO intelligence_snapshots VALUES (?,?,?,?)",
                             (key, "ACME", "synthetic-graph", stable(value)))
            verified = dependencies(conn, ["root"])
            self.assertEqual({x["object_id"] for x in verified}, {"first", "child"})
            self.assertEqual(sum("root" in x["references"] for x in verified), 1)

    def test_02a_inventory_recommendation_and_scenarios_block_superseded_evidence(self):
        from rc3.independent.analytics import Analytics

        fields = {"company": "ACME", "product": "P", "day": "2026-12-11", "on_hand": "2",
                  "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}

        def submit(record):
            return self.brain.ingest("op", "inventory", "fixture", [record],
                {key: key for key in record}, "2026-12-12")["records"][0]

        initial = submit(fields)["id"]
        recommendation = self.brain.recommend("op", initial)
        key = submit({**fields, "on_hand": "3"})["conflict_id"]
        self.act(key, "review", 0)
        selection = self.r.read("aud", key)["submissions"][0]["submission_id"]
        result = self.act(key, "supersede", 1, selection=selection, effective_at="2026-12-11T00:00:00Z")
        audit = checkpoint(self.brain, "aud")
        count = self.brain.db.one("SELECT COUNT(*) FROM decisions")[0]
        for invoke in (lambda: self.brain.recommend("op", initial),
                       lambda: Analytics(self.brain).scenarios("op", initial, ["1"], 2)):
            with self.assertRaisesRegex(ValueError, "SUPERSEDED"):
                invoke()
        self.assertEqual(checkpoint(self.brain, "aud"), audit)
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM decisions")[0], count)
        self.assertEqual(self.brain.replay("aud", recommendation["decision_id"]), recommendation["trace"])
        self.assertTrue(self.brain.recommend("op", result["replacement_id"])["decision_id"])
        self.assertTrue(self.brain.recommend("op", submit({**fields, "product": "CLEAR"})["id"])["decision_id"])

    def test_02a_receivables_blocks_withdrawn_evidence(self):
        fields = {"company": "ACME", "customer": "C1", "day": "2026-12-11", "currency": "IQD",
                  "balance": "100", "overdue": "15", "credit_limit": "120"}

        def submit(record):
            return self.brain.ingest("op", "credit", "fixture", [record],
                {key: key for key in record}, "2026-12-12")["records"][0]

        initial = submit(fields)["id"]
        previous = self.brain.recommend("op", initial, "credit")
        key = submit({**fields, "overdue": "21"})["conflict_id"]
        self.act(key, "review", 0)
        self.act(key, "withdraw", 1, effective_at="2026-12-11T00:00:00Z")
        audit = checkpoint(self.brain, "aud")
        count = self.brain.db.one("SELECT COUNT(*) FROM decisions")[0]
        with self.assertRaisesRegex(ValueError, "WITHDRAWN"):
            self.brain.recommend("op", initial, "credit")
        self.assertEqual(checkpoint(self.brain, "aud"), audit)
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM decisions")[0], count)
        self.assertEqual(self.brain.replay("aud", previous["decision_id"]), previous["trace"])
        self.assertTrue(self.brain.recommend("op", submit({**fields, "customer": "C2"})["id"], "credit")["decision_id"])

    def test_02a_catalog_retrieval_requires_signed_input_when_enforced(self):
        from rc3.independent.catalog import Catalog

        fields = {"company": "ACME", "product": "P", "day": "2026-12-11", "on_hand": "2",
                  "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}
        result = self.brain.ingest("op", "inventory", "manual", [fields], {k: k for k in fields}, "2026-12-12")
        original = result["records"][0]["id"]
        self.assertEqual(Catalog(self.brain).retrieve("op", "inventory", original), {})
        strict = Brain(self.brain.db.path.parent, self.brain.principals, company="ACME", require_signed_evidence=True)
        self.addCleanup(strict.db.close)
        audit = checkpoint(strict, "aud")
        with self.assertRaisesRegex(PermissionError, "approved signed evidence"):
            Catalog(strict).retrieve("op", "inventory", original)
        self.assertEqual(checkpoint(strict, "aud"), audit)
        self.assertEqual(Catalog(self.brain).retrieve("op", "inventory", original), {})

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
        with self.assertRaisesRegex(ValueError, "after the latest recalculation request"):
            self.r.review_impact("rev", cid, "receipt", version, "record_recalculation",
                                 "approval", matching["version"])
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        self.assertEqual(forecasts.create("op", inputs, 1, 2), matching)
        accepted = self.r.review_impact("rev", cid, "receipt", version, "record_recalculation",
                                        "approval", matching["version"])
        self.assertEqual(accepted["replacement_output_id"], matching["version"])
        self.assertEqual(accepted, self.r.review_impact(
            "rev", cid, "receipt", version, "record_recalculation", "approval", matching["version"]))
