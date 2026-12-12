"""A deterministic replenishment decision using the existing EDKSL skill."""
from decimal import Decimal, localcontext
import math

from rc3.edksl.methods import METHODS, method_digest, METHOD_VERSIONS
from .data import fingerprint

ENGINE = "brain.replenishment/v1"
DEFAULT_POLICY = {"service_level_z": "0", "review_period_days": "0"}


class SkillDriftError(ValueError):
    """The deployed skill differs from the one recorded in a decision trace."""


def skill_identity(name="reorder_point_v1"):
    """Version and content digest of a deployed skill (RC3-BRAIN-06)."""
    if name not in METHODS:
        raise SkillDriftError(f"skill not deployed: {name}")
    return {"version": METHOD_VERSIONS.get(name), "digest": method_digest(name)}


def _decimal_inputs(data, policy):
    """Exact decimal arithmetic: no float conversion on the decision path.

    RC3-BRAIN-08: the delivered engine converted validated decimal strings to
    binary floats before comparing on-hand against the reorder point, which
    flipped the recommendation at the boundary.  Values are now parsed exactly
    and the skill is fed decimal strings.
    """
    with localcontext() as context:
        context.prec = 50
        inputs = {}
        for key in ("on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days"):
            inputs[key] = str(Decimal(data[key]))
        for key, value in policy.items():
            inputs[key] = str(Decimal(value))
    return inputs


def evaluate(evidence, policy, version, *, knowledge=None, sufficiency=None,
             policy_sources=None, base_policy=None, skill="reorder_point_v1"):
    """Evaluate one inventory observation under one policy.

    Everything that influenced the verdict is recorded in the returned trace so
    that the Explanation Engine can render it and replay can reproduce it.
    """
    data = evidence["data"]
    with localcontext() as context:
        context.prec = 50
        inputs = {key: Decimal(data[key]) for key in
                  (("on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days"))}
        inputs.update({key: Decimal(value) for key, value in policy.items()})
        # Exact decision arithmetic, mirroring reorder_point_v1 but without float.
        safety_stock = inputs["service_level_z"] * inputs["demand_sd_daily"] * inputs[
            "lead_time_days"].sqrt()
        reorder_point = (inputs["average_daily_demand"] *
                         (inputs["lead_time_days"] + inputs["review_period_days"]) +
                         safety_stock)
        reorder_required = inputs["on_hand"] <= reorder_point
        exact = {"safety_stock": str(safety_stock.normalize()) if safety_stock else "0",
                 "reorder_point": str(reorder_point.normalize()) if reorder_point else "0"}
        calculation = {"safety_stock": round(float(safety_stock), 6),
                       "reorder_point": round(float(reorder_point), 6),
                       "reorder_required": bool(reorder_required),
                       "exact_decimal": exact,
                       "arithmetic": "exact decimal (prec=50)",
                       "skill": skill,
                       "skill_version": METHOD_VERSIONS.get(skill)}
        # The registered skill must agree with the exact arithmetic on this input.
        skill_out = METHODS[skill]({key: float(value) for key, value in inputs.items()})
        if bool(skill_out["reorder_required"]) != bool(reorder_required):
            raise ValueError(
                "skill/engine disagreement at the decision boundary: "
                f"exact={reorder_required} skill={skill_out['reorder_required']}")
    if not all(math.isfinite(calculation[key]) for key in ("reorder_point", "safety_stock")):
        raise ValueError("skill returned non-finite results")
    identity = skill_identity(skill)
    return {
        "engine": ENGINE,
        "skill": skill,
        "skill_version": identity["version"],
        "skill_digest": identity["digest"],
        "policy_version": version,
        "policy": policy,
        "base_policy": base_policy if base_policy is not None else dict(policy),
        "policy_sources": policy_sources or {},
        "knowledge": knowledge or [],
        "sufficiency": sufficiency or {},
        "evidence_digest": fingerprint(evidence),
        "evidence": evidence,
        "skill_inputs": {key: str(value) for key, value in inputs.items()},
        "calculation": calculation,
        "recommended": "REPLENISH" if reorder_required else "HOLD",
        "approval_status": "HUMAN_REVIEW_REQUIRED",
        "execution": "PROHIBITED",  # RC3-BRAIN-10: the Brain never executes an ERP action
        "confidence": (sufficiency or {}).get("confidence_band", "UNASSESSED"),
    }


def explain(trace):
    """Render a recorded decision as a full explanation (RC3-BRAIN-11).

    The Explanation Engine is deliberately separate from the Decision Engine and
    works only from the stored trace: it cannot invent evidence or retroactively
    produce reasoning that was not part of the original decision.
    """
    choice = trace["recommended"]
    rejected = "HOLD" if choice == "REPLENISH" else "REPLENISH"
    sufficiency = trace.get("sufficiency") or {}
    knowledge = trace.get("knowledge") or []
    calculation = trace.get("calculation", {})
    return {
        "issue": {"type": "inventory_replenishment",
                  "entity": {"company": trace["evidence"]["data"].get("company"),
                             "product": trace["evidence"]["data"].get("product")},
                  "as_of": trace["evidence"]["data"].get("day")},
        "recommendation": choice,
        "evidence": trace["evidence"],
        "evidence_digest": trace.get("evidence_digest"),
        "data_sufficiency": {
            "verdict": sufficiency.get("verdict", "UNASSESSED"),
            "confidence": sufficiency.get("confidence"),
            "band": sufficiency.get("confidence_band", trace.get("confidence")),
            "components": sufficiency.get("components", {}),
            "authority_ceiling": sufficiency.get("authority_ceiling"),
        },
        "applied_knowledge": [
            {"id": doc.get("id"), "doc_id": doc.get("doc_id"),
             "version": doc.get("version"), "kind": doc.get("kind"),
             "title": doc.get("title"), "provenance": doc.get("provenance")}
            for doc in knowledge],
        "policy": trace["policy"],
        "base_policy": trace.get("base_policy", trace["policy"]),
        "policy_sources": trace.get("policy_sources", {}),
        "policy_version": trace["policy_version"],
        "skill": trace["skill"],
        "skill_version": trace.get("skill_version"),
        "decision_rule": {
            "statement": "REPLENISH when on_hand <= reorder_point, otherwise HOLD",
            "reorder_point": calculation.get("reorder_point"),
            "exact_reorder_point": (calculation.get("exact_decimal") or {}).get("reorder_point"),
            "on_hand": trace.get("skill_inputs", {}).get("on_hand"),
            "arithmetic": calculation.get("arithmetic"),
        },
        "alternatives": {
            "REPLENISH": {"meaning": "on hand at or below the reorder point",
                          "selected": choice == "REPLENISH"},
            "HOLD": {"meaning": "on hand above the reorder point",
                     "selected": choice == "HOLD"},
        },
        "selected": choice,
        "rejected": rejected,
        "expected_impact": "no automatic action; a human places any order outside the Brain",
        "risks": [
            "demand and lead-time assumptions are operator-supplied and not forecast here",
            "source provenance is declared, not authenticated",
        ],
        "assumptions": [
            "the observation day is representative of current stock",
            "policy values reflect approved governance for this company",
        ],
        "confidence": trace.get("confidence"),
        "limitations": [
            "No purchase order, transfer, or ERP write is generated.",
            "Confidence ceiling is CORROBORATED; VERIFIED requires authenticated provenance.",
        ],
        "required_approvals": ["human approval before any external execution"],
        "execution": trace.get("execution", "PROHIBITED"),
    }
