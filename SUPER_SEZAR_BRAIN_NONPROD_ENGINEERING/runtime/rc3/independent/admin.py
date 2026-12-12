"""Governed configuration and administration.

RC3-BRAIN-18: configuration had no validated store and administration changes
were not audited.  Every write is validated against a typed schema, requires the
reviewer role, and is journalled so a change can be attributed.
"""
import json

SCHEMA = {
    "evidence_max_age_days": {"type": "int", "min": 0, "max": 3650},
    "require_mfa_roles": {"type": "list", "of": "role"},
    "trust_endpoint_required": {"type": "bool"},
    "decision_confidence_floor": {"type": "decimal", "min": "0", "max": "1"},
    "feature_flags": {"type": "list", "of": "flag"},
}
ROLES = {"operator", "reviewer", "auditor", "ai_operator"}


class ConfigError(ValueError):
    pass


def validate(key, value):
    spec = SCHEMA.get(key)
    if spec is None:
        raise ConfigError(f"unknown configuration key: {key}")
    kind = spec["type"]
    if kind == "int":
        if type(value) is not int or not spec["min"] <= value <= spec["max"]:
            raise ConfigError(f"{key} must be an integer in "
                              f"{spec['min']}..{spec['max']}")
    elif kind == "bool":
        if type(value) is not bool:
            raise ConfigError(f"{key} must be true or false")
    elif kind == "decimal":
        from decimal import Decimal, InvalidOperation
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ConfigError(f"{key} must be a decimal") from exc
        if not Decimal(spec["min"]) <= number <= Decimal(spec["max"]):
            raise ConfigError(f"{key} must be within {spec['min']}..{spec['max']}")
    elif kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{key} must be a list of strings")
        if spec["of"] == "role" and not set(value) <= ROLES:
            raise ConfigError(f"{key} contains an unknown role")
    else:
        raise ConfigError(f"unsupported configuration type: {kind}")
    return value


class Administration:
    def __init__(self, brain):
        self.brain = brain

    def set(self, actor, key, value):
        """Requires reviewer, validates, journals the previous value."""
        self.brain.require(actor, "reviewer")
        validate(key, value)
        with self.brain.db.transaction() as con:
            previous = con.execute("SELECT value FROM config WHERE key=?",
                                   (key,)).fetchone()
            con.execute("INSERT INTO config(key,value,updated_at,updated_by) VALUES (?,?,?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                        "updated_at=excluded.updated_at,updated_by=excluded.updated_by",
                        (key, json.dumps(value, sort_keys=True), self.brain._now(), actor))
            self.brain.event(con, actor, "config_set", key,
                             {"previous": json.loads(previous["value"]) if previous else None,
                              "value": value})
        return {"key": key, "value": value}

    def get(self, actor, key):
        self.brain.require(actor, "operator", "reviewer", "auditor", "ai_operator")
        row = self.brain.db.one("SELECT value,updated_by,updated_at FROM config WHERE key=?",
                                (key,))
        if row is None:
            raise ConfigError(f"configuration key not set: {key}")
        return {"key": key, "value": json.loads(row["value"]),
                "updated_by": row["updated_by"], "updated_at": row["updated_at"]}

    def effective(self, actor):
        self.brain.require(actor, "operator", "reviewer", "auditor")
        rows = self.brain.db.all("SELECT key,value FROM config ORDER BY key")
        values = {row["key"]: json.loads(row["value"]) for row in rows}
        defaults = {"evidence_max_age_days": 30,
                    "require_mfa_roles": ["reviewer", "auditor"],
                    "trust_endpoint_required": False,
                    "decision_confidence_floor": "0.4",
                    "feature_flags": []}
        return {"configured": values, "defaults": defaults,
                "effective": {**defaults, **values}}

    # -- operational monitoring ------------------------------------------
    def health(self, actor):
        """Single operator-facing health snapshot."""
        self.brain.require(actor, "operator", "reviewer", "auditor", "ai_operator")
        db = self.brain.db
        tables = {name: db.one(f"SELECT COUNT(*) FROM {name}")[0] for name in
                  ("evidence", "decisions", "proposals", "knowledge", "cases",
                   "forecasts", "objectives", "journal")}
        try:
            chain = self.brain.journal_integrity()
            chain_ok, chain_detail = True, chain
        except ValueError as exc:
            chain_ok, chain_detail = False, str(exc)
        return {
            "database": db.one("PRAGMA quick_check")[0],
            # MFA posture is supplied by the caller, which holds the full
            # registry; Brain only stores roles, so it must not guess.
            "mfa": self.brain.mfa_posture(),
            "schema_version": db.one("PRAGMA user_version")[0],
            "audit_chain_ok": chain_ok,
            "audit_chain": chain_detail,
            "counts": tables,
            "journal_head": db.one(
                "SELECT entry_hash FROM journal ORDER BY sequence DESC LIMIT 1")[0]
            if tables["journal"] else None,
            "mode": "NONPROD",
        }
