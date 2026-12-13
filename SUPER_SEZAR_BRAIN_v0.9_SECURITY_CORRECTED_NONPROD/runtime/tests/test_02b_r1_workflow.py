"""Evidence checks through the transactional workflow API on real SQLite databases."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import TestCase

import test_02b_workflow_eligibility as fixtures
from rc3.independent.audit_integrity import checkpoint
from rc3.independent.store import Brain
from rc3.independent.workflow import DecisionWorkflow


class WorkflowReconciliation(TestCase):
    principals = fixtures.WorkflowEligibility.principals
    setUp = fixtures.WorkflowEligibility.setUp
    ingest = fixtures.WorkflowEligibility.ingest
    draft = fixtures.WorkflowEligibility.draft
    state = fixtures.WorkflowEligibility.state

    def prepare(self, key, evidence, target):
        if target == "draft":
            return
        self.draft(self.workflow, key, evidence)
        for revision, action, actor in ((1, "evaluate", "op"), (2, "recommend", "op"),
                                        (3, "approve", "rev")):
            if action == target:
                break
            self.workflow.apply(actor, f"{key}-{action}", key, revision, action)

    def invoke(self, key, evidence, action):
        revisions = {"draft": 0, "evaluate": 1, "recommend": 2, "approve": 3, "record_execution": 4}
        payload = {"draft": {"evidence_id": evidence, "kind": "inventory"},
                   "record_execution": {"execution_ref": "receipt"}}.get(action)
        actor = "rev" if action == "approve" else "op"
        return self.workflow.apply(actor, f"{key}-{action}", key, revisions[action], action, payload)

    def check_conflict(self, action):
        target = self.ingest("2")["id"]
        valid = self.ingest("4", "UNRELATED")["id"]
        self.prepare("blocked", target, action)
        self.prepare("valid", valid, action)
        self.ingest("3", source="challenger")
        before = self.state(), checkpoint(self.brain, "aud")
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
                self.invoke("blocked", target, action)
            self.assertEqual((self.state(), checkpoint(self.brain, "aud")), before)
        receipt = self.invoke("valid", valid, action)
        self.assertGreater(receipt["revision"], 0)
        committed = self.state(), checkpoint(self.brain, "aud")
        self.assertEqual(self.invoke("valid", valid, action), receipt)
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), committed)

    def test_conflict_draft(self):
        self.check_conflict("draft")

    def test_conflict_evaluate(self):
        self.check_conflict("evaluate")

    def test_conflict_recommend(self):
        self.check_conflict("recommend")

    def test_conflict_approve(self):
        self.check_conflict("approve")

    def test_conflict_record_execution(self):
        self.check_conflict("record_execution")

    def parallel_draft(self, evidence, stop_sql, while_paused):
        reached, resume = Event(), Event()
        captured = []

        def work():
            brain = Brain(self.directory, self.principals, company="ACME")
            connection = brain.db.connection
            try:

                def trace(sql):
                    if not reached.is_set() and stop_sql(sql):
                        captured.append((id(connection), sql, connection.in_transaction))
                        reached.set()
                        resume.wait(10)

                connection.set_trace_callback(trace)
                return self.draft(DecisionWorkflow(brain), "race", evidence)
            finally:
                brain.db.close()

        with ThreadPoolExecutor() as pool:
            future = pool.submit(work)
            try:
                self.assertTrue(reached.wait(10))
                self.assertNotEqual(captured[0][0], id(self.brain.db.connection))
                while_paused(captured[0])
            finally:
                resume.set()
            return future.result(timeout=20)

    def test_change_commits_before_draft_transaction(self):
        evidence = self.ingest("2")["id"]
        after_change = []

        def change_at_begin(trace):
            self.assertFalse(trace[2])
            self.assertEqual(self.ingest("3", source="challenger")["status"], "INSUFFICIENT")
            after_change.append((self.state(), checkpoint(self.brain, "aud")))

        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            self.parallel_draft(evidence, lambda sql: sql == "BEGIN IMMEDIATE", change_at_begin)
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), after_change[0])
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            self.draft(self.workflow, "race", evidence)
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), after_change[0])
        self.assertEqual(self.draft(self.workflow, "unaffected", self.ingest("1", "P2")["id"])["state"], "DRAFT")

    def test_draft_commits_before_change_and_retry_replays(self):
        evidence = self.ingest("2")["id"]
        pending, finished, ready, start = Event(), Event(), Event(), Event()

        def change():
            brain = Brain(self.directory, self.principals, company="ACME")
            try:
                row = {"company": "ACME", "product": "P", "day": "2026-12-11", "on_hand": "3",
                       "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}
                brain.db.connection.set_trace_callback(
                    lambda sql: pending.set() if sql == "BEGIN IMMEDIATE" else None)
                ready.set()
                if not start.wait(10):
                    raise TimeoutError("publication did not reach commit")
                return brain.ingest("op", "inventory", "challenger", [row],
                                    {key: key for key in row}, "2026-12-12")
            finally:
                finished.set()
                brain.db.close()

        with ThreadPoolExecutor() as pool:
            competitor = pool.submit(change)
            self.assertTrue(ready.wait(10))

            def start_while_publication_holds_lock(trace):
                self.assertTrue(trace[2])
                start.set()
                self.assertTrue(pending.wait(10))
                self.assertFalse(finished.is_set())

            receipt = self.parallel_draft(evidence, lambda sql: sql == "COMMIT",
                                          start_while_publication_holds_lock)
            self.assertIn("conflict_id", competitor.result(timeout=20)["records"][0])

        before = self.state(), checkpoint(self.brain, "aud")
        self.assertEqual(self.draft(self.workflow, "race", evidence), receipt)
        with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
            self.draft(self.workflow, "new-request", evidence)
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), before)
        self.assertEqual(len(before[0]["decision_workflow_events"]), 1)

    def test_same_key_concurrent_requests_before_and_after_change(self):
        evidence = self.ingest("2")["id"]

        def concurrently():
            gate = Barrier(2)

            def invoke():
                brain = Brain(self.directory, self.principals, company="ACME")
                try:
                    gate.wait(10)
                    return self.draft(DecisionWorkflow(brain), "same-key", evidence)
                finally:
                    brain.db.close()

            with ThreadPoolExecutor(max_workers=2) as pool:
                requests = [pool.submit(invoke) for _ in range(2)]
                return [request.result(timeout=20) for request in requests]

        initial = concurrently()
        self.assertEqual(initial[0], initial[1])
        self.assertEqual(len(self.state()["decision_workflow_events"]), 1)
        self.assertIn("conflict_id", self.ingest("3", source="challenger"))
        before = self.state(), checkpoint(self.brain, "aud")
        self.assertEqual(concurrently(), initial)
        self.assertEqual((self.state(), checkpoint(self.brain, "aud")), before)
