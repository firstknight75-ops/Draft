"""Source-and-batch scoped deterministic idempotency contract."""
from __future__ import annotations
from copy import deepcopy
from threading import RLock
from typing import Protocol

from .integrity import canonical_json, sha256_bytes


def make_idempotency_key(source_id: str, batch_id: str) -> str:
    return sha256_bytes(canonical_json({"contract": "sezar.ingress-idempotency/v1",
                                        "source_id": source_id, "batch_id": batch_id}))


class IdempotencyRegistry(Protocol):
    def lookup(self, key: str): ...
    def reserve(self, key: str, input_digest: str, envelope: dict) -> tuple[str, dict]: ...


class MemoryIdempotencyRegistry:
    """Thread-safe NONPROD registry; replace with a durable ingress-owned store for deployment."""
    def __init__(self):
        self._entries = {}
        self._lock = RLock()

    def lookup(self, key: str):
        with self._lock:
            value = self._entries.get(key)
            return deepcopy(value) if value is not None else None

    def reserve(self, key: str, input_digest: str, envelope: dict) -> tuple[str, dict]:
        with self._lock:
            prior = self._entries.get(key)
            if prior is None:
                self._entries[key] = (input_digest, deepcopy(envelope))
                return "NEW", deepcopy(envelope)
            old_digest, old_envelope = prior
            if old_digest != input_digest:
                raise ValueError("batch identity was previously used with different bytes or metadata")
            return "RETRY", deepcopy(old_envelope)
