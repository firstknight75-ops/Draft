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

## Follow-up execution on the published lineage

The branch was already published at `866563af72a207a8ec069f7554f9dc9801ac15bf`
(tree `181b29c63e6783350cc380bc22578ffda372e4a2`), a direct child of the
mandated Prompt 01 commit `c0ff7e2948e5dbe07612b88ff94eb67aa6ba6f5f`.
Matched 93/93 and 96/96 source subtree Git blobs to the respective remote
trees, then used clean local materializations. Prior branch results are
preserved above. This follow-up is additive on the published branch.

| Verification | Result | Raw evidence |
|---|---|---|
| Prompt 01 baseline | 49/49 PASS | baseline.log |
| Published Prompt 02 before follow-up | 55/55 PASS | current.log |
| Wrong-horizon replacement receipt | FAIL before fix; PASS after fix | horizon-before.log, horizon-after.log |
| Final Prompt 02 suite | 56/56 PASS | final.log |
| Six local verification tools | 6/6 PASS | verify_*.log |
| Five JSON contract schemas | 5/5 PASS | schema-validation.log |

Logs are under `follow-up-evidence/`. Use `PYTHONPATH=runtime
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s runtime/tests -v`
from the runtime subtree. The focused receipt is
`test_recalculation_receipt_requires_same_forecast_horizon`. It verifies that
the earlier implementation accepted a shorter replacement, the corrected one
rejects it without audit mutation, a matching horizon succeeds idempotently,
and the old forecast is exactly readable.

### Consumer, replay and compatibility limits

Dedicated adverse or lineage cases cover performance, forecasts, management
issue handling and the execution/outcome/learning dependency chain, along with
the conflict and audit lifecycle. Coverage of that chain demonstrates impact
classification and preserved history; it does not establish entry-point
eligibility for every stage. Separate adverse-case acceptance on this branch
remains open for inventory, receivables, risk detection, recommendations and
alternative comparisons, management approvals and execution admission,
outcome and learning writes, and portfolio/scheduling variants. See the
consumer matrix for the distinction between direct and ordinary regression
evidence. The descendant R1 coverage is separately tracked and remains
partial.

Bitemporal as-of reads, supersession and withdrawal, versioned forecast replay
and journal interruption rollback were exercised using temporary instances.
Existing schema v9 is reused. No historical database was supplied. Historical
external trust-policy replay, deployment verification and genuine legacy
database upgrade and restoration remain NOT VERIFIED.

### Local lineage cost

Used 21 timed calls per size to `dependencies(conn, [root])` on synthetic
forecasts produced through the actual Forecasts API. One forecast depended
on the target root; the other products were unrelated. Median duration
was 0.249 ms at 10 forecasts, 1.364 ms at 100, and 6.741 ms at 500, with
31 traced statements per sample. This measures traversal alone during this
run, not an end-to-end SLA or production capacity. The increase demonstrates
a remaining scan cost without evidence for an immediate schema change.

Decision: PARTIALLY VERIFIED. Gate A OPEN. Model A deployment NOT VERIFIED.
Commercial engine development is BLOCKED pending outstanding coverage and
independent acceptance.
