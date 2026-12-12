"""Licensing and MFA helpers for the independent Brain.

RC3-BRAIN-16 (offline license verification) and RC3-BRAIN-17 (per-role MFA).

License format
--------------
``payload`` is canonical JSON, ``signature`` is HMAC-SHA256 over that JSON using
a deployment secret supplied out of band (``SEZAR_LICENSE_SECRET``).  This is an
offline, symmetric mechanism: it proves a license was issued by someone holding
the secret, and it cannot prove who that was to a third party.  That is a
deliberate, documented limit — it is not a substitute for an asymmetric release
signature, which remains an owner decision (AUTH-C01).

MFA format
----------
TOTP (RFC 6238, SHA-1, 30s, 6 digits), secret provisioned per principal as
``totp_secret_b32`` in ``principals.json``.  Roles that must present MFA are
declared by the caller; the CLI enforces reviewer/auditor by default because
those are the approval and oversight roles.
"""
import base64
from decimal import Decimal
import hashlib
import hmac
import json
import struct
import time

LICENSE_CONTRACT = "brain.license/v1"
MFA_REQUIRED_ROLES = {"reviewer", "auditor"}


class LicenseError(RuntimeError):
    pass


class MFAError(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hmac(secret, message):
    if not isinstance(secret, str) or len(secret) < 16:
        raise LicenseError("license secret must be at least 16 characters")
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def issue(payload, secret):
    """Issue a signed license (used by the licensor, not the customer)."""
    if not isinstance(payload, dict):
        raise LicenseError("license payload must be an object")
    required = {"license_id", "customer", "issued_at", "expires_at", "features", "seats"}
    missing = required - set(payload)
    if missing:
        raise LicenseError(f"license payload missing: {sorted(missing)}")
    body = canonical(payload)
    return {"contract": LICENSE_CONTRACT, "payload": body,
            "signature": _hmac(secret, body)}


def verify_license(license_doc, secret, *, now=None, expected_customer=None):
    """Verify a license offline.  Fails closed on every ambiguity."""
    if not isinstance(license_doc, dict):
        raise LicenseError("license document must be an object")
    if license_doc.get("contract") != LICENSE_CONTRACT:
        raise LicenseError("unsupported license contract")
    body = license_doc.get("payload")
    signature = license_doc.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str):
        raise LicenseError("malformed license document")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise LicenseError("license payload is not valid JSON") from exc
    if canonical(payload) != body:
        raise LicenseError("license payload is not in canonical form")
    if not hmac.compare_digest(_hmac(secret, body), signature):
        raise LicenseError("license signature is invalid")
    day = now or time.strftime("%Y-%m-%d", time.gmtime())
    if payload["expires_at"] < day:
        raise LicenseError(f"license expired on {payload['expires_at']}")
    if payload["issued_at"] > day:
        raise LicenseError("license is not yet valid")
    if expected_customer is not None and payload["customer"] != expected_customer:
        raise LicenseError("license was issued to a different customer")
    return payload


def require_feature(payload, feature):
    features = payload.get("features") or []
    if feature not in features:
        raise LicenseError(f"feature not licensed: {feature}")
    return True


# -- MFA --------------------------------------------------------------------

def totp(secret_b32, *, at=None, step=30, digits=6):
    """RFC 6238 TOTP from a base32 secret."""
    if not isinstance(secret_b32, str) or not secret_b32:
        raise MFAError("MFA secret required")
    padding = "=" * (-len(secret_b32) % 8)
    try:
        key = base64.b32decode(secret_b32.upper() + padding)
    except Exception as exc:  # base64 raises several types
        raise MFAError("MFA secret is not valid base32") from exc
    counter = int((at if at is not None else time.time()) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code % (10 ** digits)).zfill(digits)


def verify_totp(secret_b32, code, *, at=None, window=1, step=30):
    """Verify a TOTP within +/- ``window`` steps (clock skew tolerance)."""
    if not isinstance(code, str) or not code.isdigit() or len(code) != 6:
        raise MFAError("MFA code must be six digits")
    moment = at if at is not None else time.time()
    for offset in range(-window, window + 1):
        candidate = totp(secret_b32, at=moment + offset * step, step=step)
        if hmac.compare_digest(candidate, code):
            return True
    raise MFAError("MFA code is invalid or expired")
