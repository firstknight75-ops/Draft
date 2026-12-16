"""Governed evidence events using the existing instance-local audited journal."""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json

from .data import entity_fields, fingerprint, stable
from .entitlement import utc

DOMAIN = "brain.reconciliation/v1"
OPEN = {"DETECTED", "UNDER_REVIEW"}
TRANSITIONS = {"DETECTED": {"review": "UNDER_REVIEW"}, "UNDER_REVIEW": {
    "review": "UNDER_REVIEW", "retain": "RESOLVED", "reject": "REJECTED",
    "withdraw": "WITHDRAWN", "supersede": "SUPERSEDED",
}}
OBJECTS = {
    "intelligence_snapshots": ("snapshot", "id body"),
    "forecast_versions": ("forecast", "id body"),
    "management_issues": ("issue", "id body"),
    "decisions": ("decision", "id trace"),
    "general_decision_revisions": ("decision", "id issue_id"),
    "general_artifacts": ("artifact", "id issue_id decision_id body"),
    "management_execution": ("execution", "request_id issue_id acknowledgement_id claim_id corroboration_id"),
    "management_cases": ("case", "id decision_id outcome_id"),
    "decision_workflows": ("workflow", "id evidence_id execution_evidence_id decision_id case_id replacement_id"),
    "decision_quality_reviews": ("snapshot", "snapshot_id decision_id"),
    "proposals": ("learning", "id artifact predecessor"),
    "forecast_model_proposals": ("model_proposal", "id artifact supersedes"),
    "detection_events": ("detection_event", "id snapshot_id"),
    "detected_findings": ("finding", "id event_id advice"),
    "issue_candidates": ("issue_candidate", "id current_finding issue_id"),
}
ARTIFACT_KINDS = {
    "DecisionProposal/v1": "recommendation", "OutcomeMeasurement/v1": "outcome",
    "LearningProposal/v1": "learning", "ExecutionReceipt/v1": "execution",
    "ExecutionRequest/v1": "execution",
}


def clock():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def events(conn, action, key=None):
    return conn.execute("SELECT * FROM journal WHERE action=? AND (? IS NULL OR reference=?) ORDER BY sequence",
                        (action, key, key))


def bodies(conn, action, key=None):
    return [json.loads(row["details"]) for row in events(conn, action, key)]


def legacy_key(row):
    return fingerprint([DOMAIN, "legacy", row["sequence"], row["reference"], row["details"]])


def history(conn, key, cutoff=None):
    return [record for record in bodies(conn, "evidence_transition", key)
            if cutoff is None or utc(record["recorded_at"]) <= cutoff]


def state(records):
    return records[-1]["state"] if records else "DETECTED"


def inactive(conn, eid, effective, recorded):
    for entry in bodies(conn, "evidence_correction"):
        new = entry["replacement_id"] == eid
        if utc(entry["recorded_at"]) > recorded:
            if new:
                return "NOT_YET_RECORDED"
            continue
        applies = utc(entry["effective_at"]) <= effective
        if new and not applies:
            return "NOT_YET_EFFECTIVE"
        if applies and eid in entry["predecessor_ids"]:
            return entry["disposition"]
    return None


def active_for_ingestion(conn, eid):
    now = utc(clock())
    return inactive(conn, eid, now, now) is None


def eligibility(conn, eid, effective_at=None, recorded_at=None):
    now = clock()
    effective, recorded = utc(effective_at or now), utc(recorded_at or now)
    status = inactive(conn, eid, effective, recorded)
    if status:
        return status
    original = next(events(conn, "ingest", eid), None)
    if original is not None and utc(original["recorded_at"]) > recorded:
        return "NOT_YET_RECORDED"
    matching = conn.execute(
        "SELECT DISTINCT j.* FROM journal j, json_each(j.details, '$.existing_evidence') item "
        "WHERE j.action IN ('ingest_conflict','evidence_submission') AND item.value=?", (eid,))
    for row in matching:
        body = json.loads(row["details"])
        if body.get("governed") or utc(body.get("recorded_at", row["recorded_at"])) > recorded:
            continue
        key = row["reference"] if row["action"] == "evidence_submission" else legacy_key(row)
        if state(history(conn, key, recorded)) in OPEN:
            return "CONFLICTED"
    return "ELIGIBLE"


