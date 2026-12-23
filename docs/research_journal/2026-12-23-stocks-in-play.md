# 2026-12-23: opening-range breakouts in "stocks in play", the published day trade against real spreads

**Closed without a run.** The published edge is about 8 bps a trade before costs. The quoted spreads of such stocks cost 11.3 bps a round trip when counted kindly, and about 16 as the trade really goes. No return of any trade was computed, so this uses up nothing and counts as no trial.

**Question.** This project tried breakouts of the opening range only on the 100 largest stocks and on funds. The best-known published version trades the 20 US stocks with the most unusual opening volume, among thousands. Could it pay what a $1,000 account pays?

## What the paper did
Zarattini, Barbon and Aziz (2024), "A Profitable Day Trading Strategy For The U.S. Equity Market", [SSRN 4729284](https://ssrn.com/abstract=4729284), read as [full text from the University of St. Gallen](https://www.alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content) (extracted text, not the charts).

| | |
|---|---|
| Stocks | US listed, delisted ones included; open above $5; 14-day average volume of 1 million shares or more; 14-day average true range (ATR) above $0.50 |
| Choice | the 20 with the highest volume from 09:30 to 09:35 against the average of the 14 sessions before; at least 100% |
| Entry | long if the first five minutes rose, short if they fell; stop order at the high (low) of that range |
| Exit | stop at 10% of the ATR from the entry, otherwise 16:00 |
| Size | a stop costs 1% of the money given to that position; leverage up to 4 |
| Costs | **$0.0035 a share. The text mentions no spread and no slippage for this test** |
| Result, 2016 to 2023 | 41.6% a year, volatility 14.8%, Sharpe 2.81; 30-minute range: 2.3% a year, Sharpe 0.21 |
| By trade, in units of risk (R, the distance to the stop) | +0.08R on average with opening volume above 100% of normal, +0.38R above 3,000%, after commission |

- *No later test found* that charges the spread. A [replication on QuantConnect](https://www.quantconnect.com/research/18444/opening-range-breakout-for-stocks-in-play/) reports a Sharpe of 2.4 for 2016 only and, as far as we could see, names no cost model. Two of the paper's authors charge $0.001 a share of slippage in a later paper on SPY.
- The published rule depends on a stop that is only about 0.3% away. That is the whole problem: the risk unit is as small as the spread.

## The kill line, written before the first quote was read (01:21 ET)
**Published edge.** 41.6% a year is 14.2 bps of the account a day, longs and shorts together. Each of 20 names gets a twentieth and is traded with 1% divided by the distance to its stop, at most 4 times. So the edge per dollar traded is 14.2 bps divided by the dollars traded a day per dollar of account, plus the commission, which the result already paid. How many names break out, their stops and prices come from our sample.
*The paper's sizing is worded loosely.* A twentieth each fits its worst day of -1.61%; 1% of the whole account for each name would allow days of -20%.

**Cost, counted kindly.** Longs that broke out, weighted like the paper's positions: the quoted half-spread in the first 20 seconds of the minute after the breakout, plus the one five minutes before the close. Kind because most trades are stopped early, where spreads are wider, and because neither the slippage of the stop nor the price lost between the breakout and the order is charged.

1. **Main rule:** mean cost at or above the published edge: closed.
2. **One rescue, a spread filter known at entry:** only trades whose full spread at entry is at most a quarter of their share of the edge (in proportion to the stop). Worth a study only if one long trade a day or more is left, and its cost, with 80% of the exits taken five minutes after entry, is at most half its edge. The 80% follow from the paper's tables, where 17 to 24% of the 5-minute trades won in its best stocks.

*Two limits of this record.* The original file (01:21 ET) is not in the repo, and this entry was not committed before the quotes were read, so git can't show that the limits came first. And each half-spread was capped at 250 bps, as the original said, which favours the idea.

## The sample
- *Stocks:* `us_broad` large, mid and small, dead ones included, **without any company of the reserved half** (SPEC §9.4), about 730 a month. The reserve stays untouched: none of its opening minutes or quotes was asked for.
- *Days:* four random full sessions a year, 2016-05 to 2026-06-18 (the research cutoff), 44 in all. The numbers were read after 3, 16 and 35 days; the sample was completed all the same and the verdict never changed.
- *Data:* SIP minute bars 09:30 to 09:34 for everybody on the list, that day and the 14 sessions before; raw prices, splits applied as known on the day. For the 20 chosen names later bars only to find the minute of the breakout, then SIP quotes at three times. `data/stocks_in_play/`.

## Result (2026-12-23, 02:36 ET, all 44 days)
876 chosen names, 79% broke out, 376 of them upwards with a rising first candle (8.5 a day); 3 lack a quote and are left out.

| Bps of the amount traded, a round trip | | 95% interval (days resampled) |
|---|---|---|
| **Published edge before costs** (6.1 after commission + 1.7) | **7.9** | 7.4 to 8.4 |
| **Cost, counted kindly** | **11.3** (median 9.2) | 10.0 to 12.6 |
| Cost less edge | 3.4 | 2.2 to 4.6; above zero in all 1,000 draws |
| Cost with 80% stopped early | 15.7 | 13.9 to 17.8 |

- **Main rule: closed.** The intervals cover only which days were drawn. The published figure has its own error: a Sharpe of 2.81 over eight years means about ±1.5 bps (rough), so the edge could be about 9.4, still below the kind cost of 11.3. *In the paper's own years, 2016 to 2023,* the gap is smaller: edge 7.9, kind cost 9.7 (8.6 to 10.8), likely cost 13.4 (11.9 to 15.0). There the kind cost alone would not rule out the top of the published range; the likely cost does. This split was looked at after the verdict (by the audit).
- **Spread filter: closed.** One trade in 44 days would pass; one a day was needed.
- **In units of risk:** the stop is 31 bps away on average. The edge is 0.25R before costs, the kind cost 0.36R, the likely one 0.50R.
- *Even the paper's best group,* 0.38R for opening volume above 30 times normal, comes to about 13.5 bps with our stops: above the kind cost, below the likely one. Our lists held 3 such long breakouts in 44 days.

| Median half-spread, bps | after the breakout | 5 minutes later | 5 minutes before the close | trades |
|---|---|---|---|---|
| all | 7.1 | 5.9 | 1.8 | 373 |
| rank 1 to 5 by opening volume | 8.4 | 7.1 | 2.1 | 94 |
| rank 11 to 20 | 6.5 | 5.6 | 1.6 | 184 |
| under $50 million a day | 11.7 | 9.7 | 2.8 | 58 |
| over $250 million a day | 5.8 | 4.7 | 1.3 | 79 |
| breakout in the first minute (09:35) | 8.9 | 6.9 | 1.6 | 141 |
| breakout after 10:05 | 3.3 | 3.8 | 1.7 | 55 |
| 2016 to 2019 | 5.9 | 4.9 | 1.4 | 142 |
| 2024 to 2026 | 10.1 | 9.9 | 2.7 | 98 |

The spreads are wider in the latest years, after the paper's sample.

## What this does not show
- **Not that the paper is wrong.** Its gross result was not checked. It may be right and still not be tradable at the quoted spread.
- *Our list is smaller than the paper's:* half of 1,500 companies, about 110 a day pass its filters, so our 20 names are less unusual (opening volume 3.2 times normal in the middle). More extreme names may have a larger edge. The spread is no lower there: it rises with rank (the 3 trades above 30 times normal were cheaper, too few to say).
- *Longs only,* while the published edge covers both directions; the paper doesn't split them.
- *Quoted spreads.* Retail orders are often filled inside the quote. At half the quoted spread the cost would be 5.6 bps (kind) or 7.9 (likely), against an edge of 7.9: about 2 bps left or nothing. The backlog's rule asks for an edge of three times the round trip.
- *Late breakouts are cheaper to trade.* That was seen after the kill line and the paper says nothing about their edge, so it isn't a rescue.
- The spread measured is the one after the breakout minute, not at the instant of the breakout, when it is probably wider.

## Decision
**Closed:** the published rule, on our stocks, for orders that pay the spread. The spread filter is closed with it. No study script was built, because the kill line was set to decide exactly that.

**Not closed:** breakouts with a stop many times wider than the spread, which is another rule with no published result behind it.

**What would reopen it:** measured fills of our own small orders in such stocks in the first half hour that cost under 2 to 3 bps a round trip, all in (a third of the edge).

**For later studies:** a stop at 10% of the ATR is about 31 bps from the entry. Any rule with such a stop pays a third to a half of its risk to the spread before it starts.

## Commands
From the main checkout, with the worktree's code on `PYTHONPATH`. Nothing opens a database.

```
python docs/research_journal/scripts/2026-12-23-stocks-in-play.py check      # seconds
python docs/research_journal/scripts/2026-12-23-stocks-in-play.py collect    # 20 minutes, 88 calls a minute; resumes; not 01:40 to 02:30 or weekdays from 08:45 to 16:30
python docs/research_journal/scripts/2026-12-23-stocks-in-play.py report     # seconds
```
