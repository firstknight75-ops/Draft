# BRAIN_ENTERPRISE_AI_TRUST_VERIFICATION

`trust.py` is **unmodified** from v1. This report records what was verified and what remains
defective, rather than restating the design.

## Verified by executed tests

Original suite (`tests.test_phase1_independent_brain`):

- `test_trust_round_trip_preserves_business_values_and_permissions` — customer/supplier/product
  names are replaced before transmission, `amount="12345678901234567890.1200"`,
  `cost="0.0400"`, `debt="-12.300"`, `weight="005.80"`, `quantity=4` and the date are byte-identical
  on the wire, the mapping is wiped (`tokens = "{}"`) after restore, and an `operator` is refused.
- `test_trust_fault_does_not_disable_local_engine` — a transport that raises produces `TrustError`,
  a response that alters a numeric fact (`"12.10"` vs `"12.100"`) is discarded, and the local
  engine still returns `HOLD` afterwards.

`verification/verify_runtime.py` (run in this environment):

```
https_local_round_trip  passed
https_redirect_rejected passed
external_provider       not invoked
```

It starts a real TLS server on loopback with a generated self-signed certificate, confirms the
round trip, and confirms a 307 redirect is refused (no redirect handler, no proxy).

## Controls present in code

- HTTPS only; embedded credentials and fragments rejected (`https_transport`).
- 1–100 records; only identity and measure fields; free-text rejected.
- Identity values capped at 300 chars; unknowns refused rather than guessed.
- Response must be JSON, ≤ 256 KiB, and must return byte-identical encoded rows; any change is
  rejected (`response changed protected references or business facts`).
- Encode / send / restore / fail are journalled in the hash chain.
- Fail-closed: without a configured endpoint the transport is `None` and the request raises.

## Defects that remain (documented, not hidden)

1. **Crash window leaves the mapping.** The reversible mapping is committed at `state='sent'`
   before the network call and wiped on success or caught failure. A kill between those points
   leaves real names in `trust_requests.tokens`, and `Brain.backup` copies them. No TTL, no
   startup sweep. *(RC3-BRAIN-22 candidate — not implemented.)*
2. **One error for every cause.** The whole body sits in one `try ... except Exception`, so a
   malformed input date and a provider mismatch both surface as
   `TrustError("Trust request blocked or invalid response discarded")`. Diagnostics are poor for
   integrators.
3. **No enterprise provider acceptance.** The contract is exercised against a local fixture only.

## Verdict

The Trust boundary is implemented, fail-closed in every tested path, and preserves numeric and
date fidelity exactly. The mapping-persistence window and the coarse error taxonomy are known
defects carried forward, and provider acceptance is OPEN.
