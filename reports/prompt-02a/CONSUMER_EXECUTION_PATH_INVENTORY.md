# Actual consumer inventory — Prompt 02A

Source base `866563af72a207a8ec069f7554f9dc9801ac15bf`, tested on 13 December 2026. Paths refer to `runtime/rc3/independent` in the corrected v0.9 subtree. The CSV is the authority for per-condition results, including NOT TESTED. A common read gate only indicates enforcement location.

| ID | Entry and purpose | Direct / indirect evidence and mutation boundary | Review status |
|---|---|---|---|
| C01 | `Intelligence.performance`, executive/performance and profit/cost rollups | Evidence IDs → `_evidence` → persisted snapshot. History through `Intelligence.read`. | Conflicted input tested; other conditions partial |
| C02 | `Brain.recommend` inventory | Current evidence and policy dependencies before decision insert; historical replay separate | Supersession tested; partial |
| C03 | `Brain.recommend` customer credit | Same dispatch with credit contract, before decision insert | Withdrawal tested; partial |
| C04 | `Analytics.scenarios`, inventory scenarios | Direct current input and required authority before arithmetic | Supersession tested; partial |
| C05 | `Analytics.compare/market_trend` | Current IDs and source authority before result, no storage | Prior market regression verified conflict; standalone compare new negative not tested |
| C06 | `Forecasts.create`, forecast model preparation | Current observations, then version hashing and insertion | Prior immutable replay fixture; new independent negative not tested |
| C07 | `Forecasts.score` | Current actuals plus historical forecast training deps; new guard before score calculation; read is historical | Conflicted training tested; partial |
| C08 | `Detection.step` | Queued snapshot dependencies before findings; rejected queue event recorded | Conflicted snapshot tested; partial |
| C09 | `Management.apply/open` | Current selected performance group; explicit conflict investigation is a separate audit path | Conflicted business issue tested; partial |
| C10 | `Management.apply/propose`, `Intelligence.evaluate` | Current issue and strategy references / direct alternative evidence; transition before persistence | NOT TESTED independently for rejected input |
| C11 | `Management.apply/approve` | Decision and issue dependencies before approval | Conflicted decision tested; partial |
| C12 | `Management.apply/assign` | Approval and decision dependencies before responsibility assignment; guard added | Conflicted decision tested; partial |
| C13 | `Management.apply/request` | Decision and issue deps before authorized outbox request | NOT TESTED independently |
| C14 | `Management.apply/dispatch` | Decision and issue deps before file publish | Conflicted decision and byte-identical outbox tested; partial |
| C15–17 | `Management.apply/acknowledge,claim,corroborate` | Decision prerequisites before signed receipt admission; guards added | Each conflicted decision tested individually; partial |
| C18 | `Management.apply/measure` | Current actuals and external factor evidence; executed decision context is pinned | Conflicted actual tested; current decision dependency policy for measurement remains open |
| C19 | `Management.apply/close` | Measured outcome checked before approval artifact; guard added | Conflicted actual tested; historical measurement preserved |
| C20–22 | `Management.apply/learn,approve_learning,publish_learning` | Actuals, measured outcomes, issue and decision dependencies before proposal/approval/adoption | Each conflicted outcome tested; partial |
| C23 | `Management.apply/rollback_learning` | Authorized restoration of prior advisory version; doesn't accept new evidence. Future application is checked on issue open | NOT TESTED as adverse rollback |
| C24 | `Catalog.retrieve` | Current input before context; signed-source authority added when required | Unsigned input under strict policy tested; partial |
| C25 | `Catalog.change/promote_skill` | Knowledge definitions and signed skill records, no evidence ID slot in the promotion schema | Evidence conditions N/A; issuer-role tests belong to signature policy |
| C26 | `Portfolio.evaluate` / `Scheduling.evaluate` | Each initiative's source IDs through `_evidence`, then snapshots | NOT TESTED independently for negative inputs |
| C27 | `Cases.create/change` | Recommendation deps before case create/approve; eligible actual for measuring; summary historical | NOT TESTED independently |
| C28 | `DecisionWorkflow.apply` | Current trace and optional signed receipts on evaluate, recommend, approve and execution recording | Ordinary regression; dedicated negatives NOT TESTED |
| C29 | `Brain.propose/change` | Replayed decision deps, active policy and regression evidence; rollback defined by governance | NOT TESTED independently |
| C30 | `ForecastGovernance.propose/change/operational` | Current training and active model dependencies on proposal/use; approval and publication paths distinct | Adverse case for model approval and rollback NOT TESTED |
| C31 | `Quality.review/report` | Current decision before new quality snapshot; historical report reads frozen actuals | NOT TESTED independently |
| C32 | `Reconciliation.inspect/transition/impacts`, `audit_checkpoint` | Company scoped temporal and attribution reads; atomic journal events, not commercial decisions | Tested temporal/restore examples; partial |

Historical immutable snapshot, forecast, decision and execution reads intentionally do not turn their evidence into an eligible current input. The event queue may append an enqueue and explicit failure audit record for a refused action. Tests separately compare issue, decision, execution, artifact and outbox state.
