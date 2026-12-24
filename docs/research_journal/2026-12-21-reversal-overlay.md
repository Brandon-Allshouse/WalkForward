# 2026-12-21: the reversal champion as a complement to SPY (blend, hedged overlay)

**Starting point.** The champion `xs_reversal_long` (walk-forward Sharpe 0.67 at 1x, 0.71 at 2x; SPY 0.86
over 2018-05..2026-06) is long only and is judged against SPY in a strong bull market. The core track's
goal is "beat the market with low risk", so the question is whether it adds to SPY rather than replaces
it: its returns are only partly correlated with SPY, so a blend could have a better Sharpe than either.

## Pre-registration (written before any real-data run of this study)

**Limits.** `configs/system.yaml` caps every position at 10% of equity and every holding at 5 sessions
(`max_position_fraction: 0.10`, `max_holding_days: 5`); only benchmark strategies are exempt from both,
and that exemption covers the whole strategy (it would lift the limits for the reversal picks too, so
using it would be dishonest). SPY at 50% is therefore not tradable under the current limits. Shorting is
off, so a beta hedge is not tradable either. Hence three fixed blends, two of them analyses:

- **A. 50/50 (analysis, not a tradable result).** Daily return `0.5 r_SPY + 0.5 r_rev`, fixed weights
  rebalanced daily with no transfer cost, from the stored walk-forward daily equity of the champion
  (1x: 20261218-180105-1c070dc6; 2x: 20261218-192649-4114df27) and the benchmark column of the same
  runs (SPY buy and hold over the same sessions, same costs). Tradable only with a human limit change:
  a passive SPY sleeve exempt from the position and holding limits, e.g. a separate SPY account.
- **B. SPY plus a beta-hedged half reversal (analysis, not tradable).** `r_SPY + 0.5 (r_rev - b_t r_SPY)`,
  `b_t` the OLS beta of the reversal on SPY over the 252 sessions before t (at least 60; earlier sessions
  are dropped and SPY is compared on the same sessions). Needs shorting SPY and ~1.5-2x gross: margin and
  shorting, both off.
- **C. Tradable under the existing limits (engine run).** A new strategy `xs_reversal_blend`: on each
  rebalance, 50% of equity split equally over the 9 sector SPDRs (XLB, XLE, XLF, XLI, XLK, XLP, XLU,
  XLV, XLY; 5.56% each, an equal-sector proxy for SPY, since XLC and XLRE are not in the cache) and 50%
  over the reversal's 10 picks (5% each). A market ETF that the 5-session holding limit force-closes is
  bought back at the next session's open (one session out, two extra costs; this is the SPEC's rule
  working as written). Everything else identical to the champion: config `xs_reversal.yaml`, start
  2016-05-02, warm-up 10, seed 7, walk-forward 24 months train / 6 test selecting by Sharpe over lookback
  1/3/5 x hold 1/3/5. Configs `configs/strategies/blend/xs_reversal_blend_sectors.yaml` (1x) and
  `..._2x.yaml` (`costs.multiplier: 2.0`), run with `wf run`.

No other blend weights are tried; all three are reported whatever they show.

