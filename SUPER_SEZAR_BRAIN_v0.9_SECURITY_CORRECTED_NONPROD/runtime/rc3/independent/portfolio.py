"""Bounded, exact portfolio selection over one declared resource horizon."""
from decimal import Decimal, localcontext
from graphlib import CycleError, TopologicalSorter

from .data import fingerprint
from .intelligence import Intelligence, number, snapshot


class Portfolio(Intelligence):
    def evaluate(self, actor, company, horizon, unit, capacity, decisions, conflicts):
        self._scope(actor, company)
        if any(not isinstance(value, str) or not value.strip() for value in (horizon, unit)):
            raise ValueError("horizon and common value unit are required")
        if not isinstance(capacity, dict) or not capacity or not isinstance(decisions, dict) or not 1 <= len(decisions) <= 16:
            raise ValueError("expected resource capacity and 1 to 16 decisions")
        if not isinstance(conflicts, list):
            raise ValueError("expected a list of mutually exclusive pairs")
        with self.brain.db.transaction() as conn, localcontext() as ctx:
            ctx.prec = 64
            graph, values, attention, demand = {}, {}, {}, {}
            limits = {key: number(value) for key, value in capacity.items()}
            for key, row in sorted(decisions.items()):
                if not isinstance(row, dict) or row.keys() != {
                    "value", "attention", "resources", "requires", "evidence_ids"
                } or not isinstance(row["resources"], dict) or row["resources"].keys() - limits.keys():
                    raise ValueError("invalid portfolio decision")
                if not isinstance(row["requires"], list) or any(
                    not isinstance(dep, str) or dep not in decisions for dep in row["requires"]
                ):
                    raise ValueError("unknown prerequisite")
                self._evidence(conn, row["evidence_ids"])
                graph[key] = set(row["requires"])
                values[key] = number(row["value"], signed=True)
                attention[key] = number(row["attention"])
                demand[key] = {r: number(row["resources"].get(r, 0)) for r in limits}
            exclusions = set()
            for pair in conflicts:
                if (not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]
                        or any(not isinstance(key, str) or key not in decisions for key in pair)):
                    raise ValueError("invalid conflict pair")
                exclusions.add(tuple(sorted(pair)))
            attention_order = sorted(graph, key=lambda key: (-attention[key], key))
            inputs = {"horizon": horizon, "unit": unit, "capacity": capacity,
                      "decisions": decisions, "conflicts": sorted(map(list, exclusions)),
                      "policy": "exact-additive-resource-envelope/v1"}
            try:
                order = tuple(TopologicalSorter({k: sorted(v) for k, v in graph.items()}).static_order())
            except CycleError as exc:
                return snapshot(self.brain, conn, actor, "portfolio/v1", company, inputs,
                                {"status": "BLOCKED_DEPENDENCY_CYCLE", "cycle": exc.args[1],
                                 "attention_order": attention_order})
            keys = sorted(decisions)
            best = (Decimal(0), ())
            with_decision = dict.fromkeys(keys)
            without_decision = dict.fromkeys(keys)
            for mask in range(1 << len(keys)):
                selected = tuple(key for index, key in enumerate(keys) if mask & (1 << index))
                chosen = set(selected)
                if (any(graph[key] - chosen for key in chosen)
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
                opportunities[key] = {"with": self._bundle(yes), "without": self._bundle(no),
                                      "opportunity_cost": str(max(Decimal(0), no[0] - yes[0])) if yes else None,
                                      "net_value_of_inclusion": str(yes[0] - no[0]) if yes else None,
                                      "reason": None if yes else "NO_FEASIBLE_ALLOCATION_WITH_DECISION"}
            return snapshot(self.brain, conn, actor, "portfolio/v1", company, inputs,
                            {"status": "REVIEW_REQUIRED", "attention_order": attention_order,
                             "allocation": self._bundle(best),
                             "dependency_order": [key for key in order if key in best[1]],
                             "deferred": {key: ("NO_FEASIBLE_ALLOCATION_WITH_DECISION" if with_decision[key] is None
                                                else "NOT_SELECTED_BY_VALUE_AND_TIE_BREAK")
                                          for key in keys if key not in best[1]},
                             "opportunities": opportunities, "input_fingerprint": fingerprint(inputs)})

    @staticmethod
    def _better(option, previous):
        return previous is None or (-option[0], option[1]) < (-previous[0], previous[1])

    @staticmethod
    def _bundle(option):
        return {"value": str(option[0]), "decisions": list(option[1])} if option else None
