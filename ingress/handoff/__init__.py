"""Governed application handoff: preparation, authenticated submission, provisioning.

Preparation builds a PREPARED ``brain.cli/v1`` governance request only. Submission
(``submit.py``) drives the real NONPROD Brain CLI end to end with token
authentication, independent governance approval and idempotent lifecycle recording;
`provision.py` bootstraps the required governance policy and grants through the same
official entry point. No module here opens a Brain database.
"""
from .prepare import HandoffError, HandoffPreparer, OwnerAuthorizationPolicy
from .provision import (INGEST_CSV_POLICY_BODY, ProvisioningError, ensure_grant,
                        ensure_ingest_governance, ensure_policy)
from .submit import (BrainCliClient, BrainCliError, BrainCliTimeout, HandoffSubmitter,
                     JsonFileSubmissionRegistry, MemorySubmissionRegistry)

__all__ = [
    "BrainCliClient",
    "BrainCliError",
    "BrainCliTimeout",
    "HandoffError",
    "HandoffPreparer",
    "HandoffSubmitter",
    "INGEST_CSV_POLICY_BODY",
    "JsonFileSubmissionRegistry",
    "MemorySubmissionRegistry",
    "OwnerAuthorizationPolicy",
    "ProvisioningError",
    "ensure_grant",
    "ensure_ingest_governance",
    "ensure_policy",
]
