"""Cases and issues management intelligence.

RC3-BRAIN-14: the delivered runtime had no case concept, so identifying an issue
and resolving it were indistinguishable.  A case here is an explicit object with
severity, priority, ownership, expected outcome, resolution evidence and an
append-only history.

Identifying a case never closes it.  Resolution requires recorded evidence and a
separate close step.
"""
import json

SEVERITIES = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
CATEGORIES = {"STOCKOUT_RISK", "FORECAST_DRIFT", "DATA_QUALITY", "MARKET_SHIFT",
              "POLICY_FAILURE", "PERFORMANCE_GAP"}
STATUSES = {"OPEN", "TRIAGED", "ACTIONED", "RESOLVED", "CLOSED"}


class CaseError(ValueError):
    pass


class Cases:
    def __init__(self, brain):
        self.brain = brain

    def open(self, actor, company, category, severity, summary, expected,
             evidence_ids, product=None, owner=None):
        """Open a case from evidence.  Never marks anything resolved."""
        self.brain.require(actor, "operator")
        if category not in CATEGORIES:
            raise CaseError(f"unknown category: {category}")
        if severity not in SEVERITIES:
            raise CaseError(f"unknown severity: {severity}")
        if not isinstance(summary, str) or not summary.strip():
            raise CaseError("summary required")
        if not isinstance(expected, str) or not expected.strip():
            raise CaseError("an expected outcome is required")
        if (not isinstance(evidence_ids, list) or not evidence_ids
                or any(not isinstance(value, str) for value in evidence_ids)):
            raise CaseError("at least one evidence identifier is required")
        # Evidence must exist and be internally consistent before it is cited.
        with self.brain.db.transaction() as con:
            kinds = {}
            for evidence_id in evidence_ids:
                row = con.execute("SELECT kind FROM evidence WHERE id=?",
                                  (evidence_id,)).fetchone()
                if row is None:
                    raise CaseError(f"unknown evidence: {evidence_id}")
                kinds[evidence_id] = row["kind"]
            identifier = self.brain.uid()
            now = self.brain._now()
            # 15 columns: id, company, product, category, severity, priority,
            # status, summary, expected, owner, evidence_ids, resolution,
            # decision_id, opened_at, updated_at
            con.execute(
                "INSERT INTO cases(id,company,product,category,severity,priority,status,"
                "summary,expected,owner,evidence_ids,resolution,decision_id,opened_at,"
                "updated_at) VALUES (?,?,?,?,?,?,'OPEN',?,?,?,?,NULL,NULL,?,?)",
                (identifier, company, product, category, severity,
                 SEVERITIES[severity], summary, expected,
                 owner or actor, self.brain.stable(evidence_ids), now, now))
            self.brain.event(con, actor, "case_open", identifier,
                             {"category": category, "severity": severity,
                              "evidence": evidence_ids})
            self._event(con, identifier, actor, "OPENED",
                        {"severity": severity, "evidence_kinds": kinds})
        return {"case_id": identifier, "status": "OPEN", "severity": severity,
                "priority": SEVERITIES[severity]}

    @staticmethod
    def _event(con, case_id, actor, action, details):
        con.execute("INSERT INTO case_events(case_id,actor,action,details,recorded_at) "
                    "VALUES (?,?,?,?,?)",
                    (case_id, actor, action, json.dumps(details, sort_keys=True,
                                                        ensure_ascii=False),
                     __import__("rc3.util", fromlist=["now_iso"]).now_iso()))

    def get(self, actor, case_id):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        row = self.brain.db.one("SELECT * FROM cases WHERE id=?", (case_id,))
        if row is None:
            raise CaseError("unknown case")
        history = self.brain.db.all(
            "SELECT * FROM case_events WHERE case_id=? ORDER BY seq", (case_id,))
        return {**dict(row), "evidence_ids": json.loads(row["evidence_ids"]),
                "history": [dict(entry) for entry in history]}

    def triage(self, actor, case_id, severity, decision_id=None):
        self.brain.require(actor, "reviewer")
        if severity not in SEVERITIES:
            raise CaseError(f"unknown severity: {severity}")
        with self.brain.db.transaction() as con:
            row = self._row(con, case_id)
            if row["status"] != "OPEN":
                raise CaseError("only an OPEN case can be triaged")
            if decision_id is not None:
                if con.execute("SELECT 1 FROM decisions WHERE id=?",
                               (decision_id,)).fetchone() is None:
                    raise CaseError("unknown decision")
            con.execute("UPDATE cases SET status='TRIAGED',severity=?,priority=?,"
                        "decision_id=?,updated_at=? WHERE id=?",
                        (severity, SEVERITIES[severity], decision_id,
                         self.brain._now(), case_id))
            self.brain.event(con, actor, "case_triage", case_id,
                             {"severity": severity, "decision_id": decision_id})
            self._event(con, case_id, actor, "TRIAGED",
                        {"severity": severity, "decision_id": decision_id})
        return {"case_id": case_id, "status": "TRIAGED", "severity": severity}

    def action(self, actor, case_id, action_taken):
        """Record the action recommended/taken.  Does not resolve the case."""
        self.brain.require(actor, "reviewer")
        if not isinstance(action_taken, str) or not action_taken.strip():
            raise CaseError("action description required")
        with self.brain.db.transaction() as con:
            row = self._row(con, case_id)
            if row["status"] != "TRIAGED":
                raise CaseError("only a TRIAGED case can be actioned")
            con.execute("UPDATE cases SET status='ACTIONED',resolution=?,updated_at=? "
                        "WHERE id=?", (action_taken, self.brain._now(), case_id))
            self.brain.event(con, actor, "case_action", case_id, {"action": action_taken})
            self._event(con, case_id, actor, "ACTIONED", {"action": action_taken})
        return {"case_id": case_id, "status": "ACTIONED"}

    def resolve(self, actor, case_id, actual, evidence_ids):
        """Resolve only with recorded outcome evidence compared to expectation."""
        self.brain.require(actor, "reviewer")
        if (not isinstance(evidence_ids, list) or not evidence_ids
                or any(not isinstance(value, str) for value in evidence_ids)):
            raise CaseError("resolution evidence is required")
        with self.brain.db.transaction() as con:
            row = self._row(con, case_id)
            if row["status"] != "ACTIONED":
                raise CaseError("only an ACTIONED case can be resolved")
            for evidence_id in evidence_ids:
                if con.execute("SELECT 1 FROM evidence WHERE id=?",
                               (evidence_id,)).fetchone() is None:
                    raise CaseError(f"unknown resolution evidence: {evidence_id}")
            con.execute("UPDATE cases SET status='RESOLVED',actual=?,updated_at=? WHERE id=?",
                        (self.brain.stable(actual), self.brain._now(), case_id))
            self.brain.event(con, actor, "case_resolve", case_id,
                             {"actual": actual, "evidence": evidence_ids})
            self._event(con, case_id, actor, "RESOLVED",
                        {"actual": actual, "evidence": evidence_ids})
        return {"case_id": case_id, "status": "RESOLVED",
                "expected": row["expected"], "actual": actual}

    def close(self, actor, case_id, verdict):
        self.brain.require(actor, "auditor")
        if not isinstance(verdict, str) or not verdict.strip():
            raise CaseError("closing verdict required")
        with self.brain.db.transaction() as con:
            row = self._row(con, case_id)
            if row["status"] != "RESOLVED":
                raise CaseError("only a RESOLVED case can be closed")
            con.execute("UPDATE cases SET status='CLOSED',updated_at=? WHERE id=?",
                        (self.brain._now(), case_id))
            self.brain.event(con, actor, "case_close", case_id, {"verdict": verdict})
            self._event(con, case_id, actor, "CLOSED", {"verdict": verdict})
        return {"case_id": case_id, "status": "CLOSED", "verdict": verdict}

    @staticmethod
    def _row(con, case_id):
        row = con.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if row is None:
            raise CaseError("unknown case")
        return row

    def board(self, actor, company=None):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        if company:
            rows = self.brain.db.all("SELECT * FROM cases WHERE company=? "
                                     "ORDER BY priority DESC, opened_at", (company,))
        else:
            rows = self.brain.db.all("SELECT * FROM cases "
                                     "ORDER BY priority DESC, opened_at")
        return {"cases": [{k: row[k] for k in
                           ("id", "company", "product", "category", "severity",
                            "priority", "status", "owner", "opened_at")}
                          for row in rows],
                "open": sum(1 for row in rows if row["status"] not in ("CLOSED",))}
