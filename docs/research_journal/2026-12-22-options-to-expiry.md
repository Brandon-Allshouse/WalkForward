# 2026-12-22: options with one to five sessions left, held until they expire

**Question.** The twelve option rules so far used options of about 30 days or more and paid the bid-ask spread twice. An option held to its expiry pays it once, and the premium per day
is largest in the last days. Does one of four rules with a limited loss, traded nearly every session, earn something SPY does not?

## Pre-registration (written 2026-12-22 16:07 ET, before any return of these rules was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 76 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Data** are those of `2026-12-22-options-strategies.md`: end-of-day quotes of SPY, IWM (2008-2025) and QQQ (from 2011-03), vendor unknown; own volatilities and deltas (Black-76 from the middle price).

**How short can it honestly be?** We decide on session t's closing quotes and fill at t+1's. A same-day option can't be tested with one quote a day. The shortest life is **one session**:
picked at t, filled at the close of t+1, expired at the close of t+2. The strikes are then a day old at the fill, so the delta at the fill differs from the one picked.
A life below is the number of sessions from the fill to the expiry.

**The rules, one version each, no sweep:**

| | Position | Expiry | Loss limited by |
|---|---|---|---|
| X1 put spread | sell the 0.25-delta put, buy the 0.10-delta put | the shortest life of 1-3 sessions | the bought put |
| X2 one-night condor | X1 plus the same with calls | exactly 1 session | the bought options |
| X3 weekly covered call | own the shares, sell the 0.25-delta call on a fifth of them each session | the longest life of 3-5 sessions | the shares (risk like SPY's, not smaller) |
| X4 iron fly (**aggressive experiment**) | sell the call and put at the strike nearest the price, buy a call and a put half a straddle price away | the shortest life of 1-3 sessions | the wings |

SPY is the test; the same rules on QQQ and IWM are the replication. 12 counted trials.

X4 is worth the same at expiry as a butterfly bought for a small debit, but its four legs have tighter quotes. It risks the width less the credit, usually loses, and pays several times the risk when the
price ends near the centre.

**Why these.**
- S&P 500 options lose about 1% a night and gain 0.3% during the day, delta-hedged ([Muravyev and Ni 2020](https://ideas.repec.org/a/eee/jfinec/v136y2020i1p219-238.html), from a search summary). X2 is short for one night and one day,
  the shortest we can test. A later working paper disputes the daytime gain.
- Buyers of same-day options lost money, mostly through costs, and sellers gained ([Beckmeyer, Branger and Gayda 2023](https://www.bloomberg.com/news/articles/2023-04-21/day-traders-lose-358-000-per-day-gambling-on-zero-day-options), press reports). So no rule here simply buys options.
- Covered calls earn from the shares and from short volatility ([Israelov and Nielsen 2015](https://ideas.repec.org/a/taf/ufajxx/v71y2015i6p44-57.html), abstract; the authors sell such products).
- **Against:** simple same-day strategies seldom paid even before costs in 2016-2023 (Vilkov 2023, [summary](https://www.cxoadvisory.com/equity-options/0dte-strategy-outcomes)). One-week put writing had a lower gross Sharpe (0.50) than monthly (0.52) in
  2006-2015 ([Bondarenko 2016, summary](https://www.cxoadvisory.com/equity-options/performance-of-cboe-putwrite-indexes)).

**What differs from the failed rules.** X2 differs from P3 in life (one session, not 30 days), X3 was not tried on quotes, and X4 is new. X1 is the closest to an old one (P1, and study B's five-session put spread). It is the plain test of "pay the spread once".

**Fill and costs.**
- Sell at the bid, buy at the ask, on every leg, plus $0.07 a contract a leg. 2x doubles the distance from the middle, the fees and the cost of shares.
- A trade needs a quote on every leg at the fill, and a bid on every sold leg. Otherwise there is none; `build` counts it. Later a missing quote keeps the last one, which affects only the path between entry and expiry.

**Settlement.**
- Each leg is worth its intrinsic value at the fund's unadjusted close on the expiry day. On a Saturday expiry (monthly options until early 2015) or a holiday it is the last session before.
- *In the money* (half a cent or more): $0.07 a leg. If the legs do not cancel, 100 shares are traded at that close at 1 bp. Two legs in the money on the same side cancel. Out of the money costs nothing.
- *Pin risk:* near the strike one can't know at the close whether shares arrive, and they can be sold only at the next open. A diagnostic (not judged) settles the shares left over at the next open instead, dividend included.
- *Early assignment:* a sold call in the money the evening before an ex-dividend day, with less time value than the dividend, is taken as assigned at that close, always. The other legs stay. Early assignment of puts, whose gain is a few days of interest, is ignored.
- Dividends come from the price file. Sold calls and puts carry no other dividend adjustment: it is in their quotes.

**Returns** are excess returns on the value of the shares (100 x price at the decision x the longest life: 3, 1, 5, 3), so positions opened every session overlap and never exceed the capital. T-bill interest is charged on the premium.
X3 adds the shares' excess return. Sessions without a trade count as zero (X3: shares only).

**Ways to pass, judged separately:**
- *Replaces SPY:* Sharpe at 1x above SPY's with a paired t >= 2, and still above SPY's at 2x (stricter than before: "positive" would be automatic for X3).
- *Adds to SPY:* intercept against SPY's excess return at 1x with Newey-West **t >= 2.96** (5% two-sided, shared over 12 earlier rules and these four), positive at 2x, positive in each of 2008-2013, 2014-2019 and
  2020-2025, and positive on QQQ and IWM against their own shares.

The script's own word "passes" needs both ways at once; the verdict here is read from the separate checks. A pass means a paper trial, not real money.

**Reported, not judged:** gross results, trades and profit by period, worst trade at today's price, the intercept with SPY's previous and next session added, the next-open settlement, early assignments, and for X4 the chance that one contract at a time loses half
of $1,000, $5,000 or $10,000 at some point in 50 trades.

## Coverage (counts, spreads and premiums only; no profit)

Decision sessions with an expiry of the right life (X1 and X4: 1-3 sessions; X2: 1; X3: 3-5):

| | SPY 1-3 / 1 / 3-5 | QQQ | IWM |
|---|---|---|---|
| 2008, 2009 (each) | 48 / 16 / 48 | none | 48 / 16 / 48 |
| 2010 (weeklies start) | 111 / 38 / 107 | none | 111 / 38 / 107 |
| 2011 | 159 / 54 / 151 | 124 / 43 / 118 | 159 / 54 / 151 |
| 2012-2015, a year | 158-161 / 53-56 / 148-162 | same | 157-161 / 53-56 / 148-162 |
| 2016 | 191 / 72 / 191 | 159 / 54 / 158 | 159 / 54 / 159 |
| 2017 | 251 / 104 / 251 | 156 / 52 / 156 | 156 / 52 / 156 |
| 2018-2020, a year | 250-252 / 149-159 / 250-252 | 157-160 / 53-55 / 157-162 | 157-160 / 53-55 / 157-162 |
| 2021 | 252 / 157 / 252 | 223 / 124 / 223 | 182 / 79 / 182 |
| 2022 | 251 / 169 / 251 | 251 / 169 / 251 | 251 / 159 / 251 |
| 2023 | 250 / 250 / 250 | 250 / 250 / 250 | 250 / 156 / 250 |
| 2024 | 252 / 252 / 252 | 252 / 252 / 252 | 251 / 223 / 251 |
| 2025 (238-239 days quoted) | 238 / 238 / 238 | 239 / 239 / 239 | 239 / 239 / 239 |

So "nearly every session" is true for SPY from 2017 and for all three from 2022. In all, SPY has about 3,440 sessions for X1 and X4, 2,050 for X2 and 3,420 for X3, a little fewer after missing quotes.
Trades of X2 before 2018 are nearly all Thursday to Friday; later ones include weekends.

SPY at the fill, medians, dollars a contract:

| | Credit 2012 / 2025 | Entry cost 1x 2012 / 2025 | Width 2012 / 2025 |
|---|---|---|---|
| X1 | 14 / 37 | 1.6 / 1.1 | 200 / 600 |
| X2 | 29 / 120 | 3.3 / 2.8 | 150 / 600 |
| X3 | 27 / 156 | 1.1 / 1.1 | shares |
| X4 | 80 / 249 | 6.3 / 6.8 | 100 / 300 |

The entry costs 3% of the credit for X1 today and 12% in 2012. X4 pays about 13% of the money at risk ($51 plus the cost) today and about 30% in 2012.
The price file has no splits. Its SPY close differs from the dataset's own by more than 2 cents on 51 of 4,591 days (at most 22 cents).

## What to expect

**Known when written, so this is not blind.** The same 18 years were used for twelve rules. The gross premium of 30-day put spreads was there in 2008-2013 and gone after 2014. One-week put writing (WPUT) had a t of -2.0 against SPY, and study B's put spreads
of 2024-2026 were only market exposure. Defined-risk indexes (CNDR, BFLY) were poor. SPY's path is known.

**Power.** With 18 years, t 2.96 needs a yearly information ratio of 0.70 after costs, and an 80% chance of it a true one of 0.90. The gross premium of P1 had about 0.68. X2 trades on few days before 2018, so its first two periods say little. Returns are far from normal: a
few large losses decide, so a t just above the bar would be weak evidence.

**Expected: all four fail.** X1 earns money, mostly from SPY's rise, with no significant intercept. X2 is the most uncertain: the evidence for a night premium is before costs and hedged. X3 comes close to SPY's Sharpe with a small intercept, and gives up the
strong rebounds. X4 loses or breaks even because of its costs.

**Account and worst case (SPY near $682, end of 2025).**
- X1, X2: one contract needs about $600 of margin and can lose about $560 (X1) or $480 (X2). Losing 2% at most asks for about $25,000-28,000 for each position; X1 can have three.
- X3: 100 shares, about $68,000 (500 for the rule as tested, $340,000), and falls with the market.
- X4: about $300 of margin; it loses about $60 often, can gain about $240.
- Leftover shares: about $68,000 of stock overnight, up or down without a limit until the open. A small account can't carry that; the broker may close the position before expiry. For $1,000 none of these is suitable.
- An assignment can break up a spread for a night; the bought option still limits the loss but not the money needed.

## How to run

From the main checkout, in this order; `build` prints counts only:

    python <script> check
    python <script> build SPY      (then QQQ, then IWM)
    python <script> study          (or: study X3 [run id], to complete an interrupted run)

`build` keeps one small file a year and stops after about 45 seconds of them; run it again until it prints the table.
`check` runs on made-up quotes with known answers: choice of expiry and strikes against a slow independent search, Saturday and holiday expiries, fill a session later, settlement in, at, between and out of the strikes, costs at 1x and 2x, interest,
early assignment, next-open diagnostic, overlap, missing quotes and bids, no lookahead, a year at a time against all at once, resuming, and the commands with a replaced registry.

**Known weaknesses.**
- One quote a day, at about 16:00. The strikes are a day old at the fill, which blurs X2 and X4 most: the fly is no longer centred. A trader could pick strikes at the fill, so this is a harder version than the real one.
- Closing quotes of options in their last days may be worse or better than fills during the day; the size available is ignored.
- Sessions left are counted on the real calendar. The few unscheduled closures (October 2012, December 2018, January 2025) were not known at the decision.
- X1, X2 and X4 share the same nights, so they are not independent tests.
- Margin interest and taxes are ignored, and so is the choice to exercise after the close.
- X4's account chances assume that the past's trades repeat and that each is affordable.

## Results (2026-12-22): all four falsified, both ways

SPY, 2008-2025, dollars a contract. "Extra t" is the intercept against the fund's own excess return.

| | Sharpe gross / 1x / 2x (SPY 0.56) | Paired t | Extra t gross / 1x | 2008-13 / 14-19 / 20-25 | QQQ, IWM | Trades | Gross / cost / net $ | Won |
|---|---|---|---|---|---|---|---|---|
| X1 put spread | 0.34 / 0.00 / -0.32 | -2.43 | 0.25 / -1.62 | 0.58 / -2.51 / -2.02 | -4.77, -1.13 | 3,431 | 1.72 / 2.68 / -0.96 | 82% |
| X2 one-night condor | -0.01 / -0.51 / -0.99 | -3.29 | -0.20 / -2.35 | -0.05 / -2.20 / -1.97 | -3.07, -0.76 | 2,022 | -1.93 / 5.55 / -7.48 | 63% |
| X3 weekly covered call | 0.56 / 0.54 / 0.52 | -0.48 | 0.24 / -0.34 | 0.38 / -0.70 / 0.20 | -0.14, 1.53 | 3,410 | -7.77 / 2.39 / -10.16 | 74% |
| X4 iron fly (aggressive) | -0.75 / -2.88 / -4.69 | -10.43 | -3.30 / -11.88 | -6.41 / -9.19 / -5.29 | -11.11, -11.86 | 3,434 | -3.60 / 10.54 / -14.14 | 24% |

- **Paying the spread once isn't enough, because there is almost nothing to earn before costs:** the gross extra t is 0.25, -0.20 and 0.24 for X1 to X3.
- **A high share of winners means nothing.** X1 wins 82% of its trades and loses money: the median trade gains $11, the worst lost $1,003.
- **X3 is SPY with a little less of everything** (beta 0.91). It neither hurts nor helps.
- **X4 loses even before costs.** One contract at a time loses half of a $1,000 account within 50 trades in 96% of the draws, longest losing run 23.
- The three diagnostics (neighbouring days in the regression, shares sold at the next open, early assignment: 0, 19, 95 and 98 cases) change no verdict.

Runs: 20261222-210816-a5b39d16, -210817-1d1a066f, -210818-71ef004b, -210820-33b3fb08. 12 trials; the registry counts 27,248.

**Where options stand.** Sixteen rules on index funds, 11 of them run, none passes. Before costs the premium of 2008-2013 is gone at every life from one night to 90 days. The second batch (O1 to O5) is registered and still to run.
