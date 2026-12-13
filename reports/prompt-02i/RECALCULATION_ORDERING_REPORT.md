# Prompt 02I — Recalculation Ordering Integrity

## Disposition

**IMPLEMENTED — CI VERIFICATION PENDING**

## Defect addressed

A replacement output could be generated before a reviewer formally requested recalculation, then submitted later as the recalculation result. Scope equality alone does not establish that the output was produced in response to the review request.

## Implemented control

For `record_recalculation`, the runtime now:

1. Finds all `request_recalculation` review events for the affected object and correction.
2. Requires at least one recorded request.
3. Determines the latest persisted `calculation_run` event for the immutable output ID. Each actual snapshot or forecast calculation invocation writes this event, even when content-addressed persistence reuses an existing output row.
4. Rejects the receipt unless that output event occurred strictly after the latest request event.
5. Performs this check inside the same database transaction and before writing the review event or idempotency receipt.

The latest request is authoritative. If a reviewer issues a newer request, an output created before that newer request cannot be retroactively attached to it.

## Test

`runtime/tests/test_02i_recalculation_ordering.py` creates a replacement snapshot before the review request, then attempts to record it afterward. The tests assert rejection and an unchanged audit checkpoint and review history. A second test issues two successive recalculation requests and proves that an output created after the first request but before the second cannot satisfy the latest request. Re-running the same calculation after the second request intentionally reuses the same immutable output ID; the new `calculation_run` event proves that the calculation was actually invoked again, and the receipt is accepted. A second test issues two successive recalculation requests and proves that an output created after the first request but before the second cannot satisfy the latest request; a newly generated output after the second request is accepted.

The existing 02H end-to-end test also verifies that a newly generated same-scope output created after the request is accepted and replayed idempotently.

## Verification

Pending CI execution on this branch. The workflow has been updated to include this branch and the new test in its full regression and SHA256 manifest verification.

## Acceptance boundary

This closes only the ordering gap in the recalculation receipt path. It does not close remaining 02E applicability conditions, historical database compatibility, Model A two-deployment acceptance, or independent review.

**Gate A OPEN · Production LOCKED · Prompt 03 BLOCKED**
