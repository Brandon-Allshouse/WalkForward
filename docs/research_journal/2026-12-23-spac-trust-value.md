# 2026-12-23: do SPAC shares reach their trust value before the right to redeem ends?

**HOLD: no quotes and no run before 2027-01-01.** The sample can be used unseen only once; from then on it is decided first whether it serves a main test. `quotes` and `study` refuse until that day.

Decided on 2026-12-24: exploration, on 2027-01-09 (amendment at the end).

**Changed on 2026-12-23 after an audit, before any price was fetched.** The table "Changes after the audit" lists every changed rule with its reason. The rules below are the new ones.

**Exploration, no points. Not run yet.** The best outcome is a lead for a paper shadow.

**Question.** A SPAC keeps its investors' cash in a trust until it merges. Before a vote on a merger or an extension, holders can ask for their part of the trust; if the SPAC gives up, everybody is paid. Shares often cost less than that part. Does the gap close in the last sessions before the right ends? If yes, a trade of a few days may exist. If no, only holding for months until the payout is left.

**Why run it?** It is the first idea here with a floor under the price and no forecast. One run answers both questions, on votes and payouts of ten years.

## Pre-registration (written 2026-12-23 from 04:50 ET, before any past price was fetched)

**Known when written, so this is not blind**
- *Today's gaps* (backlog, "SPACs below trust value"): on 2026-12-22, at the ask, eleven names with 60 to 120 days left stood about 0.6% below trust value. None of them is in this sample.
- *Seen by accident:* while building the reader, closing prices that five proxy statements quote for one day, weeks before the vote (2019, December 2022, May 2023, February 2025). In two the gap was zero, in one (December 2022) about 1%, one was above trust value, one we did not compare. One closing price of July 2018 was seen the same way.
- *Seen by accident in the audit (2026-12-23):* one market price of AQU in a stored proxy text of 2026-04-28 ("quoted price"). It was compared with nothing.
- *Seen by accident while fixing (2026-12-23):* the range in which one SPAC (FSAC) had traded between its offering and December 2018, in a prospectus of 2018-12-20. It was compared with nothing; no rule was chosen by it.
- The reader cuts every sentence with a market price before anything is stored. After these two, more words count as signs of a price, and all stored texts were cleaned again.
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
  - the filing says "two business days before" and names only the meeting, or the named date is the meeting itself or later: two business days before the meeting count (Columbus Day and Veterans Day are none);
  - the filing names the end, but no meeting is found: it counts;
  - otherwise the event is left out and counted in the table below.
- *Payout:* the last trading session that the notice names, or the session before the payout date.
- *Symbol:* the common share on the first page of a report, or the symbol that also exists with the ending of a unit. Only filings from before the purchase count. The new company's symbol has no units, so it isn't taken by mistake.
- *Two filings, one event:* the merged company often files the same vote under its own number. The same symbol, or the same company, within 30 days counts once, with the first filing.
- *A date that moves* by up to 30 days belongs to the same vote. The first date stays, because it was the known one. A later end would only have given more time.

**Last session for the sale.** To redeem, a buyer must hold the shares when the right ends, and delivery took three sessions until 2017-09-01, two until 2024-05-24, and takes one since. So the last buyer who can still redeem buys that many days of delivery before the end. On Columbus Day and Veterans Day the exchange is open but nothing is delivered, so they don't count. **We sell on that session at the latest.** On the next one the price can fall like a stock on its ex-dividend day, and after the end the shares are no longer covered by the trust: whoever still holds them owns the new company or waits for the next vote.
For a payout it is the last trading session; there the right doesn't end, the shares are paid.

