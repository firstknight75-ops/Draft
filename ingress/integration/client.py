"""Public integration facade for external applications (``sezar.integration/v1``).

This is the single runtime entry point an external application needs. It composes
the accepted ingress, mapping, preparation and controlled-handoff layers behind a
small, versioned surface; applications never import Brain internals and never talk
to anything except the official Brain CLI (spawned per call by the accepted
``BrainCliClient``).

Public methods:
    submit          accept -> validate -> map -> prepare -> governed submission
    approve         record an independent management approval (separate custody)
    reconcile       resolve an unknown outcome against the governance audit
    submission_status   local durable record for one idempotency key
    read_governance_audit   paginated authoritative audit read (evidence)
    initialize      one-time official CLI NONPROD initialization
    provision_governance    one-time four-eyes policy/grant bootstrap (NONPROD)
"""
from __future__ import annotations

import json

from ..contracts import IngressError
from ..durable import DurableIsolationError, DurableStateError
from ..handoff.prepare import HandoffError, HandoffPreparer, OwnerAuthorizationPolicy
from ..handoff.provision import ensure_ingest_governance
from ..handoff.submit import (BrainCliClient, BrainCliError, BrainCliTimeout, HandoffSubmitter,
                              JsonFileSubmissionRegistry)
from ..mapping.engine import MappingError
from ..service import IngressService, SourcePolicy
from .config import IntegrationConfig
from .errors import (ApprovalError, AuthorizationError, BrainUnavailableError, ConfigurationError,
                     IntegrationError, OutcomeUnknownError, RejectedError, ValidationError)

SUBMISSION_CONTRACT = "sezar.integration.submission/v1"
PACKAGE_VERSION = "1.0.0"

_HEALTH = {"contract": "brain.cli/v1", "operation": "health"}
_INGRESS_UNAUTHORIZED_CODES = frozenset({"UNAUTHORIZED_SOURCE"})
_AUTHORIZATION_STAGE = "AUTHORIZATION"


# ------------------------------------------------------------------ error mapping

def _translate(exc: BaseException) -> IntegrationError:
    """Map an accepted-layer failure onto the stable public error taxonomy."""
    if isinstance(exc, IntegrationError):
        return exc
    if isinstance(exc, DurableIsolationError):
        return AuthorizationError(exc.code, str(exc))
    if isinstance(exc, DurableStateError):
        return ConfigurationError(exc.code, str(exc))
    if isinstance(exc, IngressError):
        if exc.code == "DURABLE_STATE_INVALID":
            return ConfigurationError(exc.code, str(exc))
        cls = AuthorizationError if exc.code in _INGRESS_UNAUTHORIZED_CODES else ValidationError
        return cls(exc.code, str(exc))
    if isinstance(exc, (MappingError, HandoffError)):
        code = getattr(exc, "code", "VALIDATION_FAILED")
        if code == "RECONCILIATION_REQUIRED":
            return OutcomeUnknownError(code, str(exc))
        if code == "HANDOFF_REJECTED":
            return RejectedError(code, str(exc))
        if code in {"APPLICATION_ISOLATION", "APPLICATION_BINDING_CHANGED"}:
            return AuthorizationError(code, str(exc))
        if code in {"DURABLE_STATE_INVALID", "REGISTRY_INCOMPATIBLE", "REGISTRY_UNREADABLE"}:
            return ConfigurationError(code, str(exc))
        if getattr(exc, "stage", None) == _AUTHORIZATION_STAGE:
            return AuthorizationError(code, str(exc))
        return ValidationError(code, str(exc))
    if isinstance(exc, BrainCliTimeout):
        return OutcomeUnknownError("BRAIN_CLI_TIMEOUT", str(exc))
    if isinstance(exc, BrainCliError):
        return BrainUnavailableError("BRAIN_CLI_ERROR", str(exc))
    return IntegrationError("UNEXPECTED_ERROR", f"{type(exc).__name__}: {exc}")


