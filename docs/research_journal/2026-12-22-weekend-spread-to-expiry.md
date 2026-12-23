# 2026-12-22: selling the weekend, held to expiry

**Question.** W3 (`2026-12-22-options-third-batch.md`) sold a hedged put spread only over weekends. It earned $3.06 a trade before costs (t 2.60) and paid $6.39.
Is something left if the option settles on the first session after the break, so that its spread is paid once?

## Pre-registration (written 2026-12-22 17:11 ET, before any return of these rules was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 105 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Same signal, data and conventions as W3:** decide at the close before the last session ahead of a break of 3 or more calendar days, fill at that last session's close (usually Friday), end at the first close after the break.
Sell at the bid, buy at the ask, $0.07 a contract a leg, 1 bp a side on shares; 2x doubles all of them.

| | Position | Expiry |
|---|---|---|
| T1 spread | sell the 0.25-delta put, buy the 0.10-delta put, hedged with shares | the first session after the break |
| T2 single put | sell the 0.25-delta put only, hedged with shares | the same |

SPY is the test; QQQ and IWM are the replication. 6 counted trials, no sweep.

**Why T2.** The published weekend loss is in puts out of the money, and the 0.10-delta put is one too: buying it pays a spread *and* gives back part of what is sold. The loss is limited by the strike (cash-secured), so it is defined but large.
T2 crosses one option spread instead of two, but its hedge is larger, so its total cost is *not* lower than T1's. Its case is more premium for each dollar of cost.

**Settlement** as in the to-expiry study: intrinsic value at the fund's close, $0.07 a leg in the money. The hedge (delta seen at the decision, as in W3) is closed at the same close. Assigned shares are netted with it: 100 received less 15 owed means 85 are sold.
An option without an expiry on that session is no trade; so is a leg without a bid or an ask at the fill.
Returns are excess returns on 100 shares' value; sessions without a position count as zero.

## What must be said first: this is not new evidence

- **The lead comes from the same data.** W3's 855 trades include every weekend used here. So *neither* half of the sample is independent, not only the first. A good result can only say that the cheaper form keeps the premium.
- **T1's trades are already inside X1.** X1 (`2026-12-22-options-to-expiry.md`) took the shortest life of 1-3 sessions almost every night. On these days that is the same contract: 812 of T1's 814 SPY legs, and all in QQQ and IWM, have X1's contract and quotes.
  X1 differs in two ways: it also sold the other nights, and it had no hedge. X1 as a whole earned $1.72 before costs, t 0.25, and lost after costs in both later periods (t -2.51, -2.02). Its weekend part was never looked at apart.
- **No day is added.** W3 also held through the first session after the break: it bought back at that session's close. What changes is the option: it is in its last session, so its price reacts far more to Monday's move and a day-old hedge fits worse. W3 used about 10 days to expiry.

## Coverage (counts, spreads and premiums only; no profit)

Expiries on the first session after a weekend exist every week from 2018-02 (SPY), 2021-04 (QQQ) and 2021-10 (IWM); before that a handful, not used. The sample starts there. Two halves, set by SPY: **2018-2021 and 2022-2025**. QQQ and IWM are judged whole, as they have almost no first half.

| Trades opened, T1 / T2 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | All |
|---|---|---|---|---|---|---|---|---|---|
| SPY | 45 | 52 | 53 | 51 | 52 | 52 | 52 | 50 | 407 |
| QQQ | | | | 35 | 51 / 52 | 52 | 52 | 50 | 240 / 241 |
| IWM | | | | 12 | 52 | 49 / 52 | 46 / 51 | 46 / 49 | 205 / 216 |

SPY, medians, dollars a contract, 2019 / 2025: credit T1 9 / 43, T2 13 / 56; all spreads crossed at 1x 1.0 / 1.5 (T1) and 0.5 / 1.0 (T2). The hedge is about 15 shares (T1) or 25 (T2), about $2 or $3 in and out in 2025, and several dollars more when shares are assigned.
So T1 should cost about $3 to $4 a trade now, against W3's average of $6.39: less, but not little. The hedge is now the larger part.

## Ways to pass

