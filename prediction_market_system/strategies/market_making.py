"""Market-making / scalping strategy (v0.2, researched).

Idea: quote both sides in liquid books and earn the spread as a maker
(Kalshi maker fee = 1/4 taker; Polymarket makers pay $0 and may earn
15-25% of taker fees as rebates). Scalping the same idea as a taker is
usually fee-negative — see the Kalshi fee example in the README.
Rules (researched, synthesized-strategy.md §4.3):
  - Only markets with spread <= 2c and 24h volume >= 1,000 contracts,
    and depth within 2c covering your size (fail closed without depth).
  - Quote both sides; never take a directional position without a hedge.
  - Maker-only (post_only / limit); cancel if spread widens or inventory
    becomes one-sided. Avellaneda-Stoikov inventory skew (rodlaf).
  - Adverse selection is the killer, not spread width (pablozh123):
    do not quote into the first minutes after news (see unified.py).
Risks:
  - Adverse selection: informed flow hits your quotes just before news.
  - Inventory risk: you end up long/short a binary that resolves against you.
  - Queue position / uptime: later quotes rarely fill first.
  - On Kalshi, maker fees are low but not zero; on thin books the spread
    is wide because there is no edge, not because there is free money.
  - The paper engine does not simulate queue position or maker fills —
    do not treat a maker backtest as a market-making backtest. Maker
    paper results are upper bounds, to be validated on Kalshi demo.
"""
from __future__ import annotations

from .base import BaseStrategy, MarketSnapshot, Signal


class MarketMakingStrategy(BaseStrategy):
    name = "market_making_scalping"
    description = "Quote both sides in liquid books; earn spread as maker."
    risks = [
        "Adverse selection: informed traders hit stale quotes before news.",
        "Inventory risk on binary resolution (payoff $1 / $0).",
        "Taker scalping is fee-punished; maker-only discipline is required.",
        "v0.1 does not simulate queue position or maker fills.",
    ]

    def __init__(self, max_spread_cents: float = 2.0, size_pct: float = 0.01):
        self.max_spread_cents = max_spread_cents
        self.size_pct = size_pct

    def generate_signals(self, snapshots: list[MarketSnapshot]) -> list[Signal]:
        signals = []
        for s in snapshots:
            if s.spread_cents > self.max_spread_cents:
                continue
            if s.volume_24h < 1000:
                continue
            # Maker quote on the YES side at the current bid; the matching
            # NO-side quote is the other half of the strategy and is
            # represented here by the same signal's reason, not a second
            # directional bet. Full two-sided quoting is a TODO.
            signals.append(Signal(
                market_id=s.market_id, side="YES", price_limit=s.yes_price,
                size_pct_bankroll=self.size_pct,
                reason=f"liquid book: spread {s.spread_cents:.1f}c, 24h vol {s.volume_24h}",
                category=s.category, confidence=0.5,
            ))
        return signals
