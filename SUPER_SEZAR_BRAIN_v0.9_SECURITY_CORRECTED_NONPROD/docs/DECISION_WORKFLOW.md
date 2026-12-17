# Managed decision lifecycle

Use the authenticated `brain.cli/v1` operation `workflow_event`. Its input includes
`workflow_id`, `event_id`, integer `expected_revision`, `action`, and optional
`payload`. Use separate operator and reviewer accounts. Initialize or upgrade
to schema 7 with an auditor after backing up the database.

| Action | Expected state | Role | Payload |
|---|---|---|---|
| draft | new (revision 0) | operator | evidence_id, kind (inventory or credit) |
| evaluate | DRAFT | drafting operator | empty |
| recommend | EVALUATED | drafting operator | empty |
| approve | RECOMMENDED | reviewer | empty |
| reject | RECOMMENDED | reviewer | empty |
| supersede | RECOMMENDED or APPROVED | reviewer | replacement_id of an approved workflow for the same entity |
| record_execution | APPROVED | drafting operator | unique execution_ref and optional signed execution_evidence_id supplied through the evidence store |
| evaluate_outcome | EXECUTED | reviewer | case_id of the measured and closed case for this decision |

Every successful event advances the revision once, records a receipt and writes
the audit event in the same SQLite transaction. Repeat the same event identifier
and request to retrieve the same receipt. Reusing the identifier for a different
request, or submitting a stale revision, fails. Outcome evaluation uses the
existing case evidence authority checks. For a managed decision, the case must
be approved before measurement and the workflow must have recorded execution.
Learning requires the managed workflow's evaluated outcome and its closed case.

Evaluation snapshots the existing calculation and evidence. Recommendation,
approval and execution-receipt recording compare the stored trace to an evaluation
under the current eligible inputs. A changed trace requires a new workflow.
Legacy direct commands remain available for compatibility.

The execution reference is an operator attestation. The candidate issues no external
action. Signed-source validation is available as documented in INTELLIGENCE_V7.md. External dispatch, an atomic
replace-and-approve operation, and multi-resource event priorities remain open.


## Portfolio allocation and strategic context

The governed `portfolio_evaluate` operation selects an exact feasible subset from
one declared resource horizon. It validates unique decision identifiers, nonnegative
resource capacities and demands, unique prerequisite references, and bounded
decision inputs. Prerequisite cycles block the portfolio; a selected decision must
include every prerequisite. Hard policy conflicts and explicit mutual exclusions
cannot be jointly selected. Duplicate or self-conflict pairs are invalid.

Without a linked strategic scenario, the legacy compatibility mode accepts
optional decision-level `strategic_priority` (0–100) and `strategic_alignment`
(0–1) declarations, consistently supplied across the portfolio. These produce
separate explanatory orderings and do not alter the value objective. This mode is
not verified strategic alignment. When `strategy_snapshot_id` is supplied, manual
scores are rejected and the engine derives both measures from approved objective
provenance as described below.

For each decision, the result compares the best feasible portfolio with that
decision included against the best feasible portfolio without it. It reports
opportunity cost, net value of inclusion, and the decisions displaced or added
between those two portfolios. This is a counterfactual portfolio comparison,
not a claim that the decision's standalone value equals its opportunity cost.
A portfolio result remains review-required; selection is not approval or execution.

When `strategy_snapshot_id` is supplied, strategic alignment is no longer accepted
as a manually entered score. The portfolio must consume a current, company-scoped
`strategic_scenario/v1` snapshot whose policy is approved and whose eligibility
covers the exact portfolio horizon. Each decision must link one or more objective
identifiers from that scenario. The engine derives the decision's strategic priority
from the linked objective priorities and declared weights, and derives alignment
from the weighted share of objectives classified `ALIGNS` rather than `COMPETES`.
Department-scoped objectives require the decision's department to match. The output
retains objective IDs, priority, weight, alignment classification, scope and parent
objective as decision-level provenance. Caller-supplied priority/alignment scores
are rejected in this mode. The legacy manually declared score mode remains
available for compatibility when no strategy snapshot is supplied; it is not
equivalent to verified strategy linkage.

