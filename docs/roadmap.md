# Research roadmap

What works, what waits, what runs and what failed, one line each. The results are in [`journal.md`](journal.md), the full
list of ideas (untested, tested, and dropped without a test) in [`ideas_backlog.md`](ideas_backlog.md). A name such as
`2026-12-22-options` is a file in [`research_journal/`](research_journal/).

Every idea runs under the same rules (SPEC §2): hypothesis and falsification rule written before any real-data run, 1x and 2x
costs, no holdout, every run in the registry, a journal entry even when it fails.

**Not provable so far:** for 22 studies of 2026-12-22, both passes below included, the first trial was logged 3 to 107 seconds after the time stated for the written rules, and no entry was in git before its results.
That the rules came first rests on our word. From now on the entry and its script are committed before the study runs; the studies under "Waiting" are (`2026-12-23-insider-forward` in 210cee8 and b428393, `2026-12-23-model-shadows-reading` in 39be4ef, c866a58 and 41882a8, before its first counted day; three in commit 70a1014, `2026-12-22-last-half-hour` with a dated amendment in b9b195e; `2026-12-22-insider-real-costs` and `2026-12-22-volatility-gate-clean-list` in b9b195e), and so were `2026-12-22-expiry-morning` (43114ff) and `2026-12-23-ml-small-caps` (1689f20).

**Count (2026-12-23): 71 finished studies**, 65 of them ideas put to a test and 6 measurements or corrections (marked "measured" below).
*Definition:* one file in `docs/research_journal/` is one study, however many rules it holds, and it is finished once its results are
written, so it is no longer under "Waiting" in the journal. Two more studies were shelved before any run (`2026-12-22-options-term-structure`, `2026-12-23-stocks-in-play`) and are not counted. The 11 feature-family ablations are not included.

## What works

Nothing is proven to beat SPY after costs and deflation. About 200 trials were run in the afternoon of 2026-12-22 alone, both passes below among them;
with so many, a few results at a t of about 2 are expected by luck. What comes closest:

