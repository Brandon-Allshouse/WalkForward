# walkforward: Project Spec

**Repo name:** `walkforward`
**GitHub description:** A self-improving short-term trading research system: a from-scratch backtester, its own ML alpha models, and an AI research agent, all checked against data they've never seen, paper-traded with fake money, and built to graduate to small real-money trading.

Hand this file to Claude Code. It describes what to build, in what order, and how the system decides whether a strategy is actually profitable or just looks that way.

---

## 1. Goal

Build, from scratch in Python, an autonomous research and paper-trading system for **short-term trades: minutes to a few days, never longer**.

1. **Collect data:** free historical minute/daily bars, plus the project's own continuously recorded live data.
2. **Backtest** with a **self-written** event-driven engine (no backtrader, zipline, vectorbt, etc.).
3. **Build own alpha models:** features → labels → ML models → trading signals, targeted at 1-minute to 5-day holding periods.
4. **Paper trade automatically** with fake money, running a *champion* strategy and several *challengers* side by side.
5. **Improve itself:**
   - A deterministic **retraining loop** refits models on fresh data.
   - A scheduled **AI research agent** (Claude Code, run headless) reviews results, forms hypotheses, writes new features or strategies, and submits them as candidates.
   - Candidates are promoted only through automated gates that end in **forward paper trading on data nobody had seen when the candidate was built**.
6. **Eventually trade real money, starting small.** Everything is built **live-ready from day one** (order management, reconciliation, risk limits, crash recovery), because a system that only works on paper isn't ready. Going live is a separate, human-approved stage with strict gates and a slow capital ramp (§12).

The question this project answers: **Can a self-built system find short-term edges that survive costs and hold up on future data, keep finding them as markets change, and do it reliably enough to trust with real money?**

### Non-goals
- **The AI agent never touches real money.** It can't enable live trading, promote anything to live, change live limits, or see live credentials. Only a human can (§12).
- No managing anyone else's money. Personal account only.
- No trading options, futures or crypto, no leverage, and no holding periods over 5 trading days (research runs may test up to 7, or months with a `long_hold`, §4). (Crypto *data* is still used as a feature, §6.2 J.) Exceptions by the owner, 2026-12-22: research may test options, leveraged funds and bitcoin funds, and bitcoin funds (not coins) may be paper traded. One trade may be held longer than 5 sessions, on paper only: the municipal funds at New Year (nine sessions, once a year; journal 2026-12-22-forced-sellers).
- No high-frequency/latency strategies (sub-minute). A small trader can't compete there and the free data doesn't support it.

---

## 2. Ground rules (apply everywhere)

These matter more than any model. An autonomous research loop amplifies every mistake here, because it will find and exploit any leak.

1. **No lookahead.** A decision at bar `t` uses only data available at the close of bar `t`. Fills happen at bar `t+1` or later. Enforced structurally (§4) and tested (§13).
2. **Costs always on**, from a model with real spreads behind it; paper fills never lower it (§3.3). Report results at 1x and 2x costs.
3. **Forward data is the final judge.** Backtests only nominate candidates. Promotion requires forward paper-trading results on data that didn't exist when the candidate was frozen.
4. **The agent never sees the holdout.** Data is physically split (§9.4). Holdout evaluation is done by deterministic code that returns limited results, with a query budget.
5. **Count every trial.** Every backtest, by anyone (human or agent), is logged in the experiment registry (§10). A result can only pass if it is a study's one main test, named and paid for before it ran (§7.2).
6. **Build for live from the start.** Paper trading runs through the same order management, risk checks and reconciliation code that live will use. Nothing is "good enough for paper".
7. **Point-in-time everything:** universe membership, features, adjusted prices. No using today's information to build yesterday's dataset.
8. **Train the way you trade.** Every feature a model uses live must be computed from the same data feed, the same way, as in training (§3.5).
9. **Benchmark everything** against buy-and-hold SPY and against the current champion.

---

## 3. Data

### 3.1 Sources (all free)

| Use | Source | Notes |
|---|---|---|
| Historical minute + daily bars (primary) | **Alpaca Market Data API**, free account | Stock bars from 2016 on, any timeframe (1Min…1Day), 200 API calls/min. Use `feed=sip` for history older than 15 minutes (full market) and `feed=iex` for live. Official `alpaca-py` SDK. |
| Daily fallback | None | Bars come only from Alpaca; if it is down, jobs wait and alert. **Not Yahoo (yfinance):** its terms, as read here, forbid automated collection and building a database (source removed 2026-12-23). |
| Live data | Alpaca websocket, IEX feed (free, up to 30 symbols) | Used by the collector and the live runner. Historical IEX bars are shorter (probed 2026-12): daily from **2018-11-01**, minute from **2020-07-27**, so IEX-trained intraday models get ~6.4 years of history. Alpaca's IEX minute history also has known holes (no bars at all on 2025-03-10; see `configs/data_quality_allowlist.yaml`). |
| Historical quotes and trades | Alpaca Market Data API | Tick-level quotes and trades for microstructure features (§6.2 G). Very large; store for core ETFs and the most liquid stocks only. |
| News | Alpaca News API, plus a live websocket | Checked 2026-12-20: this account's history starts 2026-04-29 (source fiscal.ai, not Benzinga), stamped in half-hourly batches; `wf news fetch` caches it to `data/news/`. Too short for backtests before the research cutoff; earnings dates come from SEC 8-K filings instead (family L). |
| Macro and rates | US Treasury daily bill rates (free, no key; US government data, public domain as understood here): 3-month rate since 2002, `walkforward/data/sources/treasury.py`. Other rates later from the Treasury or the Federal Reserve's H.15 release | **Not FRED:** its terms, as read on 2026-12-23, forbid storing its data and using it in software like this. Revised macro series would need point-in-time vintages from their publisher. |
| Short interest and short volume | FINRA (not used: its terms forbid models that predict trades, see the backlog) | Short interest twice a month; daily off-exchange short-sale volume. |
| Universe reference lists | Wikipedia "Historical components of the S&P 500" changes table; NASDAQ Trader symbol directory | S&P 500 removals restore delisted large caps that Alpaca's asset list omits (e.g. TWTR, ATVI, SIVB); the NASDAQ Trader ETF flag keeps funds out of the stock universe. Cached under `data/reference/`, refreshed monthly. |
| Company filings | SEC EDGAR (free, requires a User-Agent header) | 8-K and other filing timestamps as event features. Built 2026-12-20: `wf earnings fetch` caches every 8-K / 8-K/A with Item 2.02 (Item 12 before 2004-08-23) for the universe to `data/earnings/`, stamped with EDGAR's acceptance time (UTC) and the first tradable session after it; 31.6k filings, 2003-07 to 2026-12. www.sec.gov's ticker file refuses a User-Agent without an e-mail, so tickers map through EDGAR's company search plus config overrides. Since 2026-12-22 `wf earnings broad map\|fetch\|status` keeps the same filings for mid and small caps, delisted ones included, in `data/earnings_broad/` (`docs/earnings_coverage.md`). |
| Crypto (risk gauge) | Alpaca crypto data | Bitcoin trades 24/7, useful as an overnight/weekend risk-appetite signal. |

### 3.2 Own data (the `collector` service)
Some things can't be bought or downloaded later, so the project records them itself every day:
- **Live bars and quotes: switched off** (`live_data.record_bars`, `record_quotes`). Checked 2026-12-22 on samples (quotes: 3 symbols on 2 days; bars: 115 symbols on 2 days): Alpaca's history held everything that had been recorded, and slightly more. What is lost: the values as they first arrived (a few bars are corrected later) and an own copy, should Alpaca change or stop its free history. Recording cost about 0.45 GB and 50,000 files a day. With both off the collector doesn't poll during the session and opens no websocket.
- **The day's IEX minute bars** are still downloaded every evening into the bar cache, for features, shadows and event scans. If no bars come at all, that is alerted.
- **Real spreads:** the nightly refresh (21:30 ET) samples the day's full-market (SIP) quotes for the 30 symbols that would be streamed: four moments of one second per half hour (`walkforward/costs/nbbo.py`, stored in `data/costs/spreads_sip`). A symbol's last quote in that second counts; a moment without a usable quote drops out, so a thin symbol rests on few moments. It is historical data fetched in the evening, not what the runner saw live.
- **Alpaca's asset flags** (tradable, fractionable, shortable, easy to borrow): a dated copy every weekday evening in `data/reference/assets_daily`, never overwritten, because Alpaca only shows today's.
- **The project's own paper fills**: decision price, order time, fill price and time. Compared with the cost model (§3.3); they are simulated, so they never set a cost.
- **Derived daily snapshots:** cross-sectional stats (breadth, dispersion, sector returns), stored point-in-time.
- Storage: recordings, when switched on, are Parquet partitioned by `date/symbol`, checked every evening against the downloaded bars; gaps alert. (The historical bar cache uses a different layout, §3.4.)

