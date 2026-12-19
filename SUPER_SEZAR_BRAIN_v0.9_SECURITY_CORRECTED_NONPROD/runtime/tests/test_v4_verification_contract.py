"""Focused tests for the corrected V4 verification contract (final closure).

These tests bind the corrected `verification/verify_v4_upgrade.py` contract to
the live runtime so the script cannot silently drift from the supported
contract again:

1. The script's expected post-migration schema must equal the schema of a
   freshly initialised runtime.
2. The pinned V4 archive identity must equal the delivery manifest's recorded
   source identity.
3. When `V4_VERIFY_ARCHIVE` points at the pinned V4 archive, the corrected
   script is executed end-to-end and must pass every assertion (migration,
   replay, deterministic repeats, confidence-assessment checksum semantics,
   backup recovery).  Without the archive the end-to-end test skips itself;
   the acceptance evidence runs it with the archive set.

These are reconstructed verification-contract tests, not authentic historical
R2-IR A-L evidence.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from verification import verify_v4_upgrade

from rc3.independent.store import Brain

PACKAGE = Path(__file__).resolve().parents[2]
SCRIPT = PACKAGE / "verification" / "verify_v4_upgrade.py"
MANIFEST = PACKAGE / "provenance" / "BRAIN_V5_DELIVERY_MANIFEST.json"


class V4VerificationContractTests(unittest.TestCase):
    def test_expected_post_migration_schema_matches_fresh_runtime(self):
        """The script's schema constant equals a fresh runtime's schema."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        brain = Brain(Path(temporary.name), {"aud": "auditor"}, company="A",
                      initialize=True)
        self.addCleanup(brain.db.close)
        runtime_schema = brain.db.one("PRAGMA user_version")[0]
        self.assertEqual(runtime_schema,
                         verify_v4_upgrade.EXPECTED_POST_MIGRATION_SCHEMA)
        self.assertEqual(runtime_schema, 21)

    def test_v4_archive_pin_matches_delivery_manifest_identity(self):
        """The script's V4 pin equals the delivery manifest source identity."""
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual(verify_v4_upgrade.V4_SHA256, manifest["source_sha256"])
        self.assertEqual(verify_v4_upgrade.V4_SHA256,
                         verify_v4_upgrade.BASELINES[4][0])

    @unittest.skipUnless(os.environ.get("V4_VERIFY_ARCHIVE"),
                         "set V4_VERIFY_ARCHIVE to the pinned V4 archive to run "
                         "the end-to-end corrected verification contract")
    def test_corrected_v4_verification_script_end_to_end(self):
        """The corrected script passes as prescribed against the pinned archive."""
        archive = os.environ["V4_VERIFY_ARCHIVE"]
        result = subprocess.run(
            [sys.executable, str(SCRIPT), archive, "--from-schema", "4"],
            cwd=PACKAGE, text=True, capture_output=True, timeout=300)
        self.assertEqual(result.returncode, 0,
                         f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")
        outcome = json.loads(result.stdout)
        self.assertEqual(outcome["schema_before"], 4)
        self.assertEqual(outcome["schema_after"],
                         verify_v4_upgrade.EXPECTED_POST_MIGRATION_SCHEMA)
        self.assertTrue(outcome["historical_replay_equal"])
        self.assertTrue(outcome["current_repeat_deterministic"])
        self.assertFalse(outcome["cross_version_checksum_equal"])
        self.assertTrue(outcome["checksum_difference_is_exactly_confidence_assessment"])
        self.assertTrue(outcome["prior_backup_running_in_separate_directory"])
        self.assertEqual(outcome["original_sha256"], verify_v4_upgrade.V4_SHA256)


if __name__ == "__main__":
    unittest.main()
