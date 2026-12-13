"""Explicit-policy performance findings and human-confirmed candidate issues."""
from decimal import Decimal
import json

from .reconciliation import require_objects_current
from .data import fingerprint, stable
from .intelligence import Intelligence, number


def observe(conn, kind, company, snapshot_id, actor):
    """Record the source event in the same transaction as the analytical snapshot."""
    if kind != "performance/v1" or conn.execute("PRAGMA user_version").fetchone()[0] < 9:
        return
    active = conn.execute("SELECT id FROM active_detection_policy WHERE company=?", (company,)).fetchone()
    if active is None:
        return
    event = fingerprint(["performance-detection/v1", company, snapshot_id, active["id"]])
    conn.execute("INSERT OR IGNORE INTO detection_events(id,company,actor,snapshot_id,policy_id,state)"
                 " VALUES (?,?,?,?,?,'QUEUED')", (event, company, actor, snapshot_id, active["id"]))


class Detection:
    def __init__(self, brain):
        self.brain = brain

    def _require(self, actor, *roles):
        self.brain.require(actor, *roles)
        if not self.brain.company:
            raise PermissionError("detection requires a company-bound deployment")
        if self.brain.db.one("PRAGMA user_version")[0] < 9:
            raise ValueError("upgrade before running automatic detection")

    def configure(self, actor, thresholds, escalation, expected_active=None):
        self._require(actor, "reviewer")
        if (not isinstance(thresholds, dict) or not thresholds or len(thresholds) > 50
                or any(not isinstance(code,str) or len(code) != 3 or not code.isascii()
                       or not code.isalpha() or not code.isupper() for code in thresholds)):
            raise ValueError("provide a threshold by uppercase currency code")
        pinned = {code: str(number(value)) for code,value in thresholds.items()}
        if any(Decimal(v) <= 0 for v in pinned.values()) or type(escalation) is not int or not 2 <= escalation <= 100:
            raise ValueError("positive thresholds and escalation count between 2 and 100 required")
        company = self.brain.company
        version = fingerprint(["performance-policy/v1", company, pinned, escalation, actor])
        with self.brain.db.transaction() as conn:
            previous = conn.execute("SELECT id FROM active_detection_policy WHERE company=?", (company,)).fetchone()
            if (previous["id"] if previous else None) != expected_active:
                raise ValueError("stale detection policy version")
            conn.execute("INSERT OR IGNORE INTO detection_policies VALUES (?,?,?,?,?)",
                         (version, company, stable(pinned), str(escalation), actor))
            conn.execute("INSERT INTO active_detection_policy VALUES (?,?) ON CONFLICT(company)"
                         " DO UPDATE SET id=excluded.id", (company, version))
            self.brain.event(conn, actor, "detection_policy_activated", version, {"previous": expected_active})
        return {"policy_id": version}

    def step(self, actor):
        self._require(actor, "auditor")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM detection_events WHERE company=? AND state='QUEUED' ORDER BY sequence LIMIT 1",
                               (self.brain.company,)).fetchone()
            if row is None:
                return {"state": "IDLE"}
            conn.execute("SAVEPOINT detection_step")
            try:
                ids = self._detect(conn, actor, row)
                state, reason = "COMPLETED", None
            except (ValueError, PermissionError, KeyError) as error:
                conn.execute("ROLLBACK TO detection_step")
                ids, state, reason = [], "DEAD", str(error)
            finally:
                conn.execute("RELEASE detection_step")
            conn.execute("UPDATE detection_events SET state=?,reason=? WHERE id=?", (state,reason,row["id"]))
            self.brain.event(conn, actor, "detection_step", row["id"], {"state": state,"candidates": ids})
            return {"state":state,"event_id":row["id"],"candidate_ids":ids,"reason":reason}

    def _detect(self, conn, actor, row):
        policy = conn.execute("SELECT * FROM detection_policies WHERE id=? AND company=?",
                              (row["policy_id"],row["company"])).fetchone()
        thresholds = json.loads(policy["threshold"])
        if (fingerprint(["performance-policy/v1", row["company"], thresholds, int(policy["escalation"]),policy["reviewer"]])
                != row["policy_id"] or fingerprint(["performance-detection/v1",row["company"],row["snapshot_id"],row["policy_id"]]) != row["id"]):
            raise ValueError("detection integrity failure")
        require_objects_current(conn, row["snapshot_id"])
        snap = Intelligence(self.brain).read(actor,row["snapshot_id"])
        output = []
        for group in snap["result"]["groups"]:
            unit = group["currency"]
            variance = number(group["profit_variance"],signed=True)
            if unit not in thresholds or abs(variance) < Decimal(thresholds[unit]):
                continue
            ids = sorted(group["evidence_ids"])
            records = Intelligence(self.brain)._evidence(conn,ids,"performance")
            earliest = min(r["data"]["day"] for r in records)
            latest = max(r["data"]["day"] for r in records)
            direction = "risk" if variance < 0 else "opportunity"
            dimensions = {"currency":unit,**group["segment"]}
            # Group the same dimension across periods but never merge currencies or polarities.
            scope = fingerprint([row["company"],direction,{k:v for k,v in dimensions.items() if k!="day"}])
            observation = fingerprint([scope,ids])
            candidate = conn.execute("SELECT * FROM issue_candidates WHERE id=?", (scope,)).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM detected_findings WHERE scope=?", (scope,)).fetchone()[0]+1
            body={"snapshot_id":snap["version"],"classification":direction,"dimensions":dimensions,
                  "severity":"high" if count >= int(policy["escalation"]) else "medium",
                  "start":earliest,"end":latest,"value":str(variance),"evidence_ids":ids}
            inserted=conn.execute("INSERT OR IGNORE INTO detected_findings VALUES(?,?,?,?,?)",
                                  (observation,row["company"],scope,row["id"],stable(body)))
            if not inserted.rowcount:
                continue
            if candidate is None:
                conn.execute("INSERT INTO issue_candidates VALUES(?,?,?,1,'PENDING',NULL)",
                             (scope,row["company"],observation))
                output.append(scope)
            elif candidate["state"]=="PENDING":
                current=conn.execute("SELECT advice FROM detected_findings WHERE id=?",
                                     (candidate["current_finding"],)).fetchone()
                if latest >= json.loads(current["advice"])["end"]:
                    conn.execute("UPDATE issue_candidates SET current_finding=?,revision=revision+1 WHERE id=?",
                                 (observation,scope))
                    output.append(scope)
        return output

    def review(self, actor, candidate_id, expected_revision, action, owner=None, subject=None):
        from .management import Management, label

        self._require(actor, "reviewer")
        if action not in ("confirm","reject") or type(expected_revision) is not int:
            raise ValueError("invalid candidate review")
        with self.brain.db.transaction() as conn:
            candidate=conn.execute("SELECT c.*, f.advice FROM issue_candidates c JOIN detected_findings f"
                                   " ON f.id=c.current_finding WHERE c.id=? AND c.company=?",
                                   (candidate_id,self.brain.company)).fetchone()
            if candidate is None or candidate["state"]!="PENDING" or candidate["revision"]!=expected_revision:
                raise ValueError("stale or unknown candidate")
            issue_id = None
            if action=="confirm":
                self.brain.require(owner,"operator")
                advice=json.loads(candidate["advice"])
                payload={k:advice[k] for k in ("snapshot_id","classification","dimensions","severity","start","end")}
                payload["subject"]=label(subject)
                issue_id="detected-"+candidate_id
                Management(self.brain).apply(conn,owner,issue_id,"open",0,payload)
            state="CONFIRMED" if issue_id else "REJECTED"
            conn.execute("UPDATE issue_candidates SET state=?,issue_id=?,revision=revision+1 WHERE id=?",
                         (state,issue_id,candidate_id))
            self.brain.event(conn,actor,"candidate_"+action,candidate_id,
                             {"issue_id":issue_id,"assigned_operator":owner,"finding":candidate["current_finding"]})
            return {"candidate_id":candidate_id,"state":state,"issue_id":issue_id}

    def list(self, actor, limit=50):
        self._require(actor, "reviewer","auditor")
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("invalid candidate limit")
        rows=self.brain.db.all("SELECT c.*, f.advice FROM issue_candidates c JOIN detected_findings f"
                              " ON f.id=c.current_finding WHERE c.company=? ORDER BY c.id LIMIT ?",
                              (self.brain.company,limit))
        return {"items":[{**dict(row),"advice":json.loads(row["advice"])} for row in rows]}


def operations_status(brain, actor):
    brain.require(actor, "auditor")
    version=brain.db.one("PRAGMA user_version")[0]
    if version < 9:
        raise ValueError("upgrade before querying operational status")
    with brain.db.transaction() as conn:
        counts={}
        for table in ("governance_events","workflow_inbox","detection_events","issue_candidates"):
            counts[table]={row["state"]:row["count"] for row in
                           conn.execute(f"SELECT state,COUNT(*) AS count FROM {table} WHERE company=? GROUP BY state",
                                        (brain.company,))}
        check=conn.execute("PRAGMA quick_check").fetchone()[0]
    return {"schema":version,"storage_quick_check":"OK" if check=="ok" else "FAILED",
            "company_scope_configured":brain.company is not None,"state_counts":counts}
