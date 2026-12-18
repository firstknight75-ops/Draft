"""Independent, locally operated Brain database and governed decisions."""
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
import json
import os
from math import isfinite, isqrt, sqrt
from pathlib import Path
import sqlite3
from uuid import uuid4

from rc3.db import Rc3Database
from rc3.util import now_iso
from . import audit_integrity
from . import reconciliation
from .data import (decimal_string, entity_fields, fingerprint, intake,
                   normalized_measurements, stable)
from .catalog import Catalog
from .authority import require_authority
from .deployment import bind_company, verify_skill_release
from .engine import DECISIONS, decision_kind, evaluate_decision
from .intelligence import snapshot
from .trust_boundary import (verify_private_path, verify_database, artifact_sequence_snapshot,
                             attest_artifact_sequence)

ROLES = {"operator", "reviewer", "auditor", "ai_operator"}
POLICY_TABLES = {"inventory": "active_policy", "credit": "active_credit_policy"}
SCHEMA = Path(__file__).with_name("schema.sql")


class InventoryPrecisionError(ValueError):
    """Stable, value-free rejection for an unsafe inventory precision input."""


def _inventory_preflight(data, policy):
    """Reject specified binary64 precision losses without changing skill arithmetic.

    The calculation itself remains reorder_point_v1's existing float path, including
    its six-decimal rounding. This check only admits the original decimal operands
    and the intermediate values whose loss can collapse distinct integer quantities.
    """
    def reject(name):
        raise InventoryPrecisionError(f"inventory precision loss: {name}")

    if not isinstance(data, dict) or not isinstance(policy, dict):
        reject("input")

    fields = ("on_hand", "average_daily_demand", "demand_sd_daily", "lead_time_days")
    policy_fields = ("service_level_z", "review_period_days")
    if any(name not in data for name in fields) or set(policy) != set(policy_fields):
        reject("input")

    exact = {}
    for name, value in {**{key: data[key] for key in fields}, **policy}.items():
        if type(value) not in (str, int):
            reject(name)
        try:
            decimal = Decimal(value)
            if not decimal.is_finite() or decimal < 0:
                reject(name)
            exact[name] = Fraction(decimal)
        except (InvalidOperation, TypeError, ValueError, OverflowError, ZeroDivisionError):
            reject(name)

    def check(name, expected, binary_value):
        # Exactly representable integers beyond 2**53 remain admissible when their
        # low bits fit the binary64 spacing at that magnitude.
        for number in (expected, binary_value):
            if number.denominator == 1:
                shift = max(0, abs(number.numerator).bit_length() - 53)
                if number.numerator % (1 << shift):
                    reject(name)
        try:
            value = float(binary_value)
        except (OverflowError, ValueError):
            reject(name)
        if not isfinite(value):
            reject(name)
        if (expected.denominator == 1 and Fraction(value) != expected) or (
                expected.denominator != 1 and value.is_integer()
                and Fraction(str(value)) != expected):
            reject(name)
        return Fraction(value)

    binary = {}
    for name, number in exact.items():
        binary[name] = check(name, number, number)
        # Intake preserves decimal strings. Require a direct operand to survive the
        # float conversion and shortest-decimal round trip before the skill sees it.
        try:
            round_trip = Fraction(str(float(binary[name])))
        except (OverflowError, ValueError, ZeroDivisionError):
            reject(name)
        if round_trip != number:
            reject(name)

    def step(name, operation):
        try:
            expected = operation(exact)
            binary_value = operation(binary)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            reject(name)
        exact[name] = expected
        binary[name] = check(name, expected, binary_value)

    step("period", lambda values: values["lead_time_days"] + values["review_period_days"])
    step("demand", lambda values: values["average_daily_demand"] * values["period"])
    step("scale", lambda values: values["service_level_z"] * values["demand_sd_daily"])

    lead = exact["lead_time_days"]
    try:
        rational_root = Fraction(isqrt(lead.numerator), isqrt(lead.denominator))
        binary["root"] = Fraction(sqrt(float(binary["lead_time_days"])))
    except (ArithmeticError, OverflowError, TypeError, ValueError):
        reject("lead_time_days")

    if rational_root * rational_root == lead or exact["scale"] == 0:
        exact["root"] = rational_root
        step("safety_stock", lambda values: values["scale"] * values["root"])
        step("reorder_point", lambda values: values["demand"] + values["safety_stock"])
    else:
        # A nonzero rational scale times an irrational square root cannot be an
        # integer. Reject only when the binary result collapses to an integer or
        # reaches a magnitude without unit resolution, as in the F01 predicate.
        try:
            safety_stock = binary["scale"] * binary["root"]
            binary_safety = Fraction(float(safety_stock))
            derived = {
                "safety_stock": safety_stock,
                "reorder_point": binary["demand"] + binary_safety,
            }
            for name, number in derived.items():
                value = float(number)
                if not isfinite(value) or number >= 2**53 or value.is_integer():
                    reject(name)
        except InventoryPrecisionError:
            raise
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            reject("safety_stock")


