"""Run the original literal mutation definitions where they match uniquely."""
import ast
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

source = Path(sys.argv[1])
runtime_checkout = Path(sys.argv[2])
module = ast.parse(source.read_text())
data = {}
for node in module.body:
    if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in {"PKG", "R", "TESTS", "M"}):
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), data)
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(["id", "origin", "file", "original_selector", "original_replacement",
                 "selector_matches", "status", "exit_code", "test_evidence"])
for name, (file, old, new) in data["M"].items():
    runtime = runtime_checkout / data["PKG"]
    content = (runtime / file).read_text()
    count = content.count(old)
    fields = [name, "original", file, old, new, count]
    if count != 1:
        writer.writerow([*fields, "NOT EXECUTED", "", "Original selector is not unique in this source"])
        continue
    with tempfile.TemporaryDirectory() as temporary:
        copied = Path(temporary) / "runtime"
        shutil.copytree(runtime, copied)
        (copied / file).write_text(content.replace(old, new))
        result = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", *data["TESTS"]],
                                cwd=copied / "tests", env={**os.environ, "PYTHONPATH": str(copied)},
                                capture_output=True, text=True)
    writer.writerow([*fields, "DETECTED" if result.returncode else "NOT DETECTED",
                     result.returncode, result.stderr.rstrip()])
