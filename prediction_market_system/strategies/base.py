"""Strategy interface. Strategies return Signals; they never place orders."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Signal:
    market_id: str
    side: str  # YES | NO
    price_limit: float  # do not pay above this (YES) / below this (NO) — v0.1: YES only
    size_pct_bankroll: float  # fraction of bankroll, must be <= 0.02
    reason: str
    leader_wallet: str = ""
    category: str = "other"
    confidence: float = 0.0  # 0-1, informational only in v0.1

    def __post_init__(self):
        if self.side not in ("YES", "NO"):
            raise ValueError("side must be YES or NO")
        if not 0 < self.price_limit < 1:
            raise ValueError("price_limit must be in (0, 1)")
        if not 0 < self.size_pct_bankroll <= 0.02:
            raise ValueError("size_pct_bankroll must be in (0, 0.02]")


@dataclass
class MarketSnapshot:
    market_id: str
    category: str
    yes_price: float
    no_price: float
    spread_cents: float
    volume_24h: int = 0
    open_interest: int = 0
    volume_24h_prev: int = 0
    price_change_24h_cents: float = 0.0
    extra: dict = field(default_factory=dict)


class BaseStrategy:
    name: str = "base"
    description: str = ""
    risks: list[str] = []

    def generate_signals(self, snapshots: list[MarketSnapshot]) -> list[Signal]:
        raise NotImplementedError
