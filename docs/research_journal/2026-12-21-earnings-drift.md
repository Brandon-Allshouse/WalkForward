# 2026-12-21: post-earnings announcement drift (PEAD) on the SEC 8-K earnings dataset

**Starting point.** The first study on the earnings dataset built 2026-12-20 (`wf earnings fetch`,
`data/earnings/`, `walkforward/data/earnings.py`): SEC 8-K Item 2.02 filings with EDGAR acceptance times and
the first tradable session after each. Post-earnings announcement drift is one of the oldest documented
anomalies: prices keep moving for days to weeks in the direction of the earnings surprise. We have no
consensus estimates, so the surprise proxy is the market's own verdict, the earnings-day return net of SPY.
New information, not another transform of the same bars (roadmap "Then", earnings row).

Dataset facts checked before writing this (structure only, no returns looked at): 16,037 filings of 435
tickers accepted 2016-01-01..2026-06-21; 15,924 8-K and 113 8-K/A; timing pre_open 7,844, post_close 7,769,
intraday 418, non_session 6; every acceptance time known; per ticker and calendar quarter, 13,474 quarters have
one 8-K, 1,089 two, 89 three or more (pre-announcements, restatements, other Item 2.02 news).

## Pre-registration (written before any real-data run of this study)

**Strategy** `earnings_drift` (`walkforward/strategies/earnings_drift.py`), long only, daily SIP bars, the
point-in-time stock universe (`symbols: universe`, the champion's membership and corporate-action exclusion).

**Events.** From the earnings store, read point-in-time (only filings with `available_at` at or before the
decision time):
1. form `8-K` only (8-K/A amendments excluded: they repeat or correct an earlier release);
2. the **first 8-K per ticker per calendar quarter** of its acceptance date (ET); later filings in the same
   quarter are dropped (whether a filing is first depends only on earlier filings, so this is causal);
3. after that dedupe, **filings accepted intraday are excluded** (their `tradable_session` is the next day,
   but the price reacted during the acceptance session, so the measured reaction would be the day after it);
   the next filing of the quarter does not replace an excluded one.
The event session `T` is the filing's `tradable_session` (pre-open: that day; post-close and weekend: the
next session).

