# Architecture

How the pieces fit together. The *why* behind each rule is in [`SPEC.md`](SPEC.md); the build history
and results are in [`progress.md`](progress.md).

## Services

Everything runs in Docker Compose on one host, from one image (`walkforward:prod`), with a separate
`agent` image for the research agent. Each service writes files; none calls another.

| Service | Command | Does | Writes |
|---|---|---|---|
| `runner` | `wf paper` | Paper trading: every sleeve's decisions, orders, fills, reconciliation, end of day (up to 6 challengers scored, `paper.max_challengers`; promotion gates), daily review, weekly digest; on a month's last session the stock universe and the cost calibration | `data/live/`, `logs/`, `reports/review/`, `reports/costs/`, `data/research/context/`, `data/universe/`, `data/costs/` |
| `collector` | `wf collect` | Live IEX bars and quotes over the websocket; end-of-day integrity check and market snapshot | `data/collected/`, `data/bars/` |
| `retrainer` | `wf retrain --scheduled` | Monthly model retraining (first Saturday; skipped while the training window is unchanged); nightly news and earnings refresh (21:30, weekdays); the agent's nightly research snapshot (02:00) | `experiments/`, `data/news/`, `data/earnings/`, `data/research/` |
| `agent` + `agent-proxy` | `wf agent run --scheduled` | The research sessions, Wednesday and Sunday evenings (Sunday, Monday, Wednesday and Thursday: built, waiting for merge and deployment) (Claude Code, headless) behind an egress allowlist | a clone of the repo, branches and pull requests |
| `dashboard` | `streamlit run …/dashboard.py` | The read-only UI | nothing |

All times are US Eastern; the schedule is in the README.

## Data flow

```
Alpaca (REST, websocket) ──► data/bars, data/actions, data/universe   (BarCache: point-in-time, offline in research)
                         └─► data/collected (collector: live bars, quotes, snapshots)
                         └─► data/news (wf news fetch: monthly parquet by created_at; NewsStore.read(as_of) offline)
                         └─► data/universe/us_broad (wf universe broad: mid and small-cap bands, dead tickers and how
                             they ended; a run reads a band with `symbols: us_broad:mid`)
SEC EDGAR (submissions) ──► data/earnings (wf earnings fetch: 8-K Item 2.02 by acceptance time; EarningsStore.read(as_of))
                         └─► data/earnings_broad (wf earnings broad: the same for mid/small caps and delisted tickers, separate)
historical SIP quotes, SEC Form 4, option quotes ──► data/quote_sample*, data/insiders, data/options and others
                             (one-off study data, made by the scripts in docs/research_journal/scripts/)
retrainer, 21:30 ET weekdays ──► nightly news (current month) + earnings refresh (configs/data_refresh.yaml)

data/  ──► research (wf backtest / wf run / wf train)   ──► experiments/registry.db  (every run and trial counted)
                                                         └─► experiments/models/<version>/  (saved models)
data/  ──► wf events scan ──► data/features/events/  (the opening scan; event runs read it)

configs/ + experiments/ ──► runner ──► Alpaca paper accounts (one per sleeve: xs_reversal_long, orb_probe, model_sleeve,
                                       muni_new_year)
                                   └─► data/live/<sleeve>/  (oms.sqlite: orders, transitions, fills; equity.jsonl;
                                                             signals/; tracking/)
                                   └─► logs/alerts.log ──► Discord

data/live, data/collected, data/research, data/features/events,
logs, experiments, reports, docs ──► dashboard (read-only)
data/research (cut at the research cutoff) ──► agent ──► pull requests (a human merges)
```

## Packages

