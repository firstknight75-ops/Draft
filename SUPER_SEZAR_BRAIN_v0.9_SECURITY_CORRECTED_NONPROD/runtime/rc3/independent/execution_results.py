"""Signed execution-result reports and independent verification."""
from datetime import datetime, timezone
import base64, hmac, json
from hashlib import sha256
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from .data import stable, fingerprint
from .entitlement import utc
from .intelligence import Intelligence
from .management import Management, label

STATUSES = {"COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "DELAYED", "NOT_EXECUTED"}

def _verify_authority(brain, issuer, role, company, adapter, signed, signature):
    directory=brain.db.path.parent
    config=directory/"execution_issuers.json"
    brain._private(config,directory=False)
    entry=json.loads(config.read_text()).get(issuer)
    if not entry or entry.get("company")!=company or entry.get("role")!=role or entry.get("adapter")!=adapter or entry.get("revoked",False) is not False:
        raise PermissionError("execution result signing authority is not authorized")
    now=datetime.now(timezone.utc)
    if "valid_from" in entry and utc(entry["valid_from"])>now: raise PermissionError("authority not yet valid")
    if "expires_at" in entry and utc(entry["expires_at"])<=now: raise PermissionError("authority expired")
    name=entry.get("public_key_file")
    if not isinstance(name,str) or not name or Path(name).name!=name: raise PermissionError("invalid authority key path")
    path=directory/name
    brain._private(path,directory=False)
    pem=path.read_bytes()
    if not hmac.compare_digest(sha256(pem).hexdigest(),entry.get("public_key_sha256","")): raise PermissionError("untrusted authority key")
    key=load_pem_public_key(pem)
    if not isinstance(key,Ed25519PublicKey): raise PermissionError("Ed25519 authority required")
    try: key.verify(base64.b64decode(signature,validate=True),stable(signed).encode())
    except (InvalidSignature,ValueError) as exc: raise PermissionError("invalid execution result signature") from exc
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    raw=key.public_bytes(Encoding.Raw,PublicFormat.Raw)
    return {"issuer_key":sha256(raw).hexdigest(),"archived_public_key":base64.b64encode(raw).decode()}

def aggregate_responsibility_status(statuses):
    if (not isinstance(statuses, (list, tuple)) or not statuses
            or any(not isinstance(status, str) or status not in STATUSES for status in statuses)):
        raise ValueError("at least one valid responsibility status is required")
    states = set(statuses)
    if states=={"COMPLETED"}: return "COMPLETED"
    if states=={"NOT_EXECUTED"}: return "NOT_EXECUTED"
    if states=={"FAILED"}: return "FAILED"
    if states=={"DELAYED"}: return "DELAYED"
    return "PARTIALLY_COMPLETED"


def verify_stored_execution_result(body):
    signed={k:v for k,v in body.items() if k not in {"issuer_key","archived_public_key","signature"}}
    raw=base64.b64decode(body["archived_public_key"],validate=True)
    if sha256(raw).hexdigest()!=body["issuer_key"]: raise ValueError("archived execution-result key mismatch")
    try: Ed25519PublicKey.from_public_bytes(raw).verify(base64.b64decode(body["signature"],validate=True),stable(signed).encode())
    except (InvalidSignature,ValueError) as exc: raise ValueError("execution-result signature mismatch") from exc

class ExecutionResults:
    def __init__(self,brain): self.brain=brain; self.management=Management(brain)
    def report(self,actor,issue_id,report,signature):
        self.brain.require(actor,"operator")
        fields={"contract","issuer","request_id","decision_hash","assignment_id","status","responsibility_results","evidence_ids","occurred_at","external_reference","observation_reference","reason"}
        if (not isinstance(report, dict) or report.keys() != fields
                or report["contract"] != "ExecutionResultReport/v1"
                or not isinstance(report["status"], str) or report["status"] not in STATUSES):
            raise ValueError("invalid ExecutionResultReport/v1")
        for k in ("issuer","request_id","decision_hash","assignment_id","external_reference","observation_reference","reason"): label(report[k])
        occurred=utc(report["occurred_at"])
        if occurred>datetime.now(timezone.utc): raise ValueError("result cannot be reported in the future")
        with self.brain.db.transaction() as conn:
            issue=self.management.issue(conn,issue_id)
            assignment=self.management._latest(conn,issue,"ResponsibilityAssignment/v1")
            row=conn.execute("SELECT * FROM management_execution WHERE issue_id=?",(issue_id,)).fetchone()
            if row is None or not all(row[k] for k in ("request_id","sent_at","claim_id","corroboration_id")): raise ValueError("complete signed receipt chain required")
            request=self.management.artifact(conn,row["request_id"])
            if report["request_id"]!=row["request_id"] or report["decision_hash"]!=request["body"]["decision_hash"] or report["assignment_id"]!=assignment["id"]: raise ValueError("result not bound to current decision and assignment")
            if actor!=assignment["body"]["owner"]: raise PermissionError("assigned owner required")
            corroboration=self.management.artifact(conn,row["corroboration_id"])["body"]
            if occurred<utc(corroboration["receipt"]["occurred_at"]): raise ValueError("result precedes independent receipt corroboration")
            if report["external_reference"]!=corroboration["receipt"]["external_reference"]: raise ValueError("result external reference differs from signed execution chain")
            if report["observation_reference"] in {self.management.artifact(conn,row["acknowledgement_id"])["body"]["receipt"]["observation_reference"], self.management.artifact(conn,row["claim_id"])["body"]["receipt"]["observation_reference"], corroboration["receipt"]["observation_reference"]}: raise ValueError("result observation reference must be distinct from receipt observations")
            assigned=set(assignment["body"]["responsibilities"]); items=report["responsibility_results"]; evidence=report["evidence_ids"]
            if not isinstance(items,list) or len(items)!=len(assigned) or not isinstance(evidence,list) or not evidence or len(set(evidence))!=len(evidence): raise ValueError("complete responsibility results and unique evidence required")
            Intelligence(self.brain)._evidence(conn,evidence)
            seen=set(); states=set()
            for item in items:
                if (not isinstance(item, dict) or item.keys() != {"responsibility", "status", "evidence_ids"}
                        or not isinstance(item["status"], str) or item["status"] not in STATUSES):
                    raise ValueError("invalid responsibility result")
                name=label(item["responsibility"])
                if name not in assigned or name in seen or item["status"] not in STATUSES: raise ValueError("unknown or duplicate responsibility result")
                if not isinstance(item["evidence_ids"],list) or not item["evidence_ids"] or not set(item["evidence_ids"]).issubset(set(evidence)): raise ValueError("responsibility evidence must be linked to report evidence")
                seen.add(name); states.add(item["status"])
            derived=aggregate_responsibility_status(states)
            if seen!=assigned or report["status"]!=derived: raise ValueError("aggregate status or responsibility coverage mismatch")
            proof=_verify_authority(self.brain,report["issuer"],"executor",issue["company"],request["body"]["adapter"],report,signature)
            claim=self.management.artifact(conn,row["claim_id"])["body"]
            if proof["issuer_key"]!=claim["issuer_key"]: raise PermissionError("report must use executor key bound to signed claim")
            if conn.execute("SELECT 1 FROM general_artifacts WHERE issue_id=? AND kind='ExecutionResultReport/v1'",(issue_id,)).fetchone(): raise ValueError("execution result report is immutable")
            return self.management._save(conn,issue,"ExecutionResultReport/v1",{**report,**proof,"signature":signature})
    def verify(self,actor,issue_id,result_id,verification,signature):
        self.brain.require(actor,"reviewer","auditor")
        fields={"contract","issuer","result_id","request_id","report_fingerprint","status","verified_at","evidence_ids","observation_reference"}
        if (not isinstance(verification, dict) or verification.keys() != fields
                or verification["contract"] != "ExecutionResultVerification/v1"
                or not isinstance(verification["status"], str)
                or verification["status"] not in ("CONFIRMED", "REJECTED")):
            raise ValueError("invalid ExecutionResultVerification/v1")
        for k in ("issuer","result_id","request_id","report_fingerprint","observation_reference"): label(verification[k])
        at=utc(verification["verified_at"])
        if at>datetime.now(timezone.utc): raise ValueError("verification cannot be in the future")
        with self.brain.db.transaction() as conn:
            issue=self.management.issue(conn,issue_id); assignment=self.management._latest(conn,issue,"ResponsibilityAssignment/v1")
            if actor in (assignment["body"]["owner"],assignment["body"]["assigned_by"]): raise PermissionError("independent reviewer must differ from owner and assigner")
            result=self.management.artifact(conn,result_id)
            if result["kind"]!="ExecutionResultReport/v1": raise ValueError("execution result report required")
            report=result["body"]
            if verification["result_id"]!=result_id or verification["request_id"]!=report["request_id"] or verification["report_fingerprint"]!=fingerprint([result_id,report]) or at<utc(report["occurred_at"]): raise ValueError("verification not bound to exact report or chronology")
            if not isinstance(verification["evidence_ids"],list) or not verification["evidence_ids"]: raise ValueError("independent verification evidence required")
            Intelligence(self.brain)._evidence(conn,verification["evidence_ids"])
            request=self.management.artifact(conn,report["request_id"])["body"]
            proof=_verify_authority(self.brain,verification["issuer"],"observer",issue["company"],request["adapter"],verification,signature)
            if proof["issuer_key"]==report["issuer_key"] or verification["observation_reference"]==report["observation_reference"]: raise PermissionError("independent verifier key and observation reference required")
            if conn.execute("SELECT 1 FROM general_artifacts WHERE issue_id=? AND kind='ExecutionResultVerification/v1'",(issue_id,)).fetchone(): raise ValueError("execution result verification is immutable")
            return self.management._save(conn,issue,"ExecutionResultVerification/v1",{**verification,**proof,"signature":signature})
