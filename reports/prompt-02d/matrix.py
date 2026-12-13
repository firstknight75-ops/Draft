"""Read the immutable 02C CSV, extend it, and calculate authoritative metrics."""
import csv
import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "prompt-02c/CONSUMER_ELIGIBILITY_MATRIX.csv"
TARGET = ROOT / "CONSUMER_ELIGIBILITY_MATRIX.csv"
REPORT = ROOT / "MATRIX_RECONCILIATION_AND_METRICS.md"
STATES = ("PASS", "FAIL", "PARTIAL", "NOT_TESTED", "NOT_VERIFIED", "BLOCKED", "N/A")
NEW = (
    ("C11", "GovernanceQueue.step", "approve", "CONFLICT_AFTER_ENQUEUE",
     "test_02d_queued_approval_rechecks_after_conflict_and_replays_terminal_event",
     "test_general_management_lifecycle.py", "governance_queue.py:65",
     "DEAD receipt without approval, one step audit, terminal replay and unaffected approval"),
    ("C26", "Portfolio.evaluate", "publish", "CONFLICT_COMMITS_FIRST",
     "test_portfolio_conflict_commits_first", "test_02d_operational_entrypoints.py",
     "portfolio.py:10", "Reject and retain historical output; only the conflict snapshot is added"),
    ("C26", "Scheduling.evaluate", "publish", "CONFLICT_COMMITS_FIRST",
     "test_scheduling_conflict_commits_first", "test_02d_operational_entrypoints.py",
     "scheduling.py:81", "Reject and retain historical output; only the conflict snapshot is added"),
    ("C26", "Scheduling.evaluate", "publish", "OUTPUT_COMMITS_FIRST",
     "test_scheduling_commits_before_conflict", "test_02d_operational_entrypoints.py",
     "scheduling.py:81", "Retain the committed schedule; reject its later ineligible retry"),
)


def read(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def key(case):
    consumer, entry, action, condition, *_ = case
    return f"{consumer}/{condition}/{entry}/{action}"


def calculate(rows):
    ids = [r["row_id"] for r in rows]
    if len(ids) != len(set(ids)) or "" in ids:
        raise ValueError("duplicate or missing matrix identity")
    if any(r["row_kind"] not in {"AGGREGATE", "COMBINATION"} for r in rows):
        raise ValueError("unrecognized row kind")
    combos = [r for r in rows if r["row_kind"] == "COMBINATION"]
    statuses = Counter(r["result"] for r in combos)
    if statuses.keys() - set(STATES):
        raise ValueError("unrecognized status")
    if any(not r["code_reference"] or not r["reconciliation"] for r in combos if r["result"] == "N/A"):
        raise ValueError("N/A requires specific provenance and justification")
    if any(not r["test_identifier"] or not r["evidence_reference"] for r in combos if r["result"] == "PASS"):
        raise ValueError("PASS requires a receipt")
    all_consumers = {r["consumer_id"] for r in combos}
    applicable = [r for r in combos if r["result"] != "N/A"]
    scope = {r["consumer_id"] for r in applicable}
    incomplete = {r["consumer_id"] for r in applicable if r["result"] != "PASS"}
    direct = {r["consumer_id"] for r in applicable if r["result"] == "PASS"}
    return dict(combination_rows=len(combos), aggregate_rows=len(rows)-len(combos),
                applicable=len(applicable), statuses={s: statuses[s] for s in STATES},
                distinct_consumers=len(all_consumers), applicable_consumers=len(scope),
                all_na_consumers=sorted(all_consumers - scope),
                fully_completed=len(scope - incomplete), direct_success=len(direct))


def generate():
    original = read(SOURCE)
    rows = list(original)
    names = {r["consumer_id"]: r["consumer_name"] for r in original}
    for case in NEW:
        consumer, entry, action, condition, test, file, code, observed = case
        parent = f"{consumer}/A"
        rows.append(dict.fromkeys(original[0], "") | {
            "consumer_id": consumer, "consumer_name": names[consumer], "entry_point": entry,
            "condition": condition, "action": action, "row_id": key(case),
            "row_kind": "COMBINATION", "original_row_id": parent, "prior_row_id": parent,
            "test_identifier": test, "test_file": f"runtime/tests/{file}",
            "expected_behavior": observed, "actual_behavior": observed,
            "result": "PASS", "code_reference": f"runtime/rc3/independent/{code}",
            "evidence_reference": "logs/focused.log",
            "state_mutation_assertion": "Historical output or business state inspected",
            "audit_assertion": "Checkpoint and retry verified",
        })
    with TARGET.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


class Consistency(unittest.TestCase):
    def test_published_metrics_match_report_and_log(self):
        actual = calculate(read(TARGET))
        match = re.search(r"```json\n(.+?)\n```", REPORT.read_text(), re.S)
        self.assertIsNotNone(match)
        self.assertEqual(json.loads(match[1]), actual)
        self.assertEqual(json.loads((ROOT / "logs/matrix.json").read_text()), actual)

    def test_prior_rows_and_new_cases_are_complete(self):
        original, current = read(SOURCE), read(TARGET)
        by_id = {r["row_id"]: r for r in current}
        self.assertEqual(len(by_id), len(current))
        self.assertEqual(set(by_id), {r["row_id"] for r in original} | {key(case) for case in NEW})
        for row in original:
            self.assertEqual(row, by_id[row["row_id"]])
        counts = calculate(current)
        self.assertEqual(counts["applicable"] + counts["statuses"]["N/A"],
                         counts["combination_rows"])
        self.assertEqual(counts["combination_rows"] + counts["aggregate_rows"], len(current))
        self.assertEqual(counts["distinct_consumers"], 32)
        self.assertEqual(counts["all_na_consumers"], ["C25"])

    def test_invalid_exclusion_and_duplicate_raise(self):
        rows = read(TARGET)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            calculate([*rows, rows[0]])
        row = next(r for r in rows if r["row_kind"] == "COMBINATION")
        with self.assertRaisesRegex(ValueError, "N/A"):
            calculate([row | {"result": "N/A", "reconciliation": ""}])


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    else:
        if sys.argv[1:] == ["--generate"]:
            generate()
        print(json.dumps(calculate(read(TARGET)), indent=2))
