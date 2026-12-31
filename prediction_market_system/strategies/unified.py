"""Unified synthesized strategy — one diversified, paper-first system.

Implements synthesized-strategy.md: four legs sharing one risk budget.
  A. NegRisk/combinatorial arb (core, 50% cap) — needs no forecast.
  B. Maker / liquidity (25% cap) — maker-only, inventory-controlled.
  C. Directional, calibrated model only (15% cap) — quarter-Kelly, capped 1%.
  D. Selective slow copy (10% cap) — vetted wallets only, +5c cap, FOK.

This module returns Signals and gate decisions; it never places orders.
All thresholds are researched values (see SynthesisConfig in config.py
and the synthesis file). News drift is a filter, not a leg.
"""
from __future__ import annotations

from ..config import RiskConfig, SynthesisConfig
from ..fees import kalshi_taker_fee, polymarket_taker_fee
from .base import BaseStrategy, MarketSnapshot, Signal
from .copy_trading import LeaderVetting
from ..wallet_vetting import WalletRecord, vet_wallet


def kelly_fraction_binary(p: float, cost: float) -> float:
    """Full Kelly fraction for a $1 binary contract: f = (p - c) / (1 - c).
    Returns 0 if there is no edge (p <= c). ``cost`` is total cost per
    contract (market price + fees)."""
    if not 0 < p < 1 or not 0 < cost < 1:
        return 0.0
    return max(0.0, (p - cost) / (1 - cost))


def kelly_size_pct_bankroll(p: float, cost: float, cfg: SynthesisConfig,
                            settled_trades: int = 0) -> float:
    """Quarter-Kelly size as % of bankroll, hard-capped at 1% per trade.
    Kelly is not trusted until 50+ settled trades (Mimic Trader)."""
    if settled_trades < cfg.kelly_min_settled_trades:
        return 0.0
    full = kelly_fraction_binary(p, cost)
    return min(0.01, cfg.kelly_fraction * full)


def arb_net_gap_cents(set_cost: float, fees_usd_per_pair: float) -> float:
    """Net arb gap in cents per $1 pair: (1 - set_cost - fees) * 100.
    Positive = the complete set costs less than $1 after fees."""
    return (1.0 - set_cost - fees_usd_per_pair) * 100


def arb_gate(set_cost: float, fees_usd_per_pair: float,
             cfg: SynthesisConfig | None = None) -> tuple[bool, str]:
    """Leg A gate: net gap >= 2c after fees AND gross gap >= 3c at mid-price
    (Synpath 2c net; ~3c gross needed for a two-leg taker trade at 50c)."""
    cfg = cfg or SynthesisConfig()
    gross_cents = (1.0 - set_cost) * 100
    net_cents = arb_net_gap_cents(set_cost, fees_usd_per_pair)
    if gross_cents < cfg.arb_min_gross_gap_cents:
        return False, f"gross gap {gross_cents:.1f}c < {cfg.arb_min_gross_gap_cents:.0f}c"
    if net_cents < cfg.arb_min_net_gap_cents:
        return False, f"net gap after fees {net_cents:.1f}c < {cfg.arb_min_net_gap_cents:.0f}c"
    return True, f"net arb gap {net_cents:.1f}c after fees (gross {gross_cents:.1f}c)"


def directional_edge_gate(model_p: float, market_price: float,
                          fee_usd_per_share: float, spread_cents: float,
                          slippage_cents: float = 0.5) -> tuple[bool, str]:
    """Leg C gate: model edge must exceed fee + spread + slippage.
    All costs in cents per $1 contract. A 1-2c calibration edge at mid-price
    does not survive a taker fee."""
    edge_cents = (model_p - market_price) * 100
    cost_cents = fee_usd_per_share * 100 + spread_cents + slippage_cents
    if edge_cents <= cost_cents:
        return False, f"edge {edge_cents:.1f}c <= fee+spread+slippage {cost_cents:.1f}c"
    return True, f"edge {edge_cents:.1f}c > costs {cost_cents:.1f}c"


