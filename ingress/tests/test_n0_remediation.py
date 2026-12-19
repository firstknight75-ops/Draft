"""N0 non-production remediation regression and two-application acceptance tests."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "examples" / "external_app_client"
sys.path.insert(0, str(EXAMPLES))

from two_application_fixture import TwoApplicationFixture  # noqa: E402
from synthetic_external_app import SyntheticExternalApplication  # noqa: E402
from sezar.integration import (AuthorizationError, ConfigurationError,
                               IntegrationConfig, OutcomeUnknownError,
                               SezarIntegrationClient, ValidationError)  # noqa: E402
from ingress import IngressService, SourcePolicy  # noqa: E402
from ingress.durable import DurableJsonRegistry, DurableStateError  # noqa: E402
from ingress.handoff import (BrainCliError, BrainCliTimeout, HandoffError, HandoffPreparer,
                             HandoffSubmitter, JsonFileSubmissionRegistry,
                             OwnerAuthorizationPolicy)  # noqa: E402
from ingress.handoff.registry import MemoryHandoffRegistry  # noqa: E402

AS_OF = "2026-01-31T23:59:00Z"
PERIOD = {"start": "2026-01-01", "end": "2026-01-31", "as_of": "2026-01-31"}


class TwoApplicationAcceptanceTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="n0-acceptance-")
        cls.fixture = TwoApplicationFixture(Path(cls._tmp.name), shared_journal=True)
        cls.fixture.initialize()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _events(self, app, request_id=None, state=None):
        return [event for event in app.client.read_governance_audit()
                if event.get("entity_type") == "REQUEST"
                and (request_id is None or event.get("entity_id") == request_id)
                and (state is None or event.get("state") == state)]

    @staticmethod
    def _details(event):
        details = event.get("details")
        if isinstance(details, str):
            details = json.loads(details)
        return details if isinstance(details, dict) else {}

    def _commit_approval_with_lost_response(self, app, raw, batch, reason):
        """Commit a real Brain approval, then lose only its response."""
        pending = app.submit(raw, batch)
        original = app.client.approver_client.call
        fired = {"value": False}

        def lose_committed_response(actor, request, **options):
            body = original(actor, request, **options)
            if request.get("operation") == "governance_approve" and not fired["value"]:
                fired["value"] = True
                raise BrainCliTimeout("lost committed approval response", actor=actor,
                                      operation="governance_approve")
            return body

        app.client.approver_client.call = lose_committed_response
        try:
            with self.assertRaises(OutcomeUnknownError):
                app.approve(pending["request_id"], reason=reason)
        finally:
            del app.client.approver_client.call
        self.assertTrue(fired["value"])
        recorded = self._events(app, pending["request_id"], state="APPROVAL_RECORDED")
        self.assertEqual(len(recorded), 1)
        return pending, recorded[0], self._details(recorded[0])

    def _assert_invalid_recovery(self, app, raw, batch, pending, events,
                                 error_type, expected_code):
        """Exercise public recovery with invalid audit evidence and block execution."""
        operations = []
        original = app.client.requester_client.call

        def fake_audit_call(actor, request, **options):
            operation = request.get("operation")
            operations.append(operation)
            if operation == "governance_audit_read":
                return {"contract": "brain.cli/v1", "ok": True,
                        "result": {"events": deepcopy(events),
                                   "integrity": {"verified": True}}}
            if operation == "governance_execute":
                raise AssertionError("execution occurred with invalid approval evidence")
            return original(actor, request, **options)

        app.client.requester_client.call = fake_audit_call
        try:
            with self.assertRaises(error_type) as caught:
                app.approve(pending["request_id"], reason="retry reason must not be used")
            self.assertEqual(caught.exception.code, expected_code)
            with self.assertRaises(OutcomeUnknownError):
                app.submit(raw, batch)
        finally:
            del app.client.requester_client.call
        self.assertNotIn("governance_execute", operations)
        record = app.client.registry.get(pending["submission_idempotency_key"])
        self.assertIsNone(record["approval"])
        self.assertEqual(record["handoff_status"], "RECONCILIATION_REQUIRED")

    def _terminal_events(self, app, pending, state, approved_mode):
        """Build a terminal audit probe with a controlled approved transition."""
        events = deepcopy(self._events(app, pending["request_id"]))
        approved = next(event for event in events if event.get("state") == "APPROVED")
        events = [event for event in events if event.get("state") != "APPROVED"]
        terminal = deepcopy(approved)
        terminal["state"] = state
        if approved_mode == "missing":
            approved_events = []
        elif approved_mode == "duplicate":
            approved_events = [deepcopy(approved), deepcopy(approved)]
        elif approved_mode == "actor":
            changed = deepcopy(approved)
            changed["actor"] = "different-approved-actor"
            approved_events = [changed]
        elif approved_mode == "count":
            changed = deepcopy(approved)
            details = self._details(changed)
            details["approval_count"] += 1
            changed["details"] = (json.dumps(details)
                                  if isinstance(changed.get("details"), str) else details)
            approved_events = [changed]
        elif approved_mode == "malformed":
            changed = deepcopy(approved)
            changed["details"] = "{not json"
            approved_events = [changed]
        else:
            raise ValueError(f"unknown approved mode: {approved_mode}")
        return events + approved_events + [terminal]

    def _assert_invalid_terminal_recovery(self, app, raw, batch, pending, events):
        """Require terminal probes to fail without authorization or execution."""
        operations = []
        original = app.client.requester_client.call

        def fake_audit_call(actor, request, **options):
            operation = request.get("operation")
            operations.append(operation)
            if operation == "governance_audit_read":
                return {"contract": "brain.cli/v1", "ok": True,
                        "result": {"events": deepcopy(events),
                                   "integrity": {"verified": True}}}
            if operation == "governance_execute":
                raise AssertionError("execution occurred with incomplete transition evidence")
            return original(actor, request, **options)

        app.client.requester_client.call = fake_audit_call
        try:
            with self.assertRaises(OutcomeUnknownError) as caught:
                app.reconcile(raw, batch)
            self.assertEqual(caught.exception.code, "RECONCILIATION_REQUIRED")
            with self.assertRaises(OutcomeUnknownError):
                app.submit(raw, batch)
        finally:
            del app.client.requester_client.call
        self.assertNotIn("governance_execute", operations)
        record = app.client.registry.get(pending["submission_idempotency_key"])
        self.assertEqual(record["handoff_status"], "RECONCILIATION_REQUIRED")
        self.assertNotEqual(record["handoff_status"], "AUTHORIZED")
        self.assertNotEqual(record["governance_status"], "APPROVED")
        self.assertIsNone(record["approval"])
        self.assertFalse(record["approval_outcome_known"])

    def test_01_independent_lifecycle_and_restart(self):
        a = self.fixture.apps["a"]
        b = self.fixture.apps["b"]
        self.assertNotEqual(a.config.brain.home, b.config.brain.home)
        self.assertNotEqual(a.config.credentials.requester.principal,
                            b.config.credentials.requester.principal)
        self.assertNotEqual(a.config.credentials.requester.token_sha256,
                            b.config.credentials.requester.token_sha256)
        raw_a = a.build_batch("n0-independent-a")
        raw_b = b.build_batch("n0-independent-b")
        pending_a = a.submit(raw_a, "n0-independent-a")
        pending_b = b.submit(raw_b, "n0-independent-b")
        self.assertTrue(pending_a["awaiting_approval"])
        self.assertTrue(pending_b["awaiting_approval"])
        self.assertNotEqual(pending_a["request_id"], pending_b["request_id"])
        self.assertNotEqual(pending_a["handoff_id"], pending_b["handoff_id"])
        self.assertEqual(pending_a["application_id"], "external-app-a")
        self.assertEqual(pending_b["application_id"], "external-app-b")

        a.approve(pending_a["request_id"], reason="independent A approval")
        accepted_a = a.submit(raw_a, "n0-independent-a")
        b.approve(pending_b["request_id"], reason="independent B approval")
        accepted_b = b.submit(raw_b, "n0-independent-b")
        self.assertEqual(accepted_a["status"], "ACCEPTED")
        self.assertEqual(accepted_b["status"], "ACCEPTED")

        restarted = self.fixture.reconstruct("a")
        retry = restarted.submit(raw_a, "n0-independent-a")
        self.assertTrue(retry["deduplicated"])
        self.assertEqual(retry["request_id"], accepted_a["request_id"])
        self.assertEqual(len(self._events(a, accepted_a["request_id"], "REQUESTED")), 1)
        self.assertEqual(len(self._events(b, accepted_b["request_id"], "REQUESTED")), 1)
        self.assertFalse(any(event.get("entity_id") == accepted_a["request_id"]
                             for event in b.client.read_governance_audit()))

    def test_02_shared_journal_denies_cross_application_access(self):
        a = self.fixture.apps["a"]
        b = self.fixture.apps["b"]
        raw = a.build_batch("n0-shared-negative")
        pending = a.submit(raw, "n0-shared-negative")
        with self.assertRaises(AuthorizationError) as caught:
            b.approve(pending["request_id"], reason="cross-application approval")
        self.assertEqual(caught.exception.code, "APPLICATION_ISOLATION")
        self.assertIsNone(b.client.submission_status(pending["submission_idempotency_key"]))
        self.assertFalse(any(event.get("entity_id") == pending["request_id"]
                             for event in b.client.read_governance_audit()))
        with self.assertRaises(AuthorizationError) as reconciliation_denial:
            b.reconcile(raw, "n0-shared-negative", request_id=pending["request_id"])
        self.assertEqual(reconciliation_denial.exception.code, "APPLICATION_ISOLATION")
        # The owning application can still recover and approve its own request.
        a.approve(pending["request_id"], reason="owning application approval")
        self.assertEqual(a.submit(raw, "n0-shared-negative")["status"], "ACCEPTED")

    def test_03_initial_lost_response_restart_reconciliation(self):
        app = self.fixture.apps["a"]
        raw = app.build_batch("n0-initial-loss")
        original = app.client.requester_client.call
        fired = {"value": False}

        def lose_initial_response(actor, request, **options):
            body = original(actor, request, **options)
            if request.get("operation") == "governance_request" and not fired["value"]:
                fired["value"] = True
                from ingress.handoff import BrainCliTimeout
                raise BrainCliTimeout("lost initial response", actor=actor,
                                      operation="governance_request")
            return body

        app.client.requester_client.call = lose_initial_response
        try:
            with self.assertRaises(OutcomeUnknownError) as caught:
                app.submit(raw, "n0-initial-loss")
            self.assertEqual(caught.exception.code, "RECONCILIATION_REQUIRED")
            self.assertIsNone(caught.exception.request_id)
        finally:
            del app.client.requester_client.call

        restarted = self.fixture.reconstruct("a")
        with self.assertRaises(OutcomeUnknownError):
            restarted.submit(raw, "n0-initial-loss")
        resolved = restarted.reconcile(raw, "n0-initial-loss")
        self.assertEqual(resolved["status"], "PREPARED")
        self.assertTrue(resolved["request_id"])
        self.assertEqual(len(self._events(restarted, resolved["request_id"], "REQUESTED")), 1)
        for _ in range(2):
            repeated = restarted.submit(raw, "n0-initial-loss")
            self.assertEqual(repeated["request_id"], resolved["request_id"])
        self.assertEqual(len(self._events(restarted, resolved["request_id"], "REQUESTED")), 1)
        restarted.approve(resolved["request_id"], reason="approval after recovery")
        accepted = restarted.submit(raw, "n0-initial-loss")
        self.assertEqual(accepted["status"], "ACCEPTED")
        self.assertEqual(len(self._events(restarted, accepted["request_id"], "EXECUTED")), 1)

    def test_04_same_and_changed_payload_after_restart(self):
        app = self.fixture.apps["a"]
        batch = "n0-payload-binding"
        raw = app.build_batch(batch)
        first = app.submit(raw, batch)
        restarted = self.fixture.reconstruct("a")
        same = restarted.submit(raw, batch)
        self.assertEqual(same["submission_idempotency_key"], first["submission_idempotency_key"])
        self.assertEqual(same["request_id"], first["request_id"])
        with self.assertRaises(ValidationError) as caught:
            restarted.submit(app.build_batch(batch, units1="99"), batch)
        self.assertEqual(caught.exception.code, "DUPLICATE_BATCH")
        self.assertEqual(len(self._events(restarted, first["request_id"], "REQUESTED")), 1)

    def test_05_invalid_state_fails_closed_at_initialization(self):
        for name, content in (("corrupt", "{not json"),
                              ("incompatible", json.dumps({"contract": "wrong", "records": {}}))):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "state.json"
                path.write_text(content, encoding="utf-8")
                config = replace(self.fixture.configs["a"], registry_path=str(path))
                with self.assertRaises(ConfigurationError):
                    SezarIntegrationClient(config)

    def test_06_signed_required_is_rejected_during_public_initialization(self):
        base = self.fixture.configs["a"]
        owner = replace(base.binding.owner_policy, mode="SIGNED_REQUIRED",
                        issuer_ids=("issuer-1",))
        binding = replace(base.binding, owner_policy=owner)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signed-state.json"
            config = replace(base, binding=binding, registry_path=str(path))
            with self.assertRaises(ConfigurationError) as caught:
                SezarIntegrationClient(config)
            self.assertEqual(caught.exception.code, "SIGNED_REQUIRED_UNSUPPORTED")
            self.assertFalse(path.exists(), "rejection must occur before durable state creation")

    def test_07_deleted_initialized_journal_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            config = replace(self.fixture.configs["a"], registry_path=str(path))
            SezarIntegrationClient(config)
            self.assertTrue(path.exists())
            path.unlink()
            with self.assertRaises(ConfigurationError) as caught:
                SezarIntegrationClient(config)
            self.assertEqual(caught.exception.code, "DURABLE_STATE_MISSING")

    def test_07b_changed_binding_after_journal_deletion_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rebound-state.json"
            base = replace(self.fixture.configs["a"], registry_path=str(path))
            SyntheticExternalApplication(base)
            self.assertTrue(path.exists())
            self.assertEqual(len(list(Path(directory).glob("*.application.json"))), 1)
            path.unlink()
            changed = replace(base, binding=replace(base.binding, requested_by="rebound-requester"))
            self.assertNotEqual(base.application_binding, changed.application_binding)
            with self.assertRaises(ConfigurationError) as caught:
                SezarIntegrationClient(changed)
            self.assertEqual(caught.exception.code, "APPLICATION_BINDING_CHANGED")
            self.assertFalse(path.exists(), "rebinding must not recreate a deleted initialized journal")

    def test_07c_legacy_configuration_migrates_and_restarts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy-state.json"
            legacy = JsonFileSubmissionRegistry(path)
            legacy.put("legacy-key", {
                "contract": "sezar.handoff-submission-record/v1",
                "submission_idempotency_key": "legacy-key",
                "handoff_id": "legacy-handoff", "request_id": "legacy-request",
                "handoff_status": "PREPARED", "governance_status": "PENDING_APPROVAL",
                "attempts": [], "transitions": []})
            config = replace(self.fixture.configs["a"], application_id=None,
                             registry_path=str(path))
            client = SezarIntegrationClient(config)
            self.assertIsNone(config.application_id)
            self.assertTrue(config.resolved_application_id.startswith("derived-"))
            status = client.submission_status("legacy-key")
            self.assertEqual(status["request_id"], "legacy-request")
            self.assertEqual(status["application_id"], config.resolved_application_id)
            restarted = SezarIntegrationClient(config)
            self.assertEqual(restarted.submission_status("legacy-key")["request_id"],
                             "legacy-request")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("legacy-key", raw["records"])
            self.assertTrue(all("application_id" in record
                                for record in raw["records"].values()))

    def test_07d_legacy_derived_identity_full_cycle_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "derived-state.json"
            config = replace(self.fixture.configs["a"], application_id=None,
                             registry_path=str(path))
            app = SyntheticExternalApplication(config)
            batch = "n0-derived-legacy-cycle"
            raw = app.build_batch(batch)
            pending = app.submit(raw, batch)
            self.assertTrue(pending["application_id"].startswith("derived-"))
            app.approve(pending["request_id"], reason="derived identity approval")
            accepted = app.submit(raw, batch)
            self.assertEqual(accepted["status"], "ACCEPTED")
            restarted = SyntheticExternalApplication(config)
            retry = restarted.submit(raw, batch)
            self.assertTrue(retry["deduplicated"])
            self.assertEqual(retry["request_id"], accepted["request_id"])
            self.assertEqual(len(self._events(restarted, accepted["request_id"], "REQUESTED")), 1)

    def test_07e_omitted_id_cannot_join_explicit_shared_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "explicit-shared.json"
            explicit = replace(self.fixture.configs["a"], registry_path=str(path))
            SezarIntegrationClient(explicit)
            derived = replace(explicit, application_id=None)
            with self.assertRaises(ConfigurationError) as caught:
                SezarIntegrationClient(derived)
            self.assertEqual(caught.exception.code, "APPLICATION_ISOLATION")

    def test_08_changed_approver_binding_fails_closed(self):
        base = self.fixture.configs["a"]
        approver_path = Path(base.credentials.approver.token_file).with_name("token-auditor2.txt")
        approver = replace(
            base.credentials.approver, principal="auditor2", token_file=str(approver_path),
            token_sha256=hashlib.sha256(approver_path.read_text().strip().encode()).hexdigest())
        credentials = replace(base.credentials, approver=approver)
        config = replace(base, credentials=credentials)
        with self.assertRaises(ConfigurationError) as caught:
            SezarIntegrationClient(config)
        self.assertEqual(caught.exception.code, "APPLICATION_BINDING_CHANGED")

    def test_09_deleted_journal_during_operation_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "active-state.json"
            config = replace(self.fixture.configs["a"], registry_path=str(path))
            app = SyntheticExternalApplication(config)
            raw = app.build_batch("n0-active-journal-loss")
            path.unlink()
            with self.assertRaises(ConfigurationError) as caught:
                app.submit(raw, "n0-active-journal-loss")
            self.assertEqual(caught.exception.code, "DURABLE_STATE_MISSING")
            self.assertFalse(path.exists(), "an initialized journal must not be silently recreated")

    def test_10_concurrent_identical_submission_has_one_request(self):
        first_client = self.fixture.reconstruct("a")
        second_client = self.fixture.reconstruct("a")
        raw = first_client.build_batch("n0-concurrent")
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(client.client.submit, raw=raw, batch_id="n0-concurrent",
                                       as_of_timestamp=AS_OF, business_period=PERIOD)
                       for client in (first_client, second_client)]
            outcomes = [future.result(timeout=120) for future in futures]
        self.assertEqual(len({item["request_id"] for item in outcomes}), 1)
        self.assertEqual(len({item["handoff_id"] for item in outcomes}), 1)
        request_id = outcomes[0]["request_id"]
        self.assertEqual(len(self._events(first_client, request_id, "REQUESTED")), 1)

    def test_11_lost_approval_response_recovers_authoritative_approval(self):
        app = self.fixture.apps["a"]
        batch = "n0-lost-approval-committed"
        raw = app.build_batch(batch)
        pending = app.submit(raw, batch)
        original = app.client.approver_client.call
        fired = {"value": False}

        def lose_committed_response(actor, request, **options):
            body = original(actor, request, **options)
            if request.get("operation") == "governance_approve" and not fired["value"]:
                fired["value"] = True
                raise BrainCliTimeout("lost committed approval response", actor=actor,
                                      operation="governance_approve")
            return body

        app.client.approver_client.call = lose_committed_response
        try:
            with self.assertRaises(OutcomeUnknownError):
                app.approve(pending["request_id"], reason="committed approval response loss")
        finally:
            del app.client.approver_client.call
        self.assertTrue(fired["value"])

        resolved = app.reconcile(raw, batch)
        self.assertEqual(resolved["status"], "AUTHORIZED")
        # Test D: reconciliation must recover every field from the original
        # authoritative event, not from the retry or local clock.
        authoritative = self._events(app, pending["request_id"], state="APPROVAL_RECORDED")
        self.assertEqual(len(authoritative), 1)
        event = authoritative[0]
        details = self._details(event)
        self.assertEqual(resolved["approval"], {
            "approver": details["approver"],
            "reason": details["reason"],
            "recorded_at": event["created_at"],
            "approval_count": details["approval_count"],
        })
        accepted = app.submit(raw, batch)
        self.assertEqual(accepted["status"], "ACCEPTED")
        events = self._events(app, pending["request_id"])
        self.assertEqual(len([event for event in events
                              if event.get("state") == "APPROVAL_RECORDED"]), 1)
        self.assertEqual(len([event for event in events
                              if event.get("state") == "EXECUTED"]), 1)

    def test_12_lost_approval_without_commit_allows_explicit_retry_after_reconcile(self):
        app = self.fixture.apps["a"]
        batch = "n0-lost-approval-not-committed"
        raw = app.build_batch(batch)
        pending = app.submit(raw, batch)
        original = app.client.approver_client.call
        fired = {"value": False}

        def lose_before_approval(actor, request, **options):
            if request.get("operation") == "governance_approve" and not fired["value"]:
                fired["value"] = True
                raise BrainCliTimeout("lost uncommitted approval response", actor=actor,
                                      operation="governance_approve")
            return original(actor, request, **options)

        app.client.approver_client.call = lose_before_approval
        try:
            with self.assertRaises(OutcomeUnknownError):
                app.approve(pending["request_id"], reason="uncommitted approval response loss")
        finally:
            del app.client.approver_client.call
        self.assertTrue(fired["value"])

        resolved = app.reconcile(raw, batch)
        self.assertEqual(resolved["status"], "PREPARED")
        record = app.client.registry.get(pending["submission_idempotency_key"])
        self.assertFalse(record["approval_attempted"])
        app.approve(pending["request_id"], reason="deliberate approval after reconciliation")
        accepted = app.submit(raw, batch)
        self.assertEqual(accepted["status"], "ACCEPTED")
        events = self._events(app, pending["request_id"])
        self.assertEqual(len([event for event in events
                              if event.get("state") == "REQUESTED"]), 1)
        self.assertEqual(len([event for event in events
                              if event.get("state") == "APPROVAL_RECORDED"]), 1)
        self.assertEqual(len([event for event in events
                              if event.get("state") == "EXECUTED"]), 1)

    def test_13_direct_retry_preserves_original_approval_evidence(self):
        """Test A: a different retry reason cannot replace Brain evidence."""
        app = self.fixture.apps["a"]
        batch = "n0-r1-different-retry-reason"
        raw = app.build_batch(batch)
        original_reason = "original authoritative approval reason"
        pending, event, details = self._commit_approval_with_lost_response(
            app, raw, batch, original_reason)
        retry_reason = "deliberately different retry reason"
        recovered = app.approve(pending["request_id"], reason=retry_reason)
        self.assertEqual(recovered["status"], "AUTHORIZED")
        self.assertEqual(recovered["approval"], {
            "approver": details["approver"],
            "reason": details["reason"],
            "recorded_at": event["created_at"],
            "approval_count": details["approval_count"],
        })
        self.assertEqual(recovered["approval"]["reason"], original_reason)
        self.assertNotEqual(recovered["approval"]["reason"], retry_reason)
        self.assertEqual(recovered["approval"]["approver"],
                         app.config.credentials.approver.principal)
        accepted = app.submit(raw, batch)
        self.assertEqual(accepted["status"], "ACCEPTED")
        self.assertEqual(len(self._events(app, pending["request_id"],
                                          state="APPROVAL_RECORDED")), 1)
        self.assertEqual(len(self._events(app, pending["request_id"],
                                          state="EXECUTED")), 1)

    def test_14_recovery_rejects_different_authoritative_approver(self):
        """Test B: another principal's event is never relabelled as ours."""
        app = self.fixture.apps["a"]
        batch = "n0-r1-different-authoritative-approver"
        raw = app.build_batch(batch)
        pending, _event, _details = self._commit_approval_with_lost_response(
            app, raw, batch, "original approval by configured reviewer")
        events = self._events(app, pending["request_id"])
        other_principal = "other-authorized-reviewer"  # simulated authoritative actor
        for event in events:
            if event.get("state") == "APPROVAL_RECORDED":
                event["actor"] = other_principal
                changed = self._details(event)
                changed["approver"] = other_principal
                event["details"] = (json.dumps(changed)
                                    if isinstance(event.get("details"), str) else changed)
        self._assert_invalid_recovery(app, raw, batch, pending, events,
                                      AuthorizationError, "APPLICATION_ISOLATION")

    def test_15_recovery_rejects_approved_state_without_approval_event(self):
        """Test C: APPROVED without its event cannot authorize execution."""
        app = self.fixture.apps["a"]
        batch = "n0-r1-missing-approval-event"
        raw = app.build_batch(batch)
        pending, _event, _details = self._commit_approval_with_lost_response(
            app, raw, batch, "approval whose evidence will be withheld")
        events = [deepcopy(event) for event in self._events(app, pending["request_id"])
                  if event.get("state") != "APPROVAL_RECORDED"]
        self.assertTrue(any(event.get("state") == "APPROVED" for event in events))
        self._assert_invalid_recovery(app, raw, batch, pending, events,
                                      OutcomeUnknownError, "RECONCILIATION_REQUIRED")

    def test_16_recovery_rejects_malformed_and_ambiguous_events(self):
        """Incomplete and duplicate approval events both fail closed."""
        app = self.fixture.apps["a"]
        batch = "n0-r1-malformed-and-ambiguous-events"
        raw = app.build_batch(batch)
        pending, _event, _details = self._commit_approval_with_lost_response(
            app, raw, batch, "original approval before evidence corruption")
        events = self._events(app, pending["request_id"])

        malformed = deepcopy(events)
        for event in malformed:
            if event.get("state") == "APPROVAL_RECORDED":
                changed = self._details(event)
                changed.pop("approver")
                event["details"] = (json.dumps(changed)
                                    if isinstance(event.get("details"), str) else changed)
        self._assert_invalid_recovery(app, raw, batch, pending, malformed,
                                      OutcomeUnknownError, "RECONCILIATION_REQUIRED")

        ambiguous = deepcopy(events)
        for index, event in enumerate(ambiguous):
            if event.get("state") == "APPROVAL_RECORDED":
                ambiguous.insert(index + 1, deepcopy(event))
                break
        self._assert_invalid_recovery(app, raw, batch, pending, ambiguous,
                                      OutcomeUnknownError, "RECONCILIATION_REQUIRED")

    def test_17_terminal_states_require_approved_transition(self):
        """EXECUTED and EXECUTION_FAILED both require an APPROVED event."""
        for state in ("EXECUTED", "EXECUTION_FAILED"):
            with self.subTest(state=state):
                app = self.fixture.apps["a"]
                batch = f"n0-r1-final-missing-approved-{state.lower()}"
                raw = app.build_batch(batch)
                pending, _event, _details = self._commit_approval_with_lost_response(
                    app, raw, batch, f"original approval before {state} transition")
                events = self._terminal_events(app, pending, state, "missing")
                self._assert_invalid_terminal_recovery(app, raw, batch, pending, events)

    def test_18_terminal_states_reject_duplicate_approved_events(self):
        for state in ("EXECUTED", "EXECUTION_FAILED"):
            with self.subTest(state=state, approved_mode="duplicate"):
                app = self.fixture.apps["a"]
                batch = f"n0-r1-final-duplicate-approved-{state.lower()}"
                raw = app.build_batch(batch)
                pending, _event, _details = self._commit_approval_with_lost_response(
                    app, raw, batch, "original approval before duplicate approved events")
                events = self._terminal_events(app, pending, state, "duplicate")
                self._assert_invalid_terminal_recovery(app, raw, batch, pending, events)

    def test_19_terminal_states_reject_different_approved_actor(self):
        for state in ("EXECUTED", "EXECUTION_FAILED"):
            with self.subTest(state=state, approved_mode="actor"):
                app = self.fixture.apps["a"]
                batch = f"n0-r1-final-different-approved-actor-{state.lower()}"
                raw = app.build_batch(batch)
                pending, _event, _details = self._commit_approval_with_lost_response(
                    app, raw, batch, "original approval before actor mismatch")
                events = self._terminal_events(app, pending, state, "actor")
                self._assert_invalid_terminal_recovery(app, raw, batch, pending, events)

    def test_20_terminal_states_reject_different_approved_count(self):
        for state in ("EXECUTED", "EXECUTION_FAILED"):
            with self.subTest(state=state, approved_mode="count"):
                app = self.fixture.apps["a"]
                batch = f"n0-r1-final-different-approved-count-{state.lower()}"
                raw = app.build_batch(batch)
                pending, _event, _details = self._commit_approval_with_lost_response(
                    app, raw, batch, "original approval before count mismatch")
                events = self._terminal_events(app, pending, state, "count")
                self._assert_invalid_terminal_recovery(app, raw, batch, pending, events)

    def test_21_terminal_states_reject_malformed_approved_event(self):
        for state in ("EXECUTED", "EXECUTION_FAILED"):
            with self.subTest(state=state, approved_mode="malformed"):
                app = self.fixture.apps["a"]
                batch = f"n0-r1-final-malformed-approved-event-{state.lower()}"
                raw = app.build_batch(batch)
                pending, _event, _details = self._commit_approval_with_lost_response(
                    app, raw, batch, "original approval before malformed approved event")
                events = self._terminal_events(app, pending, state, "malformed")
                self._assert_invalid_terminal_recovery(app, raw, batch, pending, events)


