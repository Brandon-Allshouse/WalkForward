# 2026-12-23: do SPAC shares reach their trust value before the right to redeem ends?

**HOLD: no quotes and no run before 2027-01-01.** The sample can be used unseen only once; from then on it is decided first whether it serves a main test. Before that, an audit reads at least 40 more trust values.

**Exploration, no points. Not run yet.** The best outcome is a lead for a paper shadow.

**Question.** A SPAC keeps its investors' cash in a trust until it merges. Before a vote on a merger or an extension, holders can ask for their part of the trust; if the SPAC gives up, everybody is paid. Shares often cost less than that part. Does the gap close in the last sessions before the right ends? If yes, a trade of a few days may exist. If no, only holding for months until the payout is left.

**Why run it?** It is the first idea here with a floor under the price and no forecast. One run answers both questions, on votes and payouts of ten years.

## Pre-registration (written 2026-12-23 from 04:50 ET, before any past price was fetched)

**Known when written, so this is not blind**
- *Today's gaps* (backlog, "SPACs below trust value"): on 2026-12-22, at the ask, eleven names with 60 to 120 days left stood about 0.6% below trust value. None of them is in this sample.
- *Seen by accident:* while building the reader, closing prices that five proxy statements quote for one day, weeks before the vote (2019, December 2022, May 2023, February 2025). In two the gap was zero, in one (December 2022) about 1%, one was above trust value, one we did not compare. One closing price of July 2018 was seen the same way. The reader now cuts every sentence with a market price before anything is stored.
- *Published:* discounts of about 3.6% a year in April 2022 ([article](https://www.wealthmanagement.com/alternative-investments/spacs-hold-345b-free-money-investors), search summary only) and trades below trust value before and after 2010 ([thesis](https://digitalcommons.bowdoin.edu/honorsprojects/412), 1,057 SPACs). We found no study of the last sessions.

**Data**

| What | Source |
|---|---|
| Votes: definitive proxy statements and merger prospectuses (DEF 14A, DEFM14A, 424B3), 2016 to June 2026 | Full-text search of the SEC and the filings themselves |
| Payouts without a merger: 8-K and its press releases | Same |
| Trust value a share, end of the right, share symbol | Read from these filings by script |
| Bid and ask, ten minutes before the close | Alpaca, SIP quotes, by the symbol of that day |
| Three-month Treasury bill rate | US Treasury, stored |

**Events**
- *Found by words, not by a list of companies.* The search asks for filings that contain "trust account", "public shares", "redeem" and "two business days" (votes), or for notices with "trust account", "public shares" and one of four phrases about paying out. No list of today's SPACs, no industry code and no price is used, so SPACs that merged, failed or vanished are found like the others.
- *Not found:* a SPAC whose deadline passes without such a notice, and filings with other words.
- *From 2016-02-01 to 2026-06-22* (date of the sale), before the research cutoff of six months.

**When does the right end?**
- *Vote:* the date by which shares must be delivered or redemption asked for, usually 17:00 New York time two business days before the meeting. **Dates from the merger contract never count** (in the check of today's names, two such dates had been taken for deadlines). Rule for the reader, fixed before any price:
  - the filing names the end, and it lies within four days of "two business days before the meeting": it counts;
  - the filing says "two business days before" and names only the meeting, or the named date is the meeting itself or later: two sessions before the meeting count;
  - the filing names the end, but no meeting is found: it counts;
  - otherwise the event is left out and counted in the table below.
- *Payout:* the last trading session that the notice names, or the session before the payout date.
- *Symbol:* the common share on the first page of a report, or the symbol that also exists with the ending of a unit. The new company's symbol has no units, so it isn't taken by mistake.
- *Two filings, one event:* the merged company often files the same vote under its own number. The same symbol, or the same company, within 30 days counts once, with the first filing.
- *A date that moves* by up to 30 days belongs to the same vote. The first date stays, because it was the known one. A later end would only have given more time.

**Last session for the sale.** To redeem, a buyer must hold the shares when the right ends, and delivery took three sessions until 2017-09-01, two until 2024-05-24, and takes one since. So the last buyer who can still redeem buys that many sessions before the end. **We sell on that session at the latest.** On the next one the price can fall like a stock on its ex-dividend day, and after the end the shares are no longer covered by the trust: whoever still holds them owns the new company or waits for the next vote.
For a payout it is the last trading session; there the right doesn't end, the shares are paid.

**Trust value known on the day**
- The newest value a share that the company itself stated in a filing of an earlier day, at most 60 days old. Accepted are numbers from $9.90 to $15.00 that the text calls approximate, expected or illustrative and ties to the trust or the redemption. $10.00 counts only if no other number is named, as it is also the price of every offering. A value more than 1% below an earlier one of the same company isn't used: trust money a share doesn't shrink, so it was misread.
- If the number belongs to a past date, it grows from there at 79% of the bill rate of the session before (the rest is tax). A forecast for the day of the meeting doesn't grow.
- *The final redemption price* is not used. It is known only later and not for every event; if the result is a lead, the audit compares it.

**Main measure:** the sale at the bid, ten minutes before the close of the last covered session. Gap = trust value known then over bid, less one. Median over all events with a value and a symbol.
- **Stop line: a median gap above 0.3%.**
- *No quote on that session:* the event counts with the largest gap there is. It isn't dropped.

**Trade.** One version
- *Buy* at the ask, ten minutes before the close, five sessions before the sale. If the filing came later than that, on the first session after the filing's date. At least one session lies between purchase and sale.
- *Only if* the known trust value is at least **0.5%** above the ask. Why 0.5%: if the stop line's 0.3% stays open, 0.2% is left for five sessions, about three times what bills pay in that time. A lower limit would buy names whose gain can't exceed bills by much, a higher one would leave too few trades. No other limit is tried.
- *Sell* at the bid on the last covered session. We never redeem ($100 a request at Alpaca) and never hold beyond it.
- *Costs:* 1x is the quoted bid and ask of that minute. 2x takes another half spread on each side.
- *Judged:* the return beyond Treasury bills for the calendar days held.
- *A share that can't be sold* (no bid on the day of the sale) counts as -10%, or as the worst trade of the sample if that is lower.

**Special cases**
- *Announced deal, price above trust value:* the event stays in the main measure, with a negative gap (it can be sold at trust value or better). It isn't bought, as there is no discount.
- *Halted or delisted before the sale:* no quote, so the worst case, as above.
- *Left the exchange before the filing:* names whose symbols show it (five letters ending in F) are left out beforehand, since we couldn't buy them. Others without any quote stay in the main measure as the worst case and are never bought.
- *Quote far off* (middle price under half or over three times the trust value): the symbol belongs to another company; treated as no quote.
- *Extensions without the holders' consent* change the SPAC's own deadline, not the events here, which start from a filed vote or payout notice.
- *Money that leaves the trust:* tax and working capital (interest paid out before the vote), up to $100,000 of closing costs and creditors' claims at a payout. The company's own estimate usually counts the first, not always the others. So the trust value can be a little too high, which makes the gap look too large.
- *After large redemptions* few shares are left and spreads are wide. Those costs are in the bid and ask.

**Verdicts**
1. **Unusable:** more than 20% of the events have no quote at any of the three sessions asked for. Then our source lacks the dead symbols, and nothing is concluded.
2. **Closed, the gap stays open:** the median gap at the sale is above 0.3%. Then selling in the market isn't a way out, and slow holding could only work through a payout.
3. **Lead,** if the median is within 0.3% and all of these hold for the trades:
   - at least 100 trades;
   - mean above bills with **t of at least 2.5** at 1x (all trades of one month count as one group);
   - mean above zero at 2x;
   - above zero in the earlier and in the later half of the trades;
   - above zero without the best 5% of the trades, so that a few jumps on deal news don't carry it.
4. **The gap closes, no short trade:** the median is within 0.3%, but one of these fails. Then the idea is left for slow holding only, which our five-session limit forbids.

**Reported, not judged:** votes and payouts apart, each year, the gap two sessions earlier and at the purchase, the share sold within 0.3%, the spread, the median without the unquoted events.

**All of these limits were fixed before a price was fetched.** The reading rules were built on 90 random filings and corrected on others while collecting, by looking at dates, values and symbols only. After the commit no filter is added; if one is needed, the study is void and says so.

**Trials logged: three.** All trades (the run), votes alone, payouts alone.

## Coverage

**Final** (2026-12-23, 05:53 ET): all filings are read and the missing symbols are looked up. No price was fetched.

Filings read: 2,857 proxy statements and prospectuses, 2,065 notices (8-K). In 2 proxy statements the two dates disagree; in 465 no end of the right was found.

| Year of the sale | Votes | Payouts | With value and symbol | Of these, time to buy |
|---|---|---|---|---|
| 2016 | 17 | 1 | 16 | 16 |
| 2017 | 24 | 2 | 25 | 25 |
| 2018 | 39 | 2 | 37 | 37 |
| 2019 | 54 | 4 | 55 | 53 |
| 2020 | 119 | 1 | 115 | 114 |
| 2021 | 235 | 0 | 226 | 226 |
| 2022 | 350 | 43 | 368 | 366 |
| 2023 | 587 | 114 | 631 | 622 |
| 2024 | 301 | 12 | 266 | 257 |
| 2025 | 183 | 2 | 123 | 121 |
| 2026 | 89 | 0 | 60 | 60 |
| All | 1,998 | 181 | 1,922 | 1,897 |

- *Checked by eye:* 20 random events with the sentences they were read from. **All 20 ends of the right were right,** and none came from a merger contract. In an earlier sample all 20 ends were right too, but 3 of 20 trust values were wrong (a price paid months before, a number for a later meeting, Singapore dollars). The rules now refuse such numbers; in the second sample no value was wrong, though one was old and one had no date.
- *So expect a few percent of wrong values.* They matter: a value that is too high looks like a discount and would be bought. The audit must check at least 40 more events, among them those with the largest stated value against the company's last one.
- *Payouts are incomplete.* Many notices name no date for the end of trading (up to about 260 notices since 2022 mention a redemption but give the reader none; not all are payouts).
- *Votes on one company repeat:* some SPACs asked their holders four or five times.

## Power (assumed figures, no data)

- *Trades:* with about 2,000 usable events, perhaps 15% stand 0.5% below trust value five sessions before the end, so about 300 trades in some 50 months.
- *Noise:* about 0.8% a trade. Trades of one month move together, so the error of the mean is about 0.07%. A lead needs about 0.18% a trade beyond bills.
- *If half of a typical gap of 0.6% closes* and the spread takes 0.1%, 0.2% is left: a chance of about 60% to reach t 2.5.
- *Our guess* is 0.05%, give or take 0.15%, as many of the apparent gaps will be misread values or shares nobody can sell: **about 20% to reach the t, 15% for a lead.** The median test is about even.
- *Chance to earn money: about 5%.* Few SPACs end each year now, and the gain is a few dollars a trade.
- *It uses up this sample.* From 2027-01-01 an idea like this could be a main test with points. Running `study` before that date gives that up. To be decided before the run.

## Weaknesses

- A script reads values and dates. Errors remain; a wrong date can put the sale after the right has ended, which hurts the result, or too early, which hides part of the gain.
- Most events fall in 2022 and 2023, when hundreds of SPACs ended at once and bill rates were high. A lead would mostly describe those years.
- Quotes ten minutes before the close, not fills. The displayed size is at least 100 shares, about $1,000, which is our whole account.
- The deadline of our broker for passing on a request can be a day earlier than the filing's. Buyers with such brokers leave earlier than assumed.
- The engine doesn't run this. A lead would need a strategy first.
- Money: even at 0.3% a trade and with the whole account in each, 20 trades a year are about $60 on $1,000.

## How to run

In the main checkout, on the Windows host, in this order:
1. `check`, then `collect` (SEC only, about 25 minutes, resumable), `sample` and `coverage`. No price. Filings are read; the symbols were still being filled in when this was written, so `collect`, `sample` and `coverage` run once more and the final table replaces the one above.
2. Audit, then commit this entry and the script.
3. `quotes`: about 6,000 calls, two hours at 50 a minute. It stores them and prints counts, never a price.
4. `study`, once.
5. `register`, only if the registry was locked.

`quotes` and `study` refuse without the commit, with a table that doesn't fit, or after a first run.
