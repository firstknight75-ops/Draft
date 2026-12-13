# Retry and idempotency

| Operation | Identity and retry behavior | Evidence |
|---|---|---|
| Brain.recommend | No request key. Each successful invocation allocates a UUID and writes a decision and one audit record even with identical evidence. Whether a caller intended replay is unknowable. | 02D directly checks two distinct IDs, equal traces, independent audit records and historical replay. |
| GovernanceQueue.enqueue / step | Event ID and digest persist. Same-request enqueue replays the stored terminal receipt, and step does not consume DEAD again. | 02D approval case, both database and audit checks. |
| Portfolio.evaluate / Scheduling.evaluate | Content-addressed snapshot; eligibility evaluated again before reusing the output. | Unaffected successful repeats reuse result and checkpoint; conflicted repeat rejects. |
| DecisionWorkflow.apply | Event ID and digest checked before transition; replay uses persisted receipt. | R1 receipts rerun. |
| Reconciliation.review_impact | Request digest and receipt journaled. Matching request repeats safely. | 02C horizon test rerun. |

Other mutations are source candidates in the entry-point index and do not
all have verified retry contracts. Retried transport requests to
Brain.recommend can duplicate decisions. No contract change was made.
If caller-request replay is required, the minimum candidate change is a
versioned optional request identity scoped to instance, actor and operation,
with a durable payload digest and decision receipt in the same transaction.
Validate compatibility for old clients that omit the key, persistence upgrade
and restore, concurrent repeats, changed payload rejection and authorization.