**Trust value known on the day**
- *Which number:* the newest value a share that the company itself stated in a filing of an earlier day, at most 60 days old. Accepted are numbers from $9.90 to $15.00 that the text calls approximate, expected or illustrative and ties to the trust or the redemption. $10.00 counts only if no other number is named, as it is also the price of every offering.
- *Refused:* the price for converting preferred shares, a liquidation preference, a forecast for a named day after the meeting, a number for a day more than 200 days back, the deposit of the offering ("initially"), and what earlier holders were paid. A pro forma number counts only if there is no other.
- *Several numbers in one filing:* the one named most often, unless another belongs to a later day.
- *Before taxes:* if the company says so, its number after taxes counts, if it names one. If not, **the event is unsure: no purchase, and not judged.** "Less any owed but unpaid taxes" doesn't count if the filing goes on that no such taxes are owed.
- *Taxes open (rule fixed on 2026-12-23, before any price):* if the filing only says that the trust money includes "interest not previously released to the company to pay its taxes", the value stays sure, as that is the usual definition of the redemption price. The event gets a mark, also if only the value at the sale is of that kind. The result is worked out a second time without the marked events (see Verdicts).
- *Against the last accepted value of the same company:* a new one may be at most 1% lower, and at most 2% plus 10% a year higher. Otherwise it is refused, and the event has no value. If the company's next filing confirms a refused number, that one counts from then on. 21 larger rises were read by eye and accepted, because trust money divided by public shares in the same filing confirms them; the script lists each. Two numbers that the company itself corrected are left out.
- *Trust money divided by public shares,* where a filing names both: if the result is more than 0.5% below the stated value, the event is unsure as well.
- *Growth:* a number for a past day grows from there at 79% of the bill rate of the session before (the rest is tax). The day is the newest one in the number's own sentence, the record date included. A forecast for the day of the meeting and the price in a payout notice don't grow.
- *At the sale* the newest value known then counts, at the purchase the one known then.
- *The final redemption price* is not used. It is known only later and not for every event; if the result is a lead, the audit compares it.

**Main measure:** the sale at the bid, ten minutes before the close of the last covered session. Gap = trust value known then over bid, less one. **Judged is the median of the events that stood at least 0.5% below their trust value at the purchase** (the trades below). The others have no gap to close, and they would hide one that stays open.
- **Stop line: a median gap above 0.3%.**
- *Quoted at the purchase, not at the sale:* the event counts with the largest gap there is. It isn't dropped.
- *Beside it, not judged:* the median of all events with a value and a symbol.

**Which quote counts (rule fixed on 2026-12-23, before any price)**
- *The newest one up to ten minutes before the close,* on half days too. If its bid or its ask is missing, the share has no quote at that moment, even if an earlier quote was complete: it isn't bought, and at the sale it counts as one that can't be sold. The first draft would have taken the last complete quote, so a share whose bid had vanished could have been sold at a bid no longer there.
- *Only crossed quotes* (bid above ask) are passed over. If the newest 100 quotes are all crossed, there is no quote; we don't look further back.
- *Of the same regular session, whatever its age:* from 09:30 to ten minutes before the close. A national best quote stands until it is replaced or withdrawn, and a withdrawn side shows as a newer quote without bid or ask, which counts as none. An age limit would only drop quiet shares that could be traded.
- *Old quotes are shown:* the report gives the share of quotes at purchase and sale that are older than 60 minutes, and the main measure and the trades without the events that use one. That is information only and has no effect on the verdict.
- *Stored with each quote:* its time, its age, how many newer ones were passed over, and why there is none.

**Trade.** One version
- *Buy* at the ask, ten minutes before the close, five sessions before the sale. If the filing came later than that, on the first session after the filing's date. The sale is at least one session after the purchase.
- *Only if* the known trust value is at least **0.5%** above the ask. Why 0.5%: if the stop line's 0.3% stays open, 0.2% is left for five sessions, about three times what bills pay in that time. A lower limit would buy names whose gain can't exceed bills by much, a higher one would leave too few trades. No other limit is tried.
- *Sell* at the bid on the last covered session. We never redeem ($100 a request at Alpaca) and never hold beyond it.
- *Costs:* 1x is the bid and ask of the quote that counts. 2x takes another half spread on each side.
- *Judged:* the return beyond Treasury bills for the calendar days held.
- *A share that can't be sold* (no quote at the sale, by the rule above) counts as -10%, or as the worst trade of the sample if that is lower.

**Special cases**
- *Announced deal, price above trust value:* it isn't bought, as there is no discount, and so it isn't judged. It stays in the median of all events, with a negative gap.
- *Halted or delisted before the session of the sale:* no quote, so the worst case, as above. *Halted during that session:* the last quote before the halt can still count, although nobody could sell. That would favour a pass a little; the report without old quotes shows it only in part, and a lead would need its halts checked.
- *Left the exchange before the filing:* names whose symbols show it (five letters ending in F) are left out beforehand, since we couldn't buy them. Others without any quote count toward the 20% below and as the worst case in the median of all events; they are never bought.
- *Quote far off* (middle price under half or over three times the trust value): the symbol belongs to another company; treated as no quote.
- *Extensions without the holders' consent* change the SPAC's own deadline, not the events here, which start from a filed vote or payout notice.
- *Money that leaves the trust:* tax and working capital (interest paid out before the vote), up to $100,000 of closing costs and creditors' claims at a payout. The company's own estimate usually counts the first, not always the others. So the trust value can be a little too high, which makes the gap look too large.
- *After large redemptions* few shares are left and spreads are wide. Those costs are in the bid and ask.

