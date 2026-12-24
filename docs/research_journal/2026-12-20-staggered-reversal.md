# 2026-12-20: staggered (overlapping sub-portfolio) reversal

## Hypothesis
Run the champion's signal (worst `n_long` by `lookback_sessions` return) as `hold_sessions` overlapping
sub-portfolios, one re-picked every session, instead of one rebalance every `hold_sessions` sessions.
Why it might work: the champion's result depends on its rebalance phase (Sharpe 0.67 vs 0.58 between warm-ups
10 and 300, journal 2026-12-19-vol-scaled-reversal) and it is under-invested; averaging phases should remove
the noise and might lift the Sharpe through diversification over entry days.

## Falsification (pre-registered)
Walk-forward Sharpe (same sweep, same windows) not above the champion's ~0.67 at 1x, or below SPY, or
not positive at 2x costs. Any one of these falsifies it.

## Implementation
`walkforward/strategies/xs_reversal_staggered.py` (new strategy, long only; the champion code is untouched),
configs `xs_reversal_staggered{,_2x}.yaml`, tests with a hand-computed blend and a truncation (no lookahead) test.

## Trials (2 walk-forward runs, each a full sweep inside)
| config | run id | Sharpe | return | max DD | trades |
|---|---|---|---|---|---|
| xs_reversal_staggered (1x) | 20261220-130147-d33f9d27 | 0.45 | +114% (SPY +221%, Sharpe 0.86) | -49% | 21,446 |
| xs_reversal_staggered_2x | 20261220-130619-75174406 | 0.30 | +46% | -55% | 23,155 |

DSR 0.00; fails beats_benchmark, deflated_sharpe, bootstrap, random_entry, profit_concentration.

*Added 2026-12-24:* a known engine error touches the 2x run: after a split a fraction of a share was never sold, so one stock couldn't be bought again for the last 19 sessions of one test window. The effect on returns was not measured. The verdict stays, as far as can be judged; the runs aren't repeated, because that would add trials for a failed idea.

## Result
Falsified. Sharpe 0.45 at 1x vs the champion's ~0.67, with a deeper drawdown. Trade count (21k) shows the
cost: re-picking every session churns names between tranches (costs paid ~69k at 1x, 108k at 2x), so the
smoothing of phase noise is paid for in turnover. I did not isolate the cause further (e.g. a no-churn
variant that only replaces a tranche's names when they leave the bottom-N); the walk-forward may also have
selected shorter holds in some windows.

## Decision
Do not promote; no holdout candidate. The phase-noise question remains open: a cheaper test would average
the champion's results over several warm-up offsets (analysis only, no extra turnover) rather than trade
overlapping books.
