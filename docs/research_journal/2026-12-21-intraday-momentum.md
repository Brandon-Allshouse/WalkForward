# 2026-12-21: intraday momentum on SPY and QQQ (the first half hour predicts the last)

**Starting point.** Roadmap "Next: cheap tests" row "Intraday momentum on SPY/QQQ: the first half hour
predicts the last half hour", aggressive day-trading track. Gao, Han, Li and Zhou ("Market intraday
momentum", Journal of Financial Economics 2018) report that SPY's return from the previous close to 10:00 ET
predicts its return over the last half hour (15:30-16:00), explained by late-informed traders and by
option and leveraged-ETF hedging flows into the close. One trade a day per ETF at ETF costs, and the ETF
study (journal 2026-12-21-etf-intraday) concluded an intraday ETF strategy needs an event-window move, not the
regular grid: this is such a window.

## Data

SIP 1-minute bars for SPY and QQQ from the cache (`data/bars/sip/1Min/symbol=SPY|QQQ`, 2016-01..2026-12;
both present, offline, nothing fetched), regular hours only. Adjusted closes for the signal (the runner's
`adj_factor`, point-in-time), raw prices for orders.

## Pre-registration (written before any real-data run of this study)

**Strategy** `intraday_momentum` (`walkforward/strategies/intraday_momentum.py`), SPY and QQQ, fixed
parameters, no sweep:
- **Signal** `r1` = close of the last minute bar ending by 10:00 ET (the 09:59 bar) / close of the previous
  session's last bar - 1, on adjusted closes (`signal_minutes: 30`). Known at 10:00.
- **Entry**: decided on the 15:29 bar (closes at 15:30), filled at the open of the 15:30 bar
  (`entry_minutes_before_close: 30`; on half-days 12:30). Long when `r1 > 0` (`threshold: 0`).
- **Exit**: the engine's intraday flatten, with `portfolio.intraday_flatten_minutes_before_close: 1` (run-config
  override; the system default 5 would exit at 15:55 and drop the last 5 minutes, which carry the closing
  flows the hypothesis is about), so the exit fills at the open of the 15:59 bar (12:59 on half-days): the
  last bar a market order can fill in during the session. The closing auction itself is not modelled. Held
  29 minutes.
- **Sizing**: 50% of equity per ETF (`weight: 0.5`, run-config override `portfolio.max_position_fraction:
  0.5`, as `gap_go_aggr`), so both together are at most 100% gross, no leverage. One entry per symbol a day.
