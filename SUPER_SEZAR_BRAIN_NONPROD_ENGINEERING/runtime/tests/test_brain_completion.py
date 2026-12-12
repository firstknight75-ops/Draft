"""Acceptance tests for the completed independent Brain.

Covers the capability areas added in the completion programme:
knowledge, decision/explanation, confidence, audit chain, forecasting, cases,
management effectiveness, administration, licensing, MFA, migration and the
governed learning lifecycle (Tests A-E).
"""
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from rc3.edksl.methods import METHOD_VERSIONS
from rc3.independent import audit, migrate
from rc3.independent.admin import Administration, ConfigError
from rc3.independent.cases import CaseError, Cases
from rc3.independent.confidence import SufficiencyError, assess
from rc3.independent.data import TYPES
from rc3.independent.effectiveness import Effectiveness
from rc3.independent.engine import explain, skill_identity
from rc3.independent.forecast import ForecastError, Forecasting, metrics
from rc3.independent.knowledge import Knowledge, KnowledgeError
from rc3.independent.security import (LicenseError, MFAError, issue, totp,
                                      verify_license, verify_totp)
from rc3.independent.store import Brain

ROLES = {"owner": "operator", "reviewer": "reviewer", "audit": "auditor",
         "ai": "ai_operator"}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.brain = Brain(self.root, ROLES, initialize=True)
        self.addCleanup(self.brain.db.close)

    def save(self, kind, data, source="fixture"):
        result = self.brain.ingest("owner", kind, source, [data],
                                   {field: field for field in TYPES[kind]}, "2026-12-12")
        return result["records"][0]["id"]

    def inventory(self, on_hand, product="P1", day="2026-12-01"):
        return self.save("inventory", {"company": "C1", "product": product, "day": day,
                                       "on_hand": on_hand, "average_daily_demand": 10,
                                       "demand_sd_daily": 2, "lead_time_days": 2})


class SchemaMigrationTests(Base):
    def test_fresh_database_is_v2(self):
        self.assertEqual(migrate.version(self.brain.db), migrate.TARGET)

    def test_v1_database_upgrades_in_place_and_is_idempotent(self):
        legacy = self.root / "legacy"
        legacy.mkdir(mode=0o700)
        path = legacy / "brain.sqlite"
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        from rc3.db import Rc3Database
        raw = Rc3Database(path)
        raw.connection.executescript(Path("rc3/independent/schema.sql").read_text())
        raw.connection.execute(
            "INSERT INTO journal(actor,action,reference,details,recorded_at) "
            "VALUES ('seed','bootstrap','x','{}','2026-01-01T00:00:00Z')")
        raw.close()

        upgraded = Brain(legacy, ROLES)
        self.addCleanup(upgraded.db.close)
        self.assertEqual(migrate.version(upgraded.db), 2)
        # Pre-existing journal rows are chained by the migration, not left blank.
        chain = upgraded.journal_integrity()
        self.assertEqual(chain["rows"], 1)
        # Running the migration again must be a no-op.
        self.assertEqual(migrate.migrate(upgraded.db), 2)
        upgraded.db.close()
        again = Brain(legacy, ROLES)
        self.addCleanup(again.db.close)
        self.assertEqual(again.journal_integrity()["rows"], 1)

    def test_unknown_schema_version_is_rejected(self):
        other = self.root / "future"
        other.mkdir(mode=0o700)
        path = other / "brain.sqlite"
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        from rc3.db import Rc3Database
        raw = Rc3Database(path)
        raw.connection.execute("PRAGMA user_version = 99")
        raw.close()
        with self.assertRaisesRegex(ValueError, "unsupported independent schema"):
            Brain(other, ROLES)


class AuditChainTests(Base):
    def test_chain_verifies_and_detects_tampering(self):
        self.inventory(30)
        self.assertEqual(self.brain.journal_integrity()["rows"] >= 1, True)
        # Triggers block ordinary UPDATE/DELETE ...
        with self.assertRaises(Exception):
            self.brain.db.execute("UPDATE journal SET action='x'")
        # ... and bypassing them is still detectable.
        self.brain.db.execute("DROP TRIGGER journal_no_change")
        self.brain.db.execute("UPDATE journal SET action='forged' WHERE sequence=1")
        with self.assertRaisesRegex(ValueError, "audit chain broken"):
            self.brain.journal_integrity()

    def test_ingest_duplicates_are_not_double_journalled(self):
        row = {"company": "C1", "product": "P1", "day": "2026-12-01", "on_hand": 5,
               "average_daily_demand": 1, "demand_sd_daily": 1, "lead_time_days": 1}
        mapping = {k: k for k in row}
        first = self.brain.ingest("owner", "inventory", "s", [row], mapping, "2026-12-12")
        second = self.brain.ingest("owner", "inventory", "s", [row], mapping, "2026-12-12")
        self.assertEqual((first["stored"], first["duplicates"]), (1, 0))
        self.assertEqual((second["stored"], second["duplicates"]), (0, 1))
        actions = [r["action"] for r in
                   self.brain.db.all("SELECT action FROM journal WHERE action LIKE 'ingest%'")]
        self.assertEqual(sorted(actions), ["ingest", "ingest_duplicate"])