### 3.3 Cost model calibration
Start with defaults (intraday 3–5 bps per side for liquid ETFs/large caps, plus a participation penalty above 1% of bar volume). **Paper fills never change a cost** (since 2026-12-23): the broker simulates them, so they say little about real costs. From 200 fills on they are compared with the model every month, and an alert is sent if they are worse. Costs in use go down only through real full-market spreads or fills with real money, and only by a person's decision.
- *Implementation (milestone 6, `walkforward/costs/`):* slippage per paper fill against the decision price (stops: the stop price), + = cost.
  - Marketable fills are intraday limit and market orders: opening-auction orders, stops and `overnight` fills (decided on one day, filled on a later one, as the daily sleeves' are) don't count, because an overnight market move is not a cost.
  - Per-symbol cost = mean slippage of marketable fills shrunk toward the pooled mean (`prior_fills`), floored at 0, once `cost_calibration.min_fills` exist (lookback 90 days). `wf costs calibrate` and the month's last evening job report it against the model and write no cost.
  - `costs.calibration_file` is a table that only a person writes: it counts only with `source: sip_quotes` or `live_fills` and `approved_by`; any other file is ignored with a warning, and with one alert when the paper runner starts.
  - A mistake in an approved table (no table, an unknown field, a cost that isn't a finite number above zero) stops the commands that count with costs.
  - The emergency commands (`paper halt`, `flatten`, `status`, `resume`), `paper check` and `health`, the collector, the backups and the data refresh go on without the table; the `paper` commands and the collector say so.
  - With such a mistake the runner starts with the default costs, sends a critical alert and refuses every order that adds exposure or turns a position around (`no_entries`), while exits, stops and the kill switch work.
  - While that lasts, an entry without an answer isn't sent again, and no challenger is judged or promoted (a demotion still happens); the retrainer alerts and trains nothing. The research agent's container ignores every table (`WF_AUTHOR=agent`), because the agent can write to its own `data/`.
  - Such a table is merged into `costs.half_spread_by_symbol` when the system config loads, so backtests, shadows and replays use it and each run's resolved config records it; other symbols keep the default. The regression on spread, size and time of day is reported as a diagnostic.
  - The report and the regression use quoted spreads sampled every evening from full-market quotes, per symbol and 30 minutes (§3.2).
  - IEX's own quotes are no longer used: they showed 4 to 14 times the full-market spread for 11 of 15 large single stocks, and 1 to 2 times for the other four (one day, 2026-12-21, about ten one-second samples each). Their old summaries stay in a separate folder.
  - `wf costs breakeven --model <version>` re-prices a model's predictions at other costs (a diagnostic, not a trial).
- *Costs by liquidity and price (opt-in, `TieredCostModel`):* the flat half-spread is only fair for the most liquid stocks, so a wider universe must use a table. A run config names it (`costs: {tiers_file: ...}`); its contents are stored in the resolved config, so a run reproduces even if the file changes. Per side: half-spread (by the stock's mean dollar volume over the `lookback_sessions` sessions *before* the fill's, and by its raw price) + `impact_bps` x sqrt(order as % of that dollar volume) + the participation penalty, all times `multiplier`. Fills at a session's opening price scale spread and impact up. Unknown volume pays the dearest tier; the benchmark pays the same table; the random-entry check charges the average cost the real trades paid. The table for US stocks (`configs/costs/us_stocks.yaml`) comes from a sample of historical SIP quotes. Off by default: configs without a table keep their hashes and results.
- *A run may not charge less* (built 2026-12-24, running from version c2de7bd on; `low_costs` in `walkforward/config.py`): a run config's `costs:` may raise a cost, never lower it.
  - `wf backtest`, `wf run`, `wf study register` and `Experiment` refuse a lower half-spread (also of one symbol), multiplier, participation penalty, commission or borrow fee, a higher participation threshold, a table from outside `configs/costs/` or written into the config, costs by symbol beside a table, a symbol cost of zero, and any band except `large` without a table (`US_BROAD:mid` is the same band: the data service and this rule read `symbols` with one function).
  - They compare with the system's costs including an approved table by symbol, so repeating an approved cost is allowed.
  - *If a run names a table, it must fit the bars:* daily bars can't use a table by time of day (they would pay its first bucket, 4 to 18 bps for the most liquid stocks, instead of 27 at the open), and minute bars, or an `intraday_entry` longer than 2 minutes, can't use the daily one (the daily table is too cheap just after the open). An `intraday_entry` run may name the table by time of day, because every bar it fills on has its time; the 15 configs in `configs/strategies/entry_clean/` do. The block must be needed by the rule, not be there for the cheaper table; no code checks that.
  - *Models:* a feature set may give its labels a lower cost (`label_round_trip_bps`), but each simulated trade, in training and forward, pays at least the system's; the report and `summary.json` show both.
  - Exceptions are in `configs/costs/approved_lower.yaml`, a protected file: one entry with a reason for each config, by its hash, so any change to the config needs a new one. An agent wrote two entries on 2026-12-24 and recommended what to do with them; the owner agreed the same day: `month_end_switch` stays, `weakest_funds` is refused until its real costs are measured and pays the normal cost. An approval covers the config, not the strategy's code: a later change to the code keeps it. They are named in the report, the summary and the leaderboard.
  - Stored runs aren't changed and still reproduce (`wf reproduce` skips the refusal on purpose); they are checked when they are read: one that paid too little and isn't approved is ranked last and marked `NOT ALLOWED` (leaderboard, weekly digest, dashboard, `runs.csv`), gets no holdout look, can't pass a main test and can't be a demotion reference, pinned or as the newest run. They are measured by the system's costs of today, so raising one in `system.yaml` (for example `half_spread_bps`) also marks older runs made with the lower one `NOT ALLOWED`, though they were right when made (also runs with a cost table, which didn't pay the flat cost; approved exceptions and runs with a higher cost of their own stay); a changed approved cost by symbol marks only runs that set costs by symbol themselves.
  - *Not checked:* the flat 4 bps just after the open, on daily or minute bars without a table (the top 100 really cost about 8.7 at 09:31, `ideas_costs.md`, "Cost map"), models on single stocks, which pay the same flat rate, the `large` band of another universe file, a purchase in the first two minutes after the open on the daily table (`intraday_entry` of 2 minutes), model results stored before this rule, the cost a live model's own `round_trip_cost_bps` sets, costs that a study script calculates itself, a flat cost for a hand-written list of illiquid stocks, the contents of a stored table, and the replays of shadows and paper sleeves.
- *Costs by time of day (opt-in, `tiered.time_of_day`):* spreads are several times wider just after the open than from midday on, so a table can give each tier's half-spreads per part of the session (from minutes after the open or before the close; half-days follow their own close). They replace the tiers' own half-spreads and the opening spread multiplier; the opening impact multiplier stays. Daily bars don't say when they filled and pay the first bucket. A symbol's own calibrated half-spread still wins. `configs/costs/us_stocks_intraday.yaml` holds the table for intraday studies, built from the SIP quote sample by `docs/research_journal/scripts/2026-12-22-intraday-cost-table.py` (75th percentile of each cell, rounded up). Tables without `time_of_day` keep their hashes and results. The research simulation of stored models charges the same model per row (`walkforward/research/intraday_costs.py`).

### 3.4 Requirements
- One interface: `get_bars(symbols, start, end, timeframe) -> DataFrame` (MultiIndex `[timestamp, symbol]`; `open, high, low, close, volume, vwap, trade_count`).
- **Local cache** in Parquet; fetch only missing ranges (exception: the newest corporate actions, "Late corporate actions" below); backtests never hit the network (`get_bars(..., offline=True)` raises instead of fetching).
  - Layout: `data/bars/<feed>/<timeframe>/symbol=<SYM>/<period>.parquet`, with `period` = `YYYY-MM` for intraday bars and `all` for daily bars. (Date/symbol partitions would mean tens of thousands of tiny files for minute data and millions for the universe's daily data.)
  - A manifest (`data/manifest.sqlite`) records fetched session ranges per dataset and symbol, including sessions that returned no bars, plus a SHA-256 per stored file for data snapshot hashes (§10). Only sessions that closed at least 16 minutes ago are fetched or marked fetched; sessions before a feed's first available date count as unavailable, not missing. Exception: a daily bar that is missing when asked for on the evening of its session is asked for again until midnight New York at the end of the next session; after that the gap stays.
  - Data APIs are called over plain HTTP (httpx) rather than through the SDK's historical client, so every page request is rate-limited (190/min), counted and retried with backoff.
- UTC tz-aware timestamps; session logic in `America/New_York`. Regular hours by default; extended hours behind a flag.
- Holidays and half-days via `pandas_market_calendars` or Alpaca's calendar endpoint.
- Prices: store **raw** bars and corporate actions (splits, dividends, spin-offs, mergers); adjustment factors are computed when reading. Research uses split/dividend-adjusted series, **point-in-time**: with `as_of=t` only actions with ex-date ≤ t are applied, so a later split never changes earlier prices. (Caching Alpaca's `adjustment=all` bars would go stale at every new split and leaks future splits into the past.) The project's factors match Alpaca's `adjustment=all` to within 0.2% (integration test). Spin-offs are flagged, not price-adjusted. Execution and order prices always use raw prices.
- **Late corporate actions** (`data/corporate_actions.py`; built 2026-12-25, running from version d64d2cb on): Alpaca filters its list by the day it processes an action (for a dividend the pay date), not by ex-date. So a request reaches from `data.actions_back_days` before to `data.actions_ahead_days` after the ex-dates wanted, and only actions with these ex-dates are kept. Alpaca lists actions ahead, but none is stored before its ex-date: it can still change, and no strategy may see it. Such later entries aren't read at all, so an unfinished one does no harm; one within the days wanted that has no rate makes the request fail.
  - The ex-dates of the last `data.actions_settle_days` are asked for again, at most every `data.actions_recheck_hours` for each stock and process. Rows are added, or replaced by the same id (also if the ex-date moved).
    - An entry that is missing in an answer stays stored and is noted as gone, since the answer may be incomplete; but if the same answer newly has its successor under another id (a split with the same ratio, or the same kind on the same ex-date), that one replaces it.
    - *Built 2026-12-26, running from version b142bb8 on:* if the successor was already stored, the old entry goes once it is missing in two answers in a row that list the successor, at least half of `data.actions_recheck_hours` and at most 7 days apart, with an alert (a process without alerts leaves it for the runner). Such a successor is a split with the same ratio within `data.actions_settle_days`, or another amount with the same ex-date and label. So two incomplete answers in a row can take out a real payment, if another of the same day and label is listed; no person has reviewed this rule.
    - A dividend that seems to have moved to another day is only reported. If a repeat fails, the stored actions are used, no repeat is tried for `data.actions_retry_minutes`, and the runner warns once a day; a request for days never asked for still fails.
  - Offline reads are as before: coverage in the manifest means "asked for once", and backtests up to the research cutoff never reach the newest days.
  - What arrives, changes (with the old row), is replaced or is gone after its day was first fetched is written to `data/actions/changes.jsonl` with the time. **A later replay sees it, the live run did not**: a difference between the two on such a day can come from this. Stored decisions and signals aren't changed.
- **Wrong dividends** (`corporate_actions.mislisted`; merged 2026-12-25, running from version 5b18c82 on): corrected when actions are read, never in the stored file. A dividend with the same symbol, ex-date, label and amount (to 0.01%) as another counts once.
  - A cash amount that equals the ratio of the same day's stock dividend doesn't count (Alpaca lists some share ratios as dollars).
  - *Built 2026-12-26, running from version b142bb8 on:* on the day of a split (or a stock dividend), an amount that equals another of the same label divided by the split's ratio (to 0.5%) is taken for the same payment for each new share and doesn't count. Two labels stay two payments.
  - Foreign dividends stay as listed: many, most of them from 2023 on, are after withholding tax. So their adjusted returns are slightly too low before tax, and about right for an account that can't get the tax back. Exceptions and wrong amounts are in `configs/dividend_corrections.yaml`, those of reserved companies in a file of the same name beside the reserve list: what was paid on the day, each with a source. A run records that it left such rows out, and `wf reproduce` repeats older runs with them.
  - *Built 2026-12-26, running from version b142bb8 on:* the record names the version of the rule and the repeat uses that one. Runs outside a band also leave out what a ticker's earlier owner filed, and only flag splits that the prices contradict (`action_fixes` of the broad universe); a run records that too, and an older one is repeated with all rows. `wf evaluate` leaves them out like the research run it judges (§9.4). The paper sleeves and model training still read them.
- Data-quality report (`wf data quality`): missing sessions, bad prices, duplicates and unexplained jumps (beyond configured thresholds on a day with no corporate action) are errors; missing intraday bars are warnings (e.g. the 2020-03 market-wide circuit-breaker halts show as 14-minute gaps). Verified findings go in `configs/data_quality_allowlist.yaml` with a reason, scoped to a dataset, `*` for market-wide gaps.
- **Storage budget:** configurable disk cap per dataset (tick quotes/trades can reach hundreds of GB). The fetcher warns before exceeding it.
- Secrets in `.env` (`ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, `SEC_USER_AGENT`, `ANTHROPIC_API_KEY`, alert webhooks). Never committed, never printed.

### 3.5 Live data limits and training/serving parity
The free plan has constraints that change what can be traded live:
- **Websocket limit:** the free live stream covers up to 30 symbols (core ETFs plus the top-ranked stocks; the cap is a config value). Only the collector would use it, and only when recording is switched on (§3.2); today nothing does. The runner gets its live bars by polling batched REST requests for the latest IEX bars each minute (well within 200 calls/min).
- **Feed mismatch:** free *real-time* data is IEX only, a single exchange whose volume is a small fraction of the market's and whose prices can differ slightly from the full market. Historical research data is full-market (SIP). A model trained on SIP volume and fed IEX volume live will be wrong.
- **Rule:** each feature declares which feed it is computed from. For anything used intraday live, train on the **same feed** (Alpaca's historical `feed=iex` bars), or use features that are invariant to the feed (e.g. returns and ratios rather than raw volume). Swing/daily features may use full-market data delayed by 15 minutes, as long as decisions only use bars older than the delay.
- **Parity test:** every trading day, the runner's live-computed features are recomputed afterwards by the historical pipeline from the same feed; any mismatch beyond tolerance alerts. *Deployed since 2026-12-22, 22:26 ET (first evening job 2026-12-23):* every difference is counted, but only these alert: a missing bar or value, a price off by more than 5 bps (`paper.parity_alert_bps`), a signal off by more than that and by more than a quarter of its own spread during the session (`paper.parity_alert_sd`), and a purchase that only paper or only the replay decided. A different volume alone never alerts, because late trades change it every day; a missing one does. A halted sleeve, a `STOP` file or a missed decision gives a note, not an order alert. Blocking the promotion of affected models is planned, not built.

### 3.6 Universe
- **Core:** SPY, QQQ, IWM, DIA, plus sector ETFs (XLE, XLF, XLK, XLV, XLY, XLP, XLI, XLU, XLB), TLT, GLD.
- **Stocks:** the top ~100 US stocks by 20-day average dollar volume, **recomputed point-in-time** each month from the data (not today's list). Keeps survivorship bias down and spreads tight.
- Live tradable universe is the subset that fits the live data limits in §3.5.
- Exclude: price < $10 (raw close on the decision date), recent IPOs (< 60 sessions of data), symbols with corporate actions in the last 2 sessions (checked daily by `tradable_on`, not just at the monthly rebalance).
- Candidates: Alpaca's active and inactive US equities on NYSE/NASDAQ/ARCA/AMEX/BATS plus tickers removed from the S&P 500 since 2016 (§3.1); minus ETFs/funds, warrants, rights, units, preferreds and notes. Membership is decided on the session before each month's first session. Because SIP data starts in 2016, no symbol has 60 sessions of history until April 2016; the universe starts then.
- **No order before a stock joins** (built 2026-12-26, running from version b142bb8 on): `universe` and the bands load every stock that was ever a member, also those that join later. A research run on them stops with an error if the strategy orders a stock before its first month on the list (`WarmupGate` in `research/runner.py`). So does `wf evaluate`, without using a look. It is only stricter, and asks for no declaration by the strategy. A stock that has left the list may still be traded. Not covered: `members+core` (made for paper sleeves), and signals computed from stocks that haven't joined yet.
- **Broad universe (research only, built 2026-12-21):** `wf universe broad` ranks every US common stock by the same rule from $5 up, dead tickers included, into `large` (1-100), `mid` (101-500) and `small` (501-1500) under `data/universe/us_broad/` (config `configs/universe/us_broad.yaml`).
  - A run selects a band with `symbols: us_broad:mid` (or `us_broad:mid+core`). Types come from dated listings, never from outcomes; renamed tickers count once; one share class per company. The top-100 universe, its file and every existing config are unchanged.
  - When a ticker stops trading, the engine closes the position on the next session at the last close less the ending's loss (`wf universe broad endings`: known failures and bankruptcies shown by the company's 8-Ks -100%; deals, renames and tickers that had stopped moving 0; unexplained endings -30%) and cancels its orders, so none reaches a later company with the same ticker; a short gains nothing.
  - Band runs also read the actions filed under a member's earlier ticker, without those of another company that used its ticker before.
  - Runs outside a band (the top-100 list, fixed lists) use the same endings table (built 2026-12-23, running from version 791ee63 on); a run whose symbols include no dead ticker keeps its data hash, and `wf reproduce` leaves the endings out for an older run and says so.
  - A run notes a holding without a trade in the market for more than `research.stale_after_sessions` (10) sessions: halted, or an ending the table lacks. The paper runner's decisions don't read the table. `wf evaluate` and the agent's data snapshot don't cover the bands yet. Quality and biases: `docs/broad_universe.md`.

---

## 4. Backtest engine (self-built)

Event-driven, bar-by-bar. **Identical strategy code** runs in backtest, shadow simulation and paper trading.

- `Clock`: iterates bars in timestamp order across symbols. Supports 1-minute through daily bars.
- `DataView`: what a strategy sees. History up to the current bar only; any future access raises (the structural lookahead guard).
- `Strategy` base class:
  ```python
  class Strategy:
      horizon: Literal["intraday", "overnight", "swing"]  # swing = max 5 days (research: up to 7)

      def on_start(self, ctx): ...
      def on_bar(self, ctx, data: DataView) -> list[Order] | dict[str, float]: ...
      def on_end(self, ctx): ...
  ```
- `Broker` (simulated): market orders fill at next bar's open plus costs; limit orders fill only if the next bar trades **through** the limit (touching isn't enough), at the better of open and limit and never worse than the limit; stops trigger when reached and fill at the worse of open and stop; **partial fills** capped by a participation rate of bar volume (`execution.participation_rate`, 10%); no fills during halts or missing bars (zero volume or no bar).
  - Sells are processed before buys on the same bar; buys are cut to the cash available (no leverage at fill time). With shorting off, a sell can never take a position below zero at fill time, even with several sell orders open; a sell with nothing left to sell is cancelled.
  - DAY orders expire at the end of the session they could first fill in: an order sent on a session's last bar (e.g. after the close on daily bars) is for the next session, as with a real after-hours order.
- `CostModel`: §3.3, configured in `configs/system.yaml` `costs:` (4 bps half-spread per side, +5 bps per percentage point of bar volume above 1%, $0 commission, 0.5%/yr borrow fee on shorts charged per session, and a `multiplier` for 1.5x/2x cost stress). Milestone 6's fitted model plugs into the same interface.
- `Portfolio`: cash, positions, P&L, equity curve, full fill log. Starting cash **$100,000**. Backtests run on **raw** prices: splits change the share count and cost basis and dividends pay (or, for shorts, charge) cash on the ex-date, so P&L matches what an account would show. In whole-share accounts the fraction of a share that a split leaves is paid in cash, without costs (a short pays it; built 2026-12-24, running from version c2de7bd on): once per stock, after all of the day's splits and dividends, at the last price converted to new shares less the day's dividends. The whole holding, fraction included, gets those dividends. An amount counts per share held at its place in the day's list; the project's store puts dividends before splits, so it counts per old share. The payment doesn't count towards a shadow's `min_trades`. A few split ratios are stored rounded (for example 0.333333 for 1:3), so 198 shares can become 65 plus a payment for 0.99993 of a share; the loss is negligible. Open orders for a symbol are cancelled at a split.
- Constraints: max 10% per position, max gross 100% (no leverage), shorting off by default (on as an experiment flag), whole shares by default.
- Strategies return orders or target weights, and can cancel their own open orders (`Context.cancel`; engine-forced exits can't be cancelled). Target weights skip resizing a held position by less than `portfolio.min_rebalance_fraction` of equity (0.5%), so drifting equity doesn't cause 1-share trades; opening and closing are never skipped.
- Gross-exposure room for a buy is measured against the current portfolio, before the same decision's sells fill. Opt-in `portfolio.net_pending_sells` (long-only, default off) checks a decision's reducing orders first and counts them (and pending orders) as filled; at the fill, buys may only spend the gross room left plus what that bar's filled sells raised, so a sell that does not fill frees nothing. The paper risk check has the matching opt-in `risk.net_pending_sells` (same-session working sells of longs count as filled). Journal 2026-12-19-sells-first-rebalance: off for the champion.
- By default each purchase is checked alone and cut to the room; paper adds the purchases of a decision up and refuses what doesn't fit. Opt-in `portfolio.gross_counts_pending` (built 2026-12-23, default off, not together with `net_pending_sells`) checks purchases like the paper risk check without its `net_pending_sells`: in the decision's order, on top of working and already accepted orders, all at the last close; shares being sold still count; an order that would go short, or over the gross or position limit, is refused whole. At the fill a purchase is still cut to the cash left. Not covered: paper's limits in dollars, buying power, a sleeve's own position and gross limits, and the account's value at 09:20. `paper.replay_gross_counts_pending` (off) uses it in the daily replay that a paper sleeve is compared with, not in the shadows' replays: a challenger is judged by its own config's rule, unless `paper.promotion.same_purchase_rule` is on (§8.3).
- *Built 2026-12-23, in the running version from 791ee63 on, off in every sleeve:* **`buy_after_sells`** (a daily paper sleeve's option, `first_minute` 1, `last_minute` 10). At 09:20 everything goes out as before, but a purchase refused only for the gross limit or the buying power waits instead of being cancelled. From 09:31 to 09:40 (minutes after the calendar's open), once a minute, the runner reads the sales' fills and puts each waiting purchase through every check again, in the decision's order: STOP file, halt, loss limit, blocked account, splits, and the unchanged risk check. So it uses only the room of sales that have filled. The limit stays the one of the evening (last close plus the offset). An order without an answer counts as working, and nothing more goes out until it is found or sent again, which happens at the next minute up to 09:40. After that it is looked for but not sent again: found at once, it works on until the 09:45 check; once Alpaca did not know it, it is cancelled if it turns up later. Before it is sent again it goes through the split and risk checks. Splits are asked about once after the open; without an answer nothing goes out, and the next minute asks again. The 09:45 fill check cancels the rest with one warning. Each waiting purchase carries its date: after a restart, a sleep or the switch turned off, none goes out after the deadline or on another day. Not allowed together with `risk.net_pending_sells`. The sleeve's replay then uses `net_pending_sells`, for its whole history, also the days before the switch. **What stays different:** the replay buys at the open, paper from 09:31 at the price of that minute; paper misses a stock that is more than the offset above its close, a purchase whose sale fills after 09:40 or not at all, and perhaps the last purchase, if the account is worth less than in the evening or holds little cash; the demotion's reference stays a backtest by the rule it was run with, and the shadows buy by their own configs' rule unless `paper.promotion.same_purchase_rule` is on (§8.3).
- **Holding-period enforcement:** intraday strategies are force-flattened 5 minutes before the session close (15:55 ET normally, 12:55 ET on half-days, from the market calendar); any position older than 5 trading days is force-closed. Both are logged as engine-forced exits.
  - **Research may hold longer, trading may not (2026-12-22):** a run config can set `portfolio.max_holding_days` to at most 7 trading days, to study one-week holds. `system.yaml` keeps 5 and rejects more, and paper sleeves, live and shadows refuse a run config above 5 (`RunConfig.trading_portfolio`), so a strategy that needs more can't be traded or promoted until the owner raises the trading limit.
  - **Research may hold for weeks to months (allowed by the owner 2026-12-24; built that day, running from version c2de7bd on):** a run config asks for it by itself with `long_hold: {max_holding_days: N}`, more than 7 and at most what `configs/long_holds.yaml` allows (126 sessions, about six months). `portfolio.max_holding_days` still takes at most 7, and a config may set only one of the two. No other config, hash or result changes. For daily bars only, without `events` or `intraday_entry`.
    - *Never traded:* paper sleeves (the municipal one too), shadows and a new champion refuse such a config, and so do `--include-holdout`, the holdout evaluator, `wf run` (its windows would cut the holds) and main tests (they count entry days as separate events, but long holds overlap).
      - **So a run with a `long_hold` is always an exploration.** A study script can still register a main test for a long hold if its entry names no strategy config: the registry judges the daily returns of the whole account (idle money belongs in SPY, which the script must do itself) and looks neither at the hold nor at the number of rounds. Such a pass can't lead to a promotion, and trading holds at most five sessions.
      - *This is a gap in the check, not a way around the decision below:* a script keeps the same limits (at most 126 sessions, at least ten rounds), and its entry first shows that the idea passes the sum in the roadmap. On made-up data that test is honest for holds of up to 126 sessions if the shares are listed for most of the ten years (with short listings up to about 1% of worthless rules pass instead of 0.5%), but it finds little: at a swing of 10% a year beside SPY and with ten years, a true gain of 4% a year passes in about 3% of cases, 10% in 61% ([table](ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25)).
      - *Decided 2026-12-25:* the refusal in `wf backtest` stays for now ([condition](roadmap.md#builds-that-would-open-new-tests)).
    - *Too short is refused:* the run must last at least `min_rounds` (10) times its own limit. 126 sessions and ten rounds are judgement calls. Ten rounds is still little: on made-up returns without any edge, 126-day blocks over 1,260 days passed the 5% bootstrap bar in 6.7% of 2,000 cases, 5-day blocks in 5.3%. With fewer than 50 blocks a note says that this check says little.
    - *What happens during a hold* (`Backtest(strict_holds=True)`): dividends are booked in cash on the ex-date and stay there until the strategy buys again. SPY's in the comparison buy more SPY at the next open, so in a rising market the comparison leans slightly towards SPY. Idle cash earns no interest and taxes aren't counted. Splits and dividends that the vendor doesn't list go unnoticed. A stock that stops trading is settled by the endings table. A new ticker ends the holding too, at the last close; the run doesn't carry it on. **The run stops with an error** at anything it can't book in a holding: a spin-off, a rights issue or another action with an unknown effect, a split or dividend on a day without bars, a stock without an ending that at the run's end hasn't traded for more than `stale_after_sessions` (10), or a missing endings table. Leaving out just that stock is hindsight.
    - *Checks:* the bootstrap uses blocks at least as long as the holding limit; `random_entry` is n/a; `cost_stress` also takes off the estimated cost of selling what is still open at the end. The notes give the holds' limit, what is still open, dividends and early endings. The delay check says little here, since one session changes little in a hold of months.
  - **The one exception (decided by a person, 2026-12-22):** the paper sleeve `muni_new_year` on the `ALPACA_WEEK` account may hold nine sessions, once a year, on paper only (`holding_exception` in its sleeve config). Config validation refuses it for any other sleeve or account and for more days; the champion sleeve, shadows, run configs and live trading can't have it. The limit of 5 is unchanged for everything else.
  - The age counts from the first purchase: adding to a position doesn't restart it. The exit is a market order for the open of the session on which the age reaches the limit, so a strategy that sells at the close can hold at most one session less.
  - The flatten exit is sent when the bar after the next one would start after the flatten time, so it fills at the last bar that starts by then: 15:55 on 1-minute bars, 15:45 on 15-minute bars. From that point, orders that add intraday exposure are rejected, and the strategy's pending orders are cancelled (a limit entry sent earlier could otherwise fill after the flatten point).
  - Forced exits are good-till-cancelled market orders: a halted symbol exits at its next bar. While a forced exit is open, orders that add to that position are rejected.
  - A forced exit can't trade more than the participation cap, so in very thin symbols it can take more than one bar (or day) to complete.
  - Benchmarks (buy & hold SPY) are exempt from the holding-period and per-position limits only.
- Performance: minute bars for ~20 symbols × 2 years should backtest in a few minutes. Precompute features vectorized (`Strategy.prepare`, sliced by the same lookahead guard; features must still be causal); keep fills and accounting event-driven. Profile before optimizing. (Measured: 2.9M bars for 15 ETFs over 2 years with 71k fills in ~12 s.)

---

## 5. Baseline strategies

Simple, well-known short-term strategies. They test the pipeline and set the bar the project's own models have to beat.

1. **Buy & hold SPY:** benchmark only.
2. **Opening range breakout** (intraday): first 15/30-minute range, trade the breakout, stop at the other side, flat by close.
3. **VWAP mean reversion** (intraday): fade large z-scored deviations from session VWAP.
4. **RSI(2) reversion** (swing, ≤ 5 days): buy oversold dips in an uptrend; exit on a bounce or after 5 days.
5. **Overnight drift** (overnight): buy near the close, sell at the next open. Also an analysis of how much of SPY's return comes overnight vs intraday.
6. **Short-term cross-sectional reversal** (swing): buy the biggest 1–5-day losers in the stock universe, hold ≤ 5 days. A market-neutral variant (hedged with SPY or sector ETF shorts) runs only with the shorting flag on.

Implementation notes (milestone 3; configs in `configs/strategies/`):
- Each strategy has a pydantic parameter model (unknown keys are errors) and is built by name (`strategies/registry.py`). Signals are precomputed in `prepare` and read per bar through `DataView.cross_section` (one lookup for all symbols); every feature has a truncation test.
- Indicators use split/dividend-adjusted closes via a per-bar `adj_factor` the runner adds. Factors as of the run's end give exactly the point-in-time values for scale-invariant signals (returns, ratios, RSI, moving-average comparisons), because a later action rescales a whole lookback window by one constant. Orders, sizing and price filters use raw prices.
- ORB: long only by default; one entry per symbol per session; stop at the other side of the range; strategy exit 10 minutes before the close (the engine's 5-minute flatten is the backstop).
- VWAP reversion: z-score of `close / session VWAP - 1` against its rolling standard deviation; long only by default.
- RSI(2): exits on RSI above 70, a close above the 5-day average, or after 4 sessions, so the engine's 5-day limit stays a backstop.
- Overnight drift: buys on the bar 2 minutes before the close and sends the sell on the session's last bar, so it fills at the next session's first open; equal weight capped at 10% per position. The report adds the benchmark's overnight vs intraday return split.
- Cross-sectional reversal: rebalances every `hold_sessions` into the `n_long` worst performers among the tradable universe members (§3.6); the market-neutral variant splits the hedge across several index ETFs because each position is capped at 10%. A position that stays among the picks is still closed at the 5-day limit and can be re-bought. `action_exclusion` overrides how many sessions a name is skipped after a corporate action (default: §3.6's rule).
- Close-only variants (2026-12-21; `xs_reversal_moc`, `earnings_drift_moc`): the order is decided at a close, sent at the next session's open and filled at that session's close, to avoid the opening auction. They run on `intraday_entry` bars (an auction bar and a close bar a session) and need `portfolio.net_pending_sells`, since sales and purchases share the close. `wf backtest`'s delay check can't test them: one bar later is still the same close.
- One-week holds (2026-12-22; `short_term_momentum`, `range_breakout`, on `close_book.py`): each close picks up to 5 new names, bought at the next session's close and sold six closes later, so a sixth of the book is new each session. A name in the book is not picked again before its sale, and positions are not resized. Research only (`max_holding_days: 7`).

---

## 6. Own alpha models

The core of the project: models trained on the project's data to predict short-horizon returns.

### 6.1 Prediction targets
- Horizons `h ∈ {15min, 30min, 60min, close-of-day, 1 day, 3 days, 5 days}`, each a separate model (30min added 2026-12-17).
- **Labels:** forward return over `h`, **net of estimated costs**, and **triple-barrier labels** (profit-take / stop-loss / time limit, López de Prado) for classification models.
- Optional **meta-labeling:** a second model that predicts whether a base signal (e.g. a baseline strategy's entry) will be profitable, used to filter and size trades.

### 6.2 Features: a full picture of the market
The models should see far more than price. Features are organized into **families**; each family is its own module, and each feature is computed per symbol at every decision time, using only information available at that moment.

| Family | What it captures | Examples |
|---|---|---|
| **A. Price action** | What price just did | Returns over 1, 5, 15, 30, 60 min and 1, 2, 5, 10, 20 days; overnight gap vs intraday move; candle structure (body/wick ratios); position in today's and N-day range; time since N-day high/low |
| **B. Trend** | Direction and strength | Price vs moving averages (many windows); MA slopes; regression slope and R² (how clean the trend is); ADX; breakout distance (Donchian); higher-highs/higher-lows counts |
| **C. Momentum** | Speed of moves and its change | RSI (several windows); MACD histogram; rate of change; stochastic; momentum acceleration (change in momentum) |
| **D. Mean reversion** | Stretch away from "fair" levels | Z-score vs moving average; Bollinger %b; distance from session VWAP and anchored VWAPs; short-term reversal |
| **E. Volatility** | How much and how violently it moves | Realized vol (several windows); range-based estimators (Parkinson, Garman-Klass, Yang-Zhang); ATR; short/long vol ratio; vol of vol; deviation from the usual intraday vol pattern |
| **F. Volume and flow** | Participation and conviction | Relative volume vs the same time of day; on-balance volume slope; accumulation/distribution; money flow index; volume-price correlation; trade count; average trade size; dollar volume |
| **G. Microstructure** | Who's pushing, and how hard it is to trade | Bid-ask spread; quote size imbalance; signed trade flow (buyer- vs seller-initiated); order flow imbalance; Amihud illiquidity; price impact per unit of volume |
| **H. Relative / cross-sectional** | How a symbol compares to everything else | Return vs SPY and its sector ETF; rolling beta; residual (stock-specific) return; rank of every feature across the universe; sector momentum |
| **I. Market regime and breadth** | What kind of market it is right now | % of universe above key MAs; advance/decline; dispersion; market-wide vol level; average correlation; trend vs range regime; VIX level and changes |
| **J. Cross-asset and macro** | Signals from outside stocks | Treasury yields and curve slope; credit spreads (HYG vs LQD); dollar (UUP); oil; gold; bitcoin as a risk-appetite gauge |
| **K. Positioning** | Crowding and short pressure | Short interest and days-to-cover; daily off-exchange short-sale volume ratio |
| **L. News and events** | Information arriving | News count and unusual news volume; headline sentiment; time since last headline; SEC 8-K filings; earnings proximity (earnings dates derived for free from 8-K Item 2.02 filings and news, since free earnings calendars are unreliable); macro release days (CPI, jobs, FOMC); options expiration and index rebalance days |
| **M. Calendar** | Time patterns | Time of day; minutes to close; day of week; turn of month; days around holidays; half-days |
| **N. Own data** | What trading actually costs here | Recent realized slippage and fill rates per symbol and time of day |

#### Rules for features
- **Availability timestamps:** every data source records when each value became *known* (e.g. short interest is published days after its settlement date; macro data at its release time; news at its publication time). A feature may only use values with `available_at ≤ decision_time`. For revised macro data, use first-release values (ALFRED vintages), not today's revised numbers.
- **No global scaling:** normalize with rolling windows or cross-sectional ranks only; never with statistics computed over the whole dataset.
- **Registry metadata:** each feature declares its family, lookback, data source, **data feed** (SIP/IEX, §3.5), availability lag and compute cost.
- **Tests:** every feature has a docstring, a unit test against hand-computed values, and a **lookahead test** (recomputing on truncated data gives identical past values).
- **Feature store:** computed once, versioned by feature-set hash, stored in Parquet.

#### More features isn't automatically better
Hundreds of features make it much easier for a model to find patterns that are only noise. So:
- **Family ablation:** a family is kept only if adding it improves walk-forward out-of-sample results: the Sharpe at 1.5× costs when both runs (with and without the family) make at least `ablation_min_trades` trades (model config, default 100), otherwise the paired per-session information coefficient (with minus without, t-statistic reported), because a Sharpe from a handful of trades is noise. Results go in the registry and journal.
- **Feature selection happens inside each CV fold**, never on the full dataset.
- **Clustered feature importance** (group correlated features, López de Prado) so similar features don't hide or inflate each other.
- **Stability check:** a feature that's important in one fold and useless in the next is treated as noise.
- Cap features per model (start ~50) and raise the cap only with evidence.

#### Rollout in phases
1. Families A–F, H, I, M: from bars only (milestone 5).
2. J: cross-asset ETFs and macro data from its publishers (not FRED, §3.1).
3. G: microstructure from historical quotes and trades (core ETFs first; storage-heavy).
4. K and L: positioning, news and events.
Each phase goes through ablation before the next starts.

#### Market state report
`wf market` prints (and the dashboard shows) a snapshot of the current regime: trend, volatility, breadth, rates, credit, news activity. The research agent's weekly digest includes it, so its hypotheses consider market conditions.

### 6.3 Models (in order; only move on if the previous one is solid)
1. Rules from §5 (baseline).
2. Regularized linear / logistic regression.
3. Gradient-boosted trees (LightGBM).
4. *(Later, optional)* small neural nets. Only if 3 shows real signal.

### 6.4 Validation
- **Purged, embargoed k-fold** cross-validation for tuning (labels overlap in time; purging removes leakage between folds).
- **Walk-forward retraining** for performance estimates: train on a rolling window, predict the next block, roll forward. The stitched out-of-sample result is the headline number.
- Feature importance (permutation / SHAP) logged per model version; flag models that lean on one feature.
- **Intraday datasets (milestone 5):** decisions every `grid_minutes` (15) from 09:45 ET on the live feed's (IEX) minute bars, reindexed to the full minute grid per session (prices carried forward inside a session only). Labels follow the engine's conventions: entry at the next bar's open, exit at the close of the bar `h` minutes later (or the session's last bar for `close`), never across the close, net of the estimated round-trip cost. Feature sets (`configs/features/*.yaml`) and model configs (`configs/models/*.yaml`) are validated with pydantic; the store is keyed by the feature set's hash (names, metadata, function source, dataset parameters).
- **Out-of-sample evaluation:** walk-forward predictions become trades with the §6.5 rules and each trade earns its label (the engine's entry/exit conventions, costs included); this panel simulation runs at 1x, 1.5x and 2x costs and is what model selection and ablation use, because the event-driven engine can't hold minute bars of a 350-stock universe in memory. The `model` strategy (`strategies/model_strategy.py`) runs the same predictions through the engine for chosen symbols and is what shadows and paper sleeves use. Every training run is a `walk_forward` run in the registry with one counted trial per test window.

### 6.5 From prediction to trades
- Trade only when expected edge > **2× estimated round-trip cost**.
- Size by predicted edge and inverse volatility, under the §4 limits.
- Per-trade stop, max concurrent positions, daily loss limit.
- Portfolio of signals across horizons; track each horizon's P&L separately.

### 6.6 Model registry
Every trained model is saved with: model version, feature set hash, training window, data hash, code commit, hyperparameters, and validation metrics. The live runner loads models only by registry version.

**Same features as at the training** (built 2026-12-26, running from version b142bb8 on; `features/check.py`): the feature set hash covers the text of the feature functions, not the code they share, and it changes with a comment or the order of imports. So `live_model` compares values instead: it computes the model's features on small made-up bars and compares them with those kept at the training (`feature_check.json` in the model's folder; for older models of `intraday_v1`, `configs/features/checks/`), with a tolerance of 1e-4. If they differ, or the check fails, it opens nothing, exits go on, and the runner sends a critical alert once a session. A `summary.json` that is missing or unreadable counts as a failed check. A failed check is tried again at the next poll; a real difference stays until the restart. A model with neither file of kept values isn't checked.

---

## 7. Evaluation

### 7.1 Metrics (every report)
Total return, CAGR, volatility, **Sharpe**, Sortino, **max drawdown** and duration, Calmar, turnover, average holding time, trades per day, win rate, average win / average loss, profit factor, exposure, total costs paid, P&L per horizon, and the same for SPY and the champion over the same period.

Definitions (shown in every report): returns are daily (equity at each session's last bar); Sharpe and Sortino are annualized with 252 sessions and a zero risk-free rate; max drawdown uses every bar, its duration the longest run of sessions below an earlier high; trades are FIFO round trips rebuilt from fills, one per (entry order, exit order) pair, net of slippage and commissions; turnover is traded value per year over average equity; exposure is average gross/equity; a trade's horizon is intraday, overnight or swing by sessions held. The benchmark (buy & hold SPY) runs through the same engine, costs and sessions.

### 7.2 Robustness checks
- **Cost stress:** 2× costs must still be profitable.
- **Deflated Sharpe ratio:** computed from the **global trial count** in the registry and shown, but **information only**, no pass or fail (owner, 2026-12-22). With 27,335 counted trials it asked for an annual Sharpe of about 7.7 over ten years, which good and useless ideas both miss. What decides instead is the main test below.
- **Block bootstrap:** confidence intervals for Sharpe and drawdown.
- **Random-entry benchmark:** must beat the 95th percentile of random entries with the same trade count and holding time.
- **Delay test:** executing one bar later should degrade results gracefully. A collapse suggests lookahead.
- **Sub-period consistency:** per month/quarter; flag strategies whose profit comes from a few days.
- **Parameter sensitivity:** look for broad plateaus, not sharp peaks.

Each check is a pass/fail/n.a. verdict against thresholds in `system.yaml` `research:` (milestone 3): 2x-cost net P&L > 0; the bootstrap Sharpe's 5th percentile > 0 (circular 5-day blocks); net trade P&L above the 95th percentile of random entries (same symbol, size and holding time in bars, intraday trades kept inside one session, the flat round-trip cost or, with per-symbol or tiered costs, the average the real trades paid, split-adjusted prices, holds settled at the end of a dead ticker's life); a one-bar delay keeps ≥ 25% of the Sharpe; ≥ 50% of months positive; the best 5 days ≤ 50% of the profit; grid neighbours keep ≥ 50% of the best Sharpe. Runs with a `long_hold` differ (§4). Plus Sharpe above the benchmark's. Cost stress and delay are reruns of `wf backtest`; `wf run` (walk-forward) reports the rest on the stitched out-of-sample result.

*A helper for study scripts* (`research/placebo.py`, 2026-12-24): how often a useless rule would hold a study's own bars. It takes out the average gain, flips the sign of whole blocks of days at random (trades of a day, overlapping holds and variants stay together) and judges every shuffle by the same bars. It is information about the bars, never a pass, not the p-value of a result, and writes nothing to the registry. With overlapping holds and short blocks its answer is too low (five-day holds, true rate 8.1%: 7.3% with blocks only as long as the hold, 7.9% with four times that), so blocks should be at least four times the hold (the script's author sees to that; the code can't know the hold). Every variant needs 50 of them, and its trades must be worth at least 20 equally busy ones. It doesn't suit lopsided results such as sold options: with rare large losses (one day in a hundred at about 33 times the usual daily noise) it said 2.2% where the true rate was 5.4%.

**The main test and the yearly error budget** (owner, 2026-12-22; built that day, merged as cd0879b, deployed 2026-12-22; bill interest and bond exposure added with b9b195e, deployed 2026-12-23, 00:22 ET; reasons and simulation in the [proposal](multiple_testing_proposal.md); settings in `system.yaml` `study_budget:`)
- **Budget:** 200 points a calendar year (UTC), each meant to buy a 0.05% chance of a false pass, so about 10% a year at most for *any* false research pass in the ordinary cases simulated, not counting large losses nobody declared. Measured with all points spent: about 3 to 4% a year for independent days, 5 to 6% at an autocorrelation of 0.10 and 8 to 9% at 0.20. That is no proven limit. The first year is 2027. Unused points expire. The settings can't change during a year: the registry compares each registration with the year's first.
- **Registration, before the run:** the study's journal entry holds one `main_test` block: name, rule, what the p-value tests, benchmark, price (1, 3 or 10 points), sample dates, the bars that must hold too (always `cost_stress`, a profit at 2x costs), which data related work has already seen, whether gains are capped (`capped_gain`, never optional), and optionally a strategy config. A rule that can lose far more than it can gain on one trade (short options or volatility, carry) says `capped_gain: true` and then also `largest_loss`: the largest plausible loss (not the largest seen) with everything open at once, as a share of the account. Once the entry is committed, `wf study register <entry>` records it with the commit and spends the points, whatever happens later. Only a person can.
- **Refused:** more points than the year has left, a second main test for a study, a name or study that has already run, an entry or config that isn't committed, a sample after the research cutoff or before 2002-07-31, TLT's first daily return in the available prices (`bonds_start`; earlier years stay open to exploration). With a strategy config also: bond returns or bill yields that are missing or too old. Before anything is logged also: daily returns that miss a session of the exchange calendar or have an extra one (a day without a position is 0), missing values, or two checks of the same name (this one at the recording). A registered test runs once and only as its study.
- **The p-value** is computed by the registry, never handed in: one-sided, on the daily returns after 1x costs minus the benchmark's, with a Newey-West error of 5 lags (never below the plain one) and Student's t. That error is multiplied by 1.10 (`error_factor`), because it is too small when days depend on each other. With fewer than 100 separate trades or entry dates, that number is the sample size. For 1, 3 or 10 points a long sample needs a gain of about 3.62, 3.26 or 2.83 Newey-West errors.
- **Marked to market daily:** a trade held for k days books each day's change, never its k-day return on every day. Returns or gains with an autocorrelation above 0.40 at any of the first 5 lags can't pass.
- **Rare losses:** with `capped_gain: true`, two sessions with the declared loss are added before the test, because a sample often holds none. If the strategy lost more than that on any day, it can't pass.
- **Stock and bond exposure is no gain:** the test is made on the gain and again on the gain less its exposure to SPY and to long Treasury bonds (TLT, `bonds`), and the worse p-value counts (a third test follows below). One regression gives the gain's betas to both, today and yesterday; for each fund the sum of its two betas, times its return (less bills if the benchmark is `cash`), comes off. A negative sum counts as zero, and a remainder that is only rounding noise is no gain. This holds for every benchmark: SPY plus half as much in TLT (possible through leveraged funds) passed against SPY in 1 / 3% of ten-year samples (3 / 10 points) when TLT's Sharpe was 0.3, and in 22 / 38% when it was 0.8; now in none. An ordinary 60/40 mix never passed against SPY. Unless the benchmark is `cash`, the strategy's Sharpe must also be above the benchmark's on the same sessions. TLT's daily returns with distributions are always needed, and SPY's too if the benchmark isn't SPY; `wf backtest` reads TLT from the bar cache.
- **Always holding the same is no gain** (built 2026-12-23; `research/holding.py`): a third test at the p-value that was paid for; the worst of the three counts, and the run keeps which one decided. The strategy must beat a copy of itself that holds each of its symbols all the time, at about the strategy's own average share of the account, without costs (idle cash earns bills if the benchmark is `cash`). So a premium that comes from just sitting in a fund (credit, short bonds, preferred shares, municipal bonds, sold volatility) can't pass, whatever the fund and the benchmark.
  - *How the copy is built:* for each session, a symbol's share is the strategy's average over the sessions on which it had a price, **without the 252 sessions that follow** (`holding_gap_sessions`). Otherwise a stock bought because it rose would count as held during that very rise, which is unfair to rules that buy winners and too kind to rules that buy losers. Then what the copy holds too little over the symbol's whole listing is added in equal parts to every session, and what it holds too much is taken off in proportion: in total it holds as much as the strategy did. Without this top-up, a fund bought late in a short listing would pass as before. Long and short positions are averaged apart.
  - *No lookahead:* it is a comparison made after the run, with the whole sample. Nothing of it reaches a decision.
  - *Where it comes from:* `wf backtest` computes it from the run's fills, the stored prices, splits and distributions, and refuses if the rebuilt positions don't match the account. Nothing is declared. A later company under the same ticker is a symbol of its own. A run that differs from its copy by less than 5% of its own volatility (`min_active_share`) counts as just holding.
  - *The copy can borrow:* in one symbol it never holds more than twice the strategy's largest position. Where many short listings overlap, it can hold more than the account for a while (up to twice in the simulations, up to about three times in an extreme made-up case) and then pays the bill rate on the excess if the benchmark is `cash`; over the whole sample it holds as much as the strategy.
  - *What it costs:* a rule must earn its gain by choosing **when** or **what**. A position that is always on never passes, even a good one, and timing a single fund can hardly pass. With a true Sharpe ratio of 1.0 and ten years of data, a rule that times one credit fund passes in 7.6 / 15.9% of samples (3 / 10 points) if it is in half the time, and in 0.9 / 2.8% if it is in 80% of the time; without this test in 41.3 / 58.8% and 42.4 / 60.2%. Stepping aside only to lower the risk doesn't count as a gain either. Slow effects lose most: real momentum that lasts about a year passes about half as often as without this test (7.9 / 16.9% instead of 15.6 / 27.3%), and picks of the year's winners kept for a year in 4.3 / 11.9% instead of 65.7 / 81.9% (audit).
  - *Studies registered before this rule* get it too, with its default values. It only makes the test stricter. None was registered when it was added.
  - *Not covered:* positions that depend on returns **more than a year back**, through the look-back, the holding time or an exit that waits for a price.
    - If all stocks earn 6% a year beyond SPY (an assumption), these pass without skill: the losers of two years in 3.2 / 7.2% of samples, the year's losers kept for a year in 4.1 / 11.4%, the month's losers kept for two years in 8.6 / 17.4% (the last two from the audit's own simulation).
    - In another made-up case, 20 holdings with a steady premium of 5 or 8% a year and no link to SPY, each bought 20% below its high and kept until a new high, pass in about 0.5 / 2% (audit).
    - On listings of about a year a small bias remains, too kind to losers and too strict on winners (mean t in the table): if stocks earn 6% more, buying losers passes in 0.5 / 1.3% when each is listed for one year (audit) and in 0.2 / 1.1% at 1.5 years.
    - Slow rules in one fund can stay a little above the rate paid for: holding more of an ultra-short fund when it is cheap passes in 0.1 / 0.4% here, and in 0.4 / 1.6% in the auditor's version of that rule, where 0.15 / 0.5% was paid for.
    - Positions opened and closed within a day aren't in the copy (none is held at a close; the round trip should cost more than such premiums pay). A premium that is higher at some times than at others counts as skill.
    - Study scripts hand in the copy themselves (`always_holding` with their daily positions, and `flat_overnight` if nothing was ever held at a close). The audit must check these.

  Share of ten-year samples that pass, for 3 / 10 points (paid for: 0.15 / 0.5%), against `cash` unless it says SPY; made-up returns, 4,000 samples a row, 1,000 for the rows with 300 stocks; `docs/research_journal/scripts/2026-12-23-always-holding-simulation.py`. The ultra-short fund pays 1% a year above bills at a volatility of 0.9%; the credit fund has a Sharpe ratio of about 0.5 beyond SPY and TLT. "Skill" is a true Sharpe ratio of 1.0 beyond both: a constant gain added while a position is held. Stock rules hold ten stocks, picked anew each week unless it says yearly. "Plain average" is the copy without the gap and the top-up. The last column is the mean t of the third test alone: without skill it should be 0. Rows with 300 stocks have only 1,000 samples: differences below about 0.5 points mean nothing there.

  The rate paid for holds in these simulations for rules whose positions depend on at most the last year's returns, for listings well over a year long and for premiums that don't change over time. The cases under "Not covered" above are outside it; a main test of such a rule must say so in its entry, and the audit judges it.

  | Rule | Without the third test | Plain average | As built | Mean t |
  |---|---|---|---|---|
  | Holds a credit fund | 4.7 / 11.3% | 0.0 / 0.0% | 0.0 / 0.0% | 0.00 |
  | Holds an ultra-short fund | 57.2 / 73.7% | 0.0 / 0.0% | 0.0 / 0.0% | 0.00 |
  | Holds both, half each | 15.9 / 28.8% | 0.0 / 0.0% | 0.0 / 0.0% | 0.00 |
  | Ultra-short, only in the second half | 20.0 / 34.4% | 0.0 / 0.2% | 0.0 / 0.2% | 0.01 |
  | Ultra-short, each in its last year of two | 57.4 / 73.5% | 0.1 / 0.3% | 0.1 / 0.3% | 0.00 |
  | Ultra-short, each in its last half year of one | 59.3 / 75.3% | 0.1 / 0.1% | 0.0 / 0.2% | 0.02 |
  | The same, volatility 0.3% | 100.0 / 100.0% | 0.1 / 0.2% | 0.1 / 0.2% | -0.01 |
  | Ultra-short, in at random half the time | 19.1 / 33.1% | 0.1 / 0.2% | 0.1 / 0.2% | -0.03 |
  | Ultra-short, in at random 95% of the time | 55.5 / 72.0% | 0.0 / 0.2% | 0.0 / 0.2% | 0.03 |
  | Ultra-short, another of four each week | 59.0 / 74.1% | 0.1 / 0.3% | 0.1 / 0.3% | 0.02 |
  | Ultra-short, in after a good month | 20.2 / 34.1% | 0.0 / 0.2% | 0.1 / 0.2% | 0.02 |
  | Ultra-short, in after a bad week | 20.1 / 35.0% | 0.1 / 0.2% | 0.1 / 0.2% | 0.00 |
  | Ultra-short, in after a bad year | 16.4 / 33.3% | 0.1 / 0.4% | 0.1 / 0.2% | 0.02 |
  | Ultra-short, more of it when it's cheap | 56.3 / 71.2% | 0.2 / 0.6% | 0.1 / 0.4% | 0.09 |
  | 300 stocks, the month's winners | 0.1 / 0.2% | 0.0 / 0.0% | 0.1 / 0.2% | -0.02 |
  | 300 stocks, the month's losers | 0.1 / 0.1% | 0.1 / 0.1% | 0.1 / 0.1% | 0.02 |
  | Winners, listed one year | 0.1 / 0.3% | 0.0 / 0.0% | 0.0 / 0.0% | -0.78 |
  | Losers, listed one year | 0.0 / 0.2% | 0.0 / 0.2% | 0.0 / 0.1% | 0.80 |
  | Winners, listed 1.5 years | 0.0 / 0.1% | 0.0 / 0.0% | 0.0 / 0.0% | -0.33 |
  | Losers, listed 1.5 years | 0.0 / 0.1% | 0.0 / 0.1% | 0.0 / 0.1% | 0.31 |
  | 300 stocks, the year's losers | 0.1 / 0.2% | 0.1 / 0.2% | 0.1 / 0.2% | 0.05 |
  | Stocks earn 6% more: the month's winners | 8.2 / 16.6% | 0.0 / 0.0% | 0.0 / 0.4% | 0.04 |
  | Stocks earn 6% more: the month's losers | 8.1 / 17.1% | 0.6 / 1.4% | 0.1 / 0.3% | 0.00 |
  | The same, losers, listed 1.5 years | 9.1 / 17.7% | 8.1 / 16.8% | 0.2 / 1.1% | 0.39 |
  | Stocks earn 6% more: losers of two years | 7.7 / 15.4% | 7.7 / 15.4% | 3.2 / 7.2% | 1.39 |
  | SPY plus an ultra-short fund, against SPY | 59.2 / 74.4% | 0.0 / 0.0% | 0.0 / 0.0% | 0.00 |
  | SPY plus a credit fund, against SPY | 5.4 / 11.3% | 0.0 / 0.0% | 0.0 / 0.0% | 0.00 |
  | The month's losers, against SPY | 0.0 / 0.1% | 0.0 / 0.1% | 0.0 / 0.1% | 0.00 |
  | Fat tails: holds a credit fund | 4.2 / 10.4% | 0.0 / 0.0% | 0.0 / 0.0% | 0.00 |
  | Fat tails: ultra-short, half the time | 21.7 / 36.4% | 0.0 / 0.1% | 0.0 / 0.1% | -0.01 |
  | Fat tails: the month's losers | 0.0 / 0.1% | 0.0 / 0.1% | 0.0 / 0.1% | 0.01 |
  | Skill: stocks long, new picks weekly | 37.0 / 55.6% | 29.6 / 47.8% | 29.6 / 47.7% | 2.68 |
  | Skill: stocks long and short, weekly | 43.5 / 60.6% | 43.1 / 60.2% | 43.0 / 60.1% | 2.84 |
  | Skill: stocks, in cash 90% of the time | 32.3 / 52.8% | 29.9 / 50.4% | 30.0 / 50.4% | 2.58 |
  | Skill: stocks long, new picks yearly | 37.3 / 56.7% | 26.5 / 43.6% | 26.5 / 43.5% | 2.56 |
  | Skill: 300 stocks, the year's winners | 57.6 / 75.0% | 2.1 / 5.9% | 49.8 / 69.2% | 3.14 |
  | Skill: 300 stocks, the quarter's winners | 43.7 / 62.2% | 10.4 / 21.0% | 39.1 / 56.8% | 2.92 |
  | Skill: 300 stocks, the month's losers | 37.2 / 58.8% | 37.2 / 58.8% | 34.3 / 54.7% | 2.83 |
  | Skill: one of four credit funds, weekly | 39.9 / 57.2% | 32.8 / 51.1% | 32.8 / 51.1% | 3.14 |
  | Skill: credit fund, in 10% of the time | 30.6 / 51.3% | 22.4 / 40.5% | 22.3 / 40.3% | 2.40 |
  | Skill: credit fund, in half the time | 41.3 / 58.8% | 7.6 / 15.9% | 7.6 / 15.9% | 1.67 |
  | Skill: credit fund, in 80% of the time | 42.4 / 60.2% | 0.9 / 2.7% | 0.9 / 2.8% | 0.91 |
  | Skill: stocks long, weekly, against SPY | 42.4 / 59.2% | 34.8 / 51.8% | 34.8 / 51.8% | 2.69 |
  | Skill: the year's winners, against SPY | 61.8 / 77.5% | 2.0 / 5.4% | 54.8 / 70.8% | 3.12 |
  | Skill: fat tails: stocks long, weekly | 38.0 / 55.7% | 30.8 / 48.0% | 30.6 / 48.0% | 2.70 |
  | Skill: fat tails: the year's winners | 58.2 / 73.2% | 2.1 / 6.1% | 50.8 / 68.3% | 3.15 |
- **SPY or `cash` as benchmark:** a market-neutral strategy can hardly pass against SPY, because SPY's own ups and downs drown its gain. It may declare `cash` before the run, and a pass then counts like any other, also for the promotion clock (§8.3).
  - It must name its `risk_premium`: what its trades naturally earn, such as bonds or sold volatility, or why nothing. The code removes exposure to SPY and TLT and what always holding the same would have earned; the audit judges the rest.
  - *Bill interest is never a gain:* in `wf backtest`, the 3-month T-bill's return times the share of the account that was invested at the previous close (net of shorts) comes off each day's return, so a bill fund gains nothing and idle cash costs nothing. The yields are the US Treasury's own daily 13-week bill rates (bank discount), read from the local file `study_budget.bill_yields`, which the nightly refresh keeps current (`wf data bills` by hand): each night uses the last yield up to the session before, at most 7 days old. A missing file or a longer gap is refused at registration, before any points are spent, and again before the run. The run keeps the daily returns it was judged on (`main_test_returns.parquet`) and hashes of the bond and bill returns. Study scripts pass the bill returns as benchmark and count them on idle cash too; a cash series of zeros is refused. Premiums that TLT doesn't share, such as those of short bonds and credit, are covered by the bar above.

  Chance to pass with ten years of data, for 3 / 10 points (simulated: normal returns, SPY with a Sharpe of 0.8 and a volatility of 16%, neutral strategies with 10%, bond exposure removed as well; before the "always holding" bar, which lowers it as its table shows):

  | True annual Sharpe | Stocks with beta 1 against SPY (Sharpe of the gain) | Market-neutral against cash | Market-neutral against SPY |
  |---|---|---|---|
  | 0.5 | 4 / 9% | 5 / 11% | 0 / 0% |
  | 1.0 | 44 / 61% | 42 / 59% | 0 / 0% |
  | 1.5 | 92 / 96% | 92 / 97% | 0 / 1% |
- **Research pass:** p within what was paid (1 point: 0.0005, 3: 0.0015, 10: 0.005), at least 252 sessions and 30 trades or dates, every named bar met and no other check failed. **Lead:** the bars hold, the rest doesn't. **Undecided:** a bar failed, or one of the three rules above rules a pass out. Registrations and results can't be changed or deleted.
- **Everything else is exploration:** unlimited, counted as trials, never a pass. That includes every run from before.
- Half of the companies ranked 101 to 1,500 is closed to exploration from now on and kept for main tests: the reserve (§9.4). Earlier studies saw both halves.
- A strategy that should be able to reach the paper account (§8.3) names its config, and its main test is `wf backtest --study <entry>`. Walk-forward runs and models can't be main tests yet.
- *What code can't see:* a renamed second try, data that was looked at before, a wrong `capped_gain`, a risk premium that isn't named, or the number of `events` a study script hands in. Nor can it see a `largest_loss` that is too small: declared just above the sample's worst day instead of the largest plausible one, a rule with rare losses passes as if it had declared nothing (simulated with 30 trades, of which 5% lose 19 times the usual win: up to 393 times the paid rate; one crash a year among ordinary days: 4 to 5 times). Nor a day without data that a script enters as 0, or market exposure booked two or more sessions late. Only the audit before each merge catches these.

---

## 8. Paper trading: champion and challengers

### 8.1 Setup
- **Champion:** the current best strategy/model set, trading the **Alpaca paper account** (free, simulated $100k).
- **Challengers (max 6, `paper.max_challengers`; 3 until 2026-12-22):** run in **shadow mode**: the same live data goes through the project's simulated `Broker` with the cost model in use (§3.3), producing forward P&L without placing orders. Implemented as a nightly replay of the forward period through the backtester on the strategy's live feed: the simulated broker is deterministic and causal, so this equals a bar-by-bar shadow, with research's own code.
- **Sleeves:** each strategy that places paper orders is a *sleeve* with its **own Alpaca paper account** (keys `<PREFIX>_API_KEY/_SECRET_KEY`), its own order database and its own reconciliation, so sleeves never share positions. Besides the champion, an **intraday execution probe** (milestone 4: ORB on the core ETFs, second paper account) records real minute-level fills from the start, because costs decide short-horizon strategies; it is not a champion. A sleeve without keys runs as a shadow.
- Same code path for both; only the broker differs.
- **Model sleeve** (milestone 6 follow-up): a registered model traded live on its own paper account through the `live_model` strategy, which computes the model's features from the live window with the training code (`features/compute.py`, shared with the dataset builder; parity tested) and trades them with the model rules. Its first job is measuring stock execution costs, so its cost bar can be set below the research cost. Intraday warm-up history is adjusted for corporate actions as of the session being traded, as the training set is.
- **Municipal New Year sleeve** (`muni_new_year`, 2026-12-22): 25 municipal closed-end funds on the $1,000 `ALPACA_WEEK` account, bought at the open with four sessions left in the year, sold at the open after January's fifth close, cash otherwise. It collects data once a year; it is not a champion or a challenger. It is the only sleeve with a holding exception (§4). A purchase left unsent by an outage is dropped at the open; the next close decides whether it is still in time.
- **Model challengers** (`paper.model_shadows`, milestone 6): a registered model version on forward data.
  - Each evening its features are computed for the recent sessions by the training dataset code (parity by construction, and tested), predicted with the saved model, and scored once labels are known: forward IC and the research trade simulation at 1x/1.5x/2x costs.
  - Each evening adds a line to `predictions.log.jsonl` beside the predictions: sessions written, rows, model version, hashes of the feature set and of the code, git commit ("unknown" in the image, which has no git), and the file's checksum before and after.
  - Sessions written by another version are never written again; a change of version, or of the file between two evenings, sends a warning. They are not replayed through the event engine (it can't hold a 350-stock minute universe); the panel simulation is how research judged them.
  - Shadows plus model shadows: at most `paper.max_challengers` (6). Model shadows and the model sleeve name an exact version in `configs/`; a retrained version is used only once it is written there.
  - *None runs since 2026-12-25 (version d64d2cb): the two 15- and 30-minute shadows were stopped by their own rule, and `retrain.configs` is empty. Their versions are read once in January 2028, by a script with frozen code ([entry](research_journal/2026-12-25-model-shadows-second-reading.md)).* (`latest:<config name>` still resolves to the newest version, but no config uses it.)

### 8.2 Live runner
- Market hours loop on minute bars for the intraday sleeves; daily sleeves act at configured times (`paper.decision_time` 16:20 ET, `paper.submit_time` 09:20 ET the next session).
- One sleeve's error is alerted and the other sleeves still get their turn, in every job. A sleeve that couldn't start (broker down, or halted and since resumed) runs its startup checks again before its next job.
- Each cycle: fetch latest bars → compute features → model predictions → target positions → orders. Risk checks before every order. The strategy code is the backtest's: the runner rebuilds the backtest's frame (bars + causal `prepare` features) on the bars so far and calls `on_bar` with the real account; target weights go through the engine's sizing code (`engine/sizing.py`).
- Daily (swing) sleeves decide after the close once SIP bars are final (16:20 ET) and send **marketable day limits** before the open (09:20 ET; limit a configured distance through the last close), matching the backtest's next-open fill; what hasn't filled is cancelled at 09:45 (`paper.fill_check_time`), except exits of `flatten`. Opening-auction orders (`limit_on_open`) are supported but not used: Alpaca paper let some expire inside their limits. *Live, they may not be allowed:* Alpaca's [plan page](https://alpaca.markets/elite) (read 2026-12-22, not confirmed with Alpaca) lists opening- and closing-auction orders (MOO/LOO, MOC/LOC) and IOC as "Not included" in the commission-free plan; they come with Smart Router ($30,000 minimum net deposit, a commission, for example $0.0040 a share). The [order documentation](https://docs.alpaca.markets/docs/orders-at-alpaca) marks them "Yes*", contact the sales team, and "No" for fractional shares. The paper account accepts them, so paper success proves nothing here. If the bars can't be read, the read is repeated, `paper.decision_attempts` tries in all, `paper.decision_retry_seconds` apart, before anything is decided or stored. *Deployed 2026-12-23, 00:22 ET (first evening job 2026-12-23):* the same holds when the read works but no symbol has the session's bar yet; missing daily bars are asked for again until midnight New York at the end of the next session. After the last try one critical alert says so, and `wf paper decide` makes the decision up once the bars are there. If only part of the bars is missing, the sleeve decides on the others and warns, from 5% of its current symbols or if any it holds is among them. A daily decision's orders are stored first, then the strategy's state, then the last tick, so a partial basket is never taken for complete. Repeating the decision completes it and cancels orders of the first try that it no longer wants; an order for the same symbol and side keeps its first size, with a warning. If nobody repeats it, the stored part is sent at 09:20. For each stock only the newest decision's unsent orders are sent; older ones are cancelled (`replaced`), and older orders for other stocks stay. *Built 2026-12-23, running from version 791ee63 on:* those get their limit from the newest close (`repriced`), as the backtest never fills at an older price. A purchase is sent at most one session late, and late only if the last evening's decision ran; otherwise it is dropped with a warning (`too_late`). Exits are never dropped for being late. If the stock has no bar that evening, or its close is outside `paper.late_price_low` to `late_price_high` times the old one (perhaps a split), nothing is repriced: a purchase is dropped, an exit keeps its old limit with a critical alert. After a split the price collar refuses that limit, but only if a close from after the split is known; without one only the split check below can stop the exit. No risk limit changes. *Built 2026-12-23, running from version 791ee63 on:* before the orders go out at 09:20, each daily sleeve asks Alpaca for splits, stock dividends and symbol changes of their stocks, up to and including today. What counts is one after the order's shares were counted (the decision's close; for a stock already held, the day its position was opened). Purchases are then cancelled, and so are exits after a reverse split or a new symbol, with a critical alert. An exit after a split into more shares goes out, with a warning: it can't sell too many. A stopped exit goes out `paper.split_stop_sessions` sessions after the ex-date if the broker still shows our number and the symbol, unless the price shows the reverse split, or there has been no close since it. Without an answer within `paper.split_check_seconds`, and never later than 09:27, all orders go out unchecked, with one critical alert. *Built 2026-12-23, running from version 791ee63 on:* if the broker can't be reached at 09:20, the sleeve tries again every minute before 09:27, with every check made afresh; an order that got no answer is looked up by its client order id first. From 09:27 a later try begins no further order. An order that a check has refused is cancelled if it still reaches the broker. One critical alert at 09:27 if a sleeve's orders are not all out by then, one info if a later try finished the job. A forced holding-limit exit replaces the strategy's order in that stock, unless that is a market order closing the whole position. Intraday sleeves save the state before sending. Intraday sleeves send **marketable limits** (`limit_offset_bps` through the last price) and stop orders for protective exits; they stop opening positions on bars older than `stale_bar_seconds` and flatten from 5 minutes before the close, re-pricing unfilled exits every minute.
- Live bars: the collector owns the account's single market-data websocket (§3.5); the runner polls the latest complete IEX bars over REST each minute, at a fixed second (`paper.poll_second`, 8), so an order goes out about 9 s after its bar ended. The backtest fills at the open of that same next minute.
- **Paper equity, two figures** (`equity.jsonl`): `equity` is the broker's, read at 16:30 at after-hours prices; the loss limit, the promotion gates and the pages use it. `equity_at_close` (since 2026-12-23) values the positions at the official closing prices, as the replay does; the paper-against-replay comparison uses it and shows the broker's figure beside it. It is left out if a price is missing or the job runs on a later day. Sessions without it, all older ones among them, keep the broker's figure (`at_close` false in `tracking/sessions.csv`). Slippage of stop orders counts from the stop price, in the daily summary too.
- Safety: kill switch (`STOP` file, for one sleeve or for all; `wf paper resume <sleeve>` removes only the sleeve's own, `resume --all` only the one for all; it sends nothing new and cancels entries).
  - *Built 2026-12-23, running from version 791ee63 on:* a halt and a `STOP` file alike keep working orders that only close a position, protective stops above all, up to the shares the broker shows. A sleeve that halted itself still checks its loss limit, and an intraday one still goes flat before the close and sells shares held over a night from the open on; all leave out a stock whose shares differ between the sleeve's book and the broker, or for which Alpaca lists a split today while the broker still shows the old number (`flatten` by hand: a reverse split only). Under a `STOP` file none of this is sent, only `flatten` by hand.
  - *Before that version* both also cancelled stops and other sales, and a halted sleeve neither checked its loss limit nor sold before the close.
  - *Built 2026-12-26, running from version b142bb8 on:* open orders placed on the website count first when `flatten` closes a position. Its exit is for the shares they leave; if they may close all of them (an order for an amount in dollars always may), it sends none and doesn't cancel the sleeve's own working stop or exit there. That protection may be short: the sleeve's book doesn't know a website order, so the next reconciliation halts the sleeve, and at a halt website orders for a number of shares that cover the position end the sleeve's stop (one in dollars doesn't). `flatten` names every position that ends up without a working exit for its full size and alerts; `wf paper flatten` then ends with exit code 1.
  - Also: max daily loss (flatten and halt; the backtest has no such limit; checked at every reconciliation in the session, for daily sleeves every 15 minutes, with a second look before it trips; under a `STOP` file it only alerts; *before version 791ee63* daily sleeves checked it at 09:20 and 09:45 only, and not at all under a `STOP` file), max order size, position reconciliation at start and end of day, heartbeat file (one that is old, or more than 60 seconds in the future, marks the container unhealthy; Compose shows that but does not restart it; a long job writes it itself, but only on real progress, so a job that hangs still shows).
- Logging: every signal, prediction, order and fill, with the price at decision time.
- **Shadow comparison:** daily, replay the day in the backtester and compare with the paper results. Track the gap; it's the reality check on the cost model. Known difference (2026-12-23): paper refuses purchases that the backtest makes, so the gap is not only costs. Average slippage and fill differences are weighted by dollars. The rest of this list is deployed since 2026-12-22, 22:26 ET (first evening job 2026-12-23; `live/shadow.py`, `live/runner.py`, `live/oms.py`):
  - *Volume:* a replay on IEX minute bars prices its orders against the market's estimated volume: IEX volume times the ratio of full-market to IEX daily volume over the previous 20 sessions, never the session's own. Where that is unknown it uses the IEX volume, which makes fills too dear, and the summary says so.
  - *Start:* paper and simulation both start from the account's last equity before the sleeve's start. Fills of positions decided before it are left out of the comparison and shown separately.
  - *Daily sleeves* report two numbers: the overnight move from the last close to the open ("the market, not a cost") and the fill against the open, with the number of orders and the standard error. Without opening prices the line falls back to the last close. *Intraday sleeves* compare with the decision price, the last bar's close.
  - *Fill times* are the broker's; the project's only if it gives none or an impossible one.

### 8.3 Promotion and demotion (automatic)
A challenger **replaces the champion** only if its exact strategy config has a research pass (§7.2). Since the change of 2026-12-23 that also means beating always holding the same positions, so a strategy that is always in the same funds can't be promoted, and one that times a single fund hardly: with a true Sharpe ratio of 1.0 it passes in 7.6 / 15.9% of ten-year samples (3 / 10 points) if it is in half the time, in 0.9 / 2.8% at 80% of the time. It must also meet these on forward data:
- It is judged **once**, on exactly its first 252 sessions after the pass (`look_sessions`), with ≥ 100 trades in them. On all other evenings only its progress is shown, without any comparison.
- It beats the champion's paper account on net P&L and Sharpe over the same sessions, with block-bootstrap confidence ≥ 90%.
- Its forward Sharpe is within the range its backtest predicted (otherwise its backtest was probably overfit, even if the forward results look good).

*What passing means* (added 2026-12-24, no gate changes): passing the paper comparison means "not refuted", not "proven"; the proof comes from the main test (§7.2). A challenger exactly as good as the champion passes the one-year profit comparison in about 10% of cases, one with a true Sharpe of 2.0 in about 55% (calculated, not simulated; assumes a champion with a true Sharpe of 0.59, equal volatility, a correlation of 0.5 and normal returns, and leaves out the other conditions).

The champion is **demoted** (to the previous champion, or to cash) if forward results fall below the 5th percentile of its backtest bootstrap distribution, or if drawdown exceeds a configured limit.

Every promotion and demotion is logged, journaled and alerted.

**The one look** (owner, 2026-12-22; deployed 2026-12-22, 22:26 ET; clocks and looks are in the registry's `challenger_clocks`):
- *Start:* the clock starts at the first evening review that sees the config with its research pass. Only later sessions count, so a start date in the past gains nothing. The reference for the backtest range is the run that passed.
- *Runner down on the day:* judged at the next review, on the data up to the fixed session, never on later data. The same on an evening with a demotion.
- *Changed strategy config, feed or start date:* a new clock from that evening, unless this config had its look before: a config is judged once, under any name, feed or start date (two clocks of one config can run, only the first look counts). A changed config also needs its own research pass.
- *After a failed look:* no second one for the same config, ever; a changed config needs its own research pass and a new year. If two pass on one evening, the better one is promoted and the other has used its look.
- *A repair of stored data isn't covered (2026-12-25):* a shadow's past is replayed every evening, so a repair, such as dividends added later, silently changes the record a running clock is judged on. No clock runs now. Before the first one starts, a rule is needed: write down cause, date and the change of the record, or start a new clock.
- The comparison uses the whole paper account, whichever champion traded it; it must have 95% of the sessions.

**A fair comparison** (built 2026-12-23, running from version 791ee63 on, both options off in `paper.promotion`; no threshold changes):
- *Why:* a challenger's replay buys by the backtest's rule, the champion's account by paper's, which refuses many purchases (§5). In rising markets that favours the challenger. And any new backtest a person makes under the champion's name becomes its demotion reference.
- *`same_purchase_rule`:* every strategy shadow's replay checks purchases by the rule of the champion's sleeve, whatever its own config says: `net_pending_sells` if the sleeve has `buy_after_sells` or `risk.net_pending_sells`, else `gross_counts_pending`. A shadow on minute bars gets `gross_counts_pending` under `buy_after_sells`, which is for daily sleeves only.
- *Clocks:* the replay recounts all its past sessions by the new rule, but the account traded them by the old one. So with the option on, the sleeve's rule is part of a challenger's clock: switching the option on or off, or changing the sleeve's rule, starts a new clock that evening. A config that had its look gets no second one. Since a change just before session 252 gives a challenger a fresh year, the evening summary shows, until the look, how often a clock was restarted (for any reason). The look's own line and the promotion's reason don't repeat it: check it before trusting a promotion.
- *`demotion_runs`:* strategy config name -> run ID of the backtest its demotion (and the daily review's P&L band) uses. It must be a backtest made by a person, without the holdout, at 1x costs, with at least 252 daily returns and the champion's strategy, parameters, symbols, timeframe and feed; the name may differ. A pin that can't be used, and a champion without an entry, fall back to the newest run with a warning. The daily summary names the pinned run and warns if a newer one exists under either name or if it was made with another purchase rule than the sleeve's. Not checked: its dates, the universe list and cost table of that day, and other portfolio settings.
- *The champion's record isn't restarted* when its sleeve's rule changes: that would forgive its losses. The price: its sessions from before the change were traded by the old rule, but are measured against a reference made by the new one. If the old rule left it less invested, that makes a demotion likelier after a rising market and less likely after a falling one. The summary doesn't point this out.
- *Shorting:* a run config with `shorting_enabled` can't be replayed under `net_pending_sells` (long only): its shadow then fails each evening, with the reason in the summary.
- *Rolling back:* an image from before these options refuses a `system.yaml` that sets them, but that can't happen by going back to an older image: `configs/` is copied into every image and mounted nowhere, so each image brings its own config. What to know instead: a switch that is on only in the newer image is off after going back. Without the option the open clocks start again. (Corrected 2026-12-24.)
- *A strategy must fit the sleeve* (`live/fits.py`, always on, one check for all): no hold only research may test, no fractions with an order type that can't have them, no minute bars under `buy_after_sells`. A challenger that doesn't fit isn't judged, and its look isn't used up. A demotion goes to cash if the previous champion doesn't fit; if even cash doesn't, the sleeve is halted. A file that is there but can't be read at that moment sends nobody to cash: the next review tries again. A champion that doesn't fit is never saved. A winner is checked once more before its look and promotion are recorded; if it no longer fits, nothing is recorded and the next review judges again. A demotion that can't be written to the registry still holds, with a critical alert (2026-12-24).
- *If a saved champion no longer fits at the start* (the sleeve's options were changed), the other sleeves start as usual, with a critical alert. The champion's sleeve is halted and runs `cash_config` only so that it can be looked after: purchases are cancelled, the account is still reconciled, and the loss limit, STOP and `paper flatten` work. It decides nothing, its positions stay unless the loss limit or `paper flatten` sells them, nobody is judged and it isn't compared with a replay. The 09:45 fill check leaves it out, so that an intraday champion's stop stays; its positions aren't closed before the close (`paper flatten` does it). Cash is not saved or recorded as the champion. After the correction: restart the runner, then `paper resume`; a resume before that is undone before the sleeve's next job. If cash can't run there either, the sleeve is not started, and its orders and positions can only be handled on Alpaca's website (`paper status`, `halt`, `flatten` and `check` say so).
- *Still not comparable:* real paper fills against modelled ones (09:31 against the open, missed limits, unfilled sales); paper's dollar limits and buying power; a challenger's backtest range, if its research pass was run with another purchase rule; model shadows, which don't use this replay; and the cost: a challenger that trades stocks at the open pays 4 bps a side in its replay, the champion's account about 9, roughly 5 to 8% a year in the challenger's favour (arithmetic; [known limit, decision after 2027-01-28](ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)).

*Implementation (milestone 6, `live/promotion.py`, `live/champion.py`, `paper.promotion`):* after the shadows, every evening for the champion.

- Confidence is a paired block bootstrap of the sessions both have; "within the range its backtest predicted" is the 5th–95th percentile band of block-bootstrapped backtest Sharpe over the same number of sessions; the demotion floor is the 5th percentile of bootstrapped backtest return over the same number of sessions (judged after 10 sessions), or a 15% drawdown.
- A champion is judged only on equity and sales since it became champion, so it doesn't answer for its predecessor.
- A promoted strategy takes over the champion sleeve in place (positions carry over and are rebalanced by its first decision); a demotion falls back to the previous champion, else to the `cash` strategy (sells everything at the next open). The current champion persists in `data/live/champion.yaml`.
- A promotion or demotion alerts (`champion changed`).
- *Merged 2026-12-25, running from version 5b18c82 on* (`live/champion_seen.py`): the runner records name, config and version of the champion in `data/live/champion_seen.json` and sends one critical alert at its start if they differ from the last ones recorded. It decides nothing, and a failure of the check is only logged.
- *Merged 2026-12-25, running from version 5b18c82 on* (`live/state_owner.py`): a sleeve's saved variables (`strategy_state.pkl`) carry the name, code and version of their strategy. If they belong to another strategy at a decision, they are renamed and not loaded, with a critical alert. A changed version of the same strategy keeps them, and a file without the mark loads as before. Model challengers have no study, so they only show progress; trading one would also need a live model sleeve (a later milestone).

---

## 9. The autonomous research agent

A scheduled Claude Code session that acts as the research team. It proposes; deterministic code and forward data decide.

### 9.1 Cadence (configurable)
The LLM is used only where it adds something code can't: forming hypotheses and writing new code. Everything routine is deterministic Python and costs nothing.
- **Daily, after close: no LLM.** A Python job (`wf review daily`) checks logs and metrics, flags anomalies (data gaps, unusual slippage, model drift, P&L outside expected range) with fixed rules, sends the alert summary, and appends a templated entry to the journal.
- **Weekly, at the weekend: the only scheduled LLM run** (the research session in 9.2). *As configured since 2026-12-22: four evenings a week, Sunday, Monday, Wednesday and Thursday 20:00 ET (`agent.weekday`, `agent.hour`); Monday's session audits earlier results.*
- **Event-triggered (rare):** an extra LLM session only if the champion is demoted or the daily review raises a critical anomaly. It counts against the monthly budget (9.5) and is skipped if the budget is used up. *Not automatic yet: nothing starts it; a person can (`wf agent run --mode triage`).*
- **Deterministic retraining (no LLM):** monthly refit (`retrain.weekday`) of existing models on a rolling window with fixed hyperparameters, skipped while the newest version already has the newest training window (windows move every `test_months`). A new version is used only once a person writes it into `configs/`. *No model is refitted at present: `retrain.configs` is empty (§8.1), and the service goes on with its other jobs.* Automatic sanity checks of new weights are not built; the daily review watches drift. This is the fast adaptation loop; the agent is the slow, creative one.

### 9.2 Weekly research session
1. Read **one pre-built digest**, `data/research/context/weekly_digest.md` (`review.digest_path`), generated by Python before the session: leaderboard, champion/challenger forward results, the week's anomalies, the last few journal entries, the ideas backlog and a list of past hypotheses (to avoid repeats). Kept under ~5,000 words. The agent reads code only when it needs a specific detail; the main logs are not for it (§9.4). The digest shows current paper results on purpose: they are this side's judge, and the agent can't rerun them.
2. Pick a few hypotheses, counting events, costs and the detectable edge before any backtest (new feature, new label, model change, new baseline strategy, risk/sizing change). Write each down **before** testing: the idea, why it might work, and what would falsify it.
3. Implement each on a new git branch, **with unit tests**, following the codebase rules.
4. Run experiments **on research data only** (§9.4), within the session's trial budget. Experiments run through `wf` commands (sweeps, walk-forward, reports) that print compact summaries, so the agent doesn't spend tokens reading large outputs.
5. Submit the best candidate (if any) to the **holdout evaluator**, at most one per hypothesis.
6. If it passes the gates, push an `agent/*` branch and open a PR. CI runs. Merging is done by a GitHub workflow, not by the agent: with autonomy `auto_shadow`, the PR auto-merges only if CI passes, the protected-path check passes and the PR came from the agent's branch prefix. The candidate then enters shadow trading as a challenger; it can be promoted only after a person has registered and run its main test (§7.2, §8.3).
7. Append a journal entry: hypotheses, trials, results (including failures), decision.

### 9.3 How it runs
- A Docker service `agent` runs Claude Code headless:
  ```bash
  claude -p "$(cat agent/prompts/weekly_research.md)" \
    --model opus \
    --append-system-prompt-file agent/AGENT.md \
    --settings agent/settings.json \
    --permission-mode dontAsk --permission-prompts none \
    --allowedTools "Read,Edit,Write,Bash(wf *),Bash(pytest *),Bash(git *),Bash(gh pr create *)" \
    --max-turns 60 --max-budget-usd 3 \
    --output-format json > agent/runs/$(date +%F).json
  ```
  Exact flags should be checked against the current Claude Code CLI reference when implementing. *As built (`walkforward/agent/runner.py`): the prompts are `agent/prompts/weekly.md` and `triage.md`, the caps come from `configs/system.yaml`, and the raw output goes to `logs/agent/` in the container, `experiments/agent/logs/agent/` on the host (§9.4).*
- **Authentication, two options (config `AGENT_AUTH`):**
  - `subscription` (default): a long-lived token from `claude setup-token`, passed as `CLAUDE_CODE_OAUTH_TOKEN`. Runs count against the Claude subscription's usage limits instead of per-token API billing. This auth doesn't work with `--bare` mode, so don't use `--bare` here.
  - `api`: `ANTHROPIC_API_KEY`, billed per token. `--bare` may be used. The dollar caps in 9.5 apply.
- Scheduled by APScheduler in the `agent` container (or host cron). Every run's cost (`total_cost_usd` from the JSON output), turns and duration are logged in the registry.
- `agent/AGENT.md` holds the agent's standing instructions: the ground rules (§2), protected paths, the trial budget, the journal format, and "report failures honestly; negative results are valuable".
- Optional: a GitHub Actions workflow using `anthropics/claude-code-action@v1` to review the agent's PRs.

### 9.4 Guardrails

Enforced in code and infrastructure, not just in the prompt:
- **Data separation:** the agent's only market data is `data/research/`, which holds data up to `RESEARCH_CUTOFF` (rolling: today minus 6 months). A nightly job materializes this snapshot, **including derived artifacts** (feature store, labels, caches), cut at the same date.
  - **Its own folder (deployed 2026-12-22, 22:26 ET; `agent/merge.py`):** the agent works in `experiments/agent/` (registry, runs, the launcher's log), and neither the main `experiments/` nor `logs/` is mounted. The retrainer joins the registries when it starts and every hour at minute 50: new trials, runs and spend go into the main one; back go all trials (one that ends after the cutoff counts, but its name and result are blank), the runs up to the cutoff, and the main tests with their verdicts. Main tests, promotions or holdout looks written by the agent are refused and reported. Every row is checked first (`agent/untrusted.py`): an unusable trial still counts, without its result; other unusable rows stay out; both are reported. The launcher doesn't start a run if the last merge is more than 24 hours old.
  - *Limits:* a deleted agent registry is noticed, but not how many trials since the last merge are lost, and the launcher's alerts reach Discord but not the daily review. By design, the most recent 6 months and all forward data are available only outside the agent's container: to the `retrainer`, the `runner` and the `wf evaluate` command. The agent can't read trained model files from after the cutoff.
  - *The snapshot (`agent/snapshot.py`; deployed; first full run on 2026-12-22 checked, nothing after the cutoff found):* which rows and files exist follows from what was known by the cutoff too. Only funds and members of the top 100 or a broad band by then are kept, later renames go back to the ticker of their day, and the asset lists are left out.
  - *Still open after that:* a company whose ticker another one took over later can be missing, band membership was decided with listings seen later, and files in the agent's clone of the repo (some configs, `docs/earnings_coverage.md`, the journals, git history) tell of later events.
- **The reserve (owner, 2026-12-22; `data/reserve.py`):** half of the mid and small caps is set aside, so that an idea found on one half can be proven on companies that nobody explores from now on.
  - *Rule:* a company is reserved if SHA-256 of `walkforward reserve 2026-12-22|<smallest CIK>` is in the lower half. Tickers and CIKs of one company (renames, share classes, reused tickers) count together; without a CIK its first ticker is hashed. Its months in the bands `mid` and `small` (ranks 101 to 1,500) are closed to exploration in all years. The large band, the top 100 and funds stay open, except as described below (about 2% of large-band and top-100 rows are closed, for companies that return after more than 24 months).
  - *Never redrawn:* the halves are stored in `data/reserve/assignment.parquet`. A person writes it once (`python -m walkforward.data.reserve freeze`) and adds new companies after a rebuilt universe (`extend`); no service writes it. New tickers and numbers of a known company inherit its half. The hash of the first draw is in `configs/system.yaml`, and a changed table is refused.
  - *When a reserved company becomes large,* it opens on the first day of that month, without warm-up: earlier bars would be returns of closed months and would show who becomes large later. It stays open until 24 months after its last large month and is then closed for good, because the prices around a gap would give the return over it. What is missing therefore follows from past lists only. Its `mid` and `small` rows are left out even while it is open; those months belong to neither half.
  - *The agent's snapshot* leaves out the closed days in every table: band rows, bars, corporate actions, endings, filings, insider purchases (all issuers) and feature rows.
    - In the list of S&P 500 changes a company is named only while it is open, ticker tables show no dates from closed days, and spin-off rows don't name the new company.
    - An insider purchase is also left out when its ticker belongs to a company that is closed on the event or the knowledge date, because a company can file under a second number; such rows with a blank or misspelled ticker remain. It also removes what earlier snapshots left.
    - The first run also deletes every feature store the agent built or began before it, judged by the store's oldest file. Later runs delete unfinished stores and loose files in `features/` that are older than the last snapshot; newer ones may still be in use, so they stay and are counted, and links are never followed.
    - `reserve_left_out` says whether a folder's last complete snapshot left out the configured reserve. Without the reserve table it stops and changes nothing. Until the table is stored and one snapshot has run, the agent's folder still holds both halves; the launcher then refuses to start a session in the agent's clone.
  - *On the host* nothing is locked: study scripts use `OpenHalf`, and `wf backtest` on a band still sees both halves.
  - *Promised before the rule:* the second sample of insider purchases (`2026-12-22-insider-same-day`; closed without a run on 2026-12-23, the sample stays unmeasured) and the filing gaps (`2026-12-22-filing-gaps`; closed on their costs on 2026-12-23, not run) keep their full declared samples. The check on the 3,100 insider events already seen (`2026-12-22-insider-real-costs`) also uses both halves; it was written before the rule and can't earn a pass.
  - *Limits:* earlier studies saw both halves for their own kinds of rule (reversal, momentum, breakouts, earnings drift, insider purchases, buybacks, sharp moves, lagging small caps), and reports show full-sample results. Both halves share the same years, so nothing market-wide is protected (calendar, timing, volatility, sectors, funds, options). Also:
    - Files in the agent's clone name reserved companies: `configs/universe/us_broad_filed_endings.csv` (124 of its 250 dead companies) and `configs/daily_close_fixes.csv` (392 of its 779 prices). Not so `configs/added_actions.yaml`: rows of reserved companies are in `data/reserve/added_actions.yaml`, which is not in git and not in the agent's container. The same holds for `dividend_corrections.yaml`. `python -m walkforward.data.reserve check` refuses a public row of a reserved company. The same holds for what holders lost at a ticker's end (built 2026-12-23): `known_losses` in `configs/universe/us_broad.yaml` names only companies open on that session, the others are in `data/reserve/known_losses.yaml`, and the check looks at both files. `agent/merge.py` leaves the added rows out of the runs it shows the agent. The repo is public: older versions and some journal files still name some of these breaks, so the separation isn't airtight. The agent's own older notes and results come from both halves.
    - Ranks and market breadth in the feature stores were computed with rows that are closed now.
    - Anyone can work out the halves: the rule and the company numbers are public.
    - `large.parquet` and `universe.parquet` show the close and volume of the decision day, the last session before an opening, and `large.parquet` the first day a company traded.
    - A purchase in an open company still names its buyer, which can be a reserved company, and a filing just after an opening can report an event from just before it.
    - A business that got a new number and ticker in a merger can sit in both halves (PARA is open, PSKY reserved), and two companies that used the same ticker share a half.
- **Holdout evaluator:** deterministic code (`research/evaluator.py`, `wf evaluate --candidate <run>`; a command, not a service). Input: a recorded research run (its stored config fixes strategy, parameters and costs). It runs once over the holdout at 1x and 2x costs. Output: pass/fail plus a few summary metrics (Sharpe, return, drawdown, trades, SPY). Pass: Sharpe ≥ `evaluator.min_sharpe`, ≥ `min_research_sharpe_fraction` of its research Sharpe, positive at 2x costs, ≥ `min_trades`. *Built 2026-12-26, running from version b142bb8 on:* it reads the data as `wf backtest` does for the run's symbols (band, corrected corporate actions, finished tickers). First it loads the run's own time again; if its `data_hash` isn't the stored one, it refuses before any price of the holdout is loaded and uses no look, and the run must be repeated in research. Stocks that joined the universe after the run don't count as a difference: the run records the newest month of the membership file (`members_to`). The holdout itself is read with today's list, so they can be traded there from the month they join. If an earlier month of the file has changed, the run is refused. A model's predictions aren't part of that hash. Budget: one evaluation per idea, max 4 per month globally (configurable). Refused are the same key (strategy, parameters, symbols, timeframe, feed, costs, portfolio limits) and, *built 2026-12-26, running from version b142bb8 on,* any strategy of a family that has had a look, whatever changed: costs, limits, feed, spelling, parameters. A family is a strategy, also behind a regime gate, with every registered strategy whose code it is built on. It is read from the stored run of each earlier look and stored with each new one, so that a later rewrite doesn't lose it. A run with `--include-holdout` (`wf backtest`, `wf run`) counts as a look, but is never refused itself; a look that can't be read, or whose strategy is no longer registered (perhaps renamed), counts against every candidate. A result is shown only once its entry is written, and not if another look was entered meanwhile, so two calls at once give one look. Only a line signed by the owner in `configs/holdout_second_looks.yaml` (empty) allows another look: for one run, once, naming every look that counts against it. It lifts only the refusal by family, never the one for the same key, for a run that had its look, or for the month's budget. Only the owner signs, never an agent, also not in away mode. The code can't check that: it only asks for a text under `signed`, so the protected path and the review of the change must. The code does check that the file is committed and unchanged since, on whatever branch is checked out, and the look stores the line with that commit. The containers have no git, so no line counts there; such a look needs `uv run wf evaluate` in the repository. Outside a container `wf evaluate` is refused before the registry is opened while a service's heartbeat is younger than 15 minutes, because Windows and the containers don't see each other's locks; the check doesn't see the dashboard or a single `docker compose run`, so all services must be stopped. The refusal shows run, date and strategy of those looks, never a result. **Looks at other families stop the command too:** it lists them before any price is loaded and uses no look; it goes on only if `--not-the-same-idea` names exactly the listed runs by their full IDs, once for each, so a look entered since the person read the list is never accepted unread. The look stores these IDs. The option lifts no refusal. *What code can't see, so a person must refuse it:* the same rule copied or registered under a new name; a strategy taken off its base class before its first look (today's ten relatives are pinned, new ones aren't); prices of the holdout read outside these commands, for example by a script; two strategies that share only a base without a name of its own (`CloseBook` under `range_breakout` and `short_term_momentum`; the list says so, but it is no refusal). And a look exists only in this registry: an older restored copy, or another folder with its own, forgets it. On 2026-12-26 the registry held no look at all. *Decided on 2026-12-26 in away mode; no person has reviewed it.* Every query is logged in `holdout_queries`.
- **Protected paths** the agent may not change: `walkforward/engine/`, `walkforward/research/metrics.py`, `deflated_sharpe.py`, the evaluator, how experiments are judged and counted (`robustness.py`, `placebo.py`, `holding.py`, `registry.py`, `splits.py` with the research cutoff, `runner.py`, `cli.py`, which checks who registers a main test, and the report generator), what trading costs and the defaults and checks of every config (`walkforward/costs/`, `configs/costs/`, `data/costs/`, `walkforward/config.py`), how long a research run may hold (`configs/long_holds.yaml`), which run may look at the holdout again (`configs/holdout_second_looks.yaml`), which stocks a broad run sees and what a holder loses when one disappears (`configs/universe/`, `walkforward/data/endings.py`), which companies are reserved (`walkforward/data/reserve.py`), which of the vendor's dividends count (`walkforward/data/corporate_actions.py`, `configs/dividend_corrections.yaml`), the backups (`walkforward/backup/`), the model shadows' forward record and how its ranking is computed (`walkforward/models/forward.py`, `train.py`), `walkforward/live/` (risk checks, order management, broker adapters, mode guards), the promotion gates, their tests, `.env`, `.env.live`, `live_approval.yaml`, all live configs and limits, `configs/system.yaml`, CI, build and dependency config, `walkforward/agent/` and `walkforward/tooling/` (its launcher and these checks), and everything under `agent/` (its own instructions, settings and budget). The list is `walkforward/tooling/protected_paths.py`. Enforced three ways: mounted **read-only** in the agent container (as built only `agent/` is; the rest of its clone is writable, and the CI check below is there to stop changes to protected files); deny rules in `agent/settings.json`; and a CI check that fails any agent PR touching protected source paths (only a human can merge those). The monthly budget in 9.5 is read from a file the agent can't write.
- **The protected-path check on GitHub** (`.github/workflows/protected-paths.yml`) covers every PR from an `agent/` branch, and every PR that another account than the owner's opened or last changed. The owner's other PRs may touch protected paths. The list and the script come from the base branch, not from the PR. Its limits: the workflow file itself comes from the PR, and the check knows who caused the latest event, not who wrote each commit. So a green check doesn't replace a look at the commits and the diff, above all under `.github/`.
- **Trial budget:** max experiments per session (e.g. 50), all logged to the registry, so the deflated Sharpe reflects the agent's search. *The logging is built; the limit (`agent.max_trials_per_session`) isn't enforced yet.*
- **Network:** the agent container can reach only Anthropic, GitHub and Discord (the launcher's alerts), through a proxy.
- **GitHub access:** the agent has its own GitHub account, a Write collaborator on this repo, with a classic token (scope `repo`). It can push branches and open PRs but **not** merge its own or change settings: `main` has branch protection with one required approval, required CI checks, no force-pushes, no direct pushes. The agent works in its own clone inside its container.
- **Autonomy level** in config: `propose` (opens PRs, a human merges), `auto_shadow` (auto-merges to shadow challengers; promotion to champion still automatic via gates), or `off`. Default: `auto_shadow`. The repo config starts at `propose` for the first ~4 supervised weeks (§17 milestone 7), then switches.
- **Already seen outside the evaluator:** public figures that reach past the research cutoff, noted so that nobody takes a later final test for fully unseen. *The S&P 500's strongest stocks as a fund* (idea O4, [own ideas](own_ideas_short_trades.md#cheap-trades-near-the-close-2026-12-26)): on 2026-12-26 an agent saw one figure for the latest year and one for the latest five years. They weren't used, and they aren't written down here. The ten-year averages used to refuse the idea also run past the cutoff, and so do those of the [index fact sheet](known_approaches.md#holding-for-months-how-it-would-be-tested-and-what-can-be-shown) read on 2026-12-24. If it or a relative ever asks for its look, the person who decides must count this against it. *One seller's stock lists* (growing profits with price momentum, and others, [long holds](own_ideas_long_holds.md#four-of-them-by-reading-and-arithmetic-2026-12-30)): on 2026-12-30 an agent saw figures for 2026 on the seller's pages. They weren't used, and they aren't written down here; the same applies to a look for these. *The US market in July 2026* ([ten mechanisms](own_ideas_long_holds.md#ten-mechanisms-for-holds-of-one-week-to-six-months-2026-12-31)): on 2026-12-31 the market row for that month was displayed from a public factor file that runs past the cutoff of 2026-06-30. Only 2010 to 2019 was used, no verdict rests on the row, and it isn't written down here. *One fund's dividend, and a fund's price* ([trades that are due anyway](own_ideas_long_holds.md#small-effects-on-trades-that-are-due-anyway-2026-12-31)): on 2026-12-31 a search result showed the amount of a dividend from after the cutoff, and in the check of [several effects in one account](own_ideas_long_holds.md#can-several-small-gains-together-beat-spy) a file header showed a fund's price from after it. Neither was used, and neither is written down here. *A foreign market's index and corn funds* ([effects above a limit](own_ideas_forced_traders.md#effects-that-start-only-above-a-limit-2026-12-31)): on 2026-12-31 search extracts showed index levels and moves from after the cutoff, in the search on margin accounts in Taiwan and Korea, and fund values from late 2026, in the search on corn funds. They weren't used, and they aren't written down here. *Money flowing into and out of leveraged funds* ([recent rules and products](own_ideas_small_accounts_new_data.md#effects-of-recent-market-rules-and-products-2027-01-01)): on 2027-01-01 an article with flow figures up to July 2026 was seen as an extract or summary. It serves only as an argument against an idea that is refused for another reason, no return was seen, and no figure is written down here. *The S&P 500's strongest stocks as a fund, again* ([look again](search_map.md#look-again-when)): on 2027-01-01 a public page with yearly figures for such a fund and for SPY, 2026 included, was read. The figures were first used as the reason why a condition isn't met; that reason is withdrawn, the condition counts as not decided, and the figures aren't written down here. A later look for this idea or a relative must count this against it too.

### 9.5 Cost control
Values in `configs/system.yaml`, all adjustable (the first design had 1 run a week, 60 turns, $3 a run and $15 a month):

| Control | Value |
|---|---|
| Scheduled LLM runs | 2 per week |
| Model | `opus` for research (`sonnet` if usage runs high); `haiku` for event-triggered triage runs |
| Max turns per run | 100 (triage: 15) |
| Max cost per run (`--max-budget-usd`) | $8 (triage: $0.50) |
| **Hard monthly budget** | **$150** (notional on the subscription) |
| Event-triggered runs | max 2 per month, only if budget remains |

- **Budget gate:** before any LLM run, `wf agent run` sums this month's logged costs. If the next run's cap would exceed the monthly budget, it doesn't start; it sends an alert instead.
- With subscription auth, the dollar figures are estimates, but the same caps still limit how much usage the agent takes from the subscription.
- Keep `CLAUDE.md` and `AGENT.md` short; they're read on every run.
- If an agent run produces nothing useful 3 weeks in a row, alert and suggest reducing to every 2 weeks. *Not built yet; `agent.unproductive_weeks_before_alert` isn't read.*
- Track **cost per promoted challenger** on the dashboard: the honest measure of whether the agent is worth it.

---

## 10. Reproducibility and experiment tracking

- **Config files:** every strategy/model is defined by a YAML file in `configs/`, validated with pydantic. No magic numbers in code.
- **Run IDs:** every run records the git commit, config hash, data snapshot hash, feature set hash and random seed. Any result can be re-created exactly with `wf reproduce <run_id>`, as long as the engine's rules haven't been corrected since. Known exception: the 12 runs with a fraction of a share left by a split (`docs/progress.md`, 2026-12-24) now give another result. If a result differs, the command names the recorded commit and the one it was repeated with (`unknown` where git is missing, as in the services' containers), and `cash_in_lieu` if the fills first differ there (built 2026-12-25, in the containers from version d64d2cb on).
- **Experiment registry:** SQLite (`experiments/registry.db`) with runs, trials, holdout queries, model versions, promotions. `runs.csv` exports for convenience.
  - A *trial* is any backtest someone could select from: the main run, each sweep point and each walk-forward window. Diagnostic reruns (2x costs, delay) and benchmark runs are logged but not counted; reproductions log nothing. The counted total and the variance of the trials' daily Sharpe ratios feed the deflated Sharpe.
  - `studies` and `study_results` hold each study's registered main test and its one verdict (§7.2).
  - The stored config is the *resolved* one (run config plus every `system.yaml` value it depends on), so `wf reproduce` doesn't depend on later config edits. Its hash leaves out output folders. The data snapshot hash covers exactly what the run loaded (bars, actions, benchmark, universe). Each run also stores artifacts under `experiments/runs/<run_id>/` (resolved config, daily equity, fills, trades) and a fingerprint of its fills and equity curve; `wf reproduce` re-runs and compares fingerprints, and says whether the code or data changed.
  - Research runs end at the research cutoff (§9.4) by default; `--include-holdout` (human only) flags the run and keeps it off the leaderboard.
- **Data snapshots:** a content hash of the cached data per run, built from per-partition hashes stored in a manifest (so large datasets aren't re-hashed every run); vendors sometimes revise history, and this catches it.
- **Research journal:** `docs/journal.md`, written by humans and the agent in a fixed format (date, author, hypothesis, what was tried, results, decision). Every study also has a row in the README under "Everything tested"; `walkforward.docs_check` compares the two. `docs/ideas_backlog.md` for untested ideas, with the pages it lists. Since 2026-12-22 a study's entry (hypothesis, rules, what falsifies it) and its script are committed before the study runs, so git can prove the order.

---

## 11. Monitoring and alerts

- Alerts to Discord or Telegram (webhook in `.env`), with email optional:
  - **Daily summary:** champion P&L, challengers' shadow P&L, trades, slippage vs model, anything unusual.
  - **Immediately:** errors, data gaps, kill-switch or loss-limit trips, promotions/demotions, an agent run that failed or exceeded its budget.
- **Dashboard** (`dashboard` service): the system's UI, specified in §11.1.

### 11.1 The UI: everything visible, clean and professional

One place to see everything the system knows, built so you can understand its state in seconds and trust what you read. It must look like a professional product, not a pile of default charts: clean, consistent, easy to navigate, easy to read.

**Design standard (applies to every page)**
- **One visual system:** one typeface, a restrained palette (neutral base, one accent, and fixed colors for gain/loss and for each series: the strategy, SPY, champion, challengers), consistent spacing and a consistent grid. Light and dark themes. Colors meet accessibility contrast standards and never carry meaning alone (gain/loss also shown by sign or arrow).
- **Readable numbers:** consistent formats everywhere (currency, % with fixed decimals, bps for costs, thousands separators, dates in one format with the time zone stated). Tables right-align numbers; key figures appear as clear headline numbers with their comparison (vs SPY, vs champion, vs expectation).
- **Honest charts:** every chart has a title, labelled axes with units, a legend only when needed, and a tooltip with exact values. Benchmarks (SPY, champion) are always one click away. No 3D, no decorative effects, no chart junk.
- **Navigation:** a persistent sidebar of sections, breadcrumbs on detail pages, global search (strategy, model, run ID, symbol), and a shareable URL for every view and filter, so any screen can be reopened exactly. Drill-down goes summary → detail → raw (e.g. leaderboard → run → trades → a trade's fills).
- **States:** clear loading, empty ("no paper trades yet") and error states; data freshness ("as of 15:42 ET") on every page; stale or failing data is flagged, never silently shown.
- **Fast:** pages load in under ~2 seconds from precomputed data; heavy work happens in the pipelines, not the UI.
- **Every number traces to its source:** each metric links to the run, fills or report it came from (§18 rule).
- **Exports:** CSV for tables and PNG/SVG for charts.

**Pages (together: everything you could need to see)**
1. **Overview:** system health (services, heartbeat, data feed, last reconciliation), today's and month-to-date P&L for the champion vs SPY, open positions, risk-limit usage, active alerts, kill-switch state, next scheduled jobs.
2. **Trading (paper, and live once approved):** positions, orders with their state-machine history, fills with decision vs fill price and slippage, reconciliation status, intraday flatten checks, risk-check vetoes.
3. **Leaderboard:** every strategy and model, failures included, with forward and backtest metrics side by side at 1x and 2x costs.
4. **Run and strategy detail:** the full §15 report interactively: equity vs SPY and champion, drawdown, monthly/daily P&L heatmap, P&L by horizon and time of day, trades, robustness checks (cost stress, deflated Sharpe with the trial count, bootstrap CIs, random-entry benchmark, delay test, sub-periods, parameter sensitivity).
5. **Champion and challengers:** forward P&L of each, promotion/demotion gate status with how far each challenger is from passing, history of promotions and demotions.
6. **Models:** registry versions, training windows, validation metrics, feature importance (clustered), feature and prediction drift, retraining history and sanity-check results (planned: the checks aren't built), parity-test results.
7. **Features:** families, ablation results, stability across folds, feed and availability lag per feature.
8. **Market state:** the `wf market` snapshot (§6.2) with history: trend, volatility, breadth, rates, credit, news activity.
9. **Data:** cache coverage per dataset and symbol, quality reports and their history, collector status, storage vs budget, the point-in-time universe browsable by date.
10. **Costs:** the cost model, slippage by spread, volatility, time of day and size, and the paper-vs-backtest shadow gap over time.
11. **Research agent:** runs, hypotheses, trials used, holdout queries, PRs and outcomes, spend vs monthly budget, cost per promoted challenger.
12. **Experiments:** the registry: runs, global trial count, reproducibility info (commit, config, data and feature hashes).
13. **Journal and ideas:** the research journal and ideas backlog, searchable.
14. **Live readiness:** `wf live readiness` gates with evidence, capital-ramp stage, live vs paper tracking (read-only).
15. **Tax:** the per-trade ledger and wash-sale flags (§12.5).

**Safety:** the UI is read-only by default. Any control it offers (halt, flatten) needs an explicit confirmation and is audit-logged. It can never enable live trading, approve a version for live, or change live limits (§12.1); those stay human actions on the host.

**Build:** the visual system and page skeleton come first, then pages are filled from the data each milestone already produces (pipelines write UI-friendly summaries, so the UI only reads). Streamlit is the default; if it can't meet this design standard, a dedicated web front end is considered at milestone 8 (ask before adding a substantial dependency). Tests: every page renders with fixture data, number formatting has unit tests, and each page gets a visual review against the design standard before the milestone closes.

---

## 12. Safety and the path to real money

The long-term goal is trading small amounts of real money. This section is built in stages: the mode guards (12.1), the core order management system (12.2) and git hygiene (12.7) from the start, because paper trading uses them; chaos tests, readiness gates, operations and the live stage (12.2 chaos tests, 12.3–12.6) in milestones 9–10.

### 12.1 Trading modes and the two-key rule
- Modes: `backtest` → `shadow` → `paper` → `live`. Same strategy, risk and order code in all of them; only the broker adapter differs.
- **Live is off by default and needs two independent keys**, both set by a human on the host:
  1. `LIVE_TRADING_ENABLED=true` in a separate `.env.live`, mounted **only** into a separate `runner-live` container.
  2. A `live_approval.yaml` naming the exact strategy version, model version, capital cap and expiry date, created by `wf live approve`, which requires typing a confirmation interactively (it can't be scripted).
  If either is missing, invalid or expired, the live runner refuses to start and alerts.
- Paper credentials and live credentials are different keys in different files. The paper runner raises if it ever sees a live endpoint, and vice versa.
- **The agent can't do any of this:** no live credentials, no access to `.env.live`, `live_approval.yaml`, live configs or live limits (protected paths, not mounted in its container). Champion promotion stays a **paper** concept; moving a champion to live is always a human decision.

### 12.2 Execution and reliability (the order management system)
Real money fails on plumbing more often than on strategy. Build this for paper trading, so it has months of testing before it handles real money.
- **Broker abstraction:** a `Broker` interface with `SimBroker`, `AlpacaPaperBroker` and `AlpacaLiveBroker` adapters, so switching or adding brokers later touches one module.
- **Order state machine:** new → submitted → accepted → partially filled → filled / cancelled / rejected / expired, persisted in SQLite. Every transition logged. *Built 2026-12-26, running from version b142bb8 on:* one order in trouble doesn't keep the runner from the others. A rejection after a partial fill is booked, a suspended order or one with an unknown status stays open in the sleeve's book, an answer that doesn't fit the book's state changes only the fills; each is alerted once. If Alpaca doesn't list such an order as open, that is no mismatch, except for a protective stop or an order without an end; an order for the day or for the opening is closed in the sleeve's book once its day is over.
- **Idempotent orders:** a deterministic `client_order_id` per decision, so a retry after a timeout can never double-submit.
  - An unresolved order (no answer, unknown at the broker) is sent again only on the New York day it was first sent, before that session's close, and not while the sleeve is stopped or halted: then it stays `submitted`, and reconciliation reports it and halts the sleeve.
  - *Built 2026-12-23, running from version 791ee63 on:* a daily sleeve's order for the day (not an exit of `flatten` or a stop) is sent again after the open only until the fill check (09:45), once a minute, and only through the split and risk checks (without an answer about splits a purchase waits for the next minute, a sale goes out with a critical alert). From then on it is looked for, never sent again, and cancelled if it turns up; it no longer halts the sleeve. A sale given up like this is a critical alert, a purchase a warning. `flatten` and the daily loss limit still close such a position the same day: the lost sale goes out again under its own id, which the broker takes only once (tried on a paper account on 2026-12-23: a used id was refused while the order was open and after it was cancelled; also refused for two filled orders (2026-12-23, paper)), and is then replaced at today's price. Exception: an exit made by `flatten` (by hand or by the loss limit) is sent again despite a halt, and by a repeated `flatten` despite the `STOP` file, but always only while it and the other open orders on its side do no more than close the broker's current position.
  - From an earlier day, a day order is closed in the sleeve's book with an alert; a good-till-cancelled one stays open and halts the sleeve.
- **Crash recovery:** on startup, load state, query the broker for open orders and positions, **reconcile**, and refuse to trade until they match. Mismatches alert and halt.
- **Reconciliation** at start of day, every N minutes, and end of day: positions, cash, open orders. *Built 2026-12-26, running from version b142bb8 on:* the broker's answers come one after the other, so a fill in between looks like a difference. If the first look finds one that would halt, everything is read a second time at once, without sending an order; only a difference in that look halts.
- **Orders waiting for the open at a halt** (built 2026-12-26, running from version b142bb8 on): a halt or a STOP file cancels a daily sleeve's unsent purchases for good. Its unsent sales are only held back: if the stop ends before 09:20 of the one morning they were decided for, they go out then, after every check. Later, or while the orders go out, they are cancelled with a critical alert, and the strategy or the holding limit decides anew. The loss limit doesn't wait: it sells every position itself.
- **Corrections by a person** (`wf paper correct`, `live/correct.py`; built 2026-12-23, running from version 791ee63 on): what changed a position without an order of ours (a split that Alpaca lists, a new symbol, a trade on the website, cash for a fraction) goes into a table of its own, and no fill is changed. Only on a halted sleeve without open orders, only if our shares then equal the broker's (with two events in one stock, after the last entry), and only with `--write`. After any halt the sleeve trades again only once the startup check has passed. The sleeve stays halted, and a second entry can undo the first.
- **What paper leaves out on an ex-date** (`live/ex_dates.py`; built 2026-12-24, running from version 791ee63 on): Alpaca's paper accounts book neither dividends nor splits. The evening job finds both from the fills and the stored actions. A dividend is one line in the summary; one paid after its ex-date is found only since the change in "Late corporate actions" (§3.4). For a split it stores the false loss or gain, `shares x (ratio - 1) x the ex-date's official open`, in `<sleeve>/splits.jsonl`, and alerts every evening until a person confirms the amount (`wf paper correct equity`, at most 1.5 times the computed one). Without that open it estimates from the broker's price that evening or our last trade. If Alpaca books the split later, the amount waits for a person again, who then confirms 0. The gates add it to the ex-date's return only; `equity.jsonl` stays the broker's. Until it is confirmed no challenger is judged (the look comes later, on the same fixed sessions), and the champion is demoted only if it fails both with the amount and without. If the evening's check fails, or a held stock's actions aren't stored, nobody is demoted or judged, for `paper.split_stop_sessions` sessions at most. Not covered: spin-offs, mergers, and a split that the stored actions don't have.
- **Stale-data guard:** don't trade if the latest bar is older than a threshold, or if the data feed disconnected. Reconnect with backoff.
- **Pre-trade risk checks** (independent module, can veto any order): max position size, max order size, max orders per minute, max gross exposure, **price collar** (reject limit prices more than X% from the last trade, to catch fat-finger and bad-data orders), no trading in halted or limit-up/limit-down symbols, buying power check.
  - *Built 2026-12-26, running from version 5b18c82 on:* buying power is Alpaca's figure, read anew before each order. By Alpaca's page on orders the open purchases it accepted are already taken off, so only purchases without an answer yet are added to the new one. Before, all of the project's open purchases were added and so counted twice.
  - **This loosens a check, in favour of the project's own paper orders;** no limit's value changes, and no person has reviewed it. Another page of Alpaca's says that with multiplier 1 (under $2,000) the figure is simply the cash. Then, or if the figure is late, this check no longer adds up a basket, and only the gross limit does. It counts every open purchase, but at the last price, not at the higher limit price. The figure is stored with each order sent (event `sending`).
- **Order types:** prefer marketable limit orders over market orders for live (caps slippage); time-in-force set explicitly.
- **Fractional shares** (`live/fractions.py`, built 2026-12-23, running from version 791ee63 on; no paper sleeve uses them, `fractional_shares` stays off): share numbers go out with up to 9 decimals, rounded down. A fraction worth under $1 is not sent, since Alpaca's minimum is $1. A leftover (a fraction worth under $1 now and at the last close, in a sleeve with whole shares too) is reported once, is no position for the strategy, the holding limit or the end-of-day checks, and still counts in the reconciliation. A sleeve with fractions and an order type other than `marketable_limit` is refused at the start: Alpaca takes only day orders for them.
- **Blocked account** (built 2026-12-23, running from version 791ee63 on): if Alpaca reports `trading_blocked` or `account_blocked`, no order that adds exposure goes out, with one critical alert; exits are still tried.
- **End-of-day checks:** verify intraday strategies are actually flat; if not, retry and alert.
- **Clock sync:** host time via NTP; the runner checks drift against the broker's clock at each sleeve's start check (start, restart, the first job after a resume or a failed start, and when the sleeve gets another champion) and halts if it's large (`max_clock_drift_seconds`, 5 s). A running sleeve is not checked again and not halted by the clock. Built 2026-12-24, running from version c2de7bd on: beyond `warn_clock_drift_seconds` (3 s, must be below the halt limit) it only warns, at these checks and every day at `clock_check_times` (07:30 and 19:00 ET), at most once a day for the start checks and for each of these times.
- **Chaos tests:** simulated API timeouts, rejected orders, partial fills, disconnects mid-order, process killed mid-order, duplicate fills. The system must end in a consistent, reconciled state every time.

### 12.3 Go-live gates (all required, checked by `wf live readiness`)
- **≥ 3 months of continuous paper trading** of the exact strategy and model version going live, with **no unreconciled incidents in the last 30 days**.
- Forward paper Sharpe > 0 after costs at 1.5× the cost model in use, and within the range its backtest predicted.
- Paper-vs-backtest tracking: the shadow comparison gap (§8.2) is stable and understood.
- All chaos tests pass; the runbook (12.6) exists and the kill switch has been tested.
- A written go-live note in the journal: what's going live, why, expected behavior, and the conditions for stopping.
- **Dress rehearsal at live size:** the exact candidate has run ≥ 4 weeks on a paper account reset to the stage-1 capital (about $1,000; the plan reaches up to $10,000 in the steps of 12.4), with the live account's type (cash or margin), fractional shares on, and the order types it will use live (fractional shares don't work with opening-auction orders, so a daily strategy may need a different entry order). A strategy that needs auction or IOC orders also needs Alpaca's confirmation that this live account may send them: paper accepts them either way (§8.2). Research and challengers stay on $100k paper accounts: costs in basis points don't depend on size at this scale, and $1,000 results would be dominated by share rounding rather than edge.
The readiness report is advisory; `wf live approve` (12.1) is the human decision.

### 12.4 Capital ramp and live limits
- **Stage 1:** a small fixed amount you can afford to lose entirely (e.g. $500–$2,000). Fractional shares on, so position sizes stay sensible.
- **Scale up only after each stage** has run ≥ 2 months with live results within expectations and no incidents; each step at most doubles capital, and each needs a new `wf live approve`.
- **Retraining while live:** the approval pins a strategy version and model *configuration*. Freshly retrained weights may be used live only if the approval allows it (`allow_retrained_weights: true`) and the new weights pass the retrainer's sanity checks and a parity test; otherwise the live runner keeps the approved weights. *The sanity checks aren't built yet; until they are, the approved weights stay.* Every weight change is audit-logged and alerted.
- **Hard live limits** (in `.env.live`/live config, never changeable by the agent): max capital, max position, max daily loss (flatten and halt for the day), max weekly drawdown (halt until a human restarts), max orders per day.
- **Automatic de-risking:** if live results fall below the 5th percentile of paper expectations, cut size in half; if the drawdown limit is hit, stop and require a human restart.
- **Live vs paper tracking:** run the paper account in parallel with the same strategy and compare daily. Persistent divergence means the cost model or execution is wrong; it alerts.

### 12.5 Account type, rules and taxes (verify all of this again before going live)
Not legal or tax advice; check current rules with the broker and a tax professional before using real money.
- **Day-trading rule change:** FINRA replaced the pattern day trader rule (4+ day trades in 5 days, $25,000 minimum) with a new intraday margin standard, effective June 4, 2026. Brokers phase it in on their own schedules, so confirm the broker's current policy.
- **Margin vs cash account:** with a margin account, use a **1× multiplier (no leverage)**, enforced by the project's own risk checks. A cash account has no day-trading limits but must avoid **good faith violations** (selling something bought with unsettled funds, US stocks settle T+1), so the risk module must track settled cash if a cash account is used. Make account type a config setting with the matching checks.
- **Taxes:** frequent short-term trading creates many short-term gains, taxed as ordinary income in the US, and **wash sales** (re-buying within 30 days of a loss) are likely and defer losses. Build `wf tax export`: a per-trade ledger (dates, quantities, cost basis, proceeds, wash-sale flags) that can be checked against the broker's 1099-B. What tax, interest and fees amount to at small size: [`live_readiness.md`](live_readiness.md#what-is-certain-interest-fees-and-tax-2026-12-26).
- **Live data quality:** the free real-time feed is a single exchange (IEX). Before scaling past the first stage, evaluate whether a paid full-market feed improves execution enough to justify its cost.

### 12.6 Operations and security
- **Hosting:** live runs on an always-on host (small cloud VM), not a laptop. Automatic restarts, disk space and memory monitoring, uptime heartbeat checked by an external ping service.
- **Runbook** ([`docs/runbook.md`](runbook.md); backups, restore and critical alerts written, live trading not yet): what to do on a data outage, a broker outage, a reconciliation mismatch, a runaway loss, and how to flatten everything manually from the broker's website/app.
- **Remote kill switch** (not built yet): a Telegram/Discord bot command (`/halt`, `/flatten`, `/status`), restricted to your user ID, so you can stop everything from your phone.
- **Secrets:** API keys with the minimum permissions available; 2FA on broker, GitHub and Anthropic accounts; keys rotated periodically; live keys only ever on the live host.
- **Backups** (`walkforward/backup/`; built, off until `BACKUP_DIR` and `BACKUP_PASSWORD` are in `.env`): one encrypted file a day in a folder that a cloud program syncs, with a restore tested on made-up data; the first real one is step 5 of the [runbook](runbook.md).
  - *When:* the retrainer, 18:15 ET on weekdays and Sunday; it sees every database, and SQLite's locks work between containers. It runs in its own process and is stopped after 90 minutes, so a hanging cloud folder can't block the retrainer's other jobs. A failure alerts. The runner checks at 20:30 that the newest good backup is at most 26 hours old (Saturday, without a backup, doesn't count).
  - *What:* the file lists are in `configs/system.yaml` (`backup`). Daily: registries, order databases, manifest, the rest of `data/live`, logs, agent files, news, earnings, reference, universe, reserve, the list of late corporate actions. Sunday (or after a missed one) also run artifacts, the broad earnings store, insider data, the models in use and the two of the reading in 2028. The journal is in git. `data/collected`, `reports` and market prices are left out. Secrets never go in.
  - *Databases* are copied with SQLite's backup function and pass its integrity check. If a table that only grows (trials, orders, fills and others) holds fewer rows than in the last backup, there is no new backup until a person accepts it. The last counts are in `data/backup/state.json`; if that file is lost, they come from the newest archive that can be read, and if there is none, the backup stops.
  - *The file:* tar, gzip, AES-256-GCM in 1 MiB chunks, key from the password with scrypt and a new salt each time; SHA-256 of each file in a manifest inside. It gets its name only after it was read back completely. Kept: 7 days, 4 weeks, 12 months; nothing is deleted while a problem is open, such as a date in the future.
  - *Restore* (`wf backup restore`) checks everything first, writes only into an empty folder outside the project, adds a `STOP` file and lists the orders that were open.
  - *Lost files* (`data/lost_files.py`; merged 2026-12-25, running from version 5b18c82 on): the manifest is in the backup, prices and corporate actions aren't.
    - If the manifest lists stored files of a dataset and none are there, still after 5 more looks 2 seconds apart (`data.lost_files_looks`, `lost_files_look_seconds`), opening the data raises.
    - The runner and the collector open all the same and alert (critical); each use of that dataset raises until every file that the manifest lists for it is back (checked once, when it is lifted) or it is forgotten.
    - If a dataset's files go while a program runs, the next download of bars or corporate actions raises before its first request, and the dataset is blocked in the same way: new files would hide the loss. For corporate actions each read does the same. The research snapshot stays as it is.
    - The program never deletes from the manifest by itself: `wf data forget-lost --write` does, after a checked copy of it, in one transaction that looks at the folders again. A dataset lost in part isn't noticed at a start or a download, and bars lost while a program runs aren't noticed by reads that need no download.
- **Audit log:** append-only record of every live decision, order, fill, config change and approval.

### 12.7 Git hygiene: nothing Claude-related or secret gets committed
Create `.gitignore` in milestone 0 with at least:
```gitignore
# Claude / agent files: never committed
/CLAUDE.md
CLAUDE.local.md
.claude/
.mcp.json
/agent/
**/*claude*
**/*Claude*

# Secrets
.env
.env.*
!.env.example
live_approval.yaml
*.pem
*.key

# Data and outputs (anchored to the root so the walkforward/data/,
# walkforward/models/ and walkforward/reports/ source packages stay tracked)
/data/
/experiments/
/models/
/reports/
/logs/

# Python / tooling
__pycache__/
*.pyc
.venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/
.coverage
htmlcov/
```
- `/agent/` is anchored to the repo root, so the `walkforward/agent/` Python package and `tests/agent/` (code that launches and guards the agent) are normal source and **are** committed. Name source files so the `*claude*` patterns don't catch them (e.g. `agent/runner.py`, not `claude_runner.py`). The optional PR-review workflow must also avoid "claude" in its filename (e.g. `ai-review.yml`), or it will be ignored.
- **Enforced, not just configured:** a pre-commit hook and a CI step run `git ls-files` and fail if any tracked path matches the Claude patterns or `.env`. A unit test covers the check itself.
- Because these files aren't in git, document in the README how to recreate them locally, and keep a private backup (they hold the agent's instructions and settings).
- Agent run transcripts and cost logs live in `agent/runs/` (ignored) and the registry DB (ignored).

---

## 13. Tests: unit tests for everything

### Coverage rule
- **Every module has a matching test file** (`walkforward/engine/broker.py` → `tests/engine/test_broker.py`). Every public function and method is tested for normal behavior, edge cases (empty data, a single bar, NaNs, zero volume, halts, holidays, half-days) and error paths.
- Tests are written in the same change as the code, by humans and the agent alike. A change without tests fails CI.
- **Coverage ≥ 90%** lines and branches (`pytest-cov --cov-fail-under=90`); close to 100% for engine, costs, portfolio, metrics, evaluator, risk and promotion gates.
- **No network in unit tests.** Alpaca, Anthropic and webhooks are mocked with fixtures. Network tests live in `tests/integration/`, marked and skipped by default.
- Small hand-built synthetic series as fixtures, so expected results can be computed by hand.
- **Property-based tests** (`hypothesis`): cash + positions = equity at every bar; limits never exceeded; costs never negative; no position older than the holding limit (5 days by default); intraday positions flat 5 minutes before each session's close, half-days included.

### Required specific tests
- **Lookahead:** reading future data raises; a strategy that "knows" tomorrow's return can't profit because fills are next-bar; **every feature** gives identical past values when recomputed on truncated data.
- **Availability:** for every non-bar source (macro, short interest, news, filings), a feature computed at time `t` never uses a value whose `available_at` is after `t`; revised macro series use first-release vintages.
- **Feature parity:** a feature computed by the live pipeline from streamed/polled bars equals the historical pipeline's value for the same timestamp and feed (fixture-based). The nightly check on real bars counts every difference and alerts only on those that matter (§3.5).
- **Live data limits:** the runner never subscribes to more websocket symbols than the configured cap; the rest are polled.
- **Labels:** triple-barrier and forward-return labels on hand-computed examples; purged CV leaves no overlap between train and test labels.
- **Accounting:** hand-computed trades match exactly.
- **Costs:** doubling costs strictly lowers P&L for any strategy that trades.
- **Metrics:** Sharpe, drawdown, CAGR, deflated Sharpe against known values.
- **Promotion gates:** synthetic champion/challenger P&L series produce the expected promote/hold/demote decisions.
- **Evaluator:** enforces its query budget; refuses a second evaluation of the same candidate.
- **Agent guardrails:** the CI protected-path check fails an agent PR touching a protected file (limits: §9.4); the agent container can't write to protected paths (integration test).
- **Mode guards:** the paper runner raises on a live endpoint or live keys; the live runner refuses to start without both keys (12.1), with an expired approval, or with a version mismatch against the approval.
- **Order management:** every order state transition; idempotent `client_order_id` (retries never double-submit); crash recovery reconciles before trading; stale-data guard blocks trading; price collar rejects bad prices; risk module vetoes over-limit orders.
- **Chaos tests** (12.2): timeouts, rejections, partial fills, disconnects and process kills mid-order all end in a reconciled state.
- **Live limits:** daily loss and drawdown limits flatten and halt; de-risking halves size at the right threshold; settled-cash tracking prevents good faith violations in cash-account mode.
- **Tax export:** ledger and wash-sale flags on hand-built trade sequences.
- **Live runner:** with a mocked broker, correct orders for given targets; kill switch, loss limit and reconciliation work.
- **Determinism:** same inputs and seed give identical results.

### Tooling and CI
- **Stack:** Python 3.12 (CI also runs 3.11), `uv`, pandas, numpy, pyarrow, scikit-learn, lightgbm, shap, alpaca-py, pandas_market_calendars, pydantic, typer (CLI), APScheduler, plotly, streamlit, python-dotenv, httpx, cryptography (backup); dev: pytest, pytest-cov, pytest-xdist, hypothesis, ruff, mypy, pandas-stubs, pre-commit. Ask before adding anything else substantial.
- `mypy --strict` on the project's code, with `pandas-stubs`; per-module overrides only for untyped third-party libraries, each with a comment saying why.
- Seed everything (numpy, LightGBM with deterministic settings) for reproducible tests.
- GitHub Actions on every push/PR: `ruff`, `mypy --strict`, `pytest` with the coverage threshold, protected-path check, Docker build and the whole suite in the image. Python 3.11 and 3.12. Tests run on four workers (`pytest -n 4 --dist worksteal`); what they share and what is switched off in them: [manual](manual.md#development). Actions that aren't GitHub's own are pinned to a commit.
- `pre-commit` hooks for ruff and mypy.
- README: badges (CI, coverage), architecture diagram, how lookahead and overfitting are prevented, how the agent loop works, sample reports, honest leaderboard (failures included), how to run, and "what I learned".
- MIT license.

---

## 14. Docker

Everything runs in containers; only Docker is needed on the host.

### Image
- One multi-stage `Dockerfile`: dependencies from a **lockfile** (`uv.lock`), slim `python:3.12-slim` runtime pinned by digest, **non-root user**, `TZ=America/New_York`.
- **No secrets in images.** `.env` at runtime via `env_file`. `.dockerignore` excludes `.env`, `data/`, `experiments/`, `reports/`, logs, `.git`.
- Targets: `dev` (test and lint tools), `prod` (runtime only), `agent` (prod + Node + Claude Code CLI + git + gh).

### `docker-compose.yml` services
| Service | Purpose | Data it can see |
|---|---|---|
| `cli` | One-off commands (`docker compose run --rm cli ...`) | all |
| `test` | ruff, mypy, pytest + coverage (CI runs only pytest in the image; the rest runs outside it) | fixtures only |
| `collector` | Every evening the day's IEX minute bars and a market snapshot; records live bars/quotes only if switched on (§3.2) | writes raw data |
| `runner` | Champion paper trading + challenger shadows. `restart: unless-stopped` (restarts after a crash), healthcheck (shows a hang, does not restart) | all |
| `runner-live` | Live trading (§12). **Not started by default**; the only service that mounts `.env.live`. Separate compose profile (`--profile live`) | all |
| `retrainer` | Scheduled deterministic retraining, nightly refresh, the daily backup (§12.6). Healthcheck as for the runner (built 2026-12-23) | all, and the backup folder |
| `agent` | Scheduled Claude Code research sessions | **research data only**; protected paths read-only |
| `dashboard` | The UI (§11.1), Streamlit by default, on `localhost:8501` | read-only |

- Volumes on the host so data survives rebuilds: `data/`, `experiments/`, `models/`, `reports/`, `logs/`.
- `Makefile` shortcuts: `make build test lint fetch collect-up runner-up agent-run agent-up dashboard logs down`.

### Running 24/7 (optional)
The collector, runner and agent only work while the host is on. Document deploying the `prod`/`agent` images to a small cloud VM in `docs/deploy.md`.

---

## 15. CLI and reports

Installed as a `wf` console script (`[project.scripts] wf = "walkforward.cli:main"`). Windows and the containers don't share SQLite locks: while the services run,
everything that downloads or opens an order database runs in a container, `docker compose run --rm cli <command>`:
```
wf fetch --universe core --timeframe 1Min --start 2018-01-01
wf data status                           # what's cached: symbols, ranges, files, size
wf data forget-lost [--write]            # drops datasets without a single file from the manifest (§12.6)
wf data quality --universe core --timeframe 1Min   # quality report over the cache (no network)
wf data recheck-actions --start DATE [--write]     # ask again for corporate actions on days already fetched
wf universe build                        # point-in-time monthly stock universe
wf universe show --date 2024-03-01       # members (and tradable members) on a date
wf universe broad sweep|listings|fetch|build|endings|report   # mid and small caps, dead tickers included (docs/broad_universe.md)
wf news fetch|status                     # point-in-time news cache
wf earnings fetch|status                 # SEC 8-K Item 2.02 filings of the universe
wf earnings broad map|fetch|status       # the same for mid and small caps, delisted included (docs/earnings_coverage.md)
wf collect                               # live data collector
wf events scan|show                      # the opening scan: gaps, opening range, volume
wf features build --set intraday_v1         # dataset up to the research cutoff (resumable)
wf features labels --set intraday_v1 --horizon 30m   # add a label to a built store (no rebuild)
wf features list --set intraday_v1
wf features ablate --family trend [--family ...]   # does this family help out-of-sample?
wf market                                  # current market state report
wf train --config configs/models/ridge_60m.yaml   # walk-forward train + OOS evaluation + registry
wf backtest --config configs/strategies/orb.yaml
wf run --config ... [--workers 4]        # walk-forward analysis; windows in parallel, same results (tested on made-up data)
wf study register <entry>                # record and pay for the main test a committed journal entry declares
wf study list                            # points left this year, every main test and its verdict
wf backtest --config ... --study <entry> # run it, once
wf evaluate --candidate <run>            # holdout evaluator (budgeted; a human's call)
wf retrain [--config ...] [--scheduled]  # deterministic retrain on newer data (monthly service; skips unchanged windows)
wf costs spreads|report|calibrate        # quoted spreads, fills and slippage, comparison with the cost model
wf costs breakeven --model <version>     # what a model earns at other costs (diagnostic)
wf paper                                 # champion + shadows (scheduled service)
wf paper check | status | halt | resume | flatten | eod | health   # only in a container, except halt and health
wf paper resume <sleeve> | --all         # one sleeve's halt and STOP | only the STOP file for all
wf paper correct split | symbol | trade | undo | list   # a halted sleeve's order book; shows first, writes with --write
wf paper correct equity   # confirm the false loss or gain of a split that paper didn't book
wf paper decide                          # today's missed decision, 16:30 to 20:00 ET, never a second one
wf alerts test                           # test message to every alert channel
wf backup run | list | verify | restore  # encrypted backups (§12.6); run only in a container
wf promote --status                      # gate status for each challenger
wf review daily                          # deterministic, no LLM
wf agent run --mode weekly|triage        # budget-gated LLM session
wf agent budget                          # spend this month vs cap
wf reproduce <run_id>
wf phases <run_id> <run_id> ...          # phase average of runs that differ only in their warm-up
wf live readiness                        # go-live gate report (advisory)
wf live approve                          # human only, interactive
wf live status | halt | flatten
wf tax export --year 2027
wf compare                               # leaderboard
```
`wf run --workers N` (or `WF_RESEARCH_WORKERS=N`, which only `wf run` reads; a script passes `Experiment(..., workers=N)` under `if __name__ == "__main__":`) runs N walk-forward windows at once in separate processes; the default is 1. Results are the same (tested on made-up data). Each process holds its own copy of its bars, so memory grows with the number. Only the main process writes the registry, in window order. After an error or Ctrl+C, waiting windows are cancelled, running ones stop after their current backtest, and every trial that ran is logged. What can't be recovered: when a worker is killed (out of memory, for example), the trials of all windows unfinished at that moment; when the main process is killed, every trial not logged yet. Nobody has seen those results, but the trial count is then too low by them. Two tiny cases remain: an interrupt between a trial's commit and its removal from the list counts it twice, and a second Ctrl+C during the shutdown skips the trials not logged yet. Workers never write to the registry, and end when the main process is gone.

Reports: self-contained HTML (Plotly) per run: equity vs SPY and champion, drawdown, monthly/daily P&L heatmap, P&L by horizon and time of day, metrics, trades, feature importance, parameter sensitivity. Written to `reports/runs/<run_id>.html` (plotly.js inlined, ~5 MB, opens offline), with a verdict panel of the §7.2 checks, walk-forward windows, and for the overnight strategy the benchmark's overnight vs intraday split. `wf backtest --fast` skips the robustness reruns; `wf compare` shows the latest run per config with SPY over the same period, failures included.

---

## 16. Project layout

"(stub)" marks a file that holds only a description; nothing is implemented in it yet.

```
walkforward/
  data/        sources/{base,alpaca,reference,sec,sec_archive,news,listings,treasury}.py  sources/finra.py (stub)  bars.py  cache.py  manifest.py
               calendar.py  adjustments.py  corporate_actions.py  ratelimit.py  quality.py  symbols.py
               universe.py  service.py  cli.py  collector.py  live_bars.py  snapshots.py (stub)  refresh.py  close_fixes.py  added_actions.py
               broad_universe.py  broad.py  broad_cli.py  endings.py  news.py  news_cli.py  earnings.py
               earnings_cli.py  cik_map.py  earnings_broad.py  earnings_broad_cli.py
  engine/      clock.py  dataview.py  broker.py  costs.py  portfolio.py  orders.py  sizing.py  backtest.py
  features/    base.py  registry.py  check.py  store.py  availability.py (stub)  selection.py  ablation.py  market.py
               price_action.py  trend.py  momentum.py  mean_reversion.py  volatility.py  volume_flow.py
               microstructure.py (stub)  relative.py  regime.py  regime_daily.py  cross_asset.py  positioning.py (stub)
               news_events.py (stub)  calendar.py  own_execution.py (stub)  compute.py  daily.py
  labels/      forward_returns.py  triple_barrier.py
  costs/       fills.py  quotes.py  calibration.py  breakeven.py  service.py  cli.py
  models/      base.py  linear.py  lgbm.py  registry.py  train.py  cli.py  retrain.py  forward.py
  strategies/  base.py  registry.py  buy_hold.py  orb.py  vwap_reversion.py  rsi2.py  overnight.py
               xs_reversal.py  xs_reversal_{blend,entry,moc,residual,results,staggered,volume}.py  earnings_drift.py
               earnings_drift_moc.py  overnight_persistence.py  overnight_reversal.py  calendar_window.py
               intraday_momentum.py  big_move_momentum.py  model_strategy.py  live_model.py  opening_gap.py
               regime_gate.py  cash.py  close_book.py  short_term_momentum.py  range_breakout.py
               month_end_switch.py  muni_new_year.py  weakest_funds.py
  events/      opening.py  scan.py  relative.py  store.py  cli.py
  research/    splits.py  purged_cv.py  walk_forward.py  sweep.py  metrics.py  robustness.py  holding.py  runner.py  cli.py
               deflated_sharpe.py  evaluator.py  registry.py  trade_state.py  intraday_entry.py  phases.py  placebo.py
               intraday_costs.py  spread_estimates.py
  live/        runner.py  driver.py  inputs.py  cli.py  brokers/{base,sim,alpaca_paper}.py  brokers/alpaca_live.py (stub)  oms.py
               reconcile.py  risk.py  guards.py  approval.py  shadow.py  promotion.py  champion.py  champion_seen.py
               state_owner.py  scheduler.py  tax.py (stub)
  agent/       runner.py  guardrails.py  snapshot.py  clone.py  settings.py  cli.py
  monitoring/  alerts.py  bot.py (stub)  dashboard.py  dashboard_data.py  dashboard_research.py  dashboard_charts.py  heartbeat.py
               health.py  review.py  digest.py  cli.py
  reports/     html_report.py
  backup/      crypt.py  databases.py  archive.py  state.py  job.py  limit.py  restore.py  cli.py
  config.py  secrets.py  cli.py  docs_check.py
  tooling/     tracked_files.py  protected_paths.py
agent/         AGENT.md  settings.json  prompts/  runs/   (local only, git-ignored)
configs/       strategies/ (one subfolder per study)  events/  features/  models/  calendar/  universe/  costs/  system.yaml
               dashboard.yaml  daily_close_fixes.csv  added_actions.yaml  dividend_corrections.yaml  news.yaml  earnings*.yaml  data_refresh.yaml  data_quality_allowlist.yaml
tests/         mirrors walkforward/ one-to-one, plus fixtures/ and integration/
docs/          SPEC.md  progress.md  progress_archive.md  roadmap.md  journal.md  research_journal/  results.md  architecture.md
               ideas_backlog.md (way in to: ideas_entry_check.md  ideas_costs.md  ideas_by_topic.md  ideas_engineering.md  ideas_searches.md
               ideas_options.md  ideas_original.md  ideas_dropped.md)  known_approaches.md  known_rules_again.md  search_map.md  manual.md
               own_ideas.md (way in to: own_ideas_best.md  own_ideas_long_holds.md  own_ideas_short_trades.md  own_ideas_forced_traders.md
               own_ideas_rates_coins_commodities.md  own_ideas_small_accounts_new_data.md  own_ideas_rejected.md)
               broad_universe.md  earnings_coverage.md  runbook.md  live_readiness.md  multiple_testing_proposal.md  deploy.md (milestone 9)
.github/workflows/  ci.yml  protected-paths.yml
data/  experiments/  models/  reports/  logs/        (git-ignored, Docker volumes)
Dockerfile  docker-compose.yml  docker/agent-proxy/  .dockerignore  Makefile
pyproject.toml  uv.lock  .env.example  README.md
CLAUDE.md  agent/                                   (local only, git-ignored)
```

`CLAUDE.md` in the repo root (local only, git-ignored per §12.7) summarizes §2, the protected paths and the testing rules, for both interactive Claude Code sessions and the agent. `agent/` is likewise local only.

---

## 17. Milestones

0. **Repo setup:** `.gitignore` and the tracked-files check (§12.7) **first, before the first commit**; then skeleton, pyproject + lockfile, ruff/mypy/pre-commit, Dockerfile, compose, Makefile, CI, README stub, local `CLAUDE.md`. *Done when:* `make test` passes in Docker, CI is green, and `git ls-files` shows no Claude or secret files.
1. **Data:** historical fetch + cache + quality report for core ETFs (minute and daily); point-in-time stock universe. *Done when:* the quality report is clean and re-runs hit only the cache.
2. **Engine:** clock, DataView guard, broker (partial fills, through-the-limit fills), costs, portfolio, holding-period enforcement. *Done when:* all engine tests pass and buy-and-hold SPY matches SPY's adjusted return within costs.
3. **Baselines + evaluation:** strategies 1–6, metrics, robustness checks, deflated Sharpe, registry, config files, run IDs, HTML reports.
4. **Paper trading v1:** order management core (broker interface, order state machine, idempotent order IDs, reconciliation, crash recovery, pre-trade risk checks, mode guards), live runner on the best baseline, Alpaca paper, alerts, collector running daily, shadow comparison, feature parity checks. *Starting early matters: the collector and fill logs build the project's own dataset from here on.*
5. **Own models:** feature store and feature families A–F, H, I, M; labels; purged CV; linear then LightGBM models per horizon; model registry; model-driven strategy; `wf market`. Through the same evaluation. Then add families J, G, K, L one phase at a time, each with ablation (§6.2).
6. **Champion/challenger:** shadow challengers, holdout evaluator with budget, automated promotion/demotion, deterministic retrainer, comparison of the cost model with fills.
7. **Research agent:** deterministic daily review (`wf review daily`, no LLM), weekly digest builder, budget gate and cost logging, then the `agent` container, `AGENT.md`, guardrails (read-only mounts, deny rules, CI protected-path check), and the weekly research run in `propose` mode. Switch to `auto_shadow` after ~4 supervised weeks.
8. **UI and polish:** the full UI from §11.1 (design system first, then all pages), `docs/architecture.md`, README write-up of results so far. *Done when:* every page renders from real data, meets the §11.1 design standard on review, and any metric shown can be traced to its source in two clicks or fewer.
9. **Live readiness (still paper):** chaos tests, runbook, remote kill switch, always-on host, backups, audit log, `wf live readiness`, `wf tax export`, live broker adapter tested against the paper endpoint. *Done when:* 3 months of incident-free paper trading on the candidate version.
10. **Live stage 1 (human-approved):** `wf live approve`, small capital, hard limits, paper running in parallel. Scale up only per 12.4.

---

## 18. Notes for Claude Code

### How to work through this spec
- Save this file in the repo as `docs/SPEC.md`. It's the source of truth; if something in it is unclear or contradictory, ask instead of guessing, and update the spec once decided.
- **One milestone at a time.** At the start of each, write a short plan and wait for approval; at the end, summarize what was built, test and coverage results, and anything deferred, in `docs/progress.md`, then stop for review before the next milestone.
- Small, focused commits with clear messages; one branch and PR per milestone (or per sizeable part of one).
- Accounts and keys (Alpaca, Anthropic, GitHub tokens, alert webhooks) are created by the human. When a step needs one, stop and say exactly which key is needed and where it goes in `.env`.
- Until keys exist, build and test against fixtures and mocks; nothing in milestones 0–3 should need the network except `wf fetch`.

### Rules

- Every change ships with unit tests (§13). Keep CI green and coverage ≥ 90%.
- Build milestone by milestone; don't start a milestone until the previous one's tests pass. Never skip the lookahead tests.
- Prefer clarity over cleverness. Every number in a report must trace back to fills in the log.
- Report results honestly. If nothing beats SPY and the baselines after costs on forward data, the leaderboard says so. That's a likely and valid outcome.
- Ask before adding a paid data source or a dependency that does the project's backtesting.
- **Never** enable live trading, create live credentials, write `.env.live` or `live_approval.yaml`, or change live limits. Build the live code paths and their tests; the human turns them on.
