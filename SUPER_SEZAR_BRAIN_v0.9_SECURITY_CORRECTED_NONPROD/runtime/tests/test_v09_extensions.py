"""Direct acceptance for scoped v0.9 additions."""
from base64 import b64encode
from datetime import datetime, timezone, timedelta
import json
import sqlite3
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from rc3.independent.data import stable
from rc3.independent.measurement import collect
import test_general_management_lifecycle as fixtures


class Extensions(unittest.TestCase):
    def test_audit_checkpoint_signed_prefix_invalid_signature_and_truncation(self):
        case=fixtures.ManagementAcceptance()
        try:
            case.setUp()
            case.analysis("audited-pricing")
            checkpoint=case.call("auditor","audit_checkpoint")["checkpoint"]
            self.assertGreaterEqual(checkpoint["count"],2)
            key=Ed25519PrivateKey.generate()
            from hashlib import sha256
            raw = key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
            case.write(case.data / "audit_witnesses.json", {sha256(raw).hexdigest(): {
                "status":"ACTIVE", "valid_from":"2000-01-01T00:00:00Z",
                "expires_at":"2100-01-01T00:00:00Z"}})
            payload={"anchor":checkpoint,"signature":b64encode(key.sign(stable(checkpoint).encode())).decode(),
                     "trusted_public_key":b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()}
            case.call("auditor","audit_checkpoint",{**payload,"signature":b64encode(bytes(64)).decode()},
                      error="PermissionError")
            case.analysis("after-checkpoint")
            reply=case.call("auditor","audit_checkpoint",payload)
            self.assertEqual(reply["verification"],"SIGNED_PREFIX")
            self.assertGreater(reply["checkpoint"]["count"],checkpoint["count"])
            with sqlite3.connect(case.data/"brain.sqlite") as db:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("DELETE FROM audit_links")
                # Restore a valid but older prefix in isolated test storage.
                db.executescript("DROP TRIGGER journal_no_delete; DROP TRIGGER audit_link_no_delete;")
                db.execute("DELETE FROM audit_links WHERE sequence>=?",(checkpoint["sequence"],))
                db.execute("DELETE FROM journal WHERE sequence>=?",(checkpoint["sequence"],))
            self.assertEqual(case.call("auditor","audit_checkpoint")["verification"],"LOCAL_CHAIN_ONLY")
            case.call("auditor","audit_checkpoint",payload,error="ValueError")
            with sqlite3.connect(case.data/"brain.sqlite") as db:
                db.execute("DROP TRIGGER journal_no_change")
                db.execute("UPDATE journal SET details='{}' WHERE sequence=(SELECT MIN(sequence) FROM journal)")
            case.call("auditor","audit_checkpoint",error="ValueError")
            case.call("owner","audit_checkpoint",error="ValueError")
        finally:
            case.doCleanups()

    def test_policy_candidate_detection_replay_escalation_and_review(self):
        case=fixtures.ManagementAcceptance()
        try:
            case.setUp()
            policy={"thresholds":{"IQD":"10"},"escalation":2}
            case.call("owner","detection_configure",policy,error="PermissionError")
            case.call("approver","detection_configure",policy)
            case.call("approver","detection_configure",policy,error="PermissionError")
            with sqlite3.connect(case.data/"brain.sqlite") as db:
                failed = db.execute(
                    "SELECT details FROM governance_authorization_events "
                    "WHERE state='EXECUTION_FAILED' ORDER BY sequence DESC LIMIT 1"
                ).fetchone()
            self.assertEqual(json.loads(failed[0])["error_type"], "ValueError")
            obs,old=case.analysis("sales-a")
            first=case.call("auditor","detection_step")
            candidate,=first["candidate_ids"]
            self.assertEqual(case.call("auditor","detection_step")["state"],"IDLE")
            replay=case.call("owner","performance_analyze",{"company":"ACME","evidence_ids":[obs["id"]],"dimensions":["site"]})
            self.assertEqual(replay["version"],old["version"])
            self.assertEqual(case.call("auditor","detection_step")["state"],"IDLE")
            case.analysis("sales-b",revenue=80)
            self.assertEqual(case.call("auditor","detection_step")["candidate_ids"],[candidate])
            row,=case.call("auditor","detection_list")["items"]
            self.assertEqual((row["revision"],row["advice"]["severity"]),(2,"high"))
            command={"candidate_id":candidate,"expected_revision":2,"action":"confirm","owner":"owner","subject":"sales-b"}
            case.call("owner","detection_review",command,error="PermissionError")
            case.call("approver","detection_review",{**command,"expected_revision":1},error="ValueError")
            issue=case.call("approver","detection_review",command)
            record=case.call("auditor","management_read",{"issue_id":issue["issue_id"]})
            self.assertEqual((record["issue"]["stage"],record["issue"]["decision_id"]),("OPEN",None))
            self.assertEqual(case.call("auditor","operations_status")["state_counts"]["issue_candidates"],{"CONFIRMED":1})
            case.call("owner","operations_status",error="PermissionError")
        finally:
            case.doCleanups()

    def test_signed_execution_to_measured_branch_outcome(self):
        case=fixtures.ManagementAcceptance()
        try:
            case.setUp()
            result=case.complete("branch-west",portfolio=True,entity_type="branch")
            outcomes=[artifact["body"] for artifact in result["outcomes"]] if "outcomes" in result else [
                item["body"] for item in result["artifacts"] if item["kind"]=="OutcomeMeasurement/v1"]
            self.assertEqual(outcomes[0]["measurement"]["entity_type"],"branch")
            self.assertEqual(outcomes[0]["data_sufficiency"],"ALL_REQUIRED_DAYS_OBSERVED")
        finally:
            case.doCleanups()

    def test_period_aggregation_missing_period_and_currency_rejection(self):
        case=fixtures.ManagementAcceptance()
        try:
            case.setUp()
            today=datetime.now(timezone.utc).date()
            previous=today-timedelta(days=1)
            plan={"subject":"B1","entity_type":"branch","metric":"profit","unit":"currency","currency":"IQD",
                  "aggregation":"sum","start":previous.isoformat(),"end":today.isoformat()}
            keys=[]
            for day,value in [(previous,"-8"),(today,"20")]:
                row=case.ingest("entity_observation",{"company":"ACME","entity_type":"branch","entity_id":"B1",
                     "metric":"profit","unit":"currency","currency":"IQD","day":day.isoformat(),
                     "observed_at":day.isoformat()+"T00:00:00Z","observed_value":value})
                keys.append(row["id"])
            from rc3.independent.store import Brain
            brain=Brain(case.data,{"owner":"operator"},company="ACME")
            self.addCleanup(brain.db.close)
            with brain.db.transaction() as conn:
                value,rows=collect(brain,conn,plan,keys,"ACME",previous.isoformat()+"T00:00:00Z")
                self.assertEqual(str(value),"12")
                self.assertEqual(len(rows),2)
                with self.assertRaisesRegex(ValueError,"incomplete"):
                    collect(brain,conn,plan,keys[:1],"ACME",previous.isoformat()+"T00:00:00Z")
                with self.assertRaisesRegex(ValueError,"currency"):
                    collect(brain,conn,{**plan,"currency":"USD"},keys,"ACME",previous.isoformat()+"T00:00:00Z")
            brain.db.close()
        finally:
            case.doCleanups()

    def test_multiperiod_capacity_dependencies_conflict_and_search_bound(self):
        case=fixtures.ManagementAcceptance()
        try:
            case.setUp()
            evidence,_=case.analysis("schedule-fixture")
            def initiative(value,priority,duration=1,requires=None,conflicts=None):
                return {"value":value,"priority":priority,"earliest":"p1","latest":"p3","duration":duration,
                        "resources":{"crew":1},"requires":requires or [],"conflicts":conflicts or [],
                        "evidence_ids":[evidence["id"]]}
            initiatives={"foundation":initiative(4,5),"launch":initiative(12,10,2,["foundation"]),
                         "other":initiative(13,8,2,conflicts=["launch"])}
            args={"company":"ACME","periods":["p1","p2","p3"],
                  "capacities":{p:{"crew":1} for p in ("p1","p2","p3")},"initiatives":initiatives}
            result=case.call("owner","schedule_evaluate",args)["result"]
            self.assertEqual(result["objective_value"],"17")
            self.assertEqual(result["status"],"OPTIMAL")
            self.assertNotIn("launch",result["schedule"])
            initiatives["other"]["value"]=11
            chosen=case.call("owner","schedule_evaluate",args)["result"]
            self.assertEqual(chosen["schedule"]["launch"],{"start":"p2","finish":"p3"})
            self.assertEqual(case.call("owner","schedule_evaluate",{**args,"node_budget":1})["result"]["status"],
                             "BOUNDED_FEASIBLE")
            initiatives["foundation"]["requires"]=["launch"]
            self.assertEqual(case.call("owner","schedule_evaluate",args)["result"]["status"],"DEPENDENCY_CYCLE")
        finally:
            case.doCleanups()
