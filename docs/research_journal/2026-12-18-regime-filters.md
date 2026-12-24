# 2026-12-18: regime filters (meta-filtration)

**Starting point.** The champion (`xs_reversal_long`) beats SPY on Sharpe in walk-forward (0.67, run
20261215-181006-f47869b5) but with a -55% max drawdown; ORB on the core ETFs loses badly after costs
(Sharpe -2.3, run 20261215-182706-d27d4b07). A common claim is that the edge is not in new entry signals but
in *when* to run an existing one: a regime filter that switches a strategy off in bad markets. This study
tests that claim honestly, with a small fixed set of gates chosen before looking at any gated result.

## Pre-registration (written before any gated run)

**Mechanism.** `strategy: gated_<inner>` (`walkforward/strategies/regime_gate.py`) wraps an existing
strategy with a `regime:` block. The gate's state for session d is computed from daily (adjusted) closes up to
session d-1, so it is known before d's open on any bar size. When the gate is off, the strategy opens **no new
exposure** (orders that grow a position are dropped; target weights of flat names are dropped; held names keep
at most their current weight); exits always pass (stops, the strategy's own exits, the end-of-day flatten).
The gate never forces a sale: the reversal strategy is flat within one rebalance (<= 5 sessions), ORB is
flat the same day. While a signal is unknown (warm-up) the gate is on. Gated configs load 300 warm-up sessions
so every test window's gate is defined (a 252-session rank of a 20-day volatility needs 272).
*Added 2026-12-22:* the bars start in January 2016, so the volatility-rank gate (`volrank80`) is unknown, and therefore on, until about February 2017:
in part of the first training windows, never out of sample.

**Gates (8; thresholds are round numbers or a fixed trailing percentile, not tuned).** All are "risk-on"
gates: trade in calm or rising markets.

| id | signal | on when |
|---|---|---|
| trend200 | SPY close vs its 200-day SMA | close > SMA200 |
| trend50 | SPY close vs its 50-day SMA | close > SMA50 |
| vol25 | SPY 20-day realized volatility, annualized | < 25% |
| volrank80 | that volatility's rank in its last 252 sessions | < 80th percentile |
| breadth50 | share of symbols above their 50-day SMA (point-in-time universe members for the reversal; the 15 core ETFs for ORB) | > 50% |
| breadth30 | same | > 30% |
| dd10 | SPY drawdown from its 252-session high | > -10% |
| dd20 | same | > -20% |

**Strategies.** `xs_reversal_long` (champion, daily SIP bars, universe) and `orb_core` (1-minute SIP bars, core
ETFs). `live_model_15m` is left out: its config is live-only (`symbols: members+core` is not point in time,
start 2026-12-17, after the research cutoff) and its research counterpart is a model-label simulation, not an
engine strategy.

**Method.** Walk-forward (`wf run`) with each strategy's own windows and sweep (reversal 24/6 months over
lookback x hold; ORB 24/6 over range minutes), the gate fixed. Every gated run and an ungated baseline at 1x
costs, and again with `costs.multiplier: 2.0` (2x stress), all through the runner and logged in the registry:
(1 + 8) x 2 strategies x 2 cost levels = 36 walk-forward runs. Reported: Sharpe, return, max drawdown, trades,
deflated Sharpe, SPY over the same sessions, the fraction of out-of-sample sessions the gate is on, and
per-year Sharpe gated vs ungated.

**Hypotheses and predictions.**
1. Trend and drawdown gates cut the reversal's drawdown (its worst losses are in sell-offs) at some cost
   in return. Prior against: short-term reversal profits are known to be *larger* in high-volatility
   markets (liquidity provision is paid most in stress), so the volatility gates may hurt it.
2. ORB, a momentum-style intraday entry, does better in calm trending markets; a gate can only help it if
   it turns its losses into gains, not merely by trading less.

**Verdict rules (fixed now).** Against the ungated walk-forward over the same out-of-sample sessions:
- **pass**: 1x Sharpe above the ungated 1x Sharpe *and* 2x Sharpe above the ungated 2x; max drawdown no
  worse; the Sharpe gain survives dropping any single calendar year (leave-one-year-out on the daily returns
  of both); the gate is off on at least 5% of sessions. For a strategy whose ungated Sharpe is negative
  (ORB), pass additionally needs the gated Sharpe > 0 at 1x and 2x (trading less is not an edge).
- **fail**: 1x Sharpe not above the ungated one, or the gain disappears when one year is dropped.
- **inconclusive**: anything in between (e.g. better at 1x but not at 2x, or better Sharpe with worse drawdown).
A pass is an improvement, not a promotion: promotion would still need the deflated Sharpe and forward paper.

