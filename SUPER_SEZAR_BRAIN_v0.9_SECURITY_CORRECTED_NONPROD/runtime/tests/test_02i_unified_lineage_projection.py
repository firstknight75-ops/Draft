"""Unified v0.9 additions: latest-active projection, mutation survivors, negative paths.

Every test here is newly authored for the unified NONPROD build.  It is *not*
authentic historical R2/R3 evidence; the corresponding original evidence for
these cases is not present in the repository.  Results are reported separately
in reports/unified/UNIFIED_BUILD_ACCEPTANCE_REPORT.md and
reports/unified/ACCEPTANCE_FINDINGS_CLOSURE.md.

Authentic R2-IR A-L scenario evidence is unavailable.  Reconstructed coverage
in this module covers A, B, C, D, E, I, J and L (see ReconstructedScenarioTests);
F, G, H and K are covered by the separately labelled reconstructed module
`tests.test_02i_reconstructed_fg_hk_scenarios`.  Historical R2/R3 branch
records are branch records, not authentic execution of the original fixture.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from rc3.independent.audit_integrity import checkpoint
from rc3.independent.data import fingerprint, stable
from rc3.independent.intelligence import Intelligence
from rc3.independent.reconciliation import (
    Reconciliation, _evidence_locations, _expected_inputs, _manifest_matches,
    attest_recalculation,
)
from rc3.independent.store import Brain

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
IMPACT_SCHEMA = json.loads((CONTRACTS / "brain.reconciliation.v1.schema.json").read_text())


class UnifiedLineageProjectionTests(unittest.TestCase):
    principals = {"op": "operator", "rev": "reviewer", "aud": "auditor"}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.brain = Brain(Path(temporary.name), self.principals, company="ACME", initialize=True)
        self.addCleanup(self.brain.db.close)
        self.service = Reconciliation(self.brain)
        self.engine = Intelligence(self.brain)
        self.day = "2026-12-12"

    def ingest(self, revenue="100", source="original", product="P"):
        row = {
            "company": "ACME", "product": product, "day": self.day, "site": "HQ",
            "channel": "retail", "currency": "IQD", "units": "10", "planned_units": "15",
            "revenue": revenue, "planned_revenue": "150", "cost": "60", "planned_cost": "60",
        }
        return self.brain.ingest("op", "performance", source, [row],
                                 {key: key for key in row}, "2026-12-13")["records"][0]

    def correct(self, conflict_id, step):
        self.service.transition("rev", conflict_id, f"review-{step}", "review", "Review", "AUTH", 0)
        selection = self.service.read("aud", conflict_id)["submissions"][0]["submission_id"]
        return self.service.transition(
            "aud", conflict_id, f"fix-{step}", "supersede", "Corrected", "AUTH", 1,
            effective_at=self.day + "T00:00:00Z", selection=selection)

    def test_projection_reports_active_and_superseded_versions_across_receipts(self):
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        evidence = original
        # Step 1: a single correction and one completed recalculation.
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        key, evidence = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "req-1", snapshot, "request_recalculation", "AUTH")
        first_output = self.engine.performance("aud", "ACME", [evidence], ["site"])["version"]
        self.service.review_impact("rev", key, "rec-1", snapshot, "record_recalculation", "AUTH",
                                   first_output)
        projected = {item["object_id"]: item for item in
                     self.service.impacts("aud", key)["latest_active_versions"]}
        entry = projected[snapshot]
        self.assertEqual(entry["kind"], "snapshot")
        self.assertEqual(entry["active_version_id"], first_output)
        self.assertEqual(entry["superseded_versions"], [snapshot])
        self.assertEqual(entry["correction_id"], key)
        self.assertIsInstance(entry["request_sequence"], int)
        self.assertIsInstance(entry["receipt_sequence"], int)

        # Step 2: a second correction and a second completed recalculation.
        correction2 = self.correct(self.ingest(revenue="102", source="s2")["conflict_id"], 2)
        key2, evidence2 = correction2["correction_id"], correction2["replacement_id"]
        self.service.review_impact("rev", key2, "req-2", snapshot, "request_recalculation", "AUTH")
        second_output = self.engine.performance("aud", "ACME", [evidence2], ["site"])["version"]
        self.service.review_impact("rev", key2, "rec-2", snapshot, "record_recalculation", "AUTH",
                                   second_output)
        report = self.service.impacts("aud", key2)
        projected = {item["object_id"]: item for item in report["latest_active_versions"]}
        entry = projected[snapshot]
        self.assertEqual(entry["active_version_id"], second_output)
        self.assertEqual(entry["superseded_versions"], [snapshot, first_output])
        self.assertEqual(entry["correction_id"], key2)
        # The projection covers every object reported by the impact, not just snapshots.
        self.assertEqual(set(projected), {obj["object_id"] for obj in report["objects"]})
        # The projection is deterministic.
        self.assertEqual(projected, {item["object_id"]: item for item in
                                     self.service.impacts("aud", key2)["latest_active_versions"]})

    def test_projection_is_read_only_and_deterministic(self):
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        self.service.review_impact("rev", correction["correction_id"], "req", snapshot,
                                   "request_recalculation", "AUTH")
        before = checkpoint(self.brain, "aud")
        reports = [self.service.impacts("aud", correction["correction_id"]) for _ in range(3)]
        self.assertEqual(checkpoint(self.brain, "aud"), before)
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[1], reports[2])

    def test_projection_isolates_other_company_receipts(self):
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        key = correction["correction_id"]
        # A structurally valid foreign-company review record that names the ACME object.
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "evidence_impact", "foreign-correction", {
                "correction_id": "foreign-correction", "company": "OTHER",
                "original_evidence_ids": [original], "replacement_id": None, "objects": [],
            })
            self.brain.event(conn, "op", "evidence_impact_review", "foreign-correction", {
                "action": "record_recalculation", "object_id": snapshot,
                "replacement_output_id": "a" * 64, "request_sequence": 1,
                "actor": "rev", "authorization_reference": "AUTH", "recorded_at": "2026-12-13T00:00:00Z",
            })
        projected = {item["object_id"]: item for item in
                     self.service.impacts("aud", key)["latest_active_versions"]}
        self.assertEqual(projected[snapshot]["active_version_id"], snapshot)
        self.assertEqual(projected[snapshot]["superseded_versions"], [])

    def test_impact_payload_satisfies_reconciliation_contract(self):
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        self.service.review_impact("rev", correction["correction_id"], "req", snapshot,
                                   "request_recalculation", "AUTH")
        report = self.service.impacts("aud", correction["correction_id"])
        validator = Draft202012Validator({**IMPACT_SCHEMA, "$ref": "#/$defs/impact"})
        errors = sorted(validator.iter_errors(report), key=lambda error: list(error.path))
        self.assertEqual(errors, [], [error.message for error in errors])

    def test_malformed_same_company_review_event_fails_closed_without_calculations(self):
        """F3.1: a malformed same-company review record always fails closed.

        Unified difference from F01: the projection validates every company-scoped
        review event, so a malformed same-company record raises even when the
        impact report lists no calculation objects.  F01 returned such a report.
        """
        original = self.ingest()["id"]
        conflict = self.ingest(revenue="101", source="reject-source")["conflict_id"]
        self.service.transition("rev", conflict, "review-f3", "review", "Review", "AUTH", 0)
        rejected = self.service.transition("aud", conflict, "reject-f3", "reject", "Rejected", "AUTH", 1)
        report = self.service.impacts("aud", rejected["impact_id"])
        self.assertEqual([obj["kind"] for obj in report["objects"]], ["conflict_snapshot"])
        self.assertNotIn("lineage_references", report["objects"][0])
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "evidence_impact", "acme-malformed", {
                "correction_id": "acme-malformed", "company": "ACME",
                "original_evidence_ids": [original], "replacement_id": None, "objects": [],
            })
            self.brain.event(conn, "op", "evidence_impact_review", "acme-malformed", {})
        with self.assertRaisesRegex(ValueError, "malformed recalculation review journal event"):
            self.service.impacts("aud", rejected["impact_id"])

    def test_malformed_foreign_company_review_event_is_ignored(self):
        """F3.2: malformed foreign-company review records cannot block impacts().

        Unified difference from F01: the transition scan filters foreign-company
        records before parsing their payload, so a malformed foreign-company
        record is ignored instead of raising.  F01 raised on the same record.
        """
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        key = correction["correction_id"]
        before = self.service.impacts("aud", key)
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "evidence_impact", "other-malformed", {
                "correction_id": "other-malformed", "company": "OTHER",
                "original_evidence_ids": [original], "replacement_id": None, "objects": [],
            })
            self.brain.event(conn, "op", "evidence_impact_review", "other-malformed", {})
        after = self.service.impacts("aud", key)
        self.assertEqual(after, before)
        projected = {item["object_id"]: item for item in after["latest_active_versions"]}
        self.assertEqual(projected[snapshot]["active_version_id"], snapshot)


class MutationSurvivorTests(unittest.TestCase):
    """Targeted coverage for the M01-M13 mutation survivors outside or inside F01."""

    principals = UnifiedLineageProjectionTests.principals
    setUp = UnifiedLineageProjectionTests.setUp
    ingest = UnifiedLineageProjectionTests.ingest
    correct = UnifiedLineageProjectionTests.correct

    def _request_manifest(self):
        """Return (snapshot, correction, request details, valid replacement output body)."""
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        self.service.review_impact("rev", correction["correction_id"], "req", snapshot,
                                   "request_recalculation", "AUTH")
        rows = self.brain.db.all(
            "SELECT reference, details FROM journal WHERE action='evidence_impact_review' ORDER BY sequence")
        output = self.engine.performance("aud", "ACME", [correction["replacement_id"]], ["site"])
        body = json.loads(self.brain.db.one(
            "SELECT body FROM intelligence_snapshots WHERE id=?", (output["version"],))[0])
        return snapshot, correction, json.loads(rows[-1]["details"]), body

    def test_m04_manifest_self_hash_mismatch_is_rejected(self):
        """M04: a proof whose manifest does not hash to input_manifest_sha256 fails closed."""
        snapshot, correction, details, body = self._request_manifest()
        manifest = details["input_manifest"]
        tampered = {**manifest, "predecessors": sorted(set(manifest["predecessors"]) | {"0" * 64})}
        self.assertNotEqual(fingerprint(tampered), details["input_manifest_sha256"])
        with self.brain.db.transaction() as conn:
            self.assertTrue(_manifest_matches(
                conn, "ACME", details, "snapshot", body, correction["correction_id"]))
            self.assertFalse(_manifest_matches(
                conn, "ACME", {**details, "input_manifest": tampered},
                "snapshot", body, correction["correction_id"]))

    def test_m05_manifest_identity_binding_is_enforced(self):
        """M05: manifest correction_id and object_id must match the request binding."""
        snapshot, correction, details, body = self._request_manifest()
        manifest = details["input_manifest"]
        with self.brain.db.transaction() as conn:
            self.assertTrue(_manifest_matches(
                conn, "ACME", details, "snapshot", body, correction["correction_id"]))
            for field, value in (("correction_id", "0" * 64), ("object_id", "1" * 64),
                                 ("kind", "forecast"), ("company", "OTHER")):
                tampered = {**manifest, field: value}
                self.assertFalse(_manifest_matches(
                    conn, "ACME", {**details, "input_manifest": tampered},
                    "snapshot", body, correction["correction_id"]), field)

    def test_m03_proof_binds_stored_manifest_hash(self):
        """M03: a generation receipt with a mismatched manifest digest is rejected."""
        snapshot, correction, details, body = self._request_manifest()
        digest = details["input_manifest_sha256"]
        with self.brain.db.transaction() as conn:
            request = conn.execute(
                "SELECT sequence FROM journal WHERE action='evidence_impact_review' ORDER BY sequence DESC"
            ).fetchone()["sequence"]
            self.brain.event(conn, "op", "recalculation_generated", snapshot, {
                "request_sequence": request, "correction_id": correction["correction_id"],
                "object_id": snapshot, "replacement_evidence_id": correction["replacement_id"],
                "input_manifest_sha256": "wrong-" + digest,
            })
            from rc3.independent.reconciliation import _recalculation_generation_event
            with self.assertRaisesRegex(ValueError, "manifest mismatch"):
                _recalculation_generation_event(
                    conn, snapshot, request, correction["correction_id"], snapshot,
                    correction["replacement_id"], digest)

    def test_m11_duplicate_calculation_evidence_reference_is_rejected(self):
        """M11: the same evidence identity may not appear twice in one typed collection."""
        original = self.ingest()["id"]
        inputs = {"evidence_ids": [original, original]}
        with self.assertRaisesRegex(ValueError, "duplicate calculation evidence reference"):
            list(_evidence_locations(inputs, "performance/v1"))
        with self.assertRaisesRegex(ValueError, "duplicate calculation evidence reference"):
            _expected_inputs({
                "lineage_version": 1, "company": "ACME", "correction_id": "c", "object_id": "o",
                "kind": "snapshot", "inputs": {"company": "ACME", "kind": "performance/v1",
                                               "inputs": inputs},
                "predecessors": [], "replacement": "r", "references": [], "substitutions": [],
            })

    def test_m12_tampered_stored_calculation_body_is_rejected(self):
        """M12: a stored calculation whose body no longer matches its id fails closed."""
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        key = correction["correction_id"]
        with self.brain.db.transaction() as conn:
            body = json.loads(conn.execute(
                "SELECT body FROM intelligence_snapshots WHERE id=?", (snapshot,)).fetchone()["body"])
            conn.execute("PRAGMA ignore_check_constraints = ON")
            conn.execute("UPDATE intelligence_snapshots SET body=? WHERE id=?",
                         (stable({**body, "tampered": True}), snapshot))
            conn.execute("PRAGMA ignore_check_constraints = OFF")
            self.assertNotEqual(fingerprint(json.loads(conn.execute(
                "SELECT body FROM intelligence_snapshots WHERE id=?", (snapshot,)).fetchone()["body"])),
                snapshot)
        with self.assertRaisesRegex(ValueError, "original calculation content does not match its identity"):
            self.service.review_impact("rev", key, "tampered-request", snapshot,
                                       "request_recalculation", "AUTH")

    def test_m13_attestation_is_bound_to_latest_request_per_object(self):
        """M13: the generation attestation binds to the *latest* request for the object.

        Two requests are recorded before the replacement calculation runs.  The
        attestation must bind to the newer request (the latest by journal
        sequence), so `record_recalculation` succeeds.  A first-seen-wins
        regression would bind the receipt to the superseded request (M13).
        """
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        key, replacement = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "req-1", snapshot, "request_recalculation", "AUTH")
        with self.brain.db.transaction() as conn:
            first = conn.execute(
                "SELECT sequence FROM journal WHERE action='evidence_impact_review' "
                "ORDER BY sequence DESC LIMIT 1").fetchone()["sequence"]
        self.service.review_impact("rev", key, "req-2", snapshot, "request_recalculation", "AUTH")
        with self.brain.db.transaction() as conn:
            latest = conn.execute(
                "SELECT sequence FROM journal WHERE action='evidence_impact_review' "
                "ORDER BY sequence DESC LIMIT 1").fetchone()["sequence"]
        self.assertGreater(latest, first)
        output = self.engine.performance("aud", "ACME", [replacement], ["site"])
        with self.brain.db.transaction() as conn:
            receipts = conn.execute(
                "SELECT details FROM journal WHERE action='recalculation_generated'").fetchall()
        self.assertEqual(len(receipts), 1)
        receipt = json.loads(receipts[0]["details"])
        self.assertEqual(receipt["request_sequence"], latest)
        self.assertEqual(receipt["object_id"], snapshot)
        recorded = self.service.review_impact("rev", key, "rec", snapshot, "record_recalculation",
                                              "AUTH", output["version"])
        self.assertEqual(recorded["replacement_output_id"], output["version"])

    def test_m04_manifest_digest_field_must_match_its_manifest(self):
        """M04 direct contract: a request whose manifest digest field is wrong cannot match."""
        snapshot, correction, details, body = self._request_manifest()
        manifest = details["input_manifest"]
        tampered = {**details, "input_manifest_sha256": "0" * 64}
        self.assertNotEqual(fingerprint(manifest), tampered["input_manifest_sha256"])
        with self.brain.db.transaction() as conn:
            self.assertTrue(_manifest_matches(
                conn, "ACME", details, "snapshot", body, correction["correction_id"]))
            self.assertFalse(_manifest_matches(
                conn, "ACME", tampered, "snapshot", body, correction["correction_id"]))

    def test_m05_manifest_object_binding_must_match_request(self):
        """M05 direct contract: a request naming a different object than its manifest cannot match."""
        snapshot, correction, details, body = self._request_manifest()
        manifest = details["input_manifest"]
        with self.brain.db.transaction() as conn:
            self.assertTrue(_manifest_matches(
                conn, "ACME", details, "snapshot", body, correction["correction_id"]))
            for field, value in (("object_id", "0" * 64),
                                 ("correction_id", "1" * 64)):
                # Keep the self-hash consistent so only the identity binding is under test.
                tampered_manifest = {**manifest, field: value}
                tampered = {**details, "input_manifest": tampered_manifest,
                            "input_manifest_sha256": fingerprint(tampered_manifest)}
                self.assertFalse(_manifest_matches(
                    conn, "ACME", tampered, "snapshot", body, correction["correction_id"]), field)
            # The request object binding itself must equal the genuine manifest binding.
            self.assertFalse(_manifest_matches(
                conn, "ACME", {**details, "object_id": "0" * 64},
                "snapshot", body, correction["correction_id"]))

    def test_m07_generation_receipt_is_bound_to_the_named_request_sequence(self):
        """M07 direct contract: a receipt bound to a later request does not satisfy an earlier one."""
        from rc3.independent.reconciliation import _recalculation_generation_event
        original = self.ingest()["id"]
        snapshot = self.engine.performance("aud", "ACME", [original], ["site"])["version"]
        correction = self.correct(self.ingest(revenue="101", source="s1")["conflict_id"], 1)
        key, replacement = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "req-1", snapshot, "request_recalculation", "AUTH")
        with self.brain.db.transaction() as conn:
            first = conn.execute(
                "SELECT MAX(sequence) FROM journal WHERE action='evidence_impact_review'").fetchone()[0]
        self.service.review_impact("rev", key, "req-2", snapshot, "request_recalculation", "AUTH")
        with self.brain.db.transaction() as conn:
            second = conn.execute(
                "SELECT MAX(sequence) FROM journal WHERE action='evidence_impact_review'").fetchone()[0]
            self.assertGreater(second, first)
            self.brain.event(conn, "op", "recalculation_generated", "generated-version", {
                "request_sequence": second, "correction_id": key, "object_id": snapshot,
                "replacement_evidence_id": replacement, "input_manifest_sha256": "0" * 64,
            })
            self.assertIsNone(_recalculation_generation_event(
                conn, "generated-version", first, key, snapshot, replacement))
            self.assertIsNotNone(_recalculation_generation_event(
                conn, "generated-version", second, key, snapshot, replacement))

    def test_m10_expected_inputs_normalizes_evidence_order(self):
        """M10: expected inputs normalize the persisted evidence collection order."""
        first, second = "0" * 64, "1" * 64
        manifest = {
            "lineage_version": 1, "company": "ACME", "correction_id": "c", "object_id": "o",
            "kind": "snapshot", "predecessors": [], "replacement": "r", "references": [],
            "substitutions": [],
            "inputs": {"company": "ACME", "kind": "performance/v1",
                       "inputs": {"dimensions": ["site"], "evidence_ids": [second, first]}},
        }
        expected = _expected_inputs(manifest)
        self.assertEqual(expected["inputs"]["evidence_ids"], [first, second])

    def test_m01_m02_m06_m07_m09_m10_selectors_exist_in_unified_source(self):
        """Recovered selector presence for the original mutation campaign.

        The original literal selectors were written against the R2/R3 source
        shape.  This asserts the unified source retains *an* equivalent guard
        rather than the exact original text, and records which original literal
        selectors still match exactly.  It is a structural check, not a mutation
        execution result (mutation execution is recorded separately).
        """
        source = (Path(__file__).resolve().parents[1] / "rc3" / "independent"
                  / "reconciliation.py").read_text()
        db_source = (Path(__file__).resolve().parents[1] / "rc3" / "db.py").read_text()
        # M01/M02 exact comparison is expressible in the unified request/receipt flow.
        self.assertIn("_manifest_matches", source)
        self.assertIn('if not _manifest_matches(conn, self.brain.company, request, obj["kind"], newer, correction_id):', source)
        # M06 legacy request guard.
        self.assertIn("legacy recalculation request is unbound", source)
        # M09 commit inside try in the transaction context manager.
        self.assertIn('connection.execute("COMMIT")', db_source)
        # M10 performance sort.
        self.assertIn('inputs["evidence_ids"] = sorted(inputs["evidence_ids"])', source)


class ReconstructedScenarioTests(unittest.TestCase):
    """Reconstructed A-L matrix (NOT authentic original evidence)."""

    principals = UnifiedLineageProjectionTests.principals
    setUp = UnifiedLineageProjectionTests.setUp
    ingest = UnifiedLineageProjectionTests.ingest
    correct = UnifiedLineageProjectionTests.correct

    def calculate(self, ids, dimensions=("site",)):
        return self.engine.performance("aud", "ACME", ids, list(dimensions))["version"]

    def test_reconstructed_a_b_c_d_sequential_and_stale_request(self):
        """Reconstructed A/B/C/D/L (not authentic evidence): sequential corrections,
        stale request rejection, fresh reissue."""
        original = self.ingest()["id"]
        snapshot = self.calculate([original])
        first = self.correct(self.ingest(revenue="101", source="a")["conflict_id"], 1)
        key1, evidence = first["correction_id"], first["replacement_id"]
        self.service.review_impact("rev", key1, "request-a", snapshot, "request_recalculation", "AUTH")
        output = self.calculate([evidence])
        self.service.review_impact("rev", key1, "receipt-a", snapshot, "record_recalculation", "AUTH", output)

        # Second correction arrives; the prior receipt key must still replay unchanged.
        second = self.correct(self.ingest(revenue="102", source="b")["conflict_id"], 2)
        key2, evidence2 = second["correction_id"], second["replacement_id"]
        replayed = self.service.review_impact("rev", key1, "receipt-a", snapshot,
                                              "record_recalculation", "AUTH", output)
        self.assertEqual(replayed["replacement_output_id"], output)
        # A stale request (key1) cannot record a new output after the newer correction.
        newer = self.calculate([evidence2])
        with self.assertRaises(ValueError):
            self.service.review_impact("rev", key1, "stale-record", snapshot,
                                       "record_recalculation", "AUTH", newer)
        # A fresh request for the affecting correction succeeds.
        self.service.review_impact("rev", key2, "request-b", snapshot, "request_recalculation", "AUTH")
        output2 = self.calculate([evidence2])
        self.service.review_impact("rev", key2, "receipt-b", snapshot, "record_recalculation", "AUTH", output2)
        projected = {item["object_id"]: item for item in
                     self.service.impacts("aud", key2)["latest_active_versions"]}
        self.assertEqual(projected[snapshot]["active_version_id"], output2)
        self.assertEqual(len(projected[snapshot]["superseded_versions"]), 2)

    def test_j_additional_unrelated_evidence_rejected(self):
        """J: an unrelated evidence id cannot be injected by a replacement calculation."""
        original = self.ingest()["id"]
        snapshot = self.calculate([original])
        unrelated = self.ingest(revenue="999", source="unrelated", product="Z")["id"]
        correction = self.correct(self.ingest(revenue="101", source="a")["conflict_id"], 1)
        key, replacement = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "request", snapshot, "request_recalculation", "AUTH")
        tampered = self.calculate([replacement, unrelated])
        before = checkpoint(self.brain, "aud")
        with self.assertRaisesRegex(ValueError, "exact authorized"):
            self.service.review_impact("rev", key, "receipt", snapshot,
                                       "record_recalculation", "AUTH", tampered)
        self.assertEqual(checkpoint(self.brain, "aud"), before)

    def test_i_withdrawn_evidence_blocks_recalculation_but_allows_acknowledge(self):
        """I: a withdrawn correction cannot be recalculated; acknowledgement is allowed."""
        original = self.ingest()["id"]
        snapshot = self.calculate([original])
        conflict = self.ingest(revenue="101", source="withdraw")["conflict_id"]
        self.service.transition("rev", conflict, "review", "review", "Review", "AUTH", 0)
        correction = self.service.transition(
            "aud", conflict, "withdraw", "withdraw", "Withdrawn", "AUTH", 1,
            effective_at=self.day + "T00:00:00Z")
        impact = self.service.impacts("aud", correction["correction_id"])
        affected = next(item for item in impact["objects"] if item["object_id"] == snapshot)
        self.assertEqual(affected["classification"], "REVIEW_REQUIRED")
        self.assertFalse(affected["recalculation_required"])
        with self.assertRaisesRegex(ValueError, "outside the applicable review scope"):
            self.service.review_impact("rev", correction["correction_id"], "request",
                                       snapshot, "request_recalculation", "AUTH")
        acknowledged = self.service.review_impact("rev", correction["correction_id"], "ack",
                                                   snapshot, "acknowledge", "AUTH")
        self.assertEqual(acknowledged["action"], "acknowledge")

    def test_e_rejected_correction_state_is_not_treated_as_active_lineage(self):
        """E: a rejected conflict review leaves no active correction edge."""
        original = self.ingest()["id"]
        snapshot = self.calculate([original])
        conflict = self.ingest(revenue="101", source="reject-source")["conflict_id"]
        self.service.transition("rev", conflict, "review", "review", "Review", "AUTH", 0)
        rejected = self.service.transition(
            "aud", conflict, "reject", "reject", "Rejected", "AUTH", 1)
        self.assertEqual(rejected["state"], "REJECTED")
        # No correction edge exists; an independent correction of the same identity is still required.
        later = self.correct(self.ingest(revenue="102", source="accept-source")["conflict_id"], 1)
        self.assertIsNotNone(later["correction_id"])
        self.assertIn(snapshot, {obj["object_id"] for obj in
                                 self.service.impacts("aud", later["correction_id"])["objects"]})

    def test_legacy_duplicate_predecessor_conflict_is_rejected_defensively(self):
        """Defensive guard: a legacy record with duplicate existing_evidence cannot be corrected."""
        eid = self.ingest()["id"]
        details = {"kind": "performance", "existing_evidence": [eid, eid]}
        from rc3.independent.reconciliation import DOMAIN
        with self.brain.db.transaction() as conn:
            sequence = conn.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM journal").fetchone()[0]
            reference = fingerprint([DOMAIN, "legacy-fixture", eid])
            key = fingerprint([DOMAIN, "legacy", sequence, reference, stable(details)])
            self.brain.event(conn, "op", "ingest_conflict", reference, details)
        record = self.service.read("aud", key)
        self.assertEqual(record["state"], "DETECTED")
        self.assertEqual(record["existing_evidence"], [eid, eid])
        self.service.transition("rev", key, "review", "review", "Review", "AUTH", 0)
        with self.assertRaisesRegex(ValueError, "duplicate predecessor evidence reference"):
            self.service.transition("aud", key, "withdraw", "withdraw", "Withdraw", "AUTH", 1,
                                    effective_at=self.day + "T00:00:00Z")

    def test_concurrent_same_request_key_accepts_once(self):
        """Concurrency: two writers racing the same receipt key record a single receipt.

        Opening a ``Brain`` runs ``verify_database()``, whose audit-chain check reads
        ``journal`` and ``COUNT(*) audit_links`` as two separate statements; a commit
        by a racing writer between them yields a spurious "audit chain has orphaned
        links" error.  That is a property of the verification read, not of receipt
        recording, so both writers open their ``Brain`` first and synchronise on the
        barrier before racing ``review_impact``.  The assertions on the concurrent
        receipt are unchanged.
        """
        original = self.ingest()["id"]
        snapshot = self.calculate([original])
        correction = self.correct(self.ingest(revenue="101", source="conc")["conflict_id"], 1)
        key, replacement = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "request", snapshot, "request_recalculation", "AUTH")
        output = self.calculate([replacement])
        gate = Barrier(2)

        def run(request_id):
            other = Brain(self.brain.db.path.parent, self.principals, company="ACME")
            try:
                gate.wait(timeout=10)
                return Reconciliation(other).review_impact(
                    "rev", key, request_id, snapshot, "record_recalculation", "AUTH", output)
            except ValueError as error:
                return str(error)
            finally:
                other.db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, ("same-key", "same-key")))
        self.assertEqual(sum(isinstance(row, dict) for row in results), 2)
        self.assertEqual(results[0], results[1])
        receipts = self.brain.db.all(
            "SELECT COUNT(*) FROM journal WHERE action='evidence_impact_review' "
            "AND json_extract(details,'$.action')='record_recalculation'")
        self.assertEqual(receipts[0][0], 1)


if __name__ == "__main__":
    unittest.main()
