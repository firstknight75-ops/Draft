"""A deterministic replenishment decision using the existing EDKSL skill."""
from decimal import Decimal, localcontext
import math

from rc3.edksl.methods import reorder_point_v1
from .data import fingerprint
from .confidence import assess_record

ENGINE = "brain.replenishment/v1"
DEFAULT_POLICY = {"service_level_z": "0", "review_period_days": "0"}


DECISIONS = {
    "inventory": (ENGINE, DEFAULT_POLICY, frozenset({"REPLENISH", "HOLD"}), "outcome"),
    "credit": ("brain.credit-review/v1", {"overdue_percent_limit": "20"},
               frozenset({"REVIEW_CREDIT", "NO_ESCALATION"}), "credit_outcome"),
}


def decision_kind(trace):
    for kind, spec in DECISIONS.items():
        if trace["engine"] == spec[0]:
            return kind
    raise ValueError("unknown decision engine")


def evaluate_credit(evidence, policy, version):
    data = evidence["data"]
    balance, overdue, limit = (Decimal(data[key]) for key in ("balance", "overdue", "credit_limit"))
    threshold = Decimal(policy["overdue_percent_limit"])
    with localcontext() as decimal_context:
        decimal_context.prec = 64
        overdue_trigger = balance > 0 and overdue * 100 >= balance * threshold
        over_limit = balance > limit
        percent = str(round(overdue * 100 / balance, 6)) if balance else None
    return {
        "engine": DECISIONS["credit"][0], "skill": "credit_threshold_v1", "policy": policy,
        "policy_version": version, "evidence": evidence, "evidence_digest": fingerprint(evidence),
        "calculation": {"over_credit_limit": over_limit, "overdue_threshold_met": overdue_trigger,
                        "overdue_percent": percent, "currency": data["currency"]},
        "recommended": "REVIEW_CREDIT" if over_limit or overdue_trigger else "NO_ESCALATION",
        "approval_status": "HUMAN_REVIEW_REQUIRED",
        "confidence": "limited to operator-supplied balances and one currency",
    }


def evaluate_decision(kind, evidence, policy, version):
    if kind == "credit":
        trace = evaluate_credit(evidence, policy, version)
    else:
        trace = evaluate(evidence, policy, version)
    trace["confidence_assessment"] = assess_record(trace["evidence"], kind)
    return trace


def evaluate(evidence, policy, version):
    data = evidence["data"]
    inputs = {key: float(Decimal(data[key])) for key in
              ("on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days")}
    inputs.update({key: float(Decimal(value)) for key, value in policy.items()})
    result = reorder_point_v1(inputs)
    if not all(math.isfinite(result[key]) for key in ("reorder_point", "safety_stock")):
        raise ValueError("skill returned non-finite results")
    return {"engine": ENGINE, "skill": "reorder_point_v1",
            "policy_version": version, "policy": policy, "evidence_digest": fingerprint(evidence),
            "evidence": evidence, "skill_inputs": inputs, "calculation": result,
            "recommended": "REPLENISH" if result["reorder_required"] else "HOLD",
            "approval_status": "HUMAN_REVIEW_REQUIRED",
            "confidence": "limited to operator-supplied evidence and scoped policy"}


def explain(trace):
    """Render recorded evidence and reasoning without reselecting policy."""
    choice = trace["recommended"]
    if decision_kind(trace) == "credit":
        return {"issue": "Customer credit review", "recommendation": choice,
                "alternatives": {"REVIEW_CREDIT": "credit limit or overdue threshold triggered",
                                 "NO_ESCALATION": "no configured threshold triggered"},
                "calculation": trace["calculation"], "evidence": trace["evidence"],
                "policy_version": trace["policy_version"], "policy": trace["policy"],
                "skill": trace["skill"], "confidence": trace["confidence"], "confidence_assessment": trace.get("confidence_assessment"),
                "approval_status": trace["approval_status"],
                "limitations": ["No credit limit or ERP record is changed."]}
    return {"issue": "Inventory replenishment", "recommendation": choice,
            "alternatives": {"REPLENISH": "on hand at or below reorder point",
                             "HOLD": "on hand above reorder point"},
            "rejected": "HOLD" if choice == "REPLENISH" else "REPLENISH",
            "calculation": trace["calculation"], "evidence": trace["evidence"],
            "policy_version": trace["policy_version"], "policy": trace["policy"],
            "skill": trace["skill"], "confidence": trace["confidence"], "confidence_assessment": trace.get("confidence_assessment"),
            "approval_status": trace["approval_status"],
            "limitations": ["No purchase order, transfer, or ERP write is generated."]}
