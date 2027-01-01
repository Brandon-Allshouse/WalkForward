# 2026-12-23: the leaderboard's first place, the reversal bought at 09:45, at measured costs

**Question.** `xs_reversal_entry_0945` leads the research leaderboard with a Sharpe of 0.99 (`2026-12-19-delayed-reversal-entry`). That run used the old top-100 list, prices since corrected, a flat 4 bps a side, one start date, and parameters chosen per window. Its gain over the opening entry was mostly more money invested. What is left on the corrected list, at costs measured by time of day, averaged over start dates and with both versions equally invested?

This is a re-measurement of a finished study, not a search for a new edge.

## Pre-registration (committed before any run)

**Runs.** `configs/strategies/entry_clean/`, 15 `wf backtest`s, fixed parameters, no sweep: the ten worst 3-session returns in `us_broad:large`, held 3 sessions, `net_pending_sells` on (sales make room for purchases, so the opening entry isn't under-invested). Costs: `configs/costs/us_stocks_intraday.yaml` (for $50 to $200 stocks 7 bps a side until 09:45, then 5). Sales go out at the open in both versions.
A 3-session cycle has exactly three start dates; warm-ups of 10, 11 and 12 sessions cover them all.

| Runs | Entry | Sessions | Costs |
|---|---|---|---|
| `late_w10..12`, and `_2x` | 09:45 | 2020-07-27 to 2026-06-18 | 1x, 2x |
| `open_w10..12`, and `_2x` | the open (control) | same | 1x, 2x |
| `late_2022_w10..12` | 09:45 | 2022-07-27 to 2026-06-18, the leaderboard's | 1x |

**Count and calculate.** About 80 rebalances a year. The old difference had a standard error of 4.2 bps a day over 977 sessions, so about 3.4 over these 1,480: seen with 80% power at t 2 is 9.6 bps a day. Expected: a price about 8 bps lower at 09:45 and 2 bps less cost, each once in three sessions, so about 3 to 4 bps a day. **A pass isn't expected and a small true gain can't be shown.**
The runs are worth their trials for the level instead: 0.99 is quoted at the top of every weekly digest, and a fall in Sharpe of the size expected is visible whatever its cause.

**Verdicts, each on the average of the three start dates:**
1. *Does the lead stand?* Yes only if on the leaderboard's sessions the Sharpe at 1x is at least SPY's, and over all sessions the Sharpe is at least SPY's at 1x and positive at 2x.
2. *Is 09:45 the better entry?* Yes only if 09:45 less the open is above zero with t >= 2 at 1x (Newey-West, 5 lags), above zero at 2x, and above zero at 1x in both halves.

**Expected.** Both no: a Sharpe of 0.5 to 0.8 on the leaderboard's sessions against about 1.1 for SPY.

**Added after the first 1x results, before the runs it describes** (so exploration, not part of the verdicts): on two of the three start dates 09:45 was ahead by 2.0 bps a day (t 2.46), more significant than expected. The table charges the open more, so part of that is the charge. Six more runs, `*_flat_*`, give both entries the same flat 4 bps a side.
If the difference there has t below 2, the better entry rests on what the opening auction is assumed to cost.

## Results (2026-12-23)

Averages of the three start dates, the range in brackets; the registry runs are at the end.

| | Sharpe 1x | Sharpe 2x | Return a year 1x | Largest fall 1x, daily closes |
|---|---|---|---|---|
| **09:45, all sessions** | 0.57 (0.46 to 0.68) | 0.25 (0.15 to 0.36) | +15.5% | -52.8% |
| Open, all sessions | 0.46 (0.44 to 0.50) | 0.12 (0.10 to 0.16) | +11.0% | -56.5% |
| SPY, all sessions | 1.01 | 1.01 | +16.9% | -24.5% |
| **09:45, the leaderboard's sessions** | 0.86 (0.80 to 0.96) | not run | +26.8% | -29.4% |
| SPY, the leaderboard's sessions | 1.14 | | +18.8% | -18.7% |

09:45 less the open, bps a day (Newey-West t):

| | All 1,482 sessions | Earlier half | Later half |
|---|---|---|---|
| Measured costs, 1x | **+1.38 (2.04)** | +2.06 (2.01) | +0.70 (0.79) |
| Measured costs, 2x | +1.89 (2.79) | +2.38 (2.29) | +1.40 (1.62) |
| *Follow-up: the same flat 4 bps a side for both* | *+0.53 (0.77)* | *+1.36 (1.31)* | *-0.30 (-0.34)* |

1. **Does the lead stand? No.** On its own sessions the Sharpe is 0.86, not 0.99, against SPY's 1.14; over all sessions it is 0.57 against 1.01, though positive at 2x. All 15 runs fail the random-entry check: none beat 95% of 500 draws of random dates in the same stocks. Beta is about 1.5, so the high return a year on the leaderboard's sessions is market exposure in rising years.
2. **Is 09:45 the better entry? Yes by the rule, but only because of what the open is charged.** All three conditions hold, the first barely (t 2.04). At the same flat spread the gain is 0.53 bps a day (t 0.77) and negative since about July 2023. That isn't quite the gain before costs: the engine also charges for order size (5 bps for each percentage point above 1% of the bar's volume, which is the whole day's at the open and one minute's at 09:45). Before all costs it would be about +0.87 bps a day (t about 1.3), worked out from the 1x and 2x runs, not measured, and still below 2. The table charges the opening auction like a quote just after the open, and that is an assumption: nobody has measured what our own orders pay there.
   The same happened to the close as a fill (`2026-12-22-champion-at-the-close`).

