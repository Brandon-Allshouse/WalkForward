# 2026-12-21: volume-conditioned reversal (skip losers that fell on heavy volume)

**Starting point.** The champion `xs_reversal_long` buys the 10 worst raw `lookback`-session returns
(walk-forward Sharpe 0.67 / 0.71 at 1x / 2x vs SPY 0.86). A large literature (Campbell, Grossman and Wang
1993; Conrad, Hameed and Niden 1994; Avramov, Chordia and Goyal 2006) finds that price moves on low volume
revert (they are liquidity-driven: someone needed to trade) while moves on heavy volume revert less or
continue (they carry information). Skipping heavy-volume losers should keep the liquidity-provision part
of the reversal and drop the news-driven falls. Roadmap "Next" item 2.

## Pre-registration (written before any real-data run of this study)

**Strategy** `xs_reversal_volume` (`walkforward/strategies/xs_reversal_volume.py`). Identical to the
champion (same signal on adjusted closes, universe and exclusions, 10 picks equal weight, gross 1.0, $10 raw
minimum price, rebalance every `hold_sessions`, long only, same rebalance clock) except the pick rule:

    ratio = mean volume over the lookback's k bars (the drop's sessions, decision bar included)
            / median volume over the 60 bars before them

Volume is split-adjusted (raw volume / `adj_factor`, so a split inside the windows does not look like heavy
trading; the ratio is scale-invariant). Walking the champion's ranking from the worst return up, a name
with `ratio > threshold` is **skipped** and the next-worst name takes its place, so the book keeps 10 names.
A name without a defined ratio (fewer than k + 60 bars of history) is kept, as the champion would.

**Thresholds (fixed now).** Primary **2.0** (the drop came on at least twice normal volume), one
alternative **1.5**. Both are run and reported; neither is swept or tuned.

**Runs (4 `wf run`s, one at a time).** `configs/strategies/volume/xs_reversal_volume_r20.yaml`,
`..._r20_2x.yaml`, `..._r15.yaml`, `..._r15_2x.yaml`: start 2016-05-02, **80 warm-up sessions**, seed 7,
walk-forward 24 / 6 months selecting by Sharpe over lookback {1, 3, 5} x hold {1, 3, 5}, costs on (2x:
`costs.multiplier: 2.0`), research cutoff. Baseline: the champion rerun at the same 80 warm-up sessions from
the residual study (`configs/strategies/residual/xs_reversal_long_w80.yaml`, `..._2x.yaml`; journal
2026-12-21-residual-reversal), so both rebalance on the same sessions.

**Metrics**: as the residual study (same script `docs/research_journal/scripts/2026-12-21-residual-volume.py`):
Sharpe, CAGR, max drawdown, beta and correlation to SPY, and the paired test against the champion rerun
(primary: vol-matched daily difference, naive t and 10-day block-bootstrap P; secondary: raw difference).

