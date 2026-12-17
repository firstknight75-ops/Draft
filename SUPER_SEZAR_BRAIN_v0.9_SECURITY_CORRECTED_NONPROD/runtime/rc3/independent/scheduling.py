"""Deterministic bounded-work search for dependency-aware multi-period schedules."""
from decimal import Decimal, localcontext
import heapq

from .data import fingerprint
from .intelligence import Intelligence, number, record_snapshot_successor, require_current_snapshot, snapshot


def solve(periods, capacities, candidates, budget, *, include=None, exclude=None):
    """Return an incumbent and a proof flag; a search limit is never called exact."""
    remaining = {key: set(item["requires"]) for key,item in candidates.items()}
    required = set()
    pending = [include] if include is not None else []
    while pending:
        key = pending.pop()
        if key not in required:
            required.add(key)
            pending.extend(remaining[key])
    followers = {key: [] for key in candidates}
    for key, parents in remaining.items():
        for parent in parents:
            followers[parent].append(key)
    available = [(key not in required, -candidates[key]["priority"], key) for key, parents in remaining.items() if not parents]
    heapq.heapify(available)
    ordered = []
    while available:
        _, _, key = heapq.heappop(available)
        ordered.append(key)
        for follower in followers[key]:
            remaining[follower].remove(key)
            if not remaining[follower]:
                heapq.heappush(available, (follower not in required, -candidates[follower]["priority"], follower))
    if len(ordered) != len(candidates):
        return {"status":"DEPENDENCY_CYCLE", "blocked":sorted(key for key, parents in remaining.items() if parents)}
    suffix = [Decimal(0)]*(len(ordered)+1)
    for i in reversed(range(len(ordered))):
        suffix[i]=suffix[i+1]+max(Decimal(0),candidates[ordered[i]]["value"])
    free=[dict(capacities[p]) for p in periods]
    placed={}
    best={}
    best_value=Decimal(0) if include is None else None
    best_priority=0
    nodes=0
    bounded=False

    # Relax windows, dependencies and conflicts and pool each resource over
    # all periods. The cheapest remaining jobs bound how many can fit.
    resource_names = sorted({name for room in free for name in room})
    resource_work = {
        name: [candidates[key]["resources"].get(name, Decimal(0)) * candidates[key]["duration"]
               for key in ordered]
        for name in resource_names
    }

    def upper_bound(index):
        count = len(ordered) - index
        for name, work in resource_work.items():
            available = sum(room.get(name, Decimal(0)) for room in free)
            fit = 0
            for amount in sorted(work[index:]):
                if available < amount:
                    break
                available -= amount
                fit += 1
            count = min(count, fit)
        remaining = [candidates[key] for key in ordered[index:] if key != exclude]
        values = sorted((max(Decimal(0), item["value"]) for item in remaining), reverse=True)
        priorities = sorted((item["priority"] for item in remaining), reverse=True)
        return sum(values[:count], Decimal(0)), sum(priorities[:count])

    def search(index,value,points):
        nonlocal best,best_value,best_priority,nodes,bounded
        if nodes == budget:
            bounded=True
            return
        nodes+=1
        if (include is None or include in placed) and (
                best_value is None or (value,points) > (best_value,best_priority)):
            best_value,best_priority=value,points
            best=dict(placed)
        if index==len(ordered) or (best_value is not None and value+suffix[index]<best_value):
            return
        if best_value is not None:
            extra_value, extra_points = upper_bound(index)
            if (value + extra_value, points + extra_points) <= (best_value, best_priority):
                return
        key=ordered[index]
        item=candidates[key]
        predecessors=item["requires"]
        if key != exclude and all(parent in placed for parent in predecessors):
            earliest=max([item["earliest"],*(placed[p]+candidates[p]["duration"] for p in predecessors)])
            duration=item["duration"]
            for start in range(earliest,item["latest"]-duration+2):
                slots=free[start:start+duration]
                if all(all(room.get(r,Decimal(0))>=amount for r,amount in item["resources"].items())
                       for room in slots) and all(conflict not in placed for conflict in item["conflicts"]):
                    for room in slots:
                        for r,amount in item["resources"].items():
                            room[r]-=amount
                    placed[key]=start
                    search(index+1,value+item["value"],points+item["priority"])
                    del placed[key]
                    for room in slots:
                        for r,amount in item["resources"].items():
                            room[r]+=amount
                if bounded:
                    return
        if key not in required:
            search(index+1,value,points)

    search(0,Decimal(0),0)
    return {"status": ("BOUNDED_FEASIBLE" if best_value is not None else "BOUNDED_NO_INCUMBENT")
            if bounded else "OPTIMAL" if best_value is not None else "INFEASIBLE",
            "upper_value_bound": str(suffix[0]) if bounded else str(best_value) if best_value is not None else None,
            "objective_value": str(best_value) if best_value is not None else None,
            "nodes":nodes,"node_limit":budget,"schedule":{k:{"start":periods[v],"finish":periods[v+candidates[k]["duration"]-1]}
                                    for k,v in sorted(best.items())},
            "deferred":[k for k in ordered if k not in best],"search_order":ordered}


