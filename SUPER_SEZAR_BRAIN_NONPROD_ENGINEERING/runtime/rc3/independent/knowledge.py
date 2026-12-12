"""Governed management knowledge library.

RC3-BRAIN-02: the delivered runtime had no knowledge store, so the Decision
Engine could not be shown to consume governing rules.  Knowledge is versioned,
approved, contextually filtered and retired rather than treated as universally
valid.

Every knowledge row carries a content ``id`` = sha256 of its canonical body, so
a decision can name the exact governing text it was evaluated against.
"""
import json

from .data import fingerprint, stable

KINDS = {"RULE", "PRINCIPLE", "INDUSTRY", "BUSINESS_CASE", "CASE_STUDY",
         "LESSON", "DECISION_PATTERN", "BEST_PRACTICE", "FAILURE_PATTERN"}
STATUSES = {"DRAFT", "APPROVED", "RETIRED"}
# Only these kinds are executable: they may carry a machine-readable effect.
EXECUTABLE = {"RULE", "DECISION_PATTERN", "BEST_PRACTICE"}


class KnowledgeError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise KnowledgeError(message)


def _check_effect(kind, effect):
    if kind not in EXECUTABLE:
        _require(effect == {}, f"{kind} knowledge may not declare an executable effect")
        return {}
    _require(isinstance(effect, dict) and effect, "executable knowledge needs an effect")
    allowed = {"policy"}
    _require(set(effect) <= allowed, f"unsupported effect keys: {sorted(set(effect) - allowed)}")
    policy = effect.get("policy")
    _require(isinstance(policy, dict) and policy, "effect.policy must be a non-empty object")
    from .data import decimal_string
    # Preserve the documented effect shape ({"policy": {...}}) so that what is
    # stored is exactly what is read back by resolve_policy().
    return {"policy": {key: decimal_string(value) for key, value in policy.items()}}


def _check_applicability(applicability):
    _require(isinstance(applicability, dict), "applicability must be an object")
    allowed = {"company", "product", "kind", "min_severity"}
    _require(set(applicability) <= allowed,
             f"unsupported applicability keys: {sorted(set(applicability) - allowed)}")
    for key, value in applicability.items():
        _require(isinstance(value, str) and value.strip(),
                 f"applicability.{key} must be a non-empty string")
    return dict(applicability)


def validate(kind, title, body, applicability, effect, effective_from, effective_to=None):
    _require(kind in KINDS, f"unknown knowledge kind: {kind}")
    _require(isinstance(title, str) and title.strip(), "title required")
    _require(isinstance(body, str) and body.strip(), "body required")
    _require(isinstance(effective_from, str) and len(effective_from) == 10,
             "effective_from must be an ISO date")
    if effective_to is not None:
        _require(isinstance(effective_to, str) and len(effective_to) == 10,
                 "effective_to must be an ISO date")
        _require(effective_to > effective_from, "effective_to must follow effective_from")
    return (_check_applicability(applicability), _check_effect(kind, effect))


def matches(applicability, context):
    """Contextual applicability.  Absent keys never grant applicability."""
    for key, expected in applicability.items():
        if context.get(key) != expected:
            return False
    return True


def content_id(doc_id, version, kind, title, body, applicability, effect):
    return fingerprint({"doc": doc_id, "version": version, "kind": kind, "title": title,
                        "body": body, "applicability": applicability, "effect": effect})


