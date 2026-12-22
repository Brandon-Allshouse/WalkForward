# 2026-12-22: five more options rules on the same 18 years

**Question.** Seven index option rules failed (`2026-12-22-options-strategies.md`). Do five rules built on other ideas (selling only in fear, an event, skew, a trend, insurance) do better?

## Pre-registration (written 2026-12-22 14:51:53 ET, before any return of these rules was computed)

**Data, costs and conventions** are those of the first study: end-of-day quotes of SPY, QQQ and IWM (53 million rows, vendor unknown), own volatilities and deltas (Black-76 from the middle price). Decide on
session t's closing quotes, fill at t+1's, sell at the bid, buy at the ask, $0.07 a contract a leg; 2x doubles the distance from the middle and the fees. *Near* is the expiry closest to 30 days
(21-45), *far* closest to 90 (60-130). Returns are excess returns on the value of the shares (100 x price x the number of overlapping positions).

**The rules, one version each, no sweep:**

| | Position | When | Held |
|---|---|---|---|
| O1 stormy put spread | sell the 0.25-delta put, buy the 0.10-delta put, near (P1 of the first study) | curve down: near at-the-money volatility above far | 5 sessions |
| O2 event straddle | buy the at-the-money call and put, near | bought at the close two sessions before a scheduled FOMC statement, sold at the last close before it | 1 |
| O3 hedged skew | sell the 0.25-delta put, buy the 0.25-delta call, near; shares against the delta | always | 5 |
| O4 trend call spread (**aggressive experiment**) | buy the 0.50-delta call, sell the 0.25-delta call, near | close above its 200-session average | 5 |
| O5 crash insurance | own the shares, plus one 0.10-delta put, far, per 100 shares | put only if the curve is up at the purchase | 21 |

SPY is the test; the same rules on QQQ and IWM (own prices, own average, own curve) are the replication. 15 counted trials.

**Details fixed now:**
- A position is opened every session its condition holds, so positions overlap (O5: 21, each a 21st of the size). This removes the luck of the starting day. Conditions are checked at the decision only.
- A position needs a quote on every leg at the fill. Later a missing quote keeps the last one; an exit without a quote pays the last known spread. Both are counted by `build`.
- No position can reach its expiry; the script stops if one would.
- *O2:* contracts are chosen three sessions before the statement, as decisions are made a session before the fill. If any of the three sessions has no quotes, there is no trade.
  The statement dates (`configs/calendar/fomc_statements.yaml`) start in 2016, so O2 is judged on 2016-2025 only: about 80 trades, little power.
- *O3:* the shares traded at a session's close follow the delta seen at the close *before*, because the same close can't be both seen and traded. 1 bp a side on shares (2 at 2x). Short shares pay dividends and
  earn the T-bill rate; no borrowing fee. Diagnostic only: hedging with the same close's delta.
- *O4* starts when the average exists (price file from 2007-09, so mid-2008). Also reported per dollar of premium at risk (price paid with spread and fees), with the worst trade, the longest
  losing run, and the chance that one contract at a time loses half of $1,000, $5,000 or $10,000 at some point in 50 trades. Trades are scaled to the last share price and resampled in blocks of 10.
- Each sample starts when the rule could first trade, and idle sessions count as zero.

**Ways to pass, O1 to O4** (as in the first study, judged separately):
- *Replaces SPY:* Sharpe at 1x above SPY's with a paired t >= 2, and positive at 2x.
- *Adds to SPY:* intercept against SPY's excess return at 1x with Newey-West t >= 2.58 (5% shared over five rules), positive at 2x, positive in each of 2008-2013, 2014-2019 and 2020-2025
  (O2: 2016-2019 and 2020-2025), and positive on QQQ and IWM against their own shares.

With the seven earlier rules on the same data the fair bar is t 2.87 (twelve rules); a pass between 2.58 and 2.87 will be called weak.

**Way to pass, O5.** The question is less risk, not more return. The comparison is a constant smaller SPY position with the *same average return* (its weight is fitted on the whole sample, separately at 1x and 2x and for each fund). Risk is the deepest fall
and the *bad month*: the average of the worst 5% of 21-session returns. All must hold:
1. both at least 10% smaller than the plain position's at 1x;
2. bad month no better in at most 0.5% of 2,000 resampled histories (blocks of 63 sessions, weight held fixed; 0.5% one-sided is the same bar as t 2.58);
3. both smaller at 2x;
4. bad month smaller in each of the three periods, with the whole-sample weight;
5. both smaller on QQQ and IWM.

The comparison with a position of the same beta is reported, not judged: it leaves out what the insurance costs.

A pass means a paper trial, not real money.

**Known when written, so this is not blind:**
- The same 18 years have been used for seven rules. P1's gross premium was there in 2008-2013 (t 3.63) and **gone after 2014** (t -0.01 and 0.37).
- **O1's average is already implied by the first study.** O1 is P1 on the days P2 did not trade (apart from days without a far expiry). P1's 4,330 and P2's 3,537 trades leave about 793 with an average of
  +$27.6 gross, $13.2 cost, **+$14.4 net**. That is no surprise profit if it appears. Its intercept is P1's minus P2's; with t of -3.07 and -0.72 at 1x it is very likely negative. Not known: its Sharpe and its periods.
