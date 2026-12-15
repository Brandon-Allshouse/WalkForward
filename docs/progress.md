# Progress

## Milestone 0: repo setup (2026-12-15)

### Built
- `.gitignore` per SPEC §12.7, committed with the spec before any code. **Spec change:** the
  data/output rules are anchored to the root (`/data/`, `/models/`, `/reports/`, ...); unanchored, they
  would also have ignored the `walkforward/data`, `walkforward/models` and `walkforward/reports`
  source packages. §12.7 updated to match.
- `.gitattributes` forcing LF line endings (Windows checkouts, Docker builds).
- `walkforward.tooling.tracked_files`: fails if git tracks any Claude/agent file or secret. Runs as a
  pre-commit hook and as the first CI job. Its "claude" match is case-insensitive (stricter than
  `.gitignore`).
- `walkforward.tooling.protected_paths`: fails agent PRs (`agent/*` branches) that touch protected
  paths (SPEC §9.4), diffing with `--no-renames` so moving a protected file out of place is caught.
  Runs in `.github/workflows/protected-paths.yml`. Beyond the spec's list it also protects
  `walkforward/agent/`, `walkforward/tooling/`, `configs/system.yaml` (holds the agent budget),
  `pyproject.toml` (holds the coverage threshold), `uv.lock`, `Dockerfile`, `docker-compose.yml`
  and `.pre-commit-config.yaml`.
- Full package skeleton from SPEC §16. Unbuilt modules are docstring-only stubs naming their milestone.
- `walkforward.config`: pydantic models for `configs/system.yaml` (universe, live data cap, portfolio
  limits, agent cost caps, evaluator budget); unknown keys rejected; configs frozen; `config_hash`
  for run IDs. Validation enforces no leverage, max 5-day holds and per-run caps ≤ monthly budget.
- `wf` CLI (typer): `--version`, `wf config check`, and every SPEC §15 command registered as a stub
  that exits 2 with its milestone.
- `tests/test_layout.py` enforces "every module with code has a matching test file".
- `pyproject.toml` + `uv.lock` (Python ≥ 3.11; `.python-version` 3.12), ruff, `mypy --strict`
  (pydantic plugin), pytest with branch coverage ≥ 90% and warnings as errors.
- Multi-stage `Dockerfile` (`dev`, `prod`, `agent`), base images pinned by digest, non-root user,
  `TZ=America/New_York`. `docker-compose.yml` with all SPEC §14 services, `Makefile`, `.dockerignore`.
- CI: tracked-files check, ruff, mypy, pytest on 3.11 and 3.12, Docker builds (dev runs the suite
  with networking disabled; prod smoke test; agent build).
- README stub, MIT license, `.env.example`, local `CLAUDE.md` (git-ignored).

### Dependency note
- Added `pyyaml` (+ `types-pyyaml` for mypy), which the spec's list doesn't name but its
  "YAML configs validated with pydantic" rule requires.

### Results
- `make test` (Docker, dev image, no network): ruff clean, `mypy --strict` clean on 111 files,
  117 passed / 1 skipped (the repo self-check, which needs `.git`; it runs on the host and in CI),
  **coverage 100%** lines+branches (207 statements, 50 branches).
- Host, Python 3.12 and 3.11: 118 passed, 100% coverage. `pre-commit run --all-files` passes.
- `prod` image: runs as non-root `wf`, `wf config check` ok. `agent` image: Claude Code CLI, gh,
  Node 20, git present. `docker compose config` valid.
