"""Exactly-once recommendation request receipts for caller-supplied keys."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from unittest import TestCase

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.store import Brain
from rc3.independent.__main__ import invoke
import test_02b_planning_eligibility as planning


class RecommendationIdempotency(TestCase):
    principals = planning.PlanningEligibility.principals
    setUp = planning.PlanningEligibility.setUp

    def inventory_evidence(self, product="P"):
        row = {
            "company": "ACME", "product": product, "day": "2026-12-11",
            "on_hand": "2", "average_daily_demand": "1",
            "demand_sd_daily": "0", "lead_time_days": "1",
        }
        result = self.brain.ingest(
            "op", "inventory", "idempotency-fixture", [row], {key: key for key in row}, "2026-12-12"
        )
        return result["records"][0]["id"]

    def counts(self):
        return (
            self.brain.db.one("SELECT count(*) FROM decisions")[0],
            self.brain.db.one("SELECT count(*) FROM recommendation_requests")[0],
            self.brain.db.one("SELECT count(*) FROM journal WHERE action='recommend'")[0],
        )

    def test_cli_recommendation_replays_with_idempotency_key(self):
        evidence = self.inventory_evidence()
        request = {"evidence_id": evidence, "idempotency_key": "cli-request-001"}
        first = invoke(self.brain, "op", "recommend", request)
        second = invoke(self.brain, "op", "recommend", request)
        self.assertEqual(second, first)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_same_key_replays_exact_decision_after_reopen(self):
        evidence = self.inventory_evidence()
        first = self.brain.recommend("op", evidence, idempotency_key="req-001")
        audit = checkpoint(self.brain, "aud")
        second = self.brain.recommend("op", evidence, idempotency_key="req-001")
        self.assertEqual(second, first)
        self.assertEqual(self.counts(), (1, 1, 1))
        self.assertEqual(checkpoint(self.brain, "aud"), audit)

        self.brain.db.close()
        self.brain = Brain(self.directory, self.principals, company="ACME")
        self.addCleanup(self.brain.db.close)
        third = self.brain.recommend("op", evidence, idempotency_key="req-001")
        self.assertEqual(third, first)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_same_key_with_different_request_is_rejected_without_writes(self):
        first_evidence = self.inventory_evidence("P")
        second_evidence = self.inventory_evidence("Q")
        self.brain.recommend("op", first_evidence, idempotency_key="req-002")
        before = self.counts()
        audit = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "idempotency key already used"):
            self.brain.recommend("op", second_evidence, idempotency_key="req-002")
        self.assertEqual(self.counts(), before)
        self.assertEqual(checkpoint(self.brain, "aud"), audit)

    def test_distinct_keys_create_distinct_decisions(self):
        evidence = self.inventory_evidence()
        first = self.brain.recommend("op", evidence, idempotency_key="req-A")
        second = self.brain.recommend("op", evidence, idempotency_key="req-B")
        self.assertNotEqual(first["decision_id"], second["decision_id"])
        self.assertEqual(self.counts(), (2, 2, 2))

    def test_concurrent_same_key_across_independent_brain_instances(self):
        evidence = self.inventory_evidence()

        def invoke():
            brain = Brain(self.directory, self.principals, company="ACME")
            try:
                return brain.recommend("op", evidence, idempotency_key="concurrent-req")
            finally:
                brain.db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(invoke)
            second = pool.submit(invoke)
            results = [first.result(timeout=20), second.result(timeout=20)]
        self.assertEqual(results[0], results[1])
        self.assertEqual(self.counts(), (1, 1, 1))
        checkpoint(self.brain, "aud")

    def test_receipt_insert_failure_rolls_back_decision_and_audit_then_retries(self):
        evidence = self.inventory_evidence()
        with self.brain.db.transaction() as connection:
            connection.execute(
                "CREATE TRIGGER fail_recommendation_request BEFORE INSERT ON recommendation_requests "
                "BEGIN SELECT RAISE(ABORT, 'simulated request receipt failure'); END"
            )
        before = self.counts()
        audit = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "simulated request receipt failure"):
            self.brain.recommend("op", evidence, idempotency_key="retry-req")
        self.assertEqual(self.counts(), before)
        self.assertEqual(checkpoint(self.brain, "aud"), audit)
        with self.brain.db.transaction() as connection:
            connection.execute("DROP TRIGGER fail_recommendation_request")
        result = self.brain.recommend("op", evidence, idempotency_key="retry-req")
        self.assertEqual(self.counts(), (1, 1, 1))
        self.assertEqual(self.brain.recommend("op", evidence, idempotency_key="retry-req"), result)


    def test_keyed_replay_is_stable_after_evidence_becomes_conflicted(self):
        evidence = self.inventory_evidence()
        first = self.brain.recommend("op", evidence, idempotency_key="conflict-replay")
        changed = {
            "company": "ACME", "product": "P", "day": "2026-12-11",
            "on_hand": "9", "average_daily_demand": "1",
            "demand_sd_daily": "0", "lead_time_days": "1",
        }
        self.brain.ingest(
            "op", "inventory", "conflicting-fixture", [changed],
            {key: key for key in changed}, "2026-12-12"
        )
        second = self.brain.recommend("op", evidence, idempotency_key="conflict-replay")
        self.assertEqual(second, first)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_invalid_idempotency_keys_are_rejected(self):
        evidence = self.inventory_evidence()
        for invalid in ("", "   ", "x" * 129, 7):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "idempotency_key"):
                    self.brain.recommend("op", evidence, idempotency_key=invalid)
        self.assertEqual(self.counts(), (0, 0, 0))


    def test_request_receipt_is_immutable(self):
        evidence = self.inventory_evidence()
        self.brain.recommend("op", evidence, idempotency_key="immutable-req")
        request_key = self.brain.db.one(
            "SELECT request_key FROM recommendation_requests"
        )["request_key"]
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable recommendation request receipt"):
            with self.brain.db.transaction() as connection:
                connection.execute(
                    "UPDATE recommendation_requests SET created_at=? WHERE request_key=?",
                    ("2099-01-01T00:00:00Z", request_key),
                )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable recommendation request receipt"):
            with self.brain.db.transaction() as connection:
                connection.execute(
                    "DELETE FROM recommendation_requests WHERE request_key=?", (request_key,)
                )
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_schema_seventeen_migrates_to_eighteen(self):
        evidence = self.inventory_evidence()
        self.assertTrue(evidence)
        with self.brain.db.transaction() as connection:
            connection.execute("DROP TABLE recommendation_requests")
            connection.execute("PRAGMA user_version=17")
        self.brain.db.close()
        self.brain = Brain(self.directory, self.principals, initialize=True, company="ACME")
        self.addCleanup(self.brain.db.close)
        self.assertEqual(self.brain.db.one("PRAGMA user_version")[0], 18)
        self.assertEqual(self.brain.db.one(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='recommendation_requests'"
        )[0], 1)

    def test_schema_seventeen_migration_preserves_and_replays_legacy_decision(self):
        evidence = self.inventory_evidence()
        legacy = self.brain.recommend("op", evidence)
        decision_id = legacy["decision_id"]
        saved = self.brain.db.one("SELECT trace, checksum FROM decisions WHERE id=?", (decision_id,))
        saved_journal = self.brain.db.one(
            "SELECT sequence, actor, action, reference, details, recorded_at "
            "FROM journal WHERE action='recommend' AND reference=?",
            (decision_id,),
        )
        audit_before = checkpoint(self.brain, "aud")

        database_path = self.brain.db.path
        self.brain.db.close()
        with sqlite3.connect(database_path) as connection:
            connection.execute("DROP TABLE recommendation_requests")
            connection.execute("PRAGMA user_version=17")

        self.brain = Brain(self.directory, self.principals, initialize=True, company="ACME")
        self.addCleanup(self.brain.db.close)
        self.assertEqual(self.brain.db.one("PRAGMA user_version")[0], 18)

        restored = self.brain.db.one(
            "SELECT trace, checksum FROM decisions WHERE id=?", (decision_id,)
        )
        restored_journal = self.brain.db.one(
            "SELECT sequence, actor, action, reference, details, recorded_at "
            "FROM journal WHERE action='recommend' AND reference=?",
            (decision_id,),
        )
        self.assertEqual(dict(restored), dict(saved))
        self.assertEqual(dict(restored_journal), dict(saved_journal))
        self.assertEqual(checkpoint(self.brain, "aud"), audit_before)

        replayed = self.brain.replay("aud", decision_id)
        self.assertEqual(replayed, legacy["trace"])
        self.assertEqual(self.brain.db.one("SELECT count(*) FROM decisions")[0], 1)
        self.assertEqual(self.brain.db.one(
            "SELECT count(*) FROM journal WHERE action='recommend'"
        )[0], 1)
        self.assertEqual(self.brain.db.one(
            "SELECT count(*) FROM recommendation_requests"
        )[0], 0)
