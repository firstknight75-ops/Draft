"""Public integration client facade.

The implementation remains in the internal ingress package; this module provides
the stable ``sezar.integration`` import path without exposing Brain internals.
"""

from ingress.integration.client import PACKAGE_VERSION, SUBMISSION_CONTRACT, SezarIntegrationClient

__all__ = ["PACKAGE_VERSION", "SUBMISSION_CONTRACT", "SezarIntegrationClient"]
