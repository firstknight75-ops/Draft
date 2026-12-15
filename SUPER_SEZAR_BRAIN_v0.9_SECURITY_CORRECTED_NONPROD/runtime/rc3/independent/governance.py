"""Central service-side policy, identity, approval and execution governance."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import json

from .data import fingerprint, stable
from .entitlement import utc


# management_step intentionally remains an auditor-only worker. Its queued commands are
# submitted through governed management_enqueue and re-authorized by GovernanceQueue.step.
PROTECTED_OPERATIONS = {
    "ingest", "ingest_csv", "ingest_signed_csv", "case_create", "case_change",
    "catalog_change", "skill_promote", "learning", "policy_approve",
    "forecast_model_propose", "forecast_model_change", "management_enqueue",
    "workflow_event", "workflow_step", "event_process", "event_retry", "event_cancel",
    "event_worker_process", "event_worker_recover", "worker_process", "worker_recover",
    "detection_configure", "detection_step", "detection_review", "evidence_precedence_policy",
    "evidence_conflict_transition", "interest_declare", "execution_result_report", "execution_result_verify",
}
POLICY_STATES = {"DRAFT", "PENDING_APPROVAL", "ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED"}
ROLES = {"operator", "reviewer", "auditor", "ai_operator"}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _stamp(value):
    if not isinstance(value, str):
        raise ValueError("UTC timestamp required")
    return utc(value)


class Governance:
    def __init__(self, brain):
        self.brain = brain

    @staticmethod
    def protected(operation):
        return operation in PROTECTED_OPERATIONS

    def _company(self):
        company = self.brain.company
        if not isinstance(company, str) or not company.strip():
            raise PermissionError("governance requires a deployment-bound company")
        return company

    def _role(self, actor):
        role = self.brain.principals.get(actor)
        if role not in ROLES:
            raise PermissionError("authenticated principal is not registered")
        return role

    def _scope(self, actor, company, data=None):
        actual = self._company()
        if company != actual:
            raise PermissionError("company scope mismatch")
        if self._role(actor) is None:
            raise PermissionError("identity unavailable")
        def inspect(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key in ("company", "company_id", "tenant", "tenant_id") and child != actual:
                        raise PermissionError("client-supplied company scope mismatch")
                    if key != "mapping":
                        inspect(child)
            elif isinstance(value, list):
                for child in value:
                    inspect(child)
        inspect(data or {})
        return actual

    def _event(self, conn, actor, entity_type, entity_id, state, details):
        company = self._company()
        prior = conn.execute(
            "SELECT event_hash FROM governance_authorization_events WHERE company=? ORDER BY sequence DESC LIMIT 1",
            (company,)).fetchone()
        previous = prior["event_hash"] if prior else "0" * 64
        created = _now().isoformat().replace("+00:00", "Z")
        if entity_type == "REQUEST":
            request = conn.execute("SELECT correlation_id FROM governance_requests WHERE id=?", (entity_id,)).fetchone()
            if request is not None:
                details = {**details, "correlation_id": request["correlation_id"]}
        body = {"company": company, "entity_type": entity_type, "entity_id": entity_id,
                "state": state, "actor": actor, "details": details,
                "previous_hash": previous, "created_at": created}
        digest = fingerprint(["brain.governance-event/v1", body])
        conn.execute(
            "INSERT INTO governance_authorization_events(company,entity_type,entity_id,state,actor,details,previous_hash,event_hash,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (company, entity_type, entity_id, state, actor, stable(details), previous, digest, created))
        self.brain.event(conn, actor, "governance_" + state.lower(), entity_id,
                         {"company": company, "entity_type": entity_type, "details": details,
                          "event_hash": digest})
        return digest

    @staticmethod
    def _latest_state(conn, entity_type, entity_id):
        row = conn.execute(
            "SELECT state FROM governance_authorization_events WHERE entity_type=? AND entity_id=? ORDER BY sequence DESC LIMIT 1",
            (entity_type, entity_id)).fetchone()
        return row["state"] if row else None

    def _policy(self, conn, operation, company=None):
        company = company or self._company()
        rows = conn.execute(
            "SELECT p.* FROM governance_policies p WHERE p.company=? AND p.operation=? "
            "AND (SELECT e.state FROM governance_authorization_events e WHERE e.entity_type='POLICY' "
            "AND e.entity_id=p.policy_id||':'||p.version ORDER BY e.sequence DESC LIMIT 1)='ACTIVE' "
            "ORDER BY p.created_at DESC", (company, operation)).fetchall()
        if len(rows) != 1:
            raise PermissionError("no unique active governance policy")
        row = rows[0]
        now = _now()
        if row["effective_from"] and now < _stamp(row["effective_from"]):
            raise PermissionError("governance policy is not yet effective")
        if row["expires_at"] and now >= _stamp(row["expires_at"]):
            raise PermissionError("governance policy expired")
        return row

    def _granted(self, conn, actor, company, permission, resource):
        now = _now().isoformat().replace("+00:00", "Z")
        rows = conn.execute(
            "SELECT * FROM governance_grants WHERE actor=? AND company=? AND permission=? AND valid_from<=?",
            (actor, company, permission, now)).fetchall()
        for row in rows:
            state = self._latest_state(conn, "GRANT", row["id"])
            if row["expires_at"] is not None and row["expires_at"] <= now:
                continue
            if state != "ACTIVE":
                continue
            if row["resource_scope"] is None or row["resource_scope"] == resource:
                return True
        return False

    def _authorize(self, conn, actor, operation, data, *, mfa_verified=False):
        company = self._scope(actor, self._company(), data)
        if operation not in PROTECTED_OPERATIONS:
            raise ValueError("operation is not in the governed-operation registry")
        policy = self._policy(conn, operation, company)
        body = json.loads(policy["body"])
        role = self._role(actor)
        if role not in body["required_roles"]:
            raise PermissionError("principal role is not authorized by the active policy")
        resource = self._resource(data)
        eligibility = body["eligibility"]
        if eligibility.get("resource_prefix") is not None and not resource.startswith(eligibility["resource_prefix"]):
            raise PermissionError("resource does not satisfy policy eligibility")
        if eligibility.get("resource_ids") is not None and resource not in eligibility["resource_ids"]:
            raise PermissionError("resource is outside policy eligibility")
        if any(data.get(key) != value for key, value in eligibility.get("input_equals", {}).items()):
            raise PermissionError("operation input does not satisfy policy eligibility")
        for permission in body["required_permissions"]:
            if not self._granted(conn, actor, company, permission, resource):
                raise PermissionError("required internal permission grant is absent or inactive")
        if body["require_mfa"] and not mfa_verified:
            raise PermissionError("policy requires fresh MFA evidence")
        request_hash = self._request_hash(company, actor, operation, resource, data, policy)
        return policy, body, resource, request_hash

    @staticmethod
    def _request_hash(company, actor, operation, resource, data, policy):
        return fingerprint({"contract": "GovernedOperation/v1", "company": company,
                            "actor": actor, "operation": operation, "resource": resource,
                            "input": data, "policy_id": policy["policy_id"],
                            "policy_version": policy["version"], "policy_hash": policy["policy_hash"]})

    @staticmethod
    def _resource(data):
        for key in ("resource_id", "issue_id", "decision_id", "entry_id", "event_id",
                    "version", "case_id", "evidence_id"):
            if key in data:
                return str(data[key])
        return "request:" + fingerprint(data)

    def authorize(self, actor, operation, input_data, mfa_verified=False):
        if not isinstance(input_data, dict):
            raise ValueError("operation input must be an object")
        with self.brain.db.transaction() as conn:
            policy, body, resource, digest = self._authorize(
                conn, actor, operation, input_data, mfa_verified=mfa_verified)
            self._event(conn, actor, "AUTHORIZATION", digest, "AUTHORIZED",
                        {"operation": operation, "resource": resource, "policy_id": policy["policy_id"],
                         "policy_version": policy["version"], "request_fingerprint": digest})
            return {"authorized": True, "operation": operation, "resource": resource,
                    "policy_id": policy["policy_id"], "policy_version": policy["version"],
                    "request_fingerprint": digest, "approval_required": body["approval_count"]}

    def policy_create(self, actor, policy_id, version, operation, body, effective_from=None, expires_at=None,
                      reason=""):
        self.brain.require(actor, "auditor")
        company = self._company()
        if (not isinstance(policy_id, str) or not policy_id.strip() or len(policy_id) > 128
                or not isinstance(version, str) or not version.strip() or len(version) > 64
                or ":" in policy_id or ":" in version
                or operation not in PROTECTED_OPERATIONS or not isinstance(body, dict)
                or not isinstance(reason, str) or not reason.strip()):
            raise ValueError("invalid governance policy identity or reason")
        required = {"required_roles", "required_permissions", "approval_count", "approver_roles",
                    "require_mfa", "require_license", "max_age_seconds", "eligibility"}
        if body.keys() != required:
            raise ValueError("policy body must match the complete governance contract")
        if (not isinstance(body["required_roles"], list) or not body["required_roles"]
                or any(r not in ROLES for r in body["required_roles"])
                or not isinstance(body["approver_roles"], list) or not body["approver_roles"]
                or any(r not in ROLES for r in body["approver_roles"])
                or not isinstance(body["required_permissions"], list)
                or any(not isinstance(p, str) or not p.strip() for p in body["required_permissions"])
                or len(set(body["required_roles"])) != len(body["required_roles"])
                or len(set(body["approver_roles"])) != len(body["approver_roles"])
                or len(set(body["required_permissions"])) != len(body["required_permissions"])
                or type(body["approval_count"]) is not int or not 0 <= body["approval_count"] <= 5
                or type(body["require_mfa"]) is not bool or type(body["require_license"]) is not bool
                or type(body["max_age_seconds"]) is not int or not 1 <= body["max_age_seconds"] <= 86400
                or not isinstance(body["eligibility"], dict)
                or body["eligibility"].keys() - {"resource_prefix", "resource_ids", "input_equals"}):

            raise ValueError("invalid governance policy rules")
        eligibility = body["eligibility"]
        if ("resource_prefix" in eligibility and (not isinstance(eligibility["resource_prefix"], str)
                or not eligibility["resource_prefix"])
                or "resource_ids" in eligibility and (not isinstance(eligibility["resource_ids"], list)
                or any(not isinstance(item, str) or not item for item in eligibility["resource_ids"])
                or len(set(eligibility["resource_ids"])) != len(eligibility["resource_ids"]))
                or "input_equals" in eligibility and (not isinstance(eligibility["input_equals"], dict)
                or any(not isinstance(key, str) for key in eligibility["input_equals"]))):
            raise ValueError("invalid policy eligibility conditions")
        if body["require_mfa"] and not getattr(self.brain, "require_mfa", False):
            raise ValueError("MFA policy requires deployment require_mfa=true")
        if effective_from is not None:
            _stamp(effective_from)
        if expires_at is not None:
            _stamp(expires_at)
            if _stamp(expires_at) <= _now():
                raise ValueError("policy expiry must be in the future")
            if effective_from and _stamp(expires_at) <= _stamp(effective_from):
                raise ValueError("policy expiry must follow its effective date")
        with self.brain.db.transaction() as conn:
            previous = conn.execute(
                "SELECT policy_hash,operation FROM governance_policies WHERE company=? AND policy_id=? ORDER BY rowid DESC LIMIT 1",
                (company, policy_id)).fetchone()
            if previous is not None and previous["operation"] != operation:
                raise ValueError("a policy ID cannot change its governed operation")
            if conn.execute("SELECT 1 FROM governance_policies WHERE company=? AND policy_id=? AND version=?",
                            (company, policy_id, version)).fetchone():
                raise ValueError("policy version already exists")
            digest = fingerprint({"company": company, "policy_id": policy_id, "version": version,
                                  "operation": operation, "body": body, "effective_from": effective_from,
                                  "expires_at": expires_at, "previous_hash": previous["policy_hash"] if previous else None})
            conn.execute(
                "INSERT INTO governance_policies(policy_id,version,company,operation,body,policy_hash,previous_hash,"
                "created_by,reason,effective_from,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (policy_id, version, company, operation, stable(body), digest,
                 previous["policy_hash"] if previous else None, actor, reason, effective_from, expires_at))
            self._event(conn, actor, "POLICY", policy_id + ":" + version, "DRAFT",
                        {"operation": operation, "policy_hash": digest, "previous_hash": previous["policy_hash"] if previous else None,
                         "reason": reason})
            return {"policy_id": policy_id, "version": version, "status": "DRAFT", "policy_hash": digest}

    def policy_submit(self, actor, policy_id, version):
        self.brain.require(actor, "auditor")
        company = self._company()
        key = policy_id + ":" + version
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM governance_policies WHERE company=? AND policy_id=? AND version=?",
                               (company, policy_id, version)).fetchone()
            if row is None or row["created_by"] != actor or self._latest_state(conn, "POLICY", key) != "DRAFT":
                raise PermissionError("only the policy author may submit its draft")
            self._event(conn, actor, "POLICY", key, "PENDING_APPROVAL",
                        {"policy_hash": row["policy_hash"], "reason": row["reason"]})
            return {"policy_id": policy_id, "version": version, "status": "PENDING_APPROVAL"}

    def policy_approve(self, actor, policy_id, version, decision="approve", reason=""):
        self.brain.require(actor, "auditor")
        company = self._company()
        key = policy_id + ":" + version
        if decision not in ("approve", "reject") or not isinstance(reason, str) or not reason.strip():
            raise ValueError("policy decision and reason are required")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM governance_policies WHERE company=? AND policy_id=? AND version=?",
                               (company, policy_id, version)).fetchone()
            if row is None or self._latest_state(conn, "POLICY", key) != "PENDING_APPROVAL":
                raise PermissionError("policy is not awaiting approval")
            if row["created_by"] == actor:
                raise PermissionError("policy author cannot approve the policy")
            if conn.execute("SELECT 1 FROM governance_authorization_events WHERE entity_type='POLICY_APPROVAL' AND entity_id=? AND actor=?",
                            (key, actor)).fetchone():
                raise PermissionError("policy approver cannot reuse an approval")
            if decision == "reject":
                self._event(conn, actor, "POLICY", key, "REJECTED", {"reason": reason})
                return {"policy_id": policy_id, "version": version, "status": "REJECTED"}
            active = conn.execute(
                "SELECT policy_id,version FROM governance_policies p WHERE company=? AND operation=? "
                "AND (SELECT state FROM governance_authorization_events e WHERE e.entity_type='POLICY' "
                "AND e.entity_id=p.policy_id||':'||p.version ORDER BY sequence DESC LIMIT 1)='ACTIVE'",
                (company, row["operation"])).fetchall()
            for old in active:
                self._event(conn, actor, "POLICY", old["policy_id"] + ":" + old["version"], "SUSPENDED",
                            {"superseded_by": key})
            self._event(conn, actor, "POLICY_APPROVAL", key, "APPROVED",
                        {"policy_hash": row["policy_hash"], "reason": reason})
            self._event(conn, actor, "POLICY", key, "ACTIVE",
                        {"policy_hash": row["policy_hash"], "approver": actor, "reason": reason})
            return {"policy_id": policy_id, "version": version, "status": "ACTIVE"}

    def policy_read(self, actor, policy_id, version=None):
        self.brain.require(actor, "auditor", "reviewer", "operator")
        company = self._company()
        with self.brain.db.transaction() as conn:
            query = "SELECT * FROM governance_policies WHERE company=? AND policy_id=?"
            params = [company, policy_id]
            if version is not None:
                query += " AND version=?"
                params.append(version)
            query += " ORDER BY created_at"
            rows = conn.execute(query, params).fetchall()
            result = []
            for row in rows:
                key = row["policy_id"] + ":" + row["version"]
                status = self._latest_state(conn, "POLICY", key)
                if status == "ACTIVE" and row["expires_at"] and _now() >= _stamp(row["expires_at"]):
                    self._event(conn, actor, "POLICY", key, "EXPIRED", {"reason": "policy validity elapsed"})
                    status = "EXPIRED"
                result.append({"policy_id": row["policy_id"], "version": row["version"],
                    "operation": row["operation"], "body": json.loads(row["body"]), "policy_hash": row["policy_hash"],
                    "previous_hash": row["previous_hash"], "created_by": row["created_by"],
                    "reason": row["reason"], "effective_from": row["effective_from"],
                    "expires_at": row["expires_at"], "status": status})
            return {"policies": result}

    def grant(self, actor, grantee, permission, resource_scope=None, expires_at=None, reason=""):
        self.brain.require(actor, "auditor")
        company = self._company()
        if (not isinstance(grantee, str) or grantee not in self.brain.principals or grantee == actor
                or not isinstance(permission, str) or not permission.strip()
                or (resource_scope is not None and not isinstance(resource_scope, str))
                or not isinstance(reason, str) or not reason.strip()):
            raise ValueError("invalid grant")
        now = _now().isoformat().replace("+00:00", "Z")
        if expires_at is not None and _stamp(expires_at) <= _now():
            raise ValueError("grant expiry must be in the future")
        identifier = uuid4().hex
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO governance_grants(id,actor,company,permission,resource_scope,valid_from,expires_at,created_by,reason)"
                         " VALUES (?,?,?,?,?,?,?,?,?)",
                         (identifier, grantee, company, permission, resource_scope, now, expires_at, actor, reason))
            self._event(conn, actor, "GRANT", identifier, "PENDING_APPROVAL",
                        {"grantee": grantee, "permission": permission, "resource_scope": resource_scope,
                         "expires_at": expires_at, "reason": reason})
        return {"grant_id": identifier, "actor": grantee, "permission": permission, "status": "PENDING_APPROVAL"}

    def grant_approve(self, actor, grant_id, reason):
        self.brain.require(actor, "auditor")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("grant approval reason required")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM governance_grants WHERE id=? AND company=?",
                               (grant_id, self._company())).fetchone()
            if row is None or row["created_by"] == actor:
                raise PermissionError("grant creator cannot approve; independent auditor required")
            if self._latest_state(conn, "GRANT", grant_id) != "PENDING_APPROVAL":
                raise PermissionError("grant is not awaiting approval")
            if row["expires_at"] is not None and _stamp(row["expires_at"]) <= _now():
                self._event(conn, actor, "GRANT", grant_id, "EXPIRED", {"reason": "grant expired before approval"})
                return {"grant_id": grant_id, "status": "EXPIRED"}
            self._event(conn, actor, "GRANT", grant_id, "ACTIVE",
                        {"grantee": row["actor"], "permission": row["permission"], "reason": reason})
            return {"grant_id": grant_id, "status": "ACTIVE"}

    def grant_revoke(self, actor, grant_id, reason):
        self.brain.require(actor, "auditor")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("revocation reason required")
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT * FROM governance_grants WHERE id=? AND company=?",
                               (grant_id, self._company())).fetchone()
            if row is None:
                raise ValueError("grant not found")
            if conn.execute("SELECT 1 FROM governance_authorization_events WHERE entity_type='GRANT' AND entity_id=? AND state='REVOKED'",
                            (grant_id,)).fetchone():
                raise ValueError("grant already revoked")
            self._event(conn, actor, "GRANT", grant_id, "REVOKED", {"reason": reason, "grantee": row["actor"],
                        "permission": row["permission"]})
            return {"grant_id": grant_id, "status": "REVOKED"}

    def request(self, actor, operation, input_data, correlation_id=None, mfa_verified=False):
        if not isinstance(input_data, dict) or len(stable(input_data).encode("utf-8")) > 200_000:
            raise ValueError("governed operation input must be an object within the size limit")
        if correlation_id is not None and (not isinstance(correlation_id, str) or not correlation_id.strip()
                                            or len(correlation_id) > 128):
            raise ValueError("invalid governance correlation id")
        with self.brain.db.transaction() as conn:
            policy, body, resource, digest = self._authorize(
                conn, actor, operation, input_data, mfa_verified=mfa_verified)
            identifier = uuid4().hex
            created = _now()
            expires = created + timedelta(seconds=body["max_age_seconds"])
            conn.execute("INSERT INTO governance_requests VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (identifier, self._company(), actor, operation, resource, stable(input_data), digest,
                          policy["policy_id"], policy["version"], correlation_id or uuid4().hex,
                          created.isoformat().replace("+00:00", "Z")))
            self._event(conn, actor, "REQUEST", identifier, "REQUESTED",
                        {"operation": operation, "resource": resource, "input_fingerprint": fingerprint(input_data)})
            self._event(conn, actor, "REQUEST", identifier, "VALIDATED",
                        {"operation": operation, "resource": resource, "policy_id": policy["policy_id"],
                         "policy_version": policy["version"], "request_fingerprint": digest,
                         "expires_at": expires.isoformat().replace("+00:00", "Z")})
            state = "PENDING_APPROVAL" if body["approval_count"] else "VALIDATED"
            if body["approval_count"]:
                self._event(conn, actor, "REQUEST", identifier, state,
                            {"required_approvals": body["approval_count"], "correlation_id": correlation_id})
            return {"request_id": identifier, "status": state, "request_fingerprint": digest,
                    "policy_id": policy["policy_id"], "policy_version": policy["version"],
                    "approvals_required": body["approval_count"]}

    def _request(self, conn, request_id):
        row = conn.execute("SELECT * FROM governance_requests WHERE id=? AND company=?",
                           (request_id, self._company())).fetchone()
        if row is None:
            raise ValueError("governance request not found")
        return row

    def approve(self, actor, request_id, reason, mfa_verified=False):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("approval reason required")
        with self.brain.db.transaction() as conn:
            row = self._request(conn, request_id)
            self._scope(actor, row["company"], json.loads(row["input"]))
            policy = self._policy(conn, row["operation"], row["company"])
            body = json.loads(policy["body"])
            resource = row["resource"]
            digest = self._request_hash(row["company"], row["actor"], row["operation"], resource,
                                        json.loads(row["input"]), policy)
            if body["require_mfa"] and not mfa_verified:
                raise PermissionError("approval requires fresh MFA evidence")
            if _now() - _stamp(row["created_at"]) > timedelta(seconds=body["max_age_seconds"]):
                self._event(conn, actor, "REQUEST", request_id, "EXPIRED", {"reason": "approval window elapsed"})
                return {"request_id": request_id, "status": "EXPIRED"}
            if self._latest_state(conn, "REQUEST", request_id) != "PENDING_APPROVAL":
                raise PermissionError("request is not awaiting approval")
            if actor == row["actor"]:
                raise PermissionError("requester cannot approve their own request")
            if self._role(actor) not in body["approver_roles"]:
                raise PermissionError("approver role is not authorized by policy")
            for permission in body["required_permissions"]:
                if not self._granted(conn, actor, row["company"], permission, resource):
                    raise PermissionError("approver lacks the operation's scoped permission grant")
            if digest != row["request_hash"] or policy["policy_id"] != row["policy_id"] or policy["version"] != row["policy_version"]:
                raise PermissionError("request or policy fingerprint changed")
            if conn.execute("SELECT 1 FROM governance_approvals WHERE request_id=? AND actor=?",
                            (request_id, actor)).fetchone():
                raise PermissionError("approval already used")
            conn.execute("INSERT INTO governance_approvals(id,request_id,actor,request_hash,policy_hash,reason,created_at)"
                         " VALUES (?,?,?,?,?,?,?)",
                         (uuid4().hex, request_id, actor, digest, policy["policy_hash"], reason,
                          _now().isoformat().replace("+00:00", "Z")))
            count = conn.execute("SELECT COUNT(*) FROM governance_approvals WHERE request_id=?",
                                 (request_id,)).fetchone()[0]
            self._event(conn, actor, "REQUEST", request_id, "APPROVAL_RECORDED",
                        {"approver": actor, "reason": reason, "request_fingerprint": digest,
                         "policy_hash": policy["policy_hash"], "approval_count": count})
            if count >= body["approval_count"]:
                self._event(conn, actor, "REQUEST", request_id, "APPROVED",
                            {"approval_count": count, "required": body["approval_count"]})
                status = "APPROVED"
            else:
                self._event(conn, actor, "REQUEST", request_id, "PENDING_APPROVAL",
                            {"approval_count": count, "required": body["approval_count"]})
                status = "PENDING_APPROVAL"
            return {"request_id": request_id, "status": status, "approval_count": count}

    def reject(self, actor, request_id, reason, mfa_verified=False):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("rejection reason required")
        with self.brain.db.transaction() as conn:
            row = self._request(conn, request_id)
            self._scope(actor, row["company"], json.loads(row["input"]))
            policy = self._policy(conn, row["operation"], row["company"])
            body = json.loads(policy["body"])
            if body["require_mfa"] and not mfa_verified:
                raise PermissionError("rejection requires fresh MFA evidence")
            if _now() - _stamp(row["created_at"]) > timedelta(seconds=body["max_age_seconds"]):
                self._event(conn, actor, "REQUEST", request_id, "EXPIRED", {"reason": "review window elapsed"})
                return {"request_id": request_id, "status": "EXPIRED"}
            if (policy["policy_id"] != row["policy_id"] or policy["version"] != row["policy_version"]
                    or actor == row["actor"] or self._role(actor) not in body["approver_roles"]):
                raise PermissionError("independent authorized approver required")
            for permission in body["required_permissions"]:
                if not self._granted(conn, actor, row["company"], permission, row["resource"]):
                    raise PermissionError("approver lacks the operation's scoped permission grant")
            if self._latest_state(conn, "REQUEST", request_id) != "PENDING_APPROVAL":
                raise PermissionError("request is not awaiting approval")
            self._event(conn, actor, "REQUEST", request_id, "REJECTED", {"reason": reason})
            return {"request_id": request_id, "status": "REJECTED"}

    def execute(self, actor, request_id, executor, mfa_verified=False, entitlement_check=None):
        with self.brain.db.transaction() as conn:
            row = self._request(conn, request_id)
            input_data = json.loads(row["input"])
            policy, body, resource, digest = self._authorize(
                conn, actor, row["operation"], input_data, mfa_verified=mfa_verified)
            if actor != row["actor"]:
                raise PermissionError("only the authenticated request owner may execute this request")
            state = self._latest_state(conn, "REQUEST", request_id)
            created = _stamp(row["created_at"])
            if _now() - created > timedelta(seconds=body["max_age_seconds"]):
                self._event(conn, actor, "REQUEST", request_id, "EXPIRED", {"reason": "request age exceeded"})
                return {"request_id": request_id, "status": "EXPIRED"}
            if policy["policy_id"] != row["policy_id"] or policy["version"] != row["policy_version"]:
                raise PermissionError("active policy changed after request approval")
            expected = self._request_hash(row["company"], row["actor"], row["operation"], row["resource"],
                                          input_data, policy)
            if expected != row["request_hash"] or digest != expected or resource != row["resource"]:
                raise PermissionError("approved request fingerprint no longer matches")
            approval_rows = conn.execute("SELECT request_hash,policy_hash FROM governance_approvals WHERE request_id=?",
                                         (request_id,)).fetchall()
            approvals = sum(1 for item in approval_rows
                            if item["request_hash"] == expected and item["policy_hash"] == policy["policy_hash"])
            if len(approval_rows) != approvals:
                raise PermissionError("approval evidence does not match the current request and policy")
            if (body["approval_count"] and (state != "APPROVED" or approvals < body["approval_count"])) or (
                    not body["approval_count"] and state != "VALIDATED"):
                raise PermissionError("request has not completed required independent approvals")
            if entitlement_check:
                entitlement_check(row["operation"], body["require_license"])
            self._event(conn, actor, "REQUEST", request_id, "REVALIDATED",
                        {"operation": row["operation"], "resource": resource,
                         "policy_id": policy["policy_id"], "policy_version": policy["version"],
                         "request_fingerprint": digest})
            try:
                with self.brain.db.transaction():
                    result = executor(row["operation"], input_data)
            except Exception as exc:
                self._event(conn, actor, "REQUEST", request_id, "EXECUTION_FAILED",
                            {"error_type": type(exc).__name__, "operation": row["operation"]})
                failure = exc
            else:
                failure = None
            if failure is not None:
                result = None
            receipt = fingerprint({"request_id": request_id, "actor": actor, "company": row["company"],
                                   "operation": row["operation"], "request_hash": digest, "result": result}) if failure is None else None
            if failure is None:
                conn.execute("INSERT INTO governance_execution_receipts VALUES (?,?,?,?,?,?)",
                             (request_id, actor, digest, receipt, stable(result),
                              _now().isoformat().replace("+00:00", "Z")))
                self._event(conn, actor, "REQUEST", request_id, "EXECUTED",
                            {"execution_receipt": receipt, "operation": row["operation"], "resource": resource})
                response = {"request_id": request_id, "status": "EXECUTED", "execution_receipt": receipt,
                            "result": result}
            else:
                response = {"request_id": request_id, "status": "EXECUTION_FAILED",
                            "error_type": type(failure).__name__}
        if response["status"] == "EXECUTION_FAILED":
            raise PermissionError("governed operation failed; inspect governance audit")
        return response

    def revoke(self, actor, request_id, reason):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("revocation reason required")
        with self.brain.db.transaction() as conn:
            row = self._request(conn, request_id)
            if actor != row["actor"]:
                self.brain.require(actor, "auditor")
            if self._latest_state(conn, "REQUEST", request_id) in (
                    "EXECUTED", "REJECTED", "REVOKED", "CANCELLED", "EXPIRED"):
                raise ValueError("request is already terminal")
            state = "CANCELLED" if actor == row["actor"] else "REVOKED"
            self._event(conn, actor, "REQUEST", request_id, state, {"reason": reason})
            return {"request_id": request_id, "status": "REVOKED"}

    def policy_revoke(self, actor, policy_id, version, reason):
        self.brain.require(actor, "auditor")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("revocation reason required")
        key = policy_id + ":" + version
        with self.brain.db.transaction() as conn:
            row = conn.execute("SELECT 1 FROM governance_policies WHERE company=? AND policy_id=? AND version=?",
                               (self._company(), policy_id, version)).fetchone()
            if row is None or self._latest_state(conn, "POLICY", key) != "ACTIVE":
                raise ValueError("active policy version not found")
            self._event(conn, actor, "POLICY", key, "REVOKED", {"reason": reason})
            return {"policy_id": policy_id, "version": version, "status": "REVOKED"}

    def audit_read(self, actor, after_sequence=0, limit=100):
        self.brain.require(actor, "auditor", "reviewer")
        if type(after_sequence) is not int or after_sequence < 0 or type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("invalid audit range")
        rows = self.brain.db.all(
            "SELECT * FROM governance_authorization_events WHERE company=? AND sequence>? ORDER BY sequence LIMIT ?",
            (self._company(), after_sequence, limit))
        return {"events": [dict(row) for row in rows], "integrity": self.verify_audit()}

    def record_denial(self, actor, operation, input_data, error_type):
        if not isinstance(self.brain.company, str) or actor not in self.brain.principals:
            return
        try:
            with self.brain.db.transaction() as conn:
                self._event(conn, actor, "AUTHORIZATION", uuid4().hex, "DENIED",
                            {"operation": str(operation)[:128], "input_fingerprint": fingerprint(input_data),
                             "error_type": str(error_type)[:64]})
        except Exception:
            return

    def verify_audit(self):
        previous = "0" * 64
        rows = self.brain.db.all("SELECT * FROM governance_authorization_events WHERE company=? ORDER BY sequence",
                                 (self._company(),))
        for row in rows:
            body = {"company": row["company"], "entity_type": row["entity_type"],
                    "entity_id": row["entity_id"], "state": row["state"], "actor": row["actor"],
                    "details": json.loads(row["details"]), "previous_hash": previous,
                    "created_at": row["created_at"]}
            digest = fingerprint(["brain.governance-event/v1", body])
            if row["previous_hash"] != previous or row["event_hash"] != digest:
                raise ValueError("governance audit chain integrity failure")
            previous = digest
        return {"verified": True, "count": len(rows), "head": previous}
