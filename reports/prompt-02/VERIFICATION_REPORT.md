# Prompt 02 reconstruction verification

Restored base source exactly from GitHub and first corrected v0.9 archive. Git blob IDs matched 93/93. Branches were checked before the change. Local extraction had a clean synthetic Git snapshot after reconstruction. This is a fresh reconstruction and does not reuse the interrupted session's 60-test result.

| Check | Command or procedure | Result |
|---|---|---|
| Baseline existing suite | PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime python -m unittest discover -s runtime/tests -v | 49/49, exit 0 |
| Final suite | Same command on the reconstructed engineering tree | 55/55, exit 0 |
| Runtime fixtures | Same interpreter/environment; python verification/<script>.py per listed raw output | Six exercises passed, exit 0 each. Before final retain/reject impact-journal addition; final suite covers that addition |
| JSON schema | Draft202012Validator.check_schema on the new contract | PASS |

Environment CPython 3.12.16 and Linux x86_64, with preinstalled dependencies; this was not a clean locked-environment recurrence. Test cases use local synthetic fixtures and temporary instance databases. See TEST_EXECUTION_EVIDENCE.log for individual outcomes and CHANGE_MANIFEST_SHA256.txt for delivered code and test digests.

The previous market trend fixture used a known unresolved input. It now expressly verifies blocking, records a governed decision to retain the original and reuses the same numeric assertion. No frozen fixture or golden output was changed. The other modified existing suite file adds a distinct lifecycle test.

Not run: real signed issuer policy acceptance, each consumer's own dedicated adverse-case test, live Model A provisioning, older snapshot migration rehearsal, large production workloads or application integration. Existing schema v9 was reused without additive SQL; the legacy-conflict test verifies adjudication against an existing journal event. CI and separate deployment acceptance remain outstanding.
