"""Local verification of signed feature grants with an operator-pinned public key."""
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
from pathlib import Path
import subprocess
import tempfile
from .trust_boundary import read_private


def utc(value):
    stamp = datetime.fromisoformat(value)
    if not value.endswith("Z") or stamp.utcoffset() != timezone.utc.utcoffset(stamp):
        raise ValueError("entitlement time must be UTC with a Z suffix")
    return stamp


def authorize(directory, operation, require_license, verify_private, now=None):
    directory = Path(directory)
    configuration = directory / "license_policy.json"
    if not configuration.exists() and not configuration.is_symlink() and not require_license:
        return
    try:
        verify_private(configuration, directory=False)
        policy = json.loads(read_private(configuration, max_bytes=65536).decode("utf-8"))
        if policy.get("status", "ACTIVE") != "ACTIVE":
            raise ValueError("license issuer policy is revoked")
        installation = policy["installation_id"]
        if not isinstance(installation, str) or not installation:
            raise ValueError("installation identifier required")
        manifest, signature, public_key = (directory / name for name in
                                          ("entitlement.json", "entitlement.sig", "issuer_public.pem"))
        for file in (manifest, signature, public_key):
            verify_private(file, directory=False)
        signed = read_private(manifest, max_bytes=8192)
        proof = read_private(signature, max_bytes=1024)
        key = read_private(public_key, max_bytes=4096)
        if not hmac.compare_digest(sha256(key).hexdigest(), policy["issuer_public_key_sha256"]):
            raise ValueError("issuer key does not match trusted configuration")
        if not 0 < len(signed) <= 8192 or len(proof) != 64 or len(key) > 1024:
            raise ValueError("invalid entitlement size")
        # Raw Ed25519 signatures have 64 bytes. Pin the exact algorithm via the
        # normalized SubjectPublicKeyInfo DER prefix and length.
        output = subprocess.run(
            ["/usr/bin/openssl", "pkey", "-pubin", "-outform", "DER"],
            input=key, capture_output=True, timeout=5, check=True)
        if len(output.stdout) != 44 or not output.stdout.startswith(bytes.fromhex("302a300506032b6570032100")):
            raise ValueError("issuer must use Ed25519")
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            local = Path(scratch)
            for name, data in (("grant", signed), ("signature", proof), ("key", key)):
                (local / name).write_bytes(data)
            subprocess.run(
                ["/usr/bin/openssl", "pkeyutl", "-verify", "-pubin", "-rawin",
                 "-inkey", str(local / "key"), "-in", str(local / "grant"),
                 "-sigfile", str(local / "signature")],
                capture_output=True, timeout=5, check=True)
        grant = json.loads(signed)
        if (grant["contract"] != "brain.entitlement/v1" or grant["product"] != "SUPER SEZAR BRAIN"
                or grant["installation_id"] != installation
                or not isinstance(grant["operations"], list) or operation not in grant["operations"]):
            raise ValueError("entitlement scope mismatch")
        reference = now if now is not None else datetime.now(timezone.utc)
        if not utc(grant["valid_from"]) <= reference < utc(grant["expires_at"]):
            raise ValueError("entitlement is not currently valid")
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError) as exc:
        raise PermissionError("offline entitlement verification failed") from exc
