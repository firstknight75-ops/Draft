"""Independent closed-form accuracy examples (predicted, actual)."""
from decimal import Decimal as D
import unittest

from rc3.independent.forecast import errors


class ForecastReference(unittest.TestCase):
    def test_zero_and_signed_actuals(self):
        # Absolute errors 1 and 7; squared errors average 25. Only -14 contributes to MAPE.
        metrics = errors([(D(1), D(0)), (D(-7), D(-14))])
        self.assertEqual(metrics['count'], 2)
        self.assertEqual(D(metrics['mae']), 4)
        self.assertEqual(D(metrics['rmse']), 5)
        self.assertEqual(metrics['mape_count'], 1)
        self.assertEqual(D(metrics['mape_percent']), 50)
        self.assertIsNone(errors([(D(0), D(0))])['mape_percent'])
        self.assertIsNone(errors([])['rmse'])
