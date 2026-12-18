#!/usr/bin/env python3
"""Sharded unittest runner for the SUPER SEZAR BRAIN v0.9 NONPROD runtime.

Runs the runtime test discovery suite partitioned across N worker processes and
writes one raw log per shard plus a machine-readable summary.  The SQLite
shim path (if any) must be supplied through PYTHONPATH by the caller.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"


def discover(env: dict[str, str]) -> list[str]:
    code = (
        "import unittest, json\n"
        "loader = unittest.defaultTestLoader\n"
        "def names(s):\n"
        "    for c in s:\n"
        "        if isinstance(c, unittest.TestSuite):\n"
        "            yield from names(c)\n"
        "        else:\n"
        "            yield c.id()\n"
        "ids = list(names(loader.discover('runtime/tests', top_level_dir='runtime')))\n"
        "print(json.dumps(ids))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=PACKAGE, env=env,
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def main() -> int:
    shards = int(os.environ.get("SHARDS", "2"))
    logdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports/unified/evidence/runs"
    logdir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    ids = discover(env)
    # Simple round-robin keeps long end-to-end classes distributed.
    groups = [[] for _ in range(shards)]
    for index, test in enumerate(ids):
        groups[index % shards].append(test)
    procs = []
    start = time.time()
    for index, group in enumerate(groups):
        args = [sys.executable, "-m", "unittest", "-v", *group]
        log = logdir / f"shard-{index}.log"
        handle = log.open("w", encoding="utf-8")
        procs.append((index, subprocess.Popen(args, cwd=PACKAGE, env=env,
                                              stdout=handle, stderr=subprocess.STDOUT), log, handle))
    results = {}
    rc = 0
    for index, proc, log, handle in procs:
        code = proc.wait()
        handle.close()
        results[index] = code
        if code != 0:
            rc = 1
    summary = {"tests": len(ids), "shards": shards, "exit_codes": results,
               "duration_seconds": round(time.time() - start, 3),
               "log_dir": str(logdir)}
    (logdir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
