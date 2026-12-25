# 2026-12-22: seven ideas about flows and slow prices, one screen

**Question.** Month-end rebalancing is the only idea that passed on fresh data. Do other predictable flows, or funds whose prices adjust slowly, pay as well?

## Pre-registration (written 2026-12-22 15:37:15 ET, before any of these rules was computed here)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 14 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Same screen as 2026-12-22-ten-odd-ideas:** each rule must pass in two separate periods, up to 2015-12-31 and 2016-01-01 to 2026-06-18, with an intercept t >= 2 at 1x (Newey-West, 10 lags) against holding the assets it uses, and
above zero at 2x. One version each. Daily opens and closes with dividends (Yahoo). A rule that uses closes trades at the *next open*; one that uses only the calendar may trade at a close.

1. *Payback:* if month-end selling pushes prices, they should come back. Hold the month's winner of SPY and TLT (as judged with four sessions left) for the first four sessions of the next month, from the month's last close.
2. *Bonds at month end:* bond indexes lengthen on the last day and index funds must follow. Hold TLT for the last four sessions, from the close before.
3. *Laggard of four:* the worst month so far among SPY, EFA (foreign stocks), TLT and GLD, held in the last four sessions, from the open after the decision.
4. *Home or abroad:* the same with SPY and EFA only.
5. *Junk bond trend:* the bonds inside HYG trade rarely, so its moves may continue. Hold HYG while its total-return index is above its 10-session average.
6. *Municipal bond trend:* the same with MUB.
7. *Selling fear (AGGRESSIVE):* hold SVXY, a fund that is short VIX futures, while VIX closes below VIX3M. Judged against SPY. The fund lost about 90% in a day in February 2018 and then halved its exposure; both are in the later period.

**Known when written.** The month-end studies of today (rules 2 to 4 overlap with them: the same four sessions, SPY and TLT; a pass of 3 alone would mostly repeat them). The end-of-month effect in Treasuries is published. SVXY's crash is known.

**Costs a side:** SPY 1 bp; TLT, GLD, EFA, HYG 2; MUB 3; SVXY 5. 2x doubles them.

**Trials logged:** 14. **Expected.** One pass at most; rule 2 the likeliest.

## Results (2026-12-22): one of seven passes the screen, the municipal bond trend

Extra = intercept a year after costs, beyond holding the assets used.

| Rule | Extra before 2016 (t) | Extra since 2016 (t) | Time invested |
|---|---|---|---|
| 1. Payback | +3.4% (1.79) | +3.7% (1.86) | 19% |
| 2. Bonds at month end | +2.8% (1.95) | +3.6% (2.49) | 19% |
| 3. Laggard of four | +4.3% (1.77) | +4.0% (2.31) | 17% |
| 4. Home or abroad | +3.1% (1.45) | +0.2% (0.12) | 17% |
| 5. Junk bond trend | +7.9% (3.90) | -0.1% (-0.10) | 60% |
| **6. Municipal bond trend** | +3.0% (**2.79**) | +2.8% (**3.42**) | 60% |
| 7. Selling fear, against SPY | -3.9% (-0.20) | +11.3% (1.16) | 93% |

- Rules 1 and 2 are near misses in both periods. They and rule 6 were tested again on other data: 2026-12-22-flow-follow-ups.
- **Selling fear was saved by a hair.** On 2018-02-02 VIX closed at 17.31, VIX3M at 17.03, so the rule sold at the next open, one session before the fund fell from 143.64 to 23.40 (-84%) overnight. A few tenths of a point the other
  way and nearly everything was gone. Its deepest fall was -46% as it is. Not to be traded.
- Junk bonds stopped trending after 2015.

Run: 20261222-203729-9a7d2f8c. 14 trials; the registry then counted 27,190.

**Note of 2026-12-25, rule 2 (bonds at month end); rules, numbers and verdict unchanged.** The two periods together give about t 3.1 (arithmetic from the table, nothing rerun), above the 2.83 that the easiest main test needs. The rule failed here because each period needed t 2, and 1.95 missed it. It stays closed: these years are used, it is one of about 250 rules, which asks for about 3.5, and other data don't confirm it: four other countries together t 1.2 (up in Canada and Australia, down in Japan), the US from 1980 to 2002 t 0.9 (both in 2026-12-22-flow-follow-ups). What would reopen it: [backlog](../ideas_backlog.md#brief-trades-in-very-liquid-funds-2026-12-25).
