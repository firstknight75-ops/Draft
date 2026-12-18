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


def _calculation_company(conn, object_id, kind):
    """Return the persisted calculation owner's company after verifying its content identity."""
    if kind == "snapshot":
        row = conn.execute(
            "SELECT company,kind,body FROM intelligence_snapshots WHERE id=?", (object_id,)
        ).fetchone()
        if row is None:
            raise ValueError("affected calculation snapshot is missing")
        try:
            body = json.loads(row["body"])
        except (TypeError, ValueError) as exc:
            raise ValueError("affected calculation snapshot is malformed") from exc
        if (fingerprint(body) != object_id or body.get("company") != row["company"]
                or body.get("kind") != row["kind"]
                or not isinstance(row["company"], str) or not row["company"]):
            raise ValueError("affected calculation snapshot identity or company mismatch")
        return row["company"]
    if kind == "forecast":
        row = conn.execute("SELECT body FROM forecast_versions WHERE id=?", (object_id,)).fetchone()
        if row is None:
            raise ValueError("affected forecast is missing")
        try:
            body = json.loads(row["body"])
        except (TypeError, ValueError) as exc:
            raise ValueError("affected forecast is malformed") from exc
        subject = body.get("subject") if isinstance(body, dict) else None
        if (fingerprint(body) != object_id or not isinstance(subject, list) or not subject
                or not isinstance(subject[0], str) or not subject[0]):
            raise ValueError("affected forecast identity or company is malformed")
        return subject[0]
    raise ValueError("unsupported calculation object kind")


def _calculation_inputs(body, kind):
    scope = calculation_scope(body, kind)
    if scope is None:
        return None
    if kind == "snapshot":
        return {**scope, "inputs": body["inputs"]}
    return {**scope, "history": body.get("history")}


SNAPSHOT_EVIDENCE_CONTRACTS = {
    "performance/v1": "flat",
    "market_intelligence/v1": "flat",
    "strategic_scenario/v1": "alternatives",
    "portfolio/v1": "decisions",
    "period_schedule/v1": "initiatives",
}


def _snapshot_recalculation_supported(snapshot_kind):
    return snapshot_kind in SNAPSHOT_EVIDENCE_CONTRACTS


def _recalculation_eligible(object_id, kind, snapshot_kind, lineage_calculations,
                            affected_snapshot_ids, inputs):
    """Require direct typed evidence lineage and no stale affected snapshot parent."""
    if kind not in {"snapshot", "forecast"}:
        return False
    lineage = lineage_calculations.get(object_id)
    if not isinstance(lineage, dict) or not lineage.get("lineage_references"):
        return False
    if kind == "snapshot":
        if not _snapshot_recalculation_supported(snapshot_kind):
            return False
        upstream = (set(strings(inputs)) & set(affected_snapshot_ids)) - {object_id}
        if upstream:
            return False
    return True


def _evidence_locations(inputs, snapshot_kind):
    """Enumerate only explicit, versioned evidence paths; unknown kinds are not auto-recalculable."""
    contract = SNAPSHOT_EVIDENCE_CONTRACTS.get(snapshot_kind)
    if contract == "flat":
        collections = [(("inputs", "evidence_ids"), inputs["evidence_ids"])]
    elif contract:
        collections = [(("inputs", contract, name, "evidence_ids"), row["evidence_ids"])
                       for name, row in sorted(inputs[contract].items())]
    else:
        return
    for path, values in collections:
        if not isinstance(values, list):
            raise ValueError("malformed calculation evidence list")
        require_text(*values)
        if len(set(values)) != len(values):
            raise ValueError("duplicate calculation evidence reference")
        for index, identifier in enumerate(values):
            yield (*path, index), identifier


def _lineage_evidence_any_company(conn, identifier):
    row = conn.execute("SELECT kind,body FROM evidence WHERE id=?", (identifier,)).fetchone()
    if row is None:
        raise ValueError("missing recalculation lineage evidence")
    try:
        record = json.loads(row["body"])
    except (TypeError, ValueError) as exc:
        raise ValueError("malformed recalculation lineage evidence") from exc
    if not isinstance(record, dict) or record.pop("id", None) != identifier:
        raise ValueError("recalculation lineage evidence identity mismatch")
    if fingerprint({"kind": row["kind"], "record": record}) != identifier:
        raise ValueError("recalculation lineage evidence identity mismatch")
    if not isinstance(record.get("data"), dict) or not isinstance(record["data"].get("company"), str):
        raise ValueError("malformed recalculation lineage company")
    return record


