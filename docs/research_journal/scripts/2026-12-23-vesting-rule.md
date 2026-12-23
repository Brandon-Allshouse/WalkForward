# Staff-share vesting: is there extra volume on days that could be predicted? Rule

Written 2026-12-23, 12:17 ET, before any volume was opened. Seen until now: names of columns, and the number of code F rows per file (about 48,000 a year). No price, return or volume.

## Which days
- Data: the stored Form 4 set in data/insiders/raw (all codes are kept there; no download). Original, non-derivative code F rows.
- A *past vesting day*: at least **three** different insiders of one company with code F on the same transaction date.
- **Predicted day:** the same calendar date one year later, or the next session if closed. The filings must have been public before the measured window starts. Of predicted days of one company less than five sessions apart, the first counts.
- **Second set, because code F has a flaw:** F means that the *company kept* shares for the tax, so nothing was sold in the market for these insiders. Staff may still sell, but companies that keep shares for everybody are in the set.
  So also: at least three insiders with code M on one date and at least three with code S on that date or up to four days later, and no F that day (shares sold in the market to pay the tax, or for cash). Same prediction. An event in both sets counts in each.

## Names and time
- Members of us_broad large and mid in the month of the predicted day (lists fixed beforehand, dead tickers included). Reserved mid companies stay closed (OpenHalf). Companies joined by company number, so renamed tickers count.
- Predicted days from 2016-05-02; the whole window ends by 2026-06-18.
- Left out, events and comparison stocks alike: a split in the window, an earnings report (8-K item 2.02) from two sessions before to two after the day, fewer than 15 of the 20 normal days.

## Measure
- Normal volume: median daily share volume of sessions -12 to -3 and +4 to +13. Both sides, because volume decays after earnings and vesting days often follow earnings. This is a measurement, not a trade, so later days are allowed.
- **Extra volume** = (volume of day 0 + volume of day 1) / normal - 2, in normal days. Each day is capped at five normal days.
- Less the mean of the same number over the comparison stocks: same band, same day, no past vesting day of either kind (even one insider) whose anniversary lies within five sessions. At least 20 of them.
- Mean over all events. Standard error clustered by month.

## Why 5%
Two readings of price impact, daily noise 2%:
- *Generous* (square-root rule: impact = daily noise x root of the share of a day's volume): 5% of a day gives 45 bps, half comes back = 22, less 5 of cost = 17. That is about the 15 a test can see. Less volume is out of reach even on the generous reading.
- *Modest* (1% of the company sold moves the price 1%, turnover 0.8% of the company a day): 5% of a day gives 4 bps. It takes 20% of a day for 16 bps of pressure, 8 coming back.
A sale known in advance should move the price less than either. All extra volume is counted as staff sales, which is generous.

## Verdict
- **Closed:** the mean is under 5% of a normal day in both sets.
- **Reopened** (one return test may be *registered*; not a candidate for a main test by itself): in at least one set the mean is 20% or more, its lower 95% limit is 5% or more, and it is 5% or more up to 2020 and since 2021.
- **Anything between: stays closed as "not shown".** No other k, window or list will be tried.
- A set with fewer than 200 events gives no verdict; it can't reopen.

## Information only
Large and mid separately; the share of predicted days on which at least one and at least three insiders really had the code again; the same measure on *actual* vesting days (known only afterwards); a placebo 30 sessions after each predicted day.
