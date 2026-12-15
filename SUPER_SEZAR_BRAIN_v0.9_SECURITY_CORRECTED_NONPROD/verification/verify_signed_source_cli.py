"""Verify separately signed representative ERP, operations and market exports via the CLI."""
import json
import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from governed_cli import governed_cli_call
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat


def verify():
    runtime = Path(__file__).resolve().parents[1] / "runtime"
    signing = Path(__file__).with_name("sign_evidence_export.py")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "publisher"
        target = root / "brain"
        source.mkdir(mode=0o700)
        target.mkdir(mode=0o700)

        def write(path, data):
            fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)

        key = Ed25519PrivateKey.generate()
        write(source / "key", key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
        public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        write(target / "publisher.pem", public)
        scopes = {"erp": ["inventory"], "ops": ["demand_actual"], "market": ["market"]}
        write(target / "evidence_issuers.json", json.dumps({issuer: {
            "company": "A", "public_key_file": "publisher.pem", "public_key_sha256": sha256(public).hexdigest(),
            "kinds": kinds} for issuer, kinds in scopes.items()}).encode())
        roles = {"operator": "operator", "reviewer": "reviewer",
                 "auditor": "auditor", "auditor2": "auditor"}
        tokens = {actor: secrets.token_urlsafe(48) for actor in roles}
        write(target / "principals.json", json.dumps({actor: {
            "role": roles[actor], "company": "A", "token_sha256": sha256(token.encode()).hexdigest()}
            for actor, token in tokens.items()}).encode())
        write(target / "deployment.json", b'{"company":"A","require_signed_evidence":true}')
        license_signer = Ed25519PrivateKey.generate()
        license_public = license_signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        write(target / "issuer_public.pem", license_public)
        write(target / "license_policy.json", json.dumps({"installation_id": "local-verification",
             "issuer_public_key_sha256": sha256(license_public).hexdigest()}).encode())
        beginning = datetime.now(timezone.utc) - timedelta(minutes=1)
        end = beginning + timedelta(minutes=10)
        grant = json.dumps({"contract": "brain.entitlement/v1", "product": "SUPER SEZAR BRAIN",
                            "installation_id": "local-verification",
                            "operations": ["health", "ingest_signed_csv", "recommend", "forecast_create", "market_trend",
                                           "governance_policy_create", "governance_policy_submit",
                                           "governance_policy_approve", "governance_request",
                                           "governance_approve", "governance_execute"],
                            "valid_from": beginning.isoformat().replace("+00:00", "Z"),
                            "expires_at": end.isoformat().replace("+00:00", "Z")}).encode()
        write(target / "entitlement.json", grant)
        write(target / "entitlement.sig", license_signer.sign(grant))

        def call(actor, operation, params, *flags, rejection=False):
            body = governed_cli_call(runtime, target, tokens, roles, actor, operation, params,
                                     flags=("--require-license", *flags), timeout=20)
            assert body.get("ok") is (not rejection), body
            return body

        now = datetime.now(timezone.utc)
        valid_from = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        expires = (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")

        def signed_export(issuer, kind, content, mapping):
            metadata = {"issuer": issuer, "kind": kind, "company": "A", "as_of": "2026-12-12",
                        "mapping": mapping, "valid_from": valid_from, "expires_at": expires}
            write(source / "meta.json", json.dumps(metadata).encode())
            write(source / "source.csv", content)
            return json.loads(subprocess.check_output([sys.executable, str(signing),
                "--metadata", str(source / "meta.json"), "--csv", str(source / "source.csv"),
                "--key", str(source / "key")], text=True, timeout=20))["input"]

        assert call("auditor", "health", {}, "--initialize")["result"]["schema"] == 16
        assert call("auditor", "backup", {"name": "disallowed.sqlite"}, rejection=True)["error"] == "PermissionError"
        erp = signed_export("erp", "inventory", b"Org,SKU,Date,Stock,Avg,SD,Lead\r\nA,X,2026-12-10,25,10,2,2\r\n",
                   dict(company="Org", product="SKU", day="Date", on_hand="Stock", average_daily_demand="Avg",
                        demand_sd_daily="SD", lead_time_days="Lead"))
        assert call("operator", "ingest_signed_csv", {**erp, "content": erp["content"].replace("\r\n", "\n")},
                    rejection=True)["error"] == "PermissionError"
        imported = call("operator", "ingest_signed_csv", erp)["result"]
        result = call("operator", "recommend", {"evidence_id": imported["records"][0]["id"]})["result"]
        assert result["trace"]["evidence"]["signed_export"] == imported["signed_export"]
        assert result["trace"]["recommended"] == "HOLD"
        ops = signed_export("ops", "demand_actual", b"c,sku,d,n\nA,X,2026-12-09,5\nA,X,2026-12-10,9\n",
                            dict(company="c", product="sku", day="d", units="n"))
        demand = call("operator", "ingest_signed_csv", ops)["result"]
        forecast = call("operator", "forecast_create", {"evidence_ids": [r["id"] for r in demand["records"]],
                        "window": 1, "horizon": 1})["result"]
        assert forecast["backtest"]["mae"] == "4"
        market = signed_export("market", "market",
                        b"c,sku,d,src,value,curr\nA,X,2026-12-09,Peer,100,IQD\nA,X,2026-12-10,Peer,110,IQD\n",
                        dict(company="c", product="sku", day="d", competitor="src", price="value", currency="curr"))
        prices = call("operator", "ingest_signed_csv", market)["result"]
        trend = call("auditor", "market_trend", {"evidence_ids": [r["id"] for r in prices["records"]]})["result"]
        assert trend["change"] == "10"
        return {"mode": "local signer and Brain subprocesses; synthetic files; no live provider",
                "modified_csv_rejected": True, "unlicensed_operation_refused": True, "decision_with_signed_evidence": result["checksum"],
                "erp_receipt": imported["signed_export"], "operations_receipt": demand["signed_export"],
                "forecast_version": forecast["version"], "market_receipt": prices["signed_export"],
                "market_change": trend["change"]}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
