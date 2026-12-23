# 2026-12-22: buying what lost the month, before the month ends

**Question.** Large funds keep fixed shares of stocks and bonds, so near a month's end they sell what rose and buy what fell. The screen of ten ideas found the laggard of SPY and TLT gaining in the last four sessions
(extra 5.7% a year, t 3.04, before 2016; 3.3%, t 1.77, since). Does it also hold in years nobody here has looked at, and does it improve on simply holding SPY?

## Pre-registration (written 2026-12-22 14:46:01 ET, before any of the numbers below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 13 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Known when written.** The screen's results for 2002-2026. Published: Harvey, Mazzoleni and Melone (2025) find such an effect of rebalancing in recent decades. So 2002-2026 proves nothing new; only part A does.

**A. Older years (the real test).** 1980-01 to 2002-07-29, before TLT existed. Stocks: Kenneth French's daily US market. Bonds: a 10-year Treasury at par, its daily return computed from the change of the 10-year yield (FRED DGS10,
duration and convexity, plus a day's interest). No opening prices exist, so: decide at the close that leaves four sessions in the month, buy the laggard at the *next close*, hold the last three sessions. Costs 2 bps a side.
- Passes with an intercept (against holding both assets) above zero, Newey-West t >= 1.65 (one direction, one test), and above zero at 2x.
- Information: 1962 to 1979, when funds with fixed shares were rarer. Expected: weaker.

**B. On top of SPY, 2002-2026.** Hold SPY always, but when SPY is the month's winner, hold TLT instead from the open after the decision to the month's last close. Costs as in the screen.
- Passes with a Sharpe above SPY's with paired t >= 2 at 1x, above it at 2x, and above it both before and since 2016. Not blind: the parts are known.

**C. Is it the month's end?** Not a candidate, no pass rule: the same trade, decided 4 to 12 sessions earlier in the month (nine placebos), 2002-2026. If they do as well, the story of rebalancing is wrong and it is only short-term reversal
between stocks and bonds. And the window's length: decided with 3, 5 or 6 sessions left instead of 4 (logged as trials).

**Verdicts.** A and B pass: a candidate for paper trading. Only A: a real effect, too small to matter alone; worth combining. A fails: dropped.

**Trials logged:** six (A, 1962-1979, B, three lengths).

**Expected.** A about even odds. B fails on t: it changes about six decisions a year.

## Results (2026-12-22): falsified by its own rule. A fails, B passes

| | Extra a year 1x / 2x | t | Sharpe | Time invested |
|---|---|---|---|---|
| **A. 1980 to 2002-07** | +1.2% / +0.8% | **1.10** (needs 1.65) | 0.58 | 14% |
| *1962 to 1979* | +0.2% / -0.2% | 0.22 | 0.27 | 14% |
| The screen's rule, 2002-2026 | +4.7% / +4.3% | 3.51 | 0.92 | 17% |
| *decided with 3 sessions left* | +2.6% / +2.2% | 2.39 | 0.64 | 12% |
| *5 left* | +4.8% / +4.4% | 3.52 | 0.88 | 21% |
| *6 left* | +6.0% / +5.6% | 3.97 | 0.96 | 26% |

| B. On top of SPY | Sharpe | SPY | Paired t |
|---|---|---|---|
| **2002-2026, 1x** | 0.86 | 0.66 | **2.62** |
| 2x | 0.84 | 0.66 | 2.31 |
| before 2016 | 0.76 | 0.51 | 2.45 |
| since 2016 | 1.00 | 0.88 | 1.11 |

- **B is the first rule in this project to beat SPY with t above 2, at 1x and at 2x.** It is not blind: the screen had already shown both parts, on the same days. The worst fall is as deep as SPY's (-54% against -55%).
- **A is the only new evidence, and it is weak.** The sign is right and the size grows over the decades (0.2%, 1.2%, 4.7%), as it should if the cause is the growth of funds with fixed shares. But that story is told
  after seeing the numbers. By the rule written above, the verdict is: dropped, not a candidate.
- **C. It is the month's end.** The nine placebos, the same trade earlier in the month, give -2.7% to +0.5% a year (t -1.9 to 0.3). So it isn't ordinary reversal between stocks and bonds. The window's length hardly matters.
- **Checked by hand:** 2008-10 (SPY lagged, no switch) and 2023-11 (switch to TLT: +1.25% over the window, stored +1.25%).

What could change the verdict is only evidence from data not used yet: other countries (2026-12-22-month-end-abroad), and the coming months.

Run: 20261222-194614-6b3c0ff5. Six trials; the registry counts 27,160.

## Correction and independent check (2026-12-22, later the same day)

**Rebuilt from the data by a second program, written before seeing this one.** The rule's daily returns are identical, and so are every t and Sharpe of 2002-2026. No lookahead that helps it.

**Two bugs, fixed in the script; the tables above are the original run's.**
- Stock returns were dropped on days without a bond yield (63 days in part A, 57 in 1962-1979). Corrected: A +1.1% a year, t **1.00** (was 1.10); 1962-1979 **-0.2%**, t -0.21 (was +0.2%). A still fails, and "the sign is right and the size grows over
  the decades" is weaker than written: in the oldest years the sign is wrong.
- Part B added the two returns of a switch day instead of compounding them: at most 2 bps on such a day, no Sharpe changes.

**Attempts to break 2002-2026** (55 further variants, diagnostics of a known result, none chosen, not in the registry's count):
- Four-session windows at other places in the month: t between -3.1 and 2.3, against 3.5 at the month's end. The strongest others overlap with it.
- The loser earns it (t 3.5), the winner doesn't (-1.1). Shuffled picks do as well in 0.06% of cases, but in **7% since 2016**.
- Without the best five months: +3.4% (t 2.8). Without 2008, 2009 and 2020: +4.5% (3.7). The five best months were all rebounds of SPY.
- Buying a session later: +2.8% (2.6). Selling a session earlier: +2.5% (2.1), a session later: +3.0% (2.0).
- Always holding TLT in these sessions earns +3.0% (3.1): part of the gain is the known month-end effect in bonds.

**Standing.** Real in 2002-2015 as far as these data can tell. Since 2016 neither the gain (t 1.77) nor the choice (p 0.07) is significant.
