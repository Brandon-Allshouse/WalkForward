# Ideas: which one deserves a main test, and what the searches found

The two reviews of main tests for early 2027, and the searches by trading style, for a small account, for brief trades in funds and for new kinds of data, with the check of free bond prices. All idea pages: [ideas backlog](ideas_backlog.md#contents).

## Which known effect deserves a main test in January 2027? (2026-12-23)
**On the assumptions below none is above 10%, and on the company reserve alone none is above about 4%.** The first checks could have changed that for rows 1 and 2; both said stop on 2026-12-23. **So no candidate is left for January** (reading and arithmetic; no returns looked at, no trials). Judged at 10 points, so t 2.83 is needed. In bps a trade, or a month where stated; *t* is the expected value after 1x costs.

| | Idea | Gain before costs / round trip (assumed) | t | Chance | What would change it |
|---|---|---|---|---|---|
| 1 | **Filing gaps, rule A,** all 2,832 events | 12 / 20 (measured: 29.9) | -1.0 (-2.2 at the measured cost) | **closed** | nothing at these costs: its cost-only check said stop on 2026-12-23 |
| 2 | **Insider purchases,** second sample, 1,692 events | 12 to 18 / 19 (measured on the seen events: 31.7 / 28.3) | -1.2 to -0.2 | **closed** | nothing: `insider-real-costs` said stop on 2026-12-23 |
| 3 | Sharp falls without news | 8 / 15 | -0.3 | 0.2% | a real news source; "no 8-K" is a weak stand-in |
| 4 | Index additions | 20 / 18 | 0.0 | 0.4%, almost all luck | nothing: about 100 events |
| 5 | Spin-offs | 0 / 25 | -0.3 | 0.2%, luck | nothing: about 80 events |
| 6 | Buyback announcements | 0 / 18 | -0.8 | under 0.1% | - |
| 7 | Earnings drift with filing times | 5 / 18 | -1.2 | under 0.1% | evidence after 2016 outside tiny companies |
| 8 | Low volatility, no lottery stocks, long only | 10 / 6 a month | -1.9 | about 0 | - |
| 9 | Same-month seasonality | 15 / 17 a month | -2.0 | about 0 | evidence after 2011; also needs holds of a month |
| 10 | Run-up before dividends | 7 / 17 | -3.0 | about 0 | - |
| 11 | Overnight against day | 3 / 13 a night | -18 | 0 | - |

- *Assumptions, most of them guesses:* published gains lose 58% after publication; each true gain is uncertain by 2 to 40 bps; noise 2.5% (insiders), 3.5% (gaps) and 6 to 8% (rows 3 to 6) a trade, and in rows 7 to 11 1.2 to 2.5% a day per stock, correlation 0.02, plus 3 to 8% a year against SPY.
  Rows 8 to 10 also lag SPY like the average mid and small cap (9.4 against 15.2% a year, measured on the open half; row 7 leaves this out and is flattered). With a gain of 20 instead of 12, row 1 had 9% at the assumed cost.
- *Always holding* (third test) hardly touches rows 1 and 2, which sell the same day. It hurts 8 and 10, and doesn't cover 9.
- *Not the reserve:* rows 1 and 2 keep their promised samples on both halves. Studies saw both halves for 3, 6 and 7 as well.
- **Plan for January:** no candidate is left. Insiders and filing gaps were both stopped by their checks on 2026-12-23. The points stay unspent, and nothing is tested just to use them.
- *Sources, read in part:* [McLean and Pontiff](https://econpapers.repec.org/RePEc:bla:jfinan:v:71:y:2016:i:1:p:5-32) (58%), [Keloharju, Linnainmaa, Nyberg](https://www.aqr.com/-/media/AQR/Documents/AQR-Insight-Award/2015/AllSeasons20141219pdf.pdf) (same month, long minus short: 0.73% a month in small stocks 1963-2011, but over 2003-2011 t only 1.75 for all kinds of stocks together), [Martineau](https://cfr.ivo-welch.org/published/papers/martineau2021rest.pdf) (earnings drift gone).
  *Only abstracts, blogs or search results seen:* [insiders](https://clsbluesky.law.columbia.edu/2026/09/22/when-are-insider-purchases-credible-signals-of-private-information/), [8-K reactions](https://academicnewsletter.sufe.edu.cn/info/410861) (good news is overbought, corrected up to the next earnings report), [reversal](https://alphaarchitect.com/2022/06/short-term-momentum/), [index changes](https://ideas.repec.org/a/bla/jfinan/v80y2025i2p657-698.html) (under 1% in the last decade), [dividends](https://alphaarchitect.com/2011/10/dividends-can-pay-without-paying), [lottery stocks](https://www.nber.org/papers/w14804), [overnight](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf), [spin-offs](https://aaltodoc.aalto.fi/items/2205e355-7665-4f76-94ff-034354473fd6).
  *Not found:* results after publication for US dividend months, for the same month after 2011, and for insider purchases by company size.

## Which idea deserves a main test in the first quarter of 2027? (2026-12-27)
**Decision: no main test is planned for the first quarter of 2027. The question is opened again if a clearly better idea appears.** Reading and arithmetic only, checked by a second reader: no return computed, nothing registered, no trial, no points spent; the count stays at 32,482. Points aren't scarce (200 a year, 10 for the easiest test); data nobody here has used are.

**Why none:** ten unused years show a gain only if it is about 0.9 times its yearly swing (an even chance in the first of the main test's three parts, [less with all three](ideas_engineering.md#safeguards-and-new-data)). No idea whose data are still unused comes near that, and those that look strong were picked on the years a test would use. Fourteen designs with many small bets were searched the same day, with the same answer ([figures](own_ideas_short_trades.md#designs-with-many-small-bets-do-they-give-a-test-enough-power-2026-12-27)).

| The three nearest | Chance to pass if half the published gain is real | Why not | Look again when |
|---|---|---|---|
| **Large new listings before index funds buy,** open of day 2 to close of day 5 ([details](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22)) | at most about 9% with equal positions; 16 to 20% with smaller positions in wild listings and the kindest assumptions. Overall 1 to 2%, a judgement | See below | The paper's gain for these listings *alone*, open of day 2 to close of day 5, before costs, is at least 765 bps (1,030 if wild listings gain more) |
| **European funds after their home close,** held one session ([details](#brief-trades-in-very-liquid-funds-2026-12-25)) | 12 to 25% in the first of the main test's three parts. Overall about 1%, a judgement | The source ends in 2004, and the Asian relative earned about 1.2 bps here | A source from after 2015 shows 48 bps a case with 33 cases a year, 62 with 21 |
| **Month-end switch between SPY and Treasuries** ([entry](research_journal/2026-12-22-month-end-abroad.md)) | On new days an even chance takes about 28 years if the whole gain is real, about 114 if half is | All years are used, in the US and in four countries; since 2016 little is left abroad (+0.6% a year, t 0.64) | Only new years count, so no date. They can be calculated later from stored prices |

- **New listings, why not yet:**
  - The [paper](https://academic.oup.com/raps/article/16/2/163/8416725) (abstract read) compares with *other* new listings, not with cash or SPY, and from the close of day 1, a night before a purchase is possible. Number of cases and t aren't known here.
  - A fund house says that its sample is 2017 to 2023 and relatively small ([article](https://avantisinvestors.com/avantis-insights/russell-index-reconstitution-impact)). So a test on those years is no second proof. Since 2024 the count here is 43 listings; on those alone the chance is about 1%.
  - Since 26 May 2026 the Russell indexes also add the largest new listings after day 5 ([notice](https://www.lseg.com/en/media-centre/press-releases/ftse-russell/2026/ftse-russell-introduces-ipo-fast-entry-enhancements-for-russell-us-indexes)). Past data can't say what that changes.
  - *Next step, without a price:* read the full paper. Below the condition it stays closed. At or above it, first measure spreads on days 2 and 5. Even then it is about an even chance.
- **A fixed book of weak ideas:** no, as [before](ideas_original.md#one-book-of-several-small-gains-2026-12-25). It takes at least nine unrelated ideas with figures of their own; three fit the rules, and nearly all their gain is the new listings.
- **Everything else:** holds above seven sessions can't have a main test that leads to a promotion; the two frozen models are read once, on 2028-01-10; within the day and in options costs exceed the half that is counted in every class of the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24).
- *Not checked:* the paper's tables. New sources were looked for only for these three ideas; the list ["Look again when..."](search_map.md#look-again-when) is gone through by its calendar anyway.

## One search per trading style (2026-12-24)
Four desk studies: reading and arithmetic, no return computed from the project's data, no trial logged. They are not finished studies and don't count as such.
- **Every chance is a judgement,** and so are expected gains and noise unless marked *measured* or *published*. "Chance" means t 2.5 after costs, or the idea's own written rule where it has one.
- "(extract)": seen only as a search result or page summary. "The usual loss": 58% less after publication.
- No category is closed. For dropped ideas without a condition in the reports, "Reopen" was worked out from the reason when this list was written.

**The project's own ideas** (later the same night) have pages of their own: [`own_ideas.md`](own_ideas.md) and the seven it lists, with the best ones, all rejected ones and the reason for each. None was backtested. A skeptic cut all six chances it reviewed, and all six are dropped, the last one (preferred shares behind their siblings) for probably too few cases. A second round dropped nine of the ten left; none is ready for a test. Holds of months and the calm core on long history were searched too: 2% at best. Twelve well-known approaches: [`known_approaches.md`](known_approaches.md).

**Not run, with a condition to come back**

| Idea | Style | Chance | State |
|---|---|---|---|
| **Own less only in a storm:** once a month, if the market's volatility is in the top fifth of all earlier months, cut the holding to long-run / current volatility, the rest in bills; no borrowing | calm core | 30% as a rule that lowers losses, under 2% as a winner | Published for ten countries, 1982-2019: largest fall 6.6 points smaller on average ([paper](https://static1.squarespace.com/static/531afe04e4b0b17f973f5962/t/5f55fc89f7214e5c42a46baf/1599470734276/Bongaerts%2C+Kang+%26+van+Dijk+-+Conditional+volatility+targeting+2020+FAJ.pdf), read in part; it also borrows in calm months). Draft written, not registered. **Not on the stored Yahoo files** (decision of 2026-12-23 on their terms); waits for the French library's permission. Would hold for months, so it needs an exception to the five-session limit. **Later on 2026-12-24:** **not run.** Chance of smaller falls 15 to 20%, by the skeptic about 12%; in made-up decades its worst fall was between 3 points smaller and 2 points larger than that of a fixed 90% SPY, which needs no proof. What would reopen it: [`known_approaches.md`](known_approaches.md), draft A |

**Ranked, but closed or not testable**

| Idea | Style | Chance | What closed it | Reopen |
|---|---|---|---|---|
| Breakouts of the chip fund SMH from its usual daily range, the rule of `2026-12-22-nasdaq-breakout` unchanged; aggressive version through 3x funds | aggressive | about 5% (2 to 9%) | **Not run: the project's tests couldn't show it.** About 2 bps a day expected after costs, about 11 needed. The rule is known, and QQQ, which moves with SMH, had been seen. The spread measurement was stopped early on 2026-12-24 and not evaluated: 88 quote windows are stored, five single rows were seen while checking, no average and no return. Original ideas come first | Evidence of at least 11 bps a day after costs on SMH |
| The strongest of five factor funds, weekly | 5 to 7 days | 1% | About 1.6 bps a week after the usual loss ([32 bps a month](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2018/03/Juhani.pdf) published, extract) against 2 to 4 for each switch; ten years show 9 | A long-only result after 2016 of at least 9 bps a week after costs |
| Municipal bond trend, once more | 5 to 7 days | under 1% to be proven | Its years are used up; at half the gain new data need about 40 years | Nothing; it stays a place for idle cash |
| Stock funds follow Treasuries after a bond auction, 13:30 to 14:00 | intraday | 3% | [Published by a trading firm](https://www.vortexcapitalgroup.com/insights/the-1pm-echo-treasury-auctions-are-the-last-living-signal-on-the-half-hour-clock) (extract): 2.7 bps before costs, 1.1 after the usual loss, against 1.3 to 2 of cost; about 5.3 needed. Nearly closed: only 2016-2020 is outside its sample | An independent result of at least 5 bps a trade before costs |
| Inverse bond fund in the three hours before a 30-year auction | intraday | 2% | A futures test lost 5.2 bps a time since 2020 (extract); see "Trades that someone must make at a known time" [among the dropped ideas](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22) | A published gain of at least 10 bps before costs on auctions after 2020 |
| Timing SPY every 15 minutes from many groups' lagged returns | intraday | 1 to 2% | An [outside rebuild](https://github.com/ChuaoD/intraday-market-return-forecasting) (extract, to 2020) breaks even at 1.1 bps a side | A result after 2020 that breaks even at 2 bps a side or more, purchases only |
| Against the Fed statement's move, at the press conference | intraday | 1 to 2% | 49 cases, about 43 bps needed, 8 expected; the chair it belonged to left in 2026 | The same sign over at least 16 conferences of the new chair and an average of at least 75 bps (43 scaled from 49 to 16 cases), readable from about November 2028 |
| Korea fund against yesterday's big move in US chips | aggressive | 2%, not before 2028 | Mechanism only since May 2026; about 15 bps expected before 4 to 6 of cost, 44 to 63 needed ([paper](https://arxiv.org/pdf/2608.03703), read in part) | Two years of data, readable from late November 2028. For good: Korea caps the size of the funds (not so on 2027-01-01), or US hours are shown to carry none of the return |
| Against the 24-hour move before a Fed statement | aggressive | 1% | Published 17.9 bps a meeting to January 2020 (extract); about 7 since (t about 0.5, from a public table); 29 needed | A published result after 2020 of at least 25 bps without the best meeting |
| Shorting small stocks that jump 30% or more | aggressive | under 1% | 220 bps after costs needed; no past borrowing data; shorting is off and impossible at $1,000 | Free count from about March 2027: how many of them Alpaca had marked easy to borrow the evening before (asset flags saved nightly since 2026-12-23). Under 10%: closed for good. The count needs prices too, readable from late September 2027 |
| SPY with a fifth in a trend-following futures fund | calm core | 1% | A gain of 0.05 in Sharpe takes about 220 years to show. It would be a decision to hold something, not a tested strategy | Nothing that can be measured here |
| AAA loan funds instead of bills for idle cash | calm core | 1% | About 1.4 points a year more, but a similar index fell 8.33% in four weeks of 2020 (extract), together with stocks | Evidence that such falls no longer come with stocks' |
| Iron flies over earnings with a limited loss, large companies, only the half where the options price in the most | options, one night | 5% as a lead, about 2% to hold up | **Not run.** *Against it:* at quoted prices selling straddles lost on average in the S&P 500, 2010-2021; only the half with the higher premium gained, 0.39% ([paper](https://afajof.org/management/viewp.php?n=55300), unit unclear). Selling with a limited loss lost on average in [another test](https://optionalpha.com/we-stopped-trading-earnings-after-we-saw-this-new-research-188320.html) (extract). Buyers lost only about 2% over the last twelve quarters and gained about 45% in four weeks of 2026 ([ORATS](https://orats.com/blog/earnings-straddles-strong-season-2026), extract). *Measured,* 60 announcements, trades counted only, no prices kept: all four legs traded at entry and exit in 41 (last 30 minutes, then first hour); within five minutes, as the first draft asked, in 17; the first draft's filter could be computed in only 10. Expired contracts are listed and served. *Power:* a changed draft would only show a gain of about 8% of the straddle's price after costs; 2 to 3% are expected | Published selling with a limited loss, after real costs, of at least 8% of the straddle's price; or real past quotes bought for another reason |
| Index calls sold over the monthly roll, Thursday to Monday | options | 3% | $0 to $5 a contract expected before about $5 of costs; $12 after costs needed. Published for single stocks only ([paper](https://fmai.memberclicks.net/assets/docs/Derivatives2025/GarciaAres.pdf), read in large parts). Not run; the quotes are stored | A published result for index options after 2014 |
| Single-stock calls sold over the monthly roll | options | 1 to 2% | Gain about 3.3% of the option's price, costs about 4.3% | A measured gain before costs above 4.3% |
| Stocks whose calls are dear against their puts, bought as stocks | options data, weeks | 2% | The bought side earned +11 bps a month in 2015-2022 (t 0.7), [published series](https://huggingface.co/datasets/OpenSourceAP/CrossSection), averaged here; five sister signals were negative | A long-only result after 2015 clearly above that, and a free history |

**Looked at and dropped**

| Idea | Why | Reopen |
|---|---|---|
| Country funds, weekly rotation | [15 funds](https://www.mdpi.com/2227-7072/14/12/345) (extract): costs take about 30% of final wealth; failed here (`frequent-etf-rules`) | Long-only gain after costs, after 2016 |
| Reversal against industry peers | Perhaps 6 bps a week on the long side ([paper](https://www.sciencedirect.com/science/article/pii/S0165176526003095), extract); `residual-reversal` failed | Long side alone published well above the project's costs |
| Sector funds ranked by macro surprises | Not significant after costs, monthly, needs Bloomberg forecasts ([paper](https://www.mdpi.com/2227-7390/14/19/3508), extract) | A significant long-only result on free forecasts |
| Bond funds below their asset value | The gap closes the next day, mostly because the stated value catches up ([paper](https://www.sciencedirect.com/science/article/pii/S1544612325026340), extract) | See "Quiet bond funds" [among the dropped ideas](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22) |
| Treasuries after auctions, held for days | Tested here: t 0.44 since 2016; the pressure has about halved since 2015 (extract) | Stronger pressure in auctions after 2020 |
| Commodity carry, momentum, basis | Falls of 29 to 58% in the decade before Covid ([paper](https://onlinelibrary.wiley.com/doi/full/10.1002/fut.22507), extract); needs futures curves | A result in funds that can be bought here |
| Low-volatility stock fund (USMV) | Sharpe 0.91 against SPY's 0.96 since 2011 (extract) | 2% a year (a judgement) beyond SPY with bills at equal risk, over ten years after launch, on data from after 2015 |
| 200-day trend on SPY as a fund (PTLC) | 10.2% a year over ten years against 12.2% for the index (apparently without dividends; extract); passed here only as "lowers risk" | The same, for funds of this kind named beforehand |
| Stocks, bonds, property and gold mixed | Tested (`diversified-core`), no new reason | As for the two funds above |
| Nasdaq breakouts, once more | *Reason corrected 2026-12-25:* "not better than SPY" was the wrong test for a trade within the day. Beyond QQQ's own day the t is 2.53, and 3.04 at three times, at an assumed cost and counted roughly (2.83 needed). The three-times version makes the same trades; its t is higher only because its assumed cost is lower for the same exposure. At QQQ's cost it would be below 2.83 too. **Still closed:** the same rule lost on two other funds (t -2.73), it is one of about 250 rules (about 3.5 needed after that correction), and the project's years are used up. Outside tests since May 2024: Nasdaq +4.0 bps a position, S&P about 0 (extract) | A market not looked at here, with at least the gain the project's tests can show |
| First half hour predicts the last, also on news days | -2.3 bps a day after 2 of cost, four funds, 2014-2026 (extract); failed here | Gain after 2014 above costs |
| Last half hour in bonds and currencies | Not feasible after costs, [thesis to 2024](https://aaltodoc.aalto.fi/items/1011f043-edd1-4cb2-9694-b1216d77561f) (extract) | A published gain after costs in bond or currency funds after 2014 |
| The day's losers late in the day, large stocks and beyond | About 3 bps, long and short together ([test after 2019](https://arxiv.org/pdf/2611.09286), abstract); closed here | More than one round trip, long side alone |
| Pairs of stocks within the day | All nine versions lose after costs, 2020-2026 (extract); needs shorting | A long-only version |
| Stocks against their sector fund, within the day | Lost before costs in a [test registered beforehand](https://github.com/NakulPillai2407/sector-residual-reversion) (extract) | A gain before costs |
| Last night's losers bought at the open | The project's version earned 3.9 bps against 8 of cost (`tug-of-war`); weaker in liquid stocks (extract) | A published gain of at least 22 bps before costs plus twice the cost, after 2015. *Corrected 2027-01-01:* a cheaper round trip alone (before: under 4 bps) can't do it, because the noise alone asks for about 11 |
| Opening gaps in SPY | No link to the rest of the day, 1993-2025 (extract) | A link shown on new data |
| Currencies around the daily fixings | About 2 bps a day, costs take it ([paper](https://www.aeaweb.org/conference/2020/preliminary/paper/2dedYfDH), read in part) | Gain above the cost of a currency fund |
| Commodity funds by session | Nothing robust after 1 to 2 bps, [nine funds, 2007-2025](https://www.mdpi.com/2813-2432/5/4/26) (extract) | A published gain above the cost of a commodity fund |
| Resting limit orders that earn the spread | SPY's cent is 0.15 bps. Elsewhere the project's filled orders moved +0.8 bps, the missed ones +50.7 (`passive-orders`) | Only small real orders could show it |
| Order flow in funds | A tiny link at ten seconds, seven months of data (extract) | A link over minutes |
| Drift after 10:00 data, CPI or jobs reports | More movement, [no direction](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6631518) (extract) | A published direction |
| Big companies' results moving their sector | Found only overnight or over days (extract); peers dropped here | An effect within the day |
| Asian shares' US listings against their home price | No test of a reversal found | One such test |
| Bitcoin funds around the 16:00 fixing | Flows follow the price, they don't lead it (extract) | Flows shown to lead |
| News read by a language model, within the day | The gain sits in small companies and bad news (extract); the stored news starts in April 2026 | Long side in large companies, and years of news |
| Large open collections of day-trading rules | [950 rules](https://github.com/Essa-Shakeel/daytrade-1000) (extract) and [14 families](https://arxiv.org/pdf/2605.04004) (abstract): none passes | A rule in them that passes after costs on later years |
| Forced selling at the close, sold at the next open | Too small after costs; in 2023-2026 the day's losers did 13.7 bps worse than its winners from 15:30 to the next open ([paper](https://arxiv.org/pdf/2611.09286), read in part), but that comes from a few giants: 1.4 without the five largest | A gain after costs since 2023 |
| Opening-range breakouts in TQQQ or Nasdaq futures | [Fixed beforehand, failed](https://www.quantconnect.com/forum/discussion/21814/opening-range-breakout-on-nasdaq-100-futures-pre-registered-replicated-with-real-orders-failed-out-of-sample) on 2015 to 2019: Sharpe -0.18 | A pass on years nobody used |
| Days with the VIX above 40 | 246 sessions since 1990, nearly all in a few crises (extract) | Nothing; too few crises |
| Selling both sides of a leveraged pair short | Takes weeks, needs shorting | Shorting allowed, and a gain after borrowing fees |
| Ordinary gaps up, both directions | Tested here three times; a private test agrees | A published gain after costs on years not used here |
| Small stocks after hyped product news, short | No better than shorting any small stock in the news; holds for weeks ([paper](https://arxiv.org/pdf/2608.14014), read in part) | Shorting allowed, and a gain of its own |
| Close momentum in a 3x property fund | One book, one year (2011 to 2012) | A repeat on later years |
| Chip fund by moving averages with 3x and a stop | About ten trades, no costs, held for months (private test) | A test with costs and enough trades |
| Index put, call and condor selling; Cboe's strategy indexes | No premium for about 15 years ([paper](https://ideas.repec.org/p/fip/fedhwp/101806.html), abstract), same here; PUT Sharpe 0.49 against 0.60 since 2007 (extract) | A premium after 2014 |
| Collars, bought puts | Holding less SPY did better here | Same protection at a lower cost |
| Night against day in options | Two crossings a day cost more than the premium | A spread well below the premium |
| Buying straddles before earnings | About 2 to 3% before costs, less than the spread | Real quotes that show a smaller spread |
| Selling volatility on gold, oil, bonds | A premium is reported, nothing after costs found, no quotes here (extract) | A result after costs |
| Stocks in option expiry week | Published to 2010 only; SPY's own option week lost since 2016 here | A result after 2010 |
| JPMorgan's quarterly collar | Four dates a year, press reports only | Nothing; too few dates |
| Implied volatility to pick country or sector funds | No result after costs found, about 30 funds | One such result |

*Same idea listed elsewhere, new evidence added there:* same-day index options, box spreads, trading halts, closing-auction imbalances, SVXY and other volatility funds, dealer gamma. Leveraged-fund flow in the last half hour, early exercise, pinning and calendars: closed before, nothing new found.

*For the options:* 26 option rules tested so far, none passed (count by the report). Nothing found fits a $1,000 account. *Paid data, prices of 2026-12-24, nothing bought:* [ThetaData](https://thetadata.net/pricing) $80 a month, quotes since 2016; [ORATS](https://orats.com/near-eod-data) $599 once (an extract showed $399; check), one quote a day since 2007.

## A small account, holds of 3 days to 3 months (2026-12-25)
Desk study: reading, counting documents and one measurement of noise on the project's own prices, never of a gain; no backtest, nothing registered. **No idea is worth a pre-registered test.** Eight mechanisms were looked at closely. *Needed* = 2.83 errors plus one round trip. Needs, costs, swings and numbers of cases are estimates unless marked.

- **Closed-end funds with a wide discount, held for months** (buy the 20 cheapest against what they own; the weekly version is under ["Calendar, flows and funds"](ideas_by_topic.md#calendar-flows-and-funds)). *For it:* little trading, about 0.4% of cost a year (a published turnover of 2.1 times a year at the 17.7 bps measured here near the close on 115 other days). *Needed against the average fund:* 2.4% a year; the noise behind it is measured, about 2.2% a year over 9.9 years. If cheap funds move together, 3.5 to 4.9%.

  | Gain beyond the average fund, before costs, % a year | Published | Halved |
  |---|---|---|
  | US, 1998 to 2011, without the first month (beyond market factors) | 3.0 to 3.4 | **1.5 to 1.7, too little** |
  | US, 1998 to 2011, first month counted | about 7.5 | 3.7 |
  | UK, January 2016 to May 2026, first month counted | 8.4 to 9.6 | 4.2 to 4.8 |

  - *Why the first month doesn't count (a judgement):* a price that is low by chance on the signal day looks like a wide discount and "recovers" at once, but a purchase at that price would hardly be possible. How much of the first month is such an illusion isn't known. If all of it were real, the halved gains would reach the 2.4%, though not all of the range up to 4.9%.
  - *Also against it, whatever the first month is worth:* no source was found for the funds' daily asset values whose terms allow the project's use, so this test can't be run. And at half the published gain it would still have trailed SPY: a fund of closed-end funds earned 7.3% a year in the ten years to April 2026, the S&P 500 15.3% (extract). With the whole halved US gain after costs that is about $1,060 a year on $10,000 against $1,530. A crash could still cost 40% or more (estimate).
  - *Sources:* US: Patro, Piccotti and Wu, version of 2014, tables read; 377 funds, about 25 in the cheapest fifth; the yearly figures are the project's conversion. Nothing was found for the US after 2011. UK: a public project of one author, not peer-reviewed, read in part; prices **without dividends**; the leads are the project's arithmetic from its monthly returns.
  - *Left out:* the project's table that skips the first month. It runs to July 2026, past the research cutoff, and can't be cut. It had been seen when it was judged that the first month doesn't count, so that judgement isn't independent of it. The verdict also stands on the other figures here, but without the table nothing found here shows the slow part of the gain after 2011.
  - *To reopen, all three:* (1) asset values from a source that allows the project's use; (2) a US result from after 2015 that skips the first days and, when halved, reaches the need against SPY; (3) a reason to want it beside SPY, as it can't replace it.
- **Closed-end funds furthest behind similar funds over three months, held for months: not run.** This version needs prices only, so it could run on the project's data. **By the search rule it would have passed:** published in the UK 14.8% a year beyond the average fund (January 2016 to May 2026, first month counted, the same project), halved 7.4%, needed 2.4 to 4.9%.
  - *Why not:* that need is against the average closed-end fund. Against SPY at equal exposure, which the main test asks for, it is about 8.5% before costs even if the group kept up with SPY, and about 16% with the lag of a fund of closed-end funds (7.33% against 15.26% a year). The noise behind the 8.5% is measured on random baskets (8.3% a year).
  - *Said openly:* the main test's bar was fixed before, but **this sum was made only after the 14.8% had been seen.** The fault was in the search rule, which is now corrected for every idea ([entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24)).
  - No return was computed; the effect itself is neither confirmed nor refuted. The UK signal is also not quite the project's: it is a discount that widened against the fund's own asset value, not a price that fell behind similar funds.
  - *To reopen:* a US source from after 2015, without the first days after the signal, whose buying side beats the S&P 500 at equal risk by at least 8.5% a year before costs when halved; or a permitted, cheap way to hedge the group.
- **Seven other mechanisms,** cases for 2016 to June 2026:

  | Idea | Who must trade | Cases | Needed a case | Published, buying only | Why not |
  |---|---|---|---|---|---|
  | Good results in the smallest companies, 60 days | Slow private holders; too small for funds | about 900 | 4.1% | 1.35% (the project's conversion from a regression over good and bad results together; 2016 to 2019; Martineau, tables read), halved 0.7% | Less than the cost of about 1.5%. The paper sees drift since 2011 only on days 2 to 5 |
  | Company decides to liquidate, held to the payout | Funds that can't hold a company winding up | perhaps 80 | 5.5% | Only the days around the news (extract) | No figure for the time after it |
  | Company bids for its own shares, bought after the offer ends | Traders who came only for the offer | perhaps 90 | 5.8% | Nothing found after 2003 (extracts) | Too few cases, no recent figure |
  | Second share sale of a half-converted bank, bought after day one | Depositors who sell at once | perhaps 45 | 5.2% | Old samples only, negative later (extract) | Too few cases |
  | Foreign company ends its US share programme | US holders who can't hold the home share | perhaps 60 | 5.2% | No study found | No figure, too few cases |
  | Rights offering of an ordinary company, bought after it ends | Holders who sold to avoid paying | about 60 | 8.8% | No rebound measured | No figure, too few cases |
  | Company announces a "strategic review", held six months | Hopeful buyers, who overpay | about 400 | 7.6% | -9.7% (by the authors' summary against companies of similar size and book value) in the six months after the first three days (extract) | **Buying trailed similar shares** in the one study found |

  The numbers of cases are guesses; those of the five middle rows start from counted SEC documents, the first and the last from no count. *To reopen one:* a published gain from after 2015, buying only and with dates that were public then, that reaches the need when halved.
- *Already on the project's lists, nothing better found:* fund tenders, liquidations and rights offerings, listed notes around calls, odd lots, cash mergers near their end. Spin-offs sold by index funds fall further at first, and the gain comes only over a year (extract). For shares after a bankruptcy the reason has changed ([own ideas](own_ideas_long_holds.md#holding-for-three-weeks-to-twelve-months)).
- *Learned:* being small opens places that funds avoid, but they are rare, dear to trade, or pay in a way that can't be told from a chance low price.

## Brief trades in very liquid funds (2026-12-25)
Desk study: reading, arithmetic and the [map of needed gains](ideas_entry_check.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate); no gain was computed on the project's data, nothing registered. **No idea is worth a pre-registered test.** Judged against bills, a brief trade needs far less than against SPY (a 30-minute trade in SPY, QQQ or IWM, 150 times a year: about 3 bps instead of roughly 20, an estimate). But the effects with a known forced trader seem to be worth only about 1 to 3 bps there (estimate).

In bps a case before costs. *Halved* = half the published gain, partly converted here, so rough. *To reopen* = the figure a source must show, buying only and from after 2015: twice the need.

| Idea | Cases a year | Needed | Halved | Why not | To reopen |
|---|---|---|---|---|---|
| **European funds after 11:30, when their home exchanges close:** bought at the US close when they fell with the US, sold a session later | 21 to 33 counted (45 assumed before) | 31 to 24 | 18.7 | Below its need: share 0.60 to 0.78. The source ends in 2004, a near relative shrank to 5 to 8 after 2013, and the Asian version earned about 1.2 a case here since 2016 (`frequent-etf-rules`, rule 8). The project's chance for a pass: about 1%, a judgement (if half the old gain were still there, 12 to 25% in the first of the main test's three parts) | About 48 with 33 cases a year, 62 with 21 (32 and 42 only for an exact repeat of the older rule) |
| **Treasuries on the month's last three days:** index funds must lengthen | 12 | 20 (IEF) | 9.5 (corrected 2026-12-26; before, 12.5) | Tested here, see below | 40 in IEF, and years or markets not used here |
| Treasuries in the hours after an auction | about 24 | 8 (TLT) | 3.5 | Tested here: -4.3 and +2.1, neither significant (`six-intraday-ideas`) | 16 in TLT, for the hours *after* the auction alone |
| SPY for two sessions after a weak last half hour, when hedgers' selling should come back | 50 / 150 | 22 / 10 | 5.5 / 2.5 | Too small; nothing separate for after 2015 | 44 / 20 |
| **Own idea:** funds that leveraged funds had to sell at the close, held over night | 150 | 7.5 (sectors), 13 (industries) | about 0.5 | One usual step (standard deviation) more forced trading moves a stock by about 3, and about a third of these funds' part comes back by 10:00 | 15 (sectors) or 26 (industries), after days with large forced selling |
| SPY over night after heavy selling at the close | 50 to 150 | 6 to 11 | about 0 | The best hour, 2:00 to 3:00, earned 3.7% a year from 1998 to 2020 and about zero from 2021 to 2025 | 12 to 22, from after 2021 |
| Sector funds that open lower, bought after the open, sold at the close | 100 / 150 | 11 / 9 | none usable | The paper buys at the same opening price that gives the signal, and loses to holding in all ten funds at 2 bps a trade; relatives failed here | 21 / 18, bought after the signal is known |
| **Own idea:** Treasuries around 16:00, when bond indexes take their prices (since 2021) | 150 or more | 4 | no source | Whether funds buy or sell that day isn't public, so there is no rule, and [no first look](ideas_original.md#which-idea-without-a-figure-deserves-a-first-look-2026-12-26) either | A sign known beforehand, and 8 |
| Country funds with a weak close, held one session | 150 or more | 15 | none given; since found: 8.3 (three quarters of 11.0 beyond a normal day, about 49 cases a year, where 22 are needed) | First only a Sharpe for buying and selling short together; the newer figure is from an [unreviewed website](known_rules_again.md#the-nearest-ones). Both at the close that gives the signal; the project's country rules showed nothing | 30, at a price after the signal |

- **European funds, the nearest one.** *For it:* US-listed German, UK and French funds gained 28, 53 and 41 bps in the session after closing more than 50 bps below their estimated home value (235, 104 and 147 trades, July 1998 to May 2004). The correction comes at the US open, which most of the project's country rules missed because they bought there. *Against it:* home values were estimated from noon currency rates and last trades, which flatters, and European index futures now trade until the US close, so the missing home price exists when the purchase would be made. **Since the count of the same night the sum refuses it too** (searched again on 2026-12-25; no return of a Europe fund computed):
  - *Days counted:* SPY fell 0.7% or more from the open to 15:55 on 33 days a year, from 11:30 to 15:55 on 21 (January 2016 to June 2026; half of the latter in 2018, 2020 and 2022). They stand in for falls shared with Europe, and are if anything too many, since the fund must have fallen too. The need rises from 20 (45 days assumed) to 24 and 31, at the 1.3 bps measured for EFA and VGK on ordinary days; halved gain divided by need is **0.78 and 0.60**. It would cross 1.0 only from about 52 days on.
  - *After 2015:* no study of this rule was found in about 17 searches. The nearest one buys after a weak close, whether or not the US fell too: Germany 6.9, France 8.4, UK 5.0 and EFA 8.1 bps to the next close (December 2013 to November 2026, about 580 to 620 cases each, before costs, the usual daily rise of about 3 included; it runs past the research cutoff, so only averages over all its years were read; [web article](https://quantstr.at/quant-strategies/mean-reversion/), not reviewed). Before 2013 the same rule showed 27 to 35 ([original](https://www.naaim.org/wp-content/uploads/2014/04/00V_Alexander_Pagonidis_The-IBS-Effect-Mean-Reversion-in-Equity-ETFs-1.pdf)). A larger gain on shared falls alone could hide in it, but on few days.
  - *Another relative:* a Japan fund's gap to its home value had already shown up in the futures by the US close; its author calls it not tradeable ([private project](https://github.com/hyardim/etf-arb), January 2018 to September 2026).
  - *Past the cutoff:* these two sources run beyond the last day research may see. Only their averages over all years were read, no yearly figures.
- **Treasuries at month end, the project's own rule:** TLT over the last four sessions earned +2.8% a year to 2015 (t 1.95) and +3.6% since (t 2.49) after costs, beyond holding TLT (`seven-flow-ideas`). Each period needed t 2. **Both together give about t 3.1, above 2.83** (the project's arithmetic). It stays closed: all these years are used, it is one of about 250 rules, which asks for about 3.5, and other data don't confirm it (four other countries together +0.4% a year, t 1.2: up in Canada and Australia, t about 2.5 each, down in Japan, t -2.7; US 1980 to 2002 +0.6%, t 0.9). New days alone would take well over ten years at 12 cases a year. The published +25 bps a month (1990 to 2018) is now read in the [paper](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf), table 1. Trading around 16:00 on the last day has grown from 11.6% to 20.4% of the day between 2021 and 2025, but that source gives no price effect.
  - ***Corrected on 2026-12-26:* the 25 bps don't belong to IEF.** The paper calculates them for a ten-year note *without coupons*, from a smoothed yield curve and after the cost of borrowing. It swings about 98 bps in these three days (from its Sharpe of 0.88), IEF about 75. **For IEF about 19 are left, half is 9.5** (the project's conversion); before, 25 and 12.5 had been used. The share of the need falls from 0.62 to 0.47. The verdict stays.
  - *Checks:* the paper's futures with a duration of about 6 years gained 17 bps, which gives about 20 for IEF. For 2015 to 2018 alone it shows 27 for the note without coupons (error 10), so about 20 for IEF: half of that is still only half of the need.
- **Closed before, no new argument found:** option dealers' hedging in the last half hour, the night before settlement, futures rolls, stock index changes, currency hedging at month end, days with economic data, fund creations.
- **Learned:** a forced trade in very liquid funds seems to be worth 1 to 5 bps where there are many cases and 10 to 40 where there are 12 to 40 a year (estimate from these sources). Neither reaches the map.
- *Sources* (read in part unless marked): Europe [Simon and Sternberg](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2005-Milan/papers/237-simon_paper.pdf), [Levy and Lieberman](https://econ.biu.ac.il/sites/econ/files/shared/riedp_1-13.pdf); month end [Hartley and Schwarz](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf) (tables read since 2026-12-26; before, only a [summary](https://www.cxoadvisory.com/bonds/term-premium-end-of-month-effect/)); [volumes at 16:00](https://libertystreeteconomics.newyorkfed.org/2026/09/treasury-trading-at-the-close/); [auctions](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr1188.pdf); [last half hour](https://www3.nd.edu/~zda/intramom.pdf); [leveraged funds](https://www.alexandria.unisg.ch/server/api/core/bitstreams/5a99db31-0d37-4f86-9502-8cb0f3bff4fe/content); [SPY at night](https://libertystreeteconomics.newyorkfed.org/?p=43261); [sector funds](https://www.mdpi.com/2227-9091/14/4/84/htm); [country funds](https://arxiv.org/html/2306.12434v1) (preprint).

## New kinds of data that few small traders use (2026-12-25)
A search of one night for data not stored here yet: reading and arithmetic, no study, nothing computed from the project's prices, nothing registered. **None of 56 sources passes.** None has all four: a large published gain, on the buying side, in data after 2015, with free dated history that may be used. (54 were written down before any search, two came later: X1 and X2. The best five are X1, S36, X2, S1 and S15, here N1 to N5.)

- **Learned:** sources with many cases and a clean history (patents, government orders, visas) carry small gains. Those that could carry large ones (prediction markets, shares traded at weekends, lending fees) have a short history or none, or help only with selling short.
- **No return study from this list now.** One first check without returns is allowed, for the drug trial records (N4).

**Marks:** *(k)* = general knowledge, **not checked**; *(s)* = from a search summary only; *(r)* = read at the source. Check every *(k)* and *(s)* before relying on it. Reasons without a mark are a judgement. Numbers of cases and hours are estimates. "No study found" means that a few searches found none. *Need* and *halved* as in the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), before costs.

### The best five
| | Idea | Hold | Published | Halved | Need | Why refused | To reopen (buying only, before costs) |
|---|---|---|---|---|---|---|---|
| **N1** | **Skilled-worker visas:** each January, of the 500 largest US companies, buy the fifth with the most approved applications for their size, compared within the industry | 12 months | 2.3% a year | 1.1% | about 2.5% a year with ten years of data | Too small; showing 1.1% would take nearly 50 years | 5% a year beyond the industry, after 2015 |
| **N2** | **Patents that got little news:** each month, among companies with new patents and at least some news, buy the 30% with the least news per patent | 1 month, repeated | 4.3% a year | 2.2% | about 7% a year | Too small, and all data are from before 2015 | 14% a year beyond the industry, after 2015 |
| **N3** | **Government orders above the usual level:** buy the fifth whose new orders of three months rose most against a year before, for their size | 1 month, repeated | 4 to 6% a year, for a relative | 2 to 3% | 9.2% a year, taken from W8 | Too small. A relative of W8 (large government contracts), closed the same evening; the source measured another signal, companies that name the government as a main customer | As for W8: twice the need, about 18% a year, after 2015 |
| **N4** | **Silent good news in drug trial records** (the project's own): end date at least 90 days earlier, planned patients up by 25% or more, or enrolment complete ahead of plan, without a press release; buy at the next open | 5 sessions | none found | none | about 106 bps a trade, on a guessed swing | No figure to halve; good changes may be paperwork | The first check below; then a source with twice the need |
| **N5** | **Jumps in tomorrow's Texas power price** (the project's own): when the average for tomorrow's 16 peak hours is above three times its median of 30 days, buy the listed power producers there at 14:45 ET | to the next close | none found | none | about 47 bps a trade, on a guessed swing | No figure to halve; a handful of shares; the weather forecast says the same days earlier; a plant that fails in a cold spell loses money | At least 15 separate spells a year (counted without returns), and a source with twice the need |

**N4, the one allowed first check (no returns).** *First* a person reads the current [terms page](https://clinicaltrials.gov/about-site/terms-conditions) in a browser; no download before that. Then match the sponsors to listed companies (second and third phase, one listed sponsor) and count the usable changes a year, and the days between each change and the company's own press release. **Close it if fewer than about 150 a year remain, or if the press release came first in more than half.** About 3 hours. Passing it is no permission for a study: the need stays. Nor for a first look at returns: ranked on 2026-12-26, N4 already fails because the data aren't stored here ([gates](ideas_original.md#which-idea-without-a-figure-deserves-a-first-look-2026-12-26)).

**What the needs rest on** (recomputed while writing):
- *N1:* +2.28% a year, t 2.87, October 2008 to December 2020 give a yearly swing of 2.8% against the industry. The source's top fifth holds about 200 companies, the project's would hold 100, so the true need is probably higher. Without the largest companies the paper finds over 3% beyond the usual factors, instead of 1.8 to 2.3%, so among the 500 largest the gain may be smaller.
- *N2:* +0.36% a month, t 2.70, 2000 to 2014 give a swing of 6.2% a year, so 5.5% after ten years, plus 1 to 2% for monthly trading (assumed).
- *N3:* 35 to 50 bps a month times 12. The need is W8's, not computed for this rule.
- *N4:* assumes a swing of 12% over five sessions, 200 cases a year, ten years, 30 bps of cost. **At the 150 cases of the first check it is about 118 bps.**
- *N5:* assumes a swing of 2.5%, 40 days a year, nine years, 10 bps of cost. The days come in a few spells. **If each of 15 spells a year counts once, it is about 71 bps.**

**Terms of use and sources:**
- *N1:* terms read: the immigration service lets its information be [distributed or copied](https://www.uscis.gov/website-policies) and says nothing about automated access. The Labor Department's files are not cleared (its page refused the request). [Paper](https://jfqa.org/wp-content/uploads/2026/05/26679_Undervaluing_Skilled_Immigrants.pdf), table read: top fifth weighted by size, held 12 months, beyond its industry, no trading costs mentioned. It ranks at the end of September, before the figures are public; it reports that a gap of three months leaves its regressions intact.
- *N2:* terms read: most material of the [patent office](https://www.uspto.gov/terms-use-uspto-websites) is in the public domain; bulk files only, no mass access through the search pages. Whether the new portal needs an account isn't checked. [Paper](https://topcat.aeaweb.org/conference/2020/preliminary/paper/AfbKdS7N), table read: weighted by size, beyond its industry, before costs. It ranks only companies with at least one news item, so it says nothing about patents that nobody wrote about.
- *N3:* **not fully cleared.** The [data description](https://www.usaspending.gov/data/about-the-data-download.pdf) (searched, not read in full) names no licence or limit that was found; the [catalogue](https://catalog.data.gov/dataset/usaspending-gov-federal-award-subaward-and-account-data) says that no licence was given *(s)*. Defence orders come 90 days late *(r)*, and records are corrected later. [Paper](https://topcat.aeaweb.org/conference/2020/preliminary/paper/hSEN75b4), read in part: 1979 to 2014. Its portfolios only buy (companies without government sales get no weight), the gain is what is left beyond market, size and similar factors, and trading costs aren't mentioned.
- *N4:* **current terms not read:** the page shows no text to the reading tools. The [version of 2009](https://webarchive.library.unt.edu/eot2008/20090130185838mp_/http:/clinicaltrials.gov/ct2/info/terms), read in part, gives the data to everybody free of charge and asks for attribution. No study of these changes was found, in a few searches. Dated versions of the records go back many years *(k)*; the way to fetch them isn't documented *(s)*.
- *N5:* terms read: the [grid operator](https://www.ercot.com/help/terms) lets public contents be used and passed on unchanged, and raw data be used in analyses. Its interface has [terms of its own](https://www.ercot.com/help/terms/data-portal), read in part; the yearly files don't need it. That the prices are out by 14:30 ET *(s)*, and that the files go back to about 2010 *(k)*, isn't checked. No study was found.

### Not reopened: low short interest through a paid reseller
Buying shares that few people have sold short has the largest buying-side figure met that night: about 1% a month beyond four usual factors (market, size, value, momentum), so not the plain gain of a buyer. **It stays closed.** The evidence ends in 2005 (1988 to 2005) and was seen only in a [summary](https://alphaarchitect.com/the-good-news-in-short-interest/), which doesn't say how the shares were weighted. The terms are unclear: FINRA's own files aren't used because of its terms ([among the dropped ideas](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22)), and whether these still apply to a reseller's copy is open. The reseller's own terms allow personal research and investing, but forbid training a learning model with the data and ask for deletion within 30 days of cancelling; its files begin on 2017-12-29.

### The other 51 sources, one line each
S and X numbers are those of the search. A reason applies to this use, not to the kind of data for ever.

| | Source | Why not |
|---|---|---|
| | **Government and agencies** | |
| S2 | Medical device clearances, weekly *(k)* | Only student theses with short windows found *(s)* |
| S3 | Drug shortages and inspection findings | 20 to 50 cases a year; pages are overwritten *(k)*, so no dated copies |
| S35 | State notices of mass layoffs | Bad news, so the selling side; the day a notice became visible isn't known *(k)* |
| S38 | Federal Register, documents shown at 08:45 before publication *(k)* | 20 to 40 that matter a year; relative of the closed agency decisions |
| S39 | Anti-dumping decisions | About +3% in an old extract *(s)*, but only 10 to 20 a year in tiny industries |
| S40 | Treasury's daily cash, cash parked at the central bank | One market, watched by many; no figure for a gain found |
| S41 | Central bank's loans of single Treasury notes | No way to a fund that can be bought here |
| S42 | Medicare enrolment and drug prices | About 12 dates a year; analysts read them |
| S43 | Car complaints and recalls | Few makers, bad news only; records are edited later *(k)* |
| S46 | Hurricane, fire and earthquake feeds | 5 to 15 cases a year, and everybody watches |
| S47 | Sewage and flu data | Begins in 2020 and is revised *(k)*; a tiny group of makers |
| S48 | Monthly gambling revenue of the states | One industry, a handful of shares; begins in 2018 *(k)* |
| S52 | Radio licence tests, trademark filings | Few surprises, nothing measurable |
| | **Exchanges, clearing, lending** | |
| S4 | Public tape of credit insurance on single companies | Shares lead credit, not the reverse *(s)*; terms not found |
| S5 | A broker's public list of lending fees | No history, only today's list *(s)*; a high fee means a low return, so the selling side only |
| S6 | Exchange lists of shares with failed deliveries | Nasdaq's site forbids copying and storing *(r)*; the gain of 1 to 4% is from one month of 2005, 138 cases *(s)* |
| S7 | Options volume by kind of customer | Terms page refused the request; not usable until read |
| S8 | British and European registers of short positions | No profitable signal in the UK in a study of 2024, and the names there end on 2026-07-13 *(s)* |
| S50 | Holdings that active funds publish each evening | No dated history *(k)*; relative of the closed fund flows |
| S51 | Japan: weekly buying by kind of investor | 52 dates a year for one fund |
| | **Prediction markets and crypto** | |
| S11 | A US prediction market on company results | Its page for results opened on 2026-08-04 *(r)*, so nothing before the cutoff; two years of it can be read from February 2029. Agreement not readable. *Corrected 2026-12-26:* it isn't only a source of data. Its contracts on all kinds of events can now be bought through Alpaca; refused because of the fee of at least 2 cents a side ([sum](search_map.md#event-contracts-at-alpaca)) |
| S12 | A second prediction market | Too short for results; one study saw forecasts improve very little *(s)*; terms not found |
| S13 | Shares as crypto tokens at weekends | Months of history; direction right in 53 to 54% of cases, "always up" in 55% *(s)*; closed to US users *(k)* |
| S14 | Crypto funding rates and forced sales | Relative of the failed rules in which bitcoin leads |
| | **Weather, energy, shipping, travel** | |
| S16 | Electricity demand by the hour | The weather says it earlier; revised *(k)*; page refused the request |
| S17 | Gas ordered into export terminals | About 20 cases a year; paid services are faster |
| S18 | European gas stocks | Relative of the closed gas report; revised *(k)* |
| S19 | Status of nuclear reactors | Few surprises, a tiny part of the owners' profit |
| S20 | Airport passenger counts | One industry, few independent weeks |
| S22 | Ports and containers | No test found; good data costs money |
| S23 | Ship positions | The past costs more than $30 *(k)* |
| S24 | Freight rates | Needs a licence *(k)* |
| S53 | Flights of business jets | Seven takeovers in the one source *(s)* |
| | **Consumers, web, prices, jobs, courts** | |
| S21 | Seated restaurant guests | Begins in 2020 *(k)*, one industry |
| S25 | Egg and meat prices | Two or three shares |
| S26 | Weekly housing data | One industry, and builders react to interest rates first; terms not read |
| S27 | Prices of memory chips and graphics cards | Needs a licence; the past is paid *(k)* |
| S28 | Sales ranks of a large online shop | No study of ranks found, only of ratings *(s)*; about $20 a month *(k)*; terms not readable |
| S29 | App charts | The past costs more than $30 *(k)* |
| S30 | Player counts of computer games | The licence is for apps shown to users *(r)*; few makers |
| S31 | Box office and streaming charts | A small part of the companies' profit; site refused the request |
| S32 | Downloads of software packages | Robots distort the counts; for code activity 0.08% on the day, not significant *(s)* |
| S33 | Search interest by product | Terms bar automated access against the site's robot rules *(r)*, and past values change with each request *(k)*. [+27 bps](https://www3.nd.edu/~zda/Google_Earnings.pdf) in the three days around results for one usual step more searches, t 2.64, 2004 to 2008: a slope, not a buying rule *(r)* |
| S34 | Job ads | Company data is paid; 9% a year, but buying and selling short together *(s)*; the free sector index was revised in 2024 *(r)* |
| S37 | Patent disputes and court files | Decisions are closed as jumps, new suits are bad news; terms page refused the request |
| S44 | Lists of stolen data | Partly criminal sites, which aren't used; bad news only |
| S45 | Trades of members of Congress | Up to 45 days late *(k)*, and widely copied |
| S49 | Posts of the US president | Too fast for a small account |
| S54 | Used car prices | 24 dates a year, a few shares; needs a licence *(k)* |
| | **Asian trade data** | |
| S9 | Monthly sales of every company in Taiwan | Works for Taiwanese shares *(s)*; no study for US shares; 12 dates a year |
| S10 | Korean exports of the first 10 and 20 days | 24 to 36 dates a year, preliminary figures *(k)* |

### Prices of single company bonds (2026-12-31)
Checked for the idea of a [listed note behind a bond of the same company](own_ideas_small_accounts_new_data.md#advantages-of-a-small-account-2026-12-31); not one of the 56 sources above. The project stores no bond prices. **Free prices exist, but none was found that a program may read on the same day.** The project's reading of the terms, no legal advice.

| | FINRA's website | FINRA's data for universities | Open Source Bond Asset Pricing |
|---|---|---|---|
| Free? | [Yes](https://www.finra.org/finra-data/fixed-income/about-cna-trade), for non-commercial use | No: contract and fees, universities only | [Public files](https://openbondassetpricing.com/data/), no price or registration mentioned; the full versions need a WRDS account and licences |
| History | Daily figures up to ten years, single trades up to three | From July 2002 *(s)* | Daily, July 2002 to 2025; last month not stated |
| Delay | "Updated daily" | 36 months *(s)* | One release a year |
| Form | A table on the screen; no download named | Files | Two files, prices by bond number (CUSIP) |
| Use by a program for a trading model | **No** | **No:** [academic research only](https://www.finra.org/sites/default/files/Academic-Corporate-Bond-Data-Agreement.pdf) | **Unclear:** the [page of the files](https://huggingface.co/datasets/OpenBondAssetPricing/CorporateBonds) names the licence CC BY 4.0, which allows any use with the source named |

- **FINRA's terms:** the [agreement for bond data](https://www.finra.org/finra-data/fixed-income/user-agreement) allows personal, non-commercial use, but no "robot, spider, other automatic or manual process to monitor or copy the Data". The terms of the whole site also forbid a database, bulk collection and analyses "designed to predict trades" *(s)*; the same terms rule out its [short sale files](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22).
- **Unclear, the open source:** it is built from FINRA's trade reports. Its authors say that no licensed data is passed on; whether FINRA agrees isn't known. Nor is it known whether a daily price contains trades after the stock market's close, which would let a test look ahead. No file was opened.
- **Unclear, FINRA's programming interface:** private persons can get an account. The parts read name only market totals for bonds. The rest of the page and its separate terms weren't read, so prices of single bonds there aren't ruled out.
- **What follows:** a test on the past would need a human decision about the open source, best after a question to its authors or to FINRA. Trading by such a rule isn't possible with these sources.
