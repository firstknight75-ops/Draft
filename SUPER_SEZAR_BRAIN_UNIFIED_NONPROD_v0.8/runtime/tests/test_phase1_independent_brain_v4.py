"""Tests for approved knowledge, signed executable releases, and deployment boundaries."""
from base64 import b32encode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from rc3.independent.catalog import Catalog, skill_manifest
from rc3.independent.data import stable
from rc3.independent.deployment import totp_at
from rc3.independent.operations import Cases
from rc3.independent.store import Brain
from rc3.independent.trust import MappingCipher, TrustError, TrustWorkspace, https_transport


class IndependentV4(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.signer = Ed25519PrivateKey.generate()
        public = self.signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        self.write("skill_issuer_public.pem", public)
        self.pin = sha256(public).hexdigest()
        self.roles = {"op": "operator", "rev": "reviewer", "aud": "auditor", "ai": "ai_operator"}
        self.brain = Brain(self.path, self.roles, initialize=True, company="A", skill_key_sha256=self.pin,
                           require_closed_case=True)
        self.addCleanup(self.brain.db.close)

    def write(self, name, value):
        file = self.path / name
        file.write_bytes(value)
        file.chmod(0o600)

    def record(self, kind, body, brain=None):
        return (brain or self.brain).ingest("op", kind, "synthetic", [body], {key: key for key in body},
                                           "2026-12-12")["records"][0]["id"]

    def credit(self, customer="X"):
        return {"company": "A", "customer": customer, "day": "2026-12-01", "currency": "IQD",
                "balance": "100", "overdue": "15", "credit_limit": "200"}

    def publish(self, entry, category, kind="credit"):
        catalog = Catalog(self.brain)
        identifier = catalog.create("op", category, "A", kind, entry)["id"]
        catalog.change("rev", identifier, "approve")
        catalog.change("rev", identifier, "publish")
        return identifier

    def test_contextual_knowledge_changes_decision_conflict_expiration_and_replay(self):
        evidence = self.record("credit", self.credit())
        original = self.brain.recommend("op", evidence, "credit")
        rule = {"type": "rule", "text": "Credit-watch threshold", "provenance": "committee fixture",
                "valid_from": "2026-12-01", "valid_until": "2026-12-31", "applies_to": {"customer": "X"},
                "policy": {"overdue_percent_limit": "10"}}
        knowledge = self.publish(rule, "knowledge")
        lesson = self.publish({**rule, "type": "lesson", "policy": None, "text": "Historical lesson"}, "knowledge")
        expired = self.publish({**rule, "valid_from": "2026-11-01", "valid_until": "2026-11-30"}, "knowledge")
        changed = self.brain.recommend("op", evidence, "credit")
        self.assertEqual((original["trace"]["recommended"], changed["trace"]["recommended"]),
                         ("NO_ESCALATION", "REVIEW_CREDIT"))
        self.assertEqual({x["id"] for x in changed["trace"]["catalog"]["knowledge"]}, {knowledge, lesson})
        self.assertNotIn(expired, {x["id"] for x in changed["trace"]["catalog"]["knowledge"]})
        control = self.record("credit", self.credit("Y"))
        self.assertEqual(self.brain.recommend("op", control, "credit")["trace"]["recommended"], "NO_ESCALATION")
        catalog = Catalog(self.brain)
        duplicate = catalog.create("op", "knowledge", "A", "credit", {**rule, "applies_to": {}})["id"]
        catalog.change("rev", duplicate, "approve")
        with self.assertRaises(ValueError):
            catalog.change("rev", duplicate, "publish")
        catalog.change("rev", knowledge, "retire")
        self.assertEqual(self.brain.replay("aud", changed["decision_id"]), changed["trace"])

    def signed(self, version):
        contract = skill_manifest("A", "credit", version)
        return {"manifest": contract, "signature": b64encode(self.signer.sign(stable(contract).encode())).decode()}

    def test_signed_skill_promotion_and_case_backed_credit_learning(self):
        catalog = Catalog(self.brain)
        signed = self.signed("review-1")
        damaged = {**signed, "signature": b64encode(b"0" * 64).decode()}
        with self.assertRaises(PermissionError):
            catalog.create("op", "skill", "A", "credit", damaged)
        v1 = self.publish(signed, "skill")
        v2 = self.publish(self.signed("review-2"), "skill")
        catalog.promote_skill("rev", v1, None)
        with self.assertRaises(ValueError):
            catalog.promote_skill("rev", v2, None)
        catalog.promote_skill("rev", v2, v1)
        catalog.promote_skill("rev", v1, v2)
        evidence = self.record("credit", self.credit())
        control = self.record("credit", {**self.credit("Y"), "overdue": "2"})
        before = self.brain.recommend("op", evidence, "credit")
        self.assertEqual(before["trace"]["catalog"]["skill"]["id"], v1)
        self.assertEqual(before["trace"]["skill"], "credit_threshold_v1")
        outcome = self.record("credit_outcome", {"company": "A", "customer": "X", "day": "2026-12-10",
                              "currency": "IQD", "expected": "10", "actual": "12"})
        cases = Cases(self.brain)
        case = cases.create("op", before["decision_id"], "op", "Finance", "2026-12-10", "MAXIMUM", "10")
        for actor, action, value in (("rev", "approve", None), ("op", "measure", outcome), ("rev", "close", None)):
            cases.change(actor, case["case_id"], action, value)
        version = self.brain.propose("op", before["decision_id"], outcome, {"overdue_percent_limit": "10"}, [
            {"evidence_id": evidence, "candidate": "REVIEW_CREDIT"},
            {"evidence_id": control, "candidate": "NO_ESCALATION"}], case["case_id"])
        for action in ("review", "approve", "publish"):
            self.brain.change("rev", version, action)
        catalog.promote_skill("rev", v2, v1)
        with self.assertRaisesRegex(ValueError, "catalog baseline changed"):
            self.brain.change("rev", version, "adopt")
        catalog.promote_skill("rev", v1, v2)
        self.assertTrue(self.brain.change("rev", version, "adopt")["regression"]["passed"])
        self.assertEqual(self.brain.recommend("op", evidence, "credit")["trace"]["recommended"], "REVIEW_CREDIT")
        self.brain.change("rev", version, "rollback")
        self.assertEqual(self.brain.recommend("op", evidence, "credit")["checksum"], before["checksum"])
        self.assertEqual(self.brain.replay("aud", before["decision_id"]), before["trace"])

    def test_company_boundary_rejects_foreign_ingest_replay_and_rebinding(self):
        with self.assertRaises(PermissionError):
            self.record("credit", {**self.credit(), "company": "B"})
        with self.assertRaises(PermissionError):
            Brain(self.path, self.roles, company="B")
        with self.assertRaises(PermissionError):
            Brain(self.path, self.roles)
        company_b = self.path / "second"
        other = Brain(company_b, self.roles, initialize=True, company="B")
        self.addCleanup(other.db.close)
        foreign_id = self.record("credit", {**self.credit(), "company": "B"}, brain=other)
        foreign_decision = other.recommend("op", foreign_id, "credit")["decision_id"]
        with self.assertRaises(ValueError):
            self.brain.recommend("op", foreign_id, "credit")
        with self.assertRaises(ValueError):
            self.brain.replay("aud", foreign_decision)

    def test_cli_requires_mfa_and_refuses_replay_and_foreign_principal(self):
        token = "test-token-" * 4
        digest = sha256(token.encode()).hexdigest()
        self.write("deployment.json", stable({"company": "A", "require_mfa": True}).encode())
        self.write("principals.json", stable({"aud": {"role": "auditor", "company": "A", "token_sha256": digest},
                                             "foreign": {"role": "auditor", "company": "B", "token_sha256": digest}}).encode())
        secret = b"12345678901234567890"
        self.assertEqual(totp_at(secret, 1), "287082")
        key = os.urandom(32)
        self.write("mfa_storage_key", key)
        self.write("mfa_secrets.json", stable({"aud": MappingCipher(key).seal(
            "aud", "totp-storage/v1", {"secret": b32encode(secret).decode()})}).encode())
        code = totp_at(secret, int(time.time()) // 30)

        def call(actor, otp):
            result = subprocess.run([sys.executable, "-m", "rc3.independent", "--directory", str(self.path),
                                     "--actor", actor], env={**os.environ, "SEZAR_BRAIN_TOKEN": token,
                                                            "SEZAR_BRAIN_TOTP": otp},
                                    input='{"contract":"brain.cli/v1","operation":"health"}',
                                    capture_output=True, text=True)
            return result.returncode, json.loads(result.stdout)

        self.assertEqual(call("aud", "")[0], 1)
        self.assertEqual(call("foreign", code)[0], 1)
        self.assertEqual(call("aud", code)[0], 0)
        self.assertEqual(call("aud", code), (1, {"contract": "brain.cli/v1", "ok": False,
                                               "error": "PermissionError"}))

    def test_official_https_transport_refuses_unprepared_and_unencrypted_requests(self):
        transport = https_transport("https://127.0.0.1:1/never-sent", "fixture-token")
        with self.assertRaisesRegex(TrustError, "prepared"):
            transport({"records": [{"customer": "raw"}]})
        with self.assertRaises(TrustError):
            TrustWorkspace(self.brain, transport).request("ai", [{"customer": "raw", "company": "A"}])
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM trust_requests")[0], 0)
