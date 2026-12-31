# 2026-12-30: the main results recomputed by a second program

**Question.** Do the figures behind the two passes, the champion and the nearest leads come out again when they are computed from stored prices by other code?

**In short.** The headline figures agree and no verdict changes. One published figure was wrong: bought at the next open, the municipal pass is lost at about **29.0 bps a side, not 22.6**. The error had made the result look weaker. A second one was 1 bp off (+177 instead of +176). No lookahead was found, no wrong fill bar, and no doubled or missing dividend that matters.

**What this is.** An arithmetic check by a second program, on stored results and cached prices. It is no trial and no study: no backtest, no new rule or parameter, nothing written to the registry. All counts stay as they are (32,484 trials, 80 finished studies). That is why this page stands in `checks/`, apart from the studies.

**Prices after the research cutoff were seen once.** While files were being listed, three daily bars each of the funds NEA and MHF were printed, of 9, 10 and 30 December 2026. The cutoff is 2026-06-18. Both funds are in the basket of the running paper trade, whose measure was fixed on 2026-12-28. These bars entered no calculation, and no rule was changed after them. Every other price table was cut at 2026-06-18 when loaded.

## How it was done

The project's code was read, and the rules were written again, not copied. The registry was read from a nightly copy. The check's scripts aren't in the repository.

| Part | Recomputed from |
|---|---|
| Municipal funds at New Year | Raw closes and opens (Yahoo) plus each fund's own dividends on the ex-date; 25 funds less MUB, 19 New Years; stored SIP quotes |
| Month end abroad | Stock indexes and 10-year yields; bonds repriced exactly from the yield, where the study used duration and convexity; Newey-West with 10 lags |
| Champion | 149,088 stored fills of the 15 reference runs, replayed against raw SIP bars, dividends and splits; each half-year window starts in cash, as in the study |
| Leads | Prices, or stored returns where the table says so |

Earlier checks had left these parts open: the [audit of 2026-12-28](../2026-12-28-audit-month-end-and-municipal.md) had no access to prices, and the second program of 2026-12-22 covered only the US month end.

## Municipal funds at New Year

| Figure | Published | Recomputed | Agrees |
|---|---|---|---|
| Net at 20 bps a side; t; median | +152; 2.19; +81 | +151.7; 2.19; +81.0 | yes |
| At 40 bps a side; t | +112; 1.6 | +111.7; 1.61 | yes |
| At 7.7 bps a side | +176 (study), +177 (audit) | +176.3 | study yes, audit 1 bp high |
| Up to January 2016 / since | +220 / +91 | +219.6 / +90.5 | yes |
| Without 2009; t | +91; 2.57 | +91.1; 2.57 | yes |
| Since 2020; t | +56; 1.43 | +55.9; 1.43 | yes |
| Years won; worst | 16 of 19; -192 | 16 of 19; -192 | yes |
| Other eleven month ends, gross; Welch t | +46; 2.07 | +46.4; 2.07 | yes |
| Net of leverage, nine-session windows; t | +97; 1.58 | +98; 1.59 | yes |
| The same without 2009; t | +50; 1.20 | +50; 1.21 | yes |
| Net of leverage, "usual exposure"; t | +116; 1.90 | +127; 1.94 (daily) or +85; 1.41 (weekly) | method not stated; t below 2 either way |
| Funds with a positive mean; NUV; t | 24 of 25; +65; 1.55 | 24 of 25; +65; 1.55 | yes |
| Half-spread near the close; range | 7.7; 3.6 to 14.8 | 7.66; 3.6 to 14.8 | yes |
| Pass lost, bought at the close | 26.6 a side | 26.6 | yes |
| **Pass lost, bought at the next open** | **22.6 a side** | **29.0** (MUB also at the open), 27.2 (MUB at the close) | **no** |
| Cost of buying at the next open | 8 | 9.0 (MUB also at the open), 5.1 (MUB at the close) | roughly |

**Where 22.6 came from.** Half of the 8 bps had been taken off 26.6, as if the scatter from year to year stayed the same. It doesn't:

| | Gross a trade | t, gross | t at 20 bps a side | Pass lost at | The same without 2009 |
|---|---|---|---|---|---|
| Bought at the close | +191.7 | 2.77 | 2.19 | 26.6 | 30.1 |
| Bought at the next open, MUB too | +182.7 | 2.93 | 2.29 | 29.0 | 29.8 |

