"""Minimal SQLite access for the additive RC3 layer.

The RC2 Database bootstraps the production schema; this wrapper only opens a
database that the RC3 migration runner has prepared, so both layers can share a
file without RC3 writing into RC2 tables.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class Rc3Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._lock = threading.RLock()

    @staticmethod
    def _validate_runtime(connection: sqlite3.Connection) -> None:
        """Fail closed when SQLite lacks the security and JSON features used by RC3."""
        if sqlite3.sqlite_version_info < (3, 31, 0):
            raise RuntimeError("SQLite 3.31.0 or newer is required for trusted_schema enforcement")
        try:
            row = connection.execute(
                "SELECT json_valid('{}'), json_extract('[1]', '$[0]'), "
                "(SELECT value FROM json_each('[1]'))"
            ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise RuntimeError("SQLite JSON1 support (json_valid, json_extract, json_each) is required") from exc
        if row is None or tuple(row) != (1, 1, 1):
            raise RuntimeError("SQLite JSON1 feature probe returned an unexpected result")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.execute("PRAGMA trusted_schema = OFF")
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("PRAGMA temp_store = MEMORY")
        try:
            self._validate_runtime(connection)
        except BaseException:
            connection.close()
            raise
        return connection

    @property
    def connection(self) -> sqlite3.Connection:
        connection = getattr(self._local, "connection", None)
        if connection is None:
            if getattr(self._local, "transaction_depth", 0) > 0:
                raise RuntimeError("transaction connection is unavailable; active transaction is aborted")
            connection = self._connect()
            self._local.connection = connection
        return connection

    def _discard_connection(self, connection: sqlite3.Connection, error: BaseException) -> None:
        """Detach a connection after transaction cleanup fails without masking the primary error."""
        self._local.transaction_broken = True
        try:
            self.close()
        except BaseException as close_error:
            self._local.connection = None
            if hasattr(error, "add_note"):
                error.add_note(f"Connection wrapper close failed: {close_error}")
            try:
                connection.close()
            except BaseException as fallback_error:
                if hasattr(error, "add_note"):
                    error.add_note(f"Direct connection close failed: {fallback_error}")

    def _rollback_or_discard(self, connection: sqlite3.Connection, error: BaseException,
                             savepoint: str | None = None) -> None:
        try:
            if savepoint is None:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
            else:
                connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
        except BaseException as cleanup_error:
            if hasattr(error, "add_note"):
                error.add_note(f"Transaction rollback failed; discarding connection: {cleanup_error}")
            self._discard_connection(connection, error)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connection
        with self._lock:
            depth = getattr(self._local, "transaction_depth", 0)
            if depth == 0:
                self._local.transaction_broken = False
            elif getattr(self._local, "transaction_broken", False):
                raise RuntimeError("cannot nest inside an aborted transaction")
            savepoint = f"rc3_nested_{depth}"
            if depth == 0:
                connection.execute("BEGIN IMMEDIATE")
            else:
                connection.execute(f"SAVEPOINT {savepoint}")
            self._local.transaction_depth = depth + 1
            try:
                yield connection
                if getattr(self._local, "transaction_broken", False):
                    raise RuntimeError("transaction was aborted after nested cleanup failure")
                if depth == 0:
                    connection.execute("COMMIT")
                else:
                    connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            except BaseException as error:
                # Once cleanup has discarded the connection, the enclosing transaction
                # is poisoned. Do not retry cleanup on the closed handle or reconnect.
                if not getattr(self._local, "transaction_broken", False):
                    self._rollback_or_discard(
                        connection, error, None if depth == 0 else savepoint
                    )
                raise
            finally:
                self._local.transaction_depth = depth
                if depth == 0:
                    self._local.transaction_broken = False

    def one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        return self.connection.execute(sql, params).fetchone()

    def all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return list(self.connection.execute(sql, params).fetchall())

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self.connection.execute(sql, params)

    def close(self) -> None:
        connection = getattr(self._local, "connection", None)
        if connection is not None:
            connection.close()
            self._local.connection = None
