"""Status vocabulary and conservative outcome classification; no transport or state writer."""
from __future__ import annotations

STATUSES = frozenset({
    "RECEIVED", "VALIDATED", "MAPPED", "PREPARED", "AUTHORIZED", "SUBMITTED",
    "ACCEPTED", "REJECTED", "FAILED", "RECONCILIATION_REQUIRED",
})


def classify_observed_outcome(outcome: str) -> dict:
    """Classify an externally observed result without submitting or mutating a handoff.

    This is a policy helper for a future authenticated response recorder. PREPARED artifacts
    remain PREPARED in this implementation; a string passed here is not proof of a Brain reply.
    """
    if outcome == "CONFIRMED_ACCEPTED":
        return {"recommended_status": "ACCEPTED", "automatic_retry": False,
                "evidence_required": "authenticated Brain CLI success response and receipt"}
    if outcome == "CONFIRMED_REJECTED":
        return {"recommended_status": "REJECTED", "automatic_retry": False,
                "evidence_required": "authenticated Brain CLI rejection response"}
    if outcome in {"TIMEOUT", "CONNECTION_LOST", "UNKNOWN"}:
        return {"recommended_status": "RECONCILIATION_REQUIRED", "automatic_retry": False,
                "evidence_required": "operator reconciliation against downstream request/receipt state"}
    if outcome == "CONFIRMED_SUBMITTED_PENDING":
        return {"recommended_status": "SUBMITTED", "automatic_retry": False,
                "evidence_required": "authenticated successful submission response"}
    return {"recommended_status": "FAILED", "automatic_retry": False,
            "evidence_required": "review failure evidence before any new attempt"}
