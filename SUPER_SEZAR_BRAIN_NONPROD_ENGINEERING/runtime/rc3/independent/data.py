"""Deterministic intake for structured inventory and market observations."""
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re

NUMBER = re.compile(r"[+-]?[0-9]{1,24}(?:\.[0-9]{1,12})?")
TYPES = {
    "inventory": ("company", "product", "day", "on_hand", "average_daily_demand",
                  "demand_sd_daily", "lead_time_days"),
    "market": ("company", "product", "day", "competitor", "price", "currency"),
    "outcome": ("company", "product", "day", "expected", "actual"),
}
NUMERIC = set().union(TYPES["inventory"][3:], ("price", "expected", "actual"))


def stable(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def fingerprint(value):
    return sha256(stable(value).encode()).hexdigest()


def decimal_string(value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not NUMBER.fullmatch(value):
        raise ValueError("expected an exact decimal string or integer")
    try:
        if Decimal(value) < 0:
            raise ValueError("negative measurement")
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    return value


def intake(kind, source, rows, mapping, as_of, max_age_days=30):
    """Validate a batch against a canonical schema.

    RC3-BRAIN-09: an unrecognised ``kind`` is reported as a validation error so
    the caller cannot mistake a typo for a successful empty ingest.
    """
    fields = TYPES.get(kind)
    if not fields:
        return {"classification": "UNCLASSIFIED", "records": [],
                "validation_error": f"unknown evidence kind: {kind!r}; "
                                    f"expected one of {sorted(TYPES)}"}
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source required")
    if not isinstance(mapping, dict) or mapping.keys() != set(fields) or any(
        not isinstance(v, str) or not v for v in mapping.values()
    ) or len(set(mapping.values())) != len(fields):
        raise ValueError("provide a unique source column for each canonical field")
    if type(max_age_days) is not int or max_age_days < 0:
        raise ValueError("invalid freshness limit")
    anchor = date.fromisoformat(as_of)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("rows must be objects")
    records = []
    identities = {}
    for index, row in enumerate(rows, 1):
        data, issues = {}, {}
        for field, column in mapping.items():
            value = row.get(column)
            if value is None or value == "":
                issues[field] = "MISSING"
                continue
            if value == "UNKNOWN":
                issues[field] = "UNKNOWN"
                continue
            try:
                if field in NUMERIC:
                    value = decimal_string(value)
                elif field == "day":
                    day = date.fromisoformat(value)
                    if day.isoformat() != value or day > anchor:
                        raise ValueError("invalid date")
                    if (anchor - day).days > max_age_days:
                        issues[field] = "STALE"
                elif not isinstance(value, str) or not value.strip():
                    raise ValueError("missing identifier")
                elif field == "currency" and not re.fullmatch("[A-Z]{3}", value):
                    raise ValueError("invalid currency")
                data[field] = value
            except (ValueError, TypeError):
                issues[field] = "INVALID"
        entity_fields = ("company", "product", "day")
        if kind == "market":
            entity_fields += ("competitor", "currency")
        record = {"data": data, "issues": issues, "lineage": {
            field: {"source": source, "row": index, "column": column}
            for field, column in mapping.items()}, "source_digest": fingerprint(row)}
        records.append(record)
        if not issues:
            key = tuple(data[f] for f in entity_fields)
            identities.setdefault(key, []).append(record)
    for group in identities.values():
        if len(group) > 1:
            status = "DUPLICATED" if all(r["data"] == group[0]["data"] for r in group) else "CONFLICTING"
            for item in group:
                item["issues"]["entity"] = status
    for record in records:
        record["status"] = "VALIDATED" if not record["issues"] else "INSUFFICIENT"
    return {"classification": kind, "as_of": as_of, "records": records,
            "source_authority": "declared by operator; validation does not verify provenance"}
