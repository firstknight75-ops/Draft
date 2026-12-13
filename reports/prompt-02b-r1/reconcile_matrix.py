"""Regenerate review and coverage CSVs from the preserved Prompt 02B matrix."""
import csv
from collections import Counter
from pathlib import Path

path = Path(__file__).resolve().parent
with (path.parent / "prompt-02b/CONSUMER_ELIGIBILITY_TEST_MATRIX.csv").open(newline="") as source:
    original = list(csv.DictReader(source))

files = "intelligence store store analytics analytics forecast forecast detection management management management management management management management management management management management management management management management catalog catalog portfolio operations workflow store model_governance quality reconciliation".split()
actions = {
    5: ("Analytics.compare", "Analytics.market_trend"),
    10: ("Management.apply/propose", "Intelligence.evaluate"),
    25: ("Catalog.change/approve", "Catalog.change/publish", "Catalog.change/retire", "Catalog.promote_skill"),
    26: ("Portfolio.evaluate", "Scheduling.evaluate"),
    27: ("Cases.create", "Cases.change/approve", "Cases.change/reject", "Cases.change/measure", "Cases.change/close"),
    28: tuple("DecisionWorkflow.apply/" + action for action in (
        "draft", "evaluate", "recommend", "approve", "reject", "record_execution", "evaluate_outcome", "supersede")),
    29: ("Brain.propose", *("Brain.change/" + action for action in ("review", "approve", "publish", "adopt", "rollback"))),
    30: ("ForecastGovernance.propose", "ForecastGovernance.change/approve",
         "ForecastGovernance.change/publish", "ForecastGovernance.change/rollback", "ForecastGovernance.operational"),
    31: ("Quality.review", "Quality.report"),
    32: ("Reconciliation.inspect", *("Reconciliation.transition/" + action for action in
          ("review", "retain", "reject", "withdraw", "supersede")), "Reconciliation.impacts", "audit_checkpoint"),
}
tests = {"Portfolio.evaluate": "portfolio", "Scheduling.evaluate": "scheduling"}
old_receipt = "../prompt-02b/regression-2.log"
new_receipt = "focused.log"
new_test = "runtime/tests/test_02b_r1_workflow.py"
matrix, audit = [], []


def write(filename, records):
    with (path / filename).open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator=chr(10))
        writer.writeheader()
        writer.writerows(records)


for row in original:
    consumer, condition = row["consumer_id"], row["condition"]
    number = int(consumer[1:])
    parent = f"{consumer}/{condition}"
    source = f"runtime/rc3/independent/{files[number - 1]}.py"
    if number == 26:
        source += "; runtime/rc3/independent/scheduling.py"
    if number == 10:
        source += "; runtime/rc3/independent/intelligence.py"
    entries = actions.get(number, (row["entry_point"],))
    baseline = row["result"]
    result = baseline
    review = ""
    if baseline == "N/A":
        if number == 25:
            result = "N/A"
            review = ("Catalog.change(actor, entry_id, action) and Catalog.promote_skill(actor, entry_id, "
                      "expected_active) consume catalog entries and verify skill release authority; "
                      "operational evidence IDs and their eligibility states are outside these entry contracts.")
        else:
            result = "NOT TESTED"
            boundary = "effective-time" if condition == "E" else "recorded-time"
            review = (f"At {', '.join(entries)}, absence of a caller cutoff does not itself exclude the "
                      f"{boundary} condition. The runtime-clock behavior and reachability are unresolved. "
                      "See reconciliation.py eligibility and inspect.")
        audit.append(dict(original_row_id=parent, consumer_id=consumer, entry_point=row["entry_point"],
                          action="; ".join(entries), state=condition, applicability_condition=row["limitation"],
                          reference=source, review=review, final_classification=result))

    aggregate = dict(row, original_row_id=parent, row_id=parent, row_kind="AGGREGATE",
                     action="", evidence_reference=old_receipt if baseline == "PASS" else "",
                     code_reference=source, reconciliation=review, result=result)
    if len(entries) == 1:
        aggregate["row_kind"] = "COMBINATION"
        aggregate["action"] = entries[0].partition("/")[2] or entries[0].split(".")[-1]
        matrix.append(aggregate)
        continue

    matrix.append(aggregate)
    for entry in entries:
        symbol, _, action = entry.partition("/")
        child = dict(aggregate, row_id=f"{parent}/{entry}", row_kind="COMBINATION",
                     entry_point=symbol, action=action or symbol.split(".")[-1],
                     result="N/A" if result == "N/A" else "NOT TESTED",
                     evidence_reference="", test_identifier="", test_file="",
                     actual_behavior="", state_mutation_assertion="", audit_assertion="",
                     limitation=review or "No independently attributed receipt for this action and condition.")
        if number == 26 and condition in "ACDJ":
            test_state = {"A": "conflict", "C": "withdrawal", "D": "supersession", "J": "conflict"}[condition]
            child.update(result="PASS", test_identifier=f"test_{tests[symbol]}_{test_state}",
                         test_file=row["test_file"], evidence_reference=old_receipt)
        if number == 31 and condition == "A" and entry == "Quality.review":
            child.update(result="PASS", test_identifier=row["test_identifier"],
                         test_file=row["test_file"], evidence_reference=new_receipt)
        if number == 32 and condition in "EFG" and entry == "Reconciliation.inspect":
            child.update(result="PASS", test_identifier=row["test_identifier"],
                         test_file=row["test_file"], evidence_reference=old_receipt)
        if number == 28 and condition == "I" and action == "draft":
            child.update(result="PASS", test_identifier=row["test_identifier"],
                         test_file=row["test_file"], evidence_reference=new_receipt)
        if number == 28 and condition in "AJ" and action in (
            "draft", "evaluate", "recommend", "approve", "record_execution"
        ):
            child.update(result="PASS", test_identifier=f"test_conflict_{action}", test_file=new_test,
                         evidence_reference=new_receipt, actual_behavior="Correct rejection and unrelated acceptance",
                         state_mutation_assertion="All selected workflow, event and artifact rows unchanged",
                         audit_assertion="Checkpoint unchanged on rejection and idempotent retry")
        if child["result"] == "PASS" and child["test_file"] != new_test:
            child.update(actual_behavior=row["actual_behavior"],
                         state_mutation_assertion=row["state_mutation_assertion"],
                         audit_assertion=row["audit_assertion"])
        if child["result"] == "PASS":
            child["limitation"] = "Credit applies only to this entry point, action, condition and fixture."
        matrix.append(child)


write("CONSUMER_ELIGIBILITY_TEST_MATRIX.csv", matrix)
write("NA_APPLICABILITY_AUDIT.csv", audit)
assert len(audit) == 70
assert len({row["row_id"] for row in matrix}) == len(matrix)
combinations = [row for row in matrix if row["row_kind"] == "COMBINATION" and row["result"] != "N/A"]
statuses = Counter(row["result"] for row in combinations)
assert all(row["test_identifier"] and row["evidence_reference"] for row in combinations if row["result"] == "PASS")
consumers = {row["consumer_id"] for row in combinations}
unresolved = {row["consumer_id"] for row in combinations if row["result"] != "PASS"}
credited = {row["consumer_id"] for row in combinations if row["result"] == "PASS"}
print("Combinations:", len(combinations), dict(statuses))
print("Fully complete:", len(consumers - unresolved), "/", len(consumers))
print("At least one PASS:", len(credited), "/", len(consumers))
print("Audit:", dict(Counter(row["final_classification"] for row in audit)))
print("All combination rows including N/A:", sum(row["row_kind"] == "COMBINATION" for row in matrix))