def require_current(conn, eid):
    status = eligibility(conn, eid)
    if status == "CONFLICTED":
        raise ValueError("unresolved ingestion conflict affects selected evidence")
    if status != "ELIGIBLE":
        raise ValueError(f"evidence is not eligible: {status}")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def dependencies(conn, roots):
    """Conservative traversal of exact persisted references, never substrings."""
    roots = set(roots)
    if not roots:
        return []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    kinds, parents, edges = {}, {}, {}
    for table, (kind, fields) in OBJECTS.items():
        if table not in tables:
            continue
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        selection = [field for field in fields.split() if field in cols]
        for row in conn.execute(f"SELECT {','.join(selection)} FROM {table}"):
            key = row[0]
            kinds.setdefault(key, kind)
            refs = parents.setdefault(key, set())
            for value in tuple(row)[1:]:
                if not isinstance(value, str):
                    continue
                if value.startswith(("{", "[")):
                    try:
                        parsed = json.loads(value)
                    except (TypeError, ValueError) as exc:
                        raise ValueError("malformed JSON dependency reference") from exc
                    if not isinstance(parsed, (dict, list)):
                        raise ValueError("malformed JSON dependency reference")
                    if kind == "issue" and isinstance(parsed, dict) and parsed.get("evidence_ids"):
                        parsed = {k: parsed[k] for k in ("evidence_ids", "advisory_lesson") if k in parsed}
                    if kind == "snapshot" and isinstance(parsed, dict) and parsed.get("kind") == "data_conflict/v1":
                        kinds[key] = "conflict_snapshot"
                    if kind == "artifact" and isinstance(parsed, dict):
                        kinds[key] = ARTIFACT_KINDS.get(parsed.get("contract"), kind)
                    refs.update(strings(parsed))
                else:
                    refs.add(value)
            refs.discard(key)
    for key, refs in parents.items():
        for ref in refs:
            edges.setdefault(ref, set()).add(key)
    seen, queue = set(roots), list(roots)
    while queue:
        for key in edges.get(queue.pop(), ()):
            if key not in seen:
                seen.add(key)
                queue.append(key)
    return [{"object_id": key, "kind": kinds[key], "references": sorted(parents[key] & seen)}
            for key in sorted(seen - roots)]


def require_objects_current(conn, *ids):
    targets = set(ids) - {None}
    if not targets:
        return
    candidates = set()
    for action, field in (("ingest_conflict", "existing_evidence"), ("evidence_submission", "existing_evidence"),
                          ("evidence_correction", "predecessor_ids")):
        for payload in bodies(conn, action):
            candidates.update(payload[field])
    blocked = {eid for eid in candidates if eligibility(conn, eid) != "ELIGIBLE"}
    if blocked & targets or any(item["object_id"] in targets for item in dependencies(conn, blocked)):
        raise ValueError("current operation depends on ineligible evidence")


def identity_ids(conn, kind, identity):
    where = " AND ".join(f"json_extract(body, '$.data.{field}')=?" for field in entity_fields(kind))
    return [r["id"] for r in conn.execute(f"SELECT id FROM evidence WHERE kind=? AND {where} ORDER BY id",
                                         (kind, *identity))]


def has_open_identity(conn, company, kind, identity):
    rows = conn.execute("SELECT DISTINCT reference FROM journal WHERE action='evidence_submission' "
                        "AND json_extract(details,'$.company')=? AND json_extract(details,'$.kind')=? "
                        "AND json_extract(details,'$.identity')=?", (company, kind, stable(identity)))
    return any(state(history(conn, row[0])) in OPEN for row in rows)


