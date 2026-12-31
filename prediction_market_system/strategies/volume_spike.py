"""Volume-spike strategy — demoted to a liquidity filter (v0.2).

Evidence verdict (synthesized-strategy.md §1.5): volume is a count of past
trades, not current liquidity and not a direction signal. It can be one
market maker (Kalshi ETH-perp, Sep 2026: ~57% of sampled volume was one
maker) or wash trading (~25% of Polymarket volume, 45% in sports,
Kanoria et al.). Book imbalance is the same: 55.5% hit rate but +0.09c
gross vs 2.58c round-trip cost (pablozh123) — not tradable as a taker.

This module is therefore kept only as a *liquidity filter*: it flags
markets where a surge coincides with a >=2c price move in a tight book,
so other legs can decide whether the book is tradeable at all. It must
never be used as a standalone directional strategy.
Rules (researched):
  - Volume surge ratio >= 2.0x vs prior 24h AND price moved >= 2c.
  - Spread < 2c and open interest >= 100 (broad book, not one maker).
  - Direction follows the price move; size 1% of bankroll; exit rule
    must be set before entry (mirror / hold-to-resolution / stop).
Risks:
  - Volume spikes can be one market maker turning over repeatedly, not
    broad adoption (Kalshi ETH-perp example: 57% of sampled volume was
    one maker under a liquidity program).
  - Volume is past activity, not current depth; a high-volume market can
    still have a thin book right now.
  - News may already be priced in by the time volume spikes; you buy the
    top of the move.
  - Momentum in binary markets can reverse to $0/$1 on resolution news.
"""
from __future__ import annotations

from .base import BaseStrategy, MarketSnapshot, Signal


class VolumeSpikeStrategy(BaseStrategy):
    name = "volume_spike_momentum"
    description = "Trade volume surges with a >=2c price move, in tight books."
    risks = [
        "Volume can be one market maker, not broad adoption.",
        "Volume is past activity, not current liquidity/depth.",
        "News may already be priced in when the spike appears.",
        "Binary momentum can reverse fully on resolution.",
    ]

    def __init__(self, min_surge_ratio: float = 2.0,
                 min_price_move_cents: float = 2.0,
                 max_spread_cents: float = 2.0, size_pct: float = 0.01,
                 min_open_interest: int = 100):
        self.min_surge_ratio = min_surge_ratio
        self.min_price_move_cents = min_price_move_cents
        self.max_spread_cents = max_spread_cents
        self.size_pct = size_pct
        self.min_open_interest = min_open_interest

    def generate_signals(self, snapshots: list[MarketSnapshot]) -> list[Signal]:
        signals = []
        for s in snapshots:
            if s.volume_24h_prev <= 0:
                continue
            surge = s.volume_24h / s.volume_24h_prev
            if surge < self.min_surge_ratio:
                continue
            if abs(s.price_change_24h_cents) < self.min_price_move_cents:
                continue
            if s.spread_cents > self.max_spread_cents:
                continue
            if s.open_interest < self.min_open_interest:
                continue  # thin / possibly single-maker book — not broad
            side = "YES" if s.price_change_24h_cents > 0 else "NO"
            signals.append(Signal(
                market_id=s.market_id, side=side, price_limit=s.yes_price,
                size_pct_bankroll=self.size_pct,
                reason=f"volume surge {surge:.1f}x, price {s.price_change_24h_cents:+.1f}c in 24h",
                category=s.category, confidence=0.5,
            ))
        return signals
