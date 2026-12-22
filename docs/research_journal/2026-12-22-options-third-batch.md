# 2026-12-22: relative prices, weekends and short moves, five more option rules

**Question.** Selling option premium earned nothing after 2013 at any life from one night to 90 days. Do five rules with other sources of return do better: options that are dear or cheap *against something*,
the weekend alone, and options as a cheap way to hold a short move?

## Pre-registration (written 2026-12-22 16:26 ET, before any return of these rules was computed)

**Data, costs and conventions** are those of the earlier batches: end-of-day quotes of SPY, IWM (2008-2025) and QQQ (from 2011-03), vendor unknown; own volatilities and deltas (Black-76 from the middle price).
Decide on session t's closing quotes, fill at t+1's, sell at the bid, buy at the ask, $0.07 a contract a leg; 2x doubles the distance from the middle, the fees and the cost of shares (1 bp a side).
*Near* is the expiry closest to 30 days (21-45). Its at-the-money volatility is called V.

**The rules, one version each, no sweep:**

| | Position | When | Held |
|---|---|---|---|
| W1 forecast gap | iron fly, near: sell the call and put nearest the price, buy the 0.10-delta put and call. **Sold when V is dear, bought when it is cheap.** Hedged with shares | V over a forecast of volatility, at least 1 standard deviation from its past year's average | 10 sessions |
| W2 fund pair | sell that fly in the dear fund, buy it in the cheap one, same dollars of shares, same expiry. Both hedged | V of IWM over V of SPY, at least 1 standard deviation from its past year's average, either way | 10 |
| W3 weekend put spread | sell the 0.25-delta put, buy the 0.10-delta put, expiry closest to 10 days (6-16). Hedged | sold at the last close before a break of 3 or more calendar days | to the next close |
| W4 rebound call spread | buy the 0.50-delta call, sell the 0.25-delta call, expiry closest to 14 days (13-24) | the last 3 sessions fell by at least one standard deviation, as implied by V before the fall | 5 |
| W5 calls after fear (**aggressive experiment**) | buy one 0.20-delta call that expires 6-10 sessions after the fill (the shortest) | V is at least 15% below its highest of the last 10 sessions, and that high was above the past year's average | to expiry |

SPY is the test (W2: IWM against SPY); the same rules on QQQ and IWM (W2: QQQ against SPY, IWM against QQQ) are the replication. 15 counted trials.

