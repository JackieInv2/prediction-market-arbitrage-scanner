import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_market_system.paper_engine import PaperPortfolio
from prediction_market_system.config import RiskConfig
from prediction_market_system.risk import RiskManager


class TestEngine(unittest.TestCase):
    def test_slippage_raises_fill_price(self):
        risk = RiskManager(RiskConfig(bankroll_usd=1000))
        pf = PaperPortfolio(1000, risk)
        fill = pf.buy("m1", "YES", 10, 0.50, slippage_cents=2.0,
                      venue="polymarket", category="geopolitics")
        self.assertIsNotNone(fill)
        assert fill is not None
        self.assertAlmostEqual(fill.fill_price, 0.52)
        self.assertAlmostEqual(fill.cost_usd, 5.20)

    def test_settle_loss(self):
        risk = RiskManager(RiskConfig(bankroll_usd=1000))
        pf = PaperPortfolio(1000, risk)
        pf.buy("m1", "YES", 10, 0.50, venue="polymarket", category="geopolitics")
        pnl = pf.settle("m1", False)
        self.assertAlmostEqual(pnl, -5.0)


if __name__ == "__main__":
    unittest.main()
