"""Canonical ingress contract primitives and strict timestamp validation."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any


class IngressError(ValueError):
    """Fail-closed ingress rejection with a stable, non-sensitive reason code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def utc_timestamp(value: Any, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value):
        raise IngressError("INVALID_TIMESTAMP", f"{field} must be an RFC3339 timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise IngressError("INVALID_TIMESTAMP", f"{field} is not a valid timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise IngressError("INVALID_TIMESTAMP", f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def validate_payload(payload: Any, required_fields: tuple[str, ...]) -> None:
    if not isinstance(payload, dict) or set(payload) != {"columns", "rows"}:
        raise IngressError("MALFORMED_PAYLOAD", "payload must contain exactly columns and rows")
    columns, rows = payload["columns"], payload["rows"]
    if (not isinstance(columns, list) or not columns or
            any(not isinstance(name, str) or not name.strip() for name in columns) or
            len(set(columns)) != len(columns)):
        raise IngressError("MALFORMED_PAYLOAD", "payload columns must be non-empty and unique")
    missing = sorted(set(required_fields) - set(columns))
    if missing:
        raise IngressError("MISSING_REQUIRED_FIELDS", "required columns missing: " + ", ".join(missing))
    if not isinstance(rows, list) or not rows:
        raise IngressError("EMPTY_BATCH", "payload must contain at least one data row")
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict) or set(row) != set(columns):
            raise IngressError("INCOMPLETE_BATCH", f"row {index} does not match declared columns")
        for name in required_fields:
            value = row.get(name)
            if not isinstance(value, str) or not value.strip():
                raise IngressError("MISSING_REQUIRED_FIELDS", f"row {index} has an empty required field: {name}")


def canonical_envelope(*, batch_id: str, source_id: str, source_type: str,
                       schema_version: str, as_of_timestamp: str, received_at: str,
                       digest: str, idempotency_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract": "sezar.ingress-envelope/v1",
        "batch_id": batch_id,
        "source_id": source_id,
        "source_type": source_type,
        "schema_version": schema_version,
        "as_of_timestamp": as_of_timestamp,
        "received_at": received_at,
        "sha256": digest,
        "idempotency_key": idempotency_key,
        "payload": payload,
        "validation_status": "ACCEPTED",
        "rejection_reason": None,
    }
