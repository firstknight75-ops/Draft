"""Supplemental public receipt probe with two processes and pipe synchronization."""
import json
from pathlib import Path
import subprocess
import sys

from review_harness import P, W, Brain, Intelligence, Reconciliation, corrected


def worker(args):
    folder, correction, original, output = args
    brain = Brain(Path(folder), P, company="ACME")
    service = Reconciliation(brain)
    print("READY", flush=True)
    if sys.stdin.readline().strip() != "START":
        raise RuntimeError("missing release signal")
    print(json.dumps(service.review_impact("rev", correction, "shared-receipt", original,
                                           "record_recalculation", "AUTH", output)))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        worker(sys.argv[1:])
    else:
        fixture = W()
        correction, _, replacement, original = corrected(fixture)
        fixture.req(correction, original)
        output = Intelligence(fixture.b).performance("aud", "ACME", [replacement], ["site"])["version"]
        before = fixture.count("evidence_impact_review")
        children = [subprocess.Popen([sys.executable, "-B", __file__, str(fixture.path),
                                      correction, original, output], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                    for _ in range(2)]
        try:
            assert all(child.stdout.readline().strip() == "READY" for child in children)
            for child in children:
                child.stdin.write("START\n")
                child.stdin.flush()
            results = [child.communicate(timeout=25) for child in children]
            assert all(child.returncode == 0 for child in children), results
            receipts = [json.loads(stdout) for stdout, _ in results]
            assert receipts[0] == receipts[1]
            assert fixture.count("evidence_impact_review") == before + 1
            print(json.dumps({"workers": [child.pid for child in children],
                              "receipt_writes": 1, "identical_replays": True}, indent=2))
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.wait()
