# Coverage reconciliation

Frozen 02A matrix: 320 consumer/condition rows, 28 PASS, 222 NOT TESTED, 70 N/A.
Working matrix: 33 PASS, 217 NOT TESTED, 70 inherited N/A. Five prior gaps
receive full row credit. The C28 condition I draft test is recorded on its row
without credit for all other actions.

| Consumer | Credit | Paths still open |
|---|---|---|
| C26 | A, C, D, J across Portfolio.evaluate and Scheduling.evaluate | Other applicable evidence conditions, mixed-scope cases and races against a correction while publishing |
| C28 | I at draft only, no complete row credit | Review and certify each action independently, including actual outcome and supersession |
| C31 | A on Quality.review, with report lookup | Remaining conditions, including outcome/history variants |

N/A classifications are inherited for comparability. They require code-backed
review before an acceptance decision. For planning, current calls have no
caller-supplied knowledge date or business date. That does not certify the
behavior of time-sensitive inputs under the operational clock.