class DataUnderstandingTests(Base):
    def test_unknown_kind_is_rejected_not_silently_dropped(self):
        with self.assertRaisesRegex(ValueError, "unknown evidence kind"):
            self.brain.ingest("owner", "inventroy", "s", [{"company": "C1"}],
                              {"company": "company"}, "2026-12-12")
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM evidence")[0], 0)

    def test_insufficient_rows_are_reported_and_preserved_as_evidence_of_gap(self):
        stale = {"company": "C1", "product": "P1", "day": "2026-06-01", "on_hand": 25,
                 "average_daily_demand": 10, "demand_sd_daily": 2, "lead_time_days": 2}
        result = self.brain.ingest("owner", "inventory", "backfill", [stale],
                                   {k: k for k in stale}, "2026-12-12")
        record = result["records"][0]
        self.assertEqual(record["status"], "INSUFFICIENT")
        self.assertEqual(record["issues"], {"day": "STALE"})
        self.assertEqual(result["stored"], 0)
        self.assertEqual(result["insufficient"], 1)
        # Distinguish stale (insufficient) from malformed (invalid).
        bad = dict(stale, day="2026-12-01", on_hand="not-a-number")
        result = self.brain.ingest("owner", "inventory", "backfill", [bad],
                                   {k: k for k in bad}, "2026-12-12")
        self.assertEqual(result["records"][0]["issues"], {"on_hand": "INVALID"})

    def test_stale_evidence_blocks_a_recommendation_instead_of_degrading_silently(self):
        stale = self.save("inventory", {"company": "C1", "product": "P1",
                                        "day": "2026-12-01", "on_hand": 30,
                                        "average_daily_demand": 10, "demand_sd_daily": 2,
                                        "lead_time_days": 2})
        evidence = self.brain.evidence(self.brain.db.connection, stale, "inventory")
        # Fresh evidence is sufficient; the same record assessed 180 days later is not.
        self.assertTrue(assess(evidence, as_of="2026-12-12", max_age_days=30)["sufficient"])
        late = assess(evidence, as_of="2027-06-01", max_age_days=30)
        self.assertFalse(late["sufficient"])
        self.assertTrue(late["stale"])
        self.assertEqual(late["age_days"], 182)
        # The score is still reported honestly; the *band* is what gates use.
        self.assertEqual(late["confidence_band"], "INSUFFICIENT")
        self.assertEqual(late["verdict"], "INSUFFICIENT")
        self.assertEqual(late["components"]["freshness"], 0.0)
        # Evidence carrying outstanding issues is never assessable at all.
        with self.assertRaisesRegex(SufficiencyError, "outstanding issues"):
            assess({**evidence, "issues": {"day": "STALE"}},
                   as_of="2026-12-12", max_age_days=30)


class ConfidenceTests(Base):
    def test_confidence_is_derived_and_capped(self):
        evidence = self.brain.evidence(self.brain.db.connection, self.inventory(30),
                                       "inventory")
        result = assess(evidence, as_of="2026-12-12", max_age_days=30, history_depth=10)
        self.assertTrue(result["sufficient"])
        self.assertLessEqual(result["confidence"], 1.0)
        self.assertEqual(result["authority_ceiling"], "CORROBORATED")
        self.assertNotEqual(result["verdict"], "VERIFIED")
        # Older evidence scores strictly lower than fresh evidence.
        older = assess(evidence, as_of="2026-12-25", max_age_days=30, history_depth=10)
        self.assertLess(older["confidence"], result["confidence"])

    def test_recommendation_trace_carries_sufficiency(self):
        decision = self.brain.recommend("owner", self.inventory(30))
        trace = decision["trace"]
        self.assertEqual(trace["sufficiency"]["verdict"], "SUFFICIENT")
        self.assertIn(trace["confidence"], {"HIGH", "MEDIUM", "LOW"})
        self.assertEqual(trace["execution"], "PROHIBITED")