**Verdicts**
1. **Unusable:** more than 20% of the events have no quote at any of the three sessions asked for. Then our source lacks the dead symbols, and nothing is concluded.
2. **Undecided:** the median gap is above 0.3% only because of shares without a quote at the sale, or no event can be judged. Then nothing is concluded either.
   - **Also undecided:** the same limits without the events marked "taxes open" give another verdict, whichever of the two is better. The report names both. So a lead must hold without them too. Only "unusable" stays as it is.
3. **Closed, the gap stays open:** the median gap at the sale is above 0.3%, and so is the median of the quoted events alone. Then selling in the market isn't a way out, and slow holding could only work through a payout.
4. **Lead,** if the median is within 0.3% and all of these hold for the trades:
   - at least 100 trades;
   - mean above bills with **t of at least 2.5** at 1x (all trades of one month count as one group);
   - mean above zero at 2x;
   - above zero in the earlier and in the later half of the trades;
   - above zero without the best 5% of the trades, so that a few jumps on deal news don't carry it.
5. **The gap closes, no short trade:** the median is within 0.3%, but one of these fails. Then the idea is left for slow holding only, which our five-session limit forbids.

**Reported, not judged:** votes and payouts apart, each year, the gap two sessions earlier and at the purchase, the share sold within 0.3%, the spread, the median of all events and the one without the unquoted events, the number of unsure values, and the trades and their median gap without values that carry more than 0.5% of interest added by us. The main measure and the trades without the events marked "taxes open" are reported too, and those count for the verdict (point 2).

**All of these limits were fixed before a price was fetched** (the changes of 2026-12-23 included). The reading rules were built on 90 random filings and corrected on others while collecting, by looking at dates, values and symbols only. After the commit no filter is added; if one is needed, the study is void and says so.

**Trials logged: three.** All trades (the run), votes alone, payouts alone.

## Changes after the audit (2026-12-23, before any price was fetched)

An audit read the draft, the script and 50 values, 20 of them drawn at random. A second check of the corrected draft found more values before taxes, and the tax rule was extended once more. All changes below were made on 2026-12-23, from filings alone. No quote and no return of any event was looked at.

| Rule | Before | Now | Reason |
|---|---|---|---|
| Kind of number | Any number tied to the trust | Conversion prices of preferred shares, liquidation preferences, forecasts for a named day after the meeting, first deposits, old numbers and earlier payments refused | MBAC $11.50 was a conversion price, Perception Capital II $11.00 a forecast for November 2023 |
| Taxes | Not looked at | A number before taxes is replaced by the one after taxes, or the event is unsure. Remarks in the next sentence count too; nine filings are marked by name | TWLV $10.82 and INAQ $11.49 still held taxes to be paid, which looks like a discount. The first version of the rule missed 81 events |
| Day of the number | The last day named nearby | The newest day in its sentence, the record date included | IOAC got 97 days of interest too much, RNER 40 |
| Several numbers | The one named most often | The same, unless another is for a later day; pro forma last | MACQ: $10.43 pro forma instead of $10.507 |
| Against earlier values | At most 1% below the highest so far | Against the last accepted one, on both sides; a refused newest value leaves none | One value misread too high blocked all later ones of its company (74 of 1,582 companies had refused values) |
| Trust money / public shares | Not looked at | Below 99.5% of the stated value: unsure | Checks a number against the filing's own figures |
| Payout notices | Price grew from the filing's day | Doesn't grow unless the notice names a day | It is the price on the day of the payout |
| Days of delivery | Sessions of the exchange | Without Columbus Day and Veterans Day | A buyer would have received the shares too late. 27 sales moved, all causes together |
| Main measure | Median gap of all events | Median gap of those at least 0.5% below their trust value at the purchase; all events beside it | Events without a gap at the start would have hidden one that stays open |
| Missing quotes | Could close the study alone | "Undecided", unless the quoted events are above 0.3% too | A gap in our source isn't a gap in price |
| Value at the sale | The one known at the purchase | The newest known at the sale | The text said so, the code didn't (now 8 events) |
| Symbol | From filings before the sale | From filings before the purchase | 17 events used a later filing |
| Added interest | Not shown | Result also without values that carry more than 0.5% of it (78 events) | The interest is our estimate |
| Taxes open | Not marked | Marked; another verdict without these events makes the result undecided | 263 of 1,638 sure values may still hold tax money, and the filing doesn't say |
| Which quote counts (code review) | The last complete one since the open | The newest one of that session, whatever its age; without bid or ask: none | A vanished bid could have counted as a sale |
| Words for a price | "closing price" and similar | Also "quoted price", "last quoted", "in the public market" and others | Two prices were seen by accident (above) |