def stage(brain, conn, actor, kind, record, originals, identity, receipt, retired=()):
    company = record["data"]["company"]
    group = fingerprint([DOMAIN, company, kind, identity, originals, list(retired)])
    candidate = {k: v for k, v in record.items() if k not in {"conflict_id", "conflict_snapshot_id"}}
    candidate.update(issues={}, status="VALIDATED")
    if receipt:
        candidate["signed_export"] = receipt[0]
    submission = fingerprint([DOMAIN, candidate])
    prior = conn.execute("SELECT DISTINCT reference FROM journal WHERE action='evidence_submission' "
                         "AND json_extract(details,'$.group')=? ORDER BY reference", (group,)).fetchall()
    active = None
    for row in prior:
        key = row[0]
        if any(item["submission_id"] == submission for item in bodies(conn, "evidence_submission", key)):
            return key
        if state(history(conn, key)) in OPEN:
            active = key
    key = active or fingerprint([group, len(prior)])
    brain.event(conn, actor, "evidence_submission", key, {
        "contract": DOMAIN, "group": group, "company": company, "kind": kind, "identity": identity,
        "existing_evidence": originals, "retired": list(retired), "submission_id": submission,
        "candidate": candidate, "submitter": actor, "recorded_at": clock(),
    })
    return key


def require_text(*values):
    if any(not isinstance(v, str) or not v.strip() or len(v) > 2048 for v in values):
        raise ValueError("nonempty bounded text required")


def _without_evidence_references(value):
    if isinstance(value, dict):
        return {key: _without_evidence_references(item) for key, item in value.items()
                if key not in {"evidence_id", "evidence_ids"}}
    if isinstance(value, list):
        return [_without_evidence_references(item) for item in value]
    return value


def calculation_scope(body, kind):
    """Return validated immutable calculation inputs, excluding replaceable evidence identities."""
    if not isinstance(body, dict):
        return None
    if kind == "snapshot":
        inputs = body.get("inputs")
        if (not isinstance(inputs, dict)
                or not isinstance(body.get("company"), str) or not body["company"]
                or not isinstance(body.get("kind"), str) or not body["kind"]):
            return None
        return {"company": body["company"], "kind": body["kind"],
                "inputs": _without_evidence_references(inputs)}
    if kind == "forecast":
        forecast = body.get("forecast")
        subject = body.get("subject")
        training_end = body.get("training_end")
        model = body.get("model")
        window = body.get("window")
        publication = body.get("model_publication")
        series_kind = body.get("series_kind")
        if (not isinstance(forecast, list) or not forecast
                or not isinstance(subject, list) or not subject
                or any(not isinstance(item, str) or not item for item in subject)
                or not isinstance(training_end, str)
                or not isinstance(model, str) or model not in {
                    "moving-average-daily/v1", "linear-trend-daily/v1", "weekly-seasonal-naive/v1"
                }
                or type(window) is not int or not 1 <= window <= 90
                or (publication is not None and not ((isinstance(publication, str) and publication) or isinstance(publication, dict)))
                or series_kind not in (None, "business_actual", "entity_observation")
                or len(forecast) > 90):
            return None
        try:
            end = date.fromisoformat(training_end)
            if end.isoformat() != training_end:
                return None
            forecast_days = []
            for row in forecast:
                if (not isinstance(row, dict) or not isinstance(row.get("day"), str)
                        or not isinstance(row.get("units"), str) or not row["units"]):
                    return None
                day = date.fromisoformat(row["day"])
                if day.isoformat() != row["day"]:
                    return None
                try:
                    quantity = Decimal(row["units"])
                except InvalidOperation:
                    return None
                if not quantity.is_finite():
                    return None
                forecast_days.append(day)
        except ValueError:
            return None
        try:
            expected_days = [end + timedelta(days=offset) for offset in range(1, len(forecast) + 1)]
        except OverflowError:
            return None
        if forecast_days != expected_days:
            return None
        return {key: body.get(key) for key in (
            "subject", "series_kind", "training_end", "window", "model", "model_publication"
        )} | {"forecast_days": [day.isoformat() for day in forecast_days]}
    return None


def _recalculation_review_details(row):
    """Parse a review event before deciding whether it is a recalculation request."""
    try:
        details = json.loads(row["details"])
    except (TypeError, ValueError) as exc:
        raise ValueError("malformed recalculation review journal event") from exc
    if (not isinstance(details, dict)
            or details.get("action") not in {"request_recalculation", "record_recalculation", "acknowledge"}
            or not isinstance(details.get("object_id"), str) or not details["object_id"]
            or type(row["sequence"]) is not int or row["sequence"] < 1
            or not isinstance(row["reference"], str) or not row["reference"]):
        raise ValueError("malformed recalculation review journal event")
    return details


