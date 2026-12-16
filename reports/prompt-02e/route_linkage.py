"""Cross-reference 02E entry-point candidates with the bounded 02G dispatch catalog."""
import importlib.util
from pathlib import Path


def build_dispatch_index(repository_root, package_root):
    repository_root = Path(repository_root)
    package_root = Path(package_root)
    source = repository_root / "reports/prompt-02g/route_inventory.py"
    spec = importlib.util.spec_from_file_location("prompt02g_route_inventory", source)
    if spec is None or spec.loader is None:
        raise ImportError("02G route inventory module is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows, summary = module.build_catalog(package_root)
    index = _index_cli_routes(rows)
    return index, summary


def _index_cli_routes(rows):
    index = {}
    for row in rows:
        if row["route_family"] != "CLI" or not row["public_operation"]:
            continue
        operation = row["public_operation"]
        if operation in index:
            raise ValueError(f"duplicate CLI dispatch route: {operation}")
        index[operation] = row
    return index


def cli_route_fields(operation, dispatch_index):
    route = dispatch_index.get(operation)
    if route is None:
        return {
            "dispatch_status": "UNRESOLVED",
            "dispatch_handler": "",
            "dispatch_mechanism": "",
            "dispatch_source": "",
            "dispatch_transaction_boundary": "NOT_CLASSIFIED",
        }
    return {
        "dispatch_status": "RESOLVED",
        "dispatch_handler": route["route_handler"],
        "dispatch_mechanism": route["route_mechanism"],
        "dispatch_source": route["source_reference"],
        "dispatch_transaction_boundary": route["transaction_boundary"],
    }
