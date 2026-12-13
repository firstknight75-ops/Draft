# Prompt 02G — Operational Route Catalog

## Purpose

Create a reproducible, source-derived map of the declared CLI operations and the three literal action registries currently identified in Prompt 02E:

- `contracts/brain.cli.v1.schema.json` → `runtime/rc3/independent/__main__.py:invoke`
- `management.py:STEPS` via the actual CLI chain `management_enqueue` → `management_step` → `GovernanceQueue._process` → `Management.apply`
- `workflow.py:TRANSITIONS` plus its explicit `draft` and `supersede` actions
- `reconciliation.py:TRANSITIONS`

## What the catalog proves

- Each operation declared by the CLI request schema has one exact dispatch route in the `invoke` AST.
- Each action in the three registries maps to an existing handler or transition method. Management.STEPS is exposed indirectly through the durable GovernanceQueue; the catalog records both CLI operations and the exact internal dispatch chain.
- The exact source references and the route mechanism are recorded.
- Transaction boundaries are only stated where the wrapper is explicit in source.

## What it does not prove

The catalog does **not** claim that all public Python methods are external operational entry points. It does not infer handler-level authorization, evidence eligibility, transaction scope for caller-owned connections, side effects, or runtime reachability. Those remain separate acceptance dimensions and must not be marked PASS by route discovery alone.

## Reproduction

From repository root:

```bash
python reports/prompt-02g/route_inventory.py
python reports/prompt-02g/route_inventory.py --check
python -m unittest discover -s reports/prompt-02g/tests -v
```

The committed CSV and JSON are deterministic outputs. A schema operation or registry action added without a recognized dispatch path causes the build to fail rather than silently expanding the inventory.
