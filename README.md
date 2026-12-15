# walkforward

[![CI](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml/badge.svg)](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml)

A self-improving short-term trading research system: a from-scratch backtester, its own ML alpha
models, and an AI research agent, all checked against data they've never seen, paper-traded with
fake money, and built to graduate to small real-money trading.

> **Status:** milestone 2 (backtest engine) in review. Data layer and a from-scratch event-driven
> backtester are built; no strategies beyond the buy-and-hold benchmark yet. See [`docs/progress.md`](docs/progress.md)
> and the full spec in [`docs/SPEC.md`](docs/SPEC.md).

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
