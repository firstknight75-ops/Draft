"""Deterministic mapping from accepted ingress rows to explicit Brain target rows.

No Brain package is imported. Profiles mirror the currently inspected public evidence
shapes and are always revalidated by Brain after a future authorized CLI handoff.
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from typing import Any

from ..integrity import canonical_json, sha256_bytes

_PROFILE_FILE = Path(__file__).with_name("profiles.v1.json")
_ALLOWED_TARGETS = {"business_actual", "performance", "inventory", "credit"}
_NUMBER = re.compile(r"\+?[0-9]{1,24}(?:\.[0-9]{1,12})?\Z")
_CURRENCY = re.compile(r"[A-Z]{3}\Z")


class MappingError(ValueError):
    def __init__(self, stage: str, code: str, message: str):
        super().__init__(message)
        self.stage = stage
        self.code = code


def _reject(stage, code, message):
    raise MappingError(stage, code, message)


def _load_profile(profile_name: str, mapping_version: str | None):
    try:
        contract = json.loads(_PROFILE_FILE.read_text(encoding="utf-8"))
        if contract.get("mapping_contract") != "sezar.business-mapping/v1":
            raise ValueError
        if mapping_version is not None and mapping_version != contract.get("mapping_version"):
            _reject("MAPPING", "MAPPING_VERSION_MISMATCH", "requested mapping version is not installed")
        profile = contract["profiles"][profile_name]
    except MappingError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        _reject("MAPPING", "UNKNOWN_MAPPING_PROFILE", "mapping profile or contract is unavailable")
    if profile.get("target_evidence_type") not in _ALLOWED_TARGETS:
        _reject("MAPPING", "UNSUPPORTED_EVIDENCE_TYPE", "mapping target evidence type is unsupported")
    fields = profile.get("fields")
    if not isinstance(profile.get("source_types"), list) or not profile["source_types"]:
        _reject("MAPPING", "INVALID_MAPPING_CONTRACT", "mapping profile must explicitly enumerate source types")
    if not isinstance(fields, list) or not fields:
        _reject("MAPPING", "INVALID_MAPPING_CONTRACT", "mapping profile has no field rules")
    sources = [rule.get("source_field") for rule in fields]
    targets = [rule.get("target_field") for rule in fields]
    if (len(set(sources)) != len(sources) or len(set(targets)) != len(targets) or
            any(rule.get("transformation") != "identity" or rule.get("required") is not True
                or rule.get("default_policy") != "REJECT_MISSING"
                or rule.get("rejection_policy") != "REJECT_WHOLE_BATCH"
                for rule in fields)):
        _reject("MAPPING", "INVALID_MAPPING_CONTRACT", "mapping rules must be unique, required and explicit identity transforms")
    profile_digest = sha256_bytes(canonical_json({
        "mapping_contract": contract["mapping_contract"],
        "mapping_version": contract["mapping_version"],
        "profile_name": profile_name,
        "profile": profile,
    }))
    return contract, profile, profile_digest


def _iso_day(value, field):
    if not isinstance(value, str):
        _reject("BUSINESS_DATA", "INVALID_DATE", f"{field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        _reject("BUSINESS_DATA", "INVALID_DATE", f"{field} must be an ISO date")
    if parsed.isoformat() != value:
        _reject("BUSINESS_DATA", "INVALID_DATE", f"{field} must be a canonical ISO date")
    return parsed


def _amount(value, field):
    if not isinstance(value, str) or not _NUMBER.fullmatch(value):
        _reject("BUSINESS_DATA", "INVALID_NUMERIC_VALUE", f"{field} must be an exact non-negative decimal")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        _reject("BUSINESS_DATA", "INVALID_NUMERIC_VALUE", f"{field} must be an exact non-negative decimal")
    if not amount.is_finite() or amount < 0:
        _reject("BUSINESS_DATA", "INVALID_NUMERIC_VALUE", f"{field} must be an exact non-negative decimal")
    return amount


def _period(value):
    if not isinstance(value, dict) or set(value) != {"start", "end", "as_of"}:
        _reject("BUSINESS_DATA", "INVALID_BUSINESS_PERIOD", "business_period requires explicit start, end and as_of dates")
    start, end, as_of = (_iso_day(value[name], f"business_period.{name}") for name in ("start", "end", "as_of"))
    if start > end or as_of < end:
        _reject("BUSINESS_DATA", "INVALID_BUSINESS_PERIOD", "period bounds must be ordered and as_of must not precede period end")
    return {"start": start.isoformat(), "end": end.isoformat(), "as_of": as_of.isoformat()}, (start, end, as_of)


def map_and_validate(envelope: dict, *, profile_name: str, company_id: str,
                     business_period: dict, mapping_version: str | None = None,
                     unit_context: dict[str, str] | None = None) -> dict[str, Any]:
    """Return all-or-nothing mapped rows and field-level lineage; never submits or persists."""
    if (not isinstance(envelope, dict) or envelope.get("contract") != "sezar.ingress-envelope/v1" or
            envelope.get("validation_status") != "ACCEPTED" or envelope.get("schema_version") != "1.0" or
            not re.fullmatch(r"[0-9a-f]{64}", envelope.get("sha256", ""))):
        _reject("ENVELOPE", "INVALID_ENVELOPE", "only a valid accepted ingress v1 envelope can be mapped")
    if not isinstance(company_id, str) or not company_id.strip():
        _reject("AUTHORIZATION", "COMPANY_SCOPE_REQUIRED", "an explicit authorized company scope is required")
    contract, profile, profile_digest = _load_profile(profile_name, mapping_version)
    if envelope.get("source_type") not in profile["source_types"] or envelope.get("source_type") not in contract["source_types"]:
        _reject("MAPPING", "UNSUPPORTED_SOURCE_TYPE", "mapping profile does not support this source type")
    period, (period_start, period_end, brain_as_of) = _period(business_period)
    payload = envelope.get("payload")
    if not isinstance(payload, dict) or not isinstance(payload.get("columns"), list) or not isinstance(payload.get("rows"), list):
        _reject("ENVELOPE", "INVALID_PAYLOAD", "accepted envelope payload is malformed")
    rules = profile["fields"]
    by_source = {rule["source_field"]: rule for rule in rules}
    columns = payload["columns"]
    if len(columns) != len(set(columns)):
        _reject("MAPPING", "AMBIGUOUS_SOURCE_FIELDS", "source headers are duplicated")
    missing = sorted(set(by_source) - set(columns))
    unknown = sorted(set(columns) - set(by_source))
    if missing:
        _reject("MAPPING", "MISSING_MAPPED_FIELD", "required mapping fields missing: " + ", ".join(missing))
    if unknown:
        _reject("MAPPING", "UNKNOWN_SOURCE_FIELD", "unmapped source fields: " + ", ".join(unknown))
    if not payload["rows"]:
        _reject("BUSINESS_DATA", "EMPTY_BATCH", "an empty batch cannot be mapped")

    target = profile["target_evidence_type"]
    unique_fields = profile["uniqueness_key"]
    seen = set()
    currencies = set()
    units_by_metric = {}
    mapped_rows, lineage = [], []
    required_units = target in {"inventory", "performance"}
    if required_units:
        unit_context = unit_context or {}
    for number, source_row in enumerate(payload["rows"], 1):
        if not isinstance(source_row, dict) or set(source_row) != set(columns):
            _reject("BUSINESS_DATA", "PARTIAL_BATCH", f"row {number} does not contain the complete declared schema")
        row = {rule["target_field"]: source_row[rule["source_field"]] for rule in rules}
        if row.get("company") != company_id:
            _reject("AUTHORIZATION", "COMPANY_SCOPE_MISMATCH", f"row {number} company differs from authorized scope")
        for field in ("company", "product", "customer", "metric", "unit", "site", "channel"):
            value = row.get(field)
            if field in row and (not isinstance(value, str) or not value.strip()):
                _reject("BUSINESS_DATA", "MISSING_BUSINESS_IDENTIFIER", f"row {number} requires {field}")
        day = _iso_day(row.get("day"), f"row {number}.day")
        if day < period_start or day > period_end or day > brain_as_of:
            _reject("BUSINESS_DATA", "DATE_OUTSIDE_PERIOD", f"row {number} day is outside the declared period/as_of")
        for field in ("units", "planned_units", "revenue", "planned_revenue", "cost", "planned_cost",
                      "on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days",
                      "balance", "overdue", "credit_limit"):
            if field in row:
                _amount(row[field], f"row {number}.{field}")
        if "currency" in row:
            currency = row["currency"]
            if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
                _reject("BUSINESS_DATA", "INVALID_CURRENCY", f"row {number} currency must be a three-letter uppercase code")
            currencies.add(currency)
        if "overdue" in row and Decimal(row["overdue"]) > Decimal(row["balance"]):
            _reject("BUSINESS_DATA", "OVERDUE_EXCEEDS_BALANCE", f"row {number} overdue exceeds balance")
        if "unit" in row:
            metric_key = (row.get("product"), row.get("metric"))
            prior_unit = units_by_metric.setdefault(metric_key, row["unit"])
            if prior_unit != row["unit"]:
                _reject("BUSINESS_DATA", "INCONSISTENT_UNIT", f"row {number} uses an inconsistent unit for the same product/metric")
        if required_units:
            product = row.get("product")
            unit = unit_context.get(product)
            if not isinstance(unit, str) or not unit.strip():
                _reject("BUSINESS_DATA", "UNIT_CONTEXT_REQUIRED", f"row {number} has no explicit owner-provided unit context")
        identity = tuple(row[field] for field in unique_fields)
        if identity in seen:
            _reject("BUSINESS_DATA", "DUPLICATE_BUSINESS_RECORD", f"row {number} duplicates a business identity")
        seen.add(identity)
        mapped_rows.append(row)
        lineage.append({
            "source_row": number,
            "source_id": envelope["source_id"],
            "raw_sha256": envelope["sha256"],
            "fields": {rule["target_field"]: rule["source_field"] for rule in rules},
        })
    if len(currencies) > 1:
        _reject("BUSINESS_DATA", "AMBIGUOUS_CURRENCY", "all rows in this mapped batch must use one currency")
    return {
        "mapping_contract": contract["mapping_contract"],
        "mapping_version": contract["mapping_version"],
        "mapping_sha256": profile_digest,
        "profile": profile_name,
        "source_type": envelope["source_type"],
        "target_evidence_type": target,
        "company_id": company_id,
        "business_period": period,
        "as_of": period["as_of"],
        "raw_sha256": envelope["sha256"],
        "source_id": envelope["source_id"],
        "batch_id": envelope["batch_id"],
        "rows": mapped_rows,
        "lineage": lineage,
        "unit_context": dict(unit_context or {}),
        "financial_claim": profile.get("financial_claim", "NONE"),
    }
