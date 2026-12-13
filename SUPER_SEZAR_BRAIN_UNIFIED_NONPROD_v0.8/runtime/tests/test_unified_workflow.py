from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from rc3.independent.operations import Cases
from rc3.independent.store import Brain
from rc3.independent.workflow import DecisionWorkflow


class UnifiedWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.brain = Brain(Path(temporary.name), {"owner": "operator", "other": "operator",
                         "review": "reviewer", "audit": "auditor"}, initialize=True, company="A")
        self.addCleanup(self.brain.db.close)
        self.workflow = DecisionWorkflow(self.brain)
        self.evidence = self.ingest("inventory", {
            "company": "A", "product": "P", "day": "2026-12-01", "on_hand": "12",
            "average_daily_demand": "5", "demand_sd_daily": "1", "lead_time_days": "3",
        })

    def ingest(self, kind, data):
        return self.brain.ingest("owner", kind, "fixture", [data], {key: key for key in data},
                                 "2026-12-12")["records"][0]["id"]

    def send(self, action, revision, actor="owner", name="D", payload=None):
        return self.workflow.apply(actor, f"{name}-{action}", name, revision, action, payload)

    def recommend(self, name="D"):
        self.send("draft", 0, name=name, payload={"evidence_id": self.evidence, "kind": "inventory"})
        self.send("evaluate", 1, name=name)
        return self.send("recommend", 2, name=name)

    def test_full_cycle_with_reviewed_case_and_replay(self):
        rec = self.recommend()
        with self.assertRaises(ValueError):
            self.send("record_execution", 3, payload={"execution_ref": "ERP-REF-1"})
        self.send("approve", 3, "review")
        cases = Cases(self.brain)
        case = cases.create("owner", rec["decision_id"], "owner", "operations",
                            "2026-12-11", "MINIMUM", "10")["case_id"]
        cases.change("review", case, "approve")
        payload = {"execution_ref": "ERP-REF-1"}
        execution = self.send("record_execution", 4, payload=payload)
        self.assertEqual(execution, self.send("record_execution", 4, payload=payload))
        with self.assertRaises(ValueError):
            self.send("evaluate_outcome", 5, "review", payload={"case_id": case})
        outcome = self.ingest("outcome", {"company": "A", "product": "P", "day": "2026-12-10",
                                          "expected": "10", "actual": "12"})
        cases.change("owner", case, "measure", outcome)
        cases.change("review", case, "close")
        result = self.send("evaluate_outcome", 5, "review", payload={"case_id": case})
        self.assertEqual((result["state"], result["revision"]), ("OUTCOME_EVALUATED", 6))
        self.assertEqual(self.brain.replay("audit", rec["decision_id"])["recommended"], "REPLENISH")
        self.assertEqual(self.brain.db.one("SELECT count(*) FROM decision_workflow_events")[0], 6)

    def test_rejection_and_supersession_prevent_execution(self):
        self.recommend("R")
        self.assertEqual(self.send("reject", 3, "review", "R")["state"], "REJECTED")
        self.recommend("D")
        self.send("approve", 3, "review")
        self.recommend("E")
        self.send("approve", 3, "review", "E")
        self.assertEqual(self.send("supersede", 4, "review", payload={"replacement_id": "E"})["state"],
                         "SUPERSEDED")
        with self.assertRaises(ValueError):
            self.send("record_execution", 5, payload={"execution_ref": "ERP-REF-1"})

    def test_competing_writes_and_owner_enforcement(self):
        self.recommend()
        with self.assertRaises(PermissionError):
            self.send("approve", 3, "owner")

        def compete(action):
            try:
                return self.send(action, 3, "review")["state"]
            except ValueError:
                return "STALE"
            finally:
                self.brain.db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(compete, ["approve", "reject"]))
        self.assertEqual(outcomes.count("STALE"), 1)
        self.assertIn(next(x for x in outcomes if x != "STALE"), {"APPROVED", "REJECTED"})
