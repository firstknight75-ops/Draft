# Limits and acceptance blockers

- 217 applicable rows in the 02A comparison grid remain NOT TESTED, including
  incompletely covered Cases, DecisionWorkflow, forecasting governance and
  learning/catalog promotion paths. The 70 N/A decisions were carried forward
  for comparison and still require independent applicability review.
- Planning concurrency tests start after conflict, withdrawal, or supersession
  is recorded. They prove two connections cannot publish using that established
  state on concurrent retries. Races between eligibility changes and publication,
  and idempotency at other real entry points, remain untested.
- No authentic legacy databases were available in this run. Migration and
  recovery from authentic historical bases remain NOT TESTED.
- Repository code and local test fixtures provide no two-host deployment,
  live external provider, release signing, or production licensing evidence.
- An independent reviewer must inspect the published delta, rerun the tests and
  confirm each claimed mapping. Gate A stays OPEN. Prompt 03 stays blocked.
