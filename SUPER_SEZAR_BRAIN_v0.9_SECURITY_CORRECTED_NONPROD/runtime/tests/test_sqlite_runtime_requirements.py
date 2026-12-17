"""SQLite runtime feature requirements; these tests are authored, not executed."""
import sqlite3
import unittest
from unittest.mock import patch

from rc3.db import Rc3Database


class _Cursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class _Json1Connection:
    def execute(self, statement):
        if "json_each" in statement:
            return _Cursor((1, 1, 1))
        raise AssertionError("unexpected feature probe")


class _NoJson1Connection:
    def execute(self, statement):
        raise sqlite3.OperationalError("no such function: json_valid")


class SqliteRuntimeRequirementsTests(unittest.TestCase):
    def test_rejects_sqlite_without_trusted_schema_support(self):
        with patch("rc3.db.sqlite3.sqlite_version_info", (3, 30, 1)):
            with self.assertRaisesRegex(RuntimeError, "3.31.0 or newer"):
                Rc3Database._validate_runtime(_Json1Connection())

    def test_rejects_sqlite_without_required_json1_functions(self):
        with patch("rc3.db.sqlite3.sqlite_version_info", (3, 45, 0)):
            with self.assertRaisesRegex(RuntimeError, "JSON1 support"):
                Rc3Database._validate_runtime(_NoJson1Connection())

    def test_accepts_sqlite_when_security_and_json_features_are_available(self):
        with patch("rc3.db.sqlite3.sqlite_version_info", (3, 45, 0)):
            Rc3Database._validate_runtime(_Json1Connection())


if __name__ == "__main__":
    unittest.main()
