# D14 — Trust & Security Completion

Scope: runtime/rc3/independent and runtime/rc3; local NONPROD Brain only. No application integration, external AI dependency, remote disablement, or production authorization.

## Trust model and sources of authority

- Local identity and role continue to originate from the owner-protected principals.json plus the existing token-hash check. Company identity continues to originate from deployment.json and the database deployment_scope; client input does not establish either.
- D13 remains the sole source of operation authorization, grants, approval counts, four-eyes decisions and execution receipts. D14 verifies storage, key, signature, source and scope integrity; it does not grant permissions.
- Evidence issuer keys, skill publisher keys, audit witness keys and entitlement issuer keys remain separate trust purposes. A key trusted for one purpose is not implicitly trusted for another.
- Parsing, schema validation and successful import do not establish source trust. Signed evidence must verify issuer, company, evidence kind, validity window, content digest and Ed25519 signature.
- Existing Ed25519 formats remain accepted. Existing single pinned skill-key deployments retain their legacy signature contract. New deployments may use the versioned skill_issuer_keys.json key ring and brain.skill-signature/v2 envelope, which binds key ID, purpose, source, company, skill kind, version and manifest.

## Implemented enforcement

1. trust_boundary.py provides strict POSIX protected-path checks, no-symlink traversal, regular-file and owner checks, private permission checks, hard-link rejection, O_NOFOLLOW reads, bounded reads, SQLite integrity validation, the existing journal chain validation and D13 governance-event chain validation.
2. Brain._private now delegates to the shared path verifier. The process sets a restrictive umask(077) before creating local state.
3. The CLI reads principal material and the mapping encryption key through bounded, no-follow protected reads. It verifies database integrity and both available append-only audit chains before dispatching any CLI operation. Errors continue to return only a stable error class; raw exception messages, tokens, MFA values and key bytes are not returned.
4. SQLite connections enable foreign keys, trusted_schema=OFF, secure_delete=ON, and in-memory temporary storage.
5. Skill release verification supports an owner-provisioned private key ring. Key entries require ACTIVE status, public-key digest, validity window and safe in-workspace filename. The v2 signed envelope binds signing purpose, publisher key ID, company, kind, version and manifest. Revoked manifest digests in revoked_skill_manifests.json are rejected. Legacy single-pin skill signatures remain compatible when the key ring is absent.
6. Evidence issuer entries now support explicit status and optional validity window. Non-ACTIVE issuers are rejected. Public key files are resolved as safe workspace children and read without following symlinks. An already-recorded signed evidence receipt is rejected as replay; the database insert is also checked for a concurrent duplicate.
7. Offline entitlement verification rejects a revoked local issuer policy and reads policy, manifest, signature and public key through bounded protected reads. Existing local pinned Ed25519 verification remains the licensing mechanism.
8. Audit witness registries are read through protected no-follow access. Existing ACTIVE/REVOKED and validity-window checks remain in force.
9. Backup creation verifies live SQLite integrity, journal hash chain and D13 governance chain before copying, then verifies the copied database and enforces private file permissions. A local hash alone is not claimed to protect against an attacker who can replace both a backup and its local metadata.

## Key lifecycle and rotation

- Skill publishers: provision skill_issuer_keys.json with unique key IDs, public_key_file, public_key_sha256, status, valid_from, and expires_at. Sign the v2 envelope exactly as specified above. Rotate by adding the new public key under a new key ID, deploying signed releases with the new ID, validating the release, then marking the old key REVOKED. Retain the old public key and signed manifests in owner-controlled archival storage for historical verification; revoked keys cannot authorize new promotion.
- Skill release revocation: add the SHA-256 of stable(manifest) to revoked_skill_manifests.json. The file is owner-only and read fail-closed. Revocation is provisioned by the deployment owner; this commit does not add a second authorization workflow.
- Evidence issuers: set issuer entry status to REVOKED to stop new intake and current productive use. Change the public-key pin only as part of an independently verified issuer rotation. The present evidence contract remains v1 and does not yet provide a multi-key evidence issuer ring.
- Audit witnesses: preserve the existing owner-provisioned audit_witnesses.json registry and checkpoint process. Add a new key under its digest, verify a signed prefix with the new witness, then revoke the old witness. Historical independent-retention evidence still depends on external immutable custody.
- Entitlements: rotate by changing the owner-controlled issuer public-key pin only after a new signed entitlement has been verified offline. No private signing key is stored in this repository or customer workspace.
- AES-256-GCM remains confined to protected identity/MFA mapping. Nonces are generated per seal with the existing cryptographic random source; associated data binds actor and request ID. Signing and encryption keys are not interchangeable.

## Backup, recovery and rollback

- backup verifies the live database and copied backup, including both audit chains where present. The output remains an SQLite backup in the private workspace.
- Before manual recovery, stop the Brain process, preserve the original database and WAL/SHM files, copy the candidate backup to a staging file in the same protected workspace, run SQLite integrity and D14 audit-chain verification against the staging file, confirm its schema version is supported, and only then perform an operator-controlled replacement. Never lower PRAGMA user_version or edit historical migrations.
- There is no automatic restore command in this build. This is deliberate: a safe in-process restore requires a separately governed quiesce/close/atomic-replace/reopen lifecycle; replacing the open database from an ordinary CLI handler would create a race and undermine D13's transaction boundary. Final acceptance must exercise the documented offline restore rehearsal before any production decision.

