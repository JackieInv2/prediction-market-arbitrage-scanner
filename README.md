# Prediction-Market Strategy System — v0.2 (Paper-Only, Researched Synthesis)

A clean, extensible scaffold for researching prediction-market strategies
**without risking real money**.

> **PAPER-ONLY BY DEFAULT. No real money, no accounts opened, no trades
> placed, no seed phrases or private keys anywhere in this repo.**

v0.2 wires in the research synthesis
(`~/workspace/research_notes/prediction-market-strategies/synthesized-strategy.md`,
8 Nov 2026, from `papers-and-strategy-research.md` and
`github-repos-research.md`): one diversified, execution-first system — NegRisk/
combinatorial arb core (50% cap), maker/liquidity (25%), calibrated directional
only (15%), selective slow copy (10%) — with researched thresholds, a
wallet-vetting scorer, merge-exit handling, and kill rules. It is deliberately
strategy-agnostic at the engine level: strategies plug into a common interface,
and the paper engine / backtester apply the same fees, slippage and risk limits
to every strategy so results are comparable.

## The synthesis in one paragraph

Execution beats forecasting. The average participant on every leg loses money
(Della Vedova: automated traders 49.9% accurate yet the only group with positive
aggregate returns, via 2.52¢ price improvement; Bürgi et al.: Kalshi makers
−9.64% vs takers −31.46% — makers lose *less*, still lose). Most measured edges
are smaller than the ~3.5¢ round-trip taker fee at 50¢. Copy-trading
underperforms the leader (delay + slippage + fees; Jia et al. live: −3.04 USDC
on 20 buys). Cross-venue arb gaps are mostly stale quotes (median fresh gap
0.78¢) and usually do not clear fees. Volume is a liquidity filter, not a
signal. The system is therefore built to **fail fast and measurably** if there
is no edge — see the falsification test in the synthesis file (§7) and the
kill rules below.

## What this is — and what it is not

**It is:**
- A paper-trading engine with simulated fills (slippage + taker fees)
- A backtester that replays leader fills at *copier* prices
  (leader price + 1–2 min drift), and reports **settled-only PnL**
- A read-only Polymarket data module (public Gamma / Data APIs, no auth)
- A Kalshi **demo-only** connector stub (`demo.kalshi.co`)
- A strategy interface with the unified synthesized strategy plus the
  copy / maker / volume-filter legs
- Risk limits enforced in code, not just in documentation

**It is not:**
- A live trading bot. There is no order-placement code for real money.
- A signal service, a guaranteed-return system, or financial advice.
- A way around geo-restrictions. Polymarket Global is restricted in Japan
  (and for US persons); this repo does **not** use a VPN or any evasion,
  and the Polymarket module is read-only public data only.

## Quick start

```bash
cd ~/workspace/projects/prediction-market-strategy-system
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # requests only; everything else is stdlib

# Run the sample paper backtest (no network, no money)
python3 scripts/run_backtest.py \
  --fills examples/sample_fills.csv \
  --bankroll 1000 \
  --drift-cents 2 \
  --output results/backtest_sample.csv

# Same fills, with exit types (mirror sells + merge exits)
python3 scripts/run_backtest.py \
  --fills examples/sample_fills_with_exits.csv \
  --bankroll 1000 \
  --drift-cents 2 \
  --output results/backtest_sample_with_exits.csv

# Run the tests
python3 -m unittest discover -s tests -v
```

## Sample backtest results (v0.2, verified 8 Nov 2026)

Synthetic 12-row leader fills, $1,000 paper bankroll, 2¢ drift, Polymarket.
These are **not** real trades and prove nothing about live profitability —
they verify the engine's arithmetic and show how the new gates bite.

| run | settled PnL | ROI | settled | win rate | fees | slippage | uncopyable exits | skipped |
|---|---|---|---|---|---|---|---|---|
| `sample_fills.csv` | −$2.54 | −0.25% | 9 | 55.6% | $2.11 | $3.88 | 0 | 2 |
| `sample_fills_with_exits.csv` | −$20.27 | −2.03% | 9 | 55.6% | $2.11 | $3.88 | 3 (30%) | 2 |
| same + 0.5% copy-tool fee | −$20.72 | −2.07% | 9 | 55.6% | $2.61 | $3.88 | 3 (30%) | 2 |

Two honest lessons from the sample: (1) the 2 skipped trades are the new
**5% per-leader cap** binding — leader A hits $50 of exposure after 5 trades;
(2) mirroring the leader's early sells (mkt-001/006/011) forfeits the $1
settlement wins, which is why the with-exits run is far worse — exits matter
as much as entries. Per-trade CSVs reconcile exactly with the summaries
(verified: sums of per-trade PnL equal the reported settled PnL).

## How the backtester works

Input is a CSV of leader fills — one row per fill:

