# 2026-12-20: scaled-exit label (half out at 15 minutes, half at 30)

## Hypothesis
The 15-minute lean model ranks best (IC +0.019) but almost never clears the 16 bps entry bar at 8 bps
costs; the 30-minute model is monotone in its tail but realizes only ~30-45% of its prediction
(journal 2026-12-17-cost-edge). Training on the mean of the two net labels is a real, tradable target:
one entry, half the position exits at the 15-minute close, half at 30 (one round-trip cost on each
half, so one cost in total). The averaged target should be less noisy than the 30-minute one and keep
more of the 15-minute ranking, so more of the edge survives costs. This is the backlog's "ensemble the
15- and 30-minute predictions" idea in its simplest form: one model on the averaged label.

## Falsification (pre-registered)
Walk-forward Sharpe at 1x and at 2x of the 8 bps cost not above **both** references, rerun on the same
windows (ridge_15m_lean, ridge_30m_lean), or below SPY. Either falsifies it.

## Implementation
`labels.forward_returns.BLENDED_LABELS` / `blend_labels` (the label is NaN unless every part exists;
it ends with the 30-minute exit, so the symbol is occupied until the last slice is out); `label:
15m30m` in `ModelConfig`; `wf train` derives it from the stored 15- and 30-minute columns at load
time. Tests: hand-computed blend, and a truncation test (bars up to the 30-minute exit give the same
label; one bar short gives none). Not wired into the forward shadow (`models/forward.py`) or the live
model strategy (which rejects it explicitly): research only unless it earns more.
The clone had no 30-minute label sidecar; I rebuilt it with `wf features labels --horizon 30m`
(not a trial).

## Trials (3 `wf train` runs, 20 walk-forward windows each, 12-month train / 3-month test)
Out of sample 2021-07-27..2026-06-16, 1,228 sessions; SPY Sharpe 0.80. Rules: predicted gross above
2x cost, 10 positions of 10%. Both references reproduce their 2026-12-16/17 numbers exactly.

| model | run id | IC (t) | trades | avg net | Sharpe 1x | 1.5x | 2x | return 1x | max DD |
|---|---|---|---|---|---|---|---|---|---|
| ridge_15m_lean (ref) | 20261221-010552-15cc7844 | +0.0192 (15.5) | 20 | +9.1 bps | 0.10 | 0.06 | 0.01 | +0.2% | -0.6% |
| ridge_30m_lean (ref) | 20261221-012334-2b7b429c | +0.0118 (7.6) | 105 | +26.3 bps | 0.34 | 0.29 | 0.24 | +2.7% | -2.7% |
| **ridge_15m30m_lean** | 20261221-012544-5559bbce | +0.0166 (11.0) | 18 | +10.3 bps | 0.08 | 0.05 | 0.02 | +0.2% | -0.8% |

Deflated Sharpe 0.00 for all.

## Cost curves (diagnostic, `wf costs breakeven`, not trials)
Sharpe (trades) when the same out-of-sample predictions are re-priced at a cheaper round trip:

| cost | 15m | 30m | 15m/30m blend |
|---|---|---|---|
| 2 bps | **0.72** (19,014) | 0.15 (30,590) | 0.31 (21,367) |
| 3 bps | 0.27 (5,269) | 0.09 (12,236) | **0.52** (6,932) |
| 4 bps | **0.57** (1,454) | 0.23 (5,008) | 0.33 (2,246) |
| 6 bps | -0.43 (142) | **0.41** (767) | 0.04 (218) |
| 8 bps | 0.10 (20) | **0.34** (105) | 0.08 (18) |

## Result
Falsified. At the research cost (and at 2x) the blend is below the 30-minute model and no better than
the 15-minute one: averaging the targets shrinks the predictions' spread, so even fewer rows clear a
2x-cost bar (18 trades). Its IC sits between the two references, as an average should; nothing is
gained beyond that. On the cost curve it wins only at 3 bps, where the 15-minute model's own curve dips
(0.27 between 0.72 and 0.57), so I read that as noise in the 15-minute curve, not an edge of the blend.

## Decision
No candidate. Keep the label code (small, tested) for the remaining ensemble variant, which this
doesn't test: agree-to-trade (enter only when both separately trained models clear their bars), which
keeps the 30-minute model's tail instead of averaging it away.
