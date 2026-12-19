"""Reconstructed coverage for A-L scenarios F, G, H and K (NOT authentic evidence).

Every test in this module is newly authored for the final NONPROD closure task.
It is *not* authentic historical R2-IR evidence: the original independently
hashed A-L fixture was never recovered (see the final closure status report,
`reports/final_closure/FINAL_SUPER_SEZAR_BRAIN_V0.9_STATUS.md`, limitation D1).
These tests establish reconstructed coverage for the four scenarios the
independent acceptance review found uncovered:

* **F** — more than one predecessor in a single correction/recalculation
  request (R3 `A_L_SCENARIO_VALIDATION.csv`: "more than one predecessor in a
  single request"; R2 evidence: "multiple predecessor IDs through authorized
  consumer path").
* **G** — correct a predecessor to a replacement, then correct the replacement
  again (successive corrections on one lineage).
* **H** — correct one evidence record twice through a supersession chain,
  preserving disposition and effective-time ordering.
* **K** — multiple correction requests for the same calculation with
  interleaved ordering.

Intended behaviour for each scenario is derived from the implemented product
contracts in `rc3/independent/reconciliation.py` (duplicate-predecessor guard,
effective-lineage resolution, `review_impact` latest-request binding, exact
input manifests, company scoping) and from the already-shipped lineage tests
in `test_02i_recalculation_lineage_r3.py`.  No contract is invented here; no
existing test is modified or weakened by this module.
"""
import json
import tempfile
import unittest
from pathlib import Path

from rc3.independent.data import fingerprint, stable
from rc3.independent.intelligence import Intelligence
from rc3.independent.reconciliation import Reconciliation, bodies, require_current
from rc3.independent.store import Brain

DAY = "2026-12-12"


