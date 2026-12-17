"""Exercise protected Brain CLI operations through the real D13 request/approval/execute path."""
import json
import os
from pathlib import Path
import subprocess
import sys

_RUNTIME_ROOT = Path(__file__).resolve().parents[1]
_RUNTIME_PACKAGE = _RUNTIME_ROOT / "runtime"
if str(_RUNTIME_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_RUNTIME_PACKAGE))

from rc3.independent.governance import PROTECTED_OPERATIONS

_POLICY_CACHE = set()


def governed_cli_call(runtime, directory, tokens, roles, actor, operation, data=None, *,
                     flags=(), timeout=20, env_extra=None):
    """Return a brain.cli/v1 envelope; protected operations use D13 governance."""
    directory = str(directory)
    flags = tuple(flags)

    def raw(principal, command, payload=None):
        env = {**os.environ, **(env_extra or {}), "SEZAR_BRAIN_TOKEN": tokens[principal]}
        process = subprocess.run(
            [sys.executable, "-m", "rc3.independent", "--directory", directory,
             "--actor", principal, *flags],
            cwd=runtime,
            input=json.dumps({"contract": "brain.cli/v1", "operation": command, "input": payload or {}}),
            capture_output=True, text=True, env=env, timeout=timeout,
        )
        try:
            return json.loads(process.stdout)
        except (TypeError, ValueError):
            raise AssertionError(
                f"Brain CLI returned non-JSON output for {command}: "
                f"exit={process.returncode}, stdout={process.stdout!r}, stderr={process.stderr!r}"
            ) from None

    if operation not in PROTECTED_OPERATIONS:
        return raw(actor, operation, data)

    roles = dict(roles)
    if actor not in roles or actor not in tokens:
        raise AssertionError(f"missing trusted principal fixture for {actor}")
    role_values = sorted(set(roles.values()))
    policy_key = (str(Path(directory).resolve()), operation)
    if policy_key not in _POLICY_CACHE:
        auditors = [name for name, role in roles.items() if role == "auditor" and name in tokens]
        if len(auditors) < 2:
            raise AssertionError("governed CLI fixtures require two independent auditor principals")
        policy_id = "brain-regression-" + operation
        body = {
            "required_roles": role_values,
            "required_permissions": [],
            "approval_count": 1,
            "approver_roles": [role for role in role_values if role in {"reviewer", "auditor"}],
            "require_mfa": False,
            "require_license": False,
            "max_age_seconds": 3600,
            "eligibility": {},
        }
        created = raw(auditors[0], "governance_policy_create", {
            "policy_id": policy_id, "version": "v1", "operation": operation,
            "body": body, "reason": "Automated regression policy fixture",
        })
        if not created.get("ok"):
            raise AssertionError(f"governance test policy creation failed: {created}")
        submitted = raw(auditors[0], "governance_policy_submit", {
            "policy_id": policy_id, "version": "v1",
        })
        if not submitted.get("ok"):
            raise AssertionError(f"governance test policy submission failed: {submitted}")
        approved = raw(auditors[1], "governance_policy_approve", {
            "policy_id": policy_id, "version": "v1", "decision": "approve",
            "reason": "Independent regression policy approval",
        })
        if not approved.get("ok"):
            raise AssertionError(f"governance test policy approval failed: {approved}")
        _POLICY_CACHE.add(policy_key)

    request = raw(actor, "governance_request", {"operation": operation, "input": data or {}})
    if not request.get("ok"):
        return request
    request_id = request["result"]["request_id"]
    approver_roles = {"reviewer", "auditor"}
    approvers = [name for name, role in roles.items()
                 if name != actor and name in tokens and role in approver_roles]
    approvers.sort(key=lambda name: (roles[name] == roles[actor], name))
    if not approvers:
        raise AssertionError(f"no independent request approver is available for {actor}")
    approval = raw(approvers[0], "governance_approve", {
        "request_id": request_id, "reason": "Independent regression execution approval",
    })
    if not approval.get("ok"):
        return approval
    executed = raw(actor, "governance_execute", {"request_id": request_id})
    if not executed.get("ok"):
        return executed
    return {"contract": "brain.cli/v1", "ok": True, "result": executed["result"]["result"]}
