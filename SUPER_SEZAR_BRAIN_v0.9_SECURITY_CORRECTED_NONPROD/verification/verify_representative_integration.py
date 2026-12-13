"""Representative CSV and independent process recovery; no production systems are contacted."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile


def provider(cert, key, captures):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with open(captures, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(body, ensure_ascii=False) + "\n")
            response = json.dumps({"action": "REVIEW", "records": body["records"]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        print(server.server_port, flush=True)
        server.serve_forever()


def verify():
    runtime = Path(__file__).resolve().parents[1] / "runtime"
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        db_dir = base / "brain"
        db_dir.mkdir(mode=0o700)
        roles = ("operator", "auditor", "ai_operator")
        tokens = {role: secrets.token_urlsafe(48) for role in roles}
        principal = db_dir / "principals.json"
        principal.write_text(json.dumps({role: {"role": role, "company": "IQ-FIXTURE",
                                   "token_sha256": sha256(token.encode()).hexdigest()}
                                   for role, token in tokens.items()}))
        principal.chmod(0o600)
        configuration = db_dir / "deployment.json"
        configuration.write_text('{"company":"IQ-FIXTURE"}')
        configuration.chmod(0o600)
        key, cert = base / "tls.key", base / "tls.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        mapping_key = base / "mapping_key"
        mapping_key.write_bytes(os.urandom(32))
        mapping_key.chmod(0o600)
        captures = base / "captures.jsonl"

        def call(role, operation, data, *flags, directory=db_dir, endpoint=None, rejection=False):
            env = {**os.environ, "SEZAR_BRAIN_TOKEN": tokens[role]}
            if endpoint:
                env.update(SEZAR_TRUST_ENDPOINT=endpoint, SEZAR_TRUST_TOKEN="fixture-token",
                           SEZAR_TRUST_MAPPING_KEY_FILE=str(mapping_key), SSL_CERT_FILE=str(cert))
            process = subprocess.run([sys.executable, "-m", "rc3.independent", "--directory", str(directory),
                                      "--actor", role, *flags], cwd=runtime,
                                     input=json.dumps({"contract": "brain.cli/v1", "operation": operation,
                                                       "input": data}), capture_output=True, text=True, env=env,
                                     timeout=20)
            result = json.loads(process.stdout)
            assert process.returncode == int(rejection), result
            return result

        def csv_export(kind, source, data, mapping):
            result = call("operator", "ingest_csv", {"kind": kind, "source": source, "content": data,
                          "mapping": mapping, "as_of": "2026-12-12"})["result"]
            return [entry["id"] for entry in result["records"]], result["export_digest"]

        def start_provider():
            proc = subprocess.Popen([sys.executable, __file__, "--provider", str(cert), str(key),
                                     str(captures)], stdout=subprocess.PIPE, text=True)
            return proc, f"https://localhost:{int(proc.stdout.readline())}/review"

        def stop_provider(proc):
            proc.terminate()
            proc.wait(timeout=5)
            proc.stdout.close()

        call("auditor", "health", {}, "--initialize")
        inventory, erp_hash = csv_export("inventory", "ERP read-only export fixture",
            "Org,SKU,Date,Stock,Avg,SD,Lead\nIQ-FIXTURE,BOX-A,2026-12-10,25,10,2,2\n",
            dict(company="Org", product="SKU", day="Date", on_hand="Stock", average_daily_demand="Avg",
                 demand_sd_daily="SD", lead_time_days="Lead"))
        demand, op_hash = csv_export("demand_actual", "Warehouse observation fixture",
            "co,item,dt,count\nIQ-FIXTURE,BOX-A,2026-12-09,5\nIQ-FIXTURE,BOX-A,2026-12-10,9\n",
            dict(company="co", product="item", day="dt", units="count"))
        prices, market_hash = csv_export("market", "Market bulletin fixture",
            "co,sku,day,source,price,currency\nIQ-FIXTURE,BOX-A,2026-12-09,Peer,100,IQD\n"
            "IQ-FIXTURE,BOX-A,2026-12-10,Peer,110,IQD\n",
            dict(company="co", product="sku", day="day", competitor="source", price="price", currency="currency"))
        decision = call("operator", "recommend", {"evidence_id": inventory[0]})["result"]
        assert decision["trace"]["recommended"] == "HOLD"
        assert call("operator", "forecast_create",
                    {"evidence_ids": demand, "window": 1, "horizon": 2})["result"]["backtest"]["mae"] == "4"
        assert call("auditor", "market_trend", {"evidence_ids": prices})["result"]["change"] == "10"
        request = {"records": [{"company": "IQ-FIXTURE", "customer": "Local customer",
                                "day": "2026-12-10", "amount": "120.0100", "quantity": 5}]}
        proc, endpoint = start_provider()
        try:
            assert call("ai_operator", "trust", request, endpoint=endpoint)["result"]["records"] == request["records"]
        finally:
            stop_provider(proc)
        assert call("ai_operator", "trust", request, endpoint=endpoint, rejection=True)["error"] == "TrustError"
        assert call("auditor", "replay", {"decision_id": decision["decision_id"]})["result"] == decision["trace"]
        call("auditor", "backup", {"name": "snapshot.sqlite"})
        recovered = base / "recovered"
        recovered.mkdir(mode=0o700)
        for filename in ("deployment.json", "principals.json"):
            shutil.copy2(db_dir / filename, recovered / filename)
        shutil.copy2(db_dir / "snapshot.sqlite", recovered / "brain.sqlite")
        assert call("auditor", "replay", {"decision_id": decision["decision_id"]},
                    directory=recovered)["result"] == decision["trace"]
        proc, endpoint = start_provider()
        try:
            assert call("ai_operator", "trust", request, directory=recovered,
                        endpoint=endpoint)["result"]["records"] == request["records"]
        finally:
            stop_provider(proc)
        wire = captures.read_text(encoding="utf-8").splitlines()
        assert len(wire) == 2
        assert all("Local customer" not in line and "IQ-FIXTURE" not in line for line in wire)
        assert all(json.loads(line)["records"][0]["amount"] == "120.0100" for line in wire)
        return {"mode": "representative fixtures; one host, separate Brain and provider processes",
                "erp_export_sha256": erp_hash, "operations_export_sha256": op_hash,
                "market_bulletin_sha256": market_hash, "provider_failure_closed": True,
                "provider_restart_verified": True, "sqlite_restore_replay_verified": True,
                "provider_received_only_pseudonyms_for_protected_names": True,
                "live_erp_market_or_ai_provider": False, "two_physical_servers_verified": False}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--provider":
        provider(*sys.argv[2:])
    else:
        print(json.dumps(verify(), indent=2))
