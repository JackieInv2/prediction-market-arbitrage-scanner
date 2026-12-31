"""Fee math for Polymarket and Kalshi.

Snapshots from Oct-Nov 2026 research. Fees changed several times in 2026;
re-check the official fee page before any real-money decision.

Polymarket taker: shares * fee_rate * price * (1 - price), peak at 50c.
  Crypto 0.07, Sports/Econ/Culture/Weather/Other 0.05,
  Finance/Politics/Tech/Mentions 0.04, Geopolitics 0. Makers pay $0.
Kalshi taker: round_up(0.07 * contracts * price * (1 - price)).
  Maker = 1/4 taker. No settlement fee.
"""
from __future__ import annotations

import math

POLYMARKET_FEE_RATES = {
    "crypto": 0.07,
    "sports": 0.05,
    "economics": 0.05,
    "culture": 0.05,
    "weather": 0.05,
    "other": 0.05,
    "finance": 0.04,
    "politics": 0.04,
    "tech": 0.04,
    "mentions": 0.04,
    "geopolitics": 0.0,
}


def polymarket_fee_rate(category: str) -> float:
    return POLYMARKET_FEE_RATES.get(category.strip().lower(), 0.05)


def polymarket_taker_fee(shares: float, price: float, category: str) -> float:
    """Taker fee in dollars for a Polymarket buy."""
    if shares <= 0 or not 0 < price < 1:
        raise ValueError("shares must be > 0 and price in (0, 1)")
    return shares * polymarket_fee_rate(category) * price * (1 - price)


def polymarket_maker_fee(shares: float, price: float, category: str) -> float:
    return 0.0


def _round_up_to_cent(amount: float) -> float:
    return math.ceil(amount * 100 - 1e-9) / 100


def kalshi_taker_fee(contracts: float, price: float) -> float:
    """Kalshi taker fee in dollars, rounded up to the nearest cent."""
    if contracts <= 0 or not 0 < price < 1:
        raise ValueError("contracts must be > 0 and price in (0, 1)")
    return _round_up_to_cent(0.07 * contracts * price * (1 - price))


def kalshi_maker_fee(contracts: float, price: float) -> float:
    return _round_up_to_cent(0.25 * kalshi_taker_fee(contracts, price))


def taker_fee(venue: str, size: float, price: float, category: str = "other") -> float:
    if venue == "polymarket":
        return polymarket_taker_fee(size, price, category)
    if venue == "kalshi":
        return kalshi_taker_fee(size, price)
    raise ValueError(f"unknown venue: {venue}")
