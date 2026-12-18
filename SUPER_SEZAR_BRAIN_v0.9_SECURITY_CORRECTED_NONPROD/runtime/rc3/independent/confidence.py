"""Deterministic evidence sufficiency assessment; categorical, not probabilistic."""
from datetime import date

from .data import TYPES, OPTIONAL_FIELDS
from .reconciliation import eligibility
from .authority import require_authority


LEVELS = {"NOT_ASSESSABLE": 0, "INSUFFICIENT": 1, "LIMITED": 2, "SUPPORTED": 3}


def assess_record(record, kind, *, eligibility_status="ELIGIBLE", authority_status=None):
    if kind not in TYPES or not isinstance(record, dict):
        raise ValueError("known evidence kind and record are required")
    data, issues = record.get("data"), record.get("issues")
    if not isinstance(data, dict) or not isinstance(issues, dict):
        raise ValueError("invalid evidence record")
    optional = OPTIONAL_FIELDS.get(kind, frozenset())
    required = tuple(field for field in TYPES[kind] if field not in optional)
    missing = sorted(field for field in required if field not in data or data[field] in (None, ""))
    invalid = sorted(field for field, issue in issues.items() if issue in ("INVALID", "UNKNOWN", "MISSING"))
    stale_fields = sorted(field for field, issue in issues.items() if issue == "STALE")
    if "day" in data and record.get("as_of"):
        age_days = (date.fromisoformat(record["as_of"]) - date.fromisoformat(data["day"])).days
        max_age_days = 3650 if kind == "market_observation" else 30
        if age_days < 0 or age_days > max_age_days:
            stale_fields.append("day")
    else:
        age_days = None
    if authority_status is None:
        authority_status = "AUTHENTICATED" if record.get("signed_export") else "DECLARED_ONLY"
    known_authority_status = isinstance(authority_status, str) and authority_status in {
        "AUTHENTICATED", "DECLARED_ONLY", "UNAUTHORIZED"
    }
    reasons = []
    if not known_authority_status:
        reasons.append("UNKNOWN_SOURCE_AUTHORITY_STATUS")
    if missing:
        reasons.append("REQUIRED_FIELDS_MISSING")
    if invalid:
        reasons.append("INVALID_OR_UNKNOWN_FIELDS")
    if stale_fields:
        reasons.append("STALE_OR_FUTURE_DATED_EVIDENCE")
    if eligibility_status != "ELIGIBLE":
        reasons.append("EVIDENCE_NOT_CURRENTLY_ELIGIBLE")
    if authority_status != "AUTHENTICATED":
        reasons.append("SOURCE_AUTHORITY_NOT_AUTHENTICATED")
    if record.get("status") not in (None, "VALIDATED"):
        reasons.append("INGESTION_NOT_VALIDATED")
    freshness_unknown = age_days is None
    if freshness_unknown:
        reasons.append("FRESHNESS_NOT_ESTABLISHED")
    if missing or invalid or stale_fields or freshness_unknown or eligibility_status != "ELIGIBLE" or not known_authority_status or authority_status == "UNAUTHORIZED" or record.get("status") not in (None, "VALIDATED"):
        level = "INSUFFICIENT"
    elif authority_status == "AUTHENTICATED":
        level = "SUPPORTED"
    else:
        level = "LIMITED"
    limitations = ["A valid signature establishes issuer identity and content integrity, not the truth of the source's assertions."]
    if authority_status == "DECLARED_ONLY":
        limitations.append("The source was declared at intake; its identity was not cryptographically authenticated.")
    if missing:
        limitations.append("Required fields are absent: " + ", ".join(missing))
    if invalid:
        limitations.append("Fields contain invalid or unknown values: " + ", ".join(invalid))
    if stale_fields:
        limitations.append("Freshness must be restored for: " + ", ".join(sorted(set(stale_fields))))
    if eligibility_status != "ELIGIBLE":
        limitations.append("Evidence is not eligible for a new decision: " + eligibility_status)
    return {
        "contract": "brain.confidence-assessment/v1", "level": level, "probability": None,
        "evidence_id": record.get("id"), "evidence_kind": kind,
        "source_authority": authority_status, "eligibility": eligibility_status,
        "completeness": "INCOMPLETE" if missing or invalid else "COMPLETE",
        "freshness": "STALE" if stale_fields else ("UNKNOWN" if age_days is None else "FRESH"),
        "age_days": age_days, "required_fields": list(required), "missing_fields": missing,
        "invalid_fields": invalid, "reasons": sorted(set(reasons)), "limitations": limitations,
    }


class Confidence:
    def __init__(self, brain):
        self.brain = brain

    def assess(self, actor, evidence_ids):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        if (not isinstance(evidence_ids, list) or not evidence_ids or len(evidence_ids) > 10000
                or any(not isinstance(item, str) or not item for item in evidence_ids)
                or len(set(evidence_ids)) != len(evidence_ids)):
            raise ValueError("provide 1–10000 distinct evidence identifiers")
        results = []
        with self.brain.db.transaction() as connection:
            for evidence_id in sorted(evidence_ids):
                row = connection.execute("SELECT kind FROM evidence WHERE id=?", (evidence_id,)).fetchone()
                if row is None:
                    raise ValueError("unknown evidence identifier")
                kind = row["kind"]
                record = self.brain.evidence(connection, evidence_id, kind, historical=True)
                current = eligibility(connection, evidence_id)
                authority = "DECLARED_ONLY"
                if record.get("signed_export"):
                    try:
                        require_authority(self.brain, connection, record, kind, mandatory=True)
                        authority = "AUTHENTICATED"
                    except PermissionError:
                        authority = "UNAUTHORIZED"
                elif self.brain.require_signed_evidence:
                    authority = "UNAUTHORIZED"
                results.append(assess_record(record, kind, eligibility_status=current,
                                             authority_status=authority))
        weakest = min(results, key=lambda item: LEVELS[item["level"]])
        return {
            "contract": "brain.confidence-assessment/v1", "level": weakest["level"],
            "probability": None, "evidence_count": len(results), "evidence": results,
            "missing_fields": sorted({field for item in results for field in item["missing_fields"]}),
            "reasons": sorted({reason for item in results for reason in item["reasons"]}),
            "limitations": sorted({limitation for item in results for limitation in item["limitations"]}),
            "interpretation": "Categorical evidence sufficiency; not a calibrated probability or a guarantee of truth.",
        }
