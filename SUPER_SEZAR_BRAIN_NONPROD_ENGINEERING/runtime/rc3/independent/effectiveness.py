"""Management effectiveness and organisational performance intelligence.

RC3-BRAIN-15: KPI movement alone was not distinguishable from management
effectiveness because there was no objective, no context and no expectation.

An assessment here always reports three separate things:
  * the observed movement of the KPI (descriptive);
  * the expected-versus-actual outcome;
  * an effectiveness verdict that refuses to attribute causality.
"""
from decimal import Decimal, localcontext
import json

DIRECTIONS = {"HIGHER_IS_BETTER", "LOWER_IS_BETTER"}


class EffectivenessError(ValueError):
    pass


def _dec(value):
    with localcontext() as context:
        context.prec = 50
        return Decimal(str(value))


class Effectiveness:
    def __init__(self, brain):
        self.brain = brain

    def define(self, actor, company, name, kpi, unit, target, direction,
               period_start, period_end, context_evidence):
        self.brain.require(actor, "operator", "reviewer")
        if not all(isinstance(value, str) and value.strip()
                   for value in (company, name, kpi, unit)):
            raise EffectivenessError("company, name, kpi and unit are required")
        if direction not in DIRECTIONS:
            raise EffectivenessError(f"unknown direction: {direction}")
        if not (isinstance(period_start, str) and isinstance(period_end, str)
                and len(period_start) == 10 and len(period_end) == 10
                and period_end >= period_start):
            raise EffectivenessError("a valid period_start/period_end is required")
        target_value = _dec(target)
        # Context is mandatory: a KPI without recorded context cannot be used to
        # claim effectiveness.
        if (not isinstance(context_evidence, list) or not context_evidence):
            raise EffectivenessError("context evidence is required to interpret a KPI")
        with self.brain.db.transaction() as con:
            for evidence_id in context_evidence:
                if con.execute("SELECT 1 FROM evidence WHERE id=?",
                               (evidence_id,)).fetchone() is None:
                    raise EffectivenessError(f"unknown context evidence: {evidence_id}")
            identifier = self.brain.uid()
            con.execute("INSERT INTO objectives VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (identifier, company, name, kpi, unit, str(target_value),
                         direction, period_start, period_end, actor,
                         self.brain.stable(context_evidence), self.brain._now()))
            self.brain.event(con, actor, "objective_define", identifier,
                             {"company": company, "kpi": kpi})
        return {"objective_id": identifier, "target": str(target_value),
                "direction": direction}

    def measure(self, actor, objective_id, day, value, evidence_id=None):
        self.brain.require(actor, "operator")
        row = self.brain.db.one("SELECT * FROM objectives WHERE id=?", (objective_id,))
        if row is None:
            raise EffectivenessError("unknown objective")
        if not (isinstance(day, str) and len(day) == 10):
            raise EffectivenessError("measurement day must be an ISO date")
        if not row["period_start"] <= day <= row["period_end"]:
            raise EffectivenessError("measurement falls outside the defined period")
        measured = _dec(value)
        with self.brain.db.transaction() as con:
            if evidence_id is not None:
                if con.execute("SELECT 1 FROM evidence WHERE id=?",
                               (evidence_id,)).fetchone() is None:
                    raise EffectivenessError(f"unknown evidence: {evidence_id}")
            con.execute("INSERT INTO objective_measures(objective_id,day,value,evidence_id,"
                        "recorded_by,recorded_at) VALUES (?,?,?,?,?,?)",
                        (objective_id, day, str(measured), evidence_id, actor,
                         self.brain._now()))
            self.brain.event(con, actor, "objective_measure", objective_id,
                             {"day": day, "value": str(measured)})
        return {"objective_id": objective_id, "day": day, "value": str(measured)}

    def assess(self, actor, objective_id):
        """Assess outcomes.  Deliberately separates observation from attribution."""
        self.brain.require(actor, "operator", "reviewer", "auditor")
        row = self.brain.db.one("SELECT * FROM objectives WHERE id=?", (objective_id,))
        if row is None:
            raise EffectivenessError("unknown objective")
        measures = self.brain.db.all(
            "SELECT day,value,evidence_id FROM objective_measures WHERE objective_id=? "
            "ORDER BY day", (objective_id,))
        if not measures:
            return {"objective_id": objective_id, "verdict": "INSUFFICIENT",
                    "reason": "no measurements recorded", "observations": []}
        target = _dec(row["target"])
        higher = row["direction"] == "HIGHER_IS_BETTER"
        series = []
        with localcontext() as context:
            context.prec = 50
            for measure in measures:
                value = _dec(measure["value"])
                gap = (value - target) if higher else (target - value)
                series.append({"day": measure["day"], "value": str(value),
                               "gap_to_target": str(gap),
                               "on_target": gap >= 0,
                               "evidence_id": measure["evidence_id"]})
            first, last = _dec(measures[0]["value"]), _dec(measures[-1]["value"])
            movement = last - first
            reached = (last >= target) if higher else (last <= target)
            # Variance against target at the final measurement.
            variance = (last - target) if higher else (target - last)
        improved = movement > 0 if higher else movement < 0
        return {
            "objective_id": objective_id,
            "kpi": row["kpi"], "unit": row["unit"], "target": str(target),
            "direction": row["direction"],
            "measurements": len(series),
            "observations": series,
            "observed_movement": str(movement),
            "target_reached": reached,
            "variance_to_target": str(variance),
            "outcome": "TARGET_MET" if reached else "TARGET_MISSED",
            "trend": "IMPROVING" if improved else ("FLAT" if movement == 0 else "DETERIORATING"),
            "effectiveness": ("NOT_ESTABLISHED" if not reached and improved
                              else ("SUPPORTED" if reached else "NOT_EVIDENCED")),
            "attribution": ("KPI movement alone does not establish management effectiveness; "
                            "recorded context evidence is required for causal claims"),
            "context_evidence": json.loads(row["context_evidence"]),
        }
