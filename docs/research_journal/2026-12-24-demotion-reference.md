# 2026-12-24: the champion's demotion reference when sales are counted first

**Status: run once on 2026-12-24, 18:26 ET; result below. Not in use yet.** A measurement for the paper account, not a new chance for the strategy.

## Why

The champion is demoted if its paper return falls below the 5th percentile of its backtest (SPEC §8.3). Its paper sleeve will buy after the morning's sales (`buy_after_sells`), so its book no longer swings between full and empty.
The stored backtest swings (2026-12-19-sells-first-rebalance, corrections of 2026-12-23), so its losses are those of a book that is often empty. A fuller book moves more, both ways. The reference should buy the way the account does.

## Pre-registration (written before the run)

- **One run,** `configs/strategies/rebalance/xs_reversal_long_demotion.yaml`: the champion's parameters (3 sessions back, 10 names, held 3 sessions), the top-100 list its paper sleeve trades (`universe`; a run on `us_broad:large` is refused as its reference), 2016-05-02 to 2026-06-18, warm-up 10, seed 7, 1x costs, `net_pending_sells`, no sweep and no walk-forward.
  One counted trial. `wf backtest` adds a run at 2x costs and one with a delay as diagnostics; they aren't counted and decide nothing.
- **When:** only after the deployment and after the table of tickers that stopped trading is rebuilt.
- **Known when written, so not blind:** the same rules with sales counted first were run on the same list on 2026-12-19 (`20261219-043708-20875bcb`: Sharpe 0.69, largest loss -46%, SPY 0.90; the default rule had 0.48 and -48%). That study failed, and this run can't reopen it. With the script below, the stored runs of that day give:

  | Purchases | Run | Invested | Days under 25% | Floor after 10 / 21 / 63 / 252 sessions |
  |---|---|---|---|---|
  | sales counted first | `20261219-043708-20875bcb` | 90% | 0% | -9.8 / -13.5 / -20.3 / -30.5% |
  | default, the reference used until now | `20261219-043606-670c3b17` | 63% | 29% | -7.6 / -10.8 / -17.6 / -27.8% |

  Invested is counted at purchase prices; the runs' own exposure figure is 96% and 70%.

  So the floor will probably be 2 to 3 points lower, because a full book moves more. The rule keeps its 5th percentile, but the champion may lose more before it applies. The 15% limit on the largest loss doesn't move and will more often decide first.
  **So this change makes a demotion by the floor less likely than keeping the old reference.** In a resampling of the two stored runs, a full book without any fault falls below the old floors in 6 to 9% of cases instead of 5%. That is the reason for the change, not a wish to keep the champion.
  The 15% limit stays the sharper one: the same full book loses more than that at some point in about 39% of 63-session and 91% of one-year stretches.
- **Reported, whatever comes out:** Sharpe, return and largest loss at 1x and 2x beside SPY; the average share invested and the share of days under 25% invested (from the stored trades, at purchase prices); and the floor (5th percentile) and median after 10, 21, 42, 63, 126 and 252 sessions, beside those of the reference used until now
  (`scripts/2026-12-24-demotion-reference.py`).

**What happens for any result**

| Result | Consequence |
|---|---|
| Better than the old reference, even better than SPY | Used as the reference. No pass, no lead, no promotion, no new test of the strategy |
| Worse, even a loss over the whole period | Used as the reference all the same. The floor is then lower and a demotion less likely; that is said in the result. Whether the champion should stay is a question for the owner |
| Floors nearly the same | Used all the same: it is the run that buys like the account |
| The run is faulty: it stops with an error, a `warning:` about stale holdings, under 252 daily returns or dates other than those above | Not used. The fault is found and corrected first, then the same config runs once more; both runs stay in the registry and are named here. An unwelcome result is not a fault |

*Used* means: its run ID is entered in `paper.promotion.demotion_runs` in the same deployment that switches on `buy_after_sells`, not before and not without it. If the switch isn't turned on, today's reference stays, whatever this run shows. After that it changes only if the way the account buys changes again.

No parameter, date, list or threshold is changed after the result, and no second variant is run. The demotion rule itself (5th percentile, 15% largest loss, 10 sessions) stays.

**Limits.** This list lacks 0.85% of its places (docs/broad_universe.md), like the paper sleeve's. The run buys at the open, paper from 09:31, and paper misses names more than 3% above the last close. The champion's paper sessions before the switch were traded by the old rule and are still counted.

**Added 2026-12-24, before the run: a known error of the engine that this run will contain.** After a split that isn't a whole number (3:2, small stock dividends, most reverse splits) a whole-share run can keep a fraction of a share that is never sold, and it then can't buy that stock again.
On the top-100 list 8 such splits in 5 companies fall into 2016 to June 2026; by chance the champion would hold about one of them. The two stored runs in the table above and the 15 runs behind today's 0.59 don't have the error, by their stored trades. If this run has it, the effect is small (estimated, not measured): up to about 0.05 of Sharpe, and 0.1 to 0.2 points of a floor of about -20%.
The fix changes old results and comes in a change of its own. If it is merged and deployed before the run, the run uses it, because the paper account doesn't have this block; otherwise the run goes ahead without it. **The error is no reason for a second run.**

## Result