class Brain:
    def __init__(self, directory, principals, *, initialize=False, require_closed_case=False, company=None, skill_key_sha256=None,
                 require_signed_evidence=False, require_enterprise_context=False,
                 require_interest_declaration=False):
        os.umask(0o077)
        directory = Path(directory)
        if initialize:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._private(directory, directory=True)
        path = directory / "brain.sqlite"
        if initialize and not path.exists():
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            except FileExistsError:
                pass
        self._private(path, directory=False)
        if not isinstance(principals, dict) or any(
            not isinstance(name, str) or not name.strip() or role not in ROLES
            for name, role in principals.items()
        ):
            raise ValueError("invalid trusted operator registry")
        self.principals = dict(principals)
        self.require_closed_case = require_closed_case
        self.company = company
        self.skill_key_sha256 = skill_key_sha256
        if require_signed_evidence and company is None:
            raise ValueError("signed evidence enforcement requires company scope")
        self.require_signed_evidence = require_signed_evidence
        if type(require_enterprise_context) is not bool:
            raise ValueError("enterprise context enforcement must be an explicit boolean")
        self.require_enterprise_context = require_enterprise_context
        if type(require_interest_declaration) is not bool:
            raise ValueError("interest declaration enforcement must be an explicit boolean")
        self.require_interest_declaration = require_interest_declaration
        self.db = Rc3Database(path)
        try:
            if initialize:
                with self.db.transaction() as connection:
                    legacy_artifact_baseline = None
                    schema21_applied = False
                    version = connection.execute("PRAGMA user_version").fetchone()[0]
                    migrations = {0: SCHEMA, 1: SCHEMA.with_name("schema_v2.sql"),
                                  2: SCHEMA.with_name("schema_v3.sql"),
                                  3: SCHEMA.with_name("schema_v4.sql"),
                                  4: SCHEMA.with_name("schema_v5.sql"),
                                  5: SCHEMA.with_name("schema_v6.sql"),
                                  6: SCHEMA.with_name("schema_v7.sql"),
                                  7: SCHEMA.with_name("schema_v8.sql"),
                                  8: SCHEMA.with_name("schema_v9.sql"),
                                  9: SCHEMA.with_name("schema_v10.sql"),
                                  10: SCHEMA.with_name("schema_v11.sql"),
                                  11: SCHEMA.with_name("schema_v12.sql"),
                                  12: SCHEMA.with_name("schema_v13.sql"),
                                  13: SCHEMA.with_name("schema_v14.sql"),
                                  14: SCHEMA.with_name("schema_v15.sql"),
                                  15: SCHEMA.with_name("schema_v16.sql"),
                                  16: SCHEMA.with_name("schema_v17.sql"),
                                  17: SCHEMA.with_name("schema_v18.sql"),
                                  18: SCHEMA.with_name("schema_v19.sql"),
                                  19: SCHEMA.with_name("schema_v20.sql"),
                                  20: SCHEMA.with_name("schema_v21.sql")}
                    while version in migrations:
                        if version == 19:
                            legacy_rows = connection.execute(
                                "SELECT id,issue_id,decision_id,kind,body FROM general_artifacts ORDER BY rowid"
                            ).fetchall()
                            legacy_artifact_baseline = fingerprint([
                                "general-artifact-sequence/v1",
                                [[index + 1, row["id"], row["issue_id"], row["decision_id"],
                                  row["kind"], row["body"]] for index, row in enumerate(legacy_rows)]
                            ])
                            legacy_active_rows = connection.execute(
                                "SELECT company,classification,lesson_id FROM active_issue_lessons "
                                "ORDER BY company,classification"
                            ).fetchall()
                            legacy_active_baseline = fingerprint([
                                [row["company"], row["classification"], row["lesson_id"]]
                                for row in legacy_active_rows
                            ])
                        self._apply_schema(connection, migrations[version])
                        if version == 8:
                            audit_integrity.initialize(connection)
                        version = connection.execute("PRAGMA user_version").fetchone()[0]
                        if version == 21:
                            schema21_applied = True
                        if version == 20 and legacy_artifact_baseline is not None:
                            migrated = artifact_sequence_snapshot(connection)
                            if migrated["artifact_digest"] != legacy_artifact_baseline:
                                raise ValueError("schema 20 artifact sequence differs from legacy artifact order")
                            migrated_active_rows = connection.execute(
                                "SELECT company,classification,lesson_id FROM active_issue_lessons "
                                "ORDER BY company,classification"
                            ).fetchall()
                            migrated_active_baseline = fingerprint([
                                [row["company"], row["classification"], row["lesson_id"]]
                                for row in migrated_active_rows
                            ])
                            if migrated_active_baseline != legacy_active_baseline:
                                raise ValueError("schema 20 migration changed active learning pointers")
                    if schema21_applied:
                        from_schema = 19 if legacy_artifact_baseline is not None else 20
                        attest_artifact_sequence(connection, from_schema)
            else:
                version = self.db.one("PRAGMA user_version")[0]
            if version != 21:
                raise ValueError(f"upgrade to independent schema 21 before opening this runtime (found {version})")
            if require_signed_evidence and version < 5:
                raise ValueError("upgrade to schema 5 before enforcing signed evidence")
            bind_company(self, company, initialize)
            # Validate the migrated or restored durable artifact order before
            # any management operation can consume it.
            verify_database(self.db.connection)
        except BaseException:
            self.db.close()
            raise

    @staticmethod
    def _apply_schema(connection, path):
        statement = ""
        for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
            if line.strip() in ("BEGIN IMMEDIATE;", "COMMIT;"):
                continue
            statement += line
            if sqlite3.complete_statement(statement):
                connection.execute(statement)
                statement = ""
        if statement.strip():
            raise ValueError(f"incomplete SQL migration: {path.name}")

    @staticmethod
    def _private(path, *, directory):
        verify_private_path(path, directory=directory)

    def require(self, actor, *roles):
        if self.principals.get(actor) not in roles:
            raise PermissionError("operation not permitted")

    def check_company(self, company):
        if self.company is not None and company != self.company:
            raise PermissionError("company boundary")

    def verify_skill(self, company, kind, body):
        self.check_company(company)
        verify_skill_release(self.db.path.parent, self._private, self.skill_key_sha256, company, kind, body)

    @staticmethod
    def event(connection, actor, action, reference, details, *, recorded_at=None):
        change = connection.execute(
            "INSERT INTO journal(actor,action,reference,details,recorded_at) VALUES (?,?,?,?,?)",
            (actor, action, reference, stable(details), recorded_at or now_iso()))
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 9:
            audit_integrity.append(connection, change.lastrowid)

    def ingest(self, actor, kind, source, rows, mapping, as_of):
        if self.require_signed_evidence:
            raise PermissionError("use a signed evidence export")
        return self._ingest(actor, kind, source, rows, mapping, as_of)

    def _ingest(self, actor, kind, source, rows, mapping, as_of, signed_export=None):
        self.require(actor, "operator")
        result = intake(kind, source, rows, mapping, as_of)
        for record in result["records"]:
            if "company" in record["data"]:
                self.check_company(record["data"]["company"])
        with self.db.transaction() as connection:
            if signed_export:
                receipt, manifest, signature, pin = signed_export
                saved = connection.execute("INSERT OR IGNORE INTO signed_exports VALUES (?,?,?,?,?,?,?)",
                                   (receipt, manifest["company"], kind, stable(manifest), signature, pin, now_iso()))
                if not saved.rowcount:
                    raise PermissionError("signed evidence replay rejected")
                self.event(connection, actor, "signed_export_accepted", receipt,
                           {"company": manifest["company"], "kind": kind, "issuer": source})
                result["signed_export"] = receipt
                result["source_authority"] = "signature verified for registered issuer; content truth not independently verified"
            schema_version = connection.execute("PRAGMA user_version").fetchone()[0]
            for record in result["records"]:
                batch_conflict = record["issues"] == {"entity": "CONFLICTING"}
                if record["status"] == "VALIDATED" or batch_conflict:
                    identity = [record["data"][field] for field in entity_fields(kind)]
                    matches = reconciliation.identity_ids(connection, kind, identity)
                    prior_ids = [eid for eid in matches if reconciliation.active_for_ingestion(connection, eid)]
                    prior = [self.evidence(connection, eid, kind, historical=True) for eid in prior_ids]
                    governed = bool(self.company and schema_version >= 9)
                    contradictory = any(normalized_measurements(item["data"]) !=
                                        normalized_measurements(record["data"]) for item in prior)
                    retired = bool(matches and not prior and governed)
                    pending = governed and not prior and reconciliation.has_open_identity(
                        connection, record["data"]["company"], kind, identity)
                    if batch_conflict or contradictory or retired or pending:
                        record["issues"]["entity"] = ("WITHDRAWN_OR_RETIRED_IDENTITY" if retired else
                                                      "CONFLICTING" if batch_conflict else "CONFLICTING_PRIOR_BATCH")
                        record["status"] = "INSUFFICIENT"
                        if contradictory and not governed:
                            self.event(connection, actor, "ingest_conflict", record["source_digest"],
                                       {"kind": kind, "existing_evidence": prior_ids})
                        if self.company and schema_version >= 8:
                            self._conflict(connection, actor, kind, record, prior_ids)
                        if governed:
                            record["conflict_id"] = reconciliation.stage(
                                self, connection, actor, kind, {**record, "as_of": as_of},
                                prior_ids, identity, signed_export, matches if retired else ())
                        continue
                    record["as_of"] = as_of
                    if signed_export:
                        record["signed_export"] = receipt
                    key = fingerprint({"kind": kind, "record": record})
                    equivalent = [item for item in prior if item.get("signed_export") == record.get("signed_export")]
                    if equivalent and all(item["id"] != key for item in equivalent):
                        canonical = min(equivalent, key=lambda item: item["id"])
                        notice = {"kind": kind, "evidence_id": canonical["id"],
                                  "submission_id": key, "source_digest": record["source_digest"],
                                  "lineage": record["lineage"], "as_of": as_of,
                                  "signed_export": record.get("signed_export")}
                        existing = connection.execute(
                            "SELECT 1 FROM journal WHERE action='ingest_duplicate' AND reference=?",
                            (key,)).fetchone()
                        if existing is None:
                            self.event(connection, actor, "ingest_duplicate", key, notice)
                        result.setdefault("duplicate_submissions", []).append(notice)
                        record.clear()
                        record.update(canonical)
                        continue
                    record["id"] = key
                    saved = connection.execute("INSERT OR IGNORE INTO evidence VALUES (?,?,?)",
                                               (key, kind, stable(record)))
                    if saved.rowcount:
                        self.event(connection, actor, "ingest", key, {"kind": kind}, recorded_at=reconciliation.clock())
        return result

    def _conflict(self, connection, actor, kind, record, prior_ids):
        conflict = snapshot(self, connection, actor, "data_conflict/v1", self.company,
                            {"evidence_ids": prior_ids, "source_digest": record["source_digest"]},
                            {"kind": kind, "issues": record["issues"], "lineage": record["lineage"],
                             "record_day": record["data"].get("day"), "status": "UNRESOLVED"})
        record["conflict_snapshot_id"] = conflict["version"]

    def evidence(self, connection, evidence_id, kind, *, historical=False):
        row = connection.execute("SELECT * FROM evidence WHERE id=? AND kind=?",
                                 (evidence_id, kind)).fetchone()
        if row is None:
            raise ValueError(f"validated {kind} evidence required")
        record = json.loads(row["body"])
        if record.pop("id", None) != evidence_id or fingerprint(
            {"kind": kind, "record": record}
        ) != evidence_id:
            raise ValueError("evidence integrity check failed")
        self.check_company(record["data"]["company"])
        if not historical:
            reconciliation.require_current(connection, evidence_id)
        return {**record, "id": evidence_id}

    @staticmethod
    def proposal(connection, version):
        row = connection.execute("SELECT * FROM proposals WHERE id=?", (version,)).fetchone()
        if row is None:
            raise ValueError("unknown learning version")
        if fingerprint(json.loads(row["artifact"])) != row["artifact_hash"]:
            raise ValueError("learning artifact integrity check failed")
        return row

    @staticmethod
    def active(connection, company, kind="inventory"):
        table = POLICY_TABLES[kind]
        row = connection.execute(f"SELECT proposal FROM {table} WHERE company=?",
                                 (company,)).fetchone()
        return row["proposal"] if row else None

    def policy(self, connection, company, version, kind="inventory"):
        if version is None:
            return DECISIONS[kind][1]
        row = self.proposal(connection, version)
        artifact = json.loads(row["artifact"])
        if row["company"] != company or artifact.get("kind", "inventory") != kind:
            raise ValueError("company scope mismatch")
        return artifact["policy"]

    def _effective_policy(self, connection, company, kind, version, selected, policy=None):
        if policy is None:
            policy = self.policy(connection, company, version, kind)
            if version is None:
                policy = next((item["body"]["policy"] for item in selected.get("knowledge", [])
                               if item["body"]["policy"] is not None), policy)
        return policy

    def _evaluate(self, connection, kind, evidence, version, policy=None):
        """Evaluate a new/current decision; callers cannot disable verification or preflight."""
        company = evidence["data"]["company"]
        self.check_company(company)
        selected = Catalog.context(connection, kind, evidence)
        skill = selected.get("skill")
        if skill:
            self.verify_skill(company, kind, skill["body"])
        policy = self._effective_policy(connection, company, kind, version, selected, policy)
        if kind == "inventory":
            _inventory_preflight(evidence["data"], policy)
        trace = evaluate_decision(kind, evidence, policy, version)
        if skill and (trace["skill"] != skill["body"]["manifest"]["entry_point"] or
                      set(trace["calculation"]) != set(skill["body"]["manifest"]["outputs"])):
            raise ValueError("executed skill did not meet its approved contract")
        if selected:
            trace["catalog"] = selected
        return trace

    def _preflight_inventory_learning(self, connection, company, artifact, baseline, *, historical):
        """Admit every inventory regression operand before any skill is executed."""
        if artifact.get("kind", "inventory") != "inventory":
            return
        candidate_policy = artifact.get("policy")
        for check in artifact["checks"]:
            evidence = self.evidence(connection, check["evidence_id"], "inventory",
                                     historical=historical)
            self.check_company(evidence["data"]["company"])
            if evidence["data"]["company"] != company:
                raise ValueError("learning regression evidence outside proposal company")
            selected = Catalog.context(connection, "inventory", evidence)
            baseline_policy = self._effective_policy(
                connection, company, "inventory", baseline, selected
            )
            _inventory_preflight(evidence["data"], baseline_policy)
            _inventory_preflight(evidence["data"], candidate_policy)

    def recommend(self, actor, evidence_id, kind="inventory", idempotency_key=None):
        self.require(actor, "operator")
        if idempotency_key is None:
            with self.db.transaction() as connection:
                return self._record_decision(connection, actor, evidence_id, kind)
        if (not isinstance(idempotency_key, str) or not idempotency_key.strip()
                or len(idempotency_key) > 128):
            raise ValueError("idempotency_key must be a nonblank string of at most 128 characters")
        with self.db.transaction() as connection:
            evidence = self.evidence(connection, evidence_id, kind, historical=True)
            scope = evidence["data"]["company"]
            request_key = fingerprint({
                "scope": scope, "actor": actor, "idempotency_key": idempotency_key,
            })
            request_fingerprint = fingerprint({
                "operation": "recommend", "evidence_id": evidence_id, "kind": kind,
            })
            saved = connection.execute(
                "SELECT * FROM recommendation_requests WHERE request_key=?", (request_key,)
            ).fetchone()
            if saved is not None:
                if (saved["scope"] != scope or saved["actor"] != actor
                        or saved["request_fingerprint"] != request_fingerprint):
                    raise ValueError("idempotency key already used for a different recommendation request")
                decision = connection.execute(
                    "SELECT * FROM decisions WHERE id=?", (saved["decision_id"],)
                ).fetchone()
                if decision is None:
                    raise ValueError("idempotent recommendation receipt references a missing decision")
                trace = json.loads(decision["trace"])
                if fingerprint(trace) != decision["checksum"]:
                    raise ValueError("idempotent recommendation decision integrity check failed")
                audit = connection.execute(
                    "SELECT details FROM journal WHERE action='recommend' AND reference=? "
                    "ORDER BY sequence DESC LIMIT 1",
                    (decision["id"],),
                ).fetchone()
                if (audit is None or
                        json.loads(audit["details"]).get("idempotency_request_key") != request_key):
                    raise ValueError("idempotent recommendation audit receipt integrity check failed")
                return {
                    "decision_id": decision["id"], "checksum": decision["checksum"], "trace": trace,
                }
            result = self._record_decision(
                connection, actor, evidence_id, kind, request_key=request_key
            )
            connection.execute(
                "INSERT INTO recommendation_requests "
                "(request_key,scope,actor,request_fingerprint,decision_id,created_at) "
                "VALUES (?,?,?,?,?,?)",
                (request_key, scope, actor, request_fingerprint, result["decision_id"], now_iso()),
            )
            return result

    def _current_trace(self, connection, evidence_id, kind):
        evidence = self.evidence(connection, evidence_id, kind)
        # A signed receipt must still be authorized at decision time, even when
        # the deployment permits unsigned evidence for other sources.
        require_authority(self, connection, evidence, kind,
                          mandatory=bool(evidence.get("signed_export")))
        version = self.active(connection, evidence["data"]["company"], kind)
        reconciliation.require_objects_current(connection, version)
        return self._evaluate(connection, kind, evidence, version)

    def _record_decision(self, connection, actor, evidence_id, kind, *, request_key=None):
        trace = self._current_trace(connection, evidence_id, kind)
        decision_id = str(uuid4())
        checksum = fingerprint(trace)
        connection.execute("INSERT INTO decisions VALUES (?,?,?)",
                           (decision_id, stable(trace), checksum))
        details = {"checksum": checksum}
        if request_key is not None:
            details["idempotency_request_key"] = request_key
        self.event(connection, actor, "recommend", decision_id, details)
        return {"decision_id": decision_id, "checksum": checksum, "trace": trace}

    def recorded_trace(self, actor, decision_id):
        self.require(actor, "operator", "auditor")
        row = self.db.one("SELECT * FROM decisions WHERE id=?", (decision_id,))
        if row is None:
            raise ValueError("unknown decision")
        old = json.loads(row["trace"])
        if old.get("contract") == "DecisionRevision/v1":
            self.check_company(old["company"])
            if fingerprint(old) != row["checksum"] or old["decision_id"] != decision_id:
                raise ValueError("historical general decision integrity check failed")
            return old
        if fingerprint(old) != row["checksum"]:
            raise ValueError("historical replay verification failed")
        self.check_company(old["evidence"]["data"]["company"])
        return old

    def explanation_trace(self, actor, decision_id):
        trace = self.recorded_trace(actor, decision_id)
        if trace.get("contract") == "DecisionRevision/v1":
            link = self.db.one(
                "SELECT 1 FROM general_decision_revisions WHERE id=? AND issue_id=? AND issue_revision=?",
                (decision_id, trace["issue_id"], trace["revision"]))
            if not link:
                raise ValueError("unlinked decision revision")
        else:
            receipt = self.db.one(
                "SELECT details FROM journal WHERE action='recommend' AND reference=? "
                "ORDER BY sequence DESC LIMIT 1", (decision_id,))
            if not receipt or json.loads(receipt["details"]).get("checksum") != fingerprint(trace):
                raise ValueError("recommendation receipt mismatch")
        return trace

    def replay(self, actor, decision_id):
        """Read-only reconstruction of a provenance-checked persisted decision ID."""
        self.require(actor, "operator", "auditor")
        # The audit chain, immutable decision row, and recommendation receipt jointly
        # establish that this is an existing Brain record—not caller-supplied history.
        audit_integrity.verify(self.db.connection)
        old = self.explanation_trace(actor, decision_id)
        if old.get("contract") == "DecisionRevision/v1":
            return old

        kind = decision_kind(old)
        selected = old.get("catalog", {})
        if not isinstance(selected, dict):
            raise ValueError("historical replay verification failed")
        replayed = evaluate_decision(kind, old["evidence"], old["policy"], old["policy_version"])
        skill = selected.get("skill")
        if skill and (replayed["skill"] != skill["body"]["manifest"]["entry_point"] or
                      set(replayed["calculation"]) != set(skill["body"]["manifest"]["outputs"])):
            raise ValueError("historical replay verification failed")
        if selected:
            replayed["catalog"] = selected
        # Decisions created before D08 did not persist a confidence assessment.
        # Preserve their immutable historical checksum during replay.
        if "confidence_assessment" not in old:
            replayed.pop("confidence_assessment", None)
        if fingerprint(replayed) != fingerprint(old):
            raise ValueError("historical replay verification failed")
        return replayed

    def propose(self, actor, decision_id, observed_id, policy, checks, case_id=None,
                quality_input_snapshot_id=None):
        self.require(actor, "operator")
        trace = self.replay(actor, decision_id)
        kind = decision_kind(trace)
        _, default_policy, alternatives, outcome_kind = DECISIONS[kind]
        if not isinstance(policy, dict) or policy.keys() != default_policy.keys():
            raise ValueError("invalid policy schema")
        policy = {k: decimal_string(v) for k, v in policy.items()}
        if kind == "credit" and not 0 < Decimal(policy["overdue_percent_limit"]) <= 100:
            raise ValueError("overdue percent limit must be in (0, 100]")
        if not isinstance(checks, list) or not checks or any(
            not isinstance(c, dict) or c.keys() != {"evidence_id", "candidate"}
            or not isinstance(c["evidence_id"], str) or c["candidate"] not in alternatives
            for c in checks
        ) or len({c["evidence_id"] for c in checks}) != len(checks):
            raise ValueError("expected distinct executable regression cases")
        with self.db.transaction() as connection:
            schema = connection.execute("PRAGMA user_version").fetchone()[0]
            case = (connection.execute(
                "SELECT * FROM management_cases WHERE decision_id=?", (decision_id,)
            ).fetchone() if schema >= 2 else None)
            workflow = (connection.execute(
                "SELECT state,case_id FROM decision_workflows WHERE decision_id=?", (decision_id,)
            ).fetchone() if schema >= 6 else None)
            if workflow is not None and (workflow["state"] != "OUTCOME_EVALUATED"
                                         or workflow["case_id"] != case_id):
                raise PermissionError("learning requires this workflow's evaluated outcome")
            if case is not None or case_id is not None or self.require_closed_case:
                if (case is None or case["id"] != case_id or case["state"] != "CLOSED"
                        or case["outcome_id"] != observed_id or case["owner"] != actor
                        or not case["reviewer"]):
                    raise PermissionError("learning requires the assigned owner's reviewed, closed case outcome")
            reconciliation.require_objects_current(connection, decision_id)
            observed = self.evidence(connection, observed_id, outcome_kind)
            require_authority(self, connection, observed, outcome_kind)
            company = trace["evidence"]["data"]["company"]
            original = trace["evidence"]["data"]
            if any(original[key] != observed["data"][key] for key in entity_fields(outcome_kind) if key != "day"):
                raise ValueError("outcome does not match the decision entity")
            if observed["data"]["day"] <= original["day"]:
                raise ValueError("outcome must follow decision evidence")
            if trace["policy_version"] != self.active(connection, company, kind):
                raise ValueError("proposal baseline is no longer active")
            if not any(c["evidence_id"] == trace["evidence"]["id"] for c in checks):
                raise ValueError("regression must include original decision evidence")
            with localcontext() as context:
                context.prec = 50
                variance = Decimal(observed["data"]["actual"]) - Decimal(observed["data"]["expected"])
            artifact = {"kind": kind, "policy": policy, "checks": checks, "outcome": observed_id,
                        "analysis": {"variance": str(variance), "attribution": "not established"},
                        "decision": decision_id}
            if case is not None:
                artifact["case"] = {"id": case["id"], "reviewer": case["reviewer"],
                                    "target": case["target"], "objective": case["objective"]}
            if quality_input_snapshot_id is not None:
                if not isinstance(quality_input_snapshot_id, str) or not quality_input_snapshot_id.strip():
                    raise ValueError("invalid decision quality input snapshot identifier")
                saved_quality = connection.execute(
                    "SELECT body FROM intelligence_snapshots WHERE id=?", (quality_input_snapshot_id,)).fetchone()
                if saved_quality is None:
                    raise ValueError("unknown decision quality input snapshot")
                quality_body = json.loads(saved_quality["body"])
                if (fingerprint(quality_body) != quality_input_snapshot_id
                        or quality_body.get("kind") != "decision_learning_input/v1"
                        or quality_body.get("company") != company):
                    raise ValueError("decision quality input snapshot integrity or company mismatch")
                quality_inputs, quality_result = quality_body["inputs"], quality_body["result"]
                if (quality_inputs.get("decision_checksum") != fingerprint(trace)
                        or quality_inputs.get("outcome_evidence_id") != observed_id
                        or quality_result.get("decision_id") != decision_id):
                    raise ValueError("decision quality input does not match the learning outcome")
                if (workflow is None or workflow["state"] != "OUTCOME_EVALUATED"
                        or workflow["case_id"] != case_id
                        or quality_inputs.get("workflow_id") != connection.execute(
                            "SELECT id FROM decision_workflows WHERE decision_id=?", (decision_id,)).fetchone()["id"]):
                    raise PermissionError("quality input must belong to this evaluated decision workflow")
                artifact["quality_assessment"] = {
                    "snapshot_id": quality_input_snapshot_id,
                    "snapshot_hash": fingerprint(quality_body),
                    "body": quality_result
                }
            contexts = {}
            for check in checks:
                record = self.evidence(connection, check["evidence_id"], kind)
                require_authority(self, connection, record, kind)
                if record["data"]["company"] != company:
                    raise ValueError("regression case outside proposal company")
                context = Catalog.context(connection, kind, record)
                if check["evidence_id"] == trace["evidence"]["id"] and context != trace.get("catalog", {}):
                    raise ValueError("catalog baseline changed; execute a fresh decision")
                contexts[check["evidence_id"]] = context
            if any(contexts.values()):
                artifact["catalog_contexts"] = contexts
            version = str(uuid4())
            connection.execute("INSERT INTO proposals VALUES (?,?,?,?,?,'PROPOSED',?,NULL)",
                               (version, company, actor, stable(artifact), fingerprint(artifact),
                                trace["policy_version"]))
            self.event(connection, actor, "propose", version, artifact)
        return version

    def proposal_read(self, actor, version):
        self.require(actor, "operator", "reviewer", "auditor")
        with self.db.transaction() as connection:
            row = self.proposal(connection, version)
            self.check_company(row["company"])
            return {"version": version, "company": row["company"], "owner": row["owner"],
                    "state": row["state"], "predecessor": row["predecessor"],
                    "artifact": json.loads(row["artifact"]), "artifact_hash": row["artifact_hash"]}

    def change(self, actor, version, action):
        self.require(actor, "reviewer")
        with self.db.transaction() as connection:
            row = self.proposal(connection, version)
            if actor == row["owner"]:
                raise PermissionError("four-eyes approval required")
            company = row["company"]
            artifact = json.loads(row["artifact"])
            kind = artifact.get("kind", "inventory")
            table = POLICY_TABLES[kind]
            baseline = self.active(connection, company, kind)
            regression = None
            transitions = {"review": ("PROPOSED", "REVIEWED"),
                           "approve": ("REVIEWED", "APPROVED"),
                           "publish": ("APPROVED", "PUBLISHED"),
                           "adopt": ("PUBLISHED", "ADOPTED"),
                           "rollback": ("ADOPTED", "ROLLED_BACK")}
            if action not in transitions or row["state"] != transitions[action][0]:
                raise ValueError("illegal learning transition")
            state = transitions[action][1]
            if action == "publish" and kind == "inventory":
                self._preflight_inventory_learning(
                    connection, company, artifact, baseline, historical=True
                )
            if action == "adopt":
                schema = connection.execute("PRAGMA user_version").fetchone()[0]
                attached = (connection.execute("SELECT id FROM management_cases WHERE decision_id=?",
                                               (artifact["decision"],)).fetchone() if schema >= 2 else None)
                if (self.require_closed_case or attached is not None) and (
                    attached is None or artifact.get("case", {}).get("id") != attached["id"]
                ):
                    raise PermissionError("adoption requires a case-backed proposal")
                if baseline != row["predecessor"]:
                    raise ValueError("publication requires rebasing on the active version")
                outcome_kind = DECISIONS[kind][3]
                require_authority(self, connection, self.evidence(connection, artifact["outcome"], outcome_kind),
                                  outcome_kind)
                regression = self._regress(connection, company, row, artifact, baseline)
                if not regression["passed"]:
                    state = "REGRESSION_FAILED"
                else:
                    connection.execute(f"INSERT INTO {table} VALUES (?,?) "
                                       "ON CONFLICT(company) DO UPDATE SET proposal=excluded.proposal",
                                       (company, version))
            if action == "rollback":
                if baseline != version:
                    raise ValueError("only the active version can be rolled back")
                if row["predecessor"] is None:
                    connection.execute(f"DELETE FROM {table} WHERE company=?", (company,))
                else:
                    connection.execute(f"UPDATE {table} SET proposal=? WHERE company=?",
                                       (row["predecessor"], company))
            connection.execute("UPDATE proposals SET state=?, regression=COALESCE(?,regression) "
                               "WHERE id=?", (state, stable(regression) if regression else None, version))
            self.event(connection, actor, action, version, {"state": state, "regression": regression})
        return {"state": state, "regression": regression}

    def _regress(self, connection, company, row, artifact, baseline):
        results = []
        kind = artifact.get("kind", "inventory")
        self._preflight_inventory_learning(
            connection, company, artifact, baseline, historical=False
        )
        for check in artifact["checks"]:
            evidence = self.evidence(connection, check["evidence_id"], kind)
            require_authority(self, connection, evidence, kind)
            context = Catalog.context(connection, kind, evidence)
            expected = artifact.get("catalog_contexts", {}).get(check["evidence_id"], {})
            if context != expected:
                raise ValueError("catalog baseline changed; rebase the proposal")
            before = self._evaluate(connection, kind, evidence, baseline)
            after = self._evaluate(connection, kind, evidence, row["id"], policy=artifact["policy"])
            results.append({"evidence_id": check["evidence_id"], "before": before["recommended"],
                            "after": after["recommended"], "before_hash": fingerprint(before),
                            "after_hash": fingerprint(after),
                            "passed": after["recommended"] == check["candidate"]})
        return {"passed": all(result["passed"] for result in results), "cases": results}

    def monitor(self, actor, version):
        self.require(actor, "reviewer", "auditor")
        with self.db.transaction() as connection:
            row = self.proposal(connection, version)
            records = connection.execute("SELECT trace, checksum FROM decisions ORDER BY rowid")
            decisions = []
            for record in records:
                trace = json.loads(record["trace"])
                if trace["policy_version"] == version:
                    if fingerprint(trace) != record["checksum"]:
                        raise ValueError("monitoring could not verify decision history")
                    decisions.append({"checksum": record["checksum"],
                                      "recommended": trace["recommended"]})
            kind = json.loads(row["artifact"]).get("kind", "inventory")
            return {"state": row["state"], "active": self.active(connection, row["company"], kind) == version,
                    "regression": json.loads(row["regression"]) if row["regression"] else None,
                    "decisions": decisions}

    def backup(self, actor, name):
        self.require(actor, "auditor")
        if not isinstance(name, str) or not name.endswith(".sqlite") or Path(name).name != name:
            raise ValueError("backup requires a file name in private storage")
        target = self.db.path.with_name(name)
        verify_database(self.db.connection)
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            destination = sqlite3.connect(target)
            destination.row_factory = sqlite3.Row
            try:
                self.db.connection.backup(destination)
                verify_database(destination)
            finally:
                destination.close()
            self._private(target, directory=False)
        except BaseException:
            target.unlink()
            raise
        return target
