# 2026-12-22: five options strategies on 18 years of real quotes

*Added 2026-12-24:* seven strategies were run: the five registered first and two (P6, P7) in the second round below.

**Question.** The first options study (`2026-12-22-options.md`) tested one idea, selling puts that expire within a week, on 2.4 years
of trades. The project's owner is willing to use more than $1,000 for a consistent winner, and options strategies need not be aggressive.
Does any of five different, defined-risk strategies earn something SPY does not?

## Data (checked before any strategy return was computed)

End-of-day option chains for SPY and IWM (2008-2025) and QQQ (from 2011-03), 53 million rows with bid and ask:
`anahatsingh-ui/options-dataset-hist` on GitHub, commit 37f6c45, a mirror of a dataset by P. Dubach (MIT licence). The vendor behind it is not
stated. It ends 2025-12, before the research cutoff.

- No duplicate rows; at most 0.06% crossed quotes in a year; SPY has 238-253 sessions a year.
- Against our own Alpaca option trades of 2024-2025 (last trade 15:55-15:59, 9,309 matches): median difference from the quote's middle
  half a cent, correlation 0.996.
- Its implied volatility follows the VIX (correlation 0.91-0.995 a year from 2011) but is broken in 2008-2009 and unreliable in 2010.
  **Neither its volatilities nor its deltas are used;** both are recomputed from the quotes.
- Median SPY spread for puts of delta 0.20-0.35, 20-45 days: 2 to 7 cents.

## Pre-registration (written 2026-12-22 before any return of these rules was computed)

**Known when written.** The first study's results, including Cboe's monthly indexes: condors and butterflies poor, no index with a significant
intercept. SPY's path is known. Published work reports that short volatility does better when the volatility curve slopes upward. So this is not blind.

**Common rules.** On every session t, from that day's closing quotes:
- *near* expiry: closest to 30 calendar days within 21-45; *far* expiry: closest to 90 within 60-130;
- forward from put-call parity at the strike nearest the spot; volatilities by Black-76 on the middle price; deltas from those;
- *curve up*: at-the-money straddle volatility of the near expiry below that of the far one;
- **fill at the next session's closing quotes** (t+1), sell at the bid, buy at the ask; close five sessions later the same way.
- One position a session, so up to five overlap. Returns are profit over the value of the shares (100 x spot at the decision x 5), less T-bill interest on
  the net premium, so they are excess returns.
- Costs: 1x is the full quoted spread plus $0.07 a contract a leg; 2x doubles the distance from the middle, and the fee.
- A leg without a quote keeps its last middle price; at the exit it also pays its last known spread. Counted.

**The five rules, no sweep:**

| | Position | When |
|---|---|---|
| P1 put spread | sell the 0.25-delta put, buy the 0.10-delta put, near | always |
| P2 calm put spread | as P1 | curve up |
| P3 calm iron condor | P1 plus the same with calls | curve up |
| P4 cheap straddle | buy the at-the-money call and put, near | near volatility below SPY's realised volatility of the last 20 sessions |
| P5 calendar | sell the near at-the-money straddle, buy the far one at the same strike | curve up |

SPY is the test. The same rules on QQQ and IWM are the replication. All 15 are counted trials.

**Two ways to pass, judged separately:**
- *Replaces SPY:* Sharpe at 1x above SPY's with a paired t >= 2, and positive at 2x.
- *Adds to SPY:* (1) intercept against SPY's excess return at 1x with Newey-West t >= 2.58 (5% shared over five rules); (2) positive intercept at 2x;
  (3) positive intercept in each of 2008-2013, 2014-2019 and 2020-2025; (4) positive intercept on QQQ and IWM, each against its own shares.

A pass means a paper trial, not real money.

**Expected.** P1 fails: mostly market exposure. P2 and P3 look better than P1 but miss the t. P4 loses. P5 is the least certain, and four legs of spread are expensive.

## Second round, pre-registered after seeing the first (2026-12-22, 08:20 ET)

**What was seen.** All five rules failed after costs. Before costs P1's intercept against SPY has t 2.87 (about $4 a trade), and a round trip costs $8.
So the only open question is whether the same position held longer, paying the spread less often per day held, keeps something.

**Not blind.** It uses the same 18 years and was chosen because of P1's gross result. The rule itself comes from outside: retail practice is to sell at
about 45 days and close at about 21.