def _lineage_evidence(conn, identifier, company):
    row = conn.execute("SELECT kind,body FROM evidence WHERE id=?", (identifier,)).fetchone()
    if row is None:
        raise ValueError("missing recalculation lineage evidence")
    try:
        record = json.loads(row["body"])
    except (TypeError, ValueError) as exc:
        raise ValueError("malformed recalculation lineage evidence") from exc
    if not isinstance(record, dict) or record.pop("id", None) != identifier:
        raise ValueError("recalculation lineage evidence identity mismatch")
    if fingerprint({"kind": row["kind"], "record": record}) != identifier:
        raise ValueError("recalculation lineage evidence identity mismatch")
    data = record.get("data")
    if not isinstance(data, dict) or data.get("company") != company:
        raise ValueError("foreign-company recalculation lineage evidence")
    return record


def _effective_lineage(conn, locations, company, pending_correction=None):
    now = utc(clock())
    edges = {}
    for row in events(conn, "evidence_correction"):
        try:
            event = json.loads(row["details"])
        except (TypeError, ValueError) as exc:
            raise ValueError("malformed evidence correction journal event") from exc
        if not isinstance(event, dict):
            raise ValueError("malformed evidence correction journal event")

        impacts = bodies(conn, "evidence_impact", row["reference"])
        if not impacts and pending_correction is not None and row["reference"] == pending_correction["correction_id"]:
            impact = pending_correction
        elif len(impacts) == 1:
            impact = impacts[0]
            owner = impact.get("company") if isinstance(impact, dict) else None
            if not isinstance(owner, str) or not owner:
                raise ValueError("evidence correction impact has no valid company attribution")
            if owner != company:
                # A structurally attributable foreign-tenant record is outside this traversal.
                continue
        elif len(impacts) == 0:
            predecessors = event.get("predecessor_ids")
            if not isinstance(predecessors, list) or not predecessors:
                raise ValueError("unattributable malformed evidence correction event")
            owners = {_lineage_evidence_any_company(conn, item)["data"]["company"]
                      for item in predecessors if isinstance(item, str) and item}
            if owners and owners == {company}:
                raise ValueError("evidence correction has missing impact record")
            if owners and company not in owners:
                continue
            raise ValueError("ambiguous cross-company correction predecessor set")
        else:
            owners = {item.get("company") for item in impacts if isinstance(item, dict)}
            if len(owners) == 1 and None not in owners and company not in owners:
                continue
            raise ValueError("evidence correction has duplicate or ambiguous impact records")

        if (event.get("contract") != DOMAIN
                or not isinstance(row["reference"], str) or not row["reference"]
                or not isinstance(event.get("predecessor_ids"), list)
                or not event["predecessor_ids"]
                or any(not isinstance(item, str) or not item for item in event["predecessor_ids"])
                or len(set(event["predecessor_ids"])) != len(event["predecessor_ids"])
                or not isinstance(event.get("recorded_at"), str)
                or not isinstance(event.get("effective_at"), str)
                or event.get("disposition") not in {"RESOLVED", "SUPERSEDED", "WITHDRAWN", "REJECTED"}):
            raise ValueError("malformed evidence correction journal event")
        try:
            recorded = utc(event["recorded_at"])
            effective = utc(event["effective_at"])
        except (TypeError, ValueError) as exc:
            raise ValueError("malformed evidence correction timestamps") from exc
        replacement = event.get("replacement_id")
        if replacement is not None and (not isinstance(replacement, str) or not replacement):
            raise ValueError("malformed evidence correction replacement")
        if (impact.get("correction_id") != row["reference"]
                or impact.get("company") != company
                or impact.get("original_evidence_ids") != event["predecessor_ids"]
                or impact.get("replacement_id") != replacement):
            raise ValueError("evidence correction does not match its company-scoped impact")
        for predecessor in event["predecessor_ids"]:
            _lineage_evidence(conn, predecessor, company)
        if replacement is not None:
            _lineage_evidence(conn, replacement, company)
        if recorded > now or effective > now:
            continue
        active = event["disposition"] in {"RESOLVED", "SUPERSEDED"} and replacement is not None
        for predecessor in event["predecessor_ids"]:
            edges.setdefault(predecessor, []).append(
                (row["reference"], replacement if active else None, event["disposition"])
            )

    def resolve(identifier):
        current, chain, seen = identifier, [], set()
        while True:
            _lineage_evidence(conn, current, company)
            options = edges.get(current, [])
            if not options:
                require_current(conn, current)
                return current, chain
            if len(options) != 1 or current in seen:
                raise ValueError("ambiguous or cyclic recalculation correction lineage")
            seen.add(current)
            correction, replacement, disposition = options[0]
            if replacement is None:
                raise ValueError("withdrawn or rejected evidence blocks recalculation lineage")
            chain.append({"correction_id": correction, "predecessor": current,
                          "replacement": replacement, "disposition": disposition})
            current = replacement

    return [resolve(identifier) for _, identifier in locations]


