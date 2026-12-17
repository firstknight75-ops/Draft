"""Deterministic, evidence-governed market intelligence over immutable market observations."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, localcontext

from .authority import require_authority
from .data import decimal_string, fingerprint
from .intelligence import Intelligence, snapshot


class MarketIntelligence:
    """Market analysis. It describes evidence and never recommends or executes pricing."""

    KIND = "market_intelligence/v1"
    DIMENSIONS = ("currency", "region", "channel", "unit", "pack_size")

    def __init__(self, brain):
        self.brain = brain

    @staticmethod
    def _date(value, name):
        try:
            parsed = date.fromisoformat(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(name + " must be an ISO date") from exc
        if parsed.isoformat() != value:
            raise ValueError(name + " must be an ISO date")
        return parsed

    @staticmethod
    def _decimal(value, name):
        if type(value) is int:
            value = str(value)
        if not isinstance(value, str):
            raise ValueError(name + " must be an exact decimal string or integer")
        try:
            result = Decimal(decimal_string(value))
        except Exception as exc:
            raise ValueError(name + " must be an exact decimal") from exc
        if not result.is_finite():
            raise ValueError(name + " must be finite")
        return result

    def _load(self, actor, company, product, evidence_ids, as_of, max_age_days=30):
        self.brain.require(actor, "operator", "auditor")
        if not isinstance(company, str) or not company.strip() or not isinstance(product, str) or not product.strip():
            raise ValueError("company and product are required")
        anchor = self._date(as_of, "as_of")
        if max_age_days is not None and (type(max_age_days) is not int or not 0 <= max_age_days <= 30):
            raise ValueError("max_age_days must be between 0 and 30")
        if (not isinstance(evidence_ids, list) or not 1 <= len(evidence_ids) <= 10000
                or any(not isinstance(key, str) or not key for key in evidence_ids)
                or len(set(evidence_ids)) != len(evidence_ids)):
            raise ValueError("distinct market observation evidence_ids are required")
        if self.brain.company is None:
            raise PermissionError("Market Intelligence requires a company-bound deployment")
        self.brain.check_company(company)
        eligible, excluded = [], defaultdict(int)
        with self.brain.db.transaction() as connection:
            for key in sorted(evidence_ids):
                try:
                    row = self.brain.evidence(connection, key, "market_observation")
                except ValueError as exc:
                    if "unresolved ingestion conflict" in str(exc):
                        excluded["UNRESOLVED_CONFLICT"] += 1
                        continue
                    raise
                require_authority(self.brain, connection, row, "market_observation")
                data = row["data"]
                if data["company"] != company or data["product"] != product:
                    raise ValueError("all market evidence must belong to the requested company and product")
                observed_day = self._date(data["day"], "evidence day")
                age = (anchor - observed_day).days
                if age < 0:
                    excluded["FUTURE"] += 1
                    continue
                if max_age_days is not None and age > max_age_days:
                    excluded["STALE"] += 1
                    continue
                eligible.append(row)
        return eligible, dict(sorted(excluded.items())), anchor

    @classmethod
    def _dimensions(cls, currency, region, channel, unit, pack_size):
        if not all(isinstance(value, str) and value.strip()
                   for value in (currency, region, channel, unit)):
            raise ValueError("currency, region, channel and unit are required comparison dimensions")
        pack = cls._decimal(pack_size, "pack_size")
        if pack <= 0:
            raise ValueError("pack_size must be positive")
        return (currency, region, channel, unit, format(pack.normalize(), "f")), pack

    @staticmethod
    def _authority_status(records):
        if records and all(row.get("signed_export") for row in records):
            return "REGISTERED_SIGNED_EXPORT_SIGNATURES; CONTENT_TRUTH_NOT_INDEPENDENTLY_VERIFIED"
        return "OPERATOR_SUPPLIED; SOURCE_NOT_INDEPENDENTLY_AUTHENTICATED"

    @staticmethod
    def _context(data, currency, region, channel, unit, pack_size):
        return (data["currency"], data["region"], data["channel"], data["unit"], data["pack_size"]) == (
            currency, region, channel, unit, pack_size
        )

    @staticmethod
    def _median(values):
        ordered = sorted(values)
        count = len(ordered)
        if not count:
            return None
        middle = count // 2
        return ordered[middle] if count % 2 else (ordered[middle - 1] + ordered[middle]) / Decimal(2)

    @staticmethod
    def _pct(numerator, denominator):
        if denominator == 0:
            return None
        with localcontext() as context:
            context.prec = 64
            return format(numerator * Decimal(100) / denominator, "f")

    def _save(self, actor, company, operation, inputs, result):
        with self.brain.db.transaction() as connection:
            return snapshot(self.brain, connection, actor, self.KIND, company,
                            {"operation": operation, **inputs}, result)

    def market_position(self, actor, company, product, evidence_ids, as_of, currency,
                        region, channel, unit, pack_size, max_age_days=30):
        eligible, excluded, anchor = self._load(actor, company, product, evidence_ids, as_of, max_age_days)
        context, pack = self._dimensions(currency, region, channel, unit, pack_size)
        matched, mismatch = [], 0
        for row in eligible:
            if self._context(row["data"], *context):
                matched.append(row)
            else:
                mismatch += 1
        company_rows = [r for r in matched if r["data"]["seller_type"] == "COMPANY"
                        and r["data"]["seller"] == company]
        if not company_rows:
            raise ValueError("a current company-price observation is required for the selected market dimensions")
        company_day = max(r["data"]["day"] for r in company_rows)
        own = [r for r in company_rows if r["data"]["day"] == company_day]
        if len(own) != 1:
            raise ValueError("conflicting company-price observations on the latest day")
        own_price = Decimal(own[0]["data"]["price"])
        by_seller = defaultdict(list)
        competitor_rows = [r for r in matched if r["data"]["seller_type"] == "COMPETITOR"]
        for row in competitor_rows:
            by_seller[row["data"]["seller"]].append(row)
        latest = {}
        for seller, rows in by_seller.items():
            days = [r["data"]["day"] for r in rows]
            if len(days) != len(set(days)):
                raise ValueError("unresolved duplicate or conflicting competitor observation")
            latest[seller] = max(rows, key=lambda r: (r["data"]["day"], r["id"]))
        prices = sorted(Decimal(r["data"]["price"]) for r in latest.values())
        median = self._median(prices)
        with localcontext() as context:
            context.prec = 64
            mean = sum(prices, Decimal(0)) / Decimal(len(prices)) if prices else None
        rank = 1 + sum(1 for value in prices if value < own_price)
        all_prices = sorted(prices + [own_price])
        result = {
            "contract": "brain.market-position/v1",
            "evidence_authority": self._authority_status(matched),
            "product": product, "as_of": anchor.isoformat(), "dimensions": {
                "currency": currency, "region": region, "channel": channel, "unit": unit,
                "pack_size": format(pack.normalize(), "f")},
            "company_price": {"seller": company, "price": str(own_price),
                              "day": own[0]["data"]["day"], "age_days": (anchor - self._date(own[0]["data"]["day"], "company day")).days,
                              "evidence_id": own[0]["id"], "lineage": own[0]["lineage"]},
            "freshness": {"company_age_days": (anchor - self._date(own[0]["data"]["day"], "company day")).days,
                          "oldest_competitor_age_days": max(
                              ((anchor - self._date(r["data"]["day"], "competitor day")).days
                               for r in latest.values()), default=None),
                          "max_age_days": max_age_days},
            "competitor_count": len(prices), "competitors": [
                {"seller": seller, "price": str(Decimal(row["data"]["price"])),
                 "day": row["data"]["day"],
                 "age_days": (anchor - self._date(row["data"]["day"], "competitor day")).days,
                 "evidence_id": row["id"], "lineage": row["lineage"]}
                for seller, row in sorted(latest.items())],
            "market_statistics": {
                "low": str(prices[0]) if prices else None,
                "high": str(prices[-1]) if prices else None,
                "median": str(median) if median is not None else None,
                "mean": str(mean) if mean is not None else None,
                "mean_method": "arithmetic mean; equal weight per competitor"},
            "price_gap": {
                "absolute_vs_median": str(own_price - median) if median is not None else None,
                "percent_vs_median": self._pct(own_price - median, median) if median is not None else None,
                "rank_ascending_in_comparison_set": rank if prices else None,
                "comparison_set_size": len(all_prices)},
            "excluded_records": {"dimension_mismatch": mismatch, **excluded},
            "evidence_sufficiency": {
                "eligible_competitors": len(prices),
                "status": "SUFFICIENT" if len(prices) >= 3 else "LIMITED" if prices else "INSUFFICIENT",
                "limitations": [] if len(prices) >= 3 else ["Fewer than three eligible competitors"]},
            "interpretation": "Descriptive price position only; no market-share weighting or pricing recommendation."
        }
        inputs = {"company": company, "product": product, "evidence_ids": sorted(evidence_ids),
                  "as_of": anchor.isoformat(), "max_age_days": max_age_days, "dimensions": result["dimensions"]}
        return self._save(actor, company, "market_position", inputs, result)

    def market_competitors(self, actor, company, product, evidence_ids, period_start, period_end,
                           currency, region, channel, unit, pack_size, max_age_days=30):
        start, end = self._date(period_start, "period_start"), self._date(period_end, "period_end")
        if start > end:
            raise ValueError("period_start must not exceed period_end")
        if type(max_age_days) is not int or not 0 <= max_age_days <= 30:
            raise ValueError("max_age_days must be between 0 and 30")
        eligible, excluded, _ = self._load(actor, company, product, evidence_ids, period_end, None)
        context, pack = self._dimensions(currency, region, channel, unit, pack_size)
        groups = defaultdict(list)
        selected_rows, mismatch = [], 0
        for row in eligible:
            data = row["data"]
            day = self._date(data["day"], "evidence day")
            if day < start or day > end:
                excluded["OUT_OF_PERIOD"] += 1
                continue
            if not self._context(data, *context):
                mismatch += 1
                continue
            selected_rows.append(row)
            groups[(data["seller_type"], data["seller"])].append(row)
        series, changed = [], []
        for (seller_type, seller), rows in sorted(groups.items()):
            rows.sort(key=lambda r: (r["data"]["day"], r["id"]))
            if len({r["data"]["day"] for r in rows}) != len(rows):
                raise ValueError("unresolved duplicate or conflicting same-day seller observations")
            if len(rows) < 2:
                delta, percent, direction = None, None, "INSUFFICIENT"
            else:
                first, last = Decimal(rows[0]["data"]["price"]), Decimal(rows[-1]["data"]["price"])
                delta = last - first
                percent = self._pct(delta, first)
                direction = "UP" if delta > 0 else "DOWN" if delta < 0 else "FLAT"
            item = {"seller_type": seller_type, "seller": seller, "series": [
                {"day": r["data"]["day"], "price": r["data"]["price"], "evidence_id": r["id"],
                 "observed_at": r["data"].get("observed_at"), "received_at": r["data"].get("received_at"),
                 "lineage": r["lineage"]}
                for r in rows], "change_absolute": str(delta) if delta is not None else None, "change_percent": percent,
                "direction": direction, "latest_day": rows[-1]["data"]["day"],
                "latest_age_days": (end - self._date(rows[-1]["data"]["day"], "latest_day")).days}
            series.append(item)
            if direction in ("UP", "DOWN"):
                changed.append({"seller_type": seller_type, "seller": seller, "direction": direction,
                                "change_percent": percent, "latest_evidence_id": rows[-1]["id"]})
        own_change = next((item for item in series if item["seller_type"] == "COMPANY"
                           and item["seller"] == company), None)
        if own_change and own_change["change_percent"] is not None:
            own_percent = Decimal(own_change["change_percent"])
            for item in series:
                if item["seller_type"] == "COMPETITOR" and item["change_percent"] is not None:
                    with localcontext() as decimal_context:
                        decimal_context.prec = 64
                        item["change_vs_company_percentage_points"] = str(
                            Decimal(item["change_percent"]) - own_percent)
        result = {"contract": "brain.market-competitor-series/v1",
                  "evidence_authority": self._authority_status(selected_rows),
                  "period": {"start": start.isoformat(), "end": end.isoformat()},
                  "company_change_percent": own_change["change_percent"] if own_change else None,
                  "dimensions": {"currency": currency, "region": region, "channel": channel,
                                 "unit": unit, "pack_size": context[4]},
                  "sellers": series, "changed_sellers": changed,
                  "changed_competitors": [x for x in changed if x["seller_type"] == "COMPETITOR"],
                  "excluded_records": {"dimension_mismatch": mismatch, **excluded},
                  "interpretation": "Observed price movement; it does not establish cause or future price direction."}
        return self._save(actor, company, "market_competitors",
                          {"company": company, "product": product, "evidence_ids": sorted(evidence_ids),
                           "period_start": start.isoformat(), "period_end": end.isoformat(),
                           "max_age_days": max_age_days, "dimensions": result["dimensions"]}, result)

    def market_index(self, actor, company, product, evidence_ids, period_start, period_end, base_day,
                     currency, region, channel, unit, pack_size, max_age_days=30):
        start, end, base = (self._date(period_start, "period_start"), self._date(period_end, "period_end"),
                            self._date(base_day, "base_day"))
        if start > end or not start <= base <= end:
            raise ValueError("base_day must fall within the requested period")
        if type(max_age_days) is not int or not 0 <= max_age_days <= 30:
            raise ValueError("max_age_days must be between 0 and 30")
        eligible, excluded, _ = self._load(actor, company, product, evidence_ids, period_end, None)
        context, pack = self._dimensions(currency, region, channel, unit, pack_size)
        daily = defaultdict(list)
        selected_rows, seen = [], set()
        mismatch = 0
        for row in eligible:
            data = row["data"]
            day = self._date(data["day"], "evidence day")
            if not start <= day <= end:
                excluded["OUT_OF_PERIOD"] += 1
                continue
            if data["seller_type"] != "COMPETITOR":
                continue
            if not self._context(data, *context):
                mismatch += 1
                continue
            key = (data["seller"], data["day"])
            if key in seen:
                raise ValueError("unresolved duplicate or conflicting competitor observation for index period")
            seen.add(key)
            selected_rows.append(row)
            daily[data["day"]].append((data["seller"], Decimal(data["price"]), row["id"], row))
        if base.isoformat() not in daily:
            raise ValueError("base_day has no eligible competitor observations")
        base_values = daily[base.isoformat()]
        with localcontext() as decimal_context:
            decimal_context.prec = 64
            base_mean = sum((x[1] for x in base_values), Decimal(0)) / Decimal(len(base_values))
        if base_mean == 0:
            raise ValueError("base period mean must be positive")
        periods = []
        for day in sorted(daily):
            values = daily[day]
            with localcontext() as decimal_context:
                decimal_context.prec = 64
                mean = sum((x[1] for x in values), Decimal(0)) / Decimal(len(values))
                index_value = mean * Decimal(100) / base_mean
            periods.append({"day": day, "index": str(index_value),
                            "equal_weighted_mean_price": str(mean),
                            "competitor_count": len({x[0] for x in values}),
                            "evidence_ids": sorted(x[2] for x in values),
                            "evidence": [{"seller": x[0], "price": str(x[1]), "evidence_id": x[2],
                                          "lineage": x[3]["lineage"]} for x in values]})
        coverage_change = periods[-1]["competitor_count"] - periods[0]["competitor_count"]
        result = {"contract": "brain.market-index/v1",
                  "evidence_authority": self._authority_status(selected_rows),
                  "period": {"start": start.isoformat(), "end": end.isoformat(),
                             "base_day": base.isoformat(), "base_value": "100"},
                  "method": "Equal-weighted arithmetic mean of observed competitor prices; not market share.",
                  "dimensions": {"currency": currency, "region": region, "channel": channel,
                                 "unit": unit, "pack_size": context[4]},
                  "periods": periods, "coverage_change_competitors": coverage_change,
                  "excluded_records": {"dimension_mismatch": mismatch, **excluded},
                  "limitations": ["Only observed competitors are represented.",
                                  "Coverage changes can move the index independently of individual prices."]}
        return self._save(actor, company, "market_index",
                          {"company": company, "product": product, "evidence_ids": sorted(evidence_ids),
                           "period_start": start.isoformat(), "period_end": end.isoformat(),
                           "base_day": base.isoformat(), "max_age_days": max_age_days,
                           "dimensions": result["dimensions"]}, result)

    def market_signals(self, actor, company, product, evidence_ids, period_start, period_end,
                       currency, region, channel, unit, pack_size, change_threshold_percent="10",
                       broad_share_percent="60", max_age_days=30):
        start, end = self._date(period_start, "period_start"), self._date(period_end, "period_end")
        if start > end:
            raise ValueError("period_start must not exceed period_end")
        threshold = self._decimal(change_threshold_percent, "change_threshold_percent")
        breadth = self._decimal(broad_share_percent, "broad_share_percent")
        if threshold <= 0 or not 0 < breadth <= 100:
            raise ValueError("signal thresholds must be positive and broad_share_percent at most 100")
        trend = self.market_competitors(actor, company, product, evidence_ids, period_start, period_end,
                                        currency, region, channel, unit, pack_size, max_age_days)
        sellers = trend["result"]["sellers"]
        competitors = [s for s in sellers if s["seller_type"] == "COMPETITOR" and len(s["series"]) >= 2]
        signals = []
        changed = [s for s in competitors if s["direction"] != "FLAT" and s["change_percent"] is not None
                   and abs(Decimal(s["change_percent"])) >= threshold]
        for item in changed:
            signals.append({"type": "COMPETITOR_PRICE_CHANGE",
                            "severity": "HIGH" if abs(Decimal(item["change_percent"])) >= threshold * 2 else "MEDIUM",
                            "seller": item["seller"], "direction": item["direction"],
                            "change_percent": item["change_percent"],
                            "evidence_ids": [x["evidence_id"] for x in item["series"]],
                            "reason": "Absolute period change met the configured deterministic threshold.",
                            "limitations": ["Observed movement does not establish cause."]})
        if competitors and changed:
            for direction in ("UP", "DOWN"):
                count = sum(1 for item in changed if item["direction"] == direction)
                with localcontext() as context:
                    context.prec = 64
                    share = Decimal(count) * 100 / Decimal(len(competitors))
                if share >= breadth:
                    signals.append({"type": "BROAD_MARKET_MOVEMENT",
                                    "severity": "HIGH" if share >= 80 else "MEDIUM",
                                    "direction": direction, "competitor_count": len(competitors),
                                    "moving_competitors": count, "share_percent": str(share),
                                    "evidence_ids": sorted({e for item in changed if item["direction"] == direction
                                                            for e in [x["evidence_id"] for x in item["series"]]}),
                                    "reason": "Configured share of competitors moved in the same direction.",
                                    "limitations": ["The sample is not a market census."]})
        if trend["result"]["excluded_records"].get("UNRESOLVED_CONFLICT", 0):
            signals.append({"type": "UNRESOLVED_SOURCE_CONFLICT", "severity": "HIGH",
                            "excluded_count": trend["result"]["excluded_records"]["UNRESOLVED_CONFLICT"],
                            "evidence_ids": [],
                            "reason": "Existing evidence is blocked by unresolved source reconciliation; no conflicting value was selected.",
                            "limitations": ["Resolve the governed evidence conflict before relying on this comparison."]})
        if len(competitors) < 3:
            signals.append({"type": "LOW_MARKET_COVERAGE", "severity": "LOW",
                            "competitor_count": len(competitors), "evidence_ids": [],
                            "reason": "Fewer than three competitors have two observations in the period.",
                            "limitations": ["Market-wide conclusions are not supported."]})
        stale_sellers = [item for item in trend["result"]["sellers"]
                         if item["seller_type"] == "COMPETITOR" and item["latest_age_days"] > max_age_days]
        if stale_sellers:
            signals.append({"type": "STALE_MARKET_EVIDENCE", "severity": "MEDIUM",
                            "stale_competitor_count": len(stale_sellers),
                            "evidence_ids": sorted(item["series"][-1]["evidence_id"] for item in stale_sellers),
                            "reason": "Latest eligible observations exceed the configured freshness limit.",
                            "limitations": ["Stale competitors remain visible as stale context, not as current market coverage."]})
        # Historical outlier: latest observation versus prior observations for the same seller.
        for item in competitors:
            values = [Decimal(x["price"]) for x in item["series"]]
            if len(values) < 4:
                continue
            baseline = self._median(values[:-1])
            deviations = [abs(v - baseline) for v in values[:-1]]
            mad = self._median(deviations)
            latest = values[-1]
            distance = abs(latest - baseline)
            outlier = distance > (mad * 3 if mad else Decimal(0))
            if outlier:
                signals.append({"type": "HISTORICAL_PRICE_OUTLIER", "severity": "MEDIUM",
                                "seller": item["seller"], "latest_price": str(latest),
                                "historical_median": str(baseline), "median_absolute_deviation": str(mad),
                                "evidence_ids": [item["series"][-1]["evidence_id"]],
                                "reason": "Latest price differs from the prior-series median by more than three MAD.",
                                "limitations": ["Short historical series can produce unstable outlier flags."]})
        for signal in signals:
            signal["signal_id"] = fingerprint({"contract": "brain.market-signal/v1",
                                               "company": company, "product": product,
                                               "period_start": start.isoformat(),
                                               "period_end": end.isoformat(), "signal": signal})
        result = {"contract": "brain.market-signals/v1",
                  "evidence_authority": trend["result"].get("evidence_authority"),
                  "period": {"start": start.isoformat(), "end": end.isoformat()},
                  "supporting_market_series_version": trend["version"],
                  "thresholds": {"change_percent": str(threshold), "broad_share_percent": str(breadth)},
                  "signals": signals, "signal_count": len(signals),
                  "interpretation": "Deterministic descriptive signals only; no causality or pricing recommendation.",
                  "evidence_sufficiency": {"competitors_with_series": len(competitors),
                                           "status": "SUFFICIENT" if len(competitors) >= 3 else "LIMITED"}}
        return self._save(actor, company, "market_signals",
                          {"company": company, "product": product, "evidence_ids": sorted(evidence_ids),
                           "period_start": start.isoformat(), "period_end": end.isoformat(),
                           "max_age_days": max_age_days, "thresholds": result["thresholds"]}, result)

    def read(self, actor, version):
        stored = Intelligence(self.brain).read(actor, version)
        if stored["kind"] != self.KIND:
            raise ValueError("snapshot is not a market-intelligence result")
        body = stored
        evidence_ids = body["inputs"].get("evidence_ids", [])
        changed, invalidated = [], []
        with self.brain.db.transaction() as connection:
            marker = connection.execute("SELECT sequence,recorded_at FROM journal WHERE action=? AND reference=?",
                                        (self.KIND, version)).fetchone()
            if marker:
                later = connection.execute("SELECT reference FROM journal WHERE action='ingest' AND sequence>?",
                                           (marker["sequence"],)).fetchall()
                for event in later:
                    item = connection.execute("SELECT kind,body FROM evidence WHERE id=?",
                                              (event["reference"],)).fetchone()
                    if item and item["kind"] == "market_observation":
                        data = __import__("json").loads(item["body"]).get("data", {})
                        if data.get("company") == body["company"] and data.get("product") == body["inputs"].get("product"):
                            changed.append(event["reference"])
            for key in evidence_ids:
                try:
                    record = self.brain.evidence(connection, key, "market_observation")
                    require_authority(self.brain, connection, record, "market_observation")
                except (ValueError, PermissionError):
                    invalidated.append(key)
        anchor = self._date(body["inputs"]["as_of"] if "as_of" in body["inputs"] else
                            body["inputs"]["period_end"], "snapshot as_of")
        valid_until = anchor + timedelta(days=body["inputs"].get("max_age_days", 30))
        return {**body, "freshness": {"valid_until": valid_until.isoformat(),
                                      "data_changed_since_analysis": bool(changed),
                                      "new_evidence_ids": sorted(changed),
                                      "invalidated_evidence_ids": sorted(invalidated),
                                      "current_eligibility": "INVALIDATED" if invalidated else "UNCHANGED"}}