**Why these, and why they aren't earlier rules in disguise**
- **W1.** Investors are slow to update their view of volatility: option prices react too little to a shock and too much later ([Lochstoer and Muir 2022](https://ideas.repec.org/p/nbr/nberwo/28102.html), read as a summary).
  The volatility premium tends to *fall* when risk rises (Cheng, "The VIX premium", from a search summary). So who pays too much changes with time. P4 bought straddles when V was below the *last 20 days'* volatility, unhedged and never sold.
  W1 uses a forecast, trades both ways, only at large gaps, and takes the share's move out.
- **W2.** Among single stocks, options that are dear against the stock's own volatility do worse than cheap ones ([Goyal and Saretto 2009](https://econpapers.repec.org/RePEc:eee:jfinec:v:94:y:2009:i:2:p:310-326)). For index funds we found only
  practitioners' articles, no test. The reason would be hedging demand in one index that market makers can't pass on at once. No earlier rule had two funds; the general level of volatility mostly cancels.
- **W3.** Option returns are lower over weekends, and the authors see mispricing, not risk ([Jones and Shemesh 2018](https://ideas.repec.org/a/bla/jfinan/v73y2018i2p861-900.html); single stocks). For S&P 500 puts out of the money, hedged, after 2006:
  about -5% over a weekend against -0.5% on another night ([Terstegge 2025](https://fmai.memberclicks.net/assets/docs/Derivatives2025/Terstegge.pdf), table I, sample to 2023, before costs). In a data vendor's test, one-day puts sold over the
  weekend did best ([OptionMetrics](https://optionmetrics.com/blog/selling-saturdays-weekend-risk-premia-in-1dte-put-write-strategies/), costs not mentioned, not significant over its whole sample).
  P1 always held one weekend *and* four other nights. X2 traded only some weekends, unhedged. W3 is the weekend alone.
- **W4.** Like O4 in shape, but O4 is held all the time in a rising trend. W4 needs a sharp fall and is out otherwise. The sold call gives back part of the volatility that is dear then. Evidence is weak (below).
- **W5.** The only rule that buys an option outright. When fear fades, options get cheaper while the price often keeps rising, and covered-call funds sell just such calls all the time (we found no proof that this makes them cheap). It risks little and can pay many times
  the stake. X3 *sold* 0.25-delta calls every session.

**Left out:** calendars and skew at extremes (P5 paid four spreads for nothing; O3 tests skew tonight), put backspreads (the opposite of P1, whose gross premium is zero since 2014: nothing to win on average), month-end trades (12 a year).

**Details fixed now**
- *Forecast (W1).* A session's variance is the squared move from close to open (dividend added back) plus the Garman-Klass estimate from open, high, low and close. The log of the average variance of the next 21 sessions is regressed on the logs of the
  averages of the last 1, 5 and 22. The fit is renewed every session with all past months *that have ended*, at least 252. Half the residual variance is added before the log is undone.
- *Standard deviations* are those of the 252 sessions before the decision, today not included, at least 200.
- *Overlap.* A position is opened every session its condition holds; each uses 1/10 (W1, W2, W5), 1/5 (W4) or all (W3) of the capital. Returns are excess returns on the value of the shares; for W2 on the value in *one* of the two funds.
- *Hedge.* Shares traded at a close follow the delta seen at the close *before*, as in O3. For W3 this is one trade in and one out. Diagnostic only: the same close's delta.
- *Quotes.* Every leg needs a bid and an ask at the fill, or there is no trade (W2: in both funds). Later a missing quote keeps the last one; at the exit the last known spread is paid. Days without any quotes (4 to 9 a fund) don't count as sessions,
  except for W5. W3 needs quotes on all three of its days.
- *Weekends* come from the exchange calendar, known beforehand. Breaks of three days or more include long weekends.
- *Settlement (W5)* as in the to-expiry study: intrinsic value at the fund's close, $0.07 and 1 bp on 100 shares if in the money. The other rules never reach an expiry; the script stops if one would.
- Each sample starts the session after a rule could first judge (table below), and idle sessions count as zero.
- *Changed after counting signals, before any return:* W5 first asked only for the 15% drop. That was true on a third of all days, also in the calm of 2017, so the "above the past year's average" was added. W4's shortest expiry went from 11 to 13 days, because one trade would
  have reached its expiry.

**Ways to pass, judged separately, the same style as before:**
- *Replaces SPY:* Sharpe at 1x above SPY's with a paired t >= 2, and still above it at 2x.
- *Adds to SPY:* intercept against SPY's excess return at 1x with Newey-West **t >= 3.07**, positive at 2x, positive in each of 2008-2013, 2014-2019 and 2020-2025, and positive in both replications, each against its own shares (a pair: its second fund).

3.07 is 5% two-sided, shared over **23 option rules**: 2 in the first study, 7, 5 and 4 in the three batches, and these 5. (Earlier texts count 16, without the first study's two.)

**W5 is judged alone,** as a small bet and not as a portfolio. It must meet "adds to SPY" (that doesn't depend on the size of the bet) *and* lose half of $10,000 within 50 trades in at most 10% of the draws, one SPY contract at a time.
Trades are scaled to the last share price and resampled in blocks of 10. The same chance is reported for $1,000 and $5,000.

The script's own word "passes" needs all checks at once; the verdict is read from the separate checks. A pass means a paper trial, not real money.

**Reported, not judged:** gross results, dear and cheap sides of W1 and W2 apart, profit by period, the worst trade at today's price, the intercept with SPY's previous and next session added, the same-close hedge.

## Coverage (counts, spreads and premiums only; no profit)

| Trades opened by decision year | First judged | 2008 | 09 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21 | 22 | 23 | 24 | 25 | All |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| W1 SPY | 2009-10 | 0 | 13 | 69 | 74 | 63 | 101 | 88 | 74 | 83 | 65 | 71 | 108 | 90 | 68 | 69 | 72 | 100 | 80 | 1,288 |
| W2 IWM-SPY | 2008-12 | 0 | 35 | 111 | 83 | 97 | 73 | 127 | 132 | 108 | 98 | 71 | 7 | 64 | 75 | 131 | 136 | 75 | 97 | 1,520 |
| W3 SPY | 2008-01 | 22 | 26 | 39 | 47 | 49 | 52 | 53 | 52 | 52 | 52 | 52 | 51 | 53 | 51 | 52 | 52 | 51 | 49 | 855 |
| W4 SPY | 2008-01 | 15 | 11 | 9 | 20 | 10 | 20 | 32 | 34 | 24 | 9 | 49 | 19 | 31 | 17 | 56 | 24 | 28 | 26 | 434 |
| W5 SPY | 2008-12 | 9 | 8 | 18 | 27 | 7 | 69 | 67 | 114 | 61 | 64 | 102 | 98 | 92 | 51 | 63 | 20 | 68 | 88 | 1,026 |

Replications: W1 1,103 (QQQ, from 2012-02) and 1,312 (IWM); W2 988 (QQQ-SPY) and 1,476 (IWM-QQQ), both from 2012-02; W3 758 and 853; W4 428 and 486; W5 823 and 734.
W1 sells in 650 of its trades and buys in 638; W2 sells IWM in 890 and SPY in 630. Weekly options start in 2010, so W3 to W5 trade less before.
Of the SPY exits, 0.2% have no quote for W1 and for W2's SPY leg, none for W3 to W5 (elsewhere at most 0.8%).

SPY at the fill, medians, dollars a contract:

| | Premium 2012 / 2025 | Cost of the entry, 1x, 2012 / 2025 | Most that can be lost on the options, 2025 |
|---|---|---|---|
| W1, W2 (one fund) | 430 / 1,800-2,000 | 6 / 7-10 | about 2,700 sold (the put side), 1,800 bought |
| W3 | 27 / 137 | 2.1 / 2.6 | about 1,160 |
| W4 | 123 / 479 | 3.9 / 5.4 | about 480 |
| W5 | 50 / 139 | 1.6 / 1.3 | about 140 |

All but W5 pay the cost twice, so a W1 trade in SPY must gain about 7 bps of the share's value, a W2 trade about 20 (IWM has wider spreads), a W3 trade under 2.

## What to expect

**Known when written, so this is not blind:**
- The same 18 years have been used for 16 rules on these quotes, 11 of them run, all failed. The gross premium of put spreads was there in 2008-2013 and gone afterwards. Published work agrees: option alphas can't be told from zero in the last 15 years
  ([Dew-Becker and Giglio 2025](https://ideas.repec.org/p/fip/fedhwp/101806.html), abstract).
- *W3:* P1 held a weekend and four nights and earned nothing before costs after 2014. So if weekends paid, the other nights must have cost about as much.
- *W4:* buying SPY after a weak close earned nothing beyond its market exposure in 2016-2026 (t 0.11), IWM less than nothing; 2007-2016 looked better (t 1.94).
- *W5:* X3's sold calls lost $7.77 a trade before costs. So buyers gained, but only what SPY's rise explains (t of X3's gross intercept 0.24, in the seller's favour). Newsletters report poor returns after sharp drops of the VIX.
- V over the forecast (yearly medians 0.85 to 1.03 for SPY) and the counts above were looked at to check the forecast.

**Power.** With 17-18 years, t 3.07 needs a yearly information ratio of 0.73 after costs, and an 80% chance of it a true one of 0.93. The first period is short for W1 and W2 (from 2009) and thin for W3 to W5 before 2011. W4's 434 trades come in clusters.
A result just under the bar would be a lead; a result just above it still weak evidence.

**Expected: all five fail.**
- W1 has perhaps the best reason, but published gaps are before costs; a small gross gain, eaten by eight crossings of the spread.
- W2's gap may close, but the fund with dear options may simply be about to move more. Its costs are the largest.
- W3 is the most likely to show something before costs, and cheap enough to keep part of it. I give it one chance in ten to pass.
- W4 is mostly SPY with a cost. W5 loses most of its trades and probably money; a few large winners decide its result.

**Account size (SPY near $682, end of 2025).**
- *W1, W2:* one SPY fly can lose about $2,700; ten at once $27,000. The hedge needs up to 100 shares, bought or sold short, and its loss in a gap isn't limited by the wings. At least $100,000. W2 needs about three IWM contracts for one of SPY.
- *W3:* $1,160 at risk and about 15 shares sold short: $25,000 to $60,000 for a loss of 2% to 5%. In IWM the width is about half.
- *W4:* $480 a trade, up to five at once: $10,000 to $25,000. Not for $1,000.
- *W5:* $140 in SPY and about $65 in IWM a trade, up to ten at once by the rule. One at a time fits $5,000 to $10,000; for $1,000 one SPY call is 14% of the account, so a normal losing run ends it. A call in the money must be sold before the last close,
  because the account can't take 100 shares.

## How to run

From the main checkout, in this order:

    python <script> check
    python <script> build SPY      (then QQQ, then IWM)
    python <script> count
    python <script> study          (or: study W3 [run id], to complete an interrupted run)

`build` keeps small files a year, stops after about 45 seconds and goes on where it stopped; run it until it says "complete". A trial of the counting that wrote nothing to `data/` took about 16 seconds and 0.9 GB for SPY.
`check` runs on made-up quotes with known answers: signals by hand and against a slow independent fit, no lookahead (all later prices and quotes changed, for signals and positions), expiries and strikes against a slow search, long weekends and days without quotes,
fill a session later, profit, interest, hedge, dividends and settlement by hand, both sides of a trade, costs at 1x and 2x, overlap, pairs, missing quotes and bids, a year at a time against all at once, resuming, and the commands with a replaced registry.
45 deliberate mistakes put into the script one at a time were all caught, one of them only after a check was made stricter.

**Known weaknesses**
- One quote a day, at about 16:00, perhaps minutes from the share's close: this matters for the hedges. A day-old delta adds noise to W1 to W3, and W1's fly is no longer centred at the fill.
- V comes from an approximation for the straddle, and the near expiry jumps between 21 and 45 days, which moves V a little when it changes. W5 can take such a jump for fading fear.
- W3's fill is Friday's close; if the weekend is priced in on Friday during the day, part of it is missed. A decision on Friday itself can't be tested with one quote a day.
- W1 and W2 share many days and the same flies, so they are not independent tests. Trades overlap by up to ten sessions; the t values use 10 lags.
- Early assignment and margin interest are ignored, and so is the fee for borrowing shares. W1, W2 and W4 sell calls, which can be assigned before a dividend.
- W5's chances assume that the past's trades repeat and that each is affordable.

## Results (2026-12-22, 16:44 ET): all five falsified; the weekend premium is there before costs

SPY (W2: IWM against SPY), 1x unless stated. Dollars are averages a trade, one contract. "t" is the intercept against SPY; the bar is 3.07.

| | Trades | Before costs | Costs | After | t before / after | Sharpe, SPY | t after, 2008-13 / 14-19 / 20-25 | t after, replications |
|---|---|---|---|---|---|---|---|---|
| W1 forecast gap | 1,288 | -$3.90 | $27.40 | -$31.31 | -1.04 / -4.59 | -1.04, 0.77 | -3.4 / -2.8 / -1.9 | -3.9, -4.1 |
| W2 fund pair | 1,520 | -$1.63 | $79.40 | -$81.03 | 0.17 / -7.99 | -2.11, 0.79 | -6.0 / -6.0 / -3.3 | -5.9, -7.2 |
| **W3 weekend put spread** | 855 | **+$3.06** | $6.39 | -$3.33 | **2.60** / -4.59 | -1.04, 0.56 | -4.5 / -3.2 / **-0.4** | -5.8, -6.9 |
| W4 rebound call spread | 434 | +$19.21 | $15.16 | +$4.05 | -0.24 / -1.40 | 0.05, 0.57 | -0.4 / -1.4 / -1.4 | -2.2, -1.6 |
| W5 calls after fear (aggressive) | 1,026 | +$13.54 | $2.33 | +$11.20 | -0.45 / -0.67 | 0.11, 0.80 | -1.2 / -0.2 / 0.1 | 0.0, -0.9 |

No rule replaces SPY either (paired t -2.3 to -8.6).

- **W1, W2:** nothing before costs. Neither a dear option against the forecast nor one fund's options against another's closed its gap in ten sessions.
- **W3:** selling the weekend earned something before costs (t 2.60; 3.41 with the same close's hedge, which can't be traded exactly), below the bar of 3.07. Four option crossings and the hedge cost twice as much. After 2020 the loss is small (t -0.44).
  **A lead before costs.** A later version must cut the costs, not change the signal.
- **W4, W5 made money only because the market rose:** the intercept is negative even before costs. W5's median trade loses all of its $36 or so, 25% win, the longest losing run is 18.
- **Account at risk** (chance of losing half within 50 trades): W4 75% / 40% / 19% and W5 67% / 19% / 3% with $1,000 / $5,000 / $10,000. W5 meets the 10% limit at $10,000 but not the first condition.

Runs: 20261222-214438-4588f0b7, 214442-95bc8407, 214446-f2af48ce, 214448-746e9b1c, 214451-464549c7. 15 trials.