- The smaller scatter comes from January 2009. Without that year the two limits are almost equal.
- The half-spread of 24.2 bps paid at the purchases of 2026-12-28 is below this limit. With an assumed 20 at the sale, t would be 2.22.
- *Limit:* Yahoo's opens of these thinly traded funds were not checked against quotes.

**In favour of the result**
- *Dividends:* adjusted returns differ from raw close plus dividend by at most 16 bps on any day since 2007, and never move a yearly figure. Price changes alone, without any dividend, give +161 (t 2.28).
- *One dividend is missing,* MUB's of November 2012. It lies outside every New Year window and raises the average of the other month ends by about 0.1 bps.
- *Closing prices:* against the middle of the SIP quotes one to three minutes earlier, Yahoo's closes are 2.3 bps higher on average and at most 60 apart (475 pairs, 2017 to 2026).
- *A basket bought once,* not reset daily: +150.9, t 2.18. The difference is 1 bp.

**Against it**
- *Two years carry much of it.* January 2009 is 43% of the sum. Without 2008 and 2009 it is +69 bps, t 2.35. That is below the 80 bps the rule asks for. The rule was written for all 19 years, so the verdict stays.

## Month end abroad

| Figure | Published (corrected) | Recomputed | Agrees |
|---|---|---|---|
| Average, a year, 1x / 2x; t | +2.4% / +1.8% (2x: first run); 2.97 | +2.38% / +1.88%; 2.97 | yes |
| Beyond the US rule; t | +1.3%; 2.15 | +1.32%; 2.16 | yes |
| Germany, Japan, Canada, Australia, t | 1.34, 1.82, 4.09, 0.04 | the same | yes |
| 2002 to 2015; t | +3.7%; 3.05 | +3.70%; 3.05 | yes |
| Since 2016; t | +0.6%; 0.64 | +0.60%; 0.65 | yes |
| Since 2016 without Canada; t | -0.2%; -0.15 | -0.16%; -0.15 | yes |
| Since 2016, Canada; t | +2.7%; 2.58 | +2.74%; 2.58 | yes |
| Since 2016 beyond the US rule; t | -0.2%; -0.26 | -0.20%; -0.26 | yes |
| Correlation with the US rule; time invested | 0.54; 14% | 0.55; 14% | yes |

- **Timing is right:** the decision falls at the close that leaves four sessions, the purchase one close later.
- **No single year carries it:**

| Left out | A year | t (1.65 asked for) |
|---|---|---|
| 2008 | +1.8% | 2.57 |
| 2008, 2009 and 2020 | +2.1% | 2.94 |
| The five best months | +1.3% | 1.84 |
| Canada | +1.8% | 2.05 |

- **Japan is understated (estimated, not measured).** The study's Nikkei has no dividends. Most of its companies go ex-dividend in the last sessions of March and September, inside the held window. The rule held stocks in 24 of 48 such windows. At an *assumed* 0.6 to 0.8% each, Japan lacks about 0.6 to 0.8 points a year and the average about 0.2. Since 2016 the average would be about +0.8% a year instead of +0.6%. The verdict stays.
- **Not tradable as computed:** these are index levels and yields, not funds. The study says so.

## Champion, 15 reference runs

| Figure | Published | Recomputed | Agrees |
|---|---|---|---|
| Sharpe of the 15 start days held side by side / SPY | about 0.59 / 0.85 | 0.588 / 0.848 | yes |
| A year; deepest fall | +13.2%; -44% | +13.2%; -43.6% | yes |
| SPY, a year; deepest fall | +15.5%; -34% | +15.5%; -33.7% | yes |
| Single starts: mean; range | 0.51; 0.20 to 0.86 | 0.51; 0.20 to 0.86 | yes, each within 0.0003 |
| At 9 / 11 bps a side | about 0.4 / about 0.3 (estimates) | 0.41 / 0.34 | yes |
| At 8 bps a side (2x costs) | not run | 0.45, +9.0% a year | new |

The rows at 8, 9 and 11 bps are arithmetic on the stored fills, not new runs: they keep the picks made at 4 bps. The parameters weren't chosen again at the higher cost.

