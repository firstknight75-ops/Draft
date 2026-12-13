# Workflow draft concurrency

Base: `aff4173c914a202a6c1f991ee6048f4f000ff048`. Tests and receipts:
`runtime/tests/test_02b_r1_workflow.py` and [focused.log](focused.log).

Each fixture uses an independent SQLite database. Separate Brain handles open
separate thread-local SQLite connections. The tests use SQL trace callbacks as
scheduling barriers around the real `BEGIN IMMEDIATE` and `COMMIT`.
The callback never issues business writes and never replaces the guarded
operation. Transaction labels below identify operations rather than SQLite
transaction IDs, which the application does not expose.

| Test | Connections and sequence | Verified persistence |
|---|---|---|
| `test_change_commits_before_draft_transaction` | Publisher P enters apply for workflow `race` and event key `race-draft`. At P's BEGIN, before the transaction starts and before evidence is read, changer C commits a conflicting inventory submission through Brain.ingest. P resumes and reads conflicted evidence. | P rejects. The same-key retry rejects with the same eligibility error. Business records and checkpoint match the state after C committed. A new request using unaffected evidence succeeds. |
| `test_draft_commits_before_change_and_retry_replays` | P reads eligible inventory and reaches COMMIT with its write transaction still active. C attempts BEGIN on a separate connection. P proceeds with COMMIT and C then commits the conflicting inventory. | The saved historical receipt replays under `race-draft`. A new request rejects. There is one workflow event and neither request changes the saved records or checkpoint. |
| `test_same_key_concurrent_requests_before_and_after_change` | P1 and P2 meet at a barrier on independent connections, then issue key `same-key-draft`. Main connection commits conflicting inventory. P1 and P2 repeat the same request concurrently. | Initial receipts match and there is one workflow event. Both later receipts match the historical receipt, with unchanged business records and audit checkpoint. |

Scenario A's read-then-change-then-publish ordering cannot occur inside the
tested draft write transaction: BEGIN IMMEDIATE excludes the second writer
until COMMIT. The change-first test proves the observable change-wins ordering;
the publication-first test contests the writer lock with a real second write.
The impact/recalculation contract for a stored draft was not independently
verified. Other publication entry points and withdrawal/supersession races
remain NOT TESTED. Receipts cover the assertions above and do not include a
production SQLite trace or deployment-wide concurrency proof.
