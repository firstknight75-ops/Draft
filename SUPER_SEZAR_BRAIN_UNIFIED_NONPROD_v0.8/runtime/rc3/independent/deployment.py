"""Single-company database binding, TOTP verification and pinned skill signatures."""
import base64
from hashlib import sha1, sha256
import hmac
import json
import struct
import time

from .catalog import skill_manifest
from .data import stable


def settings(directory, verify_private):
    path = directory / "deployment.json"
    if not path.exists() and not path.is_symlink():
        return {}
    verify_private(path, directory=False)
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.keys() - {"company", "require_mfa", "skill_key_sha256", "require_signed_evidence"}:
        raise ValueError("invalid deployment settings")
    if (not isinstance(value.get("company"), str) or not value["company"].strip()
            or any(type(value.get(key, False)) is not bool for key in ("require_mfa", "require_signed_evidence"))):
        raise ValueError("deployment company and boolean MFA policy required")
    if "skill_key_sha256" in value:
        digest = value["skill_key_sha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid skill issuer pin")
    return value


def bind_company(brain, requested, initialize):
    with brain.db.transaction() as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version < 4:
            if requested is not None:
                raise ValueError("upgrade database before binding a company")
            return
        row = connection.execute("SELECT company FROM deployment_scope WHERE singleton=1").fetchone()
        if row:
            if requested != row["company"]:
                raise PermissionError("database is bound to a different deployment company")
            return
        if requested is None:
            return
        if not initialize:
            raise PermissionError("auditor initialization required for company binding")
        for table, field in (("evidence", "json_extract(body,'$.data.company')"),
                             ("decisions", "json_extract(trace,'$.evidence.data.company')"),
                             ("forecast_versions", "json_extract(body,'$.subject[0]')"),
                             ("proposals", "company"), ("active_policy", "company"),
                             ("active_credit_policy", "company"), ("active_skills", "company"),
                             ("catalog_entries", "company")):
            if connection.execute(f"SELECT 1 FROM {table} WHERE {field} IS NOT ? LIMIT 1",
                                  (requested,)).fetchone():
                raise PermissionError("database contains records outside deployment company")
        connection.execute("INSERT INTO deployment_scope VALUES (1,?)", (requested,))


def totp_at(secret, counter):
    digest = hmac.new(secret, struct.pack(">Q", counter), sha1).digest()
    start = digest[-1] & 15
    return f"{(int.from_bytes(digest[start:start+4], 'big') & 0x7fffffff) % 1000000:06d}"


def mfa_counter(directory, actor, code, verify_private, mapping_cipher, now=None):
    path = directory / "mfa_secrets.json"
    verify_private(path, directory=False)
    sealed = json.loads(path.read_text(encoding="utf-8"))[actor]
    try:
        secret = base64.b32decode(mapping_cipher.unseal(actor, "totp-storage/v1", sealed)["secret"])
    except Exception as exc:
        raise PermissionError("invalid protected MFA secret") from exc
    if len(secret) < 20 or not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
        raise PermissionError("invalid MFA")
    current = int(time.time() if now is None else now) // 30
    for counter in (current, current - 1, current + 1):
        if counter >= 0 and hmac.compare_digest(totp_at(secret, counter), code):
            return counter
    raise PermissionError("invalid MFA")


def consume_mfa(brain, actor, counter):
    with brain.db.transaction() as connection:
        updated = connection.execute(
            "INSERT INTO mfa_counters VALUES (?,?) ON CONFLICT(actor) DO UPDATE SET last_counter=excluded.last_counter "
            "WHERE excluded.last_counter > mfa_counters.last_counter", (actor, counter))
        if updated.rowcount != 1:
            raise PermissionError("MFA code already used")


def verify_skill_release(directory, verify_private, pin, company, kind, body):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    if not pin:
        raise PermissionError("skill publisher key is not configured")
    if (not isinstance(body, dict) or body.keys() != {"manifest", "signature"}
            or not isinstance(body["manifest"], dict)):
        raise ValueError("signed skill manifest required")
    manifest = body["manifest"]
    version = manifest.get("version")
    if not isinstance(version, str) or not version.strip() or len(version) > 100:
        raise ValueError("skill release version required")
    expected = skill_manifest(company, kind, version)
    if manifest != expected:
        raise ValueError("skill contract or dependencies are incompatible with this runtime")
    location = directory / "skill_issuer_public.pem"
    verify_private(location, directory=False)
    encoded = location.read_bytes()
    if not hmac.compare_digest(sha256(encoded).hexdigest(), pin):
        raise PermissionError("skill public key does not match its configured pin")
    key = load_pem_public_key(encoded)
    if not isinstance(key, Ed25519PublicKey):
        raise PermissionError("Ed25519 skill publisher required")
    try:
        key.verify(base64.b64decode(body["signature"], validate=True), stable(manifest).encode())
    except InvalidSignature as exc:
        raise PermissionError("invalid skill signature") from exc
