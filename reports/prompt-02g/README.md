# Prompt 02G — Operational Route Catalog

## Purpose

Provide a reproducible, source-derived dispatch map for:
- operations declared in `contracts/brain.cli.v1.schema.json` and their exact routes through `runtime/rc3/independent/__main__.py:invoke`;
- the management `STEPS` registry and its durable GovernanceQueue dispatch chain;
- the decision workflow `TRANSITIONS` registry and explicit actions;
- the evidence reconciliation `TRANSITIONS` registry.

## What the catalog proves

- Every currently declared CLI operation either resolves to an exact dispatch route or is listed as unresolved.
- Registry actions are mapped to handler expressions, source references, and route mechanisms.
- Transaction boundaries are reported only when the source wrapper is explicit.
- Schema or registry drift is surfaced instead of silently accepted.

## What it does not prove

The catalog does not establish that every public Python method is an external operational entry point. It does not prove handler-level authorization, evidence eligibility, side-effect correctness, concurrency behavior, or runtime reachability. These remain separate acceptance dimensions.

## Reproduction

From repository root:

```bash
python reports/prompt-02g/route_inventory.py
python reports/prompt-02g/route_inventory.py --check
python -m unittest discover -s reports/prompt-02g/tests -v
```

## Current migration status

The generator and dynamic regression tests have been ported to the current UIA migration branch. The 02E entry-point inventory now consumes this generator's exact CLI dispatch map, including handler expression, dispatch mechanism and source reference. This cross-reference does not promote handler-level authorization, evidence applicability or side-effect semantics to PASS. The current migration branch now declares three additional auditor-only execution outbox operations; the static CLI dispatch coverage report has been updated from 100 to 103 declarations. The route catalog output itself remains stale until regenerated. The previous branch's 55-operation CSV, JSON validation output, and CI report were **not copied**, because the current CLI schema and runtime dispatch have changed since those artifacts were generated.

The catalog must be regenerated against the exact current source, reviewed, and checked before it can be called complete.

**Status: NOT RUN — no current catalog output or acceptance is claimed.**
