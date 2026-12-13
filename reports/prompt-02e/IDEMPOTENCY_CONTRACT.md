# Idempotency contract — Option B for Brain.recommend

Preserve the current public API. Every successful call creates a distinct
decision ID and audit record even when the trace is identical. No durable
request identity is accepted by Brain.recommend. A trace fingerprint is
insufficient as request identity because two legitimate calls may have the
same inputs. Callers should retain the returned decision ID and reconcile
ambiguous outcomes before blindly repeating successful-or-unknown requests.
A future keyed contract needs separate compatibility design and explicit
scope, rather than overloading the trace identity.

DecisionWorkflow.apply uses a persisted event ID and digest, verified here
for approval rollback/retry, connection reopen and payload mismatch. Prior
queue and planning results remain preserved. Other mutation contracts,
retention duration and process or transport recovery remain incomplete.
