import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_market_system.backtester import run_backtest
from prediction_market_system.config import (
    BacktestConfig, RiskConfig, SynthesisConfig,
)
from prediction_market_system.strategies.copy_trading import LeaderVetting
from prediction_market_system.strategies.unified import (
    UnifiedStrategy, arb_gate, directional_edge_gate, kelly_size_pct_bankroll,
)
from prediction_market_system.wallet_vetting import WalletRecord, vet_wallet


def _good_wallet() -> WalletRecord:
    return WalletRecord(
        wallet="0xgood", settled_trades=400, settled_pnl_usd=4000.0,
        category="politics", category_pnl_usd=2500.0, profit_factor=1.8,
        win_rate=0.62, days_since_last_trade=3.0, bidirectional_ratio=0.04,
        trades_per_day=4.0, max_single_market_share_of_pnl=0.20,
        pnl_30d_usd=300.0, settled_trades_30d=40)


class TestWalletVetting(unittest.TestCase):
    def test_good_wallet_passes(self):
        r = vet_wallet(_good_wallet())
        self.assertTrue(r.passes)
        self.assertGreaterEqual(r.score, 80)

    def test_small_sample_fails(self):
        rec = _good_wallet()
        rec.settled_trades = 6
        self.assertFalse(vet_wallet(rec).passes)

    def test_market_maker_fails(self):
        rec = _good_wallet()
        rec.bidirectional_ratio = 0.60
        rec.trades_per_day = 500.0
        self.assertFalse(vet_wallet(rec).passes)

    def test_stopped_trader_fails(self):
        rec = _good_wallet()
        rec.days_since_last_trade = 120.0
        self.assertFalse(vet_wallet(rec).passes)

    def test_one_big_win_fails(self):
        rec = _good_wallet()
        rec.max_single_market_share_of_pnl = 0.90
        self.assertFalse(vet_wallet(rec).passes)

    def test_negative_category_pnl_fails(self):
        rec = _good_wallet()
        rec.category_pnl_usd = -100.0
        self.assertFalse(vet_wallet(rec).passes)

    def test_low_profit_factor_fails(self):
        rec = _good_wallet()
        rec.profit_factor = 1.0
        self.assertFalse(vet_wallet(rec).passes)

    def test_speed_trader_fails(self):
        rec = _good_wallet()
        rec.is_speed_trader = True
        self.assertFalse(vet_wallet(rec).passes)

    def test_leader_vetting_delegates_to_scorer(self):
        v = LeaderVetting(
            wallet="0xgood", settled_trades=400, settled_pnl_usd=4000.0,
            category="politics", still_active=True, is_market_maker=False,
            max_single_market_share_of_pnl=0.20, category_pnl_usd=2500.0,
            profit_factor=1.8, days_since_last_trade=3.0,
            bidirectional_ratio=0.04, trades_per_day=4.0)
        self.assertTrue(v.passes())
        v2 = LeaderVetting(
            wallet="0xbad", settled_trades=400, settled_pnl_usd=4000.0,
            category="politics", still_active=True, is_market_maker=True,
            max_single_market_share_of_pnl=0.20, category_pnl_usd=2500.0,
            profit_factor=1.8, days_since_last_trade=3.0)
        self.assertFalse(v2.passes())