| Idea | What was found | What is missing |
|---|---|---|
| **Month-end rebalancing** (hold the month's loser of stocks and bonds in its last sessions) | Passed on data not used to find it: Germany, Japan, Canada and Australia together since 2002, t 2.97, and 2.15 beyond the US rule (since 2016 -0.2% a year beyond it, t -0.26). **Recent years don't confirm it:** since 2016 +0.6% a year (t 0.64), without Canada -0.2% (t -0.15), Canada alone +2.7% (t 2.58) (`2026-12-22-month-end-abroad`). In the US it failed on 1980-2002 (t 1.00); on top of SPY since 2002 it scores 0.86 vs 0.66 (paired t 2.62, not blind), but the gain since 2016 is not significant (t 1.77; `2026-12-22-month-end-rebalancing`, rebuilt by a second program) | Evidence that it still pays. A shadow without orders runs since 2026-12-22; paper orders would also need changes in protected live files. It must be sold at the last close (at the next open nothing is left since 2016); an ordinary order in the last two minutes got within 0.1 bps of it on average at 122 month ends (`2026-12-22-month-end-tradable`). See "Next" |
| **Municipal closed-end funds at New Year** (sold for tax in December, back in January) | Passed its written test: +152 bps net beyond MUB over nine sessions, 19 years, t 2.19; without 2009 +91 (t 2.57), since 2020 about +56 (t 1.43). The funds are leveraged; net of that exposure the gain is not significant (t 1.58 to 1.90, without 2009 1.20 to 1.68) (`2026-12-22-forced-sellers`) | Proof: it goes to paper to collect data. Spreads are fine: 7.7 bps a side near the close, not the 20 assumed; at the open, where the paper trade buys and sells, they are likely wider and not measured. That its rule was written before any return was seen can't be proven (above). Only funds that still exist were tested; one trade a year, so the owner does not count it as a main strategy. See "Running" |
| **Less market exposure in volatile or falling markets** | Volatility and the 200-day trend roughly halve SPY's worst fall for 0.5 to 2 points less return a year. A way to size a position, not an edge (`2026-12-22-weekly-market-timing`) | A Sharpe significantly above the market's (paired t at most 1.96) |

Weak leads, none significant enough to trade:
- **Insider purchases from the open to the close:** +27 bps over SPY before costs (t 5.88), found while looking. Its test is waiting (below).
- **Yesterday's weakest sector funds, held one session:** the rebound shows before costs on unseen years and funds (t 2.95, 2.78, 0.79), but mostly in older years: country funds t 2.83 to 2017 and
  0.72 since May 2018, nine sectors t 1.50 since 2016 (an auditor's recomputation, script not in the repo). Industry funds have t 2.13 since 2016, but were part of the original finding. It breaks even at only
  0.3 to 2.9 bps a side (`2026-12-22-yesterdays-losers`). At measured spreads (mean 2.5 bps a side) the original rule fails: +10.2% a year before costs (t 3.25), -0.5% after.
  At real opening-auction prices since 2018: +13.8% before costs (t 3.07), +4.7% (t 1.06) after an estimated charge at $1,000, and weaker since June 2022
  (`2026-12-22-losers-in-the-auction`): falsified as registered. Held only until 10:00 it fails even before costs (`2026-12-22-first-half-hour`), so most of the gain lies later in the day or overnight.
  The open-to-open effect stays a lead before costs. A commission-free live account may not be allowed to use the auction at all ("Needs a human decision").
- **Hedged skew in SPY options** (sell the 0.25-delta put, buy the 0.25-delta call, shares against the delta, five sessions), weak and before costs only: +$6.93 a trade (t 3.74) with interest on
  the short sale, but +$1.20 (t 1.93; since 2020 t 0.76) without it, as in most small accounts, against $11.97 of costs (`2026-12-22-options-second-batch`): falsified as registered.
  Holding it to expiry is ruled out: nothing before costs even with the interest (`2026-12-22-hedged-skew-longer`).
- **Municipal bond trend:** t 3.85 since 2016 on four funds, nothing before. About 3.7% a year: a place for idle cash next to a strategy that waits in cash.
- **Volatility gate on the champion** (`volrank80`, or half size `volrank80_half`): Sharpe 0.88 and 0.86 vs 0.67, but the gain sits in 2018-2021, and all three were measured on the old top-100 list at one start date. Not comparable with the champion's restated 0.43; the re-test on the cleaned list is under "Waiting" (`2026-12-22-volatility-gate-clean-list`).
- **Market-relative gap-ups:** +16.3 bps a trade, Sharpe 0.56 vs SPY 0.78, no better than random entries.
- **The 15- and 30-minute models** rank stocks better than chance (15 minutes: IC t 15.5), by about as much as trading costs.

## Waiting (pre-registered or written, not run)

**HOLD: `insider-same-day` and `filing-gaps` must not run before 2027-01-01.** Their samples kept aside are the only ones that could earn a research pass (SPEC §7.2), and running them earlier uses them up. Both scripts refuse.

| Study | Note |
|---|---|
| Insider purchases, open to close (`2026-12-22-insider-same-day`) | **HOLD until 2027-01-01.** Its 1,692 events never measured from open to close are kept for one main test (10 points) in January, in a new entry and only if the check in the next line says go. The 843 events of its main sample that were never measured from open to close, but partly seen in other forms, are reported there once as a secondary figure that can't change the verdict. The versions that buy or sell in an auction may not be open to a commission-free live account (see "Needs a human decision") |
| Insider purchases at real quotes (`2026-12-22-insider-real-costs`) | The 3,100 events already seen: bought at the ask at 09:31, sold at the bid five minutes before the close. It can't pass. Closes the idea unless the mean is 17.1 bps or more after costs, both alone and less SPY, the account reaches t 3.49 and 2x costs still leave a gain. The quotes before the close are not downloaded yet. "Go" means a new entry in January with the second sample as a main test (10 points); an engine config first, because a pass from a script can't lead to a promotion |
| Overnight gaps with a non-earnings 8-K, and gaps without any filing (`2026-12-22-filing-gaps`) | **HOLD until 2027-01-01,** then possibly rule A as a main test (10 points, one attempt), only if its cost-only check leaves it open and the insider check didn't say go (the cost-only check reads no returns, so it may run before; amendment in the entry). Chance to pass about 2%. Real quotes at 09:35, sold at the close or after five sessions; one aggressive version. About 280 gap-ups a year with such a filing |
| The champion's volatility gate on the cleaned list (`2026-12-22-volatility-gate-clean-list`) | No points and can't pass: the data has been seen. **Running since 2026-12-23, 00:23 ET, result pending.** 30 runs at 1x (5,100 trials), 30 more at 2x only if 1x holds. The shadow keeps its place only with a mean Sharpe gain of 0.15 or more over 15 start dates, in at least 12 of them, above zero without any single year, and above zero at 2x |
| The day's losers in the last half hour (`2026-12-22-last-half-hour`) | No points, so it may run any time. Top 100, 15:30 to the close. Its minute bars are complete since 2026-12-23 (all 2,548 sessions). Stops for good if it earns under 5 bps before costs |
| Insider purchases on later days (`2026-12-23-insider-forward`) | One look in January 2029 at 2026-06-24 to 2028-06-30. Closed unread if `insider-real-costs` or January's main test says no |
| Do the two model shadows still rank stocks? (`2026-12-23-model-shadows-reading`) | One reading on 2028-01-10 of the 252 sessions from 2026-12-24, ranking before costs only. No claim about money, no promotion |

The downloads are running or queued since the evening of 2026-12-22 (insider purchases first). Complete data is no reason to start one of the two studies on hold.

## Running (paper and forward data, no real money)

- **Champion** `xs_reversal_long` (5-day reversal): kept as a reference, not as a candidate. Phase-averaged Sharpe 0.43 at 1x on the corrected
  top-100 list (0.68 on the original one), SPY 0.86 (about 0.84 with corrected closes and one missing dividend); even without any costs it only equals SPY (0.89 vs 0.85).
- **`orb_probe`** measures real fills, on ETFs: all 81 marketable ones so far. **`model_sleeve`** works but has made no trade in its four sessions (2026-12-17 to 22), so it measures no stock
  costs: its strongest predicted edge was 3.4 bps before costs, and an entry needs more than 4. The probe's gap to its replay (+$1,303) was mostly a fault of the replay; with the fix (deployed 2026-12-22, 22:26 ET) it is +$205, almost all of it assumed costs against paper fills ([`progress.md`](progress.md), "Paper check"). **Shadows without orders:** `overnight_shadow`, `ridge_15m_lean_shadow`, `ridge_30m_lean_shadow`.
- **`muni_new_year`** (deployed 2026-12-22): the municipal fund trade above, on the $1,000 `ALPACA_WEEK` account, in cash until its first decision. The owner decided on 2026-12-22
  that this one trade may be held longer than five sessions (it needs nine), once a year, on paper only, to collect data. The limit stays for everything else.
  It decides at the close of Thu 2026-12-24, buys at the open of Mon 2026-12-28 and sells at the open of Mon 2027-01-11. The account was checked on 2026-12-22: $1,000 in cash, no positions, no open orders, all 25 funds tradable.
  Limits and known gaps: "Municipal New Year sleeve" in [`progress.md`](progress.md).
- **Three more shadows, deployed since 2026-12-22, 20:49 ET (they count from 2026-12-23, the last from 2026-12-24):** `reversal_volrank80_shadow` (the champion, in cash while SPY is volatile), `month_end_switch_shadow` (SPY, or TLT at month end when SPY won
  the month) and `weakest_funds_shadow` (yesterday's three weakest of 16 sector and industry funds, open to open; failed after costs, about zero since June 2022). All are leads, not winners. They can't be promoted: that takes a research pass ("Next", 9), which no current shadow has. So they only collect evidence, the last one probably for years, and it can't measure what a real auction order costs.
  The owner raised the limit from 3 to 6 on 2026-12-22 (`paper.max_challengers`); all 6 places are now taken, so another shadow needs one to go.
- **Research agent:** four evenings a week (Sunday, Monday, Wednesday, Thursday), new ideas each as a pull request; Mondays audit our own best results. Its data includes mid and small caps, earnings filings and insider purchases.
  Its snapshot without later listings is deployed; first full run on 2026-12-22 checked, nothing after the cutoff found. Since 2026-12-22, 22:26 ET, it sees only its own results in a separate folder; small gaps remain
  ([`progress.md`](progress.md), last sections).
- **Collecting:** news and earnings filings every night. From Wed 2026-12-23, 21:30 ET (deployed 01:16 ET, first run not seen yet), also Alpaca's asset flags, Treasury bill rates and a sample of real spreads; recording live IEX bars and quotes is switched off, because Alpaca's history held everything recorded in the samples compared. Of the three $1,000 paper accounts, one is for the municipal fund trade; the other two stay empty.

## Next

1. **Month-end trade on paper,** to see whether the effect still exists: abroad there is nothing significant since 2016 outside Canada. Built as `month_end_switch`. No closing-auction order is needed. Its shadow runs ("Running"). Paper orders also need changes in protected live files, and either the loser alone (fits the five-session
   limit) or the owner's exemption for SPY. First possible month: January 2027.
2. **Strategies that trade often, in stocks, funds and options** (the owner's wish, 2026-12-22). They stand or fall with costs, so start where trading is cheapest. The closest so far is
   the rebound of yesterday's weakest funds (leads above), which its costs still take; its shadow is built ("Running"). In options
   nothing is close: the hedged skew (leads above) is weak even before costs.
3. **The studies under "Waiting":** the last half hour any time. The volatility gate's re-test is running. `insider-real-costs` once its quotes are there. `insider-same-day` and `filing-gaps` are on **HOLD** until 2027-01-01.
   **Plan for January's points:** the insider check, then the cost-only check; if both say stop, spend nothing and keep the reserve. If the insider check says go, insiders get their own entry and the 10 points.
   The cost-only check can't say go, only "stop" or "still open"; "still open" spends no points by itself: a new entry must first restate the chance at the measured cost and say why 10 points are worth it. On the costs and gains assumed there, no known effect has more than a 10% chance ([`ideas_backlog.md`](ideas_backlog.md), "Which known effect deserves a main test").
4. **Costs of volatile large caps.** The intraday table prices a random large cap (7.3 bps a round trip); the stocks the 30-minute model picked cost 9.8.
   The next intraday study needs a volatility column, or real quotes at its own trades.
5. **An opening multiplier per tier** in the cost table (1.0 for $100M a day and up, only for auction orders; `2026-12-22-opening-auction-cost`). Today's
   4.5 is too harsh for auctions. Not urgent: strategies are studied at the close.
6. **Champion variants:** `volrank80` has a shadow ("Running"), which goes first when a place is needed unless its re-test says otherwise ("Waiting"); `volrank80_half` only if one of the six places frees up.
7. **Decide what the model account does instead.** Its model finds nothing worth its costs, so nothing measures stock costs. Don't simply lower the bar: the signal is weaker than its costs.
8. **Build the sanity checks of retrained weights** (SPEC §9.1, §12.4) before any model trades real money. Until then the approved weights stay.
9. **The new rule against lucky results** is in use (SPEC §7.2 and §8.3, [proposal](multiple_testing_proposal.md); deployed 2026-12-22, 22:26 ET). A study names one main test and pays for it from a yearly error budget before it runs, possible from 2027-01-01.
   Only a strategy with such a pass can be promoted, after one look at its first 252 sessions since the pass. The budget aims at about 10% a year; an audit measured up to 24% with strong day-to-day correlation. Fixed after two audits, with a stricter test (t of about 3.62, 3.26 or 2.83 for 1, 3 or 10 points). It can't detect a rare large loss that nobody declared. After that: main tests for models and walk-forward runs. *Open design point:* a pass from a study script can't lead to a promotion, only one from `wf backtest --study`.
   **What to spend points on** (a calculation of 2026-12-22, no returns looked at): no present lead deserves a main test in 2027. This doesn't concern the two samples on hold (insider purchases, filing gaps). With estimates shrunk for luck, none has more than a few percent chance of passing within five years.
   One fixed combination of the leads is at best twice as good and still useless in that time: an 80% chance takes 54 to 92 years. The municipal New Year trade has 19 dates and needs 30, so no verdict before 2037.
   So for new ideas: set part of the data aside *before* looking at it. For mid and small caps that is decided: half of the companies are kept for main tests (the company reserve, SPEC §9.4; in force since 2026-12-23). Always pay 10 points as long as points aren't scarce, and never spend them just to use them up.

Why it is hard, and what follows for new ideas:
- **Large caps and ETFs are the most efficient corner of the market.** Mid and small caps should be easier, and a $1,000 account has no capacity limit, but
  nothing tried there so far passed (reversal, earnings drift, momentum, breakouts, insider purchases, buybacks, sharp moves with and without a filing, lagging small caps, a model on 31 weak signals).
  A screening of their untouched data found no idea worth testing, so that part stays closed ([`ideas_backlog.md`](ideas_backlog.md), last section).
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
| Quote features (family G) | Need months of quotes. Full-market quotes of past days can be downloaded, so nothing has to be recorded first; not built | Spread and imbalance in the 15-minute ranker |

## Needs a human decision

- **Options on single stocks around earnings** (a short iron fly over the report, top 100). Costs money: paid quotes (Alpha Vantage, about $50 for one month,
  daily bid and ask from 2008; not verified for delisted tickers), as Alpaca's option history has no quotes. Expected to fail or be marginal: published returns after
  the spread are about zero for buyers and sellers. About 3,400 events since 2016 can only detect an edge of about 3% of the straddle's price. One contract at 2%
  risk needs roughly $35,000.
- **May a live account send auction orders? Ask Alpaca, before any live step that needs them.** Alpaca's [plan page](https://alpaca.markets/elite) (read 2026-12-22) lists orders for the opening and closing auction, and IOC orders, as "Not included" in the
  commission-free plan. They are included in Smart Router: at least $30,000 net deposit and a commission, for example $0.0040 a share. The [order documentation](https://docs.alpaca.markets/docs/orders-at-alpaca) says "Yes*", contact the sales team, and "No" for
  fractional shares. Not confirmed with Alpaca. The paper account accepts such orders, so success on paper doesn't show that a live account may send them.
- **Real stock costs.** The free plan serves historical SIP quotes, so spreads are measured; real-time SIP needs a paid plan. Paper fills are simulated:
  only real orders measure price improvement, auction fills and impact.
- **Overfitting metrics.** Probability of backtest overfitting (combinatorially purged CV) next to the deflated Sharpe; the research metrics are protected.
- **Backups (known gap until set up).** Every copy of the trial registry, the paper order books and the notes is on one disk. The encrypted daily backup, its alerts and the restore are built and tested on small made-up projects (2026-12-23, SPEC §12.6), but off: the owner picks the synced folder and the password ([runbook](runbook.md), five steps). Then: one restore test with the real data, repeated every few months. Not in the backup: `data/collected/`.
- **Stored Yahoo files: delete or keep?** Yahoo's terms, as we read them, forbid building a database; the source was removed on 2026-12-23, the files are still there (list in the [backlog](ideas_backlog.md), "Yahoo's data").
- **Ask the French data library** whether its terms allow use in developing trading models. They name academic use and don't mention trading; until there is an answer, nothing new is downloaded.
- **Shorting.** Market-neutral versions (the reversal at volatility peaks, pairs) need it; it is off in this account. Alpaca asks for at least $2,000 of equity and whole shares, so it can't start with $1,000. Shorting on bad news was rejected on 2026-12-22 (see the [backlog](ideas_backlog.md)).

**Aggressive track** (same rules, its own $1,000 paper account if anything passes): open is news-catalyst gappers in small caps, with a drawdown and worst-day
limit reported alongside. Tried and failed: concentrated gap-ups, earnings mornings, QQQ momentum and breakouts at three times, selling fear, midday crashes, short trends in bitcoin and ether.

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
- 31 weak daily signals combined, mid and small caps: 4.2% a year vs 9.4% for all eligible stocks; not clearly better than models on shuffled labels (`2026-12-23-ml-small-caps`).
- 30-minute model with orders that wait at the bid: the missed orders are the winners (`2026-12-22-passive-orders`).

**Within the day and overnight**
- Opening gaps, both directions: no better than random entries (`2026-12-18-opening-gaps`); net of market or sector: one weak lead (`2026-12-18-relative-gaps`).
- First half hour predicts the last, SPY and QQQ: nothing before costs (`2026-12-21-intraday-momentum`); only on big-move days: the same (`2026-12-21-big-move-close`).
- Weak nights bought for the day: +3.9 bps before 8 of costs (`2026-12-21-tug-of-war`); strong nights held overnight: +4.8 beyond the average stock (`2026-12-21-overnight-persistence`).
- Aggressive: earnings-morning gap-ups, no better than random (`2026-12-22-intraday-aggressive`).
- Nasdaq breakouts, also at three times: level with SPY at best (`2026-12-22-nasdaq-breakout`); they lose on IWM and DIA (`2026-12-22-breakout-follow-up`).
- Yesterday's weakest funds for the first half hour: +2.2 bps a day before 5.0 of costs; aggressive (the weakest at three times): lost practically everything (`2026-12-22-first-half-hour`).
- *Shelved, not run:* opening-range breakouts in "stocks in play". The published edge is 7.9 bps a trade before costs, the quoted round trip 11.3 to 15.7 bps (`2026-12-23-stocks-in-play`).
- Bitcoin ETF only at night: 0.62 vs 0.78 (`2026-12-22-bitcoin-etf-nights`).
- One market moves first, a related one follows late: gold, chips or bonds to related funds, giants to smaller companies and a lagging crypto stock (aggressive) lost even before costs; bitcoin falls to an inverse Nasdaq fund earned +2.2 bps a trade before 5.1 of costs, not significant (`2026-12-22-lead-lag`).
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
- Bitcoin and ether held only while they trend up, three rules (aggressive): the four-week rule came closest (t 2.17, 2.39 needed; right sign in both periods and both coins), but fell deeper than a constant mix of equal exposure (-70% vs -61%), and since 2021 its Sharpe is below SPY's (0.65 vs 0.72). Undecided rather than disproved; not tracked (`2026-12-22-crypto-trend`).
- A weekly mix of stocks, Treasuries, property and gold, four rules (one aggressive, with 3x funds): lower risk, but since 2016 no better per unit of risk than SPY plus cash (0.63 to 0.67 vs 0.75); paired t at most 0.80 over the whole period. The test was too weak to prove the opposite (`2026-12-22-diversified-core`).
- SPY over the night before the monthly option settlement: nothing since 2022 (-3.4 bps net a night), and QQQ and IWM fail too; +14.6 in 2003-2021, as published. Whole period Sharpe 0.55 vs 0.68 (`2026-12-22-expiry-morning`).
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
- *Shelved, not run:* calendar and diagonal spreads. Mean costs of $13 to $40 a trade (SPY) exceed any plausible edge; an earlier calendar (P5 in `2026-12-22-options-strategies`) had already failed (`2026-12-22-options-term-structure`).
- The weak leads in one portfolio: 0.16 vs 0.76 (`2026-12-21-weak-lead-portfolio`).

**Measured, not tests**
- Costs of mid and small caps (`2026-12-21-small-cap-costs`), of the opening auction, about 5.5 bps a side in the top tier (`2026-12-22-opening-auction-cost`), and wrong vendor closes, 779 corrected (`2026-12-22-daily-closes`).
- Can cheaper trading rescue an effect that costs destroyed? No, by arithmetic on published results; no new test proposed (`2026-12-22-execution-rescue`).

Looked at and dropped without a test: see [`ideas_backlog.md`](ideas_backlog.md). Among them, on 2026-12-22, closed-end funds after a sudden widening of the discount (measured round trip 34.0 bps, limit 20), dividend changes and flows of ordinary funds.
