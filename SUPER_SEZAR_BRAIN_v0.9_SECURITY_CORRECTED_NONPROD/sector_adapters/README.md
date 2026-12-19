# Sector adapter boundary (N1-01)

This directory is the reserved home for future, independently packaged sector
translation/adapters. No sector adapter is currently implemented or loaded.

## Permitted boundary

An adapter may translate sector-specific inputs and outputs, but it must
communicate with Brain through the documented `sezar.integration/v1` external
integration contract (`docs/EXTERNAL_INTEGRATION_CONTRACT_v1.md`) and the
versioned Brain CLI contract (`contracts/brain.cli.v1.schema.json`). Use the
public CLI process entry point (`python -m rc3.independent`) via the existing
integration/handoff interface. Do not import Brain implementation modules or
reach its database, filesystem state, or private APIs directly. Version and
validate any adapter-owned translation contract independently; do not extend
generic Brain v1 schemas with sector semantics.

The Brain core must not import, discover, or load code from this directory.
Core runtime remains usable when this directory is absent. New adapters should
be independently deployable and optional. Add tests for their contract
translation and keep sector-specific business rules entirely outside
`runtime/rc3/independent/`.
