"""Fail-closed pre-processing boundary. No Brain/SQLite imports or side effects."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Mapping

from .adapters import CSVAdapter, ExcelAdapter
from .contracts import IngressError, canonical_envelope, utc_timestamp, validate_payload
from .durable import DurableConflictError, DurableStateError
from .idempotency import MemoryIdempotencyRegistry, make_idempotency_key
from .integrity import HashChainAuditLog, canonical_json, sha256_bytes

_SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})


@dataclass(frozen=True)
class SourcePolicy:
    source_id: str
    source_types: frozenset[str]
    schema_versions: frozenset[str]
    required_fields: tuple[str, ...]

    def __post_init__(self):
        if (not isinstance(self.source_id, str) or not self.source_id.strip() or
                not self.source_types or not self.schema_versions or
                not self.required_fields or len(set(self.required_fields)) != len(self.required_fields)):
            raise ValueError("source policy must define identity, types, schemas, and unique required fields")
        if not self.schema_versions.issubset(_SUPPORTED_SCHEMA_VERSIONS):
            raise ValueError("source policy cannot enable unsupported ingress schema versions")


class IngressService:
    """Normalize one complete source batch into a validated envelope.

    It never opens a Brain database and never calls a decision, execution, or learning component.
    """
    def __init__(self, sources: Mapping[str, SourcePolicy], *, audit=None, idempotency=None,
                 adapters=None, clock=None):
        self.sources = dict(sources)
        self.audit = audit or HashChainAuditLog()
        self.idempotency = idempotency or MemoryIdempotencyRegistry()
        self.adapters = adapters or {"csv": CSVAdapter(), "excel": ExcelAdapter()}
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _audit(self, *, accepted, source_id, batch_id, source_type, digest, key, reason=None):
        self.audit.append({
            "event_type": "INGRESS_ACCEPTED" if accepted else "INGRESS_REJECTED",
            "audit_recorded_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "source_id": source_id,
            "batch_id": batch_id,
            "source_type": source_type,
            "sha256": digest,
            "idempotency_key": key,
            "validation_status": "ACCEPTED" if accepted else "REJECTED",
            "rejection_reason": reason,
        })

    def _reject(self, *, code, message, source_id, batch_id, source_type, digest=None, key=None):
        self._audit(accepted=False, source_id=source_id, batch_id=batch_id, source_type=source_type,
                    digest=digest, key=key, reason=code)
        raise IngressError(code, message)

    def accept(self, *, source_id: str, batch_id: str, source_type: str,
               schema_version: str, as_of_timestamp: str, raw: bytes,
               expected_sha256: str | None = None) -> dict:
        digest = sha256_bytes(raw) if isinstance(raw, bytes) else None
        key = make_idempotency_key(source_id, batch_id) if isinstance(source_id, str) and isinstance(batch_id, str) else None
        received = self.clock()
        if not isinstance(received, datetime) or received.tzinfo is None or received.utcoffset() is None:
            self._reject(code="INVALID_TIMESTAMP", message="ingress clock must return a timezone-aware datetime",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        received_text = received.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        if (not isinstance(source_id, str) or not source_id.strip() or len(source_id) > 128 or
                not isinstance(batch_id, str) or not batch_id.strip() or len(batch_id) > 128 or
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", batch_id)):
            self._reject(code="MISSING_REQUIRED_FIELDS", message="source_id and valid batch_id are required",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        if source_id not in self.sources:
            self._reject(code="UNAUTHORIZED_SOURCE", message="source is not authorized",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        if not isinstance(source_type, str):
            self._reject(code="UNAUTHORIZED_SOURCE", message="source type must be a configured string",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        policy = self.sources[source_id]
        if source_type not in policy.source_types or source_type not in self.adapters:
            self._reject(code="UNAUTHORIZED_SOURCE", message="source type is not enabled for this source",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        if (not isinstance(schema_version, str) or schema_version not in _SUPPORTED_SCHEMA_VERSIONS or
                schema_version not in policy.schema_versions):
            self._reject(code="UNSUPPORTED_SCHEMA", message="unsupported or unauthorized schema version",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        if not isinstance(raw, bytes) or not raw or len(raw) > 5_000_000:
            self._reject(code="MALFORMED_FILE", message="input must be non-empty bytes no larger than 5 MB",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        if expected_sha256 is not None and (not isinstance(expected_sha256, str) or
                                             not re.fullmatch(r"[0-9a-f]{64}", expected_sha256) or
                                             expected_sha256 != digest):
            self._reject(code="HASH_MISMATCH", message="input SHA-256 does not match the declared digest",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        try:
            as_of = utc_timestamp(as_of_timestamp, "as_of_timestamp")
            adapter = self.adapters[source_type]
            if adapter.source_type != source_type:
                raise IngressError("MALFORMED_FILE", "adapter source type mismatch")
            payload = adapter.parse(raw)
            validate_payload(payload, policy.required_fields)
        except IngressError as exc:
            self._reject(code=exc.code, message=str(exc), source_id=source_id, batch_id=batch_id,
                         source_type=source_type, digest=digest, key=key)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            self._reject(code="MALFORMED_FILE", message=str(exc), source_id=source_id, batch_id=batch_id,
                         source_type=source_type, digest=digest, key=key)
        envelope = canonical_envelope(batch_id=batch_id, source_id=source_id, source_type=source_type,
                                      schema_version=schema_version, as_of_timestamp=as_of,
                                      received_at=received_text, digest=digest,
                                      idempotency_key=key, payload=payload)
        request_fingerprint = sha256_bytes(canonical_json({
            "content_sha256": digest, "source_type": source_type,
            "schema_version": schema_version, "as_of_timestamp": as_of,
        }))
        try:
            _outcome, result = self.idempotency.reserve(key, request_fingerprint, envelope)
        except DurableConflictError:
            self._reject(code="DUPLICATE_BATCH", message="batch identity was already used with different request data",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        except DurableStateError:
            # Preserve the specific durable failure (missing, unreadable,
            # incompatible, or isolation) for the public configuration boundary.
            raise
        except ValueError:
            self._reject(code="DUPLICATE_BATCH", message="batch identity was already used with different request data",
                         source_id=source_id, batch_id=batch_id, source_type=source_type, digest=digest, key=key)
        if (not isinstance(result, dict) or result.get("sha256") != digest
                or result.get("idempotency_key") != key):
            raise IngressError("DURABLE_STATE_INVALID",
                               "durable ingress receipt does not match the accepted batch")
        self._audit(accepted=True, source_id=source_id, batch_id=batch_id, source_type=source_type,
                    digest=digest, key=key, reason=None)
        # Exact retry returns the original immutable receipt, including its original received_at.
        return result

    def accept_file(self, *, path, source_id: str, batch_id: str, source_type: str,
                    schema_version: str, as_of_timestamp: str, expected_sha256: str | None = None) -> dict:
        """Read a stable file exactly once, then run the same validation path as byte uploads."""
        from pathlib import Path
        try:
            if not isinstance(source_type, str):
                raise ValueError("source type must be a configured string")
            reader = getattr(self.adapters[source_type], "parse_file", None)
            if reader is None:
                raise ValueError("adapter does not support filesystem input")
            # read_stable_file is the authoritative file-completeness check; parse_file is not used
            # here because the common accept() path owns parsing, hashing and idempotency.
            from .adapters.base import read_stable_file
            raw = read_stable_file(path)
            expected_extension = {"csv": ".csv", "excel": ".xlsx"}.get(source_type)
            if expected_extension is None or Path(path).suffix.lower() != expected_extension:
                raise ValueError("file extension does not match the selected adapter")
        except (ValueError, TypeError, OSError, KeyError) as exc:
            self._reject(code="INCOMPLETE_UPLOAD", message=str(exc), source_id=source_id,
                         batch_id=batch_id, source_type=source_type,
                         digest=None, key=make_idempotency_key(source_id, batch_id))
        return self.accept(source_id=source_id, batch_id=batch_id, source_type=source_type,
                           schema_version=schema_version, as_of_timestamp=as_of_timestamp,
                           raw=raw, expected_sha256=expected_sha256)
