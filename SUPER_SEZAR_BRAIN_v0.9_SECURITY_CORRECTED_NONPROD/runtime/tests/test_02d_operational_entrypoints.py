"""Verify actual SQLite writer ordering and recommendation retry semantics."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import TestCase

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.intelligence import Intelligence
from rc3.independent.store import Brain
import test_02b_planning_eligibility as planning


class OperationalEntryPoints(TestCase):
    principals = planning.PlanningEligibility.principals
    setUp = planning.PlanningEligibility.setUp
    ingest = planning.PlanningEligibility.ingest
    snapshots = planning.PlanningEligibility.snapshots
    portfolio = staticmethod(planning.PlanningEligibility.portfolio)
    scheduling = staticmethod(planning.PlanningEligibility.scheduling)

    def race_conflict_first(self, invoke):
        original = self.ingest("2", "original")["id"]
        unaffected = self.ingest("2", "original", "OTHER")["id"]
        previous = invoke(self.brain, original)
        before = self.snapshots()
        at_commit, publisher_begin = Event(), Event()
        ordering = []

        def conflict():
            brain = Brain(self.directory, self.principals, company="ACME")
            conn = brain.db.connection
            try:
                def trace(sql):
                    if sql == "COMMIT":
                        at_commit.set()
                        ordering.append(("writer-holds-transaction", conn.in_transaction,
                                         publisher_begin.wait(10)))
                conn.set_trace_callback(trace)
                return brain.ingest("op", "demand_actual", "challenger", [
                    {"company": "ACME", "product": "P", "day": "2026-12-11", "units": "3"}],
                    {k: k for k in ("company", "product", "day", "units")}, "2026-12-12")
            finally:
                brain.db.close()

        conn = self.brain.db.connection
        with ThreadPoolExecutor() as pool:
            change = pool.submit(conflict)
            self.assertTrue(at_commit.wait(10))
            conn.set_trace_callback(lambda sql: publisher_begin.set() if sql == "BEGIN IMMEDIATE" else None)
            try:
                with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
                    invoke(self.brain, original)
            finally:
                publisher_begin.set()
                conn.set_trace_callback(None)
            admitted = change.result(timeout=10)["records"][0]
            self.assertIn("conflict_id", admitted)
        self.assertEqual(ordering, [("writer-holds-transaction", True, True)])
        after_conflict = self.snapshots()
        self.assertEqual([row for row in after_conflict if row[2] != "data_conflict/v1"], before)
        self.assertEqual([row[0] for row in after_conflict if row[2] == "data_conflict/v1"],
                         [admitted["conflict_snapshot_id"]])
        self.assertEqual(Intelligence(self.brain).read("aud", previous["version"]), previous)
        audit = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            invoke(self.brain, original)
        self.assertEqual((self.snapshots(), checkpoint(self.brain, "aud")), (after_conflict, audit))
        accepted = invoke(self.brain, unaffected)
        current = self.snapshots(), checkpoint(self.brain, "aud")
        self.assertEqual(invoke(self.brain, unaffected), accepted)
        self.assertEqual((self.snapshots(), checkpoint(self.brain, "aud")), current)

    def test_portfolio_conflict_commits_first(self):
        self.race_conflict_first(self.portfolio)

    def test_scheduling_conflict_commits_first(self):
        self.race_conflict_first(self.scheduling)

    def test_recommend_successful_retry_creates_distinct_audited_decisions(self):
        row = {"company": "ACME", "product": "P", "day": "2026-12-11", "on_hand": "2",
               "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}
        evidence = self.brain.ingest("op", "inventory", "fixture", [row],
                                     {k: k for k in row}, "2026-12-12")["records"][0]["id"]
        first = self.brain.recommend("op", evidence)
        second = self.brain.recommend("op", evidence)
        self.assertNotEqual(first["decision_id"], second["decision_id"])
        self.assertEqual(first["trace"], second["trace"])
        for result in (first, second):
            key = result["decision_id"]
            self.assertEqual(self.brain.replay("aud", key), result["trace"])
            audit = self.brain.db.all("SELECT action FROM journal WHERE reference=?", (key,))
            self.assertEqual([row["action"] for row in audit], ["recommend"])
        checkpoint(self.brain, "aud")

    def test_scheduling_commits_before_conflict(self):
        original = self.ingest("2", "original")["id"]
        ready, at_publish_commit, competitor_begin, competitor_done = (Event() for _ in range(4))

        def conflict():
            brain = Brain(self.directory, self.principals, company="ACME")
            conn = brain.db.connection
            try:
                conn.set_trace_callback(
                    lambda sql: competitor_begin.set() if sql == "BEGIN IMMEDIATE" else None)
                ready.set()
                if not at_publish_commit.wait(10):
                    raise TimeoutError("schedule did not reach commit")
                return brain.ingest("op", "demand_actual", "challenger", [
                    {"company": "ACME", "product": "P", "day": "2026-12-11", "units": "3"}],
                    {k: k for k in ("company", "product", "day", "units")}, "2026-12-12")
            finally:
                competitor_done.set()
                brain.db.close()

        ordering = []
        conn = self.brain.db.connection

        def trace(sql):
            if sql == "COMMIT":
                at_publish_commit.set()
                ordering.append((conn.in_transaction, competitor_begin.wait(10), competitor_done.is_set()))

        with ThreadPoolExecutor() as pool:
            change = pool.submit(conflict)
            self.assertTrue(ready.wait(10))
            conn.set_trace_callback(trace)
            try:
                publication = self.scheduling(self.brain, original)
            finally:
                at_publish_commit.set()
                conn.set_trace_callback(None)
            self.assertIn("conflict_id", change.result(timeout=10)["records"][0])
        self.assertEqual(ordering, [(True, True, False)])
        before = self.snapshots(), checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            self.scheduling(self.brain, original)
        self.assertEqual(Intelligence(self.brain).read("aud", publication["version"]), publication)
        self.assertEqual((self.snapshots(), checkpoint(self.brain, "aud")), before)