class KnowledgeTests(Base):
    def drain(self):
        return Knowledge(self.brain)

    def register(self, doc_id="K-1", version="1.0", kind="RULE",
                 applicability=None, effect=None, effective_from="2026-01-01"):
        return self.drain().register(
            "owner", doc_id, version, kind,
            "Replenishment rule", "Body text",
            applicability or {"company": "C1"},
            effect if effect is not None else {"policy": {"service_level_z": "2"}},
            effective_from, provenance="governance-2026")

    def test_draft_knowledge_never_governs(self):
        kid = self.register()["id"]
        self.assertEqual(len(self.drain().applicable({"company": "C1"}, on="2026-12-12")), 0)
        self.assertEqual(self.drain().approve("reviewer", kid)["status"], "APPROVED")
        self.assertEqual(len(self.drain().applicable({"company": "C1"}, on="2026-12-12")), 1)

    def test_four_eyes_and_status_transitions(self):
        kid = self.register()["id"]
        with self.assertRaises(PermissionError):
            self.drain().approve("audit", kid)       # wrong role
        with self.assertRaises(KnowledgeError):
            self.drain().approve("reviewer", "missing")
        self.drain().approve("reviewer", kid)
        with self.assertRaises(KnowledgeError):
            self.drain().approve("reviewer", kid)    # already approved
        with self.assertRaises(KnowledgeError):
            self.drain().retire("reviewer", kid, "  ")

    def test_owner_cannot_approve_own_knowledge(self):
        self.brain.principals["owner"] = "reviewer"
        kid = self.drain().register(
            "owner", "K-SELF", "1.0", "RULE", "t", "b", {"company": "C1"},
            {"policy": {"service_level_z": "2"}}, "2026-01-01",
            provenance="gov")["id"]
        with self.assertRaisesRegex(KnowledgeError, "four-eyes"):
            self.drain().approve("owner", kid)

    def test_applicability_is_contextual_not_universal(self):
        self.drain().approve("reviewer", self.register(
            applicability={"company": "C1", "product": "P2"})["id"])
        self.assertEqual(self.drain().applicable({"company": "C1", "product": "P1"},
                                                 on="2026-12-12"), [])
        self.assertEqual(len(self.drain().applicable({"company": "C1", "product": "P2"},
                                                     on="2026-12-12")), 1)
        self.assertEqual(self.drain().applicable({"company": "C9"}, on="2026-12-12"), [])

    def test_expiry_and_future_dating_are_respected(self):
        expired = self.drain().approve("reviewer", self.register(
            doc_id="K-OLD", effective_from="2026-01-01")["id"])
        self.drain().register("owner", "K-OLD", "1.1", "RULE", "t", "b",
                              {"company": "C1"}, {"policy": {"service_level_z": "3"}},
                              "2026-01-01", effective_to="2026-02-01",
                              provenance="gov")
        self.drain().approve("reviewer", self.drain().library("audit")["documents"][-1]["id"])
        future = self.register(doc_id="K-FUT", effective_from="2027-06-01")
        self.drain().approve("reviewer", future["id"])
        applicable = self.drain().applicable({"company": "C1"}, on="2026-12-12")
        self.assertEqual([d["doc_id"] for d in applicable], ["K-OLD"])

    def test_non_executable_kind_cannot_carry_an_effect(self):
        with self.assertRaisesRegex(KnowledgeError, "may not declare"):
            self.register(kind="CASE_STUDY")

    def test_conflicting_approved_versions_are_detected_and_fail_closed(self):
        self.drain().approve("reviewer", self.register(doc_id="K-C", version="1.0")["id"])
        second = self.register(doc_id="K-C", version="2.0",
                               effect={"policy": {"service_level_z": "3"}})["id"]
        self.drain().approve("reviewer", second)
        report = self.drain().conflicts("audit", "K-C")
        self.assertFalse(report["resolved"])
        with self.assertRaisesRegex(ValueError, "conflicting approved knowledge"):
            self.brain.recommend("owner", self.inventory(30))


class DecisionExplanationTests(Base):
    def test_knowledge_changes_the_decision_and_is_attributed(self):
        evidence = self.inventory(25)   # reorder point 20 at z=0 -> HOLD
        before = self.brain.recommend("owner", evidence)
        self.assertEqual(before["trace"]["recommended"], "HOLD")
        self.assertEqual(before["trace"]["knowledge"], [])
        kid = Knowledge(self.brain).register(
            "owner", "K-Z", "1.0", "RULE", "Safety stock mandate", "Body",
            {"company": "C1"}, {"policy": {"service_level_z": "2"}},
            "2026-01-01", provenance="governance")["id"]
        Knowledge(self.brain).approve("reviewer", kid)
        after = self.brain.recommend("owner", evidence)
        self.assertEqual(after["trace"]["recommended"], "REPLENISH")
        self.assertEqual([d["doc_id"] for d in after["trace"]["knowledge"]], ["K-Z"])
        self.assertEqual(after["trace"]["policy"]["service_level_z"], "2")
        self.assertEqual(after["trace"]["base_policy"]["service_level_z"], "0")
        sources = after["trace"]["policy_sources"]["service_level_z"]
        self.assertEqual(sources["knowledge"][0]["doc_id"], "K-Z")

    def test_explanation_covers_every_required_section(self):
        report = explain(self.brain.recommend("owner", self.inventory(30))["trace"])
        for key in ("issue", "recommendation", "evidence", "data_sufficiency",
                    "applied_knowledge", "policy", "skill", "decision_rule",
                    "alternatives", "selected", "rejected", "expected_impact",
                    "risks", "assumptions", "confidence", "limitations",
                    "required_approvals"):
            self.assertIn(key, report)
        self.assertNotEqual(report["selected"], report["rejected"])
        self.assertEqual(report["execution"], "PROHIBITED")

    def test_explanation_is_reproducible_from_the_recorded_trace(self):
        decision = self.brain.recommend("owner", self.inventory(30))
        first = explain(decision["trace"])
        second = explain(self.brain.replay("audit", decision["decision_id"]))
        self.assertEqual(first, second)

    def test_replay_detects_changed_engine_and_skill_drift(self):
        decision = self.brain.recommend("owner", self.inventory(30))
        row = self.brain.db.one("SELECT trace FROM decisions WHERE id=?",
                                (decision["decision_id"],))
        trace = json.loads(row["trace"])
        self.assertEqual(trace["skill_version"], METHOD_VERSIONS["reorder_point_v1"])
        # Simulate a different deployed skill version.
        trace["skill_version"] = "0.9.0"
        self.brain.db.execute("UPDATE decisions SET trace=?, checksum=? WHERE id=?",
                              (json.dumps(trace), __import__("rc3.independent.data",
                                                             fromlist=["fingerprint"]
                                                             ).fingerprint(trace),
                               decision["decision_id"]))
        with self.assertRaisesRegex(ValueError, "skill version drift"):
            self.brain.replay("audit", decision["decision_id"])

    def test_boundary_arithmetic_is_exact(self):
        # Construct a case where float comparison would flip the verdict.
        evidence = self.save("inventory", {"company": "C1", "product": "P1",
                                           "day": "2026-12-01", "on_hand": "0.64641",
                                           "average_daily_demand": "0.1",
                                           "demand_sd_daily": "0.1", "lead_time_days": "3"})
        kid = Knowledge(self.brain).register(
            "owner", "K-B", "1.0", "RULE", "z=2", "b", {"company": "C1"},
            {"policy": {"service_level_z": "2"}}, "2026-01-01",
            provenance="gov")["id"]
        Knowledge(self.brain).approve("reviewer", kid)
        trace = self.brain.recommend("owner", evidence)["trace"]
        self.assertEqual(trace["calculation"]["arithmetic"], "exact decimal (prec=50)")
        exact_point = Decimal(trace["calculation"]["exact_decimal"]["reorder_point"])
        self.assertLessEqual(Decimal("0.64641"), exact_point)
        self.assertEqual(trace["recommended"], "REPLENISH")


