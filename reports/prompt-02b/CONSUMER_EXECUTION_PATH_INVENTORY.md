# Actual paths examined in 02B

The immutable 02A inventory remains the starting inventory for the other
paths. The following are the independently exercised 02B paths. A source
reference without a test receipt does not count toward complete coverage.

| Entry point | Source path under runtime/rc3/independent | Evidence to mutation |
|---|---|---|
| Portfolio.evaluate | portfolio.py | Candidate evidence IDs to scoped evidence admission, then portfolio snapshot and journal |
| Scheduling.evaluate | scheduling.py | Initiative evidence IDs to scoped evidence admission, then schedule snapshot and journal |
| DecisionWorkflow.apply, draft | workflow.py | Inventory evidence and company to source authority, then draft, workflow receipt and audit entry |
| Quality.review | quality.py | Workflow decision ID to transitive eligibility, then quality snapshot and review index |
| Quality.report | quality.py | Reads stored historical quality snapshots and, when present, a frozen outcome |

The two planning paths also use Intelligence.read for fingerprint-checked
historical snapshot access. Tested paths use real storage and caller entry
points. Remaining actions and conditions are identified in the matrix.
