import json
from pathlib import Path
import unittest
from unittest.mock import patch
from jsonschema import Draft202012Validator
from tests import test_d06_explanation as legacy


class Contract(unittest.TestCase):
    def test_checked_read_without_evaluation(self):
        fixture = legacy.ExplanationContractTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        brain = fixture.brain
        decision = brain.recommend('op', fixture.inventory())
        key = decision['decision_id']
        with patch.object(brain, '_evaluate', side_effect=AssertionError), \
                patch.object(brain, 'active', side_effect=AssertionError):
            result = fixture.explain(key)
        path = Path(__file__).resolve().parents[2] / 'contracts/brain.explanation-result.v1.schema.json'
        schema = json.loads(path.read_text())
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        validator.validate(result)
        for field in schema['required']:
            self.assertFalse(validator.is_valid({k:v for k,v in result.items() if k != field}), field)
        for field, value in [('trace_hash', '0'*63), ('decision_id', ' '), ('risks', [1]),
                             ('confidence_limits', {}), ('ai_source', 'unknown')]:
            self.assertFalse(validator.is_valid({**result, field:value}), field)
        brain.db.connection.execute('UPDATE decisions SET checksum=? WHERE id=?', ('0'*64, key))
        with self.assertRaises(ValueError):
            fixture.explain(key)
