"""Signed representative feeds and strict outcome-admission regression."""
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from rc3.independent.authority import ingest_signed
from rc3.independent.data import stable
from rc3.independent.operations import Cases
from rc3.independent.store import Brain


class IndependentV5(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)
        self.roles = {"owner": "operator", "review": "reviewer", "audit": "auditor"}
        self.brain = Brain(self.path, self.roles, initialize=True, company="A")
        self.addCleanup(self.brain.db.close)
        self.signer = Ed25519PrivateKey.generate()
        public = self.signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        self.write("erp_public.pem", public)
        self.configuration = {"erp": {"company": "A", "public_key_file": "erp_public.pem",
            "public_key_sha256": sha256(public).hexdigest(), "kinds": ["credit", "credit_outcome"]}}
        self.write("evidence_issuers.json", stable(self.configuration).encode())

    def write(self, name, body):
        path = self.path / name
        path.write_bytes(body)
        path.chmod(0o600)

    def request(self, kind, content, mapping, **changes):
        now = datetime.now(timezone.utc)
        manifest = {"contract": "brain.evidence-export/v1", "issuer": "erp", "company": "A",
                    "kind": kind, "as_of": "2026-12-12", "mapping": mapping,
                    "valid_from": (now-timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                    "expires_at": (now+timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
                    "content_sha256": sha256(content.encode()).hexdigest(), **changes}
        return {"manifest": manifest, "content": content,
                "signature": b64encode(self.signer.sign(stable(manifest).encode())).decode()}

    def credit_request(self):
        content = "Company,Client,Date,Currency,Balance,PastDue,Limit\nA,P,2026-12-01,IQD,100,15,200\nA,Q,2026-12-01,IQD,100,2,200\n"
        mapping = dict(company="Company", customer="Client", day="Date", currency="Currency",
                       balance="Balance", overdue="PastDue", credit_limit="Limit")
        return self.request("credit", content, mapping)

    def strict(self):
        self.brain.db.close()
        self.brain = Brain(self.path, self.roles, company="A", require_closed_case=True,
                           require_signed_evidence=True)
        self.addCleanup(self.brain.db.close)

    def test_approved_issuer_rejects_altered_out_of_scope_and_expired_batches(self):
        original = self.credit_request()
        with self.assertRaises(PermissionError):
            ingest_signed(self.brain, "owner", **{**original, "content": original["content"].replace(",15,", ",19,")})
        with self.assertRaises(PermissionError):
            ingest_signed(self.brain, "owner", **{**original, "manifest": {**original["manifest"],
                                                                           "as_of": "2026-12-13"}})
        with self.assertRaises(PermissionError):
            ingest_signed(self.brain, "owner", **self.request(
                "credit", original["content"], original["manifest"]["mapping"], company="B"))
        with self.assertRaises(PermissionError):
            ingest_signed(self.brain, "owner", **self.request("credit", original["content"],
                               original["manifest"]["mapping"], expires_at="2000-01-01T00:00:00Z"))
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM signed_exports")[0], 0)
        one = ingest_signed(self.brain, "owner", **original)
        count = self.brain.db.one("SELECT COUNT(*) FROM journal")[0]
        with self.assertRaisesRegex(PermissionError, "replay"):
            ingest_signed(self.brain, "owner", **original)
        self.assertEqual(count, self.brain.db.one("SELECT COUNT(*) FROM journal")[0])

    def test_signed_case_outcomes_control_learning_and_revocation_keeps_replay(self):
        manual = {"company": "A", "customer": "P", "day": "2026-12-01", "currency": "IQD", "balance": "100",
                  "overdue": "15", "credit_limit": "200"}
        legacy = self.brain.ingest("owner", "credit", "manual", [manual], {key:key for key in manual},
                                   "2026-12-12")["records"][0]["id"]
        outcome = {"company": "A", "customer": "P", "day": "2026-12-10", "currency": "IQD",
                   "expected": "10", "actual": "12"}
        untrusted_outcome = self.brain.ingest("owner", "credit_outcome", "manual", [outcome],
                             {key:key for key in outcome}, "2026-12-12")["records"][0]["id"]
        self.strict()
        with self.assertRaises(PermissionError):
            self.brain.recommend("owner", legacy, "credit")
        with self.assertRaises(PermissionError):
            self.brain.ingest("owner", "credit", "manual", [manual], {key:key for key in manual}, "2026-12-12")
        signed = ingest_signed(self.brain, "owner", **self.credit_request())
        primary, control = (row["id"] for row in signed["records"])
        before = self.brain.recommend("owner", primary, "credit")
        self.assertEqual(before["trace"]["evidence"]["signed_export"], signed["signed_export"])
        cases = Cases(self.brain)
        case = cases.create("owner", before["decision_id"], "owner", "Finance", "2026-12-11", "MAXIMUM", "10")["case_id"]
        cases.change("review", case, "approve", None)
        with self.assertRaises(PermissionError):
            cases.change("owner", case, "measure", untrusted_outcome)
        columns = list(outcome)
        content = ",".join(columns) + "\n" + ",".join(outcome.values()) + "\n"
        result = ingest_signed(self.brain, "owner", **self.request("credit_outcome", content, {key:key for key in columns}))
        approved = result["records"][0]["id"]
        cases.change("owner", case, "measure", approved)
        cases.change("review", case, "close", None)
        proposal = self.brain.propose("owner", before["decision_id"], approved, {"overdue_percent_limit": "10"},
                   [{"evidence_id": primary, "candidate": "REVIEW_CREDIT"},
                    {"evidence_id": control, "candidate": "NO_ESCALATION"}], case)
        for action in ("review", "approve", "publish"):
            self.brain.change("review", proposal, action)
        self.write("evidence_issuers.json", b"{}")
        with self.assertRaises(PermissionError):
            self.brain.change("review", proposal, "adopt")
        self.assertEqual(before["trace"], self.brain.replay("audit", before["decision_id"]))
        self.write("evidence_issuers.json", stable(self.configuration).encode())
        self.assertEqual(self.brain.change("review", proposal, "adopt")["state"], "ADOPTED")
        self.assertEqual(self.brain.recommend("owner", primary, "credit")["trace"]["recommended"], "REVIEW_CREDIT")
        self.brain.change("review", proposal, "rollback")
        self.assertEqual(self.brain.recommend("owner", primary, "credit")["checksum"], before["checksum"])
