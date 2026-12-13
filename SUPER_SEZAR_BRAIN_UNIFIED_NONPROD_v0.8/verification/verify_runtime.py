"""Exercise HTTPS transport on loopback and benchmark the local decision path."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import ssl
import statistics
import subprocess
import tempfile
import threading
import time

from rc3.independent.data import TYPES
from rc3.independent.store import Brain
from rc3.independent.trust import MappingCipher, TrustError, TrustWorkspace, https_transport


class Fixture(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append((self.path, body))
        if self.path == "/redirect":
            self.send_response(307)
            self.send_header("Location", "/forbidden")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"action": "REVIEW", "records": body["records"]}).encode())


def verify():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        brain = Brain(root, {"ai": "ai_operator", "local": "operator"}, initialize=True)
        key, cert = root / "temporary.key", root / "temporary.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
             "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        previous = os.environ.get("SSL_CERT_FILE")
        os.environ["SSL_CERT_FILE"] = str(cert)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            root_url = f"https://localhost:{server.server_port}"
            record = {"customer": "Synthetic fixture company", "amount": "00120.0000",
                      "quantity": 5, "cost": "1.400", "debt": "-4.50", "day": "2026-12-09"}
            transport = https_transport(root_url + "/echo", "fixture-token")
            assert TrustWorkspace(brain, transport, MappingCipher(os.urandom(32))).request("ai", [record])["records"] == [record]
            assert Fixture.requests[0][1]["records"][0]["customer"] != record["customer"]
            redirect = https_transport(root_url + "/redirect", "fixture-token")
            try:
                TrustWorkspace(brain, redirect, MappingCipher(os.urandom(32))).request("ai", [record])
            except TrustError:
                pass
            else:
                raise AssertionError("redirect unexpectedly accepted")
            assert [path for path, _ in Fixture.requests] == ["/echo", "/redirect"]
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
            if previous is None:
                os.environ.pop("SSL_CERT_FILE", None)
            else:
                os.environ["SSL_CERT_FILE"] = previous
        row = {"company": "fixture", "product": "sample", "day": "2026-12-12", "on_hand": 30,
               "average_daily_demand": 10, "demand_sd_daily": 2, "lead_time_days": 2}
        evidence = brain.ingest("local", "inventory", "fixture", [row],
                                {key: key for key in TYPES["inventory"]}, "2026-12-12")
        identifier = evidence["records"][0]["id"]
        runtime_ms = []
        for _ in range(200):
            start = time.perf_counter()
            assert brain.recommend("local", identifier)["trace"]["recommended"] == "HOLD"
            runtime_ms.append((time.perf_counter() - start) * 1000)
        brain.db.close()
        return {"https_local_round_trip": "passed", "https_redirect_rejected": "passed",
                "external_provider": "not invoked", "decisions": len(runtime_ms),
                "median_ms": round(statistics.median(runtime_ms), 3),
                "p95_ms": round(statistics.quantiles(runtime_ms, n=20)[18], 3),
                "performance_scope": "serial local SQLite fixture; no SLA asserted"}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
