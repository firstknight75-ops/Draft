# Brain component contracts

Current boundary: versioned JSON CLI and a dedicated database directory. Application UI, workflow, approvals and business decisions remain customer-side. Brain surfaces evidence, recommendations, validation and governed learning. Domain computations remain deterministic; external providers cannot authorize execution or decide on behalf of management. See BRAIN_COMPONENT_OWNERSHIP_MATRIX.csv for runtime coverage.

| Contract | Inputs and outputs | Compatibility, errors and acceptance |
|---|---|---|
| Intake | Kind, source, canonical-to-source map, rows, cutoff; returns evidence, issues, and optional reconciliation notices. Signed path verifies the source receipt separately. | Additive response only. Invalid map, parse or authority error may reject the request; row-level failures remain insufficient. Same-authority repeats have one admitted record, with receipt/manifests preserved. |
| Evidence | Persisted ID, immutable body, source receipt, field lineage and audit event | Hash flows into decision/snapshot inputs. Stored history remains readable. Cross-authority evidence is not silently merged. |
| Current performance and forecast input | Authorized evidence IDs, company/scope, parameters; validated deterministic result | Existing uniqueness rules retained. A known unresolved admitted-evidence conflict blocks current use in covered consumers. Previously recorded snapshots and decisions remain readable. |
| Planning/workflow | Evidence-backed alternatives, command and expected revision; journal/reference and guarded transition | Keep versioned snapshot/revision; deterministic arithmetic separate from application approval. Error on unsupported transition or ineligible evidence. |
| Knowledge and learning | Explicit source/role, scoped policy or model version, measured outcomes and approval | Preserve human approval and immutable history. No automatic activation or cross-instance movement. |
| Future service | Eventually versioned API request, app and deployment identity, operation, correlation and idempotency key; well-defined result/error envelope | Contract prerequisite only. Another authorized package defines protocol, authority and deployment conformance; existing CLI remains functional. |

Foundational acceptance: native entry-point regression, exact-repeat identity, numeric equivalent deduplication with lineage, explicit conflict status, current analytic refusal without altering historical replay, and preservation of independent storage semantics. Remaining consumers must adopt the current-evidence eligibility contract deliberately, following compatibility review.