**Metrics.** On the same sessions as SPY (tests 2018-05-02..2026-06-18): Sharpe, CAGR, max drawdown,
correlation and beta to SPY. Paired comparison against SPY:
- **Primary (Sharpe test):** the daily difference `r_blend - k r_SPY` with `k = sd(r_blend) / sd(r_SPY)`
  (SPY scaled to the blend's volatility over the sample; its mean is positive exactly when the blend's
  Sharpe is above SPY's). Mean bps a day, naive t, and P(mean <= 0) from a 10-day block bootstrap
  (4,000 samples, seed 0).
- Secondary: the raw daily difference `r_blend - r_SPY`, same statistics.

**Falsification (each blend).** Falsified unless its Sharpe is above SPY's with the primary paired t >= 2
at **both** 1x and 2x costs. Only C can be a tradable result; a pass by A or B alone is a lead that needs
a human change to the limits (and, for B, shorting) before it can be tested as a strategy. Three blends
are tested, so a single t just above 2 is weak evidence; I will say so if it happens.

## Results

**Runs.** Two new walk-forward trials (C): `xs_reversal_blend_sectors` 1x 20261221-034547-32262d64 and 2x
20261221-035054-db6b7bfc (17 windows each, 2,044 sessions, tests 2018-05-02..2026-06-18). A and B are
computed from the stored champion runs 20261218-180105-1c070dc6 (1x) and 20261218-192649-4114df27 (2x); the
C runs' own SPY benchmark matches those runs' SPY on every session (checked). Analysis script:
`docs/research_journal/scripts/2026-12-21-reversal-overlay.py` (run from the repo root); its statistics are those pre-registered above.

| blend | costs | run | Sharpe | SPY same sessions | CAGR | max DD | corr SPY | beta | vol-matched diff bps/day (t, P) | raw diff bps/day (t, P) |
|---|---|---|---|---|---|---|---|---|---|---|
| SPY | 1x | (benchmark) | 0.86 | 0.86 | +15.5% | -33.7% | 1.00 | 1.00 | | |
| champion | 1x | 20261218-180105-1c070dc6 | 0.67 | 0.86 | +17.8% | -55.0% | 0.66 | 1.11 | -2.32 (-0.63, 0.78) | +2.08 (+0.62, 0.25) |
| A 50/50 (analysis) | 1x | from the above | 0.81 | 0.86 | +17.5% | -38.9% | 0.86 | 1.05 | -0.44 (-0.25, 0.62) | +1.04 (+0.62, 0.25) |
| B hedged overlay (analysis) | 1x | from the above | 0.77 | 0.83 | +16.0% | -39.1% | 0.84 | 1.01 | -0.53 (-0.30, 0.64) | +0.67 (+0.39, 0.33) |
| **C sectors 50/50 (engine)** | 1x | 20261221-034547-32262d64 | 0.82 | 0.86 | +16.9% | -36.9% | 0.81 | 0.95 | -0.33 (-0.18, 0.59) | +0.74 (+0.41, 0.34) |
| SPY | 2x | (benchmark) | 0.86 | 0.86 | +15.4% | -33.8% | 1.00 | 1.00 | | |
| champion | 2x | 20261218-192649-4114df27 | 0.71 | 0.86 | +19.0% | -54.2% | 0.65 | 1.09 | -1.78 (-0.49, 0.71) | +2.46 (+0.74, 0.21) |
| A 50/50 (analysis) | 2x | from the above | 0.84 | 0.86 | +18.0% | -37.8% | 0.86 | 1.04 | -0.17 (-0.10, 0.55) | +1.23 (+0.74, 0.21) |
| B hedged overlay (analysis) | 2x | from the above | 0.82 | 0.82 | +17.2% | -39.5% | 0.84 | 1.00 | -0.05 (-0.03, 0.52) | +1.07 (+0.63, 0.26) |
| **C sectors 50/50 (engine)** | 2x | 20261221-035054-db6b7bfc | 0.59 | 0.86 | +11.3% | -42.4% | 0.82 | 0.96 | -2.30 (-1.24, 0.91) | -1.17 (-0.66, 0.76) |

*Added 2026-12-23:* these runs use the old top-100 list, which never settled tickers that stopped trading. In the runs checked that is worth at most 0.02 of Sharpe and changes no verdict (note in [2026-12-19-vol-scaled-reversal](2026-12-19-vol-scaled-reversal.md)).

B uses 1,983 sessions (the first 60 have no beta yet); its SPY column is SPY on those sessions. P is the
share of 4,000 10-day-block bootstrap means at or below zero. C: exposure 0.78 at both costs (the
rebalance's buys are still checked against gross before its sells fill, and a market ETF closed by the
holding limit sits out a session), 7,394 / 7,904 trades, turnover 55 / 71 times a year, costs paid $47k /
$77k on $100k; deflated Sharpe 0.00; the runner's own checks fail beats_benchmark and random_entry. Chosen
lookback/hold per window, 1x: 5/5 5/5 5/5 3/3 1/5 3/5 3/5 1/5 1/5 3/5 5/3 5/5 5/3 3/1 5/3 5/5 1/5.

## Verdict

**Falsified** for all three blends: none has a Sharpe above SPY's at either cost level, and every primary
(vol-matched) paired difference is negative (t -1.24 to -0.03). The premise was wrong in the way that
matters: the reversal is not a diversifier but a levered market bet. Its beta to SPY is 1.09-1.11 and its
correlation 0.65, so its non-market part is mostly noise rather than alpha: hedging out the beta (B) leaves a
residual that adds nothing (vol-matched t -0.30 / -0.03), and mixing it with SPY (A, C) only pulls SPY's
Sharpe down toward the reversal's. The raw differences are positive for A and B (they carry slightly more
than SPY's risk, so they return a little more) but nowhere near significant (t <= 0.74). The tradable
version (C) also pays for itself in turnover: at 2x costs it falls to 0.59, because the 50% sector sleeve is
force-sold and re-bought every 5 sessions by the holding limit.

**Caveats.** A and B are analyses, not tradable results (A needs a passive SPY sleeve exempt from the
position and holding limits; B needs shorting and margin). C uses equal-weight sector SPDRs, not SPY (no XLC
or XLRE in the cache); its correlation with SPY is 0.81, lower than a true SPY sleeve's would be. The
single 2018-2026 sample is a strong bull market, which favours SPY. Three blends were tested; none came
close, so the multiple-testing point is moot.

Registry trial count after both of today's studies: 15,095 rows in `trials` (14,695 before them;
this study's two walk-forwards added 340, the ETF study's trainings 60).

## Decisions

- No champion change, no shadow. The core track's "beat the market with low risk" is not served by the
  reversal in any of these forms: it adds beta and turnover, not a separate return stream.
- Keep `xs_reversal_blend` (small, tested): it is the honest way to test any future "strategy plus a
  market sleeve" idea under the existing limits.
- For a human, only if a market-sleeve idea ever passes as an analysis: a passive SPY (or index) sleeve would
  need its own exemption from `max_position_fraction` and `max_holding_days` in `configs/system.yaml`
  (protected). Nothing here justifies asking for it.
