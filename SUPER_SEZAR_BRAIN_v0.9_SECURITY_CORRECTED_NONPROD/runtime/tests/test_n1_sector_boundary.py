"""N1-01 architecture guards for the sector-neutral Brain boundary."""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[3]
PROJECT_PREFIX = ROOT.relative_to(REPO_ROOT).as_posix()
CORE = ROOT / "runtime" / "rc3" / "independent"
ADAPTERS = ROOT / "sector_adapters"
SECTOR_RULE_MARKERS = ("fefo", "real estate", "landlord", "tenant screening")
SECTOR_PACKAGE_MARKERS = ("sector_adapters", "fefo", "real_estate", "realestate")


def py_files(directory: Path):
    return sorted(directory.rglob("*.py")) if directory.exists() else []


def imports_in(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


class SectorBoundaryArchitectureTests(unittest.TestCase):
    def test_core_has_no_sector_package_imports_or_discovery(self):
        for path in py_files(CORE):
            with self.subTest(path=path.relative_to(ROOT)):
                source = path.read_text(encoding="utf-8").lower()
                self.assertNotIn("importlib", source, "dynamic imports/discovery are forbidden in core")
                self.assertNotIn("pkgutil", source, "package discovery is forbidden in core")
                for module in imports_in(path):
                    normalized = module.lower().replace("-", "_")
                    self.assertFalse(
                        any(marker in normalized for marker in SECTOR_PACKAGE_MARKERS),
                        f"sector package import {module!r} in {path.relative_to(ROOT)}",
                    )

    def test_core_has_no_known_sector_business_rule_markers(self):
        for path in py_files(CORE):
            text = path.read_text(encoding="utf-8").lower()
            for marker in SECTOR_RULE_MARKERS:
                with self.subTest(path=path.relative_to(ROOT), marker=marker):
                    self.assertNotIn(marker, text)

    def test_adapters_do_not_bypass_the_versioned_public_boundary(self):
        for path in py_files(ADAPTERS):
            for module in imports_in(path):
                normalized = module.lower()
                self.assertFalse(
                    normalized == "rc3" or normalized.startswith("rc3."),
                    f"adapter {path.relative_to(ROOT)} directly imports Brain module {module!r}; use CLI v1",
                )

    def test_core_only_import_does_not_load_adapter_package(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "runtime")
        script = (
            "import sys; from rc3.independent import cli_contract; "
            "assert not any(name == 'sector_adapters' or "
            "name.startswith('sector_adapters.') for name in sys.modules), "
            "'sector adapter loaded by core import'"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], cwd=ROOT, env=env,
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_v1_contract_files_remain_generic_and_unchanged(self):
        import subprocess as sp
        names = (
            "contracts/brain.cli.v1.schema.json",
            "contracts/brain.management.v1.schema.json",
            "contracts/brain.workflow-event.v1.schema.json",
        )
        for name in names:
            with self.subTest(contract=name):
                working = (ROOT / name).read_bytes()
                baseline = sp.run(
                    ["git", "show", f"7372b61ccd84ad0ff4bfd90f14c0ac444554dfd6:{PROJECT_PREFIX}/{name}"],
                    cwd=REPO_ROOT, capture_output=True, check=False,
                )
                self.assertEqual(baseline.returncode, 0, baseline.stderr.decode(errors="replace"))
                self.assertEqual(working, baseline.stdout, f"v1 contract changed: {name}")
                lowered = working.decode("utf-8").lower()
                for marker in SECTOR_RULE_MARKERS:
                    self.assertNotIn(marker, lowered)


if __name__ == "__main__":
    unittest.main()