The managed lifecycle remains separate: draft -> evaluate -> recommend -> approve
or reject -> record execution -> evaluate outcome. Execution evidence is bound to
the approved decision checksum and company. A measured, closed management case is
required for outcome evaluation. Learning and policy changes remain subject to
their separate proposal, review, regression, publication, and rollback controls.


## Execution, outcome, and learning evidence

The operational management lifecycle is deliberately more granular than the
managed recommendation workflow. Integrated decision proposals require the
portfolio snapshot to reference the exact same approved strategic scenario as the
decision and its conflict analysis; the selected recommendation must be present in
the approved feasible allocation. A snapshot from another strategy, horizon, or
company cannot be substituted. A general management issue progresses through
approval, assignment, execution request, dispatch, acknowledgement, executor
claim, independent corroboration, measurement, closure, and a separately governed
learning proposal. A dispatch receipt is not proof of execution; execution is
distinguished from independently corroborated execution. Outcome measurement is
accepted only after corroboration and is bound to the approved measurement
definition, subject, period, unit, and source evidence.

For an integrated decision, the outcome artifact also carries the exact
strategy, conflict, and portfolio snapshot identifiers, the selected portfolio,
objective-level decision traceability, and the portfolio's ex-ante opportunity-cost
comparison (including displaced and additional decisions). This is a decision-time
counterfactual, not a realized loss or a causal estimate. The measured outcome is
not silently treated as a direct measurement of every linked strategic objective:
objective measurement remains `NOT_DIRECTLY_MEASURED` unless separately evidenced,
and causal attribution remains `NOT_ESTABLISHED` unless supported by a governed
assessment. Learning proposals carry this portfolio context and identify their
exact outcome, review, and quality evidence as the learning basis.

A portfolio-level outcome review is available through `portfolio_outcomes`,
using the approved portfolio snapshot identifier. It reconciles measured
management outcomes against the exact selected decision set and the linked
strategy/conflict snapshots. Each selected decision is reported as measured or
not measured; measured observations retain their subject, metric, unit, baseline,
target, expected value, observed value, external factors, and variance from the
expected and target values. Results are grouped by metric and unit but are not
summed across different subjects or treated as a common financial total.
The review reports coverage and preserves the decision-time opportunity-cost
comparison per decision. Multiple independently measured management cases may refer to the same
portfolio decision. They remain separate records, each retaining its own issue,
measurement date, metric, unit, evidence and external factors. Coverage counts
distinct measured portfolio decisions, while `measurement_records` counts the
underlying observations. The first observation is retained in the compatibility
fields for each decision and the remaining observations are exposed separately;
metric cohorts include every observation and never sum across subjects. It does not infer that an outcome is favourable without
a metric-specific direction policy, and it does not claim causal attribution or
direct strategic-objective measurement.

Decision-time quality is frozen before execution using the six-dimension rubric:
evidence, assumptions, alternatives, risk, policy, and traceability. The
post-execution quality measurement is a separate immutable record. It records
the expected target, actual result, delta, execution evidence, forecast accuracy
when a complete comparable forecast horizon is available, external factors with
company-scoped evidence, attribution status, and rationale. It does not rewrite
the decision-time quality score.

The managed workflow's `quality_measure` operation now requires an existing
decision-time quality review in addition to an evaluated measured outcome.
The resulting `decision_learning_input/v1` snapshot is marked
`AWAITING_LEARNING_REVIEW`; it explicitly carries
`policy_publication=NOT_AUTHORIZED`. This input is evidence for a learning
proposal, not a policy update. Learning proposal, independent approval,
publication, and rollback remain separate governed operations. No learning
input may silently modify decision rules or active policy.

