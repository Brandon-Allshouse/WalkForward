# 2026-12-23: do SPAC shares reach their trust value before the right to redeem ends?

**DROPPED on 2026-12-24, before the test. No quote was fetched and none will be; the study is not falsified.** The script keeps refusing `quotes` and `study`: before 2027-01-09 by the date, from then on because no accepted result of the reading check stands here. No code was changed for that.

## What is valid now (2026-12-24)

- **State:** dropped on 2026-12-24, not run. No past quote of an event was ever fetched. **Whether the gap closes stays unanswered.** The reading check failed (8 of 100 trust values too high, 5 allowed), and what a run could still have shown isn't worth more work ([result](#result-of-the-reading-check-of-2026-12-24-failed), [decision](#decision-of-2026-12-24-dropped-before-the-test)).
- **The first form of this study is void.** Its rules were changed after the commit, against its own promise ("Verdicts", last paragraph). The version with the four amendments of 2026-12-24 was to run; it was dropped.
- **A lead would be no proof,** only a reason to test the rule on new cases.

| For this | Read | Overtaken |
|---|---|---|
| Rules for events, trust value and trade | "Pre-registration": its text holds the present rules, with the changes of 2026-12-24 marked. How the reader applies them: "The reader" in the second and fourth amendment | - |
| Verdicts and limits of a lead | "Verdicts" in the same section | Their order in the first form |
| Coverage | The table under "Coverage" | The points below it that describe the reading of 2026-12-23 |
| Chances and false leads | The table in the fourth amendment; a lead about 15% (guess) | "Power": 20% to reach the t is a rough guess; the tables in the first three amendments |
| Failures, audit of the result | First amendment, points 3 to 9; second amendment, "Audit after every other verdict" | Point 2: the script of the newest amendment counts |
| Reading check | Second amendment, "Reading check before the first quote", with the safer line of the fourth | The draws with seeds 20270108 and 20270107 |
| What to do and when | Nothing more. [The decision](#decision-of-2026-12-24-dropped-before-the-test) names what would reopen the idea | "Steps before 2027-01-09", the checklist for the day, "How to run" from step 3 |

## How it got here

Decided on 2026-12-24: exploration, on 2027-01-09 (dropped the same day, after the failed reading check). Four amendments of that day stand at the end. **The second and the third make a lead easier to reach, the fourth harder;** its table shows each change. A reading check comes before the first quote. The steps up to the day are at the very end. After the merge of the fourth, limits and rules are frozen. **The reader and the tax rule were changed after 25 and then 24 values had been compared with what was paid later,** so those 49 are the reason for the changes and no test of them.

**Changed on 2026-12-23 after an audit, before any price was fetched.** The table "Changes after the audit" lists every changed rule with its reason. The rules below are the new ones.

**Exploration, no points. Not run, dropped on 2026-12-24.** The best outcome would have been a lead for a paper shadow.

**Question.** A SPAC keeps its investors' cash in a trust until it merges. Before a vote on a merger or an extension, holders can ask for their part of the trust; if the SPAC gives up, everybody is paid. Shares often cost less than that part. Does the gap close in the last sessions before the right ends? If yes, a trade of a few days may exist. If no, only holding for months until the payout is left.

**Why run it?** It is the first idea here with a floor under the price and no forecast. One run answers both questions, on votes and payouts of ten years.

## Pre-registration (written 2026-12-23 from 04:50 ET, before any past price was fetched)

**Known when written, so this is not blind**
- *Today's gaps* (backlog, "SPACs below trust value"): on 2026-12-22, at the ask, eleven names with 60 to 120 days left stood about 0.6% below trust value. None of them is in this sample.
- *Seen by accident:* while building the reader, closing prices that five proxy statements quote for one day, weeks before the vote (2019, December 2022, May 2023, February 2025). In two the gap was zero, in one (December 2022) about 1%, one was above trust value, one we did not compare. One closing price of July 2018 was seen the same way.
- *Seen by accident in the audit (2026-12-23):* one market price of a SPAC in a stored proxy text of 2026-04-28 ("quoted price"). It was compared with nothing.
- *Seen by accident while fixing (2026-12-23):* the range in which one SPAC had traded between its offering and December 2018, in a prospectus of 2018-12-20. It was compared with nothing; no rule was chosen by it.
- The reader cuts every sentence with a market price before anything is stored. After these two, more words count as signs of a price, and all stored texts were cleaned again.
- *Published:* discounts of about 3.6% a year in April 2022 ([article](https://www.wealthmanagement.com/alternative-investments/spacs-hold-345b-free-money-investors), search summary only) and trades below trust value before and after 2010 ([thesis](https://digitalcommons.bowdoin.edu/honorsprojects/412), 1,057 SPACs). We found no study of the last sessions.
- *Found on 2026-12-24 by the skeptic, after the rules were written; search extracts only, neither page opened:* a small private project that reports 11 of 11 winning trades, bought 20 sessions before the vote below trust value ([GitHub](https://github.com/Jinay777/SPAC-Analysis)), and a page that puts today's median announced deal 0.8% below its cash value ([scorecard](https://aumadvisors.com/scorecard)). No price of a share was seen, and no rule was chosen by them.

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
- *Refused:* the price for converting preferred shares, a liquidation preference, a forecast for a named day after the meeting, a number for a day more than 200 days back, the deposit of the offering ("initially"), and what earlier holders were paid, and (since 2026-12-24) a number that holds money not yet paid in, such as the payment for an extension. A pro forma number counts only if there is no other.
- *Several numbers in one filing:* the one named most often, unless another belongs to a later day. Since 2026-12-24: of two numbers for the same named day, at most 1% apart, the lower one.
- *Before taxes:* if the company says so, its number after taxes counts, if it names one. If not, **the event is unsure: no purchase, and not judged.** "Less any owed but unpaid taxes" doesn't count if the filing goes on that no such taxes are owed.
- *Taxes open (changed by the third amendment of 2026-12-24):* if the filing only says that the trust money includes "interest not previously released to the company to pay its taxes", the number may still hold tax money. **It counts like a value before taxes: no purchase, and not judged.** If only a newer value at the sale is of that kind, the older one stays and grows on.
- *Against the last accepted value of the same company:* a new one may be at most 1% lower, and at most 2% plus 10% a year higher. Otherwise it is refused, and the event has no value. If the company's next filing confirms a refused number, that one counts from then on. 21 larger rises were read by eye and accepted, because trust money divided by public shares in the same filing confirms them; the script lists each. Two numbers that the company itself corrected are left out.
- *Trust money divided by public shares,* where a filing names both: if the result is more than 0.5% below the stated value, the event is unsure as well.
- *Growth:* a number for a past day grows from there at 79% of the bill rate of the session before (the rest is tax). The day is the newest one in the number's own sentence, the record date included. A forecast for the day of the meeting and the price in a payout notice don't grow, unless (since 2026-12-24) the same sentence bases them on the trust money of a past day. Then they grow from that day. A number that holds interest still to come, or is for a day after the filing, never grows (fourth amendment).
- *At the sale* the newest value known then counts, at the purchase the one known then.
- *The final redemption price* is not used. It is known only later and not for every event; if the result is a lead, the audit compares it.

**Main measure:** the sale at the bid, ten minutes before the close of the last covered session. Gap = trust value known then over bid, less one. **Judged is the median of the events that stood at least 0.5% below their trust value at the purchase** (the trades below). The others have no gap to close, and they would hide one that stays open.
- **Stop line: a median gap above 0.3%.** If the trades fail, it says whether the gap stays open. It is no part of a lead (second amendment).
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
   - Both hold whatever the trades have earned.
3. **Lead,** if all of these hold for the trades, **whatever the median is** (order changed by the second amendment of 2026-12-24):
   - at least 100 trades;
   - mean above bills with **t of at least 2.5** at 1x (all trades of one month count as one group);
   - mean above zero at 2x;
   - above zero in the earlier and in the later half of the trades;
   - above zero without the best 5% of the trades, so that a few jumps on deal news don't carry it;
   - the mean at 2x stays above zero after one further trade of -10%, or of the worst trade if that is lower (fourth amendment).
4. **Closed, the gap stays open:** one of these fails, the median gap at the sale is above 0.3%, and so is the median of the quoted events alone. Then selling in the market isn't a way out, and slow holding could only work through a payout.
5. **The gap closes, no short trade:** one of these fails, but the median is within 0.3%. Then the idea is left for slow holding only, which our five-session limit forbids.

**Reported, not judged:** votes and payouts apart, each year, the gap two sessions earlier and at the purchase, the share sold within 0.3%, the spread, the median of all events and the one without the unquoted events, the number of unsure values, and the trades and their median gap without values that carry more than 0.5% of interest added by us.

**All of these limits were fixed before a price was fetched** (the changes of 2026-12-23 and 2026-12-24 included). The reading rules were built on 90 random filings and corrected on others while collecting, by looking at dates, values and symbols only. After the commit no filter is added; if one is needed, the study is void and says so. **This promise was broken on 2026-12-24.** After the commit, the second amendment changed the order of the verdicts and the reader, the third added a filter ("taxes open") and the fourth a further limit for a lead. By the sentence above, the study in its first form is void. What runs on 2027-01-09 is the amended version: an exploration without points, changed before any quote was fetched, but after 49 trust values had been compared with what was paid later. That no price had been seen rests on our word. A lead is therefore no proof, only a reason to test the rule on new cases (paper shadow).

**Trials logged: three.** All trades (the run), votes alone, payouts alone.

## Changes after the audit (2026-12-23, before any price was fetched)

An audit read the draft, the script and 50 values, 20 of them drawn at random. A second check of the corrected draft found more values before taxes, and the tax rule was extended once more. All changes below were made on 2026-12-23, from filings alone. No quote and no return of any event was looked at.

| Rule | Before | Now | Reason |
|---|---|---|---|
| Kind of number | Any number tied to the trust | Conversion prices of preferred shares, liquidation preferences, forecasts for a named day after the meeting, first deposits, old numbers and earlier payments refused | One $11.50 was a conversion price, one $11.00 a forecast for November 2023 |
| Taxes | Not looked at | A number before taxes is replaced by the one after taxes, or the event is unsure. Remarks in the next sentence count too; nine filings are marked by their number | $10.82 at one company and $11.49 at another still held taxes to be paid, which looks like a discount. The first version of the rule missed 81 events |
| Day of the number | The last day named nearby | The newest day in its sentence, the record date included | One value got 97 days of interest too much, another 40 |
| Several numbers | The one named most often | The same, unless another is for a later day; pro forma last | One was read as $10.43 pro forma instead of $10.507 |
| Against earlier values | At most 1% below the highest so far | Against the last accepted one, on both sides; a refused newest value leaves none | One value misread too high blocked all later ones of its company (74 of 1,582 companies had refused values) |
| Trust money / public shares | Not looked at | Below 99.5% of the stated value: unsure | Checks a number against the filing's own figures |
| Payout notices | Price grew from the filing's day | Doesn't grow unless the notice names a day | It is the price on the day of the payout |
| Days of delivery | Sessions of the exchange | Without Columbus Day and Veterans Day | A buyer would have received the shares too late. 27 sales moved, all causes together |
| Main measure | Median gap of all events | Median gap of those at least 0.5% below their trust value at the purchase; all events beside it | Events without a gap at the start would have hidden one that stays open. Since the second amendment it is no part of a lead |
| Missing quotes | Could close the study alone | "Undecided", unless the quoted events are above 0.3% too | A gap in our source isn't a gap in price |
| Value at the sale | The one known at the purchase | The newest known at the sale | The text said so, the code didn't (now 8 events) |
| Symbol | From filings before the sale | From filings before the purchase | 17 events used a later filing |
| Added interest | Not shown | Result also without values that carry more than 0.5% of it (78 events) | The interest is our estimate |
| Taxes open | Not marked | Marked; since the third amendment not bought | 263 of 1,638 sure values (1,637 after the reader was corrected) may still hold tax money, and the filing doesn't say |
| Which quote counts (code review) | The last complete one since the open | The newest one of that session, whatever its age; without bid or ask: none | A vanished bid could have counted as a sale |
| Words for a price | "closing price" and similar | Also "quoted price", "last quoted", "in the public market" and others | Two prices were seen by accident (above) |

## Coverage

**Final** (read again on 2026-12-24 with the corrected reader, from the stored texts; second to fourth amendment): all filings are read and the missing symbols are looked up. No price was fetched. "Value sure" leaves out 238 values before taxes (nine of them marked by number), 19 that the filing's own figures contradict and, since the third amendment, 263 that may still hold tax money. Only events with a sure value can be bought and judged.

Filings read: 2,857 proxy statements and prospectuses, 2,065 notices (8-K). In 2 proxy statements the two dates disagree; in 465 no end of the right was found.

| Year of the sale | Votes | Payouts | With value and symbol | Of these, time to buy | Of these, value sure |
|---|---|---|---|---|---|
| 2016 | 17 | 1 | 16 | 16 | 15 |
| 2017 | 24 | 2 | 25 | 25 | 25 |
| 2018 | 39 | 2 | 35 | 35 | 32 |
| 2019 | 54 | 4 | 54 | 52 | 45 |
| 2020 | 120 | 1 | 115 | 114 | 94 |
| 2021 | 235 | 0 | 223 | 223 | 179 |
| 2022 | 350 | 43 | 369 | 367 | 277 |
| 2023 | 587 | 113 | 630 | 623 | 403 |
| 2024 | 301 | 12 | 269 | 260 | 171 |
| 2025 | 183 | 2 | 125 | 122 | 91 |
| 2026 | 89 | 0 | 57 | 57 | 42 |
| All | 1,999 | 180 | 1,918 | 1,894 | 1,374 |

Not sure because of "taxes open": 301 of 1,894.

38 of these 301 are unsure for another reason as well.

The points below up to "Payouts are incomplete" describe the reading of 2026-12-23. Since then 475 of 1,894 events name trust money and public shares: 418 within 0.5%, 37 above, 20 below.

- *Before the changes:* the audit found about 10% (1 to 32%) wrong in 20 random ones, before the fixes.
- *After the changes, 30 new random events* (new seed, fixed beforehand), read with their sentences and the date of the meeting: **all 30 ends of the right and all 30 values fit the filing.** In one the day of the value was wrong (two months too late, so too little interest). That is 1 of 30, about 3% (0.1 to 17%); for the values alone 0 of 30 (0 to 12%). An earlier draw of 30 with another seed had shown one value before taxes that wasn't marked; the rule was extended before the final draw. **This draw was made before the last change of the tax rule.** A second check drew 20 others: all 20 ends fit, 1 value was before taxes and not marked (January 2023): 5% (0.1 to 25%). It is marked now; no new draw was made after that.
- *Trust money divided by public shares:* 481 of the 1,896 events name both. In 424 the result is within 0.5% of the stated value, in 36 above, in 21 below.
- *Refused values:* 54 of 2,794, at 44 of 1,418 companies; 23 events have no value for that reason. Every rise of more than 8% within a year was read by eye. Left out because nothing in the filing confirms them, among others: $12.34 (after $10.10), $14.06 (the filing's own figures give about $11.08), $13.37 and $14.70. Accepted by the rule but not confirmed by a division: $11.50 and $11.10. Confirmed by the second check: $12.45 (the share counts of 2023 and 2024 fit) and $11.13 (plausible, not exact).
- *Open cases of the audit:* three companies state values before taxes for nine votes in all, so these are unsure. For three other votes of two of them the sentence doesn't say; they count. One of these values, $11.15 in January 2025, looks like the redemption price of November 2024, so it may be old.
- *What can still be wrong:* values whose tax remark is worded in a way the rules don't know (a second check found about 70 such events after the first fix), values the company itself misstates, and old numbers without a day. The first two can make a value too high, which looks like a discount.
- *Taxes, left open:* after the second check we read every wording about taxes next to the sure values above $10.02. One common wording still counted as sure: the trust money "including interest not previously released to the company to pay its taxes". Filings usually define the redemption price that way, but the sentence doesn't say whether tax money will still be taken out. 263 of the 1,638 sure events had only this remark; since the third amendment they are unsure. Where it reads "which amount includes interest ... to pay its taxes", the value is unsure.
- *Payouts are incomplete.* Many notices name no date for the end of trading (up to about 260 notices since 2022 mention a redemption but give the reader none; not all are payouts).
- *Votes on one company repeat:* some SPACs asked their holders four or five times.

## Power (assumed figures, no data)

- *Trades:* with 1,374 events with a sure value, perhaps 15% stand 0.5% below trust value five sessions before the end, so about 210 trades (250 before the third amendment).
- *Noise:* about 0.8% a trade. Trades of one month move together, so the error of the mean is about 0.07%. A lead needs about 0.18% a trade beyond bills.
- *If half of a typical gap of 0.6% closes* and the spread takes 0.1%, 0.2% is left: a chance of about 60% to reach t 2.5.
- *Our guess* is 0.05%, give or take 0.15%, as many of the apparent gaps will be misread values or shares nobody can sell: **about 20% to reach the t.** The median is no part of a lead since the second amendment. **For a lead we now guess about 15%** (10% before, which was too high for the old order).
- *Chance to earn money: under 5%.* Few SPACs end each year now, and the gain is a few dollars a trade.
- *It uses up this sample.* From 2027-01-01 an idea like this could have been a main test with points. Decided on 2026-12-24: it is an exploration (first amendment, point 1).

## Weaknesses

- A script reads values and dates. Errors remain; a wrong date can put the sale after the right has ended, which hurts the result, or too early, which hides part of the gain.
- Most events fall in 2022 and 2023, when hundreds of SPACs ended at once and bill rates were high. A lead would mostly describe those years.
- Quotes ten minutes before the close, not fills. The displayed size is at least 100 shares, about $1,000, which is our whole account.
- The deadline of our broker for passing on a request can be a day earlier than the filing's. Buyers with such brokers leave earlier than assumed.
- The engine doesn't run this. A lead would need a strategy first.
- Money: even at 0.3% a trade and with the whole account in each, 20 trades a year are about $60 on $1,000.

## How to run

**No longer valid since 2026-12-24:** the study is dropped, `quotes` and `study` are not to be run.

In the main checkout, on the Windows host, in this order:
1. `check`, then `collect` (SEC only, about 25 minutes, resumable), `sample`, `doubts` and `coverage`. No price. Done; it needs no repeat unless a reading rule changes.
2. Commit this entry and the script. Then `symbols` and `coverage`, and only after them the reading check with `redemption` and `later` (order: "Steps before 2027-01-09").
3. `quotes 08:30` (on the day itself `quotes 10:55`, see the checklist): about 6,000 calls, two hours at 50 a minute. It stores them and prints counts, never a price. It stops at the next 08:30 (or the time given) and can be started again; a line cut off by a stop is asked for again. It refuses, and stops, from 09:00 to 17:45 ET on trading days and every day from 20:00 to 22:00 and 01:45 to 02:30.
4. `study`, once, **when no container writes the registry:** not from 16:15 to 17:45, 20:00 to 22:00 or 01:45 to 02:30 ET, and not in the minutes :45 to :55 of any hour, and not while the monthly retraining runs (from 06:00 on the first Saturday of the month, up to 12 hours; so not on 2027-01-02). A good time is another Saturday between 11:00 and 11:35. Everything is worked out before the run counts as used. If the registry is locked, it tries 20 times, 15 seconds apart.
5. `register`, only if the registry stayed locked; at the same times.

`quotes` and `study` refuse before 2027-01-09, without the commit, with a table that doesn't fit, without an accepted line of the reading check, or after a first run. `coverage` says at its end whether that line is accepted, and if not, why.

## First amendment of 2026-12-24, before any quote was fetched

Written before any quote or price of an event was fetched. No rule for events, trades or limits above is changed. Points 4, 5 and 7 add rules for failures and for the audit of a lead. This settles what was left open under "HOLD", "Power" and "How to run". The coordinating agent decided it, on the owner's standing permission.

**The nine points**
1. **Exploration.** This sample is used as an exploration, without points. It will not serve a main test later.
2. **Text and code.** Where the text is silent or differs, the script as committed together with this amendment counts, or a later commit under point 4. Against 7f01ba1 only the fetch has changed: a refused share no longer stops it (point 4). This covers: halves by number of trades in order of sale; the best 5% rounded up; the month of a trade is that of its sale.
3. **No second source.** If the verdict is "unusable" or "undecided", no other source, time of day, symbol list or age limit is tried on these events.
4. **Refused requests.** The fetch leaves out a share that Alpaca refuses, names it with the server's message and goes on; it stops after more than 20 of them, or if the key is refused. `study` refuses while they are missing. If Alpaca refuses a request for one share for good, that share and day count as having no quote. The script may be changed for this alone, before `study`, in a commit that names the share and the server's message.
5. **Technical crash.** If `study` stops after `ran.txt` is written and before a result is stored, it may be started again with the same script and the same quotes. The crash is first noted here and committed. Then `ran.txt` is renamed, not deleted, because `study` refuses while it exists. No number may have been seen.
6. **Very wide quotes.** A quote with a very low bid or a very high ask counts like any other. No limit on the spread is added after the run. The share of such quotes may be reported, without effect.
7. **What the audit of a lead can change.** After a lead, all trades in order of sale and company number are shuffled with seed 20270109. The order is `t[t["bought"]].sort_values(["sell", "cik"])`, taken by `default_rng(20270109).permutation(n)`. The first 30 whose final redemption price is stated in a filing are compared with the trust value used at the sale; those without one are skipped and counted. If in more than 3 of them that value was over 0.3% too high, or if without the trades halted on the day of sale one of the limits fails, the verdict becomes "undecided". Halts come from the exchanges' published lists; if a day can't be checked, that is reported and the trade stays in. The limits without those trades come from `experiment()` and `judge()`, run again without those rows. The trust values are worked out again with `event_list` and `tables`, so `quotes.jsonl`, `read.jsonl`, `symbols.json`, the `text` folder and the bill rates stay unchanged until the audit is done. The audit can't turn another verdict into a lead. Since the second amendment "closed" and "the gap closes, no short trade" are audited as well.
8. **What a lead leads to.** A lead gives a proposal for a paper shadow, nothing more. The rule stays as it is: 0.5%, five sessions, the same times.
9. **Parts.** Votes alone, payouts alone, single years or a subgroup can't become a lead from this run.

**Renamed shares.** The script reads the server's answer only under the symbol it asked for, so an answer under a later name would count as no quote. Checked on 2026-12-24 with a renamed company that isn't a SPAC: for a day in 2021 its old symbol gave quotes, and the new one gave none. So the script stays as it is. Whether Alpaca holds quotes of SPACs that ended can't be known beforehand; the verdict "unusable" covers it.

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

With all other limits, our guess stayed about 10% for a lead (second amendment: about 15%); for a main test it would be 2 to 4%. The price of exploring: these events can't prove anything later. A lead would have to prove itself on new SPACs, which takes years.

**Checked on 2026-12-24 with made-up data:** every step from the filings to the registry ran, in a copy without network. A second calculation gave the same trades, mean and t. The stored filings still fitted the table of that time; 5,679 quotes are to be fetched, 114 minutes at 50 a minute (5,673 since the second amendment).

### Checklist for Saturday 2027-01-09 (spare: 2027-01-16; New York time)

**No longer valid since 2026-12-24:** the study is dropped. Kept as a record only.

By Friday evening:
1. Main checkout on `main`, up to date, entry and script without local changes.
2. `check` says ok, `coverage` prints the table above word for word.
3. `data/spac_trust` holds neither `quotes.jsonl` nor `ran.txt`.
4. The reading check (second amendment) is done since Thursday and its line stands here: 100 values compared, at most 5 too high. Without that line `quotes` and `study` refuse.

| Time | Step |
|---|---|
| 07:30 | Copy the registry, not in the minutes :45 to :55 |
| 07:45 | Computer awake and sleep switched off; no other job that calls Alpaca, no research agent running |
| 08:00 | `quotes 10:55`. It should say 0 stored, 5,673 to fetch. **If `symbols` added events, it is the number noted in this entry with the new coverage table** (at most three more for each added event). Look at it every 15 minutes: a network outage of over a minute stops it, and stored quotes are kept. Starting from zero works until about 09:00. Never start it after 10:54: it would then run on into the next day |
| about 10:00 | Finished. If it stopped, start the same command again; stored quotes are kept |
| 10:50 | `quotes 10:55` once more. It must say 0 to fetch, or few enough to finish before 10:54. If any are left: no `study` that day, go on the next Saturday |
| 11:00 to 11:35 | `study`, once |
| right after | Only if it says "NOT IN THE REGISTRY YET": `register`, before 11:35 or at the next free time |
| then | `report`. The verdict line goes into this entry first, then the figures. Nothing is tried again |
| same day | After every verdict **except "unusable" and "undecided"**: the audit against the final redemption prices, 30 trades (first amendment, point 7; second amendment) |
| same day | A fresh agent audits the result before it goes into journal, roadmap and backlog |

- The registry prints "falsified (exploration, never a pass)" for every result but a lead, "undecided" and "unusable" included. The study's own verdict line counts.
- *Stop and ask* if `coverage` differs, if a command refuses for a reason not named here, or if anybody has seen a price of an event beyond those listed under "Known when written".

## Second amendment of 2026-12-24, before any quote was fetched

Written on 2026-12-24 after an independent skeptic had attacked the plan. **No quote and no price of an event had been fetched.** The coordinating agent decided it, on the owner's standing permission. **It makes a lead easier to reach.** The script committed with this amendment takes the place of the one named in point 2 of the first.

**The fault.** The verdict looked at the median gap before the trades. Above 0.3% it said "closed", whatever the trades had earned. But the median can stay open for reasons that cost the trades nothing:
- *Values read too high.* A trust value read 1% too high makes a share look 1% cheap at the purchase and at the sale. The rule picks such shares, and their gap never closes.
- *Waiting.* Redeemers are paid only days after the sale; at 5% interest ten days are worth 0.14%. The gap is taken at the bid, which adds half the spread.
- *A gap that closes in part,* from 1.2% to 0.5% for example, is a gain too.

The return comes from real quotes, ask to bid. A misread value can choose a wrong share, but it adds no gain.

**What changed**
1. *The trades alone decide a lead.* The median is worked out as before, stands beside the verdict and is no part of a lead. It only separates "closed" from "the gap closes, no short trade" when the trades fail. The verdicts, the main measure and the power section above are corrected.
2. *Nothing else moved:* "unusable", "missing quotes decide", the 100 trades, t 2.5, 2x costs, both halves and the best 5%.
3. *Every verdict except "unusable" and "undecided" is audited like a lead* (below).
4. *The reader of the trust values is corrected* (below).
5. *A reading check comes before the first quote,* and the script enforces it (below).
6. *Tests:* all 512 combinations of the nine checks (one came with the fourth amendment), and six made-up tables, among them "missing quotes decide" with and without a gain.

**One consequence of leaving the rest alone**
- *Missing quotes still go first.* If the median is just below 0.3% with the quoted events alone and just above it with the unquoted ones, the verdict is "undecided", even if the trades meet every limit.

**Before and after, on made-up quotes.** Made before the third amendment, not repeated since. Real event list, the study's own functions, 40 samples a row. Assumed: discounts at the purchase of 0.26% on average, noise of 0.8% a trade, a spread of 0.1%, misread values 0.5 to 1.5% too high. Shares of lead / closed / undecided:

| Made-up world | Values too high | Old order | New order |
|---|---|---|---|
| Gap closes fully | 0% | 100 / 0 / 0 | 100 / 0 / 0 |
| | 2% | 88 / 2 / 10 | 100 / 0 / 0 |
| | 5% | 15 / 72 / 12 | 100 / 0 / 0 |
| | 10% | 0 / 98 / 2 | 100 / 0 / 0 |
| Closes, but waiting is worth 0.15% | 0% | 78 / 15 / 8 | 100 / 0 / 0 |
| | 5% | 0 / 100 / 0 | 95 / 0 / 5 |
| | 10% | 0 / 100 / 0 | 80 / 10 / 10 |
| Half of the gap closes | 0% | 0 / 100 / 0 | 68 / 22 / 10 |
| | 5% | 0 / 100 / 0 | 48 / 40 / 12 |
| | 10% | 0 / 100 / 0 | 22 / 62 / 15 |
| Nothing closes | 0 to 10% | 0 / 100 / 0 | 0 / 100 / 0 |

The gains assumed here are larger than our guess, so the pattern counts, not the percentages.

**How often would a useless rule become a lead?** 1,500 made-up samples a row, about 250 trades, true gain zero at 1x (made before the third amendment, which gives newer rates):

| Trades | Old order, gap stays open | Old order, gap closed | New order, either |
|---|---|---|---|
| Normal noise | 0% | 0.5% | 0.5% |
| Heavy tails | 0% | 0.7% | 0.7% |
| Months move together more | 0.1% | 0.6% | 0.6% |
| Many small gains, 1 in 100 loses 10% | 0% | 3.4% | 3.4% |

- This entry named no such rate. A t of 2.5 alone stands for about 0.6%, and the first three rows are near it.
- *The last row is higher,* because a sample can happen to miss the rare losses. That was so before if the median was within 0.3%; now it holds for an open gap as well.
- *A counterweight came with the fourth amendment.* Here we tried a harder one and dropped it: the limits must also hold with three more losses of 10%. It removes these false leads, but also nearly all true ones (a true gain of 0.3% a trade passes in 14% of the samples instead of 97%). So a lead stays what it was: an exploration that leads to a paper shadow, no proof. The rates that count now stand in the fourth amendment.

**New guess**
- *Lead: about 15%* (unchanged by the third and the fourth amendment). Under the old order 10% was too high; 5% would have been nearer. With our guess for the gain, all trade limits hold in 21% of made-up samples, and in 6% if 1 share in 100 can't be sold.
- *Proof: none from this run.* That the trade later earns money in real life stays under 5%. The amendment makes the test fairer, not the trade better.

### Audit after every other verdict

After "closed" and after "the gap closes, no short trade" comes the audit of a lead (first amendment, point 7), with the same shuffle and seed 20270109. Values read too high put shares without a discount among the trades, so they can also hide a gain. The first 30 trades whose final redemption price is stated are compared with the trust value used at the sale. **If in more than 3 of them that value was over 0.3% too high, or if the verdict without the trades halted on the day of sale is another one, the verdict becomes "undecided".** The audit can't turn it into a lead.

### The reader, corrected on 2026-12-24

**Why.** A first draw of 100 events (seed 20270108) was compared with what the companies later reported as paid. Stored filings answered it for 25. Two values were more than 0.3% too high, seven were 0.34 to 0.95% too low. **These 25 were known when the rules below were written, so they can't check them.** They and six more events whose passages were read are left out of the new check.

| Kind of fault | New rule |
|---|---|
| The number holds money not yet paid in, for example "assuming one three-month extension" | It doesn't count. Words such as "assuming", "including" or "after giving effect to" an extension, a contribution or a deposit show it; "before" and "without" don't |
| Two numbers for the same named day | The lower one, if they are at most 1% apart. Further below stand other things: the first deposit, an earlier payment |
| "About $10.68 at the time of the meeting, based on the trust money as of July 18" | It is the trust money of July 18, so it grows from that day. Before, it was taken as a true forecast and didn't grow. If the sentence says that interest to come is inside, or names no basis, it still doesn't grow |

- *The reason for the third rule doesn't come from the 25:* in 77 such sentences whose filing also names trust money and shares, the forecast was mostly the plain division (median difference -0.02%, 69% within 0.06%). So no interest to come was in it. It explains most of the values that were too low.
- *Tried and dropped:* the first version of the second rule took the lowest number of all. The words showed that it picked first deposits and old payments. That was decided by reading the filings, not by the 25. Three faults in the program were found the same way.
- *All 4,922 stored filings were read again,* without a request to the SEC. No end of a right and no symbol changed.

| What changed | Count |
|---|---|
| Stated values with another number | 13 of 2,794, one more has none now |
| Stated values with another day only | about 1,020 |
| Events with a sure value | 1,637 instead of 1,638: three left, two came |
| Value at the sale moved | 403 events: 397 up, 6 down; half of them by less than 0.17% |
| Moved by more than 0.3% | 87 up, 4 down |
| Values with more than 0.5% of interest added by us | 102 instead of 57 of the sure ones |

- *On the 25 (no test):* too high 1 instead of 2, too low 6 instead of 7.
- *More purchases are likely,* as higher values make more shares look cheap. No price was looked at.

### Reading check before the first quote

**Question:** how often does the reader state a trust value too high? It needs filings only, no price of a share. (Sample and seed as changed by the third amendment.)

1. *Sample.* The events that can be bought and have a sure value, without the 68 whose passages somebody has read: 1,324, in the order of the event list, shuffled with seed 20270106. The script lists the 68 by a key made from company number and date, without names. `redemption` prints the first 100 with the value the study will use at the sale, and passages from stored later filings. `redemption 100` prints the next 100.
2. *Compared with* what the company later reports as paid at that redemption: the money divided by the shares if both are named, else the stated price. If a filing names two, the lower one counts, which is stricter for us. Estimates and pro forma figures don't count, nor do payments at another vote. Whoever checks reads the words; the script only finds them.
3. *Not in the stored filings:* `later` with the places already compared. It asks the SEC once for each other event, one request a second, and stores at most three reports from the 120 days after the vote. If no filing states what was paid, the event is skipped and counted, and the next in the order takes its place, until 100 are compared.
4. **Too high** means value at the sale over price paid, less one, above 0.3%. **If more than 5 of the 100 are too high, the reader is corrected first and the day is postponed.** After that, the filings are read again, the coverage table is made anew, and a new check draws with another seed.
5. *Reported without effect:* values more than 0.3% too low, and the result by size of the trust.
6. *When:* finished by Thursday 2027-01-07, by one agent alone. The result stands in this entry as one line of its own, in the form that `redemption` prints at its end. It names the seed, a fingerprint of the drawn events in their order, and one of all rules that decide a value, so it holds for this draw and this reader alone. Nothing else in this entry may start with the words of that line.
7. **`quotes` and `study` refuse** without that line, with another seed or fingerprint (also if an event came or left, or the list of those read before has changed), with fewer than 100 values or more than 5 too high, if a second result stands anywhere in this entry, or if the line stands in a comment or a code block.

How sharp is it? If 2% of all values are too high, the day is postponed with a chance of 2%; at 3% it is 8%, at 5% 38%, at 10% 94%.

**What a draw before the third amendment gave** (seed 20270107, no request to the SEC): 37 of 100 events had a passage in a stored filing, and 24 could be compared.

| 24 new events, none used for the reader's rules | Reader before | Reader now |
|---|---|---|
| More than 0.3% too high | 2 | **2** (0.35 and 0.44%) |
| More than 0.3% too low | 8 | 3 (0.31, 0.47 and 1.42%) |
| Average distance | 0.29% | 0.19% |

- *The correction works on new events:* fewer are too low, and no more are too high.
- *Both that are too high carry the mark "taxes open".* That led to the third amendment.
- These 24 are no fair sample: most are companies that filed again after the vote.

### Known limits, named by the skeptic

- *Tax:* the 21% is taken from all interest, though many SPACs are Cayman companies that probably pay none (from memory, not checked). Their value is then too low, by about 0.13% at 5% interest over 45 days.
- *Small trusts:* fixed taxes and costs weigh more after large redemptions, so the value can be too high there.
- *A newer value at the sale* is checked for taxes, but neither against the list of unsure filings nor against trust money divided by shares. That concerns few events (8 of the sure ones), and only their gap at the sale.
- *A share that can't be sold* counts as -10%: each costs 0.05% on the mean of 210 trades. The table of chances in the first amendment leaves such shares out.
- *One company can appear four or five times.* The t with companies as groups is reported from the stored table, without effect.

## Third amendment of 2026-12-24, before any quote was fetched

Written on 2026-12-24 after the reading check had been tried on stored filings. **No quote and no price of an event had been fetched.** The coordinating agent decided it, on the owner's standing permission.

**The rule.** An event whose trust value carries the mark "taxes open" counts as unsure, like a value before taxes. It isn't bought and isn't judged. It stays in the median of all events, which is only reported.

**Why.** Tax money that is still inside makes the value too high, and a value too high looks like a discount. In the 49 events compared so far, all three values that were more than 0.3% too high carried the mark: 3 of 13 with it, 0 of 36 without it. **We saw this before we made the rule, on the same 49 events.** So they are the reason for it and no test of it.

**What it costs.** 263 of 1,637 sure events; 1,374 are left. About 210 trades are expected instead of 250.

**What else follows**
- *The second verdict falls away.* "Another verdict without the values with open taxes" compared two groups that are now the same. "Undecided" is left for missing quotes alone.
- *Quotes to fetch:* still 5,673, as the share of events without any quote and the median of all events need them too.
- *Values with more than 0.5% of interest added by us:* 92 of the sure ones (81 since the fourth amendment).
- *Interest at the sale:* of 1,374 events, 8 use a newer value there.

**Power and false leads,** worked out again with the new list (800 samples a row for the upper half, 1,500 for the lower one; the figures that count now stand in the fourth amendment):

| Made-up world | Before the third amendment | After it |
|---|---|---|
| Our guess, 0.05% give or take 0.15% | 21% | 26% |
| The same, 1 share in 100 can't be sold | 6% | 5% |
| True gain 0.2% | 66% | 70% |
| True gain 0.3% | 97% | 96% |
| Useless, normal noise | 0.5% | 0.7% |
| Useless, heavy tails | 0.7% | 0.6% |
| Useless, months move together more | 0.6% | 0.7% |
| Useless, many small gains, 1 in 100 loses 10% | 3.4% | 6.0% |

- **A lead gets a little easier, a false one too.** Until now a lead had to hold twice, with and without the marked events. That second hurdle is gone, and with fewer trades a sample misses the rare losses more often. The fourth amendment adds a counterweight.
- *Our guess for a lead stays about 15%,* for a proof none, for real earnings under 5%.

**New draw.** The check above now uses seed 20270106 and leaves out all 68 events whose passages were read. 31 of the new 100 have a passage in a stored filing (counted again after the fourth amendment). **Nobody has read them:** only this count was printed. They are read after this amendment is committed.

**How likely is it to pass?** We guess about 75%. 0 of 36 alone would give about 85%, but the rule was made on these events, and the upper end for them is 8 to 10% too high. At a true rate of 3% the check passes with 92%, at 5% with 62%, at 8% with 18%.

**Also changed, without effect on any event**
- *No company names.* This entry and the script name no company of the sample any more, as some fall into the half that the reserve keeps away from us. They stay in the git history, which is public. The filings marked by hand are listed by their SEC number.
- *One type error* in the reader's code is fixed. That changes the reader's fingerprint, so all 4,922 stored filings were read once more. The new table was the same but for the fingerprint (the fourth amendment changed it again).

**Checked with made-up data:** every step from the filings to the registry ran again after these changes, in a copy without network. A second calculation gave the same 187 trades, mean and t.

## Fourth amendment of 2026-12-24, before any quote was fetched

Written on 2026-12-24 after a skeptic, a code review and an audit had read the third. **No quote and no price of an event had been fetched.** The coordinating agent decided it, on the owner's standing permission. **It makes a lead harder to reach.**

### One more limit for a lead

*The mean at 2x costs stays above zero after one further trade of -10%,* or of the worst trade of the sample if that is lower: (sum of all trades at 2x, less 10%) / (number of trades + 1) > 0. The t is worked out without this extra trade. The limit contains the old one, "mean above zero at 2x", which stays in the list.

**Why.** With about 210 trades, a sample misses losses that come once in 100 trades about one time in eight. One more share that can't be sold must not be able to wipe out the result.

**What it does.** The study's own functions on the real sale dates, 2,000 made-up samples a row, about 210 trades, 0.1% extra cost at 2x:

| Made-up trades | Lead before | Lead now |
|---|---|---|
| Useless, 1 in 100 loses 10% | 7.2% | 0.0% |
| Useless, 1 in 67 loses 10% | 6.5% | 3.0% |
| Useless, 1 in 50 loses 10% | 8.8% | **6.9%** |
| Useless, 1 in 33 loses 10% | 5.1% | 5.1% |
| Useless, 1 in 25 loses 10% | 4.1% | 4.1% |
| Useless, normal noise | 0.7% | 0.7% |
| Useless, heavy tails | 1.0% | 0.9% |
| Useless, months move together more | 0.9% | 0.9% |
| True gain 0.2% | 69% | 68% |
| True gain 0.3% | 97% | 97% |
| True gain 0.3%, 1 share in 100 can't be sold | 40% | 40% |
| Our guess, 0.05% give or take 0.15% | 24% | 23% |
| The same, 1 share in 100 can't be sold | 7% | 7% |

The skeptic's own simulation gave the same picture (0.0, 2.2, 5.7 and 4.8% for the first four rows). A row can be off by about one point by chance.

**The zero in the first row depends on an assumption.** Checked by hand: a useless rule that loses 10% once in 100 trades gains 0.101% in all others. At 2x the assumed extra cost of 0.1% leaves 0.001%, so 210 trades without a loss add up to 0.2%, far less than the 10% of one further loss. At 1 in 67 the gain is 0.152%, 0.052% are left, and 210 trades add up to 10.8%, just above it. So the rate jumps there. **If the extra cost at 2x is only 0.05%, the first row gives 8% instead of 0.0%** (13% without the new limit).

**What it doesn't do.** If useless trades lose 10% once in 25 to 50 times, a false lead still comes in about 4 to 7% of samples, with 120 trades in 7% at 1 in 50. Two further losses would cut most of that, but by the skeptic's figures a true gain of 0.2% would then pass in 51% instead of 69%. A report on a lead names these rates, not only the best one.

*Our guess for a lead stays about 15%.*

### The four amendments of 2026-12-24

| Amendment | What changed | Effect on a lead | What had been seen |
|---|---|---|---|
| First | Rules for failures, for the audit and for the day | None on the limits; the audit can take a lead away | Nothing of the events beyond "Known when written" |
| Second: order of the verdicts | The trades decide, no longer the median | **Easier** | No price; an argument and made-up data |
| Second: reader and reading check | Three reading rules; 100 values are checked before the first quote | The check can only delay. Higher values make more purchases likely | 25 trust values against what was paid later |
| Third | Values with "taxes open" aren't bought; the second verdict without them falls away | **Easier** | 24 more such values, 49 in all |
| Fourth: one further loss | One more limit | **Harder** | No price; made-up data |
| Fourth: interest to come | Such values no longer grow | Fewer purchases, as 46 values fall and none rises | The words of the filings, nothing paid |

That no price had been seen at any of them rests on our word; git shows only the order of the texts and the code.

### Two promises

- *Frozen.* After the merge of this amendment, limits, order of the verdicts, purchase rule and costs don't change again. Only the reader may change, and only as the reading check says: after a failed check, with a new reading and a new draw. The technical cases of the first amendment (points 4 and 5) stay as they are. The symbols asked for again (below) were decided with this amendment. **Any other change voids the study.** The script committed with this amendment takes the place of the ones named in the first and the second.
- *After the reading check is decided (Thu 2027-01-07, or the later Thursday), the script isn't edited at all,* except for the repair in point 4 of the first amendment. That repair touches only the fetch, so the line stays valid.
- *The old order beside the new one.* The report names the verdict in the order before the second amendment (median first), on the same trades and limits. If only the new order gives a lead, the first line of the report says so. It also says there that a lead is no proof. That has no effect on the verdict.

### The reader: interest counted twice

**The fault, found by the code review.** Some filings name a price that already holds the interest up to the meeting, or the price of a day still to come. The reader let such numbers grow once more. The words the review named, such as "interest earned through that date", don't occur in the sentences of the values in use. Others do:

| Words next to a number that grew | Values |
|---|---|
| "... which was $X and estimated interest income and taxes post-June 30", "including estimated interest income", "certain estimates for interest" | about 54 |
| A day after the filing: "on or around December 20 at a redemption price of about", "as of April 12" | about 22 |

**The rule.** A number that holds interest still to come, or is for a day after the filing, stays as it is. The words the review named are covered too, also if a past day is named first and "that date" is the meeting's. "Without", "excluding" or "net of" such interest doesn't count, nor does interest up to a day already past.

**The effect.** The stored filings were read again, without a request to the SEC. 76 stated values no longer grow, and one filing now gives another of its numbers ($10.50 instead of $10.55; it seems to be an old one, so that value is 1.5% too low). At the sale, 46 of the 1,374 sure events have a lower value, 17 of them by more than 0.3%; none is higher. The coverage table, the sure events, the quotes to fetch and the draw stay the same. 81 sure values instead of 92 hold more than 0.5% of interest added by us. Among the 36 compared values without "taxes open", 3 changed; none is too high, 6 are too low, as before.

### The reading check, made safer

- *The line in this entry* names the seed, the drawn events and all rules that decide a value, each of the last two by a fingerprint. A check of another draw or another reader no longer opens the way.
- *A refusal by the SEC* ends the program after that one request, stores nothing and says so. Until now it was asked up to eight times, or counted as "no such document". Other faults are tried twice. Only one request is under way at a time. A list that the SEC's search marks as not whole, and a page that isn't a filing, stop the program as well and aren't stored.
- *`later`* stores an event in one line when it is finished, also if the SEC has no report, so a stop leaves nothing half done.

### Could refused requests be hidden in the stored data?

Counted on 2026-12-24 in the stored files, without a request:
- *Filings: no.* None of the 4,922 rows lacks its document, all texts are there, and none looks like an error page (the shortest of all 6,232 stored texts has about 2,400 characters).
- *Symbols: possibly.* 1,130 votes and payouts name no symbol, so it was looked up in the company's other filings. For **44** none was found. For about 20 of them no such filing is stored; there the SEC may have refused, or had none. For the other 24 or so one is stored, but it named no symbol.
- *What this does to the sample.* Without a symbol an event is left out. 28 of the 44 have a sure value and time to buy, so at most 28 events are missing beside the 1,374, about 2%. 25 of the 44 are from 2024 to 2026.
- *Not to be known:* whether a list from the SEC's search was cut short while the filings were collected. The old script didn't look at that mark.

**The 44 are asked for once more,** each once, with the command `symbols`. This is decided before any price and before any passage of the new draw was read. It can add events, or replace the later filing of the same vote by the earlier one: the first filing counts, as always, so no rule changes. **If `symbols` or `later` stops at the same event on two different days for another reason than a refusal,** `later` skips it by its place and counts it as not compared; for `symbols` the state reached so far counts, and the check goes on. If the SEC keeps refusing, the day moves; `symbols` isn't dropped. Found symbols change the list the check is drawn from, so `symbols` comes before the check, and the new coverage table goes into this entry.

**Checked with made-up data:** all cases above, and once more every step from the filings to the registry. A second calculation gave the same 187 trades, mean and t.

### Steps before 2027-01-09

**No longer valid since 2026-12-24:** the steps up to the second reader were done, more than 5 of 100 values were too high, and the study was dropped ([decision](#decision-of-2026-12-24-dropped-before-the-test)). Kept as a record only.

One agent at a time. No price, no `quotes` and no `study` in any of these steps.

| When | Step |
|---|---|
| Right after the merge | In the main checkout: rename `data/spac_trust/read.jsonl` to `read_old_1224.jsonl` and copy the new table there (SHA-256 begins `94978fec362e`). `check` says ok; `coverage` prints the table above word for word. If the new table is lost: `collect` reads the stored filings again, but it asks the SEC as well |
| Once the SEC answers our computer again, **before any passage is read** | `symbols`: asks again for the 44 symbols, at most 176 requests, one a second, about three minutes. Then `coverage`. If its table has changed, the new one replaces the table under "Coverage", and the new number of quotes and of events in the draw is noted here, with a commit and merge |
| Then, no network | `redemption`. One agent reads the events with passages (31 of 100, if no symbol was added) and notes place, value and price paid. The places that could be compared go into the next command |
| Then | `later` with those places, for example `later 5,14`. At most four requests an event, so about 300 in all, one a second, about five minutes. No other job may ask the SEC meanwhile. The script ends at the first refusal; try the next day then, not in a loop |
| Then | `redemption` again, and read the new passages. If fewer than 100 are compared, go on in the drawn order: `redemption 100`, and `later` with the skip after the places. Expect two or three rounds |
| By Wed 01-06 | A second agent reads every value counted as too high and ten others at random |
| **Thu 01-07, last day to decide** | *At most 5 of 100 too high:* the line that `redemption` prints goes into this entry with the two numbers, once, with a commit and merge. `coverage` must then say that it is accepted. The day stays 01-09, and the script isn't edited any more |
| | *More than 5, or fewer than 100 compared:* postponed to Saturday 01-16. The entry says so the same day |
| If more than 5 | Correct the reader (nothing else, see the freeze), read the filings again, new table, new draw with another seed and without all events read so far. |
| If fewer than 100 | Go on in the order until 100 are reached. The limits of 100 and 5 stay |
| **Thu 01-14, for both cases** | All this must be done and the line accepted. Otherwise the day moves to 01-23 or a later Saturday, but not to the first one of a month (retraining); the Thursday before is then the last day to decide |
| Fri 01-08, or the Friday before the new day | The four points of the checklist in the first amendment. The day itself follows its table |

## Result of the reading check of 2026-12-24: failed

Read on the evening of 2026-12-24 (seed 20270106, draw `792f86572341`, values `a885f19e23ca`). **No quote and no price of an event had been fetched.** This section changes no rule.

**100 trust values compared, 8 more than 0.3% too high; 5 are allowed. The check failed.** By the entry's steps the day would have moved from 2027-01-09 to 2027-01-16 at the earliest; later the same night the study was dropped ([decision](#decision-of-2026-12-24-dropped-before-the-test)).

| | First reader, by the letter of point 2 | Second reader (18 events: the 8 and 10 others, not marked) |
|---|---|---|
| Too high | 8: by 0.30 (just over the line), 0.35, 0.37, 0.38, 0.42, 0.43, 0.43 and 1.43% | 6 confirmed, 3 of them with a remark: two by the letter only (coarse totals), one with the stated price as the lower of two. One isn't too high by a later exact total (-0.15%). One rests on a payment that was only announced |
| Within 0.3% | 67 | The 10 others: none too high |
| More than 0.3% too low | 25, down to -3.9% | Not judged |

- *Sample:* 174 places of the drawn order were needed. 74 were skipped: no later report found, no amount named, only an estimate, nobody redeemed, or the payment belonged to another vote.
- *Median* of all 100: -0.02%. The values aren't too high on average.
- *By size of the trust:* not done. The event list doesn't hold the size.
- *Method:* the first reader noted money, shares, stated price and source before seeing any of our values. One rule was added by the first reader before the comparison: where the division and the stated price differ by more than 0.15%, the lower one counts. None of the 8 is too high because of it alone, apart from one filing that contradicts itself by 9%; there the division would have made the value too low. Without that filing 7 would be too high, so the check would have failed as well.

**Before the check: the 44 symbols.** `symbols` ran on 2026-12-24 after the merge: 44 searches, no refusal, none found. The coverage table, the 5,673 quotes and the 1,324 events of the draw stayed the same.

**Requests for `later`:** 398 to the SEC, one at a time, at least 0.99 seconds apart. No refusal (403 or 429). 38 answers were server errors (500). They stopped the program four times; it was started again each time after about two to four minutes, the same evening. This entry separates such faults from refusals. Place 175 was asked for too, but no later report was found, so it was skipped like the 74. Places 176 to 200 were named as compared to save requests, although they weren't. Four of them had been read from reports stored before: one was 1.46% too high, one 0.38% too low, two within 0.3%. They don't count, as 100 were complete at place 174.

### Why were they too high?

**Our added interest.** The reader had taken the right number from the filing in all of them that we reopened. A number for a past day then grows by 79% of the bill rate, and here less than that was paid, in most cases nothing. **Why isn't shown:** the interest may not have reached the holders, or the company's number may already have been meant for the day of the vote.

| Of the 8 | Cause |
|---|---|
| 3 | Paid was the stated number itself, to within 0.05%. The added interest of 0.30 to 0.41% is the whole error |
| 1 | Paid was 1.0% more than stated, for a number five months old. We had added 1.4% |
| 1 | Paid was 0.45% less than stated, after a withdrawal for taxes, by the later report. We had added 0.35% on top, so the value was 0.80% too high (the first reader had used the announced payment: 0.35%) |
| 3 | No error of the reader that can be shown: two totals are rounded so coarsely ("about $2 million") that the division means nothing, and one filing was corrected by a later exact total |

- *It isn't rare.* 87 of the 100 values had grown by interest, 73 of them by more than 0.02%. In 20 of these 73 the stated number was paid, or less, or less than 0.03% more; in 3 others less than half of the added interest was paid. (Four payments are taken from later or clearer statements here, as in the second reading of the table below.)
- *On average the interest is right.* In the grown values 0.18% was added in the middle, and more than that was paid. So it is scatter, not a bias.
- *No sign tells the cases apart beforehand.* We looked at US and foreign companies, the wording of the sentence, bills or bank deposits, the age of the number, mergers and extensions. The groups are small, and none explains the errors. We fitted no rule to them.
- *Too low is another matter.* In 7 of the 25 the number doesn't grow, by our rules. In the 8 we reopened, the company's own number was mostly older or lower than what it paid. In one, the reader took a pro forma number named 20 times instead of the newer one named five times.

**So we know which step makes these values too high, but not why it fails there, and we have no clean correction.** In this sample 5 to 8 of 100 values are too high (95% range of the true rate about 2 to 15%), and we found no sign in the filings that shows which.

### What would lower the count, and what it costs

Worked out on the same 100 events, after the result was known. **So this is no test,** and none of it is adopted.

| Part of the interest that we add | Too high, letter of the rule | Too high, with later exact totals and stated prices for the three doubtful ones, and the payment reported later for a fourth | More than 0.3% too low (same two readings) |
|---|---|---|---|
| All (today) | 8 | 5 | 25 / 26 |
| Three quarters | 3 | 1 | 27 / 28 |
| Half | 3 | 1 | 27 / 28 |
| None | 1 | 1 | 37 / 38 |

- *No interest at all* is the only version without a number chosen by the result. It pushes all values down: the typical error in the middle goes from -0.02 to -0.15%. Of the 1,374 sure values 1,112 would fall, half of them by less than 0.13%, 190 by more than 0.3%. Fewer shares would be bought, and the gap at the sale would look smaller.
- *A smaller part* would be a number picked because it passes on these events.
- *Is it allowed?* Not clear. After a failed check only the reader may change. The growth is part of the reader's fingerprint, but it also stands in the pre-registration as a rule for the trust value, and it moves the purchases. **We didn't change it.**

### A clearer rule for the comparison: not allowed

Four points would make sense: leave out totals too coarse to resolve 0.3% (stated price instead, or skip); prefer the filing that reports the actual payment; don't count announced payments; within one filing take the lower of division and stated price.

**The freeze doesn't allow them.** Only the reader may change, and any other change voids the study. There is a second reason: **they would turn this failure into a pass.** Of the 8, only 4 would be left. A few of the other 92 also rest on announced or calculated payments and would have to be replaced, so the exact count isn't known. A rule written after the result that reverses the result can't be used here.

### Decision of 2026-12-24: dropped before the test

**The study is dropped.** Decided by the coordinating agent, on the owner's standing permission. It is not falsified: no quote was ever fetched, and whether the gap closes stays unanswered. No category is closed.

**Why:**
- *This reader failed its check,* and a new draw with the same reader would only roll the dice again: about 18% to pass if 8% of the values are too high, 62% if it is 5%.
- *Without added interest* the check would probably pass, but then too little could be shown:

| | Without added interest |
|---|---|
| Purchases in the sample | About 140 to 170 (about 200 with it), if 15% of the events look 0.5% cheap today, which is a guess. At 8% it would be about 60, too few for a lead (100 needed) |
| Gain needed for an even chance in a main test | About 0.29% a trade before costs |
| Gain expected | About 0.15%: half of a typical gap of 0.6% closes, and that is halved, as we do with every hoped-for gain |
| Trades a year | 10 to 35 (a judgement; about 11 with the events of 2025) |
| Money | $20 to $70 a year on $1,000, at a hoped-for 0.2% a trade after costs and the whole account in each. At the expected gain (about 0.05% after costs) only $5 to $18 |
| One share that can't be sold (-10%) | $100: one and a half to five years of that gain |
| Chance of a strategy we could use | About 1% (a judgement) |

- *A lead alone wasn't out of reach:* about 30% in the simulation, about 10% if one trade in 100 can't be sold (assuming a true gain of 0.05% after costs under the old rule, give or take 0.15%, which is our guess). But a lead would have been no proof, and this gain is too small to prove on new cases within a few years.
- *Where the numbers come from:* the purchases, the needed gain and the chances of a lead are simulated with **made-up quotes**, on the real dates and the real added interest of the 1,374 events. Three forms of made-up discounts and two models of the reading error gave nearly the same. Both models have fewer values that are too low than the check found, so the figures are rough. The scripts aren't in the repo. No market price was used.

**Not taken:**
- *Calling "no interest" a correction of the reader.* The freeze lets only the reader change, and the interest is also a written rule for the trust value that moves the purchases. Doubtful cases don't count in our favour.
- *A new registration* with another way to value a trust and a clearer comparison. It would be honest, but a second attempt, and by the table not worth the work.

**What would reopen the idea** (each alone is reason enough to look again):
- a source with data from after 2015 that shows at least 0.3% before costs in the last five sessions, at bid and ask;
- at least 100 trades a year with enough size at the quote;
- a cheap way to redeem ($100 a request at Alpaca today).

**What is kept:** the sample stays unseen, as no quote of it was fetched. The filings, texts and tables stay in `data/spac_trust`. The 200 places of this draw count as read.

**The script is unchanged.** `quotes` and `study` stop before 2027-01-09 by the date. From then on they stop because no accepted result of a reading check stands in this entry. None may be added.
