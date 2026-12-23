# 2026-12-22: the difference between expiries (calendars and diagonals)

**Question.** Options on the same fund with different expiries imply different volatilities. Does a trade between two expiries earn more than its spreads, or something SPY doesn't explain?

**Recommendation: don't run it.** By the counts below, none of the three rules can plausibly pay its costs, and only an edge 2 to 12 times the plausible one could reach the bar. The study is written and checked, so it can be run if cheaper fills turn up.

## Not the first calendar

P5 (`2026-12-22-options-strategies.md`) sold the 30-day at-the-money straddle and bought the 90-day one at the same strike whenever the curve sloped up. It earned $0.94 a trade before costs (t -0.15 against SPY) and paid $37.28 for eight crossings of the spread.
New here: the opposite trade when the curve slopes *down*, a front of two weeks, a diagonal, one option type instead of two (half the crossings), and a hedge.

## Hypothesis

A long option is worth about the average volatility expected until it ends. If one expiry is dearer than that, the gap between two expiries should close in the holder's favour.

- **After a shock (curve down)** two effects point the same way: the back is said to react too much to a passing shock (Stein 1989), and the front to carry too *small* a premium just after risk rises (Cheng, "The VIX premium"). So buy the front, sell the back. Who pays: investors who buy months of protection after a fall.
- **In calm markets (curve up)** sellers of short options are paid for sudden moves, and a steep curve is said to go with a larger premium in the front (Johnson 2017). The premium should be largest per dollar of spread in the shortest front.

These sources are cited from memory; none was looked up for this study. Later work disputes Stein's result.

## Pre-registration (written 2026-12-22, before any return of these rules was computed)

**Data, costs and conventions** as in the earlier batches: end-of-day quotes of SPY, IWM (2008-2025) and QQQ (from 2011-03), own volatilities and deltas. Decide on session t's closing quotes, **fill at t+1's**, close five sessions later.
Sell at the bid, buy at the ask, $0.07 a contract a leg, 1 bp a side on shares; 2x doubles all of them. Nothing after the research cutoff is read (the quotes end in 2025-12).

| | Position (puts, one contract each) | When | Hedge |
|---|---|---|---|
| D1 reverse calendar | buy the 30-day (21-45), sell the 90-day (60-130), same strike, nearest the price | curve down: 30-day volatility above 90-day | shares, daily |
| D2 fortnight calendar | sell the 14-day (13-24), buy the 30-day (25-45), same strike, nearest the price | curve up: 14-day volatility below 30-day; from 2013 | shares, daily |
| D3 fear diagonal (**aggressive experiment**) | sell the 60-day (46-75) 0.25-delta put, buy the 30-day (21-45) 0.10-delta put | as D1 | none |

One version each, no sweep. D3 is D1's idea plus a bet on a rebound: it is long the market, and its bought put protects only against a crash.

**Details**
- A position is opened every session its condition holds, so up to five overlap, each on a fifth of the capital. The condition is checked at the decision only. Volatility is that of the at-the-money straddle, as before.
- The strike of D1 and D2 needs a bid in both expiries at the decision. Every leg needs a bid and an ask at the fill, or there is no trade. Later a missing quote keeps the last one, and the exit pays its spread.
- The hedge follows the delta seen the session *before*. No position reaches its expiry; the script stops if one would.
- Returns are excess returns on 100 shares' value; sessions without a position count as zero. SPY is the test, QQQ and IWM (own curves) the replication: 9 counted trials.

**Ways to pass, each rule alone**
- **Adds to SPY:** intercept against SPY's excess return at 1x with Newey-West **t >= 3.13** (5% two-sided over 29 option rules: 26 so far and these three), positive at 2x, in each of 2008-2013, 2014-2019 and 2020-2025 (D2: 2013-2019 and 2020-2025), and on QQQ and IWM against their own shares.
- *Replaces SPY:* Sharpe above SPY's with a paired t >= 2, and still above it at 2x.
- **Lead after costs:** as "adds", but t is only >= 2. It earns forward quotes, nothing more.
- Anything else is falsified. If the gross t is under 2 as well, trades between expiries of index funds are closed at end-of-day fills. The verdict is read from the separate checks.

**Reported, not judged:** gross results, the same-close hedge, SPY's previous and next session, the worst trade and the worst twentieth at today's price.

## Counts and costs (`count`; no profit was computed)

| Trades opened | 2008 | 09 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21 | 22 | 23 | 24 | 25 | All | QQQ | IWM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D1 SPY | 87 | 48 | 30 | 69 | 11 | 15 | 18 | 44 | 38 | 8 | 64 | 32 | 71 | 10 | 116 | 31 | 51 | 58 | 801 | 829 | 1,333 |
| D2 SPY | | | | | | 180 | 160 | 129 | 155 | 202 | 116 | 178 | 168 | 222 | 128 | 174 | 183 | 156 | 2,151 | 1,966 | 1,741 |
| D3 SPY | 67 | 47 | 27 | 69 | 11 | 14 | 18 | 42 | 38 | 8 | 64 | 31 | 69 | 10 | 111 | 31 | 51 | 58 | 766 | 825 | 1,275 |

Both expiries are quoted on 97% to 100% of the sessions. Of the trades wanted, at most two a rule and fund had no fill; at most 0.2% of the exits have no quote.

Cost of a trade, in and out, dollars a contract at 1x:

