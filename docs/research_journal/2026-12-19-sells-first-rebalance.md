# 2026-12-19: sells-first rebalance (netting a rebalance's sells before checking gross)

**Starting point.** The delayed-entry study (`2026-12-19-delayed-reversal-entry.md`) found that the champion
`xs_reversal_long` runs only ~70% invested (exposure 0.68 in its walk-forward, run 20261218-180105-1c070dc6)
although it targets 10 names at 10% each. A human-approved engine change (engine and live risk are protected
paths; approved for this task only) adds an opt-in fix, and this study measures what it is worth.

## Mechanism (confirmed by unit tests before any real-data run)

1. **Gross room before the sells.** `walkforward/engine/backtest.py` `_check_order` measured a buy's
   gross-exposure room against the *current* portfolio (`max_gross_exposure * equity -
   portfolio.gross_exposure()`), i.e. before the same rebalance's sells fill. Fully invested, a rotation
   that sells A and buys B of the same size gets B rejected ("order exceeds limits"); partly invested, the
   buys are trimmed in symbol order. The broker already fills sells before buys at the next bar, but the buy
   was cut at the decision. Unit test: `test_rebalance_buys_are_rejected_before_the_sells_fill_by_default`
   (A and C at 50% each; rotating A into B leaves B at 0 and $50k idle).
2. **Holding limit with hold 5.** A position filled at the open of session s+1 after a rebalance on close s
   is, at the next rebalance (close of s+5), 5 sessions old at the next session, so the engine's holding
   limit (`max_holding_days: 5`, SPEC §4) force-closes it at that open. The strategy sees the name already at
   its target and sends nothing (or a resize that `_close` cancels), so a re-picked name is sold and stays in
   cash for the whole next cycle. This is the SPEC's 5-day maximum, not a bug, and this study does not
   change it; it matters only in windows where the walk-forward picks hold 5.
3. **Paper does the same.** `walkforward/live/risk.py` counts every held share in gross until its sell fills,
   so on a fully invested account a rebalance's buys are vetoed ("gross") while its sells are still working.
   *Corrected 2026-12-23:* not the same. The backtest checks each purchase alone and trims it; paper adds them up and refuses
   whole orders, so it is invested less (about 55% against 74% on average at 3/3).
   *Added 2026-12-23:* with a full book both rules swing between full and empty from one rebalance to the next; only
   `net_pending_sells` is free of it. The champion's 0.48 at 3/3 below and its later reference (0.59) carry some of
   this; what it does to the return isn't measured. The verdict is unchanged.

## The change (opt-in, default off)

- **Engine:** `portfolio.net_pending_sells: true` (run config `portfolio:` override; pydantic,
  `PortfolioConfig`; left out of dumps when off, so every existing strategy version and resolved-config hash
  is unchanged). Long-only (rejected with shorting on). At the decision, the batch's orders that reduce
  exposure are checked first and, with pending orders, count as filled; each buy's gross room is measured
  against that projected portfolio, consumed in decision order. At the fill, buys may only spend
  `min(cash, max_gross * equity - gross)` (before that bar's fills) plus what the bar's filled sells raise
  (the broker already adds sell proceeds before buying): a sell that does not fill (halt, missing bar,
  volume cap) frees nothing, so gross never exceeds the cap.
- **Paper risk:** `risk.net_pending_sells: true` (sleeve `RiskLimits`, default off, left out of dumps): a
  long's working sells for the same session count as filled in the gross check. Not switched on anywhere.

## Pre-registration (written before any real-data run of this study)

**Hypothesis.** With sells-first the champion's rebalances stay near fully invested (average invested
fraction at rebalance fills rises from ~0.7 to > 0.9 in windows that hold 1 or 3; hold-5 windows still lose
re-picked names to the holding limit), and its walk-forward Sharpe rises. Prediction for the size: CAGR and
volatility rise roughly with exposure; Sharpe is invariant to idle cash, and the buys that get dropped are
the later picks in symbol order (unrelated to the signal), so a Sharpe gain needs diversification (10 names
instead of ~7) or a different parameter choice per window. The prior is therefore a small Sharpe change and
a larger CAGR change.

