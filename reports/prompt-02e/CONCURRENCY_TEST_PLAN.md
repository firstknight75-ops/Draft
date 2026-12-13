# Concurrency plan

Use independent Brain handles and SQLite connections. At the first writer's
COMMIT callback, wait for the other handle to attempt BEGIN IMMEDIATE.
Assert the first writer still owns a live transaction at this point. Use real
inventory ingestion as the eligibility-changing operation and
DecisionWorkflow.apply as the approving operation. For rollback, install a
temporary SQLite trigger on the approval journal insert only.