| | SPY median | SPY mean | SPY median since 2020 | QQQ median / mean | IWM median / mean |
|---|---|---|---|---|---|
| D1 | 20.40 | 40.22 | 20.32 | 18.26 / 35.24 | 17.32 / 22.74 |
| D2 | 8.81 | 17.20 | 9.36 | 9.98 / 22.29 | 11.46 / 15.46 |
| D3 | 8.28 | 13.41 | 6.78 | 8.78 / 14.20 | 7.78 / 11.02 |

The mean is what a rule pays. It is about twice the median because some closes have very wide quotes, above all on the stormy days that D1 needs.

**Dropped before this**, by cost or because it was known:

| Design | Why not |
|---|---|
| 30/90 calendar with the curve up | it is P5: nothing before costs |
| 14/30 calendar over a weekend only | about $10 in SPY for one session; W3's weekend premium was $3.06 |
| 30/60 calendar | D1's idea with another back, hardly cheaper |
| Call diagonal (buy 30-day, sell 14-day) | mostly market exposure, as O4; selling short calls lost before costs (X3) |
| Calendar around Fed statements | about 80 events; O2 lost there |

## Power

**Noise** comes from published results only. A cost that moves t from -0.15 to -12.95 tells the standard error (P5: $2.91 a trade, so $71 a straddle calendar, $36 for one type).
On days with the curve down the same put spread was twice as noisy (O1 against P2), so D1 gets $71. D2 gets $46 (a shorter front, by a rough formula for gamma), D3 O1's $114. Five overlapping trades count as one.

**Plausible edge.** For D1 and D2: the front is mispriced against the back by one full volatility point over its whole life, and five sessions earn their share of it. That is generous. P5's own result is 0.06 points, at most 0.45 (two standard errors).
For D3: $4 a trade, the average premium of the plain put spread (P1), which was gone after 2013.

| SPY, dollars a trade | D1 | D2 | D3 |
|---|---|---|---|
| Plausible before costs | 7.65 | 13.66 | 4.00 |
| Mean cost, 1x | 40.22 | 17.20 | 13.41 |
| **Plausible after costs, 1x / 2x** | **-32.57 / -72.79** | **-3.54 / -20.74** | **-9.41 / -22.81** |
| Smallest edge *after* costs found with 80% chance | 22.34 | 8.81 | 36.68 |
| So needed *before* costs | 62.56 | 26.01 | 50.09 |
| Needed for a lead (t 2), after costs | 15.99 | 6.30 | 26.25 |
| Chance to reach the bar if the plausible edge is true | under 0.1% | under 0.1% | under 0.1% |
| The same if trading were free | 4% | over 99% | under 1% |

- **D1 and D3 can't answer the question at all:** even with free trading the plausible edge would be lost in the noise. Curve-down days are few and come in clusters, so the true power is lower still.
- **D2 could see the generous edge, but not earn it.** At P5's size it would gain $0.85 a trade, at most $6.10, against a median cost of $8.81. Trading only on days with narrow quotes would bring the mean cost near the median, which is still too much.
- QQQ and IWM move with SPY, so pooling the funds would add little.

## What to expect

**Known when written:** P5; O1 (the put spread on curve-down days: t -0.36 before costs, so D3's edge is probably zero or less); W1 and W2, where dear options earned nothing before costs; that all 26 option rules failed.

**If run anyway, all three fail.** Chance to pass: under 1% each; to be a lead: D1 1%, D2 2%, D3 1%. D3 may show a profit after costs, as O1 did, that is only market exposure.

**What would change the recommendation:** measured fills of whole calendars as one order, clearly inside the quoted spreads, at about a third of D2's median cost or less (D2 must also survive 2x). Quotes a day can't show that; a paper account could, without using a trial.

**Account.** D1 and D3 sell the option that lives longer, so the bought one doesn't cover it: a broker asks for the margin of a naked put, up to the strike in cash (about $68,000 for SPY, $25,000 for IWM).
D2's bought option covers the sold one; it risks roughly what it costs, but its hedge needs shares. None fits $1,000.

## How to run

From the main checkout:

    python <script> check
    python <script> count          (about a minute; writes nothing)
    python <script> study          (or: study D2 [run id], to complete an interrupted run)

`check` runs on made-up quotes: profit, both cost levels, interest and hedge by hand; expiries, strikes, sides and conditions against a slow search; the fill a session later; a missing bid or quote; the power formulas;
no lookahead (all later quotes and prices changed on four dates: no choice, mark or daily profit before them moves); a year at a time against all at once; the cutoff; `count` and `study` with a replaced registry, where `count` may neither compute a profit nor write a file.
23 planted bugs were all caught, seven of them only after the check was made stricter.

**Known weaknesses**
- One quote a day, and the two expiries' quotes may not be from the same moment. The hedge is a day old. The vendor of the data is unknown.
- The wide quotes behind the mean cost may partly be bad data; no quote was checked by hand here.
- The noise is borrowed from other rules and scaled, not measured; D2's rests on a formula. The plausible edges are judgement.
- The 14-day window jumps between 13 and 24 days, and scheduled events inside only one expiry move the curve for good reasons.
- Early assignment and the borrowing fee are ignored. D1 and D3 share their days, so they are not independent.

## Results: not run

## Decision (2026-12-22, evening): shelved, not run

The counts and costs above rule it out before any return was looked at: none of the three rules can plausibly pay its costs, and D1 and D3 could not even show their plausible edge if trading were free. Running it would add nine trials and
answer nothing. It is not a finished study and no trial was logged. What would reopen it: evidence that whole calendars really trade at about a third of D2's median quoted cost. Alpaca's paper fills are simulated and can't show that; it takes real orders or recorded spread trades.
