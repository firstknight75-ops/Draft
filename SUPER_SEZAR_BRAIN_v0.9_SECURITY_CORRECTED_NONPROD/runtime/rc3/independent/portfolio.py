"""Bounded, exact portfolio selection over one declared resource horizon."""
import json
from decimal import Decimal, localcontext
from graphlib import CycleError, TopologicalSorter

from .data import fingerprint
from .value_time import value_time_contract, require_row_value_contract
from .intelligence import (Intelligence, number, require_context_assessment,
                           require_current_snapshot, snapshot)


class Portfolio(Intelligence):
    def evaluate(self, actor, company, horizon, unit, capacity, decisions, conflicts,
                 conflict_snapshot_id=None, policy_version=None,
                 attention_policy_version="declared-attention/v1", context_version=None,
                 context_assessment_version=None, strategy_snapshot_id=None, period_start=None,
                period_end=None, effective_at=None, value_basis="NET_INCREMENTAL_VALUE"):
        self._scope(actor, company)
        value_contract = value_time_contract(period_start, period_end, effective_at, unit, value_basis)
        if any(not isinstance(value, str) or not value.strip() for value in (horizon, unit)):
            raise ValueError("horizon and common value unit are required")
        if not isinstance(capacity, dict) or not capacity or not isinstance(decisions, dict) or not 1 <= len(decisions) <= 16:
            raise ValueError("expected resource capacity and 1 to 16 decisions")
        if not isinstance(conflicts, list):
            raise ValueError("expected a list of mutually exclusive pairs")
        if ((policy_version is not None and
             (not isinstance(policy_version, str) or not policy_version.strip()))
                or not isinstance(attention_policy_version, str) or not attention_policy_version.strip()):
            raise ValueError("portfolio policy versions must be nonblank")
        if context_version is not None and (not isinstance(context_version, str) or not context_version.strip()):
            raise ValueError("portfolio context version must be nonblank")
        if context_assessment_version is not None and (not isinstance(context_assessment_version, str) or not context_assessment_version.strip()):
            raise ValueError("portfolio context assessment version must be nonblank")
        if strategy_snapshot_id is not None and (
                not isinstance(strategy_snapshot_id, str) or not strategy_snapshot_id.strip()):
            raise ValueError("strategic scenario snapshot identifier must be nonblank")
        if self.brain.require_enterprise_context and context_assessment_version is None:
            raise ValueError("approved deployment policy requires a current enterprise context assessment")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            context_assessment = require_context_assessment(
                self.brain, conn, company, context_assessment_version, "portfolio"
            )
            strategy_bundle = None
            strategy_objectives = {}
            if strategy_snapshot_id is not None:
                require_current_snapshot(conn, strategy_snapshot_id)
                strategy_bundle = self.read(actor, strategy_snapshot_id)
                if strategy_bundle["kind"] != "strategic_scenario/v1" or strategy_bundle["company"] != company:
                    raise ValueError("portfolio strategy source must be a strategic scenario for this company")
                strategy_result = strategy_bundle["result"]
                horizon_eligibility = strategy_result.get("recommendation_eligible_by_horizon")
                horizon_eligible = (horizon_eligibility.get(horizon)
                                    if isinstance(horizon_eligibility, dict) else None)
                if horizon_eligible is not True:
                    raise PermissionError("portfolio requires an approved strategic scenario for the same horizon")
                if strategy_result.get("policy_approval_status") != "APPROVED":
                    raise PermissionError("portfolio cannot consume an unapproved strategic scenario")
                strategy_definition = strategy_bundle["inputs"].get("strategy")
                relationships = strategy_result.get("objective_relationships")
                if not isinstance(strategy_definition, dict) or not isinstance(relationships, list):
                    raise ValueError("strategic scenario lacks objective provenance")
                strategy_objectives = {item.get("objective_id"): item for item in relationships
                                        if isinstance(item, dict) and isinstance(item.get("objective_id"), str)}
                if len(strategy_objectives) != len(relationships) or set(strategy_objectives) != set(strategy_definition):
                    raise ValueError("strategic scenario objective provenance is inconsistent")
            graph, values, attention, demand, attention_factors = {}, {}, {}, {}, {}
            strategic_priorities, strategic_alignment = {}, {}
            strategic_objective_traceability = {}
            limits = {key: number(value) for key, value in capacity.items()}
            if (any(not isinstance(key, str) or not key.strip() or len(key) > 128 for key in limits)
                    or any(value < 0 for value in limits.values())):
                raise ValueError("resource identifiers must be bounded and capacities nonnegative")
            base_fields = {"value", "attention", "resources", "requires", "evidence_ids"}
            optional_fields = {"attention_factors", "strategic_priority", "strategic_alignment",
                               "objective_ids", "department", "value_unit", "value_basis", "value_period"}
            factor_fields = {"impact", "expected_loss", "risk", "urgency", "dependency_impact", "confidence"}
            if any(not isinstance(key, str) or not key.strip() or len(key) > 128 for key in decisions):
                raise ValueError("decision identifiers must be bounded, nonblank strings")
            for key, row in sorted(decisions.items()):
                if (not isinstance(row, dict) or not base_fields.issubset(row)
                        or row.keys() - base_fields - optional_fields
                        or not isinstance(row["resources"], dict)
                        or row["resources"].keys() - limits.keys()):
                    raise ValueError("invalid portfolio decision")
                if (not isinstance(row["requires"], list)
                        or any(not isinstance(dep, str) or dep not in decisions or dep == key
                               for dep in row["requires"])
                        or len(row["requires"]) != len(set(row["requires"]))):
                    raise ValueError("prerequisites must be unique, existing decisions and cannot be self-references")
                require_row_value_contract(row, value_contract, horizon)
                self._evidence(conn, row["evidence_ids"])
                graph[key] = set(row["requires"])
                values[key] = number(row["value"], signed=True)
                attention[key] = number(row["attention"])
                demand[key] = {r: number(row["resources"].get(r, 0)) for r in limits}
                if any(value < 0 for value in demand[key].values()):
                    raise ValueError("resource demand cannot be negative")
                if strategy_bundle is not None:
                    if "strategic_priority" in row or "strategic_alignment" in row:
                        raise ValueError("strategy-linked portfolio scores must come from the approved scenario")
                    objective_ids = row.get("objective_ids")
                    if (not isinstance(objective_ids, list) or not objective_ids
                            or any(not isinstance(item, str) or item not in strategy_definition
                                   for item in objective_ids)
                            or len(objective_ids) != len(set(objective_ids))):
                        raise ValueError("each strategy-linked decision requires unique known objective identifiers")
                    objective_rows = [strategy_definition[item] for item in objective_ids]
                    if any(item.get("horizon") != horizon for item in objective_rows):
                        raise ValueError("decision objectives must match the portfolio horizon")
                    if row.get("department") is not None and (
                            not isinstance(row["department"], str) or not row["department"].strip()):
                        raise ValueError("decision department must be a nonblank identifier")
                    department_objectives = {
                        item.get("department") for item in objective_rows
                        if item.get("scope", "ENTERPRISE") == "DEPARTMENT"
                    }
                    if department_objectives and (
                            len(department_objectives) != 1
                            or row.get("department") not in department_objectives):
                        raise ValueError("decision department must match its linked department objectives")
                    total_weight = sum((number(item["weight"]) for item in objective_rows), Decimal(0))
                    if total_weight <= 0:
                        raise ValueError("linked strategic objectives must have positive combined weight")
                    strategic_priorities[key] = sum(
                        (Decimal(item["priority"]) * number(item["weight"]) for item in objective_rows),
                        Decimal(0)) / total_weight
                    strategic_alignment[key] = sum(
                        (number(item["weight"]) for item in objective_rows
                         if item.get("alignment", "ALIGNS") == "ALIGNS"), Decimal(0)) / total_weight
                    strategic_objective_traceability[key] = {
                        "objective_ids": sorted(objective_ids),
                        "department": row.get("department"),
                        "objectives": [{
                            "objective_id": item, "priority": strategy_definition[item]["priority"],
                            "weight": strategy_definition[item]["weight"],
                            "alignment": strategy_objectives[item].get("alignment", "ALIGNS"),
                            "scope": strategy_objectives[item].get("scope", "ENTERPRISE"),
                            "parent_objective": strategy_objectives[item].get("parent_objective")
                        } for item in sorted(objective_ids)]
                    }
                else:
                    if "objective_ids" in row or "department" in row:
                        raise ValueError("objective links require an approved strategic scenario snapshot")
                    if "strategic_priority" in row:
                        strategic_priorities[key] = number(row["strategic_priority"])
                        if strategic_priorities[key] < 0 or strategic_priorities[key] > 100:
                            raise ValueError("strategic priority must be between zero and one hundred")
                    if "strategic_alignment" in row:
                        strategic_alignment[key] = number(row["strategic_alignment"])
                        if strategic_alignment[key] < 0 or strategic_alignment[key] > 1:
                            raise ValueError("strategic alignment must be normalized from zero to one")
                factors = row.get("attention_factors")
                if factors is not None:
                    if not isinstance(factors, dict) or factors.keys() != factor_fields:
                        raise ValueError("attention factors must define impact, expected loss, risk, urgency, dependency impact and confidence")
                    parsed_factors = {name: number(value) for name, value in factors.items()}
                    if any(value < 0 or value > 1 for value in parsed_factors.values()):
                        raise ValueError("attention factors must use normalized values from zero to one")
                    attention_factors[key] = parsed_factors
            if attention_factors and len(attention_factors) != len(decisions):
                raise ValueError("attention factor completeness must be consistent across the portfolio")
            if strategic_priorities and len(strategic_priorities) != len(decisions):
                raise ValueError("strategic priority must be supplied for every decision or none")
            if strategic_alignment and len(strategic_alignment) != len(decisions):
                raise ValueError("strategic alignment must be supplied for every decision or none")
            factor_order = ("impact", "expected_loss", "risk", "urgency",
                            "dependency_impact", "confidence")
            if attention_factors and attention_policy_version != "lexicographic-impact-loss-risk-urgency-dependency-confidence/v1":
                raise ValueError("attention factors require the declared lexicographic attention policy")
            if not attention_factors and attention_policy_version != "declared-attention/v1":
                raise ValueError("scalar attention requires the declared scalar attention policy")
            exclusions = set()
            hard_blocked = {}
            soft_tradeoffs = []
            issue_impacts = []
            resource_relationships = []
            unresolved_conflicts = []
            conflict_bundle = None
            if conflict_snapshot_id is not None:
                require_current_snapshot(conn, conflict_snapshot_id)
                conflict_bundle = self.read(actor, conflict_snapshot_id)
                if (conflict_bundle["kind"] != "conflict_diagnostics/v1"
                        or conflict_bundle["company"] != company):
                    raise ValueError("conflict snapshot must belong to this company")
                conflict_result = conflict_bundle["result"]
                soft_tradeoffs = conflict_result.get("soft_tradeoffs", [])
                issue_impacts = conflict_result.get("issue_impacts", [])
                resource_relationships = conflict_result.get("resource_relationships", [])
                unresolved_conflicts = conflict_result.get("unresolved", [])
                if conflict_bundle["inputs"].get("context_version") != context_version:
                    raise ValueError("portfolio and conflict snapshots must use the same context revision")
                if conflict_bundle["inputs"].get("horizon") != horizon:
                    raise ValueError("portfolio and conflict snapshots must use the same decision horizon")
                if conflict_bundle["inputs"].get("value_time_contract") != value_contract:
                    raise ValueError("portfolio and conflict snapshots must use identical UTC period and value semantics")
                if conflict_bundle["inputs"].get("strategy_snapshot_id") != strategy_snapshot_id:
                    raise ValueError("portfolio, conflict and strategic scenario snapshots must share one strategy source")
                if conflict_result.get("policy_approval_status") != "APPROVED":
                    raise PermissionError("portfolio cannot consume unapproved conflict policy output")
                conflict_capacity = conflict_bundle["inputs"].get("capacity")
                conflict_issues = conflict_bundle["inputs"].get("issues")
                if (not isinstance(conflict_capacity, dict)
                        or set(conflict_capacity) != set(limits)
                        or any(number(conflict_capacity[key]) != limits[key] for key in limits)):
                    raise ValueError("portfolio and conflict snapshots must declare identical resource capacities")
                if not isinstance(conflict_issues, dict) or set(conflict_issues) != set(decisions):
                    raise ValueError("portfolio and conflict snapshots must cover the identical decision set")
                for decision_id, decision_row in decisions.items():
                    conflict_row = conflict_issues[decision_id]
                    if (not isinstance(conflict_row, dict)
                            or (value_contract is not None and any(conflict_row.get(field) != decisions[decision_id].get(field) for field in ("value_unit", "value_basis", "value_period")))
                            or number(conflict_row["value"], signed=True) != values[decision_id]
                            or any(number(conflict_row["resources"].get(resource, 0)) != demand[decision_id][resource]
                                   for resource in limits)):
                        raise ValueError("portfolio decision value or resource demand differs from conflict diagnostics")
                    if strategy_bundle is not None and set(conflict_row["objectives"]) != set(decision_row["objective_ids"]):
                        raise ValueError("portfolio and conflict snapshots use different strategic objective links")
                for resource, recorded in conflict_result["resource_totals"].items():
                    if resource in limits and limits[resource] != number(recorded["capacity"]):
                        raise ValueError("portfolio and conflict snapshots use different resource capacities")
                for issue_id, reasons in conflict_result["blocked_issues"].items():
                    hard_reasons = [reason for reason in reasons
                                    if reason.get("type") in ("POLICY_CONFLICT", "DEPENDENCY_CYCLE")]
                    if hard_reasons and issue_id in graph:
                        hard_blocked[issue_id] = hard_reasons
                for relation in conflict_bundle["inputs"]["relationships"]:
                    left, right = relation["left"], relation["right"]
                    if relation["type"] == "PREREQUISITE" and left in graph:
                        if right in graph:
                            graph[left].add(right)
                        else:
                            hard_blocked.setdefault(left, []).append({
                                "type": "MISSING_PREREQUISITE", "dependency_id": right,
                                "relationship_id": relation["relationship_id"]})
                    if relation["type"] == "POLICY_CONFLICT" and relation["classification"] == "HARD":
                        if left in graph and right in graph:
                            exclusions.add(tuple(sorted((left, right))))
                        else:
                            for present in (left, right):
                                if present in graph:
                                    hard_blocked.setdefault(present, []).append({
                                        "type": "UNRESOLVED_POLICY_CONFLICT",
                                        "relationship_id": relation["relationship_id"]})
            supplied_conflicts = set()
            for pair in conflicts:
                if (not isinstance(pair, list) or len(pair) != 2
                        or any(not isinstance(key, str) or key not in decisions for key in pair)
                        or pair[0] == pair[1]):
                    raise ValueError("invalid conflict pair")
                normalized_pair = tuple(sorted(pair))
                if normalized_pair in supplied_conflicts:
                    raise ValueError("duplicate conflict pair")
                supplied_conflicts.add(normalized_pair)
                exclusions.add(normalized_pair)
            if attention_factors:
                attention_order = sorted(graph, key=lambda key: (
                    *(-attention_factors[key][name] for name in factor_order), key))
                attention_basis = "lexicographic:" + ",".join(factor_order)
            else:
                attention_order = sorted(graph, key=lambda key: (-attention[key], key))
                attention_basis = "declared_scalar_attention"
            strategic_priority_order = (sorted(graph, key=lambda key: (-strategic_priorities[key], key))
                                         if strategic_priorities else [])
            strategic_alignment_order = (sorted(graph, key=lambda key: (
                -strategic_alignment[key], key)) if strategic_alignment else [])
            policy_definition = {"horizon": horizon, "unit": unit, "capacity": capacity,
                                 "decisions": decisions, "conflicts": sorted(map(list, exclusions)),
                                 "conflict_snapshot_id": conflict_snapshot_id,
                                 "strategy_snapshot_id": strategy_snapshot_id,
                                 "attention_policy_version": attention_policy_version,
                                 "context_version": context_version}
            if value_contract is not None:
                policy_definition["value_time_contract"] = value_contract
            policy_approval_status = self._policy_approval(
                conn, actor, company, "portfolio_allocation", policy_version, policy_definition)
            active_policy_version = policy_version or fingerprint([
                "unapproved-portfolio-policy/v1", company, policy_definition])
            inputs = {"horizon": horizon, "unit": unit, "value_time_contract": value_contract, "capacity": capacity,
                      "decisions": decisions, "conflicts": sorted(map(list, exclusions)),
                      "conflict_snapshot_id": conflict_snapshot_id,
                      "strategy_snapshot_id": strategy_snapshot_id,
                      "strategic_objective_traceability": strategic_objective_traceability,
                      "hard_blocked": hard_blocked,
                      "policy": active_policy_version, "attention_policy_version": attention_policy_version,
                      "policy_approval_status": policy_approval_status,
                      "context_version": context_version,
                      "context_assessment": context_assessment}
            try:
                order = tuple(TopologicalSorter({k: sorted(v) for k, v in graph.items()}).static_order())
            except CycleError as exc:
                cycle = list(exc.args[1])
                if cycle and cycle[0] != cycle[-1]:
                    cycle.append(cycle[0])
                readiness = {key: {"status": "BLOCKED", "reason": "DEPENDENCY_CYCLE",
                                   "cycle": cycle} for key in sorted(graph)}
                return snapshot(self.brain, conn, actor, "portfolio/v1", company, inputs,
                                {"status": "BLOCKED_DEPENDENCY_CYCLE", "cycle": cycle,
                                 "priority_of_attention": attention_order,
                                 "attention_order": attention_order,
                                 "strategic_priority_order": strategic_priority_order,
                                 "strategic_priority_complete": bool(strategic_priorities),
                                 "strategic_alignment_order": strategic_alignment_order,
                                 "strategic_alignment_complete": bool(strategic_alignment),
                                 "strategic_alignment_scores": {key: str(value) if value else "0" for key, value in strategic_alignment.items()},
                                 "strategy_snapshot_id": strategy_snapshot_id,
                                 "strategic_objective_traceability": strategic_objective_traceability,
                                 "execution_readiness": readiness,
                                 "feasible_portfolio_allocation": None,
                                 "context_eligibility": "VERIFIED" if context_assessment else "NOT_SUPPLIED",
                                 "context_assessment_version": context_assessment_version})
            keys = sorted(decisions)
            best = (Decimal(0), ())
            with_decision = dict.fromkeys(keys)
            without_decision = dict.fromkeys(keys)
            for mask in range(1 << len(keys)):
                selected = tuple(key for index, key in enumerate(keys) if mask & (1 << index))
                chosen = set(selected)
                if (chosen & set(hard_blocked)
                        or any(graph[key] - chosen for key in chosen)
                        or any(a in chosen and b in chosen for a, b in exclusions)
                        or any(sum(demand[key][r] for key in selected) > maximum for r, maximum in limits.items())):
                    continue
                score = sum((values[key] for key in selected), Decimal(0))
                option = (score, selected)
                if self._better(option, best):
                    best = option
                for key in keys:
                    choices = with_decision if key in chosen else without_decision
                    if self._better(option, choices[key]):
                        choices[key] = option
            opportunities = {}
            for key in keys:
                yes, no = with_decision[key], without_decision[key]
                yes_set = set(yes[1]) if yes else set()
                no_set = set(no[1]) if no else set()
                opportunities[key] = {
                    "with": self._bundle(yes), "without": self._bundle(no),
                    "opportunity_cost": str(max(Decimal(0), no[0] - yes[0])) if yes and no else None,
                    "net_value_of_inclusion": str(yes[0] - no[0]) if yes and no else None,
                    "displaced_decisions": sorted(no_set - yes_set),
                    "additional_decisions": sorted(yes_set - no_set),
                    "reason": None if yes else "NO_FEASIBLE_ALLOCATION_WITH_DECISION"}
            selected = set(best[1])
            conflict_resolution = []
            remaining_unresolved = []
            for item in unresolved_conflicts:
                kind = item.get("type")
                status = "UNRESOLVED"
                if kind == "HARD_POLICY_CONFLICT":
                    issues = set(item.get("issues", []))
                    if issues.issubset(graph) and len(issues & selected) <= 1:
                        status = "RESOLVED_BY_PORTFOLIO_EXCLUSION"
                elif kind == "RESOURCE_CAPACITY":
                    resource = item.get("resource")
                    if resource in limits and sum(
                            (demand[key][resource] for key in selected), Decimal(0)) <= limits[resource]:
                        status = "RESOLVED_BY_FEASIBLE_CAPACITY_ALLOCATION"
                if status == "UNRESOLVED":
                    remaining_unresolved.append(item)
                conflict_resolution.append({**item, "portfolio_resolution": status})
            readiness = {}
            for key in keys:
                if key in hard_blocked:
                    status, reason = "BLOCKED", "HARD_CONFLICT_OR_MISSING_DEPENDENCY"
                elif key in selected:
                    status, reason = "READY_FOR_HUMAN_APPROVAL", "IN_FEASIBLE_ALLOCATION"
                elif with_decision[key] is None:
                    status, reason = "BLOCKED", "NO_FEASIBLE_ALLOCATION_WITH_DECISION"
                elif graph[key] - selected:
                    status, reason = "WAITING_FOR_PREREQUISITE", "PREREQUISITE_NOT_ALLOCATED"
                elif any(tuple(sorted((key, chosen))) in exclusions for chosen in selected):
                    status, reason = "DEFERRED", "MUTUAL_EXCLUSION"
                else:
                    status, reason = "DEFERRED", "RESOURCE_VALUE_OR_TIE_BREAK"
                readiness[key] = {"status": status, "reason": reason,
                                  "requires": sorted(graph[key]),
                                  "blockers": hard_blocked.get(key, [])}
            return snapshot(self.brain, conn, actor, "portfolio/v1", company, inputs,
                            {"status": "REVIEW_REQUIRED",
                             "priority_of_attention": attention_order,
                             "attention_order": attention_order,
                             "attention_basis": attention_basis,
                             "attention_complete": bool(attention_factors),
                             "strategic_priority_order": strategic_priority_order,
                             "strategic_priority_complete": bool(strategic_priorities),
                             "strategic_alignment_order": strategic_alignment_order,
                             "strategic_alignment_complete": bool(strategic_alignment),
                             "strategic_alignment_scores": {key: str(value) if value else "0" for key, value in strategic_alignment.items()},
                             "strategy_snapshot_id": strategy_snapshot_id,
                             "strategic_objective_traceability": strategic_objective_traceability,
                             "execution_readiness": readiness,
                             "allocation": self._bundle(best),
                             "feasible_portfolio_allocation": self._bundle(best),
                             "conflict_snapshot_id": conflict_snapshot_id,
                             "soft_tradeoffs": soft_tradeoffs,
                             "issue_impacts": issue_impacts,
                             "resource_relationships": resource_relationships,
                             "unresolved_conflicts": remaining_unresolved,
                             "conflict_resolution": conflict_resolution,
                             "policy_version": active_policy_version,
                             "policy_approval_status": policy_approval_status,
                             "allocation_eligible": (policy_approval_status == "APPROVED"
                                                     and bool(attention_factors)),
                             "attention_policy_version": attention_policy_version,
                             "context_version": context_version,
                             "hard_blocked": hard_blocked,
                             "dependency_order": [key for key in order if key in best[1]],
                             "deferred": {key: readiness[key]["reason"] for key in keys if key not in best[1]},
                             "opportunities": opportunities,
                             "allocation_method": "exact_exhaustive_subset_enumeration",
                             "allocation_exact": True, "alternatives_evaluated": 1 << len(keys),
                             "input_fingerprint": fingerprint(inputs),
                             "context_eligibility": "VERIFIED" if context_assessment else "NOT_SUPPLIED",
                             "context_assessment_version": context_assessment_version})

    def outcomes(self, actor, version):
        """Build an evidence-linked, non-causal outcome roll-up for one approved portfolio."""
        from .reconciliation import require_objects_current
        self.brain.require(actor, "operator", "reviewer", "auditor")
        with self.brain.db.transaction() as conn:
            require_current_snapshot(conn, version)
            require_objects_current(conn, version)
            portfolio = self.read(actor, version)
            if portfolio["kind"] != "portfolio/v1" or portfolio["result"].get("allocation_eligible") is not True:
                raise PermissionError("portfolio outcome review requires an approved eligible allocation")
            allocation = portfolio["result"].get("feasible_portfolio_allocation")
            if not isinstance(allocation, dict) or not isinstance(allocation.get("decisions"), list):
                raise ValueError("portfolio has no feasible decision allocation")
            selected = allocation["decisions"]
            strategy_id = portfolio["inputs"].get("strategy_snapshot_id")
            conflict_id = portfolio["inputs"].get("conflict_snapshot_id")
            if not all(isinstance(item, str) and item for item in (strategy_id, conflict_id)):
                raise ValueError("portfolio outcome review requires strategy and conflict lineage")
            require_objects_current(conn, strategy_id, conflict_id)
            rows = conn.execute(
                "SELECT a.id,a.issue_id,a.decision_id,a.body,i.company,i.stage,d.trace AS decision_trace,d.checksum AS decision_checksum "
                "FROM general_artifacts a JOIN management_issues i ON i.id=a.issue_id "
                "JOIN general_artifact_sequence s ON s.artifact_id=a.id "
                "LEFT JOIN decisions d ON d.id=a.decision_id "
                "WHERE a.kind='OutcomeMeasurement/v1' AND i.company=? ORDER BY s.sequence",
                (portfolio["company"],)).fetchall()
            latest = {}
            for row in rows:
                body = json.loads(row["body"])
                if fingerprint([row["issue_id"], row["decision_id"],
                                "OutcomeMeasurement/v1", body]) != row["id"]:
                    raise ValueError("management outcome artifact integrity failure")
                context = body.get("portfolio_context")
                if not isinstance(context, dict) or context.get("portfolio_snapshot_id") != version:
                    continue
                if (context.get("strategy_snapshot_id") != strategy_id
                        or context.get("conflict_snapshot_id") != conflict_id
                        or context.get("recommendation") not in selected
                        or context.get("selected_decisions") != selected):
                    raise ValueError("outcome artifact does not match the exact portfolio allocation lineage")
                if not isinstance(row["decision_id"], str) or not row["decision_id"]:
                    raise ValueError("outcome artifact lacks a linked management decision revision")
                if not isinstance(row["decision_trace"], str) or not isinstance(row["decision_checksum"], str):
                    raise ValueError("portfolio outcome has no immutable decision revision record")
                decision_trace = json.loads(row["decision_trace"])
                if (fingerprint(decision_trace) != row["decision_checksum"]
                        or decision_trace.get("decision_id") != row["decision_id"]
                        or decision_trace.get("issue_id") != row["issue_id"]):
                    raise ValueError("portfolio outcome decision revision integrity failure")
                if (decision_trace.get("recommendation") != context["recommendation"]
                        or decision_trace.get("portfolio_snapshot_id") != version
                        or decision_trace.get("strategy_snapshot_id") != strategy_id
                        or decision_trace.get("conflict_snapshot_id") != conflict_id):
                    raise ValueError("outcome decision revision does not match its portfolio lineage")
                measurement = body.get("measurement")
                required = ("subject", "metric", "unit", "baseline", "target", "expected")
                if not isinstance(measurement, dict) or any(key not in measurement for key in required):
                    raise ValueError("portfolio outcome measurement is incomplete")
                observed = body.get("observed_value")
                if observed is None:
                    raise ValueError("portfolio outcome lacks an observed value")
                baseline = number(measurement["baseline"], signed=True)
                target = number(measurement["target"], signed=True)
                expected = number(measurement["expected"], signed=True)
                actual = number(observed, signed=True)
                item = {
                    "outcome_id": row["id"], "issue_id": row["issue_id"],
                    "decision_id": context["recommendation"], "issue_stage": row["stage"],
                    "subject": measurement["subject"], "metric": measurement["metric"],
                    "unit": measurement["unit"], "baseline": str(baseline),
                    "target": str(target), "expected": str(expected), "observed": str(actual),
                    "observed_on": body.get("observed_on"),
                    "observed_minus_expected": str(actual - expected),
                    "observed_minus_target": str(actual - target),
                    "observed_change_from_baseline": str(actual - baseline),
                    "external_factors": body.get("external_factors", []),
                    "external_factor_evidence": body.get("external_factor_evidence", []),
                    "execution_assessment": body.get("execution_assessment"),
                    "outcome_diagnosis": body.get("outcome_diagnosis"),
                    "uncertainty": body.get("uncertainty"),
                    "modeled_opportunity_cost": context.get("modeled_opportunity_cost"),
                    "net_value_of_inclusion": context.get("net_value_of_inclusion"),
                    "displaced_decisions": context.get("displaced_decisions", []),
                    "objective_traceability": context.get("objective_traceability", {}),
                    "objective_measurement_status": context.get(
                        "objective_measurement_status", "NOT_DIRECTLY_MEASURED"),
                    "causal_attribution_status": context.get(
                        "causal_attribution_status", "NOT_ESTABLISHED")
                }
                latest.setdefault(context["recommendation"], []).append(item)
            outcomes = []
            for decision_id in selected:
                measurements = latest.get(decision_id, [])
                if measurements:
                    # Preserve the original single-measurement fields for consumers while
                    # exposing every separately evidenced case measurement.
                    outcomes.append({**measurements[0],
                                     "measurement_count": len(measurements),
                                     "additional_measurements": measurements[1:]})
                else:
                    outcomes.append({
                        "decision_id": decision_id, "status": "NOT_MEASURED",
                        "measurement_count": 0, "additional_measurements": [],
                        "modeled_opportunity_cost": portfolio["result"].get(
                            "opportunities", {}).get(decision_id, {}).get("opportunity_cost"),
                        "displaced_decisions": portfolio["result"].get(
                            "opportunities", {}).get(decision_id, {}).get("displaced_decisions", [])
                    })
            measured = sum(1 for decision_id in selected if latest.get(decision_id))
            total = len(selected)
            status = "NO_OUTCOMES" if measured == 0 else "COMPLETE" if measured == total else "PARTIAL"
            groups = {}
            measurement_count = 0
            for decision in outcomes:
                if decision.get("status") == "NOT_MEASURED":
                    continue
                for item in [decision, *decision.get("additional_measurements", [])]:
                    measurement_count += 1
                    key = (item["metric"], item["unit"])
                    groups.setdefault(key, []).append({
                        "decision_id": item["decision_id"], "issue_id": item["issue_id"],
                        "outcome_id": item["outcome_id"], "subject": item["subject"],
                        "baseline": item["baseline"], "target": item["target"],
                        "expected": item["expected"], "observed": item["observed"],
                        "observed_minus_expected": item["observed_minus_expected"],
                        "observed_minus_target": item["observed_minus_target"],
                        "observed_change_from_baseline": item["observed_change_from_baseline"]
                    })
            result = {
                "status": status,
                "coverage": {"selected_decisions": total, "measured_decisions": measured,
                             "unmeasured_decisions": total - measured,
                             "measurement_records": measurement_count,
                             "ratio": str(number(measured) / number(total)) if total else "0"},
                "outcomes": outcomes,
                "metric_cohorts": [
                    {"metric": metric, "unit": unit, "observations": observations}
                    for (metric, unit), observations in sorted(groups.items())
                ],
                "modeled_opportunity_cost_by_decision": {
                    item["decision_id"]: item.get("modeled_opportunity_cost")
                    for item in outcomes
                },
                "aggregation_policy": "NO_CROSS_SUBJECT_SUMMATION",
                "causal_attribution": "NOT_ESTABLISHED",
                "strategic_objective_measurement": "NOT_DIRECTLY_MEASURED",
                "source_lineage": {"portfolio_snapshot_id": version,
                                   "strategy_snapshot_id": strategy_id,
                                   "conflict_snapshot_id": conflict_id}
            }
            inputs = {"portfolio_snapshot_id": version, "company": portfolio["company"],
                      "selected_decisions": selected, "strategy_snapshot_id": strategy_id,
                      "conflict_snapshot_id": conflict_id}
            return snapshot(self.brain, conn, actor, "portfolio_outcome/v1",
                            portfolio["company"], inputs, result)

    def explain(self, actor, version):
        saved = self.read(actor, version)
        if saved["kind"] != "portfolio/v1":
            raise ValueError("portfolio explanation requires a portfolio snapshot")
        result = saved["result"]
        return {"version": version, "status": result["status"],
                "priority_of_attention": result.get("priority_of_attention", result.get("attention_order", [])),
                "attention_basis": result.get("attention_basis", "declared_scalar_attention"),
                "attention_complete": result.get("attention_complete", False),
                "strategic_priority_order": result.get("strategic_priority_order", []),
                "strategic_priority_complete": result.get("strategic_priority_complete", False),
                "strategic_alignment_order": result.get("strategic_alignment_order", []),
                "strategic_alignment_complete": result.get("strategic_alignment_complete", False),
                "strategic_alignment_scores": result.get("strategic_alignment_scores", {}),
                "strategy_snapshot_id": result.get("strategy_snapshot_id"),
                "strategic_objective_traceability": result.get("strategic_objective_traceability", {}),
                "execution_readiness": result.get("execution_readiness", {}),
                "feasible_portfolio_allocation": result.get("feasible_portfolio_allocation"),
                "opportunities": result.get("opportunities", {}),
                "conflict_snapshot_id": result.get("conflict_snapshot_id"),
                "soft_tradeoffs": result.get("soft_tradeoffs", []),
                "issue_impacts": result.get("issue_impacts", []),
                "resource_relationships": result.get("resource_relationships", []),
                "unresolved_conflicts": result.get("unresolved_conflicts", []),
                "conflict_resolution": result.get("conflict_resolution", []),
                "deferred": result.get("deferred", {}),
                "allocation_method": result.get("allocation_method"),
                "allocation_exact": result.get("allocation_exact"),
                "policy_version": result.get("policy_version"),
                "policy_approval_status": result.get("policy_approval_status", "UNAPPROVED"),
                "allocation_eligible": result.get("allocation_eligible", False),
                "context_assessment_version": result.get("context_assessment_version"),
                "context_eligibility": result.get("context_eligibility", "NOT_SUPPLIED")}

    @staticmethod
    def _better(option, previous):
        return previous is None or (-option[0], option[1]) < (-previous[0], previous[1])

    @staticmethod
    def _bundle(option):
        return {"value": str(option[0]), "decisions": list(option[1])} if option else None