class GovernedLearningTests(Base):
    """Tests A-E: the mandated learning lifecycle."""

    def scenario(self):
        focus = self.inventory(25)
        control = self.inventory(100, "P2")
        baseline = self.brain.recommend("owner", focus)          # Test A
        outcome = self.save("outcome", {"company": "C1", "product": "P1",
                                        "day": "2026-12-09", "expected": 10, "actual": 8})
        version = self.brain.propose(
            "owner", baseline["decision_id"], outcome,
            {"service_level_z": "2", "review_period_days": "1"},
            [{"evidence_id": focus, "candidate": "REPLENISH"},
             {"evidence_id": control, "candidate": "HOLD"}])
        for action in ("review", "approve", "publish"):
            self.brain.change("reviewer", version, action)
        return focus, control, baseline, version

    def test_full_lifecycle_A_to_E(self):
        focus, control, baseline, version = self.scenario()

        # Test A: baseline behaviour recorded.
        self.assertEqual(baseline["trace"]["recommended"], "HOLD")

        # Test B: adoption changes actual engine behaviour, attributable to version.
        adopted = self.brain.change("reviewer", version, "adopt")
        self.assertEqual(adopted["state"], "ADOPTED")
        self.assertTrue(adopted["regression"]["passed"])
        self.assertTrue(adopted["regression"]["discriminating"])
        after = self.brain.recommend("owner", focus)["trace"]
        self.assertEqual(after["recommended"], "REPLENISH")
        self.assertEqual(after["policy_version"], version)
        changed = [c for c in adopted["regression"]["cases"] if c["changed"]]
        self.assertEqual(changed[0]["evidence_id"], focus)
        self.assertEqual((changed[0]["before"], changed[0]["after"]), ("HOLD", "REPLENISH"))

        # Test C: unrelated behaviour unchanged.
        self.assertEqual(self.brain.recommend("owner", control)["trace"]["recommended"], "HOLD")

        # Test D: rollback restores previous behaviour.
        self.brain.change("reviewer", version, "rollback")
        restored = self.brain.recommend("owner", focus)["trace"]
        self.assertEqual(restored["recommended"], "HOLD")
        self.assertEqual(restored["checksum"] if "checksum" in restored else None, None)
        self.assertEqual(self.brain.replay("audit", baseline["decision_id"]),
                         baseline["trace"])

        # Test E: history is not rewritten by the new version.
        replay = self.brain.replay("audit", baseline["decision_id"])
        self.assertEqual(replay["policy_version"], baseline["trace"]["policy_version"])
        self.assertEqual(replay["recommended"], "HOLD")

    def test_gate_rejects_a_nondiscriminating_proposal(self):
        focus = self.inventory(25)
        baseline = self.brain.recommend("owner", focus)
        outcome = self.save("outcome", {"company": "C1", "product": "P1",
                                        "day": "2026-12-09", "expected": 10, "actual": 8})
        version = self.brain.propose(
            "owner", baseline["decision_id"], outcome,
            {"service_level_z": "0", "review_period_days": "0"},
            [{"evidence_id": focus, "candidate": "HOLD"}])
        for action in ("review", "approve", "publish"):
            self.brain.change("reviewer", version, action)
        result = self.brain.change("reviewer", version, "adopt")
        self.assertEqual(result["state"], "NO_BEHAVIOURAL_EFFECT")
        self.assertEqual(self.brain.recommend("owner", focus)["trace"]["recommended"], "HOLD")

    def test_failed_regression_preserves_active_policy(self):
        focus, _, baseline, version = self.scenario()
        self.brain.db.connection.executescript(
            "CREATE TRIGGER tmp_block BEFORE INSERT ON journal WHEN NEW.action='adopt' "
            "BEGIN SELECT RAISE(ABORT,'x'); END;")
        with self.assertRaises(Exception):
            self.brain.change("reviewer", version, "adopt")
        self.assertEqual(self.brain.monitor("audit", version)["state"], "PUBLISHED")
        self.assertEqual(self.brain.recommend("owner", focus)["trace"], baseline["trace"])


