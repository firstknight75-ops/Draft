"""Use the real management bootstrap, without collecting its suite twice."""
import json
from contextlib import closing
import sqlite3
import unittest
from jsonschema import validate
from tests import test_general_management_lifecycle as lifecycle
from rc3.independent.data import fingerprint


class GovernedExplanation(unittest.TestCase):
    def test_revision_is_read_only(self):
        fixture = lifecycle.ManagementAcceptance()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        decision, _ = fixture.prepare('d06', explain=False)
        schema = lifecycle.RUNTIME.parent / 'contracts/brain.explanation-result.v1.schema.json'

        def snapshot():
            with closing(sqlite3.connect(fixture.data / 'brain.sqlite')) as db:
                return {table: db.execute(f'SELECT * FROM {table}').fetchall()
                        for table in ('decisions', 'general_decision_revisions', 'management_issues',
                                      'governance_authorization_events', 'intelligence_snapshots')}

        before = snapshot()
        payload = {'decision_id': decision['id']}
        result = fixture.call('auditor', 'explain', payload)
        validate(result, json.loads(schema.read_text()))
        self.assertEqual(result['decision_id'], decision['id'])
        self.assertEqual(result['trace_hash'], fingerprint(decision['body']))
        self.assertEqual(result['trace_hash'], decision['decision_hash'])
        self.assertEqual(result['recommendation'], 'adjust')
        self.assertIn('adjust: bound scenario estimate', result['assumptions'])
        self.assertNotIn(decision['body']['uncertainty'], result['assumptions'])
        self.assertEqual(result, fixture.call('auditor', 'explain', payload))
        self.assertEqual(before, snapshot())
