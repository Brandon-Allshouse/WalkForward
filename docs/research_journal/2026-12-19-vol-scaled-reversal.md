# 2026-12-19: volatility-scaled exposure and in-sample gate selection for the reversal

**Starting point.** In the regime-filter study (`2026-12-18-regime-filters.md`) only one of 8 fixed gates
helped the champion `xs_reversal_long`: `volrank80` (no new exposure while SPY's 20-day realized volatility
is in the top fifth of its trailing year), Sharpe 0.88 vs 0.67, max drawdown -32% vs -55%, but weakly: the gain
sits in 2018-2021, it trails in 2022-2025, paired bootstrap P(no gain) 0.23. The literature on short-term
reversal says the opposite: reversal profits *rise* with volatility (liquidity providers are paid more in
stress). This study tests both directions with exposure scaling instead of on/off switching, and tests the
honest form of "pick the best filter": choosing the gate inside each training window.

## Pre-registration (written before any run of this study)

**Mechanism.** The regime gate (`walkforward/strategies/regime_gate.py`) gets three new, optional fields;
left unset, every existing gated config behaves (and hashes) exactly as before:
- `mode: switch | ramp | target_vol` (default `switch`, today's behavior).
- `low_gross` (default 0): the exposure multiplier at the low end. In `switch` mode it is the multiplier while
  the gate is off; 0 keeps today's rule (no new exposure, held names capped at their current weight, exits
  pass), a value above 0 scales the strategy's target weights instead. In `ramp` mode it is the multiplier
  at signal value 0: multiplier = low_gross + (1 - low_gross) x value, value clipped to [0, 1]. In
  `target_vol` mode it is a floor: multiplier = max(low_gross, min(1, median / vol)), where vol is
  `symbol`'s `window`-day realized volatility and median is that volatility's median over its last
  `rank_window` sessions (the "typical" level, so the target is not a chosen number).
- `invert` (default false): swaps the gate's on/off direction (`switch`) or uses 1 - value (`ramp`).
- `regime: null` (new) means ungated, so a walk-forward sweep can choose between gated and ungated.

The multiplier for session d comes from SPY's closes up to d-1 (lagged one session, as the gate). It applies
to target weights when the strategy rebalances (xs_reversal: every `hold_sessions`); positions are not resized
between rebalances. The account is cash, long only, gross capped at 1x (`portfolio.max_gross_exposure: 1.0`,
`shorting_enabled: false`), so every multiplier is in [0, 1]: scaling can only reduce exposure. Scaling an
order-list strategy (ORB) is refused, since its exits are sized to the entry.

**Fixed for every variant:** SPY, 20-day realized volatility (annualized), its rank in the last 252 sessions,
`xs_reversal_long`'s windows (24/6 months) and sweep (lookback {1, 3, 5} x hold {1, 3, 5}), 300 warm-up
sessions (as the gated runs of the earlier study), costs on.

**Study A: volatility-scaled exposure (5 variants).** Thresholds are the median or the earlier 80th percentile.

| id | literature direction | rule |
|---|---|---|
| A1 `invvol50` | trade more in stress | inverted gate: new exposure only when vol rank >= 0.5 (off below the median) |
| A2 `volstep50` | trade more in stress | gross 0.5x when vol rank < 0.5, 1x at or above |
| A3 `volramp` | trade more in stress | gross 0.5 + 0.5 x vol rank (continuous, 0.5x to 1x) |
| A4 `targetvol` | de-risk in stress | gross min(1, median_252(vol20) / vol20): 1x in calm, scaled down above the typical level |
| A5 `volrank80_half` | de-risk in stress | volrank80 scaled, not switched: gross 0.5x when vol rank >= 0.8 |

**Study B: gate selection inside the walk-forward (2 variants).** The gate becomes a swept parameter: each
training window picks (gate, lookback, hold) jointly by in-sample Sharpe, and trades the next 6-month test
window with it. No engine or runner change (the sweep already does this).
- B1 `select_vr80`: regime in {none, volrank80} (18 grid points a window).
- B2 `select_all`: regime in {none, volrank80, A1, A2, A3, A4, A5} (63 grid points). The candidate set is
  fixed now, before any A result: selecting among them is in-sample only, so it is honest.

**Control.** `ungated_w300`: the gated strategy with `regime: null`, 300 warm-up sessions. It differs from the
champion only by the warm-up length, which shifts the rebalance phase and the training windows' data; it
measures how much of any difference is that noise.

