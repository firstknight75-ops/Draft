"""Trace-bound decision explanations (D06).

ExplanationResult/v1 is built only from an immutable recorded decision trace and
its existing deterministic renderer. It never re-evaluates a decision, selects
current policy, or writes state.
"""
from .data import fingerprint

CONTRACT = "ExplanationResult/v1"


def _string_list(value):
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _legacy_confidence(trace):
    assessment = trace.get("confidence_assessment")
    return assessment if isinstance(assessment, dict) else None


def _facts(trace):
    facts = []
    if trace.get("contract") == "DecisionRevision/v1":
        for field in ("revision", "issue_id", "strategy_snapshot_id",
                      "conflict_snapshot_id", "portfolio_snapshot_id",
                      "schedule_snapshot_id", "forecast_version",
                      "integration_status"):
            value = trace.get(field)
            if value is not None:
                facts.append(f"{field}={value}")
        measurement = trace.get("measurement")
        if isinstance(measurement, dict):
            for field in ("subject", "metric", "unit", "baseline", "target",
                          "expected", "start", "end"):
                if field in measurement:
                    facts.append(f"measurement_{field}={measurement[field]}")
        return facts
    evidence = trace.get("evidence")
    if isinstance(evidence, dict):
        if isinstance(evidence.get("id"), str):
            facts.append(f"evidence_id={evidence['id']}")
        if isinstance(evidence.get("kind"), str):
            facts.append(f"evidence_kind={evidence['kind']}")
    for field in ("engine", "skill", "policy_version"):
        value = trace.get(field)
        if isinstance(value, str) and value:
            facts.append(f"{field}={value}")
    recommendation = trace.get("recommended")
    if isinstance(recommendation, str):
        facts.append(f"recommendation={recommendation}")
    return facts


def _reasons(trace):
    if trace.get("contract") == "DecisionRevision/v1":
        reasons = []
        evaluation = trace.get("evaluation")
        if isinstance(evaluation, dict):
            for field in ("status", "ranking", "policy_approval_status",
                          "recommendation_eligible"):
                if field in evaluation:
                    reasons.append(f"evaluation_{field}={evaluation[field]}")
        recommendation = trace.get("recommendation")
        if isinstance(recommendation, str):
            reasons.append(f"recorded_recommendation={recommendation}")
        return reasons
    calculation = trace.get("calculation")
    reasons = []
    if isinstance(calculation, dict):
        for key in sorted(calculation):
            value = calculation[key]
            if isinstance(value, (str, int, float, bool)) or value is None:
                reasons.append(f"calculation_{key}={value}")
    recommendation = trace.get("recommended")
    if isinstance(recommendation, str):
        reasons.append(f"recorded_recommendation={recommendation}")
    return reasons


def _assumptions(trace):
    values = []
    if trace.get("contract") == "DecisionRevision/v1":
        uncertainty = trace.get("uncertainty")
        if isinstance(uncertainty, str) and uncertainty.strip():
            values.append(uncertainty)
        alternatives = trace.get("alternatives")
        if isinstance(alternatives, dict):
            for name in sorted(alternatives):
                option = alternatives[name]
                if not isinstance(option, dict):
                    continue
                for item in _string_list(option.get("assumptions")):
                    values.append(f"{name}: {item}")
    else:
        confidence = trace.get("confidence")
        if isinstance(confidence, str) and confidence.strip():
            values.append(confidence)
    return sorted(set(values))


def _confidence_limits(trace):
    assessment = _legacy_confidence(trace)
    if assessment is not None:
        return {
            "level": assessment.get("level"),
            "probability": assessment.get("probability"),
            "reasons": _string_list(assessment.get("reasons")),
            "limitations": _string_list(assessment.get("limitations")),
            "source_authority": assessment.get("source_authority"),
            "freshness": assessment.get("freshness"),
            "completeness": assessment.get("completeness"),
            "eligibility": assessment.get("eligibility"),
        }
    limitations = []
    if trace.get("contract") == "DecisionRevision/v1":
        uncertainty = trace.get("uncertainty")
        if isinstance(uncertainty, str) and uncertainty.strip():
            limitations.append(uncertainty)
    else:
        confidence = trace.get("confidence")
        if isinstance(confidence, str) and confidence.strip():
            limitations.append(confidence)
    return {
        "level": None,
        "probability": None,
        "reasons": [],
        "limitations": limitations,
        "source_authority": None,
        "freshness": None,
        "completeness": None,
        "eligibility": None,
    }


def _evidence_gaps(trace):
    assessment = _legacy_confidence(trace)
    if assessment is not None:
        return {
            "recorded_assessment": True,
            "missing_fields": _string_list(assessment.get("missing_fields")),
            "invalid_fields": _string_list(assessment.get("invalid_fields")),
            "reasons": _string_list(assessment.get("reasons")),
        }
    reasons = []
    evaluation = trace.get("evaluation")
    recommendation = trace.get("recommendation")
    if isinstance(evaluation, dict) and isinstance(evaluation.get("alternatives"), list):
        for item in evaluation["alternatives"]:
            if isinstance(item, dict) and item.get("alternative") == recommendation:
                for missing in _string_list(item.get("missing")):
                    reasons.append(f"MISSING_EFFECT:{missing}")
                for violation in _string_list(item.get("violations")):
                    reasons.append(f"VIOLATED_CONSTRAINT:{violation}")
    return {
        "recorded_assessment": False,
        "missing_fields": [],
        "invalid_fields": [],
        "reasons": sorted(set(reasons)),
    }


def _risks(trace):
    limits = _confidence_limits(trace)
    risks = list(limits["limitations"])
    if trace.get("contract") == "DecisionRevision/v1":
        status = trace.get("integration_status")
        if status is not None and status != "COMPLETE":
            risks.append(f"decision integration status is {status}")
    elif limits["reasons"]:
        risks.extend(f"evidence risk: {reason}" for reason in limits["reasons"])
    return risks


def build_explanation(trace, rendered, *, decision_id=None):
    if not isinstance(trace, dict) or not isinstance(rendered, dict):
        raise ValueError("decision trace and rendered explanation must be objects")
    trace_contract = trace.get("contract", "legacy")
    if trace_contract == "DecisionRevision/v1":
        trace_id = trace.get("decision_id")
        if decision_id is not None and decision_id != trace_id:
            raise ValueError("decision identifier does not match the recorded trace")
    else:
        trace_id = decision_id
    if not isinstance(trace_id, str) or not trace_id.strip():
        raise ValueError("decision identifier is required for explanation")
    recommendation = rendered.get("recommendation")
    if recommendation is None:
        recommendation = trace.get("recommended", trace.get("recommendation"))
    result = dict(rendered)
    result.update({
        "contract": CONTRACT,
        "decision_id": trace_id,
        "trace_contract": trace_contract,
        "trace_hash": fingerprint(trace),
        "recommendation": recommendation,
        "facts": _facts(trace),
        "reasons": _reasons(trace),
        "assumptions": _assumptions(trace),
        "risks": _risks(trace),
        "confidence_limits": _confidence_limits(trace),
        "evidence_gaps": _evidence_gaps(trace),
        "ai_source": "NONE_LOCAL_DETERMINISTIC",
    })
    if trace_contract == "DecisionRevision/v1":
        result["issue_id"] = trace.get("issue_id")
    return result
