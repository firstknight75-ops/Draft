"""Contract tests for explicit UTC decision-value periods. Not executed during build phase."""
import unittest

from rc3.independent.value_time import (
    VALUE_BASIS, require_row_value_contract, value_time_contract,
)


class ValueTimeContractTests(unittest.TestCase):
    def setUp(self):
        self.contract = value_time_contract(
            "2026-12-01T00:00:00Z",
            "2027-01-01T00:00:00Z",
            "2026-12-15T12:00:00+00:00",
            "IQD",
            VALUE_BASIS,
        )

    def test_normalizes_explicit_utc_period(self):
        self.assertEqual(self.contract["period_start"], "2026-12-01T00:00:00Z")
        self.assertEqual(self.contract["period_end"], "2027-01-01T00:00:00Z")
        self.assertEqual(self.contract["effective_at"], "2026-12-15T12:00:00Z")
        self.assertEqual(self.contract["value_unit"], "IQD")

    def test_rejects_partial_period(self):
        with self.assertRaises(ValueError):
            value_time_contract(
                "2026-12-01T00:00:00Z", None, "2026-12-15T12:00:00Z",
                "IQD", VALUE_BASIS,
            )

    def test_rejects_effective_instant_outside_half_open_period(self):
        with self.assertRaises(ValueError):
            value_time_contract(
                "2026-12-01T00:00:00Z", "2027-01-01T00:00:00Z",
                "2027-01-01T00:00:00Z", "IQD", VALUE_BASIS,
            )

    def test_rejects_naive_datetime(self):
        with self.assertRaises(ValueError):
            value_time_contract(
                "2026-12-01T00:00:00", "2027-01-01T00:00:00Z",
                "2026-12-15T12:00:00Z", "IQD", VALUE_BASIS,
            )

    def test_requires_each_decision_to_match_value_semantics(self):
        row = {"value_unit": "IQD", "value_basis": VALUE_BASIS, "value_period": "month"}
        require_row_value_contract(row, self.contract, "month")
        row["value_unit"] = "USD"
        with self.assertRaises(ValueError):
            require_row_value_contract(row, self.contract, "month")

    def test_legacy_call_remains_supported(self):
        self.assertIsNone(value_time_contract(None, None, None, "IQD", VALUE_BASIS))


if __name__ == "__main__":
    unittest.main()
