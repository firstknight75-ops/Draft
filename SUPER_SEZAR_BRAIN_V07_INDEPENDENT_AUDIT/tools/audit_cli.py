"""Black-box audit against real CLI subprocesses and disposable SQLite/Ed25519."""
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

package = Path(sys.argv[1]).resolve()


def stable(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


with tempfile.TemporaryDirectory(prefix="sezar-audit-") as tmp:
    directory = Path(tmp) / "data"
    directory.mkdir(mode=0o700)
    tokens = {actor: secrets.token_urlsafe(48) for actor in ("operator", "reviewer", "auditor", "ai_operator", "foreign")}

    def put(name, value):
        path = directory / name
        path.write_bytes(value if isinstance(value, bytes) else stable(value).encode())
        path.chmod(0o600)

    put("deployment.json", {"company": "A"})
    put("principals.json", {actor: {"company": "B" if actor == "foreign" else "A",
        "role": "operator" if actor == "foreign" else actor,
        "token_sha256": sha256(token.encode()).hexdigest()} for actor, token in tokens.items()})
    cases = []

    def call(name, actor, operation, data=None, *, expected_error=None, flags=(), token=None, target=directory):
        env = {key: value for key, value in os.environ.items() if not key.startswith("SEZAR_")}
        env["SEZAR_BRAIN_TOKEN"] = tokens[actor] if token is None else token
        body = {"contract": "brain.cli/v1", "operation": operation, "input": data or {}}
        cmd = [sys.executable, "-m", "rc3.independent", "--directory", str(target), "--actor", actor, *flags]
        proc = subprocess.run(cmd, input=stable(body), cwd=package / "runtime",
                              env=env, capture_output=True, text=True, timeout=15)
        result = json.loads(proc.stdout)
        print(stable({"case": name, "command": cmd, "operation": operation, "actor": actor,
                      "exit": proc.returncode, "response": result, "stderr": proc.stderr}), flush=True)
        if expected_error:
            assert proc.returncode == 1 and result.get("error") == expected_error, name
        else:
            assert proc.returncode == 0 and result["ok"], name
        cases.append(name)
        return result.get("result")

    def ingest(kind, row):
        return call("intake-" + kind, "operator", "ingest", {
            "kind": kind, "source": "audit fixture", "rows": [row],
            "mapping": {key: key for key in row}, "as_of": "2026-12-12"})["records"][0]["id"]

    def event(action, revision, data=None, actor="operator", event_id=None, error=None):
        return call(action, actor, "workflow_event", {
            "event_id": event_id or action, "workflow_id": "W-1", "action": action,
            "expected_revision": revision, "payload": data}, expected_error=error)

    call("auth-bad-token", "auditor", "health", expected_error="PermissionError", token="invalid")
    call("company-principal-outside", "foreign", "health", expected_error="PermissionError")
    call("init-requires-auditor", "operator", "health", expected_error="FileNotFoundError", flags=["--initialize"])
    assert call("fresh-initialize", "auditor", "health", flags=["--initialize"])["schema"] == 7
    call("missing-required-license", "operator", "health", expected_error="PermissionError", flags=["--require-license"])
    call("external-transport-absent", "ai_operator", "trust", {"records": []}, expected_error="TrustError")

    performance = ingest("performance", {"company": "A", "product": "P", "day": "2026-12-01",
        "site": "HQ", "channel": "retail", "currency": "IQD", "units": 5, "planned_units": 4,
        "revenue": 45, "planned_revenue": 40, "cost": 30, "planned_cost": 20})
    analyzed = call("performance-snapshot", "operator", "performance_analyze",
                    {"company": "A", "evidence_ids": [performance], "dimensions": ["site"]})
    assert analyzed["result"]["totals"]["IQD"]["profit_variance"] == "-5"
    obj = {"unit": "IQD", "horizon": "Q1", "direction": "maximize", "reference": 0, "scale": 10,
           "weight": 1, "priority": 0, "minimum": 0, "maximum": None}
    alternatives = {name: {"effects": {"profit": amount}, "evidence_ids": [performance],
                           "assumptions": ["audit scenario"]} for name, amount in (("viable", 5), ("blocked", -1))}
    strategic = call("scenario-evaluation", "operator", "strategic_evaluate",
                     {"company": "A", "strategy": {"profit": obj}, "alternatives": alternatives})
    explanation = call("scenario-explanation", "auditor", "strategic_explain", {"version": strategic["version"]})
    assert explanation["recommendation"] == "viable" and explanation["approval_required"]
    event("draft", 0, {"evidence_id": strategic["version"], "kind": "strategic_scenario"}, error="ValueError")

    def choice(value, crew, dependencies=()):
        return {"value": value, "attention": value, "resources": {"crew": crew},
                "requires": list(dependencies), "evidence_ids": [performance]}

    portfolio = {"company": "A", "horizon": "Q1", "unit": "IQD", "capacity": {"crew": 2},
                 "decisions": {"a": choice(60, 2), "b": choice(50, 1), "c": choice(40, 1, ("b",))},
                 "conflicts": [["a", "c"]]}
    result = call("portfolio-optimum", "operator", "portfolio_evaluate", portfolio)["result"]
    assert result["allocation"]["decisions"] == ["b", "c"] and result["dependency_order"] == ["b", "c"]
    assert result["opportunities"]["a"]["opportunity_cost"] == "30"
    portfolio["decisions"]["c"]["attention"] = 100
    attention = call("priority-change", "operator", "portfolio_evaluate", portfolio)["result"]
    assert attention["attention_order"][0] == "c" and attention["allocation"] == result["allocation"]
    constrained = call("capacity-limit", "operator", "portfolio_evaluate", {**portfolio, "capacity": {"crew": 1}})
    assert constrained["result"]["allocation"]["decisions"] == ["b"]
    conflicting = call("hard-conflicts", "operator", "portfolio_evaluate", {**portfolio, "conflicts": [["b", "c"]]})
    assert conflicting["result"]["allocation"]["decisions"] == ["a"]
    call("portfolio-size-limit", "operator", "portfolio_evaluate",
         {**portfolio, "decisions": {str(i): choice(1, 1) for i in range(17)}, "conflicts": []},
         expected_error="ValueError")

    evidence = ingest("inventory", {"company": "A", "product": "P", "day": "2026-12-01", "on_hand": 12,
                                    "average_daily_demand": 5, "demand_sd_daily": 1, "lead_time_days": 3})
    event("draft", 0, {"evidence_id": evidence, "kind": "inventory"})
    decision = event("evaluate", 1)["decision_id"]
    event("recommend", 2)
    event("approve", 3, error="PermissionError")
    trace = call("replay-decision", "auditor", "replay", {"decision_id": decision})
    decision_checksum = sha256(stable(trace).encode()).hexdigest()
    record = {"execution_ref": "EXEC-1"}
    event("record_execution", 3, record, error="ValueError")
    quality = call("ex-ante-review", "reviewer", "quality_review", {"workflow_id": "W-1",
        "ratings": {k: "UNKNOWN" for k in ("evidence", "assumptions", "alternatives", "risk", "policy", "traceability")},
        "rationale": "External effects unverified"})
    event("approve", 3, actor="reviewer")
    case = call("assign-responsibility", "operator", "case_create",
                {"decision_id": decision, "owner": "operator", "department": "inventory",
                 "due_day": "2026-12-11", "objective": "MINIMUM", "target": "10"})["case_id"]
    call("case-approved", "reviewer", "case_change", {"case_id": case, "action": "approve"})

    signer = Ed25519PrivateKey.generate()
    public = signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    put("audit_issuer.pem", public)
    put("evidence_issuers.json", {"audit-issuer": {"kinds": ["execution_receipt"], "company": "A",
         "public_key_file": "audit_issuer.pem", "public_key_sha256": sha256(public).hexdigest()}})

    def signed(ref, digest):
        fields = ["company", "day", "decision_checksum", "execution_ref"]
        content = ",".join(fields) + "\n" + ",".join(["A", "2026-12-09", digest, ref]) + "\n"
        now = datetime.now(timezone.utc)
        manifest = {"contract": "brain.evidence-export/v1", "issuer": "audit-issuer",
                    "company": "A", "kind": "execution_receipt", "as_of": "2026-12-12",
                    "mapping": {k: k for k in fields}, "content_sha256": sha256(content.encode()).hexdigest(),
                    "valid_from": (now-timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                    "expires_at": (now+timedelta(minutes=5)).isoformat().replace("+00:00", "Z")}
        return {"manifest": manifest, "content": content,
                "signature": b64encode(signer.sign(stable(manifest).encode())).decode()}

    payload = signed("EXEC-1", decision_checksum)
    call("invalid-execution-signature", "operator", "ingest_signed_csv",
         {**payload, "signature": b64encode(bytes(64)).decode()}, expected_error="PermissionError")
    call("modified-signed-execution-payload", "operator", "ingest_signed_csv",
         {**payload, "content": payload["content"].replace("EXEC-1", "EXEC-X")}, expected_error="PermissionError")
    wrong = call("wrong-hash-signed-source-intake", "operator", "ingest_signed_csv", signed("WRONG", "0" * 64))
    event("record_execution", 4, {"execution_ref": "WRONG", "execution_evidence_id": wrong["records"][0]["id"]},
          error="ValueError")
    verified = call("signed-execution-intake", "operator", "ingest_signed_csv", payload)
    assert verified == call("duplicate-signed-source-intake", "operator", "ingest_signed_csv", payload)
    record["execution_evidence_id"] = verified["records"][0]["id"]
    receipt = event("record_execution", 4, record)
    assert receipt == event("record_execution", 4, record)
    event("record_execution", 5, record, event_id="new-replay", error="ValueError")
    event("record_execution", 4, record, actor="reviewer", error="PermissionError")
    event("evaluate_outcome", 5, {"case_id": case}, actor="reviewer", error="ValueError")
    outcome = ingest("outcome", {"company": "A", "product": "P", "day": "2026-12-10", "expected": 10, "actual": 12})
    call("measure", "operator", "case_change", {"case_id": case, "action": "measure", "outcome_id": outcome})
    call("close", "reviewer", "case_change", {"case_id": case, "action": "close"})
    event("evaluate_outcome", 5, {"case_id": case}, actor="reviewer")
    report = call("quality-after-outcome", "auditor", "quality_report", {"workflow_id": "W-1"})
    assert report["quality_at_decision"] == quality and report["outcome"]["delta"] == "2"
    assert report["execution"]["status"] == "SIGNED_SOURCE_VERIFIED"
    learning = call("learning-proposal", "operator", "propose", {"decision_id": decision, "observed_id": outcome,
        "case_id": case, "policy": {"service_level_z": "0", "review_period_days": "1"},
        "checks": [{"evidence_id": evidence, "candidate": "REPLENISH"}]})
    assert learning["version"]

    call("backup", "auditor", "backup", {"name": "audit-copy.sqlite"})
    restore = Path(tmp) / "restore"
    restore.mkdir(mode=0o700)
    for filename in ("principals.json", "deployment.json"):
        shutil.copy2(directory / filename, restore / filename)
    shutil.copy2(directory / "audit-copy.sqlite", restore / "brain.sqlite")
    assert call("restore-and-replay", "auditor", "replay", {"decision_id": decision}, target=restore) == trace
    assert call("restore-receipt-status", "auditor", "quality_report", {"workflow_id": "W-1"}, target=restore) == report
    restored_db = restore / "brain.sqlite"
    restored_db.chmod(0o640)
    call("reject-nonprivate-db", "auditor", "health", expected_error="PermissionError", target=restore)
    restored_db.chmod(0o600)
    with sqlite3.connect(directory / "brain.sqlite") as conn:
        executions = conn.execute("SELECT COUNT(*) FROM decision_workflow_events WHERE id='record_execution'").fetchone()[0]
        assert executions == 1
        print(stable({"case": "sqlite-state", "counts": {table: conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
              for table in ("evidence", "decisions", "management_cases", "workflow_inbox", "decision_workflows",
                            "decision_quality_reviews", "proposals", "signed_exports", "journal")},
              "journal_columns": [row[1] for row in conn.execute("PRAGMA table_info(journal)")],
              "journal_triggers": [row[0] for row in conn.execute(
                  "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='journal'")]}))
    print(stable({"case": "audit-summary", "verified_cli_checks": len(cases), "result": "PASS"}))