## Threat model

| # | Threat / asset | Trust boundary and attack surface | Existing / added enforcement point | Audit evidence | Residual risk |
|---:|---|---|---|---|---|
| 1 | Identity spoofing / principal identity | CLI actor, token, principals file | Protected principal file, token hash, no-follow read | CLI denial class; journal | Host owner can replace trust roots |
| 2 | Privilege escalation / permissions | CLI operation dispatch | D13 Governance remains authoritative; protected operations cannot use direct invoke path | D13 governance events | Direct in-process Python callers require deployment boundary controls |
| 3 | Cross-company access / tenant data | deployment and DB scope | Existing company binding plus signed skill/evidence scope checks | Governance/evidence lineage | Single-company DB model; multi-tenant runtime not enabled |
| 4 | Path traversal / key files | issuer filenames, local config | safe_child, basename-only paths, bounded no-follow read | Storage rejection | Parent workspace custody remains trusted |
| 5 | Symlink escape / protected files | config, DB, key and backup paths | Full component symlink rejection; O_NOFOLLOW | Storage rejection | POSIX-specific; not a complete directory-FD sandbox |
| 6 | Database tampering | SQLite DB/WAL and journal | SQLite integrity plus audit hash-chain verification before CLI dispatch and backup | Journal/audit hashes | Local administrator can rewrite DB and recompute unanchored hashes |
| 7 | File replacement / credentials | principals, deployment, keys | Owner, mode, inode type, hard-link and no-follow checks | Protected-path failure | Root/service-account compromise |
| 8 | Signature forgery / misuse | signed evidence, skills, license, witness | Existing Ed25519 and pin checks; skill v2 purpose/scope envelope | Signed receipt/checkpoint | Evidence v1 remains single-key pin model |
| 9 | Replay / signed evidence | evidence intake receipt | Existing receipt fingerprint plus duplicate rejection, including concurrent insert | signed_exports record and event | No generalized nonce registry for every signed artifact |
| 10 | Key compromise | issuer and witness keys | Explicit status and validity windows for skill/evidence/witness keys; separate purpose roots | Registry state and pinned digest | Rotation/revocation provisioning is owner-operated |
| 11 | Secret leakage | CLI output, logs, exceptions | Error class only; no raw exception; protected bounded reads | Sanitized failure class | Host-level process tracing remains outside application control |
| 12 | Untrusted skill promotion | catalog skill lifecycle | Ed25519, company/kind/version manifest, key ring and release revocation; D13 gates promotion | Catalog and governance events | Skill key ring is owner-provisioned, not itself governed through D13 |
| 13 | Evidence tampering / provenance | signed CSV, evidence records | Source status, scope, validity, content digest, signature, receipt replay rejection | signed_exports and journal | Signature proves origin/integrity, not truth of source assertions |
| 14 | License tampering | offline entitlement files | Existing local signature and issuer pin; policy status; private no-follow reads | Sanitized entitlement denial | No remote status or kill switch; host owner remains trust root |
| 15 | Backup manipulation | backup SQLite file | Live and copied DB integrity plus journal/governance chain verification | Backup DB and local audit | No independently signed backup manifest or remote immutable copy |
| 16 | Unauthorized recovery | restore workflow | No in-process restore path; offline staged verification procedure | Operator recovery record required | Automated restore workflow is not implemented |
| 17 | CLI bypass | direct sensitive operation | D13 protected-operation registry; pre-dispatch trust integrity verification | Governance denial/audit chain | Non-CLI internal Python APIs are not a public security boundary |
| 18 | Configuration tampering | deployment, issuer, key registries | Private ownership/mode/no-symlink/no-hardlink checks; signed payload scope | Config pin and denial evidence | Owner/root compromise or malicious trusted operator |

## Migration and compatibility

- No schema migration was required. Schema 15 remains unchanged.
- Existing Ed25519 evidence, entitlement and audit-witness formats remain supported.
- Existing legacy skill signature format remains supported when skill_issuer_keys.json is not provisioned. Once the key ring is present, only the v2 key-ID envelope is accepted.
- No D11, D12 or D13 files were intentionally modified. D13 is consumed for governance integrity checks; its policy and approval semantics are unchanged.
- No application files or main branch files were modified.

## Test inventory

runtime/tests/test_d14_trust_security.py adds 29 targeted tests covering private storage, symlink/hard-link/path traversal, bounded secret reads, SQLite/audit tampering, backup integrity, AES-GCM context and nonce behavior, skill key trust/revocation/expiry/scope/signature/release revocation, and legacy signature compatibility. Tests are added but NOT run in BRAIN-07 as instructed. No CI, regression, or acceptance workflow was started.

## Build boundary

D14 code and threat-model documentation are build artifacts only. This is not an acceptance result, independent security certification, or production authorization. Remaining acceptance work includes execution of the new tests, Windows/platform contract assessment, concurrent replay testing, evidence issuer multi-key rotation, independently authenticated backup custody, and a controlled offline restore rehearsal.
