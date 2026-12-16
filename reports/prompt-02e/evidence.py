"""Generate or verify the 02E evidence snapshot against runtime source and 02D."""
import ast
from collections import Counter
import importlib.util
import json
from pathlib import Path
import sys

REPORT = Path(__file__).resolve().parent
BASE = REPORT.parent / "prompt-02d"
ROOT = Path.cwd()
spec = importlib.util.spec_from_file_location("baseline", BASE / "matrix.py")
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)
CHECK = "--check" in sys.argv
from route_linkage import build_route_indexes, cli_route_fields

DISPATCH_INDEX, REGISTRY_INDEX, DISPATCH_SUMMARY = build_route_indexes(REPORT.parents[1], ROOT)
ROUTE_DEFAULTS = {
    "dispatch_status": "NOT_APPLICABLE", "dispatch_handler": "", "dispatch_mechanism": "",
    "dispatch_source": "", "dispatch_transaction_boundary": "NOT_CLASSIFIED",
}


def emit(name, content):
    path = REPORT / name
    if CHECK:
        if path.read_text() != content:
            raise ValueError(f"stale evidence: {name}")
    else:
        path.write_text(content)


def json_file(name, data):
    emit(name, json.dumps(data, indent=2) + "\n")


def csv_file(name, rows):
    from evidence_artifacts import write_or_check_csv
    write_or_check_csv(REPORT, name, rows, check=CHECK)

files = sorted(path for path in Path("runtime").rglob("*.py") if "tests" not in path.parts)
trees = {path: ast.parse(path.read_text()) for path in files}
inventory = []
for path, tree in trees.items():
    for block in tree.body:
        nodes = block.body if isinstance(block, ast.ClassDef) else [block]
        for node in nodes:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            owner = block.name + "." if isinstance(block, ast.ClassDef) else ""
            private = node.name.startswith("_")
            inventory.append(dict(
                id=f"{path}:{owner}{node.name}", source=f"{path}:{node.lineno}",
                classification="INTERNAL_CANDIDATE" if private else "PUBLIC_NAMED_CANDIDATE",
                **ROUTE_DEFAULTS,
                authority="UNRESOLVED", evidence_gate="UNRESOLVED",
                transaction="UNRESOLVED", side_effect="UNRESOLVED", invocation="UNRESOLVED",
                limitation="Candidate only; operational status and caller require review.",
            ))

contract = json.loads(Path("contracts/brain.cli.v1.schema.json").read_text())
dispatch_path = Path("runtime/rc3/independent/__main__.py")
invoke_node = next(n for n in trees[dispatch_path].body if isinstance(n, ast.FunctionDef) and n.name == "invoke")
operations = contract["$defs"]["request"]["properties"]["operation"]["enum"]
if not operations:
    raise ValueError("CLI request enum not found")
for op in operations:
    route_fields = cli_route_fields(op, DISPATCH_INDEX)
    route = DISPATCH_INDEX.get(op)
    inventory.append(dict(
        id=f"cli:{op}",
        source=(route_fields["dispatch_source"] or f"{dispatch_path}:{invoke_node.lineno}"),
        classification="CLI_DECLARED",
        **route_fields,
        authority="UNRESOLVED", evidence_gate="UNRESOLVED", transaction="UNRESOLVED",
        side_effect="UNRESOLVED", invocation="brain.cli/v1",
        limitation=("Exact CLI dispatch cross-reference found; handler authorization/evidence/side-effect semantics remain separate"
                    if route else "CLI declaration has no exact 02G dispatch mapping"),
    ))

