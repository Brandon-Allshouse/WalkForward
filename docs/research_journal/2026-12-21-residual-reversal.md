# 2026-12-21: residual reversal (rank on the return net of beta x SPY, or x the sector ETF)

**Starting point.** The champion `xs_reversal_long` buys the 10 universe members with the worst raw
`lookback`-session return. Its walk-forward Sharpe is 0.67 / 0.71 at 1x / 2x vs SPY 0.86, and it has beta
1.1 to SPY (journal 2026-12-21-reversal-overlay): a basket of raw losers is loaded with the stocks that
fell most *because the market fell*, i.e. the high-beta names, right after market sell-offs. The
literature's short-term reversal is much stronger on residual returns (the market and industry parts of a
move do not revert the way the idiosyncratic part does). Roadmap "Next" item 1.

## Pre-registration (written before any real-data run of this study)

**Strategy** `xs_reversal_residual` (`walkforward/strategies/xs_reversal_residual.py`). Identical to the
champion (same point-in-time universe and corporate-action exclusion, 10 picks, equal weight, gross 1.0,
$10 raw minimum price, rebalance every `hold_sessions`, long only) except the ranking value:

    residual_k = ret_k(stock) - beta x ret_k(reference)

- `ret_k`: the `lookback_sessions` return on adjusted closes (as the champion; returns are
  scale-invariant, so the run-end adjustment factors give point-in-time values). Orders, sizing and the
  price filter use raw prices.
- `beta`: OLS slope of the stock's daily adjusted returns on the reference's over the last 60 sessions
  where both exist, **up to and including the decision bar** (both closes are known at the decision; the
  fill is at the next open). Fixed at 60 sessions; not swept.
- **Primary, `basis: market`**: reference SPY.
- **Variant, `basis: sector`** (pre-registered now, reported whatever it shows): reference the stock's
  sector SPDR from `configs/events/relative_gaps.yaml`. That map is **not point-in-time**: today's GICS
  sectors applied to 2016-2026 (known 2023-03 reclassifications: V, MA, PYPL, FIS, FISV, XYZ, AFRM to
  Financials; TGT, DG, DLTR to Staples; ADP to Industrials), so it is mildly biased toward today's
  classification. There are no XLC or XLRE bars: communication-services and real-estate stocks, and any
  unmapped symbol, fall back to SPY (for them the variant equals the primary).
- **Rebalance clock**: the champion's. The clock starts on the first session the raw ranking exists, so with
  the same warm-up the residual strategy rebalances on exactly the champion's sessions; a due rebalance
  before the beta exists changes nothing. This matters because the warm-up phase alone moves the
  champion's Sharpe by 0.1-0.25 (journal 2026-12-19-vol-scaled-reversal).

**Runs (6 `wf run`s, one at a time).** Every run: `start: 2016-05-02`, **80 warm-up sessions** (60-session
beta plus the lookback, with margin), seed 7, walk-forward 24 months train / 6 months test selecting by
Sharpe over lookback {1, 3, 5} x hold {1, 3, 5}, costs on, research cutoff (no holdout).
- Baseline: the champion rerun at 80 warm-up sessions, `configs/strategies/residual/xs_reversal_long_w80.yaml`
  and `..._w80_2x.yaml` (`costs.multiplier: 2.0`). Not the stored 10-warm-up champion runs: the comparison
  must be at the same phase.
- Primary: `residual/xs_reversal_residual_mkt.yaml` and `..._2x.yaml`.
- Variant: `residual/xs_reversal_residual_sec.yaml` and `..._2x.yaml`.