class Knowledge:
    def __init__(self, brain):
        self.brain = brain

    # -- governance -------------------------------------------------------
    def register(self, actor, doc_id, version, kind, title, body, applicability,
                 effect, effective_from, effective_to=None, provenance=None):
        # Operators author knowledge; reviewers author and approve, but never
        # their own document (enforced in approve()).
        self.brain.require(actor, "operator", "reviewer")
        _require(isinstance(doc_id, str) and doc_id.strip(), "doc_id required")
        _require(isinstance(version, str) and version.strip(), "version required")
        applicability, effect = validate(kind, title, body, applicability, effect,
                                         effective_from, effective_to)
        _require(isinstance(provenance, str) and provenance.strip(),
                 "provenance is required so downstream decisions can cite a source")
        kid = content_id(doc_id, version, kind, title, body, applicability, effect)
        with self.brain.db.transaction() as con:
            existing = con.execute(
                "SELECT id FROM knowledge WHERE doc_id=? AND version=?",
                (doc_id, version)).fetchone()
            _require(existing is None, "knowledge document version already exists")
            con.execute(
                "INSERT INTO knowledge(id,doc_id,version,kind,title,body,applicability,effect,"
                "provenance,status,effective_from,effective_to,owner,approved_by,approved_at,"
                "created_at) VALUES (?,?,?,?,?,?,?,?,?,'DRAFT',?,?,?,NULL,NULL,?)",
                (kid, doc_id, version, kind, title, body, stable(applicability),
                 stable(effect), stable({"source": provenance}), effective_from,
                 effective_to, actor, self.brain._now()))
            self.brain.event(con, actor, "knowledge_register", kid,
                             {"doc_id": doc_id, "version": version, "kind": kind})
        return {"id": kid, "status": "DRAFT"}

    def approve(self, actor, kid):
        self.brain.require(actor, "reviewer")
        with self.brain.db.transaction() as con:
            row = self._row(con, kid)
            _require(row["status"] == "DRAFT", "only DRAFT knowledge can be approved")
            _require(row["owner"] != actor, "four-eyes approval required")
            con.execute("UPDATE knowledge SET status='APPROVED',approved_by=?,approved_at=? "
                        "WHERE id=?", (actor, self.brain._now(), kid))
            self.brain.event(con, actor, "knowledge_approve", kid, {"doc_id": row["doc_id"]})
        return {"id": kid, "status": "APPROVED"}

    def retire(self, actor, kid, reason):
        self.brain.require(actor, "reviewer")
        _require(isinstance(reason, str) and reason.strip(), "retirement reason required")
        with self.brain.db.transaction() as con:
            row = self._row(con, kid)
            _require(row["status"] == "APPROVED", "only APPROVED knowledge can be retired")
            _require(row["owner"] != actor, "four-eyes retirement required")
            con.execute("UPDATE knowledge SET status='RETIRED' WHERE id=?", (kid,))
            self.brain.event(con, actor, "knowledge_retire", kid, {"reason": reason})
        return {"id": kid, "status": "RETIRED"}

    # -- retrieval --------------------------------------------------------
    @staticmethod
    def _row(con, kid):
        row = con.execute("SELECT * FROM knowledge WHERE id=?", (kid,)).fetchone()
        _require(row is not None, "unknown knowledge identifier")
        return row

    def library(self, actor):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        rows = self.brain.db.all(
            "SELECT id,doc_id,version,kind,title,status,owner,approved_by,effective_from,"
            "effective_to FROM knowledge ORDER BY doc_id, version")
        return {"documents": [dict(row) for row in rows],
                "counts": {status: sum(1 for r in rows if r["status"] == status)
                           for status in sorted(STATUSES)}}

    def applicable(self, context, on=None):
        """Approved, in-force, contextually applicable documents.

        ``context`` must supply company (and optionally product / kind).  A
        retired, future-dated, expired or out-of-context document is never
        returned, so it can never silently govern a decision.
        """
        _require(isinstance(context, dict) and context.get("company"),
                 "applicability requires a company context")
        day = on or self.brain._now()[:10]
        rows = self.brain.db.all(
            "SELECT * FROM knowledge WHERE status='APPROVED' AND effective_from<=? "
            "AND (effective_to IS NULL OR effective_to>=?) ORDER BY doc_id, version",
            (day, day))
        selected = []
        for row in rows:
            applicability = json.loads(row["applicability"])
            if matches(applicability, context):
                selected.append({
                    "id": row["id"], "doc_id": row["doc_id"], "version": row["version"],
                    "kind": row["kind"], "title": row["title"],
                    "effect": json.loads(row["effect"]),
                    "applicability": applicability,
                    "provenance": json.loads(row["provenance"]),
                    "evaluated_on": day})
        return selected

    def conflicts(self, actor, doc_id):
        """Detect contradictory effects across approved versions of a document."""
        self.brain.require(actor, "operator", "reviewer", "auditor")
        rows = self.brain.db.all(
            "SELECT id,version,effect FROM knowledge WHERE doc_id=? AND status='APPROVED' "
            "ORDER BY version", (doc_id,))
        conflicts = []
        for left in range(len(rows)):
            for right in range(left + 1, len(rows)):
                a = json.loads(rows[left]["effect"])
                b = json.loads(rows[right]["effect"])
                if a and b and a != b:
                    conflicts.append({"versions": [rows[left]["version"], rows[right]["version"]],
                                      "effects": [a, b],
                                      "resolution": "awaiting reviewer retirement of one version"})
        return {"doc_id": doc_id, "conflicts": conflicts,
                "resolved": not conflicts}