def _public_outcome(outcome: dict) -> dict:
    """Re-badge an internal submission outcome (or durable record) publicly."""
    if not isinstance(outcome, dict):
        raise IntegrationError("UNEXPECTED_OUTCOME", "submission outcome is not an object")
    attempts = outcome.get("attempts")
    if isinstance(attempts, list):
        attempts = len(attempts)
    awaiting = outcome.get("awaiting_approval")
    if awaiting is None:
        awaiting = (outcome.get("handoff_status") == "PREPARED"
                    and outcome.get("governance_status") == "PENDING_APPROVAL")
    return {
        "contract": SUBMISSION_CONTRACT,
        "package_version": PACKAGE_VERSION,
        "status": outcome.get("handoff_status"),
        "governance_status": outcome.get("governance_status"),
        "awaiting_approval": bool(awaiting),
        "request_id": outcome.get("request_id"),
        "handoff_id": outcome.get("handoff_id"),
        "submission_idempotency_key": outcome.get("submission_idempotency_key"),
        "application_id": outcome.get("application_id"),
        "execution_receipt": outcome.get("execution_receipt"),
        "approval": outcome.get("approval"),
        "attempts": attempts,
        "deduplicated": bool(outcome.get("deduplicated")),
        "error": ({"code": outcome["brain_error"]} if outcome.get("brain_error") else None),
        "brain_response": outcome.get("brain_response"),
        "updated_at": outcome.get("updated_at"),
    }