- **Variants** (both pre-registered, judged separately):
  - **long only** (primary; the account's default, shorting off): `intraday_momentum_long.yaml`;
  - **long/short**: also short after `r1 < 0` (`allow_short: true` and `portfolio.shorting_enabled: true`,
    the engine's experiment flag as in `xs_reversal_neutral`; borrow fee as configured, none accrues on
    positions closed the same session): `intraday_momentum_ls.yaml`. Shorting is off in the paper and live
    accounts, so this variant is tradable only after a human decision.
- **Runs (4 `wf run`s, one at a time)**: each variant at 1x and 2x costs (`..._2x.yaml`: `costs.multiplier:
  2.0`), the system cost model: 4 bps a side, 8 bps a round trip at 1x, 16 at 2x (the configured model; no
  calibrated file exists; the collector's measured ETF half-spreads are only 0.2-0.6 bps, so this is
  conservative, and the gross per-trade edge is reported so the reader can price it at measured costs).
  `start: 2016-05-02`, `end: 2026-06-18` (the last session before today's research cutoff, pinned so a run
  after midnight sees the same sessions), `warmup_sessions: 1` (each window's first session has a previous close), seed 7,
  walk-forward 24 / 6 months with no sweep: out of sample 2018-05-02..2026-06-18, the same sessions as the
  champion's runs.

**Metrics** (script `docs/research_journal/scripts/2026-12-21-intraday-momentum.py runs <ids>`, read-only):
trades, average net and gross bps per trade, hit rate, Sharpe, CAGR, max drawdown, exposure, beta and
correlation to SPY, SPY's Sharpe on the same sessions, the runner's random-entry check (500 random placements
of the same trades: same symbol, size and holding length, same session), the paired test vs SPY (daily
`r - k r_SPY`, `k = sd(r) / sd(r_SPY)`, naive t, 10-day block bootstrap P(mean <= 0), 4,000 draws, seed 0),
and the per-symbol / per-side split.

**Sanity check (not a trial, not part of the verdict).** `... ic`: per session and symbol from 2016-01-04
to 2026-06-18 (inside the research cutoff), the correlation of `r1` with the last half hour, both as in the
literature (close at 15:30 to the session's last close) and as traded (open of the 15:30 bar to open of the
15:59 bar): Pearson r and its t, Spearman rank IC, OLS slope with a Newey-West (5 lags) t, sign hit rate, the
mean signed return `sign(r1) r` in bps (the long/short rule's gross edge) and the mean return on up-signal
days (the long-only rule's), per symbol and pooled, full window and out of sample (2018-05-02 on). The
roadmap's own rule (out-of-sample t < 2 on the last-half-hour return) is reported from this.

**Falsification (each variant separately; the same three rules as the earlier studies).** Falsified if
**any** of:
1. walk-forward Sharpe at 1x not above SPY's on the same sessions, or the paired t < 2;
2. walk-forward Sharpe at 2x costs not positive;
3. the trades not beating random entry: the runner's `random_entry` check fails at 1x.
A pass is a forward-shadow candidate for the aggressive track, not a promotion.

**Hypothesis.** The last half hour moves in the direction of the first half hour often and far enough that
the rule earns more than 8 bps a round trip per trade. Expected obstacles, stated now: the predictable part
is small next to the last half hour's noise (published R-squared is a few percent; the last half hour's
standard deviation in SPY is ~20-30 bps), so a mean edge of a few bps a trade would be real but below the
configured 8 bps; the effect is reported to be concentrated on high-volatility days, which this
unconditional rule does not select; the long-only variant also carries the market's own drift; 8 bps a round
trip is several times the measured ETF spread, so a cost failure here is a statement about the cost model as
much as the signal (the gross edge settles which).

## Results (4 walk-forward runs, all in the registry)

Out of sample 2018-05-02..2026-06-18, 2,044 sessions, 17 test windows. SPY on the same sessions: **Sharpe 0.86**
(0.85 at 2x costs). Deflated Sharpe 0.00 for every run. Net / gross bps per trade: P&L (before costs for gross)
over entry notional. Statistics from `docs/research_journal/scripts/2026-12-21-intraday-momentum.py runs`.

| variant | costs | run id | trades | net bps / trade | gross bps / trade | hit rate | Sharpe | CAGR | max DD | exposure | paired vs SPY bps/day (t) | random entry: P&L vs p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long only | 1x | 20261221-223654-c4d180cf | 2,302 | -8.7 | -0.6 | 31.3% | -3.59 | -11.6% | -63.3% | 0.04 | -6.0 (t -9.8) | -$63.1k vs -$50.7k: FAIL |
| long only | 2x | 20261221-223812-7438c873 | 2,302 | -16.7 | -0.6 | 17.7% | -6.62 | -21.0% | -85.3% | 0.04 | -10.6 (t -15.7) | -$85.3k vs -$76.5k: FAIL |
| long/short | 1x | 20261221-223929-3c625819 | 4,082 | -8.5 | -0.4 | 32.4% | -4.36 | -19.2% | -82.4% | 0.07 | -10.1 (t -10.8) | -$82.3k vs -$72.5k: FAIL |
| long/short | 2x | 20261221-224047-073347c4 | 4,082 | -16.5 | -0.4 | 20.0% | -8.50 | -33.9% | -96.5% | 0.07 | -18.0 (t -19.3) | -$96.5k vs -$91.8k: FAIL |

By symbol and side (1x, net bps / trade): long only SPY -8.8 (1,153 trades), QQQ -8.5 (1,149). Long/short: SPY
long -8.8, SPY short -7.8 (888), QQQ long -8.5, QQQ short -8.6 (892). Every exit is the engine's flatten at the
15:59 bar (12:59 on half-days). Every entry is at 15:30 (36 at 12:30). Beta 0.01-0.03.

**Why the Sharpe is so negative: costs, not a bug.** The rule earns nothing before costs: -0.6 bps a trade
(long only) and -0.4 bps (long/short) gross. The configured cost is 8 bps a round trip (16 at 2x) on every
trade, so net is -8.7 / -16.7 bps a trade. That is nearly a fixed loss every session: about 1.1 trades a day of 50%
of equity each, on a 29-minute holding whose standard deviation is about 30 bps. The daily P&L has a small
spread and a steadily negative mean, which gives a hugely negative Sharpe. The hit rate falls from about 50% before costs (the sign is right on 49.5% of days)
to 31% at 8 bps and 18% at 16 bps for the same reason. Checks that this is not a bug:
- **The gross edge matches an independent computation.** The IC script, which recomputes the signal and the
  traded return (15:30 open to 15:59 open) straight from the cached minute bars, gives a mean of **-0.65 bps** on
  the 2,302 up-signal symbol-days out of sample. That is the same count and the same number as the long-only
  run's -0.65 bps gross. For long/short, the mean signed return is -0.44 bps, the same as the run's -0.44.
- **Trade timing and sides look right** in a random sample (e.g. QQQ short 2019-04-22, SPY long 2021-02-11, SPY
  short 2022-02-03): bought or sold short at the 15:30 open, closed at the 15:59 open, quantities about 50% of the
  window's equity, costs 8 bps of notional per round trip at 1x.
- **Unit tests** check the signal by hand (including adjustment and a missing bar) and pass a truncation
  (lookahead) test.

**Sanity check: first half hour vs last half hour** (`... ic`, 2016-01-04..2026-06-18, no trials; OOS =
2018-05-02 on; Pearson t = r sqrt(n-2)/sqrt(1-r^2); NW = Newey-West t of the OLS slope, 5 lags):

| period | symbol | target | n | Pearson r (t) | Spearman | slope (NW t) | sign hit | sign(r1) x r, bps (t) | r on up days, bps |
|---|---|---|---|---|---|---|---|---|---|
| full | SPY | 15:30 close -> last close | 2,629 | +0.040 (2.08) | -0.029 | 0.017 (0.59) | 48.5% | -0.25 (-0.41) | -0.62 |
| full | QQQ | same | 2,629 | +0.068 (3.50) | -0.012 | 0.027 (1.03) | 50.6% | +0.06 (0.09) | -0.01 |
| full | pooled | same | 5,258 | +0.057 (4.10) | -0.019 | 0.023 (1.18) | 49.6% | -0.09 (-0.20) | -0.32 |
| OOS | pooled | same | 4,088 | +0.061 (3.91) | -0.016 | 0.025 (1.17) | 49.7% | -0.15 (-0.26) | -0.14 |
| OOS | SPY | traded (15:30 open -> 15:59 open) | 2,044 | +0.045 (2.05) | -0.033 | 0.017 (0.61) | 49.1% | -0.38 (-0.55) | -0.80 |
| OOS | QQQ | traded | 2,044 | +0.065 (2.95) | -0.014 | 0.024 (0.97) | 49.9% | -0.50 (-0.63) | -0.49 |
| OOS | pooled | traded | 4,088 | +0.057 (3.64) | -0.023 | 0.021 (1.13) | 49.5% | -0.44 (-0.84) | -0.65 |

The Pearson correlation is positive (r +0.06, naive t 3.9 out of sample). But it is a tail effect: the
heteroskedasticity- and autocorrelation-robust t of the same slope is 1.17, the rank IC is slightly negative, and
the sign is right on 49.5% of days. A few large-move days (big first half hours followed by big closes in the
same direction) carry the correlation, and the typical day has no momentum. The sign rule weighs every day
equally, so it earns -0.4 bps gross. By the roadmap's own rule (out-of-sample t < 2 on the last-half-hour
return), the robust t says falsified; the naive Pearson t would not.

## Verdict

**Both variants falsified by all three rules.** Long only: Sharpe -3.59 vs SPY 0.86 (paired t -9.8; rule 1), -6.62
at 2x (rule 2), net trade P&L below even the random-entry 95th percentile (rule 3). Long/short: -4.36 / -8.50,
same three failures. This is not a cost-model artifact. The gross edge is zero or slightly negative (-0.4 to -0.6 bps
a trade), so no cost, not even the measured 0.2-0.6 bps ETF half-spread, would make it positive. The
pre-registered obstacle ("the predictable part is small next to the noise") turned out stronger than expected:
in 2016-2026 SPY and QQQ show the documented correlation only through their tails, and an unconditional
direction rule cannot harvest it. Registry trial count after this study and the same-day calendar study: 22,371.

**Caveats.**
- The literature's effect is strongest on high-volatility days and in crises. A rule conditioned on a large
  first half hour, or on high volatility, was not tested (that would be a new pre-registration). The roadmap's
  related row (end-of-day momentum on big-move days, the leveraged-ETF rebalancing story) is exactly that test.
- The exit is the open of the 15:59 bar, not the closing auction. The literature's target (to the last close) is
  no better in the IC table.
- The registry's `git_commit` for these runs is the main checkout's HEAD; the code ran from the uncommitted worktree.

## Decisions

- No candidate, no shadow (aggressive track). Keep `intraday_momentum` (small, tested): with a `threshold` or a
  volatility condition added under a new pre-registration it is the base for the roadmap's "end-of-day momentum
  on big-move days" test.
- The "Intraday momentum on QQQ with concentrated sizing" item on the aggressive track was conditional on this
  test passing: dropped.
