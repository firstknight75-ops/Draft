"""Operational approval concurrency, journal rollback and durable event replay."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from threading import Event
from unittest import TestCase

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.store import Brain
from rc3.independent.workflow import DecisionWorkflow
import test_02b_workflow_eligibility as fixture


class ApprovalTransactions(TestCase):
    principals = fixture.WorkflowEligibility.principals
    setUp = fixture.WorkflowEligibility.setUp
    ingest = fixture.WorkflowEligibility.ingest
    draft = fixture.WorkflowEligibility.draft
    state = fixture.WorkflowEligibility.state

    def prepare(self):
        evidence = self.ingest("2")["id"]
        self.draft(self.workflow, "case", evidence)
        self.workflow.apply("op", "evaluate", "case", 1, "evaluate")
        self.workflow.apply("op", "recommend", "case", 2, "recommend")

    @staticmethod
    def approve(brain, event="approve"):
        return DecisionWorkflow(brain).apply("rev", event, "case", 3, "approve")

    def test_audit_insert_failure_rolls_back_and_retry_survives_reopen(self):
        self.prepare()
        before = self.state(), checkpoint(self.brain, "aud")
        conn = self.brain.db.connection
        conn.execute("""CREATE TEMP TRIGGER fail_approval BEFORE INSERT ON journal
                        WHEN NEW.action = 'workflow_approve'
                        BEGIN SELECT RAISE(ABORT, 'fixture journal failure'); END""")
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture journal failure"):
                self.approve(self.brain)
        finally:
            conn.execute("DROP TRIGGER fail_approval")
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), before)
        self.approve(self.brain)  # Simulate a caller discarding the successful response.
        after = self.state(), checkpoint(self.brain, "aud")
        self.brain.db.close()
        reopened = Brain(self.directory, self.principals, company="ACME")
        self.addCleanup(reopened.db.close)
        receipt = self.approve(reopened)
        self.assertEqual(receipt["state"], "APPROVED")
        self.assertEqual((self.state(), checkpoint(reopened, "aud")), after)
        with self.assertRaisesRegex(ValueError, "identifier already used"):
            DecisionWorkflow(reopened).apply("rev", "approve", "case", 3, "reject")
        self.assertEqual((self.state(), checkpoint(reopened, "aud")), after)
        self.assertEqual(reopened.db.one("SELECT COUNT(*) FROM journal WHERE action='workflow_approve'")[0], 1)

    def exercise_race(self, conflict_first):
        self.prepare()
        state_before = self.state()
        holding, contender, ready = Event(), Event(), Event()
        ordering = []

        def submit(brain):
            row = {"company": "ACME", "product": "P", "day": "2026-12-11", "on_hand": "3",
                   "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}
            return brain.ingest("op", "inventory", "challenger", [row],
                                {key: key for key in row}, "2026-12-12")["records"][0]

        def hook(connection, sql, is_holder):
            if is_holder and sql == "COMMIT":
                holding.set()
                ordering.append((connection.in_transaction, contender.wait(10)))
            if not is_holder and sql == "BEGIN IMMEDIATE":
                contender.set()

        def worker():
            brain = Brain(self.directory, self.principals, company="ACME")
            conn = brain.db.connection
            try:
                conn.set_trace_callback(lambda sql: hook(conn, sql, conflict_first))
                ready.set()
                if not conflict_first and not holding.wait(10):
                    raise TimeoutError("approval did not reach commit")
                return submit(brain)
            finally:
                brain.db.close()

        conn = self.brain.db.connection
        with ThreadPoolExecutor() as pool:
            change = pool.submit(worker)
            self.assertTrue(ready.wait(10))
            conn.set_trace_callback(lambda sql: hook(conn, sql, not conflict_first))
            try:
                if conflict_first:
                    self.assertTrue(holding.wait(10))
                    with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
                        self.approve(self.brain)
                else:
                    accepted = self.approve(self.brain)
                    self.assertEqual(accepted["state"], "APPROVED")
            finally:
                holding.set()
                contender.set()
                conn.set_trace_callback(None)
            self.assertIn("conflict_id", change.result(timeout=15))
        self.assertEqual(ordering, [(True, True)])
        audit = checkpoint(self.brain, "aud")
        if conflict_first:
            current = self.state()
            for table in ("decision_workflows", "decision_workflow_events", "decisions"):
                self.assertEqual(current[table], state_before[table])
            with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
                self.approve(self.brain)
        else:
            self.assertEqual(self.approve(self.brain), accepted)
            with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
                self.workflow.apply("op", "execute", "case", 4, "record_execution",
                                    {"execution_ref": "external"})
        self.assertEqual(checkpoint(self.brain, "aud"), audit)

    def test_approval_conflict_commits_first(self):
        self.exercise_race(True)

    def test_approval_output_commits_first(self):
        self.exercise_race(False)


    def test_file_outbox_rejects_request_ids_that_are_not_sha256_filenames(self):
        from rc3.independent.execution_adapter import FileOutbox

        outbox = FileOutbox(self.brain)
        for request_id in ("", "../escape", "../../outside", "a" * 63,
                           "g" * 64, "A" * 64, "/tmp/escape"):
            with self.subTest(request_id=request_id):
                with self.assertRaisesRegex(ValueError, "invalid execution request identifier"):
                    outbox.publish(request_id, {"contract": "ExecutionRequest/v1"})