**Variants (fixed, no tuning).** The champion config `configs/strategies/xs_reversal.yaml` unchanged except
`portfolio: {net_pending_sells: true}`:
- `rebalance/xs_reversal_long_sellsfirst.yaml` (1x costs)
- `rebalance/xs_reversal_long_sellsfirst_2x.yaml` (`costs.multiplier: 2.0`)

Same start (2016-05-02), warm-up (10 sessions), seed, walk-forward (24 months train / 6 months test, select
by Sharpe) and sweep (lookback 1/3/5 x hold 1/3/5), so the comparison is like for like (warm-up alone moves
the reversal's Sharpe by 0.1-0.25). Tests 2018-05-02..2026-06-18 (research cutoff).

**Baselines.** The champion's walk-forward at 1x (20261218-180105-1c070dc6) and 2x
(20261218-192649-4114df27), same windows and warm-up. One more run: the champion at 1x on this branch's
code (flag off) must reproduce 20261218-180105-1c070dc6 exactly (same final equity and daily equity);
otherwise stop and explain.

**Metric and pass bar (same as the repo's other studies).** Paired daily return difference (sells-first
minus champion, same sessions of the stitched out-of-sample equity): mean bps a day, naive t, and P(mean <= 0)
from a 10-day block bootstrap (4,000 samples). **Pass** = Sharpe higher than the champion's with paired
t >= 2 at 1x, **and** the 2x run's Sharpe still above the champion's 2x Sharpe. Also reported: Sharpe, CAGR,
max drawdown, exposure, trades, average invested fraction at rebalance fills (1 - cash/equity at the close
of every session with a strategy buy fill, rebuilt from each test window's fills), windows' chosen
parameters, deflated Sharpe and the registry trial count.

**Decision rule.** Pass: propose (for a human) switching the champion to sells-first in research and
turning on `risk.net_pending_sells` for the paper sleeve together with a runner change that sends a
rebalance's sells before its buys (`walkforward/live/runner.py`, not part of this change). Fail: keep both
flags off; the measurement of what under-investment costs is still recorded.

## Results

All walk-forward, tests 2018-05-02..2026-06-18 (17 windows, 2,044 sessions), warm-up 10, costs on.

**Reproduction.** The champion on this branch's code with the flag off (20261219-042436-24b1f803) matches
20261218-180105-1c070dc6 exactly: same 6,053 trades, final equity 376,495.02, zero daily equity difference.
So the default path is unchanged, and the stored 2x run is a valid baseline.

| run | costs | id | Sharpe | CAGR | max DD | exposure | invested at rebalance fills | trades | deflated |
|---|---|---|---|---|---|---|---|---|---|
| champion | 1x | 20261218-180105-1c070dc6 | 0.67 | +17.8% | -55.0% | 0.68 | 0.75 | 6,053 | 0.00 |
| sells-first | 1x | 20261219-042754-b8f3bc0b | 0.55 | +14.4% | -65.3% | 0.87 | 0.92 | 4,197 | 0.00 |
| champion | 2x | 20261218-192649-4114df27 | 0.71 | +19.0% | -54.2% | 0.69 | 0.76 | 4,360 | 0.00 |
| sells-first | 2x | 20261219-043138-5f5556a0 | 0.50 | +12.0% | -62.8% | 0.86 | 0.89 | 3,690 | 0.00 |

SPY over the same sessions: Sharpe 0.86, CAGR +15.5%, max DD -33.7%. Invested fraction = 1 - cash/equity at
the close, rebuilt from each test window's fills (it matches the runner's exposure metric to 0.003).

*Added 2026-12-23:* Runs on the old top-100 list never settled tickers that stopped trading; at least 77 of 271 stored runs carry such a position. The largest case is Support.com: holders got 0.115 Greenidge shares, 58% below the last close, and 53 runs never booked that loss. Booked on 2021-09-15, it lowers the Sharpe by at most 0.02: champion 0.67 to 0.66, volrank80 0.88 to 0.86, volrank80_half 0.86 to 0.85, SPY 0.86. No verdict changes. This is an estimate from stored runs: only this loss was subtracted, and later trades were not rerun.

Paired daily return differences (same 2,043 sessions; t naive; P from a 10-day block bootstrap, 4,000
samples):

| comparison | mean bps/day | t | P(mean <= 0) |
|---|---|---|---|
| sells-first - champion, 1x | -0.66 | -0.23 | 0.61 |
| sells-first - champion, 2x | -1.90 | -0.67 | 0.75 |

Invested fraction at rebalance fills by the hold the window chose (1x):

| hold | champion: windows, invested | sells-first: windows, invested |
|---|---|---|
| 1 | 4, 0.76 | 1, 0.98 |
| 3 | 3, 0.89 | 2, 0.99 |
| 5 | 10, 0.66 | 14, 0.87 |

Chosen (lookback/hold) per window, 1x: champion 5/5 1/1 5/5 5/1 1/5 3/5 3/5 3/5 1/5 3/3 5/3 5/5 5/3 5/1 3/1
1/5 1/5; sells-first 5/5 5/5 5/5 5/5 1/5 3/5 3/1 1/5 1/5 3/5 3/5 5/5 5/3 5/3 3/5 5/5 1/5.

Per year (1x): champion 2018 +4.5%, 2019 +16.8%, 2020 +23.5%, 2021 +34.2%, 2022 -42.6%, 2023 +46.9%,
2024 +49.5%, 2025 +1.2%, 2026 +45.9%; sells-first -0.6%, +20.0%, +35.5%, -2.4%, -29.0%, +15.6%, +29.6%,
+54.7%, +14.6%.

**Post hoc (not pre-registered, not part of the verdict): fixed parameters.** The paper sleeve trades the
config's fixed lookback 3 / hold 3, not the walk-forward's choice, so the same pair was run as `wf backtest`
(2016-05-02..2026-06-18, in sample, no selection): champion 20261219-043606-670c3b17 Sharpe 0.48, CAGR +9.8%,
max DD -48.4%, exposure 0.70; sells-first 20261219-043708-20875bcb Sharpe 0.69, CAGR +19.1%, max DD -45.6%,
exposure 0.96. Paired +3.97 bps/day, t 1.72, block-bootstrap P 0.046. Net P&L at 2x costs 163k vs 217k (both
pass cost stress), one-bar delay and parameter plateau pass for both.

## Verdict

**Falsified** by the pre-registered rule: in the walk-forward, sells-first lowers the Sharpe at both cost
levels (0.55 vs 0.67 at 1x, 0.50 vs 0.71 at 2x), the paired difference is slightly negative and nowhere near
significant (t -0.23 / -0.67), and max drawdown is deeper (-65% vs -55%). The fix works mechanically
(invested at rebalance fills 0.75 -> 0.92; 0.98-0.99 in hold 1 and 3 windows, 0.87 with hold 5, where the
holding limit still sells re-picked names), but more exposure did not buy a better risk-adjusted return out
of sample. Most of the difference is the parameter choice: with sells-first, training windows favour hold 5
(14 of 17 windows vs 10), which is exactly the setting the holding limit still hurts. The gap is not one
episode: sells-first trails in 2021, 2023, 2024 and 2026 and leads in 2019, 2020, 2022 and 2025.

At fixed 3/3 (post hoc, in sample) sells-first looks better (Sharpe 0.69 vs 0.48, t 1.72): a lead only, and
the honest reading is that the champion's measured edge depends on how idle cash interacts with parameter
selection, not that sells-first is an improvement. Nothing beats SPY; deflated Sharpe 0 everywhere.
Registry trial count after this study: 14,156 (counted trials; 5 runs added by this study).

## Decisions

- No champion change. Both flags stay off: `portfolio.net_pending_sells` (engine) and
  `risk.net_pending_sells` (paper); paper deployment is unchanged.
- Keep the opt-in engine and risk flags (tested; default path reproduces exactly). Any future rebalancing
  strategy can be judged with and without them.
- **For a human, before ever turning on the paper flag:** `walkforward/live/runner.py` `submit_pending`
  sends stored orders in creation order (symbol order), so a buy sent before its rebalance's sells would
  still see them as unsent; the runner would have to send sells first. With opening-auction orders a sell
  that doesn't fill while its buy does would leave the account over 1x gross for the day (buying power is
  still checked). Not changed here (`walkforward/live/runner.py` was outside the approved scope).
- The hold-5 interaction (a re-picked name is force-closed by the 5-day limit and sits in cash for a cycle)
  is the SPEC's rule working as written; a strategy-side fix (e.g. dropping hold 5 from the sweep, or the
  strategy re-entering names the limit closed) would be a separate pre-registered study.
