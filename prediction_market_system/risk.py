"""Risk manager: sizing caps, daily loss cap, drawdown pause.

Rejections are explicit (returned, logged) — the engine never silently
clamps an oversized order down to the cap.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import RiskConfig


@dataclass
class RiskDecision:
    allowed: bool
    size_usd: float
    reason: str = ""


@dataclass
class RiskManager:
    config: RiskConfig
    peak_bankroll: float = field(init=False)
    daily_pnl: float = 0.0
    paused: bool = False
    pause_reason: str = ""
    exposure_by_leader: dict[str, float] = field(default_factory=dict)
    exposure_by_market: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.peak_bankroll = self.config.bankroll_usd

    def check_trade(self, size_usd: float, leader: str = "",
                    market_id: str = "") -> RiskDecision:
        if self.paused:
            return RiskDecision(False, 0.0, f"paused: {self.pause_reason}")
        if size_usd <= 0:
            return RiskDecision(False, 0.0, "size must be > 0")
        if size_usd > self.config.max_per_trade_usd + 1e-9:
            return RiskDecision(
                False, 0.0,
                f"size ${size_usd:.2f} exceeds per-trade cap "
                f"${self.config.max_per_trade_usd:.2f} "
                f"({self.config.max_per_trade_pct:.1%} of bankroll)",
            )
        if leader:
            total = self.exposure_by_leader.get(leader, 0.0) + size_usd
            if total > self.config.bankroll_usd * self.config.max_per_leader_pct + 1e-9:
                return RiskDecision(False, 0.0, f"per-leader cap exceeded for {leader}")
        if market_id:
            total = self.exposure_by_market.get(market_id, 0.0) + size_usd
            if total > self.config.bankroll_usd * self.config.max_per_market_pct + 1e-9:
                return RiskDecision(False, 0.0, f"per-market cap exceeded for {market_id}")
        if self.daily_pnl <= -self.config.daily_loss_cap_usd:
            self.pause("daily loss cap reached")
            return RiskDecision(False, 0.0, "daily loss cap reached")
        return RiskDecision(True, size_usd, "ok")

    def record_fill(self, size_usd: float, leader: str = "", market_id: str = "") -> None:
        if leader:
            self.exposure_by_leader[leader] = self.exposure_by_leader.get(leader, 0.0) + size_usd
        if market_id:
            self.exposure_by_market[market_id] = self.exposure_by_market.get(market_id, 0.0) + size_usd

    def record_settlement(self, pnl_usd: float, current_bankroll: float) -> None:
        """Call on settlement. Updates daily PnL, peak, and drawdown pause."""
        self.daily_pnl += pnl_usd
        if current_bankroll > self.peak_bankroll:
            self.peak_bankroll = current_bankroll
        drawdown = (self.peak_bankroll - current_bankroll) / self.peak_bankroll
        if drawdown >= self.config.drawdown_pause_pct:
            self.pause(f"drawdown {drawdown:.1%} >= {self.config.drawdown_pause_pct:.0%}")
        if self.daily_pnl <= -self.config.daily_loss_cap_usd:
            self.pause("daily loss cap reached")

    def pause(self, reason: str) -> None:
        self.paused = True
        self.pause_reason = reason

    def reset_day(self) -> None:
        self.daily_pnl = 0.0
        self.paused = False
        self.pause_reason = ""
