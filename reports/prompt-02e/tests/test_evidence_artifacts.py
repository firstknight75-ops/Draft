"""Regression tests for generated 02E CSV evidence artifacts."""
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_artifacts import write_or_check_csv


class CsvEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.report_dir = Path(self.temp.name)
        self.rows = [
            {"id": "C01", "result": "PASS"},
            {"id": "C02", "result": "NOT_TESTED"},
        ]
        self.name = "evidence.csv"

    def tearDown(self):
        self.temp.cleanup()

    def test_generation_persists_csv(self):
        write_or_check_csv(self.report_dir, self.name, self.rows, check=False)
        path = self.report_dir / self.name
        self.assertTrue(path.is_file())
        self.assertEqual(
            path.read_text(encoding="utf-8"),
            "id,result\nC01,PASS\nC02,NOT_TESTED\n",
        )

    def test_check_accepts_exact_artifact(self):
        write_or_check_csv(self.report_dir, self.name, self.rows, check=False)
        write_or_check_csv(self.report_dir, self.name, self.rows, check=True)

    def test_check_rejects_each_required_missing_artifact(self):
        for name in (
            "APPLICABILITY_AND_EVIDENCE_MATRIX.csv",
            "OPERATIONAL_ENTRYPOINT_INVENTORY.csv",
        ):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "missing evidence"):
                    write_or_check_csv(self.report_dir, name, self.rows, check=True)

    def test_check_rejects_changed_row(self):
        write_or_check_csv(self.report_dir, self.name, self.rows, check=False)
        changed = [{"id": "C01", "result": "FAIL"}, self.rows[1]]
        with self.assertRaisesRegex(ValueError, "stale evidence"):
            write_or_check_csv(self.report_dir, self.name, changed, check=True)

    def test_empty_rows_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "without rows"):
            write_or_check_csv(self.report_dir, self.name, [], check=False)


if __name__ == "__main__":
    unittest.main()
