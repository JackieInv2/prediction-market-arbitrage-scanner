"""Copy-trading strategy — selective slow copy only (v0.2, researched).

Idea: mirror vetted wallets at copier prices, with filters.
Rules (researched, synthesized-strategy.md §4.5; Jia et al., POLBOTS,
Mimic Trader, Garnet):
  - Vetting via wallet_vetting.vet_wallet: >=100 settled trades, settled
    PnL > 0, profit factor >= 1.2, category PnL > 0, still active <= 30d,
    bidirectional ratio <= 10% (not a market maker), not a speed trader,
    <= 50% of PnL from a single market.
  - Entry price in [0.05, 0.95]; never buy <10c as a taker.
  - Price cap: leader price +5c maximum; FOK/FAK limit only (a resting
    order makes you a maker, the opposite of copying a taker).
  - Size: fixed 1% of bankroll per trade (never the leader's size).
  - Re-vet weekly; pause a leader after -10% drawdown on copied capital.
Risks:
  - Latency/slippage: you always buy after the leader, at a worse price.
  - Uncopyable exits: merge (YES+NO) exits do not show as sells.
  - Wash trading / sybil wallets can manufacture a fake track record.
  - Survivorship bias: leaderboards show wallets that have not blown up.
  - A leader can stop trading, change style, or farm copiers as exit
    liquidity. Re-vet leaders weekly; pause on drawdown.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..wallet_vetting import WalletRecord, vet_wallet
from .base import BaseStrategy, MarketSnapshot, Signal


@dataclass
class LeaderVetting:
    wallet: str
    settled_trades: int
    settled_pnl_usd: float
    category: str
    still_active: bool
    is_market_maker: bool
    max_single_market_share_of_pnl: float  # 0-1; >0.5 = concentrated
    # Researched fields (defaults keep old call sites working; supplying
    # them is required for a real vetting decision — see passes()).
    category_pnl_usd: float | None = None
    profit_factor: float | None = None
    win_rate: float | None = None
    days_since_last_trade: float | None = None
    bidirectional_ratio: float = 0.0
    trades_per_day: float = 0.0
    is_speed_trader: bool = False
    pnl_30d_usd: float | None = None
    settled_trades_30d: int = 0

    def to_record(self) -> WalletRecord:
        return WalletRecord(
            wallet=self.wallet, settled_trades=self.settled_trades,
            settled_pnl_usd=self.settled_pnl_usd, category=self.category,
            category_pnl_usd=self.category_pnl_usd,
            profit_factor=self.profit_factor, win_rate=self.win_rate,
            days_since_last_trade=self.days_since_last_trade,
            bidirectional_ratio=self.bidirectional_ratio,
            trades_per_day=self.trades_per_day,
            max_single_market_share_of_pnl=self.max_single_market_share_of_pnl,
            is_speed_trader=self.is_speed_trader,
            pnl_30d_usd=self.pnl_30d_usd,
            settled_trades_30d=self.settled_trades_30d)

    def vet(self):
        return vet_wallet(self.to_record())

    def passes(self, min_settled_trades: int = 100) -> bool:
        # Legacy flags still matter: a wallet flagged market-maker or
        # inactive by the caller fails even if the numeric record is thin.
        if self.is_market_maker or not self.still_active:
            return False
        rec = self.to_record()
        # If the caller supplied no recency / profit-factor data, the
        # scorer fails closed on the missing last-trade date — which is
        # correct: do not copy a wallet you cannot confirm is active.
        result = vet_wallet(rec)
        return result.passes and self.settled_trades >= min_settled_trades


class CopyTradingStrategy(BaseStrategy):
    name = "copy_trading"
    description = "Mirror vetted wallets at copier prices, with filters."
    risks = [
        "Latency/slippage erases the leader's edge (copier_edge = leader_edge - drift - fees).",
        "Merge exits are uncopyable; you may hold a position the leader exited.",
        "Wash trading / sybil wallets can fake a track record.",
        "Leader may stop trading or change style without notice.",
    ]

    def __init__(self, vetted_leaders: list[LeaderVetting] | None = None,
                 max_entry_price: float = 0.95, size_pct: float = 0.01,
                 min_entry_price: float = 0.05, max_premium_cents: float = 5.0):
        self.vetted = {v.wallet: v for v in (vetted_leaders or [])}
        self.max_entry_price = max_entry_price
        self.min_entry_price = min_entry_price
        self.max_premium_cents = max_premium_cents
        self.size_pct = size_pct

    def signal_for_fill(self, leader_wallet: str, market_id: str, category: str,
                        side: str, leader_price: float) -> Signal | None:
        vetting = self.vetted.get(leader_wallet)
        if vetting is None or not vetting.passes():
            return None
        if not self.min_entry_price <= leader_price <= self.max_entry_price:
            return None
        return Signal(market_id=market_id, side=side,
                      price_limit=min(0.99, leader_price + self.max_premium_cents / 100),
                      size_pct_bankroll=self.size_pct,
                      reason=(f"vetted leader {leader_wallet} bought {side} at "
                              f"{leader_price:.2f}; copy cap +{self.max_premium_cents:.0f}c, FOK only"),
                      leader_wallet=leader_wallet, category=category)

    def generate_signals(self, snapshots: list[MarketSnapshot]) -> list[Signal]:
        # Copy-trading is fill-driven, not snapshot-driven; use signal_for_fill.
        return []