| column | meaning |
|---|---|
| `timestamp` | ISO timestamp of the leader fill |
| `leader_wallet` | wallet address / label (for per-leader caps) |
| `market_id` | market identifier (for per-market caps) |
| `category` | `crypto`, `sports`, `politics`, `finance`, `geopolitics`, … |
| `side` | `YES` or `NO` |
| `leader_price` | price the leader paid, 0.01–0.99 |
| `shares` | shares the leader bought (copier sizes independently) |
| `outcome` | `1` = YES resolved true, `0` = NO resolved true, blank = unresolved |

The copier does **not** get the leader's price. It gets:

```
copier_price = min(0.99, leader_price + drift)   # drift default: 2 cents
```

Then it pays the venue taker fee on entry, holds to settlement, and is
scored only on **settled** trades. Unresolved rows are reported separately
and excluded from PnL, win rate and drawdown — this avoids the common
leaderboard trap of counting unrealised marks as profit.

Optional exit columns — `exit_type`, `leader_exit_price`:

| `exit_type` | meaning |
|---|---|
| `sell` | Leader sold: copier mirrors the sell at exit price **minus** drift, paying an exit taker fee. Settles the trade even if the market is unresolved. |
| `merge` / `otc` / `uncopyable` | Leader exited via merge (YES+NO), OTC, or no sell at all. **Uncopyable**: copier holds to settlement; trade is flagged `uncopyable_exit` and counted in the summary. If unresolved, it stays unresolved (no PnL). |

If >20% of a leader's exits are uncopyable, drop the leader
(synthesis §4.5). The summary reports `uncopyable_exits`,
`uncopyable_exit_rate`, and `mirror_sell_trades`.

Output is a one-row summary CSV plus a per-trade CSV, and a console report
with: settled PnL, ROI on bankroll, win rate (settled only), total fees,
total slippage cost, max drawdown, % of PnL from the single best trade,
trades skipped by risk limits, and unresolved trades.

## Risk limits (enforced in `prediction_market_system/risk.py`)

Defaults in `config.yaml` — researched values from the synthesis
(Mimic Trader; Jia et al.; POLBOTS). Tighten them, never loosen them
without a written reason in the backtest notes:

| limit | default | source |
|---|---|---|
| Max per trade | 1% of bankroll | practitioner norm; hard cap 2% |
| Daily loss cap | 3% of bankroll (pauses all legs) | Mimic Trader |
| Max per leader | 5% of bankroll total exposure | Mimic Trader per-trader cap |
| Max per market / per event | 8% of bankroll total exposure | Mimic Trader per-market cap |
| Drawdown pause | 8% from peak (pauses that leg) | Mimic Trader |
| Drawdown pause (per leader, copy leg) | 10% on copied capital | synthesis §4.5 |
| Min bankroll sanity | refuse to run below $50 paper bankroll | — |
| Resolution blackout | never enter within 24h of resolution | Mimic Trader |
| Copy price cap | leader price +5¢ max, FOK only | Jia et al. |

`RiskManager` rejects oversized orders (clamping is **not** silent — the
rejection is logged), tracks daily loss and drawdown, and returns a
`paused` state the engine must respect.

### Kill rules (synthesis §5)

A leg is dead in paper if any fires, on **settled-only PnL after all fees**:
settled PnL ≤ $0 over 50+ settled trades; >50% of PnL from a single trade;
drawdown pause fires twice in one 30-day cycle; copy candidate-to-fill rate
<10%; >20% of copy exits uncopyable; arb leg <5% of detected gaps clear
the gates over 30 days with realised arb PnL ≤ $0; midpoint-only positive
but ask-to-bid (with fees) ≤ $0. Do not revive a dead leg by loosening a gate.

## Fees (see `prediction_market_system/fees.py`)

Snapshots from Oct–Nov 2026 research — **re-check the official fee page
before any real-money decision; fees changed several times in 2026.**

**Polymarket taker fee** (makers pay $0):
`fee = shares × fee_rate × price × (1 − price)`, peaking at 50¢.

| category | fee_rate | fee / 100 shares @ 50¢ |
|---|---|---|
| Crypto | 0.07 | $1.75 |
| Sports / Economics / Culture / Weather / Other | 0.05 | $1.25 |
| Finance / Politics / Tech / Mentions | 0.04 | $1.00 |
| Geopolitics | 0.00 | $0.00 |

**Kalshi taker fee:** `round_up(0.07 × contracts × price × (1 − price))`
(max ~1.75¢/contract at 50¢). Maker = ¼ taker. No settlement fee.

Copier edge, the equation that matters:
`copier_edge = leader_edge − drift − taker_fee − copy_tool_fee`

## Strategies

All strategies implement `BaseStrategy` in
`prediction_market_system/strategies/base.py` and return `Signal`s —
they never place orders themselves.

