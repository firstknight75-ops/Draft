# BRAIN_ARCHITECTURE_AND_COMPONENT_MAP

## Layers (v2)

```
rc3/independent/
  __main__.py     CLI contract, auth, MFA, license, error taxonomy, dispatch (33 ops)
  store.py        Brain: ingestion, evidence, decisions, learning, backup, policy composition
  data.py         canonical intake, validation, lineage, duplicate/conflict detection
  confidence.py   sufficiency + derived confidence (ceiling CORROBORATED)
  engine.py       exact-decimal evaluation, skill identity, explanation
  knowledge.py    governed, versioned, contextually-scoped knowledge library
  forecast.py     deterministic forecasting, backtest, error metrics, actualisation
  cases.py        case/issue lifecycle with append-only history
  effectiveness.py objectives, KPI measures, outcome assessment without false attribution
  analytics.py    evidence-backed comparison (unchanged behaviour)
  admin.py        typed configuration, audited changes, health snapshot
  security.py     offline license verification, TOTP MFA
  audit.py        per-row hash-chained append-only journal
  migrate.py      v1 -> v2 additive migration
  trust.py        Enterprise AI Trust boundary (unchanged)
  schema.sql      v1 baseline (byte-identical to shipped)
  schema_v2.sql   all v2 tables, triggers and indices
```

## Decision data flow

```
operator --ingest--> intake() --VALIDATED--> evidence(kind, body, id=sha256)
                          \--INSUFFICIENT--> returned to caller (not stored)

operator --recommend--> evidence()  [re-derives fingerprint]
                     -> confidence.assess()      [refuses INSUFFICIENT]
                     -> store.policy(active version)
                     -> knowledge.applicable(context)  [approved, in force, in context]
                     -> resolve_policy()         [fails closed on conflict]
                     -> engine.evaluate(exact Decimal, prec=50)
                     -> decisions(id, trace, checksum) + journal(hash chain)

auditor  --explain-->  engine.explain(trace)      [reads trace only, no DB]
auditor  --replay-->   store.replay()             [checksum + skill drift + re-evaluation]

operator --propose-->  proposal(artifact, origin_knowledge, baseline_policy)
reviewer --learning->  review -> approve -> publish -> adopt:
                         adopt executes _regress(baseline vs candidate)
                         pass AND discriminating -> active_policy updated
                         else REGRESSION_FAILED / NO_BEHAVIOURAL_EFFECT
```

## Trust boundary

`trust` is the only outbound operation. Encoding is local; the mapping lives in
`trust_requests`; the transport enforces HTTPS, no redirects, no proxy, a size cap, and
byte-identical echo. Local calculations never depend on it (fail-closed, verified).

## Invariants enforced in code

1. A recommendation on insufficient evidence is refused.
2. A decision trace reproduces byte-for-byte on replay, or replay fails with a named reason.
3. A learning version cannot be adopted without a gate that demonstrably changed a verdict.
4. Every journal row is hash-chained; a forged row breaks verification.
5. Nothing in `rc3/` imports an application module.
6. No trace claims `execution` other than `PROHIBITED`.