- P4 (cheap straddles) lost, and SPY's own drift before statements did not beat SPY on our data (journal 2026-12-21-calendar-effects).
- Cboe's index that owns the S&P 500 and always buys puts (PPUT) had a Sharpe of 0.43 against SPY's 0.51 since 1993. Published work finds that owning less stock beats buying puts.
- SPY's path is known: long rises above the average (good for O4), and falls in 2008, 2020 and 2022.

**Expected: all five fail.** O1 earns money but fails "adds", with few trades outside 2008-2011, 2020 and 2022. O2 loses: the rise in volatility before a statement is known, so it is in the price, and two spreads are paid for one session.
O3 is the least certain; its gross premium may be real but should be smaller than two spreads. O4 is mostly SPY with a cost, and can lose the whole premium. O5 lowers the fall in 2020 but costs more than it saves:
puts are bought when the curve is up, and a fast crash is where that helps most.

## How to run

From the main checkout, in this order; `build` prints counts only:

    python <script> check
    python <script> build SPY      (then QQQ, then IWM)
    python <script> study          (or: study O3 [run id], to complete an interrupted run)

`check` runs on made-up chains with known answers. `build` also compares O1's quotes with P1's in the first study; they must be 100% equal, or the study waits.

**Known weaknesses.** Quotes once a day, perhaps minutes away from the share's close: this matters most for O3's hedge. O3's day-old delta adds noise. Deltas ignore interest (at most 1-2%).
Full spreads on every leg are conservative. Early assignment and margin are ignored (O3 sells puts). O5's average over 21 starting days is smoother than one real account. O5's bar 2 ignores the uncertainty of the weight.
O4's chances assume that the past's trades repeat, and count a trade as always affordable.

## Results (2026-12-22, 17:20 ET): all five falsified; the hedged skew is the strongest option lead before costs

O1's quotes equal P1's in all three funds (100%). SPY, dollars a trade and contract, 1x unless stated. "t" is the intercept against SPY; the bar is 2.58.

| | Trades | Before costs | Costs | After | t before / after | Sharpe, SPY | t after by period | t after, QQQ, IWM |
|---|---|---|---|---|---|---|---|---|
| O1 stormy put spread | 785 | +$27.47 | $13.23 | +$14.24 | -0.36 / -1.81 | 0.11, 0.56 | -2.2 / 0.8 / -0.9 | -1.8, -0.8 |
| O2 event straddle | 78 | +$0.91 | $18.50 | -$17.60 | -0.24 / -3.20 | -1.01, 0.73 | -2.7 / -2.2 | -2.9, -2.6 |
| **O3 hedged skew** | 4,347 | **+$6.93** | $11.97 | -$5.05 | **3.74** / -3.05 | -0.58, 0.56 | -3.1 / -3.2 / **+0.3** | -3.1, -3.3 |
| O4 trend call spread (aggressive) | 3,291 | +$11.75 | $10.47 | +$1.28 | 1.28 / -1.99 | -0.05, 0.61 | -1.3 / -3.5 / -0.3 | -4.4, -4.8 |
| O5 crash insurance (against less SPY) | 3,682 puts | -$40.48 | $3.94 | -$44.41 | -1.14 / -1.70 | 0.52, 0.56 | -2.1 / -1.1 / 0.2 | -1.4, -0.7 |

- **O3 earns something before costs that SPY doesn't explain** (t 3.74; 3.08 with the neighbouring days, 3.04 with the same close's hedge; gross Sharpe 0.56, beta -0.01). The costs, $12 a trade for five sessions, are nearly twice the gain. Since 2020 it breaks even (t 0.31).
  Falsified as registered, **a lead before costs**: the premium is paid by day, the spread by trade, so a longer hold is the obvious next question (a new registration).
- **O1:** as predicted from the first study, +$14.24 a trade, and it is market exposure.
- **O2:** the rise in volatility before a statement is in the price; the spread is lost.
- **O4:** a little before costs, nothing after. One contract at a time loses half of $1,000 within 50 trades in 74% of the draws ($5,000: 18%, $10,000: 2%). Its worst trade lost 2.5 times the premium paid; that can only come from wide quotes at a forced exit and was not looked into.
- **O5 fails its own test:** holding 84% in SPY gives the same return with a smaller deepest fall (-46% against -51%) and a better bad month (-10.1% against -10.6%). Less stock beats buying puts, as published.

Runs: 20261222-221932-0592f4c7, 221933-70d9518c, 221936-d7550f83, 221938-863d5793, 221942-d0ffcf3f. 15 trials.

## Correction after an independent audit (2026-12-22, evening): the hedged skew is a weaker lead

The +$6.93 a trade before costs (t 3.74) counts interest on the money from selling the shares short. Option prices contain that interest, so counting it is right for a professional account. A small account usually isn't paid it.
Without it: **+$1.20 a trade, t 1.93** (since 2020: t 0.76) against $11.97 of costs. The verdict (falsified) doesn't change, but for an account like ours there is hardly a lead even before costs.
The auditor's own program gave $7.02 (t 4.05) with and $1.29 (t 2.17) without interest, and found no timing error: hedged with the options' own forward from the same quotes, t 4.34.