## Coverage

**Final** (2026-12-23, with the changed rules): all filings are read and the missing symbols are looked up. No price was fetched. "Value sure" leaves out 238 values before taxes (nine of them marked by name) and 20 that the filing's own figures contradict. Only events with a sure value can be bought and judged.

Filings read: 2,857 proxy statements and prospectuses, 2,065 notices (8-K). In 2 proxy statements the two dates disagree; in 465 no end of the right was found.

| Year of the sale | Votes | Payouts | With value and symbol | Of these, time to buy | Of these, value sure |
|---|---|---|---|---|---|
| 2016 | 17 | 1 | 16 | 16 | 16 |
| 2017 | 24 | 2 | 25 | 25 | 25 |
| 2018 | 39 | 2 | 35 | 35 | 33 |
| 2019 | 54 | 4 | 54 | 52 | 47 |
| 2020 | 120 | 1 | 116 | 115 | 103 |
| 2021 | 235 | 0 | 223 | 223 | 198 |
| 2022 | 350 | 43 | 369 | 367 | 332 |
| 2023 | 587 | 113 | 631 | 624 | 524 |
| 2024 | 301 | 12 | 269 | 260 | 208 |
| 2025 | 183 | 2 | 125 | 122 | 106 |
| 2026 | 89 | 0 | 57 | 57 | 46 |
| All | 1,999 | 180 | 1,920 | 1,896 | 1,638 |

Sure values marked "taxes open": 263 of 1,638.

- *Before the changes:* the audit found about 10% (1 to 32%) wrong in 20 random ones, before the fixes.
- *After the changes, 30 new random events* (new seed, fixed beforehand), read with their sentences and the date of the meeting: **all 30 ends of the right and all 30 values fit the filing.** In one the day of the value was wrong (LOAC, two months too late, so too little interest). That is 1 of 30, about 3% (0.1 to 17%); for the values alone 0 of 30 (0 to 12%). An earlier draw of 30 with another seed had shown one value before taxes that wasn't marked; the rule was extended before the final draw. **This draw was made before the last change of the tax rule.** A second check drew 20 others: all 20 ends fit, 1 value was before taxes and not marked (IMAQ, January 2023): 5% (0.1 to 25%). It is marked now; no new draw was made after that.
- *Trust money divided by public shares:* 481 of the 1,896 events name both. In 424 the result is within 0.5% of the stated value, in 36 above, in 21 below.
- *Refused values:* 54 of 2,794, at 44 of 1,418 companies; 23 events have no value for that reason. Every rise of more than 8% within a year was read by eye. Left out because nothing in the filing confirms them, among others: CCAI $12.34 (after $10.10), Corner Growth $14.06 (its own figures give about $11.08), Constellation $13.37, Alpha Star $14.70, two of Metal Sky Star. Accepted by the rule but not confirmed by a division: Ace Global $11.50, Sagaliam $11.10. Confirmed by the second check: Kairous $12.45 (the share counts of 2023 and 2024 fit) and NorthView $11.13 (plausible, not exact).
- *Open cases of the audit:* AQU (all four votes), BLAC (three of four) and AACI (July 2023 and January 2024) state values before taxes, so they are unsure. For AACI in January 2023 and July 2024 and BLAC in January 2025 the sentence doesn't say; they count. The $11.15 of BLAC in January 2025 looks like the redemption price of November 2024, so it may be old.
- *What can still be wrong:* values whose tax remark is worded in a way the rules don't know (a second check found about 70 such events after the first fix), values the company itself misstates, and old numbers without a day. The first two can make a value too high, which looks like a discount.
- *Taxes, left open:* after the second check we read every wording about taxes next to the sure values above $10.02. One common wording still counts as sure: the trust money "including interest not previously released to the company to pay its taxes". Filings usually define the redemption price that way, but the sentence doesn't say whether tax money will still be taken out. 263 of the 1,638 sure events have only this remark; they are marked "taxes open". Where it reads "which amount includes interest ... to pay its taxes", the value is unsure.
- *Payouts are incomplete.* Many notices name no date for the end of trading (up to about 260 notices since 2022 mention a redemption but give the reader none; not all are payouts).
- *Votes on one company repeat:* some SPACs asked their holders four or five times.

