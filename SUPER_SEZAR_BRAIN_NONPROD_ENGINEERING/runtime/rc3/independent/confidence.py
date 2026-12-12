"""Evidence sufficiency and confidence assessment.

RC3-BRAIN-05: the delivered trace carried a fixed confidence *string* rather
than a computed value, and never assessed whether the evidence was sufficient
to decide at all.  This module makes both derived from the actual evidence.

Confidence is a bounded score in [0,1] with a named band; it is derived from
freshness, completeness and history, and every component is reported so the
number can be audited.  Nothing here can report VERIFIED: source provenance is
operator-declared in this release, so the ceiling is CORROBORATED.
"""
from datetime import date

BANDS = ((0.85, "HIGH"), (0.65, "MEDIUM"), (0.4, "LOW"))
CEILING = "CORROBORATED"
SOURCE_RANK = {"erp": 0.30, "pos": 0.28, "warehouse": 0.26, "market_feed": 0.22}


class SufficiencyError(ValueError):
    pass


def _clamp(value):
    return max(0.0, min(1.0, value))


def assess(evidence, *, as_of, max_age_days, history_depth=0):
    """Return a sufficiency verdict and an auditable confidence breakdown.

    ``history_depth`` is the number of prior validated observations for the same
    company/product.  It is supplied by the caller from stored evidence.
    """
    record = evidence["data"]
    lineage = evidence.get("lineage") or {}
    issues = evidence.get("issues") or {}
    if issues:
        raise SufficiencyError("evidence with outstanding issues cannot be assessed")

    day = date.fromisoformat(record["day"])
    age = (date.fromisoformat(as_of) - day).days
    if age < 0:
        raise SufficiencyError("evidence is dated after the assessment date")
    stale = age > max_age_days

    # Freshness decays linearly over the permitted window and reaches zero when
    # the evidence is outside it.  Staleness is reported, not raised, so callers
    # always receive an explainable verdict.
    freshness = 1.0 if max_age_days == 0 else _clamp(1.0 - (age / max_age_days))
    required = ("on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days")
    present = sum(1 for field in required if record.get(field) not in (None, ""))
    completeness = present / len(required)
    depth = _clamp(history_depth / 10.0)

    # Source authority is a declared ceiling, never a verified claim.
    declared = set()
    for field in required:
        entry = lineage.get(field) or {}
        source = str(entry.get("source", "")).strip().lower()
        declared.add(SOURCE_RANK.get(source, 0.18))
    source = max(declared) if declared else 0.18

    score = round(_clamp(0.45 * freshness + 0.30 * completeness +
                         0.15 * depth + 0.10 * (source / 0.30)), 4)
    band = next((name for threshold, name in BANDS if score >= threshold), "INSUFFICIENT")
    sufficient = completeness >= 1.0 and score >= 0.4 and not stale
    if stale or not sufficient:
        # A record outside its freshness window can never be banded above
        # INSUFFICIENT, however complete it is.
        band = "INSUFFICIENT"

    return {
        "sufficient": sufficient,
        "verdict": "SUFFICIENT" if sufficient else "INSUFFICIENT",
        "confidence": score,
        "confidence_band": band,
        "authority_ceiling": CEILING,
        "authority_note": "provenance is operator-declared; VERIFIED is unattainable in this release",
        "age_days": age,
        "max_age_days": max_age_days,
        "stale": stale,
        "components": {"freshness": round(freshness, 4), "completeness": completeness,
                       "history_depth": round(depth, 4),
                       "source_authority": round(source, 4)},
        "evidence_id": evidence.get("id"),
    }
