# 2026-12-21: phase-averaged champion (the honest reference number for `xs_reversal_long`)

**Starting point.** The champion's walk-forward Sharpe moves with nothing but the warm-up length: 0.67 / 0.71
at 1x / 2x costs with 10 warm-up sessions, 0.65 / 0.41 with 80 (journals 2026-12-19-vol-scaled-reversal and
2026-12-21-residual-reversal). Every later study compares against one arbitrary phase. Roadmap "Next" item
"Phase-averaged reversal". This is a measurement, not a strategy test: no falsification rule, but the offsets
and the statistics are fixed here, before any run.

## Why the warm-up moves the result

`wf run` backtests every train and test window separately, each with `warmup_sessions` sessions of history
before the window's first session (`runner.run_backtest`). The strategy sees the warm-up bars (the
`WarmupGate` only drops its orders), and its rebalance clock starts on the first bar with a ranking: bar
`L` of the loaded history (`L` = lookback). It then rebalances every `h` sessions (`h` = hold), so the first
rebalance inside a window falls `(L - W) mod h` sessions after the window opens (`W` = warm-up). Every window
starts on a month boundary, so `W` shifts the rebalance days of every window, train and test, by the same
amount: a different set of rebalance days, a different parameter choice per window, a different stitched
result. The selected hold is 1, 3 or 5 (the sweep), so the phase is `W mod 3` for hold 3 and `W mod 5` for
hold 5.

## Pre-registration (written before any run of this study)

**Offsets.** 15 consecutive warm-ups, `W = 10, 11, ..., 24`. By the Chinese remainder theorem 15 consecutive
integers hit every pair (`W mod 3`, `W mod 5`) exactly once, so every phase of every selectable hold (1, 3, 5)
and every lookback appears equally often: the average is over a complete cycle, not a sample of it. Five
offsets (`W = 10..14`, the minimum asked for) would cover each phase of hold 5 once but phases 1 and 2 of hold 3
twice and phase 0 once. `W >= 10 > 5` so every lookback has its history; `W <= 24` keeps every window's history inside the SIP
cache (from 2016-01); only in the first training window (no test window) can the warm-up reach back before
the universe's first month, where the clock then starts on the first session with members. The 10-session run is the champion's
own warm-up (expected to reproduce its stored 0.67 / 0.71).

**Configs.** `configs/strategies/phases/xs_reversal_long_w{W}.yaml` and `..._w{W}_2x.yaml`
(`costs.multiplier: 2.0`): the champion config (`configs/strategies/xs_reversal.yaml`) with only `name`,
`description`, `warmup_sessions` (and the 2x cost multiplier) changed. Same universe, 10 picks, gross 1.0,
$10 minimum price, seed 7, 24 / 6 month walk-forward choosing by Sharpe over lookback {1, 3, 5} x hold {1, 3, 5},
research cutoff, no holdout. 30 `wf run`s, one at a time. The champion config and its pinned version are not
touched.

**Order of runs** (so a schedule stop leaves a usable subset): `W = 10..14` at 1x and 2x first, then
`W = 15..24`. If the machine schedule stops the study early, the completed offsets are reported as such
(an incomplete cycle, with the phase imbalance stated).

**Statistics** (helper `walkforward/research/phases.py`, `wf phases <run ids>`), on the
stitched out-of-sample daily equity of each run (same sessions in every run, checked):
- per run: Sharpe, CAGR, max drawdown, beta and correlation to SPY;
- across the runs at one cost level: mean, min, max and spread (max - min) of Sharpe, CAGR and max drawdown;
- **the phase-averaged book**: the mean of the runs' daily returns on each session, i.e. an equal-weight book
  of the phases rebalanced daily to equal weights (each phase holds 1/15 of the capital). Its Sharpe, CAGR,
  max drawdown, beta and correlation. **Its Sharpe at 1x is the reference number for the champion from now
  on**; the 2x one the reference at 2x. It is not a tradable strategy as such (15 sub-books of ~$67 at $1,000 is
  impractical; at $100k paper it is), it is the expectation of the champion over its arbitrary start date;
- SPY (buy and hold through the same engine and costs) on the same sessions.

Note: the mean of the phases' Sharpes and the phase-averaged book's Sharpe differ: the book diversifies across
rebalance days (the phases are imperfectly correlated), so its Sharpe is at least as high as the typical
phase's when the phases' means are similar. Both are reported; the reference is the book's, and the mean of
the per-phase Sharpes is the number to compare a single-phase run against.

