"""Build a bounded, source-derived route catalog for declared CLI and action registries.

This is a dispatch map, not proof that every public Python method is an external
entry point or that each handler's authorization/evidence/transaction semantics
have been accepted.
"""
import argparse
import ast
import csv
import json
from pathlib import Path

REPORT = Path(__file__).resolve().parent
REPO = REPORT.parents[1]
PACKAGE = REPO / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
COLUMNS = (
    "route_id", "route_family", "public_operation", "action", "state",
    "target_state", "required_role", "route_handler", "route_mechanism",
    "source_reference", "transaction_boundary", "evidence_gate", "authority",
    "limitation",
)


def _read_tree(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _function(tree, name):
    return next((node for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name), None)


def _class(tree, name):
    return next((node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name), None)


def _method(cls, name):
    if cls is None:
        return None
    return next((node for node in cls.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name), None)


def _literal_dict(node):
    if not isinstance(node, ast.Dict):
        raise ValueError("expected literal dictionary")
    result = {}
    for key, value in zip(node.keys, node.values):
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
            raise ValueError("registry keys must be literal strings")
        result[key.value] = value
    return result


def _assignment(function, name):
    if function is None:
        return None
    for node in function.body:
        targets = node.targets if isinstance(node, ast.Assign) else (
            [node.target] if isinstance(node, ast.AnnAssign) else [])
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return node.value
    return None


def _operation_enum(schema):
    return schema["$defs"]["request"]["properties"]["operation"]["enum"]


def build_catalog(package=PACKAGE, schema_override=None):
    package = Path(package)
    schema_path = package / "contracts/brain.cli.v1.schema.json"
    schema = schema_override if schema_override is not None else json.loads(schema_path.read_text(encoding="utf-8"))
    operations = _operation_enum(schema)
    if len(operations) != len(set(operations)):
        raise ValueError("duplicate CLI operation in request schema")

    main_path = package / "runtime/rc3/independent/__main__.py"
    main_tree = _read_tree(main_path)
    invoke = _function(main_tree, "invoke")
    if invoke is None:
        raise ValueError("CLI invoke function missing")
    routes = {}
    unresolved = []

    # The exact handler dictionary used by: if operation in operations.
    operation_map = _assignment(invoke, "operations")
    if operation_map is not None:
        for key, value in _literal_dict(operation_map).items():
            key_node = next(k for k in operation_map.keys if isinstance(k, ast.Constant) and k.value == key)
            routes[key] = {
                "handler": ast.unparse(value), "mechanism": "operations-dictionary",
                "line": key_node.lineno,
            }

    # Exact prefix dispatch maps (evidence_* and detection_*).
    for node in ast.walk(invoke):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Call):
            continue
        call = node.test
        if not (isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "operation" and call.func.attr == "startswith"
                and call.args and isinstance(call.args[0], ast.Constant)):
            continue
        prefix = call.args[0].value
        mapping = None
        for child in ast.walk(node):
            if (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                    and child.func.attr == "get" and isinstance(child.func.value, ast.Dict)):
                mapping = child.func.value
                break
        if mapping is None:
            continue
        for key, value in _literal_dict(mapping).items():
            key_node = next(k for k in mapping.keys if isinstance(k, ast.Constant) and k.value == key)
            routes[key] = {
                "handler": ast.unparse(value), "mechanism": f"prefix-map:{prefix}",
                "line": key_node.lineno,
            }

    # Exact direct operation branches.
    for node in ast.walk(invoke):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        test = node.test
        if not (isinstance(test.left, ast.Name) and test.left.id == "operation"
                and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                and len(test.comparators) == 1 and isinstance(test.comparators[0], ast.Constant)
                and isinstance(test.comparators[0].value, str)):
            continue
        operation = test.comparators[0].value
        returns = [child for child in ast.walk(ast.Module(body=node.body, type_ignores=[]))
                   if isinstance(child, ast.Return) and child.value is not None]
        handler = " OR ".join(ast.unparse(child.value) for child in returns) or "NO_RETURN_FOUND"
        routes[operation] = {
            "handler": handler, "mechanism": "direct-operation-branch", "line": node.lineno,
        }

    cli_rows = []
    for operation in operations:
        route = routes.get(operation)
        if route is None:
            unresolved.append(f"cli:{operation}")
            continue
        cli_rows.append({
            "route_id": f"cli:{operation}", "route_family": "CLI",
            "public_operation": operation, "action": "", "state": "", "target_state": "",
            "required_role": "HANDLER_DEFINED_OR_NOT_CLASSIFIED",
            "route_handler": route["handler"], "route_mechanism": route["mechanism"],
            "source_reference": f"runtime/rc3/independent/__main__.py:{route['line']}",
            "transaction_boundary": "NOT_CLASSIFIED_AT_HANDLER_LEVEL",
            "evidence_gate": "NOT_CLASSIFIED", "authority": "NOT_CLASSIFIED",
            "limitation": "Dispatch route proven from CLI schema and invoke AST; handler semantics require separate review.",
        })

    # Management action registry is externally reachable through the durable GovernanceQueue.
    management_path = package / "runtime/rc3/independent/management.py"
    management_tree = _read_tree(management_path)
    management_cls = _class(management_tree, "Management")
    management_apply = _method(management_cls, "apply")
    steps_node = next((n for n in management_tree.body if isinstance(n, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == "STEPS" for t in n.targets)), None)
    queue_path = package / "runtime/rc3/independent/governance_queue.py"
    queue_tree = _read_tree(queue_path)
    queue_cls = _class(queue_tree, "GovernanceQueue")
    queue_submit = _method(queue_cls, "_submit")
    queue_enqueue = _method(queue_cls, "enqueue")
    queue_step = _method(queue_cls, "step")
    queue_process = _method(queue_cls, "_process")
    queue_chain_ok = all((queue_submit, queue_enqueue, queue_step, queue_process, management_apply))
    if queue_chain_ok:
        queue_chain_ok = (
            "STEPS[event['action']][2]" in ast.unparse(queue_submit)
            and "self._submit(actor, event)" in ast.unparse(queue_enqueue)
            and "self.brain.db.transaction()" in ast.unparse(queue_enqueue)
            and "self._process(conn, row, attempts)" in ast.unparse(queue_step)
            and "self.brain.db.transaction()" in ast.unparse(queue_step)
            and "Management(self.brain).apply" in ast.unparse(queue_process)
            and "getattr(self, action)" in ast.unparse(management_apply)
            and "self.brain.require(actor, role)" in ast.unparse(management_apply)
        )
    if steps_node is None:
        unresolved.append("registry:management.STEPS")
    elif not queue_chain_ok:
        unresolved.append("registry:management.STEPS:queue-to-handler-chain-unproven")
    else:
        for action, value in _literal_dict(steps_node.value).items():
            try:
                current, target, role = ast.literal_eval(value)
            except (ValueError, TypeError):
                unresolved.append(f"management:{action}:invalid-transition")
                continue
            handler = _method(management_cls, action)
            if handler is None:
                unresolved.append(f"management:{action}:handler-missing")
                continue
            key_node = next(k for k in steps_node.value.keys if isinstance(k, ast.Constant) and k.value == action)
            cli_rows.append({
                "route_id": f"management:{action}", "route_family": "DYNAMIC_ACTION",
                "public_operation": "management_enqueue + management_step", "action": action,
                "state": current or "NEW", "target_state": target, "required_role": role,
                "route_handler": f"GovernanceQueue.enqueue -> governance_events -> GovernanceQueue.step -> "
                                 f"_process -> Management.apply -> Management.{action}",
                "route_mechanism": "queue + STEPS-registry + getattr",
                "source_reference": f"runtime/rc3/independent/management.py:{key_node.lineno};"
                                    f"{management_apply.lineno};{handler.lineno};"
                                    f"runtime/rc3/independent/governance_queue.py:{queue_enqueue.lineno};"
                                    f"{queue_step.lineno};{queue_process.lineno}",
                "transaction_boundary": "GovernanceQueue.step opens outer DB transaction; _process uses SAVEPOINT management_work",
                "evidence_gate": "ACTION_SPECIFIC_REVIEW_REQUIRED", "authority": role,
                "limitation": "CLI-to-queue-to-handler route proven; action-specific evidence and side-effect tests remain separate.",
            })

    # Decision workflow transitions plus its two explicit non-registry actions.
    workflow_path = package / "runtime/rc3/independent/workflow.py"
    workflow_tree = _read_tree(workflow_path)
    workflow_cls = _class(workflow_tree, "DecisionWorkflow")
    apply_event = _method(workflow_cls, "apply_event")
    advance = _method(workflow_cls, "_advance")
    transitions_node = next((n for n in workflow_tree.body if isinstance(n, ast.Assign)
                             and any(isinstance(t, ast.Name) and t.id == "TRANSITIONS" for t in n.targets)), None)
    workflow_actions = {}
    workflow_action_lines = {}
    if transitions_node is None:
        unresolved.append("registry:workflow.TRANSITIONS")
    elif (apply_event is None or advance is None or "TRANSITIONS[action][2]" not in ast.unparse(apply_event)
          or "self.brain.require(actor" not in ast.unparse(apply_event)
          or "self.brain.db.transaction()" not in ast.unparse(_method(workflow_cls, "apply") or ast.Module(body=[], type_ignores=[]))):
        unresolved.append("registry:workflow.TRANSITIONS:dispatch-role-or-transaction-guard-unproven")
    else:
        for action, value in _literal_dict(transitions_node.value).items():
            key_node = next(k for k in transitions_node.value.keys if isinstance(k, ast.Constant) and k.value == action)
            workflow_action_lines[action] = key_node.lineno
            try:
                workflow_actions[action] = ast.literal_eval(value)
            except (ValueError, TypeError):
                unresolved.append(f"workflow:{action}:invalid-transition")
    workflow_actions.update({"draft": (None, "DRAFT", "operator"), "supersede": (None, "SUPERSEDED", "reviewer")})
    for action in ("draft", "supersede"):
        action_nodes = [n for n in ast.walk(apply_event or ast.Module(body=[], type_ignores=[]))
                        if isinstance(n, ast.Constant) and n.value == action]
        if action_nodes:
            workflow_action_lines[action] = action_nodes[0].lineno
    for action, transition in workflow_actions.items():
        if apply_event is None or advance is None:
            unresolved.append(f"workflow:{action}:handler-missing")
            continue
        current, target, role = transition
        action_line = workflow_action_lines.get(action)
        if action_line is None:
            unresolved.append(f"workflow:{action}:action-guard-unproven")
            continue
        cli_rows.append({
            "route_id": f"workflow:{action}", "route_family": "DYNAMIC_ACTION",
            "public_operation": "workflow_event", "action": action,
            "state": current or ("ABSENT" if action == "draft" else "RECOMMENDED_OR_APPROVED"),
            "target_state": target, "required_role": role,
            "route_handler": f"DecisionWorkflow.apply -> apply_event -> _advance:{action}",
            "route_mechanism": "TRANSITIONS-registry + explicit draft/supersede",
            "source_reference": f"runtime/rc3/independent/workflow.py:{action_line};"
                                f"{apply_event.lineno};{advance.lineno}",
            "transaction_boundary": "DecisionWorkflow.apply opens one DB transaction",
            "evidence_gate": "ACTION_SPECIFIC_REVIEW_REQUIRED", "authority": role,
            "limitation": "Dispatch and transaction wrapper proven; transition-specific evidence and side effects require review.",
        })

    # Reconciliation has a state/action nested transition registry.
    reconciliation_path = package / "runtime/rc3/independent/reconciliation.py"
    reconciliation_tree = _read_tree(reconciliation_path)
    reconciliation_cls = _class(reconciliation_tree, "Reconciliation")
    transition_method = _method(reconciliation_cls, "transition")
    recon_node = next((n for n in reconciliation_tree.body if isinstance(n, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == "TRANSITIONS" for t in n.targets)), None)
    if recon_node is None:
        unresolved.append("registry:reconciliation.TRANSITIONS")
    elif (transition_method is None or
          not all(token in ast.unparse(transition_method) for token in ("reviewer", "auditor", "action == 'review'")) or
          "self.brain.db.transaction()" not in ast.unparse(transition_method)):
        unresolved.append("registry:reconciliation.TRANSITIONS:role-or-transaction-guard-unproven")
    else:
        for state, value in _literal_dict(recon_node.value).items():
            state_node = next(k for k in recon_node.value.keys if isinstance(k, ast.Constant) and k.value == state)
            for action, target_node in _literal_dict(value).items():
                action_node = next(k for k in value.keys if isinstance(k, ast.Constant) and k.value == action)
                target = ast.literal_eval(target_node)
                if transition_method is None:
                    unresolved.append(f"reconciliation:{state}/{action}:handler-missing")
                    continue
                role = "reviewer" if action == "review" else "auditor"
                cli_rows.append({
                    "route_id": f"reconciliation:{state}/{action}", "route_family": "DYNAMIC_ACTION",
                    "public_operation": "evidence_conflict_transition", "action": action,
                    "state": state, "target_state": target, "required_role": role,
                    "route_handler": f"Reconciliation.transition -> TRANSITIONS[{state!r}][{action!r}]",
                    "route_mechanism": "state/action TRANSITIONS registry",
                    "source_reference": f"runtime/rc3/independent/reconciliation.py:{state_node.lineno};"
                                        f"{action_node.lineno};{transition_method.lineno}",
                    "transaction_boundary": "Reconciliation.transition opens one DB transaction",
                    "evidence_gate": "ACTION_SPECIFIC_REVIEW_REQUIRED", "authority": role,
                    "limitation": "Dispatch and transaction wrapper proven; adjudication rules require separate review.",
                })

    missing = sorted(set(operations) - set(routes))
    unresolved.extend(f"cli:{operation}" for operation in missing if f"cli:{operation}" not in unresolved)
    rows = sorted(cli_rows, key=lambda row: (row["route_family"], row["route_id"]))
    ids = [row["route_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate route catalog identity")
    counts = {}
    for row in rows:
        counts[row["route_family"]] = counts.get(row["route_family"], 0) + 1
    summary = {
        "status": "BOUNDED_ROUTE_MAP_COMPLETE" if not unresolved and len(cli_rows) == len(operations) + len(workflow_actions) +
                  (len(_literal_dict(steps_node.value)) if steps_node else 0) +
                  (sum(len(_literal_dict(v)) for v in _literal_dict(recon_node.value).values()) if recon_node else 0)
                  else "PARTIAL",
        "cli_schema_operations": len(operations),
        "cli_operations_resolved": len([row for row in rows if row["route_family"] == "CLI"]),
        "dynamic_action_routes": len([row for row in rows if row["route_family"] == "DYNAMIC_ACTION"]),
        "internal_registry_routes": len([row for row in rows if row["route_family"] == "INTERNAL_ACTION_REGISTRY"]),
        "registry_action_routes": len([row for row in rows if row["route_family"] in {"DYNAMIC_ACTION", "INTERNAL_ACTION_REGISTRY"}]),
        "route_counts": counts,
        "unresolved": sorted(set(unresolved)),
        "scope": "Declared CLI operations and three literal action registries only.",
        "limitation": "This catalog proves declared dispatch routes, not all public Python entry points, complete authorization/evidence semantics, or runtime reachability.",
    }
    return rows, summary


def write_or_check(rows, summary, check=False):
    csv_path = REPORT / "OPERATIONAL_ROUTE_CATALOG.csv"
    json_path = REPORT / "ROUTE_CATALOG_VALIDATION.json"
    from io import StringIO
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    outputs = {
        csv_path: stream.getvalue(),
        json_path: json.dumps(summary, indent=2) + "\n",
    }
    for path, content in outputs.items():
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise ValueError(f"missing or stale route catalog artifact: {path.name}")
        else:
            path.write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows, summary = build_catalog()
    write_or_check(rows, summary, check=args.check)
    print(json.dumps(summary, indent=2))
    if summary["status"] != "BOUNDED_ROUTE_MAP_COMPLETE":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
