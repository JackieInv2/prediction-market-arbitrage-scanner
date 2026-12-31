"""Read-only Polymarket data module.

Uses only the public Gamma and Data APIs — no API key, no wallet, no
trading, no order placement. This module NEVER places an order.

IMPORTANT — geo-restriction: Polymarket Global is restricted in Japan
(and for US persons). This module does not circumvent that: it only reads
public market/wallet data that Polymarket publishes. Do NOT use it (or a
VPN/proxy) to evade a geo-block, and do NOT add trading/auth code here.
"""
from __future__ import annotations

import requests

GAMMA_API = "https://gamma-api.polymarket.com"
DATA_API = "https://data-api.polymarket.com"
TIMEOUT_S = 15


class PolymarketReadOnlyClient:
    """Minimal read-only client for public Polymarket data."""

    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": "paper-strategy-system/0.1"})

    def get_markets(self, limit: int = 20, active: bool = True) -> list[dict]:
        resp = self.session.get(
            f"{GAMMA_API}/markets",
            params={"limit": limit, "active": str(active).lower()},
            timeout=TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json()

    def get_market(self, slug: str) -> dict:
        resp = self.session.get(f"{GAMMA_API}/markets/slug/{slug}", timeout=TIMEOUT_S)
        resp.raise_for_status()
        return resp.json()

    def get_positions(self, wallet_address: str) -> list[dict]:
        """Public positions for any wallet — the 'whale watching' feed."""
        resp = self.session.get(
            f"{DATA_API}/positions",
            params={"user": wallet_address},
            timeout=TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json()

    def get_wallet_activity(self, wallet_address: str, limit: int = 50) -> list[dict]:
        resp = self.session.get(
            f"{DATA_API}/activity",
            params={"user": wallet_address, "limit": limit},
            timeout=TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json()