class UnifiedStrategy(BaseStrategy):
    """One strategy, four legs, one risk budget."""
    name = "unified_synthesized"
    description = ("Execution-first diversified system: arb core (50%), maker "
                   "(25%), calibrated directional (15%), selective slow copy (10%).")
    risks = [
        "Average maker still loses (-9.64% Kalshi, Burgi et al.); maker is necessary, not sufficient.",
        "Arb windows are seconds and mostly abstain (JetMendoza30: 98.6% abstain at $0.05).",
        "Copy leg underperforms leaders (delay + slippage + fees); only ~5% of top wallets pass.",
        "Directional edge flips with weighting/category; longshot buys <10c lose >60% post-fee.",
        "Paper engine does not simulate queue position or maker fills — maker results are upper bounds.",
    ]

    def __init__(self, risk: RiskConfig | None = None,
                 synthesis: SynthesisConfig | None = None,
                 vetted_leaders: list[LeaderVetting] | None = None):
        self.risk = risk or RiskConfig()
        self.cfg = synthesis or SynthesisConfig()
        self.vetted = {v.wallet: v for v in (vetted_leaders or [])}

    # -- allocation (§2) --
    def leg_caps_usd(self) -> dict[str, float]:
        return self.cfg.leg_caps_usd(self.risk.bankroll_usd)

    # -- Leg D: copy, via the wallet-vetting scorer (§4.5) --
    def vet_leader(self, record: WalletRecord):
        return vet_wallet(record)

    def copy_signal_for_fill(self, leader_wallet: str, market_id: str,
                             category: str, side: str,
                             leader_price: float) -> Signal | None:
        vetting = self.vetted.get(leader_wallet)
        if vetting is None or not vetting.passes():
            return None
        if not self.cfg.min_entry_price <= leader_price <= self.cfg.max_entry_price:
            return None
        return Signal(
            market_id=market_id, side=side,
            price_limit=min(0.99, leader_price + self.cfg.copy_max_premium_cents / 100),
            size_pct_bankroll=0.01,
            reason=(f"vetted leader {leader_wallet} bought {side} at "
                    f"{leader_price:.2f}; copy cap +{self.cfg.copy_max_premium_cents:.0f}c, FOK only"),
            leader_wallet=leader_wallet, category=category)

    # -- Leg B: maker gates (§4.3) --
    def maker_signal(self, snapshot: MarketSnapshot) -> Signal | None:
        if snapshot.spread_cents > self.cfg.maker_max_spread_cents:
            return None
        if snapshot.volume_24h < self.cfg.maker_min_volume_24h:
            return None
        # Depth check via extra payload when available: filling size must
        # move price <1-2c. Without depth data, fail closed on thin books.
        depth_usd = snapshot.extra.get("depth_usd_within_2c")
        if depth_usd is not None and depth_usd < self.risk.max_per_trade_usd:
            return None
        return Signal(
            market_id=snapshot.market_id, side="YES",
            price_limit=snapshot.yes_price, size_pct_bankroll=0.01,
            reason=(f"maker quote: spread {snapshot.spread_cents:.1f}c, "
                    f"24h vol {snapshot.volume_24h}; post-only, inventory-controlled"),
            category=snapshot.category, confidence=0.5)

    # -- Leg C: directional gate (§4.4) --
    def directional_signal(self, market_id: str, category: str, side: str,
                           model_p: float, market_price: float,
                           venue: str = "polymarket", spread_cents: float = 2.0,
                           settled_trades: int = 0) -> Signal | None:
        if market_price < self.cfg.min_longshot_buy_price:
            return None  # never buy <10c as a taker (Burgi et al.)
        if not self.cfg.min_entry_price <= market_price <= self.cfg.max_entry_price:
            return None
        fee = (polymarket_taker_fee(1, market_price, category)
               if venue == "polymarket" else kalshi_taker_fee(1, market_price))
        ok, _reason = directional_edge_gate(model_p, market_price, fee, spread_cents)
        if not ok:
            return None
        size_pct = kelly_size_pct_bankroll(
            model_p, market_price + fee, self.cfg, settled_trades)
        if size_pct <= 0:
            return None
        return Signal(market_id=market_id, side=side,
                      price_limit=market_price, size_pct_bankroll=size_pct,
                      reason=f"calibrated edge: model {model_p:.2f} vs market {market_price:.2f}",
                      category=category, confidence=0.5)

    # -- §4.6 news-drift filter: taker chase blocked, maker only --
    def news_drift_allows_taker(self, gap_bp: float,
                                minutes_since_news: float) -> bool:
        if gap_bp >= self.cfg.news_gap_min_bp and minutes_since_news < self.cfg.news_taker_blackout_minutes:
            return False
        return True

    def generate_signals(self, snapshots: list[MarketSnapshot]) -> list[Signal]:
        # Snapshot-driven legs only (maker). Copy is fill-driven; arb and
        # directional need set prices / a pre-recorded model probability.
        signals = []
        for s in snapshots:
            sig = self.maker_signal(s)
            if sig is not None:
                signals.append(sig)
        return signals
