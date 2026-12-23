# 2026-12-22: insider purchases at real quotes, a first check on the sample already seen

**Result (2026-12-23): stop, the idea is closed.** Written 2026-12-22, 22:22 ET, committed in b9b195e, run once on 2026-12-23 at 04:00 ET. The result is at the end; the text before it is as it was committed.

**Question.** Shares that company insiders bought rose 27 bps more than SPY from the next open to the close, before costs (2026-12-22-insider-purchases, "Where the first day's rise happens"). After what a small account really pays, is
enough left to make a formal test on other events worthwhile?

**A good result here proves nothing.** The idea was found in these events, so a gain in them is expected even if the effect was luck. The check can only close the idea, or allow a formal test in January 2027. It can't earn a research pass or a lead.

**Two groups stay closed.** The second sample that 2026-12-22-insider-same-day set aside, **1,692 events** (smaller purchases, large companies; not measured from open to close), can still earn a research pass, once, from 2027-01-01 (SPEC §7.2). And 843 events of its main sample were never measured from open to close either, but most were events in the first study's rows (below).
Those 843 are not clean enough for the main test and were not part of the lead either, so they stay out of both. This script can't reach either group. It works on a fixed list of 3,100 events, checked by a hash that also covers band, dollar value and last close, and every step stops if any other event turns up. The monthly quote files also hold other
events' quotes; those rows are dropped when a file is read.

*The company reserve* (SPEC §9.4) was drawn the same evening. This check and January's main test keep their full samples, as promised before: 1,627 of the 3,100 events and 833 of the 1,692 are of reserved companies. For insider purchases the reserve therefore proves nothing later.

## Pre-registration (rules fixed before any return at these quotes was computed)

**Known when written.** The +27.3 bps (median 13.2, t 5.88 by day; 4,306 events, 1,699 sessions), positive in all 11 years. Its price was the day's first trade, which nobody can count on getting.
It is also probably a few bps too high: the 4,306 were filtered by the same day's close (correction in that entry). So "stop" is a little more likely than the 27.3 suggests.

**Which events.** The main sample of 2026-12-22-insider-same-day has 3,943: mid and small band, purchases of $100,000 or more known 15 minutes before the open, last close $10 or more, average volume of $50 million or more a day, 2016-05-02 to 2026-06-18.
Counted without returns: 3,097 are among the 4,306, the other 846 are not. Why, from the first study's script:

| Reason | Events | Known before the open? | Side |
|---|---|---|---|
| The company had an event in the five sessions before and was still "held" | 788 | yes | closed |
| Another purchase was filed during the session (after 09:15) | 35 | no, but it is a filing time, not a price | closed |
| The last six sessions of the sample: no room for a five-session hold | 18 | yes | closed |
| **The stock closed below $10 that day** | 5 | **no: it follows from the outcome** | by the other three rules: 3 in this check, 2 closed |

- *The five are the exception.* They opened the day from a last close of $10 or more and ended it below, so they fell, and the first study dropped them (found by elimination, not by looking at prices). Leaving them out would flatter the result. So the dates alone decide where they go.
  MAC (2020-03-16), KIM (2020-03-18) and SOFI (2022-03-07) are **added to this check** for that reason. BRX (2020-03-18) and RKT (2022-04-07) were still held, so they are among the 843.
  **This check: 3,097 + 3 = 3,100 events** on 1,453 sessions. **Closed: 846 - 3 = 843.**
- *Why the 843 are not in the main test.* 596 of them were events in the first study's own rows: all 596 in "Hold 1", 35 of these also in the main result. In January the 843 are reported once, as a secondary figure declared here: it can neither rescue nor turn the verdict.
- *Of the 1,692* none was among the 4,306, and no open-to-close return of theirs was computed. They aren't untouched either: seven were events of the five-session study, and for 174 more the day lies inside the five-session return of an earlier event of the same company (282 with the 10- and 20-session rows).
  We accept that: those returns did not suggest the idea. The 843 stay out because so many of them were events in the first study's own rows.

**Trade.** Buy at the ask of the first valid quote from **09:31:00**, at most 60 seconds later. Sell at the bid of the first valid quote from **five minutes before the close** (15:55, on half-days 12:55). No auction orders.