| Package | Role |
|---|---|
| `walkforward/data` | Data sources, the bar cache, corrections of wrong vendor closes (`close_fixes`), calendar, corporate actions, universe, the broad universe (`broad_universe` rules, `broad` pipeline, `endings` for tickers that stop trading, `broad_cli`, `sources/listings`), collector, the news cache (`news`, `news_cli`, `sources/news`), earnings filings (`earnings`, `earnings_cli`, `sources/sec`; for mid and small caps `cik_map`, `earnings_broad`, `earnings_broad_cli`, `sources/sec_archive`), the nightly refresh (`refresh`) |
| `walkforward/engine` | The backtester: clock, `DataView` (raises on future access), broker, costs (flat, or `TieredCostModel` by liquidity and price), portfolio; settles positions in tickers that stopped trading |
| `walkforward/strategies` | Baseline strategies, variants of the reversal (`xs_reversal_*`), `earnings_drift`, rules traded only at the close (`xs_reversal_moc`, `earnings_drift_moc`, and `short_term_momentum` and `range_breakout` on the shared `close_book`), overnight, calendar and time-of-day rules, `weakest_funds` (yesterday's weakest sector and industry funds), `opening_gap` (gap-and-go, gap reversal), `regime_gate` (`gated_<name>` wraps any strategy), the model strategies (`model_strategy` for research, `live_model` for the model sleeve), cash |
| `walkforward/events` | The opening scan (`opening`, `scan`, `store`) and gaps relative to the market and the sector (`relative`) |
| `walkforward/features`, `labels`, `models` | Feature families and store, causal daily regime signals (`regime_daily`), labels net of cost, training, forward shadows, retraining |
| `walkforward/research` | Runner, walk-forward, purged CV, metrics, robustness, deflated Sharpe, registry, holdout evaluator, intraday entries for daily signals (`intraday_entry`), phase averages (`phases`), day trades on a settled-cash account at costs by time of day (`intraday_costs`), spread measures from quotes (`spread_estimates`), the post-hoc trade-state diagnostic (`trade_state`) |
| `walkforward/costs` | Fills, quoted spreads, cost calibration, break-even |
| `walkforward/live` | Paper trading: order manager (a state machine in SQLite), risk checks, reconciliation, runner, scheduler, shadows, promotion |
| `walkforward/monitoring` | Alerts, heartbeat, daily review, weekly digest, the dashboard (`dashboard_data` reads what the pipelines write, `dashboard_research` reads the journal, the roadmap and the registry, `dashboard_charts` draws, `dashboard` lays out pages) |
| `walkforward/agent` | The research agent's snapshot, its own repo clone, launcher, settings and budget gate |
| `walkforward/reports`, `tooling` | HTML run reports; protected paths and the tracked-files check |

## Invariants

- **No lookahead.** Strategies see the market only through `DataView`; fills happen at the next bar or later.
  News is known at its `created_at` only (`NewsStore.read(as_of=t)` returns `created_at <= t`); `updated_at`
  (last edit) never gates anything. `data/news/` is not cut at the research cutoff: research must pass an
  `as_of` at or before it, and the agent's snapshot (`data/research/`) does not include news yet.
  Earnings filings are known at EDGAR's acceptance time (`EarningsStore.read(as_of=t)` returns
  `available_at <= t`) and trade from `tradable_session`, the first open after it; `data/earnings/` is not cut
  at the research cutoff either.
- **Models are pinned.** Sleeves and shadows name an exact model version in `configs/`; retraining changes nothing until a person writes the new version there.
- **Sleeves fail alone.** An error in one sleeve is alerted and the others still run. A sleeve that couldn't start tries again before its next job.
- **One side opens a database.** SQLite locks don't cross the mount between Windows and the containers. Built, waiting for merge and deployment (`data/container.py`): outside a container
  offline work reads a private copy of the manifest, downloads are refused while a service's heartbeat is fresh, and `wf paper` with its order databases is refused (`halt` and `health` work
  everywhere). Not covered yet: `docs/ideas_backlog.md`, "Data and engineering, open".
- **Missed jobs are alerted, not caught up** (`live/jobs.py`; built, waiting for merge and deployment). Each job has a latest start, 09:27 ET for the orders and 20:00 for the evening jobs.
  At startup the runner checks today's orders, fill check, decision and end of day. A missed decision can be made by hand until 20:00 (`wf paper decide`), never a second time.
- **Unhealthy means shown, not restarted.** Compose restarts a crashed service; one with an old heartbeat is only marked unhealthy.
- **Every variant tried is counted** (diagnostic reruns and benchmarks are logged, not counted). Runs go through `research/runner.py` into the registry, so the deflated
  Sharpe knows how much was tried. The count is a lower bound: at least one engine run was never logged.
  The deflated Sharpe is a label: nothing is blocked by it. Its approved successor, a yearly error budget, is not built yet ([proposal](multiple_testing_proposal.md)).
- **The holdout is the human's.** Research ends at the cutoff (today minus six months); the agent's data
  is cut there physically (`data/research/`). The running version still shows, through today's asset lists, which stocks disappeared later;
  the fix is built, waiting for merge and deployment, and leaves small gaps (SPEC §9.4).
- **Train the way you trade.** Live features are computed by the training code; a nightly parity check compares them.
- **Protected paths** (`walkforward/tooling/protected_paths.py`): engine, metrics, evaluator, how runs are
  judged and counted, the cost calibration, `live/`, promotion gates, `configs/system.yaml`, CI and the agent's own
  guardrails. CI fails any agent pull request that touches them.
- **Live trading is a human action.** Nothing in code or UI can enable it, approve a version or change live limits.
- **The UI only reads.** The dashboard gets no secrets and mounts every folder read-only. It opens the registry over a read-only SQLite connection, so it cannot change it.
