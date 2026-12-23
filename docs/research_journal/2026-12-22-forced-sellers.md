# 2026-12-22: two trades against forced sellers, municipal funds at New Year and threshold rebalancing

**Question.** Month-end rebalancing is this project's only pass: someone must trade at a known time. Do two other published cases of that kind pay?

## Pre-registration (written 2026-12-22 15:54:03 ET, before any return below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 19 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word. The price files were on disk shortly before (15:53:15).

**A. Municipal closed-end funds at New Year.** Private holders sell losers for tax reasons in December and prices recover in January (published: +3.3% in January, 2007-2019, -0.3% in other months; SSRN 3907044).
Rule: buy an equal-weight basket at the close that leaves four sessions in the year, sell at January's fifth close (nine sessions). Return beyond MUB, the open-end municipal fund, over the same sessions, net of 20 bps a side (40 at 2x; assumed, not measured).
19 New Years, 2007-12 to 2026-01. Prices from Yahoo with distributions.
**Passes with** a mean of at least 80 bps net, t >= 2 over the years, above zero at 2x, both halves above zero (up to 2016-01, since), a median above zero, and more than the same nine sessions around the other eleven month ends (gross, Welch t >= 2).
*Weakness:* the basket is the 25 of 35 well-known funds that still exist today. Funds that disappeared were mostly merged into sisters at net asset value, not lost, but the list leans towards survivors.

**B. Threshold rebalancing.** Balanced funds sell stocks once their weight has drifted too far (Harvey, Mazzoleni, Melone, NBER 33554: 16 bps the next day per standard deviation of the signal, 1997-2023, futures).
Signal: for each band of 0, 0.1, ... 2.5 percentage points, a 60/40 mix of SPY and TLT drifts and is reset to 60/40 at the close where the stock weight is off by more than the band; the signal is the average deviation over the 26 bands before the reset, divided by its
own standard deviation over the last 250 sessions. While it is above 1 at a close: TLT instead of SPY from the next open on; otherwise SPY. 1 bp a side for SPY, 2 for TLT, 2x doubles.
2003-08 to 2026-06-18. **Passes with** a Sharpe above SPY's with paired t >= 2, above it at 2x, and above it both up to 2015 and since 2016. Information: after 2023-03-17, the paper's last day; and the slope of the next session's return of SPY less TLT on the signal.

**Known when written.** The published results; the month-end rule on the same two funds. The two flows overlap at month ends.

**Trials logged:** two. **Expected.** A about one in three; B about one in five.

## Results (2026-12-22): A passes every rule; B fails

**A. Municipal closed-end funds at New Year** (beyond MUB, nine sessions, 19 New Years)

| | Net a year's trade | t |
|---|---|---|
| **All, 20 bps a side** | **+152 bps** (median +81) | **2.19** |
| 40 bps a side | +112 bps | |
| up to January 2016 / since | +220 / +91 bps | |
| The same sessions around the other eleven month ends, gross | +46 against +192 at New Year | 2.07 (Welch) |

It won 16 of 19 times (84%). Worst: -192 bps (January 2012); then -123 (2022) and -28 (2014).

**Attempts to break it** (diagnostics after the result, none chosen, not counted as trials):
- *One year.* January 2009 gave +1,242 bps. Without it: +91 bps, t 2.57. Since 2020, after the paper's sample: +56 bps, t 1.43, six of seven positive.
- *Borrowing.* These funds are leveraged and move more than MUB. Net of their usual exposure to MUB and SPY: +116 bps, t 1.90; without 2009 +69 bps, t 1.68. So part of it is extra risk; how much depends on the method: with exposure measured over nine-session windows an independent audit got +97 bps, t 1.58, and +50, t 1.20 without 2009. Net of leverage the gain is not significant (t below 2).
- *Other months.* A random month end in each year does as well in 0.02% of draws. All other months are positive too (except September's end), so the funds' extra yield is part of it.
- *Which funds.* 24 of 25 have a positive mean. NUV, nearly without borrowing: +65 bps, t 1.55.
- *Which days.* The gain comes in the third to seventh session (December's last two and January's first three), not at purchase.
- *Buying at the next open* costs 8 bps of it.

**B. Threshold rebalancing**

| | Sharpe | SPY | Paired t |
|---|---|---|---|
| 2003-2026, 1x / 2x | 0.74 / 0.65 | 0.67 | 0.65 / -0.09 |
| up to 2015 / since 2016 | 0.66 / 0.85 | 0.50 / 0.88 | 1.07 / -0.17 |
| after the paper | 1.27 | 1.49 | -0.64 |

The signal has the published sign (-12 bps the next day per unit), but trading it one session later at the open, 55 switches a year, leaves nothing. Closed.

Run: 20261222-205422-38b4db29. Two trials; the registry counts 27,217.

**Owner's decision (2026-12-22):** this trade may be held for its nine sessions, beyond the five-session limit, once a year and on paper only, to collect data. The limit stays for everything else. It isn't a main strategy: one result a year is too slow to learn from.

**Real spreads (measured 2026-12-22 after the close,** `2026-12-22-forced-sellers-spreads.py`**).** Quotes from three minutes to one minute before the close, on the purchase and sale sessions of ten New Years (2017-2026), 25 funds, 500 windows (25 without a usable quote):
half-spread **7.7 bps a side** on average, by fund 3.6 (NVG, NZF) to 14.8 (MHF), 5 to 13 by year. The study assumed 20. At 7.7 the average trade is about +176 bps beyond MUB instead of +152, and about +115 since 2016 instead of +91.
Quoted sizes were not checked, nor the spread just after the open, where the paper trade will buy; it is likely wider there.
