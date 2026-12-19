"""Authenticated submission of prepared handoffs through the official Brain CLI entry point.

Every Brain-side effect is produced by the versioned NONPROD CLI
(``python -m rc3.independent``), which performs token authentication, brain.cli/v1
contract validation, entitlement checks and governance, then dispatches through
``rc3.independent.__main__.invoke``. This module never opens a Brain database,
never imports the Brain runtime, and never bypasses governance.

The submitter records the handoff lifecycle (PREPARED -> AUTHORIZED -> SUBMITTED ->
ACCEPTED / REJECTED / FAILED / RECONCILIATION_REQUIRED), keeps an idempotency-keyed
submission record so retries cannot create duplicate effects, and refuses automatic
resubmission after an unknown outcome until an explicit reconciliation against the
Brain governance audit has resolved it.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import RLock
from typing import Mapping, Protocol

from ..integrity import HashChainAuditLog, canonical_json, sha256_bytes
from .lifecycle import classify_observed_outcome
from .prepare import HandoffError


class BrainCliError(RuntimeError):
    """The official Brain CLI answered with a failure, or its reply was unusable."""

    def __init__(self, message, *, actor=None, operation=None, error_type=None, body=None, stderr=""):
        super().__init__(message)
        self.actor = actor
        self.operation = operation
        self.error_type = error_type
        self.body = body
        self.stderr = stderr


class BrainCliTimeout(BrainCliError):
    """No reply was observed before the deadline: the outcome is unknown."""


@dataclass
class BrainCliClient:
    """Spawns the official Brain CLI per call with real per-actor token authentication.

    ``tokens`` maps principal name to its bearer token; the Brain compares the
    SHA-256 of the presented token against ``principals.json`` and fails closed.
    """

    directory: str | Path
    runtime_path: str | Path
    tokens: Mapping[str, str]
    python_executable: str = field(default_factory=lambda: sys.executable)
    timeout_seconds: float = 120.0

    def call(self, actor, request, *, require_ok=True, initialize=False):
        token = self.tokens.get(actor) if isinstance(actor, str) else None
        if not isinstance(token, str) or len(token) < 32:
            raise BrainCliError("no usable credential configured for principal",
                                actor=actor, operation=request.get("operation") if isinstance(request, dict) else None)
        if not isinstance(request, dict) or request.get("contract") != "brain.cli/v1":
            raise BrainCliError("request is not a brain.cli/v1 envelope", actor=actor)
        operation = request.get("operation")
        command = [self.python_executable, "-m", "rc3.independent",
                   "--directory", str(self.directory), "--actor", str(actor)]
        if initialize:
            command.append("--initialize")
        environment = dict(os.environ)
        environment["SEZAR_BRAIN_TOKEN"] = token
        try:
            completed = subprocess.run(
                command, input=json.dumps(request), capture_output=True, text=True,
                cwd=str(self.runtime_path), env=environment, timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            raise BrainCliTimeout("Brain CLI did not reply before the deadline",
                                  actor=actor, operation=operation) from exc
        body = self._parse(completed, actor=actor, operation=operation)
        if require_ok and body.get("ok") is not True:
            raise BrainCliError("Brain CLI rejected the request", actor=actor, operation=operation,
                                error_type=body.get("error"), body=body, stderr=completed.stderr[-2000:])
        return body

    @staticmethod
    def _parse(completed, *, actor, operation):
        for line in reversed(completed.stdout.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    body = json.loads(line)
                except ValueError:
                    break
                if isinstance(body, dict) and body.get("contract") == "brain.cli/v1":
                    return body
                break
        raise BrainCliError("Brain CLI produced no brain.cli/v1 reply", actor=actor, operation=operation,
                            stderr=(completed.stderr or "")[-2000:] + (completed.stdout or "")[-2000:])


class SubmissionRegistry(Protocol):
    """Durable-by-contract store keyed by the artifact's submission idempotency key."""

    def get(self, key: str) -> dict | None: ...
    def put(self, key: str, record: dict) -> None: ...
    def find_by_request_id(self, request_id: str) -> tuple[str, dict] | None: ...


