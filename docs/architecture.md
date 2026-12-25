# Architecture

How the pieces fit together. The *why* behind each rule is in [`SPEC.md`](SPEC.md); the build history
and results are in [`progress.md`](progress.md).

## Services

Everything runs in Docker Compose on one host, from one image (`walkforward:prod`), with a separate
`agent` image for the research agent. Each service writes files; none calls another.

| Service | Command | Does | Writes |
|---|---|---|---|
| `runner` | `wf paper` | Paper trading: every sleeve's decisions, orders, fills, reconciliation, end of day (up to 6 challengers scored, `paper.max_challengers`; promotion gates), daily review, weekly digest; on a month's last session the stock universe and the comparison of paper fills with the cost model | `data/live/`, `logs/`, `reports/review/`, `reports/costs/`, `data/research/context/`, `data/universe/`, `data/costs/` |
| `collector` | `wf collect` | Every evening the day's IEX minute bars and the market snapshot; recording live IEX bars and quotes is switched off (`live_data`) | `data/collected/`, `data/bars/` |
| `retrainer` | `wf retrain --scheduled` | Monthly retraining of the models in `retrain.configs` (first Saturday; none at present, the service runs on for its other jobs); nightly refresh of news, earnings, asset flags, Treasury bill rates and sampled spreads (21:30, weekdays); the agent's nightly research snapshot (02:00); the merge of the agent's registry (at the start and every hour at minute 50, `agent/merge.py`); the encrypted backup (18:15, weekdays and Sunday; built, off until set up, [`runbook.md`](runbook.md)) | `experiments/`, `data/news/`, `data/earnings/`, `data/reference/`, `data/costs/spreads_sip/`, `data/research/` |
| `agent` + `agent-proxy` | `wf agent run --scheduled` | The research sessions, Sunday, Monday, Wednesday and Thursday evenings (Claude Code, headless) behind an egress allowlist | a clone of the repo, branches and pull requests, its trials (`experiments/agent/`) |
| `dashboard` | `streamlit run …/dashboard.py` | The read-only UI | nothing |

All times are US Eastern; the schedule is in the README.

## Data flow

```
Alpaca (REST, websocket) ──► data/bars, data/actions, data/universe   (BarCache: point-in-time, offline in research)
                         └─► data/collected (collector: snapshots; live bars and quotes only if switched on)
                         └─► data/news (wf news fetch: monthly parquet by created_at; NewsStore.read(as_of) offline)
                         └─► data/universe/us_broad (wf universe broad: mid and small-cap bands, dead tickers and how
                             they ended; a run reads a band with `symbols: us_broad:mid`)
SEC EDGAR (submissions) ──► data/earnings (wf earnings fetch: 8-K Item 2.02 by acceptance time; EarningsStore.read(as_of))
                         └─► data/earnings_broad (wf earnings broad: the same for mid/small caps and delisted tickers, separate)
historical SIP quotes, SEC Form 4, option quotes ──► data/quote_sample*, data/insiders, data/options and others
                             (one-off study data, made by the scripts in docs/research_journal/scripts/)
retrainer, 21:30 ET weekdays ──► nightly news (current month) + earnings refresh, then (configs/data_refresh.yaml)
                         ├─► data/reference/assets_daily (Alpaca's asset flags, one dated file a day)
                         ├─► data/reference/bill_rates.parquet (US Treasury bill rates, for main tests against cash)
                         └─► data/costs/spreads_sip (sampled full-market quotes, for the cost report)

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
experiments/agent (its own registry and runs) ◄──► agent
registries, data/live, logs, agent/, small datasets ──► retrainer, 18:15 ET ──► one encrypted file in the backup folder
                         └─► data/backup/state.json (row counts, age) ──► runner, 20:30: alert if too old   (off until set up)
experiments/agent/registry.db ◄── retrainer, hourly ──► experiments/registry.db            (new trials in; what it may know out)
```

## Packages

