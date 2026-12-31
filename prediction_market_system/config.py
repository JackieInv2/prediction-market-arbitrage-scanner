"""Risk configuration and validation.

PAPER-ONLY. Limits here are enforced by RiskManager, not just documented.
Hard ceiling: no single trade may exceed 2% of bankroll, even if config
asks for more.
"""
from __future__ import annotations

from dataclasses import dataclass


MAX_PER_TRADE_PCT_HARD_CAP = 0.02
MIN_BANKROLL_USD = 50.0


@dataclass(frozen=True)
class RiskConfig:
    bankroll_usd: float = 1000.0
    max_per_trade_pct: float = 0.01      # 1% default; hard cap 2%
    daily_loss_cap_pct: float = 0.03     # pause all trading at -3% in a day
    max_per_leader_pct: float = 0.05     # total exposure per leader (copy leg)
    max_per_market_pct: float = 0.08     # total exposure per market/event
    drawdown_pause_pct: float = 0.08     # pause leg at -8% from peak
    max_slippage_cents: float = 5.0      # reject copy if drift exceeds +5c
    # Researched values (synthesized-strategy.md §2/§5, from Mimic Trader):
    # daily loss 3% (was 5%), drawdown 8% (was 10%), per-leader 5% (was 10%),
    # per-market 8% (was 20%). Per-trade stays 1% / hard cap 2%.
    # max_slippage_cents is now the +5c copy price cap (Jia et al.).

    def __post_init__(self) -> None:
        if self.bankroll_usd < MIN_BANKROLL_USD:
            raise ValueError(f"bankroll must be >= ${MIN_BANKROLL_USD:.0f} (paper)")
        if not 0 < self.max_per_trade_pct <= MAX_PER_TRADE_PCT_HARD_CAP:
            raise ValueError(
                f"max_per_trade_pct must be in (0, {MAX_PER_TRADE_PCT_HARD_CAP}]"
            )
        for name in ("daily_loss_cap_pct", "max_per_leader_pct",
                     "max_per_market_pct", "drawdown_pause_pct"):
            v = getattr(self, name)
            if not 0 < v <= 1:
                raise ValueError(f"{name} must be in (0, 1]")

    @property
    def max_per_trade_usd(self) -> float:
        return self.bankroll_usd * self.max_per_trade_pct

    @property
    def daily_loss_cap_usd(self) -> float:
        return self.bankroll_usd * self.daily_loss_cap_pct


@dataclass(frozen=True)
class BacktestConfig:
    drift_cents: float = 2.0       # copier pays leader price + drift (1-2 min lag)
    copy_tool_fee_pct: float = 0.0  # e.g. 0.005 for a 0.5%/trade copy tool
    venue: str = "polymarket"      # polymarket | kalshi

    def __post_init__(self) -> None:
        if not 0 <= self.drift_cents <= 10:
            raise ValueError("drift_cents must be in [0, 10]")
        if not 0 <= self.copy_tool_fee_pct < 0.05:
            raise ValueError("copy_tool_fee_pct must be in [0, 0.05)")
        if self.venue not in ("polymarket", "kalshi"):
            raise ValueError("venue must be 'polymarket' or 'kalshi'")


@dataclass(frozen=True)
class SynthesisConfig:
    """One diversified, paper-first strategy (synthesized-strategy.md).

    Leg caps are maximum exposure per leg and sum to 1.0. All thresholds
    are researched values with sources in the synthesis file; do not loosen
    a gate to revive a leg a kill rule has stopped.
    """
    # §2 leg allocation caps (fraction of bankroll, max exposure)
    leg_cap_arb_pct: float = 0.50        # NegRisk / combinatorial arb (core)
    leg_cap_maker_pct: float = 0.25      # maker / liquidity provision
    leg_cap_directional_pct: float = 0.15
    leg_cap_copy_pct: float = 0.10       # selective slow copy
    # §3 sizing: quarter-Kelly default, half-Kelly max, 1% per-trade cap
    kelly_fraction: float = 0.25
    kelly_fraction_max: float = 0.50
    kelly_min_settled_trades: int = 50   # before trusting own win rate
    # §4.1 shared gates
    resolution_blackout_hours: float = 24.0
    min_entry_price: float = 0.05
    max_entry_price: float = 0.95
    min_longshot_buy_price: float = 0.10  # never buy <10c as a taker
    max_price_move_cents: float = 2.0    # filling size must move price <1-2c
    staleness_max_seconds: float = 12.0
    stale_exit_hours: float = 48.0       # close stale positions after 48h
    # §4.2 arb gates (Synpath 2c net; ~3c gross at mid-price)
    arb_min_net_gap_cents: float = 2.0
    arb_min_gross_gap_cents: float = 3.0
    arb_early_exit_min_cents: float = 2.0
    # §4.3 maker gates
    maker_max_spread_cents: float = 2.0
    maker_min_volume_24h: int = 1000
    # §4.5 copy gates (Jia et al. + POLBOTS + Mimic Trader)
    copy_max_premium_cents: float = 5.0  # leader price +5c max (FOF/FOK only)
    copy_tool_fee_pct: float = 0.005     # 0.5%/trade third-party copy fee
    copy_max_uncopyable_exit_rate: float = 0.20
    copy_leader_drawdown_pause_pct: float = 0.10
    # §4.6 news-drift filter (Angelini & De Angelis: |gap| >= 200bp)
    news_gap_min_bp: float = 200.0
    news_taker_blackout_minutes: float = 5.0
    # §5 kill rules
    kill_min_settled_trades: int = 50
    kill_max_best_trade_share: float = 0.50
    kill_max_drawdown_pauses_per_cycle: int = 2

    def __post_init__(self) -> None:
        total = (self.leg_cap_arb_pct + self.leg_cap_maker_pct
                 + self.leg_cap_directional_pct + self.leg_cap_copy_pct)
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"leg caps must sum to 1.0, got {total}")
        if not 0 < self.kelly_fraction <= self.kelly_fraction_max <= 1:
            raise ValueError("kelly_fraction must be in (0, kelly_fraction_max]")

    def leg_caps_usd(self, bankroll_usd: float) -> dict[str, float]:
        return {
            "arb": bankroll_usd * self.leg_cap_arb_pct,
            "maker": bankroll_usd * self.leg_cap_maker_pct,
            "directional": bankroll_usd * self.leg_cap_directional_pct,
            "copy": bankroll_usd * self.leg_cap_copy_pct,
        }
