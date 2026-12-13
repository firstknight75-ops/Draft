# Direct tests

See logs/direct.log. C02/A, C02/C, C03/A, C03/D invoke Brain.recommend using
real SQLite, verify the expected conflict/withdrawal/supersession error,
compare decision rows and audit before and after repeated rejections, replay a
historical decision and confirm an unrelated input succeeds. C03/D exercises
the authorized replacement. Brain.recommend issues a new decision ID on
successful invocations and does not expose an idempotency token. No positive
retry idempotency claim is made for that API.

Horizon record_recalculation invokes the public method with real replacement
forecasts. See separate before and after receipts. Both local-store isolation
and portfolio concurrency have additional direct tests, documented separately.
