# Architecture

How the pieces fit together. The *why* behind each rule is in [`SPEC.md`](SPEC.md); the build history
and results are in [`progress.md`](progress.md).

## Services

Everything runs in Docker Compose on one host, from one image (`walkforward:prod`), with a separate
`agent` image for the research agent. Each service writes files; none calls another.

| Service | Command | Does | Writes |
|---|---|---|---|
| `runner` | `wf paper` | Paper trading: every sleeve's decisions, orders, fills, reconciliation, end of day, daily review, weekly digest | `data/live/`, `logs/`, `reports/review/`, `data/research/context/` |
| `collector` | `wf collect` | Live IEX bars and quotes over the websocket; end-of-day integrity check and market snapshot | `data/collected/`, `data/bars/` |
| `retrainer` | `wf retrain --scheduled` | Monthly model retraining (first Saturday); the agent's nightly research snapshot (02:00) | `experiments/`, `data/research/` |
| `agent` + `agent-proxy` | `wf agent run --scheduled` | The weekly research session (Claude Code, headless) behind an egress allowlist | a clone of the repo, branches and pull requests |
| `dashboard` | `streamlit run …/dashboard.py` | The read-only UI | nothing |

All times are US Eastern; the schedule is in the README.

## Data flow

```
Alpaca (REST, websocket) ──► data/bars, data/actions, data/universe   (BarCache: point-in-time, offline in research)
                         └─► data/collected (collector: live bars, quotes, snapshots)

data/  ──► research (wf backtest / wf run / wf models)  ──► experiments/registry.db  (every run and trial counted)
                                                         └─► experiments/models/<version>/  (saved models)

configs/ + experiments/ ──► runner ──► Alpaca paper accounts (one per sleeve: champion, ORB probe, model)
                                   └─► data/live/<sleeve>/  (oms.sqlite: orders, transitions, fills; equity.jsonl;
                                                             signals/; tracking/)
                                   └─► logs/alerts.log ──► Discord

data/live, logs, experiments, reports, docs ──► dashboard (read-only)
data/research (cut at the research cutoff) ──► agent ──► pull requests (a human merges)
```

## Packages

| Package | Role |
|---|---|
| `walkforward/data` | Data sources, the bar cache, calendar, corporate actions, universe, collector |
| `walkforward/engine` | The backtester: clock, `DataView` (raises on future access), broker, costs, portfolio |
| `walkforward/strategies` | Baseline strategies, the model strategies, cash |
| `walkforward/features`, `labels`, `models` | Feature families and store, labels net of cost, training, forward shadows, retraining |
| `walkforward/research` | Runner, walk-forward, purged CV, metrics, robustness, deflated Sharpe, registry, holdout evaluator |
| `walkforward/costs` | Fills, quoted spreads, cost calibration, break-even |
| `walkforward/live` | Paper trading: order manager (a state machine in SQLite), risk checks, reconciliation, runner, scheduler, shadows, promotion |
| `walkforward/monitoring` | Alerts, heartbeat, daily review, weekly digest, the dashboard (`dashboard_data` reads, `dashboard_charts` draws, `dashboard` lays out pages) |
| `walkforward/agent` | The research agent's snapshot, launcher, settings and budget gate |

## Invariants

- **No lookahead.** Strategies see the market only through `DataView`; fills happen at the next bar or later.
- **Every backtest is counted.** Runs go through `research/runner.py` into the registry, so the deflated
  Sharpe always knows the true trial count.
- **The holdout is the human's.** Research ends at the cutoff (today minus six months); the agent's data
  is cut there physically (`data/research/`).
- **Train the way you trade.** Live features are computed by the training code; a nightly parity check compares them.
- **Protected paths** (`walkforward/tooling/protected_paths.py`): engine, metrics, evaluator, `live/`,
  promotion gates, CI and the agent's own guardrails. CI fails any agent pull request that touches them.
- **Live trading is a human action.** Nothing in code or UI can enable it, approve a version or change live limits.
- **The UI only reads.** The dashboard gets no secrets and mounts every folder read-only.