## Power (assumed figures, no data)

- *Trades:* with about 1,640 events with a sure value, perhaps 15% stand 0.5% below trust value five sessions before the end, so about 250 trades in some 50 months.
- *Noise:* about 0.8% a trade. Trades of one month move together, so the error of the mean is about 0.07%. A lead needs about 0.18% a trade beyond bills.
- *If half of a typical gap of 0.6% closes* and the spread takes 0.1%, 0.2% is left: a chance of about 60% to reach t 2.5.
- *Our guess* is 0.05%, give or take 0.15%, as many of the apparent gaps will be misread values or shares nobody can sell: **about 20% to reach the t.** The median test is less likely than even since the change of 2026-12-23: it now judges only events with a gap to close. We guess one in three, and 10% for a lead.
- *Chance to earn money: under 5%.* Few SPACs end each year now, and the gain is a few dollars a trade.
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
1. `check`, then `collect` (SEC only, about 25 minutes, resumable), `sample`, `doubts` and `coverage`. No price. Done; it needs no repeat unless a reading rule changes.
2. Commit this entry and the script. From 2027-01-01 on: decide whether the sample serves a main test.
3. `quotes 08:30`: about 6,000 calls, two hours at 50 a minute. It stores them and prints counts, never a price. It stops at the next 08:30 (or the time given) and can be started again; a line cut off by a stop is asked for again. It refuses, and stops, from 09:00 to 17:45 ET on trading days and every day from 20:00 to 22:00 and 01:45 to 02:30.
4. `study`, once, **when no container writes the registry:** not from 16:15 to 17:45, 20:00 to 22:00 or 01:45 to 02:30 ET, and not in the minutes :45 to :55 of any hour, and not while the monthly retraining runs (from 06:00 on the first Saturday of the month, up to 12 hours; so not on 2027-01-02). A good time is another Saturday between 11:00 and 11:35. Everything is worked out before the run counts as used. If the registry is locked, it tries 20 times, 15 seconds apart.
5. `register`, only if the registry stayed locked; at the same times.

`quotes` and `study` refuse without the commit, with a table that doesn't fit, or after a first run.

## Amendment of 2026-12-24, before any quote was fetched

Written before any quote or price of an event was fetched. No rule for events, trades or limits above is changed. Points 4, 5 and 7 add rules for failures and for the audit of a lead. This settles what was left open under "HOLD", "Power" and "How to run". The coordinating agent decided it, on the owner's standing permission.

**The nine points**
1. **Exploration.** This sample is used as an exploration, without points. It will not serve a main test later.
2. **Text and code.** Where the text is silent or differs, the script as committed together with this amendment counts, or a later commit under point 4. Against 7f01ba1 only the fetch has changed: a refused share no longer stops it (point 4). This covers: halves by number of trades in order of sale; the best 5% rounded up; the month of a trade is that of its sale.
3. **No second source.** If the verdict is "unusable" or "undecided", no other source, time of day, symbol list or age limit is tried on these events.
4. **Refused requests.** The fetch leaves out a share that Alpaca refuses, names it with the server's message and goes on; it stops after more than 20 of them, or if the key is refused. `study` refuses while they are missing. If Alpaca refuses a request for one share for good, that share and day count as having no quote. The script may be changed for this alone, before `study`, in a commit that names the share and the server's message.
5. **Technical crash.** If `study` stops after `ran.txt` is written and before a result is stored, it may be started again with the same script and the same quotes. The crash is first noted here and committed. Then `ran.txt` is renamed, not deleted, because `study` refuses while it exists. No number may have been seen.
6. **Very wide quotes.** A quote with a very low bid or a very high ask counts like any other. No limit on the spread is added after the run. The share of such quotes may be reported, without effect.
7. **What the audit of a lead can change.** After a lead, all trades in order of sale and company number are shuffled with seed 20270109. The order is `t[t["bought"]].sort_values(["sell", "cik"])`, taken by `default_rng(20270109).permutation(n)`. The first 30 whose final redemption price is stated in a filing are compared with the trust value used at the sale; those without one are skipped and counted. If in more than 3 of them that value was over 0.3% too high, or if without the trades halted on the day of sale one of the limits fails, the verdict becomes "undecided". Halts come from the exchanges' published lists; if a day can't be checked, that is reported and the trade stays in. The limits without those trades come from `experiment()` and `judge()`, run again without those rows. The trust values are worked out again with `event_list` and `tables`, so `quotes.jsonl`, `read.jsonl`, `symbols.json`, the `text` folder and the bill rates stay unchanged until the audit is done. The audit can't turn another verdict into a lead.
8. **What a lead leads to.** A lead gives a proposal for a paper shadow, nothing more. The rule stays as it is: 0.5%, five sessions, the same times.
9. **Parts.** Votes alone, payouts alone, single years or a subgroup can't become a lead from this run.

