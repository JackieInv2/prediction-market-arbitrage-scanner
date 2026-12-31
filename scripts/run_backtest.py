#!/usr/bin/env python3
"""Paper backtest CLI. No network, no real money.

Usage:
  python3 scripts/run_backtest.py --fills examples/sample_fills.csv \
      --bankroll 1000 --drift-cents 2 --output results/backtest_sample.csv
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_market_system.backtester import load_fills, run_backtest, write_results
from prediction_market_system.config import BacktestConfig, RiskConfig


def main() -> int:
    p = argparse.ArgumentParser(description="Paper-only prediction-market backtest")
    p.add_argument("--fills", required=True, help="CSV of leader fills")
    p.add_argument("--bankroll", type=float, default=1000.0)
    p.add_argument("--drift-cents", type=float, default=2.0)
    p.add_argument("--copy-tool-fee-pct", type=float, default=0.0)
    p.add_argument("--venue", default="polymarket", choices=["polymarket", "kalshi"])
    p.add_argument("--max-per-trade-pct", type=float, default=0.01)
    p.add_argument("--output", default="", help="Per-trade CSV output path")
    args = p.parse_args()

    risk = RiskConfig(bankroll_usd=args.bankroll, max_per_trade_pct=args.max_per_trade_pct)
    cfg = BacktestConfig(drift_cents=args.drift_cents,
                         copy_tool_fee_pct=args.copy_tool_fee_pct, venue=args.venue)
    fills = load_fills(args.fills)
    report = run_backtest(fills, risk, cfg)

    print("=== PAPER BACKTEST (settled-only) ===")
    print(json.dumps(report.summary(), indent=2))
    if report.skipped:
        print(f"\nSkipped {len(report.skipped)} trade(s) by risk limits:")
        for t in report.skipped:
            print(f"  {t.timestamp} {t.market_id}: {t.skipped_reason}")
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        write_results(report, str(out))
        print(f"\nPer-trade results written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
