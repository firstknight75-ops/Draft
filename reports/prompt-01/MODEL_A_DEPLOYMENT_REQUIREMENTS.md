# Model A deployment requirements

Design contract only. Every item is **NOT_VERIFIED at deployment level**. One application gets one Brain process/service context, private database, principals, configuration, queues, forecasts, lifecycle records, learning and licensing state. A shared source tree or optional update channel has no authority over customer data or operation. App workflows, approval and executive UI remain external.

| ID | Required behavior | Future acceptance evidence |
|---|---|---|
| DI-01 | Provision a dedicated runtime identity, credential and endpoint per app; enforce app and company scope at ingress and every persistence boundary | Two apps in the same company on separately provisioned stacks; positive local use and denied cross-instance identity/access |
| DI-02 | Separate backup storage and authorization; bind restore to intended instance; require explicit migration authority to move state | Recover intended private instance, verify data and audit identity, reject unauthorized cross-restore without changes |
| DI-03 | Bind entitlement to provisioned app/instance/database identity and enforce it on supported production interfaces | Offline valid operation, wrong-instance rejection and controlled legitimate reprovisioning with data retained |
| DI-04 | Separate principals, connector credentials, private keys, trust stores and rotation records | Independently rotate one stack and prove no key reuse or access across instances |
| DI-05 | Instance-specific runtime, storage, forecasts, outbox/inbox, evidence and learning; no shared mutable state | Perform operations on A and verify B's state, journals, model and active policy remain unchanged; core usable without developer connectivity |
| DI-06 | Non-destructive expiry or invalidity; specify permitted customer backup, export and recovery with authorization | Expiry/recovery rehearsal proves preserved customer bytes and recoverability; no remote shutdown or destructive policy |
| API | Service contract binds app/instance, auth, role and schemas with explicit errors, compatibility, idempotency, correlation and lifecycle | Publish versioned interface and demonstrate scoped contract conformance on two stacks; current CLI remains local |
| RELEASE | Verified publisher authority, signed artifact and manifest, verify before install, defined trust roots and revocation | Independent approved signer and clean installation using authentic bytes; altered/untrusted updates refused |
| LIFECYCLE | Offline-capable licensing and controlled update, rollback, interrupted-install recovery | Authorized no-network rehearsal with same-instance restore, rollback, and accounting for data and audit continuity |

Current code supplies building blocks (directory scope, company binding, local verifier, private SQLite and journal) with outstanding production enforcement and integration requirements. Existing C-02 documentation statuses are unchanged.