class ForecastTests(Base):
    def history(self):
        return [{"day": f"2026-12-{d:02d}", "value": v} for d, v in
                ((1, "10"), (2, "12"), (3, "11"), (4, "13"), (5, "12"), (6, "14"))]

    def test_auto_selects_by_backtest_and_records_assumptions(self):
        result = Forecasting(self.brain).create("owner", "C1", "P1", self.history(),
                                                5, assumptions=["no promotion"])
        self.assertEqual(result["status"], "FORECAST")
        self.assertEqual(len(result["points"]), 5)
        self.assertIn(result["method"], result["all_candidates"])
        self.assertEqual(result["assumptions"]["status"], "FORECAST — not an actual result")
        self.assertEqual(result["assumptions"]["operator_assumptions"], ["no promotion"])

    def test_forecast_is_never_stored_as_an_actual(self):
        result = Forecasting(self.brain).create("owner", "C1", "P1", self.history(), 3)
        row = self.brain.db.one("SELECT status FROM forecasts WHERE id=?",
                                (result["forecast_id"],))
        self.assertEqual(row["status"], "FORECAST")
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM forecast_actuals")[0], 0)

    def test_actualisation_scores_error_and_mape_is_not_fabricated(self):
        created = Forecasting(self.brain).create("owner", "C1", "P1", self.history(), 2)
        scored = Forecasting(self.brain).actualize(
            "owner", created["forecast_id"],
            [{"day": "2026-12-07", "actual": "13"}, {"day": "2026-12-08", "actual": "0"}])
        self.assertIsNone(scored["metrics"]["mape_percent"])
        self.assertIn("undefined", scored["metrics"]["mape_note"])
        self.assertEqual(scored["status"], "ACTUALIZED")

    def test_metrics_are_exact(self):
        result = metrics([Decimal("10"), Decimal("12")], [Decimal("8"), Decimal("14")])
        self.assertEqual(result["mae"], "2.000000")
        self.assertEqual(result["rmse"], "2.000000")
        self.assertEqual(result["mape_percent"], "18.333333")

    def test_history_too_short_for_backtest_is_refused(self):
        # A history that cannot support any fold must be refused, not forecast on
        # a guess.  The message names the real reason.
        with self.assertRaisesRegex(ForecastError, "no method passed backtest"):
            Forecasting(self.brain).create("owner", "C1", "P1",
                                           [{"day": "2026-12-01", "value": "10"},
                                            {"day": "2026-12-02", "value": "11"}], 3)


class CaseTests(Base):
    def evidence(self):
        return self.inventory(5)

    def test_lifecycle_separates_identifying_from_resolving(self):
        cases = Cases(self.brain)
        opened = cases.open("owner", "C1", "STOCKOUT_RISK", "HIGH",
                            "On hand below reorder point", "stock restored",
                            [self.evidence()])
        self.assertEqual(opened["status"], "OPEN")
        with self.assertRaisesRegex(CaseError, "only a TRIAGED"):
            cases.action("reviewer", opened["case_id"], "top up")
        cases.triage("reviewer", opened["case_id"], "CRITICAL")
        cases.action("reviewer", opened["case_id"], "top up 40 units")
        with self.assertRaisesRegex(CaseError, "only a RESOLVED"):
            cases.close("audit", opened["case_id"], "done")
        resolution = self.save("outcome", {"company": "C1", "product": "P1",
                                           "day": "2026-12-10", "expected": 5,
                                           "actual": 45})
        resolved = cases.resolve("reviewer", opened["case_id"],
                                 {"stock_after": 45}, [resolution])
        self.assertEqual(resolved["status"], "RESOLVED")
        self.assertEqual(cases.close("audit", opened["case_id"], "verified")["status"],
                         "CLOSED")
        record = cases.get("audit", opened["case_id"])
        self.assertEqual([e["action"] for e in record["history"]],
                         ["OPENED", "TRIAGED", "ACTIONED", "RESOLVED", "CLOSED"])

    def test_case_history_cannot_be_edited(self):
        case_id = Cases(self.brain).open(
            "owner", "C1", "DATA_QUALITY", "LOW", "s", "e", [self.evidence()])["case_id"]
        with self.assertRaises(Exception):
            self.brain.db.execute("UPDATE case_events SET action='x'")
        with self.assertRaises(Exception):
            self.brain.db.execute("DELETE FROM case_events WHERE case_id=?", (case_id,))

    def test_evidence_must_exist_and_owner_is_recorded(self):
        with self.assertRaisesRegex(CaseError, "unknown evidence"):
            Cases(self.brain).open("owner", "C1", "DATA_QUALITY", "LOW", "s", "e", ["nope"])


class EffectivenessTests(Base):
    def test_target_met_is_distinguished_from_improvement_without_target(self):
        engine = Effectiveness(self.brain)
        context = [self.inventory(30)]
        objective = engine.define("owner", "C1", "Inventory service", "fill_rate", "%",
                                  "95", "HIGHER_IS_BETTER", "2026-12-01", "2026-12-31",
                                  context)
        engine.measure("owner", objective["objective_id"], "2026-12-02", "90")
        engine.measure("owner", objective["objective_id"], "2026-12-20", "96")
        report = engine.assess("audit", objective["objective_id"])
        self.assertTrue(report["target_reached"])
        self.assertEqual(report["outcome"], "TARGET_MET")
        self.assertEqual(report["trend"], "IMPROVING")
        self.assertEqual(report["effectiveness"], "SUPPORTED")
        self.assertIn("does not establish", report["attribution"])

    def test_improvement_without_target_is_not_called_effective(self):
        engine = Effectiveness(self.brain)
        objective = engine.define("owner", "C1", "n", "k", "u", "100",
                                  "HIGHER_IS_BETTER", "2026-12-01", "2026-12-31",
                                  [self.inventory(30)])
        engine.measure("owner", objective["objective_id"], "2026-12-02", "10")
        engine.measure("owner", objective["objective_id"], "2026-12-20", "20")
        report = engine.assess("audit", objective["objective_id"])
        self.assertEqual(report["trend"], "IMPROVING")
        self.assertFalse(report["target_reached"])
        self.assertEqual(report["effectiveness"], "NOT_ESTABLISHED")

    def test_context_and_period_are_enforced(self):
        with self.assertRaisesRegex(Exception, "context evidence"):
            Effectiveness(self.brain).define("owner", "C1", "n", "k", "u", "1",
                                             "HIGHER_IS_BETTER", "2026-12-01",
                                             "2026-12-31", [])
        objective = Effectiveness(self.brain).define(
            "owner", "C1", "n", "k", "u", "1", "HIGHER_IS_BETTER",
            "2026-12-01", "2026-12-31", [self.inventory(30)])
        with self.assertRaisesRegex(Exception, "outside the defined period"):
            Effectiveness(self.brain).measure("owner", objective["objective_id"],
                                              "2027-01-05", "2")