- **Passes** (adds to SPY): intercept against SPY's excess return at 1x with Newey-West **t >= 3.09**, positive at 2x, positive in both halves, positive on QQQ and IWM against their own shares. 3.09 is 5% two-sided over 25 option rules: 23 so far and these two.
- *Replaces SPY:* Sharpe above SPY's with a paired t >= 2, and still above it at 2x.
- **Lead after costs:** all of the first except that t is only >= 2. That earns collecting forward quotes for the same rule, nothing more. It isn't a pass.
- Anything else: the weekend premium can't be traded with end-of-day fills, and this line is closed.

The script's word "passes" needs both ways at once; the verdict is read from the separate checks.
**Reported, not judged:** gross results, the same-close hedge, selling what is left of assigned shares at the next open, the worst trade at today's price.

**Power is poor.** Over 7.9 years t 3.09 needs a yearly information ratio of 1.10 after costs, and an 80% chance of it a true one of 1.40. W3 had about 0.6 *before* costs. A pass would need far more than W3 showed; only the lead is a realistic goal.

**Expected: both fail.** T1: 2% to pass, 10% to be a lead. T2: 1% and 7%; larger premium, but the worst weekends (February and March 2020) hit it without a floor. X1's record says there is little in the last session before expiry.

**Account.** T1 risks the width, about $600 to $700 in SPY and $300 in IWM, plus 15 shares short, whose loss in a rally isn't limited by the options: $15,000 to $30,000 for a loss of 2% to 4%. T2 needs the strike in cash, about $68,000 in SPY and $24,000 in IWM, and margin for the short shares.
Near the strike one can't know at the close whether shares arrive; they would be held overnight.

## How to run

From the main checkout; `build` prints counts only:

    python <script> check
    python <script> build SPY      (then QQQ, then IWM)
    python <script> study          (or: study T1 [run id], to complete an interrupted run)

`check` runs on made-up quotes: hedge plus settlement by hand with none, one and both legs in the money and exactly at the strike, netting, dividend, interest, 2x, next open; expiries and strikes against a slow search, a long weekend, a Monday without expiry, days without quotes, a missing bid;
no lookahead (all later quotes and prices changed); the commands with a replaced registry. Twenty planted bugs were all caught, one of them (a wrong delta for the bought put) only after the check was made stricter.

**Known weaknesses.** One quote a day; the strikes and the hedge are a day old at the fill. The close used for settlement decides much when the price ends near a strike. 1 bp a side on shares is more than SPY's real spread, so costs are on the high side.
Buying back the hedge at the same close that decides the assignment is an idealisation. The two rules share the sold put, so they are not independent.

## Results (2026-12-22, 17:12 ET): both falsified, no lead after costs

SPY, 2018-02 to 2025, 406 trades each, dollars a contract at 1x. "t" is the intercept against SPY; the bar is 3.09, a lead needs 2.

| | Before costs | Costs | After | t before / after / 2x | 2018-21 / 2022-25 | QQQ, IWM | Sharpe, SPY | Worst trade |
|---|---|---|---|---|---|---|---|---|
| T1 spread | +$0.68 | $4.02 | -$3.34 | 0.01 / -0.73 / -1.47 | -0.4 / -0.7 | -1.5, -0.6 | -0.24, 0.65 | -$653 |
| T2 single put | +$7.37 | $4.00 | +$3.37 | 0.70 / 0.28 / -0.14 | 0.2 / 0.2 | -0.5, 1.1 | 0.12, 0.65 | -$1,103 |

- **The costs fell as planned, from $6.39 to about $4, but in the last session before expiry the premium is not there** (T1 before costs: t 0.01). W3's options had about 10 days left.
- T2 gains a little after costs, indistinguishable from luck, with one trade losing over 300 times the average gain.
- With the same close's hedge or the assigned shares sold at the next open the t values are higher (T1 0.6 and 0.8, T2 1.6 and 1.7), still under 2; they were not to be judged.

**Decision.** As registered: the weekend premium can't be traded with end-of-day fills, and this idea is finished. Options as a category stay open.

Runs: 20261222-221245-53741966, 221246-82360bff. 6 trials.
