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

Repository `firstknight75-ops/Draft`, main HEAD `ad444cd3378f4f349fbf699ef21a98f5937bed99` on 13 December 2026. This scope is the first corrected v0.9, `SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD.zip`, SHA-256 `9b433ae55128a6700393f338b6f3f2c86ae4feddd5eef8a22a97f7cee86a2993`. Recomputed the archive digest, verified all 91 manifest targets and matched all 92 extracted file blobs to the GitHub subtree. R2 remains the distinct Phase A candidate described in A-07.

Source paths throughout this set are relative to the corrected package root at that commit. Pinned source: https://github.com/firstknight75-ops/Draft/tree/ad444cd3378f4f349fbf699ef21a98f5937bed99/SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD

**Compatible today.** The JSON CLI opens a private database beneath an explicit directory and reads principals and deployment configuration from that directory (`runtime/rc3/independent/__main__.py:144–185`, `store.py:25–76`). The same source can be launched in separate operating contexts. The local calculations and existing schema, workflows, signed evidence, signed execution receipts, audit chain, local entitlement checks and company scoping are preservation assets.

**Local observation MA-T01.** On CPython 3.12, two disposable Brain objects initialized the same company under separate private directories. They produced distinct database paths and genesis audit identities. An auditor backup in A did not appear in B. Both instances ran inside one verification process with synthetic configuration. Service-account separation, application-bound credentials, offline licensing, real integration, failover and cross-instance restore are outside this observation.

**Missing enforcement.** A deployment may still point two applications at one directory and invoke the same CLI with access to that directory. The company scope, audit database identity and license installation ID are three existing concepts. No verified invariant links them to an authenticated external application and a dedicated database across the launcher, restore, license and programmatic boundary. Treat this as an IAM, provisioning and acceptance gap; no enabled shared Brain deployment was evidenced in the pinned source.

**Decision on Phase A.** The existing baseline remains valid for examination and reconciliation. Phase A has already begun and may continue read-only under this scope. Prior discrepancies A-01 through A-08 remain open to the extent stated in the saved Phase A register. Implementation, another phase and production release require their separate decisions.
