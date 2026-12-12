"""Additive schema migration v1 -> v2.

RC3-BRAIN-01: the delivered runtime created schema v1 only when the database was
empty and rejected anything that was not exactly version 1.  That made the
knowledge, case, forecasting, objective, configuration and license tables
unreachable for an existing deployment.  This module upgrades in place and is
idempotent.

Frozen-component note: ``independent/schema.sql`` remains the v1 baseline and is
unchanged; all v2 objects live in ``schema_v2.sql``.
"""
from pathlib import Path

from rc3.util import now_iso

V2 = Path(__file__).with_name("schema_v2.sql")
SUPPORTED = (1, 2)
TARGET = 2


def version(db):
    return db.one("PRAGMA user_version")[0]


def migrate(db):
    """Bring ``db`` to TARGET.  Returns the version it started at."""
    start = version(db)
    if start not in SUPPORTED:
        raise ValueError(f"unsupported independent schema version: {start}")
    if start == TARGET:
        return start
    if start == 1:
        _add_chain_columns(db)
        db.connection.executescript(V2.read_text())
        from . import audit
        with db.transaction() as con:
            audit.backfill(con)
    if version(db) != TARGET:
        raise ValueError(f"migration did not reach version {TARGET}")
    return start


def _add_chain_columns(db):
    columns = {row["name"] for row in db.all("PRAGMA table_info(journal)")}
    if "prev_hash" not in columns:
        db.connection.execute("ALTER TABLE journal ADD COLUMN prev_hash TEXT")
    if "entry_hash" not in columns:
        db.connection.execute("ALTER TABLE journal ADD COLUMN entry_hash TEXT")


def ensure(db, *, initialize=False):
    """Create v2 from scratch (``initialize``) or upgrade an existing file."""
    current = version(db)
    if current == 0:
        if not initialize:
            raise ValueError("unsupported independent schema version: 0")
        schema_v1 = Path(__file__).with_name("schema.sql").read_text()
        db.connection.executescript(schema_v1)
        current = version(db)
    return migrate(db)


def stamp(db):
    return now_iso()
