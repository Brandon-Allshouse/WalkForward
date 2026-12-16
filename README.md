# walkforward

[![CI](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml/badge.svg)](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml)

A self-improving short-term trading research system: a from-scratch backtester, its own ML alpha
models, and an AI research agent, all checked against data they've never seen, paper-traded with
fake money, and built to graduate to small real-money trading.

> **Status:** milestone 5 (own models) built, first results in, no model passing yet; paper trading (milestone 4) running daily. Data layer, a from-scratch event-driven
> backtester, baseline strategies, evaluation (robustness, deflated Sharpe, registry, reports) and now
> paper trading: an order management system, pre-trade risk, reconciliation, a live runner on the
> Alpaca paper account, shadows, alerts and a live data collector. See
> [`docs/progress.md`](docs/progress.md) and the full spec in [`docs/SPEC.md`](docs/SPEC.md).

The question it answers: can a system we build find short-term edges (minutes to 5 days) that
survive costs and hold up on future data, and do it reliably enough to trust with real money?
"No" is a likely and valid answer, and the leaderboard will say so if it is.

## Quick start

Only Docker is required; `make` is a convenience (on Windows: `winget install ezwinports.make`).

```bash
cp .env.example .env        # fill in keys when a milestone needs them
make test                   # ruff + mypy --strict + pytest with coverage, in Docker
docker compose run --rm cli --help
```

