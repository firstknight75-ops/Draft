"""Stable public error taxonomy for ``sezar.integration``."""

from ingress.integration.errors import (
    ApprovalError,
    AuthorizationError,
    BrainUnavailableError,
    ConfigurationError,
    IntegrationError,
    OutcomeUnknownError,
    RejectedError,
    ValidationError,
)

__all__ = [
    "ApprovalError",
    "AuthorizationError",
    "BrainUnavailableError",
    "ConfigurationError",
    "IntegrationError",
    "OutcomeUnknownError",
    "RejectedError",
    "ValidationError",
]
