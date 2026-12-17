# 2026-12-17: LightGBM on the daily labels

**Hypothesis.** Trees find nonlinear structure in daily_v1 features that ridge missed (ridge_3d IC -0.0027,
ridge_5d IC -0.0059), giving a positive out-of-sample rank IC and a Sharpe beyond the champion
(xs_reversal_long, 0.67) and SPY (0.81).

**Falsification.** Out-of-sample IC not significantly positive (t < 2), or Sharpe at 2x costs below SPY /
champion. Either one kills it.

**Trials (2).** Walk-forward, 24-month train / 6-month test, long-only top 10.

| model | registry id | IC (t) | Sharpe 1x | 2x | return 1x | maxDD | trades |
|---|---|---|---|---|---|---|---|
| lgbm_3d | lgbm_3d-20261217-193429-636c96f3 | -0.0047 (-1.0) | 0.40 | 0.25 | +86.5% | -63% | 4,375 |
| lgbm_5d | lgbm_5d-20261217-193447-5b99be51 | -0.0136 (-2.7) | 0.44 | 0.35 | +110.8% | -66% | 3,085 |

SPY Sharpe over the same period: 0.81. Deflated Sharpe 0.00 for both.

**Result.** Falsified. The IC is negative (significantly so for 5d), so the Sharpe is long-only market beta
with a worse drawdown than SPY, not ranking skill. Trees did not rescue the daily labels.

**Decision.** Drop daily-label LightGBM. No holdout candidate. The ranking signal remains in the 15-minute
model, where the open problem is cost and execution, not model class.
