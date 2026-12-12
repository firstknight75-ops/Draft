"""Append-only, tamper-evident audit chain for the independent Brain.

Every journal row carries ``prev_hash`` and ``entry_hash``.  The fields are
computed before the INSERT so that the append-only triggers (which reject
UPDATE/DELETE) never need to be bypassed during normal operation.

Hash material deliberately excludes the autoincrement ``sequence``: ordering
is implied by the chain itself, which keeps insertion a single statement.
"""
from hashlib import sha256
import json

GENESIS = "0" * 64


def _material(prev_hash, actor, action, reference, details, recorded_at):
    return json.dumps(
        {"prev": prev_hash, "actor": actor, "action": action,
         "reference": reference, "details": details, "recorded_at": recorded_at},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def entry_hash(prev_hash, actor, action, reference, details, recorded_at):
    return sha256(_material(prev_hash, actor, action, reference, details,
                            recorded_at).encode("utf-8")).hexdigest()


def head(connection):
    """Return the current chain head hash (GENESIS for an empty journal)."""
    row = connection.execute(
        "SELECT entry_hash FROM journal ORDER BY sequence DESC LIMIT 1").fetchone()
    if row is None or row[0] is None:
        return GENESIS
    return row[0]


def append(connection, actor, action, reference, details, recorded_at):
    """Append one chained journal row and return its entry hash."""
    prev = head(connection)
    digest = entry_hash(prev, actor, action, reference, details, recorded_at)
    connection.execute(
        "INSERT INTO journal(actor,action,reference,details,recorded_at,prev_hash,entry_hash) "
        "VALUES (?,?,?,?,?,?,?)",
        (actor, action, reference, details, recorded_at, prev, digest))
    return digest


def verify(connection):
    """Recompute the whole chain.  Raises ValueError on any inconsistency."""
    prev = GENESIS
    rows = 0
    for row in connection.execute(
            "SELECT sequence,actor,action,reference,details,recorded_at,prev_hash,entry_hash "
            "FROM journal ORDER BY sequence"):
        rows += 1
        if row["prev_hash"] != prev:
            raise ValueError(f"audit chain broken at sequence {row['sequence']}: predecessor mismatch")
        expected = entry_hash(row["prev_hash"], row["actor"], row["action"],
                              row["reference"], row["details"], row["recorded_at"])
        if row["entry_hash"] != expected:
            raise ValueError(f"audit chain broken at sequence {row['sequence']}: entry hash mismatch")
        prev = row["entry_hash"]
    return {"rows": rows, "head": prev}


def backfill(connection):
    """Populate chain columns for rows created before the chain existed.

    Used only by the v1 -> v2 migration.  Triggers are dropped for the duration
    of the statement and recreated immediately afterwards.
    """
    pending = connection.execute(
        "SELECT COUNT(*) FROM journal WHERE entry_hash IS NULL").fetchone()[0]
    if not pending:
        return 0
    connection.execute("DROP TRIGGER IF EXISTS journal_no_change")
    connection.execute("DROP TRIGGER IF EXISTS journal_no_delete")
    prev = GENESIS
    for row in connection.execute(
            "SELECT sequence,actor,action,reference,details,recorded_at "
            "FROM journal ORDER BY sequence").fetchall():
        digest = entry_hash(prev, row["actor"], row["action"], row["reference"],
                            row["details"], row["recorded_at"])
        connection.execute(
            "UPDATE journal SET prev_hash=?, entry_hash=? WHERE sequence=?",
            (prev, digest, row["sequence"]))
        prev = digest
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS journal_no_change BEFORE UPDATE ON journal "
        "BEGIN SELECT RAISE(ABORT, 'append-only journal'); END")
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS journal_no_delete BEFORE DELETE ON journal "
        "BEGIN SELECT RAISE(ABORT, 'append-only journal'); END")
    return pending
