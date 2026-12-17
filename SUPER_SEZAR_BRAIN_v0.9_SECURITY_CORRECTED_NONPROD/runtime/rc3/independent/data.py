"""Deterministic intake for structured inventory and market observations."""
import csv
from datetime import date
import io
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re

NUMBER = re.compile(r"[+-]?[0-9]{1,24}(?:\.[0-9]{1,12})?")
TYPES = {
    "entity_observation": ("company", "entity_type", "entity_id", "day", "observed_at",
                           "metric", "unit", "currency", "observed_value"),
    "business_actual": ("company", "product", "day", "metric", "unit", "units"),
    "performance": ("company", "product", "day", "site", "channel", "currency",
                    "units", "planned_units", "revenue", "planned_revenue", "cost", "planned_cost"),
    "execution_receipt": ("company", "day", "decision_checksum", "execution_ref"),
    "inventory": ("company", "product", "day", "on_hand", "average_daily_demand",
                  "demand_sd_daily", "lead_time_days"),
    "credit": ("company", "customer", "day", "currency", "balance", "overdue", "credit_limit"),
    "credit_outcome": ("company", "customer", "day", "currency", "expected", "actual"),
    "demand_actual": ("company", "product", "day", "units"),
    "market": ("company", "product", "day", "competitor", "price", "currency"),
    "market_observation": ("company", "product", "day", "seller_type", "seller", "price", "currency",
                           "region", "channel", "unit", "pack_size", "observed_at", "received_at"),
    "outcome": ("company", "product", "day", "expected", "actual"),
}
OPTIONAL_FIELDS = {"market_observation": frozenset({"observed_at", "received_at"})}
NUMERIC = set().union(TYPES["performance"][6:], TYPES["inventory"][3:],
                      ("price", "pack_size", "expected", "actual", "balance", "overdue", "credit_limit", "units"))

def entity_fields(kind):
    if kind == "entity_observation":
        return ("company","entity_type","entity_id","day","metric","unit","currency")
    if kind == "business_actual":
        return ("company", "product", "day", "metric", "unit")
    if kind == "performance":
        return ("company", "product", "day", "site", "channel", "currency")
    if kind == "execution_receipt":
        return ("company", "execution_ref")

    if kind in ("credit", "credit_outcome"):
        return ("company", "customer", "day", "currency")
    if kind == "market_observation":
        return ("company", "product", "day", "seller_type", "seller", "currency",
                "region", "channel", "unit", "pack_size")
    fields = ("company", "product", "day")
    return fields + ("competitor", "currency") if kind == "market" else fields


def normalized_measurements(row):
    return {field: Decimal(value) if field in NUMERIC or field == "observed_value" else value for field, value in row.items()}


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
    fields = TYPES.get(kind)
    if not fields:
        return {"classification": "UNCLASSIFIED", "records": []}
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source required")
    optional = OPTIONAL_FIELDS.get(kind, frozenset())
    if not isinstance(mapping, dict) or not (set(fields) - optional).issubset(mapping.keys()) or not (
        mapping.keys() <= set(fields)
    ) or any(not isinstance(v, str) or not v for v in mapping.values()) or len(set(mapping.values())) != len(mapping):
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
                if field in optional:
                    continue
                issues[field] = "MISSING"
                continue
            if value == "UNKNOWN":
                issues[field] = "UNKNOWN"
                continue
            try:
                if field == "observed_value":
                    if type(value) is int:
                        value = str(value)
                    if not isinstance(value,str) or not NUMBER.fullmatch(value):
                        raise ValueError("invalid exact signed observation")
                elif field in ("observed_at", "received_at"):
                    from .entitlement import utc
                    utc(value)
                elif field in NUMERIC:
                    value = decimal_string(value)
                    if kind == "market_observation" and field == "pack_size":
                        value = format(Decimal(value).normalize(), "f")
                elif field == "day":
                    day = date.fromisoformat(value)
                    if day.isoformat() != value or day > anchor:
                        raise ValueError("invalid date")
                    freshness_limit = 3650 if kind == "market_observation" else max_age_days
                    if (anchor - day).days > freshness_limit:
                        issues[field] = "STALE"
                elif not isinstance(value, str) or not value.strip():
                    raise ValueError("missing identifier")
                elif field == "decision_checksum" and not re.fullmatch("[a-f0-9]{64}", value):
                    raise ValueError("invalid decision checksum")
                elif field == "currency" and not re.fullmatch(
                        "[A-Z]{3}|NONE" if kind == "entity_observation" else "[A-Z]{3}", value):
                    raise ValueError("invalid currency")
                elif kind == "market_observation" and field == "seller_type" and value not in ("COMPANY", "COMPETITOR"):
                    raise ValueError("invalid seller type")
                data[field] = value
            except (ValueError, TypeError, AttributeError):
                issues[field] = "INVALID"
        if kind == "market_observation" and not issues:
            if Decimal(data["price"]) <= 0 or Decimal(data["pack_size"]) <= 0:
                issues["price" if Decimal(data["price"]) <= 0 else "pack_size"] = "NON_POSITIVE"
        if kind == "credit" and not issues and Decimal(data["overdue"]) > Decimal(data["balance"]):
            issues["overdue"] = "EXCEEDS_BALANCE"
        record = {"data": data, "issues": issues, "lineage": {
            field: {"source": source, "row": index, "column": column}
            for field, column in mapping.items()}, "source_digest": fingerprint(row)}
        records.append(record)
        if not issues:
            key = tuple(data[f] for f in entity_fields(kind))
            identities.setdefault(key, []).append(record)
    for group in identities.values():
        if len(group) > 1:
            status = "DUPLICATED" if all(normalized_measurements(r["data"]) == normalized_measurements(group[0]["data"])
                                         for r in group) else "CONFLICTING"
            for item in group:
                item["issues"]["entity"] = status
    for record in records:
        record["status"] = "VALIDATED" if not record["issues"] else "INSUFFICIENT"
    return {"classification": kind, "as_of": as_of, "records": records,
            "source_authority": "declared by operator; validation does not verify provenance"}


def csv_rows(content, mapping):
    if not isinstance(content, str) or not content or len(content.encode()) > 5_000_000:
        raise ValueError("expected a CSV export of at most 5 MB")
    table = csv.DictReader(io.StringIO(content.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        headers = table.fieldnames
    except csv.Error as exc:
        raise ValueError("invalid CSV header") from exc
    if not headers or len(set(headers)) != len(headers):
        raise ValueError("CSV headers must be unique")
    if not isinstance(mapping, dict) or any(field not in headers for field in mapping.values()):
        raise ValueError("CSV header does not match the supplied map")
    rows = []
    try:
        for row in table:
            if len(rows) == 10000 or None in row or any(value is None for value in row.values()):
                raise ValueError("CSV row count or width is invalid")
            if table.line_num != len(rows) + 2:
                raise ValueError("CSV must contain one physical line per record for lineage")
            rows.append(row)
    except csv.Error as exc:
        raise ValueError("invalid CSV export") from exc
    if not rows:
        raise ValueError("CSV export contains no records")
    return rows
