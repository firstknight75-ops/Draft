"""Deterministic parity check between invoke() dispatch and brain.cli/v1."""
import ast
import json
from pathlib import Path


def dispatcher_operations(main_path):
    tree = ast.parse(Path(main_path).read_text(encoding="utf-8"))
    invoke = next(node for node in tree.body
                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and node.name == "invoke")
    operations = set()
    for node in ast.walk(invoke):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "operation":
            for operator, comparator in zip(node.ops, node.comparators):
                if isinstance(operator, ast.Eq) and isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                    operations.add(comparator.value)
        if isinstance(node, ast.Assign):
            mapping = node.value
            if (isinstance(mapping, ast.Call) and isinstance(mapping.func, ast.Attribute)
                    and mapping.func.attr == "get" and mapping.args
                    and isinstance(mapping.args[0], ast.Name) and mapping.args[0].id == "operation"):
                mapping = mapping.func.value
            if not isinstance(mapping, ast.Dict):
                continue
            targets = {target.id for target in node.targets if isinstance(target, ast.Name)}
            if targets.intersection({"operations", "handler"}):
                operations.update(key.value for key in mapping.keys
                                  if isinstance(key, ast.Constant) and isinstance(key.value, str))
    return operations


def check_contract(package_root):
    package_root = Path(package_root)
    main_path = package_root / "runtime" / "rc3" / "independent" / "__main__.py"
    schema_path = package_root / "contracts" / "brain.cli.v1.schema.json"
    runtime = dispatcher_operations(main_path)
    document = json.loads(schema_path.read_text(encoding="utf-8"))
    from jsonschema import Draft202012Validator
    Draft202012Validator.check_schema(document)
    declared = document["$defs"]["request"]["properties"]["operation"]["enum"]
    if len(declared) != len(set(declared)):
        raise AssertionError("duplicate operation in CLI contract")
    missing, extra = sorted(runtime - set(declared)), sorted(set(declared) - runtime)
    if missing or extra:
        raise AssertionError("CLI dispatcher/schema mismatch: missing=%r extra=%r" % (missing, extra))
    return {"operation_count": len(runtime), "operations": sorted(runtime)}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    result = check_contract(root)
    print("brain.cli/v1 contract parity: PASS (%d operations)" % result["operation_count"])
