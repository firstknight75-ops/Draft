"""Run separately identified source suites and record timing/exit status."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time

work, logs, v4, v6 = map(lambda p: Path(p).resolve(), sys.argv[1:5])
py = work / "venv/bin/python"
package = "SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.7"
first = work / "first" / package
repeat = work / "repeat" / package
suites = [
    ("v07-unit", first, ["-m", "coverage", "run", "--branch", "--source=rc3", "-m", "unittest", "discover", "-s", "runtime/tests", "-v"]),
    ("v07-unit-clean-repeat", repeat, ["-m", "unittest", "discover", "-s", "runtime/tests", "-v"]),
]
for name in ("verify_cli_learning", "verify_forecast_cli", "verify_representative_integration", "verify_runtime",
             "verify_signed_source_cli", "verify_workflow_cli", "verify_v4_upgrade"):
    suites.append((name, first, ["verification/" + name + ".py", *([str(v4)] if name == "verify_v4_upgrade" else [])]))
suites.extend([
    ("verify_v6_upgrade", first, ["verification/verify_v4_upgrade.py", "--from-schema", "6", str(v6)]),
    ("verify_workflow_cli-clean-repeat", repeat, ["verification/verify_workflow_cli.py"]),
    ("audit-cli", repeat, [str(logs.parent / "tools/audit_cli.py"), str(repeat)]),
    ("brain-v5-unit", work / "brain-v5", ["-m", "unittest", "discover", "-s", "runtime/tests", "-v"]),
    ("rc4-targeted", work / "rc4", ["-m", "unittest", "-v", *[
        "tests." + name for name in ("test_phase1_d01_d02_d03_d04", "test_phase1_d05_d06_d07_d08_d09",
        "test_phase1_d10_operational_learning", "test_phase1_d11_d12_d13", "test_phase1_d14_security_and_trust",
        "test_phase1_unified_e2e_and_ops")]]),
    ("final-blocker-targeted", work / "final-blocker", ["-m", "unittest", "-v", *[
        "tests." + name for name in ("test_phase1_approval_integrity", "test_phase1_verify_stack",
        "test_phase1_security_scan_rc3", "test_phase1_data_understanding", "test_phase1_learning_adoption",
        "test_phase1_management_effectiveness", "test_phase1_market_intelligence", "test_phase1_trust_workspace")]]),
])

def run(task):
    name, cwd, args = task
    log = logs / f"{name}.log"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": str(cwd / "runtime") if (cwd / "runtime").is_dir() else str(cwd),
           "COVERAGE_FILE": str(work / ".coverage")}
    for key in list(env):
        if key.startswith("SEZAR_"):
            env.pop(key)
    started = time.monotonic()
    try:
        with log.open("w") as stream:
            result = subprocess.run([str(py), *args], cwd=cwd, env=env,
                                    stdout=stream, stderr=subprocess.STDOUT, timeout=240)
        status = result.returncode
    except subprocess.TimeoutExpired:
        status = None
    row = {"name": name, "cwd": str(cwd), "command": [str(py), *args],
           "environment": {key: env[key] for key in ("PYTHONDONTWRITEBYTECODE","PYTHONPATH","COVERAGE_FILE")},
           "seconds": round(time.monotonic()-started, 3), "exit_code": status, "log": "logs/" + log.name}
    print(json.dumps(row), flush=True)
    return row

with ThreadPoolExecutor(max_workers=6) as pool:
    events = list(pool.map(run, suites))
    if events[0]["exit_code"] == 0:
        events.append(run(("v07-coverage", first, ["-m", "coverage", "report", "-m"])))
(logs.parent / "command-results.json").write_text(json.dumps(events, indent=2) + "\n")
