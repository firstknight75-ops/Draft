"""Deterministic conflict and dependency diagnostics over a pinned company context."""
from decimal import localcontext
from graphlib import CycleError, TopologicalSorter

from .intelligence import Intelligence, number, record_snapshot_successor, snapshot
from .value_time import value_time_contract, utc_instant


def dependency_components(graph):
    adjacent = {key: set(parents) for key, parents in graph.items()}
    for key, parents in graph.items():
        for parent in parents:
            adjacent[parent].add(key)
    unseen = set(graph)
    for key in sorted(graph):
        if key not in unseen:
            continue
        pending = [key]
        unseen.remove(key)
        component = []
        while pending:
            node = pending.pop()
            component.append(node)
            neighbors = adjacent[node] & unseen
            unseen.difference_update(neighbors)
            pending.extend(sorted(neighbors))
        yield tuple(sorted(component))


def dependency_result(graph):
    try:
        return list(TopologicalSorter({key: sorted(value) for key, value in graph.items()}).static_order()), []
    except CycleError as exc:
        cycle = list(exc.args[1]) if len(exc.args) > 1 else []
        if cycle and cycle[0] != cycle[-1]:
            cycle.append(cycle[0])
        return [], cycle


class ConflictEngine(Intelligence):
    """Evaluate policy conflicts, resource contention and prerequisite cycles.

    This is a diagnostic projection over supplied, versioned facts. It does not
    create a second fact store or authorize issue scheduling.
    """

    TYPES = {"POLICY_CONFLICT", "RESOURCE_COMPETITION", "PREREQUISITE", "ISSUE_IMPACT"}
    CLASSIFICATIONS = {"HARD", "SOFT"}

    def evaluate(self, actor, company, horizon, capacity, issues, relationships,
                 policy_version, context_version, strategy_snapshot_id=None, previous_version=None,
                 period_start=None, period_end=None, effective_at=None,
                 value_unit=None, value_basis="NET_INCREMENTAL_VALUE"):
        self._scope(actor, company)
        if (not isinstance(horizon, str) or not horizon.strip()
                or not isinstance(policy_version, str) or not policy_version.strip()
                or not isinstance(context_version, str) or not context_version.strip()
                or not isinstance(capacity, dict) or not capacity
                or not isinstance(issues, dict) or not 1 <= len(issues) <= 250
                or not isinstance(relationships, list) or len(relationships) > 2000):
            raise ValueError("explicit bounded conflict scope and versioned inputs are required")
        value_contract = value_time_contract(period_start, period_end, effective_at, value_unit, value_basis)
        previous = self.read(actor, previous_version) if previous_version is not None else None
        if previous and (previous["kind"] != "conflict_diagnostics/v1"
                         or previous["company"] != company
                         or previous["inputs"]["horizon"] != horizon):
            raise ValueError("previous diagnostics must share company and horizon")
        prior_inputs = previous["inputs"] if previous else {}
        prior_result = previous["result"] if previous else {}
        strategy_bundle = None
        if strategy_snapshot_id is not None:
            strategy_bundle = self.read(actor, strategy_snapshot_id)
            if strategy_bundle["kind"] != "strategic_scenario/v1" or strategy_bundle["company"] != company:
                raise ValueError("strategy snapshot must be current to this company and scenario contract")
            if strategy_bundle["inputs"].get("context_version") != context_version:
                raise ValueError("conflict and strategic snapshots must use the same context revision")
        with localcontext() as ctx:
            ctx.prec = 64
            limits = {key: number(value) for key, value in capacity.items()}
            if any(not isinstance(key, str) or not key.strip() or value < 0
                   for key, value in limits.items()):
                raise ValueError("invalid resource capacity")
            normalized = {}
            for key, row in sorted(issues.items()):
                if (not isinstance(key, str) or not key.strip() or not isinstance(row, dict)
                        or row.keys() - {"value", "priority", "resources", "objectives", "value_unit", "value_basis", "value_period"}
                        or not {"value", "priority", "resources", "objectives"}.issubset(row)
                        or type(row["priority"]) is not int or not 0 <= row["priority"] <= 100
                        or not isinstance(row["resources"], dict)
                        or row["resources"].keys() - limits.keys()
                        or not isinstance(row["objectives"], list)
                        or any(not isinstance(item, str) or not item.strip() for item in row["objectives"])):
                    raise ValueError("invalid conflict issue")
                resources = {name: number(amount) for name, amount in row["resources"].items()}
                if any(amount < 0 for amount in resources.values()):
                    raise ValueError("resource demand cannot be negative")
                if value_contract is not None and any(row.get(field) != expected for field, expected in (
                        ("value_unit", value_contract["value_unit"]),
                        ("value_basis", value_contract["value_basis"]), ("value_period", horizon))):
                    raise ValueError("conflict issue value unit, basis or period differs from snapshot contract")
                normalized[key] = {"value": number(row["value"], signed=True),
                                   "priority": row["priority"], "resources": resources,
                                   "objectives": sorted(set(row["objectives"]))}
                if value_contract is not None:
                    normalized[key].update({field: row[field] for field in ("value_unit", "value_basis", "value_period")})

            graph = {key: set() for key in normalized}
            parsed = []
            relationship_ids = set()
            hard_policy_conflicts = []
            soft_tradeoffs = []
            impact_edges = []
            resource_edges = []
            for relation in relationships:
                required = {"relationship_id", "type", "classification", "source", "version",
                            "scope", "valid_from", "valid_to", "left", "right"}
                if not isinstance(relation, dict) or relation.keys() != required:
                    raise ValueError("invalid conflict relationship contract")
                if relation["scope"] != company:
                    raise PermissionError("conflict relationship belongs to another company")
                if (not isinstance(relation["relationship_id"], str)
                        or not relation["relationship_id"].strip()
                        or relation["type"] not in self.TYPES
                        or relation["classification"] not in self.CLASSIFICATIONS
                        or any(not isinstance(relation[field], str) or not relation[field].strip()
                               for field in ("source", "version", "scope", "valid_from", "valid_to",
                                             "left", "right"))
                        or relation["left"] not in normalized or relation["right"] not in normalized
                        or (value_contract is None and (relation["valid_from"] > horizon
                            or (relation["valid_to"] != "*" and relation["valid_to"] < horizon)))):
                    raise ValueError("invalid or out-of-scope conflict relationship")
                if relation["relationship_id"] in relationship_ids:
                    raise ValueError("duplicate conflict relationship identifier")
                relationship_ids.add(relation["relationship_id"])
                parsed.append(dict(relation))
                left, right = relation["left"], relation["right"]
                kind, classification = relation["type"], relation["classification"]
                if kind == "PREREQUISITE":
                    # left is the dependent issue; right must complete first.
                    graph[left].add(right)
                elif kind == "POLICY_CONFLICT":
                    item = {"relationship_id": relation["relationship_id"],
                            "issues": sorted([left, right]), "classification": classification,
                            "source": relation["source"], "version": relation["version"]}
                    if classification == "HARD":
                        hard_policy_conflicts.append({"type": "POLICY_CONFLICT", **item})
                    else:
                        soft_tradeoffs.append(item)
                elif kind == "RESOURCE_COMPETITION":
                    resource_edges.append({"relationship_id": relation["relationship_id"],
                                           "issues": sorted([left, right]),
                                           "source": relation["source"], "version": relation["version"]})
                elif kind == "ISSUE_IMPACT":
                    impact_edges.append({"relationship_id": relation["relationship_id"],
                                         "from": left, "to": right,
                                         "source": relation["source"], "version": relation["version"]})

            prior_graph = {key: set() for key in prior_inputs.get("issues", {})}
            for relation in prior_inputs.get("relationships", []):
                if relation["type"] == "PREREQUISITE":
                    prior_graph[relation["left"]].add(relation["right"])
            dependency_reused = previous is not None and graph == prior_graph
            components = []
            if previous is None:
                order, cycle = dependency_result(graph)
                cycles = [cycle] if cycle else []
            else:
                saved_components = {tuple(item["issues"]): item
                                    for item in prior_result.get("dependency_components", [])}
                for keys in dependency_components(graph):
                    unchanged = all(key in prior_graph and graph[key] == prior_graph[key] for key in keys)
                    saved = saved_components.get(keys) if unchanged else None
                    if saved is None and unchanged:
                        known_order = [key for key in prior_result["dependency_order"] if key in keys]
                        known_cycle = prior_result["dependency_cycle"]
                        if len(known_order) == len(keys):
                            saved = {"order": known_order, "cycle": []}
                        elif known_cycle and set(known_cycle).issubset(keys):
                            saved = {"order": [], "cycle": known_cycle}
                    if saved is None:
                        local_order, local_cycle = dependency_result({key: graph[key] for key in keys})
                    else:
                        local_order, local_cycle = saved["order"], saved["cycle"]
                    components.append({"issues": list(keys), "order": local_order,
                                       "cycle": local_cycle, "reused": saved is not None})
                cycles = [item["cycle"] for item in components if item["cycle"]]
                cycle = cycles[0] if cycles else []
                order = [] if cycles else [key for item in components for key in item["order"]]

            resource_totals = {}
            capacity_conflicts = []
            recomputed_resources = []
            reused_resources = []
            prior_conflicts = {item["resource"]: item for item in prior_result.get("resource_conflicts", [])}
            prior_issues = prior_inputs.get("issues", {})
            for resource, maximum in sorted(limits.items()):
                previous_total = prior_result.get("resource_totals", {}).get(resource)
                if previous_total and number(previous_total["capacity"]) == maximum:
                    current_users = {key for key, row in normalized.items()
                                     if row["resources"].get(resource, 0) > 0}
                    if current_users == set(previous_total["issues"]) and all(
                            all(issues[key][field] == prior_issues[key][field] for field in ("value", "priority"))
                            and normalized[key]["resources"][resource] == number(prior_issues[key]["resources"][resource])
                            for key in current_users):
                        resource_totals[resource] = previous_total
                        if resource in prior_conflicts:
                            capacity_conflicts.append(prior_conflicts[resource])
                        reused_resources.append(resource)
                        continue
                recomputed_resources.append(resource)
                users = [key for key, row in normalized.items() if row["resources"].get(resource, 0) > 0]
                total = sum((normalized[key]["resources"].get(resource, 0) for key in users), number(0))
                resource_totals[resource] = {"demand": str(total), "capacity": str(maximum),
                                             "headroom": str(maximum - total), "issues": sorted(users)}
                if total > maximum:
                    candidates = sorted(users, key=lambda key: (
                        -normalized[key]["value"], -normalized[key]["priority"], key))
                    remaining = maximum
                    suggested = []
                    deferred = []
                    for key in candidates:
                        amount = normalized[key]["resources"].get(resource, 0)
                        if amount <= remaining:
                            suggested.append(key)
                            remaining -= amount
                        else:
                            deferred.append(key)
                    capacity_conflicts.append({
                        "resource": resource, "classification": "HARD",
                        "issues": sorted(users), "demand": str(total), "capacity": str(maximum),
                        "candidate_retained": suggested, "candidate_deferred": deferred,
                        "resolution_method": "deterministic_single_resource_greedy_diagnostic",
                        "globally_optimal": False
                    })

            blocked = {}
            for path in cycles:
                for key in set(path):
                    blocked.setdefault(key, []).append({"type": "DEPENDENCY_CYCLE", "cycle": path})
            for conflict in capacity_conflicts:
                for key in conflict["issues"]:
                    blocked.setdefault(key, []).append({"type": "RESOURCE_CAPACITY",
                                                        "resource": conflict["resource"],
                                                        "conflict_issues": conflict["issues"]})
            if value_contract is not None:
                instant = utc_instant(effective_at, "effective_at")
                for relation in parsed:
                    start = utc_instant(relation["valid_from"], "valid_from")
                    end = None if relation["valid_to"] == "*" else utc_instant(relation["valid_to"], "valid_to")
                    if instant < start or (end is not None and instant > end):
                        raise ValueError("conflict relationship is not effective at the declared UTC instant")
            policy_definition = {"horizon": horizon, "capacity": capacity,
                                 "relationships": sorted(parsed, key=lambda item: item["relationship_id"]),
                                 "strategy_snapshot_id": strategy_snapshot_id,
                                 "context_version": context_version}
            if value_contract is not None:
                policy_definition["value_time_contract"] = value_contract
            with self.brain.db.transaction() as conn:
                policy_approval_status = self._policy_approval(
                    conn, actor, company, "conflict_resolution", policy_version, policy_definition)
            strategy_objectives = set(strategy_bundle["inputs"]["strategy"]) if strategy_bundle else set()
            affected_objectives = sorted({objective for item in normalized.values()
                                          for objective in item["objectives"] if objective in strategy_objectives})
            result = {
                "status": "BLOCKED" if blocked or cycle else
                          ("HARD_CONFLICT_REVIEW" if hard_policy_conflicts else
                           ("TRADEOFF_REVIEW" if soft_tradeoffs else "CLEAR")),
                "horizon": horizon,
                "policy_version": policy_version or fingerprint(["unapproved-conflict-policy/v1", company, policy_definition]),
                "policy_approval_status": policy_approval_status,
                "conflict_resolution_eligible": policy_approval_status == "APPROVED",
                "context_version": context_version,
                "strategy_snapshot_id": strategy_snapshot_id,
                "affected_strategy_objectives": affected_objectives,
                "dependency_order": order, "dependency_cycle": cycle,
                "hard_policy_conflicts": sorted(hard_policy_conflicts,
                                                key=lambda item: item["relationship_id"]),
                "resource_totals": resource_totals, "resource_conflicts": capacity_conflicts,
                "soft_tradeoffs": soft_tradeoffs, "issue_impacts": impact_edges,
                "resource_relationships": resource_edges,
                "blocked_issues": {key: value for key, value in sorted(blocked.items())},
                "unresolved": (
                    [{"type": "DEPENDENCY_CYCLE", "path": path} for path in cycles]
                    + [{**item, "type": "HARD_POLICY_CONFLICT"} for item in
                       sorted(hard_policy_conflicts, key=lambda item: item["relationship_id"])]
                    + [{"type": "RESOURCE_CAPACITY", **item} for item in
                       sorted(capacity_conflicts, key=lambda item: item["resource"])]
                )
            }
            inputs = {"horizon": horizon, "company": company, "value_time_contract": value_contract, "capacity": capacity,
                      "issues": issues, "relationships": sorted(parsed, key=lambda item: item["relationship_id"]),
                      "policy_version": policy_version or fingerprint(["unapproved-conflict-policy/v1", company, policy_definition]),
                      "context_version": context_version,
                      "strategy_snapshot_id": strategy_snapshot_id}
            if previous is not None:
                inputs["previous_version"] = previous_version
                result["dependency_components"] = components
                result["reevaluation"] = {
                    "previous_version": previous_version,
                    "resource_recomputed": recomputed_resources,
                    "resource_reused": reused_resources,
                    "dependency_reused": dependency_reused,
                    "dependency_components_recomputed": [item["issues"] for item in components if not item["reused"]],
                    "dependency_components_reused": [item["issues"] for item in components if item["reused"]],
                }
            with self.brain.db.transaction() as conn:
                saved = snapshot(self.brain, conn, actor, "conflict_diagnostics/v1", company, inputs, result)
                record_snapshot_successor(self.brain, conn, actor, previous, saved)
                return saved

    def explain(self, actor, version):
        saved = self.read(actor, version)
        if saved["kind"] != "conflict_diagnostics/v1":
            raise ValueError("conflict explanation requires a conflict diagnostic snapshot")
        return {"version": version, "status": saved["result"]["status"],
                "policy_version": saved["inputs"]["policy_version"],
                "policy_approval_status": saved["result"].get("policy_approval_status", "UNAPPROVED"),
                "context_version": saved["inputs"]["context_version"],
                "strategy_snapshot_id": saved["inputs"].get("strategy_snapshot_id"),
                "affected_strategy_objectives": saved["result"].get("affected_strategy_objectives", []),
                "hard_policy_conflicts": saved["result"]["hard_policy_conflicts"],
                "resource_conflicts": saved["result"]["resource_conflicts"],
                "dependency_cycle": saved["result"]["dependency_cycle"],
                "soft_tradeoffs": saved["result"]["soft_tradeoffs"],
                "blocked_issues": saved["result"]["blocked_issues"],
                "unresolved": saved["result"]["unresolved"],
                **({"reevaluation": saved["result"]["reevaluation"]}
                   if "reevaluation" in saved["result"] else {})}