## Results (30 walk-forward runs, all in the registry)

Out of sample 2018-05-02..2026-06-18 (research cutoff), 2,044 sessions (identical in all 30 runs, checked by
the helper, as are the SPY returns), 17 test windows. SPY on the same sessions: **Sharpe 0.86** (0.85 at 2x
costs), CAGR +15.5%, max drawdown -33.7%. Deflated Sharpe 0.00 for every run. All 15 offsets ran: a complete
cycle. Output of `wf phases <15 run ids>` per cost level.

| warm-up W | 1x run id | Sharpe | CAGR | max DD | beta | 2x run id | Sharpe | CAGR | max DD |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 20261221-062301-e9d5f0f2 | 0.67 | +17.8% | -55.0% | 1.11 | 20261221-062631-2f7e1d13 | 0.71 | +19.0% | -54.2% |
| 11 | 20261221-062907-1b463179 | 0.61 | +15.3% | -38.1% | 1.01 | 20261221-063143-96838df0 | 0.35 | +6.2% | -43.7% |
| 12 | 20261221-063419-6c41ddf2 | 0.47 | +10.3% | -55.2% | 1.11 | 20261221-063656-92f2c198 | 0.48 | +10.6% | -45.4% |
| 13 | 20261221-063934-6b0c366a | 0.29 | +4.2% | -51.6% | 0.97 | 20261221-073146-b619d49e | 0.20 | +1.5% | -64.5% |
| 14 | 20261221-073428-9b347d80 | 0.88 | +25.4% | -34.2% | 1.04 | 20261221-073708-5cd7a58a | 0.56 | +13.5% | -51.4% |
| 15 | 20261221-074310-c471cccb | 0.52 | +12.1% | -54.8% | 1.11 | 20261221-074548-c245fca4 | 0.46 | +9.9% | -53.7% |
| 16 | 20261221-074828-99d7936f | 0.49 | +11.1% | -52.5% | 1.06 | 20261221-075107-8ebbecfe | 0.36 | +6.6% | -44.3% |
| 17 | 20261221-075354-c8cd5142 | 0.77 | +21.6% | -34.2% | 1.04 | 20261221-075636-93e1462b | 0.50 | +11.7% | -45.9% |
| 18 | 20261221-080035-8adf9204 | 0.27 | +3.8% | -58.3% | 1.02 | 20261221-080449-4f84229e | 0.19 | +1.1% | -60.8% |
| 19 | 20261221-080906-03af8e78 | 0.78 | +21.9% | -43.2% | 1.07 | 20261221-081222-49760d7a | 0.67 | +16.9% | -48.4% |
| 20 | 20261221-081458-69bc64d8 | 0.61 | +15.2% | -58.3% | 1.02 | 20261221-081738-bde08742 | 0.41 | +8.4% | -61.2% |
| 21 | 20261221-082018-b5d05e71 | 0.71 | +19.0% | -49.1% | 1.07 | 20261221-082258-a7b6c0aa | 0.48 | +10.5% | -42.1% |
| 22 | 20261221-082538-05956ae0 | 0.54 | +12.9% | -52.6% | 1.11 | 20261221-082816-9a11e3ae | 0.74 | +20.1% | -45.4% |
| 23 | 20261221-083056-38f39132 | 0.44 | +9.3% | -34.5% | 0.98 | 20261221-083338-e65f093d | -0.01 | -4.7% | -65.2% |
| 24 | 20261221-083616-64839aec | 0.82 | +22.9% | -38.9% | 1.08 | 20261221-083854-9a241e62 | 0.63 | +16.0% | -44.6% |

*Added 2026-12-23:* these runs use the old top-100 list, which never settled tickers that stopped trading. In the runs checked that is worth at most 0.02 of Sharpe and changes no verdict (note in [2026-12-19-vol-scaled-reversal](2026-12-19-vol-scaled-reversal.md)).

*Added 2026-12-24:* a known engine error touches the 2x runs W = 12, 17 and 22, and so all 2x averages below: after a split a fraction of a share was never sold, so one stock couldn't be bought again for the last 19 sessions of one test window. The effect on returns was not measured. The verdict stays, as far as can be judged; the runs aren't repeated, because that would add trials without a new question.

**Across the 15 phases**

