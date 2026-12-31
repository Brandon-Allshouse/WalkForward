# 2026-12-22: the month-end rebalancing effect in four other countries

**Question.** In the US the month's laggard of stocks and bonds gained in the last sessions of the month since 2002, but only weakly in 1980-2002 (2026-12-22-month-end-rebalancing). Is it there in Germany, Japan, Canada and Australia?

## Pre-registration (written 2026-12-22 14:47:45 ET, before any return of these markets was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 9 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Data.** DAX, Nikkei 225, S&P/TSX and ASX 200 (Yahoo; all but the DAX without dividends, which hardly matters over three sessions). 10-year government yields: Bundesbank (from 1997), Japan's Ministry of Finance, Bank of
Canada (from 2001), Reserve Bank of Australia (from 2013-05). Bond returns from yields as in part A of that study.

**Rule.** Exactly part A's: decide at the close that leaves four sessions in the month, buy the laggard at the next close, hold three sessions, 2 bps a side. Each country alone, then the average over the countries with data that day.

**Primary.** The four-country average, 2002-07-30 to 2026-06-18, the span in which the US effect was found. Passes with an intercept against the countries' average stock and bond returns above zero, Newey-West t >= 1.65 (one
direction), above zero at 2x, and above zero in at least three of the four countries.

**Second question, needed for real confirmation.** Markets move together, so these countries partly repeat the US result. With the US rule's own return (same convention, French market and 10-year Treasury) added to the regression,
is the intercept still above zero with t >= 1.65?

**What a pass means.** The month-end switch goes on the list for a forward test on paper. The verdict of the US study stays as it is. A fail closes the idea.

**Trials logged:** five (average and four countries). **Expected.** The primary passes at about even odds, the second question less often.

## Results (2026-12-22): passes, all three rules

| 2002-07-30 to 2026-06-18 | Extra a year 1x / 2x | t | Sharpe | Time invested |
|---|---|---|---|---|
| **Average of the four** | +2.4% / +1.8% | **2.93** | 0.85 | 14% |
| **Average, beyond the US rule** | +1.2% / +0.7% | **2.04** | | |
| *Germany* | +1.5% / +1.1% | 1.34 | 0.42 | 14% |
| *Japan* | +2.1% / +1.6% | 1.82 | 0.48 | 15% |
| *Canada* | +3.8% / +3.3% | 4.01 | 0.99 | 14% |
| *Australia, from 2013* | +0.1% / -0.4% | 0.09 | 0.15 | 14% |
| US, same convention (not new) | +2.6% / +2.2% | 2.58 | 0.70 | 14% |

- **The first pre-registered pass on data not used to find the idea.** Correlation with the US rule 0.54, so about half of it is the same event seen twice; what is left is still above zero.
- **Canada carries much of it;** Australia shows nothing.
- **It is small.** Extra return of 2 to 5% a year from about 40 to 50 days a year, no protection in crashes, and only 1.8 (t) in the US since 2016.

**Weaknesses.** Bond returns are computed from yields, not traded prices. Stock indexes other than the DAX leave out dividends. Two of four countries are not significant alone. The idea came out of a screen of ten, on a day with many other tests; the
US study before it failed its own rule in 1980-2002.

**What follows.** As written above: a forward test on paper, the US rule on top of SPY (part B of 2026-12-22-month-end-rebalancing). The first decision it could make is after the close of 2026-12-24, for the last four sessions of the
year. First it needs the rule as a strategy in the engine, with the same numbers.

Run: 20261222-194754-45bb7022. Five trials; the registry counts 27,165.

## Correction (2026-12-22, later the same day)

Stock returns were dropped on days without a bond yield (29 in Canada, 20 in Australia). Fixed in the script; the table above is the original run's. Corrected: average +2.4%, t **2.97** (was 2.93); beyond the US rule +1.3%, t **2.15** (was 2.04);
Canada t 4.09, Australia 0.04. All three rules still pass.

The paper test does not start on 2026-12-24: see 2026-12-22-month-end-tradable. A second, independent program confirmed the US result (2026-12-22-month-end-rebalancing).

## By period (added after an independent audit, 2026-12-22, evening; a diagnostic, not a trial)

| Beyond its market exposure, a year | 2002-2015 | 2016-2026 |
|---|---|---|
| **Average of the four** | +3.7%, t 3.05 | **+0.6%, t 0.64** |
| Without Canada | +3.3%, t 2.52 | -0.2%, t -0.15 |
| Canada | +4.8%, t 3.38 | +2.7%, t 2.58 |
| Germany / Japan / Australia | t 2.03 / 2.14 / 0.80 | t -0.58 / 0.22 / -0.17 |

Beyond the US rule (t 2.15 on the whole period), the average since 2016 is -0.2% a year, t -0.26; before, +2.5%, t 2.83.

The written test was passed on the whole period and stays passed. But **since 2016 there is nothing significant outside Canada**, so this is no evidence that the effect still pays. This entry should have said so.
The rules, the data and the run also lie within a minute of each other in the file times: that the rules came first rests on our word.

## Later note on dividends (added 2026-12-30; the pre-registration above is unchanged)

The pre-registration says that leaving out dividends "hardly matters over three sessions". For Japan that doesn't hold. Most companies in the Nikkei go ex-dividend in the last sessions of March and September, inside the held window. The rule held stocks in 24 of 48 such windows (counted).

**Estimate, not a measurement:** at an *assumed* dividend of 0.6 to 0.8% each time, Japan is understated by about 0.6 to 0.8 points a year and the four-country average by about 0.2. Since 2016 the average would be about +0.8% a year instead of +0.6%. The real size of these dividends wasn't looked up. No verdict changes ([recomputation](checks/2026-12-30-recomputation-main-results.md#month-end-abroad), which also gives the other figures of this entry again).
