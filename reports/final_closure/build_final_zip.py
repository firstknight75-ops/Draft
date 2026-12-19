#!/usr/bin/env python3
"""Build the final closure NONPROD delivery ZIP and verify it.

Adapted from reports/unified/package_delivery.py for the final closure task:
identical deterministic construction (sorted tracked members, fixed 1980-01-01
timestamps, fixed 0644 permissions, DEFLATE-9, cache/tmp artifacts rejected),
but the integrity record is written under reports/final_closure/evidence/ so
the frozen unified evidence stays untouched.  Run twice to confirm the digest
is reproducible.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
NAME = "SUPER_SEZAR_BRAIN_v0.9_UNIFIED_NONPROD.zip"
DEST = ROOT / NAME
PREFIX = PACKAGE.name
EVIDENCE = ROOT / "reports" / "final_closure" / "evidence"

EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".orig", ".rej"}
EXCLUDED_NAMES = {".DS_Store"}


def tracked() -> list[str]:
    out = subprocess.check_output(["git", "ls-files", f"{PREFIX}/"], cwd=ROOT, text=True)
    return sorted(line for line in out.splitlines() if line)


def main() -> int:
    files = tracked()
    for rel in files:
        path = Path(rel)
        if EXCLUDED_DIRS & set(path.parts):
            raise SystemExit(f"excluded directory present in tracked files: {rel}")
        if path.suffix in EXCLUDED_SUFFIXES or path.name in EXCLUDED_NAMES:
            raise SystemExit(f"excluded artifact present in tracked files: {rel}")
    if DEST.exists():
        DEST.unlink()
    stamp = (1980, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(DEST, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for rel in files:
            source = ROOT / rel
            info = zipfile.ZipInfo(rel, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o644 << 16)
            archive.writestr(info, source.read_bytes())
    digest = hashlib.sha256(DEST.read_bytes()).hexdigest()
    with zipfile.ZipFile(DEST) as archive:
        bad = archive.testzip()
        names = sorted(archive.namelist())
        if names != sorted(files):
            raise SystemExit("ZIP inventory mismatch")
        if bad is not None:
            raise SystemExit(f"corrupt ZIP member: {bad}")
    # Every member must be byte-identical to the tracked file it names.
    mismatched = []
    with zipfile.ZipFile(DEST) as archive:
        for rel in files:
            if archive.read(rel) != (ROOT / rel).read_bytes():
                mismatched.append(rel)
    if mismatched:
        raise SystemExit(f"ZIP member bytes differ from worktree: {mismatched[:5]}")
    report = {
        "file": NAME,
        "sha256": digest,
        "bytes": DEST.stat().st_size,
        "members": len(names),
        "prefix": PREFIX,
        "members_match_git_ls_files": True,
        "members_byte_identical_to_worktree": True,
        "forbidden_artifacts": [],
        "manifest_sha256": hashlib.sha256(
            (PACKAGE / "SHA256SUMS").read_bytes()).hexdigest(),
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "zip_integrity.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
