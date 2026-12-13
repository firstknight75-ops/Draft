# Matrix reconciliation and authoritative metrics

Reproduced the immutable 02C CSV from the exact 02C tree. Its 691
combination rows contain 32 distinct IDs. C25 has 40 N/A rows and no applicable
rows, so the applicable population is 31. The 02C script filters N/A before
counting consumers, which reproduces its log and reported denominator.
The ambiguous wording conflated the two populations. No duplicate consumer ID
assignment or stale CSV version was needed to explain the difference.
The 100 aggregate rows are excluded.

02D retains every prior row unchanged and adds four directly evidenced
route/order combinations, raising applicable rows from 651 to 655.
The reconstructed source index is provisional and can expose further
combinations. A source inventory entry is not a PASS.

```json
{
  "combination_rows": 695,
  "aggregate_rows": 100,
  "applicable": 655,
  "statuses": {
    "PASS": 56,
    "FAIL": 0,
    "PARTIAL": 0,
    "NOT_TESTED": 599,
    "NOT_VERIFIED": 0,
    "BLOCKED": 0,
    "N/A": 40
  },
  "distinct_consumers": 32,
  "applicable_consumers": 31,
  "all_na_consumers": [
    "C25"
  ],
  "fully_completed": 0,
  "direct_success": 23
}
```
