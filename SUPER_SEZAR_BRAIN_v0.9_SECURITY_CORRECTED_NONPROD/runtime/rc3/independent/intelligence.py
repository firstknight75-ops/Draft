"""Evidence-bound scenario evaluation and operational intelligence snapshots."""
from collections import defaultdict
from decimal import Decimal, localcontext
import json

from .authority import require_authority
from .reconciliation import attest_recalculation, require_objects_current
from .data import NUMBER, decimal_string, fingerprint, stable


def number(value, *, signed=False):
    if signed and type(value) in (int, str) and str(value).startswith("-") and NUMBER.fullmatch(str(value)):
        return -Decimal(decimal_string(str(value)[1:]))
    return Decimal(decimal_string(value))


def snapshot(brain, connection, actor, kind, company, inputs, result):
    body = {"kind": kind, "company": company, "inputs": inputs, "result": result}
    version = fingerprint(body)
    stored = connection.execute("INSERT OR IGNORE INTO intelligence_snapshots VALUES (?,?,?,?)",
                                (version, company, kind, stable(body)))
    if stored.rowcount:
        brain.event(connection, actor, kind, version, {})
        if kind == "performance/v1":
            from .detection import observe
            observe(connection, kind, company, version, actor)
    attest_recalculation(brain, connection, actor, "snapshot", version, body)
    return {"version": version, **body}


def require_current_snapshot(conn, version):
    if conn.execute("SELECT 1 FROM journal WHERE action='decision_snapshot_superseded' AND reference=?",
                    (version,)).fetchone():
        raise ValueError("stale decision snapshot")
    require_objects_current(conn, version)


def require_context_assessment(brain, connection, company, version, decision_label="decision"):
    """Verify a complete, immutable and still-current enterprise context assessment."""
    if version is None:
        if brain.require_enterprise_context:
            raise ValueError("approved deployment policy requires a current enterprise context assessment")
        return None
    if not isinstance(version, str) or not version.strip():
        raise ValueError("context assessment version must be nonblank")
    saved = connection.execute(
        "SELECT company,kind,body FROM intelligence_snapshots WHERE id=?", (version,)
    ).fetchone()
    if (saved is None or saved["company"] != company
            or saved["kind"] != "enterprise_context_completeness/v1"):
        raise ValueError("unknown or out-of-scope enterprise context assessment")
    assessment_body = json.loads(saved["body"])
    if fingerprint(assessment_body) != version:
        raise ValueError("enterprise context assessment integrity failure")
    assessment = assessment_body["result"]
    if assessment.get("decision_eligibility") != "ELIGIBLE_FOR_CONTEXT_USE":
        raise ValueError(f"{decision_label} blocked by incomplete critical enterprise context")
    revisions = assessment.get("context_revisions")
    if not isinstance(revisions, list) or not revisions:
        raise ValueError("enterprise context assessment has no version-bound context")
    for revision in revisions:
        active = connection.execute(
            "SELECT revision,snapshot_id FROM active_enterprise_context "
            "WHERE company=? AND dimension=? AND entity_type=? AND entity_id=?",
            (company, revision["dimension"], revision["entity_type"], revision["entity_id"])
        ).fetchone()
        if (active is None or active["revision"] != revision["revision"]
                or active["snapshot_id"] != revision["snapshot_id"]):
            raise ValueError("enterprise context changed after completeness assessment")
    return {
        "version": version,
        "context_revisions": revisions,
        "coverage_percent": assessment["coverage_percent"],
        "critical_coverage_percent": assessment["critical_coverage_percent"],
    }


