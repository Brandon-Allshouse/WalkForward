# 2026-12-22: buying the day's losers for the last half hour

**Result (2026-12-23): both versions falsified, finished for good.** Run once at 04:01 ET. The result is at the end; the text before it is as it was committed.

**Question.** Do the day's worst large stocks rise from 15:30 to the close by more than it costs to trade them?

## Pre-registration (written 2026-12-22 15:40 ET, before any minute bar was fetched or any return of this rule computed)

**Known when written.** Baltussen, Da and Soebhag, "End-of-Day Reversal" (September 2026 version, US stocks, 1993-2024): the worst fifth by return from yesterday's close to 15:00 earns
+3.1 bps from 15:30 to 16:00 weighted by size (t 7.7) and +6.6 equally weighted (t 13.8); the worst tenth +4.8. In the *largest* fifth of companies, the closest to ours, only +2.2 (after factors, t 5.7).
All before costs, and the authors say it may not pay after them. Their reasons: retail investors buy the dip, short sellers stop opening positions. Here, the last half hour of SPY and QQQ had no edge
(2026-12-21-intraday-momentum, 2026-12-21-big-move-close), and the 30-minute model earned no more than its costs (2026-12-22-intraday-costs). No return of single stocks in this half hour, sorted by the day's fall, was looked at.

**Data: what is missing.** There are no market-wide (SIP) minute bars of stocks on this computer, only of 15 ETFs. Share of the top 100's member-months with local minute bars:

| | 2016-2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|
| SIP | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| IEX (one exchange) | 0% | 49% | 98% | 99% | 98% | 99% | 100% | 100% |

IEX is not used: it starts in July 2020, so 2016-2020 couldn't be judged, and its last trade is often minutes old, which makes a rule that buys what just fell look better than it is.
Instead `fetch` gets the SIP bars of every member on every session, one request a session (2,548). So no stock is left out because we happen to lack its bars. `build` prints the real coverage by year,
before any return: members, without a recent corporate action, with a ranking price, buyable. It goes into this file before `study` runs.

**Rule.**
- *Names:* the point-in-time top 100 (`us_broad:large`), without those that had a corporate action on that session or the one before.
- *Ranking:* return from yesterday's official close to the last trade before 15:00 (from 14:30 on; without one the name isn't ranked).
  This is the paper's choice, and not 15:15: it is what the published evidence is about, and the half hour's gap keeps a last trade at the bid from looking like a fall and then a rise.
- *Trade:* at 15:30 buy the 10 worst, a tenth of the account each, at the open of the 15:30 bar. If there is no trade in that minute, the first within five minutes; otherwise the slot stays in cash and nobody takes it.
  Sell in the closing auction, at the daily bar's close (the official price in 99.8% of the cases, with the known errors corrected).
- On half-days everything is counted from the 13:00 close. Nothing is held overnight. One version, no other times or numbers tried.

**Period.** 2016-05-02 to 2026-06-18: 2,548 sessions.