**Rules for bad data**
- *Valid quote:* bid above zero, ask above the bid (so no locked or crossed quotes), spread below 5%. Otherwise the next quote counts.
- *No trade, counted by reason:* no valid quote within the 60 seconds; the listing exchange has not opened the stock yet, or has no opening print; SPY has no minute bar at that time (the whole market was halted, as on 2020-03-16); an ask below half or above twice the last close (a data error).
- *No valid quote until the close:* sold at the official closing price less 2.5%. Without one either (halted into the close): 10% of the price paid is lost. Both are assumptions. Such events are never dropped, because that would hide the worst cases.
- *Fees on the sale:* SEC $27.80 per million dollars and FINRA $0.000195 a share, for all years. This is the highest SEC rate found for 2019 to 2026; earlier SEC years and FINRA's rate are unconfirmed. Together at most 0.5 bps on exact amounts, so they can't change the verdict. Rounded up to cents they are about 1 bps of a $200 part, in the whole-share row only.
- *2x:* twice the real half-spread at both ends, twice the fees and twice the two assumed losses.

**Account.** $1,000 at each morning's start, in five parts of $200. More than five events: the largest purchases, chosen before the open. A part without a trade stays idle. A return for each of the 2,548 sessions, zero when idle.
Two versions: exact amounts, and **whole shares** with each fee rounded up to a cent. Stocks above $200 (10% of the events) can't be bought whole.

**Main question, one answer.** Version 09:31, exact amounts. Go on to a formal test only if all three hold, otherwise **stop: the idea is closed** and the second sample isn't used for it:
1. the mean net result an event is **17.1 bps or more**, both alone and less SPY over the same minutes (the lower one counts);
2. the account's daily returns reach **t 3.49** in the registry's own test (Newey-West with 5 lags, error times 1.10, with and without exposure to SPY and to long Treasury bonds (TLT), the worse one). It uses the project's own functions, the same as a main test: daily returns with distributions, less T-bills. The script refuses if any is missing;
3. at 2x costs the mean an event and the account are above zero, because every main test must hold that bar too.

No other row can rescue it.

**Information, logged as trials:** buying at 09:35, buying at 09:45, whole shares. Not trials: the two halves of the years, costs, reasons for no trade. Four trials in all.

**Coverage.** The script refuses unless every month has its files and at least 95% of the 3,100 events have a valid quote at each time (09:31, 09:35, 09:45, before the close) and auction records.

### Where 17.1 bps and t 3.49 come from

1. *Noise of one event.* 27.3 bps with t 5.88 means an error of 27.3 / 5.88 = 4.64 bps for the average over 1,699 sessions. With independent events, and the counted number of events a session, one event has a noise of 4.64 x 1,699 / √1,011 = **248 bps** (1,011 is the sum of 1 / events over the sessions).
   *Assumption:* the 27.3 bps are the mean by event, but t 5.88 comes from averages by day, whose mean wasn't recorded. If the mean by day was lower, the noise is lower in proportion, and the other way round. Rule 2 doesn't depend on this.
2. *What 10 points ask for.* p of 0.005 with 2,548 sessions is t 2.578, times the error factor of 1.10: **2.84 plain errors**.
3. *Second sample.* Its error is 248 / √1,692 = 6.03 bps. So it passes in half of all cases if the true gain is 2.84 x 6.03 = **17.1 bps** after costs, and in four of five at 22.2.
4. *The same as a t.* With equal gain and noise an event, t grows with the root of the number of events. This check must reach 2.578 x √(3,100 / 1,692) = **3.49**, already divided by the error factor.

Rules 1 and 2 say nearly the same. The first uses the noise estimated above, the second the noise found in the run, in case the estimate is too low.
**An even chance is the least that justifies using up a sample that exists only once.** It is also a kind estimate: the gain here is probably too high, because the idea was found there, and the market's own moves add noise.

**Expected: stop, about nine times in ten.** The intraday cost table (75th percentiles) gives about 21 bps for buying in the first 15 minutes and 3 for selling, so the real cost may be 15 to 25 bps. From 27 bps that leaves 2 to 12, less whatever is gained in the first minute. 17 bps need a round trip of 10 bps or less, or a larger gain than in the first study.
Rule 3 is as hard: the gain before costs must be more than twice the costs.

## Coverage on 2026-12-22, 22:39 ET (counts only)