- **My planning was off:** the difference was far less noisy than assumed (standard error 0.7 bps a day, not 3.4), because the old study compared books with different amounts invested. The true gain in price is also smaller than its 8 bps an entry suggested: 0.53 a day is about 1.6 bps a rebalance.
- One start date alone would have misled: 09:45 scores 0.46 to 0.68 over all sessions depending on it.

*Note of 2026-12-31:* the 0.86 and the leaderboard's 0.99 are also on different stocks: the copy of the data used for this run leaves out closed days of reserved companies (SPEC 9.4), the leaderboard's run had them. How much of the gap comes from that wasn't measured. The verdict rests on the distance to SPY.

**Decision.** The leaderboard's first place is not a lead: quote 0.86 and 0.57 beside SPY's 1.14 and 1.01 instead of 0.99. No holdout candidate, no shadow. The entry time stays open only as a question about our own opening fills: if the paper champion's purchases at the open turn out to cost clearly more than 5 bps a side, 09:45 is the cheaper choice. That needs fills, not another backtest.

**Runs** (21 trials; the registry counts 32,478). Start dates in the order 10, 11, 12:
- 09:45, 1x: 20261224-011940-b1168921, -012300-15d46427, -012615-bc05fd69; 2x: -013850-311c9e20, -013850-60c6d4d9, -013855-e90d1822; flat: -014250-9e8d9f60, -014300-4e879e09, -014409-36a710f5
- Open, 1x: 20261224-012929-0e9161fb, -013244-469959c1, -013606-2aa16c2d; 2x: -013857-fc1a6f64, -014119-8b4daf4c, -014303-fcc9bdcc; flat: -014606-da08d879, -014733-58fe07df, -014733-35cb9577
- 09:45 from 2022-07-27: 20261224-013504-b5ef9f71, -013504-245ccb16, -013512-37631369 (the last one reproduced exactly)

The runs were started from the checkout of `agent/2026-12-23-explained-losers`, whose strategy and engine code for these runs is the same as here; this branch's rules and configs were committed before them (bc5c144, the follow-up in the next commit).

**Weaknesses known before the runs.** Entries fill at the last IEX price, one exchange with a few percent of the volume. The table prices an average large stock; the worst losers are more volatile and dearer, so real costs are higher. The opening auction is charged like a quote just after the open, which is probably too harsh and favours 09:45. The new runs differ from the old one in list, prices, costs, parameters and start dates at once; how much each contributes is not measured.