**Run once, 2026-12-24, 18:26 ET, run `20261224-232633-8982885f`:** valid, so it becomes the reference, but only when the switch `buy_after_sells` is turned on. Until then nothing changes on paper.
Rules committed before the run (bdf7dc0, note on the split error in 429fdf7, its wording changed in 5996e7c, both before the run). It ran with the deployed version 791ee63 (the run itself stores no commit, because the image has no git), after the deployment and after the table of tickers that stopped trading was rebuilt.

**Floor and median of the paper return**

| Sessions | Floor, new | Floor, old reference | Difference, points | Median, new | Median, old |
|---|---|---|---|---|---|
| 10 | -10.2% | -7.6% | -2.6 | +1.0% | +0.5% |
| 21 | -14.1% | -10.8% | -3.3 | +1.6% | +0.6% |
| 42 | -19.5% | -15.1% | -4.4 | +2.9% | +1.2% |
| 63 | -21.2% | -17.6% | -3.7 | +4.3% | +1.7% |
| 126 | -27.0% | -22.4% | -4.6 | +8.8% | +4.8% |
| 252 | -32.7% | -27.8% | -4.9 | +18.7% | +9.1% |

Old reference: `20261219-043606-670c3b17`. The differences are taken before rounding.

- **The floor is 2.6 to 4.9 points lower, more than the 2 to 3 expected.** That guess came from the stored run of 2026-12-19 with the same purchase rule; the new floors are 0.4 to 2.2 points below that run's. Why wasn't examined.
- **So a demotion by the floor becomes less likely.** The 15% limit on the largest loss stays as it is. From 25 sessions on it always comes first (with the old floor from 42 on): a loss of more than 15% since the start is also a fall of more than 15%.
- **Invested** (at purchase prices): 95% on average, under 25% on 0% of days. The old reference: 63% and 29%.

**The strategy itself: no pass, no lead, no new test**

| 2016-05-02 to 2026-06-18 | 1x costs | 2x costs | One session later | SPY |
|---|---|---|---|---|
| Sharpe | 0.69 | 0.52 | 0.74 | 0.89 |
| Total return | +513.6% | +239.0% | +624.1% | +325.1% |
| A year | +19.7% | not stored | not stored | +15.4% |
| Largest loss | -49.0% | -52.5% | -46.2% | -33.7% |

- 7,898 trades, $118,645 of costs on $100,000 at the start.
- **It loses to SPY for its risk, and it doesn't beat random entries:** $501,842 of trade profit against $960,768 needed (the 95th percentile of 500 random draws of dates in the same stocks). It beat 56% of the draws. The other five checks passed.
- **The higher Sharpe than the old reference's 0.48 is no evidence for anything.** The same rule already had 0.69 on 2026-12-19, and that study failed. The run was an exploration with no main test, so it can't be a pass.
- The higher total return than SPY's comes with twice SPY's ups and downs (34.8% a year against 17.8%).

**Is the run valid?** Yes, by the list above: no error, no warning about stale holdings, 2,547 daily returns, the dates as fixed.
The known split error isn't in it: three splits fell on stocks it held, none left a fraction of a share (counted in the stored trades).

**What follows,** as written beforehand: its ID goes into `paper.promotion.demotion_runs` in the deployment that switches on `buy_after_sells` (planned for Saturday 2027-01-02), not before and not without it. If the switch stays off, today's reference stays. It isn't run again.

**Amended on 2026-12-27: only the date changes.** The deployment with the switch is now planned for Saturday 2027-01-16 instead of 2027-01-02, because a version with repairs only is installed first (planned for 2027-01-12). Because this reference lowers the champion's demotion floor by 2.6 to 4.9 points, the owner was asked on 2026-12-27, and left the decision to Claude; decided the same day: it goes in as planned. If the owner objects before then, the switch stays off and today's reference stays. No purchase with the switch had been made and no result of it seen when the date changed. The run and the rules above are the same; the looks at the switch are in [progress](../progress.md), "Purchases that wait for the morning's sales".

**Added on the evening of 2026-12-27: the switch is open again.** Whether it comes on 2027-01-16 is decided by Thu 2027-01-14 ([why](../ideas_backlog.md#the-demotion-rule-removes-healthy-strategies-too)). If it doesn't, today's reference stays. The run and its rules are unchanged.

**Added on 2026-12-29: the switch was decided against on 2026-12-28, so this run isn't used as the reference.** By the rule above today's reference stays. The condition for the switch, 7 of 8 sales complete by 09:35 on 2026-12-28, was missed with 2 of 8 ([outcome](../progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)). The run and its rules are unchanged.

One counted trial; the registry counts 32,479. The runs at 2x costs and one session later are diagnostics and aren't counted.

**Added 2026-12-25: made before the correction of wrong dividends, and not rerun.** Alpaca lists some dividends twice, two of them of stocks while in the top 100: GE's of 2021-06-25 and a reserved company's. By arithmetic the run could have gained at most about 5 bps once from the two. Its stored trades show that it held neither stock on that day. Whether corrected signals would have changed a choice of stocks isn't known. The reference stays valid: the desk reads the stored daily results and doesn't compare data hashes ([progress](../progress.md), "Dividends that Alpaca lists wrongly").
