# Prompt 02B-R1 — PARTIALLY VERIFIED — PROMPT 03 BLOCKED

Branch `engineering/prompt-02b-r1-reconciliation`. Parent and starting commit
`aff4173c914a202a6c1f991ee6048f4f000ff048`. The final Git identity is the commit
containing this report. Prior refs were inspected before branch creation:

| Ref | Starting SHA |
|---|---|
| main | ad444cd3378f4f349fbf699ef21a98f5937bed99 |
| engineering/prompt-01-foundation | c0ff7e2948e5dbe07612b88ff94eb67aa6ba6f5f |
| engineering/prompt-02-governed-evidence | 866563af72a207a8ec069f7554f9dc9801ac15bf |
| engineering/prompt-02a-consumer-guard-verification | e2f353a510c96b3f1054cf5426446e1d8021e808 |
| engineering/prompt-02b-coverage-closure | aff4173c914a202a6c1f991ee6048f4f000ff048 |

No protected ref or historical file was targeted for update. GitHub server
branch protection settings were not independently established. R1 adds tests
and evidence only. No production implementation change.

## Matrix-derived results

| Measure | Result |
|---|---:|
| Historical 02B comparison grid | 33 PASS / 250 applicable |
| Fully completed consumers | 0 / 31 |
| Consumers with at least one independently attributed PASS | 23 / 31 |
| Verified entry-point/action/state rows | 47 / 620 applicable |
| NOT TESTED combinations | 573 |
| BLOCKED or FAIL combinations | 0 |
| N/A combinations | 40 |

The CSV preserves original IDs. Count rows marked COMBINATION for current
metrics and exclude justified N/A from the applicable denominator. Aggregate
rows preserve historical credit where the entry-point attribution cannot be
fully resolved. The denominator expands from 250 by reopening 60 temporal
exclusions and by 310 additional applicable child combinations. The 40 N/A
combinations expand 10 original C25 exclusions into four catalog actions.
The dedicated audit covers all 70 original exclusions, confirming 10 and
reclassifying 60 NOT TESTED. This denominator describes the reconciled
inventory and still requires further action and applicability review.

C28/I aggregate stays NOT TESTED. Draft/I has its own PASS, rerun with unsigned
rejection and signed unaffected success, and other actions received no
credit from that result. Five workflow actions have dedicated conflict
rejection, no mutation, unaffected and replay controls for A and J.

Draft race tests verify orders permitted by SQLite's immediate writer
transaction and concurrent idempotent retries. Publication paths outside draft
remain open. Historical database acceptance remains NOT TESTED. See
[concurrency](CONCURRENCY_RACE_EVIDENCE.md), [regression](REGRESSION_AND_REPRODUCIBILITY.md)
and [open blockers](OPEN_BLOCKERS_AND_ACCEPTANCE_DECISION.md).
