"""Stable public error taxonomy for ``sezar.integration/v1``.

Every failure an external application can observe is one of these classes and
carries a stable, machine-readable ``code``. Codes never embed secrets, tokens,
SQL, filesystem contents or stack traces; they are safe to log and to branch on.
"""
from __future__ import annotations


class IntegrationError(Exception):
    """Base class for every public integration failure.

    Attributes:
        code: stable machine-readable reason code (e.g. ``COMPANY_SCOPE_MISMATCH``).
        message: human-readable, non-sensitive description.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"


class ConfigurationError(IntegrationError):
    """The integration configuration, credentials or deployment binding is invalid.

    Raised before any Brain call is attempted: unknown principals, token files
    that do not match ``principals.json``, requester/approver custody conflicts,
    company bindings that contradict ``deployment.json``, missing registry paths.
    """


class ValidationError(IntegrationError):
    """The submitted data failed ingress, mapping or handoff validation.

    The batch was rejected before any Brain-side effect; fix the payload or the
    mapping configuration and resubmit (a corrected batch is a new batch id only
    if the bytes or scope changed — identical retries stay idempotent).
    """


class AuthorizationError(IntegrationError):
    """An authorization boundary refused the request.

    Source not authorized for this application, company scope mismatch, missing
    or expired owner policy, or a principal without the required grant.
    ``ApprovalError`` subclasses this so a single catch handles refusals.
    """


class ApprovalError(AuthorizationError):
    """A governance approval could not be recorded.

    Includes approver-role/grant refusals, self-approval attempts (the Brain
    refuses them natively), a missing approval reason, and approvals attempted
    on a submission that is not awaiting approval.
    """


class RejectedError(IntegrationError):
    """The Brain rejected the governed handoff; a corrected new batch is required.

    The lifecycle record stays REJECTED — retrying the same submission key is
    refused by design.
    """


class OutcomeUnknownError(IntegrationError):
    """The outcome of a submission is unknown and must be reconciled first.

    Automatic retry is prohibited until :meth:`SezarIntegrationClient.reconcile`
    observes a definite state in the authoritative governance audit. When known
    to the caller, ``submission_idempotency_key`` / ``handoff_id`` / ``request_id``
    are attached as attributes.
    """

    def __init__(self, code: str, message: str, *, submission_idempotency_key: str | None = None,
                 handoff_id: str | None = None, request_id: str | None = None):
        super().__init__(code, message)
        self.submission_idempotency_key = submission_idempotency_key
        self.handoff_id = handoff_id
        self.request_id = request_id


class BrainUnavailableError(IntegrationError):
    """The official Brain CLI could not be reached, replied unparsably, or failed.

    This is transport/availability, not an application-level rejection; the
    submission record (if any) remains resumable and reconciliation remains safe.
    """
