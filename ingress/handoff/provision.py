"""Idempotent NONPROD governance provisioning through the official Brain CLI.

Policies and permission grants are created, submitted and approved by real auditor
principals through ``python -m rc3.independent`` exactly as the Brain governance
design intends (four-eyes: the author cannot approve their own draft or grant).
Nothing here writes to Brain storage directly, and no policy is mocked.
"""
from __future__ import annotations

import json

from .submit import BrainCliClient, BrainCliError


class ProvisioningError(RuntimeError):
    """Governance provisioning could not reach the required state."""


#: Reference policy body for the governed ``ingest_csv`` route used by controlled
#: handoffs: operator executes, an independent reviewer/auditor must approve, no
#: MFA/license is demanded by this NONPROD deployment, and every participant needs
#: the ``evidence.ingest`` permission grant.
INGEST_CSV_POLICY_BODY = {
    "required_roles": ["operator"],
    "required_permissions": ["evidence.ingest"],
    "approval_count": 1,
    "approver_roles": ["reviewer", "auditor"],
    "require_mfa": False,
    "require_license": False,
    "max_age_seconds": 3600,
    "eligibility": {},
}


def _cli(client: BrainCliClient, actor: str, operation: str, payload: dict) -> dict:
    body = client.call(actor, {"contract": "brain.cli/v1", "operation": operation, "input": payload})
    return body.get("result") or {}


def audit_events(client: BrainCliClient, actor: str, *, max_pages: int = 10000) -> list[dict]:
    """Read the full governance authorization audit (chronological).

    Pages with ``after_sequence`` until the chain head is reached so grant/policy
    lookups cannot silently miss records past a single page; fails closed if
    pagination cannot advance or the page budget is exhausted.
    """
    events: list[dict] = []
    after_sequence = 0
    pages = 0
    while True:
        result = _cli(client, actor, "governance_audit_read",
                      {"after_sequence": after_sequence, "limit": 1000})
        batch = list(result.get("events", []))
        events.extend(batch)
        if len(batch) < 1000:
            return events
        last_sequence = batch[-1].get("sequence")
        if not isinstance(last_sequence, int) or last_sequence <= after_sequence:
            raise ProvisioningError("governance audit pagination did not advance")
        after_sequence = last_sequence
        pages += 1
        if pages >= max_pages:
            raise ProvisioningError("governance audit scan exceeded the page budget")


def policy_status(client: BrainCliClient, actor: str, policy_id: str, version: str) -> str | None:
    result = _cli(client, actor, "governance_policy_read", {"policy_id": policy_id, "version": version})
    policies = result.get("policies", [])
    if not policies:
        return None
    return policies[0].get("status")


def ensure_policy(client: BrainCliClient, *, policy_id: str, version: str, operation: str,
                  body: dict, author: str, approver: str, reason: str) -> dict:
    """Create, submit and independently approve a governance policy until it is ACTIVE."""
    if author == approver:
        raise ProvisioningError("policy author and approver must be different principals")
    status = policy_status(client, author, policy_id, version)
    created = False
    if status is None:
        _cli(client, author, "governance_policy_create",
             {"policy_id": policy_id, "version": version, "operation": operation,
              "body": body, "reason": reason})
        status, created = "DRAFT", True
    if status == "DRAFT":
        _cli(client, author, "governance_policy_submit", {"policy_id": policy_id, "version": version})
        status = "PENDING_APPROVAL"
    if status == "PENDING_APPROVAL":
        result = _cli(client, approver, "governance_policy_approve",
                      {"policy_id": policy_id, "version": version, "reason": reason})
        status = result.get("status")
    if status != "ACTIVE":
        raise ProvisioningError(f"governance policy {policy_id}:{version} is {status!r}, expected ACTIVE")
    return {"policy_id": policy_id, "version": version, "status": "ACTIVE", "created": created,
            "operation": operation}


def find_active_grant(events: list[dict], *, grantee: str, permission: str) -> str | None:
    for event in events:
        details = event.get("details")
        if isinstance(details, str):
            try:
                details = json.loads(details)
            except ValueError:
                continue
        if not isinstance(details, dict):
            continue
        if (event.get("entity_type") == "GRANT" and event.get("state") == "ACTIVE"
                and details.get("grantee") == grantee and details.get("permission") == permission):
            return event.get("entity_id")
    return None


def ensure_grant(client: BrainCliClient, *, grantee: str, permission: str,
                 author: str, approver: str, reason: str) -> dict:
    """Ensure an ACTIVE permission grant exists (creator cannot approve it)."""
    if author == approver:
        raise ProvisioningError("grant author and approver must be different principals")
    events = audit_events(client, author)
    existing = find_active_grant(events, grantee=grantee, permission=permission)
    if existing:
        return {"grant_id": existing, "grantee": grantee, "permission": permission,
                "status": "ACTIVE", "created": False}
    result = _cli(client, author, "governance_grant",
                  {"grantee": grantee, "permission": permission, "reason": reason})
    grant_id = result.get("grant_id")
    if not grant_id or result.get("status") != "PENDING_APPROVAL":
        raise ProvisioningError("governance_grant did not return a pending grant")
    approved = _cli(client, approver, "governance_grant_approve",
                    {"grant_id": grant_id, "reason": reason})
    if approved.get("status") != "ACTIVE":
        raise ProvisioningError(f"grant {grant_id} is {approved.get('status')!r}, expected ACTIVE")
    return {"grant_id": grant_id, "grantee": grantee, "permission": permission,
            "status": "ACTIVE", "created": True}


def ensure_ingest_governance(client: BrainCliClient, *, policy_id: str, version: str,
                             author: str, approver: str, reason: str,
                             grantees: list[str], permission: str = "evidence.ingest") -> dict:
    """One-call setup: ACTIVE ingest_csv policy plus ACTIVE grants for every participant."""
    policy = ensure_policy(client, policy_id=policy_id, version=version, operation="ingest_csv",
                           body=INGEST_CSV_POLICY_BODY, author=author, approver=approver, reason=reason)
    grants = [ensure_grant(client, grantee=grantee, permission=permission,
                           author=author, approver=approver, reason=reason)
              for grantee in grantees]
    return {"policy": policy, "grants": grants}
