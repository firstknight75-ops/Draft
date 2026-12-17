# Execution Outbox — Transactional Publication and Recovery

## Delivery contract

The management dispatch transaction no longer publishes a filesystem file.
It validates the pre-provisioned private exchange directory and inserts an
immutable request envelope into SQLite schema 19 in the same transaction as
the management lifecycle transition. The enqueue boundary verifies the
company, issue, decision lineage, request kind, and exact envelope against the
immutable management request artifact before recording delivery intent. The database commit is therefore the
durable intent boundary.

After commit, the governance worker drains the outbox. The explicit CLI
operations are:

- `execution_outbox_drain`: publish pending requests and reclaim expired leases.
- `execution_outbox_status`: inspect delivery state without exposing the envelope.
- `execution_outbox_retry`: return a permanently failed item to the pending queue
  after operator review.

The ordinary `management_step` path also drains pending items before processing
new governance work and immediately after a successful dispatch commit.

## State machine

- `PENDING`: durable request intent exists; no active publisher lease.
- `PUBLISHING`: a publisher owns a time-bounded lease.
- `PUBLISHED`: immutable file exists and SQLite records its publication time;
  `management_execution.sent_at` is set in the same database transaction.
- `FAILED`: permanent envelope-integrity, identifier, or file-collision failure;
  explicit auditor retry is required after review.

Transient filesystem errors return the item to `PENDING`. A process interruption
leaves `PUBLISHING`; after lease expiry another worker reclaims it. Lease creation
and expiry timestamps use fixed-width UTC microsecond precision because SQLite
compares their ISO-8601 text values lexicographically. Every completion or failure
release is conditional on the exact lease token; a worker that lost ownership
must report `LEASE_LOST` and must not change the reclaimed row.

## Crash windows

1. **Before the dispatch transaction commits:** the outbox row rolls back and no
   file has been published.
2. **After commit, before file publication:** the durable `PENDING` row is
   recovered by the next drain.
3. **After lease claim, before file publication:** the expired `PUBLISHING`
   lease is reclaimed.
4. **After file publication, before SQLite acknowledgement:** the next worker
   republishes the same request ID and exact bytes. `FileOutbox.publish`
   verifies the existing file instead of replacing it, then records
   `PUBLISHED` and `sent_at`.
5. **After SQLite acknowledgement:** subsequent drains do not republish a
   `PUBLISHED` item.
6. **A publisher resumes after its lease was reclaimed:** it may finish the
   immutable file publication, but its database acknowledgement/failure update
   is fenced by the old lease token. It cannot overwrite the newer owner's state;
   the current owner verifies/reuses the same request bytes and records the
   durable acknowledgement.

Temporary staging files are not valid exchange messages: consumers must scan
only final `<64-lowercase-hex-request-id>.json` files. Staging files older than
24 hours are removed by the recovery worker after private-path checks.

## Exactly-once boundary

The publisher provides durable intent, at-least-once delivery attempts, and
idempotent file publication. It does **not** prove exactly-once external
execution. An external consumer may act on a visible file before the publisher
records `PUBLISHED`, so the consumer must persistently deduplicate by
`request_id` before applying side effects. Since `management_execution.sent_at`
is committed with `PUBLISHED`, a receipt that races this acknowledgement may
be rejected as premature; the consumer must retain and retry its signed receipt.
Repeated receipt submission must be idempotent at the consumer boundary. A
file hash or local outbox state alone cannot guarantee that an external action
happened exactly once.

The signed acknowledgement / executor claim / independent corroboration chain
remains the evidence of external execution phases; it is not a substitute for
consumer-side request-ID deduplication.

## Acceptance status

Schema, source, CLI contract, and a crash-recovery regression have been authored
on the migration branch. The regression deliberately interrupts the process
after the file is durably published but before SQLite records the publication
receipt, then checks that recovery reuses the same file and completes the
database acknowledgement.

An additional authored regression checks that whole-second and fractional-second
lease timestamps have equal width and preserve chronological lexical ordering.
The source also fences failure reporting on the current lease token, so a stale
publisher reports `LEASE_LOST` rather than claiming it reset a row it no longer
owns.

No tests, CI, migration execution, or filesystem crash simulation have been
run. This document describes the implementation contract and authored
regressions only; it is not runtime acceptance or production-readiness evidence.
