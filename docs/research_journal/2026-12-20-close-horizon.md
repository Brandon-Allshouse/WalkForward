# 2026-12-20: intraday ranking to the close (longer hold, same cost)

## Hypothesis
The lean 15-minute families (A price action, H relative, I regime) rank stocks with IC +0.019 at 15
minutes, but the realized gross edge (2-7 bps a trade) is below the 8 bps round trip (journal
2026-12-17-cost-edge). Holding from the decision to the session's close (hours instead of minutes)
has a much larger gross move per trade at the same single round-trip cost. If part of the ranking
persists to the close, more of it survives costs.

## Falsification (pre-registered)
Out-of-sample IC not positive (t < 2), or walk-forward Sharpe at 1x not above ridge_15m_lean's rerun
(0.10), or not positive at 2x costs, or below SPY. Any one falsifies it. Ablation: the same label with
all families (`ridge_close`), since trend/volatility features might matter over hours.

## Trials (3 `wf train` runs, 20 walk-forward windows each, 12-month train / 3-month test)
Out of sample 2021-07-27..2026-06-16, 1,228 sessions, SPY Sharpe 0.80 over the same sessions. Costs
8 bps round trip (1x), stress at 2x. Rules: predicted gross above 2x cost, 10 positions of 10%.

| model | run id | IC (t) | trades | avg net/trade | Sharpe 1x | 2x | return 1x | max DD |
|---|---|---|---|---|---|---|---|---|
| ridge_15m_lean (reference rerun) | 20261221-010552-15cc7844 | +0.0192 (15.5) | 20 | +9.1 bps | 0.10 | 0.01 | +0.2% | -0.6% |
| ridge_close_lean | 20261221-011020-37afc122 | -0.0019 (-0.5) | 7,711 | -6.3 bps | -0.41 | -0.93 | -47.1% | -60.7% |
| ridge_close (all families) | 20261221-011739-7d07bb02 | -0.0008 (-0.2) | 9,464 | -10.5 bps | -0.77 | -1.35 | -69.0% | -73.8% |

Deflated Sharpe 0.00 for all. The reference rerun reproduces the 2026-12-16 numbers exactly.

## Result
Falsified on every criterion. The ranking is gone by the close: IC is zero with either feature set, and
the trades the model takes (thousands, because the overconfident predictions clear the 16 bps bar
easily) lose 6-10 bps each after costs. The 15-minute signal decays between 30 minutes (IC +0.012)
and 60 minutes (+0.007), and nothing of it is left at the close. Adding the other families makes it
worse, not better.

## Decision
No candidate. Don't revisit hold-to-close ranking on these bar-only features. Longer intraday holds
only make sense with a different signal (events, overnight), not this one. Note: the predicted
magnitudes are unreliable at long horizons (thousands of trades clear a 2x-cost bar while IC is zero),
so a model's trade count is not evidence of a signal.
