# BRAIN_FINAL_TECHNICAL_ACCEPTANCE_REPORT

**VERDICT: ACCEPTANCE PENDING — production authorization remains LOCKED.**

This artifact is materially further along than v1 and every claim below is reproducible from
this repository. It is **not** technically accepted, because five of the sixteen acceptance
conditions in the mandate cannot be met inside this environment. Those are named exactly.

## What was executed, not asserted

```bash
cd runtime
PYTHONPATH=$PWD PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t . -v
# Ran 65 tests — OK — 3.223 s   (evidence/completion/test_run.log)
```

| Metric | v1 | v2 (this artifact) |
|---|---|---|
| Independent tests | 10 | **65** |
| Statements measured | 538 | **1,444** |
| Line coverage | 80.48 % | **86.08 %** |
| Branch coverage | 59.81 % | **74.38 %** |
| Combined | 75 % | **82 %** |
| Original 10 tests | pass | **pass, file byte-identical** |

## Acceptance conditions (§15 of the mandate)

| # | Condition | Verdict | Basis |
|---:|---|---|---|
| 1 | All approved in-scope capabilities implemented | **PARTIAL** | 4 areas PARTIAL in the traceability matrix (analytical depth, skills loader wiring, market feed, effectiveness attribution) |
| 2 | No critical functional gap remains | **PARTIAL** | the silent data-loss and boundary-flip defects are closed; MFA mandate and Trust crash-window remain |
| 3 | Learning changes actual engine behaviour after approval | **PASS** | `test_full_lifecycle_A_to_E`: HOLD → adopt → REPLENISH → rollback → HOLD |
| 4 | Regression and rollback demonstrated | **PASS** | gate executes baseline+candidate, `NO_BEHAVIOURAL_EFFECT` blocks a no-op |
| 5 | Historical reproducibility preserved | **PASS** | replay reproduces the recorded trace; skill drift refused by name |
| 6 | Enterprise AI Trust Workspace implemented and verified | **PASS with caveat** | original round-trip test; mapping persistence defect documented |
| 7 | No external AI request bypasses the Trust boundary | **PASS** | `trust` is the only outbound path; `IsolationTests` asserts no application imports |
| 8 | Security requirements verified | **PARTIAL** | unit-verified controls only; no independent penetration test; no MFA mandate |
| 9 | Package integrity reconciled | **PASS** | `SHA256SUMS` regenerated and verified for this tree; `schema.sql` and the original test file remain byte-identical to their shipped hashes |
| 10 | All required tests executed successfully | **PARTIAL** | 65/65 independent; the 664-test legacy suite is **BLOCKED** |
| 11 | No unexplained failure, error or skip | **PASS** | 0 failures, 0 errors, 0 skips in the executed suite. The blocked suite is explained, not hidden |
| 12 | Brain operates independently of SUPER SEZAR | **PASS** | stdlib-only, no application imports, no application services |
| 13 | Independent install, run, restart, backup, recovery verified | **PASS** | `IsolationTests`, `BackupRestore` (original), `SchemaMigrationTests` |
| 14 | Official integration contracts documented and tested | **PASS** | `brain.cli/v1` dispatch exercised over all 20 operations; error codes stable |
| 15 | Remaining limitations accepted or blocked | **PASS** | `BRAIN_KNOWN_LIMITATIONS_AND_BLOCKERS.md`, updated |
| 16 | Governance and authorization decisions recorded | **OPEN** | 0/4 approvals unchanged; AUTH-A01, AUTH-C01, AUTH-OPS still open |

## Why this is not accepted

1. **Legacy regression is unreachable.** `verify_overlay.sh` requires
   `SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip` (`2ff5c711…`). It is not in this
   repository and cannot be fetched. Anyone reading the v1 claim "663/664 passed" cannot
   reproduce it. Classified BLOCKED, not passed.
2. **Governance is 0/4.** Production is locked by the owner, not by engineering.
3. **Security verification is unit-level.** MFA is enforced when provisioned but not mandated;
   the license is a symmetric HMAC, not an asymmetric release signature; there is no
   penetration test and no two-server rehearsal.
4. **Four capability areas are PARTIAL.** Listing them as complete would be exactly the
   documentation-only completion the mandate forbids.

## Honest statement of engineering behaviour

Two defects found in v1 were **real and consequential**, and both are now closed with tests:

- Ingest silently discarded a batch on an unknown `kind` and on any row older than 30 days,
  returning `ok: true`. Now an unknown kind is an error, and staleness is a decision-time gate
  with an explicit `INSUFFICIENT` verdict.
- The recommendation compared on-hand to the reorder point in binary floats. **42 of 189**
  sampled input sets inverted the verdict at the boundary. Now exact `Decimal` at `prec=50`,
  with the skill cross-checked against the exact result so a disagreement raises instead of
  silently choosing one.

## What can be relied on today

The independent Brain boots in a private directory, ingests with lineage, refuses to decide on
insufficient evidence, produces a decision whose every input is recorded, explains it from the
record alone, repays the same answer on replay, learns only through a four-eyes workflow whose
gate must prove a behavioural difference, rolls back to the prior verdict, and keeps a hash
chain over every action that a forged row cannot survive.

It does not place orders, does not call an external model outside the Trust boundary, and does
not claim to be secure beyond what its tests demonstrate.
