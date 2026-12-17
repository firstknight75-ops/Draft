"""Verify offline exported evidence against company-pinned source authorities."""
from base64 import b64decode
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json

from .data import TYPES, csv_rows, fingerprint, stable
from .entitlement import utc
from .trust_boundary import read_private, safe_child


def source_config(brain, issuer):
    path = brain.db.path.parent / "evidence_issuers.json"
    brain._private(path, directory=False)
    configuration = json.loads(read_private(path, max_bytes=262144).decode("utf-8"))
    entry = configuration.get(issuer)
    if (not isinstance(entry, dict) or not isinstance(entry.get("kinds"), list)
            or any(kind not in TYPES for kind in entry["kinds"])
            or entry.get("status", "ACTIVE") != "ACTIVE"):
        raise PermissionError("unknown evidence issuer")
    return entry


def ingest_signed(brain, actor, manifest, signature, content):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    brain.require(actor, "operator")
    fields = {"contract", "issuer", "company", "kind", "as_of", "mapping",
              "content_sha256", "valid_from", "expires_at"}
    if (not isinstance(manifest, dict) or manifest.keys() != fields or
            manifest["contract"] != "brain.evidence-export/v1"
            or manifest["kind"] not in TYPES
            or not isinstance(manifest["issuer"], str) or not manifest["issuer"]
            or not isinstance(manifest["company"], str) or not manifest["company"]):
        raise ValueError("invalid evidence export manifest")
    if brain.company is None:
        raise PermissionError("signed ingestion requires a company-bound deployment")
    brain.check_company(manifest["company"])
    authorized = source_config(brain, manifest["issuer"])
    if authorized.get("company") != manifest["company"] or manifest["kind"] not in authorized["kinds"]:
        raise PermissionError("issuer is not authorized for this company and evidence kind")
    path = safe_child(brain.db.path.parent, authorized["public_key_file"])
    key = read_private(path, max_bytes=4096)
    pin = sha256(key).hexdigest()
    if not hmac.compare_digest(pin, authorized["public_key_sha256"]):
        raise PermissionError("evidence public key pin mismatch")
    public = load_pem_public_key(key)
    if not isinstance(public, Ed25519PublicKey):
        raise PermissionError("Ed25519 evidence authority required")
    try:
        public.verify(b64decode(signature, validate=True), stable(manifest).encode("utf-8"))
    except InvalidSignature as exc:
        raise PermissionError("evidence export signature is invalid") from exc
    now = datetime.now(timezone.utc)
    if (("valid_from" in authorized and not utc(authorized["valid_from"]) <= now)
            or ("expires_at" in authorized and now >= utc(authorized["expires_at"]))):
        raise PermissionError("evidence issuer key is outside its validity interval")
    if not utc(manifest["valid_from"]) <= now < utc(manifest["expires_at"]):
        raise PermissionError("signed export is outside its intake validity interval")
    rows = csv_rows(content, manifest["mapping"])
    if not hmac.compare_digest(sha256(content.encode("utf-8")).hexdigest(), manifest["content_sha256"]):
        raise PermissionError("signed CSV content was modified")
    receipt_id = fingerprint({"manifest": manifest, "signature": signature, "issuer_key_sha256": pin})
    if brain.db.one("SELECT 1 FROM signed_exports WHERE id=?", (receipt_id,)) is not None:
        raise PermissionError("signed evidence replay rejected")
    return brain._ingest(actor, manifest["kind"], manifest["issuer"], rows, manifest["mapping"],
                         manifest["as_of"], signed_export=(receipt_id, manifest, signature, pin))


def require_authority(brain, connection, record, kind, *, mandatory=False):
    if not (brain.require_signed_evidence or mandatory):
        return
    receipt_id = record.get("signed_export")
    row = connection.execute("SELECT * FROM signed_exports WHERE id=?", (receipt_id,)).fetchone()
    if row is None or row["company"] != record["data"]["company"] or row["kind"] != kind:
        raise PermissionError("approved signed evidence required")
    # A disabled authority may no longer supply inputs to productive operations.
    # Replaying the original decision does not reapply this current admission policy.
    manifest = json.loads(row["manifest"])
    expected = fingerprint({"manifest": manifest, "signature": row["signature"],
                            "issuer_key_sha256": row["issuer_key_sha256"]})
    if expected != receipt_id or manifest["issuer"] != record["lineage"]["company"]["source"]:
        raise ValueError("evidence receipt integrity check failed")
    configuration = source_config(brain, manifest["issuer"])
    now = datetime.now(timezone.utc)
    if (("valid_from" in configuration and not utc(configuration["valid_from"]) <= now)
            or ("expires_at" in configuration and now >= utc(configuration["expires_at"]))):
        raise PermissionError("evidence issuer key is outside its validity interval")
    if (configuration.get("company") != row["company"] or kind not in configuration["kinds"]
            or configuration.get("status", "ACTIVE") != "ACTIVE"
            or configuration["public_key_sha256"] != row["issuer_key_sha256"]):
        raise PermissionError("signed evidence authority is no longer authorized")
