# API and release readiness

Reviewed 13 December 2026. Existing interface claims are based on repository code/document inspection of the corrected v0.9 subtree at `ad444cd3378f4f349fbf699ef21a98f5937bed99`. Source paths for Python modules use `runtime/rc3/independent/`. All proposed service and release-lifecycle behaviors below are **OPEN / NOT VERIFIED**. This review contains no new service, production keys, release changes or installation tests.

## API

The local JSON CLI accepts stdin requests and emits JSON responses per `__main__.py:144–190`. `contracts/brain.cli.v1.schema.json` is a CLI declaration. UIA v1.0 §3.1 and §6 describe programmatic contracts. CLI command coverage and service contract conformance are distinct. An external application can call a UI-free programmatic interface.

| Requirement | Existing evidence | Verification still required |
|---|---|---|
| Application identity | Local actor/token at `__main__.py:155–167` | Authenticate caller application and map its credentials to one dedicated Brain. |
| Brain instance identity | Company, license installation ID and DB audit ID in `deployment.py:31–56`, `entitlement.py:24–59`, `schema_v9.sql:2` | Bind all identities at provisioning, request and recovery boundaries. |
| Request/response schemas | CLI schema and dispatch in `__main__.py:168–190` | Define service envelopes and validate requests, responses and error payloads. |
| Authentication/authorization | Local principal, scope and optional MFA in `__main__.py:154–184` | Define transport trust, principal lifecycle and operation-level checks across service entry points. |
| Tenant/company boundaries | `store.py:107–109`, `deployment.py:31–56` | Verify company restrictions inside a deployment and application isolation across deployments. |
| Error semantics | CLI class-name envelope and exit status in `__main__.py:188–191` | Specify stable codes, retryability and appropriate disclosure. |
| Version compatibility | CLI contract check in `__main__.py:168–170` | Define service compatibility ranges, deprecation and migration behavior. |
| Audit correlation | Journal and audit link in `store.py:116–121`, `audit_integrity.py:28–58` | Define caller/correlation/workflow IDs and prove end-to-end log linkage. |
| Idempotency and replay | Local workflow inbox in `orchestration.py:18–93` | Define API-wide retry/idempotency scope, duplicate behavior and replay boundaries. |
| Service lifecycle | Local process startup in `__main__.py:144–193` | Define instance provisioning, health/readiness, restart, upgrade and recovery in an approved environment. |

## Release signing and safe update

| Requirement | Evidence type and source | Remaining gap |
|---|---|---|
| Publisher identity | Prior Model A report and signed-original history in the [external discrepancy record](https://chatgpt.com/library?file_id=libfile_04f58379082c819181a2731beb46394b&account_id=personal) A-07 | Independent publisher identity and authority still need validation. Self-issued NONPROD evidence does not establish them. |
| Release manifest | Corrected package `SHA256SUMS` is byte-integrity metadata. The historical signed-manifest ZIP is cataloged on `reports/sezar-brain-v0.9` under `reports/super-sezar-brain-v0.9/`. | Authenticate a complete manifest for the selected distribution and establish trusted expected hashes. |
| Signed release artifacts | Historical original signed-manifest package; correction note `docs/SECURITY_CORRECTION_V09.md` | Publisher-authenticated release for the corrected baseline remains unverified. Skill and entitlement signatures apply to their own objects. |
| Local signature verification | `deployment.py:91–119` and `entitlement.py:18–65` verify local skill/grant material | Exercise trusted release signature verification on the installation path for every supported deployment. |
| Integrity before installation | `SHA256SUMS`; prior Model A documents archive identity | Prove trusted manifest verification before any package execution or migration. |
| Safe upgrade | `README.md:86–92` and migration setup in `store.py:54–69` | Prove version compatibility, explicit authorized upgrade and recoverable changes. |
| Safe rollback | `README.md:49–51,123–127` describes backup/recovery; source has a local backup operation | Prove binary and data compatibility and authorized rollback with retained verifiable backup. |
| Key rotation/revocation | Local key pin in `entitlement.py:24–39` and witness registry in `audit_integrity.py:69–95` | Establish publisher rotation, offline revocation policy, effective dates and historical key validation. |
| Interrupted installation recovery | Local backup integrity check `store.py:440–456` | Demonstrate interruption-safe installation and recovery without data deletion or corruption. |
