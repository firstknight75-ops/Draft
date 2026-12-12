# BRAIN_SECURITY_AND_GOVERNANCE_REPORT

## Implemented and unit-verified

| Control | Implementation | Test |
|---|---|---|
| Authentication | SHA-256 of UTF-8 token compared with `hmac.compare_digest`; ≥ 32 chars | `CliContractTests` |
| Timing safety | one comparison always executed, even for an unknown principal | code review + `CliContractTests` |
| MFA | RFC 6238 TOTP, ±1 step, enforced for reviewer/auditor that declare a secret | `test_totp_verification_and_skew`, `test_mfa_is_enforced_for_enrolled_reviewer` |
| MFA posture | `health.mfa.unenrolled` lists privileged principals without a secret | `AdministrationTests` |
| Offline license | HMAC-SHA256 over canonical JSON, expiry, issued-at, customer binding | `test_license_round_trip_and_tamper` |
| Authorization | four roles; per-operation checks; four-eyes on knowledge and learning | `KnowledgeTests`, `GovernedLearningTests` |
| Audit integrity | per-row SHA-256 chain over the append-only journal | `AuditChainTests` |
| Storage permissions | 0700 directory, 0600 files, owner check, symlink rejected | `store._private`, exercised by every test fixture |
| Append-only | SQLite triggers on `journal` and `case_events` | `AuditChainTests`, `CaseTests` |
| Error taxonomy | stable machine codes plus message | `CliContractTests` |
| Configuration | typed schema, reviewer-only, previous value journalled | `ConfigValidationTests` |

## Not implemented / not verified

- **MFA is not mandatory.** Enforced when a secret is provisioned; unenrolled principals can
  still authenticate. No policy gate forces enrolment.
- **License is symmetric**, not an asymmetric release signature. AUTH-C01.
- **No secret storage beyond a 0600 file.** No KMS/HSM integration.
- **No penetration test, no fuzzing, no load test** beyond the original 200-decision benchmark.
- **Two-server architecture unrehearsed.**
- **POSIX owner is inside the trusted base** and can read all storage.

## Governance

| Item | Status |
|---|---|
| Role and permission controls | implemented |
| Approval workflows (knowledge, learning) | implemented, four-eyes |
| Version control of knowledge | implemented |
| Audit logging | implemented with tamper evidence |
| Controlled rule/knowledge updates | implemented via the learning lifecycle |
| Controlled skill updates | **not implemented** (no signed skill packages) |
| Administrative security | reviewer-only, audited |
| Operational monitoring | `health` reports DB, chain, schema, counts, MFA posture |
| Governance approvals | 0/4 — unchanged, owner decision |

Security acceptance is **not** claimed. Controls are unit-verified; independent review,
MFA mandate, asymmetric signing and two-server rehearsal are open.