**Costs,** by stock, from `configs/costs/us_stocks_intraday.yaml` (price at yesterday's close, dollar volume of the 60 sessions before):
- *Buying:* the half-spread for the last 30 minutes, 2 to 6 bps in the top tier.
- *Selling in the closing auction:* the half-spread for the last 5 minutes, 1 to 4 bps. An auction has one price and no spread, so this is a stand-in, chosen because it is measured by stock and because fractional shares
  may not be accepted in the auction; then the sale is a market order just before it. The earlier formula (2026-12-22-opening-auction-cost) gives 3.5 bps, but mostly for the impact of a $10,000 order. Ours are $100 to $500.
- *Fee:* one cent a sale: 1 bp of $100, 0.2 bp of $500. 2x doubles all three.

A typical round trip is about 4 bps for a $50-200 stock, 6 for $200-400 and 11 above $400.

**Aggressive version, judged alone:** the same with the 2 worst names, half the account each. Also reported: worst day, deepest fall, longest losing run, and the chance that $1,000 falls to $500 within a year (10,000 years
drawn from blocks of 10 sessions; a crash the sample doesn't have can't show up).

**Controls.** (a) The average of all ranked names over the same half hour, scaled to the share invested. (b) 500 draws of as many random ranked names each session; reported, not a rule.

**A version passes if all hold:**
0. *gate:* at least 5 bps a trade before costs. Below that the idea is finished: no other times, sizes or filters, whatever the other rows say;
1. net return a day above zero with t >= 2;
2. above zero at 2x;
3. above zero at 1x in 2016-2020 and in 2021-2026;
4. before costs, above the average ranked name with t >= 2;
5. Sharpe above SPY's with a paired t >= 2.

t values are Newey-West with 10 lags over all sessions (the paired one is the usual plain t). A session without a trade counts as zero.

**What could be seen.** If a day's result varies by about 40 bps for ten names and 80 for two (assumed, not measured), t = 2 with 80% power needs a mean of about 2.3 and 4.5 bps a day after costs. Rule 5 is harder: SPY's Sharpe is 0.89
in this period, so ten names need a Sharpe of about 1.5 at the least, or roughly 4 bps a day after costs.

**Trials logged:** two. The registry held about 27,170 before today's later studies.

**Expected: both falsified,** the ten most likely already at the gate: 3 to 5 bps before costs against 5 to 7 of costs. Two names may pass the gate, with a result too noisy to tell from luck.

**Weaknesses known now.** The bar's open is the first trade of the minute, not a quote, and a trade at the bid flatters a purchase; the half-spread charge covers this only on average. The cost table is the
75th percentile of all large stocks, and a day's worst losers may be dearer. Two versions are judged without a correction for two tries. A stock halted into the close is sold at its last price. Up to 385 daily closes that may be wrong
were left uncorrected in all bands together, 79 of them in March 2020.
**If one passes:** a candidate only. Next: real quotes at 15:30 for its trades.

## Amendment 1 (2026-12-22, 23:34 ET): a stricter check for wrong companies

Written before any minute bar was downloaded (`data/last_half_hour` did not exist) and before any return of this rule was computed. The names, times, costs and
pass rules stay as they are; this can only take prices out.

**Why.** Minute bars are asked for by today's ticker. An audit by reading and counting (no returns) looked at the sample's 488 members and 254,800 member-days:
- *Renamed:* 21 pairs traded under an earlier ticker while in the sample, 5,984 member-days. Six make up 5,200 of them (SQ, FB, UTX, PCLN, DWDP, ANTM); the other 15 have 784 together.
- *Reused:* 12 tickers belonged to another security at another time (ANAC, APC, ARIA, BBBY, CA, EMC, LB, MBLY, MON, NIO, SE, XL), 1,701 member-days.
- In IEX minute bars since July 2020, none of 9,788 sessions of 40 such names was outside the day's range. Earlier years are untested.

The first check allowed 0.1% of all rows, about 250, to have a purchase price outside the day's range. So any one of those 15 pairs could have been the wrong company throughout and still
pass. The odd rows stayed in, and the ranking price wasn't checked at all, although a wrong one looks like a huge fall and lands among the ten worst.

**Now, in `build`:**
1. *Both prices* are compared with the day's market-wide low and high. If either is outside by more than 1%, the stock is not ranked that day and the next worst moves up. The range is known only after the close, but a real trade
   always lies inside it: the check finds wrong data and says nothing about who wins.
2. *Printed:* odd rows by symbol, and separately every renamed pair and reused ticker with its rows, ranked rows and odd rows.
3. *It stops* if a symbol has more than 2 odd rows and more than 1% of its own rows, or if all odd rows are more than 0.02% of all rows (about 50, a fifth of what was allowed). By arithmetic: a wrong company is outside nearly always, so
   even the shortest renamed pair (5 member-days) is caught, while a name with ten years of rows may have 25 stray prints. 50 rows are 0.2% of the 25,480 purchases, if every one of them were bought.
4. If it stops, the cause is found and written here, with a date, before `study` runs. The limits are not raised.

**What it can't see:** a wrong company whose price happens to be close to the right one. `study` refuses a panel built before this check. The files of `fetch` are unchanged.

## Coverage (2026-12-23, 03:02 ET, printed by `build`; no return computed)

| Year | Sessions | Member-days | Without a recent corporate action | With a ranking price | Buyable | Of these, in the first minute |
|---|---|---|---|---|---|---|
| 2016 | 170 | 17,000 | 16,581 | 16,528 | 16,528 | 16,491 |
| 2017 | 251 | 25,100 | 24,493 | 24,449 | 24,449 | 24,381 |
| 2018 | 251 | 25,100 | 24,513 | 24,455 | 24,455 | 24,393 |
| 2019 | 252 | 25,200 | 24,627 | 24,558 | 24,557 | 24,490 |
| 2020 | 253 | 25,300 | 24,788 | 24,764 | 24,764 | 24,703 |
| 2021 | 252 | 25,200 | 24,781 | 24,721 | 24,720 | 24,603 |
| 2022 | 251 | 25,100 | 24,527 | 24,513 | 24,497 | 24,426 |
| 2023 | 250 | 25,000 | 24,435 | 24,422 | 24,417 | 24,227 |
| 2024 | 252 | 25,200 | 24,612 | 24,612 | 24,596 | 24,308 |
| 2025 | 250 | 25,000 | 24,480 | 24,472 | 24,442 | 24,272 |
| 2026 | 116 | 11,600 | 11,340 | 11,340 | 11,340 | 11,338 |
| **All** | 2,548 | 254,800 | 249,177 | 248,834 | 248,765 | 247,632 |

All 2,548 sessions are there. No price lies outside the day's range (odd prices: 0), and no ranked row lacks a daily range to check it against. Script and rules are as committed in b9b195e; a code review the same night found nothing to change in them.

## Commands (main checkout as working directory)

```
S=docs/research_journal/scripts/2026-12-22-last-half-hour.py
python $S check
python $S fetch    # network, after the close; about 85 requests a call: repeat until "0 months left" (about 30 times)
python $S build    # offline; prints coverage and odd prices only
python $S study
```

## Result (run once, 2026-12-23, 04:01 ET, run `20261223-090122-5c55764c`)

**Both falsified.** The day's ten worst large stocks rose by 1.6 bps from 15:30 to the close, and trading them cost 5.8. The gate asked for 5 bps before costs. In the words of rule 0: "Below that the idea is finished: no other times, sizes or filters, whatever the other rows say."

| 2,548 sessions | Ten worst | Two worst (aggressive) |
|---|---|---|
| Trades | 25,472 | 5,094 |
| **Gain before costs, bps a trade** (gate: 5) | **1.6** (t 1.73) | **0.7** (t 0.46) |
| Costs, bps a trade | 5.8 | 5.2 |
| After costs, bps a day | -4.2 (t -4.43) | -4.4 (t -2.84) |
| At 2x costs | -10.1 | -9.6 |
| After costs, 2016-2020 / 2021-2026 | -2.8 / -5.5 | -0.2 / -8.1 |
| Before costs, above the average ranked stock | +1.8 (t 3.10) | +0.9 (t 0.64) |
| Random draws beaten | 100% | 93% |
| Sharpe at 1x (SPY 0.89) | -1.52 (paired t -6.19) | -0.97 (paired t -4.55) |
| Worst day | -4.6% | -6.7% |
| Deepest fall | -72% | -77% |
| Longest losing run | 14 days | 13 days |
| Chance that $1,000 falls to $500 within a year | about 0 | about 0 |

| Rule | Ten worst | Two worst |
|---|---|---|
| 0. Gate: 5 bps before costs | fails | fails |
| 1. Above zero after costs, t of 2 | fails | fails |
| 2. Above zero at 2x | fails | fails |
| 3. Both halves above zero | fails | fails |
| 4. Above the average stock, t of 2 | **holds** | fails |
| 5. Sharpe above SPY's, paired t of 2 | fails | fails |

- *What is there:* the ten worst did a little better than the average large stock (+1.8 bps, t 3.10). That is close to the +2.2 bps published for the largest companies, and a third of the costs.
- *Expected* were 3 to 5 bps before costs for the ten, and a chance for the two to pass the gate. Both came out lower.

**By year,** bps a day before costs

| | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (to June) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Ten worst | 3.2 | 2.4 | 1.5 | 3.6 | 4.0 | 0.3 | 3.8 | 1.1 | -8.6 | -3.4 | 21.2 |
| Two worst | 3.2 | 4.5 | 5.7 | 5.8 | 4.3 | 1.2 | 6.7 | 2.7 | -21.6 | -13.6 | 20.2 |

**Nothing can be picked from 2024 to 2026.** For the ten worst, 2024 lost clearly (t -3.9), 2025 lost a little (t -0.8), and the first half of 2026 gained clearly (t 3.2; Newey-West with the study's 10 lags). These three t values were worked out afterwards.
- Trading the opposite would have looked right after 2024 and 2025, and wrong in 2026. Trading the rule now because of 2026 would be the same mistake.
- 2026 is 116 sessions, one of eleven periods, seen after the fact. Without it the ten worst earned 0.7 bps before costs over the other ten.
- No reason for the swings was named beforehand, and rule 0 rules out looking for a filter.

**Trials logged:** two, as planned. The registry stood at 32,447 afterwards.

**Which version ran.** The main checkout was at c1d0ad9. The script was last changed in b9b195e, so it is the same there and in 0585e5e (`git diff c1d0ad9 0585e5e` on it is empty). This entry differs between the two only by the 19 lines of the coverage table; the rules are the same. The table was committed at 03:03 ET, before the run.

**What stays closed:** buying the day's losers among the 100 largest stocks for the last half hour. Smaller companies were not tested here.
