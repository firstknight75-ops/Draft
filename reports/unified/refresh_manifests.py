#!/usr/bin/env python3
"""Regenerate SHA256SUMS and the unified delivery manifest from the live tree."""
from __future__ import annotations

import hashlib
import json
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


def main() -> int:
    files = tracked_files()
    manifest = {
        "artifact": "SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD",
        "mode": "NONPROD",
        "acceptance": "PENDING_INDEPENDENT_ACCEPTANCE",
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
            "docs": sum(1 for f in files if f.startswith("docs/")),
        },
        "tests": {
            "runtime_total": 437,
            "runtime_passed": 437,
            "runtime_failed": 0,
            "runtime_errors": 0,
            "runtime_skipped": 0,
            "unified_added": 20,
            "environment": {
                "python": "3.11.2",
                "sqlite": "3.51.1 (pysqlite3-binary 0.5.4.post2 compatibility shim)",
                "original_sqlite": "3.40.1 (system) — incompatible with the runtime's fail-closed JSON probe",
            },
            "evidence": "reports/unified/evidence/unified-full/",
        },
        "mutation_validation": {
            "detected": 13,
            "not_detected": 0,
            "not_executed": 0,
            "evidence": "reports/unified/evidence/mutation/mutation_results.csv",
        },
        "current_evidence": "evidence/f01-implementation (historical) + reports/unified/evidence/",
        "current_reports": "reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md",
    }
    (PACKAGE / "provenance" / "UNIFIED_DELIVERY_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    lines = [f"{digest(PACKAGE / rel)}  {rel}" for rel in files]
    (PACKAGE / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote SHA256SUMS ({len(lines)} entries) and provenance/UNIFIED_DELIVERY_MANIFEST.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