class TestUnifiedStrategy(unittest.TestCase):
    def test_leg_caps_sum_to_bankroll(self):
        u = UnifiedStrategy(RiskConfig(bankroll_usd=1000))
        caps = u.leg_caps_usd()
        self.assertAlmostEqual(sum(caps.values()), 1000.0)
        self.assertAlmostEqual(caps["arb"], 500.0)
        self.assertAlmostEqual(caps["maker"], 250.0)
        self.assertAlmostEqual(caps["directional"], 150.0)
        self.assertAlmostEqual(caps["copy"], 100.0)

    def test_synthesis_config_leg_caps_must_sum_to_one(self):
        with self.assertRaises(ValueError):
            SynthesisConfig(leg_cap_arb_pct=0.9)

    def test_arb_gate_requires_2c_net_and_3c_gross(self):
        # Set cost 0.96, fees 0.01/pair -> gross 4c, net 3c: passes.
        ok, _ = arb_gate(0.96, 0.01)
        self.assertTrue(ok)
        # Gross 2c only: fails gross gate even though net would be ~1c.
        ok, _ = arb_gate(0.98, 0.005)
        self.assertFalse(ok)
        # Gross 4c but fees 0.03 -> net 1c: fails net gate.
        ok, _ = arb_gate(0.96, 0.03)
        self.assertFalse(ok)

    def test_kelly_needs_50_settled_trades(self):
        cfg = SynthesisConfig()
        self.assertEqual(kelly_size_pct_bankroll(0.72, 0.62, cfg, 10), 0.0)
        # 72% vs 62% cost: full Kelly (0.72-0.62)/(1-0.62)=0.263; quarter = 0.066 -> capped at 1%.
        self.assertAlmostEqual(
            kelly_size_pct_bankroll(0.72, 0.62, cfg, 100), 0.01)
        # No edge: zero.
        self.assertEqual(kelly_size_pct_bankroll(0.50, 0.52, cfg, 100), 0.0)

    def test_directional_edge_gate(self):
        ok, _ = directional_edge_gate(0.60, 0.50, 0.01, 2.0, 0.5)
        self.assertTrue(ok)   # 10c edge > 1+2+0.5 = 3.5c costs
        ok, _ = directional_edge_gate(0.52, 0.50, 0.01, 2.0, 0.5)
        self.assertFalse(ok)  # 2c edge < 3.5c costs

    def test_directional_rejects_longshot_buys(self):
        u = UnifiedStrategy(RiskConfig(bankroll_usd=1000))
        self.assertIsNone(u.directional_signal(
            "m1", "politics", "YES", 0.20, 0.05, settled_trades=100))

    def test_news_drift_blocks_taker_chase(self):
        u = UnifiedStrategy(RiskConfig(bankroll_usd=1000))
        self.assertFalse(u.news_drift_allows_taker(250.0, 2.0))
        self.assertTrue(u.news_drift_allows_taker(250.0, 10.0))
        self.assertTrue(u.news_drift_allows_taker(100.0, 1.0))


class TestMergeExits(unittest.TestCase):
    def _fills(self):
        return [
            {"timestamp": "2026-11-01T10:00:00Z", "leader_wallet": "A",
             "market_id": "m1", "category": "politics", "side": "YES",
             "leader_price": "0.50", "shares": "100", "outcome": "1",
             "exit_type": "merge", "leader_exit_price": ""},
            {"timestamp": "2026-11-01T11:00:00Z", "leader_wallet": "A",
             "market_id": "m2", "category": "politics", "side": "YES",
             "leader_price": "0.50", "shares": "100", "outcome": "",
             "exit_type": "merge", "leader_exit_price": ""},
            {"timestamp": "2026-11-01T12:00:00Z", "leader_wallet": "A",
             "market_id": "m3", "category": "politics", "side": "YES",
             "leader_price": "0.50", "shares": "100", "outcome": "",
             "exit_type": "sell", "leader_exit_price": "0.60"},
        ]

    def test_merge_exit_flagged_and_held(self):
        report = run_backtest(self._fills(), RiskConfig(bankroll_usd=1000),
                              BacktestConfig(drift_cents=2.0))
        # m1: merge exit but market settled YES — copier held to settlement.
        self.assertTrue(report.trades[0].uncopyable_exit)
        self.assertIsNotNone(report.trades[0].pnl_usd)
        # m2: merge exit, unresolved — stays unresolved, flagged, no PnL.
        self.assertTrue(report.trades[1].uncopyable_exit)
        self.assertIsNone(report.trades[1].pnl_usd)
        self.assertEqual(len(report.unresolved), 1)
        # Summary counts uncopyable exits: 2 of 3 acted trades.
        self.assertEqual(report.summary()["uncopyable_exits"], 2)
        self.assertAlmostEqual(report.summary()["uncopyable_exit_rate"], 2 / 3, places=3)

    def test_mirror_sell_exits_at_worse_price_with_exit_fee(self):
        report = run_backtest(self._fills(), RiskConfig(bankroll_usd=1000),
                              BacktestConfig(drift_cents=2.0))
        t = report.trades[2]
        self.assertFalse(t.uncopyable_exit)
        # Copier bought at 0.52 ($10 -> ~19.23 shares floored to 19.23? size
        # $10 / 0.52 = 19.23 shares), sells at 0.60 - 0.02 = 0.58.
        # PnL = 19.23*0.58 - 10 - entry fee - exit fee; must be positive
        # (sold above entry) and less than the naive no-fee figure.
        self.assertIsNotNone(t.pnl_usd)
        self.assertGreater(t.pnl_usd, 0)
        self.assertLess(t.pnl_usd, 19.23 * 0.58 - 10)
        self.assertGreater(t.exit_fee_usd, 0)
        self.assertEqual(report.summary()["mirror_sell_trades"], 1)


if __name__ == "__main__":
    unittest.main()
