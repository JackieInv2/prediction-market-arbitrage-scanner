import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_market_system.config import RiskConfig
from prediction_market_system.risk import RiskManager


class TestRisk(unittest.TestCase):
    def setUp(self):
        self.risk = RiskManager(RiskConfig(bankroll_usd=1000, max_per_trade_pct=0.01))

    def test_per_trade_cap_is_1pct(self):
        self.assertTrue(self.risk.check_trade(10.0).allowed)
        self.assertFalse(self.risk.check_trade(10.01).allowed)

    def test_hard_cap_2pct_rejected_in_config(self):
        with self.assertRaises(ValueError):
            RiskConfig(bankroll_usd=1000, max_per_trade_pct=0.03)

    def test_per_leader_cap(self):
        self.assertTrue(self.risk.check_trade(10.0, leader="A").allowed)
        self.risk.record_fill(95.0, leader="A")
        self.assertFalse(self.risk.check_trade(10.0, leader="A").allowed)

    def test_per_market_cap(self):
        self.risk.record_fill(195.0, market_id="m1")
        self.assertFalse(self.risk.check_trade(10.0, market_id="m1").allowed)

    def test_daily_loss_cap_pauses(self):
        self.risk.record_settlement(-60.0, 940.0)  # -6% day
        self.assertTrue(self.risk.paused)
        self.assertFalse(self.risk.check_trade(5.0).allowed)

    def test_drawdown_pause(self):
        self.risk.record_settlement(-110.0, 890.0)  # -11% from $1000 peak
        self.assertTrue(self.risk.paused)

    def test_small_loss_does_not_pause(self):
        self.risk.record_settlement(-10.0, 990.0)
        self.assertFalse(self.risk.paused)


if __name__ == "__main__":
    unittest.main()
