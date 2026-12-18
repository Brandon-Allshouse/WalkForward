# 2026-12-18: gaps relative to the market and the sector (event-driven intraday, long only)

**Starting point.** Raw gap-and-go was falsified (journal 2026-12-18-opening-gaps): +9.6 bps a trade net,
walk-forward Sharpe 0.39 against SPY's 0.78, and no better than random entries on the same days. A raw gap
mixes two things: the market's and the sector's overnight move (beta) and the stock's own news. A stock
gapping +4% on a flat market and a flat sector has news; a +4% gap on a +3% sector morning is mostly beta.

**Hypothesis.** Idiosyncratic (residual) gaps continue better than raw gaps: gap-and-go selected on the
gap *net of the reference ETF's gap over the same opening window* earns more per trade than raw gap-and-go,
beats SPY's Sharpe, and beats random entries on the same days, after costs.

## Pre-registration (written before the residual columns existed or any residual result was seen)

**Residual gaps** (new scan columns, all known at the row's `known_at`, 15 minutes after the open):
- `resid_mkt` = stock `gap_k` - SPY `gap_k` (same session, same window) (*market-relative*);
- `resid_sec` = stock `gap_k` - sector ETF `gap_k` (*sector-relative*; SPY when the stock has no mapped
  sector ETF);
- `resid_beta` = stock `gap_k` - beta x sector ETF `gap_k`, beta from the stock's previous 60 scan sessions
  only (*beta-adjusted sector-relative*).

**Runs** (walk-forward 12-month train / 3-month test, the same period, symbols, costs and entry/stop/exit
rules as raw `gap_go`; the residual replaces the raw gap in both the event filter and the entry rule):

| # | config | basis | direction | sweep | select_by | sizing |
|---|---|---|---|---|---|---|
| 1 | `gap_go_rel_sector` (**primary**) | sector | up | min gap {2,3,5%} x min rvol {1.5,2,3} | sharpe | 10% x 5 |
| 2 | `gap_go_rel_market` | market | up | same | sharpe | 10% x 5 |
| 3 | `gap_go_rel_beta` | sector_beta | up | same | sharpe | 10% x 5 |
| 4 | `gap_rev_rel_sector` | sector | down | same (no gap-fill target) | sharpe | 10% x 5 |
| 5 | `gap_rev_rel_market` | market | down | same (no gap-fill target) | sharpe | 10% x 5 |
| 6 | `gap_go_aggr` (aggressive baseline) | raw | up | same | total_return | 50% x 2 |
| 7 | `gap_go_rel_sector_aggr` | sector | up | same | total_return | 50% x 2 |

Comparators: raw `gap_go` walk-forward (registry run 20261218-051718-0e022969: Sharpe 0.39, +9.6 bps a
trade net, 895 trades), buy-and-hold SPY over the same sessions, and the robustness suite's random entries
on the same days. Costs 4 bps a side (1x); 2x reported from the trades (each trade's costs doubled).

**Pass / fail (decided now).**
- *Conservative track (runs 1-5), primary = run 1.* **Pass** only if run 1 has (a) net bps a trade at 1x
  above raw gap_go's 9.6, (b) walk-forward Sharpe above SPY's over the same sessions, (c) passes the
  random-entry check, and (d) stays positive at 2x costs. **Fail** if run 1's Sharpe is not above raw
  gap_go's 0.39 or it does not beat random entries. Anything in between is **inconclusive**. Runs 2-5 are
  secondary: one of them passing while run 1 fails is reported as a lead for forward testing, not as a
  pass (five tries; the deflated Sharpe counts them).
- *Aggressive track (runs 6-7).* Same honesty rules; judged on total return against SPY's over the same
  sessions, with max drawdown and the worst day reported. **Pass** only if run 7's total return beats
  SPY's *and* run 6's, it passes the random-entry check, and its max drawdown is no worse than -30%.

**Known biases.** The symbol -> sector map is a static YAML (`configs/events/relative_gaps.yaml`): today's
GICS sectors applied to the whole history (not point-in-time: V, MA, PYPL, FIS, FISV, Block moved from
Information Technology to Financials in March 2023; Target, Dollar General, Dollar Tree to Staples). There
is no communication-services or real-estate ETF in the cache (no XLC, XLRE): those stocks fall back to SPY,
so for them `resid_sec` equals `resid_mkt`. The map is a classification, not a price, so the bias is in
which reference ETF a stock is compared to, not in any future price.

## Method

- **Scan.** `wf events scan` rebuilt `data/features/events/opening_15m.parquet` (manifest version 2): the
  same 479,690 rows and 358 symbols, 2020-07-27..2026-06-18 (research cutoff); the original 16 columns are
  bit-identical to the previous scan (same frame hash), so raw gap_go's inputs and data hash are unchanged.
  New columns from the reference ETFs' own rows (same session, same 15-minute window): `gap_mkt`,
  `gap_sec`, `beta_sec` (previous 60 unflagged sessions with both gaps; median 1.07), `resid_mkt`,
  `resid_sec`, `resid_beta`. Member, unflagged sessions with a gap of 2%+ and relative volume 1.5+: raw
  5,055 up; market-relative 4,394; sector-relative 3,883; beta-adjusted 3,520. A stock's gap and its
  sector's correlate 0.49.
- **Runs.** `gap_basis` in both `events:` (which column the candidate filter reads) and the strategy's
  params (it subtracts the runner's `ref_gap`, put only on bars that start at or after `known_at`); the
  runner refuses a mismatch. Everything else as raw gap_go: walk-forward 12/3 months, out of sample
  2021-08-24..2026-06-18, 4 bps a side, the robustness suite (bootstrap, 500 random-entry runs on the same
  days, months, concentration). The aggressive runs size 50% a position, at most 2 (`max_position_fraction`
  0.5), daily buys at most the starting equity. Each run went through `research/runner.py` into
  `experiments/registry.db` (trial count 5,831 after the last run, including another research thread's
  runs the same afternoon).
- **2x costs** are computed from each run's trades (every trade pays its recorded costs twice; same fills),
  not a rerun: `wf run` does not do the 2x rerun, and a rerun would add trials.

## Results

| # | run | registry run | trades | win | gross / net bps (1x) | net bps 2x | return (2x) | Sharpe (2x) | max DD | worst day | random entry | deflated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| - | raw gap_go (comparator) | 20261218-051718-0e022969 | 895 | 49% | 17.7 / 9.6 | 1.6 | +8.5% (+1.1%) | 0.39 (0.05) | -8.4% | -2.2% | fail | 0.00 |
| 1 | **gap_go_rel_sector** (primary) | 20261218-182253-b9544104 | 761 | 48% | 18.3 / 10.2 | 2.0 | +7.4% (+1.2%) | **0.35** (0.05) | -9.1% | -2.1% | fail | 0.00 |
| 2 | gap_go_rel_market | 20261218-182312-103a2839 | 694 | 50% | 24.5 / 16.3 | 8.2 | +11.5% (+5.6%) | 0.56 (0.25) | -6.6% | -2.1% | fail | 0.00 |
| 3 | gap_go_rel_beta | 20261218-184818-e9949c6a | 796 | 49% | 23.0 / 14.9 | 6.8 | +11.9% (+5.2%) | 0.55 (0.22) | -7.7% | -1.8% | fail | 0.00 |
| 4 | gap_rev_rel_sector | 20261218-182253-1086b25c | 436 | 44% | -20.4 / -28.6 | -36.8 | -11.7% (-15.0%) | -0.96 (-1.23) | -13.4% | -1.2% | fail | 0.00 |
| 5 | gap_rev_rel_market | 20261218-184857-f2df8190 | 493 | 47% | -4.3 / -12.5 | -20.7 | -6.0% (-9.7%) | -0.41 (-0.68) | -11.5% | -1.2% | fail | 0.00 |
| 6 | gap_go_aggr (raw, 50% x 2) | 20261218-192032-3a398865 | 797 | 49% | 16.5 / 6.8 | -3.0 | +18.8% (-29.3%) | 0.28 (-0.14) | -41.3% | -6.1% | fail | 0.00 |
| 7 | gap_go_rel_sector_aggr | 20261218-192005-bb8cbd0f | 527 | 47% | 19.1 / 9.8 | 0.5 | +18.9% (-8.4%) | 0.28 (0.02) | -35.3% | -8.9% | fail | 0.00 |

SPY over the same sessions: +77.7%, Sharpe 0.78, max DD -24.5%. Every run fails beats-benchmark, deflated
Sharpe, bootstrap Sharpe and random entry; only run 6 passes positive months (50.8%).

Per-trade t-statistics of the 1x net bps (trade std ~300-320 bps): raw 0.96, sector 0.88, market 1.35,
beta-adjusted 1.36. None is distinguishable from zero, and the market/beta improvements over raw (+5 to +7
bps a trade) are well inside one standard error (~11-12 bps).

Where the trades differ (descriptive; parameters are chosen per window, so this is not a controlled
comparison): the sector-relative run kept 569 of raw gap_go's (symbol, day) trades and added 192; the 326
raw trades it dropped (gaps explained by the sector) had earned +12.2 bps net, *more* than the 8.1 bps of
the ones it kept. The market-relative run's dropped trades earned +5.1 bps and its 133 new trades +33.4.

## Verdict

- **Primary hypothesis (run 1, sector-relative gap-and-go): FAIL.** By the pre-registered rule: its
  Sharpe (0.35) is not above raw gap_go's (0.39) and it does not beat random entries on the same days.
  Net bps a trade (10.2) is about raw's (9.6); at 2x costs it is ~0. Removing the sector's part of the gap
  does not isolate a continuing move: the gaps the sector explained continued at least as well.
- **Secondary (runs 2-5).** Market-relative (16.3 bps, Sharpe 0.56) and beta-adjusted sector-relative
  (14.9 bps, 0.55) are the best opening-gap results so far, but both fall short of SPY's Sharpe, fail random
  entries and the bootstrap, have t-statistics ~1.35 and are 2 of 5 tries: **not a pass, at most a weak lead**
  (per the pre-registration). Residual gap-downs that reclaim the range lose before costs (runs 4-5), as raw
  reversals did: don't buy gap-downs in the morning, relative or not.
- **Aggressive track (runs 6-7): FAIL.** +18.9% against SPY's +77.7% with a -35% max drawdown (-41% raw)
  and an -8.9% worst day; negative at 2x costs; concentrated 50% positions pay more participation cost
  (9.3-9.7 bps a trade against ~8.1) and a single gapped-through stop costs several % of the account.
- Overall: **the opening gap, raw or relative, does not carry a tradable edge with a range-breakout entry
  on this universe.** What remains is a small (+10-16 bps), statistically insignificant gap-up drift that
  random entries on the same days match. Next options (ideas backlog): gaps with a known cause (earnings
  dates), and different entries; or drop the opening gap and move on.
