"""02E must reference exact 02G CLI routes without overstating handler semantics."""
import json
import sys
import unittest
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1]
REPO = REPORT.parents[1]
PACKAGE = REPO / "SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD"
sys.path.insert(0, str(REPORT))

from route_linkage import build_dispatch_index, build_route_indexes, cli_route_fields


class RouteLinkageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index, cls.summary = build_dispatch_index(REPO, PACKAGE)
        _, cls.registry_index, cls.route_summary = build_route_indexes(REPO, PACKAGE)
        schema = json.loads((PACKAGE / "contracts/brain.cli.v1.schema.json").read_text())
        cls.operations = schema["$defs"]["request"]["properties"]["operation"]["enum"]

    def test_every_cli_contract_operation_has_an_exact_dispatch_route(self):
        self.assertEqual(set(self.operations), set(self.index))
        self.assertEqual(self.summary["unresolved"], [])

    def test_resolved_route_preserves_handler_and_source(self):
        operation = self.operations[0]
        fields = cli_route_fields(operation, self.index)
        self.assertEqual(fields["dispatch_status"], "RESOLVED")
        self.assertTrue(fields["dispatch_handler"])
        self.assertTrue(fields["dispatch_source"])
        self.assertEqual(
            fields["dispatch_transaction_boundary"],
            "NOT_CLASSIFIED_AT_HANDLER_LEVEL",
        )

    def test_unknown_operation_is_explicitly_unresolved(self):
        fields = cli_route_fields("unmapped_operation", self.index)
        self.assertEqual(fields["dispatch_status"], "UNRESOLVED")
        self.assertEqual(fields["dispatch_handler"], "")
        self.assertEqual(fields["dispatch_transaction_boundary"], "NOT_CLASSIFIED")

    def test_dynamic_registry_routes_are_indexed_without_semantic_overclaim(self):
        self.assertTrue(self.registry_index)
        for route_id, route in self.registry_index.items():
            self.assertTrue(route_id)
            self.assertTrue(route["route_handler"])
            self.assertTrue(route["source_reference"])
            self.assertTrue(route["required_role"])
            self.assertTrue(route["evidence_gate"])
            self.assertTrue(route["transaction_boundary"])
            self.assertIn(route["route_family"], {"DYNAMIC_ACTION"})

    def test_all_three_dynamic_registry_families_are_present(self):
        families = {route_id.split(":", 1)[0] for route_id in self.registry_index}
        self.assertTrue({"management", "workflow", "reconciliation"}.issubset(families))

    def test_duplicate_dynamic_action_routes_fail_closed(self):
        row = {"route_family": "DYNAMIC_ACTION", "route_id": "same_route"}
        with self.assertRaisesRegex(ValueError, "duplicate dynamic action route"):
            from route_linkage import _index_registry_routes
            _index_registry_routes([row, dict(row)])

    def test_duplicate_cli_dispatch_routes_fail_closed(self):
        row = {
            "route_family": "CLI",
            "public_operation": "same_operation",
            "route_handler": "handler",
        }
        with self.assertRaisesRegex(ValueError, "duplicate CLI dispatch route"):
            from route_linkage import _index_cli_routes
            _index_cli_routes([row, dict(row)])


if __name__ == "__main__":
    unittest.main()