**Runs.** 8 walk-forward runs (A1-A5, B1, B2, control), each at 1x and 2x costs (`costs.multiplier: 2.0`) =
16 `wf run`s, one at a time, all in the registry. The ungated baseline is the champion's existing walk-forward
(runs 20261218-180105-1c070dc6 at 1x, 20261218-192649-4114df27 at 2x), volrank80 the earlier gated runs.

**Reported per variant:** Sharpe at 1x and 2x, total return, max drawdown, trades, deflated Sharpe, the
per-year Sharpe, LOYO (smallest Sharpe gain left after dropping any one calendar year, 1x), the paired block
bootstrap of the Sharpe gain vs ungated (20-day blocks, 2,000 draws, seed 7, same out-of-sample days), and
exposure (mean gross, share of sessions with a multiplier below 1). B: which regime each window chose.

**Diagnostic (not a trial).** To resolve the literature conflict directly: the ungated walk-forward's daily
returns split by the lagged SPY vol-rank bucket (< 0.5, 0.5-0.8, >= 0.8): mean, volatility and Sharpe per
bucket, raw and net of market beta (residual on SPY's same-day return, beta estimated over the whole period;
a description, not a signal). The literature's claim is about the reversal premium (market neutral); a
long-only basket of losers also carries more market beta in stress.

**Hypotheses.**
1. (Literature) A1-A3 raise the Sharpe vs ungated: the reversal pays more when volatility is high.
2. (Earlier result) If volrank80 was real, A4 and A5 keep part of its drawdown cut with a smaller Sharpe cost
   in 2022-2025, since they keep trading in stress.
3. B1 / B2 beat the ungated champion out of sample. Prior against: gates that win in-sample on 24 months
   are chosen for the regime that just ended.

**Verdict rules (fixed now), against the ungated champion over the same out-of-sample sessions:**
- **pass**: Sharpe above ungated at 1x *and* 2x; max drawdown no worse; LOYO gain > 0; bootstrap
  P(gain <= 0) <= 0.10 at 1x; also above the `ungated_w300` control at 1x; exposure below 1x on >= 5% of
  sessions (for A) or a gated regime chosen in >= 1 window (for B).
- **weak lead**: Sharpe above ungated at 1x and 2x and LOYO > 0, but bootstrap P > 0.10, or drawdown worse,
  or not above the control.
- **fail**: Sharpe not above ungated at 1x, or LOYO <= 0.
A pass is an improvement worth a forward shadow, not a promotion (deflated Sharpe and forward paper still rule).

## Results (16 walk-forward runs, all in the registry; 4,862 trials from this study, trial count now 13,626)

Out of sample 2018-05-02..2026-06-18 (research cutoff), costs on (2x runs: `costs.multiplier: 2.0`). Run ids
are `2026121x-` + the suffix shown (1x / 2x). SPY over the same sessions: Sharpe 0.86 (0.85), +220.8%, max
drawdown -33.7%. Deflated Sharpe is 0.00 for every run. "Mult" is the mean exposure multiplier over the
out-of-sample sessions and the share of sessions below 1x; "exp." the run's mean gross exposure. LOYO and
the bootstrap are against the ungated champion at 1x (P = P(gain <= 0)); "vs ctrl" is the Sharpe gain over
the `ungated_w300` control at 1x / 2x.