class SezarIntegrationClient:
    """Stable, versioned integration client for one external application.

    One client binds exactly one source, one company and one mapping profile to
    one Brain deployment (``brain.home``). Separate applications use separate
    configurations and separate Brain deployments — Brain stays independent per
    application by construction.

    Credential custody is enforced at configuration load: the approver's token
    lives only in the approver session, never in the requester session.
    """

    def __init__(self, config: IntegrationConfig, *, preparer_registry=None):
        if not isinstance(config, IntegrationConfig):
            raise ConfigurationError("CONFIG_TYPE", "an IntegrationConfig instance is required")
        self.config = config
        source = config.source
        company_id = config.binding.company_id

        owner = config.binding.owner_policy
        if owner.mode == "SIGNED_REQUIRED":
            # This is an explicit public-API scope decision, not a claim that
            # the internal injected-verifier preparation control is signed SDK
            # support.  Reject before credential use or durable state creation.
            raise ConfigurationError(
                "SIGNED_REQUIRED_UNSUPPORTED",
                "the public signed-export path is not provisioned; SIGNED_REQUIRED is rejected during initialization")

        # Read and pin every credential before creating or changing durable
        # state.  Unsafe token modes therefore fail before any credential use or
        # journal mutation, and are never silently chmodded.
        creds = config.credentials
        requester_token = creds.requester.read_token()
        reconciler_token = creds.reconciler.read_token()
        approver_token = creds.approver.read_token()

        from ..durable import DurableJsonRegistry, DurableStateError
        application_id = config.resolved_application_id
        try:
            self._registry = JsonFileSubmissionRegistry(
                config.registry_path, application_id=application_id,
                application_binding=config.application_binding,
                allow_legacy_migration=config.application_id is None)
            # All SDK state shares one atomically written journal.  Namespaces
            # prevent ingress/handoff/submission keys from colliding while the
            # application binding prevents cross-application access.
            self._ingress_registry = DurableJsonRegistry(
                config.registry_path, contract="sezar.submission-journal/v1",
                application_id=application_id,
                application_binding=config.application_binding, namespace="ingress")
            self._handoff_registry = (preparer_registry or DurableJsonRegistry(
                config.registry_path, contract="sezar.submission-journal/v1",
                application_id=application_id,
                application_binding=config.application_binding, namespace="handoff"))
            self._registry.ensure_application_identity()
            self._registry.validate()
            self._ingress_registry.validate()
            if hasattr(self._handoff_registry, "validate"):
                self._handoff_registry.validate()
        except DurableStateError as exc:
            raise ConfigurationError(exc.code, str(exc)) from exc

        source_policy = SourcePolicy(source.source_id, frozenset(source.source_types),
                                     frozenset(source.schema_versions),
                                     tuple(source.required_fields))
        self._service = IngressService({source.source_id: source_policy},
                                       idempotency=self._ingress_registry)

        owner_policy = OwnerAuthorizationPolicy(
            policy_id=owner.policy_id, source_id=source.source_id, company_id=company_id,
            evidence_types=frozenset(owner.evidence_types), mode=owner.mode,
            authorized_by=owner.authorized_by, approval_reference=owner.approval_reference,
            expires_at=owner.expires_at, issuer_ids=frozenset(owner.issuer_ids))
        self._preparer = HandoffPreparer(
            authorization_policies={(source.source_id, company_id): owner_policy},
            registry=self._handoff_registry,
            application_id=application_id,
            application_binding=config.application_binding)

        requester_tokens = {creds.requester.principal: requester_token}
        if creds.reconciler.principal != creds.requester.principal:
            requester_tokens[creds.reconciler.principal] = reconciler_token
        self._requester_client = BrainCliClient(
            directory=config.brain.home, runtime_path=config.brain.runtime_path,
            tokens=requester_tokens, python_executable=config.brain.python_executable,
            timeout_seconds=config.brain.timeout_seconds)
        # Separate custody: this client can never act as the requester.
        self._approver_client = BrainCliClient(
            directory=config.brain.home, runtime_path=config.brain.runtime_path,
            tokens={creds.approver.principal: approver_token},
            python_executable=config.brain.python_executable,
            timeout_seconds=config.brain.timeout_seconds)
        self._submitter = HandoffSubmitter(
            self._requester_client, requester=creds.requester.principal,
            approver=creds.approver.principal, approver_client=self._approver_client,
            reconciler=creds.reconciler.principal, registry=self._registry,
            application_id=application_id,
            application_binding=config.application_binding)

    # ----------------------------------------------------------- advanced surface

    @property
    def requester_client(self) -> BrainCliClient:
        """Requester/reconciler credential session (advanced: transport inspection)."""
        return self._requester_client

    @property
    def approver_client(self) -> BrainCliClient:
        """Approver credential session — holds only the approver's token."""
        return self._approver_client

    @property
    def registry(self) -> JsonFileSubmissionRegistry:
        """Durable submission journal (cross-process locked, owner-only permissions)."""
        return self._registry

    # --------------------------------------------------------------------- setup

    def initialize(self) -> dict:
        """Run the official Brain CLI's one-time NONPROD initialization."""
        actor = self.config.credentials.reconciler.principal
        body = self._requester_client.call(actor, _HEALTH, initialize=True)
        return body

    def provision_governance(self) -> dict:
        """Bootstrap NONPROD governance (ACTIVE policy + grants) through the official CLI.

        Four-eyes is enforced: the setup author cannot approve its own policy or
        grant. Requires the optional ``setup`` configuration section.
        """
        setup = self.config.setup
        if setup is None:
            raise ConfigurationError("SETUP_NOT_CONFIGURED",
                                     "configuration has no setup section for governance bootstrap")
        tokens = {}
        for binding in (setup.author, setup.approver):
            tokens[binding.principal] = binding.read_token()
        client = BrainCliClient(
            directory=self.config.brain.home, runtime_path=self.config.brain.runtime_path,
            tokens=tokens, python_executable=self.config.brain.python_executable,
            timeout_seconds=self.config.brain.timeout_seconds)
        return ensure_ingest_governance(
            client, policy_id=setup.policy_id, version=setup.policy_version,
            author=setup.author.principal, approver=setup.approver.principal,
            reason=setup.reason, grantees=list(setup.grantees), permission=setup.permission)

    # ------------------------------------------------------------------ runtime

    def submit(self, *, raw: bytes, batch_id: str, as_of_timestamp: str, business_period: dict,
               source_type: str | None = None, schema_version: str | None = None,
               requested_by: str | None = None, approval_reason: str | None = None) -> dict:
        """Accept, validate, map, prepare and submit one batch through the official CLI.

        Returns a ``sezar.integration.submission/v1`` outcome. When governance
        requires approval the outcome is ``awaiting_approval``; record the
        management decision with :meth:`approve`, then call :meth:`submit` again
        with identical arguments to execute. Raises a typed
        :class:`~ingress.integration.errors.IntegrationError` subclass on
        rejection; an uncertain outcome raises
        :class:`~ingress.integration.errors.OutcomeUnknownError` and requires
        :meth:`reconcile` before any retry.
        """
        artifact = self._accept_and_prepare(
            raw=raw, batch_id=batch_id, as_of_timestamp=as_of_timestamp,
            business_period=business_period, source_type=source_type,
            schema_version=schema_version, requested_by=requested_by)
        try:
            outcome = self._submitter.submit(artifact, approval_reason=approval_reason)
        except BrainCliTimeout as exc:
            raise self._attach(OutcomeUnknownError("BRAIN_CLI_TIMEOUT", str(exc)), artifact) from exc
        except BrainCliError as exc:
            if exc.outcome_unknown:
                raise self._attach(OutcomeUnknownError("BRAIN_CLI_TIMEOUT", str(exc)), artifact) from exc
            raise BrainUnavailableError("BRAIN_CLI_ERROR", str(exc)) from exc
        except (HandoffError, DurableStateError) as exc:
            raise self._attach(_translate(exc), artifact) from exc
        public = _public_outcome(outcome)
        if public["status"] == "RECONCILIATION_REQUIRED":
            # Fail closed: an uncertain outcome is an error, never a status to ignore.
            raise OutcomeUnknownError(
                "RECONCILIATION_REQUIRED",
                "the submission outcome is unknown; call reconcile() before any retry",
                submission_idempotency_key=public["submission_idempotency_key"],
                handoff_id=public["handoff_id"], request_id=public["request_id"])
        return public

    def approve(self, request_id: str, *, reason: str) -> dict:
        """Record an independent management approval for a pending submission.

        Uses the approver session only — the requester credential cannot reach
        this path, and the Brain additionally refuses self-approval natively.
        Returns the updated ``sezar.integration.submission/v1`` outcome.
        """
        try:
            outcome = self._submitter.approve_request(request_id, reason=reason)
        except BrainCliTimeout as exc:
            error = OutcomeUnknownError("BRAIN_CLI_TIMEOUT", str(exc), request_id=request_id)
            raise error from exc
        except BrainCliError as exc:
            if exc.outcome_unknown:
                raise OutcomeUnknownError("BRAIN_CLI_TIMEOUT", str(exc), request_id=request_id) from exc
            raise ApprovalError(exc.error_type or "APPROVAL_REFUSED",
                                "the Brain refused the approval request") from exc
        except (HandoffError, DurableStateError) as exc:
            raise _translate(exc) from exc
        return _public_outcome(outcome)

    def reconcile(self, *, raw: bytes, batch_id: str, as_of_timestamp: str, business_period: dict,
                  source_type: str | None = None, schema_version: str | None = None,
                  requested_by: str | None = None, request_id: str | None = None) -> dict:
        """Resolve an uncertain submission against the authoritative governance audit.

        ``request_id`` is an optional explicit identity check.  It is useful for
        callers recovering a known request and makes cross-application attempts
        fail closed before any Brain operation.

        Call with the identical arguments used for the original :meth:`submit`:
        the artifact is deterministic, so the same idempotency key is rebuilt and
        matched to the durable record. Automatic retry stays prohibited until this
        observes a definite state.
        """
        expected = None
        if request_id is not None:
            try:
                expected = self._registry.find_by_request_id(request_id)
            except DurableStateError as exc:
                raise _translate(exc) from exc
            if expected is None:
                raise AuthorizationError(
                    "APPLICATION_ISOLATION",
                    "the requested reconciliation identity is not owned by this application")
        artifact = self._accept_and_prepare(
            raw=raw, batch_id=batch_id, as_of_timestamp=as_of_timestamp,
            business_period=business_period, source_type=source_type,
            schema_version=schema_version, requested_by=requested_by)
        if expected is not None:
            expected_key, expected_record = expected
            if (artifact.get("submission_idempotency_key") != expected_key
                    or artifact.get("handoff_id") != expected_record.get("handoff_id")):
                raise AuthorizationError(
                    "RECONCILIATION_IDENTITY_MISMATCH",
                    "reconciliation arguments do not match the owned request identity")
        try:
            outcome = self._submitter.reconcile(artifact)
        except BrainCliTimeout as exc:
            raise self._attach(OutcomeUnknownError("BRAIN_CLI_TIMEOUT", str(exc)), artifact) from exc
        except BrainCliError as exc:
            raise BrainUnavailableError("BRAIN_CLI_ERROR", str(exc)) from exc
        except (HandoffError, DurableStateError) as exc:
            raise self._attach(_translate(exc), artifact) from exc
        return _public_outcome(outcome)

    def submission_status(self, submission_idempotency_key: str) -> dict | None:
        """Return only this application's durable record for one submission key."""
        try:
            record = self._registry.get(submission_idempotency_key)
        except DurableStateError as exc:
            raise _translate(exc) from exc
        return _public_outcome(record) if record is not None else None

    def _owned_correlation_ids(self) -> set[str]:
        owned = self._registry.correlation_ids()
        if hasattr(self._handoff_registry, "correlation_ids"):
            owned.update(self._handoff_registry.correlation_ids())
        return owned

    @staticmethod
    def _audit_correlation(event) -> str | None:
        if not isinstance(event, dict) or event.get("entity_type") != "REQUEST":
            return None
        details = event.get("details")
        if isinstance(details, str):
            try:
                details = json.loads(details)
            except ValueError:
                return None
        return details.get("correlation_id") if isinstance(details, dict) else None

    def _filter_audit_events(self, events: list[dict]) -> list[dict]:
        owned = self._owned_correlation_ids()
        # Request events are visible only when their durable correlation ID is
        # owned by this application.  Policy/grant events have no such binding
        # and are not exposed through this application-scoped view.
        return [event for event in events if self._audit_correlation(event) in owned]

    def read_governance_audit(self, *, page_size: int = 1000, max_pages: int = 10000) -> list[dict]:
        """Read this application's governance request audit, paginated.

        Requires the reconciler principal to hold an auditor/reviewer role.  A
        shared Brain home does not make another application's requests visible:
        only events whose correlation ID is in this application's durable journal
        are returned.
        """
        if not isinstance(page_size, int) or not 1 <= page_size <= 1000:
            raise ConfigurationError("CONFIG_INVALID", "page_size must be between 1 and 1000")
        actor = self.config.credentials.reconciler.principal
        events: list[dict] = []
        after_sequence = 0
        pages = 0
        while True:
            body = self._requester_client.call(actor, {
                "contract": "brain.cli/v1", "operation": "governance_audit_read",
                "input": {"after_sequence": after_sequence, "limit": page_size}})
            batch = (body.get("result") or {}).get("events") or []
            events.extend(batch)
            if len(batch) < page_size:
                return self._filter_audit_events(events)
            last_sequence = batch[-1].get("sequence")
            if not isinstance(last_sequence, int) or last_sequence <= after_sequence:
                raise BrainUnavailableError("BRAIN_AUDIT_PAGINATION",
                                            "governance audit pagination did not advance")
            after_sequence = last_sequence
            pages += 1
            if pages >= max_pages:
                raise BrainUnavailableError("BRAIN_AUDIT_PAGINATION",
                                            "governance audit scan exceeded the page budget")

    # ------------------------------------------------------------------- helpers

    def _accept_and_prepare(self, *, raw, batch_id, as_of_timestamp, business_period,
                            source_type, schema_version, requested_by) -> dict:
        config = self.config
        source_type = source_type or config.source.source_types[0]
        schema_version = schema_version or config.source.schema_versions[0]
        try:
            envelope = self._service.accept(
                source_id=config.source.source_id, batch_id=batch_id, source_type=source_type,
                schema_version=schema_version, as_of_timestamp=as_of_timestamp, raw=raw)
            return self._preparer.prepare(
                envelope, requested_by=requested_by or config.binding.requested_by,
                profile_name=config.binding.profile_name,
                company_id=config.binding.company_id, business_period=business_period)
        except (IngressError, MappingError, HandoffError, DurableStateError) as exc:
            raise _translate(exc) from exc

    @staticmethod
    def _attach(error: IntegrationError, artifact: dict) -> IntegrationError:
        """Attach deterministic submission identity to an outcome-uncertainty error."""
        if isinstance(error, OutcomeUnknownError):
            error.submission_idempotency_key = artifact.get("submission_idempotency_key")
            error.handoff_id = artifact.get("handoff_id")
        return error