class DurableIsolationTests(unittest.TestCase):
    def test_shared_handoff_view_excludes_other_application_correlations(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shared.json"
            contract = "sezar.submission-journal/v1"
            a = DurableJsonRegistry(path, contract=contract, application_id="app-a",
                                    application_binding="a" * 64, namespace="handoff")
            b = DurableJsonRegistry(path, contract=contract, application_id="app-b",
                                    application_binding="b" * 64, namespace="handoff")
            a.reserve("a-batch", "fingerprint-a", {"handoff_id": "correlation-a"})
            b.reserve("b-batch", "fingerprint-b", {"handoff_id": "correlation-b"})
            self.assertEqual(a.correlation_ids(), {"correlation-a"})
            self.assertEqual(b.correlation_ids(), {"correlation-b"})

    def test_mixed_legacy_and_bound_records_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.json"
            legacy = JsonFileSubmissionRegistry(path)
            legacy.put("legacy-key", {
                "contract": "sezar.handoff-submission-record/v1",
                "submission_idempotency_key": "legacy-key",
                "handoff_id": "legacy-handoff", "request_id": "legacy-request",
                "handoff_status": "PREPARED", "governance_status": "PENDING_APPROVAL",
                "attempts": [], "transitions": []})
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw["records"]["bound:submission:other"] = {
                "submission_idempotency_key": "other", "handoff_status": "PREPARED",
                "governance_status": "PENDING_APPROVAL", "application_id": "other-app",
                "application_binding": "b" * 64}
            path.write_text(json.dumps(raw), encoding="utf-8")
            registry = DurableJsonRegistry(
                path, contract="sezar.submission-journal/v1", application_id="app-a",
                application_binding="a" * 64, namespace="submission",
                allow_legacy_migration=True)
            with self.assertRaises(DurableStateError) as caught:
                registry.ensure_application_identity()
            self.assertEqual(caught.exception.code, "DURABLE_STATE_INCOMPATIBLE")


class DefiniteRefusalTests(unittest.TestCase):
    def test_confirmed_refusal_is_not_rewritten_as_uncertainty(self):
        raw = (b"company,product,day,metric,unit,units\n"
               b"ACME,P1,2026-01-15,units_sold,each,10\n")
        envelope = IngressService({
            "erp-a": SourcePolicy("erp-a", frozenset({"csv"}), frozenset({"1.0"}),
                                  ("company", "day"))}).accept(
            source_id="erp-a", batch_id="definite-refusal", source_type="csv",
            schema_version="1.0", as_of_timestamp=AS_OF, raw=raw)
        policy = OwnerAuthorizationPolicy(
            "owner", "erp-a", "ACME", frozenset({"business_actual"}),
            "OWNER_APPROVED_UNSIGNED", "owner", "reference", "2027-01-01T00:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            app_id, binding = "definite-app", "b" * 64
            preparer = HandoffPreparer(
                authorization_policies={("erp-a", "ACME"): policy},
                registry=MemoryHandoffRegistry(), application_id=app_id,
                application_binding=binding,
                clock=lambda: datetime(2026, 6, 1, tzinfo=timezone.utc))
            artifact = preparer.prepare(
                envelope, requested_by="test", profile_name="sales_metric",
                company_id="ACME", business_period=PERIOD)
            registry = JsonFileSubmissionRegistry(
                path, application_id=app_id, application_binding=binding)

            class RefusingClient:
                def __init__(self):
                    self.requests = 0

                def call(self, actor, request, **options):
                    if request["operation"] == "governance_audit_read":
                        return {"contract": "brain.cli/v1", "ok": True,
                                "result": {"events": [], "integrity": {"verified": True}}}
                    if request["operation"] == "governance_request":
                        self.requests += 1
                        raise BrainCliError("definite refusal", error_type="PermissionError",
                                            body={"ok": False, "error": "PermissionError"})
                    raise AssertionError(request["operation"])

            client = RefusingClient()
            submitter = HandoffSubmitter(
                client, requester="operator1", approver="reviewer1", reconciler="auditor1",
                registry=registry, application_id=app_id, application_binding=binding)
            first = submitter.submit(artifact)
            self.assertEqual(first["handoff_status"], "FAILED")
            self.assertIsNone(first["request_id"])
            retry = submitter.submit(artifact)
            self.assertEqual(retry["handoff_status"], "FAILED")
            reconciled = submitter.reconcile(artifact)
            self.assertEqual(reconciled["handoff_status"], "FAILED")
            self.assertEqual(client.requests, 1)

    def test_interrupted_submission_remains_unknown_and_never_resends(self):
        class SimulatedProcessCrash(BaseException):
            pass

        raw = (b"company,product,day,metric,unit,units\n"
               b"ACME,P1,2026-01-15,units_sold,each,10\n")
        envelope = IngressService({
            "erp-a": SourcePolicy("erp-a", frozenset({"csv"}), frozenset({"1.0"}),
                                  ("company", "day"))}).accept(
            source_id="erp-a", batch_id="interrupted-submission", source_type="csv",
            schema_version="1.0", as_of_timestamp=AS_OF, raw=raw)
        policy = OwnerAuthorizationPolicy(
            "owner", "erp-a", "ACME", frozenset({"business_actual"}),
            "OWNER_APPROVED_UNSIGNED", "owner", "reference", "2027-01-01T00:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            app_id, binding = "interrupted-app", "c" * 64
            preparer = HandoffPreparer(
                authorization_policies={("erp-a", "ACME"): policy},
                registry=MemoryHandoffRegistry(), application_id=app_id,
                application_binding=binding,
                clock=lambda: datetime(2026, 6, 1, tzinfo=timezone.utc))
            artifact = preparer.prepare(
                envelope, requested_by="test", profile_name="sales_metric",
                company_id="ACME", business_period=PERIOD)
            registry = JsonFileSubmissionRegistry(
                path, application_id=app_id, application_binding=binding)

            class CrashingClient:
                def __init__(self):
                    self.requests = 0

                def call(self, actor, request, **options):
                    if request["operation"] == "governance_audit_read":
                        return {"contract": "brain.cli/v1", "ok": True,
                                "result": {"events": [], "integrity": {"verified": True}}}
                    if request["operation"] == "governance_request":
                        self.requests += 1
                        raise SimulatedProcessCrash("simulated crash before transmission")
                    raise AssertionError(request["operation"])

            crashing = CrashingClient()
            submitter = HandoffSubmitter(
                crashing, requester="operator1", approver="reviewer1", reconciler="auditor1",
                registry=registry, application_id=app_id, application_binding=binding)
            with self.assertRaises(SimulatedProcessCrash):
                submitter.submit(artifact)
            record = registry.get(artifact["submission_idempotency_key"])
            self.assertTrue(record["request_attempted"])
            self.assertFalse(record["outcome_known"])
            self.assertIsNone(record["request_id"])

            recovery_client = CrashingClient()
            restarted = HandoffSubmitter(
                recovery_client, requester="operator1", approver="reviewer1", reconciler="auditor1",
                registry=JsonFileSubmissionRegistry(
                    path, application_id=app_id, application_binding=binding),
                application_id=app_id, application_binding=binding)
            with self.assertRaises(HandoffError) as caught:
                restarted.submit(artifact)
            self.assertEqual(caught.exception.code, "RECONCILIATION_REQUIRED")
            self.assertEqual(recovery_client.requests, 0)
            unresolved = restarted.reconcile(artifact)
            self.assertEqual(unresolved["handoff_status"], "RECONCILIATION_REQUIRED")
            self.assertNotEqual(unresolved["handoff_status"], "FAILED")
            self.assertEqual(recovery_client.requests, 0)


if __name__ == "__main__":
    unittest.main()