**Renamed shares.** The script reads the server's answer only under the symbol it asked for, so an answer under a later name would count as no quote. Checked on 2026-12-24 with a company that isn't a SPAC: for 2021-06-15, FB gave quotes under FB, and META gave none. So the script stays as it is. Whether Alpaca holds quotes of SPACs that ended can't be known beforehand; the verdict "unusable" covers it.

**Why no main test**
- *Rare losses:* many small gains and a rare large loss. A main test then adds two days with the declared loss (`capped_gain`, SPEC §7.2).
- *Missing data and code:* it needs a return for every session and the prices of each share over its whole listing. We fetch three moments an event.
- *No promotion:* a pass from a study script can't lead to one.

Chance to reach the t alone, in 1,000 made-up samples a row (250 trades, noise of 0.8% a trade, a tenth of the account in each):

| True gain a trade beyond bills | Lead (t 2.5) | Main test at 10 points, no loss declared | The same, 1% of the account declared |
|---|---|---|---|
| 0.05% | 6% | 9% | 0% |
| 0.20% | 77% | 85% | 7% |
| 0.30% | 99% | 100% | 51% |
| Our guess, 0.05% give or take 0.15% | 26% | 29% | 7% |

These replace the rougher 60% and 20% under "Power". 1% of the account is one position falling by 10%. With everything open at once the honest figure is higher; at 10% of the account the chance is 0.

With all other limits, our guess stays about 10% for a lead; for a main test it would be 2 to 4%. The price of exploring: these events can't prove anything later. A lead would have to prove itself on new SPACs, which takes years.

**Checked on 2026-12-24 with made-up data:** every step from the filings to the registry ran, in a copy without network. A second calculation gave the same trades, mean and t. The stored filings still fit the table above; 5,679 quotes are to be fetched, 114 minutes at 50 a minute.

### Checklist for Saturday 2027-01-09 (spare: 2027-01-16; New York time)

By Friday evening:
1. Main checkout on `main`, up to date, entry and script without local changes.
2. `check` says ok, `coverage` prints the table above word for word.
3. `data/spac_trust` holds neither `quotes.jsonl` nor `ran.txt`.

| Time | Step |
|---|---|
| 07:30 | Copy the registry, not in the minutes :45 to :55 |
| 07:45 | Computer awake and sleep switched off; no other job that calls Alpaca, no research agent running |
| 08:00 | `quotes 10:55`. It should say 0 stored, 5,679 to fetch. Look at it every 15 minutes: a network outage of over a minute stops it, and stored quotes are kept. Starting from zero works until about 09:00. Never start it after 10:54: it would then run on into the next day |
| about 10:00 | Finished. If it stopped, start the same command again; stored quotes are kept |
| 10:50 | `quotes 10:55` once more. It must say 0 to fetch, or few enough to finish before 10:54. If any are left: no `study` that day, go on the next Saturday |
| 11:00 to 11:35 | `study`, once |
| right after | Only if it says "NOT IN THE REGISTRY YET": `register`, before 11:35 or at the next free time |
| then | `report`. The verdict line goes into this entry first, then the figures. Nothing is tried again |
| same day | A fresh agent audits the result before it goes into journal, roadmap and backlog |

- The registry prints "falsified (exploration, never a pass)" for every result but a lead, "undecided" and "unusable" included. The study's own verdict line counts.
- *Stop and ask* if `coverage` differs, if a command refuses for a reason not named here, or if anybody has seen a price of an event beyond those listed under "Known when written".