class ReconstructedFGHKCoverageTests(unittest.TestCase):
    """Reconstructed F/G/H/K matrix — labelled, not authentic R2-IR evidence."""

    principals = {"op": "operator", "rev": "reviewer", "aud": "auditor"}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.brain = Brain(Path(temporary.name), self.principals, company="ACME",
                           initialize=True)
        self.addCleanup(self.brain.db.close)
        self.service = Reconciliation(self.brain)
        self.engine = Intelligence(self.brain)

    # -- shared fixtures -------------------------------------------------
    def ingest(self, revenue="100", source="original", product="P"):
        row = {
            "company": "ACME", "product": product, "day": DAY, "site": "HQ",
            "channel": "retail", "currency": "IQD", "units": "10", "planned_units": "15",
            "revenue": revenue, "planned_revenue": "150", "cost": "60", "planned_cost": "60",
        }
        return self.brain.ingest("op", "performance", source, [row],
                                 {key: key for key in row}, "2026-12-13")["records"][0]

    def correct(self, conflict_id, step, effective_at=None):
        self.service.transition("rev", conflict_id, f"review-{step}", "review", "Review",
                                "AUTH", 0)
        selection = self.service.read("aud", conflict_id)["submissions"][0]["submission_id"]
        return self.service.transition(
            "aud", conflict_id, f"fix-{step}", "supersede", "Corrected", "AUTH", 1,
            effective_at=effective_at or DAY + "T00:00:00Z", selection=selection)

    def calculate(self, ids, dimensions=("site",)):
        return self.engine.performance("aud", "ACME", ids, list(dimensions))["version"]

    def requests_for(self, correction_id, action):
        with self.brain.db.transaction() as conn:
            return [item for item in bodies(conn, "evidence_impact_review", correction_id)
                    if item.get("action") == action]

    # -- F ---------------------------------------------------------------
    def test_f_multiple_predecessors_in_single_request(self):
        """F (reconstructed): one correction/request carries two predecessors.

        A second active admission of the same observation is seeded as the
        legacy precondition (the current ingest API deliberately deduplicates
        identical observations, exactly as in the shipped multi-predecessor
        strategy test).  The conflict then names both evidence records, the
        recalculation request's manifest records both predecessors, and the
        receipt rebinds the affected snapshot to the single replacement.
        """
        first = self.ingest()
        second = {key: value for key, value in first.items() if key != "id"}
        second["source"] = "earlier-admission"
        second_id = fingerprint({"kind": "performance", "record": second})
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO evidence VALUES (?,?,?)",
                         (second_id, "performance", stable({**second, "id": second_id})))
            self.brain.event(conn, "op", "ingest", second_id, {"kind": "performance"})

        snapshot = self.calculate([first["id"]])
        conflict = self.ingest(revenue="120", source="replacement")["conflict_id"]
        view = self.service.read("aud", conflict)
        # The single correction request names BOTH predecessors.
        self.assertCountEqual(view["existing_evidence"], [first["id"], second_id])

        correction = self.correct(conflict, 1)
        key, replacement = correction["correction_id"], correction["replacement_id"]
        report = self.service.impacts("aud", key)
        self.assertEqual(report["company"], "ACME")
        affected = next(obj for obj in report["objects"] if obj["object_id"] == snapshot)
        self.assertTrue(affected["recalculation_required"])
        self.assertCountEqual(report["original_evidence_ids"], [first["id"], second_id])
        bound = {item["evidence_id"] for item in affected["lineage_references"]}
        self.assertIn(first["id"], bound)

        self.service.review_impact("rev", key, "request", snapshot,
                                   "request_recalculation", "AUTH")
        (request,) = self.requests_for(key, "request_recalculation")
        manifest = request["input_manifest"]
        # The manifest of this one request carries two predecessors.
        self.assertEqual(len(manifest["predecessors"]), 2)
        self.assertCountEqual(manifest["predecessors"], [first["id"], second_id])
        self.assertEqual(manifest["company"], "ACME")
        self.assertEqual(manifest["replacement"], replacement)
        self.assertEqual(request["input_manifest_sha256"], fingerprint(manifest))

        output = self.calculate([replacement])
        receipt = self.service.review_impact("rev", key, "receipt", snapshot,
                                             "record_recalculation", "AUTH", output)
        self.assertEqual(receipt["replacement_output_id"], output)
        projected = {item["object_id"]: item for item in
                     self.service.impacts("aud", key)["latest_active_versions"]}
        self.assertEqual(projected[snapshot]["active_version_id"], output)
        self.assertIn(snapshot, projected[snapshot]["superseded_versions"])

    def test_f_authorization_fail_closed_and_exact_input_negatives(self):
        """F (reconstructed negatives): authorization and exact-input gates fail closed."""
        first = self.ingest()
        second = {key: value for key, value in first.items() if key != "id"}
        second["source"] = "earlier-admission"
        second_id = fingerprint({"kind": "performance", "record": second})
        with self.brain.db.transaction() as conn:
            conn.execute("INSERT INTO evidence VALUES (?,?,?)",
                         (second_id, "performance", stable({**second, "id": second_id})))
            self.brain.event(conn, "op", "ingest", second_id, {"kind": "performance"})
        snapshot = self.calculate([first["id"]])
        conflict = self.ingest(revenue="120", source="replacement")["conflict_id"]
        correction = self.correct(conflict, 1)
        key, replacement = correction["correction_id"], correction["replacement_id"]
        self.service.review_impact("rev", key, "request", snapshot,
                                   "request_recalculation", "AUTH")

        # Authorization: an operator cannot issue reviewer-scoped review actions.
        with self.assertRaisesRegex(PermissionError, "operation not permitted"):
            self.service.review_impact("op", key, "denied", snapshot,
                                       "request_recalculation", "AUTH")
        # Authorization: only the reviewer role records recalculation receipts.
        with self.assertRaisesRegex(PermissionError, "operation not permitted"):
            self.service.review_impact("op", key, "denied-receipt", snapshot,
                                       "record_recalculation", "AUTH",
                                       self.calculate([replacement]))
        # Duplicate or mixed predecessor inputs never form a valid calculation.
        for invalid in ([replacement, replacement], [replacement, second_id],
                        [first["id"], replacement], [first["id"], second_id]):
            with self.assertRaises(ValueError):
                self.calculate(invalid)
        # A receipt carrying evidence outside the authorized input set is refused
        # and leaves the journal unchanged.
        unrelated = self.ingest(revenue="999", source="unrelated", product="Z")["id"]
        mixed = self.calculate([replacement, unrelated])
        with self.assertRaisesRegex(ValueError, "exact authorized"):
            self.service.review_impact("rev", key, "receipt-wrong", snapshot,
                                       "record_recalculation", "AUTH", mixed)
        recorded = self.requests_for(key, "record_recalculation")
        self.assertEqual(recorded, [])

    # -- G ---------------------------------------------------------------
    def test_g_successive_corrections_chain_to_terminal_replacement(self):
        """G (reconstructed): predecessor -> replacement -> replacement again.

        Positive: after two successive corrections the impact lineage carries
        both edges and the recalculation binds to the terminal replacement.
        Negative: neither recalculating over the superseded intermediate nor
        recording a precomputed intermediate output can succeed.
        """
        original = self.ingest()["id"]
        snapshot = self.calculate([original])

        first = self.correct(self.ingest(revenue="101", source="g1")["conflict_id"], 1)
        intermediate = first["replacement_id"]
        # An output computed while the intermediate was still current.
        stale_output = self.calculate([intermediate])

        second = self.correct(self.ingest(revenue="102", source="g2")["conflict_id"], 2)
        key, terminal = second["correction_id"], second["replacement_id"]
        report = self.service.impacts("aud", key)
        self.assertEqual(report["company"], "ACME")
        affected = next(obj for obj in report["objects"] if obj["object_id"] == snapshot)
        (root,) = affected["lineage_references"]
        self.assertEqual(root["evidence_id"], original)
        # Two chained correction edges reach the terminal replacement.
        self.assertEqual(len(root["edges"]), 2)
        self.assertEqual(root["edges"][0]["replacement"], intermediate)
        self.assertEqual(root["edges"][1]["replacement"], terminal)
        self.assertEqual(root["edges"][1]["predecessor"], intermediate)

        # Negative: recalculating over the now-superseded intermediate fails closed.
        with self.assertRaisesRegex(ValueError, "not eligible: SUPERSEDED"):
            self.calculate([intermediate])
        # Negative: the precomputed intermediate output cannot be recorded.
        with self.assertRaises(ValueError):
            self.service.review_impact("rev", key, "receipt-stale", snapshot,
                                       "record_recalculation", "AUTH", stale_output)
        self.assertEqual(self.requests_for(key, "record_recalculation"), [])

        # Positive: the receipt binds to the terminal replacement of the chain.
        self.service.review_impact("rev", key, "request", snapshot,
                                   "request_recalculation", "AUTH")
        (request,) = self.requests_for(key, "request_recalculation")
        substitutions = request["input_manifest"]["substitutions"]
        self.assertTrue(substitutions)
        chain = substitutions[0]["lineage"]
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain[-1]["replacement"], terminal)
        output = self.calculate([terminal])
        receipt = self.service.review_impact("rev", key, "receipt", snapshot,
                                             "record_recalculation", "AUTH", output)
        self.assertEqual(receipt["replacement_output_id"], output)
        projected = {item["object_id"]: item for item in
                     self.service.impacts("aud", key)["latest_active_versions"]}
        self.assertEqual(projected[snapshot]["active_version_id"], output)

    # -- H ---------------------------------------------------------------
    def test_h_double_supersession_chain_dispositions_and_ordering(self):
        """H (reconstructed): one evidence superseded twice, order enforced.

        Negative: a second supersession whose effective time predates the
        first is refused.  Positive: the ordered chain records SUPERSEDED on
        both edges, only the terminal evidence stays current, and the
        recalculation completes through the chain.
        """
        original = self.ingest()["id"]
        snapshot = self.calculate([original])
        first = self.correct(self.ingest(revenue="101", source="h1")["conflict_id"], 1)
        superseded_once = first["replacement_id"]

        conflict = self.ingest(revenue="102", source="h2")["conflict_id"]
        view = self.service.read("aud", conflict)
        # The second conflict targets the first replacement — the same lineage.
        self.assertEqual(view["existing_evidence"], [superseded_once])
        self.service.transition("rev", conflict, "rev-2", "review", "Review", "AUTH", 0)
        selection = view["submissions"][0]["submission_id"]

        # Negative: supersession ordering is enforced (no predating correction).
        with self.assertRaisesRegex(ValueError,
                                    "correction predates predecessor or retirement"):
            self.service.transition("aud", conflict, "fix-early", "supersede", "Early",
                                    "AUTH", 1, effective_at="2026-12-11T00:00:00Z",
                                    selection=selection)

        second = self.service.transition("aud", conflict, "fix-2", "supersede",
                                         "Superseded twice", "AUTH", 1,
                                         effective_at=DAY + "T00:00:00Z",
                                         selection=selection)
        key, terminal = second["correction_id"], second["replacement_id"]

        # Both supersessions are recorded as SUPERSEDED dispositions.
        report = self.service.impacts("aud", key)
        self.assertEqual(report["company"], "ACME")
        affected = next(obj for obj in report["objects"] if obj["object_id"] == snapshot)
        (root,) = affected["lineage_references"]
        self.assertEqual([edge["disposition"] for edge in root["edges"]],
                         ["SUPERSEDED", "SUPERSEDED"])
        self.assertEqual([edge["predecessor"] for edge in root["edges"]],
                         [original, superseded_once])

        # Only the terminal replacement of the chain remains current.
        with self.brain.db.transaction() as conn:
            require_current(conn, terminal)
            for eid in (original, superseded_once):
                with self.assertRaisesRegex(ValueError, "not eligible"):
                    require_current(conn, eid)

        # The recalculation completes through the double-supersession chain.
        self.service.review_impact("rev", key, "request", snapshot,
                                   "request_recalculation", "AUTH")
        output = self.calculate([terminal])
        receipt = self.service.review_impact("rev", key, "receipt", snapshot,
                                             "record_recalculation", "AUTH", output)
        self.assertEqual(receipt["replacement_output_id"], output)

    # -- K ---------------------------------------------------------------
    def test_k_interleaved_requests_latest_wins_with_company_isolation(self):
        """K (reconstructed): interleaved requests for one calculation.

        Two corrections and two requests are recorded before any receipt.
        Negative: the older request cannot record while the newer request is
        latest; a reissued request for the superseded correction fails closed;
        a fresh request id cannot duplicate an already-recorded receipt.
        Isolation: a structurally valid foreign-company request event never
        becomes the latest request.  Positive: the latest same-company request
        records, replays, and projects as the active version.
        """
        original = self.ingest()["id"]
        snapshot = self.calculate([original])

        first = self.correct(self.ingest(revenue="101", source="k1")["conflict_id"], 1)
        older, older_evidence = first["correction_id"], first["replacement_id"]
        self.service.review_impact("rev", older, "req-older", snapshot,
                                   "request_recalculation", "AUTH")
        older_output = self.calculate([older_evidence])

        second = self.correct(self.ingest(revenue="102", source="k2")["conflict_id"], 2)
        newer, newer_evidence = second["correction_id"], second["replacement_id"]
        # Interleaved: the newer request arrives before the older receipt.
        self.service.review_impact("rev", newer, "req-newer", snapshot,
                                   "request_recalculation", "AUTH")

        # Negative: out-of-order receipt for the superseded older request.
        with self.assertRaisesRegex(ValueError,
                                    "existing replacement evidence and recorded request required"):
            self.service.review_impact("rev", older, "receipt-early", snapshot,
                                       "record_recalculation", "AUTH", older_output)

        # Company isolation: a foreign request event cannot hijack latest-request
        # binding for the ACME object.
        with self.brain.db.transaction() as conn:
            self.brain.event(conn, "op", "evidence_impact", "foreign-k", {
                "correction_id": "foreign-k", "company": "OTHER",
                "original_evidence_ids": [original], "replacement_id": None,
                "objects": [],
            })
            self.brain.event(conn, "op", "evidence_impact_review", "foreign-k", {
                "action": "request_recalculation", "object_id": snapshot,
                "replacement_evidence_id": newer_evidence, "request_sequence": 999,
                "actor": "rev", "authorization_reference": "AUTH",
                "recorded_at": "2026-12-13T00:00:00Z", "output_kind": "snapshot",
                "input_manifest": {"lineage_version": 1},
                "input_manifest_sha256": "f" * 64,
            })

        # Positive: the newest same-company request records despite the foreign event.
        output = self.calculate([newer_evidence])
        receipt = self.service.review_impact("rev", newer, "receipt-newer", snapshot,
                                             "record_recalculation", "AUTH", output)
        self.assertEqual(receipt["replacement_output_id"], output)
        replay = self.service.review_impact("rev", newer, "receipt-newer", snapshot,
                                            "record_recalculation", "AUTH", output)
        self.assertEqual(replay["replacement_output_id"], output)
        recorded = [item for item in self.requests_for(newer, "record_recalculation")
                    if item.get("action") == "record_recalculation"]
        self.assertEqual(len(recorded), 1)

        # Negative: a reissued request for the superseded correction fails closed.
        with self.assertRaisesRegex(ValueError, "not eligible: SUPERSEDED"):
            self.service.review_impact("rev", older, "req-older-again", snapshot,
                                       "request_recalculation", "AUTH")
        # Negative: a fresh request id cannot duplicate the recorded receipt.
        with self.assertRaisesRegex(ValueError, "latest recalculation request already recorded"):
            self.service.review_impact("rev", newer, "receipt-again", snapshot,
                                       "record_recalculation", "AUTH", output)

        projected = {item["object_id"]: item for item in
                     self.service.impacts("aud", newer)["latest_active_versions"]}
        self.assertEqual(projected[snapshot]["active_version_id"], output)


if __name__ == "__main__":
    unittest.main()
