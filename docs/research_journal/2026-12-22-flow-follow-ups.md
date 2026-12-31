# 2026-12-22: three flow ideas on data not used yet

**Question.** The screen of seven (2026-12-22-seven-flow-ideas) gave one pass, the trend in municipal bonds (t 2.79 and 3.42), and two near misses: the winner's payback in the first sessions of a month (1.79, 1.86) and bonds rising into
the month's end (1.95, 2.49). Do they hold elsewhere?

## Pre-registration (written 2026-12-22 15:38:26 ET, before any number below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 10 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**A. Payback abroad.** Germany, Japan, Canada, Australia, data and costs (2 bps a side) of 2026-12-22-month-end-abroad, 2002-07-30 to 2026-06-18. Hold the month's winner of stocks and bonds (judged with four sessions left) for the first
four sessions of the next month, from the month's last close. The four-country average passes with an intercept against its stocks and bonds above zero, Newey-West t >= 1.65, above zero at 2x, and three countries of four above zero.

**B. Bonds at month end abroad.** Same data: hold the 10-year bond for the last four sessions of each month, from the close before. Same rule.

A and B are also computed for the US from 1980 to 2002-07-29 (10-year Treasury, before TLT): information, no pass rule.

**C. Municipal trend on other funds, traded later.** Hold a fund while its total-return index is above its 10-session average, but trade at the *next close*, not the next open: the screen's opening prices of thinly traded funds may not have
been real. Average of TFI, HYD, SUB and VTEB (each from its start), 3 bps a side. Passes with an intercept against the funds' own average return above zero with t >= 2 up to 2015 *and* since 2016, and above zero at 2x in both.
Mechanism check, no pass rule: the same on other funds of rarely traded assets: BKLN (loans), PCY and EMB (emerging bonds), PFF (preferred stock), 3 bps. HYG failed since 2016, so the story is already in doubt.

**What this can't show.** All municipal funds hold the same market as MUB. C tests the prices and the timing, not a new market.

**Trials logged:** seven (A and B abroad and in the older US, C in two periods, the check once). **Expected.** A and B about even odds; C weaker than the screen but positive.

## Results (2026-12-22): all three fail

| | Extra a year 1x / 2x | t | Needed |
|---|---|---|---|
| **A. Payback, average of four countries** | +0.6% / +0.1% | 0.57 | 1.65 |
| *Germany, Japan, Canada, Australia* | +0.9%, -0.4%, +1.4%, -2.2% | 0.66, -0.25, 1.26, -1.58 | |
| *US 1980-2002* | +2.3% / +1.8% | 2.04 | |
| **B. Bonds at month end, average of four** | +0.4% / -0.1% | 1.11 | 1.65 |
| *Germany, Japan, Canada, Australia* | +0.3%, -0.7%, +1.3%, +2.0% | 0.57, -2.66, 2.52, 2.57 | |
| *US 1980-2002* | +0.6% / +0.1% | 0.87 | |
| **C. Municipal trend, traded a session later, to 2015** | +0.3% / -1.1% | 0.29 | 2 |
| **since 2016** | +3.1% / +2.0% | 3.85 | 2 |
| *Other rarely traded funds, from 2007* | +3.0% / +1.8% | 2.92 | |

- **Payback** exists in the US in both spans, not abroad. Closed.
- **Bonds at month end** differ by country: up in Canada and Australia, down in Japan. No general effect.
- **The municipal trend** is a lead, not a pass. Since 2016 it is strong on four other funds and with a later trade, so it isn't an artefact of opening prices. Before 2016 it disappears, when these funds were small and rarely traded.
  And it is small money: about 3.7% a year in total, a bit more than T-bills paid. Its use would be as a place for cash that waits for another strategy.

Run: 20261222-203836-0d78a9ff. Seven trials; the registry counts 27,197.

**Correction (same day).** Stock returns were dropped on days without a bond yield. Corrected averages: payback +0.6%, t 0.61 (was 0.57); bonds at month end +0.4%, t 1.17 (was 1.11). Nothing else changes by more than 0.3 in t; all still fail.

**Added 2026-12-30 (a diagnostic, not a trial): two years carry most of the municipal trend.** Since 2016 without 2020 it is +2.1% a year (t 3.55). Without 2020 and 2022 it is +0.9% (t 1.43), and below zero at 2x costs ([recomputation](checks/2026-12-30-recomputation-main-results.md#leads)).
