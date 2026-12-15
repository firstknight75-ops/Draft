"""Bounded, exact portfolio selection over one declared resource horizon."""
from decimal import Decimal, localcontext
from graphlib import CycleError, TopologicalSorter

from .data import fingerprint
from .intelligence import (Intelligence, number, require_context_assessment,
                           require_current_snapshot, snapshot)


class Portfolio(Intelligence):
    def evaluate(self, actor, company, horizon, unit, capacity, decisions, conflicts,
                 conflict_snapshot_id=None, policy_version=None,
                 attention_policy_version="declared-attention/v1", context_version=None,
                 context_assessment_version=None):
        self._scope(actor, company)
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
        if self.brain.require_enterprise_context and context_assessment_version is None:
            raise ValueError("approved deployment policy requires a current enterprise context assessment")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            context_assessment = require_context_assessment(
                self.brain, conn, company, context_assessment_version, "portfolio"
            )
            graph, values, attention, demand, attention_factors = {}, {}, {}, {}, {}
            strategic_priorities, strategic_alignment = {}, {}
            limits = {key: number(value) for key, value in capacity.items()}
            if (any(not isinstance(key, str) or not key.strip() or len(key) > 128 for key in limits)
                    or any(value < 0 for value in limits.values())):
                raise ValueError("resource identifiers must be bounded and capacities nonnegative")
            base_fields = {"value", "attention", "resources", "requires", "evidence_ids"}
            optional_fields = {"attention_factors", "strategic_priority", "strategic_alignment"}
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
                self._evidence(conn, row["evidence_ids"])
                graph[key] = set(row["requires"])
                values[key] = number(row["value"], signed=True)
                attention[key] = number(row["attention"])
                demand[key] = {r: number(row["resources"].get(r, 0)) for r in limits}
                if any(value < 0 for value in demand[key].values()):
                    raise ValueError("resource demand cannot be negative")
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
                if conflict_result.get("policy_approval_status") != "APPROVED":
                    raise PermissionError("portfolio cannot consume unapproved conflict policy output")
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
                                 "attention_policy_version": attention_policy_version,
                                 "context_version": context_version}
            policy_approval_status = self._policy_approval(
                conn, actor, company, "portfolio_allocation", policy_version, policy_definition)
            active_policy_version = policy_version or fingerprint([
                "unapproved-portfolio-policy/v1", company, policy_definition])
            inputs = {"horizon": horizon, "unit": unit, "capacity": capacity,
                      "decisions": decisions, "conflicts": sorted(map(list, exclusions)),
                      "conflict_snapshot_id": conflict_snapshot_id,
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
                                 "strategic_alignment_scores": {key: str(value) for key, value in strategic_alignment.items()},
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
                             "strategic_alignment_scores": {key: str(value) for key, value in strategic_alignment.items()},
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
