"""Hash linked local audit history with independently signed external checkpoints."""
from base64 import b64decode
from uuid import uuid4

from .data import fingerprint, stable
from .trust_boundary import read_private

GENESIS = "0" * 64


def _identity(conn):
    return conn.execute("SELECT identity FROM audit_identity WHERE singleton=1").fetchone()[0]


def _link(identity, row, previous):
    return fingerprint(["brain.audit-link/v1", identity, previous, list(row)])


def initialize(conn):
    conn.execute("INSERT INTO audit_identity VALUES (1,?)", (uuid4().hex,))
    identity = _identity(conn)
    previous = GENESIS
    for row in conn.execute("SELECT * FROM journal ORDER BY sequence"):
        current = _link(identity, row, previous)
        conn.execute("INSERT INTO audit_links VALUES (?,?,?)", (row["sequence"], previous, current))
        previous = current


def append(conn, sequence):
    tail = conn.execute("SELECT sequence,entry_hash FROM audit_links ORDER BY sequence DESC LIMIT 1").fetchone()
    prior_row = conn.execute("SELECT MAX(sequence) FROM journal WHERE sequence < ?", (sequence,)).fetchone()[0]
    if (tail["sequence"] if tail else None) != prior_row:
        raise ValueError("audit tail does not match the journal")
    previous = tail["entry_hash"] if tail else GENESIS
    row = conn.execute("SELECT * FROM journal WHERE sequence=?", (sequence,)).fetchone()
    conn.execute("INSERT INTO audit_links VALUES (?,?,?)",
                 (sequence, previous, _link(_identity(conn), row, previous)))


def verify(conn, anchor=None):
    identity = _identity(conn)
    count, sequence, previous = 0, 0, GENESIS
    anchored = anchor is None or (anchor["sequence"] == 0 and anchor["count"] == 0 and anchor["head"] == GENESIS)
    for row in conn.execute(
            "SELECT j.*, a.previous_hash, a.entry_hash FROM journal j"
            " LEFT JOIN audit_links a USING(sequence) ORDER BY j.sequence"):
        linked = _link(identity, tuple(row)[:-2], previous)
        if row["previous_hash"] != previous or row["entry_hash"] != linked:
            raise ValueError(f"audit chain integrity failure at sequence {row['sequence']}")
        sequence, previous = row["sequence"], linked
        count += 1
        if anchor is not None and anchor["sequence"] == sequence:
            anchored = anchor["head"] == linked and anchor["count"] == count
    if conn.execute("SELECT COUNT(*) FROM audit_links").fetchone()[0] != count:
        raise ValueError("audit chain has orphaned links")
    if anchor is not None and (anchor["database_identity"] != identity or not anchored):
        raise ValueError("checkpoint prefix mismatch or history truncated")
    return {"contract": "brain.audit-checkpoint/v1", "database_identity": identity,
            "sequence": sequence, "count": count, "head": previous}


def checkpoint(brain, actor, anchor=None, signature=None, trusted_public_key=None):
    import json
    from hashlib import sha256
    from datetime import datetime, timezone
    from .entitlement import utc
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    brain.require(actor, "auditor")
    if anchor is not None:
        if (not isinstance(anchor, dict) or anchor.keys() != {
                "contract","database_identity","sequence","count","head"}
                or anchor["contract"] != "brain.audit-checkpoint/v1"
                or any(type(anchor[k]) is not int or anchor[k] < 0 for k in ("sequence","count"))
                or not isinstance(signature, str) or not isinstance(trusted_public_key, str)):
            raise ValueError("invalid signed audit checkpoint")
        raw_key = b64decode(trusted_public_key, validate=True)
        # Caller input is not a trust root. The protected deployment registry
        # authorizes keys; retired keys require a separate historical-review path.
        registry_path = brain.db.path.parent / "audit_witnesses.json"
        brain._private(registry_path, directory=False)
        registry = json.loads(read_private(registry_path, max_bytes=65536).decode("utf-8"))
        entry = registry.get(sha256(raw_key).hexdigest())
        now = datetime.now(timezone.utc)
        if (len(raw_key) != 32 or raw_key in (bytes(32), b"\x01" + bytes(31))
                or not isinstance(entry, dict) or entry.get("status") != "ACTIVE"
                or not {"valid_from", "expires_at"} <= entry.keys()
                or not utc(entry["valid_from"]) <= now < utc(entry["expires_at"])):
            raise PermissionError("unregistered, inactive or invalid audit witness")
        key = Ed25519PublicKey.from_public_bytes(raw_key)
        try:
            key.verify(b64decode(signature, validate=True), stable(anchor).encode())
        except InvalidSignature as exc:
            raise PermissionError("invalid checkpoint signature") from exc
    elif signature is not None or trusted_public_key is not None:
        raise ValueError("checkpoint body required for signature verification")
    with brain.db.transaction() as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] < 9:
            raise ValueError("upgrade before checking audit integrity")
        result = verify(conn, anchor)
    return {"checkpoint": result, "verification": "SIGNED_PREFIX" if anchor is not None else "LOCAL_CHAIN_ONLY"}
