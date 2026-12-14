"""Integration tests for additive independent Brain v2 capabilities."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from rc3.independent.analytics import Analytics
from rc3.independent.data import TYPES
from rc3.independent.engine import explain
from rc3.independent.operations import Cases, ingest_csv
from rc3.independent.store import Brain, SCHEMA


class IndependentV2(unittest.TestCase):
    principals = {"op": "operator", "other": "operator", "rev": "reviewer", "aud": "auditor", "ai": "ai_operator"}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.brain = Brain(self.directory, self.principals, initialize=True)
        self.addCleanup(self.brain.db.close)

    def ingest(self, kind, row):
        return self.brain.ingest("op", kind, "verification fixture", [row],
                                 {key: key for key in TYPES[kind]}, "2026-12-12")["records"][0]

    def credit(self, customer, **changes):
        return {"company": "C1", "customer": customer, "day": "2026-12-01",
                "currency": "IQD", "balance": "100", "overdue": "15", "credit_limit": "120",
                **changes}

    def outcome(self, **changes):
        return self.ingest("credit_outcome", {"company": "C1", "customer": "A", "day": "2026-12-10",
                           "currency": "IQD", "expected": "10", "actual": "8", **changes})["id"]

    def test_credit_learning_isolated_regression_rollback_and_replay(self):
        first = self.ingest("credit", self.credit("A"))["id"]
        control = self.ingest("credit", self.credit("B", overdue="2"))["id"]
        inv = self.ingest("inventory", {"company": "C1", "product": "S1", "day": "2026-12-01",
                          "on_hand": 25, "average_daily_demand": 10, "demand_sd_daily": 2,
                          "lead_time_days": 2})["id"]
        archived = self.brain.recommend("op", inv)
        before = self.brain.recommend("op", first, "credit")
        self.assertEqual(before["trace"]["recommended"], "NO_ESCALATION")
        with self.assertRaises(ValueError):
            self.brain.propose("op", before["decision_id"], self.outcome(currency="USD"),
                               {"overdue_percent_limit": "10"},
                               [{"evidence_id": first, "candidate": "REVIEW_CREDIT"}])
        version = self.brain.propose("op", before["decision_id"], self.outcome(),
                                     {"overdue_percent_limit": "10"},
                                     [{"evidence_id": first, "candidate": "REVIEW_CREDIT"},
                                      {"evidence_id": control, "candidate": "NO_ESCALATION"}])
        for action in ("review", "approve", "publish"):
            self.brain.change("rev", version, action)
        self.assertTrue(self.brain.change("rev", version, "adopt")["regression"]["passed"])
        after = self.brain.recommend("op", first, "credit")
        self.assertEqual(explain(after["trace"])["recommendation"], "REVIEW_CREDIT")
        self.assertTrue(self.brain.monitor("aud", version)["active"])
        self.assertEqual(self.brain.recommend("op", inv)["checksum"], archived["checksum"])
        self.assertEqual(self.brain.replay("aud", before["decision_id"]), before["trace"])
        self.brain.change("rev", version, "rollback")
        self.assertEqual(self.brain.recommend("op", first, "credit")["checksum"], before["checksum"])

    def test_case_lifecycle_requires_owner_review_and_matching_measurement(self):
        first = self.ingest("credit", self.credit("A"))["id"]
        decision = self.brain.recommend("op", first, "credit")["decision_id"]
        manager = Cases(self.brain)
        case = manager.create("other", decision, "op", "Finance", "2026-12-08", "MAXIMUM", "10")["case_id"]
        with self.assertRaises(PermissionError):
            manager.change("op", case, "approve")
        with self.assertRaises(ValueError):
            manager.change("rev", case, "close")
        self.assertEqual(manager.summary("aud", "2026-12-12")["departments"]["Finance"]["open_overdue"], 1)
        manager.change("rev", case, "approve")
        outcome = self.outcome()
        with self.assertRaises(PermissionError):
            manager.change("other", case, "measure", outcome)
        with self.assertRaises(ValueError):
            manager.change("op", case, "measure", self.outcome(customer="B"))
        with self.assertRaises(ValueError):
            manager.change("op", case, "measure", self.outcome(day="2026-12-11", expected="11"))
        manager.change("op", case, "measure", outcome)
        manager.change("rev", case, "close")
        metrics = manager.summary("aud", "2026-12-12")["departments"]["Finance"]
        self.assertEqual((metrics["closed"], metrics["targets_met"], metrics["open_overdue"]), (1, 1, 0))

    def test_csv_conflicting_batches_and_market_trend(self):
        from rc3.independent.reconciliation import Reconciliation

        scoped = Brain(self.directory / "market", self.principals, initialize=True, company="C1")
        self.addCleanup(scoped.db.close)
        cols = ",".join(TYPES["market"])
        mapping = {key: key for key in TYPES["market"]}
        def load(day, price):
            return ingest_csv(scoped, "op", "market", "supplier-export",
                              f"{cols}\nC1,P1,{day},Competitor,{price},IQD\n",
                              mapping, "2026-12-12")
        first = load("2026-12-01", "2.0000")
        self.assertEqual(first["records"][0]["lineage"]["price"]["row"], 1)
        self.assertEqual(load("2026-12-01", "2")["records"][0]["status"], "VALIDATED")
        rejected = load("2026-12-01", "9")["records"][0]
        self.assertEqual(rejected["issues"]["entity"], "CONFLICTING_PRIOR_BATCH")
        self.assertNotIn("id", rejected)
        second = load("2026-12-02", "2.0500")
        ids = [second["records"][0]["id"], first["records"][0]["id"]]
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            Analytics(scoped).market_trend("aud", ids)
        recon = Reconciliation(scoped)
        key = rejected["conflict_id"]
        recon.transition("rev", key, "market-review", "review", "Compare source", "review-ref", 0)
        recon.transition("aud", key, "market-decision", "retain", "Retain original", "approval-ref",
                         1, selection=first["records"][0]["id"])
        series = Analytics(scoped).market_trend("aud", ids)
        self.assertEqual((series["change"], series["direction"]), ("0.0500", "UP"))
        with self.assertRaises(ValueError):
            ingest_csv(self.brain, "op", "market", "bad", cols + "\na,b", mapping, "2026-12-12")

    def test_v1_upgrade_through_cli_preserves_original_decision(self):
        base = self.directory / "legacy"
        base.mkdir(mode=0o700)
        database = base / "brain.sqlite"
        with sqlite3.connect(database) as connection:
            connection.executescript(SCHEMA.read_text())
        database.chmod(0o600)
        legacy = Brain(base, self.principals)
        row = {"company": "C1", "product": "S1", "day": "2026-12-01", "on_hand": 25,
               "average_daily_demand": 10, "demand_sd_daily": 2, "lead_time_days": 2}
        evidence_id = legacy.ingest("op", "inventory", "legacy", [row], {k: k for k in row},
                                    "2026-12-12")["records"][0]["id"]
        old = legacy.recommend("op", evidence_id)
        legacy.db.close()
        token = "fixture-token-" * 4
        principal_file = base / "principals.json"
        principal_file.write_text(json.dumps({
            "aud": {"role": "auditor", "company": "C1",
                    "token_sha256": sha256(token.encode()).hexdigest()}}))
        principal_file.chmod(0o600)
        deployment = base / "deployment.json"
        deployment.write_text(json.dumps({"company": "C1"}))
        deployment.chmod(0o600)
        result = subprocess.run(
            [sys.executable, "-m", "rc3.independent", "--directory", str(base), "--actor", "aud",
             "--initialize"], input='{"contract":"brain.cli/v1","operation":"health"}',
            env={**os.environ, "SEZAR_BRAIN_TOKEN": token}, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["result"]["schema"], 15)
        upgraded = Brain(base, self.principals, initialize=True, company="C1")
        self.addCleanup(upgraded.db.close)
        self.assertEqual(upgraded.replay("aud", old["decision_id"]), old["trace"])

    def test_offline_entitlement_rejects_changed_expired_and_unlicensed_operations(self):
        from datetime import datetime, timezone
        from rc3.independent.entitlement import authorize

        with self.assertRaises(PermissionError):
            authorize(self.directory, "recommend", True, Brain._private)
        paths = {name: self.directory / name for name in (
            "issuer_private", "issuer_public.pem", "entitlement.json", "entitlement.sig",
            "license_policy.json")}
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                        "-out", str(paths["issuer_private"])], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(paths["issuer_private"]), "-pubout",
                        "-out", str(paths["issuer_public.pem"])], check=True, capture_output=True)
        paths["license_policy.json"].write_text(json.dumps({"installation_id": "test-node",
            "issuer_public_key_sha256": sha256(paths["issuer_public.pem"].read_bytes()).hexdigest()}))
        grant = {"contract": "brain.entitlement/v1", "product": "SUPER SEZAR BRAIN",
                 "installation_id": "test-node", "operations": ["recommend"],
                 "valid_from": "2026-12-01T00:00:00Z", "expires_at": "2027-01-01T00:00:00Z"}
        paths["entitlement.json"].write_text(json.dumps(grant))
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin",
                        "-inkey", str(paths["issuer_private"]), "-in", str(paths["entitlement.json"]),
                        "-out", str(paths["entitlement.sig"])], check=True, capture_output=True)
        for path in paths.values():
            path.chmod(0o600)
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        authorize(self.directory, "recommend", True, Brain._private, now)
        for operation, instant in (("trust", now), ("recommend", datetime(2027, 1, 1, tzinfo=timezone.utc))):
            with self.assertRaises(PermissionError):
                authorize(self.directory, operation, True, Brain._private, instant)
        paths["entitlement.json"].write_text(json.dumps({**grant, "operations": ["trust"]}))
        with self.assertRaises(PermissionError):
            authorize(self.directory, "trust", True, Brain._private, now)

    def test_trust_encrypts_identity_map_on_disk_and_rejects_tampering(self):
        from rc3.independent.trust import MappingCipher, TrustWorkspace, TrustError

        original = [{"customer": "Customer name protected", "amount": "40.000"}]
        cipher = MappingCipher(bytes(range(32)))

        def provider(request):
            stored = self.brain.db.one("SELECT tokens FROM trust_requests WHERE state='sent'")[0]
            self.assertTrue(stored.startswith("aesgcm:v1:"))
            self.assertNotIn(original[0]["customer"], stored)
            return {"action": "REVIEW", "records": request["records"]}

        restored = TrustWorkspace(self.brain, provider, cipher).request("ai", original)
        self.assertEqual(restored["records"], original)

        def altered_provider(request):
            result = provider(request)
            self.brain.db.execute("UPDATE trust_requests SET tokens=? WHERE state='sent'", ("{}",))
            return result

        with self.assertRaises(TrustError):
            TrustWorkspace(self.brain, altered_provider, cipher).request("ai", original)
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM trust_requests WHERE state='failed'")[0], 1)
