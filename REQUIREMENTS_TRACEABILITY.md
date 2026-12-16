# Requirements Traceability Register

**Status:** Framework established; requirement population is pending source-by-source reconciliation.  
**Purpose:** Preserve traceability from original user/product requirement to implementation and independent acceptance.

## Rules
1. Preserve original requirement wording and provenance; do not silently paraphrase away constraints.
2. Assign stable IDs. Never reuse an ID after retirement.
3. Link every requirement to its decision/specification, affected engine/module, contract/schema, tests, evidence and acceptance record.
4. Distinguish mandatory requirements from optional capabilities and deferred items.
5. A test file existing means TEST_AUTHORED, not TEST_PASSED.
6. A commit existing means IMPLEMENTATION_RECORDED, not ACCEPTED.
7. Conflicts are recorded as OPEN_CONFLICT until owner disposition.
8. Retired requirements remain in the register with reason and successor ID.

## Status vocabulary
`NOT_TRIAGED`, `SPECIFIED`, `IMPLEMENTATION_IN_PROGRESS`, `IMPLEMENTED_UNVERIFIED`, `TEST_AUTHORED_NOT_RUN`, `TESTED_PASS`, `TESTED_FAIL`, `INDEPENDENTLY_ACCEPTED`, `DEFERRED`, `REJECTED`, `OPEN_CONFLICT`.

## Traceability matrix

| Requirement ID | Original source / exact location | Requirement (preserve source wording) | Priority | Decision / specification | Engine / module | Contract / schema | Test references | Execution evidence | Acceptance record | Status | Gaps / conflicts |
|---|---|---|---|---|---|---|---|---|---|---|---|
| REQ-TEMPLATE | Populate from authoritative source | Do not invent requirement text | TBD | TBD | TBD | TBD | TBD | NOT_RUN until authorized | TBD | NOT_TRIAGED | Source reconciliation pending |

## Required reconciliation coverage
- Product identity, scope, target deployment and security boundaries.
- Data sources, identity, ownership, mapping, duplicates, conflicts and lineage.
- Deterministic calculations, units, periods, cutoffs and value basis.
- Detection, causal analysis, issue formation and confidence/data sufficiency.
- Forecasts, scenarios, monitoring and model evaluation.
- Decision quality, strategic alignment, MCDA, dependencies, conflicts, capacity and opportunity cost.
- Responsibility, authorization, execution, retries, cancellation, recovery and receipts.
- Outcome measurement, independent verification, learning, policy adoption and rollback.
- API/CLI contracts, versioning, compatibility and multi-application integration.
- Licensing, on-prem deployment, offline operation, packaging, integrity and operations.

## Requirement entry template
For each requirement, record: stable ID; exact source text; source file/version/line or conversation decision reference; date/origin; mandatory/optional; acceptance criteria; negative cases; dependencies; owner; status; implementation links; test links; run evidence; reviewer; disposition.

No requirement should be marked COMPLETE solely because its implementation is believed to exist. Completion requires source traceability and the relevant evidence.
