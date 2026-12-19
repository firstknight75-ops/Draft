"""Real NONPROD end-to-end controlled handoff into the consolidated Brain.

Chain under test: accept/normalize (ingress) -> canonical envelope -> mapping profile
-> company/period/source/provenance/integrity validation -> PREPARED artifact ->
official Brain CLI (``python -m rc3.independent``: token authentication, brain.cli/v1
contract, governance request, independent approval, governed execution through
``__main__.invoke``) -> actual Brain response -> lifecycle/idempotency recording.

Nothing is mocked: principals, tokens, policies, grants, approvals and the ingest
itself all run inside the real Brain runtime. Run with an interpreter that has the
Brain's pinned dependencies (jsonschema, cryptography). The Brain source floor
is SQLite >= 3.31.0 plus the JSON feature probe; SQLite >= 3.41 is an operational
recommendation based on the observed 3.40.1 schema-DDL failure, not a
source-enforced minimum (the pysqlite3 environment shim can satisfy the
operational recommendation).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import tempfile
import unittest

from ingress import IngressService, SourcePolicy
from ingress.handoff import (BrainCliClient, BrainCliError, BrainCliTimeout, HandoffError,
                             HandoffPreparer, HandoffSubmitter, JsonFileSubmissionRegistry,
                             MemorySubmissionRegistry, OwnerAuthorizationPolicy,
                             ensure_ingest_governance)
from ingress.handoff.provision import audit_events

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME = REPO_ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD" / "runtime"

COMPANY = "ACME"
AS_OF = "2026-01-31T23:59:00Z"
PERIOD = {"start": "2026-01-01", "end": "2026-01-31", "as_of": "2026-01-31"}

TOKENS = {
    "auditor1": "sezar-integration-auditor1-token-00000001",
    "auditor2": "sezar-integration-auditor2-token-00000002",
    "operator1": "sezar-integration-operator1-token-000003",
    "reviewer1": "sezar-integration-reviewer1-token-000004",
}
ROLES = {"auditor1": "auditor", "auditor2": "auditor",
         "operator1": "operator", "reviewer1": "reviewer"}

HEALTH = {"contract": "brain.cli/v1", "operation": "health"}


def sales_csv(day1="2026-01-15", day2="2026-01-16", units1="10", units2="7"):
    return ("company,product,day,metric,unit,units\n"
            f"ACME,P1,{day1},units_sold,each,{units1}\n"
            f"ACME,P2,{day2},units_sold,each,{units2}\n")


def accepted_envelope(text, *, batch):
    raw = text.encode("utf-8")
    service = IngressService({"erp-a": SourcePolicy("erp-a", frozenset({"csv", "excel"}),
                                                    frozenset({"1.0"}), ("company", "day"))})
    return service.accept(source_id="erp-a", batch_id=batch, source_type="csv",
                          schema_version="1.0", as_of_timestamp=AS_OF, raw=raw)


def owner_policy():
    return OwnerAuthorizationPolicy("owner-policy-v1", "erp-a", COMPANY, frozenset({"business_actual"}),
                                    "OWNER_APPROVED_UNSIGNED", "owner-config", "approval-ref-7",
                                    "2027-01-01T00:00:00Z")


class FlakyExecuteClient:
    """Performs the real CLI call, then reports a lost response exactly once."""

    def __init__(self, inner):
        self.inner = inner
        self.fired = False

    def call(self, actor, request, **options):
        body = self.inner.call(actor, request, **options)
        if request.get("operation") == "governance_execute" and not self.fired:
            self.fired = True
            raise BrainCliTimeout("simulated lost response after transmission",
                                  actor=actor, operation="governance_execute")
        return body


class ControlledHandoffEndToEndTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.directory = root / "brain"
        cls.directory.mkdir(mode=0o700)
        principals = {name: {"role": role, "company": COMPANY,
                             "token_sha256": hashlib.sha256(TOKENS[name].encode()).hexdigest()}
                      for name, role in ROLES.items()}
        config = cls.directory / "principals.json"
        config.write_text(json.dumps(principals), encoding="utf-8")
        config.chmod(0o600)
        deployment = cls.directory / "deployment.json"
        deployment.write_text(json.dumps({"company": COMPANY}), encoding="utf-8")
        deployment.chmod(0o600)
        cls.client = BrainCliClient(directory=cls.directory, runtime_path=RUNTIME, tokens=TOKENS)
        # Real CLI initialization (auditor token, --initialize).
        body = cls.client.call("auditor1", HEALTH, initialize=True)
        assert body["ok"] and body["result"]["mode"] == "NONPROD", body
        # Real governance provisioning through the same official entry point.
        cls.governance = ensure_ingest_governance(
            cls.client, policy_id="ingest-csv-governance", version="v1",
            author="auditor1", approver="auditor2",
            reason="NONPROD controlled ingress-to-brain handoff integration",
            grantees=["operator1", "reviewer1"])
        cls.preparer = HandoffPreparer(authorization_policies={("erp-a", COMPANY): owner_policy()})

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # ------------------------------------------------------------- fixtures

    def prepare(self, batch):
        envelope = accepted_envelope(sales_csv(), batch=batch)
        self.assertEqual(envelope["validation_status"], "ACCEPTED")
        artifact = self.preparer.prepare(envelope, requested_by="integration-ops",
                                         profile_name="sales_metric", company_id=COMPANY,
                                         business_period=PERIOD)
        self.assertEqual(artifact["handoff_status"], "PREPARED")
        return artifact

    def submitter(self, registry, *, approver="reviewer1", client=None):
        return HandoffSubmitter(client or self.client, requester="operator1",
                                approver=approver, reconciler="auditor1", registry=registry)

    def accept(self, batch, *, registry=None, approver="reviewer1", approval_reason="approve controlled handoff"):
        artifact = self.prepare(batch)
        registry = registry or MemorySubmissionRegistry()
        submitter = self.submitter(registry, approver=approver)
        first = submitter.submit(artifact)
        if first["handoff_status"] == "PREPARED" and first["awaiting_approval"]:
            first = submitter.submit(artifact, approval_reason=approval_reason)
        return artifact, registry, submitter, first

    # --------------------------------------------------------------- tests

    def test_01_end_to_end_controlled_handoff_is_accepted_by_real_brain(self):
        artifact, _registry, submitter, outcome = self.accept("e2e-batch-001")

        # Ingress/mapping provenance carried into the prepared request.
        self.assertEqual(artifact["company_id"], COMPANY)
        self.assertEqual(artifact["target_evidence_type"], "business_actual")
        self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", artifact["raw_sha256"]))
        self.assertTrue(artifact["lineage"])
        self.assertEqual(artifact["authorization_context"]["brain_governance_status"], "NOT_REQUESTED")

        # Actual Brain response captured through the official CLI.
        self.assertEqual(outcome["handoff_status"], "ACCEPTED")
        self.assertFalse(outcome["deduplicated"])
        self.assertIsNone(outcome["brain_error"])
        response = outcome["brain_response"]
        self.assertEqual(response["contract"], "brain.cli/v1")
        self.assertTrue(response["ok"])
        execution = response["result"]
        self.assertEqual(execution["status"], "EXECUTED")
        self.assertEqual(execution["request_id"], outcome["request_id"])
        self.assertRegex(execution["execution_receipt"], r"^[0-9a-f]{64}$")
        ingest = execution["result"]
        self.assertEqual(ingest["classification"], "business_actual")
        self.assertEqual(ingest["as_of"], PERIOD["as_of"])
        self.assertEqual(len(ingest["records"]), 2)
        self.assertTrue(all(record["status"] == "VALIDATED" for record in ingest["records"]))
        evidence_ids = [record["id"] for record in ingest["records"]]
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", eid) for eid in evidence_ids))

        # Lifecycle recorded with the Brain governance receipt.
        record = submitter.registry.get(artifact["submission_idempotency_key"])
        self.assertEqual([t["status"] for t in record["transitions"]],
                         ["PREPARED", "AUTHORIZED", "SUBMITTED", "ACCEPTED"])
        self.assertEqual(record["approval"]["approver"], "reviewer1")
        self.assertEqual(record["policy_id"], "ingest-csv-governance")
        self.assertEqual(record["policy_version"], "v1")
        self.assertTrue(submitter.audit.verify())
        event_types = [event["event_type"] for event in submitter.audit.events()]
        self.assertIn("HANDOFF_SUBMISSION_AUTHORIZED", event_types)
        self.assertIn("HANDOFF_SUBMISSION_ACCEPTED", event_types)

        # Independent read-back of the stored evidence through the official CLI.
        read_back = self.client.call("reviewer1", {
            "contract": "brain.cli/v1", "operation": "evidence_eligibility",
            "input": {"evidence_id": evidence_ids[0], "kind": "business_actual"}})
        self.assertTrue(read_back["ok"])
        evidence = read_back["result"]["evidence"]
        self.assertEqual(evidence["id"], evidence_ids[0])
        self.assertEqual(evidence["data"]["company"], COMPANY)
        self.assertEqual(read_back["result"]["eligibility"], "ELIGIBLE")

        # Governance audit proves the executed request and verifies its own chain.
        events = audit_events(self.client, "auditor1")
        executed = [e for e in events if e["entity_type"] == "REQUEST"
                    and e["entity_id"] == outcome["request_id"] and e["state"] == "EXECUTED"]
        self.assertEqual(len(executed), 1)
        executed_details = json.loads(executed[0]["details"])
        self.assertEqual(executed_details["execution_receipt"], execution["execution_receipt"])

    def test_02_management_approval_is_required_and_enforced_by_brain(self):
        artifact = self.prepare("e2e-batch-002")
        registry = MemorySubmissionRegistry()
        submitter = self.submitter(registry, approver="reviewer1")

        # Without an approval decision the handoff stops before execution.
        awaiting = submitter.submit(artifact)
        self.assertTrue(awaiting["awaiting_approval"])
        self.assertEqual(awaiting["handoff_status"], "PREPARED")
        self.assertIsNone(awaiting["brain_response"])
        request_id = awaiting["request_id"]
        self.assertTrue(request_id)

        # Brain refuses requester self-approval (four-eyes is server-enforced).
        with self.assertRaises(BrainCliError) as caught:
            self.client.call("operator1", {
                "contract": "brain.cli/v1", "operation": "governance_approve",
                "input": {"request_id": request_id, "reason": "self approval attempt"}})
        self.assertEqual(caught.exception.error_type, "PermissionError")

        # Brain refuses execution by a non-owner principal.
        with self.assertRaises(BrainCliError) as caught:
            self.client.call("reviewer1", {
                "contract": "brain.cli/v1", "operation": "governance_execute",
                "input": {"request_id": request_id}})
        self.assertEqual(caught.exception.error_type, "PermissionError")

        # A reviewer outside the policy's required_roles cannot even file the request.
        other = self.prepare("e2e-batch-002b")
        with self.assertRaises(BrainCliError) as caught:
            self.client.call("reviewer1", other["cli_request"])
        self.assertEqual(caught.exception.error_type, "PermissionError")

        # Management (reviewer1) decides; the system then follows and measures.
        outcome = submitter.submit(artifact, approval_reason="management approves batch e2e-batch-002")
        self.assertEqual(outcome["handoff_status"], "ACCEPTED")
        self.assertEqual(outcome["approval"]["approver"], "reviewer1")
        self.assertEqual(outcome["approval"]["reason"],
                         "management approves batch e2e-batch-002")

    def test_03_retry_after_acceptance_is_deduplicated_without_new_brain_effects(self):
        artifact, registry, submitter, outcome = self.accept("e2e-batch-003")
        self.assertEqual(outcome["handoff_status"], "ACCEPTED")
        before = audit_events(self.client, "auditor1")

        for _ in range(2):
            retry = submitter.submit(artifact)
            self.assertTrue(retry["deduplicated"])
            self.assertEqual(retry["handoff_status"], "ACCEPTED")
            self.assertEqual(retry["execution_receipt"], outcome["execution_receipt"])

        after = audit_events(self.client, "auditor1")
        self.assertEqual(len(after), len(before), "a deduplicated retry must not touch the Brain")

    def test_04_restart_with_file_registry_preserves_dedupe(self):
        with tempfile.TemporaryDirectory() as scratch:
            journal = Path(scratch) / "submissions.json"
            artifact = self.prepare("e2e-batch-004")
            first_registry = JsonFileSubmissionRegistry(journal)
            first = self.submitter(first_registry).submit(artifact)
            if first["awaiting_approval"]:
                first = self.submitter(first_registry).submit(
                    artifact, approval_reason="management approves batch e2e-batch-004")
            self.assertEqual(first["handoff_status"], "ACCEPTED")
            before = audit_events(self.client, "auditor1")

            # Simulated process restart: new registry instance over the same journal.
            restarted = self.submitter(JsonFileSubmissionRegistry(journal))
            again = restarted.submit(artifact)
            self.assertTrue(again["deduplicated"])
            self.assertEqual(again["execution_receipt"], first["execution_receipt"])
            after = audit_events(self.client, "auditor1")
            self.assertEqual(len(after), len(before))

    def test_05_real_token_authentication_and_roles_are_enforced(self):
        broken = BrainCliClient(directory=self.directory, runtime_path=RUNTIME,
                                tokens={**TOKENS, "operator1": "definitely-the-wrong-token-value"})
        with self.assertRaises(BrainCliError) as caught:
            broken.call("operator1", HEALTH)
        self.assertEqual(caught.exception.error_type, "PermissionError")

        with self.assertRaises(BrainCliError) as caught:
            self.client.call("ghost-principal", HEALTH)
        self.assertIn("credential", str(caught.exception))

        # Governance audit is not readable by an operator (role-scoped).
        with self.assertRaises(BrainCliError) as caught:
            self.client.call("operator1", {
                "contract": "brain.cli/v1", "operation": "governance_audit_read",
                "input": {"after_sequence": 0, "limit": 10}})
        self.assertEqual(caught.exception.error_type, "PermissionError")

    def test_06_unknown_outcome_requires_reconciliation_and_never_auto_retries(self):
        artifact = self.prepare("e2e-batch-006")
        registry = MemorySubmissionRegistry()
        flaky = FlakyExecuteClient(self.client)
        submitter = self.submitter(registry, client=flaky)

        # The real execute reaches the Brain, but the response is "lost".
        outcome = submitter.submit(artifact, approval_reason="management approves batch e2e-batch-006")
        self.assertEqual(outcome["handoff_status"], "RECONCILIATION_REQUIRED")
        self.assertEqual(outcome["brain_error"], "TIMEOUT")
        self.assertIsNone(outcome["brain_response"])

        # Automatic retry is prohibited while the outcome is unknown.
        with self.assertRaises(HandoffError) as caught:
            submitter.submit(artifact)
        self.assertEqual(caught.exception.code, "RECONCILIATION_REQUIRED")

        executed_before = [e for e in audit_events(self.client, "auditor1")
                           if e["entity_type"] == "REQUEST"
                           and e["entity_id"] == outcome["request_id"]
                           and e["state"] == "EXECUTED"]
        self.assertEqual(len(executed_before), 1, "the lost-response attempt did execute exactly once")

        # Explicit reconciliation against the authoritative governance audit resolves it.
        resolved = submitter.reconcile(artifact)
        self.assertEqual(resolved["handoff_status"], "ACCEPTED")
        self.assertRegex(resolved["execution_receipt"], r"^[0-9a-f]{64}$")

        final_retry = submitter.submit(artifact)
        self.assertTrue(final_retry["deduplicated"])
        executed_after = [e for e in audit_events(self.client, "auditor1")
                          if e["entity_type"] == "REQUEST"
                          and e["entity_id"] == outcome["request_id"]
                          and e["state"] == "EXECUTED"]
        self.assertEqual(len(executed_after), 1, "no duplicate execution may occur")

    def test_07_brain_content_addressing_blocks_duplicate_evidence_without_registry(self):
        artifact, _registry, submitter, first = self.accept("e2e-batch-007")
        first_ids = [r["id"] for r in first["brain_response"]["result"]["result"]["records"]]

        # Registry lost entirely: a fresh submitter files a new governed request for
        # the identical batch. Brain-side content addressing must absorb the retry.
        orphan = self.submitter(MemorySubmissionRegistry())
        second = orphan.submit(artifact, approval_reason="management approves retry of e2e-batch-007")
        self.assertEqual(second["handoff_status"], "ACCEPTED")
        self.assertFalse(second["deduplicated"])
        self.assertNotEqual(second["request_id"], first["request_id"])
        second_ids = [r["id"] for r in second["brain_response"]["result"]["result"]["records"]]
        self.assertEqual(second_ids, first_ids, "identical content must map to identical evidence ids")

        # The single stored evidence record is unchanged and still eligible.
        read_back = self.client.call("reviewer1", {
            "contract": "brain.cli/v1", "operation": "evidence_eligibility",
            "input": {"evidence_id": first_ids[0], "kind": "business_actual"}})
        self.assertTrue(read_back["ok"])
        self.assertEqual(read_back["result"]["evidence"]["id"], first_ids[0])


class BoundaryTests(unittest.TestCase):
    def test_submit_module_never_imports_brain_or_opens_storage(self):
        import inspect
        import ingress.handoff.submit as submit_module
        source = inspect.getsource(submit_module)
        self.assertNotIn("import rc3", source)
        self.assertNotIn("from rc3", source)
        self.assertNotIn("sqlite3", source)
        self.assertNotIn("Brain.ingest", source)

    def test_submission_record_contract_is_stable(self):
        registry = MemorySubmissionRegistry()
        artifact = {"contract": "sezar.handoff/v1", "handoff_id": "h" * 64,
                    "submission_idempotency_key": "k" * 64, "request_sha256": "r" * 64,
                    "handoff_status": "PREPARED",
                    "cli_request": {"contract": "brain.cli/v1", "operation": "governance_request",
                                    "input": {"operation": "ingest_csv", "input": {},
                                              "correlation_id": "h" * 64}}}
        submitter = HandoffSubmitter.__new__(HandoffSubmitter)
        submitter.registry = registry
        from datetime import datetime, timezone
        submitter.clock = lambda: datetime.now(timezone.utc)
        record = HandoffSubmitter._new_record(submitter, artifact)
        self.assertEqual(record["contract"], "sezar.handoff-submission-record/v1")
        self.assertEqual(record["handoff_status"], "PREPARED")
        self.assertEqual(record["transitions"][0]["status"], "PREPARED")


if __name__ == "__main__":
    unittest.main()