| variant | runs 1x / 2x | Sharpe 1x | Sharpe 2x | return 1x | max DD 1x / 2x | trades | mult (below 1x) | exp. | LOYO (year) | P boot 1x / 2x | vs ctrl | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ungated (champion) | 18-180105-1c070dc6 / 18-192649-4114df27 | 0.67 | 0.71 | +276.5% | -55.0% / -54.2% | 6,053 | 1.00 (0%) | 0.68 | | | | |
| volrank80 (earlier study) | 18-182956-0ca11a1a / 18-195426-b6cac663 | 0.88 | 0.92 | +369.6% | -31.6% / -28.4% | 6,088 | 0.79 (21%) | 0.55 | +0.14 (2021) | 0.26 / 0.29 | +0.30 / +0.46 | (weak pass) |
| control `ungated_w300` | 18-225641-76cb67ff / 18-230014-143d139c | 0.58 | 0.46 | +190.7% | -54.8% / -53.7% | 5,149 | 1.00 (0%) | 0.69 | -0.16 (2018) | 0.75 / 0.95 | | (control) |
| A1 `invvol50` | 18-230356-85518fb1 / 18-231243-5c4abdbb | 0.37 | 0.31 | +65.6% | -47.9% / -52.2% | 4,499 | 0.49 (51%) | 0.34 | -0.52 (2020) | 0.86 / 0.92 | -0.21 / -0.14 | **fail** |
| A2 `volstep50` | 18-232135-a1941b6c / 18-233116-6520e2dc | 0.58 | 0.58 | +173.9% | -53.0% / -54.3% | 5,499 | 0.74 (51%) | 0.56 | -0.17 (2020) | 0.68 / 0.73 | +0.00 / +0.12 | **fail** |
| A3 `volramp` | 18-234042-c9e8d6e0 / 18-234911-f44d2a43 | 0.64 | 0.49 | +217.5% | -59.5% / -62.0% | 4,688 | 0.74 (97%) | 0.63 | -0.23 (2025) | 0.53 / 0.83 | +0.07 / +0.04 | **fail** |
| A4 `targetvol` | 18-235755-9f5bac83 / 19-000644-3b1be1fc | 0.61 | 0.46 | +179.4% | -53.9% / -56.7% | 4,811 | 0.85 (49%) | 0.67 | -0.24 (2022) | 0.53 / 0.81 | +0.04 / +0.01 | **fail** |
| A5 `volrank80_half` | 19-001523-1922d663 / 19-002431-f8d83256 | **0.86** | **0.90** | +419.5% | -44.3% / -42.8% | 5,025 | 0.90 (21%) | 0.68 | +0.03 (2022) | 0.23 / 0.24 | +0.28 / +0.45 | **weak lead** |
| B1 `select_vr80` | 19-003303-31b8901f / 19-004834-80505d16 | 0.82 | 0.70 | +330.5% | -34.2% / -28.4% | 6,429 | chosen 11/17 | 0.58 | +0.07 (2021) | 0.32 / 0.53 | +0.24 / +0.24 | **inconclusive** (2x below) |
| B2 `select_all` | 19-010350-986faa76 / 19-015809-97f4f8ff | 0.84 | 0.63 | +307.0% | -38.6% / -52.4% | 3,848 | gated 17/17 | 0.44 | +0.05 (2020) | 0.28 / 0.61 | +0.26 / +0.18 | **inconclusive** (2x below) |

*Added 2026-12-23:* Runs on the old top-100 list never settled tickers that stopped trading; at least 77 of 271 stored runs carry such a position. The largest case is Support.com: holders got 0.115 Greenidge shares, 58% below the last close, and 53 runs never booked that loss. Booked on 2021-09-15, it lowers the Sharpe by at most 0.02: champion 0.67 to 0.66, volrank80 0.88 to 0.86, volrank80_half 0.86 to 0.85, SPY 0.86. No verdict changes. This is an estimate from stored runs: only this loss was subtracted, and later trades were not rerun.

Per-year Sharpe (1x):

| | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (to June) |
|---|---|---|---|---|---|---|---|---|---|
| SPY | -0.27 | 2.26 | 0.69 | 2.01 | -0.71 | 1.86 | 1.83 | 0.94 | 1.54 |
| ungated (champion) | 0.41 | 1.21 | 0.70 | 1.00 | -1.31 | 1.99 | 1.66 | 0.22 | 2.56 |
| control `ungated_w300` | 1.58 | 1.27 | 0.77 | 1.13 | -1.37 | 1.26 | 0.63 | 0.22 | 2.56 |
| volrank80 | 1.51 | 1.47 | 1.15 | 1.49 | -1.38 | 1.50 | 1.40 | -0.03 | 2.44 |
| A1 invvol50 | -0.61 | -0.19 | 1.23 | -0.21 | -0.27 | 1.41 | 0.61 | 0.52 | 1.06 |
| A2 volstep50 | 1.30 | 1.39 | 0.93 | 1.12 | -1.27 | 1.68 | 1.00 | 0.10 | 2.15 |
| A3 volramp | 0.55 | 1.77 | 1.01 | 0.12 | -0.70 | 1.74 | 0.85 | 1.37 | 1.07 |
| A4 targetvol | 1.27 | 1.42 | 0.81 | 0.02 | -0.33 | 1.22 | 0.99 | 0.63 | 1.70 |
| A5 volrank80_half | 1.32 | 1.88 | 0.99 | 0.29 | -0.35 | 1.18 | 1.56 | 0.25 | 3.48 |
| B1 select_vr80 | 1.51 | 1.47 | 0.95 | 1.49 | -1.38 | 1.55 | 0.80 | 0.22 | 2.56 |
| B2 select_all | 1.09 | 1.66 | 1.42 | 1.82 | -0.77 | 1.76 | 0.99 | 0.52 | 1.90 |