Interpretation must keep three questions separate:
1. Was the decision well-founded given the evidence available at decision time?
2. Was the approved execution carried out and independently corroborated?
3. Did the measured outcome meet its target, and what evidence supports or limits
   attribution to the decision rather than external factors?

The management outcome artifact also carries an evidence-bounded diagnosis.
It records the dispatch, acknowledgement, executor claim, and independent
corroboration chain, including whether the acknowledgement and claim were within
the authorized deadline. The receipt contract proves signed receipt assertions;
it does not prove that every assigned responsibility was semantically completed.
Accordingly, positive receipts cannot establish execution success or rule out
execution failure by themselves.

A deviation from the expected value is classified as either a deviation with
linked external-factor evidence or one without such evidence. The latter is an
estimation-error candidate only; it is not proof of model error. Linked evidence
documents the existence of a declared external factor, not its causal magnitude.
The diagnosis preserves causal attribution as `NOT_ESTABLISHED` and lists these
limitations explicitly. It does not autonomously change a forecast model, policy,
priority, or active lesson. Any resulting lesson continues through proposal,
independent approval, publication, and rollback controls.

An unavailable forecast, incomplete actual horizon, missing external-factor
evidence, or unresolved attribution remains explicitly not assessable or
unresolved. It must not be converted into a positive or negative causal claim.


## Conflict-of-interest declarations and recusal

Decision conflicts in portfolio allocation (mutual exclusions and policy
incompatibilities) are distinct from personal or organizational conflicts of
interest. Schema 17 adds an immutable, company-scoped declaration for each
reviewer and decision revision. A reviewer records either `NO_CONFLICT` or
`INTEREST_DISCLOSED`; a disclosed interest requires a bounded interest type,
description, and supporting same-company evidence. A declaration is bound to
the exact decision checksum and cannot be edited or replaced for that decision
revision. A disclosed interest recuses that principal from the governed review.

The CLI operations are `interest_declare` and `interest_read`. In deployments
with `require_interest_declaration=true`, the Brain requires a matching
decision-specific no-conflict declaration before decision approval/rejection, supersession, responsibility assignment, execution
dispatch, outcome closure/evaluation, and decision-quality review/measurement,
and before governed learning approval/publication/rollback. Missing, stale, or disclosed declarations fail
closed. The declaration operation itself is protected and must pass through
the deployment's governance authorization process.

The compatibility default is `false`; operators must explicitly enable this
control in the deployment configuration when the organization requires it.
This default preserves existing nonproduction workflows and is not evidence
that a deployment has completed conflict-of-interest governance. A no-conflict
declaration is an accountable attestation, not proof that no undisclosed
interest exists; organizations remain responsible for defining disclosure
coverage, sanctions, and independent investigation.


A later-discovered interest is recorded as a new immutable declaration revision;
it does not overwrite the original no-conflict attestation. Once any
`INTEREST_DISCLOSED` declaration exists for a principal and decision revision,
that principal remains recused for that decision. A subsequent self-issued
no-conflict declaration cannot reverse the recusal.


## Signed execution-result reporting and independent verification

Newly opened management issues persist `execution_result_policy=REQUIRED_INDEPENDENT_V1`
in the immutable issue body. For these issues, outcome measurement is blocked until
an owner-signed result covers every assigned responsibility and an independently
authorized reviewer/auditor confirms the exact report fingerprint. A missing report,
missing verification, or rejected verification cannot be treated as a completed
execution result. The policy is stamped at issue creation, not inferred from the
current software version or a mutable global setting.

Responsibility status aggregation is deterministic: all responsibilities completed yields
`COMPLETED`; all not executed yields `NOT_EXECUTED`; homogeneous failed or delayed
results retain `FAILED` or `DELAYED`; any mixed responsibility statuses yield
`PARTIALLY_COMPLETED`. A confirmed report of any of the five aggregate statuses is
preserved in the outcome diagnosis and learning basis. Deviations are explicitly
classified against that confirmed execution status; a completed execution is not
mislabelled as an execution failure, and causal attribution remains unestablished.