- **0.59 belongs to 15 books held side by side.** A single account, as on paper, corresponds to the mean of 0.51.
- **Fill bar:** all fills but 21 are at the raw open of the session after the decision, plus 4 bps. The 21 are settlements of vanished stocks.
- **No lookahead in the picks,** checked on 3 of the 15 starts. 99.9 to 100% of the purchases were among the 12 weakest members at the close *before* the fill, and 63 to 65% at the close of the same day. The look-back (1, 3 or 5 sessions) wasn't read from the runs: each day the one that fits best was taken. With one best-fitting look-back per half year the shares are 99.9 to 100% and 51 to 59%. No stock outside the list was bought.
- **Against SPY:** beta 1.03, gain beyond it -0.4% a year (t -0.07). Leaving out any one year gives a Sharpe of 0.46 to 0.77.
- **Slightly too low:** idle cash, 29% on average, earns nothing in the backtest. With bill interest the Sharpe is 0.62 instead of 0.59. In excess of bills it is 0.52 with interest and 0.49 without, against SPY's 0.71.
- **Slightly too high:** positions open at the end of a half-year window are dropped without a selling cost, about 3 bps each time, 17 times.

## Leads

| Lead | Published | Recomputed | Agrees |
|---|---|---|---|
| Municipal bond trend, traded a session later, since 2016 / before (t) | +3.1% (3.85) / +0.3% (0.29) | +3.10% (3.88) / +0.29% (0.26) | yes |
| 200-day trend on SPY; deepest fall | 0.54 vs 0.41; -24% | 0.544 vs 0.406; -23.9% | yes |
| The same, 1927 to 2026; t | 0.58 vs 0.45; 1.52 | 0.576 vs 0.455; 1.52 | yes |
| Volatility targeting on SPY; long sample; t | 0.44 vs 0.41; 0.54; 1.96 | 0.443 vs 0.406; 0.545; 1.96 | yes |
| Yesterday's weakest funds since 2016, before / after costs (t) | +13.0% (3.26) / +2.5% (0.64) | the same | yes |
| The same, all years | +10.2% (3.25) / -0.5% | +10.0% (3.23) / -0.6% | yes, see below |
| The same in the auction, $1,000 / $10,000 | 0.81 / 0.33 | 0.81 / 0.33 (stored daily returns) | yes |
| Champion at half size in storms | 0.86 vs 0.86 | 0.861 vs 0.857 (stored) | yes |
| Gaps net of the market; a trade | 0.56 vs 0.78; +16.3 bps | 0.556 vs 0.779; +16.35 bps (stored) | yes |

- **Municipal bond trend: two years carry most of it.** Since 2016 without 2020: +2.1% a year, t 3.55. Without 2020 and 2022: **+0.9%, t 1.43,** and below zero at 2x costs. It had already failed its own test.
- **Weakest funds since 2016 without 2020:** +9.8% before costs (t 2.47), -0.8% after.
- **Weakest funds, the small difference over all years:** one near-tie on 2008-09-19 (KRE 0.725%, XLK 0.727%). Raw and rounded adjusted closes pick differently, and that moved the next session by 2.3%.

## Many trials

The registry copy counts 32,484 trials, as published. Both passes come from an afternoon with about 200 trials. A t of 2.19 or 2.97 doesn't survive a correction for that number, which fits the label "not proven".

## Not checked

- **Vanished municipal funds:** the files of BFK, BLE, CMU and CXE hold no prices, and other vanished funds were never collected. So the bias towards survivors stays unmeasured.
- **The extra night of the paper trade,** which sells at the open after the study's last close. That is a variant of the rule.
- **The size of the Nikkei's dividends:** no source was at hand.
- **The champion's half-yearly choice of parameters and its list of stocks:** taken as stored.
- **Auction prices and their charge, the entries of the gap rule, and the half size in storms:** only stored returns and trades, not rebuilt from bars.
- **The 15- to 60-minute models and the hedged skew:** not rebuilt.
- **Month end in the US:** already rebuilt by a second program on 2026-12-22.

## Corrected because of this check

- [Audit of 2026-12-28](../2026-12-28-audit-month-end-and-municipal.md): 22.6 to about 29.0 bps a side, +177 to +176.
- [Paper fills against quotes](../../ideas_costs.md#paper-fills-against-the-quote-of-their-moment-2026-12-28-and-29): the same limit, and what the purchases' 24.2 bps mean beside it.
- [Month end abroad](../2026-12-22-month-end-abroad.md): a later note on Japan's dividends; the written rules are unchanged.
