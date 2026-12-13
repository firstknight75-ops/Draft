"""Keep pre-execution review and post-execution measurements independent."""
from decimal import Decimal, localcontext
import json

from .reconciliation import require_objects_current
from .data import fingerprint
from .intelligence import Intelligence, snapshot
from .operations import Cases

RUBRIC = {"evidence", "assumptions", "alternatives", "risk", "policy", "traceability"}
RATINGS = {"ADEQUATE", "WEAK", "UNKNOWN"}


class Quality(Intelligence):
    def review(self, actor, workflow_id, ratings, rationale):
        self.brain.require(actor, "reviewer")
        if (not isinstance(ratings, dict) or ratings.keys() != RUBRIC
                or any(value not in RATINGS for value in ratings.values())
                or not isinstance(rationale, str) or not rationale.strip()):
            raise ValueError("review requires six independent ratings and rationale")
        with self.brain.db.transaction() as conn:
            row = self._workflow(conn, workflow_id)
            require_objects_current(conn, row["decision_id"])
            if row["state"] not in ("RECOMMENDED", "APPROVED"):
                raise ValueError("quality snapshot must be recorded before execution")
            decision = conn.execute("SELECT checksum,trace FROM decisions WHERE id=?", (row["decision_id"],)).fetchone()
            trace = json.loads(decision["trace"])
            if fingerprint(trace) != decision["checksum"]:
                raise ValueError("decision integrity check failed")
            company = trace["evidence"]["data"]["company"]
            self._scope(actor, company)
            if conn.execute("SELECT 1 FROM decision_quality_reviews WHERE decision_id=?",
                            (row["decision_id"],)).fetchone():
                raise ValueError("quality snapshot already recorded")
            result = snapshot(self.brain, conn, actor, "decision_quality/v1", company,
                              {"workflow_id": workflow_id, "decision_checksum": decision["checksum"],
                               "rubric": "decision-quality-six-dimensions/v1", "reviewer": actor},
                              {"ratings": ratings, "rationale": rationale})
            conn.execute("INSERT INTO decision_quality_reviews VALUES (?,?)", (row["decision_id"], result["version"]))
            return result

    def report(self, actor, workflow_id):
        self.brain.require(actor, "reviewer", "auditor")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            row = self._workflow(conn, workflow_id)
            selected = conn.execute("SELECT snapshot_id FROM decision_quality_reviews WHERE decision_id=?",
                                    (row["decision_id"],)).fetchone()
            outcome = None
            if row["state"] == "OUTCOME_EVALUATED":
                case = conn.execute("SELECT * FROM management_cases WHERE id=?", (row["case_id"],)).fetchone()
                actual = Cases(self.brain)._outcome(conn, case, case["outcome_id"])
                self._scope(actor, actual["company"])
                outcome = {"expected": actual["expected"], "actual": actual["actual"],
                           "delta": str(Decimal(actual["actual"]) - Decimal(actual["expected"])),
                           "evidence_id": case["outcome_id"], "external_factors": "UNKNOWN",
                           "attribution": "UNRESOLVED"}
            keys = row.keys()
            receipt = row["execution_evidence_id"] if "execution_evidence_id" in keys else None
            return {"quality_at_decision": self.read(actor, selected["snapshot_id"]) if selected else None,
                    "outcome": outcome, "execution": {"reference": row["execution_ref"],
                    "signed_evidence_id": receipt, "status": "SIGNED_SOURCE_VERIFIED" if receipt else
                    ("OPERATOR_ATTESTED" if row["execution_ref"] else "NOT_RECORDED")}}

    @staticmethod
    def _workflow(conn, key):
        row = conn.execute("SELECT * FROM decision_workflows WHERE id=?", (key,)).fetchone()
        if row is None or row["decision_id"] is None:
            raise ValueError("unknown evaluated workflow")
        return row
