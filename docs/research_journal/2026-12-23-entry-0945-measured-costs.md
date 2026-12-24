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

**Weaknesses known now.** Entries fill at the last IEX price, one exchange with a few percent of the volume. The table prices an average large stock; the worst losers are more volatile and dearer, so real costs are higher. The opening auction is charged like a quote just after the open, which is probably too harsh and favours 09:45. The new runs differ from the old one in list, prices, costs, parameters and start dates at once; how much each contributes is not measured.
