"""Adapter protocols; future integrations are explicitly read-only."""
from __future__ import annotations
from pathlib import Path
from typing import Protocol


class InputAdapter(Protocol):
    source_type: str

    def parse(self, raw: bytes) -> dict:
        """Parse exact source bytes into {columns: [...], rows: [...]} without side effects."""


class ReadOnlyIntegrationAdapter(Protocol):
    """Extension point for ERP/BI/database reads. No write or decision methods by design."""

    source_type: str

    def fetch_snapshot(self, *, source_id: str, query: dict, as_of_timestamp: str) -> bytes:
        """Return a bounded immutable snapshot; never mutate the remote system."""


def read_stable_file(path: str | Path, *, maximum_bytes: int = 5_000_000) -> bytes:
    """Read a finalized regular file and reject common partial-upload/temp markers."""
    path = Path(path)
    if path.name.startswith(("~$", ".")) or path.suffix.lower() in {".part", ".partial", ".tmp", ".temp"}:
        raise ValueError("partial or temporary upload is not eligible for ingestion")
    before = path.stat(follow_symlinks=False)
    if not path.is_file() or path.is_symlink():
        raise ValueError("input must be a regular, non-symlink file")
    if before.st_size <= 0 or before.st_size > maximum_bytes:
        raise ValueError("file is empty or exceeds the 5 MB input limit")
    with path.open("rb") as source:
        content = source.read(maximum_bytes + 1)
    after = path.stat(follow_symlinks=False)
    if (len(content) != before.st_size or len(content) > maximum_bytes or
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) !=
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)):
        raise ValueError("file changed or was incomplete while being read")
    return content
