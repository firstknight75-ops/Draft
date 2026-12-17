"""Explicit filesystem outbox and external signed-receipt boundary."""
from base64 import b64decode, b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import os
import stat
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .data import fingerprint, stable
from .entitlement import utc


def new_timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def lease_timestamp(value):
    """Use fixed-width UTC timestamps for lexicographic SQLite lease comparisons."""
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class FileOutbox:
    """Publish an immutable request to a private, pre-provisioned exchange."""
    def __init__(self, brain):
        self.brain = brain

    def ensure_ready(self):
        root = self.brain.db.path.parent / "execution-outbox"
        self.brain._private(root, directory=True)
        return root

    def cleanup_stale_temporary_files(self, older_than_seconds=86400):
        if type(older_than_seconds) is not int or older_than_seconds < 3600:
            raise ValueError("temporary-file retention must be at least one hour")
        root = self.brain.db.path.parent / "execution-outbox"
        if not root.exists():
            return 0
        self.brain._private(root, directory=True)
        cutoff = time.time() - older_than_seconds
        removed = 0
        for candidate in root.iterdir():
            if not candidate.name.startswith("tmp"):
                continue
            try:
                metadata = candidate.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_mtime > cutoff:
                continue
            self.brain._private(candidate, directory=False)
            candidate.unlink()
            removed += 1
        if removed:
            descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        return removed

    def publish(self, request_id, envelope):
        # Management request artifact IDs are SHA-256 hex digests. Enforce
        # that exact filename contract before joining with the outbox path.
        if (not isinstance(request_id, str) or len(request_id) != 64
                or any(character not in "0123456789abcdef" for character in request_id)):
            raise ValueError("invalid execution request identifier")
        if (not isinstance(envelope, dict) or envelope.get("id") != request_id
                or not isinstance(envelope.get("body"), dict)
                or envelope["body"].get("contract") != "ExecutionRequest/v1"):
            raise ValueError("execution outbox envelope does not match its request")
        root = self.ensure_ready()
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



