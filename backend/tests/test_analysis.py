import unittest

from backend.app.analysis import consensus, normalize_odds


class ConsensusTests(unittest.TestCase):
    def test_proportional_margin_removal(self):
        self.assertEqual(normalize_odds((1.8, 3.6, 3.6)), (0.5, 0.25, 0.25))

    def test_normalize_before_averaging(self):
        prices = [(1.8, 3.6, 3.6), (2, 4, 4), (2.1, 3.5, 4)]
        result = consensus(prices)
        self.assertAlmostEqual(sum(result), 1)
        for side, value in enumerate(result):
            expected = sum(normalize_odds(row)[side] for row in prices) / 3
            self.assertAlmostEqual(value, expected)

    def test_too_few_references_or_outlier(self):
        prices = [(2, 4, 4)] * 2
        self.assertIsNone(consensus(prices))
        self.assertIsNone(consensus(prices + [(4, 4, 2)]))
