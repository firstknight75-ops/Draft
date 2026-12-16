"""Explicit filesystem outbox and external signed-receipt boundary."""
from base64 import b64decode, b64encode
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .data import stable
from .entitlement import utc


def new_timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class FileOutbox:
    """Publish an immutable request to a private, pre-provisioned exchange."""
    def __init__(self, brain):
        self.brain = brain

    def publish(self, request_id, envelope):
        # Management request artifact IDs are SHA-256 hex digests. Enforce
        # that exact filename contract before joining with the outbox path.
        if (not isinstance(request_id, str) or len(request_id) != 64
                or any(character not in "0123456789abcdef" for character in request_id)):
            raise ValueError("invalid execution request identifier")
        root = self.brain.db.path.parent / "execution-outbox"
        self.brain._private(root, directory=True)
        target = root / f"{request_id}.json"
        message = (stable(envelope) + "\n").encode()
        with NamedTemporaryFile(dir=root) as candidate:
            candidate.write(message)
            candidate.flush()
            os.fsync(candidate.fileno())
            try:
                os.link(candidate.name, target)
            except FileExistsError:
                self.brain._private(target, directory=False)
                if target.read_bytes() != message:
                    raise ValueError("outbox request collision")
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        # Re-publishing after a process interruption returns the original file timestamp.
        stamp = target.stat().st_mtime_ns
        seconds, remainder = divmod(stamp, 1_000_000_000)
        written = datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=remainder // 1_000)
        return written.isoformat().replace("+00:00", "Z")


def check_receipt(brain, body, signature, *, phase, request, earliest):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    fields = {"contract", "issuer", "request_id", "decision_hash", "phase", "occurred_at",
              "external_reference", "observation_reference"}
    if (not isinstance(body, dict) or body.keys() != fields
            or any(not isinstance(value, str) or not value.strip() or len(value) > 512 for value in body.values())
            or body["contract"] != "ExecutionReceipt/v1" or body["phase"] != phase
            or body["request_id"] != request["id"] or body["decision_hash"] != request["body"]["decision_hash"]):
        raise ValueError("receipt does not bind to the dispatched decision and phase")
    if not utc(earliest) <= utc(body["occurred_at"]) <= datetime.now(timezone.utc):
        raise ValueError("receipt time is outside the allowed chronology")
    directory = brain.db.path.parent
    config = directory / "execution_issuers.json"
    brain._private(config, directory=False)
    entry = json.loads(config.read_text()).get(body["issuer"])
    kind = "observer" if phase == "corroboration" else "executor"
    if (not entry or entry["company"] != request["body"]["company"]
            or entry["role"] != kind or entry["adapter"] != request["body"]["adapter"]):
        raise PermissionError("execution issuer is outside the authorized company, adapter or phase")
    # Local authority registry is operator-controlled; explicit lifecycle controls
    # must not be silently ignored. Legacy entries without dates remain NONPROD.
    if entry.get("revoked", False) is not False:
        raise PermissionError("execution authority revoked")
    now = datetime.now(timezone.utc)
    if "valid_from" in entry and utc(entry["valid_from"]) > now:
        raise PermissionError("execution authority not yet valid")
    if "expires_at" in entry and utc(entry["expires_at"]) <= now:
        raise PermissionError("execution authority expired")
    name = entry["public_key_file"]
    if not isinstance(name, str) or name in ("", ".", "..") or Path(name).name != name:
        raise PermissionError("invalid authority key path")
    key_path = directory / name
    brain._private(key_path, directory=False)
    pem = key_path.read_bytes()
    pin = sha256(pem).hexdigest()
    if not hmac.compare_digest(pin, entry["public_key_sha256"]):
        raise PermissionError("untrusted execution authority key")
    key = load_pem_public_key(pem)
    if not isinstance(key, Ed25519PublicKey):
        raise PermissionError("Ed25519 execution authority required")
    try:
        key.verify(b64decode(signature, validate=True), stable(body).encode())
    except InvalidSignature as exc:
        raise PermissionError("invalid execution receipt signature") from exc
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    raw_key = key.public_bytes(Encoding.Raw, PublicFormat.Raw)
    return {"receipt": body, "signature": signature, "issuer_key": sha256(raw_key).hexdigest(),
            "archived_public_key": b64encode(raw_key).decode()}


def verify_historical_receipt(artifact):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = b64decode(artifact["archived_public_key"], validate=True)
    if sha256(key).hexdigest() != artifact["issuer_key"]:
        raise ValueError("historical receipt key mismatch")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(
            b64decode(artifact["signature"], validate=True), stable(artifact["receipt"]).encode())
    except InvalidSignature as exc:
        raise ValueError("historical receipt signature mismatch") from exc