class ExecutionOutbox:
    """Transactional database intent plus recoverable filesystem publication."""

    def __init__(self, brain):
        self.brain = brain

    @staticmethod
    def enqueue(conn, *, company, issue_id, request_id, envelope):
        if conn.execute("PRAGMA user_version").fetchone()[0] < 19:
            raise RuntimeError("upgrade the independent database to schema 19 before dispatch")
        if (not isinstance(request_id, str) or len(request_id) != 64
                or any(character not in "0123456789abcdef" for character in request_id)
                or not isinstance(company, str) or not company.strip()
                or not isinstance(issue_id, str) or not issue_id.strip()
                or not isinstance(envelope, dict) or envelope.get("id") != request_id
                or not isinstance(envelope.get("body"), dict)
                or envelope["body"].get("contract") != "ExecutionRequest/v1"
                or envelope["body"].get("company") != company):
            raise ValueError("invalid execution outbox request")
        artifact = conn.execute(
            "SELECT me.issue_id,mi.company,ga.decision_id,ga.kind,ga.body "
            "FROM management_execution me JOIN management_issues mi ON mi.id=me.issue_id "
            "JOIN general_artifacts ga ON ga.id=me.request_id WHERE me.request_id=?",
            (request_id,)).fetchone()
        if (artifact is None or artifact["issue_id"] != issue_id or artifact["company"] != company
                or artifact["kind"] != "ExecutionRequest/v1"):
            raise ValueError("execution outbox request is not bound to the management execution")
        artifact_body = json.loads(artifact["body"])
        if (fingerprint([issue_id, artifact["decision_id"], artifact["kind"], artifact_body]) != request_id
                or stable(envelope) != stable({"id": request_id, "body": artifact_body})):
            raise ValueError("execution outbox envelope differs from its immutable request artifact")
        encoded = stable(envelope)
        digest = fingerprint(envelope)
        existing = conn.execute(
            "SELECT company,issue_id,envelope_digest,state FROM execution_outbox WHERE request_id=?",
            (request_id,)).fetchone()
        if existing is not None:
            if (existing["company"] != company or existing["issue_id"] != issue_id
                    or existing["envelope_digest"] != digest):
                raise ValueError("execution outbox request identifier collision")
            return {"request_id": request_id, "state": existing["state"]}
        conn.execute(
            "INSERT INTO execution_outbox(request_id,company,issue_id,envelope,envelope_digest,"
            "state,created_at) VALUES(?,?,?,?,?,'PENDING',?)",
            (request_id, company, issue_id, encoded, digest, new_timestamp()))
        return {"request_id": request_id, "state": "PENDING"}

    def drain(self, actor, *, request_id=None, limit=20, lease_seconds=60):
        self.brain.require(actor, "auditor")
        if self.brain.db.one("PRAGMA user_version")[0] < 19:
            raise RuntimeError("upgrade the independent database to schema 19 before draining")
        if (request_id is not None and
                (not isinstance(request_id, str) or len(request_id) != 64
                 or any(character not in "0123456789abcdef" for character in request_id))):
            raise ValueError("invalid execution request identifier")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("outbox drain limit must be between 1 and 100")
        if type(lease_seconds) is not int or not 5 <= lease_seconds <= 3600:
            raise ValueError("outbox lease must be between 5 and 3600 seconds")
        FileOutbox(self.brain).cleanup_stale_temporary_files()
        results = []
        for _ in range(limit):
            now = datetime.now(timezone.utc)
            now_text = lease_timestamp(now)
            expires = lease_timestamp(now + timedelta(seconds=lease_seconds))
            token = str(uuid4())
            with self.brain.db.transaction() as conn:
                where = ("company=? AND request_id=? AND " if request_id is not None
                         else "company=? AND ")
                params = ((self.brain.company, request_id, now_text)
                          if request_id is not None else (self.brain.company, now_text))
                row = conn.execute(
                    "SELECT * FROM execution_outbox WHERE " + where +
                    "(state='PENDING' OR (state='PUBLISHING' AND lease_expires_at<=?)) "
                    "ORDER BY created_at,request_id LIMIT 1", params).fetchone()
                if row is None:
                    break
                updated = conn.execute(
                    "UPDATE execution_outbox SET state='PUBLISHING',attempts=attempts+1,"
                    "lease_token=?,lease_expires_at=?,last_error=NULL WHERE request_id=? "
                    "AND (state='PENDING' OR (state='PUBLISHING' AND lease_expires_at<=?))",
                    (token, expires, row["request_id"], now_text))
                if updated.rowcount != 1:
                    continue
                envelope_text = row["envelope"]
                envelope_digest = row["envelope_digest"]
                claimed_request_id = row["request_id"]
                issue_id = row["issue_id"]
                company = row["company"]
                attempts = row["attempts"] + 1
            try:
                envelope = json.loads(envelope_text)
                if fingerprint(envelope) != envelope_digest:
                    raise ValueError("execution outbox envelope integrity check failed")
                if envelope.get("body", {}).get("company") != company:
                    raise ValueError("execution outbox company scope mismatch")
                sent = FileOutbox(self.brain).publish(claimed_request_id, envelope)
                if utc(sent) < utc(envelope["body"]["released_at"]):
                    raise ValueError("outbox timestamp precedes authorized release")
            except Exception as exc:
                permanent = isinstance(exc, (ValueError, TypeError, KeyError))
                with self.brain.db.transaction() as conn:
                    released = conn.execute(
                        "UPDATE execution_outbox SET state=?,lease_token=NULL,lease_expires_at=NULL,"
                        "last_error=? WHERE request_id=? AND state='PUBLISHING' AND lease_token=?",
                        ("FAILED" if permanent else "PENDING", type(exc).__name__,
                         claimed_request_id, token))
                if released.rowcount != 1:
                    results.append({"request_id": claimed_request_id, "state": "LEASE_LOST",
                                    "attempts": attempts, "error": type(exc).__name__})
                    continue
                results.append({"request_id": claimed_request_id,
                                "state": "FAILED" if permanent else "PENDING",
                                "attempts": attempts, "error": type(exc).__name__})
                break
            with self.brain.db.transaction() as conn:
                completed = conn.execute(
                    "UPDATE execution_outbox SET state='PUBLISHED',published_at=?,"
                    "lease_token=NULL,lease_expires_at=NULL,last_error=NULL "
                    "WHERE request_id=? AND state='PUBLISHING' AND lease_token=?",
                    (sent, claimed_request_id, token))
                if completed.rowcount != 1:
                    results.append({"request_id": claimed_request_id, "state": "LEASE_LOST",
                                    "published_at": sent})
                    continue
                execution = conn.execute(
                    "UPDATE management_execution SET sent_at=? WHERE request_id=? AND issue_id=?",
                    (sent, claimed_request_id, issue_id))
                if execution.rowcount != 1:
                    raise ValueError("published outbox request has no matching management execution")
                self.brain.event(conn, actor, "execution_outbox_published", issue_id,
                                 {"request_id": claimed_request_id, "attempts": attempts,
                                  "published_at": sent})
            results.append({"request_id": claimed_request_id, "state": "PUBLISHED",
                            "attempts": attempts, "published_at": sent})
            if request_id is not None:
                break
        return {"count": len(results), "items": results}

    def status(self, actor, request_id=None, limit=100):
        self.brain.require(actor, "auditor")
        if self.brain.db.one("PRAGMA user_version")[0] < 19:
            raise RuntimeError("upgrade the independent database to schema 19 before reading outbox status")
        if request_id is not None and (not isinstance(request_id, str) or len(request_id) != 64
                or any(character not in "0123456789abcdef" for character in request_id)):
            raise ValueError("invalid execution request identifier")
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("outbox status limit must be between 1 and 500")
        if request_id is not None:
            rows = self.brain.db.all(
                "SELECT request_id,issue_id,state,attempts,lease_expires_at,published_at,last_error,created_at "
                "FROM execution_outbox WHERE company=? AND request_id=?",
                (self.brain.company, request_id))
        else:
            rows = self.brain.db.all(
                "SELECT request_id,issue_id,state,attempts,lease_expires_at,published_at,last_error,created_at "
                "FROM execution_outbox WHERE company=? ORDER BY created_at DESC LIMIT ?",
                (self.brain.company, limit))
        return [dict(row) for row in rows]

    def retry_failed(self, actor, request_id):
        self.brain.require(actor, "auditor")
        if self.brain.db.one("PRAGMA user_version")[0] < 19:
            raise RuntimeError("upgrade the independent database to schema 19 before retrying outbox items")
        if (not isinstance(request_id, str) or len(request_id) != 64
                or any(character not in "0123456789abcdef" for character in request_id)):
            raise ValueError("invalid execution request identifier")
        with self.brain.db.transaction() as conn:
            changed = conn.execute(
                "UPDATE execution_outbox SET state='PENDING',last_error=NULL "
                "WHERE company=? AND request_id=? AND state='FAILED'",
                (self.brain.company, request_id))
            if changed.rowcount != 1:
                raise ValueError("no failed execution outbox request exists")
            self.brain.event(conn, actor, "execution_outbox_retry", request_id, {})
        return self.status(actor, request_id)[0]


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