| The 3,100 events | Months there (of 122) | Events with a valid quote | Asked, no valid quote | Not downloaded |
|---|---|---|---|---|
| Auction records | 122 | 3,100 | 0 | 0 |
| 09:31 | 84 | 1,953 | 24 | 1,123 |
| 09:35 | 110 | 2,640 | 10 | 450 |
| 09:45 | 111 | 2,650 | 16 | 434 |
| **Before the close** | **0** | **0** | - | **3,100** |

**Nobody is downloading the quotes before the close.** The study on hold sells in the closing auction and never needed them. The script's `fetch` gets them, for the 3,100 events only: at least 1,453 calls, about 30 minutes at 50 calls a minute. Run it after the other downloads have finished.
So far 98.8% of the events asked for at 09:31 have a valid quote.

## Weaknesses
- Quote sizes weren't stored. $200 should fit into almost any quote, a larger account may not.
- A quote can stay on display while a stock is halted. Pauses of single stocks aren't in our data.
- The order is assumed to be filled at the quote seen, without delay.
- No matched controls. These stocks had fallen before, so part of the gain may be an ordinary rebound (see below).
- 35 events (about 1%) are missing because another filing came later that day. If they did 1% worse or better than the rest, the mean moves by about 1 bps.
- The noise estimate comes from stocks of all volumes, less SPY, and treats events of the same day as independent.

## How to run

From the main checkout, with `uv run --no-sync python docs/research_journal/scripts/2026-12-22-insider-real-costs.py` and then:
1. `check`: the calculations on made-up data;
2. `fetch`, then `coverage`;
3. `study`: once. It refuses if this entry or the script isn't committed, if it has already run, or if quotes are missing. It writes to the registry, so only while no container does.

## DRAFT, not a registration: the January main test, 1,692 events not measured from open to close

Only if the check above says go on. It needs **its own entry**: this study will have run by then, and the registry refuses a main test for it. The block has another key than `main_test` on purpose, so that nobody can register it from here.

```yaml
draft_of_main_test:
  name: insider_second_sample_2027
  rule: >-
    buy at 09:31 at the ask, sell five minutes before the close at the bid; insider purchases of 25,000 to 100,000 dollars (mid and small
    band) or 25,000 and more (large band), known 15 minutes before the open, volume 50 million dollars a day or more; five equal parts
  test: daily gain over cash after 1x costs, 2016-05-02 to 2026-06-18, one-sided
  benchmark: cash
  risk_premium: >-
    none from bonds or sold options; stock market exposure during the day only, which the test removes; possibly the ordinary
    rebound of stocks that have just fallen, and a premium for smaller companies
  points: 10
  capped_gain: false
  start: 2016-05-02
  end: 2026-06-18
  bars: [cost_stress]
  data_seen: >-
    the idea comes from insider-purchases (4,306 other events of the same years) and insider-real-costs (3,097 of them and three
    more); no return of these 1,692 events from open to close was computed; seven were in the five-session
    study, and 174 more days lie inside five-session returns of earlier events of the same companies
  # config: needed if it may be promoted, see below
```

1,692 events on 1,138 sessions: 626 large, 444 mid, 622 small. Ten of the year's 200 points.

**Secondary figure, declared now:** the same trade on the 843 closed events, reported once in the same entry with its mean and t. It is no check of the main test and changes no verdict, because most of these events were in the first study's rows.

**To settle first**
1. **Script or engine.** The sample can be used once. A pass from a script has no strategy config, so it can't lead to a promotion today (SPEC §8.3). If the rule should ever trade, the one main test must be the engine's run. Build the config first.
2. **What would be promoted.** The promoted config must be the tested one, which trades second-sample events only. A rule for all insider purchases would include events already seen. Either accept the narrower rule or decide beforehand how the others are treated.
3. **Rebound or insiders.** The test against cash can't tell them apart. The matched controls of 2026-12-22-insider-same-day could, as a bar that must hold too. It needs the controls' quotes before the close.
4. **Same years.** Both samples come from 2016 to 2026. A pass would show that the effect isn't luck of the events, not that it lasts. Paper trading decides that.
5. **Quotes before the close** for the 1,692 and the 843 events: to be downloaded in January by the new script.
6. **Changes to the test's rules** before 1 January: compute the bar again, but not after this check has run.

