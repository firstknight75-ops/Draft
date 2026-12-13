"""Tests for source-derived bounded operational route coverage."""
import importlib.util
from pathlib import Path
import unittest

MODULE_PATH = Path(__file__).resolve().parents[1] / "route_inventory.py"
SPEC = importlib.util.spec_from_file_location("route_inventory", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

REPO = Path(__file__).resolve().parents[3]
PACKAGE = REPO / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"


class OperationalRouteInventoryTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.summary = MODULE.build_catalog(PACKAGE)

    def test_every_cli_schema_operation_has_one_resolved_dispatch_route(self):
        cli = [row for row in self.rows if row["route_family"] == "CLI"]
        self.assertEqual(self.summary["cli_schema_operations"], 55)
        self.assertEqual(len(cli), 55)
        self.assertEqual(len({row["public_operation"] for row in cli}), 55)
        self.assertEqual(self.summary["unresolved"], [])

    def test_all_three_action_registries_resolve_to_existing_handlers(self):
        dynamic = [row for row in self.rows if row["route_family"] == "DYNAMIC_ACTION"]
        internal = [row for row in self.rows if row["route_family"] == "INTERNAL_ACTION_REGISTRY"]
        self.assertEqual(len(dynamic), 30)
        self.assertEqual(len(internal), 0)
        self.assertEqual(self.summary["registry_action_routes"], 30)
        self.assertTrue(all(row["route_handler"] and row["source_reference"] for row in dynamic))
        self.assertTrue(all(row["required_role"] for row in dynamic))
        self.assertTrue(any(row["route_id"] == "management:publish_learning" for row in dynamic))
        self.assertTrue(any(row["route_id"] == "workflow:supersede" for row in dynamic))
        self.assertTrue(any(row["route_id"] == "reconciliation:UNDER_REVIEW/supersede" for row in dynamic))
        management = next(row for row in dynamic if row["route_id"] == "management:approve")
        self.assertEqual(management["public_operation"], "management_enqueue + management_step")
        self.assertIn("GovernanceQueue", management["route_handler"])
        self.assertIn("queue-to-handler", management["limitation"])

    def test_transaction_claims_are_limited_to_proven_wrappers(self):
        dynamic = [row for row in self.rows if row["route_family"] == "DYNAMIC_ACTION"]
        workflow = next(row for row in dynamic if row["route_id"] == "workflow:approve")
        management = next(row for row in self.rows if row["route_id"] == "management:approve")
        self.assertIn("opens one DB transaction", workflow["transaction_boundary"])
        self.assertIn("outer DB transaction", management["transaction_boundary"])
        self.assertIn("SAVEPOINT management_work", management["transaction_boundary"])

    def test_unmapped_new_cli_operation_is_reported_not_silently_accepted(self):
        import json
        schema = json.loads((PACKAGE / "contracts/brain.cli.v1.schema.json").read_text())
        schema["$defs"]["request"]["properties"]["operation"]["enum"].append("unmapped_test_operation")
        rows, summary = MODULE.build_catalog(PACKAGE, schema_override=schema)
        self.assertIn("cli:unmapped_test_operation", summary["unresolved"])
        self.assertEqual(summary["status"], "PARTIAL")

    def test_catalog_artifacts_are_deterministic(self):
        first = MODULE.build_catalog(PACKAGE)
        second = MODULE.build_catalog(PACKAGE)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
