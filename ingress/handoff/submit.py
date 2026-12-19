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
from functools import wraps
from dataclasses import dataclass, field
from datetime import datetime, timezone
try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX hosts
    fcntl = None
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import RLock, local
from typing import Mapping, Protocol

from ..durable import DurableIsolationError, DurableJsonRegistry, DurableStateError
from ..integrity import HashChainAuditLog, canonical_json, sha256_bytes
from .lifecycle import classify_observed_outcome
from .prepare import HandoffError


class BrainCliError(RuntimeError):
    """The official Brain CLI answered with a failure, or its reply was unusable."""

    def __init__(self, message, *, actor=None, operation=None, error_type=None, body=None, stderr="",
                 outcome_unknown=False):
        super().__init__(message)
        self.actor = actor
        self.operation = operation
        self.error_type = error_type
        self.body = body
        self.stderr = stderr
        # A syntactically valid Brain error response is a definite refusal.  A
        # missing/unparseable response or a timeout is not proof of non-execution.
        self.outcome_unknown = bool(outcome_unknown)


class BrainCliTimeout(BrainCliError):
    """No reply was observed before the deadline: the outcome is unknown."""

    def __init__(self, message, **kwargs):
        kwargs["outcome_unknown"] = True
        super().__init__(message, **kwargs)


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
        except OSError as exc:
            raise BrainCliError("Brain CLI could not be executed; transmission outcome is unknown",
                                actor=actor, operation=operation, outcome_unknown=True) from exc
        body = self._parse(completed, actor=actor, operation=operation)
        if require_ok and body.get("ok") is not True:
            # Only an explicit JSON false is a definite Brain refusal.  A missing
            # or malformed ok field is an unusable response and remains unknown.
            unknown = body.get("ok") is not False
            raise BrainCliError("Brain CLI rejected the request", actor=actor, operation=operation,
                                error_type=body.get("error"), body=body, stderr=completed.stderr[-2000:],
                                outcome_unknown=unknown)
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
                            stderr=(completed.stderr or "")[-2000:] + (completed.stdout or "")[-2000:],
                            outcome_unknown=True)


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
        self._local = local()

    @contextmanager
    def operation_lock(self):
        """Reentrant process-local lock for the legacy in-memory registry."""
        with self._lock:
            depth = getattr(self._local, "depth", 0)
            self._local.depth = depth + 1
            try:
                yield
            finally:
                self._local.depth = depth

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

    def __init__(self, path: str | Path, *, application_id: str | None = None,
                 application_binding: str | None = None,
                 allow_legacy_migration: bool = False):
        self.path = Path(path)
        self._lock = RLock()
        self._lock_path = self.path.with_name(self.path.name + ".lock")
        self._operation_lock_path = self.path.with_name(self.path.name + ".operation.lock")
        self._local = local()
        self._durable = None
        if application_id is not None or application_binding is not None:
            if application_id is None or application_binding is None:
                raise ValueError("application_id and application_binding must be supplied together")
            self._durable = DurableJsonRegistry(
                self.path, contract="sezar.submission-journal/v1",
                application_id=application_id, application_binding=application_binding,
                namespace="submission", allow_legacy_migration=allow_legacy_migration)

    @contextmanager
    def operation_lock(self):
        """Lock a complete operation, including across independent processes."""
        if self._durable is not None:
            with self._durable.operation_lock():
                yield
            return
        if fcntl is None:
            raise HandoffError("SUBMISSION", "DURABLE_LOCK_UNSUPPORTED",
                               "durable operation locking is unavailable on this platform")
        with self._lock:
            depth = getattr(self._local, "operation_depth", 0)
            if depth:
                self._local.operation_depth = depth + 1
                try:
                    yield
                finally:
                    self._local.operation_depth = depth
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(self._operation_lock_path,
                                 os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                os.fchmod(descriptor, 0o600)
                fcntl.flock(descriptor, fcntl.LOCK_EX)
                self._local.operation_depth = 1
                try:
                    yield
                finally:
                    self._local.operation_depth = 0
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
                os.close(descriptor)

    def validate(self) -> None:
        if self._durable is not None:
            self._durable.validate()
        else:
            with self._lock, self._file_lock(exclusive=False):
                self._load()

    def ensure_application_identity(self) -> None:
        if self._durable is None:
            raise HandoffError("SUBMISSION", "APPLICATION_IDENTITY_REQUIRED",
                               "application-bound registry was not configured")
        self._durable.ensure_application_identity()

    def correlation_ids(self) -> set[str]:
        if self._durable is not None:
            return self._durable.correlation_ids()
        return set()

    @contextmanager
    def _file_lock(self, *, exclusive: bool):
        if fcntl is None:
            raise HandoffError("SUBMISSION", "DURABLE_LOCK_UNSUPPORTED",
                               "durable file locking is unavailable on this platform")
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
        if self._durable is not None:
            return self._durable.get(key)
        with self._lock, self._file_lock(exclusive=False):
            value = self._load().get(key)
            return deepcopy(value) if value is not None else None

    def find_by_request_id(self, request_id):
        if self._durable is not None:
            return self._durable.find_by_request_id(request_id)
        if not isinstance(request_id, str) or not request_id:
            return None
        with self._lock, self._file_lock(exclusive=False):
            for key, value in self._load().items():
                if isinstance(value, dict) and value.get("request_id") == request_id:
                    return key, deepcopy(value)
        return None

    def put(self, key, record):
        if self._durable is not None:
            self._durable.put(key, record)
            return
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


def _operation_locked(method):
    """Run a submit/approve/reconcile operation under the registry's file lock."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        lock = getattr(self.registry, "operation_lock", None)
        if lock is None:
            return method(self, *args, **kwargs)
        with lock():
            return method(self, *args, **kwargs)
    return wrapped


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
                 audit: HashChainAuditLog | None = None, clock=None,
                 application_id: str | None = None, application_binding: str | None = None):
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
        if bool(application_id) != bool(application_binding):
            raise ValueError("application_id and application_binding must be supplied together")
        self.application_id = application_id
        self.application_binding = application_binding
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
            "correlation_id": artifact["cli_request"]["input"].get("correlation_id"),
            "request_sha256": artifact["request_sha256"],
            "source_id": artifact.get("source_id"),
            "company_id": artifact.get("company_id"),
            "application_id": getattr(self, "application_id", None),
            "application_binding": getattr(self, "application_binding", None),
            "requester_principal": getattr(self, "requester", None),
            "approver_principal": getattr(self, "approver", None),
            "reconciler_principal": getattr(self, "reconciler", None),
            # This marker is committed before the first governance_request call.
            # It is what prevents a retry after a lost response or restart from
            # filing a second authoritative request.
            "request_attempted": False,
            "outcome_known": True,
            "execution_attempted": False,
            "execution_outcome_known": True,
            "approval_attempted": False,
            "approval_outcome_known": True,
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

    def _validate_record(self, artifact, record):
        """Fail closed when durable state does not match this exact operation."""
        if not isinstance(record, dict):
            raise HandoffError("SUBMISSION", "REGISTRY_INCOMPATIBLE",
                               "submission record is not an object")
        if record.get("request_sha256") != artifact.get("request_sha256"):
            raise HandoffError("SUBMISSION", "HANDOFF_IDEMPOTENCY_CONFLICT",
                               "submission key already used for a different request")
        if (not isinstance(record.get("attempts"), list)
                or not isinstance(record.get("transitions"), list)
                or record.get("handoff_status") not in {
                    "RECEIVED", "VALIDATED", "MAPPED", "PREPARED", "AUTHORIZED", "SUBMITTED",
                    "ACCEPTED", "REJECTED", "FAILED", "RECONCILIATION_REQUIRED"}):
            raise HandoffError("SUBMISSION", "REGISTRY_INCOMPATIBLE",
                               "durable operation lifecycle fields are invalid")
        if record.get("request_id") is not None and not isinstance(record.get("request_id"), str):
            raise HandoffError("SUBMISSION", "REGISTRY_INCOMPATIBLE",
                               "durable request identity is invalid")
        for name in ("outcome_known", "execution_attempted", "execution_outcome_known",
                     "approval_attempted", "approval_outcome_known"):
            if name in record and not isinstance(record[name], bool):
                raise HandoffError("SUBMISSION", "REGISTRY_INCOMPATIBLE",
                                   f"durable operation flag {name} is invalid")
        if getattr(self, "application_id", None) is None:
            return
        expected = {
            "application_id": self.application_id,
            "application_binding": getattr(self, "application_binding", None),
            "requester_principal": getattr(self, "requester", None),
            "approver_principal": getattr(self, "approver", None),
            "reconciler_principal": getattr(self, "reconciler", None),
            "source_id": artifact.get("source_id"),
            "company_id": artifact.get("company_id"),
            "correlation_id": artifact["cli_request"]["input"].get("correlation_id"),
        }
        for name, value in expected.items():
            if record.get(name) != value:
                raise HandoffError("SUBMISSION", "APPLICATION_BINDING_CHANGED",
                                   f"durable operation identity does not match {name}")
        if not isinstance(record.get("request_attempted"), bool):
            raise HandoffError("SUBMISSION", "REGISTRY_INCOMPATIBLE",
                               "durable operation has no valid pre-request invocation state")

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
            "application_id": record.get("application_id"),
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

    def _audit_state_by_correlation(self, correlation_id: str, *, page_size=1000,
                                    max_pages=10000) -> dict:
        """Recover a request identity from the authoritative correlation audit.

        Brain does not deduplicate ``governance_request`` by correlation ID.  The
        SDK therefore uses this read-only recovery path instead of resending the
        request.  Multiple request IDs for one correlation are ambiguous and
        fail closed rather than selecting one arbitrarily.
        """
        if not isinstance(correlation_id, str) or not correlation_id:
            raise BrainCliError("a correlation ID is required", outcome_unknown=True)
        after_sequence = 0
        matched: dict[str, list[dict]] = {}
        integrity = None
        pages = 0
        while True:
            body = self.client.call(self.reconciler, {
                "contract": "brain.cli/v1", "operation": "governance_audit_read",
                "input": {"after_sequence": after_sequence, "limit": page_size}})
            result = body.get("result") or {}
            events = result.get("events") or []
            if not isinstance(events, list):
                raise BrainCliError("governance audit returned invalid events", outcome_unknown=True)
            integrity = result.get("integrity")
            for event in events:
                if not isinstance(event, dict) or event.get("entity_type") != "REQUEST":
                    continue
                details = self._event_details(event)
                if details.get("correlation_id") != correlation_id:
                    continue
                request_id = event.get("entity_id")
                if not isinstance(request_id, str) or not request_id:
                    raise BrainCliError("correlated audit event has no request ID", outcome_unknown=True)
                matched.setdefault(request_id, []).append(event)
            if len(events) < page_size:
                break
            last_sequence = events[-1].get("sequence")
            if not isinstance(last_sequence, int) or last_sequence <= after_sequence:
                raise BrainCliError("governance audit pagination did not advance",
                                    actor=self.reconciler, operation="governance_audit_read",
                                    outcome_unknown=True)
            after_sequence = last_sequence
            pages += 1
            if pages >= max_pages:
                raise BrainCliError("governance audit scan exceeded the page budget",
                                    actor=self.reconciler, operation="governance_audit_read",
                                    outcome_unknown=True)
        if len(matched) > 1:
            raise BrainCliError("multiple Brain requests share one correlation ID",
                                error_type="AMBIGUOUS_CORRELATION", outcome_unknown=True)
        if not matched:
            return {"state": None, "events": [], "integrity": integrity, "request_id": None}
        request_id, request_events = next(iter(matched.items()))
        latest = request_events[-1]
        details = self._event_details(latest)
        return {"state": latest.get("state"), "events": request_events,
                "integrity": integrity, "request_id": request_id,
                "request_fingerprint": details.get("request_fingerprint"),
                "policy_id": details.get("policy_id"), "policy_version": details.get("policy_version"),
                "approvals_required": details.get("required_approvals")}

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

    def _validate_probe_ownership(self, record, probe) -> None:
        """Ensure an authoritative request belongs to this operation's application."""
        if self.application_id is None or not probe.get("events"):
            return
        expected = record.get("correlation_id")
        events = probe.get("events")
        if not isinstance(expected, str) or not expected or not isinstance(events, list):
            raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                               "authoritative request events have no owned correlation identity")
        for event in events:
            if not isinstance(event, dict):
                raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                                   "authoritative request event is malformed")
            raw_details = event.get("details")
            if isinstance(raw_details, str):
                try:
                    details = json.loads(raw_details)
                except (TypeError, ValueError):
                    raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                       "authoritative event details are malformed") from None
            else:
                details = raw_details
            if not isinstance(details, dict):
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "authoritative event details are malformed")
            observed = details.get("correlation_id")
            if observed != expected:
                raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                                   "authoritative request events belong to another application")

    def _approval_evidence_from_probe(self, record, probe) -> dict:
        """Derive approval evidence exclusively from one authoritative event.

        Recovery must never use the retry's reason, the configured approver, or
        a locally generated timestamp as a substitute for Brain evidence.  A
        missing, malformed, conflicting, or ambiguous event is not approval
        evidence and therefore fails closed.
        """
        self._validate_probe_ownership(record, probe)
        events = probe.get("events")
        if events is None:
            events = []
        if not isinstance(events, list):
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval audit events are malformed")
        recorded = [event for event in events
                    if isinstance(event, dict) and event.get("state") == "APPROVAL_RECORDED"]
        if len(recorded) != 1:
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval recovery requires exactly one approval event")
        event = recorded[0]
        if (not isinstance(record.get("request_id"), str) or not record["request_id"]
                or event.get("entity_type") != "REQUEST"
                or event.get("entity_id") != record["request_id"]):
            raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                               "approval event does not belong to the owned request")
        details = self._event_details(event)
        approver = details.get("approver")
        actor = event.get("actor")
        if (not isinstance(approver, str) or not approver.strip()
                or not isinstance(actor, str) or not actor.strip()
                or approver != actor):
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval event identity is missing or inconsistent")
        expected_approver = record.get("approver_principal") or self.approver
        if expected_approver is not None and approver != expected_approver:
            raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                               "approval actor does not match the owned application binding")
        reason = details.get("reason")
        recorded_at = event.get("created_at")
        approval_count = details.get("approval_count")
        if not isinstance(reason, str) or not reason.strip():
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval event has no verifiable reason")
        if not isinstance(recorded_at, str) or not recorded_at.strip():
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval event has no verifiable timestamp")
        if type(approval_count) is not int or approval_count < 1:
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval event has no verifiable approval count")
        expected_correlation = record.get("correlation_id")
        if (expected_correlation is not None
                and details.get("correlation_id") != expected_correlation):
            raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                               "approval event correlation does not match the owned operation")
        request_fingerprint = details.get("request_fingerprint")
        if (request_fingerprint is not None and record.get("request_fingerprint") is not None
                and request_fingerprint != record["request_fingerprint"]):
            raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                               "approval event request fingerprint does not match the operation")
        if probe.get("state") in {"APPROVED", "EXECUTED", "EXECUTION_FAILED"}:
            approved = [item for item in events
                        if isinstance(item, dict) and item.get("state") == "APPROVED"]
            if len(approved) != 1:
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "approved state has ambiguous approval evidence")
            approved_event = approved[0]
            if (approved_event.get("entity_type") != "REQUEST"
                    or approved_event.get("entity_id") != record["request_id"]
                    or approved_event.get("actor") != approver):
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "approved state has inconsistent approval identity")
            approved_details = self._event_details(approved_event)
            approved_count = approved_details.get("approval_count")
            if type(approved_count) is not int or approved_count != approval_count:
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "approval event count does not match the approved state")
        return {
            "approver": approver,
            "reason": reason,
            "recorded_at": recorded_at,
            "approval_count": approval_count,
        }

    def _recover_approval_observation(self, record, probe) -> None:
        """Recover approval custody only from validated authoritative events.

        If the request is still pending and no approval event exists, explicit
        reconciliation clears the invocation hold so a caller may make a new,
        deliberate approval decision; ``submit`` itself still refuses retry.
        """
        if not record.get("approval_attempted") or record.get("approval_outcome_known", True):
            return
        events = probe.get("events")
        if events is None:
            events = []
        if not isinstance(events, list):
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval audit events are malformed")
        recorded = [event for event in events
                    if isinstance(event, dict) and event.get("state") == "APPROVAL_RECORDED"]
        if recorded:
            if probe.get("state") in {"PENDING_APPROVAL", "VALIDATED", "REQUESTED"}:
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "approval event conflicts with the pending request state")
            record["approval"] = self._approval_evidence_from_probe(record, probe)
            record["approval_outcome_known"] = True
            return
        if probe.get("state") in {"APPROVED", "EXECUTED", "EXECUTION_FAILED"}:
            # These states imply that approval evidence must exist.  Never
            # invent it or authorize execution from the state alone.
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approved or executed state has no verifiable approval event")
        if probe.get("state") in {"PENDING_APPROVAL", "VALIDATED", "REQUESTED"}:
            record["approval_attempted"] = False
            record["approval_outcome_known"] = True

    def _apply_probe(self, record, probe) -> str:
        """Fold an authoritative audit observation into the local record.

        A request ID, once observed, is evidence and is never erased.  In
        particular, ``REJECTED`` and ``EXECUTION_FAILED`` are terminal states for
        that request, not permission to file a replacement request.
        """
        self._validate_probe_ownership(record, probe)
        self._recover_approval_observation(record, probe)
        state = probe.get("state")
        if (record.get("execution_attempted")
                and not record.get("execution_outcome_known", True)
                and state not in ("EXECUTED", "EXECUTION_FAILED", "REJECTED",
                                  "EXPIRED", "CANCELLED", "REVOKED")):
            # An execution invocation without an execution event is still
            # unknown.  Do not turn APPROVED/VALIDATED back into permission to
            # send a second governance_execute.
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            return "UNKNOWN"
        if (record.get("handoff_status") == "FAILED"
                and record.get("outcome_known", True)
                and state not in ("EXECUTED", "EXECUTION_FAILED", "REJECTED",
                                  "EXPIRED", "CANCELLED", "REVOKED")):
            return "FAILED"
        if state == "EXECUTED":
            receipt = None
            for event in probe["events"]:
                if event.get("state") == "EXECUTED":
                    receipt = self._event_details(event).get("execution_receipt") or receipt
            record["execution_receipt"] = receipt
            record["brain_response"] = None
            record["outcome_known"] = True
            self._transition(record, "ACCEPTED")
            self._audit_event("HANDOFF_SUBMISSION_ACCEPTED", record, record=record,
                              stage="RECONCILIATION", code="EXECUTED_CONFIRMED")
            return "ACCEPTED"
        if state == "EXECUTION_FAILED":
            record["governance_status"] = "EXECUTION_FAILED"
            record["outcome_known"] = True
            self._transition(record, "FAILED")
            return "FAILED"
        if state in ("APPROVED", "VALIDATED"):
            record["governance_status"] = state
            record["outcome_known"] = True
            self._transition(record, "AUTHORIZED")
            return "AUTHORIZED"
        if state == "PENDING_APPROVAL":
            record["governance_status"] = "PENDING_APPROVAL"
            record["outcome_known"] = True
            self._transition(record, "PREPARED")
            return "PREPARED"
        if state == "REQUESTED":
            record["governance_status"] = "REQUESTED"
            record["outcome_known"] = True
            self._transition(record, "SUBMITTED")
            return "SUBMITTED"
        if state == "REJECTED":
            record["governance_status"] = "REJECTED"
            record["outcome_known"] = True
            self._transition(record, "REJECTED")
            return "REJECTED"
        if state in ("EXPIRED", "CANCELLED", "REVOKED"):
            record["governance_status"] = state
            record["outcome_known"] = True
            self._transition(record, "FAILED")
            return "FAILED"
        # No event, or an unrecognized state, is not a confirmed failure.  Leave
        # the operation unavailable for automatic retry until reconciliation.
        record["outcome_known"] = False
        self._transition(record, "RECONCILIATION_REQUIRED")
        return "UNKNOWN"

    # ------------------------------------------------------------ public surface

    def _record_identity_matches(self, record) -> None:
        """Check the immutable session binding before any approval/read action."""
        if self.application_id is None:
            return
        expected = {
            "application_id": self.application_id,
            "application_binding": self.application_binding,
            "requester_principal": self.requester,
            "approver_principal": self.approver,
            "reconciler_principal": self.reconciler,
        }
        for name, value in expected.items():
            if record.get(name) != value:
                raise HandoffError("SUBMISSION", "APPLICATION_BINDING_CHANGED",
                                   f"durable operation identity does not match {name}")

    def _new_operation_record(self, artifact) -> dict:
        record = self._new_record(artifact)
        self._validate_record(artifact, record)
        self._save(artifact, record)
        return record

    def _correlation_probe(self, artifact) -> dict:
        correlation = artifact["cli_request"]["input"].get("correlation_id")
        if not isinstance(correlation, str) or not correlation:
            raise HandoffError("SUBMISSION", "INVALID_ARTIFACT",
                               "prepared request has no correlation ID")
        return self._audit_state_by_correlation(correlation)

    def _apply_correlation_probe(self, artifact, record, probe) -> str:
        request_id = probe.get("request_id")
        if not request_id:
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            return "UNKNOWN"
        record["request_id"] = request_id
        record["request_attempted"] = True
        for name in ("request_fingerprint", "policy_id", "policy_version", "approvals_required"):
            if probe.get(name) is not None:
                record[name] = probe[name]
        resolved = self._apply_probe(record, probe)
        self._save(artifact, record)
        return resolved

    def _recover_missing_record(self, artifact):
        """Recover by correlation before deciding whether a new request is allowed."""
        if self.application_id is None:
            return None, None
        try:
            probe = self._correlation_probe(artifact)
        except BrainCliError as exc:
            # An unavailable audit cannot prove that this is a first-ever
            # operation.  Persist a hold and fail closed instead of resending.
            record = self._new_operation_record(artifact)
            record["request_attempted"] = True
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            raise BrainCliError("audit unavailable during durable operation recovery",
                                error_type="AUDIT_UNAVAILABLE", outcome_unknown=True) from exc
        if not probe.get("request_id"):
            return None, None
        record = self._new_record(artifact)
        self._validate_record(artifact, record)
        resolved = self._apply_correlation_probe(artifact, record, probe)
        return record, resolved

    @_operation_locked
    def approve_request(self, request_id: str, *, reason: str) -> dict:
        """Record an independent management approval for one owned request."""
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
            code = "APPLICATION_ISOLATION" if self.application_id is not None else "UNKNOWN_SUBMISSION"
            raise HandoffError("SUBMISSION", code,
                               "no application-owned submission record references this request")
        key, record = found
        self._record_identity_matches(record)
        if record.get("request_id") != request_id:
            raise HandoffError("SUBMISSION", "APPLICATION_ISOLATION",
                               "request identity does not belong to this application operation")
        if self.application_id is not None:
            try:
                ownership_probe = self._audit_state(request_id)
            except BrainCliError as exc:
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "request ownership cannot be verified; reconcile before approval") from exc
            if not ownership_probe.get("events"):
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "request ownership cannot be verified from an empty audit")
            self._validate_probe_ownership(record, ownership_probe)
        governance = record.get("governance_status")
        status = record.get("handoff_status")
        if governance == "APPROVED" or status == "ACCEPTED":
            return self._outcome(record, deduplicated=(status == "ACCEPTED"))
        if status == "REJECTED" or governance == "REJECTED":
            raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                               "the Brain rejected this handoff; a corrected new batch is required")
        if record.get("approval_attempted") and not record.get("approval_outcome_known", True):
            # Do not send a second approval after a lost approval response.  Read
            # the authoritative request state and resolve it instead.  In
            # particular, never use this retry's reason or a local timestamp as
            # approval evidence.
            try:
                probe = self._audit_state(request_id)
            except BrainCliError as exc:
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "approval outcome is unknown; reconcile before retrying") from exc
            try:
                self._validate_probe_ownership(record, probe)
                if probe.get("state") == "APPROVED":
                    self._recover_approval_observation(record, probe)
            except HandoffError:
                record["handoff_status"] = "RECONCILIATION_REQUIRED"
                record["outcome_known"] = False
                self._save({"submission_idempotency_key": key}, record)
                raise
            if probe.get("state") == "APPROVED":
                if (not isinstance(record.get("approval"), dict)
                        or not record.get("approval_outcome_known")):
                    record["handoff_status"] = "RECONCILIATION_REQUIRED"
                    record["outcome_known"] = False
                    self._save({"submission_idempotency_key": key}, record)
                    raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                       "approval evidence was not validated")
                record["governance_status"] = "APPROVED"
                record["outcome_known"] = True
                self._transition(record, "AUTHORIZED")
                self._save({"submission_idempotency_key": key}, record)
                return self._outcome(record)
            record["handoff_status"] = "RECONCILIATION_REQUIRED"
            self._save({"submission_idempotency_key": key}, record)
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "approval outcome is unknown; reconcile before retrying")
        if record.get("approval_attempted") and record.get("approval_outcome_known"):
            raise HandoffError("SUBMISSION", "APPROVAL_REFUSED",
                               "the previous approval attempt was refused; no automatic retry")
        if governance != "PENDING_APPROVAL" or status == "RECONCILIATION_REQUIRED":
            raise HandoffError("SUBMISSION", "NOT_AWAITING_APPROVAL",
                               "the submission is not awaiting approval")
        client = self.approver_client or self.client
        record["approval_attempted"] = True
        record["approval_outcome_known"] = False
        self._save({"submission_idempotency_key": key}, record)
        try:
            body = client.call(self.approver, {
                "contract": "brain.cli/v1", "operation": "governance_approve",
                "input": {"request_id": request_id, "reason": reason}})
        except BrainCliError as exc:
            record["brain_error"] = exc.error_type or type(exc).__name__
            if exc.outcome_unknown:
                record["approval_outcome_known"] = False
                record["handoff_status"] = "RECONCILIATION_REQUIRED"
            else:
                record["approval_outcome_known"] = True
            self._save({"submission_idempotency_key": key}, record)
            raise
        result = body.get("result") or {}
        if result.get("status") != "APPROVED":
            record["approval_outcome_known"] = False
            record["handoff_status"] = "RECONCILIATION_REQUIRED"
            self._save({"submission_idempotency_key": key}, record)
            raise BrainCliError("Brain returned an unexpected approval status", outcome_unknown=True)
        record["approval"] = {"approver": self.approver, "reason": reason,
                              "recorded_at": self._now(), "approval_count": result.get("approval_count")}
        record["governance_status"] = "APPROVED"
        record["approval_outcome_known"] = True
        self._transition(record, "AUTHORIZED")
        self._audit_event("HANDOFF_SUBMISSION_AUTHORIZED", record, record=record,
                          stage="AUTHORIZATION", code="INDEPENDENT_APPROVAL")
        self._save({"submission_idempotency_key": key}, record)
        return self._outcome(record)

    @_operation_locked
    def submit(self, artifact, *, approval_reason=None) -> dict:
        """Drive one durable operation without ever resending an unknown request."""
        self._validate_artifact(artifact)
        key = artifact["submission_idempotency_key"]
        record = self.registry.get(key)
        if record is not None:
            self._validate_record(artifact, record)
        else:
            record, resolved = self._recover_missing_record(artifact)
            if record is None:
                record = self._new_operation_record(artifact)
            elif resolved == "ACCEPTED":
                return self._outcome(record, deduplicated=True)
            elif resolved == "REJECTED":
                raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                                   "the Brain rejected this handoff; a corrected new batch is required")

        status = record["handoff_status"]
        if status == "ACCEPTED":
            self._audit_event("HANDOFF_SUBMISSION_DEDUPLICATED", artifact, record=record,
                              code="ALREADY_ACCEPTED")
            return self._outcome(record, deduplicated=True)
        if status == "RECONCILIATION_REQUIRED":
            raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                               "the previous attempt has an unknown outcome; call reconcile() before retrying")
        if status == "REJECTED":
            raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                               "the Brain rejected this handoff; a corrected new batch is required")
        if status == "FAILED" and record.get("outcome_known", True):
            return self._outcome(record, deduplicated=True)

        # A durable invocation marker without a request ID is an uncertain
        # initial request.  Recover by correlation; never send governance_request
        # a second time for this artifact.
        if record.get("request_attempted") and not record.get("request_id"):
            try:
                probe = self._correlation_probe(artifact)
            except BrainCliError as exc:
                record["outcome_known"] = False
                self._transition(record, "RECONCILIATION_REQUIRED")
                self._save(artifact, record)
                raise BrainCliError("audit unavailable during request recovery",
                                    error_type="AUDIT_UNAVAILABLE", outcome_unknown=True) from exc
            resolved = self._apply_correlation_probe(artifact, record, probe)
            status = record["handoff_status"]
            if resolved == "ACCEPTED":
                return self._outcome(record, deduplicated=True)
            if resolved == "REJECTED":
                raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                                   "the Brain rejected this handoff; a corrected new batch is required")
            if resolved == "UNKNOWN" or status == "RECONCILIATION_REQUIRED":
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "the request outcome is unknown; call reconcile() before retrying")

        # Resume an interrupted execution only through its authoritative audit.
        if record.get("execution_attempted") and not record.get("execution_outcome_known", True):
            if not record.get("request_id"):
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "execution outcome is unknown and has no request identity")
            try:
                probe = self._audit_state(record["request_id"])
            except BrainCliError as exc:
                self._transition(record, "RECONCILIATION_REQUIRED")
                self._save(artifact, record)
                raise BrainCliError("audit unavailable during execution recovery",
                                    error_type="AUDIT_UNAVAILABLE", outcome_unknown=True) from exc
            resolved = self._apply_probe(record, probe)
            self._save(artifact, record)
            if resolved == "ACCEPTED":
                return self._outcome(record, deduplicated=True)
            if resolved == "REJECTED":
                raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                                   "the Brain rejected this handoff")
            if resolved != "FAILED":
                self._transition(record, "RECONCILIATION_REQUIRED")
                self._save(artifact, record)
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "execution outcome is unknown; call reconcile() before retrying")
            return self._outcome(record, deduplicated=True)

        # If a request ID was recovered or persisted, observe its current state
        # before resuming an interrupted SUBMITTED/FAILED lifecycle.
        if (record.get("request_id") and status in ("SUBMITTED", "FAILED")
                and not record.get("execution_attempted")):
            resolved = self._apply_probe(record, self._audit_state(record["request_id"]))
            self._save(artifact, record)
            status = record["handoff_status"]
            if resolved == "ACCEPTED":
                return self._outcome(record, deduplicated=True)
            if resolved == "REJECTED":
                raise HandoffError("SUBMISSION", "HANDOFF_REJECTED",
                                   "the Brain rejected this handoff; a corrected new batch is required")
            if resolved == "UNKNOWN":
                raise HandoffError("SUBMISSION", "RECONCILIATION_REQUIRED",
                                   "the request outcome is unknown")

        if not record.get("request_attempted"):
            # Write-ahead marker: no transition is added here, preserving the
            # established PREPARED -> AUTHORIZED -> SUBMITTED lifecycle.
            record["request_attempted"] = True
            record["outcome_known"] = False
            record["attempts"].append({"attempt": len(record["attempts"]) + 1,
                                       "request_id": None, "step": "governance_request",
                                       "at": self._now()})
            self._save(artifact, record)
            try:
                body = self.client.call(self.requester, artifact["cli_request"])
            except BrainCliError as exc:
                record["brain_error"] = ("TIMEOUT" if isinstance(exc, BrainCliTimeout)
                                         else exc.error_type or type(exc).__name__)
                if isinstance(exc, BrainCliTimeout) or exc.outcome_unknown:
                    record["outcome_known"] = False
                    self._transition(record, "RECONCILIATION_REQUIRED")
                    self._audit_event("HANDOFF_SUBMISSION_RECONCILIATION_REQUIRED", artifact,
                                      record=record, stage="REQUEST", code="TIMEOUT"
                                      if isinstance(exc, BrainCliTimeout) else "REQUEST_UNKNOWN")
                else:
                    # A definite Brain refusal is not an uncertain outcome.  It
                    # is terminal for this operation and cannot trigger a resend.
                    record["outcome_known"] = True
                    self._transition(record, "FAILED")
                    self._audit_event("HANDOFF_SUBMISSION_FAILED", artifact, record=record,
                                      stage="REQUEST", code=record["brain_error"])
                self._save(artifact, record)
                return self._outcome(record)
            result = body.get("result") or {}
            request_id = result.get("request_id")
            if not isinstance(request_id, str) or not request_id:
                record["outcome_known"] = False
                self._transition(record, "RECONCILIATION_REQUIRED")
                self._save(artifact, record)
                return self._outcome(record)
            record["request_id"] = request_id
            record["request_fingerprint"] = result.get("request_fingerprint")
            record["policy_id"] = result.get("policy_id")
            record["policy_version"] = result.get("policy_version")
            record["approvals_required"] = result.get("approvals_required")
            record["governance_status"] = result.get("status")
            record["outcome_known"] = True
            record["attempts"][-1]["request_id"] = request_id
            if record["governance_status"] == "VALIDATED":
                self._transition(record, "AUTHORIZED")
                self._audit_event("HANDOFF_SUBMISSION_AUTHORIZED", artifact, record=record,
                                  stage="AUTHORIZATION", code="POLICY_VALIDATED")
            elif record["governance_status"] == "PENDING_APPROVAL":
                self._audit_event("HANDOFF_SUBMISSION_REQUESTED", artifact, record=record,
                                  stage="REQUEST", code="PENDING_APPROVAL")
            elif record["governance_status"] == "REJECTED":
                self._transition(record, "REJECTED")
            else:
                record["outcome_known"] = False
                self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            status = record["handoff_status"]

        if record.get("governance_status") == "PENDING_APPROVAL":
            if approval_reason is None or self.approver is None:
                self._save(artifact, record)
                return self._outcome(record)
            self.approve_request(record["request_id"], reason=approval_reason)
            record = self.registry.get(key)
            self._validate_record(artifact, record)
            if record.get("governance_status") != "APPROVED":
                return self._outcome(record)
            status = record["handoff_status"]

        if status != "AUTHORIZED":
            self._save(artifact, record)
            return self._outcome(record)
        return self._execute(artifact, record)

    def _execute(self, artifact, record) -> dict:
        if not record.get("request_id"):
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            return self._outcome(record)
        record["attempts"].append({"attempt": len(record["attempts"]) + 1,
                                   "request_id": record["request_id"],
                                   "step": "governance_execute", "at": self._now()})
        record["execution_attempted"] = True
        record["execution_outcome_known"] = False
        # Write-ahead: a crash after this point resumes through audit recovery,
        # never through a second governance_execute call.
        self._transition(record, "SUBMITTED")
        self._audit_event("HANDOFF_SUBMISSION_SUBMITTED", artifact, record=record,
                          stage="SUBMISSION", code="TRANSMITTED")
        self._save(artifact, record)
        try:
            body = self.client.call(self.requester, {
                "contract": "brain.cli/v1", "operation": "governance_execute",
                "input": {"request_id": record["request_id"]}})
        except BrainCliError as exc:
            record["brain_error"] = ("TIMEOUT" if isinstance(exc, BrainCliTimeout)
                                     else exc.error_type or type(exc).__name__)
            if isinstance(exc, BrainCliTimeout) or exc.outcome_unknown:
                record["execution_outcome_known"] = False
                self._transition(record, "RECONCILIATION_REQUIRED")
                self._audit_event("HANDOFF_SUBMISSION_RECONCILIATION_REQUIRED", artifact,
                                  record=record, stage="SUBMISSION", code="TIMEOUT"
                                  if isinstance(exc, BrainCliTimeout) else "EXECUTION_UNKNOWN")
                self._save(artifact, record)
                return self._outcome(record)
            # A definite error reply still requires an audit check for a commit.
            probe = self._audit_state(record["request_id"])
            resolved = self._apply_probe(record, probe)
            record["execution_outcome_known"] = True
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
            record["execution_outcome_known"] = True
            self._transition(record, "ACCEPTED")
            self._audit_event("HANDOFF_SUBMISSION_ACCEPTED", artifact, record=record,
                              stage="OUTCOME", code="EXECUTED")
            self._save(artifact, record)
            return self._outcome(record)
        record["brain_error"] = "UNEXPECTED_STATUS"
        record["execution_outcome_known"] = False
        self._transition(record, "RECONCILIATION_REQUIRED")
        self._audit_event("HANDOFF_SUBMISSION_RECONCILIATION_REQUIRED", artifact, record=record,
                          stage="EXECUTION", code="UNEXPECTED_STATUS")
        self._save(artifact, record)
        return self._outcome(record)

    @_operation_locked
    def reconcile(self, artifact) -> dict:
        """Resolve an uncertain operation using correlation and/or request audit."""
        self._validate_artifact(artifact)
        key = artifact["submission_idempotency_key"]
        record = self.registry.get(key)
        if record is not None:
            self._validate_record(artifact, record)
        else:
            try:
                probe = self._correlation_probe(artifact)
            except BrainCliError:
                probe = {"request_id": None, "state": None, "events": []}
            if probe.get("request_id"):
                record = self._new_record(artifact)
                self._validate_record(artifact, record)
                self._apply_correlation_probe(artifact, record, probe)
                return self._outcome(record)
            # No local record and no authoritative request: retain an explicit
            # uncertainty hold, never a fabricated FAILED/REJECTED outcome.
            record = self._new_operation_record(artifact)
            record["request_attempted"] = True
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            return self._outcome(record)

        if record["handoff_status"] == "ACCEPTED":
            return self._outcome(record, deduplicated=True)
        if (record["handoff_status"] in ("FAILED", "REJECTED")
                and record.get("outcome_known", True)):
            # A definite refusal/execution failure is terminal evidence, not an
            # uncertain outcome to be rewritten by a later empty audit probe.
            return self._outcome(record, deduplicated=True)
        if record.get("request_id"):
            try:
                probe = self._audit_state(record["request_id"])
            except BrainCliError:
                record["outcome_known"] = False
                self._transition(record, "RECONCILIATION_REQUIRED")
                self._save(artifact, record)
                return self._outcome(record)
            resolved = self._apply_probe(record, probe)
            if resolved == "UNKNOWN":
                record["outcome_known"] = False
                self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            return self._outcome(record)

        if not record.get("request_attempted"):
            # Preparation without an invocation is not an unknown Brain outcome.
            self._save(artifact, record)
            return self._outcome(record)
        try:
            probe = self._correlation_probe(artifact)
        except BrainCliError:
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
            return self._outcome(record)
        resolved = self._apply_correlation_probe(artifact, record, probe)
        if resolved == "UNKNOWN":
            record["outcome_known"] = False
            self._transition(record, "RECONCILIATION_REQUIRED")
            self._save(artifact, record)
        return self._outcome(record)