def _recalculation_request_details(row, details=None):
    """Validate request-specific fields before using a persisted request."""
    details = _recalculation_review_details(row) if details is None else details
    if (details.get("action") != "request_recalculation"
            or any(not isinstance(details.get(field), str) or not details[field]
                   for field in ("object_id", "replacement_evidence_id"))
            or details.get("output_kind") not in {"snapshot", "forecast"}
            or not isinstance(details.get("scope"), dict)
            or not details["scope"]):
        raise ValueError("malformed recalculation request journal event")
    return details


def _recalculation_generation_event(conn, version, request_sequence, correction_id, object_id, replacement):
    """Return only a structurally valid, identity-matched post-request generation receipt."""
    for event in events(conn, "recalculation_generated", version):
        try:
            details = json.loads(event["details"])
        except (TypeError, ValueError) as exc:
            raise ValueError("malformed recalculation generation journal event") from exc
        if (not isinstance(details, dict)
                or type(details.get("request_sequence")) is not int
                or details["request_sequence"] < 1
                or any(not isinstance(details.get(field), str) or not details[field]
                       for field in ("correction_id", "object_id", "replacement_evidence_id"))):
            raise ValueError("malformed recalculation generation journal event")
        if (event["sequence"] > request_sequence
                and details["request_sequence"] == request_sequence
                and details["correction_id"] == correction_id
                and details["object_id"] == object_id
                and details["replacement_evidence_id"] == replacement):
            return event
    return None


def _has_recalculation_generation(conn, version, request_sequence, correction_id, object_id, replacement):
    return _recalculation_generation_event(
        conn, version, request_sequence, correction_id, object_id, replacement
    ) is not None


def attest_recalculation(brain, conn, actor, kind, version, body):
    """Record actual calculation against pending requests without changing content IDs."""
    requests = conn.execute(
        "SELECT sequence, reference, details FROM journal WHERE action='evidence_impact_review' "
        "ORDER BY sequence DESC"
    )
    seen = set()
    scope = calculation_scope(body, kind)
    if scope is None:
        return
    for row in requests:
        review = _recalculation_review_details(row)
        if review["action"] != "request_recalculation":
            continue
        details = _recalculation_request_details(row, review)
        key = row["reference"], details["object_id"]
        if key in seen:
            continue
        seen.add(key)
        replacement = details["replacement_evidence_id"]
        if details["output_kind"] != kind or details["scope"] != scope:
            continue
        if not any(item["object_id"] == version and item["kind"] == kind
                   for item in dependencies(conn, [replacement])):
            continue
        request_sequence = row["sequence"]
        if not _has_recalculation_generation(
                conn, version, request_sequence, key[0], key[1], replacement):
            brain.event(conn, actor, "recalculation_generated", version, {
                "request_sequence": request_sequence, "correction_id": key[0], "object_id": key[1],
                "replacement_evidence_id": replacement,
            })