def _affected_calculations(conn, predecessors, company, pending_correction=None):
    """Find historical calculation versions through typed evidence references."""
    ancestors = set(predecessors)
    for row in reversed(list(events(conn, "evidence_correction"))):
        impacts = bodies(conn, "evidence_impact", row["reference"])
        if len(impacts) != 1 or impacts[0].get("company") != company:
            continue
        edge = json.loads(row["details"])
        if edge.get("replacement_id") in ancestors:
            ancestors.update(edge.get("predecessor_ids", ()))
    locations = [((), identifier) for identifier in sorted(ancestors)]
    resolutions = _effective_lineage(conn, locations, company, pending_correction)
    relevant = {identifier: chain for (_, identifier), (_, chain) in zip(locations, resolutions)
                if any(edge["predecessor"] in predecessors for edge in chain)}
    calculations = {}
    for obj in dependencies(conn, relevant):
        table = {"snapshot": "intelligence_snapshots", "forecast": "forecast_versions"}.get(obj["kind"])
        if table is None:
            continue
        identifier = obj["object_id"]
        if _calculation_company(conn, identifier, obj["kind"]) != company:
            continue
        row = conn.execute(f"SELECT body FROM {table} WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise ValueError("affected calculation is missing")
        body = json.loads(row["body"])
        if fingerprint(body) != identifier:
            raise ValueError("affected calculation content does not match its identity")
        inputs = _calculation_inputs(body, obj["kind"])
        if inputs is None:
            continue
        if obj["kind"] == "forecast":
            references = [(("history", index), eid) for index, eid in enumerate(inputs["history"])]
        else:
            if inputs["company"] != company:
                continue
            if not _snapshot_recalculation_supported(inputs["kind"]):
                # Preserve the affected object for human review across later corrections;
                # do not invent evidence paths or offer an unsupported automatic receipt.
                calculations[identifier] = {**obj, "lineage_references": [],
                                            "lineage_review_required": True}
                continue
            references = _evidence_locations(inputs["inputs"], inputs["kind"])
        bound = [{"path": list(path), "evidence_id": eid, "edges": relevant[eid]}
                 for path, eid in references if eid in relevant]
        if bound:
            calculations[identifier] = {**obj, "lineage_references": bound}
    return calculations


def _input_manifest(conn, body, kind, correction_id, object_id, impact):
    inputs = _calculation_inputs(body, kind)
    if inputs is None:
        raise ValueError("unsupported recalculation input manifest")
    if kind == "forecast":
        if not inputs.get("subject") or inputs["subject"][0] != impact["company"]:
            raise ValueError("forecast company does not match correction company")
        history = inputs["history"]
        if not isinstance(history, list):
            raise ValueError("malformed forecast evidence history")
        locations = [(("history", index), identifier) for index, identifier in enumerate(history)]
        require_text(*history)
        if len(set(history)) != len(history):
            raise ValueError("duplicate forecast evidence reference")
    else:
        locations = list(_evidence_locations(inputs["inputs"], inputs["kind"]))
    predecessors = set(impact["original_evidence_ids"])
    replacement = impact["replacement_id"]
    if not replacement:
        raise ValueError("recalculation requires a current replacement evidence record")
    require_current(conn, replacement)
    lineage = _effective_lineage(conn, locations, impact["company"])
    substitutions = [{"path": list(path), "original": identifier, "replacement": terminal, "lineage": chain}
                     for (path, identifier), (terminal, chain) in zip(locations, lineage) if chain]
    if not replacement or not any(edge["correction_id"] == correction_id
                                  and edge["predecessor"] in predecessors and edge["replacement"] == replacement
                                  for item in substitutions for edge in item["lineage"]):
        raise ValueError("recalculation requires explicit predecessor input locations and replacement evidence")
    manifest = {
        "lineage_version": 1, "company": impact["company"], "correction_id": correction_id, "object_id": object_id,
        "kind": kind, "inputs": inputs, "predecessors": sorted(predecessors), "replacement": replacement,
        "references": [{"path": list(path), "identifier": identifier} for path, identifier in locations],
        "substitutions": substitutions,
    }
    _expected_inputs(manifest)
    return manifest


def _expected_inputs(manifest):
    result = json.loads(stable(manifest["inputs"]))
    seen = set()
    replacements = {}
    snapshot_kind = manifest["inputs"].get("kind") if manifest["kind"] == "snapshot" else None
    for item in manifest["substitutions"]:
        path = tuple(item["path"])
        if not path or path in seen or not isinstance(item.get("lineage"), list) or not item["lineage"]:
            raise ValueError("ambiguous recalculation substitution path")
        seen.add(path)
        parent = result
        try:
            for segment in path[:-1]:
                parent = parent[segment]
            if parent[path[-1]] != item["original"]:
                raise ValueError("invalid recalculation substitution")
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("invalid recalculation substitution path") from exc
        terminal_edge = item["lineage"][-1]
        if (not isinstance(terminal_edge, dict)
                or item["replacement"] != terminal_edge.get("replacement")
                or not isinstance(terminal_edge.get("correction_id"), str)
                or not terminal_edge["correction_id"]):
            raise ValueError("invalid recalculation lineage terminal")
        parent[path[-1]] = item["replacement"]
        replacements.setdefault(path[:-1], []).append((parent, path[-1], item))
    for members in replacements.values():
        aliases = {}
        removals_by_parent = {}
        for parent, index, item in members:
            terminal = item["replacement"]
            edge = item["lineage"][-1]["correction_id"]
            if terminal in aliases:
                if edge != aliases[terminal] or snapshot_kind not in SNAPSHOT_EVIDENCE_CONTRACTS:
                    raise ValueError("ambiguous merged evidence reference")
                removals_by_parent.setdefault(id(parent), (parent, []))[1].append(index)
            else:
                aliases[terminal] = edge
        for parent, indices in removals_by_parent.values():
            for index in sorted(indices, reverse=True):
                del parent[index]
    if manifest["kind"] == "snapshot":
        inputs = result["inputs"]
        if result["kind"] in {"performance/v1", "market_intelligence/v1"}:
            # Both producers persist the flat evidence collection in sorted order.
            inputs["evidence_ids"] = sorted(inputs["evidence_ids"])
        list(_evidence_locations(inputs, result["kind"]))
    elif len(set(result["history"])) != len(result["history"]):
        raise ValueError("duplicate expected forecast evidence reference")
    return result


def _manifest_matches(conn, company, details, kind, body, correction_id):
    manifest = details.get("input_manifest")
    if not (isinstance(manifest, dict) and manifest.get("lineage_version") == 1
            and fingerprint(manifest) == details.get("input_manifest_sha256")
            and manifest.get("company") == company
            and manifest.get("correction_id") == correction_id
            and manifest.get("object_id") == details.get("object_id")
            and manifest.get("kind") == kind
            and manifest.get("replacement") == details.get("replacement_evidence_id")
            and isinstance(manifest.get("predecessors"), list)
            and manifest.get("predecessors") == sorted(set(manifest["predecessors"]))
            and stable(_expected_inputs(manifest)) == stable(_calculation_inputs(body, kind))):
        return False
    impacts = bodies(conn, "evidence_impact", correction_id)
    if len(impacts) != 1:
        return False
    impact = impacts[0]
    if impact.get("company") != company or not any(
        item["object_id"] == manifest["object_id"] and item["kind"] == kind
        and item["recalculation_required"] for item in impact["objects"]
    ):
        return False
    table = {"snapshot": "intelligence_snapshots", "forecast": "forecast_versions"}[kind]
    row = conn.execute(f"SELECT body FROM {table} WHERE id=?", (manifest["object_id"],)).fetchone()
    if row is None:
        return False
    original = json.loads(row["body"])
    if fingerprint(original) != manifest["object_id"]:
        return False
    try:
        expected = _input_manifest(conn, original, kind, correction_id, manifest["object_id"], impact)
    except ValueError:
        return False
    return stable(expected) == stable(manifest)


def _manifest_dependencies(conn, manifest, version):
    terminals = [item["replacement"] for item in manifest["substitutions"]]
    return all(any(item["object_id"] == version and item["kind"] == manifest["kind"]
                   for item in dependencies(conn, [terminal])) for terminal in set(terminals))



def _foreign_impact_review_event(conn, row, company):
    """Use an intact impact record to exclude foreign review history before parsing its payload."""
    impacts = bodies(conn, "evidence_impact", row["reference"])
    if len(impacts) == 1:
        impact = impacts[0]
        owner = impact.get("company") if isinstance(impact, dict) else None
        if not isinstance(owner, str) or not owner:
            raise ValueError("evidence impact has no valid company attribution")
        return owner != company
    if len(impacts) > 1:
        owners = {item.get("company") for item in impacts if isinstance(item, dict)}
        if len(owners) == 1 and None not in owners and company not in owners:
            return True
        raise ValueError("evidence impact has duplicate or ambiguous company attribution")
    return False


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
    """Validate current requests and classify older unbound requests without upgrading them."""
    details = _recalculation_review_details(row) if details is None else details
    if (details.get("action") != "request_recalculation"
            or not isinstance(details.get("object_id"), str) or not details["object_id"]):
        raise ValueError("malformed recalculation request journal event")
    manifest = details.get("input_manifest")
    digest = details.get("input_manifest_sha256")
    if manifest is None:
        if ("scope" in details or "output_kind" in details) and not details.get("replacement_evidence_id"):
            raise ValueError("malformed recalculation request journal event")
        # Historical requests may predate the explicit replacement/kind/scope
        # fields. They remain readable as unbound history, never as receipts.
        if digest is not None:
            raise ValueError("malformed legacy recalculation request journal event")
        return details
    if (not isinstance(details.get("replacement_evidence_id"), str)
            or not details["replacement_evidence_id"]
            or details.get("output_kind") not in {"snapshot", "forecast"}
            or not isinstance(manifest, dict) or manifest.get("lineage_version") != 1
            or manifest.get("kind") != details.get("output_kind")
            or manifest.get("replacement") != details.get("replacement_evidence_id")
            or manifest.get("object_id") != details.get("object_id")
            or not isinstance(digest, str) or fingerprint(manifest) != digest):
        raise ValueError("malformed recalculation input manifest")
    return details


def _recalculation_generation_event(conn, version, request_sequence, correction_id, object_id,
                                     replacement, manifest_sha256=None):
    """Return one structurally valid generation receipt bound to the exact request."""
    matches = []
    for event in events(conn, "recalculation_generated", version):
        try:
            details = json.loads(event["details"])
        except (TypeError, ValueError) as exc:
            raise ValueError("malformed recalculation generation journal event") from exc
        if (not isinstance(details, dict)
                or type(details.get("request_sequence")) is not int
                or details["request_sequence"] < 1
                or any(not isinstance(details.get(field), str) or not details[field].strip()
                       for field in ("correction_id", "object_id", "replacement_evidence_id"))):
            raise ValueError("malformed recalculation generation journal event")
        if not (event["sequence"] > request_sequence
                and details["request_sequence"] == request_sequence
                and details["correction_id"] == correction_id
                and details["object_id"] == object_id
                and details["replacement_evidence_id"] == replacement):
            continue
        if manifest_sha256 is not None and details.get("input_manifest_sha256") != manifest_sha256:
            raise ValueError("recalculation generation receipt manifest mismatch")
        matches.append(event)
    if len(matches) > 1:
        raise ValueError("duplicate recalculation generation receipts for one request")
    return matches[0] if matches else None

def _has_recalculation_generation(conn, version, request_sequence, correction_id, object_id, replacement):
    return _recalculation_generation_event(
        conn, version, request_sequence, correction_id, object_id, replacement
    ) is not None


def attest_recalculation(brain, conn, actor, kind, version, body):
    """Bind a persisted calculation to the latest exact-input request only."""
    rows = conn.execute(
        "SELECT sequence, reference, details FROM journal WHERE action='evidence_impact_review' ORDER BY sequence DESC"
    )
    latest = {}
    requests = []
    for row in rows:
        if _foreign_impact_review_event(conn, row, brain.company):
            continue
        review = _recalculation_review_details(row)
        if review["action"] != "request_recalculation":
            continue
        impact_records = bodies(conn, "evidence_impact", row["reference"])
        if len(impact_records) != 1:
            raise ValueError("recalculation request has missing or ambiguous company-scoped impact")
        details = _recalculation_request_details(row, review)
        if impact_records[0].get("correction_id") != row["reference"]:
            raise ValueError("recalculation request impact identity mismatch")
        object_id = details["object_id"]
        if object_id not in latest:
            latest[object_id] = row["sequence"]
            requests.append((row, details))
    for row, details in requests:
        if row["sequence"] != latest[details["object_id"]]:
            continue
        manifest = details.get("input_manifest")
        digest = details.get("input_manifest_sha256")
        if not isinstance(manifest, dict) or manifest.get("lineage_version") != 1:
            continue
        if not isinstance(digest, str) or fingerprint(manifest) != digest:
            raise ValueError("recalculation input manifest integrity check failed")
        if not _manifest_matches(conn, brain.company, details, kind, body, row["reference"]):
            continue
        if not _manifest_dependencies(conn, manifest, version):
            continue
        existing = _recalculation_generation_event(
            conn, version, row["sequence"], row["reference"], details["object_id"],
            details["replacement_evidence_id"], digest
        )
        if existing is None:
            brain.event(conn, actor, "recalculation_generated", version, {
                "request_sequence": row["sequence"], "correction_id": row["reference"],
                "object_id": details["object_id"],
                "replacement_evidence_id": details["replacement_evidence_id"],
                "input_manifest_sha256": digest,
            })


def _latest_active_projection(conn, report):
    """Project the latest active calculation version for each affected object.

    The projection is derived from the company-scoped review journal and the
    validated ``record_recalculation`` receipts for the objects in this impact
    report.  For each report object the most recent accepted receipt (by journal
    sequence) defines its successor; following those edges yields the currently
    active version.  Every intermediate version, including an earlier receipt
    for the same object that a newer receipt superseded, is retained in
    ``superseded_versions`` in receipt order.  The result is deterministic and
    read-only.

    Every company-scoped ``evidence_impact_review`` event is parsed and
    validated before its action is inspected, so a malformed same-company record
    fails closed even when it does not belong to a report object.  Foreign-company
    records are excluded by ``_foreign_impact_review_event`` before their payload
    is parsed, so they cannot block the projection.
    """
    company = report["company"]
    objects = {obj["object_id"]: obj for obj in report["objects"]}
    latest, replacements = {}, {}
    for row in events(conn, "evidence_impact_review"):
        if _foreign_impact_review_event(conn, row, company):
            continue
        item = _recalculation_review_details(row)
        if item["action"] != "record_recalculation":
            continue
        original = item["object_id"]
        replacement = item.get("replacement_output_id")
        if not isinstance(replacement, str) or not replacement.strip():
            raise ValueError("malformed recalculation review journal event")
        latest[original] = {"replacement_id": replacement, "correction_id": row["reference"],
                            "request_sequence": item.get("request_sequence"),
                            "receipt_sequence": row["sequence"]}
        replacements.setdefault(original, []).append(replacement)
    projected = []
    for object_id in sorted(objects):
        chain, seen, last = [object_id], {object_id}, None
        while chain[-1] in latest:
            edge = latest[chain[-1]]
            replacement = edge["replacement_id"]
            if replacement in seen:
                raise ValueError("recalculation transition is cyclic")
            chain.append(replacement)
            seen.add(replacement)
            last = edge
        active = chain[-1]
        superseded = list(chain[:-1])
        for node in chain:
            for replacement in replacements.get(node, ()):
                if replacement != active and replacement not in superseded:
                    superseded.append(replacement)
        projected.append({
            "object_id": object_id,
            "kind": objects[object_id]["kind"],
            "active_version_id": active,
            "superseded_versions": superseded,
            "correction_id": last["correction_id"] if last else None,
            "request_sequence": last["request_sequence"] if last else None,
            "receipt_sequence": last["receipt_sequence"] if last else None,
        })
    return projected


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
        if len(set(old)) != len(old):
            # Defensive guard for legacy or hand-seeded conflict records; the
            # public ingest path cannot produce a duplicate predecessor list.
            raise ValueError("duplicate predecessor evidence reference")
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
        affected = {}
        for obj in dependencies(conn, old):
            if obj["kind"] in {"snapshot", "forecast"}:
                if _calculation_company(conn, obj["object_id"], obj["kind"]) != item["company"]:
                    continue
            affected[obj["object_id"]] = obj
        lineage_calculations = {}
        if new and old:
            lineage_calculations = _affected_calculations(conn, set(old), item["company"], {
                "correction_id": correction, "company": item["company"],
                "original_evidence_ids": old, "replacement_id": new,
            })
            affected.update(lineage_calculations)
        affected_snapshot_ids = {identifier for identifier, obj in affected.items()
                                 if obj["kind"] in {"snapshot", "forecast"}}
        objects = []
        for _, obj in sorted(affected.items()):
            kind = obj["kind"]
            snapshot_body = None
            recalc = False
            if kind == "snapshot":
                calculation = conn.execute(
                    "SELECT body FROM intelligence_snapshots WHERE id=?", (obj["object_id"],)
                ).fetchone()
                if calculation is None:
                    raise ValueError("affected calculation snapshot is missing")
                try:
                    snapshot_body = json.loads(calculation["body"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("affected calculation snapshot is malformed") from exc
                if fingerprint(snapshot_body) != obj["object_id"]:
                    raise ValueError("affected calculation snapshot identity mismatch")
            if kind in {"snapshot", "forecast"}:
                recalc = bool(new) and _recalculation_eligible(
                    obj["object_id"], kind, snapshot_body.get("kind") if snapshot_body else None,
                    lineage_calculations, affected_snapshot_ids,
                    snapshot_body.get("inputs", {}) if snapshot_body else {},
                )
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
        if len(records) != 1:
            raise ValueError("unknown impact" if not records else "duplicate impact")
        report = records[0]
        self.brain.check_company(report["company"])
        history = [{key: value for key, value in item.items() if key not in {
            "replacement_evidence_id", "output_kind", "scope", "request_sequence", "generation_sequence",
            "input_manifest", "input_manifest_sha256"
        }} for item in bodies(conn, "evidence_impact_review", correction_id)]
        calculation_ids = {obj["object_id"] for obj in report["objects"] if obj.get("lineage_references")}
        transitions = []
        for row in events(conn, "evidence_impact_review") if calculation_ids else ():
            if _foreign_impact_review_event(conn, row, report["company"]):
                continue
            item = _recalculation_review_details(row)
            if (item["action"] == "record_recalculation" and item["object_id"] in calculation_ids
                    and item.get("replacement_output_id") in calculation_ids):
                transitions.append({
                    "original_id": item["object_id"], "replacement_id": item["replacement_output_id"],
                    "correction_id": row["reference"], "request_sequence": item.get("request_sequence"),
                    "receipt_sequence": row["sequence"],
                })
        projection = _latest_active_projection(conn, report)
        return {**report, "review_history": history, "calculation_transitions": transitions,
                "latest_active_versions": projection}

    def impacts(self, actor, correction_id):
        self._scope(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            return self._impact(conn, correction_id)

    def _latest_recalculation_request(self, conn, object_id, company):
        rows = conn.execute(
            "SELECT sequence, reference, details FROM journal WHERE action='evidence_impact_review' ORDER BY sequence DESC"
        )
        for row in rows:
            if _foreign_impact_review_event(conn, row, company):
                continue
            review = _recalculation_review_details(row)
            if review["action"] != "request_recalculation":
                continue
            impact_records = bodies(conn, "evidence_impact", row["reference"])
            if len(impact_records) != 1:
                raise ValueError("recalculation request has missing or ambiguous company-scoped impact")
            details = _recalculation_request_details(row, review)
            if impact_records[0].get("correction_id") != row["reference"]:
                raise ValueError("recalculation request impact identity mismatch")
            if details["object_id"] == object_id:
                return row
        return None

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
            request = None
            if replacement_output_id is not None:
                require_text(replacement_output_id)
                replacement = impact["replacement_id"]
                if not replacement:
                    raise ValueError("existing replacement evidence and recorded request required")
                latest = self._latest_recalculation_request(conn, object_id, self.brain.company)
                if latest is None or latest["reference"] != correction_id:
                    raise ValueError("existing replacement evidence and recorded request required")
                request = _recalculation_request_details(latest)
                manifest = request.get("input_manifest")
                manifest_sha256 = request.get("input_manifest_sha256")
                if not isinstance(manifest, dict) or manifest.get("lineage_version") != 1:
                    raise ValueError("legacy recalculation request is unbound; reissue and calculate after the latest recalculation request")
                if request["replacement_evidence_id"] != replacement:
                    raise ValueError("latest recalculation request does not match the current correction replacement")
                if fingerprint(manifest) != manifest_sha256:
                    raise ValueError("recalculation input manifest integrity check failed")
                require_current(conn, replacement)
                require_objects_current(conn, replacement_output_id)
                table = {"snapshot": "intelligence_snapshots", "forecast": "forecast_versions"}[obj["kind"]]
                rows = [conn.execute(f"SELECT body FROM {table} WHERE id=?", (key,)).fetchone()
                        for key in (object_id, replacement_output_id)]
                if any(row is None for row in rows) or object_id == replacement_output_id:
                    raise ValueError("distinct existing replacement output required")
                prior, newer = [json.loads(row["body"]) for row in rows]
                if fingerprint(prior) != object_id or fingerprint(newer) != replacement_output_id:
                    raise ValueError("recalculation output integrity check failed")
                prior_scope = calculation_scope(prior, obj["kind"])
                newer_scope = calculation_scope(newer, obj["kind"])
                if prior_scope is None or prior_scope != newer_scope:
                    raise ValueError("replacement output must match calculation scope")
                if not _manifest_matches(conn, self.brain.company, request, obj["kind"], newer, correction_id):
                    raise ValueError("replacement output must match exact authorized calculation inputs")
                if not _manifest_dependencies(conn, manifest, replacement_output_id):
                    raise ValueError("new version must use the replacement evidence")
                generated = _recalculation_generation_event(
                    conn, replacement_output_id, latest["sequence"], correction_id, object_id,
                    replacement, manifest_sha256
                )
                if generated is None:
                    raise ValueError("replacement output must be generated after the latest recalculation request")
                if any(item.get("request_sequence") == latest["sequence"]
                       for item in bodies(conn, "evidence_impact_review", correction_id)
                       if item.get("action") == "record_recalculation"):
                    raise ValueError("latest recalculation request already recorded")
            result = {"object_id": object_id, "action": action, "actor": actor,
                      "authorization_reference": authorization_reference, "recorded_at": clock(),
                      "replacement_output_id": replacement_output_id}
            details = dict(result)
            if action == "request_recalculation":
                table = {"snapshot": "intelligence_snapshots", "forecast": "forecast_versions"}[obj["kind"]]
                row = conn.execute(f"SELECT body FROM {table} WHERE id=?", (object_id,)).fetchone()
                if row is None:
                    raise ValueError("original calculation is missing")
                body = json.loads(row["body"])
                if fingerprint(body) != object_id:
                    raise ValueError("original calculation content does not match its identity")
                manifest = _input_manifest(conn, body, obj["kind"], correction_id, object_id, impact)
                details.update(replacement_evidence_id=impact["replacement_id"], output_kind=obj["kind"],
                               input_manifest=manifest, input_manifest_sha256=fingerprint(manifest))
            elif action == "record_recalculation":
                details.update(request_sequence=latest["sequence"], generation_sequence=generated["sequence"],
                               input_manifest_sha256=request["input_manifest_sha256"])
            self.brain.event(conn, actor, "evidence_impact_review", correction_id, details)
            self.brain.event(conn, actor, "evidence_request", request_id, {"digest": digest, "result": result})
            return result
