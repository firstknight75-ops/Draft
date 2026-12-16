"""Immutable daily demand forecasts, walk-forward backtesting and actual comparison."""
from datetime import date, timedelta
from decimal import Decimal, localcontext
import json

from rc3.util import now_iso
from .reconciliation import attest_recalculation, require_objects_current
from .data import fingerprint, stable
from .authority import require_authority


def errors(pairs):
    if not pairs:
        return {"count": 0, "mae": None, "rmse": None, "mape_percent": None, "mape_count": 0}
    deviations = [predicted - actual for predicted, actual in pairs]
    percentages = [abs((predicted - actual) / actual) * 100
                   for predicted, actual in pairs if actual != 0]
    return {"count": len(pairs), "mae": str(sum(map(abs, deviations)) / len(pairs)),
            "rmse": str((sum(delta * delta for delta in deviations) / len(pairs)).sqrt()),
            "mape_percent": str(sum(percentages) / len(percentages)) if percentages else None,
            "mape_count": len(percentages)}


MODELS = {"moving-average-daily/v1", "linear-trend-daily/v1", "weekly-seasonal-naive/v1"}


def predict(model, training, offset):
    if model == "moving-average-daily/v1":
        return sum(training) / len(training)
    if model == "weekly-seasonal-naive/v1":
        return training[-7 + (offset - 1) % 7]
    count = len(training)
    mean_x = Decimal(count - 1) / 2
    mean_y = sum(training) / count
    variance = sum((i - mean_x) ** 2 for i in range(count))
    slope = sum((i - mean_x) * (value - mean_y) for i, value in enumerate(training)) / variance
    return max(Decimal(0), mean_y + slope * (count - 1 + offset - mean_x))


class Forecasts:
    def __init__(self, brain):
        self.brain = brain

    def _observations(self, connection, ids, kind="demand_actual"):
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 3660
                or any(not isinstance(key, str) for key in ids) or len(set(ids)) != len(ids)):
            raise ValueError("expected distinct demand evidence identifiers")
        rows = [self.brain.evidence(connection, key, kind) for key in ids]
        for row in rows:
            require_authority(self.brain, connection, row, kind)
            self.brain.check_company(row["data"]["company"])
        rows.sort(key=lambda row: row["data"]["day"])
        keys = ("company", "product") if kind == "demand_actual" else ("company", "product", "metric", "unit")
        if kind == "entity_observation":
            keys = ("company", "entity_type", "entity_id", "metric", "unit", "currency")
        subjects = {tuple(row["data"][key] for key in keys) for row in rows}
        days = [date.fromisoformat(row["data"]["day"]) for row in rows]
        if len(subjects) != 1 or len(set(days)) != len(days):
            raise ValueError("expected unique dates for one company and product")
        values = [Decimal(row["data"]["observed_value" if kind == "entity_observation" else "units"])
                  for row in rows]
        return days, values, rows, subjects.pop()

    def create(self, actor, evidence_ids, window, horizon, model="moving-average-daily/v1",
               kind="demand_actual"):
        self.brain.require(actor, "operator")
        with self.brain.db.transaction() as connection:
            return self._create(connection, actor, evidence_ids, window, horizon, model, kind)

    def _create(self, connection, actor, evidence_ids, window, horizon, model, kind, selection=None):
        if type(window) is not int or not 1 <= window <= 90 or type(horizon) is not int or not 1 <= horizon <= 90:
            raise ValueError("invalid window or horizon")
        if model not in MODELS or kind not in ("demand_actual", "business_actual", "entity_observation"):
            raise ValueError("unknown forecast model or series kind")
        if (model == "linear-trend-daily/v1" and window < 2
                or model == "weekly-seasonal-naive/v1" and window != 7):
            raise ValueError("linear trend requires at least 2 days; weekly seasonal requires window 7")
        with localcontext() as arithmetic:
            arithmetic.prec = 64
            days, values, rows, subject = self._observations(connection, evidence_ids, kind)
            if kind == "entity_observation" and model == "linear-trend-daily/v1":
                raise ValueError("nonnegative linear model is not supported for general entity observations")
            if len(days) < window + 1 or any((b - a).days != 1 for a, b in zip(days, days[1:])):
                raise ValueError("need consecutive history with at least one backtest observation")
            if (date.max - days[-1]).days < horizon:
                raise ValueError("forecast exceeds the supported calendar")
            backtest = [(predict(model, values[i-window:i], 1), values[i]) for i in range(window, len(values))]
            forecast = {"model": model, "status": "FORECAST", "subject": list(subject),
                        "training_end": days[-1].isoformat(), "window": window,
                        "history": [row["id"] for row in rows],
                        "limitations": ["constant projected level", "no causal or seasonal adjustment",
                                        "backtest is one step ahead", "zero actuals excluded from MAPE"],
                        "backtest": errors(backtest),
                        "forecast": [{"day": (days[-1] + timedelta(days=offset)).isoformat(),
                                      "units": str(predict(model, values[-window:], offset))} for offset in range(1, horizon + 1)]}
            if model != "moving-average-daily/v1":
                forecast["limitations"] = ["backtest is one step ahead", "no causal adjustment",
                                           "zero actuals excluded from MAPE"]
            if kind != "demand_actual":
                forecast["series_kind"] = kind
            if selection is not None:
                forecast["model_publication"] = selection
            version = fingerprint(forecast)
            stored = connection.execute("INSERT OR IGNORE INTO forecast_versions VALUES (?,?,?)",
                                        (version, stable(forecast), now_iso()))
            if stored.rowcount:
                self.brain.event(connection, actor, "forecast_create", version, {"horizon": horizon})
            attest_recalculation(self.brain, connection, actor, "forecast", version, forecast)
        return {"version": version, **forecast}

    def read(self, actor, version):
        self.brain.require(actor, "operator", "auditor")
        row = self.brain.db.one("SELECT body FROM forecast_versions WHERE id=?", (version,))
        if row is None:
            raise ValueError("unknown forecast")
        body = json.loads(row["body"])
        if fingerprint(body) != version:
            raise ValueError("forecast integrity check failed")
        self.brain.check_company(body["subject"][0])
        return {"version": version, **body}

    def score(self, actor, version, evidence_ids):
        self.brain.require(actor, "operator", "auditor")
        with self.brain.db.transaction() as connection:
            return self._score(connection, version, evidence_ids)

    def _score(self, connection, version, evidence_ids):
        stored = connection.execute("SELECT body FROM forecast_versions WHERE id=?", (version,)).fetchone()
        if stored is None:
            raise ValueError("unknown forecast version")
        forecast = json.loads(stored["body"])
        if fingerprint(forecast) != version:
            raise ValueError("forecast integrity check failed")
        self.brain.check_company(forecast["subject"][0])
        require_objects_current(connection, version)
        days, values, rows, subject = self._observations(
            connection, evidence_ids, forecast.get("series_kind", "demand_actual"))
        predictions = {entry["day"]: Decimal(entry["units"]) for entry in forecast["forecast"]}
        if list(subject) != forecast["subject"] or any(day.isoformat() not in predictions for day in days):
            raise ValueError("actuals must match forecast horizon and subject")
        matched = [(predictions[day.isoformat()], value) for day, value in zip(days, values)]
        return {"version": version, "actual_evidence_ids": [row["id"] for row in rows],
                "unmatched_forecast_days": len(predictions) - len(matched), "metrics": errors(matched)}
