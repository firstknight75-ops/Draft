"""Single-company database binding, TOTP verification and pinned skill signatures."""
import base64
from hashlib import sha1, sha256
import hmac
import json
import struct
import time

from .catalog import skill_manifest
from .data import stable
from .trust_boundary import read_private, safe_child


def settings(directory, verify_private):
    path = directory / "deployment.json"
    if not path.exists() and not path.is_symlink():
        return {}
    verify_private(path, directory=False)
    value = json.loads(read_private(path, max_bytes=65536).decode("utf-8"))
    if not isinstance(value, dict) or value.keys() - {
            "company", "require_mfa", "skill_key_sha256", "require_signed_evidence",
            "require_enterprise_context", "require_interest_declaration"}:
        raise ValueError("invalid deployment settings")
    if (not isinstance(value.get("company"), str) or not value["company"].strip()
            or any(type(value.get(key, False)) is not bool for key in (
                "require_mfa", "require_signed_evidence", "require_enterprise_context",
                "require_interest_declaration"))):
        raise ValueError("deployment company and boolean security policy required")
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
    sealed = json.loads(read_private(path, max_bytes=65536).decode("utf-8"))[actor]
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

    if (not isinstance(body, dict) or body.keys() not in
            ({"manifest", "signature"}, {"manifest", "signature", "key_id"})
            or not isinstance(body["manifest"], dict)):
        raise ValueError("signed skill manifest required")
    manifest = body["manifest"]
    version = manifest.get("version")
    if not isinstance(version, str) or not version.strip() or len(version) > 100:
        raise ValueError("skill release version required")
    expected = skill_manifest(company, kind, version)
    if manifest != expected:
        raise ValueError("skill contract or dependencies are incompatible with this runtime")
    registry_path = directory / "skill_issuer_keys.json"
    if registry_path.exists() or registry_path.is_symlink():
        registry = json.loads(read_private(registry_path, max_bytes=65536).decode("utf-8"))
        key_id = body.get("key_id")
        if not isinstance(registry, dict) or not isinstance(key_id, str):
            raise PermissionError("versioned skill trust key identifier required")
        entry = registry.get(key_id)
        if (not isinstance(entry, dict) or entry.get("status") != "ACTIVE"
                or not {"public_key_file", "public_key_sha256", "valid_from", "expires_at"} <= entry.keys()):
            raise PermissionError("skill signing key is untrusted or revoked")
        from .entitlement import utc
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        if not utc(entry["valid_from"]) <= now < utc(entry["expires_at"]):
            raise PermissionError("skill signing key is outside its validity interval")
        location = safe_child(directory, entry["public_key_file"])
        encoded = read_private(location, max_bytes=4096)
        expected_pin = entry["public_key_sha256"]
        signed_payload = stable({"contract": "brain.skill-signature/v2", "key_id": key_id,
                                 "purpose": "skill-release", "source": key_id,
                                 "scope": {"company": company, "kind": kind},
                                 "version": version, "manifest": manifest}).encode()
    else:
        if body.keys() != {"manifest", "signature"} or not pin:
            raise PermissionError("legacy skill signature requires its configured pinned key")
        location = safe_child(directory, "skill_issuer_public.pem")
        verify_private(location, directory=False)
        encoded = read_private(location, max_bytes=4096)
        expected_pin = pin
        signed_payload = stable(manifest).encode()
    if not isinstance(expected_pin, str) or not hmac.compare_digest(sha256(encoded).hexdigest(), expected_pin):
        raise PermissionError("skill public key does not match its trusted pin")
    key = load_pem_public_key(encoded)
    if not isinstance(key, Ed25519PublicKey):
        raise PermissionError("Ed25519 skill publisher required")
    revocations = directory / "revoked_skill_manifests.json"
    if revocations.exists() or revocations.is_symlink():
        revoked = json.loads(read_private(revocations, max_bytes=65536).decode("utf-8"))
        if not isinstance(revoked, list) or sha256(stable(manifest).encode()).hexdigest() in revoked:
            raise PermissionError("skill release is revoked or revocation registry is invalid")
    try:
        key.verify(base64.b64decode(body["signature"], validate=True), signed_payload)
    except InvalidSignature as exc:
        raise PermissionError("invalid skill signature") from exc
