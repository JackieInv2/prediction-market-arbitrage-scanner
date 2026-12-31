"""Paper trading engine: simulated fills, positions, settlement.

No network, no real orders. Every fill applies slippage + taker fee, and
every position is scored only when it settles (binary payoff $1 / $0).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import RiskConfig
from .fees import taker_fee
from .risk import RiskManager


@dataclass
class Fill:
    market_id: str
    side: str  # YES | NO
    requested_price: float
    fill_price: float
    shares: float
    cost_usd: float  # shares * fill_price, excluding fees
    fee_usd: float
    leader: str = ""
    category: str = "other"
    slippage_cents: float = 0.0


@dataclass
class Position:
    market_id: str
    side: str
    shares: float
    entry_price: float
    cost_usd: float
    fee_usd: float
    leader: str = ""
    category: str = "other"


@dataclass
class PaperPortfolio:
    bankroll_usd: float
    risk: RiskManager
    cash_usd: float = field(init=False)
    positions: list[Position] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    settled_pnl: float = 0.0
    settled_trades: int = 0
    wins: int = 0

    def __post_init__(self) -> None:
        self.cash_usd = self.bankroll_usd

    @property
    def equity_usd(self) -> float:
        # Paper equity = cash + cost basis of open positions (not marked PnL).
        # Settled-only scoring means open positions are carried at cost.
        return self.cash_usd + sum(p.cost_usd for p in self.positions)

    def buy(self, market_id: str, side: str, shares: float,
            requested_price: float, slippage_cents: float = 0.0,
            venue: str = "polymarket", category: str = "other",
            leader: str = "") -> Fill | None:
        """Simulate a buy. Returns None (and logs) if risk rejects it."""
        if side not in ("YES", "NO"):
            raise ValueError("side must be YES or NO")
        fill_price = min(0.99, max(0.01, requested_price + slippage_cents / 100))
        cost = shares * fill_price
        fee = taker_fee(venue, shares, fill_price, category)
        total = cost + fee
        # Risk cap applies to the stake (cost), not cost + fee: the fee is
        # a small drag on top, and capping on total made a $10.00 stake at
        # 50c ($10.20 with fee) reject against a $10.00 cap.
        decision = self.risk.check_trade(cost, leader=leader, market_id=market_id)
        if not decision.allowed:
            return None
        if total > self.cash_usd:
            return None
        self.cash_usd -= total
        self.risk.record_fill(cost, leader=leader, market_id=market_id)
        fill = Fill(market_id, side, requested_price, fill_price, shares,
                    cost, fee, leader, category, slippage_cents)
        self.fills.append(fill)
        self.positions.append(Position(market_id, side, shares, fill_price,
                                       cost, fee, leader, category))
        return fill

    def settle(self, market_id: str, yes_won: bool) -> float:
        """Settle all open positions in a market. Returns realised PnL."""
        pnl = 0.0
        remaining = []
        for pos in self.positions:
            if pos.market_id != market_id:
                remaining.append(pos)
                continue
            won = (pos.side == "YES" and yes_won) or (pos.side == "NO" and not yes_won)
            payoff = pos.shares * 1.0 if won else 0.0
            trade_pnl = payoff - pos.cost_usd - pos.fee_usd
            pnl += trade_pnl
            self.cash_usd += payoff
            self.settled_pnl += trade_pnl
            self.settled_trades += 1
            if won:
                self.wins += 1
        self.positions = remaining
        if pnl:
            self.risk.record_settlement(pnl, self.cash_usd)
        return pnl

    def close(self, market_id: str, exit_price: float,
              venue: str = "polymarket", category: str = "other") -> float:
        """Mirror a sell exit: close all open positions in a market at
        ``exit_price`` per share, paying a taker fee on the exit leg.
        Returns realised PnL. Used only when the leader's exit is a real
        sell that a copier can mirror — NOT for merge/OTC exits (see
        backtester: those are uncopyable and hold to settlement)."""
        from .fees import taker_fee as _taker_fee
        pnl = 0.0
        remaining = []
        for pos in self.positions:
            if pos.market_id != market_id:
                remaining.append(pos)
                continue
            exit_fee = _taker_fee(venue, pos.shares, exit_price, category)
            payoff = pos.shares * exit_price
            trade_pnl = payoff - pos.cost_usd - pos.fee_usd - exit_fee
            pnl += trade_pnl
            self.cash_usd += payoff - exit_fee
            self.settled_pnl += trade_pnl
            self.settled_trades += 1
            if trade_pnl > 0:
                self.wins += 1
        self.positions = remaining
        if pnl:
            self.risk.record_settlement(pnl, self.cash_usd)
        return pnl
