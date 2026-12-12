"""Run the versioned independent Brain JSON command contract."""
import argparse
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import sqlite3
import sys

from .admin import Administration
from .analytics import Analytics
from .cases import CaseError, Cases
from .effectiveness import Effectiveness, EffectivenessError
from .engine import SkillDriftError, explain
from .forecast import ForecastError, Forecasting
from .knowledge import Knowledge, KnowledgeError
from .security import LicenseError, MFAError, verify_license, verify_totp
from .store import Brain
from .trust import TrustError, TrustWorkspace

CONTRACT = "brain.cli/v1"
ERROR_CODES = (
    ValueError, PermissionError, OSError, KeyError, TypeError, AttributeError,
    TrustError, sqlite3.Error,
)
# Stable, machine-readable error codes for integrators (RC3-BRAIN-19).
CODE_MAP = (
    (PermissionError, "PERMISSION_DENIED"),
    (TrustError, "TRUST_BLOCKED"),
    (LicenseError, "LICENSE_INVALID"),
    (MFAError, "MFA_REQUIRED"),
    (SkillDriftError, "SKILL_VERSION_DRIFT"),
    (KnowledgeError, "KNOWLEDGE_INVALID"),
    (ForecastError, "FORECAST_INVALID"),
    (CaseError, "CASE_INVALID"),
    (EffectivenessError, "OBJECTIVE_INVALID"),
    (sqlite3.Error, "STORAGE_ERROR"),
    (FileNotFoundError, "STORAGE_UNAVAILABLE"),
    (ValueError, "INVALID_REQUEST"),
)


def error_code(exc):
    for kind, code in CODE_MAP:
        if isinstance(exc, kind):
            return code
    return "INTERNAL_ERROR"


def invoke(brain, actor, operation, data):
    if operation == "health":
        brain.require(actor, "operator", "reviewer", "auditor", "ai_operator")
        return Administration(brain).health(actor)
    if operation == "ingest":
        return brain.ingest(actor, **data)
    if operation == "recommend":
        return brain.recommend(actor, **data)
    if operation == "replay":
        return brain.replay(actor, **data)
    if operation == "explain":
        return explain(brain.replay(actor, **data))
    if operation == "propose":
        return {"version": brain.propose(actor, **data)}
    if operation == "learning":
        return brain.change(actor, **data)
    if operation == "monitor":
        return brain.monitor(actor, **data)
    if operation == "backup":
        return {"name": brain.backup(actor, **data).name}
    if operation == "compare":
        return Analytics(brain).compare(actor, **data)
    if operation == "scenarios":
        return Analytics(brain).scenarios(actor, **data)
    if operation == "trust":
        endpoint = os.environ.get("SEZAR_TRUST_ENDPOINT")
        from .trust import https_transport
        transport = https_transport(endpoint, os.environ.get("SEZAR_TRUST_TOKEN")) if endpoint else None
        return TrustWorkspace(brain, transport).request(actor, **data)
    # -- new capabilities ------------------------------------------------
    if operation == "knowledge_register":
        return Knowledge(brain).register(actor, **data)
    if operation == "knowledge_approve":
        return Knowledge(brain).approve(actor, **data)
    if operation == "knowledge_retire":
        return Knowledge(brain).retire(actor, **data)
    if operation == "knowledge_library":
        return Knowledge(brain).library(actor)
    if operation == "knowledge_applicable":
        return {"documents": Knowledge(brain).applicable(data["context"], on=data.get("on"))}
    if operation == "knowledge_conflicts":
        return Knowledge(brain).conflicts(actor, **data)
    if operation == "forecast":
        return Forecasting(brain).create(actor, **data)
    if operation == "forecast_actualize":
        return Forecasting(brain).actualize(actor, **data)
    if operation == "case_open":
        return Cases(brain).open(actor, **data)
    if operation == "case_triage":
        return Cases(brain).triage(actor, **data)
    if operation == "case_action":
        return Cases(brain).action(actor, **data)
    if operation == "case_resolve":
        return Cases(brain).resolve(actor, **data)
    if operation == "case_close":
        return Cases(brain).close(actor, **data)
    if operation == "case_get":
        return Cases(brain).get(actor, **data)
    if operation == "case_board":
        return Cases(brain).board(actor, **data)
    if operation == "objective_define":
        return Effectiveness(brain).define(actor, **data)
    if operation == "objective_measure":
        return Effectiveness(brain).measure(actor, **data)
    if operation == "objective_assess":
        return Effectiveness(brain).assess(actor, **data)
    if operation == "config_set":
        return Administration(brain).set(actor, **data)
    if operation == "config_get":
        return Administration(brain).get(actor, **data)
    if operation == "config_effective":
        return Administration(brain).effective(actor)
    if operation == "audit_verify":
        return brain.audit_chain(actor)
    raise ValueError(f"unknown operation: {operation!r}")


