# 2026-12-22: overnight gaps with a non-earnings 8-K, and gaps without any filing

**Status (2026-12-23): closed on its costs, the study was not run.** The cost-only check of rule A found an average round trip of 29.9 bps; above 15 meant stop. This study has computed no return of these events. The result is at the end; the rules before it are as they were committed.

*Outdated by this:* the HOLD of 2026-12-22 ("don't run this before 2027-01-01"). There is nothing left to wait for: the study isn't run at all, in January or later, without a new entry.

**Question.** A stock opens far from its last close. If the company told the SEC something overnight, does the move go on? If nobody filed anything, does it come back? By enough to pay for the trade?

**Why it might.** Published work says moves with news continue and moves without news reverse:
- [Chan 2003](https://econpapers.repec.org/RePEc:eee:jfinec:v:70:y:2003:i:2:p:223-260): drift after bad news, reversal after large moves without headlines, mainly in small, illiquid stocks (months).
- [Savor 2012](https://rpc.cfainstitute.org/research/cfa-digest/2013/02/stock-returns-after-major-price-shocks-the-impact-of-information-digest-summary): the same for daily moves above 10%, over 5 to 40 days, 1995-2009; "information" there is an analyst's report.
- [Jiang, Li and Wang 2021](https://ideas.repec.org/a/eee/jfinec/v141y2021i2p573-599.html): the part of a day's return that comes with news goes on for several days; they report a profit after costs.
- [Lerman and Livnat 2010](https://ideas.repec.org/a/spr/reaccs/v15y2010i4d10.1007_s11142-009-9114-7.html): some 8-K items are followed by drift.

Only abstracts and summaries were read, not the papers. None of them tests buying minutes after the open. Against it: large and mid-size stocks, years after publication, and attention-driven high opens are said to fade during the day.

## Pre-registration (written 2026-12-22 17:12 ET, before any return was computed)

**Known when written.** Gap-ups of the top 100 since 2020 earned +9.6 bps a trade after costs, no more than random entries in the same stocks; gap-downs that recovered their range lost 13 bps before costs
(2026-12-18-opening-gaps; those trades exit at stops). Earnings-morning gaps in two positions failed (2026-12-22-intraday-aggressive). So B starts with evidence against it. New here: the filing, stocks 101 to 1,500, real quotes.

**Stocks.** Members of us_broad large, mid and small on the day (delisted ones included), last close $10 or more, $25 million or more a day (60 sessions, to the day before), no corporate action in two sessions, 2016-05-02 to 2026-06-18.

**Gap.** First trade of the session over the last close, less SPY's. It counts only if the minute bars of 09:30 to 09:33 show that trade: otherwise it was not known at 09:34, and there is no trade.

**Groups,** from SEC acceptance times:
- *Filed:* an 8-K with item 1.01 (agreement), 7.01 (Regulation FD) or 8.01 (other events), accepted from the last close to **09:15**. These three are where companies put news they choose to tell. Managers leaving (5.02), votes (5.07),
  debt (2.03) and exhibits alone don't count: no clear direction, or known before.
- *Quiet:* no filing at all since the last session's open, except routine ones (list in the script: insiders' and holders' reports, structured notes, staff plans).
- *Neither:* filings during the last session, after 09:15, or of other kinds.
- Out of both: results (item 2.02) in the last three days, a 10-Q or 10-K since the last open, results due (last year's report 357 to 371 days ago and none in the last 45 days), and companies without an 8-K in 200 days (foreign ones file 6-Ks).

**Trades.** Decided at 09:34, bought at the ask of the first valid quote from **09:35:00** (one minute's margin; at 09:31 spreads are about twice as wide). Sold in the closing auction. Long only: this account can't short.

| | Buys | Sells | Control | Account parts |
|---|---|---|---|---|
| **A** | filed, gap +2% to +15% | same day's close | up to 3 quiet gap-ups of the same morning, nearest in size (at most 1.5 times larger or smaller); same band, any band if there is none | 5 |
| **B** | quiet, gap -2% to -15%, the 5 deepest | same day's close | one random stock each, same morning and band, gap within 1% of SPY's | 5 |
| **C** | as A, unless still held | fifth session's close | as A | 10 |
| **D, AGGRESSIVE** | filed, gap +8% to +50%, the 2 largest, 50% each | same day's close | as A | 2 |

D leaves out stocks that moved less than 1% from 09:30 to 09:33: targets of a takeover sit at the offered price. Splits of $500 need fractional shares.

**Costs.** In: the real half-spread at the purchase. Out: the measured table (`configs/costs/us_stocks.yaml`). 2x doubles both. Controls pay nothing.

**Each rule has its own verdict.** Averages by day over open positions, Newey-West t with 5 lags. All must hold:
1. A, B, C: return less control less costs above zero with **t >= 2.5** (four rules: the two-sided 5% line is 2.50). D: the same for its own return after costs, without the control;
2. above zero at 2x;
3. above zero in 2016-2020 and in 2021-2026;
4. the stocks' own return after costs above SPY's over the same hours.

A pass makes a *candidate*. It becomes a strategy only if an account in equal parts (idle parts earn nothing) also has a Sharpe above SPY's; that is reported for all four. For D also the worst day, largest fall, what $1,000 became, and the chance
of falling to half within a year (10,000 resampled years, blocks of 10 sessions).

**If the quotes can't be had** for more than 10% of the planned events, the result is reported as unusable, not as a failure.

**Trials logged:** four.

## Events (counted, no return computed)

| | Events | A full year | Mornings with one | Without a control |
|---|---|---|---|---|
| **A** (and C, before leaving out stocks still held) | 2,832 | 138 to 555, median 244 | 1,444 of 2,548 | 249 |
| **B** | 10,683 | 851 to 1,189 | 2,501 | 0 |
| **D**, before the 1% range rule | 481 | 21 to 86 | 417 | 296 |

- Of 176,841 gaps of 2% or more beyond SPY's, 5,557 (up or down) are *filed*, 86,134 *quiet*, the rest neither. So 8-K gaps are not "thousands a year", as the roadmap says, but about 280 on the upside.
- A: 1,735 small, 840 mid, 257 large. 555 events are from 2020. The most common items are 7.01 or 8.01 with exhibits.
- The table's half-spread is 6 bps for the median event of A and B, 9 for D. The real one at 09:35 will be higher.
- Events without a control count in the stock's own return, not in rule 1. D has too few controls to be judged against them, so its control is information only.

**Expected.** All four fail. Chance of a pass: A 7%, B 3%, C 6%, D 3%. A round trip should cost about 20 bps (guess: 12 to 14 in, 6 to 9 out). With noise of about 3.5% a trade (also a guess), A needs about 40 bps before costs to reach t 2.5, B about 30. So a smaller true edge would be missed:
a failure means "not large", not "nothing".

## Known weaknesses

- *Quiet* means nothing filed. A press release, a rating change or a sector story leaves no trace, and an 8-K may follow up to four business days later. That blurs both groups, as it would live.
- An 8-K often repeats a press release: the filing time is a safe upper bound, not the moment of the news. Items say what kind, not whether good or bad; the gap does.
- Acceptance is not publication; 19 minutes to the decision should cover the difference, but it was not measured.
- The first trade can be a small print away from the auction. The quote at 09:35 is what is paid, but the choice rests on that print.
- 2020 has far more events than other years; averages by day soften this, they don't remove it.
- A stock without a valid quote within a minute of 09:35, or halted, is dropped (counted). The five deepest are not refilled.
- Closing auctions can't be tested on paper: the broker simulates them.

## Download and commands

Cached already: filing times, daily bars, official closes, SPY's minute bars. Missing: minute bars and quotes for 30,127 stock-mornings on 2,519 sessions. That is one call a session for bars, one or more for quotes, and one for each stock without a valid quote in the first five
seconds: roughly 8,000 to 11,000 Alpaca calls, 1.5 to 2 hours at 100 a minute (the share of single calls is a guess). Run it after the close, and not beside another download: the account's limit is 200. No SEC calls are needed.

`check` covers, on made-up data: filings at the close, during the session, at 19:30 (the next day in UTC), 09:15:00 and 09:15:01, across a weekend, both clock changes, the half-day and holiday of July 2024; results just out, due and already reported; that changing everything after an
open changes no gap, close or volume used at it; matching of controls; hand-computed returns, costs, account and verdicts.

Script: `scripts/2026-12-22-filing-gaps.py`, from the main checkout: `check`, `count`, `fetch`, `study [run id]`.

## Amendment 2026-12-23, 03:28 ET: a cost-only check of rule A first

No cost at real quotes was seen when this was written. Rules A to D above are unchanged.

**January's plan is now:** the insider check, then the cost-only check; if both say stop, spend nothing and keep the reserve. (`insider-real-costs` is the insider check. If it says go, insiders get the points first. **It said stop on 2026-12-23,** so only this cost-only check is left.)

**Why.** Rule A as a main test has a chance of about 2% (1 to 4%; `docs/ideas_backlog.md`, "Which known effect deserves a main test"). The 7% above was for an easier bar. Costs are the part that can be measured without using up the sample.

**What it reads.** The stored list of events (`plan.parquet`), nothing else decides which exist: all **2,832** of rule A on 1,444 mornings. For each, the first valid quote from 09:35:00, at most 60 seconds later, found by this study's own code.
**It reads no closing price and no bars, and computes no return.** The size of the gap, known before the purchase, only selects the events. The reserve's table only says on which side a company is. The check keeps the half-spread and drops bid and ask, so no price change can be computed from its files or its report; `check` proves that moving all prices leaves the report unchanged.
It therefore covers **both halves of the companies**, reserved ones too, and uses nothing up. It logs no trial.

**Cost,** the formula above: buying at the ask (ask over midpoint, less 1) plus the measured table's half-spread for the closing auction, which the list already holds. 2x doubles both. So only the buying half is measured here; the selling half stays an estimate.
- *No valid quote:* left out of the average, because the rule itself doesn't buy such a stock ("Known weaknesses"), so the average is close to what the study would pay, not equal: the study averages by day and also drops stocks that opened late (last point below), which probably cost more, so this check leans towards "stop". Settled before this check read any quote.
  They are counted, with their share by year and by side of the company reserve. Information only: the average with 250 bps for buying them, the most a valid quote can cost (spread of 5%).
- *All events, no sample.* If costs vary by 20 bps between events, 400 would give a standard error of 1 bps, and all 2,832 about 0.4, more if costs of one morning move together. The error is added up by morning.
- Included, though the study leaves them out: events whose first trade wasn't visible by 09:34. Telling them apart needs the bars.

**The line, fixed now: stop if the average round trip of the events with a valid quote is above 15 bps.** More than 10% without a quote: unusable, as above, and no main test either. The average by event decides; every other figure is information.

| Round trip | Expected t, gain 12 bps | Chance | t, gain 20 bps | Chance | Gain needed to pass |
|---|---|---|---|---|---|
| 10 bps | 0.25 | 8% | 1.25 | 23% | 33 bps |
| **15 bps** | **-0.4** | **4%** | **0.6** | **15%** | **38 bps** |
| 20 bps (guess above) | -1.0 | 2% | 0.0 | 9% | 43 bps |
| 25 bps | -1.6 | 0.4% | -0.6 | 4% | 50 bps |

*Assumed:* error of the mean 8 bps (implied by the 40 bps above; 3.5% a trade alone gives 6.6, the rest allows for the control and for events on the same morning); true gain 12 give or take 12, or 20 give or take 15; t 2.83 and a profit at 2x costs needed. 12 is a guess: no paper gives a figure for this trade, and two related rules of ours failed (rises on a filing -12.0 bps against control, filings by noon +0.9; 2026-12-22-frequent-stock-rules).
15 bps is a judgement, not a calculation: the kinder guess falls from 15% there to 12% at 17 bps and 9% at 20.

**What the answers mean**
- *Stop:* rule A gets no main test in January and its returns stay unread. It can reopen with cheaper trading or a published figure above the gain needed.
- *Still open:* **nothing is proven.** Costs say nothing about gains. Rule A only stays on the list until January, with a chance that is still small, behind the insiders. The main test then needs its own entry, which must first restate the chance at the measured cost and say why 10 points are worth it.

**Commands,** from the main checkout: `scripts/2026-12-23-filing-gaps-costs.py` with `check`, `count`, `fetch`, `report`.
- *Calls:* none if this study's own `fetch` has finished; its stored quotes at 09:35 are reused. Otherwise 1,444 (one a morning) plus one for each stock without a quote in the first five seconds and some second pages: about 1,700 to 2,000 (a guess), 19 to 22 minutes at 90 a minute.
- `fetch` stops itself at 08:40 ET on weekdays (until 16:30) and during the nightly snapshot (01:40 to 02:30). It keeps finished months and goes on from there. It writes only to `data/filing_gaps_costs`.
- Before 2027 this doesn't break the hold, which protects returns.

## Result of the cost-only check (run once, 2026-12-23, 05:23 ET)

**Stop: too expensive.** The average round trip is 29.9 bps, twice the line of 15. So rule A gets no main test in January.

| 2,832 events, 1,444 mornings, 122 months | bps |
|---|---|
| **Average round trip** (decides; line: 15) | **29.9** (standard error 0.53) |
| - buying at the ask, measured | 21.6 |
| - selling in the closing auction, from the table | 8.2 |
| Median | 22.7 |
| Average by morning | 28.8 |
| At 2x costs | 59.7 |
| Large / mid / small companies | 13.3 / 18.6 / 37.8 |
| Lowest and highest year | 22.0 (2016) / 35.2 (2025) |
| With the missing ones at the worst price | 31.3 |

- *Missing:* 18 events (0.6%) had no valid quote within a minute; more than 10% would have made the check unusable. 2020 lacks most, 2.2%.
- *Not close:* 20 bps had been guessed. No year is under 15, and neither is the median.
- *With the assumptions of the table above* the expected t is about -2.2 at a gain of 12 bps and -1.2 at 20. To stay above zero at 2x costs, a trade would have to gain about 60 bps.

**Large companies alone cost 13.3 bps, under the line. That doesn't save the rule.** The line was set for all events. Choosing the cheap group now is choosing after the fact. It also has only 257 events in ten years: at 3.5% of noise a trade they would have to gain about 75 bps to reach t 2.83 (worked out afterwards). It needs a new entry with its own sample.

**What was looked at, exactly**
- The study's own download had finished that night. For all groups, reserved companies included, it stored the quote at 09:35 and the minute bars of 09:30 to 09:33. The check took rule A's quotes from there, kept only the half-spread, and didn't open the bars.
- 1,370 of the 2,832 events are of reserved companies (SPEC §9.4). Their prices were fetched, and their costs are part of the figures above. **This study computed no return for any event, reserved or not.** So the returns of the reserved half are unread in this study, but its costs are known now.
- No trial was logged.

**What follows**
- Rule A stays unread. It reopens with trading at about 15 bps a round trip or less, or with a published gain, for a trade like this one, above about 60 bps.
- The check covers rule A only. C buys the same events and pays the same to enter. The costs of B and D were not measured. They are closed with A as a decision, not as a result: 3% was their chance when written, and B started with evidence against it.
- The study's script refuses only until 2027-01-01. After that date nothing but this entry stops it.
