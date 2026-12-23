# 2026-12-23: insider purchases on days nobody has looked at, one look in January 2029

**Closed unread (2026-12-23, 04:00 ET).** `insider-real-costs` said stop, and the first condition below reads: "`insider-real-costs` says **stop**: closed unread, and no data is fetched for it." No return of these days was looked at, no trial logged, no points spent. There is no look in January 2029.
*Left open:* the entry doesn't say whether other studies may now use insider purchases accepted after the close of 2026-06-23. Until that is decided, they stay unused.
The rules below are unchanged.

Written and committed on 2026-12-23, before `insider-real-costs` ran, so that its result can't have shaped these rules. No return, price or event of the period below was looked at to write it, as far as our records show. Tightened the same night after an audit, also before that run.

**Question.** Does buying after an insider purchase and selling before the close pay after real quotes, on days that came after the idea was found?

**Why it is needed even if January's main test passes.** January tests 1,692 events of a special kind (small purchases, large companies) from the same years, 2016 to 2026-06-18, in which the idea was found. The whole rule, all purchases of $25,000 or more, can't be proven on those years, because its larger part (3,943 events) has been seen in some form. Only later days can do that.

## It touches none of the three older groups

| Group | Events | Period | Here |
|---|---|---|---|
| Seen, `insider-real-costs` | 3,100 | to 2026-06-18 | not used |
| Kept for January's main test | 1,692 | to 2026-06-18 | not used |
| Closed, secondary figure in January | 843 | to 2026-06-18 | not used |
| **This record** | expected about 1,100 | **2026-06-24 to 2028-06-30** | all |

- The hold until 2027-01-01 stays as it is. This entry gives no reason to run anything earlier.
- January's rule, sample, price and verdict don't depend on this record, and nothing from it may be read before January's test is recorded.
- *Not strictly forward:* the days from 2026-06-24 to the commit already existed when this was written. As far as the journal shows, nobody sorted them by insider purchases. They count, and are also shown separately. The files already stored end with filings of 2026-06-22, whose event day is at the latest 2026-06-23; that day is therefore left out.

## Whether it is read at all (decided now)

1. `insider-real-costs` says **stop**: closed unread, and no data is fetched for it. If it hasn't given a verdict by 2028-12-31: closed unread.
2. It says go, but in January's main test the mean net gain an event (1x costs, exact amounts, the stock alone, all events with a trade) is **zero or less**: closed unread. If that test hasn't been recorded by 2028-12-31: closed unread.
3. Otherwise it runs once, whatever January's verdict was.

