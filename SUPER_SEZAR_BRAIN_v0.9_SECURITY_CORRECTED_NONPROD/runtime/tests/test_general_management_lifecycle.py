"""General management lifecycle acceptance through real CLI processes and a file adapter."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from jsonschema import Draft202012Validator, FormatChecker
from verification.governed_cli import governed_cli_call


RUNTIME = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((RUNTIME.parent / "contracts/brain.management.v1.schema.json").read_text())


def stamp(offset=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z")


# This separate process stands in for a NONPROD external adapter or observer.
# It reads the actual persisted exchange file and signs with its own provisioned key.
SIGNER = """
import base64,json,sys
from pathlib import Path
from cryptography.hazmat.primitives.serialization import load_pem_private_key
r=json.loads(Path(sys.argv[1]).read_text())
key=load_pem_private_key(Path(sys.argv[2]).read_bytes(),password=None)
issuer,phase,time,external,observation,override=sys.argv[3:]
body={"contract":"ExecutionReceipt/v1","issuer":issuer,"phase":phase,
      "request_id":r["id"],"decision_hash":override or r["body"]["decision_hash"],
      "occurred_at":time,"external_reference":external,"observation_reference":observation}
canonical=json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(",",":"))
sig=base64.b64encode(key.sign(canonical.encode())).decode()
print(json.dumps({"receipt":body,"signature":sig}))
"""


class ManagementAcceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "runtime-data"
        self.data.mkdir(mode=0o700)
        self.signer_dir = self.root / "fixture-authorities"
        self.signer_dir.mkdir(mode=0o700)
        self.outbox = self.data / "execution-outbox"
        self.tokens = {name: secrets.token_urlsafe(48) for name in
                       ("owner", "other", "approver", "auditor", "auditor2")}
        roles = {"owner": "operator", "other": "operator", "approver": "reviewer",
                 "auditor": "auditor", "auditor2": "auditor"}
        self.roles = roles
        self.write(self.data / "deployment.json", {"company": "ACME"})
        self.write(self.data / "principals.json", {name: {"role": roles[name], "company": "ACME",
            "token_sha256": sha256(token.encode()).hexdigest()} for name, token in self.tokens.items()})
        authorities = {}
        for name, role in [("external-executor", "executor"), ("independent-observer", "observer")]:
            key = Ed25519PrivateKey.generate()
            public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
            self.write(self.signer_dir / (name + ".pem"),
                       key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
            self.write(self.data / (name + ".pem"), public)
            authorities[name] = {"company": "ACME", "role": role, "adapter": "file-outbox/v1",
                                 "public_key_file": name + ".pem", "public_key_sha256": sha256(public).hexdigest()}
        authorities["alias-observer"] = {**authorities["external-executor"], "role": "observer"}
        self.write(self.data / "execution_issuers.json", authorities)
        self.assertEqual(self.call("auditor", "health", flags=["--initialize"])["schema"], 21)
        self.sequence = 0
        self.today = datetime.now(timezone.utc).date().isoformat()
        self.yesterday = (date.fromisoformat(self.today) - timedelta(days=1)).isoformat()

    @staticmethod
    def write(path, value):
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        path.chmod(0o600)

    def validate(self, contract, value):
        validator = Draft202012Validator({**SCHEMA, "$ref": "#/$defs/" + contract},
                                        format_checker=FormatChecker())
        validator.validate(value)

    def call(self, actor, op, payload=None, *, flags=(), error=None, directory=None):
        output = governed_cli_call(
            RUNTIME, directory or self.data, self.tokens, self.roles, actor, op, payload or {},
            flags=flags, timeout=15,
        )
        if error:
            self.assertEqual((output.get("ok"), output.get("error")), (False, error), output)
            return output
        self.assertTrue(output["ok"], (op, output))
        return output["result"]

    def assert_last_governance_failure(self, expected_error_type):
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            row = conn.execute(
                "SELECT details FROM governance_authorization_events "
                "WHERE state='EXECUTION_FAILED' ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
        self.assertIsNotNone(row, "expected a recorded D13 execution failure")
        self.assertEqual(json.loads(row[0])["error_type"], expected_error_type)

    def enqueue(self, actor, issue, action, revision, payload=None, predecessor=None, event_id=None, error=None):
        self.sequence += 1
        request = {"event_id": event_id or ("event-" + str(self.sequence)), "issue_id": issue,
                   "expected_revision": revision, "action": action, "payload": payload or {},
                   "predecessor_id": predecessor}
        self.validate("GovernanceCommand", request)
        response = self.call(actor, "management_enqueue", request, error=error)
        if not error:
            self.validate("GovernanceEvent", response)
        return response

    def step(self):
        row = self.call("auditor", "management_step")
        if row["state"] != "IDLE":
            self.validate("GovernanceEvent", row)
        return row

    def apply(self, actor, issue, action, revision, payload=None, state="COMPLETED"):
        if action == "learn" and state == "COMPLETED" and "quality_input_snapshot_id" not in payload:
            decision_id = self.call("auditor", "management_read", {"issue_id": issue})["issue"]["decision_id"]
            assessment = self.call("auditor", "quality_measure_decision", {
                "decision_id": decision_id, "request_id": "quality-" + issue,
                "external_factors": [], "attribution": "UNKNOWN", "rationale": "Measured fixture"})
            payload = {**payload, "quality_input_snapshot_id": assessment["learning_input"]["snapshot_id"]}
        token = self.enqueue(actor, issue, action, revision, payload)
        row = self.step()
        self.assertEqual((row["event_id"], row["state"]), (token["event_id"], state), row)
        return row["result"]["artifact"] if row["result"] else row

    def ingest(self, kind, fields):
        return self.call("owner", "ingest", {"kind": kind, "source": "NONPROD office fixture", "rows": [fields],
                         "mapping": {name: name for name in fields}, "as_of": self.today})["records"][0]

    def analysis(self, subject, *, portfolio=False, revenue=100):
        evidence = self.ingest("performance", {"company": "ACME", "product": subject, "day": self.yesterday,
                               "site": "HQ", "channel": "retail", "currency": "IQD", "units": 10,
                               "planned_units": 15, "revenue": revenue, "planned_revenue": 150,
                               "cost": 60, "planned_cost": 60})
        if portfolio:
            analyzed = self.call("owner", "portfolio_evaluate", {"company": "ACME", "horizon": "day",
                "unit": "IQD", "capacity": {"crew": 1}, "conflicts": [],
                "decisions": {"repair": {"value": 20, "attention": 9, "resources": {"crew": 1}, "requires": [],
                                          "evidence_ids": [evidence["id"]]}}})
        else:
            analyzed = self.call("owner", "performance_analyze", {"company": "ACME", "dimensions": ["site"],
                                                                  "evidence_ids": [evidence["id"]]})
        self.validate("AnalyticalSnapshot", analyzed)
        return evidence, analyzed

    def issue_payload(self, subject, snapshot_id, classification="deviation"):
        return {"snapshot_id": snapshot_id, "classification": classification, "subject": subject,
                "severity": "high", "dimensions": {"site": "HQ"},
                "start": self.yesterday, "end": self.yesterday}

    def prepare(self, subject, *, portfolio=False, entity_type=None, explain=True):
        evidence, analysis = self.analysis(subject, portfolio=portfolio)
        opened = self.apply("owner", subject, "open", 0, self.issue_payload(subject, analysis["version"]))
        self.validate("ManagementIssue", opened["body"])
        self.assertEqual(opened["body"]["evidence_ids"], [evidence["id"]])
        if not portfolio:
            self.assertEqual(opened["body"]["finding"]["value"], "-50")
        self.assertEqual(opened["body"]["lineage"][evidence["id"]]["revenue"]["column"], "revenue")
        options = {name: {"effects": {"value": value}, "evidence_ids": [evidence["id"]],
                          "assumptions": ["bound scenario estimate"]} for name, value in (("adjust", 30), ("inaction", 0))}
        objectives = {"value": {"unit": "IQD", "horizon": "day", "direction": "maximize",
                                "reference": 0, "scale": 10, "weight": 1, "priority": 0,
                                "minimum": 0, "maximum": None}}
        context_version = "management-acceptance/v1"

        def approve(kind, definition):
            return self.call("approver", "policy_approve", {
                "company": "ACME", "kind": kind, "definition": definition,
                "approval_reference": "fixture-independent-approval"})["policy_version"]

        strategic_policy = approve("strategic_alignment", {"strategy": objectives, "constraints": []})
        strategy = self.call("owner", "strategic_evaluate", {
            "company": "ACME", "strategy": objectives, "alternatives": options,
            "policy_version": strategic_policy, "context_version": context_version})
        capacities = {"crew": 1}
        conflict_policy = {
            "horizon": "day", "capacity": capacities, "relationships": [],
            "strategy_snapshot_id": strategy["version"], "context_version": context_version,
        }
        issues = {key: {"value": value, "priority": value, "resources": {"crew": 1},
                        "objectives": ["value"]} for key, value in (("adjust", 30), ("inaction", 0))}
        conflict = self.call("owner", "conflict_evaluate", {
            **conflict_policy, "company": "ACME", "issues": issues,
            "policy_version": approve("conflict_resolution", conflict_policy)})
        decisions = {key: {"value": item["value"], "attention": item["priority"],
                           "resources": item["resources"], "requires": [],
                           "evidence_ids": [evidence["id"]], "objective_ids": ["value"],
                           "attention_factors": dict.fromkeys(
                               ("impact", "expected_loss", "risk", "urgency", "dependency_impact", "confidence"),
                               "0.5")} for key, item in issues.items()}
        portfolio_policy = {
            "horizon": "day", "unit": "IQD", "capacity": capacities, "decisions": decisions,
            "conflicts": [], "conflict_snapshot_id": conflict["version"],
            "strategy_snapshot_id": strategy["version"],
            "attention_policy_version": "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1",
            "context_version": context_version,
        }
        allocation = self.call("owner", "portfolio_evaluate", {
            **portfolio_policy, "company": "ACME", "policy_version": approve("portfolio_allocation", portfolio_policy)})
        self.assertEqual(allocation["inputs"]["strategy_snapshot_id"], strategy["version"])
        measurement = {"subject": subject, "metric": "contribution", "unit": "IQD",
                       "baseline": 40, "target": 60, "expected": 65, "start": self.today, "end": self.today}
        forecast_link = {}
        if entity_type:
            measurement.update(entity_type=entity_type,currency="IQD",aggregation="sum")
            history = []
            for offset in (3, 2, 1):
                observed_day = (date.fromisoformat(self.today) - timedelta(days=offset)).isoformat()
                history.append(self.ingest("entity_observation", {
                    "company": "ACME", "entity_type": entity_type, "entity_id": subject,
                    "metric": "contribution", "unit": "IQD", "currency": "IQD", "day": observed_day,
                    "observed_at": observed_day + "T12:00:00Z", "observed_value": "60"})["id"])
            forecast = self.call("owner", "forecast_create", {"kind": "entity_observation",
                                 "evidence_ids": history, "window": 2, "horizon": 1})
            forecast_link["forecast_version"] = forecast["version"]
        decision = self.apply("owner", subject, "propose", 1,
                              {"strategy_snapshot_id": strategy["version"], "measurement": measurement,
                               "conflict_snapshot_id": conflict["version"],
                               "portfolio_snapshot_id": allocation["version"], **forecast_link})
        self.call("approver", "quality_review_decision", {
            "decision_id": decision["id"],
            "ratings": dict.fromkeys(("evidence", "assumptions", "alternatives", "risk", "policy", "traceability"), "ADEQUATE"),
            "rationale": "Independent acceptance fixture"})
        self.validate("DecisionRevision", decision["body"])
        self.assertEqual(decision["body"]["recommendation"], "adjust")
        self.assertEqual(self.call("auditor", "replay", {"decision_id": decision["id"]}), decision["body"])
        if explain:
            self.assertEqual(self.call("auditor", "explain", {"decision_id": decision["id"]})["recommendation"], "adjust")
        return decision, analysis

    def receipt(self, path, phase, *, issuer=None, time=None, override=""):
        issuer = issuer or ("independent-observer" if phase == "corroboration" else "external-executor")
        key = "external-executor" if issuer == "alias-observer" else issuer
        out = subprocess.run([sys.executable, "-c", SIGNER, str(path), str(self.signer_dir / (key + ".pem")),
                              issuer, phase, time or stamp(), "TEST-ERP-4821", "separate-record-" + phase, override],
                             check=True, text=True, capture_output=True, timeout=10)
        result = json.loads(out.stdout)
        self.validate("ExecutionReceipt", result["receipt"])
        return result

    def verify_execution(self, subject, request, evidence):
        # The new decision lifecycle requires a signed responsibility-level
        # execution result and independent verification before measurement.
        execution_evidence_ids = evidence.get("evidence_ids") or [evidence["evidence_id"]]
        artifacts = self.call(
            "auditor", "management_read", {"issue_id": subject}
        )["artifacts"]
        assignment = next(
            item for item in artifacts
            if item["kind"] == "ResponsibilityAssignment/v1"
        )
        report = {
            "contract": "ExecutionResultReport/v1",
            "issuer": "external-executor",
            "request_id": request["id"],
            "decision_hash": request["body"]["decision_hash"],
            "assignment_id": assignment["id"],
            "status": "COMPLETED",
            "responsibility_results": [{
                "responsibility": assignment["body"]["responsibilities"][0],
                "status": "COMPLETED",
                "evidence_ids": execution_evidence_ids,
            }],
            "evidence_ids": execution_evidence_ids,
            "occurred_at": stamp(),
            "external_reference": "TEST-ERP-4821",
            "observation_reference": "completed-execution-observation",
            "reason": "The assigned local fixture execution was completed.",
        }

        def sign_execution_body(body, key_path):
            script = (
                "import base64,json,sys; "
                "from pathlib import Path; "
                "from cryptography.hazmat.primitives.serialization import load_pem_private_key; "
                "b=json.load(sys.stdin); "
                "k=load_pem_private_key(Path(sys.argv[1]).read_bytes(),password=None); "
                "s=json.dumps(b,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); "
                "print(base64.b64encode(k.sign(s)).decode())"
            )
            signed = subprocess.run(
                [sys.executable, "-c", script, str(key_path)],
                input=json.dumps(body, ensure_ascii=False), check=True,
                text=True, capture_output=True, timeout=10,
            )
            return signed.stdout.strip()

        result = self.call("owner", "execution_result_report", {
            "issue_id": subject,
            "report": report,
            "signature": sign_execution_body(
                report, self.signer_dir / "external-executor.pem"
            ),
        })

        verifier_evidence = self.ingest("business_actual", {
            "company": "ACME", "product": subject, "metric": "contribution",
            "unit": "IQD", "day": self.today, "units": "63",
        })
        report_fingerprint = sha256(json.dumps(
            [result["id"], result["body"]],
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()
        verification = {
            "contract": "ExecutionResultVerification/v1",
            "issuer": "independent-observer",
            "result_id": result["id"],
            "request_id": request["id"],
            "report_fingerprint": report_fingerprint,
            "status": "CONFIRMED",
            "verified_at": stamp(),
            "evidence_ids": [verifier_evidence["id"]],
            "observation_reference": "independent-completed-execution-observation",
        }
        self.call("auditor", "execution_result_verify", {
            "issue_id": subject,
            "result_id": result["id"],
            "verification": verification,
            "signature": sign_execution_body(
                verification, self.signer_dir / "independent-observer.pem"
            ),
        })

    def complete(self, subject, *, portfolio=False, negative=False, entity_type=None, rollback=True):
        proposal, analysis = self.prepare(subject, portfolio=portfolio,entity_type=entity_type)
        decision = proposal
        approval = {"decision_hash": proposal["decision_hash"]}
        if negative:
            self.enqueue("other", subject, "approve", 2, approval, error="PermissionError")
            self.apply("approver", subject, "approve", 1, approval, state="DEAD")
        self.validate("Approval", self.apply("approver", subject, "approve", 2, approval)["body"])
        assignment = {"owner": "owner", "responsibilities": ["execute approved local fixture"], "deadline": stamp(240)}
        self.validate("ResponsibilityAssignment", self.apply("approver", subject, "assign", 3, assignment)["body"])
        if negative:
            self.apply("other", subject, "request", 4, {"adapter": "file-outbox/v1"}, state="DEAD")
        request = self.apply("owner", subject, "request", 4, {"adapter": "file-outbox/v1"})
        self.validate("ExecutionRequest", request["body"])
        if negative:
            self.enqueue("auditor", subject, "dispatch", 5, event_id="dispatch-retry")
            self.assertEqual(self.step()["state"], "RETRY")
        self.outbox.mkdir(mode=0o700, exist_ok=True)
        if negative:
            dispatched = self.step()
            self.assertEqual((dispatched["state"], dispatched["attempts"]), ("COMPLETED", 2))
        else:
            self.apply("auditor", subject, "dispatch", 5)
        path = self.outbox / (request["id"] + ".json")
        self.assertEqual(json.loads(path.read_text()), request)
        ack = self.receipt(path, "acknowledgement")
        if negative:
            wrong = self.receipt(path, "acknowledgement", override="0" * 64)
            self.apply("owner", subject, "acknowledge", 6, wrong, state="DEAD")
            early = self.receipt(path, "acknowledgement", time=stamp(-86400))
            self.apply("owner", subject, "acknowledge", 6, early, state="DEAD")
            changed = json.loads(json.dumps(ack))
            changed["receipt"]["observation_reference"] = "changed-after-signing"
            self.apply("owner", subject, "acknowledge", 6, changed, state="DEAD")
        self.apply("owner", subject, "acknowledge", 6, ack)
        self.apply("owner", subject, "claim", 7, self.receipt(path, "claim"))
        if negative:
            self.apply("owner", subject, "corroborate", 8, self.receipt(path, "corroboration", issuer="external-executor"), state="DEAD")
            self.apply("owner", subject, "corroborate", 8, self.receipt(path, "corroboration", issuer="alias-observer"), state="DEAD")
        accepted = self.apply("owner", subject, "corroborate", 8, self.receipt(path, "corroboration"))
        self.assertEqual(accepted["body"]["status"], "INDEPENDENT_SIGNED_CORROBORATION")
        self.validate("StoredExecutionReceipt", accepted["body"])
        if negative:
            missing = {"evidence_id": "0" * 64, "external_factors": [], "uncertainty": "Fixture only"}
            self.apply("owner", subject, "measure", 9, missing, state="DEAD")
            self.apply("owner", subject, "learn", 9, {"lesson": "premature", "priority": "high"}, state="DEAD")
        if entity_type:
            sample={"company":"ACME","entity_type":entity_type,"entity_id":subject,"metric":"contribution",
                    "unit":"IQD","currency":"IQD","day":self.today,"observed_at":stamp(),"observed_value":"63"}
            for changes in ({"entity_id":"other"},{"currency":"USD"},{"unit":"USD"}):
                wrong=self.ingest("entity_observation",{**sample,**changes})
                self.apply("owner",subject,"measure",9,{"evidence_ids":[wrong["id"]],"external_factors":[],
                    "uncertainty":"audit fixture"},state="DEAD")
            actual=self.ingest("entity_observation",sample)
            evidence={"evidence_ids":[actual["id"]]}
        else:
            actual = self.ingest("business_actual", {"company": "ACME", "product": subject, "metric": "contribution",
                                 "unit": "IQD", "day": self.today, "units": "63"})
            evidence={"evidence_id":actual["id"]}
        self.verify_execution(subject, request, evidence)
        outcome = self.apply("owner", subject, "measure", 9,
                             {**evidence, "external_factors": [], "uncertainty": "No counterfactual"})
        self.validate("OutcomeMeasurement", outcome["body"])
        diagnosis = outcome["body"]["outcome_diagnosis"]
        self.assertEqual(diagnosis["classification"], "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_COMPLETED")
        self.assertEqual(diagnosis["estimation_error"]["status"], "CANDIDATE_ONLY")
        self.assertEqual(
            diagnosis["estimation_error"]["causal_attribution"],
            "NOT_ESTABLISHED"
        )
        self.assertEqual(outcome["body"]["execution_assessment"]["execution_failure_assessment"],
                         "INDEPENDENTLY_CONFIRMED_COMPLETED")
        self.assertEqual(outcome["body"]["external_factor_evidence"], [])
        self.assertEqual(outcome["body"]["deltas"], {"baseline": "23", "target": "3", "expected": "-2"})
        self.assertIsNone(outcome["body"]["attributed_impact"])
        portfolio_context = outcome["body"]["portfolio_context"]
        self.assertEqual(portfolio_context["strategy_snapshot_id"], decision["body"]["strategy_snapshot_id"])
        self.assertEqual(portfolio_context["conflict_snapshot_id"], decision["body"]["conflict_snapshot_id"])
        self.assertEqual(portfolio_context["portfolio_snapshot_id"], decision["body"]["portfolio_snapshot_id"])
        self.assertEqual(portfolio_context["recommendation"], decision["body"]["recommendation"])
        self.assertIn(portfolio_context["recommendation"], portfolio_context["selected_decisions"])
        self.assertIn("modeled_opportunity_cost", portfolio_context)
        self.assertIn("displaced_decisions", portfolio_context)
        self.assertEqual(portfolio_context["opportunity_cost_basis"],
                         "EX_ANTE_FEASIBLE_ALLOCATION_COUNTERFACTUAL")
        self.assertEqual(portfolio_context["objective_measurement_status"], "NOT_DIRECTLY_MEASURED")
        self.assertEqual(portfolio_context["causal_attribution_status"], "NOT_ESTABLISHED")
        portfolio_review = self.call("auditor", "portfolio_outcomes",
                                     {"version": portfolio_context["portfolio_snapshot_id"]})
        self.assertEqual(portfolio_review["kind"], "portfolio_outcome/v1")
        self.assertIn(portfolio_review["result"]["status"], ("COMPLETE", "PARTIAL"))
        self.assertEqual(portfolio_review["result"]["coverage"]["measured_decisions"], 1)
        self.assertEqual(portfolio_review["result"]["coverage"]["measurement_records"], 1)
        self.assertEqual(portfolio_review["result"]["outcomes"][0]["measurement_count"], 1)
        self.assertEqual(portfolio_review["result"]["outcomes"][0]["additional_measurements"], [])
        measured_rows = [item for item in portfolio_review["result"]["outcomes"]
                         if item.get("outcome_id") == outcome["id"]]
        self.assertEqual(len(measured_rows), 1)
        self.assertEqual(portfolio_review["result"]["causal_attribution"], "NOT_ESTABLISHED")
        self.apply("approver", subject, "close", 10)
        learn = self.apply("owner", subject, "learn", 11, {"lesson": "Review action cost", "priority": "medium"})
        self.validate("LearningProposal", learn["body"])
        self.assertEqual(learn["body"]["portfolio_context"], portfolio_context)
        self.assertEqual(learn["body"]["learning_basis"]["outcome_id"], outcome["id"])
        if entity_type:
            accuracy = learn["body"]["quality_assessment"]["body"]["forecast_accuracy"]
            self.assertEqual(accuracy["status"], "ASSESSABLE")
            self.assertEqual(accuracy["forecast_version"], proposal["body"]["forecast_version"])
            self.assertEqual(accuracy["metrics"]["mae"], "3")
        if negative:
            self.enqueue("owner", subject, "publish_learning", 12, error="PermissionError")
            self.apply("approver", subject, "publish_learning", 12, state="DEAD")
        self.apply("approver", subject, "approve_learning", 12)
        publication = self.apply("approver", subject, "publish_learning", 13)
        self.assertEqual(publication["body"]["proposal_id"], learn["id"])
        following = self.apply("owner", subject + "-follow", "open", 0,
                               self.issue_payload(subject, analysis["version"]))
        self.assertEqual(following["body"]["advisory_lesson"]["id"], learn["id"])
        if rollback:
            if negative:
                token = self.enqueue("approver", subject, "rollback_learning", 14, event_id="stable-rollback")
                self.assertEqual(token, self.enqueue("approver", subject, "rollback_learning", 14, event_id="stable-rollback"))
                done = self.step()
                self.assertEqual(done["state"], "COMPLETED")
                self.assertEqual(done, self.enqueue("approver", subject, "rollback_learning", 14, event_id="stable-rollback"))
                self.enqueue("approver", subject, "rollback_learning", 13, event_id="stable-rollback", error="PermissionError")
                self.assert_last_governance_failure("ValueError")
            else:
                self.apply("approver", subject, "rollback_learning", 14)
            after = self.apply("owner", subject + "-after", "open", 0, self.issue_payload(subject, analysis["version"]))
            self.assertIsNone(after["body"]["advisory_lesson"])
        else:
            after = self.apply("owner", subject + "-after", "open", 0, self.issue_payload(subject, analysis["version"]))
            self.assertEqual(after["body"]["advisory_lesson"]["id"], learn["id"])
        history = self.call("auditor", "management_read", {"issue_id": subject})
        if rollback:
            self.assertEqual(history["issue"]["stage"], "LEARNING_ROLLED_BACK")
        self.assertEqual(self.call("auditor", "replay", {"decision_id": proposal["id"]}), proposal["body"])
        for artifact in history["artifacts"]:
            if artifact["kind"] == "DecisionProposal/v1":
                self.validate("DecisionProposal", artifact["body"])
        self.assertEqual(len(list(self.outbox.glob("*.json"))), 1)
        return history

    def test_commercial_performance_from_intake_to_governed_learning(self):
        history = self.complete("commercial-pricing", negative=True)
        self.call("auditor", "backup", {"name": "lifecycle.sqlite"})
        restore = self.root / "recovered"
        restore.mkdir(mode=0o700)
        for name in ("principals.json", "deployment.json"):
            self.write(restore / name, (self.data / name).read_bytes())
        self.write(restore / "brain.sqlite", (self.data / "lifecycle.sqlite").read_bytes())
        self.assertEqual(self.call("auditor", "management_read", {"issue_id": "commercial-pricing"},
                                   directory=restore), history)

    def test_learning_rollback_replays_after_precommit_process_interruption(self):
        history = self.complete("learning-crash-replay", rollback=False)
        lesson = next(item for item in history["artifacts"] if item["kind"] == "LearningProposal/v1")
        queued = self.enqueue("approver", "learning-crash-replay", "rollback_learning", 14,
                              event_id="crash-before-rollback-commit")

        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import Management
        from rc3.independent.store import Brain
        from rc3.independent.trust_boundary import verify_database

        brain = Brain(self.data, self.roles, company="ACME")
        try:
            with self.assertRaisesRegex(RuntimeError, "simulated process interruption"):
                with brain.db.transaction() as conn:
                    row = conn.execute("SELECT * FROM governance_events WHERE id=?",
                                       (queued["event_id"],)).fetchone()
                    self.assertEqual(row["state"], "QUEUED")
                    Management(brain).apply(
                        conn, row["actor"], row["issue_id"], row["action"],
                        row["expected_revision"], json.loads(row["payload"])
                    )
                    raise RuntimeError("simulated process interruption")
        finally:
            brain.db.close()

        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            row = conn.execute("SELECT state,attempts FROM governance_events WHERE id=?",
                               (queued["event_id"],)).fetchone()
            self.assertEqual(row, ("QUEUED", 0))
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM general_artifacts WHERE kind='LearningRollback/v1' "
                "AND json_extract(body,'$.proposal_id')=?", (lesson["id"],)
            ).fetchone()[0], 0)

        completed = self.call("auditor", "management_step")
        self.assertEqual((completed["event_id"], completed["state"], completed["attempts"]),
                         (queued["event_id"], "COMPLETED", 1))
        idle = self.call("auditor", "management_step")
        self.assertEqual(idle["state"], "IDLE")

        recovered = sqlite3.connect(self.data / "brain.sqlite")
        recovered.row_factory = sqlite3.Row
        self.addCleanup(recovered.close)
        self.assertTrue(verify_database(recovered)["verified"])
        self.assertIsNone(Management._active(
            recovered, "ACME", history["issue"]["body"]["classification"]
        ))
        self.assertEqual(recovered.execute(
            "SELECT COUNT(*) FROM general_artifacts WHERE kind='LearningRollback/v1' "
            "AND json_extract(body,'$.proposal_id')=?", (lesson["id"],)
        ).fetchone()[0], 1)

    def test_active_learning_backup_restore_revalidates_publication_ledger(self):
        history = self.complete("backup-active-learning", rollback=False)
        lesson = next(item for item in history["artifacts"] if item["kind"] == "LearningProposal/v1")
        self.call("auditor", "backup", {"name": "active-learning.sqlite"})
        restore = self.root / "active-learning-recovered"
        restore.mkdir(mode=0o700)
        for name in ("principals.json", "deployment.json"):
            self.write(restore / name, (self.data / name).read_bytes())
        self.write(restore / "brain.sqlite", (self.data / "active-learning.sqlite").read_bytes())

        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import Management
        from rc3.independent.trust_boundary import TrustBoundaryError, verify_database

        recovered_db = sqlite3.connect(restore / "brain.sqlite")
        recovered_db.row_factory = sqlite3.Row
        self.addCleanup(recovered_db.close)
        self.assertTrue(verify_database(recovered_db)["verified"])
        self.assertEqual(
            Management._active(recovered_db, "ACME", history["issue"]["body"]["classification"]),
            lesson["id"],
        )

        recovered_db.execute(
            "UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
            ("0" * 64, "ACME", history["issue"]["body"]["classification"]),
        )
        with self.assertRaises(TrustBoundaryError):
            verify_database(recovered_db)

    def test_correction_impacts_execution_outcome_and_learning_without_mutation(self):
        subject = "correction-lifecycle"
        history = self.complete(subject)
        decision = history["revisions"][0]["id"]
        original = self.call("auditor", "replay", {"decision_id": decision})
        candidate = self.ingest("performance", {"company": "ACME", "product": subject, "day": self.yesterday,
            "site": "HQ", "channel": "retail", "currency": "IQD", "units": 10,
            "planned_units": 15, "revenue": 221, "planned_revenue": 150, "cost": 60, "planned_cost": 60})
        key = candidate["conflict_id"]
        common = {"conflict_id": key, "rationale": "Confirmed correction", "authorization_reference": "fixture"}
        self.call("approver", "evidence_conflict_transition", {**common, "request_id": "review", "action": "review",
                                                              "expected_revision": 0})
        staged = self.call("auditor", "evidence_conflict_read", {"conflict_id": key})
        result = self.call("auditor", "evidence_conflict_transition", {**common, "request_id": "resolve",
            "action": "supersede", "expected_revision": 1, "selection": staged["submissions"][0]["submission_id"],
            "effective_at": self.yesterday + "T00:00:00Z"})
        impact = self.call("auditor", "evidence_impacts", {"correction_id": result["correction_id"]})
        objects = {x["object_id"]: x for x in impact["objects"]}
        self.assertEqual(objects[decision]["classification"], "HUMAN_RECONSIDERATION")
        self.assertTrue({"snapshot", "issue", "recommendation", "execution", "outcome", "learning"}
                        <= {item["kind"] for item in objects.values()})
        self.assertEqual(self.call("auditor", "management_read", {"issue_id": subject}), history)
        self.assertEqual(self.call("auditor", "replay", {"decision_id": decision}), original)

    def test_operational_portfolio_from_allocation_to_governed_learning(self):
        self.complete("service-capacity", portfolio=True)

    def test_portfolio_outcomes_reject_tampered_historical_decision_revision(self):
        subject = "portfolio-decision-revision-integrity"
        self.complete(subject, portfolio=True)
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            outcome = conn.execute(
                "SELECT a.decision_id,a.body FROM general_artifacts a JOIN general_artifact_sequence s ON s.artifact_id=a.id WHERE a.issue_id=? AND a.kind='OutcomeMeasurement/v1' ORDER BY s.sequence DESC LIMIT 1",
                (subject,)).fetchone()
            self.assertIsNotNone(outcome)
            decision_id, outcome_body = outcome
            portfolio_version = json.loads(outcome_body)["portfolio_context"]["portfolio_snapshot_id"]
            decision = conn.execute("SELECT trace,checksum FROM decisions WHERE id=?", (decision_id,)).fetchone()
            self.assertIsNotNone(decision)
            original_trace, checksum = decision
            altered = json.loads(original_trace)
            altered["recommendation"] = "tampered-recommendation"
            conn.execute("UPDATE decisions SET trace=? WHERE id=?",
                         (json.dumps(altered, ensure_ascii=False, sort_keys=True, separators=(",", ":")), decision_id))
        self.call("auditor", "portfolio_outcomes", {"version": portfolio_version}, error="ValueError")
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            conn.execute("UPDATE decisions SET trace=?,checksum=? WHERE id=?",
                         (original_trace, checksum, decision_id))

    def test_unresolved_conflict_and_altered_source(self):
        evidence, analysis = self.analysis("warehouse-load")
        conflict = self.ingest("performance", {"company": "ACME", "product": "warehouse-load", "day": self.yesterday,
            "site": "HQ", "channel": "retail", "currency": "IQD", "units": 10,
            "planned_units": 15, "revenue": 200, "planned_revenue": 150, "cost": 60, "planned_cost": 60})
        self.assertEqual(conflict["status"], "INSUFFICIENT")
        result = self.apply("owner", "conflict", "open", 0,
                            self.issue_payload("warehouse-load", conflict["conflict_snapshot_id"], "data_conflict"))
        self.assertEqual(result["body"]["conflict_details"]["status"], "UNRESOLVED")
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            payload = json.loads(conn.execute("SELECT body FROM evidence WHERE id=?", (evidence["id"],)).fetchone()[0])
            payload["data"]["revenue"] = "9999"
            conn.execute("UPDATE evidence SET body=? WHERE id=?", (json.dumps(payload), evidence["id"]))
        failure = self.apply("owner", "tampered", "open", 0, self.issue_payload("warehouse-load", analysis["version"]), state="DEAD")
        self.assertIn("integrity", failure["reason"])

    def test_dead_predecessor_blocks_dependent_and_retries_are_bounded(self):
        self.call("owner", "management_step", error="PermissionError")
        _, analysis = self.analysis("delayed")
        self.enqueue("owner", "out-of-order", "open", 1, self.issue_payload("delayed", analysis["version"]), event_id="bad-parent")
        self.enqueue("owner", "out-of-order", "propose", 1, {"strategy_snapshot_id": "a" * 64,
            "measurement": {"subject": "delayed", "metric": "units", "unit": "items", "baseline": 0,
                            "target": 1, "expected": 1, "start": self.today, "end": self.today}}, predecessor="bad-parent")
        self.assertEqual(self.step()["state"], "DEAD")
        self.assertEqual(self.step()["state"], "BLOCKED")
        proposed, _ = self.prepare("retry-bound")
        self.apply("approver", "retry-bound", "approve", 2, {"decision_hash": proposed["decision_hash"]})
        self.apply("approver", "retry-bound", "assign", 3, {"owner": "owner", "responsibilities": ["test"],
                                                            "deadline": stamp(60)})
        self.apply("owner", "retry-bound", "request", 4, {"adapter": "file-outbox/v1"})
        self.enqueue("auditor", "retry-bound", "dispatch", 5)
        self.assertEqual([self.step()["state"] for _ in range(3)], ["RETRY", "RETRY", "DEAD"])
        self.assertEqual(self.step()["state"], "IDLE")

    def test_rejected_revision_is_preserved_and_new_revision_requires_approval(self):
        rejected, _ = self.prepare("replaceable")
        self.apply("approver", "replaceable", "reject", 2,
                   {"decision_hash": rejected["decision_hash"], "reason": "Review alternatives again"})
        payload = {key: rejected["body"][key] for key in ("strategy_snapshot_id", "conflict_snapshot_id", "portfolio_snapshot_id", "measurement")}
        replacement = self.apply("owner", "replaceable", "propose", 3, payload)
        self.assertNotEqual(rejected["id"], replacement["id"])
        self.apply("approver", "replaceable", "approve", 4,
                   {"decision_hash": rejected["decision_hash"]}, state="DEAD")
        self.apply("approver", "replaceable", "approve", 4, {"decision_hash": replacement["decision_hash"]})
        self.assertEqual(self.call("auditor", "replay", {"decision_id": rejected["id"]}), rejected["body"])
        view = self.call("auditor", "management_read", {"issue_id": "replaceable"})
        self.assertEqual([row["id"] for row in view["revisions"]], [rejected["id"], replacement["id"]])

    def test_schema_rejects_incomplete_execution_receipt(self):
        from jsonschema.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.validate("ExecutionReceipt", {"contract": "ExecutionReceipt/v1", "issuer": "only"})

    def _guard02a_state(self, subject):
        view = self.call("auditor", "management_read", {"issue_id": subject})
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            execution = conn.execute("SELECT * FROM management_execution WHERE issue_id=?", (subject,)).fetchone()
            actions = conn.execute("SELECT action, details FROM journal WHERE reference=? AND action NOT IN ('management_enqueue','management_step') ORDER BY sequence",
                                   (subject,)).fetchall()
        outbox = sorted((path.name, path.read_bytes()) for path in self.outbox.glob("*.json"))
        return view["issue"], view["artifacts"], view["revisions"], execution, actions, outbox

    def _guard02a_conflict(self, subject):
        reported = self.ingest("performance", {
            "company": "ACME", "product": subject, "day": self.yesterday, "site": "HQ", "channel": "retail",
            "currency": "IQD", "units": 10, "planned_units": 15, "revenue": 221,
            "planned_revenue": 150, "cost": 60, "planned_cost": 60})
        self.assertEqual(reported["status"], "INSUFFICIENT")
        return reported

    def _guard02a_rejected(self, actor, subject, action, revision, payload=None):
        before = self._guard02a_state(subject)
        row = self.apply(actor, subject, action, revision, payload, state="DEAD")
        self.assertRegex(row["reason"], "ineligible|unresolved")
        self.assertEqual(self._guard02a_state(subject), before)
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            receipt = conn.execute("SELECT state, reason FROM governance_events WHERE id=?",
                                   (row["event_id"],)).fetchone()
            audit_rows = conn.execute("SELECT action, details FROM journal WHERE reference=? "
                                      "AND json_extract(details,'$.event_id')=? ORDER BY sequence",
                                      (subject, row["event_id"])).fetchall()
        self.assertEqual(receipt, ("DEAD", row["reason"]))
        self.assertEqual([item[0] for item in audit_rows], ["management_enqueue", "management_step"])
        self.assertEqual(json.loads(audit_rows[1][1])["state"], "DEAD")
        self.call("auditor", "audit_checkpoint")
        _, positive = self.analysis(subject + "-unrelated")
        self.assertTrue(positive["version"])

    def _guard02a_execution_stage(self, subject, stage):
        proposal, _ = self.prepare(subject)
        self.apply("approver", subject, "approve", 2, {"decision_hash": proposal["decision_hash"]})
        if stage < 4:
            return None
        self.apply("approver", subject, "assign", 3,
                   {"owner": "owner", "responsibilities": ["reconcile local fixture"], "deadline": stamp(240)})
        if stage < 5:
            return None
        request = self.apply("owner", subject, "request", 4, {"adapter": "file-outbox/v1"})
        if stage < 6:
            return None
        self.outbox.mkdir(mode=0o700, exist_ok=True)
        self.apply("auditor", subject, "dispatch", 5)
        path = self.outbox / (request["id"] + ".json")
        for revision, action, phase in [(6, "acknowledge", "acknowledgement"),
                                        (7, "claim", "claim"), (8, "corroborate", "corroboration")]:
            if stage <= revision:
                break
            self.apply("owner", subject, action, revision, self.receipt(path, phase))
        return path

    def test_02a_assignment_blocks_conflicted_decision(self):
        subject = "guard-assign"
        self._guard02a_execution_stage(subject, 3)
        self._guard02a_conflict(subject)
        self._guard02a_rejected("approver", subject, "assign", 3,
                                {"owner": "owner", "responsibilities": ["fixture"], "deadline": stamp(240)})

    def test_02a_acknowledgement_blocks_conflicted_decision(self):
        subject = "guard-ack"
        path = self._guard02a_execution_stage(subject, 6)
        self._guard02a_conflict(subject)
        self._guard02a_rejected("owner", subject, "acknowledge", 6, self.receipt(path, "acknowledgement"))

    def test_02a_execution_claim_blocks_conflicted_decision(self):
        subject = "guard-claim"
        path = self._guard02a_execution_stage(subject, 7)
        self._guard02a_conflict(subject)
        self._guard02a_rejected("owner", subject, "claim", 7, self.receipt(path, "claim"))

    def test_02a_corroboration_blocks_conflicted_decision(self):
        subject = "guard-corroborate"
        path = self._guard02a_execution_stage(subject, 8)
        self._guard02a_conflict(subject)
        self._guard02a_rejected("owner", subject, "corroborate", 8, self.receipt(path, "corroboration"))

    def test_02a_close_blocks_conflicted_outcome(self):
        subject = "guard-close"
        path = self._guard02a_execution_stage(subject, 9)
        facts = {"company": "ACME", "product": subject, "metric": "contribution", "unit": "IQD",
                 "day": self.today, "units": "63"}
        actual = self.ingest("business_actual", facts)
        self.verify_execution(subject, json.loads(path.read_text()), {"evidence_id": actual["id"]})
        self.apply("owner", subject, "measure", 9, {"evidence_id": actual["id"],
                   "external_factors": [], "uncertainty": "No counterfactual"})
        self.ingest("business_actual", {**facts, "units": "67"})
        self._guard02a_rejected("approver", subject, "close", 10)

    def test_02a_approve_blocks_conflicted_decision(self):
        subject = "guard-approve"
        decision, _ = self.prepare(subject)
        self._guard02a_conflict(subject)
        self._guard02a_rejected("approver", subject, "approve", 2,
                                {"decision_hash": decision["decision_hash"]})

    def test_02a_dispatch_blocks_conflicted_decision(self):
        subject = "guard-dispatch"
        self._guard02a_execution_stage(subject, 5)
        self.outbox.mkdir(mode=0o700, exist_ok=True)
        self._guard02a_conflict(subject)
        self._guard02a_rejected("auditor", subject, "dispatch", 5)

    def test_02a_measure_blocks_conflicted_actual(self):
        subject = "guard-measure"
        path = self._guard02a_execution_stage(subject, 9)
        facts = {"company": "ACME", "product": subject, "metric": "contribution", "unit": "IQD",
                 "day": self.today, "units": "63"}
        actual = self.ingest("business_actual", facts)
        self.verify_execution(subject, json.loads(path.read_text()), {"evidence_id": actual["id"]})
        self.ingest("business_actual", {**facts, "units": "67"})
        self._guard02a_rejected("owner", subject, "measure", 9, {"evidence_id": actual["id"],
                                "external_factors": [], "uncertainty": "No counterfactual"})

    def test_02a_learner_blocks_conflicted_outcome(self):
        subject = "guard-learn"
        path = self._guard02a_execution_stage(subject, 9)
        facts = {"company": "ACME", "product": subject, "metric": "contribution", "unit": "IQD",
                 "day": self.today, "units": "63"}
        actual = self.ingest("business_actual", facts)
        self.verify_execution(subject, json.loads(path.read_text()), {"evidence_id": actual["id"]})
        self.apply("owner", subject, "measure", 9, {"evidence_id": actual["id"],
                   "external_factors": [], "uncertainty": "No counterfactual"})
        self.apply("approver", subject, "close", 10)
        self.ingest("business_actual", {**facts, "units": "67"})
        self._guard02a_rejected("owner", subject, "learn", 11, {"lesson": "Fixture", "priority": "medium"})

    def test_02a_risk_detection_blocks_affected_snapshot(self):
        self.call("approver", "detection_configure", {"thresholds": {"IQD": "10"}, "escalation": 2})
        self.analysis("guard-risk")
        self._guard02a_conflict("guard-risk")
        output = self.call("auditor", "detection_step")
        self.assertEqual((output["state"], output["candidate_ids"]), ("DEAD", []))
        self.assertIn("ineligible", output["reason"])
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM detected_findings").fetchone()[0], 0)
        self.call("auditor", "audit_checkpoint")
        self.analysis("risk-unrelated")
        self.assertTrue(self.call("auditor", "detection_step")["candidate_ids"])

    def test_02a_performance_and_issue_open_block_conflicted_inputs(self):
        subject = "guard-analysis"
        evidence, snapshot = self.analysis(subject)
        self._guard02a_conflict(subject)
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            count = conn.execute("SELECT COUNT(*) FROM intelligence_snapshots").fetchone()[0]
        self.call("owner", "performance_analyze", {"company": "ACME", "dimensions": ["site"],
                  "evidence_ids": [evidence["id"]]}, error="ValueError")
        rejected = self.apply("owner", subject, "open", 0, self.issue_payload(subject, snapshot["version"]), state="DEAD")
        self.assertRegex(rejected["reason"], "unresolved|ineligible")
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM intelligence_snapshots").fetchone()[0], count)
            self.assertIsNone(conn.execute("SELECT id FROM management_issues WHERE id=?", (subject,)).fetchone())
        self.assertEqual(self.call("auditor", "intelligence_snapshot", {"version": snapshot["version"]}), snapshot)
        self.call("auditor", "audit_checkpoint")
        self.analysis(subject + "-unrelated")

    def test_02a_learning_approval_and_publication_block_conflicted_outcome(self):
        for action in ("approve_learning", "publish_learning"):
            with self.subTest(action=action):
                subject = "guard-" + action
                path = self._guard02a_execution_stage(subject, 9)
                facts = {"company": "ACME", "product": subject, "metric": "contribution", "unit": "IQD",
                         "day": self.today, "units": "63"}
                actual = self.ingest("business_actual", facts)
                self.verify_execution(subject, json.loads(path.read_text()), {"evidence_id": actual["id"]})
                self.apply("owner", subject, "measure", 9, {"evidence_id": actual["id"],
                           "external_factors": [], "uncertainty": "No counterfactual"})
                self.apply("approver", subject, "close", 10)
                self.apply("owner", subject, "learn", 11, {"lesson": "Fixture", "priority": "medium"})
                if action == "publish_learning":
                    self.apply("approver", subject, "approve_learning", 12)
                self.ingest("business_actual", {**facts, "units": "67"})
                self._guard02a_rejected("approver", subject, action, 12 if action == "approve_learning" else 13)

    def test_02d_queued_approval_rechecks_after_conflict_and_replays_terminal_event(self):
        subject = "queued-approval"
        decision, _ = self.prepare(subject)
        payload = {"decision_hash": decision["decision_hash"]}
        event = self.enqueue("approver", subject, "approve", 2, payload, event_id="approval-once")
        self.assertEqual(event["state"], "QUEUED")
        self._guard02a_conflict(subject)
        before = self._guard02a_state(subject)
        result = self.step()
        self.assertEqual((result["event_id"], result["state"], result["attempts"]),
                         ("approval-once", "DEAD", 1))
        self.assertRegex(result["reason"], "ineligible|unresolved")
        self.assertEqual(self._guard02a_state(subject), before)
        audit = self.call("auditor", "audit_checkpoint")
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            authorization_before = conn.execute(
                "SELECT COUNT(*) FROM governance_authorization_events"
            ).fetchone()[0]
        replay = self.enqueue("approver", subject, "approve", 2, payload, event_id="approval-once")
        self.assertEqual(replay, result)
        self.assertEqual(self.step()["state"], "IDLE")
        after_replay = self.call("auditor", "audit_checkpoint")
        self.assertGreater(after_replay["checkpoint"]["count"], audit["checkpoint"]["count"])
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            authorization_after = conn.execute(
                "SELECT COUNT(*) FROM governance_authorization_events"
            ).fetchone()[0]
        self.assertGreater(authorization_after, authorization_before)
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            records = conn.execute(
                "SELECT action FROM journal WHERE json_extract(details,'$.event_id')=? ORDER BY sequence",
                ("approval-once",)).fetchall()
        self.assertEqual(records, [("management_enqueue",), ("management_step",)])
        unrelated, _ = self.prepare("independent-approval")
        self.apply("approver", "independent-approval", "approve", 2,
                   {"decision_hash": unrelated["decision_hash"]})

    def test_uia03_03_opportunity_cost_60_vs_90(self):
        """UIA03-03: compare the best feasible portfolio with and without each decision."""
        evidence_a = self.ingest("performance", {
            "company": "ACME", "product": "allocation-A", "day": self.yesterday,
            "site": "HQ", "channel": "retail", "currency": "IQD",
            "units": 1, "planned_units": 1, "revenue": 60, "planned_revenue": 60,
            "cost": 0, "planned_cost": 0,
        })
        evidence_b = self.ingest("performance", {
            "company": "ACME", "product": "allocation-B", "day": self.yesterday,
            "site": "HQ", "channel": "retail", "currency": "IQD",
            "units": 1, "planned_units": 1, "revenue": 90, "planned_revenue": 90,
            "cost": 0, "planned_cost": 0,
        })
        decisions = {
            "A": {"value": 60, "attention": 1, "resources": {"crew": 1},
                  "requires": [], "evidence_ids": [evidence_a["id"]]},
            "B": {"value": 90, "attention": 1, "resources": {"crew": 1},
                  "requires": [], "evidence_ids": [evidence_b["id"]]},
        }
        result = self.call("owner", "portfolio_evaluate", {
            "company": "ACME", "horizon": "same-day", "unit": "IQD",
            "capacity": {"crew": 1}, "decisions": decisions, "conflicts": [],
        })
        portfolio = result["result"]
        self.assertEqual(portfolio["allocation"]["value"], "90")
        self.assertEqual(portfolio["opportunities"]["A"]["with"]["value"], "60")
        self.assertEqual(portfolio["opportunities"]["A"]["without"]["value"], "90")
        self.assertEqual(portfolio["opportunities"]["A"]["opportunity_cost"], "30")
        self.assertEqual(portfolio["opportunities"]["A"]["net_value_of_inclusion"], "-30")
        self.assertEqual(portfolio["opportunities"]["B"]["with"]["value"], "90")
        self.assertEqual(portfolio["opportunities"]["B"]["without"]["value"], "60")
        self.assertEqual(portfolio["opportunities"]["B"]["opportunity_cost"], "0")


    def test_portfolio_opportunity_cost_with_nested_prerequisites_and_overlapping_conflicts(self):
        """Opportunity cost must compare complete feasible bundles under interacting constraints."""
        evidence = {
            key: self.ingest("performance", {
                "company": "ACME", "product": "portfolio-bundle-" + key, "day": self.yesterday,
                "site": "HQ", "channel": "retail", "currency": "IQD",
                "units": 1, "planned_units": 1, "revenue": value, "planned_revenue": value,
                "cost": 0, "planned_cost": 0,
            })["id"]
            for key, value in (("P", 20), ("A", 60), ("B", 90), ("C", 50))
        }
        decisions = {
            "P": {"value": 20, "attention": 1, "resources": {"crew": 1},
                  "requires": [], "evidence_ids": [evidence["P"]]},
            "A": {"value": 60, "attention": 1, "resources": {"crew": 1},
                  "requires": ["P"], "evidence_ids": [evidence["A"]]},
            "B": {"value": 90, "attention": 1, "resources": {"crew": 2},
                  "requires": [], "evidence_ids": [evidence["B"]]},
            "C": {"value": 50, "attention": 1, "resources": {"crew": 1},
                  "requires": [], "evidence_ids": [evidence["C"]]},
        }
        result = self.call("owner", "portfolio_evaluate", {
            "company": "ACME", "horizon": "same-day", "unit": "IQD",
            "capacity": {"crew": 3}, "decisions": decisions,
            "conflicts": [["A", "B"], ["B", "C"]],
        })["result"]
        self.assertEqual(result["allocation"], {"value": "130", "decisions": ["A", "C", "P"]})
        opportunity = result["opportunities"]["B"]
        self.assertEqual(opportunity["with"], {"value": "110", "decisions": ["B", "P"]})
        self.assertEqual(opportunity["without"], {"value": "130", "decisions": ["A", "C", "P"]})
        self.assertEqual(opportunity["opportunity_cost"], "20")
        self.assertEqual(opportunity["net_value_of_inclusion"], "-20")
        self.assertEqual(opportunity["displaced_decisions"], ["A", "C"])
        self.assertEqual(opportunity["additional_decisions"], ["B"])

    def test_portfolio_rejects_conflict_snapshot_with_different_decision_or_resource_inputs(self):
        subject = "portfolio-conflict-lineage"
        decision, _ = self.prepare(subject)
        issue = self.call("auditor", "management_read", {"issue_id": subject})["issue"]
        evidence_id = issue["body"]["evidence_ids"][0]
        common = {
            "company": "ACME", "horizon": "day", "unit": "IQD",
            "capacity": {"crew": 1}, "conflicts": [],
            "conflict_snapshot_id": decision["body"]["conflict_snapshot_id"],
            "strategy_snapshot_id": decision["body"]["strategy_snapshot_id"],
            "context_version": "management-acceptance/v1",
            "attention_policy_version": "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1",
        }
        factors = dict.fromkeys(("impact", "expected_loss", "risk", "urgency",
                                 "dependency_impact", "confidence"), "0.5")
        decisions = {
            key: {"value": value, "attention": value, "resources": {"crew": 1},
                  "requires": [], "evidence_ids": [evidence_id], "objective_ids": ["value"],
                  "attention_factors": factors}
            for key, value in (("adjust", 30), ("inaction", 0))
        }
        self.call("owner", "portfolio_evaluate", {
            **common, "decisions": {"adjust": decisions["adjust"]}}, error="ValueError")
        changed = json.loads(json.dumps(decisions))
        changed["adjust"]["resources"]["crew"] = 0
        self.call("owner", "portfolio_evaluate", {
            **common, "decisions": changed}, error="ValueError")

    def test_legacy_issue_without_policy_marker_keeps_legacy_measurement_path(self):
        subject = "legacy-execution-result-compatibility"
        self._guard02a_execution_stage(subject, 9)
        actual = self.ingest("business_actual", {
            "company": "ACME", "product": subject, "metric": "contribution",
            "unit": "IQD", "day": self.today, "units": "63",
        })
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            row = conn.execute(
                "SELECT body FROM management_issues WHERE id=?", (subject,)
            ).fetchone()
            body = json.loads(row[0])
            body.pop("execution_result_policy", None)
            canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            conn.execute(
                "UPDATE management_issues SET body=?,body_hash=? WHERE id=?",
                (canonical, sha256(canonical.encode()).hexdigest(), subject),
            )
        outcome = self.apply("owner", subject, "measure", 9, {
            "evidence_id": actual["id"], "external_factors": [],
            "uncertainty": "Legacy record predates mandatory result contract",
        })
        self.validate("OutcomeMeasurement", outcome["body"])
        self.assertEqual(
            outcome["body"]["execution_assessment"]["result_report_status"], "NOT_REPORTED"
        )
        self.assertEqual(
            outcome["body"]["execution_assessment"]["result_verification_status"], "NOT_VERIFIED"
        )
        self.apply("approver", subject, "close", 10)
        learning = self.apply("owner", subject, "learn", 11, {
            "lesson": "Preserve legacy outcome without synthetic execution lineage",
            "priority": "medium",
        })
        self.validate("LearningProposal", learning["body"])
        basis = learning["body"]["learning_basis"]
        self.assertEqual(basis["outcome_id"], outcome["id"])
        self.assertEqual(basis["review_id"], learning["body"]["review_id"])
        self.assertNotIn("execution_result_id", basis)
        self.assertNotIn("execution_result_verification_id", basis)

        # Exercise the persisted historical artifact chain, not only the proposal payload.
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            conn.row_factory = sqlite3.Row
            outcome_row = conn.execute(
                "SELECT id,issue_id,decision_id,kind,body FROM general_artifacts WHERE id=?",
                (outcome["id"],),
            ).fetchone()
            review_row = conn.execute(
                "SELECT id,issue_id,decision_id,kind,body FROM general_artifacts WHERE id=?",
                (learning["body"]["review_id"],),
            ).fetchone()
            proposal_row = conn.execute(
                "SELECT id,issue_id,decision_id,kind,body FROM general_artifacts WHERE id=?",
                (learning["id"],),
            ).fetchone()
            self.assertEqual(outcome_row["kind"], "OutcomeMeasurement/v1")
            self.assertEqual(review_row["kind"], "OutcomeReview/v1")
            self.assertEqual(json.loads(review_row["body"])["measurement_id"], outcome_row["id"])
            self.assertEqual(proposal_row["kind"], "LearningProposal/v1")
            self.assertEqual(json.loads(proposal_row["body"])["outcome_id"], outcome_row["id"])
            self.assertEqual(json.loads(proposal_row["body"])["review_id"], review_row["id"])
            original_review_body = review_row["body"]
            corrupted_review = json.loads(original_review_body)
            corrupted_review["measurement_id"] = "f" * 64
            conn.execute(
                "UPDATE general_artifacts SET body=? WHERE id=?",
                (json.dumps(corrupted_review, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")), review_row["id"]),
            )

        def assert_dead_learning_event(event, forbidden_kind):
            # D13 authorizes the step; the queue records its own terminal rejection.
            with sqlite3.connect(self.data / "brain.sqlite") as conn:
                receipt = conn.execute(
                    "SELECT state,reason,result FROM governance_events WHERE issue_id=? AND id=?",
                    (subject, event["event_id"])).fetchone()
                self.assertEqual(receipt, ("DEAD", "management artifact integrity check failed", None))
                journal = conn.execute(
                    "SELECT details FROM journal WHERE action='management_step' AND reference=? "
                    "AND json_extract(details,'$.event_id')=?", (subject, event["event_id"])).fetchall()
                self.assertEqual([json.loads(row[0])["state"] for row in journal], ["DEAD"])
                self.assertIsNone(conn.execute(
                    "SELECT id FROM general_artifacts WHERE issue_id=? AND kind=?",
                    (subject, forbidden_kind)).fetchone())
                self.assertIsNone(conn.execute(
                    "SELECT 1 FROM active_issue_lessons WHERE lesson_id=?", (learning["id"],)).fetchone())

        failed_approval = self.apply("approver", subject, "approve_learning", 12, state="DEAD")
        self.assertIn("integrity", failed_approval["reason"].lower())
        assert_dead_learning_event(failed_approval, "LearningApproval/v1")
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            conn.execute(
                "UPDATE general_artifacts SET body=? WHERE id=?",
                (original_review_body, learning["body"]["review_id"]),
            )

        approval = self.apply("approver", subject, "approve_learning", 12)
        self.assertEqual(approval["body"]["contract"], "LearningApproval/v1")
        self.assertEqual(approval["body"]["proposal_id"], learning["id"])
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            corrupted_review = json.loads(original_review_body)
            corrupted_review["measurement_id"] = "e" * 64
            conn.execute(
                "UPDATE general_artifacts SET body=? WHERE id=?",
                (json.dumps(corrupted_review, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")), learning["body"]["review_id"]),
            )
        failed_publication = self.apply("approver", subject, "publish_learning", 13, state="DEAD")
        self.assertIn("integrity", failed_publication["reason"].lower())
        assert_dead_learning_event(failed_publication, "LearningPublication/v1")
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            conn.execute(
                "UPDATE general_artifacts SET body=? WHERE id=?",
                (original_review_body, learning["body"]["review_id"]),
            )
        publication = self.apply("approver", subject, "publish_learning", 13)
        self.assertEqual(publication["body"]["contract"], "LearningPublication/v1")
        self.assertEqual(publication["body"]["proposal_id"], learning["id"])
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            active = conn.execute(
                "SELECT lesson_id FROM active_issue_lessons WHERE company=? AND classification=?",
                ("ACME", "deviation"),
            ).fetchone()
            self.assertEqual(active[0], learning["id"])
            stored_ids = {row[0] for row in conn.execute(
                "SELECT id FROM general_artifacts WHERE issue_id=?", (subject,)
            )}
            self.assertTrue({outcome["id"], learning["body"]["review_id"],
                             learning["id"], approval["id"], publication["id"]} <= stored_ids)

    def test_active_learning_index_matches_long_publication_rollback_ledger(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import Management

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        connection.executescript("""
            CREATE TABLE management_issues (id TEXT PRIMARY KEY, company TEXT NOT NULL);
            CREATE TABLE general_artifacts (
                id TEXT PRIMARY KEY, issue_id TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL
            );
            CREATE TABLE general_artifact_sequence (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT, artifact_id TEXT NOT NULL UNIQUE
                );
                CREATE TRIGGER general_artifact_sequence_append
                AFTER INSERT ON general_artifacts
                BEGIN
                    INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id);
                END;
                CREATE TABLE active_issue_lessons (
                company TEXT NOT NULL, classification TEXT NOT NULL, lesson_id TEXT NOT NULL,
                PRIMARY KEY(company, classification)
            );
        """)
        for issue_id in ("issue-a", "issue-b", "issue-c"):
            connection.execute("INSERT INTO management_issues VALUES (?,?)", (issue_id, "ACME"))

        def artifact(identifier, issue_id, kind, body):
            connection.execute("INSERT INTO general_artifacts VALUES (?,?,?,?)",
                               (identifier, issue_id, kind, json.dumps(body, sort_keys=True)))

        lessons = (
            ("lesson-a", "issue-a", None),
            ("lesson-b", "issue-b", "lesson-a"),
            ("lesson-c", "issue-c", "lesson-b"),
        )
        for lesson_id, issue_id, predecessor in lessons:
            artifact(lesson_id, issue_id, "LearningProposal/v1", {
                "track": "issue_advisory/v1", "classification": "deviation", "replaces": predecessor
            })
        artifact("pub-a", "issue-a", "LearningPublication/v1", {"proposal_id": "lesson-a"})
        artifact("pub-b", "issue-b", "LearningPublication/v1", {"proposal_id": "lesson-b"})
        artifact("pub-c", "issue-c", "LearningPublication/v1", {"proposal_id": "lesson-c"})
        artifact("rollback-c", "issue-c", "LearningRollback/v1", {
            "proposal_id": "lesson-c", "restored": "lesson-b",
            "restore_status": "PREVIOUS_LESSON_RESTORED"
        })
        artifact("rollback-b", "issue-b", "LearningRollback/v1", {
            "proposal_id": "lesson-b", "restored": "lesson-a",
            "restore_status": "PREVIOUS_LESSON_RESTORED"
        })
        connection.execute("INSERT INTO active_issue_lessons VALUES (?,?,?)",
                           ("ACME", "deviation", "lesson-a"))
        self.assertEqual(Management._active(connection, "ACME", "deviation"), "lesson-a")

        # Rebuild the artifact table in reverse physical insertion order. The
        # immutable sequence ledger, not the newly assigned rowids, must govern replay.
        ordered_before = connection.execute(
            "SELECT sequence,artifact_id FROM general_artifact_sequence ORDER BY sequence"
        ).fetchall()
        connection.execute(
            "CREATE TABLE general_artifacts_rebuilt AS "
            "SELECT id,issue_id,kind,body FROM general_artifacts ORDER BY rowid DESC"
        )
        connection.execute("DROP TABLE general_artifacts")
        connection.execute("ALTER TABLE general_artifacts_rebuilt RENAME TO general_artifacts")
        connection.execute(
            "CREATE TRIGGER general_artifact_sequence_append AFTER INSERT ON general_artifacts "
            "BEGIN INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id); END"
        )
        ordered_after = connection.execute(
            "SELECT sequence,artifact_id FROM general_artifact_sequence ORDER BY sequence"
        ).fetchall()
        self.assertEqual([tuple(row) for row in ordered_after], [tuple(row) for row in ordered_before])
        self.assertEqual(Management._active(connection, "ACME", "deviation"), "lesson-a")

        connection.execute("UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
                           ("lesson-c", "ACME", "deviation"))
        with self.assertRaisesRegex(ValueError, "disagrees with immutable"):
            Management._active(connection, "ACME", "deviation")

        connection.execute("UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
                           ("lesson-a", "ACME", "deviation"))
        connection.execute("UPDATE general_artifacts SET body=? WHERE id=?",
                           (json.dumps({"proposal_id": "lesson-c", "restored": "lesson-a",
                                        "restore_status": "PREVIOUS_LESSON_RESTORED"}), "rollback-c"))
        with self.assertRaisesRegex(ValueError, "non-predecessor"):
            Management._active(connection, "ACME", "deviation")

    def test_competing_learning_publications_serialize_and_reject_stale_baseline(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import Management

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "learning-concurrency.sqlite"
            first = sqlite3.connect(database, timeout=5, isolation_level=None)
            second = sqlite3.connect(database, timeout=5, isolation_level=None, check_same_thread=False)
            first.row_factory = sqlite3.Row
            second.row_factory = sqlite3.Row
            self.addCleanup(first.close)
            self.addCleanup(second.close)
            first.executescript("""
                CREATE TABLE management_issues (id TEXT PRIMARY KEY, company TEXT NOT NULL);
                CREATE TABLE general_artifacts (
                    id TEXT PRIMARY KEY, issue_id TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL
                );
                CREATE TABLE general_artifact_sequence (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    artifact_id TEXT NOT NULL UNIQUE REFERENCES general_artifacts(id)
                );
                CREATE TRIGGER general_artifact_sequence_append
                AFTER INSERT ON general_artifacts
                BEGIN
                    INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id);
                END;
                CREATE TABLE active_issue_lessons (
                    company TEXT NOT NULL, classification TEXT NOT NULL, lesson_id TEXT NOT NULL,
                    PRIMARY KEY(company, classification)
                );
            """)
            for issue_id in ("issue-a", "issue-b", "issue-c"):
                first.execute("INSERT INTO management_issues VALUES (?,?)", (issue_id, "ACME"))

            def add_artifact(conn, identifier, issue_id, kind, body):
                conn.execute("INSERT INTO general_artifacts VALUES (?,?,?,?)",
                             (identifier, issue_id, kind, json.dumps(body, sort_keys=True)))

            add_artifact(first, "lesson-a", "issue-a", "LearningProposal/v1", {
                "track": "issue_advisory/v1", "classification": "deviation", "replaces": None
            })
            add_artifact(first, "lesson-b", "issue-b", "LearningProposal/v1", {
                "track": "issue_advisory/v1", "classification": "deviation", "replaces": "lesson-a"
            })
            add_artifact(first, "lesson-c", "issue-c", "LearningProposal/v1", {
                "track": "issue_advisory/v1", "classification": "deviation", "replaces": "lesson-a"
            })
            add_artifact(first, "pub-a", "issue-a", "LearningPublication/v1", {"proposal_id": "lesson-a"})
            first.execute("INSERT INTO active_issue_lessons VALUES (?,?,?)",
                          ("ACME", "deviation", "lesson-a"))
            first.commit()

            first.execute("BEGIN IMMEDIATE")
            self.assertEqual(Management._active(first, "ACME", "deviation"), "lesson-a")
            add_artifact(first, "pub-b", "issue-b", "LearningPublication/v1", {"proposal_id": "lesson-b"})
            first.execute("UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
                          ("lesson-b", "ACME", "deviation"))

            attempting = threading.Event()
            result = {}

            def competing_publisher():
                attempting.set()
                try:
                    second.execute("BEGIN IMMEDIATE")
                    active = Management._active(second, "ACME", "deviation")
                    result["active"] = active
                    result["accepted"] = active == "lesson-c"
                    second.rollback()
                except BaseException as exc:
                    result["error"] = repr(exc)
                    if second.in_transaction:
                        second.rollback()

            worker = threading.Thread(target=competing_publisher)
            worker.start()
            self.assertTrue(attempting.wait(timeout=5))
            first.commit()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive(), "competing publisher did not leave the write lock")
            self.assertNotIn("error", result)
            self.assertEqual(result["active"], "lesson-b")
            self.assertFalse(result["accepted"])
            self.assertEqual(
                second.execute("SELECT lesson_id FROM active_issue_lessons "
                               "WHERE company=? AND classification=?", ("ACME", "deviation")).fetchone()[0],
                "lesson-b",
            )

            # A rollback racing a successor publication must serialize the same way.
            add_artifact(first, "lesson-d", "issue-c", "LearningProposal/v1", {
                "track": "issue_advisory/v1", "classification": "deviation", "replaces": "lesson-b"
            })
            add_artifact(first, "lesson-e", "issue-a", "LearningProposal/v1", {
                "track": "issue_advisory/v1", "classification": "deviation", "replaces": "lesson-d"
            })
            add_artifact(first, "pub-d", "issue-c", "LearningPublication/v1", {"proposal_id": "lesson-d"})
            first.execute("UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
                          ("lesson-d", "ACME", "deviation"))
            first.commit()

            first.execute("BEGIN IMMEDIATE")
            self.assertEqual(Management._active(first, "ACME", "deviation"), "lesson-d")
            add_artifact(first, "rollback-d", "issue-c", "LearningRollback/v1", {
                "proposal_id": "lesson-d", "restored": "lesson-b",
                "restore_status": "PREVIOUS_LESSON_RESTORED"
            })
            first.execute("UPDATE active_issue_lessons SET lesson_id=? WHERE company=? AND classification=?",
                          ("lesson-b", "ACME", "deviation"))
            result.clear()
            attempting.clear()

            def competing_after_rollback():
                attempting.set()
                try:
                    second.execute("BEGIN IMMEDIATE")
                    active = Management._active(second, "ACME", "deviation")
                    result["active_after_rollback"] = active
                    result["accepted_after_rollback"] = active == "lesson-d"
                    second.rollback()
                except BaseException as exc:
                    result["error_after_rollback"] = repr(exc)
                    if second.in_transaction:
                        second.rollback()

            worker = threading.Thread(target=competing_after_rollback)
            worker.start()
            self.assertTrue(attempting.wait(timeout=5))
            first.commit()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive(), "publisher did not leave the rollback write lock")
            self.assertNotIn("error_after_rollback", result)
            self.assertEqual(result["active_after_rollback"], "lesson-b")
            self.assertFalse(result["accepted_after_rollback"])

    def test_rollback_does_not_reactivate_superseded_learning_basis(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from rc3.independent.management import Management

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        connection.execute(
            "CREATE TABLE journal (sequence INTEGER PRIMARY KEY, action TEXT, reference TEXT, "
            "details TEXT, recorded_at TEXT)"
        )
        connection.execute(
            "CREATE TABLE active_issue_lessons (company TEXT, classification TEXT, lesson_id TEXT, "
            "PRIMARY KEY(company, classification))"
        )
        connection.executescript("""
            CREATE TABLE management_issues (
                id TEXT PRIMARY KEY, company TEXT NOT NULL
            );
            CREATE TABLE general_artifacts (
                id TEXT PRIMARY KEY, issue_id TEXT NOT NULL,
                kind TEXT NOT NULL, body TEXT NOT NULL
            );
            CREATE TABLE general_artifact_sequence (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                artifact_id TEXT NOT NULL UNIQUE REFERENCES general_artifacts(id)
            );
            CREATE TRIGGER general_artifact_sequence_append
            AFTER INSERT ON general_artifacts
            BEGIN
                INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id);
            END;
        """)
        connection.execute(
            "INSERT INTO management_issues VALUES (?,?)",
            ("old-issue", "ACME"),
        )
        connection.execute(
            "INSERT INTO general_artifacts VALUES (?,?,?,?)",
            ("old-lesson", "old-issue", "LearningProposal/v1",
             json.dumps({
                 "track": "issue_advisory/v1",
                 "classification": "deviation",
                 "replaces": None,
             }, sort_keys=True)),
        )
        connection.execute(
            "INSERT INTO general_artifacts VALUES (?,?,?,?)",
            ("old-publication", "old-issue", "LearningPublication/v1",
             json.dumps({"proposal_id": "old-lesson"}, sort_keys=True)),
        )
        connection.execute(
            "INSERT INTO management_issues VALUES (?,?)",
            ("new-issue", "ACME"),
        )
        connection.execute(
            "INSERT INTO general_artifacts VALUES (?,?,?,?)",
            ("new-lesson", "new-issue", "LearningProposal/v1",
             json.dumps({
                 "track": "issue_advisory/v1",
                 "classification": "deviation",
                 "replaces": "old-lesson",
             }, sort_keys=True)),
        )
        connection.execute(
            "INSERT INTO general_artifacts VALUES (?,?,?,?)",
            ("new-publication", "new-issue", "LearningPublication/v1",
             json.dumps({"proposal_id": "new-lesson"}, sort_keys=True)),
        )
        connection.execute(
            "INSERT INTO active_issue_lessons VALUES (?,?,?)",
            ("ACME", "deviation", "new-lesson"),
        )
        manager = Management(SimpleNamespace(require_interest_declaration=False))
        issue = {"id": "new-issue", "company": "ACME"}
        proposal = {"id": "new-lesson", "body": {
            "classification": "deviation", "replaces": "old-lesson"
        }}
        previous = {"id": "old-lesson", "issue_id": "old-issue",
                    "kind": "LearningProposal/v1",
                    "body": {"track": "issue_advisory/v1", "classification": "deviation"}}
        saved = {}

        with patch.object(manager, "_latest", return_value=proposal), \
             patch.object(manager, "artifact", return_value=previous), \
             patch.object(manager, "issue", return_value={"id": "old-issue", "company": "ACME"}), \
             patch.object(manager, "_learning_chain",
                          side_effect=ValueError("learning proposal outcome is no longer current")), \
             patch.object(manager, "_save", side_effect=lambda conn, issue, kind, body:
                          saved.update({"kind": kind, "body": body}) or {"id": "rollback"}):
            manager.rollback_learning(connection, "reviewer", issue, {}, {})

        active = connection.execute(
            "SELECT lesson_id FROM active_issue_lessons WHERE company=? AND classification=?",
            ("ACME", "deviation"),
        ).fetchone()
        self.assertIsNone(active)
        self.assertEqual(saved["kind"], "LearningRollback/v1")
        self.assertIsNone(saved["body"]["restored"])
        self.assertEqual(saved["body"]["restore_status"], "PREVIOUS_LESSON_NOT_CURRENT")
        self.assertEqual(saved["body"]["proposal_id"], "new-lesson")

    def test_responsibility_status_aggregation_matrix(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.execution_results import aggregate_responsibility_status

        cases = (
            (["COMPLETED"], "COMPLETED"),
            (["PARTIALLY_COMPLETED"], "PARTIALLY_COMPLETED"),
            (["FAILED"], "FAILED"),
            (["DELAYED"], "DELAYED"),
            (["NOT_EXECUTED"], "NOT_EXECUTED"),
            (["COMPLETED", "FAILED"], "PARTIALLY_COMPLETED"),
            (["COMPLETED", "NOT_EXECUTED"], "PARTIALLY_COMPLETED"),
            (["DELAYED", "FAILED"], "PARTIALLY_COMPLETED"),
            (["NOT_EXECUTED", "NOT_EXECUTED"], "NOT_EXECUTED"),
        )
        for statuses, expected in cases:
            with self.subTest(statuses=statuses):
                self.assertEqual(aggregate_responsibility_status(statuses), expected)
        invalid_cases = (
            [],
            ["UNKNOWN"],
            None,
            "COMPLETED",
            ["COMPLETED", None],
            [{}],
            {},
        )
        for statuses in invalid_cases:
            with self.subTest(invalid_statuses=statuses):
                with self.assertRaises(ValueError):
                    aggregate_responsibility_status(statuses)



    def test_learning_basis_projects_legacy_outcomes_without_fabricated_lineage(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import build_learning_basis
        legacy = {
            "outcome_diagnosis": {
                "classification": "DEVIATION_WITHOUT_EXTERNAL_FACTOR_EVIDENCE",
                "estimation_error": {"status": "CANDIDATE_ONLY"}
            },
            "execution_assessment": {
                "execution_failure_assessment": "NOT_DETERMINABLE_FROM_POSITIVE_RECEIPTS"
            }
        }
        basis = build_learning_basis(legacy, "a" * 64, "b" * 64)
        self.assertEqual(basis["outcome_id"], "a" * 64)
        self.assertEqual(basis["review_id"], "b" * 64)
        self.assertEqual(basis["diagnosis_classification"],
                         "DEVIATION_WITHOUT_EXTERNAL_FACTOR_EVIDENCE")
        self.assertEqual(basis["execution_failure_assessment"],
                         "NOT_DETERMINABLE_FROM_POSITIVE_RECEIPTS")
        self.assertEqual(basis["estimation_error_status"], "CANDIDATE_ONLY")
        self.assertNotIn("execution_result_id", basis)
        self.assertNotIn("execution_result_verification_id", basis)
        self.assertEqual(basis["causal_attribution_status"], "NOT_ESTABLISHED")
        self.validate("LearningProposal", {
            "contract": "LearningProposal/v1", "proposer": "owner",
            "track": "issue_advisory/v1", "classification": "deviation",
            "outcome_id": "a" * 64, "review_id": "b" * 64, "lesson": "Legacy lesson",
            "priority": "medium", "replaces": None, "learning_basis": basis
        })
        minimal_legacy = build_learning_basis({}, "e" * 64, "f" * 64)
        self.assertEqual(minimal_legacy, {
            "outcome_id": "e" * 64, "review_id": "f" * 64,
            "quality_snapshot_id": None, "causal_attribution_status": "NOT_ESTABLISHED"
        })

    def test_learning_basis_preserves_verified_execution_lineage(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import build_learning_basis
        current = {
            "outcome_diagnosis": {
                "classification": "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_FAILED",
                "estimation_error": {"status": "NOT_ISOLATED_CONFIRMED_EXECUTION"}
            },
            "execution_assessment": {
                "execution_failure_assessment": "INDEPENDENTLY_CONFIRMED_FAILED",
                "execution_result_id": "c" * 64,
                "execution_result_verification_id": "d" * 64
            }
        }
        basis = build_learning_basis(current, "a" * 64, "b" * 64)
        self.assertEqual(basis["execution_result_id"], "c" * 64)
        self.assertEqual(basis["execution_result_verification_id"], "d" * 64)
        self.assertEqual(basis["diagnosis_classification"],
                         "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_FAILED")
        self.validate("LearningProposal", {
            "contract": "LearningProposal/v1", "proposer": "owner",
            "track": "issue_advisory/v1", "classification": "deviation",
            "outcome_id": "a" * 64, "review_id": "b" * 64, "lesson": "Verified lesson",
            "priority": "medium", "replaces": None, "learning_basis": basis
        })

    def test_execution_status_matrix_reaches_learning_with_signed_lineage(self):
        cases = {
            "COMPLETED": ("INDEPENDENTLY_CONFIRMED_COMPLETED",
                          "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_COMPLETED",
                          "CANDIDATE_ONLY"),
            "PARTIALLY_COMPLETED": ("INDEPENDENTLY_CONFIRMED_PARTIALLY_COMPLETED",
                          "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_PARTIALLY_COMPLETED",
                          "NOT_ISOLATED_CONFIRMED_EXECUTION"),
            "FAILED": ("INDEPENDENTLY_CONFIRMED_FAILED",
                          "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_FAILED",
                          "NOT_ISOLATED_CONFIRMED_EXECUTION"),
            "DELAYED": ("INDEPENDENTLY_CONFIRMED_DELAYED",
                          "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_DELAYED",
                          "NOT_ISOLATED_CONFIRMED_EXECUTION"),
            "NOT_EXECUTED": ("INDEPENDENTLY_CONFIRMED_NOT_EXECUTED",
                          "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_NOT_EXECUTED",
                          "NOT_ISOLATED_CONFIRMED_EXECUTION"),
        }
        signer_script = (
            "import base64,json,sys; from pathlib import Path; "
            "from cryptography.hazmat.primitives.serialization import load_pem_private_key; "
            "b=json.load(sys.stdin); k=load_pem_private_key(Path(sys.argv[1]).read_bytes(),password=None); "
            "s=json.dumps(b,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); "
            "print(base64.b64encode(k.sign(s)).decode())"
        )
        def sign(body, key):
            result = subprocess.run([sys.executable, "-c", signer_script, str(key)],
                input=json.dumps(body, ensure_ascii=False), check=True, text=True,
                capture_output=True, timeout=10)
            return result.stdout.strip()

        for status, expected in cases.items():
            with self.subTest(status=status):
                subject = "learning-lineage-" + status.lower()
                outbox_path = self._guard02a_execution_stage(subject, 9)
                request = json.loads(outbox_path.read_text())
                actual = self.ingest("business_actual", {
                    "company": "ACME", "product": subject, "metric": "contribution",
                    "unit": "IQD", "day": self.today, "units": "63"})
                artifacts = self.call("auditor", "management_read", {"issue_id": subject})["artifacts"]
                assignment = next(x for x in artifacts if x["kind"] == "ResponsibilityAssignment/v1")
                report = {
                    "contract": "ExecutionResultReport/v1", "issuer": "external-executor",
                    "request_id": request["id"], "decision_hash": request["body"]["decision_hash"],
                    "assignment_id": assignment["id"], "status": status,
                    "responsibility_results": [{"responsibility": "reconcile local fixture",
                        "status": status, "evidence_ids": [actual["id"]]}],
                    "evidence_ids": [actual["id"]], "occurred_at": stamp(),
                    "external_reference": "TEST-ERP-4821",
                    "observation_reference": "result-observation-" + status.lower(),
                    "reason": "Status-matrix acceptance evidence."}
                report_signature = sign(report, self.signer_dir / "external-executor.pem")
                result = self.call("owner", "execution_result_report", {
                    "issue_id": subject, "report": report, "signature": report_signature})
                self.call("owner", "execution_result_report", {
                    "issue_id": subject, "report": report, "signature": report_signature},
                    error="PermissionError")
                self.assert_last_governance_failure("ValueError")
                verifier_evidence = self.ingest("business_actual", {
                    "company": "ACME", "product": subject, "metric": "contribution",
                    "unit": "IQD", "day": self.today, "units": "63"})
                report_fp = sha256(json.dumps([result["id"], result["body"]],
                    ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                verification = {
                    "contract": "ExecutionResultVerification/v1", "issuer": "independent-observer",
                    "result_id": result["id"], "request_id": request["id"],
                    "report_fingerprint": report_fp, "status": "CONFIRMED",
                    "verified_at": stamp(), "evidence_ids": [verifier_evidence["id"]],
                    "observation_reference": "verification-observation-" + status.lower()}
                verification_signature = sign(verification, self.signer_dir / "independent-observer.pem")
                verified = self.call("auditor", "execution_result_verify", {
                    "issue_id": subject, "result_id": result["id"], "verification": verification,
                    "signature": verification_signature})
                self.call("auditor", "execution_result_verify", {
                    "issue_id": subject, "result_id": result["id"], "verification": verification,
                    "signature": verification_signature}, error="PermissionError")
                self.assert_last_governance_failure("ValueError")
                sys.path.insert(0, str(RUNTIME))
                from rc3.independent.execution_results import verify_stored_execution_result
                altered_signature = dict(verified["body"])
                altered_signature["signature"] = "AAAA"
                with self.assertRaises(ValueError):
                    verify_stored_execution_result(altered_signature)
                altered_archived_key = dict(verified["body"])
                altered_archived_key["archived_public_key"] = "AAAA"
                with self.assertRaises(ValueError):
                    verify_stored_execution_result(altered_archived_key)
                outcome = self.apply("owner", subject, "measure", 9, {
                    "evidence_id": actual["id"], "external_factors": [],
                    "uncertainty": "Status matrix; causal attribution not established"})
                assessment = outcome["body"]["execution_assessment"]
                diagnosis = outcome["body"]["outcome_diagnosis"]
                self.assertEqual(assessment["execution_failure_assessment"], expected[0])
                self.assertEqual(diagnosis["classification"], expected[1])
                self.assertEqual(diagnosis["estimation_error"]["status"], expected[2])
                self.assertEqual(assessment["execution_result_id"], result["id"])
                self.assertEqual(assessment["execution_result_verification_id"], verified["id"])
                self.apply("approver", subject, "close", 10)
                learning = self.apply("owner", subject, "learn", 11,
                    {"lesson": "Preserve independently verified execution outcome", "priority": "medium"})
                self.validate("LearningProposal", learning["body"])
                basis = learning["body"]["learning_basis"]
                self.assertEqual(basis["diagnosis_classification"], expected[1])
                self.assertEqual(basis["execution_failure_assessment"], expected[0])
                self.assertEqual(basis["estimation_error_status"], expected[2])
                self.assertEqual(basis["execution_result_id"], result["id"])
                self.assertEqual(basis["execution_result_verification_id"], verified["id"])
                self.assertEqual(basis["outcome_id"], outcome["id"])
                history = self.call("auditor", "management_read", {"issue_id": subject})
                stored_learning = next(x for x in history["artifacts"]
                    if x["kind"] == "LearningProposal/v1")
                self.assertEqual(stored_learning["body"], learning["body"])
                with sqlite3.connect(self.data / "brain.sqlite") as conn:
                    stored_verification = conn.execute(
                        "SELECT body FROM general_artifacts WHERE id=?", (verified["id"],)
                    ).fetchone()
                    altered = json.loads(stored_verification[0])
                    altered["status"] = "REJECTED"
                    canonical = json.dumps(altered, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    conn.execute("UPDATE general_artifacts SET body=? WHERE id=?",
                                 (canonical, verified["id"]))
                self.call("auditor", "management_read", {"issue_id": subject}, error="ValueError")


    def test_rejected_independent_verification_blocks_measurement(self):
        subject = "rejected-result-verification"
        outbox_path = self._guard02a_execution_stage(subject, 9)
        request = json.loads(outbox_path.read_text())
        evidence = self.ingest("business_actual", {
            "company": "ACME", "product": subject, "metric": "contribution",
            "unit": "IQD", "day": self.today, "units": "63"})
        artifacts = self.call("auditor", "management_read", {"issue_id": subject})["artifacts"]
        assignment = next(x for x in artifacts if x["kind"] == "ResponsibilityAssignment/v1")
        signer_script = (
            "import base64,json,sys; from pathlib import Path; "
            "from cryptography.hazmat.primitives.serialization import load_pem_private_key; "
            "b=json.load(sys.stdin); k=load_pem_private_key(Path(sys.argv[1]).read_bytes(),password=None); "
            "s=json.dumps(b,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); "
            "print(base64.b64encode(k.sign(s)).decode())")
        def sign(body, key):
            return subprocess.run([sys.executable, "-c", signer_script, str(key)],
                input=json.dumps(body, ensure_ascii=False), check=True, text=True,
                capture_output=True, timeout=10).stdout.strip()
        report = {
            "contract": "ExecutionResultReport/v1", "issuer": "external-executor",
            "request_id": request["id"], "decision_hash": request["body"]["decision_hash"],
            "assignment_id": assignment["id"], "status": "FAILED",
            "responsibility_results": [{"responsibility": "reconcile local fixture",
                "status": "FAILED", "evidence_ids": [evidence["id"]]}],
            "evidence_ids": [evidence["id"]], "occurred_at": stamp(),
            "external_reference": "TEST-ERP-4821", "observation_reference": "rejected-report-observation",
            "reason": "Independent reviewer rejects the submitted result."}
        result = self.call("owner", "execution_result_report", {
            "issue_id": subject, "report": report,
            "signature": sign(report, self.signer_dir / "external-executor.pem")})
        observer_evidence = self.ingest("business_actual", {
            "company": "ACME", "product": subject, "metric": "contribution",
            "unit": "IQD", "day": self.today, "units": "63"})
        report_fp = sha256(json.dumps([result["id"], result["body"]],
            ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        verification = {
            "contract": "ExecutionResultVerification/v1", "issuer": "independent-observer",
            "result_id": result["id"], "request_id": request["id"],
            "report_fingerprint": report_fp, "status": "REJECTED", "verified_at": stamp(),
            "evidence_ids": [observer_evidence["id"]],
            "observation_reference": "rejected-verification-observation"}
        self.call("auditor", "execution_result_verify", {
            "issue_id": subject, "result_id": result["id"], "verification": verification,
            "signature": sign(verification, self.signer_dir / "independent-observer.pem")})
        blocked = self.apply("owner", subject, "measure", 9, {
            "evidence_id": evidence["id"], "external_factors": [],
            "uncertainty": "Rejected verification must not authorize measurement"}, state="DEAD")
        self.assertIn("independently rejected", blocked["reason"].lower())
        history = self.call("auditor", "management_read", {"issue_id": subject})
        self.assertFalse(any(x["kind"] == "OutcomeMeasurement/v1" for x in history["artifacts"]))

    def test_signed_execution_result_requires_independent_verification(self):
        subject = "signed-execution-result"
        path = self._guard02a_execution_stage(subject, 9)
        request = json.loads(path.read_text())
        actual = self.ingest("business_actual", {
            "company": "ACME", "product": subject, "metric": "contribution",
            "unit": "IQD", "day": self.today, "units": "63",
        })
        assignment = next(item for item in self.call(
            "auditor", "management_read", {"issue_id": subject}
        )["artifacts"] if item["kind"] == "ResponsibilityAssignment/v1")
        report = {
            "contract": "ExecutionResultReport/v1",
            "issuer": "external-executor",
            "request_id": request["id"],
            "decision_hash": request["body"]["decision_hash"],
            "assignment_id": assignment["id"],
            "status": "FAILED",
            "responsibility_results": [{
                "responsibility": "reconcile local fixture",
                "status": "FAILED",
                "evidence_ids": [actual["id"]],
            }],
            "evidence_ids": [actual["id"]],
            "occurred_at": stamp(),
            "external_reference": "TEST-ERP-4821",
            "observation_reference": "execution-result-observation",
            "reason": "The assigned reconciliation task could not be completed.",
        }

        def sign(body, key_path):
            script = (
                "import base64,json,sys; "
                "from pathlib import Path; "
                "from cryptography.hazmat.primitives.serialization import load_pem_private_key; "
                "b=json.load(sys.stdin); "
                "k=load_pem_private_key(Path(sys.argv[1]).read_bytes(),password=None); "
                "s=json.dumps(b,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); "
                "print(base64.b64encode(k.sign(s)).decode())"
            )
            signed = subprocess.run(
                [sys.executable, "-c", script, str(key_path)],
                input=json.dumps(body, ensure_ascii=False), check=True,
                text=True, capture_output=True, timeout=10,
            )
            return signed.stdout.strip()

        report_signature = sign(report, self.signer_dir / "external-executor.pem")
        inconsistent = {**report, "responsibility_results": [{
            "responsibility": "reconcile local fixture", "status": "COMPLETED",
            "evidence_ids": [actual["id"]],
        }]}
        inconsistent_signature = sign(inconsistent, self.signer_dir / "external-executor.pem")
        self.call("owner", "execution_result_report", {
            "issue_id": subject, "report": inconsistent, "signature": inconsistent_signature,
        }, error="PermissionError")
        self.assert_last_governance_failure("ValueError")
        self.call("owner", "execution_result_report", {
            "issue_id": subject, "report": report, "signature": "AAAA",
        }, error="PermissionError")
        missing_evidence = {**report, "evidence_ids": [], "responsibility_results": [{
            "responsibility": "reconcile local fixture", "status": "FAILED", "evidence_ids": [],
        }]}
        missing_evidence_signature = sign(missing_evidence, self.signer_dir / "external-executor.pem")
        self.call("owner", "execution_result_report", {
            "issue_id": subject, "report": missing_evidence, "signature": missing_evidence_signature,
        }, error="PermissionError")
        self.assert_last_governance_failure("ValueError")
        wrong_request = {**report, "request_id": "another-decision-request"}
        wrong_request_signature = sign(wrong_request, self.signer_dir / "external-executor.pem")
        self.call("owner", "execution_result_report", {
            "issue_id": subject, "report": wrong_request, "signature": wrong_request_signature,
        }, error="PermissionError")
        self.assert_last_governance_failure("ValueError")
        self.call("other", "execution_result_report", {
            "issue_id": subject, "report": report, "signature": report_signature,
        }, error="PermissionError")
        result = self.call("owner", "execution_result_report", {
            "issue_id": subject, "report": report, "signature": report_signature,
        })
        self.validate("ExecutionResultReport", result["body"])
        issue_body = self.call("auditor", "management_read", {"issue_id": subject})["issue"]["body"]
        self.assertEqual(issue_body["execution_result_policy"], "REQUIRED_INDEPENDENT_V1")
        blocked = self.enqueue("owner", subject, "measure", 9, {
            "evidence_id": actual["id"], "external_factors": [],
            "uncertainty": "Must await independent result verification",
        })
        blocked_result = self.step()
        self.assertEqual((blocked_result["event_id"], blocked_result["state"]),
                         (blocked["event_id"], "DEAD"), blocked_result)
        self.assertIn("independent verification", blocked_result["reason"].lower())
        verifier_evidence = self.ingest("business_actual", {
            "company": "ACME", "product": subject, "metric": "contribution",
            "unit": "IQD", "day": self.today, "units": "63",
        })
        report_fingerprint = sha256(json.dumps(
            [result["id"], result["body"]], ensure_ascii=False, sort_keys=True,
            separators=(",", ":"),
        ).encode()).hexdigest()
        verification = {
            "contract": "ExecutionResultVerification/v1",
            "issuer": "independent-observer",
            "result_id": result["id"],
            "request_id": request["id"],
            "report_fingerprint": report_fingerprint,
            "status": "CONFIRMED",
            "verified_at": stamp(),
            "evidence_ids": [verifier_evidence["id"]],
            "observation_reference": "independent-result-observation",
        }
        verification_signature = sign(
            verification, self.signer_dir / "independent-observer.pem"
        )
        wrong_fingerprint = {**verification, "report_fingerprint": "0" * 64}
        wrong_fingerprint_signature = sign(
            wrong_fingerprint, self.signer_dir / "independent-observer.pem"
        )
        self.call("auditor", "execution_result_verify", {
            "issue_id": subject, "result_id": result["id"],
            "verification": wrong_fingerprint, "signature": wrong_fingerprint_signature,
        }, error="PermissionError")
        self.assert_last_governance_failure("ValueError")
        self.call("approver", "execution_result_verify", {
            "issue_id": subject, "result_id": result["id"],
            "verification": verification, "signature": verification_signature,
        }, error="PermissionError")
        self.call("auditor", "execution_result_verify", {
            "issue_id": subject, "result_id": result["id"],
            "verification": verification, "signature": "AAAA",
        }, error="PermissionError")
        accepted = self.call("auditor", "execution_result_verify", {
            "issue_id": subject, "result_id": result["id"],
            "verification": verification, "signature": verification_signature,
        })
        self.validate("ExecutionResultVerification", accepted["body"])
        self.call("auditor", "execution_result_verify", {
            "issue_id": subject, "result_id": result["id"],
            "verification": verification, "signature": verification_signature,
        }, error="PermissionError")
        self.assert_last_governance_failure("ValueError")
        outcome = self.apply("owner", subject, "measure", 9, {
            "evidence_id": actual["id"], "external_factors": [],
            "uncertainty": "No counterfactual",
        })
        self.validate("OutcomeMeasurement", outcome["body"])
        self.assertEqual(
            outcome["body"]["execution_assessment"]["execution_failure_assessment"],
            "INDEPENDENTLY_CONFIRMED_FAILED",
        )
        self.assertEqual(
            outcome["body"]["outcome_diagnosis"]["classification"],
            "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_FAILED",
        )
        self.assertEqual(
            outcome["body"]["outcome_diagnosis"]["estimation_error"]["status"],
            "NOT_ISOLATED_CONFIRMED_EXECUTION",
        )
        self.assertEqual(
            outcome["body"]["outcome_diagnosis"]["classification"],
            "DEVIATION_WITH_INDEPENDENTLY_CONFIRMED_EXECUTION_FAILED",
        )
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            stored = conn.execute(
                "SELECT body FROM general_artifacts WHERE id=?", (result["id"],)
            ).fetchone()
            tampered = json.loads(stored[0])
            tampered["reason"] = "tampered after independent verification"
            conn.execute(
                "UPDATE general_artifacts SET body=? WHERE id=?",
                (json.dumps(tampered, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                 result["id"]),
            )
        self.call("auditor", "management_read", {"issue_id": subject}, error="ValueError")


    def test_execution_outbox_lease_timestamps_have_fixed_lexical_precision(self):
        if str(RUNTIME) not in sys.path:
            sys.path.insert(0, str(RUNTIME))
        from rc3.independent.execution_adapter import lease_timestamp

        whole_second = datetime(2026, 12, 16, 9, 0, 0, tzinfo=timezone.utc)
        fractional = whole_second.replace(microsecond=123456)
        whole_text = lease_timestamp(whole_second)
        fractional_text = lease_timestamp(fractional)
        self.assertEqual(len(whole_text), len(fractional_text))
        self.assertLess(whole_text, fractional_text)
        self.assertEqual(whole_text, "2026-12-16T09:00:00.000000Z")
        self.assertEqual(fractional_text, "2026-12-16T09:00:00.123456Z")

    def test_execution_outbox_recovers_after_publish_before_database_ack(self):
        from unittest.mock import patch
        if str(RUNTIME) not in sys.path:
            sys.path.insert(0, str(RUNTIME))
        from rc3.independent.store import Brain
        from rc3.independent.governance_queue import GovernanceQueue
        from rc3.independent.execution_adapter import FileOutbox

        decision, _ = self.prepare("outbox-crash-recovery")
        self.apply("approver", "outbox-crash-recovery", "approve", 2,
                   {"decision_hash": decision["decision_hash"]})
        self.apply("approver", "outbox-crash-recovery", "assign", 3,
                   {"owner": "owner", "responsibilities": ["execute"], "deadline": stamp(300)})
        self.apply("owner", "outbox-crash-recovery", "request", 4, {"adapter": "file-outbox/v1"})
        self.outbox.mkdir(mode=0o700)
        self.enqueue("auditor", "outbox-crash-recovery", "dispatch", 5)

        brain = Brain(self.data, self.roles, company="ACME")
        self.addCleanup(brain.db.close)
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            request_id = conn.execute(
                "SELECT request_id FROM management_execution WHERE issue_id=?",
                ("outbox-crash-recovery",)).fetchone()[0]

        original_publish = FileOutbox.publish

        def publish_then_interrupt(adapter, identifier, envelope):
            original_publish(adapter, identifier, envelope)
            raise SystemExit("simulated interruption after durable file publication")

        with patch.object(FileOutbox, "publish", new=publish_then_interrupt):
            with self.assertRaisesRegex(SystemExit, "simulated interruption"):
                GovernanceQueue(brain).step("auditor")

        published_file = self.outbox / (request_id + ".json")
        self.assertTrue(published_file.is_file())
        original_bytes = published_file.read_bytes()
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            row = conn.execute(
                "SELECT state,attempts FROM execution_outbox WHERE request_id=?",
                (request_id,)).fetchone()
            self.assertEqual(row, ("PUBLISHING", 1))
            sent_at = conn.execute(
                "SELECT sent_at FROM management_execution WHERE request_id=?",
                (request_id,)).fetchone()[0]
            self.assertIsNone(sent_at)
            conn.execute(
                "UPDATE execution_outbox SET lease_expires_at='2000-01-01T00:00:00Z' "
                "WHERE request_id=?", (request_id,))

        recovered = self.call("auditor", "execution_outbox_drain",
                              {"request_id": request_id, "limit": 1})
        self.assertEqual(recovered["items"][0]["state"], "PUBLISHED")
        self.assertEqual(len(list(self.outbox.glob("*.json"))), 1)
        self.assertEqual(published_file.read_bytes(), original_bytes)
        status = self.call("auditor", "execution_outbox_status", {"request_id": request_id})
        self.assertEqual(status[0]["state"], "PUBLISHED")
        self.assertEqual(status[0]["attempts"], 2)
        with sqlite3.connect(self.data / "brain.sqlite") as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "UPDATE execution_outbox SET state='PENDING' WHERE request_id=?",
                    (request_id,))
            sent_at = conn.execute(
                "SELECT sent_at FROM management_execution WHERE request_id=?",
                (request_id,)).fetchone()[0]
        self.assertTrue(sent_at)


    def test_artifact_sequence_survives_vacuum_and_backup_restore(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.management import Management
        from rc3.independent.store import Brain
        from rc3.independent.trust_boundary import verify_database

        evidence, analysis = self.analysis("sequence-vacuum")
        self.apply("owner", "sequence-vacuum", "open", 0,
                   self.issue_payload("sequence-vacuum", analysis["version"]))
        brain = Brain(self.data, self.roles, company="ACME")
        self.addCleanup(brain.db.close)
        manager = Management(brain)
        with brain.db.transaction() as connection:
            issue = manager.issue(connection, "sequence-vacuum")
            for ordinal in range(4):
                manager._save(connection, issue, "SequenceProbe/v1", {"ordinal": ordinal})
            before = [tuple(row) for row in connection.execute(
                "SELECT s.sequence,s.artifact_id FROM general_artifact_sequence s "
                "JOIN general_artifacts a ON a.id=s.artifact_id "
                "WHERE a.issue_id=? ORDER BY s.sequence", ("sequence-vacuum",)
            ).fetchall()]
            latest = manager._latest(connection, issue, "SequenceProbe/v1")
            self.assertEqual(latest["body"]["ordinal"], 3)

        brain.db.connection.execute("VACUUM")
        with brain.db.transaction() as connection:
            after = [tuple(row) for row in connection.execute(
                "SELECT s.sequence,s.artifact_id FROM general_artifact_sequence s "
                "JOIN general_artifacts a ON a.id=s.artifact_id "
                "WHERE a.issue_id=? ORDER BY s.sequence", ("sequence-vacuum",)
            ).fetchall()]
            self.assertEqual(after, before)
            issue = manager.issue(connection, "sequence-vacuum")
            self.assertEqual(manager._latest(connection, issue, "SequenceProbe/v1")["body"]["ordinal"], 3)

        backup = brain.backup("auditor", "sequence-vacuum-backup.sqlite")
        restored = sqlite3.connect(backup)
        restored.row_factory = sqlite3.Row
        self.addCleanup(restored.close)
        self.assertTrue(verify_database(restored)["verified"])
        restored_order = [tuple(row) for row in restored.execute(
            "SELECT sequence,artifact_id FROM general_artifact_sequence ORDER BY sequence"
        ).fetchall()]
        self.assertEqual(restored_order, [
            tuple(row) for row in brain.db.connection.execute(
                "SELECT sequence,artifact_id FROM general_artifact_sequence "
                "WHERE artifact_id IN (SELECT id FROM general_artifacts WHERE issue_id='sequence-vacuum') "
                "ORDER BY sequence"
            ).fetchall()
        ])

        with brain.db.transaction() as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE general_artifact_sequence SET sequence=sequence+100 "
                    "WHERE artifact_id=?", (before[0][1],)
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "DELETE FROM general_artifact_sequence WHERE artifact_id=?", (before[0][1],)
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT OR REPLACE INTO general_artifact_sequence (artifact_id) VALUES (?)",
                    (before[0][1],)
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE general_artifact_sequence_attestation SET artifact_count=0 WHERE id=1"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT OR REPLACE INTO general_artifact_sequence_attestation "
                    "(id,from_schema,artifact_count,last_sequence,artifact_digest,learning_digest,created_at) "
                    "VALUES (1,20,0,0,?,?,'replacement')",
                    ("0" * 64, "0" * 64)
                )

        restored.execute("DROP TRIGGER general_artifact_sequence_append")
        from rc3.independent.trust_boundary import TrustBoundaryError
        with self.assertRaisesRegex(TrustBoundaryError, "artifact sequence protection trigger definition changed"):
            verify_database(restored)


    def test_schema20_backfill_and_schema21_attestation_preserve_legacy_order(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.trust_boundary import artifact_sequence_snapshot, attest_artifact_sequence

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        connection.executescript("""
            CREATE TABLE management_issues (id TEXT PRIMARY KEY, company TEXT NOT NULL);
            CREATE TABLE general_artifacts (
                id TEXT PRIMARY KEY, issue_id TEXT NOT NULL, decision_id TEXT,
                kind TEXT NOT NULL, body TEXT NOT NULL
            );
            CREATE TABLE active_issue_lessons (
                company TEXT NOT NULL, classification TEXT NOT NULL, lesson_id TEXT NOT NULL,
                PRIMARY KEY(company,classification)
            );
            PRAGMA user_version=19;
        """)
        for index in range(5):
            issue_id = "issue-" + str(index)
            connection.execute("INSERT INTO management_issues VALUES (?,?)", (issue_id, "ACME"))
            connection.execute(
                "INSERT INTO general_artifacts VALUES (?,?,?,?,?)",
                ("artifact-" + str(index), issue_id, None, "Fixture/v1", '{"ordinal":' + str(index) + '}')
            )
        legacy = [tuple(row) for row in connection.execute(
            "SELECT id,issue_id,decision_id,kind,body FROM general_artifacts ORDER BY rowid"
        ).fetchall()]

        connection.executescript(
            (RUNTIME / "rc3/independent/schema_v20.sql").read_text(encoding="utf-8")
        )
        backfilled = [tuple(row) for row in connection.execute(
            "SELECT a.id,a.issue_id,a.decision_id,a.kind,a.body "
            "FROM general_artifact_sequence s JOIN general_artifacts a ON a.id=s.artifact_id "
            "ORDER BY s.sequence"
        ).fetchall()]
        self.assertEqual(backfilled, legacy)

        connection.executescript(
            (RUNTIME / "rc3/independent/schema_v21.sql").read_text(encoding="utf-8")
        )
        state = attest_artifact_sequence(connection, 19)
        self.assertEqual(state["artifact_count"], len(legacy))
        self.assertEqual(state["last_sequence"], len(legacy))
        self.assertEqual(artifact_sequence_snapshot(connection)["artifact_digest"],
                         state["artifact_digest"])
        attestation = connection.execute(
            "SELECT from_schema,artifact_count,last_sequence FROM general_artifact_sequence_attestation WHERE id=1"
        ).fetchone()
        self.assertEqual(tuple(attestation), (19, len(legacy), len(legacy)))
        connection.execute(
            "INSERT INTO general_artifacts VALUES (?,?,?,?,?)",
            ("artifact-appended", "issue-0", None, "Fixture/v1", '{"ordinal":5}')
        )
        prefix = artifact_sequence_snapshot(connection, through_sequence=attestation["last_sequence"])
        self.assertEqual(prefix["artifact_digest"], state["artifact_digest"])
        self.assertEqual(prefix["artifact_count"], len(legacy))
        self.assertEqual(
            connection.execute(
                "SELECT sequence FROM general_artifact_sequence WHERE artifact_id='artifact-appended'"
            ).fetchone()[0],
            len(legacy) + 1,
        )


    def test_schema21_adopts_existing_schema20_ordinals_without_renumbering(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.trust_boundary import artifact_sequence_snapshot, attest_artifact_sequence

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        connection.executescript("""
            CREATE TABLE management_issues (id TEXT PRIMARY KEY, company TEXT NOT NULL);
            CREATE TABLE general_artifacts (
                id TEXT PRIMARY KEY, issue_id TEXT NOT NULL, decision_id TEXT,
                kind TEXT NOT NULL, body TEXT NOT NULL
            );
            CREATE TABLE active_issue_lessons (
                company TEXT NOT NULL, classification TEXT NOT NULL, lesson_id TEXT NOT NULL,
                PRIMARY KEY(company,classification)
            );
            CREATE TABLE general_artifact_sequence (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                artifact_id TEXT NOT NULL UNIQUE REFERENCES general_artifacts(id)
            );
            CREATE TRIGGER general_artifact_sequence_append
            AFTER INSERT ON general_artifacts
            BEGIN
                INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id);
            END;
            CREATE TRIGGER general_artifact_sequence_no_update
            BEFORE UPDATE ON general_artifact_sequence
            BEGIN
                SELECT RAISE(ABORT, 'general artifact sequence is immutable');
            END;
            CREATE TRIGGER general_artifact_sequence_no_delete
            BEFORE DELETE ON general_artifact_sequence
            BEGIN
                SELECT RAISE(ABORT, 'general artifact sequence is immutable');
            END;
            PRAGMA user_version=20;
        """)
        connection.execute("DROP TRIGGER general_artifact_sequence_append")
        for index, ordinal in enumerate((17, 29)):
            issue_id = "issue-" + str(index)
            artifact_id = "existing-" + str(index)
            connection.execute("INSERT INTO management_issues VALUES (?,?)", (issue_id, "ACME"))
            connection.execute(
                "INSERT INTO general_artifacts VALUES (?,?,?,?,?)",
                (artifact_id, issue_id, None, "Fixture/v1", '{"ordinal":' + str(index) + '}')
            )
            connection.execute(
                "INSERT INTO general_artifact_sequence (sequence,artifact_id) VALUES (?,?)",
                (ordinal, artifact_id)
            )
        connection.execute(
            "CREATE TRIGGER general_artifact_sequence_append AFTER INSERT ON general_artifacts "
            "BEGIN INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id); END"
        )
        before = [tuple(row) for row in connection.execute(
            "SELECT sequence,artifact_id FROM general_artifact_sequence ORDER BY sequence"
        ).fetchall()]
        connection.executescript(
            (RUNTIME / "rc3/independent/schema_v21.sql").read_text(encoding="utf-8")
        )
        state = attest_artifact_sequence(connection, 20)
        after = [tuple(row) for row in connection.execute(
            "SELECT sequence,artifact_id FROM general_artifact_sequence ORDER BY sequence"
        ).fetchall()]
        self.assertEqual(after, before)
        self.assertEqual(state["last_sequence"], 29)
        self.assertEqual(artifact_sequence_snapshot(connection)["artifact_digest"],
                         state["artifact_digest"])


    def test_artifact_sequence_verifier_rejects_weakened_trigger_definition(self):
        sys.path.insert(0, str(RUNTIME))
        from rc3.independent.store import Brain
        from rc3.independent.trust_boundary import TrustBoundaryError, verify_database

        evidence, analysis = self.analysis("sequence-trigger-tamper")
        self.apply("owner", "sequence-trigger-tamper", "open", 0,
                   self.issue_payload("sequence-trigger-tamper", analysis["version"]))
        brain = Brain(self.data, self.roles, company="ACME")
        self.addCleanup(brain.db.close)
        with brain.db.transaction() as connection:
            connection.execute("DROP TRIGGER general_artifact_sequence_append")
            connection.execute(
                "CREATE TRIGGER general_artifact_sequence_append AFTER INSERT ON general_artifacts "
                "WHEN NEW.kind='NeverAllocate/v1' "
                "BEGIN INSERT INTO general_artifact_sequence (artifact_id) VALUES (NEW.id); END"
            )
            with self.assertRaisesRegex(TrustBoundaryError, "artifact sequence protection trigger definition changed"):
                verify_database(connection)
