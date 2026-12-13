"""Behavioral evidence receipts at the two planning entry points."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.data import TYPES
from rc3.independent.portfolio import Portfolio
from rc3.independent.reconciliation import Reconciliation
from rc3.independent.scheduling import Scheduling
from rc3.independent.store import Brain


class PlanningEligibility(TestCase):
    principals = {"op": "operator", "rev": "reviewer", "aud": "auditor"}

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.brain = Brain(self.directory, self.principals, initialize=True, company="ACME")
        self.addCleanup(self.brain.db.close)

    @staticmethod
    def portfolio(brain, key):
        return Portfolio(brain).evaluate("op", "ACME", "week", "IQD", {"hours": "1"}, {
            "initiative": {"value": "2", "attention": "1", "resources": {"hours": "1"},
                           "requires": [], "evidence_ids": [key]}}, [])

    @staticmethod
    def scheduling(brain, key):
        return Scheduling(brain).evaluate("op", "ACME", ["week"], {"week": {"hours": "1"}}, {
            "initiative": {"value": "2", "priority": 1, "earliest": "week", "latest": "week",
                           "duration": 1, "resources": {"hours": "1"}, "requires": [],
                           "conflicts": [], "evidence_ids": [key]}})

    def ingest(self, units, source, product="P"):
        fields = {field: field for field in TYPES["demand_actual"]}
        return self.brain.ingest("op", "demand_actual", source,
                                 [{"company": "ACME", "product": product,
                                   "day": "2026-12-11", "units": units}],
                                 fields, "2026-12-12")["records"][0]

    def snapshots(self):
        with self.brain.db.transaction() as conn:
            return [tuple(row) for row in conn.execute("SELECT * FROM intelligence_snapshots ORDER BY id")]

    def exercise(self, invoke, disposition):
        original = self.ingest("2", "original")["id"]
        unrelated = self.ingest("4", "original", "UNRELATED")["id"]
        historical = invoke(self.brain, original)
        conflict = self.ingest("3", "challenger")["conflict_id"]
        replacement = None
        expected = "unresolved ingestion conflict"
        if disposition:
            govern = Reconciliation(self.brain)
            govern.transition("rev", conflict, "review", "review", "fixture", "fixture-review", 0)
            kwargs = {"effective_at": "2026-12-11T00:00:00Z"}
            if disposition == "supersede":
                kwargs["selection"] = govern.read("aud", conflict)["submissions"][0]["submission_id"]
            result = govern.transition("aud", conflict, "correct", disposition, "fixture",
                                       "fixture-decision", 1, **kwargs)
            replacement = result["replacement_id"]
            expected = {"withdraw": "WITHDRAWN", "supersede": "SUPERSEDED"}[disposition]

        before = self.snapshots()
        audit = checkpoint(self.brain, "aud")
        gate = Barrier(2)

        def attempt():
            brain = Brain(self.directory, self.principals, company="ACME")
            try:
                gate.wait(timeout=10)
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, expected):
                        invoke(brain, original)
            finally:
                brain.db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt) for _ in range(2)]
            for future in futures:
                future.result(timeout=20)

        self.assertEqual(self.snapshots(), before)
        self.assertEqual(checkpoint(self.brain, "aud"), audit)
        self.assertEqual(Portfolio(self.brain).read("aud", historical["version"]), historical)
        valid = invoke(self.brain, unrelated)
        self.assertNotEqual(historical["version"], valid["version"])
        after = self.snapshots(), checkpoint(self.brain, "aud")
        self.assertEqual(invoke(self.brain, unrelated), valid)
        self.assertEqual((self.snapshots(), checkpoint(self.brain, "aud")), after)
        if replacement:
            self.assertNotEqual(invoke(self.brain, replacement)["version"], historical["version"])

    def test_portfolio_conflict(self):
        self.exercise(self.portfolio, None)

    def test_portfolio_withdrawal(self):
        self.exercise(self.portfolio, "withdraw")

    def test_portfolio_supersession(self):
        self.exercise(self.portfolio, "supersede")

    def test_scheduling_conflict(self):
        self.exercise(self.scheduling, None)

    def test_scheduling_withdrawal(self):
        self.exercise(self.scheduling, "withdraw")

    def test_scheduling_supersession(self):
        self.exercise(self.scheduling, "supersede")
