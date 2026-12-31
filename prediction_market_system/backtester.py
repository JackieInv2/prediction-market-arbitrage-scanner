"""Backtester: replay leader fills at copier prices, settled-only scoring.

Copier price = leader price + drift (default 2c, the 1-2 min lag).
Copier size is fixed in dollars per trade (default = max per-trade cap),
NOT the leader's size — copying a whale's size would blow the caps.
Unresolved rows are excluded from PnL / win rate / drawdown.

Exit handling (v0.2, synthesized-strategy.md §4.5/§6): fills may carry
``exit_type`` and ``leader_exit_price``.
  - ``sell``: the leader sold — the copier mirrors the sell at the exit
    price minus drift, paying an exit taker fee.
  - ``merge`` / ``otc`` / ``uncopyable``: the leader exited via merge
    (YES+NO), OTC, or no sell at all. A copy bot CANNOT mirror this, so
    the copier holds to settlement; the trade is flagged
    ``uncopyable_exit`` and counted in the summary. If the market is
    unresolved, the trade stays unresolved (not PnL).
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field

from .config import BacktestConfig, RiskConfig
from .fees import taker_fee
from .paper_engine import PaperPortfolio
from .risk import RiskManager

UNCOPYABLE_EXIT_TYPES = {"merge", "otc", "uncopyable", "merge_exit"}


@dataclass
class TradeResult:
    timestamp: str
    leader_wallet: str
    market_id: str
    category: str
    side: str
    leader_price: float
    copier_price: float
    shares: float
    cost_usd: float
    fee_usd: float
    outcome: str  # "1", "0", or "" (unresolved)
    pnl_usd: float | None = None
    skipped_reason: str = ""
    exit_type: str = ""           # "sell" | "merge" | "otc" | "uncopyable" | ""
    leader_exit_price: float | None = None
    uncopyable_exit: bool = False
    exit_fee_usd: float = 0.0


@dataclass
class BacktestReport:
    trades: list[TradeResult] = field(default_factory=list)
    starting_bankroll: float = 0.0
    ending_cash: float = 0.0

    @property
    def settled(self) -> list[TradeResult]:
        return [t for t in self.trades if t.pnl_usd is not None]

    @property
    def unresolved(self) -> list[TradeResult]:
        return [t for t in self.trades if t.pnl_usd is None and not t.skipped_reason]

    @property
    def skipped(self) -> list[TradeResult]:
        return [t for t in self.trades if t.skipped_reason]

    @property
    def settled_pnl(self) -> float:
        return sum(t.pnl_usd for t in self.settled if t.pnl_usd is not None)

    @property
    def win_rate(self) -> float | None:
        if not self.settled:
            return None
        wins = sum(1 for t in self.settled if (t.pnl_usd or 0) > 0)
        return wins / len(self.settled)

    @property
    def total_fees(self) -> float:
        return sum(t.fee_usd for t in self.trades)

    @property
    def total_slippage_cost(self) -> float:
        return sum(t.shares * (t.copier_price - t.leader_price) for t in self.trades
                   if t.pnl_usd is not None or not t.skipped_reason)

    @property
    def max_drawdown_pct(self) -> float:
        peak, max_dd, running = self.starting_bankroll, 0.0, self.starting_bankroll
        for t in self.settled:
            running += t.pnl_usd or 0
            peak = max(peak, running)
            max_dd = max(max_dd, (peak - running) / peak if peak else 0)
        return max_dd

    @property
    def best_trade_share_of_pnl(self) -> float | None:
        if not self.settled or self.settled_pnl <= 0:
            return None
        best = max(t.pnl_usd or 0 for t in self.settled)
        return best / self.settled_pnl

    @property
    def uncopyable_exits(self) -> list[TradeResult]:
        return [t for t in self.trades if t.uncopyable_exit and not t.skipped_reason]

    @property
    def uncopyable_exit_rate(self) -> float | None:
        acted = [t for t in self.trades if not t.skipped_reason]
        if not acted:
            return None
        return len(self.uncopyable_exits) / len(acted)

    @property
    def mirror_sell_trades(self) -> list[TradeResult]:
        return [t for t in self.trades
                if t.exit_type == "sell" and t.pnl_usd is not None]

    def summary(self) -> dict:
        return {
            "starting_bankroll": round(self.starting_bankroll, 2),
            "ending_cash": round(self.ending_cash, 2),
            "settled_pnl": round(self.settled_pnl, 2),
            "roi_pct": round(100 * self.settled_pnl / self.starting_bankroll, 2)
                         if self.starting_bankroll else 0,
            "settled_trades": len(self.settled),
            "unresolved_trades": len(self.unresolved),
            "skipped_trades": len(self.skipped),
            "uncopyable_exits": len(self.uncopyable_exits),
            "uncopyable_exit_rate": (
                round(self.uncopyable_exit_rate, 3)
                if self.uncopyable_exit_rate is not None else None),
            "mirror_sell_trades": len(self.mirror_sell_trades),
            "win_rate_settled": round(self.win_rate, 3) if self.win_rate is not None else None,
            "total_fees": round(self.total_fees, 2),
            "total_slippage_cost": round(self.total_slippage_cost, 2),
            "max_drawdown_pct": round(100 * self.max_drawdown_pct, 2),
            "best_trade_share_of_pnl": (
                round(self.best_trade_share_of_pnl, 3)
                if self.best_trade_share_of_pnl is not None else None),
        }


def load_fills(path: str) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def run_backtest(fills: list[dict], risk_config: RiskConfig,
                 backtest_config: BacktestConfig | None = None) -> BacktestReport:
    cfg = backtest_config or BacktestConfig()
    risk = RiskManager(risk_config)
    portfolio = PaperPortfolio(risk_config.bankroll_usd, risk)
    report = BacktestReport(starting_bankroll=risk_config.bankroll_usd)
    # Fixed dollar size per trade = per-trade cap. Shares derived from price.
    size_usd = risk_config.max_per_trade_usd

    for row in fills:
        leader_price = float(row["leader_price"])
        copier_price = min(0.99, leader_price + cfg.drift_cents / 100)
        shares = size_usd / copier_price if copier_price else 0
        exit_type = (row.get("exit_type") or "").strip().lower()
        exit_price_raw = (row.get("leader_exit_price") or "").strip()
        leader_exit_price = float(exit_price_raw) if exit_price_raw else None
        # Floor to 2dp: rounding up could push cost $0.01 over the per-trade cap.
        result = TradeResult(
            timestamp=row.get("timestamp", ""),
            leader_wallet=row.get("leader_wallet", ""),
            market_id=row.get("market_id", ""),
            category=row.get("category", "other"),
            side=row.get("side", "YES").upper(),
            leader_price=leader_price,
            copier_price=round(copier_price, 4),
            shares=math.floor(shares * 100) / 100,
            cost_usd=0.0, fee_usd=0.0,
            outcome=(row.get("outcome") or "").strip(),
            exit_type=exit_type,
            leader_exit_price=leader_exit_price,
            uncopyable_exit=exit_type in UNCOPYABLE_EXIT_TYPES,
        )
        if risk.paused:
            result.skipped_reason = f"paused: {risk.pause_reason}"
            report.trades.append(result)
            continue
        fill = portfolio.buy(
            market_id=result.market_id, side=result.side, shares=result.shares,
            requested_price=leader_price, slippage_cents=cfg.drift_cents,
            venue=cfg.venue, category=result.category, leader=result.leader_wallet,
        )
        if fill is None:
            result.skipped_reason = "risk-rejected or insufficient cash"
            report.trades.append(result)
            continue
        result.cost_usd = round(fill.cost_usd, 2)
        result.fee_usd = round(fill.fee_usd, 2)
        # Copy-tool fee (e.g. 0.5%/trade) charged on cost, if configured.
        if cfg.copy_tool_fee_pct:
            copy_fee = fill.cost_usd * cfg.copy_tool_fee_pct
            result.fee_usd = round(result.fee_usd + copy_fee, 2)
            portfolio.cash_usd = round(portfolio.cash_usd - copy_fee, 2)
        if result.exit_type == "sell" and result.leader_exit_price is not None:
            # Mirror the leader's sell: copier sells at the exit price
            # MINUS drift (a seller gets a worse price when late), and
            # pays an exit taker fee. This settles the trade even though
            # the market itself is unresolved — the leader exited before
            # settlement, so the copier does too (takes precedence over
            # a settlement outcome recorded for the same market).
            exit_price = max(0.01, min(0.99,
                                       result.leader_exit_price - cfg.drift_cents / 100))
            result.exit_fee_usd = round(
                taker_fee(cfg.venue, fill.shares, exit_price, result.category), 2)
            pnl = portfolio.close(result.market_id, exit_price,
                                  venue=cfg.venue, category=result.category)
            payoff = fill.shares * exit_price
            result.pnl_usd = round(
                payoff - fill.cost_usd - result.fee_usd - result.exit_fee_usd, 2)
            _ = pnl
        elif result.outcome in ("1", "0"):
            yes_won = result.outcome == "1"
            # Settle just this market's position(s) created by this fill.
            # PaperPortfolio.settle settles all open positions in the market;
            # in this replay each market appears once, so this is exact.
            pnl = portfolio.settle(result.market_id, yes_won)
            # Recompute trade PnL from this fill alone (fee incl. copy-tool fee).
            payoff = fill.shares if (
                (result.side == "YES" and yes_won) or
                (result.side == "NO" and not yes_won)) else 0.0
            result.pnl_usd = round(payoff - fill.cost_usd - result.fee_usd, 2)
            # Note: portfolio.settled_pnl already counted the venue fee once;
            # the report's per-trade PnL is authoritative for the summary.
            _ = pnl
        # else: merge/otc/uncopyable exit with no settlement outcome — the
        # copier holds to settlement, so the trade stays unresolved and is
        # flagged uncopyable_exit (counted in the summary, excluded from PnL).
        report.trades.append(result)

    report.ending_cash = round(portfolio.cash_usd, 2)
    return report


def write_results(report: BacktestReport, path: str) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "leader_wallet", "market_id", "category", "side",
                    "leader_price", "copier_price", "shares", "cost_usd", "fee_usd",
                    "outcome", "pnl_usd", "skipped_reason", "exit_type",
                    "leader_exit_price", "uncopyable_exit", "exit_fee_usd"])
        for t in report.trades:
            w.writerow([t.timestamp, t.leader_wallet, t.market_id, t.category, t.side,
                        t.leader_price, t.copier_price, t.shares, t.cost_usd, t.fee_usd,
                        t.outcome, "" if t.pnl_usd is None else t.pnl_usd, t.skipped_reason,
                        t.exit_type,
                        "" if t.leader_exit_price is None else t.leader_exit_price,
                        int(t.uncopyable_exit), t.exit_fee_usd])
