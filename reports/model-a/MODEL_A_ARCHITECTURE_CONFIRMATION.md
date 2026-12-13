# SUPER SEZAR BRAIN — Model A architecture confirmation

**Decision.** Each external application has one separately provisioned, customer-side Brain instance. Brain A processes and retains Application A state. Brain B has a separate runtime, storage, secrets, licensing, audit trail and recovery boundary, including when both applications belong to the same company. Common source, signed read-only release artifacts and developer-controlled publisher trust anchors can be maintained centrally. Application runtime, operational data and customer-derived state stay within the dedicated deployment. A common release distribution channel is distinct from an operational service.

| Boundary | Required deployment behavior |
|---|---|
| Application to Brain | One intended application, scoped credentials, dedicated local programmatic endpoint or invocation context. External application owns screens, users' workflow and presentation. |
| Runtime and storage | Separate service identity, runtime, process supervision, private configuration, data volume or dedicated database, queue/outbox, backups and restore target for each instance. |
| Data and intelligence | Ingestion, mapping, reconciliation, knowledge, policy, forecasts, issues, evidence, decisions and learning stay inside the instance. A release may ship the same immutable defaults. Mutable registries and customer-derived improvements remain local. |
| License and update | Offline locally verifiable grants and approved hybrid renewal. Developer outage has no mandatory runtime impact for a valid grant. Updates are authorized, signed, verified locally and reversible. |
| Failure | Deny disallowed operations without deleting or corrupting customer data. Require an explicit policy for recovery, export and audit access on expiry. No remote shutdown, destructive control or unauthorized access. |

## Verified baseline and scope

Repository `firstknight75-ops/Draft`, main HEAD `ad444cd3378f4f349fbf699ef21a98f5937bed99` on 13 December 2026. This scope is the first corrected v0.9, `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD.zip`, SHA-256 `9b433ae55128a6700393f338b6f3f2c86ae4feddd5eef8a22a97f7cee86a2993`. Recomputed the archive digest, verified all 91 manifest targets and matched all 92 extracted file blobs to the GitHub subtree. R2 is a separate historical candidate. Its disposition is recorded as A-07 in the [retained discrepancy document](https://chatgpt.com/library?file_id=libfile_04f58379082c819181a2731beb46394b&account_id=personal), outside this repository.

Source paths throughout this set are relative to the corrected package root at that commit. Pinned source: https://github.com/firstknight75-ops/Draft/tree/ad444cd3378f4f349fbf699ef21a98f5937bed99/SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD

**Compatible today.** The JSON CLI opens a private database beneath an explicit directory and reads principals and deployment configuration from that directory (`runtime/rc3/independent/__main__.py:144–185`, `store.py:25–76`). The same source can be launched in separate operating contexts. The local calculations and existing schema, workflows, signed evidence, signed execution receipts, audit chain, local entitlement checks and company scoping are preservation assets.

**Historical local observation MA-T01 — NOT VERIFIED for this correction.** The prior document reports two Brain objects in one process, distinct database paths and audit identities, and a backup local to one directory. A raw attributable execution record was not found in the reviewed repository. This scope would establish only local behavior. See [the evidence matrix](corrections/DEPLOYMENT_ISOLATION_EVIDENCE_MATRIX.csv).

**Missing enforcement.** A deployment may still point two applications at one directory and invoke the same CLI with access to that directory. The company scope, audit database identity and license installation ID are three existing concepts. No verified invariant links them to an authenticated external application and a dedicated database across the launcher, restore, license and programmatic boundary. Treat this as an IAM, provisioning and acceptance gap; no enabled shared Brain deployment was evidenced in the pinned source.

**Authorization.** Prompt 00 documentation review is the only authorized activity completed under this approval. Phase A, Prompt 01, engineering and source-code changes are unauthorized. The next phase requires separate, explicit project-owner approval. Read-only inspection and historical Phase A records confer no authorization to start or resume a phase. See [authorization status](corrections/PHASE_AUTHORIZATION_STATUS.md) and [missing evidence](corrections/MISSING_EVIDENCE_REGISTER.csv).
