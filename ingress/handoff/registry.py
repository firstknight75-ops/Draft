"""Replaceable handoff registry contract and isolated NONPROD implementation."""
from __future__ import annotations
from copy import deepcopy
from threading import RLock
from typing import Protocol


class HandoffRegistry(Protocol):
    def reserve(self, identity_key: str, fingerprint: str, artifact: dict) -> tuple[str, dict]: ...
    def get(self, identity_key: str) -> dict | None: ...


class MemoryHandoffRegistry:
    """Process-local reference only; not restart-safe and never claims exactly-once delivery."""
    def __init__(self):
        self._records = {}
        self._lock = RLock()

    def reserve(self, identity_key: str, fingerprint: str, artifact: dict) -> tuple[str, dict]:
        with self._lock:
            prior = self._records.get(identity_key)
            if prior is None:
                self._records[identity_key] = (fingerprint, deepcopy(artifact))
                return "NEW", deepcopy(artifact)
            prior_fingerprint, prior_artifact = prior
            if prior_fingerprint != fingerprint:
                raise ValueError("batch is already prepared with different content, mapping, or scope")
            return "RETRY", deepcopy(prior_artifact)

    def get(self, identity_key: str) -> dict | None:
        with self._lock:
            value = self._records.get(identity_key)
            return deepcopy(value[1]) if value is not None else None