**Signal (primary, the only one).** Reaction `R = r_T(stock) - r_T(SPY)`, `r_T` the return from the close of
the session before `T` to the close of `T` on adjusted closes (scale-invariant, so the run-end adjustment is
point-in-time). Known at `T`'s close: the decision is at `T`'s close (16:00 ET; the earnings read uses
`as_of` = that close), the **entry at the open of `T + 1`** (the engine's next-bar fill). **Buy when
`R >= +3%`** (`min_excess_reaction: 0.03`, fixed, not swept), the stock is a universe member on `T` and its raw
close on `T` is at least $10.

**Sizing.** 10% of equity per name (`max_position_fraction`, whole shares), at most 10 open names (1x gross).
When more names qualify than slots are free, the largest `R` first; a name already held is not bought again.

**Hold.** Exit at the close-decision `N` sessions after the entry decision (fill at the open of `T + N + 1`,
i.e. held `N` sessions open to open). **Primary `N = 5`, variant `N = 3`.** The suggested 20-session variant is
not possible: SPEC §2 caps holding periods at 5 trading days and the engine force-closes any older position
(`portfolio.max_holding_days`, at most 5), so the variant is the champion's middle hold instead.

**Runs (4 `wf run`s, one at a time).** `configs/strategies/earnings/earnings_drift_h5.yaml`, `..._h5_2x.yaml`,
`..._h3.yaml`, `..._h3_2x.yaml` (2x: `costs.multiplier: 2.0`). `start: 2016-05-02`, 10 warm-up sessions,
seed 7, walk-forward 24 / 6 months with no sweep (the parameters are fixed, so every test window trades them;
the windows give the same out-of-sample sessions as the champion's runs), costs on, research cutoff, no holdout.

**Metrics.** From the stitched out-of-sample result: trades, average net bps per trade (P&L over entry
notional, costs included), hit rate (share of trades with positive net P&L), Sharpe, CAGR, max drawdown,
exposure, beta and correlation to SPY, SPY's Sharpe on the same sessions; the runner's random-entry check
(net trade P&L vs the 95th percentile of 500 random entries with the same symbols, sizes and holding times).
Paired test vs SPY: the daily difference `r - k r_SPY` with `k = sd(r) / sd(r_SPY)` (SPY scaled to the
strategy's volatility; its mean is positive exactly when the strategy's Sharpe is higher), naive t and a
10-day circular block bootstrap P(mean <= 0) (4,000 draws, seed 0). Script
`docs/research_journal/scripts/2026-12-21-earnings-drift.py`.

**Falsification (primary and variant judged separately).** Falsified if **any** of:
1. walk-forward Sharpe at 1x not above SPY's on the same sessions, or the paired t < 2;
2. walk-forward Sharpe at 2x costs not positive;
3. the long leg not beating random entry on the same days: the runner's `random_entry` check fails at 1x.
A pass makes a forward-shadow candidate, not a promotion (deflated Sharpe, holdout and forward paper rule).

**Hypothesis.** Large caps that beat the market by 3% or more on their earnings day keep outperforming over
the next week; the effect is mostly in the first days, so `N = 3` has at least `N = 5`'s per-trade edge.
Expected obstacles, stated now: large-cap PEAD has weakened since the 2000s; ~25-30% of events clear +3%, so the
book is invested a fraction of the time and clusters in earnings seasons; the 8-K can be accepted after the
press release (a release before the open with the 8-K after the close measures the next day's move instead).

## Results (4 walk-forward runs, all in the registry)

Out of sample 2018-05-02..2026-06-18 (research cutoff), 2,044 sessions, 17 test windows, costs on (2x:
`costs.multiplier: 2.0`). SPY on the same sessions: Sharpe 0.86 (0.85 at 2x costs), CAGR +15.5%, max drawdown
-33.7%. Deflated Sharpe 0.00 for every run. Net bps per trade: P&L over entry notional, costs included. Paired
column: `r - k r_SPY` (SPY vol-matched to the strategy), mean bps/day, naive t, block-bootstrap P(mean <= 0).
Random entry: the runner's check (500 random placements of the same trades; the strategy's net trade P&L vs
the random median and the 95th-percentile threshold). Statistics from
`docs/research_journal/scripts/2026-12-21-earnings-drift.py`.

| run | costs | run id | trades | net bps / trade | hit rate | Sharpe | CAGR | max DD | exposure | beta | corr | paired vs SPY bps/day (t, P) | random entry: P&L vs median / p95 (rank) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hold 5 (primary) | 1x | 20261221-073947-b72455ba | 617 | +37.5 | 53.2% | 0.38 | +2.8% | -17.6% | 0.16 | 0.17 | 0.41 | -1.51 (t -1.24, P 0.92) | $21.3k vs $24.1k / $64.6k (44.6%): FAIL |
| hold 5 (primary) | 2x | 20261221-074038-91463b46 | 617 | +29.5 | 52.2% | 0.30 | +2.1% | -18.4% | 0.16 | 0.17 | 0.41 | -1.76 (t -1.45, P 0.95) | $15.4k vs $18.2k / $57.7k (44.2%): FAIL |
| hold 3 (variant) | 1x | 20261221-074128-429e4727 | 650 | +39.3 | 51.7% | 0.45 | +2.6% | -13.6% | 0.10 | 0.10 | 0.32 | -1.01 (t -1.00, P 0.86) | $25.9k vs $12.1k / $36.0k (84.2%): FAIL |
| hold 3 (variant) | 2x | 20261221-074219-d78e40dc | 650 | +31.3 | 50.8% | 0.34 | +2.0% | -14.4% | 0.10 | 0.10 | 0.32 | -1.27 (t -1.25, P 0.91) | $19.7k vs $6.6k / $29.8k (84.0%): FAIL |

About 80 trades a year (11,350 deduplicated non-intraday events of 422 tickers fall in the test period, but
only universe members on the day with a +3% reaction qualify), so the book is in the market 10-16% of the time: the CAGR is small because the capital is mostly idle,
not because the trades lose. The hold-5 trades all end on the engine's 5-session limit (the same open as the
strategy's own exit); hold 3 exits on its own (649 of 650).

**Sanity checks** (read-only, no new trials): every one of the 650 hold-3 trades enters on the session after
the tradable session of a deduplicated event of its ticker; in a random sample of 25 the raw-close reaction net
of SPY on that session is +3.4% to +26.6% (all above +3%), e.g. NFLX bought 2022-07-21 after reporting on
the evening of 07-19 (reaction session 07-20).

## Verdict

**Both falsified.** Primary (hold 5): Sharpe 0.38 vs SPY 0.86 (paired t -1.24; rule 1 fails), positive at 2x
(0.30; rule 2 passes), and it earns *less* than random entries into the same stocks for the same holding time
(44.6th percentile; rule 3 fails). Variant (hold 3): Sharpe 0.45 vs 0.86 (t -1.00; rule 1 fails), 0.34 at 2x
(passes), above the random median but only at the 84th percentile, short of the 95th (rule 3 fails).

What the numbers say about the effect: buying large caps after a +3% earnings day earns about +38 bps a trade
net (about +45 bps gross at 1x costs: 8 bps round trip) over 3-5 sessions, but holding the same names at random
times earns nearly as much (they are stocks in a bull market): over 5 sessions there is no drift beyond that,
and over 3 sessions there is a little (beat 84% of random runs), not enough to tell from luck. That fits the
literature's finding that large-cap PEAD has largely disappeared since the 2000s, and the hypothesis's expected
obstacle: "mostly in the first days" (3 sessions better than 5) is the direction seen, but weakly.

**Caveats.**
- The surprise proxy is the reaction return, not earnings vs consensus (no estimates data). A real surprise
  measure (SUE) is the classic signal; the reaction return mixes the surprise with guidance and noise.
- The 8-K acceptance can lag the press release: a release before the open with the 8-K after the close
  measures the next day's move as the "reaction" (no lookahead, but a mismeasured signal for those events).
- Low exposure makes the Sharpe comparison with a fully invested SPY harsh, but the paired test vol-matches
  SPY, and the random-entry check (same exposure, same names) is the cleaner test: it fails.
- 20-session holds (where the literature puts most of the drift) are outside SPEC §2's 5-day limit and were not
  tested.
- The registry's `git_commit` for these runs is the main checkout's HEAD (the code ran from the uncommitted
  worktree); the configs and strategy code are in this change.

## Decisions

- No shadow, no champion change. `earnings_drift` stays in the code base (small, tested): the event pipeline
  (point-in-time read, quarterly dedupe, timing filter, reaction net of SPY) is reusable for the roadmap's
  next earnings ideas (earnings gaps vs unexplained gaps; mid and small caps, where PEAD is documented to
  survive).
- Not tried, and not to be tried on this data without a new pre-registration: other thresholds, a
  negative-reaction (short) leg, combining with the reversal.

## Correction: 12 tickers had wrong filings (written 2026-12-21 23:53 ET, before the rerun)

`data/earnings` mapped APC, APO, AVGO, BBBY, FERG, JCI, LB, MRVL, MTCH, SE, XL and XOM to the wrong company or to only one of
several (docs/earnings_coverage.md; XOM had 2 filings since 2016 instead of 49). The runs above used it. The same four
configs are rerun with only the filings corrected (`earnings_config` points at a corrected copy of the store,
`data/earnings_fixed/`, because the nightly refresh keeps `data/earnings` on the merged config until this change is
merged). Same rules 1-3, now with the corrected `random_entry` check (split-adjusted). Nothing else changes: no new
threshold, hold or filter. The verdict of the rerun replaces the one above, whichever way it goes.

**Results of the rerun (2026-12-22): still falsified, both holds.** The corrected filings add three trades. Out of sample to
2026-06-22: the research cutoff moved with the date, two sessions more than above.

| run | run id | trades | net bps / trade | Sharpe | before | SPY | paired t | random entry, P&L vs p95 |
|---|---|---|---|---|---|---|---|---|
| hold 5, 1x | 20261222-051929-8da59ade | 620 | +35.8 | 0.37 | 0.38 | 0.85 | -1.27 | $20.2k vs $54.7k: FAIL |
| hold 5, 2x | 20261222-052009-8516f9db | 620 | +27.7 | 0.29 | 0.30 | 0.85 | -1.48 | $14.2k vs $48.1k: FAIL |
| hold 3, 1x | 20261222-052050-bfdb8e0d | 653 | +38.4 | 0.44 | 0.45 | 0.85 | -1.01 | $25.3k vs $38.2k: FAIL |
| hold 3, 2x | 20261222-052131-e5fbd3a6 | 653 | +30.4 | 0.33 | 0.34 | 0.85 | -1.27 | $19.1k vs $31.7k: FAIL |

Rules 1 and 3 fail for both holds, rule 2 passes, as before.
