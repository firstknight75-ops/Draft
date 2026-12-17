"""Acceptance fixtures for the independent RC3 slice."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from rc3.independent.analytics import Analytics
from rc3.independent.data import TYPES, intake
from rc3.independent.engine import explain
from rc3.independent.store import Brain
from rc3.independent.trust import TrustError, TrustWorkspace

ROLES = {"owner": "operator", "reviewer": "reviewer", "audit": "auditor", "ai": "ai_operator"}


class IndependentBrainTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.brain = Brain(self.root, ROLES, initialize=True)
        self.addCleanup(self.brain.db.close)

    def save(self, kind, data):
        result = self.brain.ingest("owner", kind, "fixture", [data],
                                   {field: field for field in TYPES[kind]}, "2026-12-12")
        return result["records"][0]["id"]

    def inventory(self, on_hand, product="P1"):
        return self.save("inventory", {"company": "C1", "product": product, "day": "2026-12-01",
                         "on_hand": on_hand, "average_daily_demand": 10, "demand_sd_daily": 2,
                         "lead_time_days": 2})

    def learning(self, expected):
        focus = self.inventory(25)
        control = self.inventory(100, "P2")
        baseline = self.brain.recommend("owner", focus)
        outcome = self.save("outcome", {"company": "C1", "product": "P1", "day": "2026-12-09",
                                        "expected": 10, "actual": 8})
        version = self.brain.propose("owner", baseline["decision_id"], outcome,
                                     {"service_level_z": "2", "review_period_days": "1"},
                                     [{"evidence_id": focus, "candidate": expected},
                                      {"evidence_id": control, "candidate": "HOLD"}])
        for action in ("review", "approve", "publish"):
            self.brain.change("reviewer", version, action)
        return focus, control, baseline, version

    def test_actual_learning_regression_rollback_and_historical_replay(self):
        focus, control, baseline, version = self.learning("REPLENISH")
        self.assertEqual(baseline["trace"]["recommended"], "HOLD")
        self.assertEqual(self.brain.recommend("owner", focus)["trace"]["recommended"], "HOLD")
        adopted = self.brain.change("reviewer", version, "adopt")
        self.assertTrue(adopted["regression"]["passed"])
        after = self.brain.recommend("owner", focus)["trace"]
        self.assertEqual((after["recommended"], after["policy_version"]), ("REPLENISH", version))
        self.assertEqual(explain(after)["policy_version"], version)
        self.assertEqual(self.brain.recommend("owner", control)["trace"]["recommended"], "HOLD")
        self.assertEqual(self.brain.replay("audit", baseline["decision_id"]), baseline["trace"])
        monitoring = self.brain.monitor("audit", version)
        self.assertTrue(monitoring["active"])
        self.assertEqual(len(monitoring["decisions"]), 2)
        self.brain.change("reviewer", version, "rollback")
        self.assertEqual(self.brain.recommend("owner", focus)["trace"], baseline["trace"])

    def test_failed_regression_and_missing_permission_preserve_active_policy(self):
        focus, _, baseline, version = self.learning("HOLD")
        with self.assertRaises(PermissionError):
            self.brain.change("owner", version, "adopt")
        self.assertEqual(self.brain.change("reviewer", version, "adopt")["state"], "REGRESSION_FAILED")
        self.assertEqual(self.brain.recommend("owner", focus)["trace"], baseline["trace"])

    def test_source_validation_conflicts_and_unknown(self):
        record = {"company": "C1", "product": "P1", "day": "2026-12-11", "competitor": "C2",
                  "price": "99.1200", "currency": "IQD"}
        fields = {field: field for field in TYPES["market"]}
        result = intake("market", "fixture", [record, {**record, "price": "99.22"},
                                               {**record, "price": "UNKNOWN"},
                                               {**record, "price": None}],
                        fields, "2026-12-12")
        self.assertEqual([row["issues"] for row in result["records"]],
                         [{"entity": "CONFLICTING"}, {"entity": "CONFLICTING"},
                          {"price": "UNKNOWN"}, {"price": "MISSING"}])
        self.assertEqual(result["records"][0]["lineage"]["price"]["column"], "price")

    def test_trust_round_trip_preserves_business_values_and_permissions(self):
        row = {"customer": "عميل خاص", "supplier": "مورد", "product": "SKU secret",
               "amount": "12345678901234567890.1200", "quantity": 4, "cost": "0.0400",
               "debt": "-12.300", "day": "2026-12-12", "weight": "005.80"}
        calls = []

        def transport(body):
            calls.append(body)
            for field in ("customer", "product", "supplier"):
                self.assertNotEqual(row[field], body["records"][0][field])
            for field in row.keys() - {"customer", "product", "supplier"}:
                self.assertEqual(row[field], body["records"][0][field])
            return {"records": body["records"], "action": "REVIEW"}

        workspace = TrustWorkspace(self.brain, transport)
        with self.assertRaises(PermissionError):
            workspace.request("owner", [row])
        self.assertEqual(workspace.request("ai", [row])["records"], [row])
        with self.assertRaises(TrustError):
            workspace.request("ai", [{**row, "notes": "sensitive free text"}])
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.brain.db.one("SELECT tokens FROM trust_requests")[0], "{}")

    def test_trust_fault_does_not_disable_local_engine(self):
        def bad_transport(body):
            raise OSError("provider unavailable")

        with self.assertRaises(TrustError):
            TrustWorkspace(self.brain, bad_transport).request("ai", [{"customer": "A"}])
        with self.assertRaises(TrustError):
            TrustWorkspace(self.brain, lambda body: {"records": [{"amount": "12.10"}],
                                                     "action": "REVIEW"}).request(
                                                         "ai", [{"amount": "12.100"}])
        self.assertEqual(self.brain.recommend("owner", self.inventory(100))["trace"]["recommended"],
                         "HOLD")

    def test_backup_restores_decision_history_and_restart(self):
        source = self.brain.recommend("owner", self.inventory(30))
        target = self.brain.backup("audit", "snapshot.sqlite")
        other = self.root / "recovered"
        other.mkdir(mode=0o700)
        shutil.copy2(target, other / "brain.sqlite")
        restored = Brain(other, ROLES)
        self.addCleanup(restored.db.close)
        self.assertEqual(restored.replay("audit", source["decision_id"]), source["trace"])

    def test_cli_headless_contract_and_authentication(self):
        token = "test-only-token-" * 4
        cli_root = self.root / "cli"
        cli_root.mkdir(mode=0o700)
        cli_brain = Brain(cli_root, {"audit": "auditor"}, initialize=True, company="C1")
        cli_brain.db.close()
        config = cli_root / "principals.json"
        config.write_text(json.dumps({"audit": {"role": "auditor", "company": "C1",
                                              "token_sha256": sha256(token.encode()).hexdigest()}}))
        config.chmod(0o600)
        deployment = cli_root / "deployment.json"
        deployment.write_text(json.dumps({"company": "C1"}))
        deployment.chmod(0o600)
        command = [sys.executable, "-m", "rc3.independent", "--directory", str(cli_root),
                   "--actor", "audit"]
        body = json.dumps({"contract": "brain.cli/v1", "operation": "health"})
        result = subprocess.run(command, input=body, text=True, capture_output=True,
                                env={**os.environ, "SEZAR_BRAIN_TOKEN": token}, check=True)
        self.assertEqual(json.loads(result.stdout)["result"]["database"], "ok")
        rejected = subprocess.run(command, input=body, text=True, capture_output=True,
                                  env={**os.environ, "SEZAR_BRAIN_TOKEN": "wrong"})
        self.assertEqual(rejected.returncode, 1)

    def test_comparison_and_scenarios_keep_evidence_and_exact_precision(self):
        first = self.save("market", {"company": "C1", "product": "P1", "day": "2026-12-12",
                          "competitor": "A", "price": "123456789012345678901234.1200", "currency": "IQD"})
        second = self.save("market", {"company": "C1", "product": "P1", "day": "2026-12-12",
                           "competitor": "B", "price": "123456789012345678901234.2200", "currency": "IQD"})
        analysis = Analytics(self.brain)
        spread = analysis.compare("audit", "market", [first, second])
        self.assertEqual(spread["spread"], "0.1000")
        self.assertEqual([r["id"] for r in spread["records"]], [first, second])
        with self.assertRaises(PermissionError):
            analysis.compare("ai", "market", [first, second])
        outcome = self.save("outcome", {"company": "C1", "product": "P1", "day": "2026-12-12",
                                        "expected": "15.50", "actual": "12.10"})
        self.assertEqual(analysis.compare("audit", "outcome", [outcome])["series"][0]["variance"], "-3.40")
        model = analysis.scenarios("owner", self.inventory(15), ["7.50", "9.10"], 2)
        self.assertEqual(model["status"], "SCENARIO")
        self.assertEqual(model["scenarios"][1]["uncovered_demand"], "3.20")

    def test_evidence_integrity_failure_never_creates_recommendation(self):
        sample = self.inventory(30)
        stored = self.brain.db.one("SELECT body FROM evidence WHERE id=?", (sample,))
        body = json.loads(stored["body"])
        body["data"]["on_hand"] = "99"
        self.brain.db.execute("UPDATE evidence SET body=? WHERE id=?", (json.dumps(body), sample))
        with self.assertRaisesRegex(ValueError, "evidence integrity"):
            self.brain.recommend("owner", sample)
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM decisions")[0], 0)

    def test_activation_failure_rolls_back_pointer_and_publication_state(self):
        focus, _, original, version = self.learning("REPLENISH")
        self.brain.db.connection.executescript("""
            CREATE TRIGGER reject_adoption BEFORE INSERT ON journal
            WHEN NEW.action = 'adopt'
            BEGIN SELECT RAISE(ABORT, 'test activation fault'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.brain.change("reviewer", version, "adopt")
        view = self.brain.monitor("audit", version)
        self.assertEqual(view["state"], "PUBLISHED")
        self.assertFalse(view["active"])
        self.assertEqual(self.brain.recommend("owner", focus)["trace"], original["trace"])
