"""Durable, application-bound JSON state for the SDK/Ingress boundary.

The public SDK uses one JSON file with namespaced records for ingress,
preparation, submission, and operation state.  The legacy submission journal
format remains available when no application identity is supplied.  This module
contains no Brain runtime code and never opens Brain storage.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
from threading import RLock, local

try:  # POSIX is the supported durable-locking platform for this NONPROD SDK.
    import fcntl
except ImportError:  # pragma: no cover - exercised only on non-POSIX hosts
    fcntl = None

from .integrity import canonical_json, sha256_bytes


class DurableStateError(ValueError):
    """Durable state is missing, corrupt, incompatible, or unsafe to use."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class DurableConflictError(DurableStateError):
    """An identity already exists with different content or metadata."""


class DurableIsolationError(DurableStateError):
    """A record belongs to a different application or application binding."""


def _reject_duplicate_json_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


class DurableJsonRegistry:
    """Atomic JSON records with immutable application and namespace binding.

    In application mode every record carries ``application_id`` and
    ``application_binding``.  Keys are prefixed by binding and namespace, so two
    applications can safely share a file without overwriting one another.  A
    record with missing identity metadata, an unknown contract, or two bindings
    for one application ID is incompatible and fails closed.
    """

    durable = True

    def __init__(self, path: str | Path, *, contract: str,
                 application_id: str | None = None,
                 application_binding: str | None = None,
                 namespace: str = "", allow_legacy_migration: bool = False):
        if bool(application_id) != bool(application_binding):
            raise ValueError("application_id and application_binding must be supplied together")
        if namespace and (not isinstance(namespace, str) or ":" in namespace
                          or not namespace.replace("_", "").isalnum()):
            raise ValueError("namespace must be a simple alphanumeric/underscore name")
        self.path = Path(path)
        self.contract = contract
        self.application_id = application_id
        self.application_binding = application_binding
        self.namespace = namespace
        self.allow_legacy_migration = bool(allow_legacy_migration)
        self._lock = RLock()
        self._local = local()
        self._initialized = False
        self._lock_path = self.path.with_name(self.path.name + ".lock")
        self._operation_lock_path = self.path.with_name(self.path.name + ".operation.lock")
        # The sidecar name is stable for the application, not for a particular
        # configuration binding.  Otherwise deleting the journal and changing
        # credentials could make the old identity invisible and permit rebinding.
        identity_key = (sha256_bytes(application_id.encode("utf-8"))
                        if application_id is not None else None)
        self.identity_path = (self.path.with_name(
            f"{self.path.name}.{identity_key}.application.json")
            if identity_key is not None else None)
        self._prefix = ""
        if application_id is not None:
            self._prefix = f"{application_binding}:{namespace}:" if namespace else f"{application_binding}:"

    # ------------------------------------------------------------- locking/I/O

    @contextmanager
    def _file_lock(self, *, exclusive: bool):
        if fcntl is None:  # pragma: no cover - platform-specific fallback
            raise DurableStateError("DURABLE_LOCK_UNSUPPORTED",
                                    "durable state locking is unavailable on this platform")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(
                self._lock_path,
                os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                os.fchmod(descriptor, 0o600)
                fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
                yield
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
                os.close(descriptor)

    @contextmanager
    def operation_lock(self):
        """Serialize a complete operation across processes, reentrantly per view."""
        if fcntl is None:  # pragma: no cover
            raise DurableStateError("DURABLE_LOCK_UNSUPPORTED",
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
            descriptor = os.open(
                self._operation_lock_path,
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

    def _load(self, *, allow_legacy: bool = False) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"),
                             object_pairs_hook=_reject_duplicate_json_keys)
        except FileNotFoundError as exc:
            if (self.application_id is not None
                    and (self._initialized or self.identity_path is not None
                         and self.identity_path.exists())):
                raise DurableStateError(
                    "DURABLE_STATE_MISSING",
                    "initialized durable journal is missing; refusing to recreate it") from exc
            return {}
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            raise DurableStateError(
                "DURABLE_STATE_UNREADABLE", "durable registry exists but cannot be read") from exc
        if (not isinstance(raw, dict) or raw.get("contract") != self.contract
                or not isinstance(raw.get("records"), dict)
                or set(raw) != {"contract", "records"}):
            raise DurableStateError(
                "DURABLE_STATE_INCOMPATIBLE", "durable registry does not match its contract")
        records = raw["records"]
        if any(not isinstance(key, str) or not isinstance(value, dict)
               for key, value in records.items()):
            raise DurableStateError(
                "DURABLE_STATE_INCOMPATIBLE", "durable registry contains an invalid record")
        if self.application_id is not None and allow_legacy and self.allow_legacy_migration:
            legacy_keys = [key for key, record in records.items()
                           if not self._has_identity(record)]
            if legacy_keys:
                if len(legacy_keys) != len(records):
                    raise DurableStateError(
                        "DURABLE_STATE_INCOMPATIBLE",
                        "legacy and application-bound records cannot be mixed during migration")
                self._initialized = True
                return records
        if self.application_id is not None:
            for storage_key, record in records.items():
                value = self._value(record)
                if (":submission:" in storage_key and isinstance(value, dict)
                        and record.get("record_type") != "application-identity"):
                    expected_key = storage_key.split(":submission:", 1)[1]
                    if value.get("submission_idempotency_key") != expected_key:
                        raise DurableStateError(
                            "DURABLE_STATE_INCOMPATIBLE",
                            "submission record key does not match its durable storage key")
            bindings: dict[str, set[str]] = {}
            for record in records.values():
                self._validate_record_identity(record)
                app = record["application_id"]
                binding = record["application_binding"]
                bindings.setdefault(app, set()).add(binding)
            if any(len(values) != 1 for values in bindings.values()):
                raise DurableStateError(
                    "DURABLE_APPLICATION_BINDING_CHANGED",
                    "one application identity has multiple immutable bindings")
            self._initialized = True
        return records

    def _validate_record_identity(self, record: dict) -> None:
        if not isinstance(record.get("application_id"), str) or not record["application_id"]:
            raise DurableStateError(
                "DURABLE_STATE_INCOMPATIBLE", "durable record has no application identity")
        if (not isinstance(record.get("application_binding"), str)
                or len(record["application_binding"]) != 64
                or any(char not in "0123456789abcdef" for char in record["application_binding"])):
            raise DurableStateError(
                "DURABLE_STATE_INCOMPATIBLE", "durable record has an invalid application binding")

    def _check_application(self, record: dict, *, allow_other: bool = False) -> bool:
        self._validate_record_identity(record)
        if record["application_id"] == self.application_id:
            if record["application_binding"] != self.application_binding:
                raise DurableIsolationError(
                    "APPLICATION_BINDING_CHANGED",
                    "application identity was rebound to a different configuration")
            return False
        if allow_other:
            return True
        raise DurableIsolationError(
            "APPLICATION_ISOLATION", "durable record belongs to another application")

    def _storage_key(self, key: str) -> str:
        if not isinstance(key, str) or not key:
            raise DurableStateError("DURABLE_KEY_INVALID", "durable record key must be non-empty")
        return self._prefix + key if self.application_id is not None else key

    def _public_key(self, storage_key: str) -> str:
        if self.application_id is not None and storage_key.startswith(self._prefix):
            return storage_key[len(self._prefix):]
        return storage_key

    @staticmethod
    def _has_identity(record: dict) -> bool:
        return "application_id" in record or "application_binding" in record

    @staticmethod
    def _is_entry(record: dict) -> bool:
        return "fingerprint" in record and "value" in record

    @staticmethod
    def _value(record: dict):
        return record["value"] if DurableJsonRegistry._is_entry(record) else record

    def validate(self) -> None:
        """Read and validate all records without changing them."""
        with self._lock, self._file_lock(exclusive=False):
            self._load()

    def _migrate_legacy_records(self, records: dict) -> dict:
        """Bind a single legacy submission journal to this derived identity.

        Legacy public clients kept ingress/preparation in memory and used plain
        submission records.  Only that exact shape is migrated.  Unknown or
        mixed records are rejected: silently assigning them to an application
        could claim another application's request identity.
        """
        migrated = {}
        for old_key, record in records.items():
            if (record.get("submission_idempotency_key") != old_key
                    or not isinstance(record.get("handoff_status"), str)
                    or not isinstance(record.get("governance_status"), str)):
                raise DurableStateError(
                    "DURABLE_STATE_INCOMPATIBLE",
                    "legacy journal contains an unrecognized or ambiguous record")
            value = deepcopy(record)
            value["application_id"] = self.application_id
            value["application_binding"] = self.application_binding
            storage_key = self._prefix + old_key
            if storage_key in migrated:
                raise DurableStateError(
                    "DURABLE_STATE_INCOMPATIBLE", "legacy record key collision during migration")
            migrated[storage_key] = value
        return migrated

    def ensure_application_identity(self) -> None:
        """Persist and verify the immutable binding and detect journal loss."""
        if self.application_id is None or self.identity_path is None:
            raise DurableStateError("DURABLE_APPLICATION_REQUIRED",
                                    "an application identity is required")
        identity_existed = self.identity_path.exists()
        if identity_existed:
            try:
                identity = json.loads(self.identity_path.read_text(encoding="utf-8"),
                                      object_pairs_hook=_reject_duplicate_json_keys)
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                raise DurableStateError(
                    "DURABLE_STATE_UNREADABLE", "application identity sidecar cannot be read") from exc
            if (not isinstance(identity, dict)
                    or identity.get("contract") != "sezar.application-identity/v1"
                    or identity.get("application_id") != self.application_id
                    or identity.get("application_binding") != self.application_binding
                    or set(identity) != {"contract", "application_id", "application_binding"}):
                raise DurableStateError(
                    "APPLICATION_BINDING_CHANGED",
                    "application identity sidecar does not match this configuration")
            if not self.path.exists():
                raise DurableStateError(
                    "DURABLE_STATE_MISSING",
                    "application identity exists but its durable journal is missing")
        metadata_key = self._prefix + "__application_identity__"
        with self._lock, self._file_lock(exclusive=True):
            records = self._load(allow_legacy=self.allow_legacy_migration)
            migrated_legacy = bool(
                records and self.allow_legacy_migration
                and not any(self._has_identity(record) for record in records.values()))
            if migrated_legacy:
                records = self._migrate_legacy_records(records)
            for record in records.values():
                self._validate_record_identity(record)
                if record["application_id"] == self.application_id:
                    self._check_application(record)
            prior = records.get(metadata_key)
            if (self.allow_legacy_migration and prior is None and records
                    and not any(record.get("application_id") == self.application_id
                                for record in records.values())
                    and any(self._has_identity(record) for record in records.values())):
                raise DurableIsolationError(
                    "APPLICATION_ISOLATION",
                    "omitted-ID compatibility mode cannot join an application-bound shared journal; "
                    "use explicit distinct application IDs")
            if prior is not None:
                self._check_application(prior)
                if prior.get("record_type") != "application-identity":
                    raise DurableStateError(
                        "DURABLE_STATE_INCOMPATIBLE", "application identity metadata is invalid")
            elif not migrated_legacy and (identity_existed or any(
                    record["application_id"] == self.application_id for record in records.values())):
                raise DurableStateError(
                    "DURABLE_STATE_MISSING",
                    "application identity metadata is missing from an initialized journal")
            if not identity_existed:
                # Write the sidecar first.  If the subsequent journal write
                # fails, the next initialization fails closed rather than
                # treating a partially initialized operation as new.
                self._write_identity()
            if prior is None:
                records[metadata_key] = {
                    "record_type": "application-identity",
                    "application_id": self.application_id,
                    "application_binding": self.application_binding,
                }
                self._write(records)

    def _write_identity(self) -> None:
        payload = json.dumps({
            "contract": "sezar.application-identity/v1",
            "application_id": self.application_id,
            "application_binding": self.application_binding,
        }, sort_keys=True)
        descriptor = None
        temporary_name = None
        try:
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=self.identity_path.name + ".", suffix=".tmp", dir=self.path.parent)
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                descriptor = None
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.identity_path)
            temporary_name = None
        except (OSError, ValueError, TypeError) as exc:
            if descriptor is not None:
                os.close(descriptor)
            if temporary_name is not None:
                Path(temporary_name).unlink(missing_ok=True)
            raise DurableStateError(
                "DURABLE_STATE_WRITE_FAILED", "application identity sidecar could not be written") from exc

    def _write(self, records: dict) -> None:
        payload = json.dumps(
            {"contract": self.contract, "records": records},
            ensure_ascii=False, sort_keys=True)
        descriptor = None
        temporary_name = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=self.path.name + ".", suffix=".tmp", dir=self.path.parent)
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                descriptor = None
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.path)
            temporary_name = None
            self._initialized = True
            directory_descriptor = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_descriptor)
            except OSError:
                pass
            finally:
                os.close(directory_descriptor)
        except (OSError, ValueError, TypeError) as exc:
            if descriptor is not None:
                os.close(descriptor)
            if temporary_name is not None:
                Path(temporary_name).unlink(missing_ok=True)
            raise DurableStateError(
                "DURABLE_STATE_WRITE_FAILED", "durable registry could not be written") from exc

    # --------------------------------------------------------------- records

    def get(self, key: str):
        with self._lock, self._file_lock(exclusive=False):
            storage_key = self._storage_key(key)
            record = self._load().get(storage_key)
            if record is None:
                return None
            self._check_application(record)
            return deepcopy(self._value(record))

    def put(self, key: str, record: dict) -> None:
        if not isinstance(record, dict):
            raise DurableStateError("DURABLE_STATE_INCOMPATIBLE", "registry record must be an object")
        if self.namespace == "submission" and record.get("submission_idempotency_key") != key:
            raise DurableStateError(
                "DURABLE_STATE_INCOMPATIBLE",
                "submission record key does not match its durable storage key")
        with self._lock, self._file_lock(exclusive=True):
            records = self._load()
            storage_key = self._storage_key(key)
            prior = records.get(storage_key)
            if prior is not None:
                self._check_application(prior)
            value = deepcopy(record)
            if self.application_id is not None:
                value["application_id"] = self.application_id
                value["application_binding"] = self.application_binding
                self._check_application(value)
            records[storage_key] = value
            self._write(records)

    def reserve(self, key: str, fingerprint: str, value: dict) -> tuple[str, dict]:
        """Atomically reserve an identity and return NEW or the original value."""
        with self._lock, self._file_lock(exclusive=True):
            records = self._load()
            storage_key = self._storage_key(key)
            prior = records.get(storage_key)
            if prior is not None:
                self._check_application(prior)
                if (not self._is_entry(prior) or prior.get("fingerprint") != fingerprint
                        or not isinstance(prior.get("value"), dict)):
                    raise DurableConflictError(
                        "DURABLE_IDEMPOTENCY_CONFLICT",
                        "identity already exists with different content or metadata")
                return "RETRY", deepcopy(prior["value"])
            entry = {"fingerprint": fingerprint, "value": deepcopy(value)}
            if self.application_id is not None:
                entry["application_id"] = self.application_id
                entry["application_binding"] = self.application_binding
            records[storage_key] = entry
            self._write(records)
            return "NEW", deepcopy(value)

    def find_by_request_id(self, request_id: str) -> tuple[str, dict] | None:
        if not isinstance(request_id, str) or not request_id:
            return None
        with self._lock, self._file_lock(exclusive=False):
            for storage_key, record in self._load().items():
                if self.application_id is not None and not storage_key.startswith(self._prefix):
                    continue
                value = self._value(record)
                if not isinstance(value, dict) or value.get("request_id") != request_id:
                    continue
                self._check_application(record)
                return self._public_key(storage_key), deepcopy(value)
        return None

    def correlation_ids(self) -> set[str]:
        """Return only this application's durable operation correlation IDs."""
        result: set[str] = set()
        with self._lock, self._file_lock(exclusive=False):
            for storage_key, record in self._load().items():
                if self.application_id is not None and not storage_key.startswith(self._prefix):
                    # Every view is application-scoped, not merely submission-scoped.
                    # A shared handoff view must not expose another application's
                    # correlation IDs through the public audit filter.
                    continue
                self._check_application(record)
                value = self._value(record)
                if not isinstance(value, dict):
                    continue
                correlation = value.get("correlation_id") or value.get("handoff_id")
                if isinstance(correlation, str) and correlation:
                    result.add(correlation)
        return result
