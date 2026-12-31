import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_market_system.fees import (
    kalshi_maker_fee, kalshi_taker_fee, polymarket_taker_fee,
)


class TestFees(unittest.TestCase):
    def test_polymarket_crypto_100_shares_at_50c(self):
        # 100 * 0.07 * 0.5 * 0.5 = $1.75
        self.assertAlmostEqual(polymarket_taker_fee(100, 0.50, "crypto"), 1.75)

    def test_polymarket_politics_100_shares_at_50c(self):
        self.assertAlmostEqual(polymarket_taker_fee(100, 0.50, "politics"), 1.00)

    def test_polymarket_geopolitics_free(self):
        self.assertEqual(polymarket_taker_fee(100, 0.50, "geopolitics"), 0.0)

    def test_polymarket_fee_peaks_at_50c(self):
        self.assertLess(polymarket_taker_fee(100, 0.10, "crypto"),
                        polymarket_taker_fee(100, 0.50, "crypto"))
        self.assertLess(polymarket_taker_fee(100, 0.90, "crypto"),
                        polymarket_taker_fee(100, 0.50, "crypto"))

    def test_polymarket_unknown_category_defaults_to_5pct(self):
        self.assertAlmostEqual(polymarket_taker_fee(100, 0.50, "bogus"), 1.25)

    def test_kalshi_taker_max_about_175c_per_100(self):
        # 0.07 * 100 * 0.5 * 0.5 = $1.75, rounded up to cent
        self.assertAlmostEqual(kalshi_taker_fee(100, 0.50), 1.75)

    def test_kalshi_maker_is_quarter_taker(self):
        self.assertLessEqual(kalshi_maker_fee(100, 0.50), kalshi_taker_fee(100, 0.50) / 4 + 0.01)

    def test_fees_reject_bad_inputs(self):
        with self.assertRaises(ValueError):
            polymarket_taker_fee(0, 0.5, "crypto")
        with self.assertRaises(ValueError):
            kalshi_taker_fee(10, 1.0)


if __name__ == "__main__":
    unittest.main()
