"""Trusted, side-effect-free method implementations for EDKSL skills.

Packages never carry executable code. They name a method in this closed allowlist.
Every method is a pure function of JSON input: no filesystem, network, process,
clock, environment, or random access. The registry checks the source of every
method at import time.
"""
from __future__ import annotations

import inspect
import math
from datetime import date
from typing import Any, Callable

BANNED_SOURCE_TOKENS = (
    "import ", "open(", "subprocess", "socket", "os.", "eval(", "exec(",
    "system(", "__import__", "compile(", "requests.", "urllib.",
)

METHODS: dict[str, Callable[[dict], dict]] = {}


class MethodError(ValueError):
    """The method rejected its validated input."""


def _number(inputs: dict, name: str, *, minimum: float | None = None) -> float:
    value = inputs.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MethodError(f"{name} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise MethodError(f"{name} must be finite")
    if minimum is not None and value < minimum:
        raise MethodError(f"{name} must be >= {minimum}")
    return value


def reorder_point_v1(inputs: dict) -> dict:
    average_daily = _number(inputs, "average_daily_demand", minimum=0)
    deviation = _number(inputs, "demand_sd_daily", minimum=0)
    lead_time = _number(inputs, "lead_time_days", minimum=0)
    service_z = _number(inputs, "service_level_z", minimum=0)
    review_period = _number(inputs, "review_period_days", minimum=0) if "review_period_days" in inputs else 0.0
    safety_stock = service_z * deviation * math.sqrt(lead_time)
    reorder_point = average_daily * (lead_time + review_period) + safety_stock
    output = {"safety_stock": round(safety_stock, 6),
              "reorder_point": round(reorder_point, 6)}
    if "on_hand" in inputs:
        on_hand = _number(inputs, "on_hand", minimum=0)
        output["reorder_required"] = on_hand <= output["reorder_point"]
    else:
        output["reorder_required"] = None
    return output


def _parse_day(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def import_batch_validation_v1(inputs: dict) -> dict:
    rows = inputs.get("rows")
    if not isinstance(rows, list) or not rows:
        raise MethodError("rows must be a non-empty array")
    today = _parse_day(inputs.get("today"))
    if today is None:
        raise MethodError("today must be an ISO date")
    seen: set[tuple] = set()
    accepted: list[dict] = []
    rejected: list[dict] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise MethodError(f"row {index} must be an object")
        row_id = row.get("row_id")
        if not isinstance(row_id, str) or not row_id:
            raise MethodError(f"row {index} needs row_id")
        codes: list[str] = []
        reasons: list[str] = []
        key = (row.get("document_id"), row.get("line_no"))
        if not key[0] or key[1] in (None, ""):
            codes.append("D-01")
            reasons.append("document_id/line_no missing")
        elif key in seen:
            codes.append("D-01")
            reasons.append("duplicate document_id+line_no")
        else:
            seen.add(key)

        quantity = row.get("quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, (int, float)):
            codes.append("D-02")
            reasons.append("quantity is not numeric")
        elif not math.isfinite(float(quantity)):
            codes.append("D-02")
            reasons.append("quantity is not finite")

        row_day = _parse_day(row.get("document_date"))
        if row_day is None:
            codes.append("D-02")
            reasons.append("document_date invalid")
        elif row_day > today:
            codes.append("D-02")
            reasons.append("document_date in the future")

        returned = row.get("return_quantity", 0)
        if isinstance(returned, bool) or not isinstance(returned, (int, float)):
            codes.append("D-03")
            reasons.append("return_quantity is not numeric")
        elif returned > 0:
            codes.append("D-03")
            reasons.append("return_quantity must be negative for returns")

        if codes:
            rejected.append({"row_id": row_id, "codes": sorted(set(codes)),
                             "reasons": reasons})
        else:
            accepted.append({"row_id": row_id, "document_id": key[0],
                             "line_no": key[1], "quantity": float(quantity),
                             "document_date": row["document_date"]})
    return {"accepted_rows": accepted, "rejected_rows": rejected,
            "accepted_count": len(accepted), "rejected_count": len(rejected)}


METHODS["reorder_point_v1"] = reorder_point_v1
METHODS["import_batch_validation_v1"] = import_batch_validation_v1

METHOD_VERSIONS = {"reorder_point_v1": "1.0.0", "import_batch_validation_v1": "1.0.0"}


def method_digest(name: str) -> str:
    from rc3.util import digest
    return digest({"method": name, "source": inspect.getsource(METHODS[name])})


def assert_pure_methods() -> dict:
    """Reject any method whose source reaches outside its arguments."""
    checked = {}
    for name, function in METHODS.items():
        source = inspect.getsource(function)
        for token in BANNED_SOURCE_TOKENS:
            if token in source:
                raise RuntimeError(f"method {name} uses forbidden {token!r}")
        checked[name] = method_digest(name)
    return checked
