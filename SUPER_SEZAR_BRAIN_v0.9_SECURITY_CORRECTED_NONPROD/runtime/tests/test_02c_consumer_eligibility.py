"""Direct tests for recommendation eligibility and separately stored instances."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.portfolio import Portfolio
from rc3.independent.reconciliation import Reconciliation
from rc3.independent.store import Brain


class EligibilityClosure(TestCase):
    principals = {"op": "operator", "rev": "reviewer", "aud": "auditor"}
    fields = {
        "inventory": {"product": "P", "on_hand": "2", "average_daily_demand": "1",
                      "demand_sd_daily": "0", "lead_time_days": "1"},
        "credit": {"customer": "C", "currency": "IQD", "balance": "100",
                   "overdue": "15", "credit_limit": "120"},
    }

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def open_brain(self, name):
        brain = Brain(self.root / name, self.principals, initialize=True, company=name)
        self.addCleanup(brain.db.close)
        return brain

    def submit(self, brain, kind, source, **changes):
        row = {"company": brain.company, "day": "2026-12-11", **self.fields[kind], **changes}
        return brain.ingest("op", kind, source, [row], {k: k for k in row}, "2026-12-12")["records"][0]

    def conflict(self, brain, kind):
        changes = {"on_hand": "3"} if kind == "inventory" else {"overdue": "21"}
        return self.submit(brain, kind, "challenger", **changes)["conflict_id"]

    def resolve(self, brain, key, action):
        service = Reconciliation(brain)
        service.transition("rev", key, "review", "review", "fixture", "fixture-ref", 0)
        params = {"effective_at": "2026-12-11T00:00:00Z"}
        if action == "supersede":
            params["selection"] = service.read("aud", key)["submissions"][0]["submission_id"]
        return service.transition("aud", key, "resolve", action, "fixture", "fixture-ref", 1, **params)

    @staticmethod
    def state(brain):
        return (list(map(tuple, brain.db.all("SELECT * FROM decisions ORDER BY id"))),
                checkpoint(brain, "aud"))

    def exercise(self, kind, action=None):
        brain = self.open_brain("ACME")
        original = self.submit(brain, kind, "original")["id"]
        prior = brain.recommend("op", original, kind)
        conflict = self.conflict(brain, kind)
        replacement = self.resolve(brain, conflict, action) if action else None
        reason = {None: "unresolved ingestion conflict", "withdraw": "WITHDRAWN",
                  "supersede": "SUPERSEDED"}[action]
        before = self.state(brain)
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, reason):
                brain.recommend("op", original, kind)
            self.assertEqual(self.state(brain), before)
        self.assertEqual(brain.replay("aud", prior["decision_id"]), prior["trace"])
        distinct = {"product": "OTHER"} if kind == "inventory" else {"customer": "OTHER"}
        unaffected = self.submit(brain, kind, "original", **distinct)["id"]
        self.assertTrue(brain.recommend("op", unaffected, kind)["decision_id"])
        if replacement and action == "supersede":
            new = brain.recommend("op", replacement["replacement_id"], kind)
            self.assertNotEqual(new["decision_id"], prior["decision_id"])

    def test_inventory_conflict(self):
        self.exercise("inventory")

    def test_inventory_withdrawal(self):
        self.exercise("inventory", "withdraw")

    def test_receivables_conflict(self):
        self.exercise("credit")

    def test_receivables_supersession(self):
        self.exercise("credit", "supersede")

    def test_two_local_store_boundaries(self):
        a, b = (self.open_brain(name) for name in ("APP-A", "APP-B"))

        def prepare(brain):
            key = self.submit(brain, "inventory", "original")["id"]
            decision = brain.recommend("op", key)
            conflict = self.conflict(brain, "inventory")
            result = self.resolve(brain, conflict, "supersede")
            return key, decision, conflict, result

        def concurrent(name):
            brain = Brain(self.root / name, self.principals, company=name)
            try:
                return prepare(brain)
            finally:
                brain.db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(concurrent, a.company)
            second = pool.submit(concurrent, b.company)
            data_a, data_b = first.result(timeout=20), second.result(timeout=20)

        for local, own, foreign in ((a, data_a, data_b), (b, data_b, data_a)):
            service = Reconciliation(local)
            before = self.state(local)
            with self.assertRaisesRegex(ValueError, "validated"):
                local.recommend("op", foreign[3]["replacement_id"])
            with self.assertRaisesRegex(ValueError, "unknown conflict"):
                service.read("aud", foreign[2])
            with self.assertRaisesRegex(ValueError, "unknown impact"):
                service.impacts("aud", foreign[3]["correction_id"])
            self.assertEqual(self.state(local), before)
            self.assertEqual(local.replay("aud", own[1]["decision_id"]), own[1]["trace"])
            self.assertTrue(local.recommend("op", own[3]["replacement_id"])["decision_id"])
            self.assertNotEqual(checkpoint(local, "aud"), before[1])

    @staticmethod
    def portfolio(brain, evidence):
        return Portfolio(brain).evaluate("op", brain.company, "week", "IQD", {"hours": "1"}, {
            "candidate": {"value": "2", "attention": "1", "resources": {"hours": "1"},
                          "requires": [], "evidence_ids": [evidence]}}, [])

    def test_portfolio_publication_races_conflict(self):
        brain = self.open_brain("ACME")
        original = self.submit(brain, "inventory", "original")["id"]
        ready, publish_commit, change_begin, change_finished = (Event() for _ in range(4))

        def change():
            writer = Brain(self.root / "ACME", self.principals, company="ACME")
            try:
                writer.db.connection.set_trace_callback(
                    lambda sql: change_begin.set() if sql == "BEGIN IMMEDIATE" else None)
                ready.set()
                if not publish_commit.wait(5):
                    raise TimeoutError("publisher did not reach commit")
                return self.conflict(writer, "inventory")
            finally:
                change_finished.set()
                writer.db.close()

        ordering = []

        def trace(sql):
            if sql == "COMMIT":
                publish_commit.set()
                ordering.append((change_begin.wait(5), change_finished.is_set()))

        with ThreadPoolExecutor() as pool:
            future = pool.submit(change)
            self.assertTrue(ready.wait(5))
            brain.db.connection.set_trace_callback(trace)
            try:
                prior = self.portfolio(brain, original)
            finally:
                brain.db.connection.set_trace_callback(None)
                publish_commit.set()
            self.assertTrue(future.result(timeout=10))

        self.assertEqual(ordering, [(True, False)])
        after_change = (list(map(tuple, brain.db.all("SELECT * FROM intelligence_snapshots ORDER BY id"))),
                        checkpoint(brain, "aud"))
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "unresolved ingestion conflict"):
                self.portfolio(brain, original)
        self.assertEqual(Portfolio(brain).read("aud", prior["version"]), prior)
        self.assertEqual((list(map(tuple, brain.db.all("SELECT * FROM intelligence_snapshots ORDER BY id"))),
                          checkpoint(brain, "aud")), after_change)
        unaffected = self.submit(brain, "inventory", "original", product="OTHER")["id"]
        first = self.portfolio(brain, unaffected)
        audit = checkpoint(brain, "aud")
        self.assertEqual(self.portfolio(brain, unaffected), first)
        self.assertEqual(checkpoint(brain, "aud"), audit)
