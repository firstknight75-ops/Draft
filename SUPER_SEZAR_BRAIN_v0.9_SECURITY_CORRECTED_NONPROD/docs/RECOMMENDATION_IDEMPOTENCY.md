# Recommendation request idempotency

## Contract

The CLI `recommend` operation accepts an optional `idempotency_key`:
- It must be a nonblank string of at most 128 characters.
- The key is scoped by the authenticated actor and the company attached to the evidence.
- The request fingerprint binds the key to the operation, evidence ID, and evidence kind.
- The first successful request creates one decision, one recommendation journal event, and one immutable request receipt.
- A repeated request with the same key and same request returns the exact original decision receipt.
- Reusing the same key for a different evidence ID or kind is rejected without writes.
- A retry replays the stored receipt even if the evidence later becomes conflicted; it does not create a new recommendation or authorize new execution.
- Omitting the key preserves legacy behavior and creates a new decision for each successful call.

## Persistence and transaction semantics

SQLite schema 10 stores only a digest of the idempotency key, actor/company scope, request fingerprint, decision ID, and creation time. The request receipt is immutable, linked to the decision through a unique foreign key, and checked against the hash-linked recommendation journal event on replay. Decision creation, its hash-linked audit event, and the request receipt are committed in one `BEGIN IMMEDIATE` transaction. A failure while persisting the request receipt rolls back the decision and audit event together.

Separate Brain instances serialize writers through SQLite's write transaction. A concurrent duplicate key therefore observes the first committed receipt and returns the same decision.

## Caller requirements

Callers should generate a unique high-entropy key per logical recommendation request and retain it until the result is resolved. Reuse the same key for retries after timeouts or ambiguous transport failures. Generate a new key only for a genuinely new recommendation request. Do not use a trace fingerprint as a substitute for request identity.
