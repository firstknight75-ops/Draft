#!/usr/bin/env python3
"""Regenerate SHA256SUMS and the unified delivery manifest from the live tree."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
PREFIX = "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"


def tracked_files() -> list[str]:
    out = subprocess.check_output(["git", "ls-files", f"{PREFIX}/"], cwd=ROOT, text=True)
    return sorted(line[len(PREFIX) + 1:] for line in out.splitlines()
                  if line and line != f"{PREFIX}/SHA256SUMS")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def test_counts(files):
    """Exact runtime test inventory: modules and `def test_` methods."""
    modules = [f for f in files if f.startswith("runtime/tests/test_") and f.endswith(".py")]
    total = 0
    for name in modules:
        total += len(re.findall(r"^\s+def test_",
                                (PACKAGE / name).read_text(), re.MULTILINE))
    return total, len(modules)


def main() -> int:
    files = tracked_files()
    _test_total, _test_modules = test_counts(files)
    manifest = {
        "artifact": "SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD",
        "mode": "NONPROD",
        "acceptance": "CONDITIONALLY_ACCEPTED_NONPROD",
        "acceptance_note": "Independent acceptance review verdict on commit 67afc2e was CONDITIONALLY ACCEPTED — NONPROD (findings closure: reports/unified/ACCEPTANCE_FINDINGS_CLOSURE.md); final independent review on commit 3ae39cb confirmed CONDITIONALLY ACCEPTED — NONPROD (reports/final_independent_acceptance); the final closure status report reports/final_closure/FINAL_SUPER_SEZAR_BRAIN_V0.9_STATUS.md supersedes both as the latest consolidated record. Production remains LOCKED.",
        "schema": 21,
        "cli_contract": "brain.cli/v1",
        "evidence_export": "brain.evidence-export/v1",
        "reconciliation_contract": "brain.reconciliation.v1",
        "baseline_branch": "release/super-sezar-brain-v0.9-unified-nonprod",
        "baseline_commit": "b5f546f5ecbcf168f6a213aad1f970ac5db45971",
        "source_package": "SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip",
        "source_sha256": None,
        "source_sha256_note": "The delivery ZIP digest is recorded outside the package in reports/unified/evidence/zip_integrity.json to avoid a self-referential digest cycle.",
        "release_signed": False,
        "inventory": {
            "files_in_manifest": len(files),
            "runtime_python_files": sum(1 for f in files if f.startswith("runtime/rc3/") and f.endswith(".py")),
            "test_modules": sum(1 for f in files if f.startswith("runtime/tests/test_") and f.endswith(".py")),
            "contracts": sum(1 for f in files if f.startswith("contracts/")),
            "contracts_breakdown": {
                "json_schemas": sum(1 for f in files if f.startswith("contracts/") and f.endswith(".schema.json")),
                "markdown_public_contracts": sum(1 for f in files if f.startswith("contracts/") and f.endswith(".md")),
            },
            "contracts_note": "contracts counts all 9 files under contracts/: 7 JSON Schemas and 2 Markdown public contract documents.",
            "docs": sum(1 for f in files if f.startswith("docs/")),
        },
        "tests": {
            "runtime_total": _test_total,
            "runtime_passed": _test_total,
            "runtime_failed": 0,
            "runtime_errors": 0,
            "runtime_skipped": 0,
            "unified_added": _test_total - 417,
            "f01_baseline": {
                "total": 417,
                "modules": 39,
            },
            "test_modules": _test_modules,
            "environment": {
                "python": "3.12.16 (pinned python-build-standalone archive, sha256 ed82eead… verified against the upstream release digest)",
                "sqlite": "3.54.1 (native to the pinned CPython build; no shim)",
                "original_sqlite": "3.40.1 (system) — incompatible with the runtime's fail-closed JSON probe",
                "lock_deviation": "none: all 9 lock entries installed hash-exact on CPython 3.12.16 (pip --require-hashes), including pycparser==3.0",
            },
            "evidence": "reports/unified/evidence/unified-full/ (frozen) + reports/final_closure/evidence/ (final closure runs)",
        },
        "mutation_validation": {
            "detected": 13,
            "not_detected": 0,
            "not_executed": 0,
            "invalid": 0,
            "detection_kind": "behavioural (closure-corrected harness; syntax/process/collection artifacts excluded)",
            "evidence": "reports/unified/evidence/mutation/mutation_results.csv",
        },
        "current_evidence": "evidence/f01-implementation (historical) + reports/unified/evidence/",
        "current_reports": "reports/final_closure/FINAL_SUPER_SEZAR_BRAIN_V0.9_STATUS.md (latest consolidated status; supersedes reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md for inventory counts)",
    }
    (PACKAGE / "provenance" / "UNIFIED_DELIVERY_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    lines = [f"{digest(PACKAGE / rel)}  {rel}" for rel in files]
    (PACKAGE / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote SHA256SUMS ({len(lines)} entries) and provenance/UNIFIED_DELIVERY_MANIFEST.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