**Diagnostic (required by the rule).** Out of sample only: for every rebalance inside a test window, at that
window's chosen (lookback, hold) and the 1x run, the *skipped* names (passed over by the refill) and the
*kept* names (bought). Forward return per name: adjusted open of the session after the decision (the fill)
to the adjusted open `hold` sessions later (when the next rebalance's orders fill), i.e. the holding span.
Statistic: per rebalance with at least one skipped name, `d = mean(skipped) - mean(kept)`; report the mean
of d (bps), its t (d's are non-overlapping: consecutive holding spans), the count, and a name-level Welch t
as a cross-check. The decisions are recorded by the strategy (`decisions`); the diagnostic replays the
registered test windows (same config, parameters and data, no new trials) and checks each replay's return
against the registry's `walk_forward_test` row.

**Falsification (each threshold, judged separately).** Falsified unless **all** of:
1. walk-forward Sharpe above the champion rerun's at 1x, with the primary paired t >= 2 at 1x;
2. walk-forward Sharpe above the champion rerun's at 2x;
3. the skipped names do worse than the kept names out of sample: mean d < 0 with t <= -2.
Two thresholds on one idea: a single pass with t just above 2 is weak evidence.

**Hypothesis.** Skipped (heavy-volume) losers continue down or revert less than kept ones (d < 0), so the
filtered book has a higher Sharpe than the champion at both cost levels.

## Results (4 walk-forward runs, all in the registry; baseline from the residual study)

Out of sample 2018-05-02..2026-06-18 (research cutoff), 2,043 daily returns, 17 test windows, costs on. SPY on
the same sessions: Sharpe 0.86 (0.85 at 2x), CAGR +15.5%, max drawdown -33.7%. Paired columns are against the
champion rerun at 80 warm-up sessions at the same cost level (vm = vol-matched, the primary test; P = share
of 4,000 10-day block-bootstrap means at or below zero). Deflated Sharpe 0.00 for every run.

| run | costs | run id | Sharpe | CAGR | max DD | beta | corr | trades | vm diff bps/day (t, P) | raw diff bps/day (t, P) |
|---|---|---|---|---|---|---|---|---|---|---|
| champion rerun `xs_reversal_long_w80` | 1x | 20261221-045132-1dc4a906 | 0.65 | +16.4% | -58.3% | 1.01 | 0.62 | 5,599 | | |
| volume ratio > 2.0 skipped (primary) | 1x | 20261221-053005-1bde084c | 0.36 | +6.6% | -64.9% | 1.01 | 0.62 | 4,986 | -3.49 (t -1.00, P 0.84) | -3.48 (t -1.00, P 0.84) |
| volume ratio > 1.5 skipped (alternative) | 1x | 20261221-054205-29dea580 | 0.46 | +9.7% | -60.5% | 1.00 | 0.63 | 5,014 | -2.27 (t -0.68, P 0.76) | -2.42 (t -0.72, P 0.77) |
| champion rerun `xs_reversal_long_w80_2x` | 2x | 20261221-045722-a59fc06a | 0.41 | +8.5% | -61.2% | 1.13 | 0.66 | 5,141 | | |
| volume ratio > 2.0 skipped (primary) | 2x | 20261221-053608-39c1cb0e | 0.27 | +3.5% | -60.7% | 0.98 | 0.61 | 4,183 | -1.76 (t -0.54, P 0.70) | -2.08 (t -0.62, P 0.72) |
| volume ratio > 1.5 skipped (alternative) | 2x | 20261221-054828-a45f4555 | 0.41 (0.410 vs 0.412) | +8.1% | -57.9% | 0.98 | 0.62 | 5,021 | -0.03 (t -0.01, P 0.49) | -0.39 (t -0.11, P 0.53) |

Chosen lookback/hold per test window (1x): ratio 2.0: 5/5 1/3 1/3 1/3 3/3 5/3 5/1 1/5 1/5 5/3 5/3 5/5 5/5 3/5
5/5 5/3 1/5; ratio 1.5: 1/5 1/3 1/3 1/3 1/3 5/3 5/1 3/5 1/5 3/5 3/3 3/3 5/5 5/5 5/5 5/3 1/5.

**Diagnostic: skipped vs kept names, out of sample (1x runs).** Replays of the 17 registered test windows
(each replay's return equals the registry's `walk_forward_test` row to 4 decimals, all 34 windows checked).
Forward return = adjusted open after the decision to the adjusted open `hold` sessions later.

| threshold | rebalances with a skip | skipped / kept names | skipped mean | kept mean | mean d = skipped - kept per rebalance (t) | name-level Welch t |
|---|---|---|---|---|---|---|
| 2.0 | 448 | 1,073 / 4,479 | +54.6 bps | +29.0 bps | -27.0 bps (t -1.05) | +0.95 |
| 1.5 | 591 | 2,978 / 5,898 | +7.2 bps | +28.0 bps | -9.2 bps (t -0.49) | -1.33 |

## Verdict

**Both falsified, on every rule.** Neither threshold beats the champion rerun at 1x (0.36 and 0.46 vs 0.65;
paired t -1.00 and -0.68), nor at 2x (0.27 and 0.410 vs 0.412). The diagnostic does not show the mechanism:
per rebalance the skipped names trail the kept ones (-27 and -9 bps) but far from t -2 (t -1.05, -0.49), and
pooled over names the heavy-volume losers at the 2.0 threshold actually did *better* than the kept ones (+55
vs +29 bps; the two answers differ because the pooled mean gives more weight to rebalances with many skipped
names, and some of those had large rebounds; not broken down further). On these 100 large caps, a
heavy-volume drop is not a reliable sign that the fall continues, and skipping those names gives up some of
the largest rebounds.

**Caveats.**
- The literature's effect is strongest in small and illiquid stocks and in older samples; this universe is
  the 100 most liquid US stocks, 2018-2026.
- Volume is split-adjusted by `adj_factor`, which also includes dividends (a < 1% distortion of the ratio).
- The champion baseline at 80 warm-up sessions (0.65 / 0.41) is itself below the 10-warm-up champion
  (0.67 / 0.71); the comparison is at the same phase, as pre-registered.
- The registry's `git_commit` for these runs is the main checkout's HEAD (the code ran from an uncommitted
  worktree); the configs and strategy code are in this change.

## Decisions

- No champion change, no shadow. `xs_reversal_volume` stays (small, tested) for the planned mid/small-cap
  universe, where the volume-reversal literature is strongest.