- P6: P1's put spread, P7: P3's calm condor, both with the near expiry closest to 45 days within 32-60, held 15 sessions (up to 15 overlapping; return over 15 x the shares' value).
- Everything else, including the two ways to pass, is unchanged, except the t for adding to SPY: >= 2.69 (seven rules).
- Diagnostic, not a trial: P1's and P6's gross intercept with the previous and next session's SPY return added. Option quotes and SPY's close may be
  minutes apart, which understates beta and flatters the intercept.

**Expected: fails.** Cboe's monthly put-writing and condor indexes, which pay even less in spreads, have no significant intercept.

## Results (2026-12-22): all seven falsified, both ways

SPY, 2008-2025, excess returns, dollars a contract. "Premium t" is the intercept against SPY's excess return (Newey-West).

| | Sharpe gross / 1x / 2x (SPY 0.56, P4 0.59) | Paired t | Premium t gross / 1x | QQQ, IWM premium t 1x | Trades | Gross / cost / net $ | Won |
|---|---|---|---|---|---|---|---|
| P1 put spread | 0.76 / 0.23 / -0.29 | -3.42 | 2.87 / -3.07 | -6.18, -4.53 | 4,330 | 12.49 / 7.96 / 4.54 | 67% |
| P2 calm put spread | 0.79 / 0.23 / -0.32 | -1.66 | 2.44 / -0.72 | -2.84, -3.64 | 3,537 | 9.10 / 6.78 / 2.32 | 67% |
| P3 calm iron condor | 0.68 / -0.77 / -2.13 | -4.72 | 2.30 / -4.13 | -7.06, -7.17 | 3,504 | 3.56 / 12.44 / -8.88 | 56% |
| P4 cheap straddle | -0.34 / -0.68 / -1.02 | -3.26 | -0.65 / -2.26 | -2.14, -3.41 | 1,437 | -10.15 / 21.77 / -31.92 | 28% |
| P5 calendar | 0.06 / -3.23 / -5.81 | -12.45 | -0.15 / -12.95 | -10.83, -14.88 | 2,978 | 0.94 / 37.28 / -36.34 | 36% |
| P6 slow put spread | 0.68 / 0.49 / 0.30 | -0.79 | 2.28 / -0.42 | -2.65, -0.41 | 4,376 | 35.38 / 8.73 / 26.65 | 76% |
| P7 slow condor | 0.50 / 0.06 / -0.37 | -1.91 | 1.44 / -0.78 | -3.07, -1.50 | 3,522 | 9.35 / 13.86 / -4.51 | 61% |

- **There was a premium, and it is gone.** P1's gross premium has t 3.63 in 2008-2013, -0.01 in 2014-2019 and 0.37 in 2020-2025. The Cboe index of the
  first study shows the same break. So since 2014 cheaper fills would not have rescued it.
- **P6 is the best, and it is SPY in another form.** It makes money, but less for its risk than SPY, and nothing after SPY's part is taken out.
- **Buying options that look cheap loses** (P4), and calendars pay four spreads for nothing (P5).
- **Timing of the quotes.** With SPY's previous and next session in the regression the gross premium t is 2.70 (P1), 1.99 (P6) and 1.47 (P7): slightly flattered.
- **Checked by hand** on the raw file, one trade each of P1, P3, P4 and P5 in 2019: contracts, quotes and profit agree; the file's own deltas agree with the
  recomputed ones there.

**Changes after registration, before any return was seen:** a condor with only one side quoted is not opened (43 of 3,547).

**Weaknesses.** The vendor behind the data is unknown. Quotes are once a day. Paying the full spread on every leg is conservative: with P6, costs below 1x would give
a small positive premium, but its t is 2.28 even at zero cost, under the bar. Early assignment is ignored; it matters most for P5. Rules were tested on three
index funds only, so nothing here is about single stocks.

Runs: 20261222-131733-5e48ddc7, -131734-83be38a8, -131735-48aad81a, -131736-bea1b516, -131737-73331f4c, -131841-39e55d6a, -131842-62fa84fa.
21 trials; the registry now counts 27,113. (Last night's documents already said 27,113: that was all rows, 21 uncounted ones included. The count then was 27,092.)

**Conclusion.** Account size was not what stood in the way: per unit of risk, none of these beats SPY at any size. Index options are closed. Open is single-stock volatility, above all around earnings.

*Added 2026-12-24:* "Index options are closed" goes too far. This study rules out these seven strategies, not options as a category, which stays open. More rules on index options were tested afterwards (see the [journal](../journal.md)).
