"""Minimal synthetic external application: the SUPER SEZAR integration example.

This is the "small synthetic external application client" used to demonstrate
``sezar.integration/v1``. It imports **only** ``sezar.integration`` — never the
Brain, never ``rc3`` — exactly as a real external application would.

Run as a script (NONPROD, after ``integration.config.json`` is prepared)::

    python examples/external_app_client/synthetic_external_app.py integration.config.json

The unittest suite ``ingress/tests/test_external_integration_readiness.py``
imports this module and drives it end to end against a real NONPROD Brain.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

if __package__ in (None, ""):  # allow direct script execution from the repo
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sezar.integration import IntegrationConfig, SezarIntegrationClient  # noqa: E402

AS_OF = "2026-01-31T23:59:00Z"
PERIOD = {"start": "2026-01-01", "end": "2026-01-31", "as_of": "2026-01-31"}


class SyntheticExternalApplication:
    """Stand-in for an external ERP exporting governed sales batches into Brain."""

    def __init__(self, config):
        self.config = config if isinstance(config, IntegrationConfig) \
            else IntegrationConfig.from_file(config)
        self.client = SezarIntegrationClient(self.config)
        self.company = self.config.binding.company_id

    # ------------------------------------------------------------- batch factory

    def build_batch(self, batch_id: str, *, company: str | None = None,
                    day1: str = "2026-01-15", day2: str = "2026-01-16",
                    units1: str = "10", units2: str = "7") -> bytes:
        """Build one CSV export exactly as the external application would produce it."""
        company = company or self.company
        text = ("company,product,day,metric,unit,units\n"
                f"{company},P1,{day1},units_sold,each,{units1}\n"
                f"{company},P2,{day2},units_sold,each,{units2}\n")
        return text.encode("utf-8")

    # ------------------------------------------------------------------ lifecycle

    def submit(self, raw: bytes, batch_id: str, *, approval_reason: str | None = None) -> dict:
        """Submit one batch; returns the public submission outcome."""
        return self.client.submit(raw=raw, batch_id=batch_id, as_of_timestamp=AS_OF,
                                  business_period=PERIOD, approval_reason=approval_reason)

    def approve(self, request_id: str, *, reason: str) -> dict:
        """Record the independent management approval (separate credential custody)."""
        return self.client.approve(request_id, reason=reason)

    def reconcile(self, raw: bytes, batch_id: str, *, request_id: str | None = None) -> dict:
        """Resolve an uncertain outcome against the governance audit."""
        return self.client.reconcile(raw=raw, batch_id=batch_id, as_of_timestamp=AS_OF,
                                     business_period=PERIOD, request_id=request_id)

    def run_full_cycle(self, batch_id: str, *, raw: bytes | None = None,
                       approval_reason: str = "management approved the controlled handoff") -> dict:
        """submit -> (awaiting approval) -> approve -> execute; the happy path."""
        raw = raw if raw is not None else self.build_batch(batch_id)
        outcome = self.submit(raw, batch_id)
        if outcome["awaiting_approval"]:
            self.approve(outcome["request_id"], reason=approval_reason)
            outcome = self.submit(raw, batch_id)
        return outcome


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: synthetic_external_app.py <integration.config.json>", file=sys.stderr)
        return 2
    app = SyntheticExternalApplication(argv[1])
    batch_id = f"demo-{int(__import__('time').time())}"
    outcome = app.run_full_cycle(batch_id)
    summary = {key: outcome[key] for key in
               ("contract", "status", "governance_status", "request_id",
                "submission_idempotency_key", "execution_receipt", "deduplicated", "error")}
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if outcome["status"] == "ACCEPTED" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
