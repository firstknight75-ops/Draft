# Prompt 01 working baseline decision

Decision 2026-12-13. Select first-corrected v0.9 for bounded foundation work. **Gate A remains OPEN.** This does not approve a production release, publisher identity or deployment. Starting GitHub default branch main was `ad444cd3378f4f349fbf699ef21a98f5937bed99`, tree `e452ca7f59e3d04ec03b8416e926a4f802c75275`. Local scratch had no Git working tree. Historical review anchor `a0c51d01a349efe3aa3ed86bd06c1ecaa110c515` was independently resolved as the C-02 branch head for documentation history. Working branch is `engineering/prompt-01-foundation` from the observed main commit.

Selected archive `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD.zip`, 191883 bytes, SHA-256 `9b433ae55128a6700393f338b6f3f2c86ae4feddd5eef8a22a97f7cee86a2993` recalculated from Library bytes. Its 91 manifest entries matched; all 92 archive files matched Git blob IDs in the current main subtree. This is the only reviewed candidate with direct current-branch source correspondence. Source paths in runtime reports are relative to that subtree.

| Candidate | Direct current verification | Decision |
|---|---|---|
| Corrected v0.9 | 91/91 manifest; 92/92 Git correspondence; 46/46 local units | Working baseline for a minimal data-layer delta. Existing Python/SQLite structure and runtime dependency versions support local regression. |
| Published original v0.9 | 89/89 manifest; 46/46 local units | Preserve as provenance. It lacks issuer/witness corrections present in the selected source. Original detached signature is a different payload and is not proof of publisher authority. |
| v0.9 R2 | 93/93 manifest; 48/48 local units; two runtime paths differ, plus manifest, test and documentation | Preserve as genuine candidate. Audit-floor and evidence-authority changes merit separate security review. Unit count and private provenance alone do not establish publisher/trust equivalence or a safe replacement of the selected source. |
| Final Blocker Closure original/CLEANED | Payloads compared directly. 809 shared paths equal, 114 omissions in CLEANED; freeze/text baselines mismatch | Preserve both as historical candidates, with original the complete delivery snapshot. Neither is selected for the standalone runtime or used to override v0.9. No comparable runtime suite was run for these trees. |

## Residual impact and verification ownership

- **Blocking production/acceptance:** A-01 complete custody and A-07 publisher authority, A-02/A-03 exact environment, platform and redistribution assurance, A-06 fresh historical migrations, A-08 full inventory/extraction, independent Model A deployment verification. These do not prevent a reversible local change with source and existing regression evidence.
- **Historical reconciliation only:** A-04 and A-05 competing manifests describe different reference scopes. Documented mismatch prevents blanket acceptance of historical candidate conformance; they do not affect the 92 matched files of the selected standalone source.
- **Current verification:** repository readback, archive hashes, comparisons and test executions were performed in this engineering session. This is engineering verification, not independent certification of this session's changes. Producer R2 migration and compatibility records are quoted as historical evidence only. No fresh v4/v6/v7/v8 migration, Overlay or Windows claim is made.
- **Deployment:** runtime pins match the original host and the audit lock matches the new isolated Linux environment, and license metadata for installed artifacts is not redistribution clearance. No dependencies changed.

The original 17-row Library register remains at `libfile_c63279a7ec04819187617f993d7eb6b4`, SHA-256 `2970d0993973683fbb4d184212ea645f93f7a8b3d267d96c116ff7b38c111c08`. The engineering-branch register retains all original historical fields, original disposition and prior verification status; eight baseline rows carry current evidence. Nine deployment rows retain their previous statuses.

Exact audit-pinned Linux wheels were subsequently acquired and installed offline with locally computed hashes. This resolves the historical version mismatch for the new test environment, with A-02 PARTIAL until supplier/platform provenance requirements are established.
