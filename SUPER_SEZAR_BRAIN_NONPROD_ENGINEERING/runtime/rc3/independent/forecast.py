"""Forecasting and scenario intelligence.

RC3-BRAIN-13: the delivered runtime could only project a constant demand
assumption.  There was no forecast object, no error metric, no backtest and no
versioned separation between a forecast and an actual result.

Design rules enforced here:
  * a forecast is never stored as an actual result (separate tables);
  * every forecast records its method, assumptions and backtest;
  * MAPE is left undefined (``None``) when any actual is zero rather than
    being silently reported as 0.0 or infinity;
  * selection of a method is by backtest error, not by preference.
"""
from decimal import Decimal, localcontext
import json
import math

METHODS = {"NAIVE", "MEAN", "MOVING_AVERAGE", "LINEAR_TREND"}


class ForecastError(ValueError):
    pass


def _dec(value):
    with localcontext() as context:
        context.prec = 50
        return Decimal(str(value))


def _series(points):
    if not isinstance(points, list) or len(points) < 1:
        raise ForecastError("at least one history point is required")
    cleaned = []
    for point in points:
        if not isinstance(point, dict) or set(point) != {"day", "value"}:
            raise ForecastError("each history point needs exactly {day, value}")
        day = point["day"]
        if not isinstance(day, str) or len(day) != 10:
            raise ForecastError("history day must be an ISO date")
        value = _dec(point["value"])
        if value < 0:
            raise ForecastError("demand history cannot be negative")
        cleaned.append((day, value))
    if len({day for day, _ in cleaned}) != len(cleaned):
        raise ForecastError("duplicate history date")
    return sorted(cleaned)


def _fit(method, values, horizon):
    """Return the horizon projection for a named method."""
    if method == "NAIVE":
        return [values[-1]] * horizon
    if method == "MEAN":
        mean = sum(values) / Decimal(len(values))
        return [mean] * horizon
    if method == "MOVING_AVERAGE":
        window = values[-3:] if len(values) >= 3 else values
        mean = sum(window) / Decimal(len(window))
        return [mean] * horizon
    if method == "LINEAR_TREND":
        n = len(values)
        if n < 2:
            return [values[-1]] * horizon
        xs = [Decimal(i) for i in range(n)]
        mean_x = sum(xs) / Decimal(n)
        mean_y = sum(values) / Decimal(n)
        denominator = sum((x - mean_x) ** 2 for x in xs)
        if denominator == 0:
            return [values[-1]] * horizon
        slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values)) / denominator
        return [mean_y + slope * (Decimal(n + step) - mean_x) for step in range(horizon)]
    raise ForecastError(f"unknown method: {method}")


def metrics(actual, predicted):
    """Return error metrics, refusing to fabricate MAPE when actuals are zero."""
    if len(actual) != len(predicted) or not actual:
        raise ForecastError("actual and predicted series must be non-empty and equal length")
    errors = [a - p for a, p in zip(actual, predicted)]
    n = len(errors)
    mae = sum(abs(e) for e in errors) / Decimal(n)
    rmse = (sum(e * e for e in errors) / Decimal(n)).sqrt()
    bias = sum(errors) / Decimal(n)
    mape = None
    if all(a != 0 for a in actual):
        mape = sum(abs(e) / abs(a) for e, a in zip(errors, actual)) / Decimal(n) * Decimal(100)
    return {"n": n,
            "mae": str(mae.quantize(Decimal("0.000001"))),
            "rmse": str(rmse.quantize(Decimal("0.000001"))),
            "bias": str(bias.quantize(Decimal("0.000001"))),
            "mape_percent": None if mape is None else str(mape.quantize(Decimal("0.000001"))),
            "mape_note": ("MAPE undefined: an actual value is zero"
                          if mape is None else None)}


def backtest(method, series, horizon):
    """Walk-forward backtest: fit on a prefix, score on the held-out tail."""
    if len(series) <= horizon:
        raise ForecastError("history is too short for the requested backtest horizon")
    values = [value for _, value in series]
    folds = 0
    total = Decimal(0)
    for cut in range(len(values) - horizon, len(values)):
        train = values[:cut]
        if len(train) < 2 and method == "LINEAR_TREND":
            continue
        predicted = _fit(method, train, 1)[0]
        total += abs(values[cut] - predicted)
        folds += 1
    if folds == 0:
        raise ForecastError("no backtest fold could be evaluated")
    return {"folds": folds, "walk_forward_mae": str((total / Decimal(folds)).quantize(Decimal("0.000001")))}


