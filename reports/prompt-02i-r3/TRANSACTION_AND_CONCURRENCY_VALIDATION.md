# Transactions and concurrency

The focused tests deny COMMIT and ROLLBACK using SQLite's authorizer and compare audit checkpoints after cleanup. A second test denies ROLLBACK and makes the close wrapper raise before native close, verifies the native handle is closed, and acquires a write transaction from a fresh connection. Native close failure, process termination during write and distributed storage were not verified.

The original four-process harness still fails to open its multiprocessing manager socket. The supplemental pipe-coordinated probe opened two distinct Python processes on one SQLite file, submitted the same public receipt key in both workers, verified identical results and counted exactly one new review event. See logs/supplemental-processes.json. This probe did not race conflicting corrections or kill a worker mid-transaction.