class Reconciliation:
    def __init__(self, brain):
        self.brain = brain

    def _scope(self, actor, *roles):
        self.brain.require(actor, *roles)
        if self.brain.company is None or self.brain.db.one("PRAGMA user_version")[0] < 9:
            raise PermissionError("company-bound audited storage required")

    def _read(self, conn, key):
        submissions = bodies(conn, "evidence_submission", key)
        if not submissions:
            for row in events(conn, "ingest_conflict"):
                if legacy_key(row) != key:
                    continue
                old = json.loads(row["details"])
                if old.get("governed") or not old["existing_evidence"]:
                    break
                original = self.brain.evidence(conn, old["existing_evidence"][0], old["kind"], historical=True)
                submissions = [{**old, "company": original["data"]["company"], "candidate": None,
                                "submitter": row["actor"], "submission_id": row["reference"],
                                "recorded_at": row["recorded_at"]}]
                break
        if not submissions:
            raise ValueError("unknown conflict")
        root = submissions[0]
        self.brain.check_company(root["company"])
        originals = [self.brain.evidence(conn, eid, root["kind"], historical=True)
                     for eid in root["existing_evidence"]]
        values = {}
        for record in [*originals, *(s["candidate"] for s in submissions if s["candidate"] is not None)]:
            for field, value in record["data"].items():
                values.setdefault(field, set()).add(value)
        reviews = history(conn, key)
        return {"conflict_id": key, "company": root["company"], "kind": root["kind"],
                "state": state(reviews), "revision": len(reviews) + len(submissions) - 1,
                "detected_at": root["recorded_at"], "submissions": submissions, "originals": originals,
                "existing_evidence": root["existing_evidence"], "history": reviews,
                "conflicting_values": {k: sorted(v) for k, v in values.items() if len(v) > 1}}

    def read(self, actor, conflict_id):
        self._scope(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            return self._read(conn, conflict_id)

    def list(self, actor):
        self._scope(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            keys = {r["reference"] for r in events(conn, "evidence_submission")}
            keys.update(legacy_key(r) for r in events(conn, "ingest_conflict")
                        if not json.loads(r["details"]).get("governed"))
            return [self._read(conn, key) for key in sorted(keys)]

    def inspect(self, actor, evidence_id, kind, effective_at=None, recorded_at=None):
        self._scope(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            record = self.brain.evidence(conn, evidence_id, kind, historical=True)
            now = clock()
            effective, recorded = effective_at or now, recorded_at or now
            status = eligibility(conn, evidence_id, effective, recorded)
            if status == "ELIGIBLE" and record["data"].get("day", "") > utc(effective).date().isoformat():
                status = "NOT_YET_EFFECTIVE"
            corrections = []
            for row in events(conn, "evidence_correction"):
                body = json.loads(row["details"])
                if utc(body["recorded_at"]) <= utc(recorded) and (
                        evidence_id == body["replacement_id"] or evidence_id in body["predecessor_ids"]):
                    corrections.append({"correction_id": row["reference"], **body})
            return {"evidence_id": evidence_id, "eligibility": status, "corrections": corrections,
                    "effective_at": effective, "recorded_at": recorded,
                    "evidence": None if status == "NOT_YET_RECORDED" else record}

    def _replay(self, conn, request_id, digest):
        saved = next(events(conn, "evidence_request", request_id), None)
        if saved:
            body = json.loads(saved["details"])
            if body["digest"] != digest:
                raise ValueError("request ID already used for different input")
            return body["result"]
        return None

    def register_policy(self, actor, kind, issuer_order, rationale, authorization_reference):
        from .authority import source_config
        self._scope(actor, "auditor")
        if not isinstance(issuer_order, list) or not 1 <= len(issuer_order) <= 100:
            raise ValueError("bounded issuer order required")
        require_text(kind, rationale, authorization_reference, *issuer_order)
        if len(set(issuer_order)) != len(issuer_order):
            raise ValueError("duplicate issuer")
        with self.brain.db.transaction() as conn:
            for issuer in issuer_order:
                config = source_config(self.brain, issuer)
                if config["company"] != self.brain.company or kind not in config["kinds"]:
                    raise PermissionError("issuer outside policy scope")
            body = {"company": self.brain.company, "kind": kind, "issuer_order": issuer_order,
                    "rationale": rationale, "authorization_reference": authorization_reference, "approver": actor}
            key = fingerprint([DOMAIN, body])
            if next(events(conn, "evidence_policy", key), None) is None:
                self.brain.event(conn, actor, "evidence_policy", key, body)
            return {"policy_id": key, **body}

    def _policy(self, conn, actor, conflict, policy_id, selection):
        from .authority import require_authority
        policies = bodies(conn, "evidence_policy", policy_id)
        if not policies:
            raise ValueError("unknown policy")
        policy = policies[0]
        if (fingerprint([DOMAIN, policy]) != policy_id or policy["approver"] == actor
                or policy["company"] != conflict["company"] or policy["kind"] != conflict["kind"]):
            raise PermissionError("policy scope or independent approval invalid")
        options = {row["id"]: row for row in conflict["originals"]}
        options.update({row["submission_id"]: row["candidate"] for row in conflict["submissions"]
                        if row["candidate"] is not None})
        ranks = {}
        for key, record in options.items():
            require_authority(self.brain, conn, record, conflict["kind"], mandatory=True)
            issuer = record["lineage"]["company"]["source"]
            if issuer not in policy["issuer_order"]:
                raise PermissionError("issuer not covered by precedence policy")
            ranks[key] = policy["issuer_order"].index(issuer)
        if selection not in ranks or ranks[selection] != min(ranks.values()):
            raise PermissionError("explicit selection conflicts with precedence policy")

    def transition(self, actor, conflict_id, request_id, action, rationale, authorization_reference,
                   expected_revision, effective_at=None, selection=None, policy_id=None):
        self._scope(actor, "reviewer" if action == "review" else "auditor")
        require_text(conflict_id, request_id, action, rationale, authorization_reference)
        digest = fingerprint([DOMAIN, actor, conflict_id, action, rationale, authorization_reference,
                              expected_revision, effective_at, selection, policy_id])
        with self.brain.db.transaction() as conn:
            previous = self._replay(conn, request_id, digest)
            if previous is not None:
                return previous
            item = self._read(conn, conflict_id)
            target = TRANSITIONS.get(item["state"], {}).get(action)
            if not target or type(expected_revision) is not int or expected_revision != item["revision"]:
                raise ValueError("invalid transition or stale revision")
            review = fingerprint([row["submission_id"] for row in item["submissions"]])
            if actor in {row["submitter"] for row in item["submissions"]}:
                raise PermissionError("submitter cannot adjudicate")
            if action != "review":
                last = item["history"][-1]
                if last["actor"] == actor or last["reviewed_submissions"] != review:
                    raise PermissionError("separate reviewer and review of current submissions required")
            recorded = clock()
            if (effective_at is not None) != (action in {"withdraw", "supersede"}):
                raise ValueError("effective time required only on withdrawal or supersession")
            if effective_at is not None:
                require_text(effective_at)
                if utc(effective_at) > utc(recorded):
                    raise ValueError("future effective time is unsupported")
            if (selection is not None) != (action in {"retain", "supersede"}):
                raise ValueError("explicit selection required only for retain or supersede")
            if selection is not None:
                require_text(selection)
            if action != "review" and any(not active_for_ingestion(conn, eid) for eid in item["existing_evidence"]):
                raise ValueError("original evidence is no longer current")
            if action == "retain" and item["existing_evidence"] != [selection]:
                raise ValueError("retain requires a single original")
            if policy_id is not None:
                require_text(policy_id)
                if selection is None:
                    raise ValueError("precedence requires explicit selection")
                self._policy(conn, actor, item, policy_id, selection)
            result = {"state": target, "conflict_id": conflict_id, "actor": actor,
                      "revision": item["revision"] + 1, "recorded_at": recorded, "effective_at": effective_at,
                      "selection": selection, "policy_id": policy_id, "reviewed_submissions": review,
                      "rationale": rationale, "authorization_reference": authorization_reference}
            if action in {"withdraw", "supersede"}:
                self._correct(conn, actor, item, action, result)
            elif action in {"retain", "reject"}:
                impact_id = fingerprint([DOMAIN, "disposition", result])
                old = item["existing_evidence"]
                objects = [{**obj, "classification": "NO_RECALCULATION_REQUIRED",
                            "recalculation_required": False, "review_required": False,
                            "historical_status": "RETAINED", "current_status": "UNCHANGED_BY_DISPOSITION"}
                           for obj in dependencies(conn, old)]
                self.brain.event(conn, actor, "evidence_impact", impact_id,
                                 {"correction_id": impact_id, "company": item["company"],
                                  "original_evidence_ids": old, "replacement_id": None, "objects": objects})
                result.update(impact_id=impact_id, impact_count=len(objects))
            self.brain.event(conn, actor, "evidence_transition", conflict_id, result)
            self.brain.event(conn, actor, "evidence_request", request_id, {"digest": digest, "result": result})
            return result

    def _correct(self, conn, actor, item, action, result):
        from .authority import require_authority
        old = item["existing_evidence"]
        retired = {key for row in item["submissions"] for key in row.get("retired", ())}
        effective = utc(result["effective_at"])
        for entry in bodies(conn, "evidence_correction"):
            predecessors = set(entry["predecessor_ids"])
            if predecessors & set(old):
                raise ValueError("original already has a correction")
            if (entry["replacement_id"] in old or predecessors & retired) and effective < utc(entry["effective_at"]):
                raise ValueError("correction predates predecessor or retirement")
        correction = fingerprint([DOMAIN, result])
        new = None
        if action == "withdraw":
            if not old:
                raise ValueError("nothing admitted to withdraw")
        else:
            chosen = next((s["candidate"] for s in item["submissions"]
                           if s["submission_id"] == result["selection"]), None)
            if chosen is None:
                raise ValueError("preserved validated submission required")
            if effective.date().isoformat() < chosen["data"]["day"]:
                raise ValueError("effective time predates business observation")
            kind = item["kind"]
            identity = [chosen["data"][name] for name in entity_fields(kind)]
            if any(eid not in old and active_for_ingestion(conn, eid) for eid in identity_ids(conn, kind, identity)):
                raise ValueError("admitted evidence changed; new conflict review required")
            require_authority(self.brain, conn, chosen, kind, mandatory=bool(chosen.get("signed_export")))
            if any(r.get("signed_export") for r in item["originals"]) and not chosen.get("signed_export"):
                raise PermissionError("signed original requires an authorized signed replacement")
            body = {**chosen, "correction_version": correction}
            new = fingerprint({"kind": kind, "record": body})
            conn.execute("INSERT INTO evidence VALUES (?,?,?)", (new, kind, stable({**body, "id": new})))
            self.brain.event(conn, actor, "ingest", new, {"kind": kind},
                             recorded_at=result["recorded_at"])
        detail = {"contract": DOMAIN, "conflict_id": item["conflict_id"], "predecessor_ids": old,
                  "replacement_id": new, "effective_at": result["effective_at"],
                  "recorded_at": result["recorded_at"], "policy_id": result["policy_id"],
                  "authorization_reference": result["authorization_reference"],
                  "correction_reason": result["rationale"], "disposition": result["state"]}
        self.brain.event(conn, actor, "evidence_correction", correction, detail)
        objects = []
        for obj in dependencies(conn, old):
            kind = obj["kind"]
            recalc = kind in {"snapshot", "forecast"}
            classification = ("RECALCULATION_REQUIRED" if recalc else "HUMAN_RECONSIDERATION"
                              if kind == "decision" else "EXECUTION_HISTORY_RETAINED"
                              if kind == "execution" else "REVIEW_REQUIRED")
            objects.append({**obj, "classification": classification, "recalculation_required": recalc,
                            "review_required": True, "historical_status": "RETAINED", "current_status": "AFFECTED"})
        self.brain.event(conn, actor, "evidence_impact", correction,
                         {"correction_id": correction, "company": item["company"], "original_evidence_ids": old,
                          "replacement_id": new, "objects": objects})
        result.update(correction_id=correction, replacement_id=new, impact_count=len(objects))

    def _impact(self, conn, correction_id):
        records = bodies(conn, "evidence_impact", correction_id)
        if not records:
            raise ValueError("unknown impact")
        report = records[0]
        self.brain.check_company(report["company"])
        history = [{key: value for key, value in item.items() if key not in {
            "replacement_evidence_id", "output_kind", "scope", "request_sequence", "generation_sequence"
        }} for item in bodies(conn, "evidence_impact_review", correction_id)]
        return {**report, "review_history": history}

    def impacts(self, actor, correction_id):
        self._scope(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            return self._impact(conn, correction_id)

    @staticmethod
    def _latest_recalculation_request(conn, correction_id, object_id):
        rows = conn.execute(
            "SELECT sequence, reference, details FROM journal WHERE action='evidence_impact_review' "
            "AND reference=? ORDER BY sequence DESC",
            (correction_id,),
        )
        latest = None
        for row in rows:
            review = _recalculation_review_details(row)
            if review["action"] != "request_recalculation":
                continue
            details = _recalculation_request_details(row, review)
            if details["object_id"] == object_id and latest is None:
                latest = row
        return latest

    def review_impact(self, actor, correction_id, request_id, object_id, action, authorization_reference,
                      replacement_output_id=None):
        self._scope(actor, "reviewer")
        require_text(correction_id, request_id, object_id, action, authorization_reference)
        if action not in {"request_recalculation", "acknowledge", "record_recalculation"}:
            raise ValueError("invalid review action")
        if (replacement_output_id is not None) != (action == "record_recalculation"):
            raise ValueError("replacement output required only to record recalculation")
        digest = fingerprint([DOMAIN, actor, correction_id, object_id, action,
                              authorization_reference, replacement_output_id])
        with self.brain.db.transaction() as conn:
            saved = self._replay(conn, request_id, digest)
            if saved is not None:
                return saved
            impact = self._impact(conn, correction_id)
            obj = next((x for x in impact["objects"] if x["object_id"] == object_id), None)
            if obj is None or (action != "acknowledge" and not obj["recalculation_required"]):
                raise ValueError("object is outside the applicable review scope")
            latest = None
            generated = None
            if replacement_output_id is not None:
                require_text(replacement_output_id)
                replacement = impact["replacement_id"]
                if not replacement:
                    raise ValueError("existing replacement evidence and recorded request required")
                latest = self._latest_recalculation_request(conn, correction_id, object_id)
                if latest is None:
                    raise ValueError("existing replacement evidence and recorded request required")
                require_current(conn, replacement)
                require_objects_current(conn, replacement_output_id)
                if replacement_output_id == object_id or not any(
                    x["object_id"] == replacement_output_id and x["kind"] == obj["kind"]
                    for x in dependencies(conn, [replacement])
                ):
                    raise ValueError("new version must use the replacement evidence")
                table = {"snapshot": "intelligence_snapshots", "forecast": "forecast_versions"}[obj["kind"]]
                saved = [conn.execute(f"SELECT body FROM {table} WHERE id=?", (key,)).fetchone()
                         for key in (object_id, replacement_output_id)]
                if any(row is None for row in saved):
                    raise ValueError("recalculation output is missing")
                prior, newer = [json.loads(row["body"]) for row in saved]
                if fingerprint(prior) != object_id or fingerprint(newer) != replacement_output_id:
                    raise ValueError("recalculation output integrity check failed")
                prior_scope = calculation_scope(prior, obj["kind"])
                newer_scope = calculation_scope(newer, obj["kind"])
                if prior_scope is None or prior_scope != newer_scope:
                    raise ValueError("replacement output must match calculation scope")
                generated = _recalculation_generation_event(
                    conn, replacement_output_id, latest["sequence"], correction_id, object_id, replacement
                )
                if generated is None:
                    raise ValueError("replacement output must be generated after the latest recalculation request")
                if any(item.get("request_sequence") == latest["sequence"]
                       for item in bodies(conn, "evidence_impact_review", correction_id)
                       if item["action"] == "record_recalculation"):
                    raise ValueError("latest recalculation request already recorded")
            result = {"object_id": object_id, "action": action, "actor": actor,
                      "authorization_reference": authorization_reference, "recorded_at": clock(),
                      "replacement_output_id": replacement_output_id}
            details = dict(result)
            if action == "request_recalculation":
                table = {"snapshot": "intelligence_snapshots", "forecast": "forecast_versions"}[obj["kind"]]
                body = json.loads(conn.execute(f"SELECT body FROM {table} WHERE id=?", (object_id,)).fetchone()[0])
                details.update(replacement_evidence_id=impact["replacement_id"], output_kind=obj["kind"],
                               scope=calculation_scope(body, obj["kind"]))
            elif action == "record_recalculation":
                details.update(request_sequence=latest["sequence"], generation_sequence=generated["sequence"])
            self.brain.event(conn, actor, "evidence_impact_review", correction_id, details)
            self.brain.event(conn, actor, "evidence_request", request_id, {"digest": digest, "result": result})
            return result
