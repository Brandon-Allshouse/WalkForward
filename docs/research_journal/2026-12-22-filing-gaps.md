# 2026-12-22: overnight gaps with a non-earnings 8-K, and gaps without any filing

**HOLD (added 2026-12-22): don't run this before 2027-01-01.** Its sample has not been looked at, so it could still earn a research pass (SPEC §7.2); running it earlier uses it up. Plan: rule A as a main test for 10 points in January 2027, one attempt. The rules below are unchanged.

**Not run yet.** No return of these events has been computed.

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
