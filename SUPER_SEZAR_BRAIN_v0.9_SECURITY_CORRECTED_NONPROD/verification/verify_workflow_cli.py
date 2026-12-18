"""Run the managed decision lifecycle through fresh CLI processes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from governed_cli import governed_cli_call


def verify():
    from base64 import b64encode
    from datetime import datetime, timezone, timedelta
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
    from rc3.independent.data import stable

    runtime = Path(__file__).resolve().parents[1] / "runtime"
    with tempfile.TemporaryDirectory() as directory:
        roles = {"operator": "operator", "reviewer": "reviewer",
                 "auditor": "auditor", "auditor2": "auditor"}
        tokens = {name: secrets.token_urlsafe(48) for name in roles}
        config = Path(directory, "principals.json")
        config.write_text(json.dumps({name: {"role": roles[name], "company": "A",
            "token_sha256": sha256(token.encode()).hexdigest()} for name, token in tokens.items()}))
        config.chmod(0o600)
        settings = Path(directory, "deployment.json")
        settings.write_text('{"company":"A"}')
        settings.chmod(0o600)

        def call(actor, operation, data=None, *, initialize=False, allow=True):
            flags = ["--require-closed-case"]
            if initialize:
                flags.append("--initialize")
            response = governed_cli_call(runtime, directory, tokens, roles, actor, operation,
                                          data or {}, flags=flags, timeout=10)
            assert response.get("ok") is allow, response
            return response.get("result")

        def ingest(kind, fields):
            return call("operator", "ingest", {"kind": kind, "source": "representative fixture",
                        "rows": [fields], "mapping": {key: key for key in fields},
                        "as_of": "2026-12-12"})["records"][0]["id"]

        def event(action, revision, actor="operator", payload=None, allow=True):
            return call(actor, "workflow_event", {"workflow_id": "D-1", "event_id": action,
                        "action": action, "expected_revision": revision, "payload": payload}, allow=allow)

        assert call("auditor", "health", initialize=True)["schema"] == 21
        evidence = ingest("inventory", {"company": "A", "product": "P", "day": "2026-12-01",
                          "on_hand": "12", "average_daily_demand": "5",
                          "demand_sd_daily": "1", "lead_time_days": "3"})

        def objective(horizon):
            return {"unit": "index points", "horizon": horizon, "direction": "maximize",
                    "reference": "0", "scale": "1", "weight": "1", "priority": 0,
                    "minimum": None, "maximum": None}

        def alternative(**effects):
            return {"effects": effects, "evidence_ids": [evidence], "assumptions": ["CLI regression fixture"]}

        strategy = {
            "sales": {"unit": "IQD", "horizon": "2026-12", "direction": "maximize",
                      "reference": "100", "scale": "100", "weight": "0.6",
                      "priority": 1, "minimum": None, "maximum": None},
            "margin": {"unit": "percent", "horizon": "2026-12", "direction": "maximize",
                       "reference": "10", "scale": "2", "weight": "0.4",
                       "priority": 1, "minimum": None, "maximum": None}
        }
        constraints = [{
            "constraint_id": "MIN-MARGIN", "objective_id": "margin", "operator": ">=",
            "bound": "10", "unit": "percent", "horizon": "2026-12",
            "source": "approved-margin-policy", "mandatory": True
        }]
        strategic_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "strategic_alignment",
            "definition": {"strategy": strategy, "constraints": constraints},
            "approval_reference": "CLI-OWNER-STRATEGY-1"})
        strategic = call("operator", "strategic_evaluate", {
            "company": "A", "strategy": strategy, "constraints": constraints,
            "policy_version": strategic_policy["policy_version"],
            "context_version": "CLI-CONTEXT-1",
            "alternatives": {
                "high-sales-invalid-margin": alternative(sales="180", margin="8"),
                "balanced": alternative(sales="120", margin="12")}})
        assert strategic["result"]["ranking"] == ["balanced"]
        assert strategic["result"]["policy_approval_status"] == "APPROVED"
        assert call("operator", "strategic_explain", {"version": strategic["version"]})["recommendation_eligible"]

        management_strategy = call("operator", "strategic_evaluate", {
            "company": "A", "strategy": strategy, "constraints": constraints,
            "policy_version": strategic_policy["policy_version"],
            "context_version": "CLI-CONTEXT-1",
            "alternatives": {
                "high-sales-invalid-margin": alternative(sales="180", margin="8"),
                "balanced": alternative(sales="120", margin="12"),
                "inaction": alternative(sales="100", margin="10")}})
        management_issues = {
            "balanced": {"value": "120", "priority": 90, "resources": {"team": "1"}, "objectives": ["sales", "margin"]},
            "inaction": {"value": "100", "priority": 50, "resources": {"team": "1"}, "objectives": ["sales", "margin"]}
        }
        management_conflict_definition = {
            "horizon": "2026-12", "capacity": {"team": "2"}, "relationships": [],
            "strategy_snapshot_id": management_strategy["version"], "context_version": "CLI-CONTEXT-1"}
        management_conflict_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "conflict_resolution", "definition": management_conflict_definition,
            "approval_reference": "CLI-OWNER-MANAGEMENT-CONFLICT"})
        management_conflict = call("operator", "conflict_evaluate", {
            "company": "A", "horizon": "2026-12", "capacity": {"team": "2"},
            "issues": management_issues, "relationships": [],
            "policy_version": management_conflict_policy["policy_version"],
            "context_version": "CLI-CONTEXT-1", "strategy_snapshot_id": management_strategy["version"]})
        management_decisions = {
            key: {"value": row["value"], "attention": row["priority"], "resources": row["resources"],
                  "requires": [], "evidence_ids": [evidence], "objective_ids": row["objectives"],
                  "attention_factors": {"impact": "0.8" if key == "balanced" else "0.3",
                                        "expected_loss": "0.6" if key == "balanced" else "0.1",
                                        "risk": "0.4", "urgency": "0.7" if key == "balanced" else "0.2",
                                        "dependency_impact": "0.5", "confidence": "0.9"}}
            for key, row in management_issues.items()
        }
        management_portfolio_definition = {
            "horizon": "2026-12", "unit": "IQD", "capacity": {"team": "2"},
            "decisions": management_decisions, "conflicts": [],
            "conflict_snapshot_id": management_conflict["version"], "strategy_snapshot_id": management_strategy["version"],
            "attention_policy_version": "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1",
            "context_version": "CLI-CONTEXT-1"}
        management_portfolio_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "portfolio_allocation", "definition": management_portfolio_definition,
            "approval_reference": "CLI-OWNER-MANAGEMENT-PORTFOLIO"})
        management_portfolio = call("operator", "portfolio_evaluate", {
            "company": "A", "horizon": "2026-12", "unit": "IQD", "capacity": {"team": "2"},
            "decisions": management_decisions, "conflicts": [],
            "conflict_snapshot_id": management_conflict["version"], "strategy_snapshot_id": management_strategy["version"],
            "policy_version": management_portfolio_policy["policy_version"],
            "attention_policy_version": "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1",
            "context_version": "CLI-CONTEXT-1"})
        assert management_portfolio["result"]["allocation_eligible"]
        selected = management_portfolio["result"]["feasible_portfolio_allocation"]["decisions"]
        scheduled_initiatives = {
            key: {field: management_decisions[key][field]
                  for field in ("value", "resources", "requires", "evidence_ids")} |
                 {"priority": 1, "earliest": "2026-12", "latest": "2026-12", "duration": 1, "conflicts": []}
            for key in selected
        }
        schedule_inputs = {
            "periods": ["2026-12"], "capacities": {"2026-12": {"team": "2"}},
            "initiatives": scheduled_initiatives, "node_budget": 100000,
            "priority_policy_version": "declared-priority/v1", "context_version": "CLI-CONTEXT-1",
            "portfolio_snapshot_id": management_portfolio["version"],
        }
        schedule_approval = call("reviewer", "policy_approve", {
            "company": "A", "kind": "multi_period_scheduling",
            "definition": schedule_inputs, "approval_reference": "CLI-MANAGEMENT-SCHEDULE",
        })
        managed_schedule = call("operator", "schedule_evaluate", {
            **schedule_inputs, "company": "A", "policy_version": schedule_approval["policy_version"],
        })
        assert managed_schedule["result"]["schedule_eligible"]
        today = datetime.now(timezone.utc).date().isoformat()
        training = [
            {"company": "A", "product": "P", "day": (datetime.fromisoformat(today).date()
             - timedelta(days=offset)).isoformat(), "metric": "sales", "unit": "units", "units": "100"}
            for offset in (3, 2, 1)
        ]
        training_records = call("operator", "ingest", {
            "kind": "business_actual", "source": "pre-decision forecast",
            "rows": training, "mapping": {name: name for name in training[0]}, "as_of": today,
        })["records"]
        forecast = call("operator", "forecast_create", {
            "evidence_ids": [item["id"] for item in training_records],
            "model": "moving-average-daily/v1", "kind": "business_actual", "window": 2, "horizon": 1,
        })
        opened = call("operator", "management_enqueue", {
            "event_id": "B03-M-OPEN", "issue_id": "B03-ISSUE", "action": "open",
            "expected_revision": 0, "payload": {
                "snapshot_id": management_strategy["version"], "classification": "opportunity",
                "severity": "medium", "subject": "P", "dimensions": {},
                "start": "2026-12-01", "end": "2026-12-01"}})
        assert opened["state"] == "QUEUED"
        opened_result = call("auditor", "management_step", {})
        assert opened_result["state"] == "COMPLETED"
        proposal_payload = {
            "strategy_snapshot_id": management_strategy["version"],
            "conflict_snapshot_id": management_conflict["version"],
            "portfolio_snapshot_id": management_portfolio["version"],
            "forecast_version": forecast["version"],
            "schedule_snapshot_id": managed_schedule["version"],
            "measurement": {"subject": "P", "metric": "sales", "unit": "units",
                            "baseline": "10", "target": "12", "expected": "12",
                            "start": today, "end": today},
        }
        incompatible = {**proposal_payload, "measurement": {
            **proposal_payload["measurement"], "unit": "IQD"}}
        call("operator", "management_enqueue", {
            "event_id": "B03-M-FORECAST-UNIT-MISMATCH", "issue_id": "B03-ISSUE",
            "action": "propose", "expected_revision": 1, "payload": incompatible})
        rejected = call("auditor", "management_step", {})
        assert rejected["state"] == "DEAD" and "metric, unit and period" in rejected["reason"], rejected
        proposed = call("operator", "management_enqueue", {
            "event_id": "B03-M-PROPOSE", "issue_id": "B03-ISSUE", "action": "propose",
            "expected_revision": 1, "payload": proposal_payload})
        assert proposed["state"] == "QUEUED"
        proposal_result = call("auditor", "management_step", {})
        assert proposal_result["state"] == "COMPLETED"
        proposal_artifact = proposal_result["result"]["artifact"]
        proposal_body = proposal_artifact["body"]
        assert proposal_body["contract"] == "DecisionRevision/v1"
        assert proposal_body["recommendation"] == "balanced"
        assert proposal_body["schedule_snapshot_id"] == managed_schedule["version"]
        assert proposal_body["integration_status"] == "COMPLETE"
        assert proposal_body["conflict_snapshot_id"] == management_conflict["version"]
        assert proposal_body["portfolio_snapshot_id"] == management_portfolio["version"]
        quality_at_decision = call("reviewer", "quality_review_decision", {
            "decision_id": proposal_body["decision_id"],
            "ratings": {"evidence": "ADEQUATE", "assumptions": "ADEQUATE", "alternatives": "ADEQUATE",
                        "risk": "ADEQUATE", "policy": "ADEQUATE", "traceability": "ADEQUATE"},
            "rationale": "Evidence, assumptions, alternatives, constraints and trace are independently reviewed."})
        approved = call("reviewer", "management_enqueue", {
            "event_id": "B03-M-APPROVE", "issue_id": "B03-ISSUE", "action": "approve",
            "expected_revision": 2,
            "payload": {"decision_hash": proposal_artifact["decision_hash"]}})
        assert approved["state"] == "QUEUED"
        approval_result = call("auditor", "management_step", {})
        assert approval_result["state"] == "COMPLETED"
        management_state = call("auditor", "management_read", {"issue_id": "B03-ISSUE"})
        assert management_state["issue"]["stage"] == "APPROVED"
        assert management_state["artifacts"][-1]["kind"] == "Approval/v1"

        # Full approval -> execution request -> independently signed receipts -> measured outcome -> reviewed learning.
        Path(directory, "execution-outbox").mkdir(mode=0o700)
        issuer_entries = {}
        private_keys = {}
        for issuer, role in (("executor-main", "executor"), ("observer-independent", "observer")):
            private_key = Ed25519PrivateKey.generate()
            private_keys[issuer] = private_key
            public_pem = private_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
            public_name = f"{issuer}.pem"
            Path(directory, public_name).write_bytes(public_pem)
            Path(directory, public_name).chmod(0o600)
            issuer_entries[issuer] = {"company": "A", "role": role, "adapter": "file-outbox/v1",
                                      "public_key_file": public_name,
                                      "public_key_sha256": sha256(public_pem).hexdigest()}
        issuer_config = Path(directory, "execution_issuers.json")
        issuer_config.write_text(json.dumps(issuer_entries))
        issuer_config.chmod(0o600)

        def management_step(event_id, action, revision, actor, payload):
            queued = call(actor, "management_enqueue", {
                "event_id": event_id, "issue_id": "B03-ISSUE", "action": action,
                "expected_revision": revision, "payload": payload})
            assert queued["state"] == "QUEUED"
            processed = call("auditor", "management_step", {})
            assert processed["event_id"] == event_id and processed["state"] == "COMPLETED", processed
            return processed["result"]["artifact"]

        assignment = management_step("B03-M-ASSIGN", "assign", 3, "reviewer", {
            "owner": "operator", "responsibilities": ["execute approved sales plan"],
            "deadline": "2030-01-01T00:00:00Z"})
        management_step("B03-M-REQUEST", "request", 4, "operator", {"adapter": "file-outbox/v1"})
        dispatch = management_step("B03-M-DISPATCH", "dispatch", 5, "auditor", {})
        request_artifact = next(item for item in call("auditor", "management_read", {
            "issue_id": "B03-ISSUE"})["artifacts"] if item["kind"] == "ExecutionRequest/v1")
        request_id = request_artifact["id"]
        decision_hash = request_artifact["body"]["decision_hash"]

        def signed_receipt(issuer, phase, observation):
            body = {"contract": "ExecutionReceipt/v1", "issuer": issuer,
                    "request_id": request_id, "decision_hash": decision_hash, "phase": phase,
                    "occurred_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "external_reference": "ERP-ORDER-B03-1",
                    "observation_reference": observation}
            signature = b64encode(private_keys[issuer].sign(stable(body).encode())).decode()
            return {"receipt": body, "signature": signature}

        management_step("B03-M-ACK", "acknowledge", 6, "operator",
                        signed_receipt("executor-main", "acknowledgement", "ack-obs-1"))
        management_step("B03-M-CLAIM", "claim", 7, "operator",
                        signed_receipt("executor-main", "claim", "claim-obs-1"))
        management_step("B03-M-CORROBORATE", "corroborate", 8, "operator",
                        signed_receipt("observer-independent", "corroboration", "observer-obs-1"))
        actual = call("operator", "ingest", {
            "kind": "business_actual", "source": "signed execution outcome fixture",
            "rows": [{"company": "A", "product": "P", "day": today,
                      "metric": "sales", "unit": "units", "units": "110"}],
            "mapping": {"company": "company", "product": "product", "day": "day",
                        "metric": "metric", "unit": "unit", "units": "units"},
            "as_of": today})["records"][0]["id"]
        report = {
            "contract": "ExecutionResultReport/v1", "issuer": "executor-main",
            "request_id": request_id, "decision_hash": decision_hash, "assignment_id": assignment["id"],
            "status": "COMPLETED", "evidence_ids": [actual],
            "responsibility_results": [{"responsibility": "execute approved sales plan",
                                         "status": "COMPLETED", "evidence_ids": [actual]}],
            "occurred_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "external_reference": "ERP-ORDER-B03-1",
            "observation_reference": "result-obs-1", "reason": "Fixture sales plan completed"}
        result = call("operator", "execution_result_report", {
            "issue_id": "B03-ISSUE", "report": report,
            "signature": b64encode(private_keys[report["issuer"]].sign(stable(report).encode())).decode()})
        verification = {
            "contract": "ExecutionResultVerification/v1", "issuer": "observer-independent",
            "result_id": result["id"], "request_id": request_id, "status": "CONFIRMED",
            "report_fingerprint": sha256(stable([result["id"], result["body"]]).encode()).hexdigest(),
            "verified_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "evidence_ids": [actual],
            "observation_reference": "verification-obs-1"}
        call("auditor", "execution_result_verify", {
            "issue_id": "B03-ISSUE", "result_id": result["id"], "verification": verification,
            "signature": b64encode(private_keys[verification["issuer"]].sign(stable(verification).encode())).decode()})
        measured = management_step("B03-M-MEASURE", "measure", 9, "operator", {
            "evidence_id": actual, "external_factors": [],
            "uncertainty": "Observed outcome follows independently corroborated execution."})
        assert measured["body"]["contract"] == "OutcomeMeasurement/v1"
        quality_outcome = call("auditor", "quality_measure_decision", {
            "decision_id": proposal_body["decision_id"], "request_id": "B03-QUALITY-OUTCOME-1",
            "external_factors": [], "attribution": "UNKNOWN",
            "rationale": "Outcome is measured, but causal attribution is not established."})
        accuracy = quality_outcome["forecast_accuracy"]
        assert proposal_body["forecast_version"] == forecast["version"]
        assert accuracy["status"] == "ASSESSABLE"
        assert accuracy["forecast_version"] == forecast["version"]
        assert accuracy["actual_evidence_ids"] == [actual]
        assert accuracy["metrics"]["count"] == 1
        assert accuracy["metrics"]["mae"] == "10"
        assert accuracy["unit"] == "units"
        management_step("B03-M-CLOSE", "close", 10, "reviewer", {})
        management_step("B03-M-LEARN", "learn", 11, "operator", {
            "lesson": "Retain the approved plan when the measured sales target is achieved.",
            "priority": "medium",
            "quality_input_snapshot_id": quality_outcome["learning_input"]["snapshot_id"]})
        management_step("B03-M-LEARN-APPROVE", "approve_learning", 12, "reviewer", {})
        published = management_step("B03-M-LEARN-PUBLISH", "publish_learning", 13, "reviewer", {})
        assert published["body"]["contract"] == "LearningPublication/v1"
        completed_management = call("auditor", "management_read", {"issue_id": "B03-ISSUE"})
        assert completed_management["issue"]["stage"] == "LEARNING_ACTIVE"
        assert any(item["kind"] == "OutcomeMeasurement/v1" for item in completed_management["artifacts"])
        assert any(item["kind"] == "LearningPublication/v1" for item in completed_management["artifacts"])
        learning_artifact = next(item for item in completed_management["artifacts"]
                                 if item["kind"] == "LearningProposal/v1")
        assert learning_artifact["body"]["quality_assessment"]["snapshot_id"] == quality_outcome["learning_input"]["snapshot_id"]
        assert learning_artifact["body"]["quality_assessment"]["body"]["forecast_accuracy"] == accuracy
        quality_report = call("auditor", "quality_report_decision", {"decision_id": proposal_body["decision_id"]})
        assert quality_report["quality_at_decision"]["version"] == quality_at_decision["version"]
        assert quality_report["outcome"]["outcome_artifact_id"] == measured["id"]
        assert quality_report["outcome"]["execution"]["status"] == "INDEPENDENTLY_CORROBORATED"

        assert call("auditor", "replay", {"decision_id": proposal_body["decision_id"]})[
            "schedule_snapshot_id"] == managed_schedule["version"]

        def trial_event(issue_id, action, revision, payload, actor="operator", suffix=""):
            event_id = f"{issue_id}-{action}{suffix}"
            queued = call(actor, "management_enqueue", {"event_id": event_id, "issue_id": issue_id,
                          "action": action, "expected_revision": revision, "payload": payload})
            assert queued["state"] == "QUEUED"
            result = call("auditor", "management_step", {})
            assert result["event_id"] == event_id
            return result

        for key in ("B03-STALE-AFTER", "B03-STALE-BEFORE"):
            assert trial_event(key, "open", 0, {
                "snapshot_id": management_strategy["version"], "classification": "opportunity",
                "severity": "medium", "subject": "P", "dimensions": {},
                "start": "2026-12-01", "end": "2026-12-01",
            })["state"] == "COMPLETED"
        before_change = trial_event("B03-STALE-AFTER", "propose", 1, proposal_payload)
        assert before_change["state"] == "COMPLETED", before_change
        waiting_approval = call("reviewer", "management_enqueue", {
            "event_id": "B03-QUEUED-BEFORE-SUPERSESSION", "issue_id": "B03-STALE-AFTER",
            "action": "approve", "expected_revision": 2,
            "payload": {"decision_hash": before_change["result"]["artifact"]["decision_hash"]},
        })
        assert waiting_approval["state"] == "QUEUED"
        changed_issues = {key: {**item, "priority": item["priority"] + (key == "balanced")}
                          for key, item in management_issues.items()}
        newer_conflict = call("operator", "conflict_evaluate", {
            **management_conflict_definition, "company": "A", "issues": changed_issues,
            "policy_version": management_conflict_policy["policy_version"],
            "previous_version": management_conflict["version"],
        })
        assert newer_conflict["version"] != management_conflict["version"]
        stale_approval = call("auditor", "management_step", {})
        assert stale_approval["event_id"] == waiting_approval["event_id"]
        stale_proposal = trial_event("B03-STALE-BEFORE", "propose", 1, proposal_payload)
        for failure in (stale_proposal, stale_approval):
            assert failure["state"] == "DEAD" and "stale decision snapshot" in failure["reason"], failure

        fresh_portfolio_definition = {**management_portfolio_definition,
                                      "conflict_snapshot_id": newer_conflict["version"]}
        fresh_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "portfolio_allocation", "definition": fresh_portfolio_definition,
            "approval_reference": "CLI-CURRENT-PORTFOLIO",
        })
        fresh_portfolio = call("operator", "portfolio_evaluate", {
            **fresh_portfolio_definition, "company": "A", "policy_version": fresh_policy["policy_version"],
        })
        fresh_payload = {key: value for key, value in proposal_payload.items() if key != "schedule_snapshot_id"}
        fresh_payload.update(conflict_snapshot_id=newer_conflict["version"],
                             portfolio_snapshot_id=fresh_portfolio["version"])
        fresh = trial_event("B03-STALE-BEFORE", "propose", 1, fresh_payload, suffix="-fresh")
        assert fresh["state"] == "COMPLETED", fresh

        conflict_issues = {
            "A": {"value": "90", "priority": 90, "resources": {"warehouse": "6"}, "objectives": ["sales"]},
            "B": {"value": "70", "priority": 70, "resources": {"warehouse": "6"}, "objectives": ["margin"]},
            "C": {"value": "40", "priority": 40, "resources": {"warehouse": "1"}, "objectives": ["sales"]}
        }
        def relationship(identifier, kind, classification, left, right):
            return {"relationship_id": identifier, "type": kind, "classification": classification,
                    "source": "approved-cli-policy", "version": "v1", "scope": "A",
                    "valid_from": "2026-01", "valid_to": "2026-12", "left": left, "right": right}
        cycle_relations = [relationship("cycle-ab", "PREREQUISITE", "HARD", "A", "B"),
                           relationship("cycle-ba", "PREREQUISITE", "HARD", "B", "A")]
        cycle_definition = {"horizon": "2026-12", "capacity": {"warehouse": "10"},
                            "relationships": cycle_relations, "strategy_snapshot_id": strategic["version"],
                            "context_version": "CLI-CONTEXT-1"}
        cycle_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "conflict_resolution", "definition": cycle_definition,
            "approval_reference": "CLI-OWNER-CONFLICT-CYCLE"})
        cycle_conflict = call("operator", "conflict_evaluate", {
            "company": "A", "horizon": "2026-12", "capacity": {"warehouse": "10"},
            "issues": conflict_issues, "relationships": cycle_relations,
            "policy_version": cycle_policy["policy_version"], "context_version": "CLI-CONTEXT-1",
            "strategy_snapshot_id": strategic["version"]})
        cycle_report = call("operator", "conflict_explain", {"version": cycle_conflict["version"]})
        assert cycle_report["dependency_cycle"][0] == cycle_report["dependency_cycle"][-1]

        next_capacity = {"warehouse": "9", "liquidity": "20"}
        next_definition = {**cycle_definition, "capacity": next_capacity}
        next_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "conflict_resolution", "definition": next_definition,
            "approval_reference": "CLI-INCREMENTAL-CAPACITY"})
        first_refresh = call("operator", "conflict_evaluate", {
            **next_definition, "company": "A", "issues": conflict_issues,
            "policy_version": next_policy["policy_version"], "previous_version": cycle_conflict["version"]})
        assert first_refresh["result"]["reevaluation"]["dependency_reused"]
        refreshed_issues = {key: dict(row) for key, row in conflict_issues.items()}
        refreshed_issues["A"]["resources"] = {"warehouse": "7"}
        refreshed = call("operator", "conflict_evaluate", {
            **next_definition, "company": "A", "issues": refreshed_issues,
            "policy_version": next_policy["policy_version"], "previous_version": first_refresh["version"]})
        refresh_scope = refreshed["result"]["reevaluation"]
        assert refresh_scope["resource_recomputed"] == ["warehouse"]
        assert refresh_scope["resource_reused"] == ["liquidity"]
        assert refresh_scope["dependency_reused"]
        assert refreshed["result"]["dependency_cycle"] == first_refresh["result"]["dependency_cycle"]
        next_graph = {**next_definition, "relationships": cycle_relations[:1]}
        graph_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "conflict_resolution", "definition": next_graph,
            "approval_reference": "CLI-INCREMENTAL-DEPENDENCY"})
        dependency_refresh = call("operator", "conflict_evaluate", {
            **next_graph, "company": "A", "issues": refreshed_issues,
            "policy_version": graph_policy["policy_version"], "previous_version": refreshed["version"]})
        assert not dependency_refresh["result"]["reevaluation"]["dependency_reused"]
        assert dependency_refresh["result"]["reevaluation"]["resource_recomputed"] == []
        assert dependency_refresh["result"]["dependency_cycle"] == []
        assert dependency_refresh["result"]["reevaluation"]["dependency_components_recomputed"] == [["A", "B"]]
        assert dependency_refresh["result"]["reevaluation"]["dependency_components_reused"] == [["C"]]

        pair_relations = [relationship("policy-ac", "POLICY_CONFLICT", "HARD", "A", "C")]
        pair_definition = {"horizon": "2026-12", "capacity": {"team": "2"},
                           "relationships": pair_relations, "strategy_snapshot_id": strategic["version"],
                           "context_version": "CLI-CONTEXT-1"}
        pair_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "conflict_resolution", "definition": pair_definition,
            "approval_reference": "CLI-OWNER-CONFLICT-PAIR"})
        pair_issues = {
            "A": {"value": "10", "priority": 90, "resources": {"team": "1"}, "objectives": ["sales"]},
            "B": {"value": "9", "priority": 80, "resources": {"team": "1"}, "objectives": ["margin"]},
            "C": {"value": "15", "priority": 70, "resources": {"team": "1"}, "objectives": ["sales"]}
        }
        pair_conflict = call("operator", "conflict_evaluate", {
            "company": "A", "horizon": "2026-12", "capacity": {"team": "2"},
            "issues": pair_issues, "relationships": pair_relations,
            "policy_version": pair_policy["policy_version"], "context_version": "CLI-CONTEXT-1",
            "strategy_snapshot_id": strategic["version"]})
        portfolio_decisions = {
            "A": {"value": "10", "attention": "100", "resources": {"team": "1"},
                  "requires": [], "evidence_ids": [evidence]},
            "B": {"value": "9", "attention": "80", "resources": {"team": "1"},
                  "requires": ["A"], "evidence_ids": [evidence]},
            "C": {"value": "15", "attention": "70", "resources": {"team": "1"},
                  "requires": [], "evidence_ids": [evidence]}
        }
        for key, row in portfolio_decisions.items():
            row["objective_ids"] = pair_issues[key]["objectives"]
            row["attention_factors"] = dict.fromkeys(
                ("impact", "expected_loss", "risk", "urgency", "dependency_impact", "confidence"), "0.5")
        portfolio_definition = {"horizon": "2026-12", "unit": "IQD", "capacity": {"team": "2"},
                                "decisions": portfolio_decisions, "conflicts": [["A", "C"]],
                                "conflict_snapshot_id": pair_conflict["version"], "strategy_snapshot_id": strategic["version"],
                                "attention_policy_version": "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1",
                                "context_version": "CLI-CONTEXT-1"}
        portfolio_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "portfolio_allocation", "definition": portfolio_definition,
            "approval_reference": "CLI-OWNER-PORTFOLIO-1"})
        portfolio = call("operator", "portfolio_evaluate", {
            "company": "A", "horizon": "2026-12", "unit": "IQD", "capacity": {"team": "2"},
            "decisions": portfolio_decisions, "conflicts": [],
            "conflict_snapshot_id": pair_conflict["version"], "strategy_snapshot_id": strategic["version"],
            "policy_version": portfolio_policy["policy_version"],
            "attention_policy_version": portfolio_definition["attention_policy_version"],
            "context_version": "CLI-CONTEXT-1"})
        assert portfolio["result"]["feasible_portfolio_allocation"]["decisions"] == ["A", "B"]
        portfolio_read = call("operator", "portfolio_explain", {"version": portfolio["version"]})
        assert portfolio_read["allocation_eligible"] is True

        single = call("operator", "strategic_evaluate", {
            "company": "A", "strategy": {"annual": objective("2027")},
            "alternatives": {"A": alternative(annual="1"), "B": alternative(annual="2")}})
        single_explanation = call("operator", "strategic_explain", {"version": single["version"]})
        assert single_explanation["recommendation"] == "B"
        assert single_explanation["cross_horizon_precedence_policy"] == "NOT_APPLICABLE_SINGLE_HORIZON"
        assert {item["alternative"]: item["rank"] for item in single_explanation["alternatives"]} == {"A": 2, "B": 1}
        historical = call("operator", "intelligence_snapshot", {"version": single["version"]})
        assert historical["version"] == single["version"]

        multi = call("operator", "strategic_evaluate", {
            "company": "A", "strategy": {
                "annual": objective("2027"), "long_term": objective("2030")},
            "alternatives": {
                "A": alternative(annual="2", long_term="80"),
                "B": alternative(annual="1", long_term="120")}})
        multi_explanation = call("operator", "strategic_explain", {"version": multi["version"]})
        assert multi_explanation["recommendation"] is None
        assert multi_explanation["recommendations_by_horizon"] == {"2027": "A", "2030": "B"}
        assert multi_explanation["cross_horizon_precedence_policy"] == "NONE_APPROVED"
        assert "No approved cross-horizon precedence policy exists" in multi_explanation["cross_horizon_precedence_explanation"]
        assert all(item["rank"] is None for item in multi_explanation["alternatives"])
        assert multi_explanation["alternatives"][0]["ranks_by_horizon"] == {"2027": 1, "2030": 2}
        queued = call("operator", "event_submit", {
            "event_id": "Q-1", "workflow_id": "Q-1", "action": "draft",
            "expected_revision": 0, "payload": {"kind": "inventory", "evidence_id": evidence}})
        assert queued["state"] == "QUEUED"
        assert call("operator", "event_status", {"event_id": "Q-1"})["event_id"] == "Q-1"
        processed = call("auditor", "event_process")
        assert processed["event_id"] == "Q-1" and processed["state"] == "COMPLETED"
        replayed = call("operator", "event_replay", {"event_id": "Q-1"})
        assert replayed["replayed"] is True and replayed["receipt"]["state"] == "DRAFT"
        assert call("auditor", "event_history", {"workflow_id": "Q-1"})[0]["event_id"] == "Q-1"
        call("operator", "event_submit", {
            "event_id": "Q-2", "workflow_id": "Q-2", "action": "draft",
            "expected_revision": 0, "payload": {"kind": "inventory", "evidence_id": evidence}})
        assert call("auditor", "event_cancel", {"event_id": "Q-2"})["state"] == "CANCELLED"
        assert call("auditor", "pending_intelligence") == []

        typed = {
            "event_id": "CLI-DATA-1", "event_type": "DataRequired", "schema_version": 1,
            "company_id": "A", "actor_id": "operator", "idempotency_key": "CLI-DATA-KEY",
            "correlation_id": "CLI-DATA-CORR", "causation_id": None,
            "entity_type": "product", "entity_id": "P-CLI", "entity_revision": 1,
            "priority": 1, "occurred_at": "2026-12-13T10:00:00Z",
            "received_at": "2026-12-13T10:00:01Z",
            "payload": {"requirement_id": "CLI-REQ-1", "entity_type": "product",
                        "entity_id": "P-CLI", "evidence_kind": "demand_actual", "details": {}}
        }
        assert call("operator", "event_submit", {"envelope": typed})["state"] == "QUEUED"
        claim = call("auditor", "worker_claim", {"worker_id": "cli-worker", "lease_seconds": 30})
        assert claim["state"] == "CLAIMED" and claim["event_id"] == "CLI-DATA-1"
        processed = call("auditor", "worker_process", {
            "event_id": claim["event_id"], "worker_id": claim["worker_id"],
            "lease_token": claim["lease_token"]})
        assert processed["state"] == "COMPLETED"
        assert call("auditor", "worker_recover")["count"] == 0
        assert call("auditor", "context_revision", {"dimension": "pricing"}) == []
        assert call("auditor", "dependency_inspect", {"event_id": "CLI-DATA-1"})["dependencies"] == []

        event("draft", 0, payload={"kind": "inventory", "evidence_id": evidence})
        event("evaluate", 1)
        recommendation = event("recommend", 2)
        execution = {"execution_ref": "FIXTURE-ORDER-1"}
        event("record_execution", 3, payload=execution, allow=False)
        quality_at_decision = call("reviewer", "quality_review", {
            "workflow_id": "D-1",
            "ratings": {"evidence": "WEAK", "assumptions": "WEAK", "alternatives": "WEAK",
                        "risk": "ADEQUATE", "policy": "ADEQUATE", "traceability": "ADEQUATE"},
            "rationale": "Independent time-of-decision review."})
        event("approve", 3, "reviewer")
        case = call("operator", "case_create", {"decision_id": recommendation["decision_id"],
                    "owner": "operator", "department": "operations", "due_day": "2026-12-11",
                    "objective": "MINIMUM", "target": "10"})["case_id"]
        call("reviewer", "case_change", {"case_id": case, "action": "approve"})
        assert event("record_execution", 4, payload=execution) == event("record_execution", 4, payload=execution)
        outcome = ingest("outcome", {"company": "A", "product": "P", "day": "2026-12-10",
                                    "expected": "10", "actual": "12"})
        d11_input = {"company": "A", "period_start": "2026-12-01", "period_end": "2026-12-31",
                      "as_of": "2026-12-31", "request_id": "D11-WORKFLOW-BEFORE"}
        d11_before = call("auditor", "management_effectiveness", d11_input)
        before_counts = d11_before["result"]["counts"]
        assert before_counts["planned"] == 4, before_counts
        assert before_counts["planned_cases"] == 1, before_counts
        assert before_counts["planned_issues"] == 3, before_counts
        assert before_counts["assigned"] == 2, before_counts
        assert before_counts["executed"] == 2, before_counts
        assert before_counts["measured"] == 1, before_counts
        assert before_counts["achieved"] == 0, before_counts
        assert before_counts["overdue"] == 1, before_counts
        assert before_counts["not_measurable"] == 1, before_counts
        assert before_counts["unmeasured"] == 3, before_counts
        assert call("auditor", "management_effectiveness", d11_input)["id"] == d11_before["id"]
        call("operator", "case_change", {"case_id": case, "action": "measure", "outcome_id": outcome})
        call("reviewer", "case_change", {"case_id": case, "action": "close"})
        d11_after = call("auditor", "management_effectiveness", {
            **{key: value for key, value in d11_input.items() if key != "request_id"},
            "request_id": "D11-WORKFLOW-AFTER"})
        after_counts = d11_after["result"]["counts"]
        assert after_counts["planned"] == 4, after_counts
        assert after_counts["planned_issues"] == 3, after_counts
        assert after_counts["measured"] == 2, after_counts
        assert after_counts["achieved"] == 1, after_counts
        assert after_counts["overdue"] == 1, after_counts
        assert after_counts["not_measurable"] == 1, after_counts
        assert after_counts["unmeasured"] == 2, after_counts
        assert call("auditor", "management_effectiveness_read", {"version": d11_before["id"]})["result"]["counts"]["measured"] == 1
        assert call("auditor", "management_effectiveness_replay", {"version": d11_before["id"]})["reproduced"]
        accountability = call("auditor", "management_accountability", {
            "version": d11_after["id"], "dimension": "department"})
        assert accountability["groups"]["operations"]["commitments"] == 1
        assert event("evaluate_outcome", 5, "reviewer", {"case_id": case})["state"] == "OUTCOME_EVALUATED"
        quality_outcome = call("auditor", "quality_measure", {
            "workflow_id": "D-1", "request_id": "CLI-QUALITY-OUTCOME-1",
            "external_factors": [], "attribution": "UNKNOWN",
            "rationale": "No independent external-factor evidence was available."})
        quality_report = call("auditor", "quality_report", {"workflow_id": "D-1"})
        assert quality_report["quality_at_decision"]["version"] == quality_at_decision["version"]
        assert quality_outcome["forecast_accuracy"]["status"] == "NOT_ASSESSABLE"
        assert quality_report["outcome"]["attribution"] == "UNKNOWN"
        learning = {"decision_id": recommendation["decision_id"], "observed_id": outcome,
                    "case_id": case, "policy": {"service_level_z": "0", "review_period_days": "1"},
                    "checks": [{"evidence_id": evidence, "candidate": "REPLENISH"}],
                    "quality_input_snapshot_id": quality_outcome["learning_input"]["snapshot_id"]}
        proposal_version = call("operator", "propose", learning)["version"]
        proposal = call("auditor", "learning_proposal_read", {"version": proposal_version})
        assert proposal["artifact"]["quality_assessment"]["snapshot_id"] == quality_outcome["learning_input"]["snapshot_id"]
        assert proposal["artifact"]["quality_assessment"]["body"]["attribution"] == "UNKNOWN"
        periods = ["2026-12", "2027-01"]
        capacities = {"2026-12": {"team": "3"}, "2027-01": {"team": "2"}}
        initiatives = {
            f"CLI-ISSUE-{index:02d}": {
                "value": str(100-index//2), "priority": 100-index//2, "earliest": "2026-12",
                "latest": "2027-01", "duration": 1, "resources": {"team": "1"},
                "requires": ["CLI-ISSUE-00"] if index == 2 else [],
                "conflicts": ["CLI-ISSUE-01"] if index == 3 else [], "evidence_ids": [evidence]
            } for index in range(30)
        }
        schedule_definition = {"periods": periods, "capacities": capacities,
                               "initiatives": initiatives, "node_budget": 10000, "opportunity_node_budget": 200000,
                               "priority_policy_version": "declared-priority/v1",
                               "context_version": None}
        schedule_policy = call("reviewer", "policy_approve", {
            "company": "A", "kind": "multi_period_scheduling", "definition": schedule_definition,
            "approval_reference": "CLI-OWNER-SCHEDULE-30"})
        schedule = call("operator", "schedule_evaluate", {
            "company": "A", "periods": periods, "capacities": capacities,
            "initiatives": initiatives, "node_budget": 10000, "opportunity_node_budget": 200000,
            "policy_version": schedule_policy["policy_version"], "opportunity_node_budget": 200000})
        assert set(schedule["result"]["opportunities"]) == set(initiatives)
        assert all(item["status"] == "EXACT" for item in schedule["result"]["opportunities"].values())
        for key, estimate in schedule["result"]["opportunities"].items():
            if estimate["status"] == "EXACT":
                assert key in estimate["with"]["schedule"]
                assert key not in estimate["without"]["schedule"]
                assert len(estimate["with"]["schedule"]) <= 5
                assert len(estimate["without"]["schedule"]) <= 5
            else:
                assert estimate["opportunity_cost"] is None and estimate["reason"]
        assert len(schedule["result"]["priority_of_attention"]) == 30
        assert len(schedule["result"]["schedule"]) <= 5
        assert call("operator", "schedule_explain", {"version": schedule["version"]})["policy_approval_status"] == "APPROVED"
        from collections import Counter

        opportunity_rows = schedule["result"]["opportunities"]
        unresolved_reasons = Counter(item["reason"] for item in opportunity_rows.values() if item["reason"])
        return {"status": "PASSED", "fixture": "representative", "revision": 6,
                "premature_execution_denied": True, "duplicate_event_idempotent": True,
                "linked_learning_proposal_created": True,
                "opportunity_exact": sum(item["status"] == "EXACT" for item in schedule["result"]["opportunities"].values()),
                "opportunity_attempted": len(opportunity_rows),
                "opportunity_unresolved_reasons": dict(sorted(unresolved_reasons.items())),
                "schedule_base_status": schedule["result"]["status"],
                "opportunity_nodes": sum(item[side]["nodes"] for item in schedule["result"]["opportunities"].values()
                                         for side in ("with", "without"))}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