def record_snapshot_successor(brain, conn, actor, previous, successor):
    """Persist the replacement atomically with the approved successor."""
    if previous is None or successor["result"]["policy_approval_status"] != "APPROVED":
        return
    version = previous["version"]
    row = conn.execute("SELECT details FROM journal WHERE action='decision_snapshot_superseded' "
                       "AND reference=?", (version,)).fetchone()
    if row:
        if json.loads(row["details"])["replacement"] != successor["version"]:
            raise ValueError("stale decision snapshot cannot be replaced again")
        return
    old, new = previous["inputs"], successor["inputs"]
    changed = sorted(key for key in old.keys() | new.keys()
                     if key != "previous_version" and old.get(key) != new.get(key))
    if changed:
        brain.event(conn, actor, "decision_snapshot_superseded", version, {
            "replacement": successor["version"], "company": successor["company"],
            "kind": successor["kind"], "changed_inputs": changed,
        })


class Intelligence:
    def __init__(self, brain):
        self.brain = brain

    def approve_policy(self, actor, company, kind, definition, approval_reference):
        self.brain.require(actor, "reviewer", "auditor")
        self._scope(actor, company)
        if kind not in {"strategic_alignment", "conflict_resolution", "portfolio_allocation",
                        "portfolio_attention", "multi_period_scheduling"}:
            raise ValueError("unsupported decision policy family")
        if not isinstance(definition, dict) or not definition:
            raise ValueError("policy definition must be a nonempty object")
        if not isinstance(approval_reference, str) or not approval_reference.strip():
            raise ValueError("independent approval reference is required")
        normalized = dict(definition)
        if kind == "strategic_alignment" and isinstance(normalized.get("constraints"), list):
            normalized["constraints"] = sorted(normalized["constraints"],
                                               key=lambda item: item.get("constraint_id", ""))
        if kind == "conflict_resolution" and isinstance(normalized.get("relationships"), list):
            normalized["relationships"] = sorted(normalized["relationships"],
                                                 key=lambda item: item.get("relationship_id", ""))
        if kind == "portfolio_allocation" and isinstance(normalized.get("conflicts"), list):
            normalized["conflicts"] = sorted([sorted(pair) for pair in normalized["conflicts"]])
        body = {"company": company, "kind": kind, "definition": normalized,
                "definition_hash": fingerprint(normalized), "approver": actor,
                "approval_reference": approval_reference}
        version = fingerprint(["decision-policy/v1", body])
        with self.brain.db.transaction() as conn:
            saved = conn.execute("SELECT details FROM journal WHERE action='decision_policy_approved' "
                                 "AND reference=? ORDER BY sequence LIMIT 1", (version,)).fetchone()
            if saved:
                if json.loads(saved["details"]) != body:
                    raise ValueError("approved policy identity integrity failure")
            else:
                self.brain.event(conn, actor, "decision_policy_approved", version, body)
        return {"policy_version": version, **body}

    @staticmethod
    def _policy_approval(connection, actor, company, kind, version, definition):
        if version is None:
            return "UNAPPROVED"
        if not isinstance(version, str) or not version.strip():
            raise ValueError("policy version must be nonblank")
        row = connection.execute("SELECT details FROM journal WHERE action='decision_policy_approved' "
                                 "AND reference=? ORDER BY sequence LIMIT 1", (version,)).fetchone()
        if row is None:
            raise PermissionError("policy version has no recorded approval")
        body = json.loads(row["details"])
        if (fingerprint(["decision-policy/v1", body]) != version
                or body.get("company") != company or body.get("kind") != kind
                or body.get("definition_hash") != fingerprint(definition)
                or body.get("definition") != definition):
            raise PermissionError("approved policy does not match this company, family or definition")
        if body.get("approver") == actor:
            raise PermissionError("policy approver cannot evaluate under their own approval")
        return "APPROVED"

    def _scope(self, actor, company):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        if not isinstance(company, str) or not company.strip() or self.brain.company is None:
            raise PermissionError("a company-bound deployment is required")
        self.brain.check_company(company)

    def _evidence(self, connection, ids, kind=None):
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 10000
                or any(not isinstance(key, str) for key in ids) or len(set(ids)) != len(ids)):
            raise ValueError("distinct evidence identifiers are required")
        records = []
        for key in sorted(ids):
            row = connection.execute("SELECT kind FROM evidence WHERE id=?", (key,)).fetchone()
            if row is None or (kind and row["kind"] != kind):
                raise ValueError("missing evidence or wrong kind")
            record = self.brain.evidence(connection, key, row["kind"])
            self.brain.check_company(record["data"]["company"])
            require_authority(self.brain, connection, record, row["kind"])
            records.append(record)
        return records

    def read(self, actor, version):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        row = self.brain.db.one("SELECT * FROM intelligence_snapshots WHERE id=?", (version,))
        if row is None:
            raise ValueError("unknown snapshot")
        self._scope(actor, row["company"])
        body = json.loads(row["body"])
        if fingerprint(body) != version or body["company"] != row["company"] or body["kind"] != row["kind"]:
            raise ValueError("snapshot integrity check failed")
        return {"version": version, **body}

    def performance(self, actor, company, evidence_ids, dimensions):
        self._scope(actor, company)
        supported = {"product", "site", "channel", "day"}
        if (not isinstance(dimensions, list) or any(dim not in supported for dim in dimensions)
                or len(set(dimensions)) != len(dimensions)):
            raise ValueError("invalid performance dimensions")
        dimensions = sorted(dimensions)
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            records = self._evidence(conn, evidence_ids, "performance")
            groups = defaultdict(list)
            totals = defaultdict(list)
            entities = set()
            for record in records:
                data = record["data"]
                key = tuple(data[field] for field in ("product", "day", "site", "channel", "currency"))
                if key in entities:
                    raise ValueError("duplicate performance observation")
                entities.add(key)
                groups[(data["currency"], *(data[dim] for dim in dimensions))].append(record)
                totals[data["currency"]].append(record)
            result = {"evidence_basis": "accounting decomposition; causal attribution not established",
                      "totals": {unit: self._aggregate(items) for unit, items in sorted(totals.items())},
                      "groups": [{"currency": key[0], "segment": dict(zip(dimensions, key[1:])),
                                  **self._aggregate(items)} for key, items in sorted(groups.items())]}
            result["groups"].sort(key=lambda row: -abs(Decimal(row["profit_variance"])))
            return snapshot(self.brain, conn, actor, "performance/v1", company,
                            {"evidence_ids": sorted(evidence_ids), "dimensions": dimensions}, result)

    @staticmethod
    def _aggregate(items):
        fields = ("units", "planned_units", "revenue", "planned_revenue", "cost", "planned_cost")
        sums = {name: sum(Decimal(row["data"][name]) for row in items) for name in fields}
        revenue_delta = sums["revenue"] - sums["planned_revenue"]
        cost_delta = sums["cost"] - sums["planned_cost"]
        profit_delta = revenue_delta - cost_delta
        return {**{name: str(value) for name, value in sums.items()},
                "profit": str(sums["revenue"] - sums["cost"]), "revenue_variance": str(revenue_delta),
                "cost_variance": str(cost_delta), "profit_variance": str(profit_delta),
                "revenue_bridge": Intelligence._revenue_bridge(items, revenue_delta),
                "signal": "RISK" if profit_delta < 0 else ("OPPORTUNITY" if profit_delta > 0 else "ON_PLAN"),
                "evidence_ids": [item["id"] for item in items]}

    @staticmethod
    def _revenue_bridge(items, variance):
        # Compute effects per homogeneous source row before aggregation.
        volume = price = interaction = unavailable = Decimal(0)
        missing = []
        for item in items:
            row = item["data"]
            actual_q, planned_q, actual_r, planned_r = (Decimal(row[f]) for f in
                                                       ("units", "planned_units", "revenue", "planned_revenue"))
            if not actual_q or not planned_q:
                unavailable += actual_r - planned_r
                missing.append(item["id"])
                continue
            planned_p = planned_r / planned_q
            change_p = actual_r / actual_q - planned_p
            change_q = actual_q - planned_q
            volume += change_q * planned_p
            price += planned_q * change_p
            interaction += change_q * change_p
        rounded_effects = {label: str(value.quantize(Decimal("0.000000000001"))) for label, value in
                           [("volume", volume), ("price", price), ("interaction", interaction)]}
        rounding = variance - unavailable - sum(map(Decimal, rounded_effects.values()))
        return {**rounded_effects, "unallocated_zero_volume": str(unavailable),
                "rounding": str(rounding), "unallocated_evidence_ids": missing}

    def explain(self, actor, version):
        saved = self.read(actor, version)
        if saved["kind"] != "strategic_scenario/v1":
            raise ValueError("scenario explanation requires a strategic evaluation")
        result, inputs = saved["result"], saved["inputs"]
        ranking = result["ranking"]
        rankings_by_horizon = result.get("ranking_by_horizon") or {
            result.get("horizon_order", [""])[0]: ranking
        }
        ranks = {
            horizon: {name: index + 1 for index, name in enumerate(names)}
            for horizon, names in rankings_by_horizon.items()
        }
        horizon_order = result.get("horizon_order") or list(rankings_by_horizon)
        single_horizon = len(horizon_order) == 1
        preferred = ranking[0] if single_horizon and ranking else None
        recommendations = {horizon: names[0] if names else None
                           for horizon, names in rankings_by_horizon.items()}
        return {"version": version, "status": result["status"], "recommendation": preferred,
                "recommendations_by_horizon": recommendations,
                "cross_horizon_rankings_diverge": result.get("cross_horizon_rankings_diverge", False),
                "cross_horizon_precedence_policy": ("NOT_APPLICABLE_SINGLE_HORIZON" if single_horizon
                                                    else "NONE_APPROVED"),
                "cross_horizon_precedence_explanation": (
                    "A single planning horizon is evaluated; its ranking is the legacy generic ranking."
                    if single_horizon else
                    "Planning horizons are ranked independently. No approved cross-horizon precedence policy exists; "
                    "therefore no generic recommendation or rank is exposed."
                ),
                "approval_required": True, "impact_basis": result["impact_basis"],
                "strategy_version": inputs["strategy_version"],
                "policy_version": inputs.get("policy_version"),
                "policy_approval_status": result.get("policy_approval_status", "UNAPPROVED"),
                "recommendation_eligible": result.get("recommendation_eligible", False),
                "context_version": inputs.get("context_version"),
                "context_assessment_version": result.get("context_assessment_version"),
                "context_eligibility": result.get("context_eligibility", "NOT_SUPPLIED"),
                "constraints": inputs.get("constraints", []),
                "priority_order": result["priority_order"],
                "alternatives": [{**item,
                                  "rank": (ranks.get(horizon_order[0], {}).get(item["alternative"])
                                           if single_horizon else None),
                                  "ranks_by_horizon": {h: rank.get(item["alternative"])
                                                       for h, rank in ranks.items()},
                                  "assumptions": inputs["alternatives"][item["alternative"]]["assumptions"],
                                  "evidence_ids": inputs["alternatives"][item["alternative"]]["evidence_ids"]}
                                 for item in result["alternatives"]]}

    def evaluate(self, actor, company, strategy, alternatives, constraints=None,
                 policy_version=None, context_version=None, context_assessment_version=None):
        self._scope(actor, company)
        if not isinstance(strategy, dict) or not strategy:
            raise ValueError("strategy objectives required")
        if not isinstance(alternatives, dict) or not 2 <= len(alternatives) <= 100:
            raise ValueError("at least two named alternatives required")
        if constraints is None:
            constraints = []
        if not isinstance(constraints, list) or len(constraints) > 500:
            raise ValueError("constraints must be a bounded list")
        if policy_version is not None and (not isinstance(policy_version, str) or not policy_version.strip()):
            raise ValueError("policy version must be nonblank")
        if context_version is not None and (not isinstance(context_version, str) or not context_version.strip()):
            raise ValueError("context version must be nonblank")
        if context_assessment_version is not None and (not isinstance(context_assessment_version, str) or not context_assessment_version.strip()):
            raise ValueError("context assessment version must be nonblank")
        if self.brain.require_enterprise_context and context_assessment_version is None:
            raise ValueError("approved deployment policy requires a current enterprise context assessment")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            context_assessment = require_context_assessment(
                self.brain, conn, company, context_assessment_version, "decision"
            )
            objectives = {}
            weights = defaultdict(Decimal)
            horizons = set()
            for key, row in sorted(strategy.items()):
                required_fields = {
                    "unit", "horizon", "direction", "reference", "scale", "weight",
                    "priority", "minimum", "maximum"
                }
                optional_fields = {"scope", "department", "parent_objective", "alignment"}
                if (not isinstance(row, dict) or not required_fields.issubset(row)
                        or row.keys() - required_fields - optional_fields
                        or row["direction"] not in ("maximize", "minimize")):
                    raise ValueError("invalid objective contract")
                if any(not isinstance(row[field], str) or not row[field].strip() for field in ("unit", "horizon")):
                    raise ValueError("unit and horizon required")
                if type(row["priority"]) is not int or not 0 <= row["priority"] <= 100:
                    raise ValueError("invalid objective priority")
                reference, scale, weight = (number(row[field], signed=field == "reference")
                                            for field in ("reference", "scale", "weight"))
                minimum, maximum = (number(row[field], signed=True) if row[field] is not None else None
                                    for field in ("minimum", "maximum"))
                if scale <= 0 or weight < 0 or (minimum is not None and maximum is not None and minimum > maximum):
                    raise ValueError("invalid objective scale, weight or bounds")
                horizon = row["horizon"]
                horizons.add(horizon)
                scope = row.get("scope", "ENTERPRISE")
                alignment = row.get("alignment", "ALIGNS")
                department = row.get("department")
                parent_objective = row.get("parent_objective")
                if scope not in ("ENTERPRISE", "DEPARTMENT") or alignment not in ("ALIGNS", "COMPETES"):
                    raise ValueError("invalid objective scope or alignment")
                if scope == "DEPARTMENT":
                    if (not isinstance(department, str) or not department.strip()
                            or not isinstance(parent_objective, str) or not parent_objective.strip()):
                        raise ValueError("department objectives require a department and enterprise parent")
                elif department is not None or parent_objective is not None:
                    raise ValueError("enterprise objectives cannot name a department parent")
                if alignment == "COMPETES" and parent_objective is None:
                    raise ValueError("competing objectives require an explicit parent objective")
                objectives[key] = (reference, scale, weight, minimum, maximum, horizon)
                weights[(horizon, row["priority"])] += weight
            for key, row in strategy.items():
                parent = row.get("parent_objective")
                if parent is not None and (parent not in strategy or parent == key
                        or strategy[parent].get("scope", "ENTERPRISE") != "ENTERPRISE"):
                    raise ValueError("department objective parent must be a distinct enterprise objective")
            if any(total != 1 for total in weights.values()):
                raise ValueError("weights in each horizon and priority group must sum to one")
            normalized_constraints = []
            constraint_ids = set()
            for constraint in constraints:
                if (not isinstance(constraint, dict) or constraint.keys() != {
                        "constraint_id", "objective_id", "operator", "bound", "unit", "horizon",
                        "source", "mandatory"}):
                    raise ValueError("invalid strategic constraint contract")
                cid, objective_id = constraint["constraint_id"], constraint["objective_id"]
                if (not isinstance(cid, str) or not cid.strip() or cid in constraint_ids
                        or objective_id not in objectives
                        or constraint["operator"] not in ("<=", ">=", "==")
                        or not isinstance(constraint["unit"], str) or not constraint["unit"].strip()
                        or not isinstance(constraint["horizon"], str) or not constraint["horizon"].strip()
                        or not isinstance(constraint["source"], str) or not constraint["source"].strip()
                        or type(constraint["mandatory"]) is not bool):
                    raise ValueError("invalid strategic constraint identity or policy")
                objective = strategy[objective_id]
                if constraint["unit"] != objective["unit"] or constraint["horizon"] != objective["horizon"]:
                    raise ValueError("constraint unit and horizon must match its objective")
                bound = number(constraint["bound"], signed=True)
                normalized_constraints.append({**constraint, "bound": str(bound)})
                constraint_ids.add(cid)
            normalized_constraints.sort(key=lambda item: item["constraint_id"])
            policy_definition = {"strategy": strategy, "constraints": normalized_constraints}
            policy_approval_status = self._policy_approval(
                conn, actor, company, "strategic_alignment", policy_version, policy_definition)
            active_policy_version = policy_version or fingerprint([
                "unapproved-strategic-policy/v1", company, policy_definition])
            horizon_order = sorted(horizons)
            priorities_by_horizon = {
                horizon: sorted(priority for (group_horizon, priority) in weights if group_horizon == horizon)
                for horizon in horizon_order
            }
            evaluated = []
            for name, row in sorted(alternatives.items()):
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("alternative identifiers must be nonblank strings")
                if not isinstance(row, dict) or row.keys() != {"effects", "evidence_ids", "assumptions"}:
                    raise ValueError("invalid alternative contract")
                if not isinstance(row["effects"], dict) or row["effects"].keys() - strategy.keys():
                    raise ValueError("invalid objective impact references")
                if not isinstance(row["assumptions"], list) or not row["assumptions"] or any(
                    not isinstance(item, str) or not item.strip() for item in row["assumptions"]
                ):
                    raise ValueError("explicit assumptions required")
                self._evidence(conn, row["evidence_ids"])
                scores = {h: dict.fromkeys(priorities_by_horizon[h], Decimal(0)) for h in horizon_order}
                missing_by_horizon = {h: [] for h in horizon_order}
                violations_by_horizon = {h: [] for h in horizon_order}
                contributions = {}
                constraint_checks = []
                constraint_missing = {h: [] for h in horizon_order}
                constraint_violations = {h: [] for h in horizon_order}
                for constraint in normalized_constraints:
                    value = row["effects"].get(constraint["objective_id"])
                    if value is None:
                        check = {**constraint, "actual": None, "status": "UNKNOWN"}
                        if constraint["mandatory"]:
                            constraint_missing[constraint["horizon"]].append(constraint["constraint_id"])
                    else:
                        actual = number(value, signed=True)
                        bound = Decimal(constraint["bound"])
                        passed = (actual <= bound if constraint["operator"] == "<=" else
                                  actual >= bound if constraint["operator"] == ">=" else actual == bound)
                        check = {**constraint, "actual": str(actual),
                                 "status": "PASS" if passed else "VIOLATED"}
                        if not passed and constraint["mandatory"]:
                            constraint_violations[constraint["horizon"]].append(constraint["constraint_id"])
                    constraint_checks.append(check)
                for key, (reference, scale, weight, minimum, maximum, horizon) in objectives.items():
                    value = row["effects"].get(key)
                    if value is None:
                        missing_by_horizon[horizon].append(key)
                        continue
                    value = number(value, signed=True)
                    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
                        violations_by_horizon[horizon].append(key)
                    objective = strategy[key]
                    raw_impact = value - reference
                    direction = Decimal(1) if objective["direction"] == "maximize" else Decimal(-1)
                    impact = raw_impact * direction / scale
                    weighted = impact * weight
                    scores[horizon][objective["priority"]] += weighted
                    contributions[key] = {"raw_value": str(value), "reference": str(reference),
                                          "raw_impact": str(raw_impact), "impact": str(impact),
                                          "weighted": str(weighted), "unit": objective["unit"],
                                          "horizon": horizon, "priority": objective["priority"],
                                          "direction": objective["direction"],
                                          "scope": objective.get("scope", "ENTERPRISE"),
                                          "department": objective.get("department"),
                                          "parent_objective": objective.get("parent_objective"),
                                          "alignment": objective.get("alignment", "ALIGNS")}
                horizon_results = {}
                for horizon in horizon_order:
                    missing = sorted([*missing_by_horizon[horizon], *constraint_missing[horizon]])
                    violations = sorted([*violations_by_horizon[horizon], *constraint_violations[horizon]])
                    horizon_results[horizon] = {
                        "scores": [str(scores[horizon][p]) for p in priorities_by_horizon[horizon]],
                        "priority_order": priorities_by_horizon[horizon],
                        "missing": missing, "violations": violations,
                        "constraint_checks": [item for item in constraint_checks if item["horizon"] == horizon],
                        "status": "INFEASIBLE" if violations else ("INSUFFICIENT" if missing else "FEASIBLE")
                    }
                missing_all = sorted([*(key for values in missing_by_horizon.values() for key in values),
                                       *(key for values in constraint_missing.values() for key in values)])
                violations_all = sorted([*(key for values in violations_by_horizon.values() for key in values),
                                         *(key for values in constraint_violations.values() for key in values)])
                legacy_scores = (horizon_results[horizon_order[0]]["scores"] if len(horizon_order) == 1 else None)
                evaluated.append({"alternative": name, "missing": missing_all, "violations": violations_all,
                                  "constraint_checks": constraint_checks,
                                  "contributions": contributions, "scores": legacy_scores,
                                  "scores_by_horizon": {h: horizon_results[h]["scores"] for h in horizon_order},
                                  "horizons": horizon_results,
                                  "status": "INFEASIBLE" if violations_all else
                                            ("INSUFFICIENT" if missing_all else "FEASIBLE")})
            ranking_by_horizon = {}
            for horizon in horizon_order:
                feasible = [item for item in evaluated if item["horizons"][horizon]["status"] == "FEASIBLE"]
                ranking_by_horizon[horizon] = [
                    item["alternative"] for item in sorted(
                        feasible,
                        key=lambda item: (
                            tuple(-Decimal(x) for x in item["horizons"][horizon]["scores"]),
                            item["alternative"]
                        )
                    )
                ]
            single_horizon = len(horizon_order) == 1
            ranking = ranking_by_horizon[horizon_order[0]] if single_horizon else []
            ranking_signatures = {tuple(names) for names in ranking_by_horizon.values()}
            diverge = len(horizon_order) > 1 and len(ranking_signatures) > 1
            any_ranked = any(ranking_by_horizon.values())
            status = ("REVIEW_REQUIRED" if ranking else "INSUFFICIENT_OR_INFEASIBLE") if single_horizon else (
                "REVIEW_REQUIRED_BY_HORIZON" if any_ranked else "INSUFFICIENT_OR_INFEASIBLE"
            )
            priority_order = priorities_by_horizon[horizon_order[0]] if single_horizon else priorities_by_horizon
            return snapshot(self.brain, conn, actor, "strategic_scenario/v1", company,
                            {"strategy": strategy, "strategy_version": fingerprint(strategy),
                             "policy_version": active_policy_version, "context_version": context_version,
                             "context_assessment": context_assessment,
                             "constraints": normalized_constraints, "alternatives": alternatives},
                            {"alternatives": evaluated, "priority_order": priority_order,
                             "policy_approval_status": policy_approval_status,
                             "recommendation_eligible": (policy_approval_status == "APPROVED"
                                                         and single_horizon and bool(ranking)),
                             "recommendation_eligible_by_horizon": {
                                 horizon: policy_approval_status == "APPROVED" and bool(ranking_by_horizon[horizon])
                                 for horizon in horizon_order
                             },
                             "objective_relationships": [
                                 {"objective_id": key, "scope": row.get("scope", "ENTERPRISE"),
                                  "department": row.get("department"),
                                  "parent_objective": row.get("parent_objective"),
                                  "alignment": row.get("alignment", "ALIGNS")}
                                 for key, row in sorted(strategy.items())
                             ],
                             "horizon_order": horizon_order, "ranking": ranking,
                             "ranking_by_horizon": ranking_by_horizon,
                             "cross_horizon_rankings_diverge": diverge,
                             "status": status,
                             "impact_basis": "supplied scenario estimates with linked evidence; horizons ranked independently",
                             "context_eligibility": "VERIFIED" if context_assessment else "NOT_SUPPLIED",
                             "context_assessment_version": context_assessment_version})
