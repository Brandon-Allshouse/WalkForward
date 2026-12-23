# 2026-12-22: the hedged skew, held until it expires

**Question.** O3 (`2026-12-22-options-second-batch.md`) sold the 0.25-delta put, bought the 0.25-delta call and hedged with shares for five sessions. It earned $6.93 a trade before costs (t 3.74) and paid $11.97.
The premium should come by the day, the spread is paid by the trade. Does a longer hold keep the first and spread out the second?

## First: can the costs be covered at all?

From spreads, share trades and an assumed borrowing fee only; no profit was computed. SPY, dollars a contract, averages; 1x.

| | Option spreads and fees | Share trades | Borrowing, 0.3% a year | A trade | A session | 2x, a session |
|---|---|---|---|---|---|---|
| O3, 5 sessions, all years | 8.93 | 3.05 | not charged | 11.97 | 2.39 | 4.79 |
| 45-day contract, 15 sessions | 10.07 | 3.81 | about 2.4 | 16.3 | 1.09 | 2.2 |
| **O3's contract to its expiry, about 20 sessions** | 4.40 | 4.87 | 3.29 | 12.56 | **0.62** | **1.25** |
| the same, 2012 | 3.02 | 2.46 | 1.63 | 7.11 | 0.34 | 0.68 |
| the same, 2025 | 8.02 | 10.61 | 7.23 | 25.86 | 1.28 | 2.56 |

O3's gross is $1.39 a session at an average share price of $277, or 0.50 bps of the share's value. **If** that held for a contract's whole life and in every year (it is only known as an average):

| A session | Premium | Cost 1x | Cost 2x |
|---|---|---|---|
| All years | 1.39 | 0.62 | 1.25 |
| 2012 ($138) | 0.69 | 0.34 | 0.68 |
| 2025 ($612) | 3.06 | 1.28 | 2.56 |

So it can be covered at 1x, and at 2x with almost nothing to spare. The 45-day version can't be covered at 2x (2.2 against 1.39), so it is not tested. Only expiry saves the second spread.
The daily rebalancing costs little (under 3 shares a day), so a rule that hedges less often would save about 5 cents a session: no second rule.

## Pre-registration (written 2026-12-22 17:27 ET, before any return of this rule was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 96 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**S1, one rule, no sweep.** O3's contracts and signal unchanged: every session, sell the 0.25-delta put and buy the 0.25-delta call of the expiry closest to 30 days (21-45), decided at session t's close, filled at t+1's. **Held until they expire**, 12 to 31 sessions, 20 in the median.

**Why to expiry.** It is as long as one contract allows, it keeps O3's own contract (a longer one would be another premium), and it saves a spread.
Against it: in the last week the hedge fits badly, and today's test T1 found no premium in the last session. Those days cost little to hold but add noise.

**Details**
- *Costs:* sell at the bid, buy at the ask, $0.07 a contract a leg, 1 bp a side on shares, 0.3% a year on short shares (assumed; O3 didn't charge it). 2x doubles all four.
- *Hedge:* minus the delta seen at the close before, traded at the close, every session. Short shares pay dividends and earn the T-bill rate, as in O3.
- *Settlement:* intrinsic value at the fund's close (the last session before a Saturday expiry), $0.07 a leg in the money. 100 shares from exercise are netted with the hedge.
- *Dividends:* the bought call is exercised the evening before an ex-dividend day if it is in the money with less time value than the dividend. Early assignment of the put is ignored: it happens deep in the money, where the holder gives up time value.
- *Quotes:* both legs need a bid and an ask at the fill. Later a missing quote keeps the last one (0.1% to 0.3% of them).
- *Returns:* excess returns on the value of the shares, each position on 1/32 of the capital, as up to 31 sessions overlap. SPY is the test, QQQ and IWM the replication: 3 counted trials.

**Ways to pass**
- **Adds to SPY:** intercept at 1x with Newey-West **t >= 3.10** (5% two-sided over 26 option rules: 25 so far and this one), positive at 2x, in each of 2008-2013, 2014-2019 and 2020-2025, and on QQQ and IWM against their own shares.
- *Replaces SPY:* Sharpe above SPY's with a paired t >= 2, and still above it at 2x.
- **Lead after costs:** as "adds", but t is only >= 2.

**The lead comes from the same data.** The first five sessions of every trade *are* O3's trades. Whatever comes out, only new data can confirm it: a pass or a lead earns forward collection of quotes and a paper trial, not money.

**Is the gross result real? Reported, not judged:**

| Doubt | Diagnostic |
|---|---|
| Option quotes and the share's close are minutes apart | intercept with SPY's previous and next session; the hedge priced from the options' own forward, same quotes at the same moment |
| Dividends, interest or the forward in the hedge | the same forward hedge contains none of them |
| The delta is a day old | hedge with the same close's delta (can't be traded exactly) |
| Interest on short sales is not paid to small accounts | result without it |
| It is paid for bearing volatility or a crash | intercept with SPY squared and the change of implied volatility added; loading on that change |
| It hides a tail | worst calendar month, average of the worst 5% of 21 sessions, results without 2008 and 2020 |
| The premium isn't earned evenly | gross a session in sessions 1-5, 6-10, 11-15 and later. **Not to be used to pick a holding time from these data** |