| | 1x mean | min | max | spread | 2x mean | min | max | spread |
|---|---|---|---|---|---|---|---|---|
| Sharpe | 0.59 | 0.27 | 0.88 | 0.61 | 0.45 | -0.01 | 0.74 | 0.74 |
| CAGR | +14.8% | +3.8% | +25.4% | 21.7 pts | +9.8% | -4.7% | +20.1% | 24.8 pts |
| max DD | -47.4% | -58.3% | -34.2% | 24.1 pts | -51.4% | -65.2% | -42.1% | 23.1 pts |

**The phase-averaged book (the reference)**

| | Sharpe | CAGR | max DD | beta | corr to SPY | paired vs SPY (vol-matched) bps/day (t, P) |
|---|---|---|---|---|---|---|
| champion, phase-averaged, 1x | **0.68** | +16.0% | -34.2% | 1.05 | 0.73 | -1.92 (t -0.68, P 0.78) |
| champion, phase-averaged, 2x | **0.52** | +11.0% | -38.4% | 1.05 | 0.74 | -3.54 (t -1.31, P 0.93) |
| SPY, same sessions | 0.86 / 0.85 | +15.5% | -33.7% | 1.00 | 1.00 | |

(Paired column: the book minus SPY scaled to the book's volatility, naive t, 10-day circular block bootstrap
P(mean <= 0), 4,000 draws, seed 0; not part of the pre-registration, reported for context.) The phases'
daily returns correlate 0.74 on average (0.72 at 2x), so the book diversifies across rebalance days: its
Sharpe is above the mean phase's (0.68 vs 0.59) and its drawdown far smaller (-34% vs a typical -47%).

## Findings

1. **The honest reference for the champion is Sharpe 0.68 at 1x costs and 0.52 at 2x** (phase-averaged book;
   mean single phase 0.59 / 0.45), against SPY's 0.86 over the same sessions. The stored champion run
   (warm-up 10: 0.67 / 0.71) was a lucky phase at 2x: 0.71 is the 2nd best of 15 at 2x.
2. **The start date alone moves a single run's Sharpe from 0.27 to 0.88 at 1x and from -0.01 to 0.74 at 2x.**
   One phase (W = 14) even beats SPY's 0.86. Any comparison of a reversal variant against a single champion
   run can be swung by +-0.3 Sharpe of pure phase noise; the 2x-cost run of a phase is not a cost stress of its
   1x run either (they choose different parameters in many windows: W = 22 is 0.54 at 1x and 0.74 at 2x).
3. **Earlier verdicts stand.** The studies that compared against a same-warm-up champion rerun with a paired
   test (residual, volume, sells-first) compared like with like; none came near t 2, and phase noise moves
   both sides of such a pair together. Studies that quoted the champion's 0.67 / 0.71 as the bar should read
   0.68 / 0.52 (the 2x bar was too high).
4. W = 10 reproduces the stored champion run exactly (0.67 / 0.71). W = 20 and the earlier 80-session rerun
   share both phases (mod 3 and mod 5) and choose identical parameters with identical returns in test windows
   2-17; they differ only in the first test window (2018-05..2018-10), whose training window starts in 2016-05,
   where an 80-session warm-up reaches back before the universe exists, so the clock starts later (the effect
   noted in the pre-registration). 0.61 vs 0.65 at 1x, 0.41 vs 0.41 at 2x.

**Caveats.** The book is a measurement, not a tested strategy: each phase picks its own parameters per window,
and the book's daily rebalancing to equal phase weights is assumed cost-free (the phases' own trading costs
are in their returns; the rebalancing between phases would be internal netting in a real account). The 30
runs add 170 trials each (5,100 in all) to the registry, so every later deflated Sharpe is judged against a
higher trial count (22,031 after this change and the earnings-drift study).

## Decisions

- **New reference: the champion's phase-averaged walk-forward Sharpe, 0.68 (1x) / 0.52 (2x)**, SPY 0.86. Use it
  when quoting the champion; compare reversal variants either against a champion rerun at the same warm-up with
  a paired test (as before) or, better, phase-average the variant too (`wf phases`).
- The champion itself (config, pinned version, paper sleeve) is unchanged.
- Not a new strategy lead. The tradable form of "average the phases" is a staggered book (overlapping
  sub-portfolios); `xs_reversal_staggered` (journal 2026-12-20) did that with daily equal-weight blending and
  scored 0.45 at 1x with 21k trades: the daily resizing between tranches costs what the book here assumes is
  free. Sub-books that each hold their own shares and never resize against each other would approach the
  book's 0.68, still below SPY.
