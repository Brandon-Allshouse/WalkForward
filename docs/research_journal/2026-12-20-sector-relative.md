# 2026-12-20: sector-relative returns (family J) for the lean intraday ranker

## Hypothesis
Family H (a stock's return relative to SPY) carries about half of the lean 15-minute model's IC
(ablation 2026-12-16: +0.006, t 10.9). A stock's move relative to its *own sector ETF* is a purer
idiosyncratic move (sector-wide news and flows removed), so its short-horizon reversal should be
stronger and add IC. This is the backlog's family J in the per-stock form it asks for (a market-wide
value can't move a linear cross-sectional ranking; a stock-minus-its-sector value can).

## Falsification (pre-registered)
On the same store, windows and rows, with vs without J (`wf features ablate`):
1. The paired daily IC gain of J is not positive with t >= 2 (the repo's rule when trades < 100), or
2. Sharpe at 1x or 2x of the 8 bps cost is lower with J.
Robustness: the same ablation at the 30-minute horizon. If J's gain doesn't carry to 30 minutes, it is
not a robust improvement.

## Implementation
`walkforward/features/cross_asset.py`: `ret_15m_vs_sector`, `ret_60m_vs_sector`,
`ret_session_vs_sector` (cross-sectional; each row against its sector ETF's row at the same
timestamp; NaN if the ETF has no row then; unmapped symbols against SPY). Sector map:
`configs/events/relative_gaps.yaml` (shared with the relative-gap scan). **Not point-in-time**:
today's GICS sectors over the whole history (known 2023-03 reclassifications listed in the YAML), and
no XLC/XLRE bars, so those names fall back to SPY. The feature hash covers the functions' source, not
the YAML: editing the map won't version the store (a known gap, noted for a follow-up).
Feature set `intraday_lean_j` (families A, H, I, J; 27 features), built to the research cutoff
(2026-06-18): 4,216,849 rows (v1's 2026-12-16 build ends 2026-06-16: +5,750 rows). Tests: hand-computed
values (mapped, unmapped, ETF vs itself, missing ETF row) and a truncation test.

## Trials (2 ablations = 4 `wf train` runs, 20 walk-forward windows each)
Out of sample 2021-07-27..2026-06-18, 1,230 sessions; SPY Sharpe 0.80. Rules: predicted gross above
2x cost, 10 positions of 10%; costs 8 bps round trip (1x), stress 2x.

| model | run id | IC (t) | trades | avg net | Sharpe 1x | 1.5x | 2x |
|---|---|---|---|---|---|---|---|
| 15m with J | 20261221-015049-7a233021 | +0.0202 (16.5) | 26 | +12.5 bps | 0.16 | 0.10 | 0.05 |
| 15m without J | 20261221-015441-e61b5eeb | +0.0192 (15.5) | 20 | +9.1 bps | 0.10 | 0.05 | 0.01 |
| 30m with J | 20261221-021134-f6296ef1 | +0.0126 (8.4) | 130 | +2.9 bps | 0.04 | -0.01 | -0.07 |
| 30m without J | 20261221-021516-2441f66e | +0.0118 (7.6) | 107 | +22.5 bps | 0.29 | 0.24 | 0.19 |

Ablation verdicts: 15m KEEP by paired IC (gain +0.0009, t 2.4); 30m DROP by Sharpe (gain +0.0008,
t 1.8). The without-J runs reproduce the v1 lean models (identical 15m numbers; 30m 0.29 vs 0.34 on the
older store, the difference being the two extra sessions and rows). Deflated Sharpe 0.00 for all.

Cost curve (diagnostic, `wf costs breakeven`, 15m): with J vs without, Sharpe 0.77 vs 0.67 at 2 bps,
0.19 vs 0.25 at 3, 0.61 vs 0.57 at 4, -0.49 vs -0.43 at 6.

## Result
**Mostly falsified.** At 15 minutes J passes the pre-registered test, narrowly. The robustness check
fails: at 30 minutes the IC gain is the same size but not significant, and the trades get much worse
(the 30-minute model's ~100 tail trades are fragile: a slightly different ranking replaces +22.5 bps
trades with +2.9 bps ones). The consistent part is a small IC gain (+0.0008-0.0009 at both horizons,
about 5%). It doesn't turn into a trading improvement at research costs, and at 15 minutes the
Sharpe "gain" rests on 26 vs 20 trades. All of it is far below SPY. The static sector map also biases it
slightly in its favour.

## Decision
No holdout candidate; don't swap J into the live shadows. Keep the features (small, tested) as an input
for a future IC-driven model at cheap execution (2-4 bps, where the cost curve is the only place J
looks better). Before any further use: a point-in-time sector source, XLC/XLRE bars, and the map in
the feature hash.