| Package | Role |
|---|---|
| `walkforward/data` | Data sources, the bar cache, corrections of wrong vendor closes (`close_fixes`), calendar, corporate actions and those Alpaca doesn't list (`added_actions`), universe, the broad universe (`broad_universe` rules, `broad` pipeline, `endings` for tickers that stop trading, `broad_cli`, `sources/listings`), collector, the news cache (`news`, `news_cli`, `sources/news`), earnings filings (`earnings`, `earnings_cli`, `sources/sec`; for mid and small caps `cik_map`, `earnings_broad`, `earnings_broad_cli`, `sources/sec_archive`), the nightly refresh (`refresh`), the daily asset flags (`asset_flags`), Treasury bill rates (`sources/treasury`) |
| `walkforward/engine` | The backtester: clock, `DataView` (raises on future access), broker, costs (flat, or `TieredCostModel` by liquidity and price), portfolio; settles positions in tickers that stopped trading |
| `walkforward/strategies` | Baseline strategies, variants of the reversal (`xs_reversal_*`), `earnings_drift`, rules traded only at the close (`xs_reversal_moc`, `earnings_drift_moc`, and `short_term_momentum` and `range_breakout` on the shared `close_book`), overnight, calendar and time-of-day rules, `weakest_funds` (yesterday's weakest sector and industry funds), `opening_gap` (gap-and-go, gap reversal), `regime_gate` (`gated_<name>` wraps any strategy), the model strategies (`model_strategy` for research, `live_model` for the model sleeve), cash |
| `walkforward/events` | The opening scan (`opening`, `scan`, `store`) and gaps relative to the market and the sector (`relative`) |
| `walkforward/features`, `labels`, `models` | Feature families and store, causal daily regime signals (`regime_daily`), labels net of cost, training, forward shadows, retraining |
| `walkforward/research` | Runner, walk-forward, purged CV, metrics, robustness, deflated Sharpe, registry, holdout evaluator, intraday entries for daily signals (`intraday_entry`), phase averages (`phases`), how often luck clears a study's bars (`placebo`), day trades on a settled-cash account at costs by time of day (`intraday_costs`), spread measures from quotes (`spread_estimates`), the post-hoc trade-state diagnostic (`trade_state`) |
| `walkforward/costs` | Fills, quoted spreads (`nbbo`: sampled full-market quotes; `quotes`: recorded IEX quotes), comparison with the cost model, break-even |
| `walkforward/live` | Paper trading: order manager (a state machine in SQLite), risk checks, reconciliation, runner, scheduler, shadows, promotion |
| `walkforward/monitoring` | Alerts, heartbeat, daily review, weekly digest, the dashboard (`dashboard_data` reads what the pipelines write, `dashboard_research` reads the journal, the roadmap and the registry, `dashboard_charts` draws, `dashboard` lays out pages) |
| `walkforward/agent` | The research agent's snapshot, its own repo clone, launcher, settings and budget gate |
| `walkforward/backup` | Encrypted backups: `crypt` (password, sealed chunks), `databases` (SQLite copies, row counts), `archive` (file and manifest), `job` (contents, retention), `state` (age), `limit` (own process, time limit), `restore` |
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
- **One side opens a database.** SQLite locks don't cross the mount between Windows and the containers. Enforced since 2026-12-22 (`data/container.py`): outside a container
  offline work reads a private copy of the manifest, downloads are refused while a service's heartbeat is fresh, and `wf paper` with its order databases is refused (`halt` and `health` work
  everywhere). Not covered yet: `docs/ideas_backlog.md`, "Data and engineering, open".
- **Missed jobs are alerted, not caught up** (`live/jobs.py`). Each job has a latest start, 09:27 ET for the orders and 20:00 for the evening jobs.
  At startup the runner checks today's orders, fill check, decision and end of day. A missed decision can be made by hand until 20:00 (`wf paper decide`), never a second time.
  A decision or end of day that never ran is alerted once per session (`missed session`), from 20:00 or when the computer is back. The next evening's job makes a missed decision up.
  Late daily bars are asked for again until the end of the next session's day, by the retries, by `paper decide` and by later reads; partly missing bars raise a warning, and the sleeve still decides.
