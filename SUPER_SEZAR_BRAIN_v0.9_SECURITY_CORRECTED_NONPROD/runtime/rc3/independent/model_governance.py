"""Forecast model promotion independent from decision policy, skills and knowledge."""
from decimal import Decimal
import json

from .reconciliation import require_objects_current
from .data import fingerprint, stable
from .forecast import Forecasts


class ForecastGovernance:
    def __init__(self, brain):
        self.brain = brain

    def _scoped(self):
        if self.brain.company is None:
            raise PermissionError("model governance requires company scope")

    @staticmethod
    def _forecast(connection, version):
        row = connection.execute("SELECT body FROM forecast_versions WHERE id=?", (version,)).fetchone()
        if row is None:
            raise ValueError("unknown forecast")
        body = json.loads(row["body"])
        if fingerprint(body) != version:
            raise ValueError("forecast integrity check failed")
        return body

    @staticmethod
    def _active(conn, scope):
        row = conn.execute("SELECT proposal_id FROM active_forecast_models WHERE scope=?", (scope,)).fetchone()
        return row["proposal_id"] if row else None

    def propose(self, actor, baseline_version, challenger_version):
        self.brain.require(actor, "operator")
        self._scoped()
        with self.brain.db.transaction() as conn:
            baseline = self._forecast(conn, baseline_version)
            challenger = self._forecast(conn, challenger_version)
            self.brain.check_company(baseline["subject"][0])
            kind = baseline.get("series_kind", "demand_actual")
            if (challenger.get("series_kind", "demand_actual") != kind
                    or any(challenger[key] != baseline[key] for key in ("subject", "window", "history", "training_end"))
                    or len(challenger["forecast"]) != len(baseline["forecast"])
                    or challenger["model"] == baseline["model"]):
                raise ValueError("models must have comparable series, inputs and validation")
            old, new = baseline["backtest"], challenger["backtest"]
            if new["count"] < 3 or old["count"] != new["count"] or (
                Decimal(new["mae"]) >= Decimal(old["mae"]) or Decimal(new["rmse"]) > Decimal(old["rmse"])
            ):
                raise ValueError("insufficient backtest or challenger failed the promotion criteria")
            # MAPE is an explicit acceptance condition alongside MAE/RMSE (spec D07). When any
            # scoring window had a zero actual, MAPE is unavailable and promotion cannot be proven.
            if new["mape_percent"] is None or old["mape_percent"] is None or (
                Decimal(new["mape_percent"]) > Decimal(old["mape_percent"])
            ):
                raise ValueError("challenger MAPE is unavailable or worse than the baseline")
            Forecasts(self.brain)._observations(conn, baseline["history"], kind)
            scope = stable([kind, baseline["subject"]])
            active = self._active(conn, scope)
            selected = self._proposal(conn, active)[1] if active else None
            active_model = selected["model"] if selected else "moving-average-daily/v1"
            if baseline["model"] != active_model or (selected and baseline["window"] != selected["window"]):
                raise ValueError("the baseline model is not the currently selected model")
            artifact = {"company": self.brain.company, "kind": kind, "subject": baseline["subject"],
                        "baseline_version": baseline_version, "challenger_version": challenger_version,
                        "model": challenger["model"], "window": challenger["window"], "baseline_metrics": old, "challenger_metrics": new,
                        "supersedes": active, "owner": actor, "method": "equal-window-historical-comparison/v1"}
            proposal = fingerprint(artifact)
            inserted = conn.execute("INSERT OR IGNORE INTO forecast_model_proposals VALUES (?,?,?,?,?,'PROPOSED',NULL)",
                                    (proposal, actor, scope, active, stable(artifact)))
            if inserted.rowcount:
                self.brain.event(conn, actor, "forecast_model_propose", proposal, {"model": artifact["model"]})
            return {"proposal": proposal, **artifact}

    def change(self, actor, proposal, action):
        self.brain.require(actor, "reviewer")
        self._scoped()
        transitions = {"approve": ("PROPOSED", "APPROVED"), "publish": ("APPROVED", "ACTIVE"),
                       "rollback": ("ACTIVE", "ROLLED_BACK")}
        if action not in transitions:
            raise ValueError("invalid model governance action")
        with self.brain.db.transaction() as conn:
            row, artifact = self._proposal(conn, proposal)
            self.brain.check_company(artifact["company"])
            if row["owner"] == actor or row["state"] != transitions[action][0]:
                raise ValueError("independent reviewer and valid transition required")
            active = self._active(conn, row["scope"])
            expected = proposal if action == "rollback" else row["supersedes"]
            if active != expected:
                raise ValueError("forecast model baseline has changed")
            if action == "publish":
                challenger = self._forecast(conn, artifact["challenger_version"])
                Forecasts(self.brain)._observations(conn, challenger["history"], artifact["kind"])
                conn.execute("INSERT INTO active_forecast_models VALUES (?,?) ON CONFLICT(scope)"
                             " DO UPDATE SET proposal_id=excluded.proposal_id", (row["scope"], proposal))
            if action == "rollback":
                if row["supersedes"]:
                    conn.execute("UPDATE active_forecast_models SET proposal_id=? WHERE scope=?",
                                 (row["supersedes"], row["scope"]))
                else:
                    conn.execute("DELETE FROM active_forecast_models WHERE scope=?", (row["scope"],))
            state = transitions[action][1]
            conn.execute("UPDATE forecast_model_proposals SET state=?,reviewer=? WHERE id=?", (state, actor, proposal))
            self.brain.event(conn, actor, "forecast_model_" + action, proposal, {"state": state})
            return {"proposal": proposal, "state": state}

    def operational(self, actor, evidence_ids, window, horizon, kind="demand_actual"):
        self.brain.require(actor, "operator")
        self._scoped()
        if kind not in ("demand_actual", "business_actual"):
            raise ValueError("invalid forecast series kind")
        forecasts = Forecasts(self.brain)
        with self.brain.db.transaction() as conn:
            _, _, _, subject = forecasts._observations(conn, evidence_ids, kind)
            active = self._active(conn, stable([kind, list(subject)]))
            artifact = self._proposal(conn, active)[1] if active else None
            require_objects_current(conn, active)
            model = artifact["model"] if artifact else "moving-average-daily/v1"
            if artifact and window != artifact["window"]:
                raise ValueError("use the approved model window")
            return {**forecasts._create(conn, actor, evidence_ids, window, horizon, model, kind,
                                        selection=active), "model_publication": active}

    @staticmethod
    def _proposal(connection, proposal):
        row = connection.execute("SELECT * FROM forecast_model_proposals WHERE id=?", (proposal,)).fetchone()
        if row is None:
            raise ValueError("unknown forecast model proposal")
        artifact = json.loads(row["artifact"])
        if fingerprint(artifact) != proposal or artifact["supersedes"] != row["supersedes"] or (
            artifact["owner"] != row["owner"] or stable([artifact["kind"], artifact["subject"]]) != row["scope"]
        ):
            raise ValueError("model publication integrity check failed")
        return row, artifact
