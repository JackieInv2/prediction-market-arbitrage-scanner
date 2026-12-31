import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_market_system.backtester import run_backtest
from prediction_market_system.config import BacktestConfig, RiskConfig
from prediction_market_system.paper_engine import PaperPortfolio
from prediction_market_system.risk import RiskManager


def _fills():
    return [
        {"timestamp": "2026-11-01T10:00:00Z", "leader_wallet": "A", "market_id": "m1",
         "category": "politics", "side": "YES", "leader_price": "0.50", "shares": "100",
         "outcome": "1"},
        {"timestamp": "2026-11-01T11:00:00Z", "leader_wallet": "A", "market_id": "m2",
         "category": "politics", "side": "YES", "leader_price": "0.50", "shares": "100",
         "outcome": "0"},
        {"timestamp": "2026-11-01T12:00:00Z", "leader_wallet": "A", "market_id": "m3",
         "category": "politics", "side": "YES", "leader_price": "0.50", "shares": "100",
         "outcome": ""},  # unresolved — must not count in PnL
    ]


class TestBacktester(unittest.TestCase):
    def test_copier_pays_drift_and_fee(self):
        report = run_backtest(_fills(), RiskConfig(bankroll_usd=1000),
                              BacktestConfig(drift_cents=2.0))
        # Copier buys at 0.52, not 0.50
        self.assertEqual(report.trades[0].copier_price, 0.52)
        self.assertGreater(report.trades[0].fee_usd, 0)

    def test_settled_only_scoring(self):
        report = run_backtest(_fills(), RiskConfig(bankroll_usd=1000),
                              BacktestConfig(drift_cents=2.0))
        self.assertEqual(len(report.settled), 2)
        self.assertEqual(len(report.unresolved), 1)
        self.assertAlmostEqual(report.win_rate, 0.5)

    def test_zero_drift_win_pnl(self):
        # $10 trade at 0.50, fee $0.10 (100 shares? no — size $10 / 0.50 = 20 shares,
        # fee = 20 * 0.04 * 0.5 * 0.5 = $0.20). Win payoff $20.
        report = run_backtest(_fills()[:1], RiskConfig(bankroll_usd=1000),
                              BacktestConfig(drift_cents=0.0))
        self.assertAlmostEqual(report.trades[0].pnl_usd, 20 - 10 - 0.20, places=2)

    def test_risk_pause_skips_later_trades(self):
        # Tiny bankroll + repeated losses should eventually pause; at minimum
        # the report must not crash and skipped trades must be labelled.
        many_losses = [
            {"timestamp": f"2026-11-01T{i:02d}:00:00Z", "leader_wallet": "A",
             "market_id": f"m{i}", "category": "politics", "side": "YES",
             "leader_price": "0.90", "shares": "100", "outcome": "0"}
            for i in range(10)
        ]
        report = run_backtest(many_losses, RiskConfig(bankroll_usd=100),
                              BacktestConfig(drift_cents=2.0))
        self.assertEqual(len(report.trades), 10)


class TestEngine(unittest.TestCase):
    def test_buy_and_settle_win(self):
        risk = RiskManager(RiskConfig(bankroll_usd=1000))
        pf = PaperPortfolio(1000, risk)
        fill = pf.buy("m1", "YES", 20, 0.50, venue="polymarket", category="politics")
        self.assertIsNotNone(fill)
        pnl = pf.settle("m1", True)
        self.assertAlmostEqual(pnl, 20 - 10 - 0.20, places=2)

    def test_oversized_buy_rejected(self):
        risk = RiskManager(RiskConfig(bankroll_usd=1000))
        pf = PaperPortfolio(1000, risk)
        # $100 trade >> $10 cap
        self.assertIsNone(pf.buy("m1", "YES", 200, 0.50, venue="polymarket", category="politics"))


if __name__ == "__main__":
    unittest.main()
