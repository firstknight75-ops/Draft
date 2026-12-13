"""Evidence-backed comparisons for the first independent runtime."""
from decimal import Decimal, localcontext

from .data import decimal_string, fingerprint
from .authority import require_authority


class Analytics:
    def __init__(self, brain):
        self.brain = brain

    def compare(self, actor, kind, evidence_ids):
        """Summarize dated performance or market observations for one product."""
        self.brain.require(actor, "operator", "auditor")
        if kind not in ("outcome", "market"):
            raise ValueError("unsupported comparison kind")
        if (not isinstance(evidence_ids, list) or not evidence_ids or
            any(not isinstance(value, str) for value in evidence_ids) or
            len(set(evidence_ids)) != len(evidence_ids)):
            raise ValueError("expected distinct evidence identifiers")
        with self.brain.db.transaction() as connection:
            evidence = [self.brain.evidence(connection, key, kind) for key in evidence_ids]
            for item in evidence:
                require_authority(self.brain, connection, item, kind)
        if len({(row["data"]["company"], row["data"]["product"]) for row in evidence}) != 1:
            raise ValueError("comparison requires one company and product")
        with localcontext() as context:
            context.prec = 50
            if kind == "market":
                return self._market(evidence)
            return self._performance(evidence)

    @staticmethod
    def _performance(evidence):
        observations = sorted(evidence, key=lambda row: row["data"]["day"])
        if len({row["data"]["day"] for row in observations}) != len(observations):
            raise ValueError("multiple results for one observation date")
        series = [
            {"day": row["data"]["day"], "expected": row["data"]["expected"],
             "actual": row["data"]["actual"],
             "variance": str(Decimal(row["data"]["actual"]) - Decimal(row["data"]["expected"])),
             "evidence_id": row["id"]}
            for row in observations
        ]
        return {"series": series, "basis": fingerprint(observations),
                "interpretation": "descriptive variance; attribution requires causal evidence"}

    @staticmethod
    def _market(evidence):
        data = [row["data"] for row in evidence]
        if len({(row["day"], row["currency"]) for row in data}) != 1:
            raise ValueError("market comparison requires a common currency and observation day")
        if len({row["competitor"] for row in data}) != len(data):
            raise ValueError("multiple records for one competitor")
        series = sorted(zip(data, evidence), key=lambda pair: Decimal(pair[0]["price"]))
        return {"low": series[0][0]["price"], "high": series[-1][0]["price"],
                "spread": str(Decimal(series[-1][0]["price"]) - Decimal(series[0][0]["price"])),
                "currency": data[0]["currency"], "records": evidence,
                "confidence": "operator-supplied external observations; source not authenticated"}

    def scenarios(self, actor, evidence_id, daily_demand, days):
        """Deterministic demand scenarios over one validated inventory observation."""
        self.brain.require(actor, "operator", "auditor")
        if (type(days) is not int or not 1 <= days <= 366 or
            not isinstance(daily_demand, list) or not 1 <= len(daily_demand) <= 20):
            raise ValueError("provide 1–20 demand assumptions and a 1–366 day horizon")
        evidence = self.brain.evidence(self.brain.db.connection, evidence_id, "inventory")
        require_authority(self.brain, self.brain.db.connection, evidence, "inventory")
        with localcontext() as context:
            context.prec = 50
            stock = Decimal(evidence["data"]["on_hand"])
            scenarios = []
            for value in daily_demand:
                assumed = decimal_string(value)
                projected = Decimal(assumed) * days
                scenarios.append({"daily_demand_assumption": assumed, "forecast": str(projected),
                                  "uncovered_demand": str(max(Decimal(0), projected - stock))})
        return {"horizon_days": days, "scenarios": scenarios, "evidence_id": evidence_id,
                "status": "SCENARIO", "limitations": ["constant demand, no replenishment"]}

    def market_trend(self, actor, evidence_ids):
        """Compare a competitor's supplied price observations over time."""
        self.brain.require(actor, "operator", "auditor")
        if (not isinstance(evidence_ids, list) or len(evidence_ids) < 2
                or any(not isinstance(key, str) for key in evidence_ids)
                or len(set(evidence_ids)) != len(evidence_ids)):
            raise ValueError("provide two or more distinct price observations")
        with self.brain.db.transaction() as connection:
            observations = [self.brain.evidence(connection, key, "market") for key in evidence_ids]
            for item in observations:
                require_authority(self.brain, connection, item, "market")
        context = {(row["data"]["company"], row["data"]["product"],
                    row["data"]["competitor"], row["data"]["currency"]) for row in observations}
        if len(context) != 1 or len({row["data"]["day"] for row in observations}) != len(observations):
            raise ValueError("observations must cover distinct dates for one competitor, product and currency")
        observations.sort(key=lambda row: row["data"]["day"])
        with localcontext() as arithmetic:
            arithmetic.prec = 64
            first = Decimal(observations[0]["data"]["price"])
            last = Decimal(observations[-1]["data"]["price"])
            change = str(last - first)
        return {"series": [{"day": row["data"]["day"], "price": row["data"]["price"],
                            "evidence_id": row["id"], "lineage": row["lineage"]["price"]}
                           for row in observations], "currency": observations[0]["data"]["currency"],
                "change": change, "direction": "UP" if last > first else "DOWN" if last < first else "FLAT",
                "basis": "operator-supplied observations; source authority not verified"}