**Metrics**, all on the stitched out-of-sample daily equity (same sessions for all runs): Sharpe, CAGR, max
drawdown, beta and correlation to SPY (full-sample OLS of daily returns on SPY's), SPY's Sharpe on the same
sessions. Paired against the champion rerun at the same cost level:
- **Primary paired test**: daily difference `r_new - k r_champ`, `k = sd(r_new) / sd(r_champ)` (the champion
  scaled to the new strategy's volatility; its mean is positive exactly when the new Sharpe is higher):
  mean bps/day, naive t, and P(mean <= 0) from a 10-day circular block bootstrap (4,000 draws, seed 0).
- Secondary: the raw difference `r_new - r_champ`, same statistics.
Analysis script: `docs/research_journal/scripts/2026-12-21-residual-volume.py`.

**Falsification (each of primary and variant, judged separately).** Falsified unless **all** of:
1. walk-forward Sharpe above the champion rerun's at 1x, with the primary paired t >= 2 at 1x; and
2. walk-forward Sharpe above the champion rerun's at 2x.
Two variants are tested on one idea: a single pass with t just above 2 is weak evidence, and I will say so.
A pass means a forward-shadow candidate, not a promotion (deflated Sharpe, holdout and forward paper rule).

**Also reported, not part of the rule**: whether beta to SPY falls below the champion's (the point of
the idea: the champion's beta is 1.1) and whether the Sharpe beats SPY's.

**Hypothesis.** The residual ranking has a higher Sharpe and a lower beta than the raw ranking; the sector
variant at least as high as the market one.

## Results (6 walk-forward runs, all in the registry)

Out of sample 2018-05-02..2026-06-18 (research cutoff), 2,043 daily returns, 17 test windows, costs on (2x:
`costs.multiplier: 2.0`). SPY on the same sessions: Sharpe 0.86 (0.85 at 2x costs), CAGR +15.5%, max
drawdown -33.7%. Beta and correlation are to SPY over the whole period. The paired columns are against the
champion rerun at the same cost level (vm = vol-matched, the primary test; P = share of 4,000 10-day
block-bootstrap means at or below zero). Deflated Sharpe 0.00 for every run. Statistics from
`docs/research_journal/scripts/2026-12-21-residual-volume.py compare`.

| run | costs | run id | Sharpe | CAGR | max DD | beta | corr | trades | vm diff bps/day (t, P) | raw diff bps/day (t, P) |
|---|---|---|---|---|---|---|---|---|---|---|
| champion rerun `xs_reversal_long_w80` | 1x | 20261221-045132-1dc4a906 | 0.65 | +16.4% | -58.3% | 1.01 | 0.62 | 5,599 | | |
| residual, market (primary) | 1x | 20261221-050253-9c2a8513 | 0.69 | +18.7% | -63.1% | 1.11 | 0.64 | 4,917 | +0.55 (t 0.16, P 0.44) | +0.97 (t 0.29, P 0.39) |
| residual, sector (variant) | 1x | 20261221-051549-aeefd3bd | 0.59 | +15.1% | -60.9% | 1.12 | 0.65 | 5,740 | -0.71 (t -0.21, P 0.58) | -0.24 (t -0.07, P 0.53) |
| champion rerun `xs_reversal_long_w80_2x` | 2x | 20261221-045722-a59fc06a | 0.41 | +8.5% | -61.2% | 1.13 | 0.66 | 5,141 | | |
| residual, market (primary) | 2x | 20261221-050943-780b7b78 | 0.56 | +13.8% | -53.0% | 1.13 | 0.65 | 4,516 | +1.88 (t 0.57, P 0.29) | +1.97 (t 0.60, P 0.28) |
| residual, sector (variant) | 2x | 20261221-052321-8fe445cb | 0.52 | +12.4% | -62.4% | 1.13 | 0.66 | 4,653 | +1.40 (t 0.47, P 0.29) | +1.40 (t 0.47, P 0.30) |

*Added 2026-12-23:* these runs use the old top-100 list, which never settled tickers that stopped trading. In the runs checked that is worth at most 0.02 of Sharpe and changes no verdict (note in [2026-12-19-vol-scaled-reversal](2026-12-19-vol-scaled-reversal.md)).

*Added 2026-12-24:* a known engine error touches both sector rows (1x and 2x): after a split a fraction of a share was never sold, so one stock couldn't be bought again for the last 19 sessions of one test window. The effect on returns was not measured. The verdict stays, as far as can be judged; the runs aren't repeated, because that would add trials for a failed idea.

Chosen lookback/hold per test window (1x): champion 1/5 1/1 5/5 1/3 1/5 3/5 3/5 3/5 1/5 5/3 3/5 3/3 5/5 5/1
3/1 1/5 1/5; residual market 1/5 1/5 1/5 5/3 5/3 5/3 3/5 5/5 3/3 5/3 3/5 3/3 5/5 3/1 5/5 5/3 3/5; residual
sector 1/5 5/5 3/5 5/3 3/5 5/3 3/5 1/5 1/5 3/1 1/3 3/3 5/5 3/1 3/1 5/3 3/5.

## Verdict

**Both falsified.** Primary (market residual): Sharpe 0.69 vs 0.65 at 1x and 0.56 vs 0.41 at 2x, so the
point estimates are above the champion rerun at both cost levels, but the pre-registered paired test is
nowhere near significant (vol-matched t 0.16 at 1x; bootstrap P 0.44): rule 1 fails. Variant (sector
residual): below the champion at 1x (0.59 vs 0.65, t -0.21), falsified on rule 1 as well; above at 2x
(0.52 vs 0.41, t 0.47), which does not rescue it. Neither beats SPY (0.86).

**The point of the idea (a lower beta) did not happen.** Beta to SPY is 1.11-1.13 for both residual
rankings vs 1.01 / 1.13 for the champion rerun; correlation 0.64-0.66 vs 0.62-0.66. Netting the market
out of the *ranking* does not net it out of the *portfolio*: a long-only basket of 10 large-cap losers holds
full market exposure whatever it is ranked on; the residual ranking even ends up slightly higher-beta (a
likely reason, not tested: the names with the largest idiosyncratic falls are the volatile ones, which tend
to have high betas). Only a hedge (shorting, off in this account) lowers
the beta of a long-only reversal.

**Caveats.**
- The champion's own numbers move with the warm-up again: at 80 warm-up sessions it scores 0.65 / 0.41
  (vs 0.67 / 0.71 at 10), and its 1x and 2x runs choose different parameters in 6 of 17 windows. The 2x gap
  (0.56 vs 0.41) is mostly that selection noise, which is why the paired test is the rule.
- The sector map is today's classification (not point-in-time) and has no XLC / XLRE (those stocks use SPY).
- The 60-session beta is fixed, not tuned; a longer window or a shrunk beta could rank differently. Not
  tried: two variants of one idea were pre-registered and both fail the paired test by a wide margin.
- The registry's `git_commit` for these runs is the main checkout's HEAD (the code ran from an uncommitted
  worktree); the configs and strategy code are in this change.

## Decisions

- No champion change, no shadow. `xs_reversal_residual` stays in the code base (small, tested) for the
  planned mid/small-cap universe, where the literature's residual-reversal effect is larger.
- Lowering the reversal's beta needs a hedge, i.e. shorting (a human decision, roadmap "Later").
