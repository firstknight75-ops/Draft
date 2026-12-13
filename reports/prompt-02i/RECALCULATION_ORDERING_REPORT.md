# 02I — Recalculation ordering integrity

Disposition: partial for acceptance until CI and independent review are
available. NONPROD, Gate A OPEN, production LOCKED, Prompt 03 BLOCKED.

## Exact baseline and defect

Parent: da4b1e28621cc6f9189cd8a642aaa84feba8d32d. The named source branch
advanced during verification. This child uses the requested commit; it
does not merge those later changes. The 02E CSV repair is present in
the baseline (24fb022 is an ancestor and the helper and generator match
main); main's merge commit is on a separate line of history.

The original MIN(journal.sequence) lookup observed the first use of a
content ID. Forecast and snapshot calculations use content-addressed
INSERT OR IGNORE, so genuine recalculation could return an existing ID
and emit no new creation event. The extended focused test reproduced
that failure on unchanged production source (logs/before.log).

## Runtime contract

Reconciliation.review_impact authorizes the reviewer, finds the scoped
impact, and journals the request with its replacement, object kind and
normalized calculation scope. The request's audit sequence is its ordering
identity. Snapshot creation and forecast _create execute calculation and
call attest_recalculation inside the same writer transaction. The helper
records a generation for a matching latest request using the persisted
dependency graph, including when the content ID is already present. Reads
and receipt replays never call it. Recording looks up the latest request
for the correction and object, verifies current evidence, lineage and scope
and requires a later generation bound to that exact request sequence. The
successful review journal cites both sequences. Replays retain the v1
response and do not append events. A different receipt key for the same
already recorded request is rejected.

No immutable output or old journal row is rewritten. No schema or CLI
change. Old successful receipts still replay; a pre-upgrade pending request
without binding metadata must be reissued before a fresh generation.
The helper scans request journal metadata and may traverse replacement
lineage; no production-scale performance claim is made.

## Changes and coverage

- reconciliation.py: binding, generation provenance and receipt checks.
- intelligence.py, forecast.py: attest actual calculations in their
  existing transactions.
- test_02i_recalculation_ordering.py: pre-request/no-request rejection,
  identical-content recomputation, replay/duplicate receipt, two-writer
  request supersession and injected failure/rollback/retry.
- Existing 02H and governed-evidence tests: mismatched scope/horizon,
  forecast receipt and historical behavior. Scope includes normalized
  inputs, exact forecast dates and publication selection.
- SHA256SUMS: three new production hashes and one new test entry.
- Generated 02E evidence and 02G route artifacts refreshed solely through
  existing generators. Workflow change enables closure branch validation.

A/B/C/H are exercised by stale/pre-request and ordered two-connection
tests; D/F by the scoped generation path and 02H/forecast receipts;
E/I/J by checkpoint, immutable output and injected rollback assertions;
G by same-key replay and different-key rejection for a completed request.

## Reproduction and acceptance

See logs/ for exact command lines, exits and raw output, and
VALIDATION_RESULTS.json for counts. Run runtime/CLI/manifest and 02E
commands from the corrected v0.9 directory with PYTHONPATH=runtime
and PYTHONDONTWRITEBYTECODE=1. Run route commands from repository root.
Use the commit containing this report as the tested source reference;
the manifest pins the runtime bytes. The prior 02H registered 118 runtime
tests, 5 route tests, 3 CLI checks, 5 CSV tests and 98 manifest entries.
This delivery adds one ordering test file to the package manifest.

CI run references are reported from the published commit, when available,
in the delivery response. Local runs are not GitHub CI. Independent review
remains pending because this report accompanies implementation.

## Regression dispositions

The exact baseline's original negative ordering test passes. Its package
manifest fails reconciliation.py because the baseline changed that code
without refreshing its digest (logs/baseline-check.log). The initial full
run on the change exposed two forecast tests that calculated before the
request and then expected acceptance (logs/full-legacy-order.log). The
fixtures now explicitly assert rejection of those old outputs, recompute
after the request using the same inputs, and preserve the existing horizon,
audit, replay and readback expectations. The updated governed-evidence test
digest is included in the package manifest.

The two 02E CSVs are non-empty and regenerated artifacts match the working
tree. The 02G bounded route catalog still has 55 declared CLI routes plus
30 registry routes. Source-location changes were regenerated, without
upgrading the catalog to a claim about all runtime entry points.

Historical archive replay was not run: verify_v4_upgrade.py requires a
pinned prior-release archive; the available workspace archives did not
match its accepted SHA256 values. Historical compatibility stays NOT_TESTED.

The intermediate fixture edit contained a checkpoint variable typo; its
failed run is preserved in logs/full-fixture-draft.log. The final run is
logs/full-final.log. Neither interim failure is counted as a final pass.

Final local results: 121/121 runtime; 02F 10/10, 02H 3/3 and 02I 3/3;
route 5/5, CSV 5/5, six local runtime/CLI verifiers and 99/99 manifest.
Local rpds-py was 2026.6.3 versus the CI lock 2026.9.1. The exact pinned
environment requires a CI receipt.

## Published CI receipt

[GitHub Actions run 49133311106](https://github.com/firstknight75-ops/Draft/actions/runs/49133311106) completed successfully on `3c759a7bdf0f5924c2a6ee9a76edc61c623bef4f` (tested source tree `62fe8e9d2f560adcc741c698476e96e4bfaec634`). This documentation-only follow-up records the result; runtime, tests, generated evidence and package manifest are byte-identical to that CI source. Independent review remains pending.
