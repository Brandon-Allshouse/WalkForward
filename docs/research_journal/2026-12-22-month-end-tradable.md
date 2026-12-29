# 2026-12-22: the month-end trade in a form the paper system can run

**Question.** The month-end switch needs SPY held without a break and a sale at the month's last close. The system sells every position after five sessions and its daily sleeves trade only at the open; with the holding limit the engine gives
a Sharpe of 0.91 against SPY's 0.89 (measured today with walkforward/strategies/month_end_switch.py, one minute before the close for the exit). Is there a version that respects both?

## Pre-registration (written 2026-12-22 15:44:53 ET, before any number below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 16 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

Decision as before: at the close with four sessions left, the month's loser so far of SPY and TLT. 2002-07-30 to 2026-06-18, daily opens and closes with dividends, all trades at opens.

- **V1. Loser only.** Buy the loser at the next open, sell at the first open of the next month (held over four nights). Cash otherwise, earning nothing. Inside every limit but the size cap.
- **V2. SPY otherwise.** SPY always, TLT in those days when SPY is the winner. Breaks the holding limit: it shows what the exit at the open costs.
- **V3. AGGRESSIVE.** V1 with the three-times funds UPRO and TMF (from 2009-06-26), the signal still from SPY and TLT.

**Costs a side:** SPY 1 bp, TLT 2, UPRO 2, TMF 5; 2x doubles them.

**Pass rules.** V1 and V3: intercept against holding both funds (SPY and TLT for both) t >= 2, above zero at 2x, positive in both halves (up to 2015, from 2016), and a Sharpe above SPY's over the same days. V2: Sharpe above SPY's with paired t >= 2, and above it at 2x.

**Not blind.** The same rule sold at the last *close* is known on these data (intercept t 3.04 up to 2015 and 1.77 since; V2's parent 0.86 against 0.66, paired t 2.62). What is new is the last night and the three-times funds. A pass
makes a version ready for paper, not more proven.

**Trials logged:** three. **Expected.** V1 passes on t and is close to SPY's Sharpe; V3 the same with falls three times as deep.

## Results (2026-12-22): V1 passes its rule by a hair and isn't good enough; V2 and V3 fail

| | Extra a year (t) | to 2015 | since 2016 | Sharpe 1x / 2x | SPY | Deepest fall |
|---|---|---|---|---|---|---|
| **V1. Loser only** | +3.0% (2.17) | +4.3% (2.26) | +1.3% (0.64) | 0.67 / 0.62 | 0.66 | -16% |
| **V2. SPY otherwise** | +1.2% (0.91) | +1.9% (0.98) | +0.1% (0.04) | 0.72 / 0.69, paired t 0.65 | 0.66 | -53% |
| **V3. Three times** | +6.8% (1.42) | +12.6% (1.62) | +2.8% (0.48) | 0.60 / 0.55 | 0.91 | -46% |

- **The sale at the month's last close is what pays.** One more night takes back most of the gain: V2's parent sold at the close and had 0.86 against 0.66 (paired t 2.62). It fits the story, and the "payback" near miss of 2026-12-22-seven-flow-ideas:
  the pressure ends at the close, and prices then come back.
- V1 meets the registered rule, but its Sharpe since 2016 is 0.41 against SPY's 0.88. It doesn't go to paper in this form.
- **What a paper test needs:** an order for the closing auction, and either SPY kept beyond five sessions (owner's decision on the limit) or the loser alone, bought at the open and sold at the close, which fits the limit
  (2026-12-22-ten-odd-ideas, rule 1: t 3.04 up to 2015, 1.77 since).

**Before the run:** the made-up-data check found that a switch day's two returns were added instead of compounded; corrected before any result was seen.

Run: 20261222-204509-97d0ad85. Three trials; the registry counts 27,203.

**Selling just before the close (measured later the same day).** At 122 month ends from 2016 to 2026, the open of the second-last minute was 0.1 bps a month better than the official close on average (SPY -1.5 bps in 39 months, TLT +0.8 in 83; spread
14 to 23 bps, so single months differ). An ordinary order in the last two minutes therefore does the job, and no closing-auction order is needed. A plan for a shadow stage and then paper is ready; it needs changes in protected live files.

**Correction, added 2026-12-22 (evening).** The engine's Sharpe of 0.91 against SPY's 0.89 for `month_end_switch` under the five-session holding limit comes from a check made while the strategy was built. That run is
not in the registry, against our rule that every backtest is logged, so the trial count is too low by at least one. No verdict depends on it: the strategy was not accepted, and one trial in 27,318 does not change a deflated Sharpe noticeably.
It was not run again just to log it: a registered plain backtest under that name would also give the promotion gates the reference they need to put its shadow on the paper account, and that should be decided on purpose.

**Added 2026-12-25: the reason, not the verdict.** V1 was set aside because its Sharpe since 2016 is below SPY's. It holds a fund on four nights a month, so bills are the fairer comparison ([corrected rule](../ideas_backlog.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24)). By that measure it is closed because its gain is too small: t 2.17 beyond its exposure (SPY and long bonds taken off, as a main test does; against bills alone, with that exposure left in, about 3.4), 0.64 since 2016, where a main test needs 2.83. Nothing was run again.

**Added 2026-12-28:** the version under the five-session limit is now measured in registered runs under other names, at the normal 4 bps a side: Sharpe 0.73 against SPY's 0.89. At the rates used here the limit takes most of the lead over SPY, by an estimate from those runs ([audit](2026-12-28-audit-month-end-and-municipal.md)).