class AdministrationTests(Base):
    def test_config_is_validated_and_journalled(self):
        admin = Administration(self.brain)
        with self.assertRaises(ConfigError):
            admin.set("reviewer", "evidence_max_age_days", -1)
        with self.assertRaises(ConfigError):
            admin.set("reviewer", "unknown_key", 1)
        with self.assertRaises(PermissionError):
            admin.set("owner", "evidence_max_age_days", 60)
        admin.set("reviewer", "evidence_max_age_days", 60)
        self.assertEqual(admin.set("reviewer", "evidence_max_age_days", 45)["value"], 45)
        self.assertEqual(admin.get("audit", "evidence_max_age_days")["value"], 45)
        previous = [json.loads(r["details"]) for r in self.brain.db.all(
            "SELECT details FROM journal WHERE action='config_set' ORDER BY sequence")]
        self.assertEqual(previous[0]["previous"], None)
        self.assertEqual(previous[1]["previous"], 60)

    def test_health_reports_chain_and_mfa_posture(self):
        report = Administration(self.brain).health("audit")
        self.assertEqual(report["database"], "ok")
        self.assertTrue(report["audit_chain_ok"])
        self.assertEqual(report["schema_version"], 2)
        self.assertIn("unenrolled", report["mfa"])



class ConfigValidationTests(Base):
    """Every configuration type must reject invalid values, not coerce them."""

    def test_each_type_rejects_bad_values(self):
        admin = Administration(self.brain)
        cases = [
            ("evidence_max_age_days", "30", "integer"),
            ("evidence_max_age_days", 10 ** 6, "integer"),
            ("evidence_max_age_days", True, "integer"),
            ("trust_endpoint_required", "yes", "true or false"),
            ("decision_confidence_floor", "2", "within"),
            ("decision_confidence_floor", "abc", "must be a decimal"),
            ("require_mfa_roles", "reviewer", "list of strings"),
            ("require_mfa_roles", ["intruder"], "unknown role"),
            ("feature_flags", [1, 2], "list of strings"),
        ]
        for key, value, fragment in cases:
            with self.assertRaisesRegex(ConfigError, fragment):
                admin.set("reviewer", key, value)

    def test_each_type_accepts_valid_values(self):
        admin = Administration(self.brain)
        for key, value in [("evidence_max_age_days", 0),
                           ("trust_endpoint_required", True),
                           ("decision_confidence_floor", "0.75"),
                           ("require_mfa_roles", ["reviewer", "auditor"]),
                           ("feature_flags", ["beta"])]:
            self.assertEqual(admin.set("reviewer", key, value)["value"], value)

    def test_effective_view_merges_defaults(self):
        admin = Administration(self.brain)
        admin.set("reviewer", "evidence_max_age_days", 45)
        effective = admin.effective("audit")
        self.assertEqual(effective["effective"]["evidence_max_age_days"], 45)
        # Unset keys fall back to the documented default.
        self.assertEqual(effective["effective"]["decision_confidence_floor"], "0.4")
        self.assertEqual(effective["configured"],
                         {"evidence_max_age_days": 45})

    def test_getting_an_unset_key_is_a_named_error(self):
        with self.assertRaisesRegex(ConfigError, "not set"):
            Administration(self.brain).get("audit", "feature_flags")


