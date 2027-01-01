# Ideas by topic: open and tested

Ideas about models, features, portfolio, events, filings, options, the calendar, flows, funds, the time of day and regime gates. Tested ones are ~~struck through~~. All idea pages: [ideas backlog](ideas_backlog.md#contents).

*Words:* **IC** = how well a model's ranking matches what the stocks did afterwards (0 = chance, 1 = perfect); **ORB** = the opening range breakout; **beta** = how strongly something moves with the market; **1x / 2x** = at normal / doubled costs; *falsified* = failed the rule written down before the test. Sharpe, t and bps: [README](../README.md#words-used-here).

## Labels and models
- ~~Meta-labeling: a classifier that decides whether to take the primary model's trade.~~ Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~Hurst trade-state filter ("Petri Dish", external unreviewed write-up)~~: tested 2026-12-18 as a post-hoc
  diagnostic (journal 2026-12-18-regime-filters): on ORB's 17,518 qualifying trades the ABOVE_UP state is not
  better than the rest (t 0.9, still losing); the reversal's trades are too short to qualify (N < 12).
- ~~Triple-barrier classifiers on event bars (gaps, opening-range breaks, volume shocks), where the move
  can exceed the cost.~~ Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~30-minute horizon~~: tested 2026-12-17 (journal 2026-12-17-cost-edge): IC +0.0118 (t 7.6), Sharpe 0.34
  at 8 bps vs the 15-minute model's 0.10; below SPY. Ran forward as `ridge_30m_lean_shadow` until 2026-12; read once in January 2028 (`2026-12-25-model-shadows-second-reading`).
- ~~Hold-to-close ranking (lean or all families, label `close`)~~: falsified 2026-12-20 (journal
  2026-12-20-close-horizon): IC ~0, Sharpe -0.41 / -0.77 at 1x; the 15-minute ranking is gone by the close.
- ~~A ranking model on 31 weak daily signals in mid and small caps~~: falsified 2026-12-23 (journal 2026-12-23-ml-small-caps): gain over the average eligible stock +0.13 bps a day after costs (t 0.04), before costs not clearly better than shuffled labels (four of ten did better).
  Closed on these companies: no other inputs, settings, label, number of names or holding time, and the reserve isn't used for it.
- ~~LightGBM on the daily labels~~: falsified 2026-12-17 (journal 2026-12-17-lgbm-daily): out-of-sample IC
  negative for 3 and 5 days; its Sharpe is market beta.

## Features (later families, each with ablation)
- J: cross-asset and macro (rates, dollar, VIX, sector ETF spreads). Note: a market-wide value (e.g.
  TLT's 60-minute return) is the same for every stock at a timestamp, so a linear cross-sectional
  ranker cannot use it; J needs per-stock interactions (rolling beta to TLT/sector x its move, the
  stock's sector ETF's relative return) or a non-linear model. Core ETFs (TLT, GLD, sectors) are cached.
  ~~Sector-relative returns (stock minus its sector ETF, 15m / 60m / session)~~: tested 2026-12-20
  (journal 2026-12-20-sector-relative): +0.0009 IC at 15m (t 2.4, KEEP by paired IC) and +0.0008 at 30m
  (t 1.8, DROP: Sharpe 0.29 -> 0.04); no trading gain at 8 bps. Open: point-in-time sectors, XLC/XLRE,
  rolling betas to TLT/sector x their move.
- G: microstructure from quotes (spread, quote imbalance). Alpaca's history has full-market quotes of past days, so nothing has to be recorded first.
- K/L: events (earnings, filings, news), positioning. **News dataset exists (2026-12-20)**: `wf news fetch`
  -> `data/news/`, read with `NewsStore.read(as_of=t)` (only `created_at <= t`; never `updated_at`). It enables
  news-count / unusual-news-volume features, "gap with news vs without" splits of the opening scan, earnings
  and results-headline drift studies, and an earnings-date proxy from "Reports Qn results" headlines. Caveats:
  history only from 2026-04-29 (about 7 weeks before the research cutoff; the rest is holdout or forward),
  source fiscal.ai, one (sometimes wrong) symbol tag per article, timestamps are half-hourly batch times
  25 min to ~3 h after the underlying release (safe against lookahead, too late for minute-level reactions;
  use the next session's open as the first tradable point), tags and text as of the fetch, about 1-2% repeated
  headlines (recurring notices, a few same-story duplicates under two ids). Re-run `wf news fetch` regularly so
  `first_seen_at` measures real availability; the retrainer does it nightly (21:30 ET, weekdays).

## Portfolio
- ~~Market-neutral 15-minute model~~: tested 2026-12-17 (ridge_15m_lean_ls, ridge_30m_lean_ls).
  Shorts earn as much as longs at a 2 bps bar (+3.6 vs +3.4 bps gross) but the high-conviction
  shorts lose (-2.2 bps gross at the 4 bps bar): long-short helps only if costs are ~2 bps.
- ~~Combine horizons: a 15m signal and a 5-day reversal signal in one book~~: dropped 2026-12-24 without a run, like every book of the project's weak rankings. Even an unreachable ceiling, halved, is 0.55 of the need ([why](own_ideas_short_trades.md#can-several-weak-signals-together-pay-for-one-trade)). *To reopen:* one ranking that lasts for days and passes alone.
- ~~The weak leads (vol-gated reversal, market-relative gaps, 30m model, index overnight) at equal-risk weights~~: falsified
  2026-12-21 (journal 2026-12-21-weak-lead-portfolio): Sharpe 0.16 vs SPY 0.76; 0.84 without overnight, paired t 0.18.
  The sleeves are weakly correlated, so revisit if one gains a real edge after costs.
- ~~The reversal as a complement to SPY (50/50 blend, beta-hedged overlay, sector sleeve)~~: falsified
  2026-12-21 (journal 2026-12-21-reversal-overlay): beta 1.1, no blend's Sharpe above SPY's at 1x or 2x.
  A diversifier for SPY needs a return stream with low beta, which a long-only stock reversal isn't.

## Events (opening scan: `wf events scan`; journal 2026-12-18-opening-gaps)
- ~~Gap-and-go~~ (falsified 2026-12-18: +9.6 bps a trade after costs, Sharpe 0.39 < SPY, loses to random
  entries on the same days) and ~~gap reversal~~ (loses before costs: gap-downs continue).
- Gaps with a known cause: earnings dates (past ones exist since 2026-12-20: `data/earnings/`, SEC 8-K filings;
  dates known in advance would need a calendar source) and news, versus unexplained gaps (news moves tend to continue, moves without news to revert). News now exists (`data/news/`, from 2026-04-29 only; see family K/L): too
  little before the research cutoff for a backtest yet, but enough to tag forward gaps by "had news".
  ~~Earnings-morning gap-ups, two concentrated positions~~: falsified 2026-12-22 (journal 2026-12-22-intraday-aggressive), no
  better than random entries on the same mornings. Gaps with a non-earnings 8-K and gaps without a filing: closed on costs on 2026-12-23, not run ("Filings and options" below).
- ~~Gap-ups relative to the market and the stock's sector ETF~~ (tested 2026-12-18, journal
  2026-12-18-relative-gaps): sector-relative falsified (Sharpe 0.35 < raw 0.39); market-relative and
  beta-adjusted +15-16 bps a trade, Sharpe ~0.55 < SPY, fail random entries (t ~1.35): a weak lead at best.
  Open: a point-in-time sector source (and XLC/XLRE bars) would remove the static map's bias; residual gaps
  as a *feature* (per-stock, for the ranking models' family J) rather than a standalone rule.
- ~~Entries other than the range breakout, each against random entries: VWAP pullback, first-hour
  momentum, time of day.~~ Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).
- Aggressive track (decided by a person 2026-12-18): the same events with `select_by: total_return`,
  concentrated sizing, and a drawdown / worst-day limit reported alongside; its own ~$1,000 paper
  account if anything passes.
  First try 2026-12-18 (gap_go_aggr, gap_go_rel_sector_aggr; 50% x 2): +19% vs SPY +78%, max DD -35 to
  -41%, worst day -6 to -9%, negative at 2x costs: concentration amplifies gapped-through stops and
  participation costs without adding edge.

## Filings and options
- ~~Insider purchases (Form 4) held five sessions~~: falsified 2026-12-22 (journal 2026-12-22-insider-purchases). ~~From the
  next open to the close~~: closed 2026-12-23. At real quotes 31.7 bps before costs, 28.3 of costs, 1.1 more than SPY after them, 17.1 needed (journal 2026-12-22-insider-real-costs). The second sample stays unmeasured, the look at later days is closed unread.
- ~~Buyback announcements away from earnings~~: falsified 2026-12-22 (journal 2026-12-22-buyback-announcements): nothing follows the announcement day.
- ~~Sharp falls without a filing, rises on filings, lagging small caps, filings by noon, leveraged-fund buying at the close~~: falsified 2026-12-22 (journal 2026-12-22-frequent-stock-rules). The first and third are weak hints.
- ~~Index option strategies~~: falsified 2026-12-22 (journals 2026-12-22-options, 2026-12-22-options-strategies): no premium
  even before costs since 2014. Four rules held to expiry failed too
  (journal 2026-12-22-options-to-expiry). A third batch of five failed as well (journal
  2026-12-22-options-third-batch); its weekend put spreads were followed up to expiry and failed (journal 2026-12-22-weekend-spread-to-expiry). The second batch of five, run last, failed too (journal
  2026-12-22-options-second-batch); its hedged skew is a weak lead before costs (+$1.20 a trade, t 1.93, without interest on the short sale, against $11.97 of costs), and
  holding it to expiry failed (journal 2026-12-22-hedged-skew-longer). Options stay open as a category. New tests need new data: quotes at or after the open, or quotes of single-stock options (roadmap). All ideas in one table: ["Options: what is left to try?"](ideas_options.md#options-what-is-left-to-try-search-of-2026-12-23). ~~Dealer gamma as a signal for SPY's last half hour~~: closed 2026-12-23, +0.8 bps before 2 of costs (journal 2026-12-23-dealer-gamma).
- ~~Overnight gaps with a non-earnings 8-K against gaps without any filing~~: closed on costs 2026-12-23, not run (journal 2026-12-22-filing-gaps). A round trip at real quotes costs 29.9 bps on average, 15 were allowed. No return was computed.
  - *Closed by decision,* so no longer looked for. Before, the condition was a round trip of about 15 bps or less, or a published gain above about 60 bps.
  - *Large companies alone* cost 13.3 bps, under the line. Choosing them now is choosing after the fact: it needs a new entry with its own sample, and there are only about 25 such events a year.
- ~~One market moves first, a related one follows late (gold to miners, big funds to small, bitcoin to an inverse Nasdaq fund, a crypto stock)~~: falsified 2026-12-22 (journal 2026-12-22-lead-lag). Three of four lost even before costs; bitcoin to the inverse fund had a small, not significant gain that costs took.

## Calendar, flows and funds
- ~~SPY over the night before the monthly option settlement (QQQ and IWM as replication)~~: falsified 2026-12-22 (journal 2026-12-22-expiry-morning). The published effect is there until 2021 and not since.
- ~~Month-end rebalancing (the month's loser of stocks and bonds)~~: tested 2026-12-22. Passes in four other countries together, but not since 2016 (t 0.64), and fails in the older US; its shadow is
  deployed since 2026-12-22, 20:49 ET (roadmap, "Running"). Since 2026-12-28 it is no longer read as a test of the effect ([audit](research_journal/2026-12-28-audit-month-end-and-municipal.md)).
- ~~Stocks, Treasuries and gold bought together after a day on which all three fell~~ (the project's own idea): falsified 2026-12-24 (journal 2026-12-24-joint-fall). +1.4 bps a trade before costs (error 7.6, 67 trades in ten years), 29.5 needed. The upper end of the 95% range, 16, is also below that. No other threshold or holding time is tried: that was fixed before the run. *To reopen:* a source with data from after 2015 that names who has to sell all three, and a gain which, halved, reaches the need. Only this form is closed, not trades in core funds.
  *For later ideas in core funds:* `wf` charges them the default 8 bps a round trip, not the 1.2 in the entry check's table ([measured by fund](ideas_costs.md#what-funds-really-cost-2026-12-26)). A lower cost needs a human approval (SPEC §3.3). Without it, a rule in `wf` must earn more than 8 bps a trade before costs just to break even, and about 16 at doubled costs.
- ~~Municipal closed-end funds at New Year; threshold rebalancing~~: tested 2026-12-22 (journal 2026-12-22-forced-sellers). The first passes, though not significantly net of the funds' leverage, and is
  approved for paper to collect data; its sleeve is deployed (roadmap, "Running"); the second fails.
- ~~Eight daily and weekly rankings of liquid funds~~: tested 2026-12-22 (journal 2026-12-22-frequent-etf-rules), none passes. A lead before costs: yesterday's
  weakest sector and industry funds, open to open, mostly in older years. After costs they fail, at measured spreads and in the opening auction (journals 2026-12-22-yesterdays-losers,
  2026-12-22-losers-in-the-auction), and for the first half hour only even before costs (journal 2026-12-22-first-half-hour).
  A shadow without orders is deployed since 2026-12-22, 20:49 ET (`weakest_funds_shadow`).
  Trading it in the opening auction may not be open to a commission-free live account.
  *The loser alone, traded only at the open (reason corrected 2026-12-25):* closed because its gain beyond its market exposure is too small (t 2.17 after its exposure to SPY and long bonds is taken off, as the main test does; 2.83 needed; since 2016 0.64. Against bills alone, with that exposure left in, it is about 3.4), not because its Sharpe is below SPY's: it holds four nights a month.
- ~~Ten unusual timing ideas, seven flow ideas and their follow-ups, six intraday ideas on funds, index funds after a weak close, weekly market timing, a bitcoin
  ETF at night, Nasdaq breakouts, stocks before expected earnings and dividend dates~~: tested 2026-12-22, none beats SPY (README, "Everything tested"). The
  municipal bond trend remains as a place for idle cash.
- ~~One account switching between published calendar effects~~: falsified 2026-12-22 (journal 2026-12-22-combined-effects). Less than the index in total; beyond its market exposure a gain abroad that faded since 2007, nothing in the US.
- ~~A weekly mix of stocks, Treasuries, property and gold (equal, inverse volatility, trend, trend with 3x funds)~~: falsified 2026-12-22 (journal 2026-12-22-diversified-core). Lower risk, but no better per unit of risk than SPY plus cash since 2016.
  The test was too weak to settle it. The same question on yearly data of 16 countries since 1870 was counted on 2026-12-22 and stopped, no return looked at: it could detect a Sharpe gain of 0.05 to 0.14,
  but nothing done here depends on the answer (0.05 is about $5 a year on $1,000, and holding is limited to 5 sessions). It is also unclear whether the database's non-commercial licence covers this project.
- ~~Short trends in bitcoin and ether, held through US funds (four weeks, one week, 20-day average; **aggressive**)~~: falsified 2026-12-22 (journal 2026-12-22-crypto-trend). The four-week rule came closest (t 2.17, 2.39 needed) and is undecided rather
  than disproved. These years can't test it again; only days after 2026-06-18 could, which would take years.
- ~~Dividend pay date (reinvested dividends buy the stock that day)~~: published +31 bps, 1996-2009. No pay dates are stored, though Alpaca's list carries a day that is the pay date for dividends (SPEC §3.4). Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27); the odds of about 12% given here before are withdrawn.
- ~~Market-wide dividend days (many companies pay on one day, and part of it is reinvested in the market)~~: dropped 2026-12-22 without a test. Published (AER 2023) +4.8 bps on the top 50 days, against about 16 needed.
- ~~Small-cap losers at the turn of the year (**aggressive**)~~: sold for tax in December, bought back in January. The data is here, but only ten events. Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~Small cash mergers~~ (buy the target below the offer price): not run, closed 2026-12-23 by reading, filing counts and today's quotes; no past return or price looked at. Chance to pass a main test about 2 to 5% (a judgement).
  - *Published gain:* [Giglio and Shue](https://conference.nber.org/conf_papers/f64464/f64464.pdf) (read in part), 1970 to 2010, before trading costs: 0.71% a month in the smaller half of cash targets, -0.01% in the larger half. Since 2002 the gap to the offer price has shrunk by more than 4 points (Jetley and Ji, 2010, abstract only). No figure was found for small targets after 2010. A plausible rest is 0 to 0.2% a month (a judgement).
  - *Market risk:* a beta of 0.50 in months when the market falls by 4% or more, 1963 to 1998 ([Mitchell and Pulvino](https://static1.squarespace.com/static/5e6033a4ea02d801f37e15bb/t/5f5a954f34549d73fe9e8048/1599771985733/mitchell+pulvino+characteristics+of+risk+and+return+JF.pdf)). So it isn't free of a view on the market.
  - *Five sessions is too short.* The published gain is about 16 bps a week in small targets. After the shareholders' vote little is left: on 2026-12-23 Varonis (approved the day before) offered 2 bps to the asking price, Mistras (approved in November) 15. Treasury bills pay about 8 in five sessions. PTC, also approved, still offers 4.3%, but waits for its closing until 2027.
  - *Costs aren't the problem:* 2 to 13 bps between bid and ask in ten live deals, mostly larger ones. A deal that closes pays out in cash, without a sale.
  - *Enough deals:* about 110 merger proxies that mention cash and 45 tender offers a year (2017 to 2025, counted by text search, so an upper limit).
  - *A break is rare but dear.* Of friendly deals 4.3% failed in 1994 to 2022 ([Lee and Yerramilli](https://www.bauer.uh.edu/yerramilli/Merger_Deal_Tightness.pdf)), of all cash deals 22% in 1970 to 2010. With the usual premium of 31%, the target can lose up to about 24%, as much as 12 to 24 deals earn at 1 to 2% each.
  - *What a test could see:* ten years held for months show 0.6 to 0.9% a month in small targets (t 2.5; assumes the portfolio's return varies by about 2.5 to 3.9% a month), several times the plausible gain.
  - *With $1,000:* at most about $24 a year. One break in a $100 position costs up to $24. Holding for months also breaks the five-session limit.
  - *To reopen:* a published gain for small targets after 2010, net of costs, of at least 0.6% a month, and a higher limit on holding (met for research since 2026-12-24, not for trading). Looked at again that day: cash mergers in general have a chance of about 6% ([own ideas](own_ideas_small_accounts_new_data.md#known-end-values-against-treasury-bills)).
- **SPACs below trust value** (2026-12-23; filings and quotes only, no past return looked at): **not stopped by the letter of its rule, but stopped (19 of 20) if the trusts grow as they did in the third quarter; not recommended for live money.** A SPAC holds its investors' cash in Treasury bills until a merger, and pays it back if none comes by a deadline.
  Whoever buys below that value earns a little more than bills. Rule fixed before the first quote: stop unless at least 20 names pay 2% a year more than bills, bought at the ask and held to the deadline, with a spread of at most 1%.
  - *Measured:* 247 SPACs quoted on 2026-12-22 (last quote before 15:55 ET), trust values from the newest 10-Q or 10-K. In 165 the two ways to read the trust value agree and the limits on spread and days are met. The condition that both readings agree was added after the data were seen; without it 96 / 33 names would count, many with misread values. Median discount at the ask about 1.6%.
  - *Names at 2% or more:* the first number is redemption at the deadline, the second a sale at the trust value less one quoted spread.
    - Trust grows at the newest bill rate (4.34%): 67 / 21.
    - At the average rate since October (4.13%): 52 / 14.
    - The trusts also stay 0.17 points a year behind bills, as measured in the third quarter: 19 / 9.
    - Two deadlines read by script were wrong (the merger contract's last date) and are corrected here. Most filings let the trust keep up to $100,000 for closing costs; with that taken off, 49, 32 and 13 names are left (redeemed). 42 of the 67 lie between 2 and 2.25%, so small errors decide.
  - *Two ways out.* If the SPAC gives up at its deadline, all public shares are paid out without an election, so probably without Alpaca's $100 fee (not confirmed). Before a merger or an extension, only holders who ask for redemption in time get the money, and that is a voluntary action at $100. Otherwise the shares would have to be sold, and by selling the count depends on the assumption. A sale keeps about 89% of the extra yield (median), if the price reaches the trust value by then. That is unmeasured:
    the names with 60 to 120 days left (ten, after the correction) still stood about 0.6% below it (figure from before the correction).
  - *Money:* about $20 a year on $1,000. Quoted size is enough: at least $1,000 at the ask in every passing name. Positions last months, against the five-session limit.
  - *Weak points:* values and deadlines were read by script, and eight were checked by eye. Taxes and withdrawals from the trust aren't included. An early merger vote would raise the yield. Many deadlines can move without the holder's consent: some extend by three to six months once a merger contract is signed, others by a shareholder vote. Whoever misses the redemption date before a merger holds shares of the new company, which can fall far below the trust value.
    Creditors' claims can reduce the trust. Some trusts also pay working capital from their interest (one up to $600,000 in all, another up to $500,000 a year). After large redemptions few shares remain and trading dries up (at one, 22.3 million shares redeemed in November). An exchange can delist a SPAC. The payout can come days or weeks after the deadline.
  - *Next check: none.* A study of the last sessions before the redemption right ends was written (`2026-12-23-spac-trust-value`) and dropped on 2026-12-24 before the test: 8 of 100 trust values were read too high (5 allowed), and without the interest added by the project the gain needed is about twice the one expected. No past quote was fetched, so the question stays unanswered. *Closed by decision,* so no longer looked for. Before, the conditions were: a source from after 2015 with at least 0.3% before costs in the last five sessions at bid and ask, or at least 100 trades a year with enough size, or a cheap way to redeem ([decision](research_journal/2026-12-23-spac-trust-value.md#decision-of-2026-12-24-dropped-before-the-test)).
- ~~Closed-end funds after a sudden widening of the discount, without municipal funds~~: dropped 2026-12-22 without a return test, because they cost too much. Published (Hughen, Mathew, Ragan 2005): about 96 bps over five sessions beyond the net asset value, 24 funds, data to 2003.
  *Measured* on 115 event days, 2016-2026: 34.0 bps a round trip (standard error 2.2, median 28); the limit fixed beforehand was 20. Ordinary days cost 32.6, so these funds are simply expensive near the open. Selling at the next open: 51.0.
  Quoted spreads; events found by comparing similar funds, not by net asset values. Read after the fact: buying at the following close cost 17.7, funds above $5M a day 18.5 (19 events). Either would need a new registration and is at best a coin-flip test.
  - *Looked at again 2026-12-23, bought at the next close instead:* withdrawn before any return was looked at, for lack of power. Error about 16 bps, so the gain would have to be about 73 bps before costs, the full published size; 21 to 31 are expected (a judgement). Cost about 21 bps, measured on only 14 cases. Chance of a lead about 5%. *To reopen (raised 2026-12-25):* published evidence from after 2015 of at least about 175 bps before costs over five sessions beyond similar funds, or 145 beyond SPY (twice a need of roughly 88 and 73, estimated). A cheaper round trip alone doesn't open it.
  - *A weekly version, 2026-12-24: not run.* Always hold the ten funds furthest behind similar funds, five sessions each. The script was written and tried on made-up data only; no return was computed. Refused because the effect is the same published one and neither condition above is met. Hoped for: 14 to 20 bps a trade before costs (a judgement). Needed: about 47 at the 17.7 bps measured above (corrected 2026-12-25; before, 26, and 33 at the cost table's prices). *To reopen:* the same kind of evidence, at least 95 bps beyond similar funds or 65 beyond SPY. Compared with it and not prepared either (judgements): the same funds before monthly payouts, sister funds after a payout cut, core funds from the 15:50 imbalance, sector funds over lunch, the raw-price illusion after payouts, large stocks at 15:57, index options with a capped loss.
- Closed-end funds after a liquidation announcement (low priority): probably under 30 events a year. Bond funds counted on 2026-12-24: about 48 cash payouts on 40 days since 2016 ([own ideas](own_ideas_small_accounts_new_data.md#known-end-values-against-treasury-bills)).

## Time of day
- ~~The day's losers in the last half hour~~ (top 100): falsified 2026-12-23 (journal 2026-12-22-last-half-hour). +1.6 bps before costs, 5.8 of costs. Below its gate of 5 bps, so no other times, sizes or filters.
- ~~SPY/QQQ last half hour on big-move days~~ and ~~stock intraday reversal of trailing overnight returns~~: both
  falsified 2026-12-21 (journals 2026-12-21-big-move-close, 2026-12-21-tug-of-war).
- ~~Overnight persistence: hold the names with the strongest trailing 21-session overnight return only overnight~~:
  falsified 2026-12-21 (journal 2026-12-21-overnight-persistence): +4.8 bps a night over the average eligible name
  (t 2.17), below one 8 bps round trip; Sharpe 0.32 / -0.47 at 1x / 2x, and keeping the names through the day loses the
  selection. Revisit only at a measured round trip under ~4 bps or on mid and small caps.

## Regime gates (`gated_<strategy>`; journal 2026-12-18-regime-filters)
- ~~Fixed risk-on gates on the champion and ORB~~ (tested 2026-12-18, 16 gated walk-forwards at 1x and 2x):
  7 of 8 gates fail on the reversal (6 lower its Sharpe at normal costs, 7 at 2x); none rescues ORB. Only SPY's volatility rank (< 80th percentile of
  its trailing year) passed the pre-registered rules (Sharpe 0.88 vs 0.67, max DD -32% vs -55%), but its
  gain sits in 2018-2021, it trails the ungated strategy in each of 2022-2026, and a paired bootstrap gives
  only ~77% confidence: a lead, not an edge.
- A forward shadow of `xs_reversal_long_volrank80` (no orders), to see whether the gate's drawdown cut holds
  out of sample: deployed since 2026-12-22, 20:49 ET (`reversal_volrank80_shadow`). Its re-test on the corrected list failed on 2026-12-23 (+0.09 in Sharpe, 0.15 needed; journal
  2026-12-22-volatility-gate-clean-list): removed with the other shadows in the version after 2027-02-10, and no other thresholds.
- ~~The opposite direction (trade more in stress), exposure scaling, gate selection per window~~ (tested
  2026-12-19, journal 2026-12-19-vol-scaled-reversal): trading more in high volatility fails (the long-only
  champion is mostly beta in stress); target-vol scaling fails; half gross in the top fifth of volatility
  (`volrank80_half`) is a weak lead (Sharpe 0.86 / 0.90, max DD -44%); in-sample gate selection beats the
  champion only at 1x. `volrank80` gets the shadow (above); `volrank80_half` gets none (delegated decision, 2027-01-01, [roadmap](roadmap.md#next)).
- Rebalance-phase noise: the reversal's result depends on which session its 1-5-session rebalance cycle
  starts (warm-up 10 vs 300: Sharpe 0.67 vs 0.58). ~~Staggered sub-portfolios~~: falsified 2026-12-20
  (journal 2026-12-20-staggered-reversal): Sharpe 0.45, the daily re-picks churn. ~~Averaging the champion's
  results over several start dates~~: done 2026-12-21 (journal 2026-12-21-phase-averaged-champion, `wf phases`):
  Sharpe 0.68 / 0.52 at 1x / 2x; 0.43 at 1x on the corrected top-100 list (journal
  2026-12-21-champion-clean-universe); outdated since 2026-12-23, about 0.59 on prices corrected since (journal 2026-12-22-volatility-gate-clean-list).
- ~~A market-neutral reversal at volatility peaks (the literature's actual claim)~~: not run, closed 2026-12-23 by reading and arithmetic, no new return looked at. Estimated chance to clear t 2.5 after costs: 2 to 5%, at best 12% (arithmetic on the assumptions below).
  - *The long half was seen on the same days* (journal 2026-12-19-vol-scaled-reversal): with SPY's volatility in its top fifth, the losers net of the market made -2.7 bps a day after costs (95% range about -20 to +14, worked out from the table there). Always on, hedged with index funds: Sharpe 0.20. Unseen is only the short half, the winners sold short.
  - *Too few cases.* 21% of 2,043 sessions is about 430, at most 86 separate five-session holds, fewer in truth because volatile days come in clusters. For $1 long and $1 short, with a spread of 2.8 to 5.6% a hold, a gain of about 77 to 152 bps after costs reaches t 2.5 half the time; for 80% it takes about 102 to 204.
  - *What can be expected:* [Drechsler, Moreira, Savov](https://pages.stern.nyu.edu/~asavov/alexisavov/Alexi_Savov_files/DMS_Liquidity_and_Volatility.pdf) (read in part) find 20 bps per five days in the largest stocks, 2001 to 2020, and 9 bps more per point of VIX squared. That is perhaps 45 to 65 bps in such weeks (a judgement), and about 3 to 40 after spreads (16 to 32) and a high borrow fee (10, at 5% a year).
  - *It is no cover against a falling market.* In the same paper the trade loses about 20 bps when VIX squared rises by a point, and volatility risk explains its whole gain in large stocks.
  - *Not tradable here:* shorting is off and needs $2,000 of equity. There is no past borrow data, so a backtest could reject but not prove; squeezes, forced buy-ins and Rule 201 come on top.
  - *To reopen:* daily data back to 2001 with dead tickers, or a source of borrow fees and at least 80 bps a hold before costs in a sample that hasn't been used here.

- ~~One retest of the large-stock reversal, traded at 15:57~~: withdrawn 2026-12-24, before any 15:57 price was fetched for it. Nothing was registered or run.
  - *Why:* its result was largely known. The old estimate (+21 bps in three sessions, error 7.9) less 3.5 bps of cost is already a t of 2.2, on about 80% of the same days, and the bar was 1.5.
    Given that result, a rule without any merit would have passed in 24 to 41% of cases, not in 3% as on fresh data, and a true gain of 6 bps in 56 to 72% (audit). Twelve journal entries and 30 to 40 variants of this reversal came before. A fair bar would have been a t of 2.6 to 2.8.
  - *What stays:* near 15:57 the picks' quoted round trip is 3.3 bps, against 18 in the cost table: 3.4 since 2021 and 5.4 in 2020 at the study's own timing (1,320 picks on 132 random days since 2016). Price impact and slippage beyond the quote are not in it.
  - *To reopen:* only new days can judge it. At a true gain of 7 bps a trade that takes about 30 to 40 years for a t of 1.5 (80% chance, error 5.0 to 5.9).
