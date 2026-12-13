"""Reproduce provisional 02C coverage inventory and counts from R1."""
from collections import Counter
import csv
from pathlib import Path

root = Path(__file__).resolve().parent
with (root.parent / "prompt-02b-r1/CONSUMER_ELIGIBILITY_TEST_MATRIX.csv").open() as stream:
    rows = list(csv.DictReader(stream))
counts_before = Counter(row["result"] for row in rows if row["row_kind"] == "COMBINATION")
direct = {"C02/A": "test_inventory_conflict", "C02/C": "test_inventory_withdrawal",
          "C03/A": "test_receivables_conflict", "C03/D": "test_receivables_supersession"}
for row in rows:
    row["prior_row_id"] = row["row_id"]
    if row["row_id"] in direct:
        assert row["result"] == "NOT TESTED"
        row.update(result="PASS", test_identifier=direct[row["row_id"]],
                   test_file="runtime/tests/test_02c_consumer_eligibility.py",
                   actual_behavior="Expected eligibility rejection; unaffected recommendation succeeds",
                   state_mutation_assertion="Decision rows unchanged on rejected attempts; old trace readable",
                   audit_assertion="Audit checkpoint unchanged on rejection and retry",
                   evidence_reference="logs/direct.log", limitation="Direct local SQLite test")
    elif row["result"] == "NOT TESTED":
        row["result"] = "NOT_TESTED"
    if row["result"] == "PASS" and row["evidence_reference"] != "logs/direct.log":
        row["evidence_reference"] = "logs/full-2.log"
    if row["row_id"] == "C26/A/Portfolio.evaluate":
        row["limitation"] += " Publication-first conflict race verified in logs/direct.log."

# This entry point owns its own transaction, receipt and distinct policy.
for action in ("request_recalculation", "acknowledge", "record_recalculation"):
    for state in "ABCDEFGHIJ":
        rows.append(dict.fromkeys(rows[0], "") | {
            "consumer_id": "C32", "consumer_name": "Governance, temporal and audit",
            "entry_point": "Reconciliation.review_impact", "action": action, "condition": state,
            "row_id": f"C32/{state}/Reconciliation.review_impact/{action}",
            "original_row_id": f"C32/{state}", "prior_row_id": f"C32/{state}",
            "row_kind": "COMBINATION", "result": "NOT_TESTED",
            "expected_behavior": "Establish applicability per action before claiming coverage",
            "code_reference": "runtime/rc3/independent/reconciliation.py:477",
            "limitation": "Applicability and direct evidence-state controls remain unresolved",
        })
rows.append(dict.fromkeys(rows[0], "") | {
    "consumer_id": "C32", "consumer_name": "Governance, temporal and audit",
    "entry_point": "Reconciliation.review_impact", "action": "record_recalculation",
    "condition": "HORIZON_MISMATCH", "row_id": "C32/HORIZON_MISMATCH/record_recalculation",
    "row_kind": "COMBINATION", "result": "PASS",
    "expected_behavior": "Reject a replacement forecast with different dates",
    "actual_behavior": "Mismatch rejected; matching version accepted and replayed",
    "test_identifier": "test_recalculation_receipt_requires_same_forecast_horizon",
    "test_file": "runtime/tests/test_governed_evidence.py",
    "evidence_reference": "logs/horizon-after.log",
    "code_reference": "runtime/rc3/independent/reconciliation.py:477",
    "state_mutation_assertion": "No impact receipt on failure; original forecast readable",
    "audit_assertion": "Checkpoint unchanged on rejection",
})
with (root / "CONSUMER_ELIGIBILITY_MATRIX.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
assert len({r["row_id"] for r in rows}) == len(rows)
applicable = [r for r in rows if r["row_kind"] == "COMBINATION" and r["result"] != "N/A"]
by_status = Counter(r["result"] for r in applicable)
consumers = {r["consumer_id"] for r in applicable}
passed = {r["consumer_id"] for r in applicable if r["result"] == "PASS"}
open_consumers = {r["consumer_id"] for r in applicable if r["result"] != "PASS"}
print(f"R1: {dict(counts_before)}")
print(f"02C: {len(applicable)} applicable; {dict(by_status)}")
print(f"Complete: {len(consumers - open_consumers)}/{len(consumers)}; at least one PASS: {len(passed)}/{len(consumers)}")
