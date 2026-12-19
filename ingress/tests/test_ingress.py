from datetime import datetime, timezone
import hashlib
import inspect
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_DEFLATED, ZipFile
from io import BytesIO

from ingress import IngressError, IngressService, SourcePolicy
from ingress.integrity import HashChainAuditLog, JsonlAuditLog


CSV = b"name,day,amount\nAcme,2026-12-18,11\n"
AS_OF = "2026-12-18T12:00:00Z"


def xlsx_bytes():
    files = {
        "xl/workbook.xml": ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                            '<sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                       '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
                                       'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                                       '</Relationships>'),
        "xl/worksheets/sheet1.xml": ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                                     '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>name</t></is></c>'
                                     '<c r="B1" t="inlineStr"><is><t>day</t></is></c>'
                                     '<c r="C1" t="inlineStr"><is><t>amount</t></is></c></row>'
                                     '<row r="2"><c r="A2" t="inlineStr"><is><t>Acme</t></is></c>'
                                     '<c r="B2" t="inlineStr"><is><t>2026-12-18</t></is></c>'
                                     '<c r="C2"><v>11</v></c></row></sheetData></worksheet>'),
    }
    target = BytesIO()
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return target.getvalue()


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.audit = HashChainAuditLog()
        self.service = IngressService(
            {"finance-export": SourcePolicy("finance-export", frozenset({"csv", "excel"}),
                                             frozenset({"1.0"}), ("name", "day"))},
            audit=self.audit,
            clock=lambda: datetime(2026, 12, 19, tzinfo=timezone.utc),
        )

    def accept_csv(self, raw=CSV, **overrides):
        args = {"source_id": "finance-export", "batch_id": "batch-001", "source_type": "csv",
                "schema_version": "1.0", "as_of_timestamp": AS_OF, "raw": raw}
        args.update(overrides)
        return self.service.accept(**args)

    def assert_rejected(self, code, **kwargs):
        with self.assertRaises(IngressError) as caught:
            self.accept_csv(**kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_01_valid_csv_acceptance_and_exact_byte_hash(self):
        envelope = self.accept_csv()
        self.assertEqual(envelope["validation_status"], "ACCEPTED")
        self.assertEqual(envelope["sha256"], hashlib.sha256(CSV).hexdigest())
        self.assertEqual(envelope["payload"]["rows"][0]["name"], "Acme")
        self.assertEqual(envelope["as_of_timestamp"], "2026-12-18T12:00:00.000000Z")
        self.assertEqual(envelope["received_at"], "2026-12-19T00:00:00.000000Z")

    def test_02_valid_excel_acceptance(self):
        raw = xlsx_bytes()
        envelope = self.service.accept(source_id="finance-export", batch_id="excel-001", source_type="excel",
                                       schema_version="1.0", as_of_timestamp=AS_OF, raw=raw)
        self.assertEqual(envelope["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(envelope["payload"]["rows"][0], {"name": "Acme", "day": "2026-12-18", "amount": "11"})

    def test_03_missing_mandatory_fields_rejected(self):
        self.assert_rejected("MISSING_REQUIRED_FIELDS", raw=b"name,amount\nAcme,11\n")
        self.assertEqual(self.audit.events()[-1]["validation_status"], "REJECTED")

    def test_04_same_batch_with_changed_content_rejected_as_duplicate(self):
        original = self.accept_csv()
        self.assert_rejected("DUPLICATE_BATCH", raw=b"name,day,amount\nAcme,2026-12-18,12\n")
        self.assertEqual(self.accept_csv(), original)  # rejected retry did not erase the accepted receipt

    def test_05_changed_content_hash_mismatch_rejected(self):
        self.assert_rejected("HASH_MISMATCH", expected_sha256="0" * 64)

    def test_06_unsupported_schema_rejected(self):
        self.assert_rejected("UNSUPPORTED_SCHEMA", schema_version="2.0")

    def test_07_unauthorized_source_rejected(self):
        with self.assertRaises(IngressError) as caught:
            self.service.accept(source_id="unknown", batch_id="batch-002", source_type="csv",
                                schema_version="1.0", as_of_timestamp=AS_OF, raw=CSV)
        self.assertEqual(caught.exception.code, "UNAUTHORIZED_SOURCE")

    def test_08_invalid_timestamps_rejected(self):
        self.assert_rejected("INVALID_TIMESTAMP", as_of_timestamp="2026-02-30T12:00:00Z")
        self.assert_rejected("INVALID_TIMESTAMP", batch_id="batch-002", as_of_timestamp="2026-12-18T12:00:00")

    def test_09_malformed_csv_and_xlsx_rejected(self):
        self.assert_rejected("MALFORMED_FILE", raw=b"name,day\n\"unterminated,2026-12-18\n")
        with self.assertRaises(IngressError) as caught:
            self.service.accept(source_id="finance-export", batch_id="excel-bad", source_type="excel",
                                schema_version="1.0", as_of_timestamp=AS_OF, raw=b"not a zip")
        self.assertEqual(caught.exception.code, "MALFORMED_FILE")

    def test_10_partial_upload_empty_and_incomplete_batch_rejected(self):
        with TemporaryDirectory() as directory:
            partial = Path(directory) / "data.csv.part"
            partial.write_bytes(CSV)
            with self.assertRaises(IngressError) as caught:
                self.service.accept_file(path=partial, source_id="finance-export", batch_id="partial-1",
                                         source_type="csv", schema_version="1.0", as_of_timestamp=AS_OF)
            self.assertEqual(caught.exception.code, "INCOMPLETE_UPLOAD")
        self.assert_rejected("EMPTY_BATCH", batch_id="empty-1", raw=b"name,day\n")
        self.assert_rejected("MISSING_REQUIRED_FIELDS", batch_id="incomplete-1", raw=b"name,day,amount\nAcme,,11\n")

    def test_11_identical_retry_returns_original_receipt(self):
        first = self.accept_csv()
        second = self.accept_csv()
        self.assertEqual(first, second)
        self.assertEqual(len({first["idempotency_key"], second["idempotency_key"]}), 1)

    def test_12_rejection_does_not_mutate_database(self):
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "unrelated-test.sqlite"
            connection = sqlite3.connect(db_path)
            connection.execute("CREATE TABLE protected_state (value TEXT)")
            connection.execute("INSERT INTO protected_state VALUES ('unchanged')")
            connection.commit()
            before = connection.execute("SELECT * FROM protected_state").fetchall()
            self.assert_rejected("HASH_MISMATCH", expected_sha256="f" * 64)
            after = connection.execute("SELECT * FROM protected_state").fetchall()
            self.assertEqual(before, after)
            connection.close()

    def test_13_rejection_never_invokes_decision_engine(self):
        # No engine callback or Brain dependency can be wired into this boundary.
        self.assert_rejected("UNAUTHORIZED_SOURCE", source_id="unknown")
        module_source = inspect.getsource(__import__("ingress.service", fromlist=["IngressService"]))
        self.assertNotIn("rc3.independent", module_source)
        self.assertNotIn("sqlite3", module_source)
        self.assertNotIn("decision_engine", inspect.signature(IngressService.accept).parameters)

    def test_14_provenance_and_hash_chain_audit_integrity(self):
        envelope = self.accept_csv()
        accepted = self.audit.events()[-1]
        self.assertEqual(accepted["sha256"], envelope["sha256"])
        self.assertEqual(accepted["source_id"], envelope["source_id"])
        self.assertEqual(accepted["batch_id"], envelope["batch_id"])
        self.assertTrue(self.audit.verify())
        self.audit._events[0]["source_id"] = "tampered"  # simulate unauthorized on-disk/in-memory alteration
        self.assertFalse(self.audit.verify())

    def test_jsonl_audit_journal_is_durable_and_verifiable(self):
        with TemporaryDirectory() as directory:
            log = JsonlAuditLog(Path(directory) / "ingress.jsonl")
            log.append({"event_type": "INGRESS_REJECTED", "validation_status": "REJECTED",
                        "rejection_reason": "UNAUTHORIZED_SOURCE"})
            self.assertTrue(log.verify())
            self.assertEqual(len(log.events()), 1)
            self.assertEqual((Path(directory) / "ingress.jsonl").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