class MemorySubmissionRegistry:
    """Process-local reference registry (not restart-safe)."""

    def __init__(self):
        self._records: dict[str, dict] = {}
        self._lock = RLock()

    def get(self, key):
        with self._lock:
            value = self._records.get(key)
            return deepcopy(value) if value is not None else None

    def put(self, key, record):
        with self._lock:
            self._records[key] = deepcopy(record)

    def find_by_request_id(self, request_id):
        if not isinstance(request_id, str) or not request_id:
            return None
        with self._lock:
            for key, value in self._records.items():
                if value.get("request_id") == request_id:
                    return key, deepcopy(value)
        return None


class JsonFileSubmissionRegistry:
    """Restart-safe JSON journal written atomically with owner-only permissions.

    Every read and write is guarded by an advisory ``flock`` on a sidecar lock
    file, so concurrent writers in separate processes serialize their
    read-modify-write cycles instead of silently dropping each other's records.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = RLock()
        self._lock_path = self.path.with_name(self.path.name + ".lock")

    @contextmanager
    def _file_lock(self, *, exclusive: bool):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self._lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            # os.open's mode only applies at creation; enforce it on pre-existing
            # sidecars as well so a permissive umask/old file cannot weaken custody.
            os.fchmod(descriptor, 0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)

    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise HandoffError("SUBMISSION", "REGISTRY_UNREADABLE",
                               "submission registry exists but cannot be read") from exc
        if not isinstance(raw, dict) or raw.get("contract") != "sezar.submission-journal/v1":
            raise HandoffError("SUBMISSION", "REGISTRY_UNREADABLE",
                               "submission registry does not match the journal contract")
        return raw.get("records", {})

    def get(self, key):
        with self._lock, self._file_lock(exclusive=False):
            value = self._load().get(key)
            return deepcopy(value) if value is not None else None

    def find_by_request_id(self, request_id):
        if not isinstance(request_id, str) or not request_id:
            return None
        with self._lock, self._file_lock(exclusive=False):
            for key, value in self._load().items():
                if isinstance(value, dict) and value.get("request_id") == request_id:
                    return key, deepcopy(value)
        return None

    def put(self, key, record):
        with self._lock, self._file_lock(exclusive=True):
            records = self._load()
            records[key] = deepcopy(record)
            payload = json.dumps({"contract": "sezar.submission-journal/v1", "records": records},
                                 ensure_ascii=False, sort_keys=True)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_name(self.path.name + ".tmp")
            descriptor = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
            try:
                os.fchmod(descriptor, 0o600)
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
            os.replace(temporary, self.path)
            # Persist the rename itself so a crash cannot lose the committed record.
            directory_descriptor = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_descriptor)
            except OSError:
                pass
            finally:
                os.close(directory_descriptor)


class HandoffSubmitter:
    """Controlled, idempotent handoff execution against the official Brain CLI.

    Lifecycle vocabulary comes from ``lifecycle.STATUSES``. Approval is a real,
    independent Brain governance approval by a different principal; this class never
    approves with the requester's identity and never fabricates a Brain response.

    Credential custody: when ``approver_client`` is supplied it must hold only the
    approver's credential, so the requester's session never possesses the approval
    token. Without it the legacy single-client layout is used (still with distinct
    requester/approver principals — the Brain refuses self-approval regardless).
    """

    def __init__(self, client: BrainCliClient, *, requester: str, registry: SubmissionRegistry,
                 approver: str | None = None, approver_client: BrainCliClient | None = None,
                 reconciler: str | None = None,
                 audit: HashChainAuditLog | None = None, clock=None):
        if not isinstance(requester, str) or not requester:
            raise ValueError("a requester principal is required")
        if approver is not None:
            if not isinstance(approver, str) or not approver:
                raise ValueError("approver must be a principal name")
            if approver == requester:
                raise ValueError("the requester principal can never be the approver")
            if approver_client is not None:
                tokens = getattr(approver_client, "tokens", None)
                if not isinstance(tokens, Mapping) or approver not in tokens:
                    raise ValueError("approver_client must hold the approver's credential")
                if requester in tokens:
                    raise ValueError("approver_client must not hold the requester's credential")
        elif approver_client is not None:
            raise ValueError("approver_client requires an approver principal")
        self.client = client
        self.requester = requester
        self.approver = approver
        self.approver_client = approver_client
        self.reconciler = reconciler or approver
        self.registry = registry
        self.audit = audit or HashChainAuditLog()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    # ------------------------------------------------------------------ helpers

    def _now(self) -> str:
        return self.clock().astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

    def _audit_event(self, event, artifact, *, record=None, stage=None, code=None):
        self.audit.append({
            "event_type": event,
            "recorded_at": self._now(),
            "handoff_id": artifact.get("handoff_id"),
            "submission_idempotency_key": artifact.get("submission_idempotency_key"),
            "request_id": (record or {}).get("request_id"),
            "handoff_status": (record or {}).get("handoff_status"),
            "stage": stage,
            "reason_code": code,
        })

    @staticmethod
    def _validate_artifact(artifact):
        if (not isinstance(artifact, dict) or artifact.get("contract") != "sezar.handoff/v1"
                or artifact.get("handoff_status") != "PREPARED"):
            raise HandoffError("SUBMISSION", "INVALID_ARTIFACT",
                               "only a PREPARED sezar.handoff/v1 artifact can be submitted")
        request = artifact.get("cli_request")
        if (not isinstance(request, dict) or request.get("contract") != "brain.cli/v1"
                or request.get("operation") != "governance_request"):
            raise HandoffError("SUBMISSION", "INVALID_ARTIFACT", "artifact does not carry a governance_request")
        if sha256_bytes(canonical_json(request)) != artifact.get("request_sha256"):
            raise HandoffError("SUBMISSION", "INVALID_ARTIFACT", "artifact request fingerprint mismatch")

    def _new_record(self, artifact) -> dict:
        stamp = self._now()
        return {
            "contract": "sezar.handoff-submission-record/v1",
            "submission_idempotency_key": artifact["submission_idempotency_key"],
            "handoff_id": artifact["handoff_id"],
            "request_sha256": artifact["request_sha256"],
            "handoff_status": "PREPARED",
            "governance_status": "NOT_REQUESTED",
            "request_id": None,
            "request_fingerprint": None,
            "policy_id": None,
            "policy_version": None,
            "approvals_required": None,
            "approval": None,
            "execution_receipt": None,
            "brain_response": None,
            "brain_error": None,
            "attempts": [],
            "transitions": [{"status": "PREPARED", "at": stamp}],
            "created_at": stamp,
            "updated_at": stamp,
        }

    @staticmethod
    def _transition(record, status):
        if record["handoff_status"] != status:
            record["handoff_status"] = status
            record["transitions"].append({"status": status, "at": None})

    def _save(self, artifact, record):
        record["updated_at"] = self._now()
        for entry in record["transitions"]:
            if entry["at"] is None:
                entry["at"] = record["updated_at"]
        self.registry.put(artifact["submission_idempotency_key"], record)

    def _outcome(self, record, *, deduplicated=False):
        return {
            "contract": "sezar.handoff-submission/v1",
            "handoff_id": record["handoff_id"],
            "submission_idempotency_key": record["submission_idempotency_key"],
            "handoff_status": record["handoff_status"],
            "governance_status": record.get("governance_status"),
            "awaiting_approval": (record["handoff_status"] == "PREPARED"
                                  and record.get("governance_status") == "PENDING_APPROVAL"),
            "request_id": record.get("request_id"),
            "execution_receipt": record.get("execution_receipt"),
            "brain_response": record.get("brain_response"),
            "brain_error": record.get("brain_error"),
            "approval": record.get("approval"),
            "attempts": len(record.get("attempts", [])),
            "deduplicated": deduplicated,
            "updated_at": record.get("updated_at"),
        }

    def _audit_state(self, request_id, *, page_size=1000, max_pages=10000) -> dict:
        """Read the authoritative governance audit for one request through the CLI.

        Pages forward with ``after_sequence`` until the request's events are found
        or the chain head is reached, so correctness never depends on the whole
        audit fitting into a single page. Fails closed if pagination cannot
        advance or the page budget is exhausted rather than guessing an outcome.
        """
        after_sequence = 0
        matched: list[dict] = []
        integrity = None
        pages = 0
        while True:
            body = self.client.call(self.reconciler, {
                "contract": "brain.cli/v1", "operation": "governance_audit_read",
                "input": {"after_sequence": after_sequence, "limit": page_size}})
            result = body.get("result") or {}
            events = result.get("events") or []
            integrity = result.get("integrity")
            for event in events:
                if event.get("entity_type") == "REQUEST" and event.get("entity_id") == request_id:
                    matched.append(event)
            if len(events) < page_size:
                break
            last_sequence = events[-1].get("sequence")
            if not isinstance(last_sequence, int) or last_sequence <= after_sequence:
                raise BrainCliError("governance audit pagination did not advance",
                                    actor=self.reconciler, operation="governance_audit_read")
            after_sequence = last_sequence
            pages += 1
            if pages >= max_pages:
                raise BrainCliError("governance audit scan exceeded the page budget before reaching the chain head",
                                    actor=self.reconciler, operation="governance_audit_read")
        latest = matched[-1] if matched else None
        return {"state": latest.get("state") if latest else None,
                "events": matched,
                "integrity": integrity}

    @staticmethod
    def _event_details(event) -> dict:
        details = event.get("details")
        if isinstance(details, str):
            try:
                parsed = json.loads(details)
            except ValueError:
                return {}
            return parsed if isinstance(parsed, dict) else {}
        return details if isinstance(details, dict) else {}

    def _apply_probe(self, record, probe) -> str:
        """Fold an authoritative audit observation into the local record."""
        state = probe.get("state")
        if state == "EXECUTED":
            receipt = None
            for event in probe["events"]:
                if event.get("state") == "EXECUTED":
                    receipt = self._event_details(event).get("execution_receipt") or receipt
            record["execution_receipt"] = receipt
            record["brain_response"] = None
            self._transition(record, "ACCEPTED")
            self._audit_event("HANDOFF_SUBMISSION_ACCEPTED", record, record=record,
                              stage="RECONCILIATION", code="EXECUTED_CONFIRMED")
            return "ACCEPTED"
        if state == "EXECUTION_FAILED":
            record["request_id"] = None
            record["governance_status"] = "EXECUTION_FAILED"
            self._transition(record, "FAILED")
            return "FAILED"
        if state in ("APPROVED", "VALIDATED"):
            record["governance_status"] = state
            self._transition(record, "AUTHORIZED")
            return "AUTHORIZED"
        if state == "PENDING_APPROVAL":
            record["governance_status"] = "PENDING_APPROVAL"
            self._transition(record, "PREPARED")
            return "PREPARED"
        if state == "REJECTED":
            record["request_id"] = None
            record["governance_status"] = "REJECTED"
            self._transition(record, "REJECTED")
            return "REJECTED"
        if state in ("EXPIRED", "CANCELLED", "REVOKED"):
            record["request_id"] = None
            record["governance_status"] = state
            self._transition(record, "FAILED")
            return "FAILED"
        # No governance event at all: the request identity cannot be proven.
        record["request_id"] = None
        self._transition(record, "FAILED")
        return "FAILED"

    # ------------------------------------------------------------ public surface

    def approve_request(self, request_id: str, *, reason: str) -> dict:
        """Record an independent management approval for one pending request.

        The approval is issued with the approver principal's credential — through
        ``approver_client`` when separate custody is configured, so the requester's
        session never possesses the approval token. The Brain independently refuses
        any attempt by the requester to approve their own request. Idempotent when
        the request is already APPROVED or the handoff already ACCEPTED.
        """
        if not isinstance(request_id, str) or not request_id:
            raise HandoffError("SUBMISSION", "INVALID_REQUEST",
                               "a governance request id is required")
        if not isinstance(reason, str) or not reason.strip():
            raise HandoffError("SUBMISSION", "APPROVAL_REASON_REQUIRED",
                               "an approval reason is required")
        if self.approver is None:
            raise HandoffError("SUBMISSION", "APPROVER_NOT_CONFIGURED",
                               "no approver principal is configured")
        found = self.registry.find_by_request_id(request_id)
        if found is None:
            raise HandoffError("SUBMISSION", "UNKNOWN_SUBMISSION",
                               "no submission record references this request")
        key, record = found
        scope = {"handoff_id": record.get("handoff_id"), "submission_idempotency_key": key}
        governance = record.get("governance_status")
        status = record.get("handoff_status")
        if governance == "APPROVED" or status == "ACCEPTED":
            return self._outcome(record, deduplicated=(status == "ACCEPTED"))
        if status == "REJECTED" or governance == "REJECTED":
            raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                               "the Brain rejected this handoff; a corrected new batch is required")
        if governance != "PENDING_APPROVAL" or not record.get("request_id"):
            raise HandoffError("SUBMISSION", "NOT_AWAITING_APPROVAL",
                               "the submission is not awaiting approval")
        client = self.approver_client or self.client
        try:
            body = client.call(self.approver, {
                "contract": "brain.cli/v1", "operation": "governance_approve",
                "input": {"request_id": request_id, "reason": reason}})
        except BrainCliError as exc:
            # A denial is a management decision; it never changes the lifecycle state.
            record["brain_error"] = exc.error_type or type(exc).__name__
            self._save(scope, record)
            raise
        result = body.get("result") or {}
        record["approval"] = {"approver": self.approver, "reason": reason,
                              "recorded_at": self._now(), "approval_count": result.get("approval_count")}
        record["governance_status"] = result.get("status")
        if record["governance_status"] == "APPROVED":
            self._transition(record, "AUTHORIZED")
            self._audit_event("HANDOFF_SUBMISSION_AUTHORIZED", scope, record=record,
                              stage="AUTHORIZATION", code="INDEPENDENT_APPROVAL")
        self._save(scope, record)
        return self._outcome(record)

    def submit(self, artifact, *, approval_reason=None) -> dict:
        """Drive the handoff as far as the current state allows; idempotent by key.

        Creates the governed Brain request, records an independent approval when one
        is required (approver principal, never the requester), executes through the
        official CLI, and captures the actual Brain response. An already-ACCEPTED
        submission returns the recorded outcome without contacting the Brain.
        """
        self._validate_artifact(artifact)
        key = artifact["submission_idempotency_key"]
        record = self.registry.get(key)
        if record is None:
            record = self._new_record(artifact)
        elif record.get("request_sha256") != artifact["request_sha256"]:
            raise HandoffError("SUBMISSION", "HANDOFF_IDEMPOTENCY_CONFLICT",
                               "submission key already used for a different request")
        status = record["handoff_status"]
        if status == "ACCEPTED":
            self._audit_event("HANDOFF_SUBMISSION_DEDUPLICATED", artifact, record=record, code="ALREADY_ACCEPTED")
            return self._outcome(record, deduplicated=True)
        if status == "RECONCILIATION_REQUIRED":
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "the previous attempt has an unknown outcome; call reconcile() before retrying")
        if status == "REJECTED":
            raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                               "the Brain rejected this handoff; a corrected new batch is required")

        # Resume after an interrupted or failed attempt: ask the Brain what really happened.
        if record.get("request_id") and status in ("SUBMITTED", "FAILED"):
            resolved = self._apply_probe(record, self._audit_state(record["request_id"]))
            self._save(artifact, record)
            if resolved == "ACCEPTED":
                return self._outcome(record, deduplicated=True)
            if resolved == "REJECTED":
                raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                                   "the Brain rejected this handoff; a corrected new batch is required")
            status = record["handoff_status"]

        if not record.get("request_id"):
            try:
                body = self.client.call(self.requester, artifact["cli_request"])
            except BrainCliError as exc:
                record["brain_error"] = exc.error_type or type(exc).__name__
                self._transition(record, "FAILED")
                self._audit_event("HANDOFF_SUBMISSION_FAILED", artifact, record=record,
                                  stage="REQUEST", code=record["brain_error"])
                self._save(artifact, record)
                return self._outcome(record)
            result = body.get("result") or {}
            record["request_id"] = result.get("request_id")
            record["request_fingerprint"] = result.get("request_fingerprint")
            record["policy_id"] = result.get("policy_id")
            record["policy_version"] = result.get("policy_version")
            record["approvals_required"] = result.get("approvals_required")
            record["governance_status"] = result.get("status")
            record["attempts"].append({"attempt": len(record["attempts"]) + 1,
                                       "request_id": record["request_id"],
                                       "step": "governance_request", "at": self._now()})
            if record["governance_status"] == "VALIDATED":
                # Policy authorizes without approval: this is the authorization receipt.
                record["governance_status"] = "VALIDATED"
                self._transition(record, "AUTHORIZED")
                self._audit_event("HANDOFF_SUBMISSION_AUTHORIZED", artifact, record=record,
                                  stage="AUTHORIZATION", code="POLICY_VALIDATED")
            else:
                self._audit_event("HANDOFF_SUBMISSION_REQUESTED", artifact, record=record,
                                  stage="REQUEST", code=str(record["governance_status"]))
            self._save(artifact, record)
            status = record["handoff_status"]

        if record.get("governance_status") == "PENDING_APPROVAL":
            if approval_reason is None or self.approver is None:
                self._save(artifact, record)
                return self._outcome(record)
            self.approve_request(record["request_id"], reason=approval_reason)
            record = self.registry.get(key)
            if record.get("governance_status") != "APPROVED":
                return self._outcome(record)
            status = record["handoff_status"]

        if status != "AUTHORIZED":
            self._save(artifact, record)
            return self._outcome(record)

        return self._execute(artifact, record)

    def _execute(self, artifact, record) -> dict:
        record["attempts"].append({"attempt": len(record["attempts"]) + 1,
                                   "request_id": record["request_id"],
                                   "step": "governance_execute", "at": self._now()})
        # Write-ahead: a crash after this point resumes through audit reconciliation.
        self._transition(record, "SUBMITTED")
        self._audit_event("HANDOFF_SUBMISSION_SUBMITTED", artifact, record=record,
                          stage="SUBMISSION", code="TRANSMITTED")
        self._save(artifact, record)
        try:
            body = self.client.call(self.requester, {
                "contract": "brain.cli/v1", "operation": "governance_execute",
                "input": {"request_id": record["request_id"]}})
        except BrainCliTimeout:
            classification = classify_observed_outcome("TIMEOUT")
            record["brain_error"] = "TIMEOUT"
            self._transition(record, classification["recommended_status"])
            self._audit_event("HANDOFF_SUBMISSION_RECONCILIATION_REQUIRED", artifact, record=record,
                              stage="SUBMISSION", code="TIMEOUT")
            self._save(artifact, record)
            return self._outcome(record)
        except BrainCliError as exc:
            # A definite failure reply: confirm against the governance audit whether
            # any effect was committed before deciding whether a retry is allowed.
            probe = self._audit_state(record["request_id"])
            resolved = self._apply_probe(record, probe)
            record["brain_error"] = exc.error_type or type(exc).__name__
            if resolved != "ACCEPTED":
                self._transition(record, "FAILED")
            self._audit_event("HANDOFF_SUBMISSION_FAILED", artifact, record=record,
                              stage="EXECUTION", code=record["brain_error"])
            self._save(artifact, record)
            return self._outcome(record)
        result = body.get("result") or {}
        if result.get("status") == "EXECUTED":
            record["execution_receipt"] = result.get("execution_receipt")
            record["brain_response"] = body
            record["brain_error"] = None
            self._transition(record, "ACCEPTED")
            self._audit_event("HANDOFF_SUBMISSION_ACCEPTED", artifact, record=record,
                              stage="OUTCOME", code="EXECUTED")
            self._save(artifact, record)
            return self._outcome(record)
        record["brain_error"] = "UNEXPECTED_STATUS"
        self._transition(record, "FAILED")
        self._audit_event("HANDOFF_SUBMISSION_FAILED", artifact, record=record,
                          stage="EXECUTION", code="UNEXPECTED_STATUS")
        self._save(artifact, record)
        return self._outcome(record)

    def reconcile(self, artifact) -> dict:
        """Resolve an unknown outcome against the authoritative Brain governance audit.

        Automatic retry stays prohibited until this call observes a definite state.
        """
        self._validate_artifact(artifact)
        key = artifact["submission_idempotency_key"]
        record = self.registry.get(key)
        if record is None:
            raise HandoffError("SUBMISSION", "UNKNOWN_SUBMISSION",
                               "no submission record exists for this idempotency key")
        if record["handoff_status"] == "ACCEPTED":
            return self._outcome(record, deduplicated=True)
        if not record.get("request_id"):
            self._transition(record, "FAILED")
            self._save(artifact, record)
            return self._outcome(record)
        try:
            probe = self._audit_state(record["request_id"])
        except BrainCliError:
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._audit_event("HANDOFF_SUBMISSION_RECONCILIATION_REQUIRED", artifact, record=record,
                              stage="RECONCILIATION", code="AUDIT_UNAVAILABLE")
            self._save(artifact, record)
            return self._outcome(record)
        self._apply_probe(record, probe)
        if record["handoff_status"] != "RECONCILIATION_REQUIRED":
            self._audit_event("HANDOFF_SUBMISSION_RECONCILED", artifact, record=record,
                              stage="RECONCILIATION", code=str(probe.get("state")))
        self._save(artifact, record)
        return self._outcome(record)