## Hurst trade-state filter (Petri Dish): pre-registration

Source: an external, unreviewed write-up ("Petri Dish Theory"), shared by the user second-hand; tested on NQ
futures Renko bars, without costs and with no out-of-sample period stated. Our bars are time bars, so this is
a transfer test. The specification is fixed as written, nothing tuned:
- For each completed trade i, s = entry bar, e = exit bar, N = e - s + 1; in-window I = bars s..e, pre-window
  P = the N bars before s (same symbol). Valid if N >= 12 (their Nmin) and P exists.
- Hurst of a series x_1..x_n: tau_max = floor(n/2), K(tau) = mean |x_{t+tau} - x_t| for tau = 1..tau_max,
  slope of OLS log K on log tau, clipped to [0, 1]. A window's H = mean over the open, high, low and close series.
- X_i = H(I) - H(P). For trade i, j = the last valid trade whose exit is before i's entry, j- the valid one
  before j, mu_j = mean of X over valid trades up to j. A = X_j >= mu_j, U = X_j >= X_j-. Take trade i only in
  state ABOVE_UP (A and U).
- Sequences are per symbol (each symbol is its own instrument, as NQ is in the source).
- Control: take trade i only if the previous completed trade (same symbol, exit before i's entry) won after
  costs (an equity-curve filter): in-trade Hurst may just proxy whether the previous trade trended.
- Run as a **post-hoc diagnostic on the walk-forward trade logs** (not a registry trial): per-state counts,
  mean net bps a trade at 1x and 2x costs (2x: net minus the trade's costs once more), Welch t of ABOVE_UP vs
  the other trades, per-year split. Falsified if ABOVE_UP's mean net bps is not above the other trades' with
  |t| >= 2 at both cost levels, or the sign flips across years. If it passed, it would be built as a gated
  strategy and run as registry trials before any claim.
- Expected problem: the reversal's trades last 1-5 daily bars, below Nmin = 12, so almost none qualify.

## Results (36 walk-forward runs, all in the registry; trial count now 7,597, 4,284 of them from this study)

Out of sample: reversal 2018-05-02..2026-06-18, ORB 2018-01-04..2026-06-18 (research cutoff), costs on (4 bps a
side at 1x; 2x runs use `costs.multiplier: 2.0`). Run ids are `20261218-` + the suffix. "On" is the share of
out-of-sample sessions the gate was on; "LOYO" is the smallest Sharpe gain (gated minus ungated, 1x) left
after dropping any single calendar year, and the year whose removal hurts most. Deflated Sharpe is 0.00 for
every run.

**xs_reversal_long (champion).** SPY over the same sessions: Sharpe 0.86 (0.85 in the 2x runs' window),
+220.8%, max drawdown -33.7%.

| gate | run 1x / 2x | Sharpe 1x | Sharpe 2x | return 1x | max DD 1x | trades | on | LOYO (year) | verdict |
|---|---|---|---|---|---|---|---|---|---|
| none | 180105-1c070dc6 / 192649-4114df27 | 0.67 | 0.71 | +276.5% | -55.0% | 6,053 | 100% | | |
| trend200 | 180404-fab2a9b3 / 193350-a7563bd8 | 0.48 | 0.36 | +111.1% | -44.4% | 5,734 | 80% | -0.38 (2022) | fail |
| trend50 | 180937-796a0f4d / 194230-f0f275d3 | 0.53 | 0.30 | +121.1% | -59.6% | 3,721 | 73% | -0.28 (2025) | fail |
| vol25 | 181927-eca94683 / 194841-4aa78f3e | 0.50 | 0.58 | +119.9% | -47.8% | 4,717 | 89% | -0.28 (2020) | fail |
| **volrank80** | 182956-0ca11a1a / 195426-b6cac663 | **0.88** | **0.92** | +369.6% | **-31.6%** | 6,088 | 79% | +0.14 (2021) | **pass (weak)** |
| breadth50 | 183838-73f73e66 / 200008-c8068f61 | 0.74 | 0.45 | +193.3% | -47.0% | 2,877 | 68% | -0.10 (2022) | fail |
| breadth30 | 184829-11c92dd2 / 200842-c84f668c | 0.42 | 0.35 | +85.8% | -45.2% | 4,150 | 88% | -0.56 (2022) | fail |
| dd10 | 190540-078c2542 / 201646-b2fb3a40 | 0.56 | 0.43 | +146.9% | -48.1% | 3,166 | 84% | -0.24 (2022) | fail |
| dd20 | 191603-74aef558 / 202114-7694791c | 0.52 | 0.33 | +149.3% | -57.9% | 4,607 | 97% | -0.25 (2022) | fail |

Per-year Sharpe, ungated vs volrank80 (1x): 2018 0.41 / 1.51, 2019 1.21 / 1.47, 2020 0.70 / 1.15, 2021 1.00 /
1.49, 2022 -1.31 / -1.38, 2023 1.99 / 1.50, 2024 1.66 / 1.40, 2025 0.22 / -0.03, 2026 (to June) 2.56 / 2.44.
At 2x: better in 2018, 2020, 2021 (2020: 1.91 vs 0.45), worse in 2019 and 2023-2025; LOYO +0.02 (dropping 2020).
Paired block bootstrap (20-day blocks, 2,000 draws) of the Sharpe difference: +0.20, P(gain <= 0) = 0.23 at 1x,
0.29 at 2x; every other gate's gain is negative except breadth50's +0.06 (P 0.45). Its max drawdown (-31.6%,
-28.4% at 2x) is the clearest improvement: the ungated drawdown bottoms on 2022-11-09.

**orb_core.** SPY Sharpe 0.81 over the same sessions.

| gate | run 1x / 2x | Sharpe 1x | Sharpe 2x | return 1x | max DD 1x | trades | on | verdict |
|---|---|---|---|---|---|---|---|---|
| none | 180211-5602ee48 / 181809-300ec905 | -2.30 | -4.77 | -74.4% | -74.6% | 17,738 | 100% | |
| trend200 | 182100-05c5e614 / 182821-392dcc09 | -2.86 | -5.96 | -67.7% | -68.0% | 15,026 | 81% | fail |
| trend50 | 182845-14598bd2 / 184318-6f9439b8 | -2.75 | -5.92 | -62.1% | -62.4% | 13,100 | 72% | fail |
| vol25 | 190007-123f545e / 190100-1c6d14db | -2.74 | -5.74 | -69.3% | -69.6% | 15,534 | 89% | fail |
| volrank80 | 190810-998afc20 / 190810-55db0883 | -2.23 | -5.05 | -61.2% | -61.5% | 14,540 | 77% | fail |
| breadth50 | 192553-fee35b28 / 194458-e14baa54 | -2.73 | -5.86 | -63.4% | -63.7% | 13,660 | 71% | fail |
| breadth30 | 194512-8abe97b5 / 194930-589061e4 | -2.78 | -5.99 | -67.4% | -67.7% | 15,274 | 80% | fail |
| dd10 | 194930-03fd664a / 195908-5896fca7 | -2.97 | -6.09 | -69.1% | -69.4% | 15,129 | 84% | fail |
| dd20 | 201143-aa9007bd / 201207-afa47d69 | -2.43 | -5.07 | -73.4% | -73.6% | 16,953 | 97% | fail |

Every gated ORB still loses in every year (per-year Sharpe -0.4 to -6.2); the smaller losses come only from
trading less.

**Verdicts.**
1. *Hypothesis 1 (trend and drawdown gates cut the reversal's drawdown at some cost in return): falsified.*
   trend200, trend50, dd10 and dd20 all lower the Sharpe (0.48-0.56 vs 0.67) and the return (+111-149% vs
   +277%); the drawdown improves only for trend200 and dd10 (-44%, -48%) and gets worse for trend50 and dd20.
   The reversal earns its best rebounds right after sell-offs, which is exactly when these gates are off.
   breadth50 looks better at 1x (0.74) but the gain comes from skipping 2022 (it vanishes when 2022 is
   dropped) and reverses at 2x (0.45 vs 0.71): it is the "skipped one crash window" case.
2. *The volatility prior was half right.* The absolute volatility gate (vol25: off above 25%) hurts, as the
   liquidity-provision story predicts. The ranked one (volrank80: off when SPY's 20-day volatility is in the top
   fifth of its trailing year) is the only gate that passes the pre-registered rules: higher Sharpe at 1x and
   2x, a much smaller drawdown, the gain survives dropping any single year, and it is off 21% of sessions.
   But: the gain is concentrated in 2018-2021 and the gated strategy trails the ungated one in each of
   2022-2025; the bootstrap puts only ~77% probability on any improvement; one pass among 8 gates (16 with
   ORB) is about what chance alone produces; deflated Sharpe is 0 and its Sharpe (0.88) only equals SPY's
   (0.86). **Weak pass: a lead worth a forward look, not an edge and not a promotion candidate.**
   *Added 2026-12-22:* the 0.88 was measured on the old top-100 list and at one start date, so it must not be compared with the
   champion's restated 0.43 (cleaned list, 15 start dates); the re-test is 2026-12-22-volatility-gate-clean-list.
   *Added 2026-12-23:* the re-test failed: +0.09 on average (0.15 needed), 0.69 against 0.59 for the champion alone on the same data. The 0.43 is outdated.
   *Added 2026-12-23:* Runs on the old top-100 list never settled tickers that stopped trading; at least 77 of 271 stored runs carry such a position. The largest case is Support.com: holders got 0.115 Greenidge shares, 58% below the last close, and 53 runs never booked that loss. Booked on 2021-09-15, it lowers the Sharpe by at most 0.02: champion 0.67 to 0.66, volrank80 0.88 to 0.86, volrank80_half 0.86 to 0.85, SPY 0.86. No verdict changes. This is an estimate from stored runs: only this loss was subtracted, and later trades were not rerun.
3. *Hypothesis 2 (a gate helps ORB): falsified.* No gate turns ORB's losses into gains at either cost level.
4. *A methodological caution.* Gated and ungated results differ even in years when a gate was on all year
   (e.g. trend200 in 2021: on 100%, Sharpe 0.49 vs 1.00): the gate changes which parameters win each training
   window, so part of every difference above is walk-forward selection noise, not the gate's own effect.
   This is why the single-year and bootstrap checks matter more than the headline Sharpe.

**What this means for the meta-filtration claim.** On our two existing strategies, simple regime gates mostly
remove good days along with bad ones. Of 16 fixed gates, none rescues a losing strategy and one improves the
winning one by an amount that the statistics cannot separate from luck. The cheapest honest next step is a
forward record (shadow, no orders) of `xs_reversal_long_volrank80` if a challenger slot frees up; nothing here
justifies changing the champion.

## Hurst trade-state filter (Petri Dish): results

Post-hoc diagnostic on the ungated walk-forward trade logs (`python -m walkforward.research.trade_state
<run_id>`), **not registry trials** (it re-labels existing trades; nothing is re-simulated). Net bps are per
trade on entry value; 2x subtracts each trade's costs once more.

**xs_reversal_long (run 20261218-180105-1c070dc6): untestable.** All 6,053 trades last 2-6 daily bars (entry
bar to exit bar), below Nmin = 12, so no trade is valid and every state is UNKNOWN. The method needs trades
of at least 12 bars; on daily bars that is a 2-3 week hold this strategy never makes.

**orb_core (run 20261218-180211-5602ee48): falsified.** 17,518 of 17,738 trades qualify (median 274 one-minute
bars a trade).

| state | trades | net bps 1x | net bps 2x | Welch t vs rest (1x / 2x) |
|---|---|---|---|---|
| ABOVE_UP (taken) | 6,609 | -7.2 | -16.0 | +0.89 / +0.86 |
| ABOVE_DOWN | 2,074 | -5.6 | -14.5 | +1.70 / +1.66 |
| BELOW_UP | 2,238 | -9.6 | -18.4 | -1.43 / -1.37 |
| BELOW_DOWN | 6,787 | -8.5 | -17.3 | -1.07 / -1.03 |
| UNKNOWN | 30 | +1.0 | -10.5 | |
| all | 17,738 | -7.8 | -16.6 | |

ABOVE_UP trades lose about as much as the rest (-7.2 vs -8.1 bps, t 0.9, below the pre-registered |t| >= 2).
By year they are a little better in 7 of 9 (2019, 2021-2026; by 0.2-9 bps) and clearly worse in 2018 and
2020 (-14.6 vs -6.5, -13.7 vs -8.7): a small, unstable difference that never comes near making ORB profitable.
Taking only ABOVE_UP would keep 37% of the trades and still lose 7 bps on each.

**Control (previous trade won).** ORB: trades after a winner do *worse* (-9.3 bps vs -6.7 after a loser,
t -2.6 at 1x, -2.5 at 2x), so the equity-curve filter would hurt; the reversal shows the same (15 vs 58 bps,
t -2.35). Both are post-hoc observations on one trade log each, consistent with mean reversion in the
strategies' own results; not acted on.

**Conclusion.** On time bars, with costs and out of sample, the in-trade-minus-pre-trade Hurst state carries no
information about ORB's next trade, and it can't be computed for the daily reversal at all. The source's
results (NQ Renko bars, no costs, no stated out-of-sample period) don't transfer. Not built as a gated
strategy (it failed the diagnostic that was the condition for doing so).
