"""Kalshi DEMO connector stub — demo.kalshi.co only.

This is a stub on purpose. It does NOT connect to live Kalshi, does NOT
hold credentials, and does NOT place orders.

TODO (pending research synthesis + explicit user approval):
  1. Confirm the current demo API root in docs.kalshi.com (demo uses a
     separate root / separate keys from production).
  2. Create a demo account at demo.kalshi.co (separate login, mock funds).
  3. Generate demo RSA API keys and pass them ONLY via environment
     variables, e.g. KALSHI_DEMO_API_KEY_ID / KALSHI_DEMO_PRIVATE_KEY_PATH.
     Never hardcode keys, never commit them.
  4. Implement signed requests (RSA), market-data reads, then paper
     orders against the demo only.
  5. Keep live Kalshi out of this module until a separate, reviewed
     live-trading decision is made. Live != demo.

Kalshi facts carried over from research (re-check before use):
  - Event contracts are binary Yes/No, 1c-99c, settle $1/$0.
  - Taker fee = round_up(0.07 * contracts * price * (1-price)); maker = 1/4.
  - API v2: limit orders with GTC / IOC / FOK, post_only for maker-only.
    No native market or stop orders on the API.
  - Min deposit $10 (wire $1,000); min order 1 contract.
"""
from __future__ import annotations

import os

DEMO_BASE_URL = "https://demo.kalshi.co"
# TODO: confirm the demo trade-API root in current docs; production is
# https://api.elections.kalshi.com/trade-api/v2 — demo uses a separate root.
DEMO_API_ROOT = os.environ.get("KALSHI_DEMO_API_ROOT", "")


class KalshiDemoClient:
    """Demo-only Kalshi client. Every method raises until implemented."""

    def __init__(self):
        if not DEMO_API_ROOT:
            raise RuntimeError(
                "Kalshi demo API root is not configured. Set "
                "KALSHI_DEMO_API_ROOT from the current demo docs; "
                "do not guess the URL and do not point this at production."
            )
        self.api_root = DEMO_API_ROOT

    def get_markets(self):
        raise NotImplementedError("TODO: demo market-data read (public, no auth)")

    def get_orderbook(self, ticker: str):
        raise NotImplementedError("TODO: demo order-book read")

    def place_paper_order(self, *args, **kwargs):
        raise NotImplementedError(
            "TODO: demo-only paper order, after RSA demo keys are set via env vars"
        )
