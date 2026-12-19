"""Input-byte digests and tamper-evident application-level audit sinks."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
from threading import RLock


def canonical_json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class HashChainAuditLog:
    """Append-only-in-process audit sink; hash chaining detects accidental alteration."""
    def __init__(self):
        self._events = []
        self._lock = RLock()

    def append(self, record: dict) -> dict:
        with self._lock:
            previous = self._events[-1]["record_hash"] if self._events else "0" * 64
            body = {"sequence": len(self._events) + 1, "previous_hash": previous, **record}
            body["record_hash"] = sha256_bytes(canonical_json(body))
            self._events.append(body)
            return dict(body)

    def events(self) -> tuple[dict, ...]:
        with self._lock:
            return tuple(dict(event) for event in self._events)

    def verify(self) -> bool:
        with self._lock:
            previous = "0" * 64
            for expected_seq, event in enumerate(self._events, 1):
                body = {key: value for key, value in event.items() if key != "record_hash"}
                if (event.get("sequence") != expected_seq or event.get("previous_hash") != previous or
                        sha256_bytes(canonical_json(body)) != event.get("record_hash")):
                    return False
                previous = event["record_hash"]
            return True


class JsonlAuditLog:
    """Durable standalone ingress audit journal; never writes to the Brain database."""
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        if not self.path.exists():
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)

    def _records(self):
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError("ingress audit path is not a regular file")
        records = []
        previous = "0" * 64
        for expected_seq, line in enumerate(self.path.read_bytes().splitlines(), 1):
            try:
                event = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValueError("ingress audit journal is malformed") from None
            body = {key: value for key, value in event.items() if key != "record_hash"}
            if (event.get("sequence") != expected_seq or event.get("previous_hash") != previous or
                    sha256_bytes(canonical_json(body)) != event.get("record_hash")):
                raise ValueError("ingress audit journal integrity check failed")
            previous = event["record_hash"]
            records.append(event)
        return records

    def append(self, record: dict) -> dict:
        with self._lock:
            records = self._records()
            body = {"sequence": len(records) + 1,
                    "previous_hash": records[-1]["record_hash"] if records else "0" * 64,
                    **record}
            body["record_hash"] = sha256_bytes(canonical_json(body))
            encoded = canonical_json(body) + b"\n"
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0))
            try:
                view = memoryview(encoded)
                while view:
                    view = view[os.write(fd, view):]
                os.fsync(fd)
            finally:
                os.close(fd)
            return dict(body)

    def events(self) -> tuple[dict, ...]:
        with self._lock:
            return tuple(self._records())

    def verify(self) -> bool:
        try:
            self._records()
            return True
        except (OSError, ValueError):
            return False
