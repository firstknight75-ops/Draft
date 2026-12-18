import unittest
from pathlib import Path
import tempfile

from rc3.independent.confidence import assess_record
from rc3.independent.data import TYPES
from rc3.independent.__main__ import invoke
from rc3.independent.store import Brain


class ConfidenceAssessmentTests(unittest.TestCase):
    def record(self, *, signed=False, as_of="2026-12-15", day="2026-12-14", issues=None, status="VALIDATED"):
        data = {field: "1" for field in TYPES["inventory"]}
        data.update(company="ACME", day=day)
        return {"id":"evidence-1", "data":data, "issues":issues or {}, "as_of":as_of,
                "status":status, "signed_export":"receipt" if signed else None}

    def test_unsigned_complete_evidence_is_limited_not_high_confidence(self):
        result=assess_record(self.record(), "inventory")
        self.assertEqual(result["level"], "LIMITED")
        self.assertIsNone(result["probability"])
        self.assertIn("SOURCE_AUTHORITY_NOT_AUTHENTICATED", result["reasons"])

    def test_signed_complete_fresh_evidence_is_supported_not_truth_guaranteed(self):
        result=assess_record(self.record(signed=True), "inventory")
        self.assertEqual(result["level"], "SUPPORTED")
        self.assertIsNone(result["probability"])
        self.assertTrue(any("not the truth" in item for item in result["limitations"]))

    def test_missing_invalid_and_stale_fields_reduce_assessment(self):
        missing=self.record()
        missing["data"].pop("lead_time_days")
        result=assess_record(missing, "inventory")
        self.assertEqual(result["level"], "INSUFFICIENT")
        self.assertEqual(result["missing_fields"], ["lead_time_days"])
        self.assertEqual(assess_record(self.record(issues={"on_hand":"INVALID"}), "inventory")["level"], "INSUFFICIENT")
        stale=assess_record(self.record(day="2026-10-01"), "inventory")
        self.assertEqual(stale["level"], "INSUFFICIENT")
        self.assertEqual(stale["freshness"], "STALE")

    def test_ineligible_and_revoked_evidence_are_insufficient(self):
        self.assertEqual(assess_record(self.record(signed=True), "inventory",
                         eligibility_status="CONFLICTED")["level"], "INSUFFICIENT")
        self.assertEqual(assess_record(self.record(signed=True), "inventory",
                         authority_status="UNAUTHORIZED")["level"], "INSUFFICIENT")

    def test_unknown_freshness_and_unvalidated_status_are_insufficient(self):
        record=self.record(signed=True)
        record.pop("as_of")
        result=assess_record(record, "inventory")
        self.assertEqual(result["freshness"], "UNKNOWN")
        self.assertEqual(result["level"], "INSUFFICIENT")
        unvalidated=assess_record(self.record(signed=True, status="INSUFFICIENT"), "inventory")
        self.assertEqual(unvalidated["level"], "INSUFFICIENT")

    def test_pre_d08_decision_replay_preserves_original_checksum(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        brain=Brain(Path(temp.name), {"op":"operator","aud":"auditor"},
                    initialize=True, company="ACME")
        self.addCleanup(brain.db.close)
        row={"company":"ACME","product":"SKU","day":"2026-12-14","on_hand":"10",
             "average_daily_demand":"2","demand_sd_daily":"1","lead_time_days":"3"}
        evidence=brain.ingest("op","inventory","fixture",[row],{key:key for key in row},
                              "2026-12-15")["records"][0]["id"]
        trace=brain._current_trace(brain.db.connection, evidence, "inventory")
        trace.pop("confidence_assessment")
        from rc3.independent.data import fingerprint, stable
        from uuid import uuid4
        decision_id=str(uuid4())
        digest=fingerprint(trace)
        with brain.db.transaction() as conn:
            conn.execute("INSERT INTO decisions VALUES (?,?,?)", (decision_id, stable(trace), digest))
            # A legacy-format trace is replayable only as an actual persisted
            # recommendation with its immutable checksum receipt in the journal.
            brain.event(conn, "op", "recommend", decision_id, {"checksum": digest})
        self.assertEqual(brain.replay("aud", decision_id), trace)

    def test_cli_assessment_enforces_scope_and_role(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        brain=Brain(Path(temp.name), {"op":"operator","rev":"reviewer","aud":"auditor","wrong":"ai_operator"},
                    initialize=True, company="ACME")
        self.addCleanup(brain.db.close)
        row={"company":"ACME","product":"SKU","day":"2026-12-14","on_hand":"10",
             "average_daily_demand":"2","demand_sd_daily":"1","lead_time_days":"3"}
        evidence=brain.ingest("op","inventory","fixture",[row],{key:key for key in row},
                              "2026-12-15")["records"][0]["id"]
        result=invoke(brain,"op","confidence_assess",{"evidence_ids":[evidence]},_governed=True)
        self.assertEqual(result["level"],"LIMITED")
        with self.assertRaises(PermissionError):
            invoke(brain,"wrong","confidence_assess",{"evidence_ids":[evidence]},_governed=True)
        with self.assertRaises(ValueError):
            invoke(brain,"op","confidence_assess",{"evidence_ids":["missing"]},_governed=True)

    def test_market_observation_optional_timestamps_are_not_required(self):
        from rc3.independent.data import OPTIONAL_FIELDS

        optional = OPTIONAL_FIELDS["market_observation"]
        data = {
            field: "1"
            for field in TYPES["market_observation"]
            if field not in optional
        }
        data.update(company="ACME", day="2026-12-14")

        record = {
            "id": "market-evidence-1",
            "data": data,
            "issues": {},
            "as_of": "2026-12-15",
            "status": "VALIDATED",
            "signed_export": "receipt",
        }

        result = assess_record(record, "market_observation")

        self.assertEqual(result["level"], "SUPPORTED")
        self.assertEqual(result["missing_fields"], [])
        self.assertFalse(optional.intersection(result["required_fields"]))

    def test_signed_evidence_requires_current_active_issuer_authority(self):
        from base64 import b64encode
        from datetime import datetime, timedelta, timezone
        from hashlib import sha256
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from rc3.independent.authority import ingest_signed
        from rc3.independent.confidence import Confidence
        from rc3.independent.data import stable

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)

        brain = Brain(
            path,
            {"op": "operator", "rev": "reviewer", "aud": "auditor"},
            initialize=True,
            company="ACME",
        )
        self.addCleanup(brain.db.close)

        signer = Ed25519PrivateKey.generate()
        public = signer.public_key().public_bytes(
            Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
        )
        (path / "issuer_public.pem").write_bytes(public)
        (path / "issuer_public.pem").chmod(0o600)

        issuer = {
            "company": "ACME",
            "public_key_file": "issuer_public.pem",
            "public_key_sha256": sha256(public).hexdigest(),
            "kinds": ["inventory"],
        }
        config_path = path / "evidence_issuers.json"
        config_path.write_bytes(stable({"test-issuer": issuer}).encode())
        config_path.chmod(0o600)

        content = (
            "company,product,day,on_hand,average_daily_demand,"
            "demand_sd_daily,lead_time_days\n"
            "ACME,SKU-1,2026-12-14,10,2,1,3\n"
        )
        now = datetime.now(timezone.utc)
        manifest = {
            "contract": "brain.evidence-export/v1",
            "issuer": "test-issuer",
            "company": "ACME",
            "kind": "inventory",
            "as_of": "2026-12-15",
            "mapping": {field: field for field in TYPES["inventory"]},
            "content_sha256": sha256(content.encode()).hexdigest(),
            "valid_from": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
            "expires_at": (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        }
        signature = b64encode(signer.sign(stable(manifest).encode())).decode()

        imported = ingest_signed(brain, "op", manifest, signature, content)
        evidence_id = imported["records"][0]["id"]

        confidence = Confidence(brain)

        active = confidence.assess("op", [evidence_id])
        self.assertEqual(active["level"], "SUPPORTED")
        self.assertEqual(active["evidence"][0]["source_authority"], "AUTHENTICATED")

        issuer["status"] = "REVOKED"
        config_path.write_bytes(stable({"test-issuer": issuer}).encode())
        config_path.chmod(0o600)

        revoked = confidence.assess("op", [evidence_id])
        self.assertEqual(revoked["level"], "INSUFFICIENT")
        self.assertEqual(revoked["evidence"][0]["source_authority"], "UNAUTHORIZED")
        self.assertIn(
            "SOURCE_AUTHORITY_NOT_AUTHENTICATED",
            revoked["evidence"][0]["reasons"],
        )

        config_path.write_bytes(stable({}).encode())
        config_path.chmod(0o600)

        removed = confidence.assess("op", [evidence_id])
        self.assertEqual(removed["level"], "INSUFFICIENT")
        self.assertEqual(removed["evidence"][0]["source_authority"], "UNAUTHORIZED")
        self.assertIn(
            "SOURCE_AUTHORITY_NOT_AUTHENTICATED",
            removed["evidence"][0]["reasons"],
        )

    def test_unknown_authority_status_fails_closed(self):
        result = assess_record(
            self.record(signed=True),
            "inventory",
            authority_status="UNKNOWN_AUTHORITY",
        )

        self.assertEqual(result["level"], "INSUFFICIENT")
        self.assertEqual(result["source_authority"], "UNKNOWN_AUTHORITY")
        self.assertIn(
            "UNKNOWN_SOURCE_AUTHORITY_STATUS",
            result["reasons"],
        )

    def test_non_string_authority_status_fails_closed(self):
        for authority_status in (["AUTHENTICATED"], {"status": "AUTHENTICATED"}, 123):
            with self.subTest(authority_status=authority_status):
                result = assess_record(
                    self.record(signed=True),
                    "inventory",
                    authority_status=authority_status,
                )
                self.assertEqual(result["level"], "INSUFFICIENT")
                self.assertIn(
                    "UNKNOWN_SOURCE_AUTHORITY_STATUS",
                    result["reasons"],
                )