def load_registry(config, *, create_directory=None):
    """Strictly validate principals.json (RC3-BRAIN-20).

    A malformed registry previously surfaced as ``TypeError``/``KeyError``, which
    is indistinguishable from a crash.  Every shape problem is now a named error.
    """
    if not config.exists():
        raise FileNotFoundError(
            f"principals.json not found at {config}. Create the private directory "
            "(0700) and a 0600 principals.json before the first --initialize.")
    raw = json.loads(config.read_text())
    if not isinstance(raw, dict) or not raw:
        raise ValueError("principals.json must be a non-empty object of actor -> entry")
    from .store import ROLES
    registry = {}
    for actor, entry in raw.items():
        if not isinstance(actor, str) or not actor.strip():
            raise ValueError("principal names must be non-empty strings")
        if not isinstance(entry, dict):
            raise ValueError(f"principal {actor!r} must be an object")
        missing = {"role", "token_sha256"} - set(entry)
        if missing:
            raise ValueError(f"principal {actor!r} missing {sorted(missing)}")
        if entry["role"] not in ROLES:
            raise ValueError(f"principal {actor!r} has unknown role {entry['role']!r}")
        digest = entry["token_sha256"]
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError(f"principal {actor!r} token_sha256 must be a 64-char hex digest")
        try:
            int(digest, 16)
        except ValueError as exc:
            raise ValueError(f"principal {actor!r} token_sha256 is not hexadecimal") from exc
        secret = entry.get("totp_secret_b32")
        if secret is not None and not isinstance(secret, str):
            raise ValueError(f"principal {actor!r} totp_secret_b32 must be a string")
        registry[actor] = {"role": entry["role"], "token_sha256": digest,
                           "totp_secret_b32": secret}
    return registry


def mfa_status(registry):
    """Report which privileged principals lack MFA (RC3-BRAIN-17).

    MFA is mandatory for a principal that declares ``totp_secret_b32``.  A
    principal without one is reported as MFA-unenrolled rather than silently
    downgraded, so the posture is visible in health and can be gated by
    governance.  Existing deployments keep working; the gap is explicit.
    """
    unenrolled = sorted(name for name, entry in registry.items()
                        if entry["role"] in {"reviewer", "auditor"}
                        and not entry.get("totp_secret_b32"))
    return {"unenrolled": unenrolled, "compliant": not unenrolled}


def authenticate(registry, actor, token, code=None):
    """Constant-time token check with MFA for principals that are enrolled."""
    principal = registry.get(actor)
    provided = token or ""
    # Always run one comparison so a missing principal is not distinguishable by timing.
    expected = principal["token_sha256"] if principal else "0" * 64
    matched = hmac.compare_digest(expected, sha256(provided.encode()).hexdigest())
    if not principal or len(provided) < 32 or not matched:
        raise PermissionError("authentication failed")
    secret = principal.get("totp_secret_b32")
    if principal["role"] in {"reviewer", "auditor"} and secret:
        verify_totp(secret, code if code is not None
                    else os.environ.get("SEZAR_BRAIN_MFA_CODE", ""))
    return principal


def check_license(directory):
    """Enforce an offline license when one is configured (RC3-BRAIN-16)."""
    path = Path(directory) / "license.json"
    if not path.exists():
        return {"status": "UNLICENSED"}
    secret = os.environ.get("SEZAR_LICENSE_SECRET", "")
    payload = verify_license(json.loads(path.read_text()), secret)
    return {"status": "LICENSED", "license_id": payload["license_id"],
            "expires_at": payload["expires_at"], "features": payload["features"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args(argv)
    brain = None
    try:
        directory = args.directory
        # RC3-BRAIN-21: --initialize creates the private directory instead of
        # requiring the operator to pre-create it and then failing obscurely.
        if args.initialize and not directory.exists():
            directory.mkdir(mode=0o700, parents=True)
        Brain._private(directory, directory=True)
        config = directory / "principals.json"
        Brain._private(config, directory=False)
        registry = load_registry(config)
        principal = authenticate(registry, args.actor,
                                 os.environ.get("SEZAR_BRAIN_TOKEN", ""))
        license_state = check_license(directory)
        brain = Brain(directory, {name: entry["role"] for name, entry in registry.items()},
                      initialize=args.initialize and principal["role"] == "auditor")
        posture = mfa_status(registry)
        posture["source"] = "principals.json"
        brain.mfa_posture_value = posture
        request = json.load(sys.stdin)
        if not isinstance(request, dict):
            raise ValueError("request must be a JSON object")
        if request.get("contract") != CONTRACT:
            raise ValueError(f"unsupported contract: {request.get('contract')!r}")
        operation = request.get("operation")
        if not isinstance(operation, str):
            raise ValueError("operation is required")
        payload = invoke(brain, args.actor, operation, request.get("input", {}) or {})
        print(json.dumps({"contract": CONTRACT, "ok": True, "result": payload,
                          "license": license_state}, ensure_ascii=False,
                         default=str))
        return 0
    except ERROR_CODES + (MFAError, LicenseError, KnowledgeError, ForecastError,
                          CaseError, EffectivenessError, SkillDriftError,
                          json.JSONDecodeError) as exc:
        # RC3-BRAIN-19: a stable code plus a human message, never just a class name.
        print(json.dumps({"contract": CONTRACT, "ok": False,
                          "error": error_code(exc), "message": str(exc),
                          "exception": type(exc).__name__}, ensure_ascii=False))
        return 1
    finally:
        if brain is not None:
            brain.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