Local development (optional) uses [uv](https://docs.astral.sh/uv/):

```bash
uv sync                     # creates .venv with Python 3.12 and dev tools
uv run pytest
uv run pre-commit install   # ruff, mypy and the tracked-files check on every commit
uv run wf --help
```

## Data

Needs `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` (free Alpaca paper account) in `.env`.

```bash
wf fetch --universe core --timeframe 1Day          # 15 core ETFs, daily, full-market (SIP) since 2016
wf fetch --universe core --timeframe 1Min --feed iex   # the live feed's history (from 2018-11)
wf data status                                     # what's cached
wf data quality --universe core --timeframe 1Min   # quality report (no network); exits 1 on errors
wf universe build                                  # monthly point-in-time top-100 stock universe
wf universe show --date 2024-03-01
```

Re-runs fetch only what's missing. Bars are stored raw; split/dividend adjustment is computed on read,
point-in-time (a later split never rewrites earlier prices). In Docker: `docker compose run --rm cli fetch ...`.

## Backtest engine

Event-driven and bar-by-bar, written from scratch. A strategy sees history only up to the current
bar (asking for anything later raises) and its orders fill at the next bar or later, with costs,
volume-capped partial fills, through-the-limit limit fills, and no leverage. Raw prices with real
splits and dividends. Intraday strategies are flattened 5 minutes before each close (half-days
included) and nothing is held more than 5 trading days. Check: buy-and-hold SPY 2016-2026 lands
within 0.13% of SPY's adjusted return.

## Research: baselines and evaluation

```bash
wf backtest -c configs/strategies/rsi2.yaml   # backtest + SPY benchmark + robustness checks + HTML report
wf run -c configs/strategies/rsi2.yaml        # walk-forward: pick parameters per window, stitch the tests
wf compare                                    # leaderboard (latest run per config, failures included)
wf reproduce <run_id>                         # re-run from the stored config; checks it's identical
```

Every run is logged in `experiments/registry.db`; the global trial count feeds the deflated Sharpe.
Research runs stop 6 months before today (the holdout). Each verdict (2x costs, bootstrap, random
entries, one-bar delay, monthly consistency, parameter plateau, deflated Sharpe, beats SPY) is
shown in the report `reports/runs/<run_id>.html`.

### Honest leaderboard (2016-01 to 2026-06, costs on)

| Strategy | Sharpe | Return | Max DD | vs buy & hold SPY (Sharpe 0.90, +338%) |
|---|---|---|---|---|
| Cross-sectional reversal, stocks (walk-forward, from 2018) | 0.67 | +270% | -55% | more return, worse risk; SPY 0.86 / +223% over those years |
| Cross-sectional reversal, stocks | 0.49 | +159% | -48% | behind |
| RSI(2), core ETFs | 0.20 | +9% | -15% | behind |
| Cross-sectional reversal, market-neutral | 0.20 | +18% | -21% | behind |
| Overnight drift, index ETFs | -0.65 | -29% | -31% | gross edge, eaten by costs |
| Opening range breakout, core ETFs | -2.40 | -81% | -82% | no edge; costs |
| VWAP reversion, core ETFs | -6.13 | -98% | -98% | no edge; costs |

None beats buy-and-hold SPY after costs, and all deflated Sharpe ratios are ~0 after 685 trials.
That's the bar milestone 5's own models have to clear. Details in [`docs/progress.md`](docs/progress.md).

## Own models (milestone 5)

Intraday-first: models predict 15-minute, 60-minute and to-the-close returns (net of costs) from 50
features of IEX minute bars (price action, trend, momentum, mean reversion, volatility, volume,
cross-sectional ranks, market breadth, calendar). Every feature has a hand-computed test and a
truncation test (recomputing on data cut at any minute gives identical past values). Validation is
purged, embargoed cross-validation and walk-forward retraining; every training run is a counted trial.

```bash
wf fetch --universe <symbols> --timeframe 1Min --feed iex --start 2020-07-27   # one-off, ~2 h
wf features build --set intraday_v1      # dataset up to the research cutoff (~15 min, resumable)
wf train --config configs/models/ridge_60m.yaml          # walk-forward train + OOS evaluation
wf features ablate --family A --family trend --config configs/models/ridge_15m.yaml   # base trained once
wf market                                 # current regime: trend, vol, breadth, dispersion
```

Results go to `experiments/models/<version>/` and `reports/models/<version>.md`; the registry
records the run, its trials and the model version.

First results (docs/progress.md): the 15-minute models rank stocks with a real and stable signal
(IC +0.019, t 15.5, for the lean price-action/relative/regime model), but the edge is a few basis
points, below the round-trip cost, so no model passes yet. Daily models show no signal beyond
market beta.

## Paper trading

Paper only: the runner talks to Alpaca's paper endpoint and refuses to start if it can see live keys
or `.env.live`. Each **sleeve** (a strategy with its own Alpaca paper account) trades through the same
code live trading will use: the backtest's strategy code on live bars, an order state machine in SQLite
with idempotent order IDs (a retry can never double-submit), an independent risk module that can veto
any order, and reconciliation with the broker at startup, during the day and at the close (a mismatch
halts the sleeve until a human resumes it). Sleeves: the cross-sectional reversal champion (daily,
opening-auction orders) and an intraday execution probe (ORB on the core ETFs, needs a second paper
account in `ALPACA_INTRADAY_API_KEY`/`ALPACA_INTRADAY_SECRET_KEY`) that records real minute-level fills.
Each evening: shadows (strategies run on the forward data without orders), paper-vs-simulated tracking,
a feature-parity check and a summary to Discord/Telegram (`DISCORD_WEBHOOK_URL` in `.env`).

```bash
wf paper check                 # read-only: keys, equity, positions for each sleeve
wf paper                       # run the service on the market-hours schedule (or: make runner-up)
wf collect                     # live IEX bars + quotes recorder (or: make collect-up)
wf paper status                # halts, kill switch, heartbeat, positions
wf paper halt                  # kill switch (STOP file); wf paper resume <sleeve> to undo
wf paper flatten <sleeve>      # close everything now
wf alerts test                 # test message to the alert channels
```

## Ground rules

No lookahead, costs always on, forward data is the final judge, the agent never sees the holdout,
every trial is counted. See SPEC §2.

## Local-only files (never committed)

These hold the research agent's instructions and settings and are deliberately git-ignored
(SPEC §12.7); a pre-commit hook and CI fail if one is ever tracked. Keep a private backup.

| Path | What it is | Recreate from |
|---|---|---|
| `CLAUDE.md` | Short summary of the ground rules, protected paths and testing rules for Claude Code sessions | SPEC §2, §9.4, §13 |
| `agent/AGENT.md` | The research agent's standing instructions | SPEC §9.3 (milestone 7) |
| `agent/settings.json` | Claude Code permission/deny rules for the agent | SPEC §9.4 (milestone 7) |
| `agent/prompts/` | Weekly research and triage prompts | SPEC §9.2 (milestone 7) |
| `.env` | Paper-trading and data API keys | `.env.example` |

`.env.live` and `live_approval.yaml` exist only on the live host and are created by a human (SPEC §12).

## License

MIT
