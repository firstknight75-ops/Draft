"""Record independent old/new regression results without combining counts."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time

base, source, previous, interpreter = [Path(arg).resolve() for arg in sys.argv[1:5]]
logs = base / "logs"
version_archives = [None, None, None, None, None, Path(sys.argv[5]).resolve(), None]
scripts = ["verify_cli_learning", "verify_forecast_cli", "verify_representative_integration", "verify_runtime",
           "verify_signed_source_cli", "verify_v4_upgrade", "verify_workflow_cli"]
jobs = [("baseline-v07-unittest", previous, ["-m", "unittest", "discover", "-s", "runtime/tests", "-v"]),
        ("v08-unittest", source, ["-m", "unittest", "discover", "-s", "runtime/tests", "-v"])]
for script, archive in zip(scripts, version_archives):
    args = [f"verification/{script}.py", *([str(archive)] if archive else [])]
    jobs.append((script, source, args))
for version, archive in zip((6,7),sys.argv[6:8]):
    jobs.append((f"verify_v{version}_upgrade", source,
                 ["verification/verify_v4_upgrade.py", "--from-schema", str(version), str(Path(archive).resolve())]))

def execute(job):
    name, cwd, args = job
    log = logs / (name + ".log")
    env = {k:v for k,v in os.environ.items() if not k.startswith("SEZAR_")}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(cwd / "runtime"))
    command = [str(interpreter), *args]
    start = time.monotonic()
    with log.open("w") as stream:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=stream,
                                stderr=subprocess.STDOUT, timeout=180)
    return {"name":name, "cwd":str(cwd), "command":command, "exit_code":result.returncode,
            "seconds":round(time.monotonic()-start,3), "log":str(log.relative_to(base)),
            "environment":{k:env[k] for k in ("PYTHONDONTWRITEBYTECODE","PYTHONPATH")}}

with ThreadPoolExecutor(max_workers=5) as pool:
    results = list(pool.map(execute,jobs))
(base / "commands.json").write_text(json.dumps(results,indent=2)+"\n")
for row in results:
    print(row["name"],row["exit_code"],row["seconds"],flush=True)
sys.exit(any(row["exit_code"] != 0 for row in results))