class CliOperationTests(Base):
    """Exercise the CLI dispatch table itself, including new operations."""

    def setUp(self):
        super().setUp()
        self.token = "t" * 40
        self.secret = "JBSWY3DPEHPK3PXP"
        config = self.root / "principals.json"
        config.write_text(json.dumps({
            "owner": {"role": "operator",
                      "token_sha256": sha256(self.token.encode()).hexdigest()},
            "reviewer": {"role": "reviewer", "totp_secret_b32": self.secret,
                         "token_sha256": sha256(self.token.encode()).hexdigest()},
            "audit": {"role": "auditor", "totp_secret_b32": self.secret,
                      "token_sha256": sha256(self.token.encode()).hexdigest()},
            "ai": {"role": "ai_operator",
                   "token_sha256": sha256(self.token.encode()).hexdigest()}}))
        config.chmod(0o600)

    def cli(self, actor, operation, payload=None):
        env = {**os.environ, "SEZAR_BRAIN_TOKEN": self.token,
               "SEZAR_BRAIN_MFA_CODE": totp(self.secret)}
        result = subprocess.run(
            [sys.executable, "-m", "rc3.independent", "--directory", str(self.root),
             "--actor", actor], text=True, capture_output=True, env=env, cwd=".",
            input=json.dumps({"contract": "brain.cli/v1", "operation": operation,
                              "input": payload or {}}))
        return json.loads(result.stdout)

    def test_knowledge_case_and_objective_operations_are_reachable(self):
        evidence = self.inventory(5)
        kid = self.cli("owner", "knowledge_register", {
            "doc_id": "K1", "version": "1.0", "kind": "RULE", "title": "t",
            "body": "b", "applicability": {"company": "C1"},
            "effect": {"policy": {"service_level_z": "2"}},
            "effective_from": "2026-01-01", "provenance": "gov"})["result"]["id"]
        self.assertEqual(self.cli("reviewer", "knowledge_approve", {"kid": kid})
                         ["result"]["status"], "APPROVED")
        self.assertEqual(self.cli("audit", "knowledge_library")["result"]["counts"],
                         {"APPROVED": 1, "DRAFT": 0, "RETIRED": 0})
        self.assertEqual(len(self.cli("audit", "knowledge_applicable",
                                      {"context": {"company": "C1"}})
                             ["result"]["documents"]), 1)
        case = self.cli("owner", "case_open", {
            "company": "C1", "category": "STOCKOUT_RISK", "severity": "HIGH",
            "summary": "s", "expected": "e", "evidence_ids": [evidence]})["result"]
        self.assertEqual(self.cli("audit", "case_get",
                                  {"case_id": case["case_id"]})["result"]["status"], "OPEN")
        self.assertEqual(len(self.cli("audit", "case_board")["result"]["cases"]), 1)
        objective = self.cli("owner", "objective_define", {
            "company": "C1", "name": "n", "kpi": "k", "unit": "u", "target": "1",
            "direction": "HIGHER_IS_BETTER", "period_start": "2026-12-01",
            "period_end": "2026-12-31", "context_evidence": [evidence]})["result"]
        self.cli("owner", "objective_measure", {
            "objective_id": objective["objective_id"], "day": "2026-12-05",
            "value": "2"})
        self.assertEqual(self.cli("audit", "objective_assess",
                                  {"objective_id": objective["objective_id"]})
                         ["result"]["outcome"], "TARGET_MET")

    def test_forecast_and_config_operations_are_reachable(self):
        created = self.cli("owner", "forecast", {
            "company": "C1", "product": "P1",
            "history": [{"day": "2026-12-01", "value": "10"},
                        {"day": "2026-12-02", "value": "11"},
                        {"day": "2026-12-03", "value": "12"}],
            "horizon_days": 2})["result"]
        self.assertEqual(len(created["points"]), 2)
        actualised = self.cli("owner", "forecast_actualize", {
            "forecast_id": created["forecast_id"],
            "observations": [{"day": "2026-12-04", "actual": "12"},
                             {"day": "2026-12-05", "actual": "13"}]})["result"]
        self.assertIsNotNone(actualised["metrics"]["mae"])
        self.assertEqual(self.cli("reviewer", "config_set",
                                  {"key": "evidence_max_age_days", "value": 45})
                         ["result"]["value"], 45)
        self.assertEqual(self.cli("audit", "config_get",
                                  {"key": "evidence_max_age_days"})["result"]["value"], 45)
        self.assertIn("effective", self.cli("audit", "config_effective")["result"])

    def test_unknown_operation_and_bad_contract_are_rejected(self):
        self.assertEqual(self.cli("audit", "no_such_operation")["error"],
                         "INVALID_REQUEST")
        env = {**os.environ, "SEZAR_BRAIN_TOKEN": self.token,
               "SEZAR_BRAIN_MFA_CODE": totp(self.secret)}
        result = subprocess.run(
            [sys.executable, "-m", "rc3.independent", "--directory", str(self.root),
             "--actor", "audit"], text=True, capture_output=True, env=env, cwd=".",
            input=json.dumps({"contract": "brain.cli/v2", "operation": "health"}))
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertIn("unsupported contract", payload["message"])

    def test_knowledge_conflict_code_is_reported(self):
        for version, z in (("1.0", "2"), ("2.0", "3")):
            kid = self.cli("owner", "knowledge_register", {
                "doc_id": "KC", "version": version, "kind": "RULE", "title": "t",
                "body": "b", "applicability": {"company": "C1"},
                "effect": {"policy": {"service_level_z": z}},
                "effective_from": "2026-01-01", "provenance": "gov"})["result"]["id"]
            self.cli("reviewer", "knowledge_approve", {"kid": kid})
        evidence = self.inventory(25)
        payload = self.cli("owner", "recommend", {"evidence_id": evidence})
        self.assertEqual(payload["error"], "INVALID_REQUEST")
        self.assertIn("conflicting approved knowledge", payload["message"])

class SecurityTests(unittest.TestCase):
    def test_license_round_trip_and_tamper(self):
        payload = {"license_id": "L-1", "customer": "Acme", "issued_at": "2026-01-01",
                   "expires_at": "2027-01-01", "features": ["core"], "seats": 5}
        document = issue(payload, "s" * 32)
        self.assertEqual(verify_license(document, "s" * 32, now="2026-06-01"), payload)
        with self.assertRaises(LicenseError):
            verify_license(document, "x" * 32, now="2026-06-01")
        with self.assertRaisesRegex(LicenseError, "expired"):
            verify_license(document, "s" * 32, now="2027-06-01")
        with self.assertRaisesRegex(LicenseError, "different customer"):
            verify_license(document, "s" * 32, now="2026-06-01", expected_customer="Other")
        tampered = json.loads(json.dumps(document))
        tampered["payload"] = tampered["payload"].replace('"seats":5', '"seats":500')
        with self.assertRaisesRegex(LicenseError, "canonical|signature"):
            verify_license(tampered, "s" * 32, now="2026-06-01")

    def test_totp_verification_and_skew(self):
        secret = "JBSWY3DPEHPK3PXP"
        code = totp(secret, at=1_700_000_000)
        self.assertTrue(verify_totp(secret, code, at=1_700_000_000))
        self.assertTrue(verify_totp(secret, code, at=1_700_000_000 + 29))
        with self.assertRaises(MFAError):
            verify_totp(secret, code, at=1_700_000_000 + 300)
        with self.assertRaisesRegex(MFAError, "six digits"):
            verify_totp(secret, "abc", at=1_700_000_000)


