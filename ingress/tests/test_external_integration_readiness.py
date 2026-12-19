"""NONPROD verification of the external application integration surface (sezar.integration/v1).

Chain under test: synthetic external app (``examples/external_app_client``) ->
public ``sezar.integration`` facade -> accepted ingress/mapping/preparation ->
official Brain CLI (``python -m rc3.independent``, real token authentication,
governance request, independent approval, governed execution) -> durable
idempotent outcome -> audit evidence.

Covers the readiness verification matrix: CLI reachability, company-context
rejection, unauthorized rejection, self-approval refusal (config custody + native
Brain rule), approved execution, duplicate-free retries, safe reconciliation of
uncertain outcomes, audit evidence, plus the F1 pagination fix, the F3
cross-process registry protection, and the no-Brain-internals import hygiene rule.
Nothing is mocked: principals, tokens, policies, grants, approvals and the ingest
itself run inside the real NONPROD Brain runtime.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import queue
import stat
import sys
import tempfile
import unittest

from sezar.integration import (AuthorizationError, ConfigurationError, IntegrationConfig,
                               OutcomeUnknownError, SezarIntegrationClient, ValidationError)
from ingress.handoff import BrainCliError, BrainCliTimeout, HandoffSubmitter, \
    JsonFileSubmissionRegistry, MemorySubmissionRegistry

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME = REPO_ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD" / "runtime"
EXAMPLES = REPO_ROOT / "examples" / "external_app_client"

sys.path.insert(0, str(EXAMPLES))
import synthetic_external_app  # noqa: E402  (the example doubles as the synthetic app)

COMPANY = "ACME"

TOKENS = {
    "auditor1": "sezar-readiness-auditor1-token-000000000001",
    "auditor2": "sezar-readiness-auditor2-token-000000000002",
    "operator1": "sezar-readiness-operator1-token-000000000003",
    "reviewer1": "sezar-readiness-reviewer1-token-000000000004",
    "intruder1": "sezar-readiness-intruder1-token-000000000005",
}
ROLES = {"auditor1": "auditor", "auditor2": "auditor",
         "operator1": "operator", "reviewer1": "reviewer", "intruder1": "operator"}


def _write_token(directory: Path, principal: str) -> str:
    path = directory / f"token-{principal}.txt"
    path.write_text(TOKENS[principal] + "\n", encoding="utf-8")
    path.chmod(0o600)
    return str(path)


def _config_dict(root: Path, *, requester: str = "operator1", company: str = COMPANY,
                 registry_name: str = "submissions.json") -> dict:
    return {
        "contract": "sezar.integration-config/v1",
        "application_id": "external-app-erp-a",
        "brain": {"home": str(root / "brain"), "runtime_path": str(RUNTIME),
                  "python_executable": sys.executable, "timeout_seconds": 120},
        "source": {"source_id": "erp-a", "source_types": ["csv"],
                   "schema_versions": ["1.0"], "required_fields": ["company", "day"]},
        "binding": {
            "company_id": company, "profile_name": "sales_metric",
            "owner_policy": {
                "policy_id": "owner-erp-a-acme", "mode": "OWNER_APPROVED_UNSIGNED",
                "authorized_by": "application-owner", "approval_reference": "owner-approval-2026",
                "expires_at": "2027-01-01T00:00:00Z",
                "evidence_types": ["business_actual"]},
            "requested_by": "synthetic-external-app"},
        "credentials": {
            "requester": {"principal": requester,
                          "token_file": _write_token(root, requester)},
            "approver": {"principal": "reviewer1",
                         "token_file": str(root / "token-reviewer1.txt")},
            "reconciler": {"principal": "auditor1",
                           "token_file": str(root / "token-auditor1.txt")}},
        "setup": {
            "author": {"principal": "auditor1",
                       "token_file": str(root / "token-auditor1.txt")},
            "approver": {"principal": "auditor2",
                         "token_file": str(root / "token-auditor2.txt")},
            "reason": "NONPROD external integration readiness bootstrap",
            "grantees": ["operator1", "reviewer1"]},
        "registry_path": str(root / registry_name),
    }


def _write_brain_home(path: Path, *, companies: dict[str, str] | None = None,
                      shared_token_principal: str | None = None) -> None:
    """Create a NONPROD brain home; ``companies`` maps principal -> company."""
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)  # the Brain trust boundary requires private storage
    principals = {}
    for name, role in ROLES.items():
        token = TOKENS[name]
        if shared_token_principal and name in (shared_token_principal, "reviewer1"):
            token = TOKENS[shared_token_principal]
        principals[name] = {
            "role": role,
            "company": (companies or {}).get(name, COMPANY),
            "token_sha256": hashlib.sha256(token.encode()).hexdigest()}
    config = path / "principals.json"
    config.write_text(json.dumps(principals), encoding="utf-8")
    config.chmod(0o600)
    deployment = path / "deployment.json"
    deployment.write_text(json.dumps({"company": COMPANY}), encoding="utf-8")
    deployment.chmod(0o600)


class _PagedAuditClient:
    """Scripted CLI stand-in that honors after_sequence/limit (pagination tests only)."""

    def __init__(self, events, *, ignore_after: bool = False):
        self.events = events
        self.ignore_after = ignore_after
        self.calls = []

    def call(self, actor, request, **options):
        self.calls.append(dict(request.get("input") or {}))
        after = 0 if self.ignore_after else request["input"]["after_sequence"]
        limit = request["input"]["limit"]
        page = [event for event in self.events if event["sequence"] > after][:limit]
        return {"contract": "brain.cli/v1", "ok": True,
                "result": {"events": page, "integrity": {"verified": True}}}


def _request_event(sequence, request_id, state, actor="operator1"):
    return {"sequence": sequence, "entity_type": "REQUEST", "entity_id": request_id,
            "state": state, "actor": actor, "details": "{}"}


def _reject_duplicate_json_keys(pairs):
    """JSON object hook that makes duplicate record keys a test failure."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _process_journal_writer(path, tag, count, start, results, ready=None):
    """Write with a registry handle constructed inside an independent process."""
    try:
        registry = JsonFileSubmissionRegistry(path)
        if not start.wait(30):
            raise RuntimeError("timed out waiting for the process start barrier")
        if ready is not None:
            ready.set()
        for index in range(count):
            key = f"{tag}-{index}"
            registry.put(key, {
                "contract": "sezar.handoff-submission-record/v1",
                "submission_idempotency_key": key,
                "writer_pid": os.getpid(),
                "payload": key + ":" + ("x" * 2048),
            })
        results.put(("ok", tag, os.getpid()))
    except BaseException as exc:
        results.put(("error", tag, f"{type(exc).__name__}: {exc}"))
        raise


class ExternalIntegrationReadinessTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        _write_brain_home(cls.root / "brain")
        for principal in TOKENS:
            _write_token(cls.root, principal)
        cls.app = synthetic_external_app.SyntheticExternalApplication(
            IntegrationConfig.from_dict(_config_dict(cls.root), base_dir=cls.root))
        # One-time real NONPROD initialization and four-eyes governance bootstrap.
        cls.app.client.initialize()
        cls.app.client.provision_governance()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # ------------------------------------------------------------- helpers

    def _events_for(self, request_id):
        return [event for event in self.app.client.read_governance_audit()
                if event.get("entity_type") == "REQUEST" and event.get("entity_id") == request_id]

    @staticmethod
    def _details(event):
        details = event.get("details")
        if isinstance(details, str):
            details = json.loads(details)
        return details if isinstance(details, dict) else {}

    # ------------------------------------------------------------- matrix

    def test_01_submission_reaches_the_official_brain_cli(self):
        batch = "readiness-01"
        raw = self.app.build_batch(batch)
        outcome = self.app.run_full_cycle(batch, raw=raw)
        self.assertEqual(outcome["status"], "ACCEPTED")
        # The response could only come from the official CLI parser.
        response = outcome["brain_response"]
        self.assertIsInstance(response, dict)
        self.assertEqual(response.get("contract"), "brain.cli/v1")
        self.assertIs(response.get("ok"), True)
        self.assertEqual(response.get("result", {}).get("status"), "EXECUTED")
        events = self._events_for(outcome["request_id"])
        states = [event.get("state") for event in events]
        self.assertIn("REQUESTED", states)
        self.assertIn("APPROVED", states)
        self.assertIn("EXECUTED", states)

    def test_02_invalid_company_context_is_rejected(self):
        # (a) configuration company must match the Brain deployment company.
        with self.assertRaises(ConfigurationError) as caught:
            IntegrationConfig.from_dict(_config_dict(self.root, company="CONTOSO",
                                                     registry_name="submissions-contoso.json"),
                                        base_dir=self.root)
        self.assertEqual(caught.exception.code, "BRAIN_COMPANY_MISMATCH")
        # (b) payload rows outside the bound company are rejected before any Brain call.
        batch = "readiness-02"
        before = len([e for e in self.app.client.read_governance_audit()
                      if e.get("state") == "REQUESTED"])
        with self.assertRaises(AuthorizationError) as caught:
            self.app.submit(self.app.build_batch(batch, company="CONTOSO"), batch)
        self.assertEqual(caught.exception.code, "COMPANY_SCOPE_MISMATCH")
        after = len([e for e in self.app.client.read_governance_audit()
                     if e.get("state") == "REQUESTED"])
        self.assertEqual(before, after, "a rejected company context must create no governance request")

    def test_03_unauthorized_request_is_rejected(self):
        intruder = synthetic_external_app.SyntheticExternalApplication(
            IntegrationConfig.from_dict(
                _config_dict(self.root, requester="intruder1",
                             registry_name="submissions-intruder.json"),
                base_dir=self.root))
        batch = "readiness-03"
        outcome = intruder.submit(intruder.build_batch(batch), batch)
        # Principal holds no evidence.ingest grant: the Brain fails closed.
        self.assertEqual(outcome["status"], "FAILED")
        self.assertEqual(outcome["error"], {"code": "PermissionError"})
        self.assertIsNone(outcome["request_id"])
        self.assertIsNone(outcome["execution_receipt"])
        self.assertIsNone(outcome["brain_response"])

    def test_04_requester_cannot_approve_own_request(self):
        # (a) configuration custody: same principal is refused before any Brain call.
        with self.assertRaises(ConfigurationError) as caught:
            IntegrationConfig.from_dict(
                _config_dict(self.root, requester="reviewer1",
                             registry_name="submissions-custody.json"),
                base_dir=self.root)
        self.assertEqual(caught.exception.code, "CUSTODY_REQUESTER_IS_APPROVER")
        # (b) the Brain natively refuses the requester's own approval attempt.
        batch = "readiness-04"
        raw = self.app.build_batch(batch)
        pending = self.app.submit(raw, batch)
        self.assertTrue(pending["awaiting_approval"])
        with self.assertRaises(BrainCliError) as caught:
            self.app.client.requester_client.call("operator1", {
                "contract": "brain.cli/v1", "operation": "governance_approve",
                "input": {"request_id": pending["request_id"], "reason": "self-approved"}})
        self.assertEqual(caught.exception.error_type, "PermissionError")
        # The independent approver (separate custody) can still approve.
        approved = self.app.approve(pending["request_id"], reason="independent approval")
        self.assertEqual(approved["governance_status"], "APPROVED")
        self.assertEqual(approved["approval"]["approver"], "reviewer1")

    def test_05_approved_submission_executes_correctly(self):
        batch = "readiness-05"
        raw = self.app.build_batch(batch)
        outcome = self.app.run_full_cycle(batch, raw=raw)
        self.assertEqual(outcome["status"], "ACCEPTED")
        self.assertEqual(outcome["governance_status"], "APPROVED")
        self.assertEqual(outcome["approval"]["approver"], "reviewer1")
        self.assertIsNotNone(outcome["execution_receipt"])
        self.assertGreaterEqual(outcome["attempts"], 2)
        self.assertFalse(outcome["deduplicated"])
        self.assertIsNone(outcome["error"])

    def test_06_retries_do_not_duplicate_execution(self):
        batch = "readiness-06"
        raw = self.app.build_batch(batch)
        first = self.app.submit(raw, batch, approval_reason="approve controlled handoff")
        self.assertEqual(first["status"], "ACCEPTED")
        request_id = first["request_id"]
        second = self.app.submit(raw, batch)
        self.assertTrue(second["deduplicated"])
        self.assertEqual(second["request_id"], request_id)
        self.assertEqual(second["attempts"], first["attempts"])
        executions = [e for e in self._events_for(request_id) if e.get("state") == "EXECUTED"]
        self.assertEqual(len(executions), 1, "a retry must not execute twice")

    def test_07_reconciliation_handles_uncertain_outcome(self):
        batch = "readiness-07"
        raw = self.app.build_batch(batch)
        requester_client = self.app.client.requester_client
        original_call = requester_client.call
        state = {"fired": False}

        def flaky_call(actor, request, **options):
            body = original_call(actor, request, **options)
            if request.get("operation") == "governance_execute" and not state["fired"]:
                state["fired"] = True
                raise BrainCliTimeout("simulated lost response after transmission",
                                      actor=actor, operation="governance_execute")
            return body

        requester_client.call = flaky_call
        try:
            with self.assertRaises(OutcomeUnknownError) as caught:
                self.app.submit(raw, batch, approval_reason="approve controlled handoff")
            error = caught.exception
            self.assertEqual(error.code, "RECONCILIATION_REQUIRED")
            self.assertTrue(error.submission_idempotency_key)
            # Automatic retry stays prohibited until reconciliation.
            with self.assertRaises(OutcomeUnknownError):
                self.app.submit(raw, batch)
            resolved = self.app.reconcile(raw, batch)
        finally:
            del requester_client.call  # restore the real transport
        self.assertEqual(resolved["status"], "ACCEPTED")
        self.assertIsNotNone(resolved["execution_receipt"])
        executions = [e for e in self._events_for(resolved["request_id"])
                      if e.get("state") == "EXECUTED"]
        self.assertEqual(len(executions), 1, "reconciliation must not duplicate execution")
        retry = self.app.submit(raw, batch)
        self.assertTrue(retry["deduplicated"])

    def test_08_audit_evidence_identifies_the_execution(self):
        batch = "readiness-08"
        raw = self.app.build_batch(batch)
        outcome = self.app.run_full_cycle(batch, raw=raw)
        events = self._events_for(outcome["request_id"])
        executed = [e for e in events if e.get("state") == "EXECUTED"]
        self.assertEqual(len(executed), 1)
        receipt = self._details(executed[0]).get("execution_receipt")
        self.assertEqual(receipt, outcome["execution_receipt"])
        self.assertTrue(receipt, "execution receipt must carry the resulting evidence identity")
        approvals = [e for e in events if e.get("state") == "APPROVAL_RECORDED"]
        self.assertTrue(approvals)
        self.assertEqual(approvals[-1].get("actor"), "reviewer1")
        requests = [e for e in events if e.get("state") == "REQUESTED"]
        self.assertTrue(requests)
        self.assertEqual(requests[0].get("actor"), "operator1")

    # ------------------------------------------------- acceptance findings F1/F3

    def test_09_audit_pagination_and_progress_guard(self):
        request_id = "req-paged-0001"
        events = [
            _request_event(1, "other", "REQUESTED"),
            _request_event(2, request_id, "VALIDATED"),
            _request_event(3, "other", "REQUESTED"),
            _request_event(4, request_id, "PENDING_APPROVAL"),
            _request_event(5, "other", "REQUESTED"),
            _request_event(6, "other", "REQUESTED"),
            _request_event(7, request_id, "EXECUTED"),
        ]
        fake = _PagedAuditClient(events)
        submitter = HandoffSubmitter(fake, requester="operator1",
                                     registry=MemorySubmissionRegistry(),
                                     approver="reviewer1", reconciler="auditor1")
        state = submitter._audit_state(request_id, page_size=3)
        self.assertEqual(state["state"], "EXECUTED", "events past the first page must be found")
        self.assertEqual(len(state["events"]), 3)
        self.assertEqual(len(fake.calls), 3)
        self.assertTrue(all(call["limit"] == 3 for call in fake.calls))
        # Fail closed when pagination cannot advance.
        stuck = _PagedAuditClient(events[:3], ignore_after=True)
        submitter = HandoffSubmitter(stuck, requester="operator1",
                                     registry=MemorySubmissionRegistry(),
                                     approver="reviewer1", reconciler="auditor1")
        with self.assertRaises(BrainCliError):
            submitter._audit_state(request_id, page_size=3)

    def test_10_registry_cross_process_writers_and_durability(self):
        """Independent OS processes must not lose, duplicate or corrupt records."""
        context = multiprocessing.get_context("fork")
        journal = self.root / "multiprocess-journal.json"
        # Pre-create permissive files to verify that writes restore owner-only
        # permissions rather than merely relying on the process umask.
        journal.write_text(json.dumps({
            "contract": "sezar.submission-journal/v1", "records": {}}), encoding="utf-8")
        journal.chmod(0o644)
        lock_path = journal.with_name(journal.name + ".lock")
        lock_path.write_text("", encoding="utf-8")
        lock_path.chmod(0o644)
        start = context.Event()
        results = context.Queue()
        tags = ("a", "b", "c", "d")
        per_process = 20
        processes = [
            context.Process(
                target=_process_journal_writer,
                args=(str(journal), tag, per_process, start, results))
            for tag in tags
        ]
        writer_pids = set()
        try:
            for process in processes:
                process.start()
            # Every child constructs its own registry after this barrier; no
            # registry handle or lock descriptor is shared with the parent.
            start.set()
            outcomes = [results.get(timeout=90) for _ in processes]
            for process in processes:
                process.join(90)
            self.assertTrue(all(not process.is_alive() for process in processes),
                            "journal writer process did not finish")
            self.assertEqual([process.exitcode for process in processes], [0] * len(processes))
            self.assertEqual({outcome[0] for outcome in outcomes}, {"ok"}, outcomes)
            self.assertEqual({outcome[1] for outcome in outcomes}, set(tags))
            writer_pids = {outcome[2] for outcome in outcomes}
            self.assertEqual(len(writer_pids), len(processes),
                             "writers must be independent OS processes")
        finally:
            start.set()
            for process in processes:
                if process.pid is not None:
                    if process.is_alive():
                        process.terminate()
                    process.join(10)
            results.close()
            results.join_thread()

        expected_keys = {f"{tag}-{index}" for tag in tags for index in range(per_process)}
        # Parse the raw journal with a duplicate-key-rejecting hook.  This checks
        # the bytes on disk, not just a convenient in-memory dictionary view.
        payload = json.loads(journal.read_text(encoding="utf-8"),
                             object_pairs_hook=_reject_duplicate_json_keys)
        self.assertEqual(payload["contract"], "sezar.submission-journal/v1")
        records = payload["records"]
        self.assertIsInstance(records, dict)
        self.assertEqual(len(records), len(expected_keys))
        self.assertEqual(set(records), expected_keys)
        for key, record in records.items():
            self.assertEqual(record["submission_idempotency_key"], key)
            self.assertEqual(record["payload"], key + ":" + ("x" * 2048))
            self.assertIn(record["writer_pid"], writer_pids)

        # A fresh handle (restart) sees every complete record exactly once.
        fresh = JsonFileSubmissionRegistry(journal)
        for key in expected_keys:
            self.assertEqual(fresh.get(key), records[key])
        for path in (journal, journal.with_name(journal.name + ".lock")):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600,
                             f"{path.name} must remain owner-only")

    def test_10b_registry_lock_blocks_an_independent_os_process(self):
        """A writer must block on the sidecar lock held by another process.

        The child is forked before the parent opens the lock descriptor, so the
        child cannot inherit the parent's lock.  If locking is removed or
        bypassed, the child finishes while the parent still holds LOCK_EX and
        this assertion fails instead of merely passing as a thread stress test.
        """
        context = multiprocessing.get_context("fork")
        journal = self.root / "lock-probe-journal.json"
        lock_path = journal.with_name(journal.name + ".lock")
        start = context.Event()
        ready = context.Event()
        results = context.Queue()
        process = context.Process(
            target=_process_journal_writer,
            args=(str(journal), "probe", 1, start, results, ready))
        descriptor = None
        try:
            # Fork before opening the parent's lock descriptor.
            process.start()
            descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            os.fchmod(descriptor, 0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            start.set()
            self.assertTrue(ready.wait(30), "child did not reach the journal write")
            with self.assertRaises(queue.Empty):
                results.get(timeout=2.0)
            self.assertTrue(process.is_alive(),
                            "writer bypassed the cross-process exclusive lock")

            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)
            descriptor = None
            outcome = results.get(timeout=30)
            process.join(30)
            self.assertEqual(outcome[0], "ok", outcome)
            self.assertEqual(process.exitcode, 0)
        finally:
            start.set()
            if descriptor is not None:
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_UN)
                finally:
                    os.close(descriptor)
            if process.pid is not None:
                if process.is_alive():
                    process.terminate()
                process.join(10)
            results.close()
            results.join_thread()
        self.assertEqual(stat.S_IMODE(journal.stat().st_mode), 0o600)

    # ------------------------------------------------------------- package hygiene

    def test_11_public_package_never_imports_brain_internals(self):
        checked = list((REPO_ROOT / "ingress" / "integration").glob("*.py"))
        checked.extend((REPO_ROOT / "sezar" / "integration").glob("*.py"))
        checked.append(REPO_ROOT / "sezar" / "__init__.py")
        checked.append(EXAMPLES / "synthetic_external_app.py")
        self.assertGreaterEqual(len(checked), 5)
        for path in checked:
            source = path.read_text(encoding="utf-8")
            for forbidden in ("import rc3", "from rc3", "import brain", "from brain",
                              "import sqlite3", "from sqlite3"):
                self.assertNotIn(forbidden, source,
                                 f"{path.name} must not import Brain internals ({forbidden!r})")

    def test_12_submission_status_reads_the_durable_record(self):
        batch = "readiness-12"
        raw = self.app.build_batch(batch)
        outcome = self.app.run_full_cycle(batch, raw=raw)
        record = self.app.client.submission_status(outcome["submission_idempotency_key"])
        self.assertIsNotNone(record)
        self.assertEqual(record["contract"], "sezar.integration.submission/v1")
        self.assertEqual(record["status"], "ACCEPTED")
        self.assertEqual(record["request_id"], outcome["request_id"])
        self.assertIsInstance(record["attempts"], int)
        self.assertIsNone(
            self.app.client.submission_status("0" * 64))


if __name__ == "__main__":
    unittest.main()