registries = {"management.py": "STEPS", "workflow.py": "TRANSITIONS", "reconciliation.py": "TRANSITIONS"}
REGISTRY_ROUTE_LINKED = set()
REGISTRY_ROUTE_UNRESOLVED = set()
for file, name in registries.items():
    path = Path("runtime/rc3/independent") / file
    node = next(n for n in trees[path].body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
    mapping = ast.literal_eval(node.value)
    for action, value in mapping.items():
        actions = value if isinstance(value, dict) else {action: value}
        for key, transition in actions.items():
            identity = f"{file}:{name}:{action}/{key}" if isinstance(value, dict) else f"{file}:{name}:{action}"
            route_id = (f"reconciliation:{action}/{key}" if file == "reconciliation.py"
                        else f"{'management' if file == 'management.py' else 'workflow'}:{key if isinstance(value, dict) else action}")
            route = REGISTRY_INDEX.get(route_id)
            if route is None:
                REGISTRY_ROUTE_UNRESOLVED.add(route_id)
                route_fields = dict(ROUTE_DEFAULTS)
                authority, evidence_gate, transaction = "UNRESOLVED", "UNRESOLVED", "UNRESOLVED"
                side_effect = str(transition)
                limitation = "No exact 02G dynamic-action route; classification remains unresolved."
            else:
                REGISTRY_ROUTE_LINKED.add(route_id)
                route_fields = {
                    "dispatch_status": "RESOLVED",
                    "dispatch_handler": route["route_handler"],
                    "dispatch_mechanism": route["route_mechanism"],
                    "dispatch_source": route["source_reference"],
                    "dispatch_transaction_boundary": route["transaction_boundary"],
                }
                authority, evidence_gate = route["authority"], route["evidence_gate"]
                transaction = route["transaction_boundary"]
                side_effect = "STATE_TRANSITION_ONLY; OTHER_SIDE_EFFECTS_UNCLASSIFIED"
                limitation = route["limitation"]
            inventory.append(dict(
                id=identity, source=f"{path}:{node.lineno}", classification="DYNAMIC_ACTION",
                **route_fields, authority=authority, evidence_gate=evidence_gate,
                transaction=transaction, side_effect=side_effect,
                invocation=route["public_operation"] if route else name,
                limitation=limitation,
            ))

if len({row["id"] for row in inventory}) != len(inventory):
    raise ValueError("duplicate inventory identity")
csv_file("OPERATIONAL_ENTRYPOINT_INVENTORY.csv", inventory)
counts = Counter(row["classification"] for row in inventory)
json_file("ENTRYPOINT_INVENTORY_VALIDATION.json", {
    "status": "PARTIAL", "runtime_files_scanned": len(files), "inventory_records": len(inventory),
    "counts": dict(counts),
    "dispatch_catalog_status": DISPATCH_SUMMARY["status"],
    "cli_dispatch_resolved": len(DISPATCH_INDEX),
    "cli_dispatch_unresolved": sorted(set(operations) - set(DISPATCH_INDEX)),
    "dynamic_registry_routes_available": len(REGISTRY_INDEX),
    "dynamic_registry_routes_linked": sorted(REGISTRY_ROUTE_LINKED),
    "dynamic_registry_routes_unresolved": sorted(REGISTRY_ROUTE_UNRESOLVED),
    "dispatch_catalog_limitation": DISPATCH_SUMMARY["limitation"],
    "limitation": "Candidates and aliases do not prove operational roles, entry-point completeness, handler authorization, evidence applicability or action coverage.",
})

old = baseline.read(BASE / "CONSUMER_ELIGIBILITY_MATRIX.csv")
rows = list(old)
for condition, test, observed in [
    ("CONFLICT_COMMITS_FIRST", "test_approval_conflict_commits_first", "Approval rejected; workflow, event and decision rows unchanged"),
    ("APPROVAL_COMMITS_FIRST", "test_approval_output_commits_first", "Saved approval replays; later execution rejects under conflict"),
    ("AUDIT_FAILURE_AND_DURABLE_RETRY", "test_audit_insert_failure_rolls_back_and_retry_survives_reopen",
     "Audit insert abort rolls back workflow and receipt; retry commits once and replays after database reopen"),
]:
    rows.append(dict.fromkeys(old[0], "") | {
        "consumer_id": "C28", "consumer_name": "Decision workflow",
        "row_id": f"C28/{condition}/DecisionWorkflow.apply/approve", "row_kind": "COMBINATION",
        "original_row_id": "C28/A", "prior_row_id": "C28/A", "condition": condition,
        "entry_point": "DecisionWorkflow.apply", "action": "approve", "result": "PASS",
        "code_reference": "runtime/rc3/independent/workflow.py:29",
        "test_file": "runtime/tests/test_02e_workflow_transactions.py", "test_identifier": test,
        "evidence_reference": "logs/focused.log", "expected_behavior": observed,
        "actual_behavior": observed, "audit_assertion": "Verified checkpoint and replay",
        "state_mutation_assertion": "Workflow and event persistence verified",
    })
if rows[:len(old)] != old:
    raise ValueError("prior matrix records altered")
for row in rows[len(old):]:
    if row["test_identifier"] not in Path(row["test_file"]).read_text():
        raise ValueError("missing direct test")
    log = (REPORT / row["evidence_reference"]).read_text()
    if not any(line.startswith(row["test_identifier"] + " ") and line.endswith(" ... ok")
               for line in log.splitlines()):
        raise ValueError("missing successful direct result")
counts = baseline.calculate(rows)
if baseline.calculate(old) != json.loads((BASE / "logs/matrix.json").read_text()):
    raise ValueError("historical baseline mismatch")
csv_file("APPLICABILITY_AND_EVIDENCE_MATRIX.csv", rows)
json_file("MATRIX_RECONCILIATION.json", {"before": baseline.calculate(old), "after": counts})
json_file("EVIDENCE_RECONCILIATION.json", {"matrix": counts, "inventory": dict(Counter(r["classification"] for r in inventory))})
markdown = ("# Applicability and evidence matrix\n\n"
            "02D rows preserved unchanged. Three distinct workflow approval transaction conditions were added. "
            "Existing untested combinations remain visible.\n\n"
            "```json\n" + json.dumps(counts, indent=2) + "\n```\n")
emit("APPLICABILITY_AND_EVIDENCE_MATRIX.md", markdown)
print(json.dumps({"matrix": counts, "inventory_records": len(inventory), "runtime_files": len(files)}, indent=2))