| strategy | module | idea in one line |
|---|---|---|
| **Unified synthesized** | `strategies/unified.py` | One system, four legs sharing one risk budget: arb 50% / maker 25% / directional 15% / copy 10% (see synthesis §2–§4) |
| Copy-trading | `strategies/copy_trading.py` | Mirror vetted wallets only (scorer: ≥100 settled trades, profit factor ≥1.2, category PnL >0, active ≤30d, not a maker/speed trader, ≤50% concentration), +5¢ cap, FOK only |
| Market-making / scalping | `strategies/market_making.py` | Quote both sides in liquid books (spread ≤2¢, 24h vol ≥1,000, depth covers size); maker-only, inventory-controlled |
| Volume-spike | `strategies/volume_spike.py` | **Liquidity filter only, not a signal**: surge ≥2× + ≥2¢ move + spread <2¢ + OI ≥100 flags a tradeable book; volume alone never decides direction |

### Unified strategy gates (in `strategies/unified.py`)

- **Arb:** net gap ≥2¢ after fees AND gross gap ≥3¢ at mid-price (Synpath);
  both legs fillable at quoted depth at the same instant; combinatorial /
  cross-venue pairs need human-verified identical resolutions. Abstain is
  the default (GTO: 98.6% abstain at $0.05).
- **Maker:** spread ≤2¢, volume ≥1,000, depth within 2¢ covers size;
  post-only; cancel on widening spread / one-sided book.
- **Directional:** pre-recorded model `p` only; edge must exceed fee +
  spread + slippage; never buy <10¢ as a taker; quarter-Kelly, capped at
  1%, trusted only after 50+ settled trades.
- **Copy:** vetted wallets only (see above); fixed 1% per trade.
- **News drift (filter, not a leg):** no taker chase within 5 min of a
  ≥200bp public-information gap — drift is real at mid, negative after
  spread/fees (Angelini & De Angelis).

The volume-spike module was **demoted to a liquidity filter** on the
evidence (volume is past activity, not a direction signal); it is kept
only so other legs can ask whether a book is tradeable at all.

## Modules

```
prediction_market_system/
  config.py            # RiskConfig, BacktestConfig, SynthesisConfig (validated)
  fees.py              # Polymarket + Kalshi fee math (pure functions)
  risk.py              # RiskManager: sizing caps, daily loss, drawdown pause
  paper_engine.py      # PaperPortfolio: simulated fills, positions, settlement, close
  backtester.py        # Replay leader fills at copier prices; settled-only report;
                       # mirror-sell + merge/uncopyable-exit handling
  wallet_vetting.py    # WalletRecord + vet_wallet scorer (0-100, hard gates)
  data/
    polymarket.py      # READ-ONLY Gamma/Data API client (no keys, no trading)
    kalshi_demo.py     # Demo-only Kalshi stub (demo.kalshi.co; TODOs for keys)
  strategies/
    base.py            # Strategy interface + Signal dataclass
    unified.py         # Unified synthesized strategy (4 legs, one risk budget)
    copy_trading.py    # Selective slow copy (vetted wallets only)
    market_making.py   # Maker / liquidity (maker-only, inventory-controlled)
    volume_spike.py    # Volume as liquidity filter only
scripts/
  run_backtest.py      # CLI: paper backtest -> console report + CSVs
examples/
  sample_fills.csv             # 12-row synthetic leader fills (NOT real trades)
  sample_fills_with_exits.csv  # same fills + exit_type / leader_exit_price
tests/
  test_fees.py test_risk.py test_backtester.py test_engine.py test_synthesis.py
```

## Safety rules for this repo

1. Paper-only by default. Any live-trading code must be a separate,
   explicitly reviewed addition — never bolted onto the paper engine.
2. No credentials in code, config, or git history. Demo API keys, if ever
   added, go in environment variables only.
3. No seed phrases / private keys. No legitimate tool needs them.
4. No geo-evasion. No VPN, proxy, or frontend workaround to access a
   restricted venue.
5. Settled-only scoring. Never report unrealised marks as PnL.
6. Every backtest result must record its inputs (drift, fees, filters,
   date range) alongside the numbers, or it is not reproducible.

## TODO (after the v0.2 synthesis)

- [x] Replace placeholder thresholds with researched values.
- [x] Add a wallet-vetting scorer (settled PnL, sample size ≥100, category
      PnL, profit factor ≥1.2, market-maker detection, still-active ≤30d,
      concentration ≤50%).
- [x] Add merge-exit / uncopyable-exit handling to the backtester.
- [x] Add the unified strategy module (4 legs, one risk budget).
- [x] Decide on the placeholder strategies: volume-spike demoted to a
      liquidity filter; copy/maker kept with researched gates.
- [ ] Wire Kalshi demo client to the real demo API (keys via env vars).
- [ ] Add a paper-trading journal (per-trade reasoning + slippage log).
- [ ] Run the §7 falsification test on real (public, read-only) replay data:
      arb at executable depth, directional at copier prices, copy with
      merge exits counted — 50+ settled trades per leg, out-of-sample.