class Forecasting:
    def __init__(self, brain):
        self.brain = brain

    def create(self, actor, company, product, history, horizon_days,
               method="AUTO", assumptions=None):
        """Create a versioned forecast.  ``AUTO`` selects the best backtested method."""
        self.brain.require(actor, "operator", "reviewer")
        if not isinstance(company, str) or not company.strip():
            raise ForecastError("company required")
        if not isinstance(product, str) or not product.strip():
            raise ForecastError("product required")
        if type(horizon_days) is not int or not 1 <= horizon_days <= 366:
            raise ForecastError("horizon_days must be an integer in 1..366")
        series = _series(history)
        if method != "AUTO" and method not in METHODS:
            raise ForecastError(f"unknown method: {method}")
        candidates = sorted(METHODS) if method == "AUTO" else [method]

        scores = {}
        for name in candidates:
            try:
                scores[name] = backtest(name, series, horizon_days)
            except ForecastError as exc:
                scores[name] = {"error": str(exc)}
        usable = {k: v for k, v in scores.items() if "walk_forward_mae" in v}
        if not usable:
            raise ForecastError("no method passed backtest; a forecast would be unsupported")
        selected = (min(usable, key=lambda k: Decimal(usable[k]["walk_forward_mae"]))
                    if method == "AUTO" else method)
        values = [value for _, value in series]
        projected = _fit(selected, values, horizon_days)
        points = [{"step": step + 1, "forecast": str(value.quantize(Decimal("0.000001")))}
                  for step, value in enumerate(projected)]
        identifier = self.brain.uid()
        assumption_record = {
            "method": selected,
            "history_window": len(series),
            "history_from": series[0][0],
            "history_to": series[-1][0],
            "selection": ("backtest (lowest walk-forward MAE)" if method == "AUTO"
                          else "operator-selected"),
            "candidate_scores": scores,
            "operator_assumptions": assumptions or [],
            "status": "FORECAST — not an actual result",
        }
        with self.brain.db.transaction() as con:
            con.execute("INSERT INTO forecasts VALUES (?,?,?,?,?,?,?,?,?,'FORECAST',?,?)",
                        (identifier, company, product, selected, horizon_days,
                         self.brain.stable(assumption_record),
                         self.brain.stable(points), self.brain.stable(usable),
                         self.brain.stable(scores), actor, self.brain._now()))
            self.brain.event(con, actor, "forecast_create", identifier,
                             {"company": company, "product": product, "method": selected})
        return {"forecast_id": identifier, "method": selected, "horizon_days": horizon_days,
                "points": points, "metrics": usable, "all_candidates": scores,
                "assumptions": assumption_record, "status": "FORECAST"}

    def actualize(self, actor, forecast_id, observations):
        """Record actual results against a forecast and score the forecast."""
        self.brain.require(actor, "operator", "reviewer")
        row = self.brain.db.one("SELECT * FROM forecasts WHERE id=?", (forecast_id,))
        if row is None:
            raise ForecastError("unknown forecast")
        points = json.loads(row["points"])
        if not isinstance(observations, list) or len(observations) != len(points):
            raise ForecastError(f"expected {len(points)} observations, one per forecast step")
        actuals, predicted = [], []
        with self.brain.db.transaction() as con:
            for point, observation in zip(points, observations):
                if not isinstance(observation, dict) or set(observation) != {"day", "actual"}:
                    raise ForecastError("each observation needs exactly {day, actual}")
                actual = _dec(observation["actual"])
                if actual < 0:
                    raise ForecastError("actual demand cannot be negative")
                actuals.append(actual)
                predicted.append(_dec(point["forecast"]))
                con.execute("INSERT INTO forecast_actuals VALUES (?,?,?,?,?)",
                            (forecast_id, observation["day"], str(actual), actor,
                             self.brain._now()))
            scored = metrics(actuals, predicted)
            con.execute("UPDATE forecasts SET status='ACTUALIZED', metrics=? WHERE id=?",
                        (self.brain.stable({**(json.loads(row["metrics"]) or {}),
                                            "actual_vs_forecast": scored}), forecast_id))
            self.brain.event(con, actor, "forecast_actualize", forecast_id, scored)
        return {"forecast_id": forecast_id, "metrics": scored, "status": "ACTUALIZED",
                "forecast_points": [str(p) for p in predicted],
                "actual_values": [str(a) for a in actuals]}
