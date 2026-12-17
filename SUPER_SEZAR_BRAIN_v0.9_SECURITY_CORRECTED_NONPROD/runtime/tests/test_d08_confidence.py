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
            conn.execute("INSERT INTO decisions VALUES (?,?,?)",(decision_id,stable(trace),digest))
        self.assertEqual(brain.replay("aud",decision_id),trace)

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
