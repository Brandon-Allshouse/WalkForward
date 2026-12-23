# 2026-12-22: owning stocks before their expected earnings and dividend dates

**Question.** Stocks are said to earn more in the days around earnings reports (Frazzini and Lamont; Barber and others) and in the days before a dividend (Hartzmark and Solomon). Does a five-session hold earn it after costs?

## Pre-registration (written 2026-12-22 15:42:27 ET, before any return below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 50 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Expected date, known in advance.** Last year's date plus 364 days, moved to the next session if closed. The real date is never used.

- **A. Earnings.** Dates: the first tradable session after each SEC results filing (8-K item 2.02), a filing within 45 days of the company's previous one ignored. Buy at the close five sessions before the expected session E, sell at E's close.
  Skipped if results were already filed in the 45 days before buying.
- **A2.** The same, sold one session earlier (four sessions), to avoid the report itself when the forecast is right.
- **B. Dividends.** Dates: ordinary US cash dividends at least 60 days after the previous one, companies that paid in the 120 days before buying. Buy at the close six sessions before the expected ex-date, sell at the close before it.

**Stocks.** The largest 100, point-in-time (us_broad:large), 2016-05-02 to 2026-06-18, price of $10 or more, corporate-action days excluded as elsewhere; dividends from 2017 (the data starts in 2016).
Excess is against the average of the same band's stocks in the same tenth by 20-session return, without an event that day. Costs: measured half-spread by volume and price, each way. Machinery: the insider study's.

**Each of A, A2 and B passes with** net excess t >= 2 (daily average of open positions, Newey-West), above zero at 2x, net above zero in 2016-2020 and 2021-2026, and gross above zero when bought a session later. A version that passes
is then run once, unchanged, on us_broad:mid (unseen) and must have net t >= 1.65 there to be a candidate.

**Known when written.** Drift after earnings was studied here on the same filings (2026-12-21-earnings-drift). No return before an expected date was. In earnings season the control stocks are often close to a report too, which hides part of A.

**Trials logged:** three. **Expected.** All fail: large stocks, published effects.

## Results (2026-12-22): all three fail; mid-size stocks are not run

| | Trades | Gross a trade | Cost | Net a day (t) | 2016-2020 / 2021-2026, net a day |
|---|---|---|---|---|---|
| **A. Earnings, five sessions** | 2,395 | -3.2 bps | 12 bps | -2.2 bps (-0.50) | +3.4 / -6.3 |
| **A2. Sold a session earlier** | 2,395 | +5.6 bps | 12 bps | -2.9 bps (-0.60) | +2.3 / -6.8 |
| **B. Before the dividend** | 2,248 | +6.8 bps | 12 bps | +0.2 bps (0.07) | -3.0 / +2.5 |

- The forecasts were good enough: 62% of earnings and 73% of dividend dates within one session, 92% and 95% within five (measured before the returns were computed).
- Gross gains are at most half the cost of trading. The rule asked for a pass here before mid-size stocks, so those stay unused.
- The earnings set has about 240 trades a year, not 400: companies that file other results in between are skipped, as registered.

Run: 20261222-204317-27243d36. Three trials; the registry counts 27,200.
