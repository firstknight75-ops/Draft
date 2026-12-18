from base64 import b64encode
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from rc3.independent.__main__ import invoke
from rc3.independent.authority import ingest_signed
from rc3.independent.data import stable
from rc3.independent.quality import RUBRIC
from rc3.independent.store import Brain
from rc3.independent.context import EnterpriseContext


class IntelligenceV7(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.roles = {"op": "operator", "rev": "reviewer", "audit": "auditor"}
        self.brain = Brain(self.path, self.roles, initialize=True, company="A")
        self.addCleanup(self.brain.db.close)

    def call(self, operation, actor="op", **kwargs):
        return invoke(self.brain, actor, operation, kwargs, _governed=True)

    def ingest(self, kind, **fields):
        return self.call("ingest", kind=kind, source="fixture", rows=[fields],
                         mapping={x: x for x in fields}, as_of="2026-12-12")["records"][0]["id"]

    def inventory(self):
        return self.ingest("inventory", company="A", product="P", day="2026-12-01",
                           on_hand="12", average_daily_demand="5", demand_sd_daily="1", lead_time_days="3")


    def test_strategic_evaluation_fails_closed_on_incomplete_enterprise_context(self):
        context = EnterpriseContext(self.brain)
        created = context.create("op", "A", "company", {"name": "Company A"},
                                 expected_revision=0, reason="acceptance fixture")
        context.approve("rev", "A", created["snapshot_id"], reason="independent review")
        context.publish("audit", "A", created["snapshot_id"],
                        expected_active_revision=0, reason="publish company context")
        assessment = context.assess_completeness("op", "A", [
            {"dimension": "company", "required_fields": ["name", "currency"], "critical": True}
        ])
        evidence = self.inventory()
        objective = {"unit": "IQD", "horizon": "2027", "direction": "maximize",
                     "reference": "100", "scale": "100", "weight": "1", "priority": 0,
                     "minimum": None, "maximum": None}
        alternatives = {
            "A": {"effects": {"margin": "10"}, "evidence_ids": [evidence], "assumptions": ["fixture"]},
            "B": {"effects": {"margin": "20"}, "evidence_ids": [evidence], "assumptions": ["fixture"]},
        }
        with self.assertRaisesRegex(ValueError, "incomplete critical enterprise context"):
            self.call("strategic_evaluate", company="A", strategy={"margin": objective},
                      alternatives=alternatives, context_assessment_version=assessment["version"])

        decisions = {
            "A": {"value": "60", "attention": "1", "resources": {"crew": "1"},
                  "requires": [], "evidence_ids": [evidence]},
            "B": {"value": "90", "attention": "1", "resources": {"crew": "1"},
                  "requires": [], "evidence_ids": [evidence]},
        }
        with self.assertRaisesRegex(ValueError, "portfolio blocked by incomplete critical enterprise context"):
            self.call("portfolio_evaluate", company="A", horizon="2027", unit="IQD",
                      capacity={"crew": "1"}, decisions=decisions, conflicts=[],
                      context_assessment_version=assessment["version"])

        revised = context.create("op", "A", "company", {"name": "Company A", "currency": "IQD"},
                                 expected_revision=1, reason="complete required context")
        context.approve("rev", "A", revised["snapshot_id"], reason="independent review")
        context.publish("audit", "A", revised["snapshot_id"],
                        expected_active_revision=1, reason="publish complete context")
        complete = context.assess_completeness("op", "A", [
            {"dimension": "company", "required_fields": ["name", "currency"], "critical": True}
        ])
        self.assertEqual(complete["result"]["decision_eligibility"], "ELIGIBLE_FOR_CONTEXT_USE")
        self.brain.require_enterprise_context = True
        with self.assertRaisesRegex(ValueError, "requires a current enterprise context assessment"):
            self.call("strategic_evaluate", company="A", strategy={"margin": objective},
                      alternatives=alternatives)
        with self.assertRaisesRegex(ValueError, "requires a current enterprise context assessment"):
            self.call("portfolio_evaluate", company="A", horizon="2027", unit="IQD",
                      capacity={"crew": "1"}, decisions=decisions, conflicts=[])
        strategic = self.call("strategic_evaluate", company="A", strategy={"margin": objective},
                              alternatives=alternatives,
                              context_assessment_version=complete["version"])
        strategic_explanation = self.call("strategic_explain", version=strategic["version"])
        self.assertEqual(strategic["result"]["context_eligibility"], "VERIFIED")
        self.assertEqual(strategic_explanation["context_assessment_version"], complete["version"])
        self.assertEqual(strategic_explanation["context_eligibility"], "VERIFIED")
        portfolio = self.call("portfolio_evaluate", company="A", horizon="2027", unit="IQD",
                              capacity={"crew": "1"}, decisions=decisions, conflicts=[],
                              context_assessment_version=complete["version"])
        portfolio_explanation = self.call("portfolio_explain", version=portfolio["version"])
        self.assertEqual(portfolio["result"]["context_eligibility"], "VERIFIED")
        self.assertEqual(portfolio_explanation["context_assessment_version"], complete["version"])
        self.assertEqual(portfolio_explanation["context_eligibility"], "VERIFIED")

    def test_performance_reconciles_and_separates_currencies(self):
        ids = [self.ingest("performance", company="A", product="P", day="2026-12-01", site="HQ",
                           channel="retail", currency=currency, units="10", planned_units="12",
                           revenue=revenue, planned_revenue="50", cost="20", planned_cost="25")
               for currency, revenue in [("IQD", "40"), ("USD", "70")]]
        result = self.call("performance_analyze", company="A", dimensions=["site", "channel"], evidence_ids=ids)
        self.assertEqual(result["result"]["totals"]["IQD"]["profit_variance"], "-5")
        bridge = result["result"]["totals"]["IQD"]["revenue_bridge"]
        self.assertEqual(sum(Decimal(bridge[k]) for k in ("volume", "price", "interaction",
                                                          "unallocated_zero_volume", "rounding")), -10)
        self.assertEqual(result["result"]["totals"]["USD"]["profit_variance"], "25")
        self.assertEqual(result, self.call("performance_analyze", company="A", dimensions=["channel", "site"], evidence_ids=ids[::-1]))
        self.assertEqual(result, self.call("intelligence_snapshot", version=result["version"]))
        with self.assertRaises(PermissionError):
            self.call("performance_analyze", company="B", dimensions=[], evidence_ids=ids)

    def test_lexicographic_alignment_and_hard_constraints(self):
        evidence = self.inventory()
        def objective(unit, reference, priority, minimum=None):
            return {"unit": unit, "horizon": "2027", "direction": "maximize", "reference": reference,
                    "scale": "10", "weight": "1", "priority": priority, "minimum": minimum, "maximum": None}

        def alternative(**effects):
            return {"effects": effects, "evidence_ids": [evidence], "assumptions": ["Scenario input"]}

        result = self.call("strategic_evaluate", company="A",
                           strategy={"margin": objective("percentage points", "10", 0, "10"),
                                     "sales": objective("cartons", "100", 1)},
                           alternatives={"unsafe": alternative(margin="9", sales="10000"),
                                         "missing": alternative(sales="1000"),
                                         "a": alternative(margin="11", sales="150"),
                                         "b": alternative(margin="12", sales="101")})
        explanation = self.call("strategic_explain", version=result["version"])
        self.assertEqual(explanation["recommendation"], "b")
        self.assertEqual(explanation["alternatives"][0]["evidence_ids"], [evidence])
        self.assertTrue(explanation["approval_required"])
        result = result["result"]
        self.assertEqual(result["ranking"], ["b", "a"])
        self.assertEqual({row["alternative"]: row["status"] for row in result["alternatives"]},
                         {"a": "FEASIBLE", "b": "FEASIBLE", "missing": "INSUFFICIENT", "unsafe": "INFEASIBLE"})

    def test_portfolio_conflicts_dependencies_and_opportunity_cost(self):
        evidence = self.inventory()
        def option(value, capacity, requires=()):
            return {"value": value, "attention": value, "resources": {"crew": capacity},
                    "requires": list(requires), "evidence_ids": [evidence]}
        inputs = {"company": "A", "horizon": "2027-Q1", "unit": "IQD", "capacity": {"crew": 2},
                  "decisions": {"A": option(60, 2), "B": option(50, 1), "C": option(40, 1, ("B",))},
                  "conflicts": [["A", "C"]]}
        inputs["decisions"]["A"].update({"strategic_priority": 90, "strategic_alignment": "0.95"})
        inputs["decisions"]["B"].update({"strategic_priority": 70, "strategic_alignment": "0.80"})
        inputs["decisions"]["C"].update({"strategic_priority": 60, "strategic_alignment": "0.75"})
        result = self.call("portfolio_evaluate", **inputs)["result"]
        self.assertEqual(result["allocation"], {"value": "90", "decisions": ["B", "C"]})
        self.assertEqual(result["dependency_order"], ["B", "C"])
        self.assertEqual(result["opportunities"]["A"]["opportunity_cost"], "30")
        self.assertEqual(result["opportunities"]["A"]["displaced_decisions"], ["B", "C"])
        self.assertEqual(result["strategic_priority_order"], ["A", "B", "C"])
        self.assertEqual(result["strategic_alignment_order"], ["A", "B", "C"])
        self.assertTrue(result["strategic_priority_complete"])
        self.assertTrue(result["strategic_alignment_complete"])
        with self.assertRaisesRegex(ValueError, "duplicate conflict pair"):
            self.call("portfolio_evaluate", **{**inputs, "conflicts": [["A", "C"], ["C", "A"]]})
        inputs["decisions"]["B"]["requires"] = ["C"]
        blocked = self.call("portfolio_evaluate", **inputs)["result"]
        self.assertEqual(blocked["status"], "BLOCKED_DEPENDENCY_CYCLE")
        self.assertEqual(blocked["strategic_priority_order"], ["A", "B", "C"])
        self.assertEqual(blocked["strategic_alignment_order"], ["A", "B", "C"])

    def test_portfolio_strategy_alignment_is_derived_from_approved_scenario(self):
        evidence = self.inventory()
        strategy = {
            "margin": {"unit": "percentage points", "horizon": "2027-Q1", "direction": "maximize",
                       "reference": "10", "scale": "10", "weight": "0.6", "priority": 90,
                       "minimum": None, "maximum": None, "alignment": "ALIGNS"},
            "service": {"unit": "percentage points", "horizon": "2027-Q1", "direction": "maximize",
                        "reference": "10", "scale": "10", "weight": "0.4", "priority": 90,
                        "minimum": None, "maximum": None, "alignment": "COMPETES",
                        "scope": "DEPARTMENT", "department": "Sales", "parent_objective": "margin"}
        }
        alternatives = {
            "base": {"effects": {"margin": "10", "service": "10"},
                     "evidence_ids": [evidence], "assumptions": ["Unapproved baseline"]},
            "growth": {"effects": {"margin": "12", "service": "8"},
                       "evidence_ids": [evidence], "assumptions": ["Unapproved alternative"]}
        }
        unapproved = self.call("strategic_evaluate", company="A", strategy=strategy,
                               alternatives=alternatives)
        linked = {"D1": {"value": "100", "attention": "1", "resources": {"crew": "1"},
                         "requires": [], "evidence_ids": [evidence], "objective_ids": ["margin"]},
                  "D2": {"value": "80", "attention": "1", "resources": {"crew": "1"},
                         "requires": [], "evidence_ids": [evidence], "objective_ids": ["service"],
                         "department": "Sales"}}
        with self.assertRaisesRegex(PermissionError, "approved strategic scenario"):
            self.call("portfolio_evaluate", company="A", horizon="2027-Q1", unit="IQD",
                      capacity={"crew": "2"}, decisions=linked, conflicts=[],
                      strategy_snapshot_id=unapproved["version"])
        policy = self.call("policy_approve", "rev", company="A", kind="strategic_alignment",
                           definition={"strategy": strategy, "constraints": []},
                           approval_reference="BOARD-STRATEGY-2027-Q1")
        scenario = self.call("strategic_evaluate", company="A", strategy=strategy,
                             alternatives=alternatives, policy_version=policy["policy_version"])
        self.assertTrue(scenario["result"]["recommendation_eligible_by_horizon"]["2027-Q1"])
        decisions = linked
        portfolio = self.call("portfolio_evaluate", company="A", horizon="2027-Q1", unit="IQD",
                              capacity={"crew": "2"}, decisions=decisions, conflicts=[],
                              strategy_snapshot_id=scenario["version"])
        result = portfolio["result"]
        self.assertEqual(result["strategic_priority_order"], ["D1", "D2"])
        self.assertEqual(result["strategic_alignment_order"], ["D1", "D2"])
        self.assertEqual(result["strategic_alignment_scores"]["D1"], "1")
        self.assertEqual(result["strategic_alignment_scores"]["D2"], "0")
        self.assertEqual(result["strategic_objective_traceability"]["D2"]["objectives"][0]["alignment"],
                         "COMPETES")
        self.assertEqual(result["strategy_snapshot_id"], scenario["version"])
        with self.assertRaisesRegex(ValueError, "must come from the approved scenario"):
            altered = {key: dict(value) for key, value in decisions.items()}
            altered["D1"]["strategic_alignment"] = "0.99"
            self.call("portfolio_evaluate", company="A", horizon="2027-Q1", unit="IQD",
                      capacity={"crew": "2"}, decisions=altered, conflicts=[],
                      strategy_snapshot_id=scenario["version"])

    def test_linear_and_weekly_business_forecasting(self):
        ids = [self.ingest("business_actual", company="A", product="P", day=f"2026-12-{i:02d}",
                           metric="revenue", unit="IQD", units=str(i * 10)) for i in range(1, 10)]
        inputs = {"evidence_ids": ids[:8], "horizon": 1, "kind": "business_actual"}
        trend = self.call("forecast_create", **inputs, window=4, model="linear-trend-daily/v1")
        seasonal = self.call("forecast_create", **inputs, window=7, model="weekly-seasonal-naive/v1")
        self.assertEqual(trend["backtest"]["mae"], "0")
        self.assertEqual(self.call("forecast_score", version=trend["version"], evidence_ids=ids[8:])["metrics"]["mae"], "0")
        self.assertEqual(seasonal["forecast"][0]["units"], "20")

    def test_forecast_model_approval_publication_and_rollback(self):
        ids = [self.ingest("demand_actual", company="A", product="P",
                           day=f"2026-12-{i:02d}", units=str(i * 10)) for i in range(1, 8)]
        options = {"evidence_ids": ids, "horizon": 2, "window": 3}
        initial = self.call("forecast_operational", **options)
        better = self.call("forecast_create", **options, model="linear-trend-daily/v1")
        proposal = self.call("forecast_model_propose", baseline_version=initial["version"],
                             challenger_version=better["version"])["proposal"]
        self.assertEqual(self.call("forecast_operational", **options), initial)
        with self.assertRaises(PermissionError):
            self.call("forecast_model_change", proposal=proposal, action="publish")
        self.call("forecast_model_change", "rev", proposal=proposal, action="approve")
        self.call("forecast_model_change", "rev", proposal=proposal, action="publish")
        after = self.call("forecast_operational", **options)
        self.assertEqual((after["model"], after["model_publication"]), ("linear-trend-daily/v1", proposal))
        with self.assertRaises(ValueError):
            self.call("forecast_operational", **{**options, "window": 4})
        self.call("forecast_model_change", "rev", proposal=proposal, action="rollback")
        self.assertEqual(self.call("forecast_operational", **options), initial)

    def workflow(self):
        def send(action, revision, actor="op", payload=None):
            return self.call("workflow_event", actor, event_id=action, workflow_id="W", action=action,
                             expected_revision=revision, payload=payload)
        send("draft", 0, payload={"evidence_id": self.inventory(), "kind": "inventory"})
        send("evaluate", 1)
        return send, send("recommend", 2)["decision_id"]

    def test_quality_review_and_independent_signed_execution(self):
        send, decision = self.workflow()
        score = self.call("quality_review", "rev", workflow_id="W",
                          ratings={key: "UNKNOWN" for key in RUBRIC}, rationale="Limited fixture evidence")
        self.assertEqual(self.call("quality_report", "audit", workflow_id="W")["quality_at_decision"], score)
        send("approve", 3, "rev")
        digest = self.brain.db.one("SELECT checksum FROM decisions WHERE id=?", (decision,))[0]
        fields = {"company": "A", "day": "2026-12-09", "decision_checksum": digest, "execution_ref": "EXEC-1"}
        unsigned = self.ingest("execution_receipt", **{**fields, "execution_ref": "UNSIGNED"})
        with self.assertRaises(PermissionError):
            send("record_execution", 4, payload={"execution_ref": "UNSIGNED", "execution_evidence_id": unsigned})
        key = Ed25519PrivateKey.generate()
        pem = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        file = self.path / "erp_public.pem"
        file.write_bytes(pem)
        file.chmod(0o600)
        config = self.path / "evidence_issuers.json"
        config.write_text(stable({"erp": {"company": "A", "kinds": ["execution_receipt"],
                                         "public_key_file": file.name, "public_key_sha256": sha256(pem).hexdigest()}}))
        config.chmod(0o600)
        content = ",".join(fields) + "\n" + ",".join(fields.values()) + "\n"
        now = datetime.now(timezone.utc)
        manifest = {"contract": "brain.evidence-export/v1", "issuer": "erp", "company": "A",
                    "as_of": "2026-12-12", "kind": "execution_receipt", "mapping": {x: x for x in fields},
                    "content_sha256": sha256(content.encode()).hexdigest(),
                    "valid_from": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                    "expires_at": (now + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")}
        receipt = ingest_signed(self.brain, "op", manifest, b64encode(key.sign(stable(manifest).encode())).decode(),
                                content)["records"][0]["id"]
        with self.assertRaises(ValueError):
            send("record_execution", 4, payload={"execution_ref": "OTHER", "execution_evidence_id": receipt})
        case = self.call("case_create", decision_id=decision, owner="op", department="sales",
                         due_day="2026-12-10", objective="MINIMUM", target="10")["case_id"]
        self.call("case_change", "rev", case_id=case, action="approve")
        executed = send("record_execution", 4, payload={"execution_ref": "EXEC-1", "execution_evidence_id": receipt})
        self.assertEqual(executed["execution_evidence_id"], receipt)
        with self.assertRaises(ValueError):
            self.call("quality_review", "rev", workflow_id="W",
                      ratings={key: "ADEQUATE" for key in RUBRIC}, rationale="Late review")
        report = self.call("quality_report", "audit", workflow_id="W")
        self.assertEqual(report["execution"]["status"], "SIGNED_SOURCE_VERIFIED")
        self.assertIsNone(report["outcome"])
        self.assertEqual(report["quality_at_decision"], score)
        outcome = self.ingest("outcome", company="A", product="P", day="2026-12-10",
                              expected="10", actual="7")
        self.call("case_change", case_id=case, action="measure", outcome_id=outcome)
        self.call("case_change", "rev", case_id=case, action="close")
        send("evaluate_outcome", 5, "rev", payload={"case_id": case})
        measured = self.call("quality_measure", "audit", workflow_id="W",
                             request_id="QUALITY-OUTCOME-1", external_factors=[],
                             attribution="UNKNOWN", rationale="Attribution remains unresolved")
        self.assertEqual(measured["target_delta"], "-3")
        self.assertEqual(measured["learning_input"]["state"], "AWAITING_LEARNING_REVIEW")
        self.assertEqual(measured["learning_input"]["policy_publication"], "NOT_AUTHORIZED")
        later = self.call("quality_report", "audit", workflow_id="W")
        self.assertEqual(later["outcome"]["target_delta"], "-3")
        self.assertEqual(later["quality_at_decision"], score)

    def test_inbox_causality_recovery_priority_and_failed_dependencies(self):
        first = {"event_id": "draft", "workflow_id": "Q", "action": "draft", "expected_revision": 0,
                 "payload": {"evidence_id": self.inventory(), "kind": "inventory"}}
        self.assertEqual(self.call("workflow_enqueue", **first), self.call("workflow_enqueue", **first))
        self.call("workflow_enqueue", event_id="invalid", workflow_id="Q", action="reject",
                  expected_revision=1, actor="rev", predecessor_id="draft")
        self.call("workflow_enqueue", event_id="dependent", workflow_id="Q", action="evaluate",
                  expected_revision=1, predecessor_id="invalid")
        self.brain.db.close()
        self.assertEqual(self.call("workflow_step", "audit")["state"], "COMPLETED")
        failed = self.call("workflow_step", "audit")
        self.assertEqual((failed["event_id"], failed["state"], failed["priority"]), ("invalid", "FAILED", 0))
        self.assertEqual(self.brain.db.one("SELECT state FROM workflow_inbox WHERE event_id='dependent'")[0], "BLOCKED")
        self.assertEqual(self.call("workflow_step", "audit")["state"], "IDLE")


    def test_interest_declaration_is_required_and_disclosed_interest_recuses_reviewer(self):
        self.brain.require_interest_declaration = True
        evidence = self.inventory()
        self.call("workflow_event", event_id="W2-DRAFT", workflow_id="W2", action="draft",
                  expected_revision=0, payload={"evidence_id": evidence, "kind": "inventory"})
        self.call("workflow_event", event_id="W2-EVALUATE", workflow_id="W2", action="evaluate",
                  expected_revision=1)
        recommendation = self.call("workflow_event", event_id="W2-RECOMMEND", workflow_id="W2",
                                   action="recommend", expected_revision=2)["decision_id"]
        checksum = self.brain.db.one("SELECT checksum FROM decisions WHERE id=?", (recommendation,))[0]
        declaration = self.call("interest_declare", "rev", decision_id=recommendation,
                                  decision_checksum=checksum, declaration="INTEREST_DISCLOSED",
                                  interest_type="SUPPLIER_RELATIONSHIP",
                                  description="Reviewer has a declared relationship with the supplier",
                                  evidence_ids=[evidence])
        replayed = self.call("interest_declare", "rev", decision_id=recommendation,
                             decision_checksum=checksum, declaration="INTEREST_DISCLOSED",
                             interest_type="SUPPLIER_RELATIONSHIP",
                             description="Reviewer has a declared relationship with the supplier",
                             evidence_ids=[evidence])
        self.assertEqual(replayed["id"], declaration["id"])
        self.assertEqual(self.call("interest_read", "audit", decision_id=recommendation)
                         ["declarations"][0]["declaration"], "INTEREST_DISCLOSED")
        with self.assertRaisesRegex(PermissionError, "recused"):
            self.call("workflow_event", "rev", event_id="W2-APPROVE", workflow_id="W2",
                      action="approve", expected_revision=3)

    def test_interest_declaration_no_conflict_allows_independent_approval(self):
        self.brain.require_interest_declaration = True
        send, decision = self.workflow()
        checksum = self.brain.db.one("SELECT checksum FROM decisions WHERE id=?", (decision,))[0]
        with self.assertRaisesRegex(PermissionError, "must declare"):
            send("approve", 3, "rev")
        self.call("interest_declare", "rev", decision_id=decision, decision_checksum=checksum,
                  declaration="NO_CONFLICT",
                  description="I declare no known personal or organizational interest in this decision")
        self.assertEqual(send("approve", 3, "rev")["state"], "APPROVED")

    def test_late_interest_disclosure_supersedes_no_conflict_and_permanently_recuses(self):
        self.brain.require_interest_declaration = True
        evidence = self.inventory()
        self.call("workflow_event", event_id="W3-DRAFT", workflow_id="W3", action="draft",
                  expected_revision=0, payload={"evidence_id": evidence, "kind": "inventory"})
        self.call("workflow_event", event_id="W3-EVALUATE", workflow_id="W3", action="evaluate",
                  expected_revision=1)
        decision = self.call("workflow_event", event_id="W3-RECOMMEND", workflow_id="W3",
                             action="recommend", expected_revision=2)["decision_id"]
        checksum = self.brain.db.one("SELECT checksum FROM decisions WHERE id=?", (decision,))[0]
        self.call("interest_declare", "rev", decision_id=decision, decision_checksum=checksum,
                  declaration="NO_CONFLICT", description="No known conflict at initial review")
        disclosed = self.call("interest_declare", "rev", decision_id=decision,
                              decision_checksum=checksum, declaration="INTEREST_DISCLOSED",
                              interest_type="FAMILY_RELATIONSHIP",
                              description="A family relationship was identified after initial declaration",
                              evidence_ids=[evidence])
        self.assertEqual(disclosed["revision"], 2)
        with self.assertRaisesRegex(PermissionError, "permanently recuses"):
            self.call("interest_declare", "rev", decision_id=decision, decision_checksum=checksum,
                      declaration="NO_CONFLICT", description="Attempt to withdraw disclosure")
        with self.assertRaisesRegex(PermissionError, "recused"):
            self.call("workflow_event", "rev", event_id="W3-APPROVE", workflow_id="W3",
                      action="approve", expected_revision=3)

    def test_multiple_horizons_are_ranked_independently(self):
        evidence = self.inventory()

        def objective(horizon, reference, scale):
            return {"unit": "index points", "horizon": horizon, "direction": "maximize",
                    "reference": reference, "scale": scale, "weight": "1", "priority": 0,
                    "minimum": None, "maximum": None}

        def alternative(**effects):
            return {"effects": effects, "evidence_ids": [evidence], "assumptions": ["Declared scenario"]}

        result = self.call(
            "strategic_evaluate", company="A",
            strategy={"short_margin": objective("2027", "10", "2"),
                      "long_market": objective("2029", "100", "20")},
            alternatives={
                "A": alternative(short_margin="12", long_market="80"),
                "B": alternative(short_margin="10", long_market="120"),
                "C": alternative(short_margin="11"),
            },
        )
        body = result["result"]
        self.assertEqual(body["ranking"], [])
        self.assertEqual(body["ranking_by_horizon"]["2027"], ["A", "C", "B"])
        self.assertEqual(body["ranking_by_horizon"]["2029"], ["B", "A"])
        self.assertTrue(body["cross_horizon_rankings_diverge"])
        self.assertEqual(body["status"], "REVIEW_REQUIRED_BY_HORIZON")
        self.assertEqual(body["alternatives"][0]["contributions"]["short_margin"]["raw_impact"], "2")
        self.assertEqual(body["alternatives"][0]["horizons"]["2029"]["status"], "FEASIBLE")
        self.assertEqual(body["alternatives"][2]["horizons"]["2029"]["status"], "INSUFFICIENT")
        explanation = self.call("strategic_explain", version=result["version"])
        self.assertIsNone(explanation["recommendation"])
        self.assertEqual(explanation["recommendations_by_horizon"], {"2027": "A", "2029": "B"})
        self.assertTrue(explanation["cross_horizon_rankings_diverge"])

    def test_strategic_weights_must_sum_to_one_per_horizon_and_priority(self):
        evidence = self.inventory()
        strategy = {
            "short_a": {"unit": "points", "horizon": "2027", "direction": "maximize",
                        "reference": "0", "scale": "1", "weight": "0.6", "priority": 0,
                        "minimum": None, "maximum": None},
            "short_b": {"unit": "points", "horizon": "2027", "direction": "maximize",
                        "reference": "0", "scale": "1", "weight": "0.4", "priority": 0,
                        "minimum": None, "maximum": None},
            "long_a": {"unit": "points", "horizon": "2029", "direction": "maximize",
                       "reference": "0", "scale": "1", "weight": "0.8", "priority": 0,
                       "minimum": None, "maximum": None},
        }
        alternatives = {
            "A": {"effects": {"short_a": "1", "short_b": "1", "long_a": "1"},
                  "evidence_ids": [evidence], "assumptions": ["Declared scenario"]},
            "B": {"effects": {"short_a": "2", "short_b": "2", "long_a": "2"},
                  "evidence_ids": [evidence], "assumptions": ["Declared scenario"]},
        }
        with self.assertRaises(ValueError):
            self.call("strategic_evaluate", company="A", strategy=strategy, alternatives=alternatives)