If the t with the forward hedge is below 2, the lead is called an artefact, whatever the main result.

## What to expect

**Known when written:** O3's results, all of them, also by period (after costs t -3.1, -3.2, +0.3), and that none of the 25 option rules so far passed.

**Even if the premium is constant, this should not pass.** Costs would take 45% of it, so O3's gross t of 3.74 becomes about 2.1, before the extra noise of the last week. An 80% chance of 3.10 would need a premium nearly twice O3's.
2x leaves 10%, so a slightly smaller premium late in the contract fails it.

**Chance: 3% to pass, 10% to be a lead.** The likeliest result is a positive gross, near zero after costs, negative at 2x.

**Interest is the weak spot.** At 4% interest, 50 shares short in SPY earn about $5 a session today, more than the whole premium ($3). The option prices contain that interest, so it is right to count it, but an account that isn't paid it loses.
The way out is to **own 100 shares and hold fewer** instead of selling short: then nothing is borrowed. That is a position next to SPY, for which "adds to SPY" is the right test.

**Capital.** With owned shares: about $68,000 for one SPY contract, about $25,000 for one in IWM, whose average cost is $0.43 a session (0.31 bps of the share against SPY's 0.23). Nothing smaller works: IWM is the cheapest of the three. The rule as tested has some 20 positions open: 20 times that.
One position at a time has the same average and more luck.
**A crash:** the put isn't covered below its strike. If SPY falls 10% in one night, one contract loses very roughly $700 after the hedge, at 20% $4,000 (own arithmetic, at expiry values). So the loss isn't limited, unlike most earlier rules.

## How to run

From the main checkout:

    python <script> check
    python <script> build SPY      (then QQQ, then IWM; again until "complete")
    python <script> costs          (the cost tables; no profit)
    python <script> study          (or: study [run id], to complete an interrupted run)

A trial of the counting, which wrote nothing to `data/`, took 10 to 14 seconds a fund.
`check` runs on made-up quotes: hedge, settlement, netting, interest, dividends, borrowing and early exercise by hand; contracts against a slow search; a Saturday expiry; a day without quotes; no lookahead, hedge included; a year at a time against all at once; the commands with a replaced registry.
25 planted bugs were all caught, two of them only after the check was made stricter.

**Known weaknesses.** One quote a day at about 16:00. Deltas ignore interest (at most 1%). The borrowing fee is assumed and constant. Overlaps of up to 31 sessions; the t uses 10 lags, but daily profits, not whole trades, are what is tested.
The forward diagnostic uses the last forward on days without quotes.

## Results (2026-12-22, 17:28 ET): falsified; the premium is gone after the first week

SPY, 4,330 trades, 2008-2025, dollars a contract.

| | Before costs | Costs | After | t after, 1x / 2x | 2008-13 / 14-19 / 20-25 | QQQ, IWM | Sharpe, SPY |
|---|---|---|---|---|---|---|---|
| S1 | -$0.66 | $12.47 | -$13.12 | -1.33 / -2.55 | -1.1 / -1.4 / -0.1 | -0.2, 0.1 | -0.26, 0.56 |

| Sessions held | 1-5 | 6-10 | 11-15 | 16 and later |
|---|---|---|---|---|
| Before costs, dollars a session | **+1.36** | +0.15 | -0.54 | -1.07 |

- **The assumption was wrong.** The first five sessions repeat O3 ($1.39 a session); later ones earn nothing or lose. So the premium can't be stretched over the cost of one trade.
- *Before costs* the t is -0.11; -0.23 with the hedge at the options' own forward, -0.75 with the same close's hedge. As registered (below 2 with the forward hedge), S1's gross result is no premium at all.
  This says nothing directly about O3's first five sessions, whose own t with that hedge was not computed.
- With volatility and the market's tail taken out the gross t is 1.93, and the position loses when volatility rises (t -2.7): what it earns is partly pay for that risk.
- The worst trade lost $3,016, about $9,400 at today's price: 14% of the shares' value.

**Decision.** This idea is finished: no holding time will be picked from the table above. O3 stays what it was, a premium of about $7 for five sessions against costs of $12.

*After the run:* one `concat` got an explicit `sort=True`, which was its default (a warning of pandas); no result changes.

Run: 20261222-222836-ef646f89. 3 trials.