A verification with status `REJECTED` does not satisfy the mandatory gate and cannot
advance a newly governed issue to outcome measurement. The result and verification
artifacts are immutable and their signatures and artifact fingerprints are checked
when historical artifacts are read.

Issues created before this policy marker retain the legacy measurement path. Their
historical receipts and outcomes remain readable; they are not retroactively marked
as independently verified. A legacy issue cannot be upgraded by editing its body:
a new governed issue/decision lifecycle is required for the mandatory contract.

Two NONPROD CLI operations are added: `execution_result_report` and
`execution_result_verify`. The assigned owner reports one result for every
approved responsibility. Each responsibility and the aggregate report must
carry linked evidence; aggregate status is checked against responsibility-level
statuses. The report is signed by the executor authority whose Ed25519 key is
already bound to the signed executor claim.

A reviewer or auditor other than the assigned owner and assigner independently
confirms or rejects the exact immutable report fingerprint. Verification uses a
separately authorized observer key, distinct from the executor key, and a
different observation reference. Report and verification signatures are
rechecked when artifacts are read. An unverified or rejected report cannot
establish execution success or failure.

Outcome diagnosis consumes only a fingerprint-matched, independently confirmed
result. Missing or rejected verification leaves the execution failure
assessment indeterminate. These operations do not close the issue or publish
learning; corrections require new governed evidence rather than mutation.


Learning proposals now preserve the exact execution-result report and independent
verification artifact identifiers from the measured outcome. Their learning-basis
classification, execution assessment, and estimation-error status retain all five
confirmed responsibility-status outcomes. The lifecycle acceptance matrix exercises
COMPLETED, PARTIALLY_COMPLETED, FAILED, DELAYED, and NOT_EXECUTED through signed
reporting, independent verification, outcome measurement, closure, and learning
proposal persistence; each proposal must point to the same immutable report and
verification artifacts consumed by its OutcomeMeasurement.


## Historical outcome and learning compatibility

LearningProposal/v1 keeps the original required learning-basis fields stable. New
execution-lineage fields are optional at the schema boundary so historical proposals
remain valid. When a new proposal is generated, the learning-basis projection copies
only fields actually present in its source OutcomeMeasurement; it does not invent
execution report or independent-verification identifiers for legacy outcomes. New
measurements preserve both identifiers exactly. Missing historical lineage therefore
remains explicitly absent rather than being represented as a confirmed or synthetic
reference.


## Historical learning-chain integrity and publication

A LearningProposal must reference an OutcomeMeasurement and an OutcomeReview
from the same issue and decision. The review's `measurement_id` must equal
the exact outcome artifact identifier in the proposal. Learning creation,
approval, and publication re-open and integrity-check these immutable artifacts;
a proposal cannot be approved or published against a substituted, stale, or
unreviewed outcome.

Approval must be performed by a principal other than the proposer and must
refer to the current proposal and its exact measured outcome. Publication
rechecks the proposal-to-outcome-to-review chain, the approval-to-proposal link,
the issue/decision identity, the evidence integrity, and the active-lesson
replacement baseline before changing `active_issue_lessons`. These checks
preserve legacy outcome payloads: absent execution-result lineage remains absent,
while the historical outcome and review identifiers remain mandatory and exact.

The repository snapshot contains no authentic populated historical SQLite
database or release-era database backup. Existing historical compatibility
reports explicitly classify authentic migration/restore verification as
`NOT_TESTED`. Synthetic SQLite fixtures can test immutable artifact handling
and the full governed lifecycle, but cannot establish compatibility with actual
customer or release-era records. Authentic database verification remains blocked
until authorized read-only originals, release/schema metadata, checksums, and
provenance are supplied. No production database was accessed or modified.