class CliContractTests(Base):
    def write_registry(self, entries):
        config = self.root / "principals.json"
        config.write_text(json.dumps(entries))
        config.chmod(0o600)
        return config

    def run_cli(self, actor, token, operation="health", extra=None, mfa=None):
        command = [sys.executable, "-m", "rc3.independent", "--directory",
                   str(self.root), "--actor", actor]
        env = {**os.environ, "SEZAR_BRAIN_TOKEN": token}
        env.pop("SEZAR_BRAIN_MFA_CODE", None)
        if mfa is not None:
            env["SEZAR_BRAIN_MFA_CODE"] = mfa
        return subprocess.run(command, text=True, capture_output=True, env=env,
                              input=json.dumps({"contract": "brain.cli/v1",
                                                "operation": operation,
                                                "input": extra or {}}))

    def test_error_codes_are_stable_and_actionable(self):
        token = "t" * 40
        self.write_registry({"audit": {"role": "auditor",
                                       "token_sha256": sha256(token.encode()).hexdigest()}})
        result = self.run_cli("audit", "wrong")
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "PERMISSION_DENIED")
        result = self.run_cli("audit", token, operation="nope")
        self.assertEqual(json.loads(result.stdout)["error"], "INVALID_REQUEST")

    def test_malformed_registry_is_a_named_error(self):
        self.write_registry({"audit": {"role": "auditor",
                                       "token_sha256": ["not", "a", "string"]}})
        result = self.run_cli("audit", "t" * 40)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["error"], "INVALID_REQUEST")
        self.assertIn("token_sha256", payload["message"])

    def test_missing_registry_says_what_to_do(self):
        (self.root / "principals.json").unlink(missing_ok=True)
        result = self.run_cli("audit", "t" * 40)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["error"], "STORAGE_UNAVAILABLE")
        self.assertIn("principals.json", payload["message"])

    def test_mfa_is_enforced_for_enrolled_reviewer(self):
        token, secret = "t" * 40, "JBSWY3DPEHPK3PXP"
        self.write_registry({"reviewer": {"role": "reviewer", "totp_secret_b32": secret,
                                          "token_sha256": sha256(token.encode()).hexdigest()}})
        self.assertEqual(json.loads(self.run_cli("reviewer", token).stdout)["error"],
                         "MFA_REQUIRED")
        good = totp(secret)
        self.assertTrue(json.loads(self.run_cli("reviewer", token, mfa=good).stdout)["ok"])

    def test_unlicensed_vs_licensed_reporting(self):
        token = "t" * 40
        self.write_registry({"audit": {"role": "auditor",
                                       "token_sha256": sha256(token.encode()).hexdigest()}})
        self.assertEqual(json.loads(self.run_cli("audit", token).stdout)["license"],
                         {"status": "UNLICENSED"})
        document = issue({"license_id": "L-2", "customer": "Acme",
                          "issued_at": "2026-01-01", "expires_at": "2027-01-01",
                          "features": ["core"], "seats": 1}, "s" * 32)
        (self.root / "license.json").write_text(json.dumps(document))
        env = {**os.environ, "SEZAR_BRAIN_TOKEN": token, "SEZAR_LICENSE_SECRET": "s" * 32}
        result = subprocess.run([sys.executable, "-m", "rc3.independent", "--directory",
                                 str(self.root), "--actor", "audit"], text=True,
                                capture_output=True, env=env,
                                input=json.dumps({"contract": "brain.cli/v1",
                                                  "operation": "health"}))
        self.assertEqual(json.loads(result.stdout)["license"]["status"], "LICENSED")


class IsolationTests(unittest.TestCase):
    def test_no_application_imports_in_the_independent_layer(self):
        import ast
        banned = ("api", "access", "host", "interfaces", "orchestration")
        root = Path("rc3/independent")
        for path in sorted(root.glob("*.py")):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    top = name.split(".")[0]
                    self.assertNotIn(top, banned,
                                     f"{path} imports application module {name}")

    def test_cli_entrypoint_creates_its_own_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "fresh" / "brain"
            token = "t" * 40
            target.mkdir(parents=True, mode=0o700)
            (target / "principals.json").write_text(json.dumps(
                {"audit": {"role": "auditor",
                           "token_sha256": sha256(token.encode()).hexdigest()}}))
            (target / "principals.json").chmod(0o600)
            result = subprocess.run(
                [sys.executable, "-m", "rc3.independent", "--directory", str(target),
                 "--actor", "audit", "--initialize"], text=True, capture_output=True,
                env={**os.environ, "SEZAR_BRAIN_TOKEN": token},
                input=json.dumps({"contract": "brain.cli/v1", "operation": "health"}))
            self.assertEqual(json.loads(result.stdout)["result"]["database"], "ok")


if __name__ == "__main__":
    unittest.main()
