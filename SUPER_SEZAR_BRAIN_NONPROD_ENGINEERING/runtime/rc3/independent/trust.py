"""Structured external AI boundary. Free-form routing is outside this contract."""
from datetime import date
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (HTTPRedirectHandler, ProxyHandler, Request, build_opener)
from uuid import uuid4

from .data import NUMBER, stable

IDENTITIES = {"customer", "supplier", "product", "company", "competitor"}
MEASURES = {"amount", "quantity", "cost", "debt", "weight", "price", "day"}
ACTIONS = {"REVIEW", "NO_ACTION"}


class TrustError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "redirect blocked", headers, fp)


def https_transport(url, api_token):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Trust endpoint must be an absolute HTTPS URL without embedded credentials")
    if not isinstance(api_token, str) or not api_token.strip():
        raise ValueError("Trust endpoint token required")
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def send(payload):
        request = Request(url, data=stable(payload).encode(), method="POST",
                          headers={"Content-Type": "application/json",
                                   "Authorization": f"Bearer {api_token}"})
        with opener.open(request, timeout=15) as response:
            if response.headers.get_content_type() != "application/json":
                raise TrustError("unexpected response type")
            raw = response.read(262145)
            if len(raw) > 262144:
                raise TrustError("response limit exceeded")
            return json.loads(raw)

    return send


class TrustWorkspace:
    def __init__(self, brain, transport):
        self.brain = brain
        self.transport = transport

    @staticmethod
    def _transform(records):
        if not isinstance(records, list) or not 0 < len(records) <= 100:
            raise TrustError("expected 1–100 structured records")
        mapping, encoded, reverse = {}, [], {}
        for record in records:
            if not isinstance(record, dict) or not record or record.keys() - (IDENTITIES | MEASURES):
                raise TrustError("unexpected fields")
            row = {}
            for key, value in record.items():
                if key in IDENTITIES:
                    if not isinstance(value, str) or not value.strip() or len(value) > 300:
                        raise TrustError("invalid protected name")
                    if value not in reverse:
                        token = f"ID_{uuid4().hex}"
                        mapping[token] = value
                        reverse[value] = token
                    row[key] = reverse[value]
                elif key == "day":
                    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                        raise TrustError("invalid date")
                    row[key] = value
                else:
                    if not ((type(value) is int and abs(value) < 10**24) or
                            (isinstance(value, str) and NUMBER.fullmatch(value))):
                        raise TrustError("use exact numeric strings or integers")
                    row[key] = value
            encoded.append(row)
        return encoded, mapping

    def request(self, actor, records):
        self.brain.require(actor, "ai_operator")
        request_id = str(uuid4())
        db = self.brain.db
        try:
            if not callable(self.transport):
                raise TrustError("external transport unavailable")
            self.brain._private(db.path.parent, directory=True)
            self.brain._private(db.path, directory=False)
            if db.one("PRAGMA quick_check")[0] != "ok":
                raise TrustError("Trust storage integrity check failed")
            encoded, mapping = self._transform(records)
            with db.transaction() as con:
                con.execute("INSERT INTO trust_requests VALUES (?,?,?,'encoded')",
                            (request_id, actor, stable(mapping)))
                self.brain.event(con, actor, "trust_encode", request_id, {})
            with db.transaction() as con:
                con.execute("UPDATE trust_requests SET state='sent' WHERE id=?", (request_id,))
                self.brain.event(con, actor, "trust_send_attempt", request_id, {})
            expected = stable(encoded)
            response = self.transport({"contract": "brain.trust/v1", "records": encoded})
            if (not isinstance(response, dict) or response.keys() != {"action", "records"}
                    or response["action"] not in ACTIONS
                    or stable(response["records"]) != expected):
                raise TrustError("response changed protected references or business facts")
            return self._restore(actor, request_id, response)
        except Exception as exc:
            try:
                with db.transaction() as con:
                    con.execute("UPDATE trust_requests SET state='failed',tokens='{}' WHERE id=?",
                                (request_id,))
                    self.brain.event(con, actor, "trust_failed", request_id,
                                     {"error_class": type(exc).__name__})
            except Exception:
                raise TrustError("external communication halted; local audit unavailable") from None
            raise TrustError("Trust request blocked or invalid response discarded") from None

    def _restore(self, actor, request_id, response):
        self.brain.require(actor, "ai_operator")
        with self.brain.db.transaction() as con:
            request = con.execute("SELECT * FROM trust_requests WHERE id=? AND actor=? AND state='sent'",
                                  (request_id, actor)).fetchone()
            if request is None:
                raise TrustError("restoration identity or request state mismatch")
            mapping = json.loads(request["tokens"])
            restored = [{key: mapping[value] if key in IDENTITIES else value
                         for key, value in record.items()} for record in response["records"]]
            con.execute("UPDATE trust_requests SET state='restored',tokens='{}' WHERE id=?",
                        (request_id,))
            self.brain.event(con, actor, "trust_restore", request_id, {})
        return {"request_id": request_id, "records": restored, "action": response["action"]}
