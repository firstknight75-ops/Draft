"""Canonical UTC period and monetary-value contract for decision engines.

The legacy horizon label remains a planning identifier. When temporal metadata is
supplied, all monetary values are pinned to one explicit UTC interval and basis.
"""
from datetime import datetime, timezone
import re

VALUE_BASIS = "NET_INCREMENTAL_VALUE"
_CURRENCY = re.compile(r"^[A-Z]{3}$")


def utc_instant(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO-8601 UTC timestamp")
    raw = value.strip()
    try:
        parsed = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 UTC timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"{field} must include an explicit UTC offset")
    return parsed.astimezone(timezone.utc)


def value_time_contract(period_start, period_end, effective_at, value_unit, value_basis):
    temporal = (period_start is not None, period_end is not None, effective_at is not None)
    if any(temporal) and not all(temporal):
        raise ValueError("period_start, period_end and effective_at must be supplied together")
    if value_basis != VALUE_BASIS:
        raise ValueError("value_basis must be NET_INCREMENTAL_VALUE")
    if not any(temporal):
        if value_unit is not None and (not isinstance(value_unit, str) or not _CURRENCY.fullmatch(value_unit)):
            raise ValueError("value_unit must be a three-letter uppercase currency code")
        return None
    if not isinstance(value_unit, str) or not _CURRENCY.fullmatch(value_unit):
        raise ValueError("value_unit must be a three-letter uppercase currency code")
    start = utc_instant(period_start, "period_start")
    end = utc_instant(period_end, "period_end")
    effective = utc_instant(effective_at, "effective_at")
    if start >= end or not start <= effective < end:
        raise ValueError("effective_at must fall inside the half-open UTC value period")
    if not isinstance(value_unit, str) or not _CURRENCY.fullmatch(value_unit):
        raise ValueError("value_unit must be a three-letter uppercase currency code")
    if value_basis != VALUE_BASIS:
        raise ValueError("value_basis must be NET_INCREMENTAL_VALUE")
    return {
        "period_start": start.isoformat().replace("+00:00", "Z"),
        "period_end": end.isoformat().replace("+00:00", "Z"),
        "effective_at": effective.isoformat().replace("+00:00", "Z"),
        "value_unit": value_unit,
        "value_basis": value_basis,
    }


def require_row_value_contract(row, contract, horizon):
    if contract is None:
        return
    expected = {
        "value_unit": contract["value_unit"],
        "value_basis": contract["value_basis"],
        "value_period": horizon,
    }
    if any(row.get(key) != value for key, value in expected.items()):
        raise ValueError("decision value unit, basis or period differs from the portfolio contract")
