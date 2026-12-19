"""N1-01 architecture regression guards for the sector-neutral Brain boundary.

Known sector keywords below are targeted regression tripwires, not proof of
semantic isolation or exhaustive detection of all sector-specific logic.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[3]
PROJECT_PREFIX = ROOT.relative_to(REPO_ROOT).as_posix()
CORE = ROOT / "runtime" / "rc3" / "independent"
ADAPTERS = ROOT / "sector_adapters"
SECTOR_RULE_MARKERS = ("fefo", "real estate", "landlord", "tenant screening")
SECTOR_PACKAGE_MARKERS = ("sector_adapters", "fefo", "real_estate", "realestate")
PKGUTIL_DISCOVERY_APIS = {"walk_packages", "iter_modules"}


def py_files(directory: Path):
    return sorted(directory.rglob("*.py")) if directory.exists() else []


def imports_in_source(source: str, filename: str = "<source>"):
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


def imports_in(path: Path):
    yield from imports_in_source(path.read_text(encoding="utf-8"), str(path))


def dynamic_loading_calls(source: str, filename: str = "<source>") -> list[str]:
    """Find selected dynamic-loader calls through direct and simple name aliases.

    Literal standard-library module names are allowed. Computed names and
    literal non-stdlib names are violations; package discovery calls are always
    reported. This is bounded AST alias analysis, not complete Python data-flow
    or control-flow analysis; indirect aliases outside these forms are not
    guaranteed to be detected.
    """
    tree = ast.parse(source, filename=filename)
    importlib_names = {"importlib"}
    builtins_names = {"builtins"}
    direct_loader_names = {"__import__"}
    import_module_names = set()
    pkgutil_names = {"pkgutil"}
    pkgutil_discovery_names = set()
    assignments = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "importlib":
                    importlib_names.add(alias.asname or "importlib")
                elif alias.name == "builtins":
                    builtins_names.add(alias.asname or "builtins")
                elif alias.name == "pkgutil":
                    pkgutil_names.add(alias.asname or "pkgutil")
        elif isinstance(node, ast.ImportFrom):
            if node.module == "importlib":
                for alias in node.names:
                    if alias.name == "import_module":
                        import_module_names.add(alias.asname or alias.name)
            elif node.module == "builtins":
                for alias in node.names:
                    if alias.name == "__import__":
                        direct_loader_names.add(alias.asname or alias.name)
            elif node.module == "pkgutil":
                for alias in node.names:
                    if alias.name in PKGUTIL_DISCOVERY_APIS:
                        pkgutil_discovery_names.add(alias.asname or alias.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and value is not None:
                    assignments.append((target.id, value))

    def dotted_name(node: ast.AST) -> str | None:
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
            return ".".join(reversed(parts))
        return None

    # Resolve simple aliases, including alias chains, without evaluating code.
    for _ in range(len(assignments) + 1):
        changed = False
        for target, value in assignments:
            value_name = dotted_name(value)
            is_loader = (
                isinstance(value, ast.Name) and value.id in direct_loader_names | import_module_names
            ) or value_name in {
                *(f"{module}.__import__" for module in builtins_names),
                *(f"{module}.import_module" for module in importlib_names),
            }
            if is_loader and target not in direct_loader_names | import_module_names:
                # Keep both call families recognizable; the eventual import
                # module argument receives the same policy for either loader.
                direct_loader_names.add(target)
                changed = True
        if not changed:
            break

    def imported_module(call: ast.Call) -> str | None:
        argument = call.args[0] if call.args else next(
            (kw.value for kw in call.keywords if kw.arg in {"name", "module_name"}), None
        )
        return argument.value if isinstance(argument, ast.Constant) and isinstance(argument.value, str) else None

    def stdlib_literal(module: str | None) -> bool:
        if not module:
            return False
        root = module.split(".", 1)[0]
        return root in getattr(sys, "stdlib_module_names", set())

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = dotted_name(node.func)
        is_import_call = name in direct_loader_names | import_module_names
        if name and "." in name:
            prefix, method = name.rsplit(".", 1)
            is_import_call = is_import_call or (
                prefix in importlib_names and method == "import_module"
            ) or (prefix in builtins_names and method == "__import__")
            if prefix in pkgutil_names and method in PKGUTIL_DISCOVERY_APIS:
                found.append(name)
                continue
        if name in pkgutil_discovery_names:
            found.append(name)
            continue
        if is_import_call:
            module = imported_module(node)
            if not stdlib_literal(module):
                found.append(f"{name}({module!r})" if module is not None else f"{name}(computed)")
    return found


def adapter_core_imports(source: str, filename: str = "<adapter>") -> list[str]:
    """Imports that improperly reach into Brain implementation package rc3."""
    return [name for name in imports_in_source(source, filename)
            if name == "rc3" or name.startswith("rc3.")]


class SectorBoundaryArchitectureTests(unittest.TestCase):
    def test_core_has_no_sector_imports_or_detected_dynamic_loading(self):
        for path in py_files(CORE):
            source = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(ROOT)):
                for call in dynamic_loading_calls(source, str(path)):
                    self.fail(f"dynamic import/discovery call {call!r} in {path.relative_to(ROOT)}")
                for module in imports_in_source(source, str(path)):
                    normalized = module.lower().replace("-", "_")
                    self.assertFalse(
                        any(marker in normalized for marker in SECTOR_PACKAGE_MARKERS),
                        f"sector package import {module!r} in {path.relative_to(ROOT)}",
                    )

    def test_dynamic_loading_detector_positive_and_negative_cases(self):
        positive_cases = (
            "__import__('sector_adapter')",
            "__import__(module_name)",
            "__import__('rc3.independent.store')",
            "import importlib as il\nil.import_module('sector_adapter')",
            "import importlib as il\nil.import_module(target_module)",
            "from importlib import import_module as load\nload('sector_adapter')",
            "from importlib import import_module\nimport_module(computed_name)",
            "loader = __import__\nloader('sector_adapter')",
            "from builtins import __import__ as loader\nloader('sector_adapter')",
            "import importlib\nloader = importlib.import_module\nloader('sector_adapter')",
            "import pkgutil as pu\nlist(pu.walk_packages())",
            "from pkgutil import iter_modules as discover\nlist(discover())",
        )
        for source in positive_cases:
            with self.subTest(source=source):
                self.assertTrue(dynamic_loading_calls(source))
        harmless_cases = (
            "# importlib.import_module('not_real')",
            "note = 'pkgutil.walk_packages is mentioned in documentation'",
            "def importlib_helper():\n    return 'no dynamic load'",
            "import json\njson.loads('{}')",
            "__import__('json').loads('{}')",
            "import importlib\nimportlib.import_module('json')",
            "from importlib import import_module\nimport_module('json.decoder')",
            "loader = __import__\nloader('json')",
            "from builtins import __import__ as loader\nloader('json.decoder')",
            "import importlib\nloader = importlib.import_module\nloader('json')",
        )
        for source in harmless_cases:
            with self.subTest(source=source):
                self.assertEqual(dynamic_loading_calls(source), [])

    def test_core_has_no_known_sector_business_rule_markers(self):
        for path in py_files(CORE):
            text = path.read_text(encoding="utf-8").lower()
            for marker in SECTOR_RULE_MARKERS:
                with self.subTest(path=path.relative_to(ROOT), marker=marker):
                    self.assertNotIn(marker, text)

    def test_synthetic_adapters_reject_direct_rc3_imports(self):
        # Temporary synthetic adapter modules exercise both prohibited forms,
        # even while the reserved adapter directory contains no implementations.
        forbidden = (
            "import rc3",
            "from rc3 import independent",
            "import rc3.independent.store",
            "from rc3.independent import store",
        )
        with tempfile.TemporaryDirectory() as tmp:
            for index, source in enumerate(forbidden):
                path = Path(tmp) / f"adapter_{index}.py"
                path.write_text(source + "\n", encoding="utf-8")
                with self.subTest(source=source):
                    self.assertTrue(adapter_core_imports(path.read_text(), str(path)))

    def test_public_cli_and_integration_imports_are_permitted(self):
        permitted = (
            "from sezar.integration import client\n"
            "import subprocess, sys\n"
            "subprocess.run([sys.executable, '-m', 'rc3.independent', '--help'])\n"
        )
        self.assertEqual(adapter_core_imports(permitted), [])
        self.assertEqual(dynamic_loading_calls(permitted), [])

    def test_real_adapter_sources_do_not_bypass_public_boundary(self):
        # Also enforce the rule against any adapter implementation added later.
        for path in py_files(ADAPTERS):
            with self.subTest(path=path.relative_to(ROOT)):
                source = path.read_text(encoding="utf-8")
                self.assertEqual(adapter_core_imports(source, str(path)), [])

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
        names = (
            "contracts/brain.cli.v1.schema.json",
            "contracts/brain.management.v1.schema.json",
            "contracts/brain.workflow-event.v1.schema.json",
        )
        for name in names:
            with self.subTest(contract=name):
                working = (ROOT / name).read_bytes()
                baseline = subprocess.run(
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