**Smallest way into the engine** (proposal, nothing built)
- *An events file* written once by a script, with session, symbol, dollar value, band and the time it was known, and a hash in the config. The run loads minute bars for these stock-days only, as opening-gap runs do; `events:` would need a second source besides the opening scan.
- *A strategy of a few lines:* on the 09:30 bar's close (09:31) buy the day's largest purchases, 20% each, at most five; sell six minutes before the close. The engine then fills at the open of the 09:31 bar and five minutes before the close, the same times as here.
- *Costs:* `configs/costs/us_stocks_intraday.yaml`. It is a table of 75th percentiles and dearer than most real quotes, so the engine's result will probably be lower than the script's. That must be weighed before the points are spent.
- *Data:* SIP minute bars of 1,692 stock-days, most of them not in the cache.

## Result (run once, 2026-12-23, 04:00 ET, run `20261223-090044-1ed57314`)

**Stop: the idea is closed.** The rise after an insider purchase is there again, as it had to be in the events where it was found. But buying at the ask and selling at the bid costs nearly all of it. Of 31.7 bps, 28.3 go to costs. The 3.4 that remain can't be told from chance, and are only 1.1 more than SPY earned in the same minutes.

| 3,100 events, bought at | **09:31 (decides)** | 09:35 | 09:45 |
|---|---|---|---|
| Trades | 2,882 | 3,067 | 3,078 |
| Gain before costs, bps a trade | 31.7 | 20.4 | 15.3 |
| Costs | 28.3 | 21.1 | 15.5 |
| **Gain after costs** | **3.4** | -0.7 | -0.2 |
| After costs, less SPY | **1.1** | -3.9 | -6.0 |
| Median trade after costs | -3.1 | -3.6 | -2.7 |
| At 2x costs | -24.9 | -21.9 | -15.9 |
| t of the account (3.49 needed) | 0.27 | -0.36 | -0.42 |
| $1,000 account, a year | +2.9% | +0.7% | +0.1% |
| The same at 2x costs | -12.4% | -11.4% | -8.9% |
| Worst day | -5.0% | -6.2% | -7.3% |

**The three conditions, all needed, all failed**

| | Needed | Found | |
|---|---|---|---|
| 1. Mean net result an event, the lower of alone and less SPY | 17.1 bps | 1.1 | fails |
| 2. t of the account's daily returns | 3.49 | 0.27 | fails |
| 3. Mean an event and account at 2x costs | above zero | -24.9 bps, -12.4% a year | fails |

- *Not close:* the first is missed by 16 bps. The median trade loses, and 49% of the trades win.
- *Waiting doesn't help.* At 09:45 the costs are about half as high, but so is what is left of the rise.
- *Costs* were a little above the 15 to 25 bps expected here.
- *Halves of the years* (information): +7.7 bps after costs in 2016-2020, +0.9 in 2021-2026.
- *Coverage:* auction records 100%, valid quotes 99.0% at 09:31, 99.6% at 09:35, 99.4% at 09:45, 99.9% before the close; 95% was needed.
- *No trade at 09:31:* 186 stocks had not opened yet, 32 had no valid quote. Of the 2,882 trades 2,880 were sold at a quote, one at the official close less 2.5%, and one had no price until the end and was charged the 10% loss.

**Whole shares at $1,000** (information): +3.2% a year, t 0.55, so not distinguishable from zero either.
- *In dollars:* $325 in ten years, on an account set back to $1,000 every morning. Averaged over all sessions, 17% of it was invested.
- *Costs* (worked out afterwards from the stored trades, rounded): the 2,506 trades earned about $1,440 before costs. Spreads took about $1,065 and fees $50, two cents a sale.
- *SPY* would have earned about $97 with the same dollars in the same minutes.
- *Why more than the 3.4 bps an event?* The account takes at most five events a day and no stock above $200. That is a different choice of trades, not a better rule.

**Trials logged:** four, as planned (09:31, 09:35, 09:45, whole shares). The registry stood at 32,445 afterwards.

**What follows, as fixed before the run**
- "Otherwise **stop: the idea is closed** and the second sample isn't used for it." So there is no main test on insider purchases in January, and the draft above is void. No points are spent.
- The 1,692 events of the second sample stay unmeasured from open to close. So do the 843 closed events: they were to be reported only together with that main test.
- `2026-12-23-insider-forward` is closed unread by its own first condition.
- Buying more patiently doesn't reopen it. For that the backlog asked for a miss of less than about 5 bps; it was 16.

**What this doesn't show:** that insiders' purchases say nothing. The rise before costs is real in these events, but it can't be had at quoted prices so soon after the open. The jump before the open (`2026-12-22-insider-purchases`) can't be bought at all.
