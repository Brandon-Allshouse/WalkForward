# 2026-12-22: ten unusual timing ideas, one screen

**Question.** Do any of ten less obvious, cheap-to-trade timing rules work both before 2016 and since?

## Pre-registration (written 2026-12-22 14:44:05 ET, before any of these rules was computed here)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 16 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Why a screen.** With ten ideas, one would reach t = 2 by luck about one time in five. So each rule must pass *twice*, in two periods that share no days: up to 2015-12-31, and 2016-01-01 to 2026-06-18. By luck alone about 0.5% of
screens of ten would show a pass. Several rules are published and their early period includes the authors' sample; the later period is the real test.

**Data.** SPY (from 1993), TLT (2002), GLD (2004): daily opens and closes with dividends (Yahoo). VIX and VIX3M closes (Cboe; VIX3M from 2009-09). Treasury auction dates (Treasury fiscal data, from 2002). Kenneth French's 12 industries
and market (from 1926-07).

**The rules.** One version each, no other values tried. A rule that uses a price or index close buys at the *next open*. Rules that only use the calendar may buy at a close.
1. *Rebalancing:* pension funds sell the month's winner near its end. After the close that leaves four sessions in the month, compare the month-to-date returns of SPY and TLT; hold the laggard from the next open to the month's last close.
2. *Fear curve:* VIX closes above VIX3M: hold SPY for five sessions from the next open (a new signal restarts the count).
3. *Fear spike:* VIX rises 20% or more in a session: the same.
4. *Flight to safety:* SPY falls 1% or more and TLT rises 0.5% or more on the same day: the same.
5. *Turnaround Tuesday:* Monday closes below the session before: hold SPY from Tuesday's open to its close.
6. *Option week:* hold SPY from the last close before the week of the third Friday to that week's last close.
7. *Bond auctions:* dealers push prices down before auctions, and they recover: hold TLT for five sessions from the close of each 10-year or 30-year auction day.
8. *Moon:* hold SPY in the half of the lunar month around the new moon (published, and a check that the screen isn't fooled easily).
9. *Gold at night:* hold GLD from every close to the next open.
10. *Industry week:* each week hold the three of 12 industries with the best return in the week before, decided at the week's last close and traded at the next session's close, against the market. Not tradeable exactly (portfolios, not funds).

Otherwise cash without interest. **Costs:** 1 bp a side for SPY, 2 for TLT and GLD, 4 for industries; 2x doubles them.

**Test.** Daily net return regressed on the daily return of holding the same asset (SPY and TLT for rule 1, the market for rule 10). The intercept is what timing adds beyond exposure. Newey-West t, 10 lags.

**Pass:** intercept t >= 2 at 1x in *both* periods, and above zero at 2x in both. A pass is a candidate for a full study against SPY, not a winner.

**Trials logged:** 20 (ten rules, two periods).

**Expected.** Zero or one pass.

## Results (2026-12-22): none passes; one near miss

Extra = intercept a year after costs, beyond what holding the same asset gives.

| Rule | Extra before 2016 (t) | Extra since 2016 (t) | Time invested |
|---|---|---|---|
| **1. Rebalancing** | +5.7% (3.04), from 2002 | +3.3% (**1.77**) | 17% |
| 2. Fear curve | +1.6% (0.53), from 2009 | -3.2% (-1.02) | 15% |
| 3. Fear spike | +0.6% (0.59) | -5.9% (-1.79) | 4%, 10% |
| 4. Flight to safety | +1.8% (0.76), from 2002 | -2.7% (-0.87) | 28%, 18% |
| 5. Turnaround Tuesday | +0.3% (0.29) | +1.1% (0.85) | 4% |
| 6. Option week | +1.0% (0.61) | -2.9% (-1.19) | 23% |
| 7. Bond auctions | +3.9% (2.14), from 2002 | +0.9% (0.44) | 33%, 45% |
| 8. Moon | +3.5% (1.81) | -0.4% (-0.13) | 50% |
| 9. Gold at night | -6.8% (-2.54), from 2004 | -4.1% (-1.85) | nights |
| 10. Industry week | +0.6% (0.80), from 1926 | +3.4% (1.03) | always |

- **Rebalancing** misses by 0.23 in t. It has a mechanism, positive extra at 2x costs in both periods (5.3%, 2.9%), and few days at risk. It gets its own study on years not looked at: 2026-12-22-month-end-rebalancing.
- **Buying fear stopped paying:** rules 2 to 4 are all negative since 2016.
- **Gold at night** is real before costs (+3.3% and +6.0% a year) and loses to 500 trades a year.
- **The moon** has t 1.81 before 2016: a reminder of what luck looks like.

**Interrupted run.** The first run logged its 20 trials and stopped while saving its summary (a missing column), before any result was printed. It was completed under the same id without logging again; no rule changed.

Run: 20261222-194421-9294b64b. The registry counts 27,154.

**Added later on 2026-12-22, rule 7:** the auction file doesn't mark inflation-linked bonds, so the auction days include those of inflation-linked 10- and 30-year bonds (days not counted). The 20-year auctions are left out. Whether the result would differ was not checked, and the rule is not run again.
