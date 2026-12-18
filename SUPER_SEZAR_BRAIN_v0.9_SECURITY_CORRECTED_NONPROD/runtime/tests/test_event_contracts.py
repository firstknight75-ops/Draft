from pathlib import Path
import tempfile
import unittest

from rc3.independent.event_contracts import EVENTS, validate_envelope
from rc3.independent.orchestration import WorkflowInbox
from rc3.independent.store import Brain


class TypedEventContractTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.brain = Brain(Path(temporary.name), {
            "operator": "operator", "reviewer": "reviewer", "auditor": "auditor"
        }, initialize=True, company="A")
        self.addCleanup(self.brain.db.close)
        self.inbox = WorkflowInbox(self.brain)

    def envelope(self, **changes):
        event = {
            "event_id": "forecast-event-1",
            "event_type": "ForecastRequested",
            "schema_version": 1,
            "company_id": "A",
            "actor_id": "operator",
            "idempotency_key": "forecast-request-1",
            "correlation_id": "forecast-correlation-1",
            "causation_id": None,
            "entity_type": "product",
            "entity_id": "P-1",
            "entity_revision": 3,
            "priority": 2,
            "occurred_at": "2026-12-13T10:00:00Z",
            "received_at": "2026-12-13T10:00:01Z",
            "payload": {"evidence_ids": ["e1", "e2"], "window": 2, "horizon": 7}
        }
        event.update(changes)
        return event

    def test_typed_envelope_rejects_invalid_time_identity_and_forecast_bounds(self):
        valid = self.envelope()
        self.assertEqual(validate_envelope(valid, "A", "operator", "operator"),
                         __import__("rc3.independent.data", fromlist=["fingerprint"]).fingerprint(valid))
        invalid_cases = [
            ({**valid, "received_at": "2026-12-13T09:59:59Z"}, "precedes"),
            ({**valid, "occurred_at": "2026-12-13T10:00:00"}, "timezone"),
            ({**valid, "causation_id": valid["event_id"]}, "cause itself"),
            ({**valid, "entity_id": None}, "entity type and identifier"),
            ({**valid, "payload": {**valid["payload"], "horizon": 0}}, "forecast request payload"),
        ]
        for event, message in invalid_cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    validate_envelope(event, "A", "operator", "operator")

    def _strategic_fixture(self):
        evidence = self.brain.ingest("operator", "demand_actual", "strategy-fixture", [{
            "company": "A", "product": "STRATEGY-P", "day": "2026-12-01", "units": "1"
        }], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"][0]["id"]
        strategy = {
            "sales": {"unit": "IQD", "horizon": "short", "direction": "maximize",
                      "reference": "100", "scale": "100", "weight": "0.4",
                      "priority": 1, "minimum": None, "maximum": None},
            "margin": {"unit": "percent", "horizon": "short", "direction": "maximize",
                       "reference": "10", "scale": "2", "weight": "0.3",
                       "priority": 1, "minimum": None, "maximum": None},
            "cash": {"unit": "IQD", "horizon": "short", "direction": "maximize",
                     "reference": "20", "scale": "20", "weight": "0.3",
                     "priority": 1, "minimum": None, "maximum": None}
        }
        constraints = [
            {"constraint_id": "MIN-MARGIN", "objective_id": "margin", "operator": ">=",
             "bound": "10", "unit": "percent", "horizon": "short",
             "source": "approved-finance-policy/v1", "mandatory": True},
            {"constraint_id": "MIN-CASH", "objective_id": "cash", "operator": ">=",
             "bound": "20", "unit": "IQD", "horizon": "short",
             "source": "approved-liquidity-policy/v1", "mandatory": True}
        ]
        alternatives = {
            "high-sales-noncompliant": {"effects": {"sales": "180", "margin": "8", "cash": "10"},
                                        "evidence_ids": [evidence], "assumptions": ["forecast case"]},
            "compliant": {"effects": {"sales": "120", "margin": "12", "cash": "25"},
                          "evidence_ids": [evidence], "assumptions": ["forecast case"]}
        }
        return evidence, strategy, constraints, alternatives

    def test_strategic_alignment_links_department_objectives_to_enterprise_parent(self):
        from rc3.independent.intelligence import Intelligence
        evidence, _, _, _ = self._strategic_fixture()
        strategy = {
            "enterprise_sales": {"unit": "IQD", "horizon": "short", "direction": "maximize",
                                 "reference": "100", "scale": "100", "weight": "0.3",
                                 "priority": 1, "minimum": None, "maximum": None,
                                 "scope": "ENTERPRISE"},
            "enterprise_margin": {"unit": "percent", "horizon": "short", "direction": "maximize",
                                  "reference": "10", "scale": "2", "weight": "0.4",
                                  "priority": 1, "minimum": None, "maximum": None,
                                  "scope": "ENTERPRISE"},
            "sales_department_margin": {"unit": "percent", "horizon": "short", "direction": "maximize",
                                         "reference": "12", "scale": "2", "weight": "0.3",
                                         "priority": 1, "minimum": None, "maximum": None,
                                         "scope": "DEPARTMENT", "department": "sales",
                                         "parent_objective": "enterprise_sales", "alignment": "COMPETES"}
        }
        alternatives = {
            "balanced": {"effects": {"enterprise_sales": "110", "enterprise_margin": "12",
                                     "sales_department_margin": "11"},
                         "evidence_ids": [evidence], "assumptions": ["department plan"]},
            "margin-first": {"effects": {"enterprise_sales": "105", "enterprise_margin": "14",
                                         "sales_department_margin": "13"},
                             "evidence_ids": [evidence], "assumptions": ["department plan"]}
        }
        engine = Intelligence(self.brain)
        approval = engine.approve_policy("reviewer", "A", "strategic_alignment",
                                         {"strategy": strategy, "constraints": []},
                                         "OWNER-APPROVAL-DEPARTMENT-OBJECTIVES")
        result = engine.evaluate("operator", "A", strategy, alternatives, [],
                                 policy_version=approval["policy_version"])
        relationship = next(item for item in result["result"]["objective_relationships"]
                            if item["objective_id"] == "sales_department_margin")
        self.assertEqual(relationship["scope"], "DEPARTMENT")
        self.assertEqual(relationship["department"], "sales")
        self.assertEqual(relationship["parent_objective"], "enterprise_sales")
        self.assertEqual(relationship["alignment"], "COMPETES")

    def test_strategic_alignment_applies_hard_margin_and_liquidity_constraints(self):
        from rc3.independent.intelligence import Intelligence
        _, strategy, constraints, alternatives = self._strategic_fixture()
        from rc3.independent.__main__ import invoke
        approved = invoke(self.brain, "reviewer", "policy_approve", {
            "company": "A", "kind": "strategic_alignment",
            "definition": {"strategy": strategy, "constraints": constraints},
            "approval_reference": "OWNER-APPROVAL-STRATEGY-7"}, _governed=True)
        result = Intelligence(self.brain).evaluate(
            "operator", "A", strategy, alternatives, constraints,
            policy_version=approved["policy_version"], context_version="context/42")
        self.assertEqual(result["result"]["ranking"], ["compliant"])
        rejected = next(x for x in result["result"]["alternatives"]
                        if x["alternative"] == "high-sales-noncompliant")
        self.assertEqual(rejected["status"], "INFEASIBLE")
        self.assertEqual(set(rejected["violations"]), {"MIN-MARGIN", "MIN-CASH"})
        self.assertEqual(result["inputs"]["policy_version"], approved["policy_version"])
        explanation = Intelligence(self.brain).explain("reviewer", result["version"])
        self.assertEqual(explanation["policy_version"], approved["policy_version"])
        self.assertTrue(explanation["recommendation_eligible"])
        self.assertEqual(explanation["context_version"], "context/42")
        with self.assertRaises(PermissionError):
            Intelligence(self.brain).evaluate(
                "operator", "A", strategy, alternatives, constraints,
                policy_version="unregistered-policy-version")

    def test_strategic_alignment_is_order_invariant_and_missing_hard_input_blocks_rank(self):
        from rc3.independent.intelligence import Intelligence
        _, strategy, constraints, alternatives = self._strategic_fixture()
        engine = Intelligence(self.brain)
        approved = engine.approve_policy(
            "reviewer", "A", "strategic_alignment",
            {"strategy": strategy, "constraints": constraints}, "OWNER-APPROVAL-STRATEGY-ORDER")
        first = engine.evaluate("operator", "A", strategy, alternatives, constraints,
                                policy_version=approved["policy_version"])
        reversed_alternatives = dict(reversed(list(alternatives.items())))
        second = engine.evaluate("operator", "A", dict(reversed(list(strategy.items()))),
                                 reversed_alternatives, list(reversed(constraints)),
                                 policy_version=approved["policy_version"])
        self.assertEqual(first["version"], second["version"])
        incomplete = {"missing-liquidity": {
            "effects": {"sales": "200", "margin": "15"},
            "evidence_ids": alternatives["compliant"]["evidence_ids"],
            "assumptions": ["cash evidence not supplied"]
        }, "complete": alternatives["compliant"]}
        result = engine.evaluate("operator", "A", strategy, incomplete, constraints)
        self.assertEqual(result["result"]["ranking"], ["complete"])
        missing = next(x for x in result["result"]["alternatives"] if x["alternative"] == "missing-liquidity")
        self.assertEqual(missing["status"], "INSUFFICIENT")
        self.assertIn("MIN-CASH", missing["missing"])
        self.assertFalse(result["result"]["recommendation_eligible"])
        self.assertEqual(result["result"]["policy_approval_status"], "UNAPPROVED")

    def test_strategic_alignment_keeps_horizon_rankings_independent(self):
        from rc3.independent.intelligence import Intelligence
        evidence, _, _, _ = self._strategic_fixture()
        strategy = {
            "sales_short": {"unit": "IQD", "horizon": "short", "direction": "maximize",
                            "reference": "100", "scale": "100", "weight": "1",
                            "priority": 1, "minimum": None, "maximum": None},
            "cash_long": {"unit": "IQD", "horizon": "long", "direction": "maximize",
                          "reference": "10", "scale": "10", "weight": "1",
                          "priority": 1, "minimum": None, "maximum": None}
        }
        alternatives = {
            "growth": {"effects": {"sales_short": "200", "cash_long": "10"},
                       "evidence_ids": [evidence], "assumptions": ["short horizon growth"]},
            "resilience": {"effects": {"sales_short": "120", "cash_long": "40"},
                           "evidence_ids": [evidence], "assumptions": ["long horizon resilience"]}
        }
        engine = Intelligence(self.brain)
        approval = engine.approve_policy("reviewer", "A", "strategic_alignment",
                                         {"strategy": strategy, "constraints": []},
                                         "OWNER-APPROVAL-MULTI-HORIZON")
        result = engine.evaluate("operator", "A", strategy, alternatives, [],
                                  policy_version=approval["policy_version"])
        self.assertEqual(result["result"]["ranking_by_horizon"]["short"], ["growth", "resilience"])
        self.assertEqual(result["result"]["ranking_by_horizon"]["long"], ["resilience", "growth"])
        self.assertEqual(result["result"]["ranking"], [])
        self.assertEqual(result["result"]["status"], "REVIEW_REQUIRED_BY_HORIZON")
        self.assertFalse(result["result"]["recommendation_eligible"])
        self.assertEqual(result["result"]["recommendation_eligible_by_horizon"],
                         {"long": True, "short": True})

    def test_conflict_engine_reports_hard_soft_resource_and_dependency_conflicts(self):
        from rc3.independent.conflict import ConflictEngine
        issues = {
            "A": {"value": "90", "priority": 90, "resources": {"warehouse": "6"},
                  "objectives": ["growth"]},
            "B": {"value": "70", "priority": 70, "resources": {"warehouse": "6"},
                  "objectives": ["margin"]},
            "C": {"value": "40", "priority": 40, "resources": {"warehouse": "1"},
                  "objectives": ["growth"]}
        }
        def relation(key, kind, classification, left, right):
            return {"relationship_id": key, "type": kind, "classification": classification,
                    "source": "approved-policy", "version": "v3", "scope": "A",
                    "valid_from": "2026-01", "valid_to": "2026-12",
                    "left": left, "right": right}
        relationships = [
            relation("cycle-ab", "PREREQUISITE", "HARD", "A", "B"),
            relation("cycle-ba", "PREREQUISITE", "HARD", "B", "A"),
            relation("policy-ac", "POLICY_CONFLICT", "HARD", "A", "C"),
            relation("tradeoff-bc", "POLICY_CONFLICT", "SOFT", "B", "C"),
            relation("resource-ab", "RESOURCE_COMPETITION", "HARD", "A", "B"),
            relation("impact-ca", "ISSUE_IMPACT", "SOFT", "C", "A")
        ]
        from rc3.independent.__main__ import invoke
        from rc3.independent.intelligence import Intelligence
        _, strategy, constraints, alternatives = self._strategic_fixture()
        approved = Intelligence(self.brain).approve_policy(
            "reviewer", "A", "strategic_alignment",
            {"strategy": strategy, "constraints": constraints}, "OWNER-APPROVAL-STRATEGY-CONFLICT")
        strategic = Intelligence(self.brain).evaluate(
            "operator", "A", strategy, alternatives, constraints,
            policy_version=approved["policy_version"], context_version="context/42")
        for row in issues.values():
            row["objectives"] = ["sales"]
        conflict_definition = {"horizon": "2026-12", "capacity": {"warehouse": "10"},
                               "relationships": relationships,
                               "strategy_snapshot_id": strategic["version"],
                               "context_version": "context/42"}
        conflict_approval = Intelligence(self.brain).approve_policy(
            "reviewer", "A", "conflict_resolution", conflict_definition, "OWNER-APPROVAL-CONFLICT-3")
        result = invoke(self.brain, "operator", "conflict_evaluate", {
            "company": "A", "horizon": "2026-12", "capacity": {"warehouse": "10"},
            "issues": issues, "relationships": relationships,
            "policy_version": conflict_approval["policy_version"], "context_version": "context/42",
            "strategy_snapshot_id": strategic["version"]})
        body = result["result"]
        explanation = invoke(self.brain, "reviewer", "conflict_explain", {"version": result["version"]})
        self.assertEqual(explanation["dependency_cycle"], body["dependency_cycle"])
        self.assertEqual(explanation["policy_version"], conflict_approval["policy_version"])
        self.assertEqual(body["status"], "BLOCKED")
        self.assertEqual(body["dependency_cycle"][0], body["dependency_cycle"][-1])
        self.assertIn("A", body["blocked_issues"])
        self.assertIn("C", body["blocked_issues"])
        self.assertEqual(body["resource_conflicts"][0]["resource"], "warehouse")
        self.assertFalse(body["resource_conflicts"][0]["globally_optimal"])
        self.assertEqual(len(body["soft_tradeoffs"]), 1)
        self.assertEqual(body["policy_version"], conflict_approval["policy_version"])
        self.assertEqual(body["policy_approval_status"], "APPROVED")
        self.assertEqual(body["strategy_snapshot_id"], strategic["version"])
        self.assertEqual(body["affected_strategy_objectives"], ["sales"])
        self.assertEqual({item["type"] for item in body["unresolved"]},
                         {"DEPENDENCY_CYCLE", "HARD_POLICY_CONFLICT", "RESOURCE_CAPACITY"})
        with self.assertRaisesRegex(ValueError, "same context revision"):
            invoke(self.brain, "operator", "conflict_evaluate", {
                "company": "A", "horizon": "2026-12", "capacity": {"warehouse": "10"},
                "issues": issues, "relationships": relationships,
                "policy_version": conflict_approval["policy_version"],
                "context_version": "stale/context", "strategy_snapshot_id": strategic["version"]})
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM intelligence_snapshots WHERE kind='conflict_diagnostics/v1'")["n"], 1)

    def test_conflict_engine_rejects_relationship_outside_company_scope(self):
        from rc3.independent.conflict import ConflictEngine
        issue = {"A1": {"value": "1", "priority": 1, "resources": {"r": "1"}, "objectives": ["x"]},
                 "A2": {"value": "2", "priority": 2, "resources": {"r": "1"}, "objectives": ["x"]}}
        relation = {"relationship_id": "scope", "type": "POLICY_CONFLICT", "classification": "HARD",
                    "source": "policy", "version": "1", "scope": "B", "valid_from": "2026-01",
                    "valid_to": "*", "left": "A1", "right": "A2"}
        with self.assertRaises(PermissionError):
            ConflictEngine(self.brain).evaluate("operator", "A", "2026-12", {"r": "2"},
                                                issue, [relation], "p1", "c1")

    def test_portfolio_separates_attention_readiness_allocation_and_opportunity_cost(self):
        from rc3.independent.portfolio import Portfolio
        evidence = self.brain.ingest("operator", "demand_actual", "portfolio-fixture", [{
            "company": "A", "product": "PORT-P", "day": "2026-12-01", "units": "1"
        }], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"][0]["id"]
        decisions = {
            "A": {"value": "10", "attention": "100", "resources": {"team": "1"},
                  "requires": [], "evidence_ids": [evidence],
                  "attention_factors": {"impact": "0.7", "expected_loss": "0.2", "risk": "0.2",
                                        "urgency": "0.3", "dependency_impact": "0.2", "confidence": "0.9"}},
            "B": {"value": "9", "attention": "80", "resources": {"team": "1"},
                  "requires": ["A"], "evidence_ids": [evidence],
                  "attention_factors": {"impact": "0.8", "expected_loss": "0.8", "risk": "0.7",
                                        "urgency": "0.7", "dependency_impact": "0.9", "confidence": "0.7"}},
            "C": {"value": "15", "attention": "70", "resources": {"team": "1"},
                  "requires": [], "evidence_ids": [evidence],
                  "attention_factors": {"impact": "0.9", "expected_loss": "0.2", "risk": "0.1",
                                        "urgency": "0.1", "dependency_impact": "0.1", "confidence": "0.8"}}
        }
        from rc3.independent.conflict import ConflictEngine
        conflict_issues = {
            key: {"value": row["value"], "priority": int(row["attention"]),
                  "resources": row["resources"], "objectives": ["growth"]}
            for key, row in decisions.items()
        }
        conflict_relationships = [{
            "relationship_id": "portfolio-policy-exclusion", "type": "POLICY_CONFLICT",
            "classification": "HARD", "source": "approved-policy", "version": "v1",
            "scope": "A", "valid_from": "2026-Q1", "valid_to": "2026-Q4",
            "left": "A", "right": "C"
        }, {
            "relationship_id": "portfolio-soft-tradeoff", "type": "POLICY_CONFLICT",
            "classification": "SOFT", "source": "approved-policy", "version": "v1",
            "scope": "A", "valid_from": "2026-Q1", "valid_to": "2026-Q4",
            "left": "B", "right": "C"
        }]
        conflict_definition = {"horizon": "2026-Q4", "capacity": {"team": "2"},
                               "relationships": conflict_relationships,
                               "strategy_snapshot_id": None, "context_version": "context/v1"}
        conflict_approval = Portfolio(self.brain).approve_policy(
            "reviewer", "A", "conflict_resolution", conflict_definition, "OWNER-APPROVAL-PORTFOLIO-CONFLICT")
        conflict = ConflictEngine(self.brain).evaluate(
            "operator", "A", "2026-Q4", {"team": "2"}, conflict_issues,
            conflict_relationships, conflict_approval["policy_version"], "context/v1")
        portfolio_definition = {"horizon": "2026-Q4", "unit": "IQD", "capacity": {"team": "2"},
                                 "decisions": decisions, "conflicts": [["A", "C"]],
                                 "strategy_snapshot_id": None, "conflict_snapshot_id": conflict["version"],
                                 "attention_policy_version": "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1",
                                 "context_version": "context/v1"}
        portfolio_approval = Portfolio(self.brain).approve_policy(
            "reviewer", "A", "portfolio_allocation", portfolio_definition,
            "OWNER-APPROVAL-PORTFOLIO-ALLOCATION")
        result = Portfolio(self.brain).evaluate(
            "operator", "A", "2026-Q4", "IQD", {"team": "2"}, decisions, [],
            conflict_snapshot_id=conflict["version"], policy_version=portfolio_approval["policy_version"],
            attention_policy_version=portfolio_definition["attention_policy_version"], context_version="context/v1")
        body = result["result"]
        self.assertEqual(body["priority_of_attention"], ["C", "B", "A"])
        self.assertTrue(body["attention_complete"])
        self.assertTrue(body["attention_basis"].startswith("lexicographic:"))
        self.assertEqual(body["feasible_portfolio_allocation"]["decisions"], ["A", "B"])
        self.assertEqual(body["execution_readiness"]["A"]["status"], "READY_FOR_HUMAN_APPROVAL")
        self.assertEqual(body["execution_readiness"]["C"]["reason"], "MUTUAL_EXCLUSION")
        self.assertEqual(body["opportunities"]["C"]["without"]["value"], "19")
        self.assertEqual(body["opportunities"]["C"]["with"]["value"], "15")
        self.assertEqual(body["opportunities"]["C"]["opportunity_cost"], "4")
        self.assertTrue(body["allocation_exact"])
        self.assertEqual(body["conflict_snapshot_id"], conflict["version"])
        self.assertEqual(body["soft_tradeoffs"][0]["relationship_id"], "portfolio-soft-tradeoff")
        resolution = {item["type"]: item["portfolio_resolution"] for item in body["conflict_resolution"]}
        self.assertEqual(resolution["HARD_POLICY_CONFLICT"], "RESOLVED_BY_PORTFOLIO_EXCLUSION")
        self.assertEqual(resolution["RESOURCE_CAPACITY"], "RESOLVED_BY_FEASIBLE_CAPACITY_ALLOCATION")
        self.assertEqual(body["unresolved_conflicts"], [])
        self.assertEqual(body["policy_approval_status"], "APPROVED")
        self.assertTrue(body["allocation_eligible"])
        explanation = Portfolio(self.brain).explain("reviewer", result["version"])
        self.assertEqual(explanation["feasible_portfolio_allocation"], body["feasible_portfolio_allocation"])
        self.assertEqual(explanation["priority_of_attention"], body["priority_of_attention"])
        scalar_decisions = {
            key: {field: value for field, value in row.items() if field != "attention_factors"}
            for key, row in decisions.items()
        }
        scalar_definition = {"horizon": "2026-Q4", "unit": "IQD", "capacity": {"team": "2"},
                             "decisions": scalar_decisions, "conflicts": [["A", "C"]],
                             "strategy_snapshot_id": None, "conflict_snapshot_id": conflict["version"],
                             "attention_policy_version": "declared-attention/v1",
                             "context_version": "context/v1"}
        scalar_policy = Portfolio(self.brain).approve_policy(
            "reviewer", "A", "portfolio_allocation", scalar_definition,
            "OWNER-APPROVAL-PORTFOLIO-SCALAR-REVIEW-ONLY")
        scalar_result = Portfolio(self.brain).evaluate(
            "operator", "A", "2026-Q4", "IQD", {"team": "2"}, scalar_decisions, [],
            conflict_snapshot_id=conflict["version"], policy_version=scalar_policy["policy_version"],
            attention_policy_version="declared-attention/v1", context_version="context/v1")
        self.assertFalse(scalar_result["result"]["attention_complete"])
        self.assertFalse(scalar_result["result"]["allocation_eligible"])

    def test_snapshot_consumer_waits_for_superseding_writer_and_rejects_stale(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from rc3.db import Rc3Database
        from rc3.independent.intelligence import record_snapshot_successor, require_current_snapshot, snapshot

        brain = self.brain
        with brain.db.transaction() as conn:
            original, replacement, independent = [
                snapshot(brain, conn, "operator", "conflict_diagnostics/v1", "A", {"scope": scope},
                         {"policy_approval_status": "APPROVED"})
                for scope in ("original", "replacement", "independent")
            ]

        begin_attempted = Event()

        def consume():
            reader = Rc3Database(brain.db.path)
            connection = reader.connection
            connection.set_trace_callback(lambda sql: begin_attempted.set() if sql == "BEGIN IMMEDIATE" else None)
            try:
                with reader.transaction() as conn:
                    require_current_snapshot(conn, independent["version"])
                    require_current_snapshot(conn, replacement["version"])
                    require_current_snapshot(conn, original["version"])
            finally:
                reader.close()

        with ThreadPoolExecutor(max_workers=1) as worker:
            with brain.db.transaction() as conn:
                result = worker.submit(consume)
                self.assertTrue(begin_attempted.wait(5))
                self.assertFalse(result.done())
                record_snapshot_successor(brain, conn, "operator", original, replacement)
                record_snapshot_successor(brain, conn, "operator", original, replacement)
            with self.assertRaisesRegex(ValueError, "stale decision snapshot"):
                result.result(timeout=10)
        self.assertTrue(begin_attempted.is_set())
        self.assertEqual(brain.db.one(
            "SELECT count(*) FROM journal WHERE action='decision_snapshot_superseded' AND reference=?",
            (original["version"],)
        )[0], 1)

    def test_thirty_issue_schedule_respects_shared_capacity_and_exposes_attention(self):
        from rc3.independent.scheduling import Scheduling
        evidence = self.brain.ingest("operator", "demand_actual", "schedule-fixture", [{
            "company": "A", "product": "SCHEDULE-P", "day": "2026-12-01", "units": "1"
        }], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"][0]["id"]
        initiatives = {
            f"ISSUE-{index:02d}": {
                "value": str(100-index), "priority": 100-index, "earliest": "2026-12",
                "latest": "2026-12", "duration": 1, "resources": {"team": "1"},
                "requires": [], "conflicts": [], "evidence_ids": [evidence]
            } for index in range(30)
        }
        scheduler = Scheduling(self.brain)
        schedule_definition = {"periods": ["2026-12"],
                               "capacities": {"2026-12": {"team": "5"}},
                               "initiatives": initiatives, "node_budget": 10000,
                               "priority_policy_version": "declared-priority/v1",
                               "context_version": None}
        approved = scheduler.approve_policy(
            "reviewer", "A", "multi_period_scheduling", schedule_definition,
            "OWNER-APPROVAL-30-ISSUE-SCHEDULE")
        result = scheduler.evaluate(
            "operator", "A", ["2026-12"], {"2026-12": {"team": "5"}},
            initiatives, node_budget=10000, policy_version=approved["policy_version"])
        body = result["result"]
        self.assertEqual(len(body["priority_of_attention"]), 30)
        self.assertLessEqual(len(body["schedule"]), 5)
        self.assertIn(body["status"], {"OPTIMAL", "BOUNDED_FEASIBLE"})
        self.assertEqual(body["search_method"], "deterministic_branch_and_bound")
        self.assertEqual(body["policy_approval_status"], "APPROVED")
        self.assertEqual(body["escalation_required"], body["status"] != "OPTIMAL")
        self.assertEqual(body["execution_readiness"][body["priority_of_attention"][0]]["status"],
                         "READY_FOR_HUMAN_APPROVAL")
        explanation = Scheduling(self.brain).explain("reviewer", result["version"])
        self.assertEqual(explanation["schedule"], body["schedule"])
        self.assertEqual(explanation["policy_approval_status"], "APPROVED")

    def test_schedule_opportunity_proves_exact_inclusion_and_budget_limit(self):
        from decimal import Decimal
        from rc3.independent.scheduling import opportunities, solve

        periods = ["one", "two"]
        capacity = {period: {"team": Decimal(1)} for period in periods}

        def option(value, *, requires=(), conflicts=()):
            return {"value": Decimal(value), "priority": 1, "earliest": 0, "latest": 1,
                    "duration": 1, "resources": {"team": Decimal(1)},
                    "requires": requires, "conflicts": set(conflicts)}

        rows = {"a": option(10, conflicts=("c",)), "b": option(9, requires=("a",)),
                "c": option(16, conflicts=("a",))}
        result = opportunities(periods, capacity, rows, 100, 600)
        self.assertEqual(result["c"]["with"]["objective_value"], "16")
        self.assertEqual(result["c"]["without"]["objective_value"], "19")
        self.assertEqual(result["c"]["opportunity_cost"], "3")
        self.assertEqual(result, opportunities(periods, capacity, dict(reversed(list(rows.items()))), 100, 600))
        self.assertEqual(solve(periods, capacity, rows, 100)["objective_value"], "19")
        bounded = opportunities(periods, capacity, rows, 100, 6)
        self.assertTrue(all(item["opportunity_cost"] is None for item in bounded.values()))

    def test_decision_quality_keeps_time_of_decision_separate_from_realized_outcome(self):
        from rc3.independent.data import fingerprint, stable
        from rc3.independent.forecast import Forecasts
        from rc3.independent.quality import Quality

        inventory = self.brain.ingest("operator", "inventory", "quality-decision", [{
            "company": "A", "product": "QUALITY-P", "day": "2026-12-01",
            "on_hand": "10", "average_daily_demand": "2",
            "demand_sd_daily": "1", "lead_time_days": "2"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        actual_history = self.brain.ingest("operator", "demand_actual", "quality-history", [
            {"company": "A", "product": "QUALITY-P", "day": day, "units": units}
            for day, units in (("2026-12-01", "2"), ("2026-12-02", "3"), ("2026-12-03", "4"))
        ], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"]
        forecast = Forecasts(self.brain).create(
            "operator", [row["id"] for row in actual_history], 2, 2)
        future_actuals = self.brain.ingest("operator", "demand_actual", "quality-future", [
            {"company": "A", "product": "QUALITY-P", "day": day, "units": units}
            for day, units in (("2026-12-04", "5"), ("2026-12-05", "7"))
        ], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"]
        outcome = self.brain.ingest("operator", "outcome", "quality-outcome", [{
            "company": "A", "product": "QUALITY-P", "day": "2026-12-06",
            "expected": "10", "actual": "12"
        }], {"company": "company", "product": "product", "day": "day",
             "expected": "expected", "actual": "actual"}, "2026-12-13")["records"][0]["id"]

        with self.brain.db.transaction() as conn:
            source = self.brain.evidence(conn, inventory, "inventory")
            trace = {"engine": "brain.replenishment/v1", "evidence": source,
                     "recommended": "HOLD", "approval_status": "HUMAN_REVIEW_REQUIRED"}
            checksum = fingerprint(trace)
            conn.execute("INSERT INTO decisions(id,trace,checksum) VALUES(?,?,?)",
                         ("quality-decision-1", stable(trace), checksum))
            conn.execute("INSERT INTO management_cases(id,decision_id,owner,department,due_day,target,"
                         "objective,state,reviewer,outcome_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("quality-case-1", "quality-decision-1", "operator", "sales",
                          "2026-12-20", "10", "MINIMUM", "CLOSED", "reviewer", outcome))
            conn.execute("INSERT INTO decision_workflows(id,owner,evidence_id,kind,state,revision,decision_id,"
                         "execution_ref,case_id,replacement_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("quality-workflow-1", "operator", inventory, "inventory", "RECOMMENDED",
                          3, "quality-decision-1", "ERP-EXEC-42", None, None))

        quality = Quality(self.brain)
        before = quality.review("reviewer", "quality-workflow-1", {
            "evidence": "WEAK", "assumptions": "WEAK", "alternatives": "WEAK",
            "risk": "WEAK", "policy": "ADEQUATE", "traceability": "ADEQUATE"
        }, "Decision was made with weak evidence.")
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE decision_workflows SET state='OUTCOME_EVALUATED',case_id=? WHERE id=?",
                         ("quality-case-1", "quality-workflow-1"))

        from rc3.independent.__main__ import invoke
        measured = invoke(self.brain, "auditor", "quality_measure", {
            "workflow_id": "quality-workflow-1", "request_id": "quality-measure-1",
            "external_factors": [{"factor": "market shock", "evidence_ids": [future_actuals[0]["id"]]}],
            "attribution": "RESOLVED", "rationale": "External market shock documented.",
            "forecast_version": forecast["version"],
            "actual_evidence_ids": [row["id"] for row in future_actuals]
        })
        replay = quality.measure("auditor", "quality-workflow-1", "quality-measure-1",
                                 [{"factor": "market shock", "evidence_ids": [future_actuals[0]["id"]]}],
                                 "RESOLVED", "External market shock documented.",
                                 forecast["version"], [row["id"] for row in future_actuals])
        self.assertEqual(measured, replay)
        self.assertEqual(measured["forecast_accuracy"]["status"], "ASSESSABLE")
        self.assertEqual(measured["execution"]["reference"], "ERP-EXEC-42")
        report = quality.report("auditor", "quality-workflow-1")
        self.assertEqual(report["quality_at_decision"]["version"], before["version"])
        self.assertEqual(report["outcome"]["attribution"], "RESOLVED")
        self.assertEqual(report["outcome"]["forecast_accuracy"]["status"], "ASSESSABLE")
        self.assertEqual(report["outcome"]["learning_input"]["state"], "AWAITING_LEARNING_REVIEW")
        self.assertEqual(report["outcome"]["learning_input"]["policy_publication"], "NOT_AUTHORIZED")
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM intelligence_snapshots WHERE kind='decision_learning_input/v1'")["n"], 1)
        self.assertEqual(report["quality_at_decision"]["result"]["ratings"]["evidence"], "WEAK")

        # A separate, well-evidenced decision fails after a documented supply shock.
        failed_outcome = self.brain.ingest("operator", "outcome", "quality-shock-outcome", [{
            "company": "A", "product": "QUALITY-P", "day": "2026-12-07",
            "expected": "10", "actual": "4"
        }], {"company": "company", "product": "product", "day": "day",
             "expected": "expected", "actual": "actual"}, "2026-12-13")["records"][0]["id"]
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO decisions(id,trace,checksum) VALUES(?,?,?)",
                         ("quality-decision-2", stable(trace), checksum))
            conn.execute("INSERT INTO management_cases(id,decision_id,owner,department,due_day,target,"
                         "objective,state,reviewer,outcome_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("quality-case-2", "quality-decision-2", "operator", "sales",
                          "2026-12-20", "10", "MINIMUM", "CLOSED", "reviewer", failed_outcome))
            conn.execute("INSERT INTO decision_workflows(id,owner,evidence_id,kind,state,revision,decision_id,"
                         "execution_ref,case_id,replacement_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("quality-workflow-2", "operator", inventory, "inventory", "RECOMMENDED",
                          3, "quality-decision-2", "ERP-EXEC-43", None, None))
        strong = quality.review("reviewer", "quality-workflow-2", {
            "evidence": "ADEQUATE", "assumptions": "ADEQUATE", "alternatives": "ADEQUATE",
            "risk": "ADEQUATE", "policy": "ADEQUATE", "traceability": "ADEQUATE"
        }, "Evidence, assumptions, alternatives and controls were independently verified.")
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE decision_workflows SET state='OUTCOME_EVALUATED',case_id=? WHERE id=?",
                         ("quality-case-2", "quality-workflow-2"))
        shocked = quality.measure(
            "auditor", "quality-workflow-2", "quality-measure-2",
            [{"factor": "documented supply shock", "evidence_ids": [future_actuals[1]["id"]]}],
            "RESOLVED", "The supply shock explains the adverse realized result.")
        second_report = quality.report("auditor", "quality-workflow-2")
        self.assertEqual(second_report["quality_at_decision"]["version"], strong["version"])
        self.assertEqual(second_report["quality_at_decision"]["result"]["ratings"]["evidence"], "ADEQUATE")
        self.assertEqual(second_report["outcome"]["attribution"], "RESOLVED")
        self.assertEqual(second_report["outcome"]["actual"], "4")
        self.assertEqual(shocked["execution"]["reference"], "ERP-EXEC-43")

    def test_registry_matches_all_seventeen_named_types(self):
        expected = {
            "ForecastRequested", "CaseSubmitted", "PolicyConflictDetected",
            "DataRequired", "DataArrived", "ContextVersionChanged",
            "DependencyChanged", "OutcomeRecorded", "DecisionDrafted",
            "DecisionEvaluated", "DecisionRecommended", "DecisionApproved",
            "DecisionRejected", "DecisionExecuted", "DecisionOutcomeMeasured",
            "DecisionSuperseded", "EvidenceConflictDetected",
        }
        self.assertEqual(set(EVENTS), expected)

    def test_envelope_rejects_unknown_type_and_schema_version(self):
        with self.assertRaisesRegex(ValueError, "unsupported event type"):
            validate_envelope(self.envelope(event_type="Unknown"), "A", "operator", "operator")
        with self.assertRaisesRegex(ValueError, "unsupported event schema version"):
            validate_envelope(self.envelope(schema_version=2), "A", "operator", "operator")

    def test_payload_and_company_scope_are_enforced(self):
        with self.assertRaisesRegex(ValueError, "payload"):
            validate_envelope(self.envelope(payload={"window": 2}), "A", "operator", "operator")
        with self.assertRaises(PermissionError):
            validate_envelope(self.envelope(company_id="B"), "A", "operator", "operator")

    def test_independent_idempotency_key_returns_original_receipt(self):
        first = self.inbox.enqueue_typed("operator", self.envelope())
        second = self.inbox.enqueue_typed("operator", self.envelope())
        self.assertEqual(first["event_id"], second["event_id"])
        self.assertEqual(first["event_id"], "forecast-event-1")
        with self.assertRaisesRegex(ValueError, "different event content"):
            self.inbox.enqueue_typed("operator", self.envelope(
                event_id="forecast-event-3",
                payload={"evidence_ids": ["e1", "e2"], "window": 3, "horizon": 7}
            ))

    def test_case_submitted_routes_to_cases_engine_and_rejects_unknown_decision(self):
        event = self.envelope(
            event_id="case-event-1",
            event_type="CaseSubmitted",
            idempotency_key="case-request-1",
            payload={"decision_id": "D-1", "owner": "operator", "department": "sales",
                     "due_day": "2026-12-20", "objective": "MINIMUM", "target": "10"}
        )
        self.inbox.enqueue_typed("operator", event)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "FAILED")
        self.assertNotEqual(result["reason"], "TYPED_HANDLER_NOT_YET_REGISTERED")

    def test_data_required_and_data_arrived_use_durable_requirement_lifecycle(self):
        event = self.envelope(
            event_id="data-required-1", event_type="DataRequired",
            idempotency_key="data-required-key",
            payload={"requirement_id": "REQ-1", "entity_type": "product",
                     "entity_id": "P-1", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", event)
        required = self.inbox.step("auditor")
        self.assertEqual(required["state"], "COMPLETED")
        self.assertEqual(self.brain.db.one(
            "SELECT state FROM data_requirements WHERE requirement_id='REQ-1'")["state"], "OPEN")
        records = self.brain.ingest("operator", "demand_actual", "fixture", [
            {"company": "A", "product": "P-1", "day": "2026-12-01", "units": "2"}
        ], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"]
        arrived = self.envelope(
            event_id="data-arrived-1", event_type="DataArrived",
            idempotency_key="data-arrived-key",
            payload={"requirement_id": "REQ-1", "evidence_id": records[0]["id"],
                     "evidence_kind": "demand_actual"}
        )
        self.inbox.enqueue_typed("operator", arrived)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.brain.db.one(
            "SELECT state FROM data_requirements WHERE requirement_id='REQ-1'")["state"], "FULFILLED")

    def test_data_arrival_wakes_event_waiting_on_named_requirement(self):
        waiter = self.envelope(
            event_id="data-waiter-1", event_type="DataRequired",
            idempotency_key="data-waiter-key", priority=5,
            payload={"requirement_id": "REQ-WAITER", "entity_type": "product",
                     "entity_id": "P-WAIT", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", waiter)
        required = self.envelope(
            event_id="data-request-link", event_type="DataRequired",
            idempotency_key="data-request-link-key", priority=0,
            payload={"requirement_id": "REQ-LINK", "entity_type": "product",
                     "entity_id": "P-WAIT", "evidence_kind": "demand_actual",
                     "details": {"dependent_event_id": "data-waiter-1"}}
        )
        self.inbox.enqueue_typed("operator", required)
        self.assertEqual(self.inbox.step("auditor")["event_id"], "data-request-link")
        self.assertEqual(self.inbox.status("auditor", "data-waiter-1")["state"],
                         "WAITING_FOR_EVIDENCE")
        evidence = self.brain.ingest("operator", "demand_actual", "fixture", [{
            "company": "A", "product": "P-WAIT", "day": "2026-12-01", "units": "2"
        }], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"][0]["id"]
        arrived = self.envelope(
            event_id="data-arrived-link", event_type="DataArrived",
            idempotency_key="data-arrived-link-key", priority=0,
            payload={"requirement_id": "REQ-LINK", "evidence_id": evidence,
                     "evidence_kind": "demand_actual"}
        )
        self.inbox.enqueue_typed("operator", arrived)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        self.assertEqual(self.inbox.status("auditor", "data-waiter-1")["state"], "QUEUED")

    def test_context_revision_invalidates_only_matching_queued_entity_events(self):
        self.publish_product("P-1")
        pending = self.envelope(
            event_id="pending-data-1", event_type="DataRequired",
            idempotency_key="pending-data-key",
            payload={"requirement_id": "REQ-P", "entity_type": "product",
                     "entity_id": "P-1", "evidence_kind": "demand_actual", "details": {}},
            priority=5
        )
        self.inbox.enqueue_typed("operator", pending)
        changed = self.envelope(
            event_id="context-change-1", event_type="ContextVersionChanged",
            idempotency_key="context-change-key", actor_id="reviewer", priority=0,
            payload={"dimension": "product", "revision": 1,
                     "entity_type": "product", "entity_id": "P-1", "reason": "master corrected"}
        )
        self.inbox.enqueue_typed("reviewer", changed)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        pending_result = self.inbox.status("auditor", "pending-data-1")
        self.assertEqual(pending_result["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(pending_result["reason"], "CONTEXT_REVISION_CHANGED")

    def test_worker_claim_is_exclusive_and_completion_has_idempotent_effect_ledger(self):
        event = self.envelope(
            event_id="worker-data-1", event_type="DataRequired",
            idempotency_key="worker-data-key",
            payload={"requirement_id": "REQ-W", "entity_type": "product",
                     "entity_id": "P-W", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", event)
        first = self.inbox.worker_claim("auditor", "worker-1", 30)
        self.assertEqual(first["state"], "CLAIMED")
        self.assertEqual(self.inbox.worker_claim("auditor", "worker-2", 30)["state"], "IDLE")
        completed = self.inbox.worker_process(
            "auditor", first["event_id"], first["worker_id"], first["lease_token"])
        self.assertEqual(completed["state"], "COMPLETED")
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM event_effects WHERE event_id='worker-data-1'")["n"], 1)
        with self.assertRaises(PermissionError):
            self.inbox.worker_process(
                "auditor", first["event_id"], first["worker_id"], first["lease_token"])

    def test_concurrent_workers_cannot_claim_the_same_event(self):
        from concurrent.futures import ThreadPoolExecutor
        event = self.envelope(
            event_id="worker-race-1", event_type="DataRequired",
            idempotency_key="worker-race-key",
            payload={"requirement_id": "REQ-RACE", "entity_type": "product",
                     "entity_id": "P-RACE", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", event)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(self.inbox.worker_claim, "auditor", "race-worker-1", 30),
                pool.submit(self.inbox.worker_claim, "auditor", "race-worker-2", 30)
            ]
            results = [future.result() for future in futures]
        self.assertEqual(sum(result["state"] == "CLAIMED" for result in results), 1)
        self.assertEqual(sum(result["state"] == "IDLE" for result in results), 1)

    def test_crash_after_effect_write_rolls_back_before_retry(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        event = self.envelope(
            event_id="worker-crash-boundary", event_type="DataRequired",
            idempotency_key="worker-crash-boundary-key",
            payload={"requirement_id": "REQ-CRASH", "entity_type": "product",
                     "entity_id": "P-CRASH", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", event)
        claim = self.inbox.worker_claim("auditor", "crash-worker", 30)
        def interrupted(conn, row, envelope):
            conn.execute(
                "INSERT INTO data_requirements(requirement_id,company,entity_type,entity_id,evidence_kind,"
                "details,requested_by,requested_at,state) VALUES('REQ-CRASH','A','product','P-CRASH',"
                "'demand_actual','{}','operator','2026-12-13T00:00:00Z','OPEN')")
            raise SystemExit("simulated process termination")
        with patch.object(TypedEventHandlers, "execute", side_effect=interrupted):
            with self.assertRaises(SystemExit):
                self.inbox.worker_process(
                    "auditor", claim["event_id"], claim["worker_id"], claim["lease_token"])
        self.assertIsNone(self.brain.db.one(
            "SELECT requirement_id FROM data_requirements WHERE requirement_id='REQ-CRASH'"))
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE workflow_inbox SET lease_expires_at='2000-01-01T00:00:00Z' "
                         "WHERE event_id='worker-crash-boundary'")
        self.assertEqual(self.inbox.worker_recover("auditor")["count"], 1)
        retry = self.inbox.worker_claim("auditor", "recovered-worker", 30)
        result = self.inbox.worker_process(
            "auditor", retry["event_id"], retry["worker_id"], retry["lease_token"])
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM data_requirements WHERE requirement_id='REQ-CRASH'")["n"], 1)
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM event_effects WHERE event_id='worker-crash-boundary'")["n"], 1)

    def test_worker_recovery_reclaims_expired_attempt_without_duplicate_effect(self):
        event = self.envelope(
            event_id="worker-recover-1", event_type="DataRequired",
            idempotency_key="worker-recover-key",
            payload={"requirement_id": "REQ-R", "entity_type": "product",
                     "entity_id": "P-R", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", event)
        first = self.inbox.worker_claim("auditor", "worker-crashed", 30)
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE workflow_inbox SET lease_expires_at='2000-01-01T00:00:00Z' "
                         "WHERE event_id='worker-recover-1'")
        recovered = self.inbox.worker_recover("auditor")
        self.assertEqual(recovered["count"], 1)
        second = self.inbox.worker_claim("auditor", "worker-restarted", 30)
        self.assertEqual(second["state"], "CLAIMED")
        result = self.inbox.worker_process(
            "auditor", second["event_id"], second["worker_id"], second["lease_token"])
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM event_effects WHERE event_id='worker-recover-1'")["n"], 1)

    def test_failed_dependency_wakes_matching_dependents_and_blocks_mismatch(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        prerequisite = self.envelope(
            event_id="failed-prerequisite", event_type="DataRequired",
            idempotency_key="failed-prerequisite-key",
            payload={"requirement_id": "REQ-FAILED-DEP", "entity_type": "product",
                     "entity_id": "P-FAILED-DEP", "evidence_kind": "demand_actual", "details": {}})
        matching = self.envelope(
            event_id="dependent-expects-failed", event_type="DataRequired",
            idempotency_key="dependent-expects-failed-key",
            payload={"requirement_id": "REQ-EXPECT-FAILED", "entity_type": "product",
                     "entity_id": "P-EXPECT-FAILED", "evidence_kind": "demand_actual", "details": {}})
        mismatching = self.envelope(
            event_id="dependent-expects-completed", event_type="DataRequired",
            idempotency_key="dependent-expects-completed-key",
            payload={"requirement_id": "REQ-EXPECT-COMPLETED", "entity_type": "product",
                     "entity_id": "P-EXPECT-COMPLETED", "evidence_kind": "demand_actual", "details": {}})
        for event in (prerequisite, matching, mismatching):
            self.inbox.enqueue_typed("operator", event)
        for event_id, required_state in (
            ("failed-edge-match", "FAILED"), ("failed-edge-mismatch", "COMPLETED")
        ):
            dependent_id = ("dependent-expects-failed" if required_state == "FAILED"
                            else "dependent-expects-completed")
            self.inbox.enqueue_typed("reviewer", self.envelope(
                event_id=event_id, event_type="DependencyChanged",
                idempotency_key=event_id + "-key", actor_id="reviewer", priority=0,
                payload={"dependency_id": "failed-prerequisite",
                         "dependent_event_id": dependent_id, "status": required_state}))
            self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        with patch.object(TypedEventHandlers, "execute", side_effect=ValueError("forced prerequisite failure")):
            failed = self.inbox.step("auditor")
        self.assertEqual(failed["event_id"], "failed-prerequisite")
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(self.inbox.status("auditor", "dependent-expects-failed")["state"], "QUEUED")
        blocked = self.inbox.status("auditor", "dependent-expects-completed")
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertEqual(blocked["reason"], "DEPENDENCY_TERMINAL_MISMATCH")

    def test_dependency_added_after_terminal_mismatch_blocks_immediately_and_cannot_retry(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        prerequisite=self.envelope(event_id="late-terminal-prerequisite",event_type="DataRequired",idempotency_key="late-terminal-prerequisite-key",
            payload={"requirement_id":"REQ-LATE-TERMINAL","entity_type":"product","entity_id":"P-LATE-TERMINAL","evidence_kind":"demand_actual","details":{}})
        dependent=self.envelope(event_id="late-terminal-dependent",event_type="DataRequired",idempotency_key="late-terminal-dependent-key",
            payload={"requirement_id":"REQ-LATE-DEPENDENT","entity_type":"product","entity_id":"P-LATE-DEPENDENT","evidence_kind":"demand_actual","details":{}})
        self.inbox.enqueue_typed("operator",prerequisite);self.inbox.enqueue_typed("operator",dependent)
        with patch.object(TypedEventHandlers,"execute",side_effect=ValueError("forced terminal failure")):
            failed=self.inbox.step("auditor")
        self.assertEqual(failed["event_id"],"late-terminal-prerequisite");self.assertEqual(failed["state"],"FAILED")
        edge=self.envelope(event_id="late-terminal-edge",event_type="DependencyChanged",idempotency_key="late-terminal-edge-key",
            actor_id="reviewer",priority=0,payload={"dependency_id":"late-terminal-prerequisite","dependent_event_id":"late-terminal-dependent","status":"COMPLETED"})
        self.inbox.enqueue_typed("reviewer",edge);self.assertEqual(self.inbox.step("auditor")["state"],"COMPLETED")
        blocked=self.inbox.status("auditor","late-terminal-dependent")
        self.assertEqual(blocked["state"],"BLOCKED");self.assertEqual(blocked["reason"],"DEPENDENCY_TERMINAL_MISMATCH")
        with self.assertRaisesRegex(ValueError,"terminal explicit dependency"):self.inbox.retry("auditor","late-terminal-dependent")
        self.assertEqual(self.inbox.status("auditor","late-terminal-dependent")["state"],"BLOCKED")

    def test_causal_recovery_preserves_terminal_explicit_dependency_conflict(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        parent=self.envelope(event_id="mixed-parent",event_type="DataRequired",idempotency_key="mixed-parent-key",priority=1,
            payload={"requirement_id":"REQ-MIXED-PARENT","entity_type":"product","entity_id":"P-MIXED-PARENT","evidence_kind":"demand_actual","details":{}})
        child=self.envelope(event_id="mixed-child",event_type="DataRequired",idempotency_key="mixed-child-key",causation_id="mixed-parent",priority=2,
            payload={"requirement_id":"REQ-MIXED-CHILD","entity_type":"product","entity_id":"P-MIXED-CHILD","evidence_kind":"demand_actual","details":{}})
        other=self.envelope(event_id="mixed-other",event_type="DataRequired",idempotency_key="mixed-other-key",priority=3,
            payload={"requirement_id":"REQ-MIXED-OTHER","entity_type":"product","entity_id":"P-MIXED-OTHER","evidence_kind":"demand_actual","details":{}})
        for event in (parent,child,other):self.inbox.enqueue_typed("operator",event)
        edge=self.envelope(event_id="mixed-edge",event_type="DependencyChanged",idempotency_key="mixed-edge-key",actor_id="reviewer",priority=0,
            payload={"dependency_id":"mixed-other","dependent_event_id":"mixed-child","status":"COMPLETED"})
        self.inbox.enqueue_typed("reviewer",edge)
        self.assertEqual(self.inbox.step("auditor")["state"],"COMPLETED")
        self.assertEqual(self.inbox.status("auditor","mixed-child")["state"],"WAITING_FOR_DEPENDENCY")
        with patch.object(TypedEventHandlers,"execute",side_effect=ValueError("forced prerequisite failure")):
            failed_parent=self.inbox.step("auditor")
        self.assertEqual(failed_parent["event_id"],"mixed-parent");self.assertEqual(failed_parent["state"],"FAILED")
        self.assertEqual(self.inbox.status("auditor","mixed-child")["reason"],"PREDECESSOR_FAILED")
        with patch.object(TypedEventHandlers,"execute",side_effect=ValueError("forced explicit dependency failure")):
            failed_other=self.inbox.step("auditor")
        self.assertEqual(failed_other["event_id"],"mixed-other");self.assertEqual(failed_other["state"],"FAILED")
        self.assertEqual(self.inbox.retry("auditor","mixed-parent")["state"],"QUEUED")
        claim=self.inbox.worker_claim("auditor","mixed-parent-recovery",30);self.assertEqual(claim["event_id"],"mixed-parent")
        completed=self.inbox.worker_process("auditor",claim["event_id"],claim["worker_id"],claim["lease_token"])
        self.assertEqual(completed["state"],"COMPLETED")
        child_state=self.inbox.status("auditor","mixed-child")
        self.assertEqual(child_state["state"],"BLOCKED");self.assertEqual(child_state["reason"],"DEPENDENCY_TERMINAL_MISMATCH")

    def test_cancelled_dependency_wakes_cancelled_state_requirement(self):
        prerequisite = self.envelope(
            event_id="cancel-prerequisite", event_type="DataRequired",
            idempotency_key="cancel-prerequisite-key",
            payload={"requirement_id": "REQ-CANCEL-DEP", "entity_type": "product",
                     "entity_id": "P-CANCEL-DEP", "evidence_kind": "demand_actual", "details": {}})
        dependent = self.envelope(
            event_id="cancel-dependent", event_type="DataRequired",
            idempotency_key="cancel-dependent-key",
            payload={"requirement_id": "REQ-CANCEL-WAIT", "entity_type": "product",
                     "entity_id": "P-CANCEL-WAIT", "evidence_kind": "demand_actual", "details": {}})
        self.inbox.enqueue_typed("operator", prerequisite)
        self.inbox.enqueue_typed("operator", dependent)
        edge = self.envelope(
            event_id="cancel-edge", event_type="DependencyChanged",
            idempotency_key="cancel-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "cancel-prerequisite", "dependent_event_id": "cancel-dependent",
                     "status": "CANCELLED"})
        self.inbox.enqueue_typed("reviewer", edge)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        cancelled = self.inbox.cancel("auditor", "cancel-prerequisite")
        self.assertEqual(cancelled["state"], "CANCELLED")
        self.assertEqual(self.inbox.status("auditor", "cancel-dependent")["state"], "QUEUED")

    def test_worker_failure_resolves_failed_dependency(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        prerequisite = self.envelope(
            event_id="worker-failed-prerequisite", event_type="DataRequired",
            idempotency_key="worker-failed-prerequisite-key",
            payload={"requirement_id": "REQ-WORKER-FAILED", "entity_type": "product",
                     "entity_id": "P-WORKER-FAILED", "evidence_kind": "demand_actual", "details": {}})
        dependent = self.envelope(
            event_id="worker-failed-dependent", event_type="DataRequired",
            idempotency_key="worker-failed-dependent-key",
            payload={"requirement_id": "REQ-WORKER-DEP", "entity_type": "product",
                     "entity_id": "P-WORKER-DEP", "evidence_kind": "demand_actual", "details": {}})
        self.inbox.enqueue_typed("operator", prerequisite)
        self.inbox.enqueue_typed("operator", dependent)
        edge = self.envelope(
            event_id="worker-failed-edge", event_type="DependencyChanged",
            idempotency_key="worker-failed-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "worker-failed-prerequisite",
                     "dependent_event_id": "worker-failed-dependent", "status": "FAILED"})
        self.inbox.enqueue_typed("reviewer", edge)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        claim = self.inbox.worker_claim("auditor", "worker-fail-test", 30)
        self.assertEqual(claim["event_id"], "worker-failed-prerequisite")
        with patch.object(TypedEventHandlers, "execute", side_effect=ValueError("worker failure")):
            failed = self.inbox.worker_process(
                "auditor", claim["event_id"], claim["worker_id"], claim["lease_token"])
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(self.inbox.status("auditor", "worker-failed-dependent")["state"], "QUEUED")

    def test_causal_child_unblocks_after_predecessor_retry_completes(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        prerequisite = self.envelope(
            event_id="causal-retry-parent", event_type="DataRequired",
            idempotency_key="causal-retry-parent-key",
            payload={"requirement_id": "REQ-CAUSAL-PARENT", "entity_type": "product",
                     "entity_id": "P-CAUSAL-PARENT", "evidence_kind": "demand_actual", "details": {}})
        dependent = self.envelope(
            event_id="causal-retry-child", event_type="DataRequired",
            idempotency_key="causal-retry-child-key", causation_id="causal-retry-parent",
            payload={"requirement_id": "REQ-CAUSAL-CHILD", "entity_type": "product",
                     "entity_id": "P-CAUSAL-CHILD", "evidence_kind": "demand_actual", "details": {}})
        self.inbox.enqueue_typed("operator", prerequisite)
        self.inbox.enqueue_typed("operator", dependent)
        claim = self.inbox.worker_claim("auditor", "causal-fail-worker", 30)
        self.assertEqual(claim["event_id"], "causal-retry-parent")
        with patch.object(TypedEventHandlers, "execute", side_effect=ValueError("causal parent failure")):
            failed = self.inbox.worker_process(
                "auditor", claim["event_id"], claim["worker_id"], claim["lease_token"])
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(self.inbox.worker_claim("auditor", "causal-block-worker", 30)["state"], "IDLE")
        blocked = self.inbox.status("auditor", "causal-retry-child")
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertEqual(blocked["reason"], "PREDECESSOR_FAILED")

        retried = self.inbox.retry("auditor", "causal-retry-parent")
        self.assertEqual(retried["state"], "QUEUED")
        retry_claim = self.inbox.worker_claim("auditor", "causal-retry-worker", 30)
        self.assertEqual(retry_claim["event_id"], "causal-retry-parent")
        completed = self.inbox.worker_process(
            "auditor", retry_claim["event_id"], retry_claim["worker_id"], retry_claim["lease_token"])
        self.assertEqual(completed["state"], "COMPLETED")
        awakened = self.inbox.status("auditor", "causal-retry-child")
        self.assertEqual(awakened["state"], "QUEUED")
        self.assertIsNone(awakened["reason"])

    def test_causal_child_keeps_explicit_wait_after_predecessor_recovers(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        parent = self.envelope(
            event_id="causal-explicit-parent", event_type="DataRequired",
            idempotency_key="causal-explicit-parent-key",
            payload={"requirement_id": "REQ-CAUSAL-EXPLICIT-PARENT", "entity_type": "product",
                     "entity_id": "P-CAUSAL-EXPLICIT-PARENT", "evidence_kind": "demand_actual", "details": {}})
        child = self.envelope(
            event_id="causal-explicit-child", event_type="DataRequired",
            idempotency_key="causal-explicit-child-key", causation_id="causal-explicit-parent",
            payload={"requirement_id": "REQ-CAUSAL-EXPLICIT-CHILD", "entity_type": "product",
                     "entity_id": "P-CAUSAL-EXPLICIT-CHILD", "evidence_kind": "demand_actual", "details": {}})
        other = self.envelope(
            event_id="causal-explicit-other", event_type="DataRequired",
            idempotency_key="causal-explicit-other-key",
            payload={"requirement_id": "REQ-CAUSAL-EXPLICIT-OTHER", "entity_type": "product",
                     "entity_id": "P-CAUSAL-EXPLICIT-OTHER", "evidence_kind": "demand_actual", "details": {}})
        self.inbox.enqueue_typed("operator", parent)
        self.inbox.enqueue_typed("operator", child)
        self.inbox.enqueue_typed("operator", other)
        edge = self.envelope(
            event_id="causal-explicit-edge", event_type="DependencyChanged",
            idempotency_key="causal-explicit-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "causal-explicit-other",
                     "dependent_event_id": "causal-explicit-child", "status": "COMPLETED"})
        self.inbox.enqueue_typed("reviewer", edge)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        claim = self.inbox.worker_claim("auditor", "causal-explicit-fail-worker", 30)
        self.assertEqual(claim["event_id"], "causal-explicit-parent")
        with patch.object(TypedEventHandlers, "execute", side_effect=ValueError("parent fails")):
            self.inbox.worker_process(
                "auditor", claim["event_id"], claim["worker_id"], claim["lease_token"])
        # The independent prerequisite is runnable; the child must remain blocked.
        other_claim = self.inbox.worker_claim("auditor", "causal-explicit-blocker", 30)
        self.assertEqual(other_claim["event_id"], "causal-explicit-other")
        self.assertEqual(self.inbox.worker_claim("auditor", "idle-worker", 30)["state"], "IDLE")
        self.assertEqual(self.inbox.status("auditor", "causal-explicit-child")["state"], "BLOCKED")
        self.assertEqual(self.inbox.retry("auditor", "causal-explicit-parent")["state"], "QUEUED")
        claim = self.inbox.worker_claim("auditor", "causal-explicit-retry", 30)
        self.assertEqual(claim["event_id"], "causal-explicit-parent")
        self.inbox.worker_process("auditor", claim["event_id"], claim["worker_id"], claim["lease_token"])
        waiting = self.inbox.status("auditor", "causal-explicit-child")
        self.assertEqual(waiting["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(waiting["reason"], "DEPENDENCY_NOT_SATISFIED")

    def test_retrying_terminal_mismatch_reopens_dependent_wait(self):
        from unittest.mock import patch
        from rc3.independent.typed_handlers import TypedEventHandlers
        prerequisite = self.envelope(
            event_id="retry-prerequisite", event_type="DataRequired",
            idempotency_key="retry-prerequisite-key",
            payload={"requirement_id": "REQ-RETRY-DEP", "entity_type": "product",
                     "entity_id": "P-RETRY-DEP", "evidence_kind": "demand_actual", "details": {}})
        dependent = self.envelope(
            event_id="retry-dependent", event_type="DataRequired",
            idempotency_key="retry-dependent-key",
            payload={"requirement_id": "REQ-RETRY-WAIT", "entity_type": "product",
                     "entity_id": "P-RETRY-WAIT", "evidence_kind": "demand_actual", "details": {}})
        self.inbox.enqueue_typed("operator", prerequisite)
        self.inbox.enqueue_typed("operator", dependent)
        edge = self.envelope(
            event_id="retry-edge", event_type="DependencyChanged",
            idempotency_key="retry-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "retry-prerequisite", "dependent_event_id": "retry-dependent",
                     "status": "COMPLETED"})
        self.inbox.enqueue_typed("reviewer", edge)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        with patch.object(TypedEventHandlers, "execute", side_effect=ValueError("forced retry failure")):
            self.assertEqual(self.inbox.step("auditor")["state"], "FAILED")
        self.assertEqual(self.inbox.status("auditor", "retry-dependent")["state"], "BLOCKED")
        retried = self.inbox.retry("auditor", "retry-prerequisite")
        self.assertEqual(retried["state"], "QUEUED")
        reopened = self.inbox.status("auditor", "retry-dependent")
        self.assertEqual(reopened["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(reopened["reason"], "DEPENDENCY_NOT_SATISFIED")

    def test_dependency_graph_inspection_and_cycle_rejection(self):
        for event_id, key, requirement in (
            ("dep-a", "dep-a-key", "REQ-A"), ("dep-b", "dep-b-key", "REQ-B")
        ):
            event = self.envelope(
                event_id=event_id, event_type="DataRequired", idempotency_key=key,
                priority=5,
                payload={"requirement_id": requirement, "entity_type": "product",
                         "entity_id": event_id, "evidence_kind": "demand_actual", "details": {}}
            )
            self.inbox.enqueue_typed("operator", event)
        edge = self.envelope(
            event_id="dep-edge-1", event_type="DependencyChanged",
            idempotency_key="dep-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "dep-a", "dependent_event_id": "dep-b",
                     "status": "COMPLETED", "reason": "causal prerequisite"}
        )
        self.inbox.enqueue_typed("reviewer", edge)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        inspected = self.inbox.dependency_inspect("auditor", "dep-b")
        self.assertEqual(inspected["dependencies"][0]["dependency_id"], "dep-a")
        cycle = self.envelope(
            event_id="dep-edge-cycle", event_type="DependencyChanged",
            idempotency_key="dep-edge-cycle-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "dep-b", "dependent_event_id": "dep-a",
                     "status": "COMPLETED", "reason": "must be rejected"}
        )
        self.inbox.enqueue_typed("reviewer", cycle)
        failed = self.inbox.step("auditor")
        self.assertEqual(failed["state"], "FAILED")
        self.assertIn("cycle", failed["reason"])

    def test_dependency_change_rejects_running_or_terminal_dependents(self):
        for state in ("RUNNING", "COMPLETED", "FAILED", "CANCELLED"):
            with self.subTest(state=state):
                dependency_id = "dep-target-" + state.lower()
                dependent_id = "dep-dependent-" + state.lower()
                dependency = self.envelope(
                    event_id=dependency_id, event_type="DataRequired",
                    idempotency_key=dependency_id + "-key", priority=9,
                    payload={"requirement_id": "REQ-" + state, "entity_type": "product",
                             "entity_id": dependency_id, "evidence_kind": "demand_actual",
                             "details": {}})
                dependent = self.envelope(
                    event_id=dependent_id, event_type="DataRequired",
                    idempotency_key=dependent_id + "-key", priority=9,
                    payload={"requirement_id": "REQ-DEP-" + state, "entity_type": "product",
                             "entity_id": dependent_id, "evidence_kind": "demand_actual",
                             "details": {}})
                self.inbox.enqueue_typed("operator", dependency)
                self.inbox.enqueue_typed("operator", dependent)
                with self.brain.db.transaction() as conn:
                    conn.execute("UPDATE workflow_inbox SET state=? WHERE event_id=?",
                                 (state, dependent_id))
                change = self.envelope(
                    event_id="dep-change-" + state.lower(),
                    event_type="DependencyChanged",
                    idempotency_key="dep-change-" + state.lower() + "-key",
                    actor_id="reviewer", priority=0,
                    payload={"dependency_id": dependency_id,
                             "dependent_event_id": dependent_id,
                             "status": "COMPLETED", "reason": "must precede execution"})
                self.inbox.enqueue_typed("reviewer", change)
                result = self.inbox.step("auditor")
                self.assertEqual(result["state"], "FAILED")
                self.assertIn("pending before dependency changes", result["reason"])
                self.assertEqual(self.brain.db.one(
                    "SELECT COUNT(*) AS n FROM event_dependencies WHERE event_id=?",
                    (dependent_id,))["n"], 0)

    def test_dependency_cycle_detection_includes_causal_predecessor_edges(self):
        parent = self.envelope(
            event_id="mixed-cycle-parent", event_type="DataRequired", idempotency_key="mixed-cycle-parent-key",
            payload={"requirement_id": "REQ-MIXED-PARENT", "entity_type": "product",
                     "entity_id": "P-MIXED-PARENT", "evidence_kind": "demand_actual", "details": {}})
        child = self.envelope(
            event_id="mixed-cycle-child", event_type="DataRequired", idempotency_key="mixed-cycle-child-key",
            causation_id="mixed-cycle-parent",
            payload={"requirement_id": "REQ-MIXED-CHILD", "entity_type": "product",
                     "entity_id": "P-MIXED-CHILD", "evidence_kind": "demand_actual", "details": {}})
        self.inbox.enqueue_typed("operator", parent)
        self.inbox.enqueue_typed("operator", child)
        cycle = self.envelope(
            event_id="mixed-cycle-edge", event_type="DependencyChanged",
            idempotency_key="mixed-cycle-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "mixed-cycle-child",
                     "dependent_event_id": "mixed-cycle-parent", "status": "COMPLETED"})
        self.inbox.enqueue_typed("reviewer", cycle)
        result = self.inbox.step("auditor")
        self.assertEqual(result["event_id"], "mixed-cycle-edge")
        self.assertEqual(result["state"], "FAILED")
        self.assertIn("dependency cycle", result["reason"])
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM event_dependencies WHERE event_id='mixed-cycle-parent' "
            "AND dependency_id='mixed-cycle-child'")["n"], 0)
        self.assertEqual(self.inbox.status("auditor", "mixed-cycle-parent")["state"], "QUEUED")
        self.assertEqual(self.inbox.status("auditor", "mixed-cycle-child")["state"], "QUEUED")

    def test_dependency_change_requires_nonblank_dependency_identifiers(self):
        valid = self.envelope(
            event_type="DependencyChanged", actor_id="reviewer",
            payload={"dependency_id": "dep-a", "dependent_event_id": "dep-b",
                     "status": "COMPLETED"})
        for field, value in (("dependency_id", ""), ("dependent_event_id", None),
                             ("dependent_event_id", " ")):
            with self.subTest(field=field, value=value):
                invalid = {**valid, "payload": {**valid["payload"], field: value}}
                with self.assertRaisesRegex(ValueError, "typed event payload identifier"):
                    validate_envelope(invalid, "A", "reviewer", "reviewer")

    def test_satisfied_dependency_does_not_wake_other_unsatisfied_dependencies(self):
        events = (
            ("multi-dep-a", "multi-dep-a-key", "REQ-MULTI-A"),
            ("multi-dep-b", "multi-dep-b-key", "REQ-MULTI-B"),
            ("multi-dep-dependent", "multi-dep-dependent-key", "REQ-MULTI-C"),
        )
        for event_id, key, requirement in events:
            self.inbox.enqueue_typed("operator", self.envelope(
                event_id=event_id, event_type="DataRequired", idempotency_key=key,
                priority=9,
                payload={"requirement_id": requirement, "entity_type": "product",
                         "entity_id": event_id, "evidence_kind": "demand_actual", "details": {}}))
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE workflow_inbox SET state='COMPLETED' WHERE event_id='multi-dep-a'")
        for event_id, dependency_id, key in (
            ("multi-dep-edge-b", "multi-dep-b", "multi-dep-edge-b-key"),
            ("multi-dep-edge-a", "multi-dep-a", "multi-dep-edge-a-key"),
        ):
            self.inbox.enqueue_typed("reviewer", self.envelope(
                event_id=event_id, event_type="DependencyChanged", idempotency_key=key,
                actor_id="reviewer", priority=0,
                payload={"dependency_id": dependency_id,
                         "dependent_event_id": "multi-dep-dependent",
                         "status": "COMPLETED", "reason": "all prerequisites required"}))
            self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        status = self.inbox.status("auditor", "multi-dep-dependent")
        self.assertEqual(status["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(status["reason"], "DEPENDENCY_NOT_SATISFIED")
        inspection = self.inbox.dependency_inspect("auditor", "multi-dep-dependent")
        self.assertEqual(len(inspection["dependencies"]), 2)
        self.assertEqual(
            sum(item["state"] == item["required_state"] for item in inspection["dependencies"]), 1)

    def test_waiting_dependency_wakes_after_prerequisite_completes(self):
        prerequisite = self.envelope(
            event_id="wake-prerequisite", event_type="DataRequired",
            idempotency_key="wake-prerequisite-key", priority=5,
            payload={"requirement_id": "REQ-WAKE-A", "entity_type": "product",
                     "entity_id": "P-A", "evidence_kind": "demand_actual", "details": {}}
        )
        dependent = self.envelope(
            event_id="wake-dependent", event_type="DataRequired",
            idempotency_key="wake-dependent-key", priority=5,
            payload={"requirement_id": "REQ-WAKE-B", "entity_type": "product",
                     "entity_id": "P-B", "evidence_kind": "demand_actual", "details": {}}
        )
        self.inbox.enqueue_typed("operator", prerequisite)
        self.inbox.enqueue_typed("operator", dependent)
        edge = self.envelope(
            event_id="wake-edge", event_type="DependencyChanged",
            idempotency_key="wake-edge-key", actor_id="reviewer", priority=0,
            payload={"dependency_id": "wake-prerequisite", "dependent_event_id": "wake-dependent",
                     "status": "COMPLETED", "reason": "wait for prerequisite"}
        )
        self.inbox.enqueue_typed("reviewer", edge)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        self.assertEqual(self.inbox.status("auditor", "wake-dependent")["state"],
                         "WAITING_FOR_DEPENDENCY")
        self.assertEqual(self.inbox.step("auditor")["event_id"], "wake-prerequisite")
        self.assertEqual(self.inbox.status("auditor", "wake-dependent")["state"], "QUEUED")
        self.assertEqual(self.inbox.step("auditor")["event_id"], "wake-dependent")
        self.assertEqual(self.inbox.status("auditor", "wake-dependent")["state"], "COMPLETED")

    def test_context_revision_query_returns_company_scoped_history(self):
        self.publish_product("P-9")
        changed = self.envelope(
            event_id="context-history-1", event_type="ContextVersionChanged",
            idempotency_key="context-history-key", actor_id="reviewer",
            payload={"dimension": "product", "revision": 1,
                     "entity_type": "product", "entity_id": "P-9", "reason": "price changed"}
        )
        self.inbox.enqueue_typed("reviewer", changed)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        history = self.inbox.context_revision("auditor", "product", "product", "P-9")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["revision"], 1)

    def test_case_submitted_creates_real_accountability_case(self):
        evidence = self.brain.ingest("operator", "inventory", "fixture", [{
            "company": "A", "product": "P-CASE", "day": "2026-12-01",
            "on_hand": "12", "average_daily_demand": "5",
            "demand_sd_daily": "1", "lead_time_days": "3"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        decision = self.brain.recommend("operator", evidence)
        event = self.envelope(
            event_id="case-real-1", event_type="CaseSubmitted",
            idempotency_key="case-real-key",
            payload={"decision_id": decision["decision_id"], "owner": "operator",
                     "department": "operations", "due_day": "2026-12-20",
                     "objective": "MINIMUM", "target": "10"}
        )
        self.inbox.enqueue_typed("operator", event)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        case_id = result["receipt"]["case_id"]
        case = self.brain.db.one("SELECT * FROM management_cases WHERE id=?", (case_id,))
        self.assertEqual(case["decision_id"], decision["decision_id"])
        self.assertEqual(case["state"], "ASSIGNED")

    def test_decision_approval_and_execution_events_use_existing_workflow(self):
        evidence = self.brain.ingest("operator", "inventory", "fixture", [{
            "company": "A", "product": "P-WF", "day": "2026-12-01",
            "on_hand": "12", "average_daily_demand": "5",
            "demand_sd_daily": "1", "lead_time_days": "3"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        from rc3.independent.workflow import DecisionWorkflow
        workflow = DecisionWorkflow(self.brain)
        workflow.apply("operator", "wf-draft", "WF-TYPED", 0, "draft",
                       {"evidence_id": evidence, "kind": "inventory"})
        workflow.apply("operator", "wf-evaluate", "WF-TYPED", 1, "evaluate")
        workflow.apply("operator", "wf-recommend", "WF-TYPED", 2, "recommend")
        approved = self.envelope(
            event_id="wf-approve-typed", event_type="DecisionApproved",
            idempotency_key="wf-approve-key", actor_id="reviewer",
            payload={"workflow_id": "WF-TYPED", "expected_revision": 3}
        )
        self.inbox.enqueue_typed("reviewer", approved)
        approval = self.inbox.step("auditor")
        self.assertEqual(approval["state"], "COMPLETED")
        self.assertEqual(approval["receipt"]["workflow"]["state"], "APPROVED")
        executed = self.envelope(
            event_id="wf-execute-typed", event_type="DecisionExecuted",
            idempotency_key="wf-execute-key",
            payload={"workflow_id": "WF-TYPED", "expected_revision": 4,
                     "execution_ref": "FIXTURE-EXEC-1"}
        )
        self.inbox.enqueue_typed("operator", executed)
        execution = self.inbox.step("auditor")
        self.assertEqual(execution["state"], "COMPLETED")
        self.assertEqual(execution["receipt"]["workflow"]["state"], "EXECUTED")

    def test_typed_events_cover_draft_evaluate_recommend_and_approval(self):
        evidence = self.brain.ingest("operator", "inventory", "typed-lifecycle-fixture", [{
            "company": "A", "product": "P-TYPED-LIFECYCLE", "day": "2026-12-01",
            "on_hand": "12", "average_daily_demand": "5",
            "demand_sd_daily": "1", "lead_time_days": "3"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        events = [
            ("DecisionDrafted", "typed-draft", "operator", 0,
             {"workflow_id": "WF-TYPED-LIFECYCLE", "expected_revision": 0,
              "evidence_id": evidence, "kind": "inventory"}),
            ("DecisionEvaluated", "typed-evaluate", "operator", 1,
             {"workflow_id": "WF-TYPED-LIFECYCLE", "expected_revision": 1}),
            ("DecisionRecommended", "typed-recommend", "operator", 2,
             {"workflow_id": "WF-TYPED-LIFECYCLE", "expected_revision": 2}),
            ("DecisionApproved", "typed-approve", "reviewer", 3,
             {"workflow_id": "WF-TYPED-LIFECYCLE", "expected_revision": 3}),
        ]
        expected = ["DRAFT", "EVALUATED", "RECOMMENDED", "APPROVED"]
        for index, (kind, event_id, actor, revision, payload) in enumerate(events):
            event = self.envelope(event_id=event_id, event_type=kind,
                                  idempotency_key=event_id + "-key", actor_id=actor,
                                  payload=payload)
            self.inbox.enqueue_typed(actor, event)
            result = self.inbox.step("auditor")
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["receipt"]["workflow"]["state"], expected[index])
            self.assertEqual(result["receipt"]["workflow"]["revision"], revision + 1)

    def test_outcome_recorded_and_measured_events_use_case_and_decision_engines(self):
        evidence = self.brain.ingest("operator", "inventory", "fixture", [{
            "company": "A", "product": "P-OUT", "day": "2026-12-01",
            "on_hand": "12", "average_daily_demand": "5",
            "demand_sd_daily": "1", "lead_time_days": "3"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        from rc3.independent.workflow import DecisionWorkflow
        workflow = DecisionWorkflow(self.brain)
        workflow.apply("operator", "out-draft", "WF-OUT", 0, "draft",
                       {"evidence_id": evidence, "kind": "inventory"})
        workflow.apply("operator", "out-evaluate", "WF-OUT", 1, "evaluate")
        workflow.apply("operator", "out-recommend", "WF-OUT", 2, "recommend")
        approved = self.envelope(
            event_id="out-approve", event_type="DecisionApproved",
            idempotency_key="out-approve-key", actor_id="reviewer",
            payload={"workflow_id": "WF-OUT", "expected_revision": 3}
        )
        self.inbox.enqueue_typed("reviewer", approved)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        workflow_row = self.brain.db.one("SELECT decision_id FROM decision_workflows WHERE id='WF-OUT'")
        from rc3.independent.operations import Cases
        case = Cases(self.brain).create("operator", workflow_row["decision_id"], "operator",
                                        "operations", "2026-12-20", "MINIMUM", "10")
        Cases(self.brain).change("reviewer", case["case_id"], "approve")
        executed = self.envelope(
            event_id="out-execute", event_type="DecisionExecuted",
            idempotency_key="out-execute-key",
            payload={"workflow_id": "WF-OUT", "expected_revision": 4,
                     "execution_ref": "OUT-EXEC-1"}
        )
        self.inbox.enqueue_typed("operator", executed)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")
        actual = self.brain.ingest("operator", "outcome", "fixture", [{
            "company": "A", "product": "P-OUT", "day": "2026-12-10",
            "expected": "10", "actual": "12"
        }], {"company": "company", "product": "product", "day": "day",
             "expected": "expected", "actual": "actual"}, "2026-12-13")["records"][0]["id"]
        recorded = self.envelope(
            event_id="out-recorded", event_type="OutcomeRecorded",
            idempotency_key="out-recorded-key",
            payload={"decision_id": workflow_row["decision_id"], "case_id": case["case_id"],
                     "outcome_id": actual}
        )
        self.inbox.enqueue_typed("operator", recorded)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["receipt"]["state"], "MEASURED")
        Cases(self.brain).change("reviewer", case["case_id"], "close")
        measured = self.envelope(
            event_id="out-measured", event_type="DecisionOutcomeMeasured",
            idempotency_key="out-measured-key", actor_id="reviewer",
            payload={"workflow_id": "WF-OUT", "expected_revision": 5, "case_id": case["case_id"]}
        )
        self.inbox.enqueue_typed("reviewer", measured)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["receipt"]["workflow"]["state"], "OUTCOME_EVALUATED")

    def test_decision_rejected_event_preserves_reason_and_rejects_workflow(self):
        evidence = self.brain.ingest("operator", "inventory", "fixture", [{
            "company": "A", "product": "P-REJ", "day": "2026-12-01",
            "on_hand": "12", "average_daily_demand": "5",
            "demand_sd_daily": "1", "lead_time_days": "3"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        from rc3.independent.workflow import DecisionWorkflow
        workflow = DecisionWorkflow(self.brain)
        workflow.apply("operator", "rej-draft", "WF-REJ", 0, "draft",
                       {"evidence_id": evidence, "kind": "inventory"})
        workflow.apply("operator", "rej-evaluate", "WF-REJ", 1, "evaluate")
        workflow.apply("operator", "rej-recommend", "WF-REJ", 2, "recommend")
        rejected = self.envelope(
            event_id="wf-reject-typed", event_type="DecisionRejected",
            idempotency_key="wf-reject-key", actor_id="reviewer",
            payload={"workflow_id": "WF-REJ", "expected_revision": 3,
                     "reason": "insufficient commercial justification"}
        )
        self.inbox.enqueue_typed("reviewer", rejected)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["receipt"]["workflow"]["state"], "REJECTED")
        self.assertEqual(result["receipt"]["rejection_reason"],
                         "insufficient commercial justification")

    def test_decision_superseded_event_requires_approved_same_entity_replacement(self):
        evidence = self.brain.ingest("operator", "inventory", "supersession-fixture", [{
            "company": "A", "product": "P-SUPERSEDE", "day": "2026-12-01",
            "on_hand": "12", "average_daily_demand": "5",
            "demand_sd_daily": "1", "lead_time_days": "3"
        }], {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
           "2026-12-13")["records"][0]["id"]
        from rc3.independent.workflow import DecisionWorkflow
        workflow = DecisionWorkflow(self.brain)
        for workflow_id, prefix in (("WF-OLD", "old"), ("WF-NEW", "new")):
            workflow.apply("operator", prefix + "-draft", workflow_id, 0, "draft",
                           {"evidence_id": evidence, "kind": "inventory"})
            workflow.apply("operator", prefix + "-evaluate", workflow_id, 1, "evaluate")
            workflow.apply("operator", prefix + "-recommend", workflow_id, 2, "recommend")
        workflow.apply("reviewer", "new-approve", "WF-NEW", 3, "approve")
        event = self.envelope(
            event_id="wf-superseded-typed", event_type="DecisionSuperseded",
            idempotency_key="wf-superseded-key", actor_id="reviewer",
            payload={"workflow_id": "WF-OLD", "expected_revision": 3,
                     "replacement_id": "WF-NEW"}
        )
        self.inbox.enqueue_typed("reviewer", event)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["receipt"]["workflow"]["state"], "SUPERSEDED")
        self.assertEqual(result["receipt"]["workflow"]["replacement_id"], "WF-NEW")

    def test_policy_and_evidence_conflict_events_read_existing_governed_conflict(self):
        mapping = {"company": "company", "product": "product", "day": "day",
                   "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
                   "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"}
        first = {"company": "A", "product": "P-CONFLICT", "day": "2026-12-01",
                 "on_hand": "12", "average_daily_demand": "5",
                 "demand_sd_daily": "1", "lead_time_days": "3"}
        second = {**first, "on_hand": "99"}
        self.brain.ingest("operator", "inventory", "source-one", [first], mapping, "2026-12-13")
        self.brain.ingest("operator", "inventory", "source-two", [second], mapping, "2026-12-13")
        from rc3.independent.reconciliation import Reconciliation
        conflicts = Reconciliation(self.brain).list("reviewer")
        self.assertTrue(conflicts)
        conflict_id = conflicts[0]["conflict_id"]
        for event_type, event_id in (("PolicyConflictDetected", "policy-conflict-event"),
                                     ("EvidenceConflictDetected", "evidence-conflict-event")):
            event = self.envelope(
                event_id=event_id, event_type=event_type,
                idempotency_key=event_id + "-key", actor_id="reviewer",
                payload={"conflict_id": conflict_id, "reason": "conflicting source values"}
            )
            self.inbox.enqueue_typed("reviewer", event)
            result = self.inbox.step("auditor")
            self.assertEqual(result["state"], "COMPLETED")
            self.assertEqual(result["receipt"]["conflict_id"], conflict_id)

    def test_forecast_requested_routes_to_real_forecast_engine(self):
        evidence = self.brain.ingest("operator", "demand_actual", "fixture", [
            {"company": "A", "product": "P-1", "day": "2026-12-01", "units": "2"},
            {"company": "A", "product": "P-1", "day": "2026-12-02", "units": "4"},
            {"company": "A", "product": "P-1", "day": "2026-12-03", "units": "6"},
        ], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"]
        event = self.envelope(payload={
            "evidence_ids": [row["id"] for row in evidence],
            "window": 2, "horizon": 1
        })
        self.inbox.enqueue_typed("operator", event)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["event_type"], "ForecastRequested")
        self.assertIsNotNone(result["receipt"]["forecast_version"])

    def test_typed_event_integrity_accepts_unchanged_envelope(self):
        evidence = self.brain.ingest("operator", "demand_actual", "fixture", [
            {"company": "A", "product": "P-1", "day": "2026-12-01", "units": "2"},
            {"company": "A", "product": "P-1", "day": "2026-12-02", "units": "4"},
            {"company": "A", "product": "P-1", "day": "2026-12-03", "units": "6"},
        ], {"company": "company", "product": "product", "day": "day", "units": "units"},
           "2026-12-13")["records"]
        event = self.envelope(payload={"evidence_ids": [r["id"] for r in evidence],
                                       "window": 2, "horizon": 1})
        self.inbox.enqueue_typed("operator", event)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")

    def test_tampered_typed_event_payload_fails_integrity(self):
        import json
        self.inbox.enqueue_typed("operator", self.envelope())
        row = self.brain.db.one("SELECT request FROM workflow_inbox WHERE event_id=?",
                                ("forecast-event-1",))
        body = json.loads(row["request"])
        body["payload"]["window"] = 99
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE workflow_inbox SET request=? WHERE event_id=?",
                         (json.dumps(body, sort_keys=True, separators=(",", ":")),
                          "forecast-event-1"))
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.inbox.step("auditor")

    def test_worker_and_step_block_cross_company_predecessor_reference(self):
        parent = self.envelope(
            event_id="foreign-company-parent", idempotency_key="foreign-company-parent-key")
        child = self.envelope(
            event_id="foreign-company-child", idempotency_key="foreign-company-child-key",
            causation_id="foreign-company-parent")
        self.inbox.enqueue_typed("operator", parent)
        self.inbox.enqueue_typed("operator", child)
        with self.brain.db.transaction() as conn:
            conn.execute("UPDATE workflow_inbox SET company='B' WHERE event_id=?",
                         ("foreign-company-parent",))
        claimed = self.inbox.worker_claim("auditor", "foreign-company-worker", 30)
        self.assertEqual(claimed["state"], "IDLE")
        blocked = self.inbox.status("auditor", "foreign-company-child")
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertEqual(blocked["reason"], "PREDECESSOR_UNAVAILABLE")
        self.assertEqual(self.inbox.step("auditor")["state"], "IDLE")

    def test_worker_and_step_block_orphaned_explicit_dependency(self):
        dependent = self.envelope(
            event_id="orphan-dependency-child", idempotency_key="orphan-dependency-child-key")
        self.inbox.enqueue_typed("operator", dependent)
        connection = self.brain.db.connection
        connection.execute("PRAGMA foreign_keys=OFF")
        try:
            with self.brain.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO event_dependencies(event_id,dependency_id,company,required_state,created_at) "
                    "VALUES(?,?,?,?,?)",
                    ("orphan-dependency-child", "missing-prerequisite", "A", "COMPLETED",
                     "2026-12-16T00:00:00Z"))
        finally:
            connection.execute("PRAGMA foreign_keys=ON")
        claimed = self.inbox.worker_claim("auditor", "orphan-dependency-worker", 30)
        self.assertEqual(claimed["state"], "IDLE")
        blocked = self.inbox.status("auditor", "orphan-dependency-child")
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertEqual(blocked["reason"], "DEPENDENCY_REFERENCE_INVALID")
        self.assertEqual(self.inbox.step("auditor")["state"], "IDLE")

    def test_typed_event_security_columns_cannot_be_rebound(self):
        self.inbox.enqueue_typed("operator", self.envelope())
        for column, value in (("company", "B"), ("actor", "reviewer"),
                              ("predecessor_id", "foreign-parent")):
            with self.subTest(column=column):
                with self.brain.db.transaction() as conn:
                    conn.execute(f"UPDATE workflow_inbox SET {column}=? WHERE event_id=?",
                                 (value, "forecast-event-1"))
                if column == "actor":
                    with self.assertRaisesRegex(ValueError, "integrity"):
                        self.inbox.step("auditor")
                else:
                    # A foreign-company or missing-predecessor row is never claimed.
                    self.assertEqual(self.inbox.step("auditor")["state"], "IDLE")
                with self.brain.db.transaction() as conn:
                    conn.execute(f"UPDATE workflow_inbox SET {column}=? WHERE event_id=?",
                                 ({"company":"A","actor":"operator",
                                   "predecessor_id":None}[column], "forecast-event-1"))


    def publish_product(self, product):
        from rc3.independent.context import EnterpriseContext

        context = EnterpriseContext(self.brain)
        created = context.create(
            "operator", "A", "product", {"sku": product},
            entity_type="product", entity_id=product,
            expected_revision=0, reason="typed event fixture")
        context.approve("reviewer", "A", created["snapshot_id"], reason="independent review")
        context.publish("auditor", "A", created["snapshot_id"],
                        expected_active_revision=0, reason="publish fixture")

    def test_context_version_changed_is_notification_only_and_requires_active_publication(self):
        self.publish_product("P-CONTEXT")
        before = self.brain.db.one(
            "SELECT COUNT(*) AS n FROM context_revisions")["n"]
        event = self.envelope(
            event_id="context-published-notification",
            event_type="ContextVersionChanged", actor_id="reviewer",
            idempotency_key="context-published-notification-key",
            payload={"dimension": "product", "revision": 1,
                     "entity_type": "product", "entity_id": "P-CONTEXT",
                     "reason": "published"})
        self.inbox.enqueue_typed("reviewer", event)
        result = self.inbox.step("auditor")
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM context_revisions")["n"], before)

        stale = self.envelope(
            event_id="context-unpublished-revision",
            event_type="ContextVersionChanged", actor_id="reviewer",
            idempotency_key="context-unpublished-revision-key",
            payload={"dimension": "product", "revision": 2,
                     "entity_type": "product", "entity_id": "P-CONTEXT"})
        self.inbox.enqueue_typed("reviewer", stale)
        rejected = self.inbox.step("auditor")
        self.assertEqual(rejected["state"], "FAILED")
        self.assertIn("actively published revision", rejected["reason"])
        self.assertEqual(self.brain.db.one(
            "SELECT COUNT(*) AS n FROM context_revisions")["n"], before)
        active = self.brain.db.one(
            "SELECT revision FROM active_enterprise_context "
            "WHERE company='A' AND dimension='product' "
            "AND entity_type='product' AND entity_id='P-CONTEXT'")
        self.assertEqual(active["revision"], 1)

    def test_context_version_changed_contract_rejects_zero_revision_and_partial_entity(self):
        valid = self.envelope(
            event_type="ContextVersionChanged", actor_id="reviewer",
            payload={"dimension": "product", "revision": 1})
        with self.assertRaisesRegex(ValueError, "positive integer"):
            validate_envelope(
                {**valid, "payload": {**valid["payload"], "revision": 0}},
                "A", "reviewer", "reviewer")
        with self.assertRaisesRegex(ValueError, "supplied together"):
            validate_envelope(
                {**valid, "payload": {**valid["payload"], "entity_type": "product"}},
                "A", "reviewer", "reviewer")
        with self.assertRaisesRegex(ValueError, "unsupported context dimension"):
            validate_envelope(
                {**valid, "payload": {**valid["payload"], "dimension": "unknown"}},
                "A", "reviewer", "reviewer")


    def test_data_arrived_does_not_fulfil_requirement_when_source_authority_fails(self):
        from unittest.mock import patch

        required = self.envelope(
            event_id="data-required-authority-gate",
            event_type="DataRequired",
            payload={"requirement_id": "REQ-AUTH-1", "entity_type": "product",
                     "entity_id": "P-AUTH-1", "evidence_kind": "inventory"})
        self.inbox.enqueue_typed("operator", required)
        self.assertEqual(self.inbox.step("auditor")["state"], "COMPLETED")

        evidence = self.brain.ingest(
            "operator", "inventory", "authority-gate-fixture",
            [{"company": "A", "product": "P-AUTH-1", "day": "2026-12-01",
              "on_hand": "10", "average_daily_demand": "2",
              "demand_sd_daily": "1", "lead_time_days": "3"}],
            {"company": "company", "product": "product", "day": "day",
             "on_hand": "on_hand", "average_daily_demand": "average_daily_demand",
             "demand_sd_daily": "demand_sd_daily", "lead_time_days": "lead_time_days"},
            "2026-12-13")["records"][0]["id"]
        arrived = self.envelope(
            event_id="data-arrived-authority-denied", idempotency_key="arrived-denied",
            event_type="DataArrived",
            payload={"requirement_id": "REQ-AUTH-1", "evidence_id": evidence,
                     "evidence_kind": "inventory"})
        with patch("rc3.independent.typed_handlers.require_authority",
                   side_effect=PermissionError("approved signed evidence required")):
            self.inbox.enqueue_typed("operator", arrived)
            result = self.inbox.step("auditor")

        self.assertEqual(result["state"], "FAILED")
        requirement = self.brain.db.one(
            "SELECT state,evidence_id FROM data_requirements WHERE requirement_id='REQ-AUTH-1'")
        self.assertEqual(requirement["state"], "OPEN")
        self.assertIsNone(requirement["evidence_id"])
