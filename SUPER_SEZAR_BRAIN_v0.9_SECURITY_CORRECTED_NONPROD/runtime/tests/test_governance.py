"""D13 governance end-to-end policy, approval, execution and audit tests."""
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from rc3.independent.governance import Governance
from rc3.independent.store import Brain
from rc3.independent.__main__ import invoke


class GovernanceCompletionTests(unittest.TestCase):
    principals = {
        "operator": "operator",
        "reviewer": "reviewer",
        "auditor_a": "auditor",
        "auditor_b": "auditor",
        "auditor_c": "auditor",
    }

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        os.chmod(self.temp.name, 0o700)
        self.brain = Brain(self.temp.name, self.principals, initialize=True, company="ACME")
        self.governance = Governance(self.brain)

    def tearDown(self):
        self.brain.db.close()
        self.temp.cleanup()

    def policy(self, operation="ingest", *, version="v1", permissions=None,
               approvals=1, required_roles=None, approver_roles=None, policy_id=None, require_mfa=False,
               expires_at=None, eligibility=None):
        identifier = policy_id or "policy-" + operation
        body = {
            "required_roles": required_roles or ["operator"],
            "required_permissions": permissions or [],
            "approval_count": approvals,
            "approver_roles": approver_roles or ["reviewer"],
            "require_mfa": require_mfa,
            "require_license": False,
            "max_age_seconds": 3600, "eligibility": eligibility or {},
        }
        self.governance.policy_create("auditor_a", identifier, version, operation, body,
                                      reason="D13 test policy", expires_at=expires_at)
        self.governance.policy_submit("auditor_a", identifier, version)
        self.governance.policy_approve("auditor_b", identifier, version,
                                       decision="approve", reason="independent approval")
        return identifier, version

    def ingest_input(self):
        row = {"company": "ACME", "product": "SKU-1", "day": "2026-12-10", "units": "12"}
        return {
            "kind": "demand_actual",
            "source": "governance-test",
            "rows": [row],
            "mapping": {key: key for key in row},
            "as_of": "2026-12-14",
        }

    def request(self, input_data=None):
        return self.governance.request("operator", "ingest", input_data or self.ingest_input())

    def test_policy_requires_independent_four_eyes_before_activation(self):
        body = {"required_roles": ["operator"], "required_permissions": [], "approval_count": 1,
                "approver_roles": ["reviewer"], "require_mfa": False,
                "require_license": False, "max_age_seconds": 3600, "eligibility": {}}
        self.governance.policy_create("auditor_a", "p", "v1", "ingest", body, reason="create")
        self.governance.policy_submit("auditor_a", "p", "v1")
        with self.assertRaises(PermissionError):
            self.governance.policy_approve("auditor_a", "p", "v1", reason="self")
        self.assertEqual(self.governance.policy_read("auditor_a", "p")["policies"][0]["status"],
                         "PENDING_APPROVAL")
        self.governance.policy_approve("auditor_b", "p", "v1", reason="separate reviewer")
        self.assertEqual(self.governance.policy_read("auditor_a", "p")["policies"][0]["status"], "ACTIVE")

    def test_missing_policy_fails_closed_and_logs_denial(self):
        with self.assertRaises(PermissionError):
            self.request()
        self.governance.record_denial("operator", "ingest", self.ingest_input(), "PermissionError")
        self.assertTrue(self.governance.verify_audit()["verified"])
        self.assertEqual(self.brain.db.one(
            "SELECT state FROM governance_authorization_events WHERE entity_type='AUTHORIZATION' ORDER BY sequence DESC"
        )["state"], "DENIED")

    def test_end_to_end_request_four_eyes_execution_and_receipt(self):
        self.policy()
        request = self.request()
        self.assertEqual(request["status"], "PENDING_APPROVAL")
        with self.assertRaises(PermissionError):
            self.governance.approve("operator", request["request_id"], "self approval")
        approved = self.governance.approve("reviewer", request["request_id"], "reviewed evidence")
        self.assertEqual(approved["status"], "APPROVED")
        executed = self.governance.execute(
            "operator", request["request_id"],
            lambda op, payload: invoke(self.brain, "operator", op, payload, _governed=True))
        self.assertEqual(executed["status"], "EXECUTED")
        self.assertTrue(executed["execution_receipt"])
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM evidence")[0], 1)
        self.assertTrue(self.governance.verify_audit()["verified"])

    def test_direct_cli_dispatch_cannot_bypass_governance(self):
        with self.assertRaises(PermissionError):
            invoke(self.brain, "operator", "ingest", self.ingest_input())
        with self.assertRaises(PermissionError):
            invoke(self.brain, "auditor_a", "workflow_step", {})
        self.assertFalse(Governance.protected("market_position"))
        self.assertFalse(Governance.protected("health"))

    def test_ingestion_mapping_metadata_is_not_a_company_scope_claim(self):
        self.policy(approvals=0)
        payload = self.ingest_input()
        request = self.governance.request("operator", "ingest", payload)
        self.assertEqual(request["status"], "VALIDATED")

        foreign = self.ingest_input()
        foreign["rows"][0]["company"] = "OTHER"
        with self.assertRaisesRegex(PermissionError, "company scope mismatch"):
            self.governance.request("operator", "ingest", foreign)

    def test_client_role_or_company_claim_cannot_escalate_identity(self):
        self.policy(required_roles=["auditor"])
        payload = {**self.ingest_input(), "role": "auditor"}
        with self.assertRaises(PermissionError):
            self.governance.request("operator", "ingest", payload)
        with self.assertRaises(PermissionError):
            self.governance.request("operator", "ingest", {**self.ingest_input(), "company": "OTHER"})

    def test_policy_change_invalidates_pending_approval(self):
        self.policy(version="v1")
        request = self.request()
        body = {"required_roles": ["operator"], "required_permissions": [], "approval_count": 1,
                "approver_roles": ["reviewer"], "require_mfa": False,
                "require_license": False, "max_age_seconds": 3600, "eligibility": {}}
        self.governance.policy_create("auditor_a", "policy-ingest", "v2", "ingest", body,
                                      reason="new policy")
        self.governance.policy_submit("auditor_a", "policy-ingest", "v2")
        self.governance.policy_approve("auditor_b", "policy-ingest", "v2", reason="activate v2")
        with self.assertRaises(PermissionError):
            self.governance.approve("reviewer", request["request_id"], "old policy approval")

    def test_policy_id_cannot_be_repurposed_for_another_operation(self):
        self.policy()
        body = {"required_roles": ["operator"], "required_permissions": [], "approval_count": 0,
                "approver_roles": ["reviewer"], "require_mfa": False, "require_license": False,
                "max_age_seconds": 3600, "eligibility": {}}
        with self.assertRaises(ValueError):
            self.governance.policy_create("auditor_a", "policy-ingest", "v2", "learning", body,
                                          reason="operation change is forbidden")

    def test_policy_version_cannot_be_mutated(self):
        self.policy()
        with self.assertRaises(Exception):
            with self.brain.db.transaction() as conn:
                conn.execute("UPDATE governance_policies SET body='{}' WHERE policy_id='policy-ingest'")
        self.assertTrue(self.governance.verify_audit()["verified"])

    def test_revoked_permission_grant_blocks_execution(self):
        self.policy(permissions=["evidence.write"], approvals=0)
        grant = self.governance.grant("auditor_a", "operator", "evidence.write", reason="temporary")
        with self.assertRaises(PermissionError):
            self.governance.grant_approve("auditor_a", grant["grant_id"], "self approval")
        self.governance.grant_approve("auditor_b", grant["grant_id"], "independent grant approval")
        request = self.request()
        self.governance.grant_revoke("auditor_b", grant["grant_id"], "withdrawn")
        with self.assertRaises(PermissionError):
            self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True})

    def test_request_owner_cancellation_and_auditor_revocation_report_exact_state(self):
        self.policy(approvals=0)
        owner_request = self.request()
        cancelled = self.governance.revoke(
            "operator", owner_request["request_id"], "request owner cancelled before execution"
        )
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.assertEqual(
            self.governance._latest_state(
                self.brain.db.connection, "REQUEST", owner_request["request_id"]
            ),
            "CANCELLED",
        )

        auditor_request = self.request()
        revoked = self.governance.revoke(
            "auditor_a", auditor_request["request_id"], "auditor revoked pending request"
        )
        self.assertEqual(revoked["status"], "REVOKED")
        self.assertEqual(
            self.governance._latest_state(
                self.brain.db.connection, "REQUEST", auditor_request["request_id"]
            ),
            "REVOKED",
        )

    def test_expired_request_is_marked_and_not_executed(self):
        self.policy(approvals=0)
        request = self.request()
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        with patch("rc3.independent.governance._now", return_value=future):
            result = self.governance.execute("operator", request["request_id"],
                                              lambda op, payload: {"ok": True})
        self.assertEqual(result["status"], "EXPIRED")

    def test_multiple_approvers_must_be_distinct_and_complete_the_policy_count(self):
        self.policy(approvals=2, approver_roles=["reviewer", "auditor"])
        request = self.request()
        first = self.governance.approve("reviewer", request["request_id"], "first review")
        self.assertEqual(first["status"], "PENDING_APPROVAL")
        with self.assertRaises(PermissionError):
            self.governance.approve("reviewer", request["request_id"], "duplicate reviewer")
        second = self.governance.approve("auditor_c", request["request_id"], "second independent review")
        self.assertEqual(second["status"], "APPROVED")
        result = self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True})
        self.assertEqual(result["status"], "EXECUTED")

    def test_approver_must_hold_the_same_company_operation_grant(self):
        self.policy(permissions=["evidence.write"], approvals=1)
        operator_grant = self.governance.grant("auditor_a", "operator", "evidence.write",
                                               reason="operator permission")
        self.governance.grant_approve("auditor_b", operator_grant["grant_id"], "activate operator grant")
        request = self.request()
        with self.assertRaises(PermissionError):
            self.governance.approve("reviewer", request["request_id"], "review without scoped grant")
        reviewer_grant = self.governance.grant("auditor_a", "reviewer", "evidence.write",
                                               reason="reviewer permission")
        self.governance.grant_approve("auditor_c", reviewer_grant["grant_id"], "activate reviewer grant")
        self.governance.approve("reviewer", request["request_id"], "review with scoped grant")
        result = self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True})
        self.assertEqual(result["status"], "EXECUTED")

    def test_expired_permission_grant_is_not_authority(self):
        self.policy(permissions=["evidence.write"], approvals=0)
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=30)).replace(microsecond=0)
        grant = self.governance.grant("auditor_a", "operator", "evidence.write",
                                      expires_at=expiry.isoformat().replace("+00:00", "Z"),
                                      reason="short-lived")
        self.governance.grant_approve("auditor_b", grant["grant_id"], "independent approval")
        future = expiry + timedelta(seconds=5)
        with patch("rc3.independent.governance._now", return_value=future):
            with self.assertRaises(PermissionError):
                self.request()

    def test_mfa_is_rechecked_for_request_approval_and_execution(self):
        self.brain.require_mfa = True
        self.policy(require_mfa=True)
        with self.assertRaises(PermissionError):
            self.governance.request("operator", "ingest", self.ingest_input(), mfa_verified=False)
        request = self.governance.request("operator", "ingest", self.ingest_input(), mfa_verified=True)
        with self.assertRaises(PermissionError):
            self.governance.approve("reviewer", request["request_id"], "review", mfa_verified=False)
        self.governance.approve("reviewer", request["request_id"], "review", mfa_verified=True)
        with self.assertRaises(PermissionError):
            self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True},
                                    mfa_verified=False)
        result = self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True},
                                          mfa_verified=True)
        self.assertEqual(result["status"], "EXECUTED")

    def test_expired_policy_is_not_active_authority(self):
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=30)).replace(microsecond=0)
        identifier = "policy-ingest"
        body = {"required_roles": ["operator"], "required_permissions": [], "approval_count": 0,
                "approver_roles": ["reviewer"], "require_mfa": False, "require_license": False,
                "max_age_seconds": 3600, "eligibility": {}}
        self.governance.policy_create("auditor_a", identifier, "v1", "ingest", body,
                                      reason="short-lived", expires_at=expiry.isoformat().replace("+00:00", "Z"))
        self.governance.policy_submit("auditor_a", identifier, "v1")
        self.governance.policy_approve("auditor_b", identifier, "v1", reason="activate")
        with patch("rc3.independent.governance._now", return_value=expiry + timedelta(seconds=1)):
            self.assertEqual(self.governance.policy_read("auditor_a", identifier)["policies"][0]["status"], "EXPIRED")
            with self.assertRaises(PermissionError):
                self.request()

    def test_policy_resource_and_input_eligibility_are_enforced(self):
        self.policy(approvals=0, eligibility={"input_equals": {"source": "approved-source"}})
        with self.assertRaises(PermissionError):
            self.request()
        approved_input = self.ingest_input()
        approved_input["source"] = "approved-source"
        request = self.request(approved_input)
        self.assertEqual(request["status"], "VALIDATED")

    def test_policy_revocation_removes_execution_authority(self):
        policy_id, version = self.policy(approvals=0)
        self.governance.policy_revoke("auditor_a", policy_id, version, "withdraw policy")
        with self.assertRaises(PermissionError):
            self.request()

    def test_database_binding_rejects_second_company(self):
        with self.assertRaises(PermissionError):
            Brain(self.temp.name, self.principals, company="OTHER")

    def test_replay_of_execution_receipt_is_rejected(self):
        self.policy(approvals=0)
        request = self.request()
        self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True})
        with self.assertRaises(PermissionError):
            self.governance.execute("operator", request["request_id"], lambda op, payload: {"ok": True})
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM governance_execution_receipts")[0], 1)

    def test_audit_chain_and_immutable_events(self):
        self.policy()
        request = self.request()
        self.governance.approve("reviewer", request["request_id"], "approve")
        audit = self.governance.audit_read("auditor_a")
        self.assertTrue(audit["integrity"]["verified"])
        with self.assertRaises(Exception):
            with self.brain.db.transaction() as conn:
                conn.execute("UPDATE governance_authorization_events SET state='TAMPERED' WHERE sequence=1")

    def test_unbound_deployment_has_no_governance_scope(self):
        other = tempfile.TemporaryDirectory()
        os.chmod(other.name, 0o700)
        try:
            brain = Brain(other.name, self.principals, initialize=True, company=None)
            try:
                with self.assertRaises(PermissionError):
                    Governance(brain).authorize("operator", "ingest", self.ingest_input())
            finally:
                brain.db.close()
        finally:
            other.cleanup()

    def test_nested_transactions_rollback_inner_work_only(self):
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO governance_authorization_events(company,entity_type,entity_id,state,actor,details,previous_hash,event_hash,created_at)"
                         " VALUES ('ACME','TEST','outer','OK','auditor_a','{}',?,?,'2026-12-14T00:00:00Z')",
                         ("0" * 64, "a" * 64))
            try:
                with self.brain.db.transaction() as nested:
                    nested.execute("INSERT INTO governance_authorization_events(company,entity_type,entity_id,state,actor,details,previous_hash,event_hash,created_at)"
                                   " VALUES ('ACME','TEST','inner','OK','auditor_a','{}',?,?,'2026-12-14T00:00:00Z')",
                                   ("a" * 64, "b" * 64))
                    raise RuntimeError("rollback savepoint")
            except RuntimeError:
                pass
        self.assertEqual(self.brain.db.one("SELECT COUNT(*) FROM governance_authorization_events WHERE entity_type='TEST'")[0], 1)


if __name__ == "__main__":
    unittest.main()
