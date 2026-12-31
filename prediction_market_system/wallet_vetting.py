"""Wallet-vetting scorer for selective slow copy-trading.

PAPER-ONLY. Scores public wallet records; it never places an order, never
holds a key, and never treats a leaderboard rank as proof.

Thresholds are from the synthesis (synthesized-strategy.md §4.5):
  Jia & Sun (arXiv:2610.34754): profit factor >= 1.2, recent activity <= 30d,
    bidirectional ratio <= 10%, win rate >= 60-65% in screening (recorded
    here, not a hard gate — win rate alone misleads: 55% at 90c is a loss).
  POLBOTS replay (7 Nov 2026): 581 wallets checked, 45 pass, 30 worth
    copying; failures dominated by stopped trading (209), market makers
    (163), speed traders (77), one-big-win (51).
  Mimic Trader: sample-size shrinkage, dual-window (all-time + 30d),
    positive-expectancy gate.
  Papers §7: >= 100 settled trades before a wallet counts as a track
    record (a $40k profit on 6 trades is a lottery ticket).

Scoring (0-100) is informational only. ``passes()`` requires EVERY hard
gate; a high score never overrides a failed gate.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MIN_SETTLED_TRADES = 100
MIN_PROFIT_FACTOR = 1.2
MAX_BIDIRECTIONAL_RATIO = 0.10   # Jia et al.: <= 10% both-sides trading
MAX_DAYS_SINCE_LAST_TRADE = 30
MAX_SINGLE_MARKET_SHARE = 0.50   # >50% of PnL from one market = one big win
MAX_TRADES_PER_DAY_MAKER_FLAG = 50.0  # high fills/day + tiny edge = maker


@dataclass
class WalletRecord:
    """One wallet's settled-only record. All PnL is settled-only."""
    wallet: str
    settled_trades: int
    settled_pnl_usd: float
    category: str = ""
    category_pnl_usd: float | None = None  # PnL in the category to copy
    profit_factor: float | None = None     # gross wins / gross losses
    win_rate: float | None = None          # settled win rate, informational
    days_since_last_trade: float | None = None
    bidirectional_ratio: float = 0.0       # both-sides trades / total trades
    trades_per_day: float = 0.0
    avg_profit_per_trade_usd: float | None = None
    max_single_market_share_of_pnl: float = 0.0
    is_speed_trader: bool = False          # 5/15-min crypto, seconds-scale holds
    pnl_30d_usd: float | None = None       # trailing-30d settled PnL (dual window)
    settled_trades_30d: int = 0

    @property
    def category_pnl(self) -> float:
        # If no category split is supplied, fall back to overall PnL so a
        # record is not silently failed for missing data — but the caller
        # should supply it; score() penalises the missing split.
        return self.category_pnl_usd if self.category_pnl_usd is not None else self.settled_pnl_usd


@dataclass
class VettingResult:
    wallet: str
    score: int            # 0-100, informational only
    passes: bool          # every hard gate passed
    reasons: list[str] = field(default_factory=list)
    failed_gates: list[str] = field(default_factory=list)


def vet_wallet(rec: WalletRecord) -> VettingResult:
    reasons: list[str] = []
    failed: list[str] = []
    score = 0

    # --- Hard gates (each failure is recorded; all must pass) ---
    if rec.settled_trades >= MIN_SETTLED_TRADES:
        score += 25
    else:
        failed.append(f"sample size {rec.settled_trades} < {MIN_SETTLED_TRADES} settled trades")
    if rec.settled_pnl_usd > 0:
        score += 15
    else:
        failed.append(f"settled PnL ${rec.settled_pnl_usd:.2f} is not positive")
    if rec.category_pnl_usd is None:
        reasons.append("no category PnL supplied — scored on overall PnL (supply it)")
    elif rec.category_pnl_usd > 0:
        score += 15
    else:
        failed.append(f"category PnL ${rec.category_pnl_usd:.2f} is not positive in '{rec.category}'")
    if rec.profit_factor is None:
        reasons.append("no profit factor supplied — gate skipped, score capped")
    elif rec.profit_factor >= MIN_PROFIT_FACTOR:
        score += 10
    else:
        failed.append(f"profit factor {rec.profit_factor:.2f} < {MIN_PROFIT_FACTOR}")
    if rec.days_since_last_trade is None:
        failed.append("last-trade date unknown — cannot confirm still active")
    elif rec.days_since_last_trade <= MAX_DAYS_SINCE_LAST_TRADE:
        score += 10
    else:
        failed.append(f"last trade {rec.days_since_last_trade:.0f}d ago > {MAX_DAYS_SINCE_LAST_TRADE}d — stopped trading")
    if rec.bidirectional_ratio <= MAX_BIDIRECTIONAL_RATIO and rec.trades_per_day < MAX_TRADES_PER_DAY_MAKER_FLAG:
        score += 10
    else:
        failed.append(
            f"market-maker pattern: bidirectional ratio {rec.bidirectional_ratio:.0%} "
            f"(max {MAX_BIDIRECTIONAL_RATIO:.0%}), {rec.trades_per_day:.0f} trades/day")
    if rec.is_speed_trader:
        failed.append("speed trader — holding time leaves no room for a 1-2 min copier lag")
    else:
        score += 5
    if rec.max_single_market_share_of_pnl <= MAX_SINGLE_MARKET_SHARE:
        score += 10
    else:
        failed.append(
            f"concentration {rec.max_single_market_share_of_pnl:.0%} of PnL from one market "
            f"(max {MAX_SINGLE_MARKET_SHARE:.0%}) — one big win")
    # Dual-window bonus (informational, not a gate): still winning lately.
    if rec.pnl_30d_usd is not None and rec.pnl_30d_usd > 0 and rec.settled_trades_30d >= 10:
        reasons.append(f"trailing-30d settled PnL ${rec.pnl_30d_usd:.2f} over {rec.settled_trades_30d} trades — still winning lately")
    elif rec.pnl_30d_usd is not None and rec.pnl_30d_usd <= 0:
        reasons.append("trailing-30d settled PnL is not positive — edge may have decayed")
    if rec.win_rate is not None:
        reasons.append(f"settled win rate {rec.win_rate:.1%} (informational only — price matters, not win rate alone)")

    passes = not failed
    if passes:
        reasons.append(f"passes all hard gates (score {score}/100)")
    else:
        reasons.append(f"fails {len(failed)} hard gate(s) (score {score}/100)")
    return VettingResult(wallet=rec.wallet, score=min(100, score),
                         passes=passes, reasons=reasons, failed_gates=failed)
