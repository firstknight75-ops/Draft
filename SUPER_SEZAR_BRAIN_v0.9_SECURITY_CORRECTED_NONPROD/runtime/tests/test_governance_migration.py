"""Regression tests for the D13 authorization-event migration namespace."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from rc3.independent.governance import Governance
from rc3.independent.store import Brain, SCHEMA
from rc3.independent import audit_integrity

PRINCIPALS = {
    "operator": "operator",
    "reviewer": "reviewer",
    "auditor": "auditor",
}


def create_schema_14(directory):
    """Build a real v14 database by applying the published migrations in order."""
    path = Path(directory) / "brain.sqlite"
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        for version in range(14):
            migration = SCHEMA if version == 0 else SCHEMA.with_name(f"schema_v{version + 1}.sql")
            Brain._apply_schema(connection, migration)
            if version == 8:
                audit_integrity.initialize(connection)
        connection.execute(
            "INSERT INTO governance_events(id,company,issue_id,actor,action,expected_revision,"
            "predecessor_id,digest,payload,state,attempts,result,reason) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("legacy-workflow-event", "ACME", "ISSUE-1", "operator", "review",
             1, None, "legacy-digest", "{}", "QUEUED", 0, None, None),
        )
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    os.chmod(path, 0o600)
    return path


class GovernanceMigrationNamespaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        os.chmod(self.temp.name, 0o700)
        self.directory = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def test_fresh_public_initialization_reaches_schema_21_and_keeps_legacy_table(self):
        brain = Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        try:
            self.assertEqual(brain.db.one("PRAGMA user_version")[0], 21)
            legacy = {row["name"] for row in brain.db.all("PRAGMA table_info(governance_events)")}
            authorization = {
                row["name"] for row in brain.db.all("PRAGMA table_info(governance_authorization_events)")
            }
            self.assertTrue({"issue_id", "action", "payload"} <= legacy)
            self.assertTrue({"entity_type", "event_hash", "previous_hash"} <= authorization)
            interest = {row["name"] for row in brain.db.all(
                "PRAGMA table_info(decision_interest_declarations)"
            )}
            self.assertTrue({"decision_id", "decision_checksum", "principal", "declaration",
                             "interest_type", "evidence_ids", "revision"} <= interest)
            triggers = {row["name"] for row in brain.db.all(
                "SELECT name FROM sqlite_master WHERE type='trigger' "
                "AND tbl_name='decision_interest_declarations'"
            )}
            self.assertIn("decision_interest_no_update", triggers)
            self.assertIn("decision_interest_no_delete", triggers)
        finally:
            brain.db.close()

    def test_migration_15_creates_authorization_table_indexes_and_triggers_once(self):
        brain = Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        try:
            self.assertEqual(brain.db.one(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                "AND name='governance_authorization_events'"
            )[0], 1)
            indexes = {row["name"] for row in brain.db.all(
                "SELECT name FROM sqlite_master WHERE type='index' "
                "AND tbl_name='governance_authorization_events'"
            )}
            triggers = {row["name"] for row in brain.db.all(
                "SELECT name FROM sqlite_master WHERE type='trigger' "
                "AND tbl_name='governance_authorization_events'"
            )}
            self.assertIn("governance_event_entity", indexes)
            self.assertIn("governance_authorization_events_no_update", triggers)
            self.assertIn("governance_authorization_events_no_delete", triggers)
        finally:
            brain.db.close()

    def test_reopening_does_not_reapply_migration_or_duplicate_authorization_history(self):
        brain = Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        try:
            governance = Governance(brain)
            governance.record_denial("operator", "ingest", {"company": "ACME"}, "PermissionError")
            before = brain.db.one(
                "SELECT COUNT(*) FROM governance_authorization_events"
            )[0]
        finally:
            brain.db.close()
        reopened = Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        try:
            self.assertEqual(reopened.db.one("PRAGMA user_version")[0], 21)
            self.assertEqual(reopened.db.one(
                "SELECT COUNT(*) FROM governance_authorization_events"
            )[0], before)
            self.assertTrue(Governance(reopened).verify_audit()["verified"])
        finally:
            reopened.db.close()

    def test_schema_14_upgrade_preserves_existing_workflow_governance_records(self):
        create_schema_14(self.directory)
        brain = Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        try:
            self.assertEqual(brain.db.one("PRAGMA user_version")[0], 21)
            row = brain.db.one(
                "SELECT id,company,issue_id,action,state FROM governance_events "
                "WHERE id='legacy-workflow-event'"
            )
            self.assertIsNotNone(row)
            self.assertEqual(tuple(row), (
                "legacy-workflow-event", "ACME", "ISSUE-1", "review", "QUEUED"
            ))
            self.assertEqual(brain.db.one(
                "SELECT COUNT(*) FROM governance_authorization_events"
            )[0], 0)
        finally:
            brain.db.close()

    def test_failed_migration_rolls_back_all_schema_15_objects_atomically(self):
        path = create_schema_14(self.directory)
        connection = sqlite3.connect(path)
        try:
            connection.execute(
                "CREATE TABLE governance_authorization_events (sentinel TEXT NOT NULL)"
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(sqlite3.OperationalError):
            Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        check = sqlite3.connect(path)
        try:
            self.assertEqual(check.execute("PRAGMA user_version").fetchone()[0], 14)
            names = {row[0] for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            self.assertNotIn("governance_policies", names)
            self.assertIn("governance_authorization_events", names)
            self.assertEqual(check.execute(
                "SELECT COUNT(*) FROM governance_events WHERE id='legacy-workflow-event'"
            ).fetchone()[0], 1)
        finally:
            check.close()

    def test_partial_conflicting_database_fails_closed_without_rewriting_existing_table(self):
        path = create_schema_14(self.directory)
        connection = sqlite3.connect(path)
        try:
            connection.execute(
                "CREATE TABLE governance_authorization_events (sentinel TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO governance_authorization_events VALUES ('preserve-me')"
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(sqlite3.OperationalError):
            Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        check = sqlite3.connect(path)
        try:
            self.assertEqual(check.execute("PRAGMA user_version").fetchone()[0], 14)
            self.assertEqual(check.execute(
                "SELECT sentinel FROM governance_authorization_events"
            ).fetchone()[0], "preserve-me")
        finally:
            check.close()

    def test_governance_audit_operations_work_after_fresh_initialization(self):
        brain = Brain(self.directory, PRINCIPALS, initialize=True, company="ACME")
        try:
            governance = Governance(brain)
            governance.record_denial("operator", "ingest", {"company": "ACME"}, "PermissionError")
            self.assertEqual(brain.db.one(
                "SELECT COUNT(*) FROM governance_authorization_events "
                "WHERE entity_type='AUTHORIZATION' AND state='DENIED'"
            )[0], 1)
            self.assertTrue(governance.verify_audit()["verified"])
            self.assertEqual(brain.db.one("PRAGMA user_version")[0], 21)
        finally:
            brain.db.close()


if __name__ == "__main__":
    unittest.main()