**Study B choices (1x).** B1 picked volrank80 in 11 of 17 windows: every window from 2018-05 to 2023-05
except 2020-05, then mostly ungated from 2023-11 (5 of the last 6). B2 picked a gate in every window and
moved around: targetvol, volrank80_half, volrank80, volramp, then invvol50 in 6 of the last 11 windows
(2021-05 onward) and volstep50 in 3. At 2x B2 chooses a different gate in 7 of 17 windows, the sign that the
in-sample ranking is mostly noise.

**Diagnostic: the ungated champion's daily returns by the lagged SPY vol-rank bucket** (market beta 1.11
over the whole period; residual = return - 1.11 x SPY's same-day return):

| vol rank | share of sessions | mean bps/day | ann. vol | Sharpe | beta in bucket | SPY Sharpe | residual bps/day | residual Sharpe |
|---|---|---|---|---|---|---|---|---|
| < 0.5 | 51% | +9.5 | 26% | 0.91 | 1.08 | 0.93 | +4.4 | +0.49 |
| 0.5-0.8 | 28% | +10.0 | 27% | 0.94 | 0.92 | 1.52 | -1.2 | -0.13 |
| >= 0.8 | 21% | +3.9 | 47% | 0.21 | 1.20 | 0.49 | -2.7 | -0.24 |

## Verdicts

1. **Hypothesis 1 (literature: the reversal pays more in high volatility): falsified on our data.** All three
   "trade more in stress" variants lower the Sharpe (A1 0.37, A2 0.58, A3 0.64 vs 0.67) and fail. The
   diagnostic shows why: in the top fifth of volatility the champion earns *less* per day (+3.9 vs +9.5 bps) at
   almost twice the volatility, its beta rises to 1.2, and its market-neutral residual is negative (-2.7 bps a
   day); the residual is positive only in calm markets. The literature's result is for a market-neutral,
   long-short reversal premium, mostly in smaller and less liquid stocks and older samples. Our strategy is
   a long-only basket of 10 large, liquid losers: in stress it is mostly levered market beta, and in
   2018-2026 the liquidity-provision premium of these names did not rise with volatility. The conflict
   resolves as "different strategy, different sample", not as evidence against the literature.
2. **Hypothesis 2 (scaling down in stress keeps the volrank80 drawdown cut at less cost): partly confirmed,
   only for the tail.** A5 (half gross in the top fifth) keeps volrank80's Sharpe (0.86 / 0.90) with a smaller
   drawdown cut (-44% vs -32% switched off, -55% ungated) and loses less in 2022 (-0.35 vs -1.38), but
   bootstrap P(no gain) is 0.23 (0.11 vs the control): a **weak lead**, not a pass. Continuous de-risking (A4
   target vol) fails (0.61): what helps is cutting the extreme-volatility tail, not scaling to a vol target.
3. **Hypothesis 3 (selecting the gate in-sample beats the champion): not supported.** B1 and B2 beat the
   champion at 1x (0.82, 0.84) but not at 2x (0.70, 0.63 vs 0.71): **inconclusive** under the fixed rules
   (between weak lead and fail). The selection is unstable (B2 hops between six gates; 1x and 2x choose
   differently), and B1's 2024-2026 choices (mostly ungated) show the in-sample winner follows the last regime.
4. **The control changes the reading of the earlier study.** The same ungated strategy with 300 instead of 10
   warm-up sessions scores 0.58 / 0.46 instead of 0.67 / 0.71, and single years move by up to 1.2 Sharpe points
   (2018: 1.58 vs 0.41; 2024: 0.63 vs 1.66). The only difference is the rebalance phase (every 1-5 sessions,
   counted from the first loaded bar) and so which parameters win each training window. So: volrank80's 2018
   "gain" over the champion is almost all phase noise (the control has it too), while against the control (same
   phase) volrank80 gains +0.30 / +0.46 and A5 +0.28 / +0.45 (bootstrap P 0.14 / 0.11): the vol-tail
   de-risking effect is more consistent than the earlier per-year table suggested, but still not significant,
   and with deflated Sharpe 0 and two looks at the same idea. Any future comparison of a gated and an ungated
   reversal must use the same warm-up (or several phases averaged).

**Forward shadow.** Nothing passes; nothing justifies replacing a challenger slot (`overnight_shadow`,
`ridge_15m_lean_shadow`, `ridge_30m_lean_shadow`). If a slot frees up, the best candidate from the regime work
is now `xs_reversal_long_volrank80_half` (same Sharpe as volrank80, never switches off, so it keeps earning in
stress rebounds) or `xs_reversal_long_volrank80`; no champion change.