- `git ls-files`: 133 files, none matching the Claude/agent/secret patterns.
- CI green on GitHub after the repo was converted from git's SHA-256 object format to SHA-1
  (`actions/checkout` can't fetch SHA-256 commits); `init.defaultObjectFormat=sha1` set globally.

### Deferred / decisions
- Long-running services (`collector`, `runner`, `evaluator`, `retrainer`, `dashboard`) sit behind
  the `services` compose profile until their milestone, so `docker compose up` doesn't crash-loop
  placeholders. `runner-live` is behind `live`; `agent` behind `agent`.
- Agent container network restriction and its own git clone: milestone 7.
- Coverage badge needs an external service (e.g. Codecov account); CI badge only for now. CI uploads
  `coverage.xml` as an artifact.

### GitHub settings
- Branch protection on `main` is on: PRs required, all CI jobs and `protected-paths` required,
  no force-pushes or deletions. Admins can bypass in an emergency; the agent's token can't.
- Follow-up PR: `.env.example` must have blank secret values (tracked-files check reads the staged
  file); GitHub Actions bumped to their Node 24 releases.

## Milestone 1: data (2026-12-15)

### Built
- **Calendar** (`data/calendar.py`): NYSE sessions, holidays, half-days and one-off closures from
  `pandas_market_calendars`, offline; bar start times per session; "last final session" (closed at
  least 16 minutes ago); regular-hours mask.
- **Bar schema** (`data/bars.py`): `[timestamp, symbol]` UTC index, float columns, normalization,
  daily bars stamped at midnight New York.
- **Sources** (`data/sources/`): Alpaca bars, corporate actions and asset lists over plain HTTP
  (httpx) with a 190/min rate limiter, retries with backoff (429, 5xx, network) and page-token
  paging, every page counted; free-plan SIP 15-minute delay enforced. yfinance daily fallback
  (separate dataset; its closes are split-adjusted). Wikipedia S&P 500 changes and NASDAQ Trader
  symbol directory parsers (stdlib HTML parsing, generic User-Agent).
- **Cache** (`data/cache.py`, `data/manifest.py`): `get_bars(symbols, start, end, timeframe)` per
  §3.4; fetches only missing sessions (empty sessions recorded too, so re-runs make 0 calls);
  symbols with the same gaps share requests; intraday requests chunked by month; atomic writes;
  SHA-256 per file for snapshot hashes; disk budget checked before fetching; `offline=True` never
  touches the network.
- **Adjustment** (`data/adjustments.py`, `data/corporate_actions.py`): raw bars plus corporate
  actions; split/dividend factors computed on read, point-in-time via `as_of`.
- **Quality report** (`data/quality.py`, `wf data quality`): errors for bad prices, duplicates,
  missing sessions and unexplained jumps; warnings for missing intraday bars and late starts;
  allowlist with reasons; Markdown and JSON reports.
- **Universe** (`data/symbols.py`, `data/universe.py`, `wf universe build|show`): candidates from
  Alpaca active+inactive assets plus S&P 500 removals since 2016, minus ETFs/funds and non-common
  issues; monthly top 100 by 20-day average dollar volume decided on the prior session; $10 raw-price
  and 60-session filters; daily corporate-action exclusion via `tradable_on`.
- **Secrets** (`walkforward/secrets.py`): keys from `.env`/environment as `SecretStr`; never printed.
- **CLI**: `wf fetch`, `wf data status`, `wf data quality`, `wf universe build`, `wf universe show`.

### Decisions and spec changes (SPEC updated)
- **Cache layout** `bars/<feed>/<timeframe>/symbol=<SYM>/<YYYY-MM|all>.parquet` instead of
  date/symbol (§3.2's layout would mean ~34k tiny files for minute data and millions for the
  universe's daily data). The collector (milestone 4) keeps date/symbol for its daily recordings.
- **Adjust on read, not Alpaca's `adjustment=all`:** cached adjusted bars go stale at every new
  split, and Alpaca adjusts relative to today, leaking future splits into past prices. Our factors
  match Alpaca's to within 0.2% across AAPL's 2020 4:1 split (integration test).
- **IEX history starts 2018-11-01 for daily bars and 2020-07-27 for minute bars** (probed),
  recorded in `data.history_start`; sessions before a feed's start count as unavailable.
- **Survivorship:** Alpaca's inactive list misses delisted names like TWTR, ATVI, SIVB, FRC, but
  serves their bars by symbol, so S&P 500 removals since 2016 are added to the candidate pool.
- **Renames:** Alpaca serves a renamed company's history under its current ticker (FB history is
  under META), so a renamed company appears under its current ticker throughout.
- **Quality allowlist** entries are scoped to a dataset and may use `*` for market-wide gaps.
- **Quality report** checks one symbol at a time so memory stays bounded for minute data.
- **Corporate-action exclusion** is a daily check (`tradable_on`), not only at the monthly rebalance.
- **UI requirements** added to the spec at your request (§11.1): design standard, 15 pages, safety
  rules, tests; built in milestone 8.
- Ruff: `PLR0917` (too many positional parameters) disabled project-wide; long lines and many
  returns allowed in `tests/` for literal API fixtures. mypy ignores missing types only for
  `yfinance` and `pandas_market_calendars` (no type information shipped).

### Known limitations
- Spin-offs are flagged but not price-adjusted (needs the spun-off company's price).
- A ticker reused by a different company later could mix two companies' histories under one symbol;
  rare among top-100 names, not yet detected.
- Delisted small/mid caps that were never in the S&P 500 and aren't in Alpaca's inactive list are
  still missing; they rarely reach the top 100 by dollar volume.
- Universe starts April 2016 (60 sessions of history needed from the 2016 data start).

### Results
- **Tests:** 265 passed (host, 3.12 and 3.11), 263 + 2 expected skips in Docker with networking
  off; **coverage 99.5%** lines+branches; ruff and `mypy --strict` clean (144 files); 3 live
  integration tests pass (`pytest -m integration --no-cov`).
- **Real fetch** (core ETFs; Alpaca free plan):

  | dataset | range | bars | API calls | time | size |
  |---|---|---|---|---|---|
  | sip/1Day (core) | 2016-01-04..2026-12-14 | 41,295 | 5 | seconds | 2.2 MB |
  | sip/1Min | 2016-01-04..2026-12-14 | 21,077,749 | 2,173 | 11.7 min | 710 MB |
  | iex/1Min | 2020-07-27..2026-12-14 | 7,296,195 | 787 | 4.5 min | 207 MB |
  | sip/1Day (6,819 universe candidates) | 2016..2026 | 12.1 M | 1,372 incl. actions | 8.8 min | 577 MB |

- **Re-runs hit only the cache:** every fetch and `wf universe build` re-run made 0 API calls.
- **Quality reports** (`reports/quality/`):
  - sip/1Day core: CLEAN, 0 errors, 0 warnings.
  - sip/1Min core: CLEAN, 0 errors; 15 warnings (missing minutes), including the real 14-minute
    market-wide circuit-breaker halts on 2020-03-09/12/16/18.
  - iex/1Min core: CLEAN, 0 errors, 15 allowed, 30 warnings. Allowed: Alpaca's IEX minute history
    has no bars at all on 2025-03-10 (re-queried; SIP and IEX daily exist), allowlisted with that
    reason. Warnings: IEX minute data starts 2020-07-27 (not 2018-11, which is IEX daily only),
    and quiet minutes (IEX is one exchange; also a partial gap on 2024-12-23).
- **Universe:** 6,804 candidates (of 33,616 Alpaca assets: 17,458 OTC, 6,589 ETFs/funds, 1,521
  non-common, 1,066 odd symbols excluded; +85 delisted S&P 500 names Alpaca no longer lists);
  129 monthly rebalances 2016-04..2026-12, exactly 100 members each, 475 distinct members, 14.6%
  mean monthly turnover. Sanity: META (as FB) in 2016, GME in Feb 2021; delisted TWTR, ATVI,
  FRC, MON, TWX among ~30 recovered names.

### Next
- Milestone 2 (engine) can read everything offline via `get_bars(..., offline=True)`.
- No keys beyond Alpaca were needed; FRED/SEC keys come with feature family J/L (milestone 5).

## Milestone 2: backtest engine (2026-12-15)

### Built (`walkforward/engine/`, `walkforward/strategies/`)
- **`DataView` / `BarStore`**: bars (and any precomputed feature columns) as per-symbol numpy
  arrays; every accessor cuts at the current bar by binary search; asking for a later timestamp
  raises `LookaheadError`. Strategies never get the underlying store.
- **`Clock`**: every distinct bar timestamp across symbols, with session context.
- **Orders and fills** (`orders.py`): market, limit, stop; DAY/GTC; statuses; exit reasons
  (strategy, forced intraday close, forced holding limit); rejections log.
- **`SimBroker`**: next-bar fills; limit orders need a trade *through* the limit and never fill
  worse than it; stops fill at the worse of open and stop; partial fills capped at 10% of bar
  volume; no fills on halted/missing bars; sells before buys; buys capped by cash; with shorting
  off, sells can't overshoot into a short at fill time.
- **`DefaultCostModel`**: 4 bps per side + 5 bps per point of volume participation above 1%,
  $0 commission, borrow fee on shorts, stress multiplier (`costs:` in `configs/system.yaml`).
- **`Portfolio`**: cash, signed positions with average cost and open session, realized P&L,
  costs, dividends, fills and equity curve; splits and dividends applied to holdings.
- **`Backtest`**: the event loop; target weights or orders → orders with limits enforced (10% per
  position, 100% gross, no shorts, whole shares, no new intraday exposure near the close, no adding
  to a position being force-closed); forced exits (intraday flatten before each close including
  half-days; 5-session holding limit); corporate actions and borrow fees at session changes.
- **`Strategy` / `Context`** (`strategies/base.py`) and the **`BuyAndHold`** benchmark.

### Bugs found and fixed while building (all now covered by tests)
- DAY orders sent on a session's last bar expired before they could fill (every daily-bar order).
- With 15-minute bars no bar starts after 15:55, so the intraday flatten fired on the session's
  last bar and filled the next morning (positions held overnight). Found by the property test
  once it checked "never carried into a new session"; the exit now fills at the last bar that
  starts by the flatten time.
- Two open sell orders could both fill and oversell into a short with shorting off (found by the
  property test's independent cash replay: an unexpected borrow fee).
- The broker scanned every historical order on every bar (27M status checks for one month of
  minute bars); it now keeps an index of open orders. One month went from 5.3 s to 0.9 s.

### Results
- **Tests:** 335 pass (Python 3.12 and 3.11), 333 + 2 expected skips in Docker with networking
  off; **coverage 99.45%**; ruff and `mypy --strict` clean (158 files). Includes:
  - hand-computed accounting, fill-rule and cost tests;
  - lookahead: future access raises; an oracle that knows the next close still loses exactly the
    hand-computed $3,940 because it fills at the next bar;
  - doubling costs strictly lowers P&L;
  - property tests (hypothesis, random prices and random orders/targets, 5- and 15-minute and
    daily bars, liquid and thin volume): replaying the fill log independently reproduces cash and
    equity on every bar; cash never negative; gross never above 100% beyond price drift; costs
    never negative; no position older than 5 sessions; intraday positions flat from the flatten
    time and never carried overnight;
  - determinism.
- **Real data** (`pytest -m integration --no-cov`, needs the local cache):
  - Buy-and-hold SPY 2016-01-04 to 2026-12-14 on raw prices with real dividends: **+307.31%**
    vs SPY's adjusted return **+307.83%** over the same period, 0.13% of final wealth apart
    (costs $54, whole-share cash, dividends reinvested at the next open). Done-when met.
  - Speed: 2 years of minute bars for the 15 core ETFs (2.9M bars) with a busy intraday strategy
    (71k fills) in **~12 s** (target: a few minutes).

### Decisions
- Backtests run on raw prices with splits/dividends booked in the portfolio, not on adjusted
  prices: P&L matches a real account and order prices stay real.
- Forced exits are GTC market orders; in very thin symbols the volume cap can stretch an exit
  over more than one bar/day (documented in SPEC §4; property tests check the timing on liquid data).
- Benchmarks skip the holding-period and per-position limits only (they still can't use leverage).

### Next
- Milestone 3: baseline strategies 1-6, metrics, robustness checks, deflated Sharpe, experiment
  registry, strategy configs, run IDs, HTML reports and the `wf backtest`/`wf run`/`wf compare` CLI.
