# Research roadmap

What works, what waits, what runs and what failed, one line each. The results are in [`journal.md`](journal.md), the full
list of ideas (untested, tested, and dropped without a test) in [`ideas_backlog.md`](ideas_backlog.md). A name such as
`2026-12-22-options` is a file in [`research_journal/`](research_journal/).

Every idea runs under the same rules (SPEC §2): hypothesis and falsification rule written before any real-data run, 1x and 2x
costs, no holdout, every run in the registry, a journal entry even when it fails.

**Count (2026-12-22): 65 finished studies**, 60 of them ideas put to a test and 5 measurements or corrections (marked "measured" below).
*Definition:* one file in `docs/research_journal/` is one study, however many rules it holds, and it is finished once its results are
written, so it is no longer under "Waiting" in the journal. The 11 feature-family ablations are not included.

## What works

Nothing is proven to beat SPY after costs and deflation. About 200 trials were run in the afternoon of 2026-12-22 alone, both passes below among them;
with so many, a few results at a t of about 2 are expected by luck. What comes closest:

| Idea | What was found | What is missing |
|---|---|---|
| **Month-end rebalancing** (hold the month's loser of stocks and bonds in its last sessions) | Passed on data not used to find it: Germany, Japan, Canada and Australia together since 2002, t 2.97, and 2.15 beyond the US rule. **Recent years don't confirm it:** since 2016 +0.6% a year (t 0.64), without Canada -0.2% (t -0.15), Canada alone +2.7% (t 2.58) (`2026-12-22-month-end-abroad`). In the US it failed on 1980-2002 (t 1.00); on top of SPY since 2002 it scores 0.86 vs 0.66 (paired t 2.62, not blind), but the gain since 2016 is not significant (t 1.77; `2026-12-22-month-end-rebalancing`, rebuilt by a second program) | Evidence that it still pays. For paper: a shadow stage and changes in protected live files. It must be sold at the last close (at the next open nothing is left since 2016); an ordinary order in the last two minutes got within 0.1 bps of it on average at 122 month ends (`2026-12-22-month-end-tradable`). See "Next" |
| **Municipal closed-end funds at New Year** (sold for tax in December, back in January) | Passed its written test: +152 bps net beyond MUB over nine sessions, 19 years, t 2.19; without 2009 +91 (t 2.57), since 2020 about +56 (t 1.43). The funds are leveraged; net of that exposure the gain is not significant (t 1.58 to 1.90, without 2009 1.20 to 1.68) (`2026-12-22-forced-sellers`) | Proof: it goes to paper to collect data. Spreads are fine: 7.7 bps a side near the close, not the 20 assumed; at the open, where the paper trade buys and sells, they are likely wider and not measured. Only funds that still exist were tested; one trade a year, so the owner does not count it as a main strategy. See "Waiting" |
| **Less market exposure in volatile or falling markets** | Volatility and the 200-day trend roughly halve SPY's worst fall for 0.5 to 2 points less return a year. A way to size a position, not an edge (`2026-12-22-weekly-market-timing`) | A Sharpe significantly above the market's (paired t at most 1.96) |

Weak leads, none significant enough to trade:
- **Insider purchases from the open to the close:** +27 bps over SPY before costs (t 5.88), found while looking. Its test is waiting (below).
- **Yesterday's weakest sector funds, held one session:** the rebound shows before costs on unseen years and funds (t 2.95, 2.78, 0.79), but mostly in older years: country funds t 2.83 to 2017 and
  0.72 since May 2018, nine sectors t 1.50 since 2016 (an auditor's recomputation, script not in the repo). Industry funds have t 2.13 since 2016, but were part of the original finding. It breaks even at only
  0.3 to 2.9 bps a side (`2026-12-22-yesterdays-losers`). At measured spreads (mean 2.5 bps a side) the original rule fails: +10.2% a year before costs (t 3.25), -0.5% after.
  At real opening-auction prices since 2018: +13.8% before costs (t 3.07), +4.7% (t 1.06) after an estimated charge at $1,000, and weaker since June 2022
  (`2026-12-22-losers-in-the-auction`): falsified as registered. Held only until 10:00 it fails even before costs (`2026-12-22-first-half-hour`), so most of the gain lies later in the day or overnight.
  The open-to-open effect stays a lead before costs.
- **Hedged skew in SPY options** (sell the 0.25-delta put, buy the 0.25-delta call, shares against the delta, five sessions), weak and before costs only: +$6.93 a trade (t 3.74) with interest on
  the short sale, but +$1.20 (t 1.93; since 2020 t 0.76) without it, as in most small accounts, against $11.97 of costs (`2026-12-22-options-second-batch`): falsified as registered.
  Holding it to expiry is ruled out: nothing before costs even with the interest (`2026-12-22-hedged-skew-longer`).
- **Municipal bond trend:** t 3.85 since 2016 on four funds, nothing before. About 3.7% a year: a place for idle cash next to a strategy that waits in cash.
- **Volatility gate on the champion** (`volrank80`, or half size `volrank80_half`): Sharpe 0.88 and 0.86 vs 0.67, but the gain sits in 2018-2021.
- **Market-relative gap-ups:** +16.3 bps a trade, Sharpe 0.56 vs SPY 0.78, no better than random entries.
- **The 15- and 30-minute models** rank stocks better than chance (15 minutes: IC t 15.5), by about as much as trading costs.

## Waiting (pre-registered or written, not run)

| Study | Note |
|---|---|
| Insider purchases, open to close (`2026-12-22-insider-same-day`) | Real quotes and auction prices, matched controls, a second sample |
| Overnight gaps with a non-earnings 8-K, and gaps without any filing (`2026-12-22-filing-gaps`) | Real quotes at 09:35, sold at the close or after five sessions; one aggressive version. About 280 gap-ups a year with such a filing. Runs late on 2026-12-22 |
| One market moves first, a related one follows late (`2026-12-22-lead-lag`) | Four rules within the day: gold to miners and similar pairs, big funds to small ones, bitcoin to an inverse Nasdaq fund, a crypto stock (aggressive). Runs on the evening of 2026-12-22, after its download |
| The day's losers in the last half hour (`2026-12-22-last-half-hour`) | Top 100, 15:30 to the close; needs market-wide minute bars first. Stops for good if it earns under 5 bps before costs |

**Approved for paper, built, waiting for merge and deployment:** the municipal fund trade above (sleeve `muni_new_year`, on the $1,000 `ALPACA_WEEK` account). The owner decided on 2026-12-22
that this one trade may be held longer than five sessions (it needs nine), once a year, on paper only, to collect data. The limit stays for everything else.
It decides at the close of Thu 2026-12-24, buys at the open of Mon 2026-12-28 and sells at the open of Mon 2027-01-11.
**It must be merged, deployed and checked before Thu 2026-12-24, 16:20 ET.** Limits and known gaps: "Municipal New Year sleeve" in [`progress.md`](progress.md).

## Running (paper and forward data, no real money)

- **Champion** `xs_reversal_long` (5-day reversal): kept as a reference, not as a candidate. Phase-averaged Sharpe 0.43 at 1x on the corrected
  top-100 list (0.68 on the original one), SPY 0.86; even without any costs it only equals SPY (0.89 vs 0.85).
- **`orb_probe`** measures real fills, on ETFs: all 81 marketable ones so far. **`model_sleeve`** works but has made no trade in its four sessions (2026-12-17 to 22), so it measures no stock
  costs: its strongest predicted edge was 3.4 bps before costs, and an entry needs more than 4. **Shadows without orders:** `overnight_shadow`, `ridge_15m_lean_shadow`, `ridge_30m_lean_shadow`.
- **Collecting:** live quotes, news and earnings filings every night. Of the three $1,000 paper accounts, one is for the municipal fund trade (not deployed yet); the other two stay empty.

## Next

1. **Month-end trade on paper,** to see whether the effect still exists: abroad there is nothing significant since 2016 outside Canada. Built as `month_end_switch`. No closing-auction order is needed. First it needs a shadow stage, changes in protected live files, and either the loser alone (fits the five-session
   limit) or the owner's exemption for SPY. First possible month: January 2027.
2. **Strategies that trade often, in stocks, funds and options** (the owner's wish, 2026-12-22). They stand or fall with costs, so start where trading is cheapest. The closest so far is
   the rebound of yesterday's weakest funds (leads above), which its costs still take. In options
   nothing is close: the hedged skew (leads above) is weak even before costs.
3. **The studies under "Waiting".**
4. **Costs of volatile large caps.** The intraday table prices a random large cap (7.3 bps a round trip); the stocks the 30-minute model picked cost 9.8.
   The next intraday study needs a volatility column, or real quotes at its own trades.
5. **An opening multiplier per tier** in the cost table (1.0 for $100M a day and up, only for auction orders; `2026-12-22-opening-auction-cost`). Today's
   4.5 is too harsh for auctions. Not urgent: strategies are studied at the close.
6. **Champion variants worth a shadow** if a challenger slot frees up: `volrank80` or `volrank80_half`.
7. **Decide what the model account does instead.** Its model finds nothing worth its costs, so nothing measures stock costs. Don't simply lower the bar: the signal is weaker than its costs.
8. **Build the sanity checks of retrained weights** (SPEC §9.1, §12.4) before any model trades real money. Until then the approved weights stay.

Why it is hard, and what follows for new ideas:
- **Large caps and ETFs are the most efficient corner of the market.** Mid and small caps should be easier, and a $1,000 account has no capacity limit, but
  nothing tried there so far passed (reversal, earnings drift, momentum, breakouts, insider purchases, buybacks, sharp moves with and without a filing, lagging small caps).
- **Most tests reshuffle the same prices and volumes.** New edges need new information (news, earnings, events) or someone who must trade at a known time.
- **A strategy alone against SPY in a strong bull market is a hard test.** Weak uncorrelated leads combined, or an overlay on SPY, are fairer.
- **Costs.** Older backtests charge an assumed 8 bps a round trip, newer ones a measured table. Large caps: 11.7 bps at 09:31, 5.0 at 09:50, 2.0-2.9 from midday
  (quoted medians); core ETFs 1.0-1.7.

## Builds that would open new tests

| Item | State | First test |
|---|---|---|
| Mid and small-cap universe with delisted names | Built (`us_broad:mid`, `us_broad:small`; [`broad_universe.md`](broad_universe.md)), costs measured, vanishing tickers settled by the engine. Minute bars not fetched | Done, all falsified |
| Earnings filings (SEC 8-K) | Built for the top 100 (`data/earnings/`: Item 2.02 from 2004-08, Item 12 from 2003-07) and for mid and small caps ([`earnings_coverage.md`](earnings_coverage.md): 98.6% of live and 97.2% of delisted domestic member months have a recent filing). Refreshed nightly; 12 wrong mappings (XOM and 11 more) fixed | Drift: falsified. Open: explained against unexplained gaps |
| News | Built (`wf news fetch`), but its history starts 2026-04-29, about 7 weeks before the research cutoff | News counts, once a year has accumulated |
| Point-in-time sectors, XLC and XLRE bars | Needs a dated source of sectors and two more ETF histories | The sector-relative studies again, without today's map |
| Quote features from the collector (family G) | Needs months of recorded quotes | Spread and imbalance in the 15-minute ranker |

## Needs a human decision

- **Options on single stocks around earnings** (a short iron fly over the report, top 100). Costs money: paid quotes (Alpha Vantage, about $50 for one month,
  daily bid and ask from 2008; not verified for delisted tickers), as Alpaca's option history has no quotes. Expected to fail or be marginal: published returns after
  the spread are about zero for buyers and sellers. About 3,400 events since 2016 can only detect an edge of about 3% of the straddle's price. One contract at 2%
  risk needs roughly $35,000.
- **Real stock costs.** The free plan serves historical SIP quotes, so spreads are measured; real-time SIP needs a paid plan. Paper fills are simulated:
  only real orders measure price improvement, auction fills and impact.
- **More forward shadows.** The challenger cap is 3; shadows place no orders, so a higher cap would let more leads build evidence.
- **Overfitting metrics.** Probability of backtest overfitting (combinatorially purged CV) next to the deflated Sharpe; the research metrics are protected.
- **Shorting.** Market-neutral versions (the reversal at volatility peaks, pairs) need it; it is off in this account.

**Aggressive track** (same rules, its own $1,000 paper account if anything passes): open is news-catalyst gappers in small caps, with a drawdown and worst-day
limit reported alongside. Tried and failed: concentrated gap-ups, earnings mornings, QQQ momentum and breakouts at three times, selling fear, midday crashes.

## What failed

**No category is closed.** A failure rules out the version tested, not its type, options included. The owner's decision (2026-12-22): testing goes on everywhere until
something wins. New versions need a new idea and their own written rule, and every try counts as a trial.

One line each; "measured" is not a test of an idea. Numbers are Sharpe at 1x costs unless noted; SPY is 0.76 to 0.90 depending on the years.

**The reversal (champion) and its variants**
- Regime gates: 7 of 8 lower it, one weak lead (`2026-12-18-regime-filters`).
- Bought at 09:45 instead of the open: 0.99 vs 0.54, but t 1.70 and mostly more money invested (`2026-12-19-delayed-reversal-entry`).
- Sells before buys: 0.55 vs 0.67 (`2026-12-19-sells-first-rebalance`).
- Scaled by volatility: trading more in stress fails (`2026-12-19-vol-scaled-reversal`).
- Staggered: 0.45, too much turnover (`2026-12-20-staggered-reversal`).
- Net of the market or the sector: no better than the plain one, t 0.16 (`2026-12-21-residual-reversal`).
- Without losers on heavy volume: 0.36 and 0.46 vs 0.65 (`2026-12-21-volume-reversal`).
- Next to SPY: a market bet with beta 1.1, not a diversifier (`2026-12-21-reversal-overlay`).
- In mid and small caps: no signal even without costs (`2026-12-21-small-cap-reversal`).
- At the close or at the open, at measured costs: 0.48 and -0.30 (`2026-12-22-champion-at-the-close`).
- *Measured:* its reference over 15 start dates (`2026-12-21-phase-averaged-champion`), and on the corrected list (`2026-12-21-champion-clean-universe`).

**Models**
- 30-minute label, long-short, overlay on breakouts: keeps more at 8 bps (0.34 vs 0.10), below SPY (`2026-12-17-cost-edge`).
- LightGBM on daily labels: no signal (`2026-12-17-lgbm-daily`).
- Held to the close: the ranking is gone by then (`2026-12-20-close-horizon`).
- Half out at 15 and half at 30 minutes: 0.08 (`2026-12-20-scaled-exit-label`).
- Sector-relative features: a tiny gain in ranking, none in trading (`2026-12-20-sector-relative`).
- On ETFs: under 1 bp before costs (`2026-12-21-etf-intraday`).
- 30-minute model at measured costs: earns 8.1 bps, pays 7.3 (`2026-12-22-intraday-costs`).
- 30-minute model with orders that wait at the bid: the missed orders are the winners (`2026-12-22-passive-orders`).

**Within the day and overnight**
- Opening gaps, both directions: no better than random entries (`2026-12-18-opening-gaps`); net of market or sector: one weak lead (`2026-12-18-relative-gaps`).
- First half hour predicts the last, SPY and QQQ: nothing before costs (`2026-12-21-intraday-momentum`); only on big-move days: the same (`2026-12-21-big-move-close`).
- Weak nights bought for the day: +3.9 bps before 8 of costs (`2026-12-21-tug-of-war`); strong nights held overnight: +4.8 beyond the average stock (`2026-12-21-overnight-persistence`).
- Aggressive: earnings-morning gap-ups, no better than random (`2026-12-22-intraday-aggressive`).
- Nasdaq breakouts, also at three times: level with SPY at best (`2026-12-22-nasdaq-breakout`); they lose on IWM and DIA (`2026-12-22-breakout-follow-up`).
- Yesterday's weakest funds for the first half hour: +2.2 bps a day before 5.0 of costs; aggressive (the weakest at three times): lost practically everything (`2026-12-22-first-half-hour`).
- Bitcoin ETF only at night: 0.62 vs 0.78 (`2026-12-22-bitcoin-etf-nights`).
- Bond auctions, month-end last hour, panic openings, lagging and leading sectors, midday crash: none close (`2026-12-22-six-intraday-ideas`).

**Events and stocks over days**
- After earnings, top 100: 0.38, and still falsified with 12 tickers' filings corrected (`2026-12-21-earnings-drift`); mid and small caps: 0.16 and -0.02 (`2026-12-21-small-cap-earnings-drift`).
- Before expected earnings and dividend dates: at most 7 bps before 12 of costs (`2026-12-22-expected-dates`).
- Five stock rules that trade often: sharp falls without a filing (+14.8 bps a trade beyond the control before costs, t 1.39) and lagging small caps (+17.8, t 1.06) are weak hints, not leads; rises on filings, filings by noon and the leveraged-fund close (aggressive) earn nothing (`2026-12-22-frequent-stock-rules`).
- Buyback announcements over five sessions: -11 bps beyond the control before costs, net t -0.85; the rise is on the announcement day itself (`2026-12-22-buyback-announcements`).
- Insider purchases over five sessions: the rise is over by the first close (`2026-12-22-insider-purchases`).
- Mid caps over six sessions: momentum 0.05 (`2026-12-22-short-term-momentum`), first close above a one-year range -0.17 (`2026-12-22-range-breakout`).

**Calendar, flows and market timing**
- Turn of the month, before holidays, before Fed statements: 0.32 to 0.55 vs 0.84 (`2026-12-21-calendar-effects`).
- One account switching between published calendar effects: in five other countries it earned less than the index (5.5% against 6.7% a year); beyond its market exposure +3.4% (t 3.29), faded since 2007 (t 1.27; Japan and Australia not significant), nothing left in the US; at three times it fell 59%. Finished as an idea; month-end rebalancing was not part of it (`2026-12-22-combined-effects`).
- Ten unusual timing ideas (rebalancing, fear, flight to safety, Tuesday, option week, bond auctions, moon, gold at night, industries): none works before and since 2016 (`2026-12-22-ten-odd-ideas`).
- Seven flow ideas (payback, bonds at month end, laggards, home or abroad, junk and municipal bond trend, selling fear): only the municipal trend passed the screen (`2026-12-22-seven-flow-ideas`), then failed on other funds before 2016 (`2026-12-22-flow-follow-ups`).
- Threshold rebalancing between SPY and TLT: 0.74 vs 0.67, paired t 0.65, below SPY since 2016 (`2026-12-22-forced-sellers`).
- Eight daily and weekly rules on country, sector, bond and commodity funds: none passes; the aggressive one fell 97% and 89% (`2026-12-22-frequent-etf-rules`).
- Index funds after a weak close: 0.63 vs 0.89, only market exposure (`2026-12-22-weak-close-etfs`).

**Options and combinations**
- Selling short-dated options: the market's direction, no premium (`2026-12-22-options`).
- Seven index option strategies, 2008-2025: no premium even before costs since 2014 (`2026-12-22-options-strategies`).
- Four rules held to expiry over one to five sessions: almost no premium even before costs; the put spread wins 82% of its trades and still loses (`2026-12-22-options-to-expiry`).
- Second batch: stormy put spreads and trend call spreads (aggressive) earn no more than SPY's exposure explains, straddles before Fed statements lose the spread, crash insurance is worse than owning less SPY; the hedged skew is a weak lead before costs (above; `2026-12-22-options-second-batch`).
- Third batch: options dear or cheap against a forecast or another fund earn nothing before costs; call spreads after a fall and calls after fear (aggressive) only what SPY's rise explains; weekend put spreads +$3.06 a trade before $6.39 of costs (`2026-12-22-options-third-batch`).
- Weekend put spreads held to expiry, to pay the spread once: nothing before costs, t 0.01; a single put +$3.37 after costs, t 0.28. Finished with end-of-day fills (`2026-12-22-weekend-spread-to-expiry`).
- The hedged skew held to expiry: nothing before costs, t -0.11; the gain is only in the first five sessions (`2026-12-22-hedged-skew-longer`).
- The weak leads in one portfolio: 0.16 vs 0.76 (`2026-12-21-weak-lead-portfolio`).

**Measured, not tests**
- Costs of mid and small caps (`2026-12-21-small-cap-costs`), of the opening auction, about 5.5 bps a side in the top tier (`2026-12-22-opening-auction-cost`), and wrong vendor closes, 779 corrected (`2026-12-22-daily-closes`).

Looked at and dropped without a test: see [`ideas_backlog.md`](ideas_backlog.md).
