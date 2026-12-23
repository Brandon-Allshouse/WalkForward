# 2026-12-23: insider purchases on days nobody has looked at, one look in January 2029

**Waiting until 2029, not run.** Written and committed on 2026-12-23, before `insider-real-costs` ran, so that its result can't have shaped these rules. No return, price or event of the period below was looked at to write it.

**Question.** Does buying after an insider purchase and selling before the close pay after real quotes, on days that came after the idea was found?

**Why it is needed even if January's main test passes.** January tests 1,692 events of a special kind (small purchases, large companies) from the same years, 2016 to 2026-06-18, in which the idea was found. The whole rule, all purchases of $25,000 or more, can't be proven on those years, because its larger part (3,943 events) has been seen in some form. Only later days can do that.

## It touches none of the three older groups

| Group | Events | Period | Here |
|---|---|---|---|
| Seen, `insider-real-costs` | 3,100 | to 2026-06-18 | not used |
| Kept for January's main test | 1,692 | to 2026-06-18 | not used |
| Closed, secondary figure in January | 843 | to 2026-06-18 | not used |
| **This record** | expected about 1,100 | **2026-06-23 to 2028-06-30** | all |

- The hold until 2027-01-01 stays as it is. This entry gives no reason to run anything earlier.
- January's rule, sample, price and verdict don't depend on this record, and nothing from it may be read before January's test is recorded.
- *Not strictly forward:* the days from 2026-06-23 to the commit already existed when this was written. As far as the journal shows, nobody sorted them by insider purchases. They count, and are also shown separately.

## Whether it is read at all (decided now)

1. `insider-real-costs` says **stop**: this entry is closed unread. No data is fetched for it.
2. It says go, but January's main test has a mean net gain an event of **zero or less**: closed unread.
3. Otherwise it runs once, whatever January's verdict was.

Expected: stop at step 1, about nine times in ten (that study's own estimate).

## Rules

**Event.** As in `insider-same-day`: original Form 4, officer or director, open-market purchase (code P) at 0.6 to 1.67 times the last close, at most 5 calendar days after the trade, joint reports counted once, summed by company and session. Accepted by the SEC from the previous close to 15 minutes before the open.
- *Stocks:* member of `us_broad` large, mid or small that day, last close $10 or more, average volume $50 million or more a day over the 60 sessions before, no corporate action in the last two sessions. Reserved companies are included: this is a main test.
- *Size:* **$25,000 or more in every band.** One rule, no split by size.

**Trade, costs, bad data, account:** those of `insider-real-costs` as committed in b9b195e, unchanged. Bought at the ask of the first valid quote from 09:31:00, sold at the bid of the first valid quote from five minutes before the close. $1,000 each morning in five parts of $200; with more than five events the largest purchases. Fees and the two assumed losses as there. 2x doubles all charges.
The calculation is imported from that commit. Only the loading of filings may be new code.

**One look: 2029-01-02 or the first weekday after it on which it can run.** The research cutoff has then passed 2028-06-30. If it is late, the sample still ends on 2028-06-30.
- Until then only counts may be shown: events, sessions, missing quotes. No return, no price change, no running total, on no dashboard and in no digest.
- No early stop and no extension, in either direction. A changed rule is a new entry with later days.
- Data problems are settled with counts only, before the first return is computed, and written here with a date.

**Coverage.** At least 95% of the events need a valid quote at both times, and the filings must be complete for every month. Otherwise the result is "unusable", not a failure.

## The main test

It can be registered only in January 2029: the registry refuses samples that end after the research cutoff. The commit of this entry fixes it until then. The key below is not `main_test`, so that nobody can register it early.

```yaml
planned_main_test:
  name: insider_forward_2029
  rule: >-
    buy at 09:31 at the ask, sell five minutes before the close at the bid; insider purchases of 25,000 dollars and more known
    15 minutes before the open, large, mid and small band, volume 50 million dollars a day or more; five equal parts
  test: daily gain over cash after 1x costs, 2026-06-23 to 2028-06-30, one-sided
  benchmark: cash
  risk_premium: >-
    none from bonds or sold options; stock market exposure during the day only, which the test removes; possibly the ordinary
    rebound of stocks that have just fallen, and a premium for smaller companies
  points: 10
  capped_gain: false
  start: 2026-06-23
  end: 2028-06-30
  bars: [cost_stress]
  data_seen: >-
    the idea comes from insider-purchases (2016 to 2026-06-18); insider-real-costs and January's main test used other events of
    the same years; no event of this period was looked at
```

If the rules of the main test change before 2029, the stricter of the two bars counts: today's (t of about 2.83 for 10 points, error factor included) or the new one.

**What the results mean**
- **Pass** (registry's verdict): the effect outlived its discovery and pays at quoted prices. It opens the door to paper trading, not to money. A promotion needs an engine config, so if the check and January go well, build that config first and name it here **before** the look.
- **Undecided or lead:** no forward confirmation. No third sample is planned. A mean above zero is no reason to continue.
- **Mean net gain of zero or less:** the idea is closed for good, also if January passed.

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
- *January 2029, only if it is read:* Form 4 purchases after 2026-06-22, from the dataset used before if it is still maintained, otherwise from the SEC; about 2,250 quote windows (some 45 minutes at 50 calls a minute); a script with made-up-data checks, reviewed and committed before the look.
- *Risk:* the free quote history may end or change. Then the period can't be rebuilt. If the check says go, fetch the quotes twice a year, counts only.
- *Agent's data:* its nightly snapshot copies `data/insiders/purchases.parquet` up to a cutoff that moves forward. Purchases after 2026-06-22 therefore go into a separate file that the snapshot doesn't copy, or the research agent could explore them before the look.
