# Ideas: options and strategies with a capped loss

The search for option strategies that are left to try, and the search for strategies whose loss is capped from the start. All idea pages: [ideas backlog](ideas_backlog.md#contents).

## Options: what is left to try? (search of 2026-12-23)
Reading, small queries and arithmetic, no return computed. "Chance" is the project's guess that the idea reaches t 2.5 after costs. The category stays open; these are single ideas.

**Tested and closed**

| Idea | Why it failed |
|---|---|
| Weekly put selling, put spreads over five sessions | -$2.7 a trade before costs without the market's part, against $10.28 of costs |
| Seven 30- to 45-day rules | A premium until 2013, none since |
| Four rules held to expiry | No premium before costs (t -0.20 to 0.25 for three of them); iron fly -$3.60 before $10.54 of costs |
| Stormy put spreads, Fed straddles, trend call spreads, crash insurance | Only SPY's own rise, or less than the spread |
| Hedged skew | Five sessions: +$6.93 before $11.97 of costs, only +$1.20 (t 1.93) without interest on the short sale. To expiry: -$0.66 before $12.47 |
| Dear against cheap options, calls after a fall or after fear | Nothing before costs, or only SPY's rise |
| Weekend put spreads | +$3.06 before $6.39 of costs, +$0.68 when held to expiry |
| Calendars and diagonals | Shelved: $13 to $40 of costs a trade |

**Weighed now**

| Idea | Chance | Main obstacle |
|---|---|---|
| ~~Dealer gamma and the last half hour of SPY~~ | was 2%, **closed 2026-12-23** | +0.80 bps before 2 of costs (t 0.80), purchases alone negative. The published size is ruled out (`2026-12-23-dealer-gamma`). Sorting single stocks this way is published at Sharpe 1.76 at a quarter of the quoted spread (2012-2019, read in part), but needs shorting and open interest per stock |
| Volatility gap between calls and puts, or skew, to pick stocks | 1% (2% in the search of 2026-12-24) | About two thirds of the published gain is the fee for borrowing the stock; the bought side has nearly gone since 2015 (["One search per trading style"](ideas_searches.md#one-search-per-trading-style-2026-12-24)) |
| Implied less realised volatility to time SPY | 0.4% | Too few independent periods |
| Call against put volume to time SPY | 0.4% | Same |
| Put spreads of 1 to 7 days, weekly calendars, same-day iron flies | under 0.1% each | Costs. Calendars aren't allowed on index options, same-day trades need quotes within the day |
| Straddles before earnings, iron flies over them | about 0; iron flies looked at again 2026-12-24: 5% as a lead, **closed, not run** | +3.34% published before costs, against about 5% of the premium in costs. That figure is for *buying*, from 3 days before to the announcement date ([Gao, Xing, Zhang 2018](https://ideas.repec.org/a/cup/jfinqa/v53y2018i06p2587-2617_00.html), abstract). Selling over the report is published at 8% (7 to 18% by group) before costs, but at quoted prices neither side earns on average (["One search per trading style"](ideas_searches.md#one-search-per-trading-style-2026-12-24)) |
| Pinning at strikes, early exercise around dividends, fall in volatility traded with shares | about 0 | Too small or already gone. Early exercise was looked at again on 2026-12-24 with newer studies, and dropped again: [`own_ideas_best.md`](own_ideas_best.md#the-dropped-ideas-and-why), "The dropped ideas" |

**What remains open in options:** nothing that is ready to test. The nearest, iron flies over earnings, was closed on 2026-12-24 without a run (["One search per trading style"](ideas_searches.md#one-search-per-trading-style-2026-12-24)); no other idea found so far has a chance above 3%, the eight of 2026-12-25 (["Looked at and dropped without a test"](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22)) and the 19 of 2026-12-26 (next section) included. Things that could change that:
- quotes of single-stock options, for trades around earnings (paid; the DoltHub source below only for a rough check);
- quotes within the day, for same-day trades. Alpaca serves no past ones (checked 2026-12-24, below), so they would have to be bought.

**DoltHub [`post-no-preference/options`](https://www.dolthub.com/repositories/post-no-preference/options): rough checks only, never proof** (checked 2026-12-23, 12 stocks fixed beforehand plus 3 small ones, 22 dates). CC BY-SA 4.0; origin not stated.
- *Good:* prices are consistent (about 0.8% of call/put pairs break parity by more than 0.2% of the stock price), close to the project's other SPY source, and quoted around the close (SPY about 16:15). Delisted companies stay in up to their last days, but less often than survivors.
- *Thin:* usually 3 expiries (about 2, 4 and 8 weeks), strikes within about 30% of the price, no volume or open interest. Mon/Wed/Fri until about September 2024, then daily; 2019 is weekly.
- *Traps:*
  1. Exchange holidays carry a copy of the day before, and 2019 rows are dated on the weekend after.
  2. Only 12-66% of contracts reappear on the next date (six pairs of dates), so most trades have no exit price.
  3. SIVB's quotes stop on 2023-03-08, before the collapse: short-option losses would be missing.
  4. Implied volatility -1 means "not computed".
  5. A timed-out query can return part of the rows: check the status.
  6. Coverage is patchy (GPRO never appears).
- *Spreads* at the money, 7 to 45 days, median in % of the mid price: SPY about 0.8, large companies 4.3, mid 8.4, small 12, without March 2020 (0.9, 4.5, 8.9 and 14 with it).
- *Use for:* spread and premium levels, implied volatility levels, "can this pay its costs?".
- *Not for:* backtests, short options, exits, expiry week, fills.
- *A $1,000 account:* of the large and mid companies checked, one contract is only affordable on cheap stocks: WEN about $85, BAC about $105 over all dates and $156 to $187 in December 2026. That is 8 to 19% of the account.
- *Terms:* small requests only, no bulk copying.

**What Alpaca allows** (Alpaca's pages on [index options](https://docs.alpaca.markets/us/docs/index-options) and [options trading](https://docs.alpaca.markets/us/docs/options-trading-overview), read as summaries)
- Spreads need level 3. The paper account has it; a live account must apply. No uncovered short options.
- Index options (SPX, SPXW, XSP, VIX, DJX) are listed: settled in cash, exercised only at expiry. Allowed are puts sold against cash (level 1), calls and puts bought (level 2), and spreads with a limited loss and one expiry (level 3), so no calendars.
- Options on shares and funds: on expiry day no new orders in expiring contracts from 15:30 on, and the broker may close positions. This limit doesn't hold for index options: expiring SPXW and XSP trade until 16:00.
- *Unconfirmed:* whether the project's account can switch index options on, and whether an account under $2,000 may trade spreads.
- *Settled 2026-12-24:* Alpaca serves no past option quotes (`/v1beta1/options/quotes` answers 404, although its [data page](https://docs.alpaca.markets/us/docs/historical-option-data) lists quotes from February 2024). Recording quotes here was weighed and dropped: the free `indicative` feed is, in Alpaca's words, "not actual OPRA quotes", so it can't show what a trade costs. A new reason would be paid OPRA quotes.

## Strategies with a capped loss: could one beat SPY clearly? (2026-12-26)
Question: can options, or a small stake beside bills, earn much more than SPY for the same deepest fall? Reading, arithmetic and made-up markets. No return was computed from the project's data, no trial logged. *e* = estimate. **None of 19 ideas passes (5 published, 14 the project's own), so no test is planned. These are single ideas; the category stays open.**

**A capped loss is a shape, not an edge.** It changes how results are spread, not their average. Ask first for the gain as a share of the stake. Made-up even bets beside bills at 3.5%, 50 a year for ten years:

| Stake, share of the account | Gain per bet after costs, share of the stake | Typical gain a year | Deepest fall, average / bad case | Bets to show it (even chance) |
|---|---|---|---|---|
| 2% | 0 | 2.5% | 35 / 50% | never |
| 2% | 5% | 7.6% | 28 / 39% | 3,200 (64 years) |
| **2%** | **10%** | **13.3%** | **23 / 31%** | **800 (16 years)** |
| 2% | 20% | 25.2% | 17 / 22% | 200 (4 years) |
| 5% | 0 | -2.7% | 73 / 90% | never |
| 5% | 10% | 24.9% | 52 / 68% | 800 |
| 10% | 5% | 4.6% | 89 / 98% | 3,200 |

- SPY in made-up markets: 9.4%, fall 39 / 64% (bad case = one decade in ten). So a clear lead with a smaller fall takes about **10% of the stake after costs, on 50 independent trades a year**. No option rule tested here came near that.
- *These are even bets. A bought option wins less often and more at a time.* At a 2% stake and a gain of 10%, bought calls held to expiry typically make 11.7% a year with falls of 38 / 52%, and need about 1,700 trades to show it; straddles need about 460 (normal moves).
- The cap holds per trade, not for the account: with 5% stakes and no edge it falls by about three quarters.
- *Small accounts:* 2% of $1,000 is $20. A $1-wide spread costs about $50 and loses 4 to 8% of that to spread and fees (*e*).

**Who is paid?** Until about 2012 the sellers. Since then the profit per unit of risk of traded S&P 500 options, beyond the market's own, has been about zero (+0.09 a year for the buyer, -0.6 before; [Dew-Becker and Giglio 2025](https://www.chicagofed.org/-/media/publications/working-papers/2025/wp2025-17.pdf?sc_lang=en), read in part, before costs; options bought monthly and held one month, up to 2022). There a buyer pays about a fair price plus the spread: a small loss. **For one-year options this isn't measured.** Long lives carried less extra price than short ones, but still some: clear up to six months, weak from six to twelve ([New York Fed, 1996 to 2023](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr736.pdf), read in part). In single stocks buyers still lost: the average one-month straddle about 5% a month before costs ([Heston and others](https://www.acem.sjtu.edu.cn/sffs/2021w/pdfs/3.pdf), 1996 to June 2019, tables read).

**How little Alpaca's option history can show.** It starts in February 2024, about 2.4 years up to the research cutoff, and has trades but no past quotes. Smallest gain with an even chance of showing, as a share of the premium (normal moves, held to expiry, before costs; real tails make it worse):

| Trade on | Cases *e* | Straddle | Call |
|---|---|---|---|
| Every session | 590 | 9% | 17% |
| Every week | 123 | 19% | 37% |
| Days with Fed, jobs or price data | 75 | 25% | 48% |
| Every month | 28 | 40% | 78% |
| Fed days | 19 | 49% | 95% |
| Every quarter | 9 | 71% | 138% |
| Early closes | 6 | 87% | 169% |

The project's own end-of-day quotes reach further back (SPY and IWM 2008 to 2025, QQQ from 2011), but 26 rules have already used those years, so a new result would count for less.

**All 19 ideas.** *Share* = kept gain (half the published one) / need, as in the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24). A to E are published, O1 to O14 are the project's own.

| | Idea | Why not | What would reopen it |
|---|---|---|---|
| A | One-year calls on SPY, the rest in bills (as K7) | Share 0.08. The nearest miss, see below | An account of about $40,000 **and** the wish to own it as a form of SPY, not as a proven gain. First measure whether the calls are at most one volatility point too dear |
| B | Buy a one-night QQQ straddle every night | Share 0.35 to 0.43, on about $30 a contract (extracts, own conversion). The sources disagree: large in 2022 and 2024, nothing in 2023, about nothing on the S&P. The mirror image in the project's own test earned $3.60 before $10.54 of costs. Fits from about $25,000 (*e*) | A full table by year, 2022 to 2026, after costs, with at least $70 to $86 a contract, **and** the same sign on the S&P |
| C | Buy a one-night SPY call before Fed, jobs, price and growth data | Share 0.46 on 22% of the premium ([summary](https://www.cxoadvisory.com/equity-options/economic-data-risk-premium-in-short-term-options), extract, middle prices, 2012 to 2023); about 0.1 or less with a [second source](https://www.aeaweb.org/conference/2026/program/paper/Nny5ieGN) (table read): from 2010 to 2024 the index rose no more on Fed, jobs and price days than on others | A split by kind of data after 2015 that shows the index itself rising |
| D | Buy the stock straddles that did best in the last year | Even the best fifth lost 1.55% a month before costs (Heston and others) | A published gain for the bought side after costs |
| E | Stock straddles by yesterday's same half hour | 73 bps a day, 64 of them from the bought side, at middle prices ([Da and others](https://academicweb.nd.edu/~zda/IntraOption.pdf), read in part); a round trip costs about 4.3% (the project's own median spread for large companies, 7 to 45 days to expiry) | Same as D |
| O1 | One-year calls bought in twelve monthly parts | Twelve contracts, about $47,000 of premium; only less luck with the date | Same as A, with a far larger account |
| O2 | Stake only the interest on one-year calls | 5.0 to 5.4% a year with a fall of about 6%; a quarter in SPY makes 5.3% with 9% (made-up markets). Safe, far below SPY | A wish for safety instead of gain |
| O3 | One-year call paid for by a sold put spread | 9.8% at a fair price, 9.4% with two volatility points: SPY again (made-up markets) | A published gain after costs |
| O4 | One-year calls on a cheap fund, so that one contract fits | Size alone doesn't close it: one IWM contract ($1,767, about $22,600 of shares) fits from about $11,000 to $12,000. But IWM isn't SPY, it swings more, the spread is 3.5%, and the gain can't be shown either. Other funds: thin trading, not measured | Same as A, for that fund |
| O5 | Trend in five markets through three-month options | Trend through straddles trailed plain trend from 2005 to March 2020 (S&P 500 only, read as a summary); 28 months of data | A published gain over plain trend after costs |
| O6 | Straddle on the morning of an early close | 6 cases; needs 87% of the premium | A published figure over many more years |
| O7 | Butterfly at the known strike of a very large quarterly hedge | 4 a year; only commentary, no figure | A published figure after costs |
| O8 | One-year puts on a 3x fund *and* on its inverse | The daily resetting is already in the option's price | A published gain after costs |
| O9 | QQQ straddle bought, SPY's sold with wings | Six legs a night. The nearest test here, IWM against SPY for up to ten sessions, paid $79 of costs a trade and lost $1.63 before them; the one-night form isn't tested | Same as B |
| O10 | Straddle on an energy fund before the weekly oil stocks | No figure; everybody knows the date | A published figure after costs |
| O11 | Straddle on TLT before price data | 12 a year; 28 cases need about 40% | A published figure over many more years |
| O12 | $1-wide call spreads instead of QQQ for the breakout rule | A few dollars a contract (*e*) against $4 to $7 of costs | A much larger gain of the rule itself |
| O13 | Calls instead of a stop order in the champion | Option spreads of 4 to 12% in its stocks | Much smaller spreads |
| O14 | Call bought right after daily income funds have sold theirs | No figure for the buyer; the weekly version was dropped for the spread | A published figure for the buyer after costs |

The reasons for O1 and O4 to O14 are judgement. **Evidence against the idea itself exists only for C, D and E.** A and B can't be shown; O2 and O3 rest on the made-up markets; O1, O12 and O13 fail on size or cost; for O4 to O11 and O14 there is mostly no evidence either way. Chance to pass a main test (*e*): A about 0, B 2%, C 1%, all others under 1%.

**The nearest miss: one-year calls and bills.** Made-up markets, 6,000 decades, sized so that the average deepest fall is SPY's 39%. *Assumed:* bills 3.5%, shares 6.4 points more, volatility that changes, is 14.5% in the middle and rises when prices fall, large single-day moves, values once a month, 1% cost a purchase, no tax:

| | Fair price | One volatility point too dear | Two points |
|---|---|---|---|
| SPY | 9.4% | | |
| **One-year calls at the money** | **10.7%** | 9.8% | 8.9% |
| One-year calls 20% in the money | 9.7% | 9.5% | 9.4% |
| One-year call spread 100/120 (as L9) | 9.9% | 9.5% | 9.2% |
| Three-month calls | 10.0% | 8.1% | 6.5% |
| One-month calls | 8.6% | 5.8% | 3.5% |

- **The lead hangs on one assumption: that falls make the market swing more** (audit, same method). Without that link the calls make 7.7% against SPY's 8.5%, with constant volatility 8.0% against 8.9%. With volatility that changes about a quarter less, closer to the US market since 1950, it is 10.4% against 9.6%. With shares only 3 points above bills, 5.4% against 5.8%.
- *Too small to show:* an even chance takes about 320 years at a fair price, 800 with one point (from the average yearly lead of 2.0 points; from the typical 1.3 it would be about 740). Part of the lead is only more market (1.2 times SPY on average).
- *Too large to buy:* SPY's one-year call near the money cost $3,948 in 2025 (median), so one contract, about $64,000 of shares, needed an account of about $32,000 to $35,000. At SPY's price of June 2026 ($747) it is about $37,000 to $40,000 (*e*).
- *Price today unknown:* two points turn the lead into a loss. The one published test that was read is paid for by an exchange and a broker, leaves out costs and still finds a median of 7.57% a year against 7.75% for the index (two- to five-year calls, read in part).
- **Correction for K7 and L9:** both stay closed, but "options are dear" is not shown for one-year calls, and neither is "fair": one-month index options have been about fair since 2012, one-year calls weren't measured. The reasons that hold: the gain can't be shown, and one contract is too large.

**What would change the whole answer:** at least 10% of the stake after costs, on at least 50 trades a year, measured on the bought side. Paid quotes within the day would allow a test, but don't create such a gain.
