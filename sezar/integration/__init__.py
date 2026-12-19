"""SUPER SEZAR external application integration SDK (``sezar.integration/v1``).

External applications should import the public API from ``sezar.integration``.
The ``ingress.integration`` path remains available as a compatibility alias for
existing NONPROD callers. Brain-side effects are performed only by the official
Brain CLI; Brain internals are not part of this public surface.
"""

from .client import PACKAGE_VERSION, SUBMISSION_CONTRACT, SezarIntegrationClient
from .config import (
    CONFIG_CONTRACT,
    BindingConfig,
    BrainEndpoint,
    CredentialsConfig,
    IntegrationConfig,
    OwnerPolicyConfig,
    PrincipalBinding,
    SetupConfig,
    SourceBinding,
)
from .errors import (
    ApprovalError,
    AuthorizationError,
    BrainUnavailableError,
    ConfigurationError,
    IntegrationError,
    OutcomeUnknownError,
    RejectedError,
    ValidationError,
)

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