Expected: stop at step 1, about nine times in ten (that study's own estimate).

## Rules

**Event.** As in `insider-same-day`: original Form 4, officer or director, open-market purchase (code P) at 0.6 to 1.67 times the last close, at most 5 calendar days after the trade, joint reports counted once, summed by company and session. Accepted by the SEC from the previous close to 15 minutes before the open.
- *Stocks:* member of `us_broad` large, mid or small that day, last close $10 or more, average volume $50 million or more a day over the 60 sessions before, no corporate action in the last two sessions. Bands as built by the universe rules at this commit, extended month by month. Reserved companies are included: this is a main test, and the reserved half of insider purchases is thereby used too, as `insider-real-costs` already says for the older years.
- *Size:* **$25,000 or more in every band.** One rule, no split by size.

**Trade, costs, bad data, account:** those of `insider-real-costs` as committed in b9b195e, unchanged. Bought at the ask of the first valid quote from 09:31:00, sold at the bid of the first valid quote from five minutes before the close. $1,000 each morning in five parts of $200; with more than five events the largest purchases. Fees and the two assumed losses as there. 2x doubles all charges.
The calculation is imported from that commit. New code may only load filings, bands, prices and quotes for the new dates and replace the fixed event list and dates. Choice of events, prices, bad-data rules, fees, losses and the account are that commit's functions. Ties in purchase size go by ticker, A to Z, as there.
Fees stay as in that script (SEC $27.80 per million, FINRA $0.000195 a share). If what a small Alpaca account really paid in the period was higher, commissions included, the higher amount is charged. T-bills, SPY and TLT are the ones the registry uses at the time of the look.

**One look: 2029-01-02 or the first weekday after it on which it can run.** The research cutoff has then passed 2028-06-30. If it is late, the sample still ends on 2028-06-30.
- Until then only counts may be shown: events, sessions, missing quotes. No return, no price change, no running total, on no dashboard and in no digest.
- Until the look, no study, model input, shadow, chart or agent session may use an insider purchase accepted after the close of 2026-06-23, nor sort returns of these days by such purchases. If it happens, it is written here with its date, and the days concerned are left out; if that is most of the period, the entry is closed as unusable.
- No early stop and no extension, in either direction. A changed rule is a new entry with later days.
- Data problems are settled with counts only, before the first return is computed, and written here with a date.

**Coverage,** checked with counts only, before the test is registered: at least 95% of the events have a valid quote at each of the two times, and for every month at least 99% of the original Form 4 filings in the SEC's own daily index are in our data. If not, the gap may be repaired and the counts repeated until 2029-12-31, with the same sample. After that the entry is closed as unusable: no points, no result.

## The main test

It can be registered only in January 2029: the registry refuses samples that end after the research cutoff. The commit of this entry fixes it until then. The key below is not `main_test`, so that nobody can register it early.

```yaml
planned_main_test:
  name: insider_forward_2029
  rule: >-
    buy at 09:31 at the ask, sell five minutes before the close at the bid; insider purchases of 25,000 dollars and more known
    15 minutes before the open, large, mid and small band, volume 50 million dollars a day or more; five equal parts
  test: daily gain over cash after 1x costs, 2026-06-24 to 2028-06-30, one-sided
  benchmark: cash
  risk_premium: >-
    none from bonds or sold options; stock market exposure during the day only, which the test removes; possibly the ordinary
    rebound of stocks that have just fallen, and a premium for smaller companies
  points: 10
  capped_gain: false
  start: 2026-06-24
  end: 2028-06-30
  bars: [cost_stress]
  data_seen: >-
    the idea comes from insider-purchases (2016 to 2026-06-18); insider-real-costs and January's main test used other events of
    the same years; as far as our records show, no event of this period was sorted by insider purchases
```

If the main test's rules change before 2029, today's conditions and the new ones must both hold; the t bar is the higher of the two (today about 2.83 for 10 points, error factor included).

**What the results mean**
- **Pass** (registry's verdict): the effect outlived its discovery and pays at quoted prices. It opens the door to paper trading, not to money. A promotion needs an engine config, so if the check and January go well, build that config first and name it here **before** the look.
- **Undecided or lead:** no forward confirmation. No third sample is planned. A mean above zero is no reason to continue.
- **Mean net gain an event (as defined in step 2) of zero or less:** the idea is closed for good, also if January passed.

**Information, three rows, each logged as a trial, none can change the verdict:** the gain before costs less SPY; purchases of $100,000 or more in the mid and small bands (the original find); the days after this entry's commit only.

**Trials logged:** none now, four at the look. Points: 10 of 2029's budget.

## What it can and can't show

Noise of one event is 248 bps (`insider-real-costs`, an estimate). About 557 events a year: 5,635 in the 10.1 years to 2026-06-18, all three groups together. The account takes at most five a day, so it catches somewhat fewer.

| After | Events | Error of the mean | Passes half the time if the true net gain is |
|---|---|---|---|
| 1 year | 557 | 10.5 bps | 30 bps |
| **2 years (this test)** | **1,125** | **7.4 bps** | **21 bps** |
| 3 years | 1,670 | 6.1 bps | 17 bps |

- *Chance to pass if the true net gain is* 5 bps: 1 to 2%. 10 bps: 7%. 17 bps: 30%.
- Before costs it is much clearer: 27.3 bps would show as t 3.7, half of it as t 1.8. So the look will say whether the rise still exists, and only a large one can be proven to pay.
- The table assumes independent events. Many insiders buy in the same falling weeks, so the real errors are larger.

**Expected.** Closed unread at step 1. If it is read: a rise before costs that is smaller than 27 bps, and "undecided" after them.

## Work

- *Now:* this entry, committed. No job, no recording: the SEC keeps its acceptance times, and Alpaca's history serves the quotes of past days.
- *January 2029, only if it is read:* Form 4 purchases accepted by the SEC from the close of 2026-06-23 on, from the dataset used before if it is still maintained, otherwise from the SEC; about 2,250 quote windows (some 45 minutes at 50 calls a minute); a script with made-up-data checks, reviewed and committed before the look.
- *Risk:* the free quote history may end or change. Then the period can't be rebuilt. If the check says go, fetch the quotes twice a year, counts only.
- *Agent's data:* its nightly snapshot copies `data/insiders/purchases.parquet` up to a cutoff that moves forward. Purchases accepted from the close of 2026-06-23 on therefore go into a separate file that the snapshot doesn't copy, or the research agent could explore them before the look.