- **Orders first, then state** (`live/runner.py`). A decision's orders are stored before the strategy's state, and the last tick comes after both. A restart alone completes nothing: it only alerts that the decision is missing. Repeating the decision (`wf paper decide` until 20:00) completes the basket and cancels orders of the first try that it no longer wants. Without that, the stored part goes out at 09:20. For each stock only the newest decision's unsent orders are sent. An order that a missed morning left unsent is repriced at the next evening's close (from version 791ee63 on); a purchase goes out at most one session late. Without a bar that evening, or with a close outside 0.75 to 1.33 times the old one (perhaps a split), nothing is repriced: a purchase is dropped, an exit keeps its old limit and a critical alert names it. Before sending, `CacheData.share_changes` asks Alpaca directly for splits and new symbols (from version 791ee63 on): the action store asks only once for each day, so a split entered later would stay hidden. A forced holding-limit exit replaces the strategy's order in that stock, unless that already closes the whole position at the market. Intraday sleeves save the state first: a broker error in the middle must not lose their entry times.
- **Unhealthy means shown, not restarted.** Compose restarts a crashed service; one whose heartbeat is old, or more than 60 seconds in the future, is only marked unhealthy.
  A service has one worker, so a long job beats itself (`JobBeat`), but only after a step done: a request answered, a file stored or read. A job that hangs, or runs past its stall limit, turns the service unhealthy. This holds for the runner, the collector and (built 2026-12-23) the retrainer.
  The backup is the exception: it runs in a process of its own that can't be watched from outside, so the retrainer beats while it waits, and a hanging one is stopped and alerted after its time limit (90 minutes).
- **Every variant tried is counted** (diagnostic reruns and benchmarks are logged, not counted). Runs go through `research/runner.py` into the registry, so the deflated
  Sharpe knows how much was tried. The count is a lower bound: at least one engine run was never logged.
  The deflated Sharpe is a label: nothing is blocked by it.
- **One main test a study** (SPEC §7.2, [proposal](multiple_testing_proposal.md)). A person registers it before it runs and pays from a yearly error budget; everything else is exploration and never a pass. The test removes exposure to SPY and to long Treasury bonds (TLT), asks for more than always holding the same positions would earn (`research/holding.py`, a comparison made after the run from its own fills; built 2026-12-23) and adds a declared largest loss for rules with capped gains; whether that declaration is right, only the audit before a merge can check. Only a fixed strategy config tested with
  `wf backtest --study` can lead to a promotion, after one look at its first 252 forward sessions since the pass (SPEC §8.3). A config gets that look once, under any name or start date.
- **The holdout is the human's.** Research ends at the cutoff (today minus six months); the agent's data
  is cut there physically (`data/research/`). What exists there follows from what was known by the cutoff (deployed; first full run on 2026-12-22 checked, nothing after the cutoff found). The agent sees only its
  own results (`experiments/agent/`), not the main `experiments/` and `logs/`. Small gaps remain (SPEC §9.4).
- **Half of the mid and small caps are kept for main tests** (`data/reserve.py`, SPEC §9.4). A fixed hash of the company number decides. The agent's snapshot leaves the reserved companies out.
  On the host it is a rule, not a barrier: scripts skip them through a helper (`OpenHalf`), and `wf backtest` on a `us_broad` band still sees both halves. It protects nothing market-wide.
- **Train the way you trade.** Live features are computed by the training code; a nightly parity check compares them.
  It counts every difference and alerts only on those that matter (SPEC §3.5).
- **The simulated copy of a sleeve must pay what the market would charge** (SPEC §8.2). On IEX minute bars it prices orders against the whole market's estimated volume, not the small share IEX sees.
  For daily sleeves the overnight move is shown apart from the fill against the open: only the second can be a cost.
- **Protected paths** (`walkforward/tooling/protected_paths.py`): engine, metrics, evaluator, how runs are
  judged and counted, the model shadows' record, the backups, the costs, `live/`, promotion gates, `configs/system.yaml`, CI and the agent's own
  guardrails. CI fails any agent pull request that touches them.
- **Live trading is a human action.** Nothing in code or UI can enable it, approve a version or change live limits.
- **The UI only reads.** The dashboard gets no secrets and mounts every folder read-only. It opens the registry over a read-only SQLite connection, so it cannot change it.