def opportunities(periods, limits, candidates, node_budget, total_budget):
    # Reserve the same deterministic share for every comparison.
    share = min(node_budget, total_budget // (2 * len(candidates)))
    searches = {}
    for key in sorted(candidates):
        for side in ("include", "exclude"):
            searches[key, side] = solve(periods, limits, candidates, share, **{side: key})
    spent = sum(item.get("nodes", 0) for item in searches.values())
    unfinished = [pair for pair, item in searches.items() if item["status"].startswith("BOUNDED_")]
    for remaining, (key, side) in zip(range(len(unfinished), 0, -1), unfinished):
        limit = min(node_budget, (total_budget - spent) // remaining)
        if limit <= share:
            continue
        result = solve(periods, limits, candidates, limit, **{side: key})
        spent += result["nodes"]
        result["nodes"] += searches[key, side]["nodes"]
        result["initial_node_limit"] = share
        searches[key, side] = result
    comparisons = {}
    for key in sorted(candidates):
        included, excluded = searches[key, "include"], searches[key, "exclude"]
        exact = included["status"] == excluded["status"] == "OPTIMAL"
        delta = Decimal(included["objective_value"]) - Decimal(excluded["objective_value"]) if exact else None
        comparisons[key] = {
            "with": included, "without": excluded,
            "signed_difference": str(delta) if exact else None,
            "opportunity_cost": str(max(Decimal(0), -delta)) if exact else None,
            "status": "EXACT" if exact else "UNDETERMINED",
            "reason": None if exact else f"WITH_{included['status']}/WITHOUT_{excluded['status']}",
        }
    return comparisons


class Scheduling(Intelligence):
    def evaluate(self,actor,company,periods,capacities,initiatives,*,node_budget=100000,
                 priority_policy_version="declared-priority/v1", context_version=None,
                 policy_version=None, opportunity_node_budget=None, portfolio_snapshot_id=None,
                 previous_version=None):
        self._scope(actor,company)
        if (not isinstance(periods,list) or not 1<=len(periods)<=104
                or any(not isinstance(p,str) or not p.strip() for p in periods) or len(set(periods))!=len(periods)
                or not isinstance(capacities,dict) or capacities.keys()!=set(periods)
                or not isinstance(initiatives,dict) or not 1<=len(initiatives)<=250
                or type(node_budget) is not int or not 1<=node_budget<=200000
                or not isinstance(priority_policy_version,str) or not priority_policy_version.strip()
                or (context_version is not None and
                    (not isinstance(context_version,str) or not context_version.strip()))):
            raise ValueError("invalid explicit planning horizon, portfolio size or search budget")
        if opportunity_node_budget is not None and (
                type(opportunity_node_budget) is not int
                or not 2 * len(initiatives) <= opportunity_node_budget <= 200000):
            raise ValueError("invalid total opportunity search budget")
        previous = self.read(actor, previous_version) if previous_version is not None else None
        if previous and (previous["kind"] != "period_schedule/v1" or previous["company"] != company
                         or previous["inputs"]["periods"] != periods):
            raise ValueError("previous schedule must share company and planning periods")
        limits={}
        for period,row in capacities.items():
            if not isinstance(row,dict) or not row:
                raise ValueError("each period requires a resource map")
            limits[period]={r:number(v) for r,v in row.items()}
        resources=set.intersection(*(set(row) for row in limits.values()))
        data={}
        with self.brain.db.transaction() as conn, localcontext() as context:
            context.prec=64
            for key,row in sorted(initiatives.items()):
                if (not isinstance(key,str) or not key.strip() or not isinstance(row,dict)
                        or row.keys()!={"value","priority","earliest","latest","duration","resources",
                                        "requires","conflicts","evidence_ids"}
                        or type(row["priority"]) is not int or not 0<=row["priority"]<=100
                        or type(row["duration"]) is not int or not 1<=row["duration"]<=len(periods)
                        or row["earliest"] not in periods or row["latest"] not in periods
                        or periods.index(row["earliest"])>periods.index(row["latest"])
                        or not isinstance(row["resources"],dict) or row["resources"].keys()-resources):
                    raise ValueError("invalid initiative")
                for field in ("requires","conflicts"):
                    refs=row[field]
                    if not isinstance(refs,list) or any(not isinstance(ref,str) or ref==key or ref not in initiatives for ref in refs):
                        raise ValueError("invalid relationship")
                self._evidence(conn,row["evidence_ids"])
                data[key]={**row,"value":number(row["value"],signed=True),
                           "earliest":periods.index(row["earliest"]),"latest":periods.index(row["latest"]),
                           "resources":{r:number(v) for r,v in row["resources"].items()},
                           "conflicts":set(row["conflicts"])}
            for key,row in data.items():
                for other in list(row["conflicts"]):
                    data[other]["conflicts"].add(key)
            policy_definition={"periods":periods,"capacities":capacities,"initiatives":initiatives,
                               "node_budget":node_budget,
                               "priority_policy_version":priority_policy_version,
                               "context_version":context_version}
            if opportunity_node_budget is not None:
                policy_definition["opportunity_node_budget"] = opportunity_node_budget
            if portfolio_snapshot_id is not None:
                require_current_snapshot(conn, portfolio_snapshot_id)
                portfolio = self.read(actor, portfolio_snapshot_id)
                if (portfolio["kind"] != "portfolio/v1" or portfolio["company"] != company
                        or not portfolio["result"].get("allocation_eligible")
                        or context_version is None or portfolio["inputs"].get("context_version") != context_version):
                    raise ValueError("schedule requires an eligible portfolio on the same company and context")
                conflict_id = portfolio["inputs"].get("conflict_snapshot_id")
                if not conflict_id:
                    raise ValueError("schedule portfolio must identify the consumed conflict analysis")
                require_current_snapshot(conn, conflict_id)
                conflict = self.read(actor, conflict_id)
                selected = portfolio["result"]["feasible_portfolio_allocation"]["decisions"]
                if set(initiatives) != set(selected):
                    raise ValueError("schedule initiatives must equal the allocated portfolio")
                prerequisites = {key: set() for key in initiatives}
                for relation in conflict["inputs"]["relationships"]:
                    if relation["type"] == "PREREQUISITE" and relation["left"] in prerequisites:
                        prerequisites[relation["left"]].add(relation["right"])
                for key, initiative in initiatives.items():
                    decision = portfolio["inputs"]["decisions"][key]
                    if (number(decision["value"], signed=True) != data[key]["value"]
                            or {key: number(value) for key, value in decision["resources"].items()} != data[key]["resources"]
                            or sorted(decision["evidence_ids"]) != sorted(initiative["evidence_ids"])
                            or not (set(decision["requires"]) | prerequisites[key]).issubset(initiative["requires"])):
                        raise ValueError("schedule initiative differs from the allocated decision")
                policy_definition["portfolio_snapshot_id"] = portfolio_snapshot_id
            policy_approval_status=self._policy_approval(
                conn,actor,company,"multi_period_scheduling",policy_version,policy_definition)
            active_policy_version=policy_version or fingerprint([
                "unapproved-multi-period-policy/v1",company,policy_definition])
            result=solve(periods,limits,data,node_budget)
            attention_order=sorted(data,key=lambda key:(-data[key]["priority"],key))
            scheduled=set(result.get("schedule",{}))
            deferred=set(result.get("deferred",result.get("blocked",[])))
            readiness={}
            for key in sorted(data):
                if result["status"]=="DEPENDENCY_CYCLE" and key in deferred:
                    status,reason="BLOCKED","DEPENDENCY_CYCLE"
                elif key in scheduled:
                    status,reason="READY_FOR_HUMAN_APPROVAL","SCHEDULED_WITHIN_CONSTRAINTS"
                elif any(parent in deferred for parent in data[key]["requires"]):
                    status,reason="WAITING_FOR_PREREQUISITE","PREREQUISITE_NOT_SCHEDULED"
                elif key in deferred:
                    status,reason="DEFERRED","CAPACITY_WINDOW_OR_CONFLICT"
                else:
                    status,reason="NOT_SELECTED","NO_FEASIBLE_SLOT"
                readiness[key]={"status":status,"reason":reason,
                                "requires":sorted(data[key]["requires"])}
            result={**result,"priority_of_attention":attention_order,
                    "priority_policy_version":priority_policy_version,
                    "policy_version":active_policy_version,
                    "policy_approval_status":policy_approval_status,
                    "schedule_eligible":policy_approval_status=="APPROVED" and result["status"]=="OPTIMAL" and bool(scheduled),
                    "escalation_required":result["status"]!="OPTIMAL",
                    "context_version":context_version,
                    "execution_readiness":readiness,
                    "allocation_status":"FEASIBLE_PENDING_HUMAN_APPROVAL" if scheduled else "NO_FEASIBLE_ALLOCATION",
                    "search_method":"deterministic_branch_and_bound",
                    "search_exact":result["status"]=="OPTIMAL",
                    "search_limit":node_budget}
            if opportunity_node_budget is not None:
                comparisons = opportunities(periods, limits, data, node_budget, opportunity_node_budget)
                result["opportunities"] = comparisons
                result["opportunity_search_limit"] = opportunity_node_budget
                if any(item["status"] != "EXACT" for item in comparisons.values()):
                    result["escalation_required"] = True
            saved = snapshot(self.brain,conn,actor,"period_schedule/v1",company,
                            {"periods":periods,"capacities":capacities,"initiatives":initiatives,
                             "node_budget":node_budget,
                             "priority_policy_version":priority_policy_version,
                             "policy_version":active_policy_version,
                             "policy_approval_status":policy_approval_status,
                             "context_version":context_version,
                             **({"opportunity_node_budget": opportunity_node_budget}
                                if opportunity_node_budget is not None else {}),
                             **({"portfolio_snapshot_id": portfolio_snapshot_id} if portfolio_snapshot_id else {}),
                             **({"previous_version": previous_version} if previous else {})},result)
            record_snapshot_successor(self.brain, conn, actor, previous, saved)
            return saved

    def explain(self, actor, version):
        saved = self.read(actor, version)
        if saved["kind"] != "period_schedule/v1":
            raise ValueError("schedule explanation requires a period schedule snapshot")
        return {"version": version, "status": saved["result"]["status"],
                "priority_of_attention": saved["result"]["priority_of_attention"],
                "execution_readiness": saved["result"]["execution_readiness"],
                "schedule": saved["result"].get("schedule", {}),
                "deferred": saved["result"].get("deferred", []),
                "search_method": saved["result"]["search_method"],
                "search_exact": saved["result"]["search_exact"],
                "search_limit": saved["result"]["search_limit"],
                "policy_version": saved["result"]["policy_version"],
                "policy_approval_status": saved["result"]["policy_approval_status"],
                "schedule_eligible": saved["result"]["schedule_eligible"],
                "escalation_required": saved["result"]["escalation_required"],
                **{key: saved["result"][key] for key in ("opportunities", "opportunity_search_limit")
                   if key in saved["result"]}}
