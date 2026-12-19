"""SUPER SEZAR external application integration package (``sezar.integration/v1``).

External applications import **only** this package. It exposes a stable, versioned
facade over the accepted ingress, mapping, preparation and controlled-handoff
layers; Brain internals are never part of the public surface, and every
Brain-side effect is produced by the official Brain CLI.

Typical use::

    from ingress.integration import IntegrationConfig, SezarIntegrationClient

    config = IntegrationConfig.from_file("integration.config.json")
    client = SezarIntegrationClient(config)
    outcome = client.submit(raw=csv_bytes, batch_id="erp-a-2026-01-31-001",
                            as_of_timestamp="2026-01-31T23:59:00Z",
                            business_period={"start": "2026-01-01",
                                             "end": "2026-01-31",
                                             "as_of": "2026-01-31"})
    if outcome["awaiting_approval"]:
        outcome = client.approve(outcome["request_id"], reason="management approved")
        outcome = client.submit(raw=csv_bytes, batch_id="erp-a-2026-01-31-001",
                                as_of_timestamp="2026-01-31T23:59:00Z",
                                business_period={"start": "2026-01-01",
                                                 "end": "2026-01-31",
                                                 "as_of": "2026-01-31"})

See ``ingress/integration/README.md`` for the full public API documentation,
``docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md`` for the versioned contract, and
``examples/external_app_client/`` for a minimal working integration example.
"""
from .client import PACKAGE_VERSION, SUBMISSION_CONTRACT, SezarIntegrationClient
from .config import (CONFIG_CONTRACT, BindingConfig, BrainEndpoint, CredentialsConfig,
                     IntegrationConfig, OwnerPolicyConfig, PrincipalBinding, SetupConfig,
                     SourceBinding)
from .errors import (ApprovalError, AuthorizationError, BrainUnavailableError, ConfigurationError,
                     IntegrationError, OutcomeUnknownError, RejectedError, ValidationError)

__version__ = PACKAGE_VERSION

__all__ = [
    "ApprovalError",
    "AuthorizationError",
    "BindingConfig",
    "BrainEndpoint",
    "BrainUnavailableError",
    "CONFIG_CONTRACT",
    "ConfigurationError",
    "CredentialsConfig",
    "IntegrationConfig",
    "IntegrationError",
    "OutcomeUnknownError",
    "PACKAGE_VERSION",
    "PrincipalBinding",
    "RejectedError",
    "SUBMISSION_CONTRACT",
    "SezarIntegrationClient",
    "SetupConfig",
    "SourceBinding",
    "ValidationError",
    "__version__",
]
