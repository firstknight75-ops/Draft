from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.authority import ingest_signed
from rc3.independent.data import stable
from rc3.independent.quality import Quality, RUBRIC
from rc3.independent.store import Brain
from rc3.independent.workflow import DecisionWorkflow


class WorkflowEligibility(TestCase):
    principals = {"op": "operator", "rev": "reviewer", "aud": "auditor"}

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.brain = Brain(self.directory, self.principals, initialize=True, company="ACME")
        self.addCleanup(self.brain.db.close)
        self.workflow = DecisionWorkflow(self.brain)

    def ingest(self, quantity, product="P", source="manual", *, signed=False):
        row = {"company": "ACME", "product": product, "day": "2026-12-11", "on_hand": quantity,
               "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}
        mapping = {key: key for key in row}
        if not signed:
            return self.brain.ingest("op", "inventory", source, [row], mapping,
                                     "2026-12-12")["records"][0]
        key = Ed25519PrivateKey.generate()
        pem = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        keyfile = self.directory / "erp.pem"
        keyfile.write_bytes(pem)
        keyfile.chmod(0o600)
        config = self.directory / "evidence_issuers.json"
        config.write_text(stable({"erp": {"company": "ACME", "kinds": ["inventory"],
                                         "public_key_file": keyfile.name,
                                         "public_key_sha256": sha256(pem).hexdigest()}}))
        config.chmod(0o600)
        content = ",".join(row) + "\n" + ",".join(row.values()) + "\n"
        now = datetime.now(timezone.utc)
        manifest = {"contract": "brain.evidence-export/v1", "issuer": "erp", "company": "ACME",
                    "as_of": "2026-12-12", "kind": "inventory", "mapping": mapping,
                    "content_sha256": sha256(content.encode()).hexdigest(),
                    "valid_from": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                    "expires_at": (now + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")}
        signature = b64encode(key.sign(stable(manifest).encode())).decode()
        return ingest_signed(self.brain, "op", manifest, signature, content)["records"][0]

    def draft(self, workflow, key, evidence):
        return workflow.apply("op", key + "-draft", key, 0, "draft",
                              {"kind": "inventory", "evidence_id": evidence})

    def state(self):
        with self.brain.db.transaction() as conn:
            return {
                table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1")]
                for table in ("decision_workflows", "decision_workflow_events", "decisions",
                              "decision_quality_reviews", "intelligence_snapshots")
            }

    def test_strict_workflow_draft_rejects_unsigned_source(self):
        unsigned = self.ingest("2")["id"]
        unrelated = self.ingest("4", "UNRELATED", signed=True)["id"]
        strict = Brain(self.directory, self.principals, company="ACME", require_signed_evidence=True)
        self.addCleanup(strict.db.close)
        before = self.state(), checkpoint(strict, "aud")
        with self.assertRaisesRegex(PermissionError, "approved signed evidence"):
            self.draft(DecisionWorkflow(strict), "blocked", unsigned)
        self.assertEqual((self.state(), checkpoint(strict, "aud")), before)
        self.assertEqual(self.draft(DecisionWorkflow(strict), "unrelated", unrelated)["state"], "DRAFT")

    def test_quality_review_blocks_conflicted_decision(self):
        original = self.ingest("2")["id"]
        unrelated = self.ingest("4", "UNRELATED")["id"]
        for key, evidence in (("affected", original), ("unrelated", unrelated)):
            self.draft(self.workflow, key, evidence)
            self.workflow.apply("op", key + "-evaluate", key, 1, "evaluate")
            self.workflow.apply("op", key + "-recommend", key, 2, "recommend")
        self.ingest("3", source="challenger")
        quality = Quality(self.brain)
        ratings = dict.fromkeys(RUBRIC, "ADEQUATE")
        before = self.state(), checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "depends on ineligible evidence"):
            quality.review("rev", "affected", ratings, "fixture review")
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), before)
        self.assertIsNone(quality.report("aud", "affected")["quality_at_decision"])
        review = quality.review("rev", "unrelated", ratings, "fixture review")
        self.assertEqual(quality.report("aud", "unrelated")["quality_at_decision"], review)
