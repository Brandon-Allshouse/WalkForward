# Research journal

Dated entries: ablations, experiments, decisions.

## Studies

Each study (pre-registration, trials, results, decision) is a file in
[`research_journal/`](research_journal/); one item each here, newest first; [`roadmap.md`](roadmap.md) sorts them by
what came closest, waits and failed. Results are after costs unless marked gross, and end at or before the research cutoff.
Every study also has a row in the README's tables, with the same outcome.
`python -m walkforward.docs_check` finds studies missing here or there, and outcomes that differ.

**Commit before running** (since 2026-12-22): a study's entry, with its rules, and its script are committed before the study runs, so git can show that the rules came first. Earlier entries mostly can't show it: for 22 studies of 2026-12-22
the first trial was logged 3 to 107 seconds after the stated time, and no entry was in git before its results. One study is waiting: `model-shadows-second-reading`, committed with its script before its first counted day. The first attempt, `model-shadows-reading`, was committed in 39be4ef (made stricter in c866a58, its chances corrected in 41882a8), before its first counted day, and was broken by the project's own repair. `spac-trust-value` was committed in ea32bd8, before any price was fetched; it was dropped on 2026-12-24 without a run. `demotion-reference` was committed in bdf7dc0, before its run. `filing-gaps` was committed in 70a1014 and the cost-only check that closed it in 57a128d. Already run, and committed before their runs: `expiry-morning` (43114ff), `ml-small-caps` (1689f20), `dealer-gamma` (a94f17c, its coverage before any return in 34c526b), `insider-real-costs` and `volatility-gate-clean-list` (b9b195e) and `last-half-hour` (70a1014, with a dated amendment in b9b195e and its data coverage, before any return, in 0585e5e), `explained-losers` (f568c07) and `entry-0945-measured-costs` (bc5c144, its follow-up in 047ac46) and `joint-fall` (1005e14). `insider-forward` was committed in 210cee8 (tightened in b428393) before the check that closed it.

**How easily would luck pass?** A study script can compute how often a useless rule would hold the study's own bars (`walkforward/research/placebo.py`, SPEC §7.2). It needs the table of trades, so fix the bars, block length, number of shuffles and seed in the entry beforehand, and report the answer beside the result.
Blocks should be at least four times the longest hold, and every variant needs 50 of them. The answer is never a pass, and it doesn't suit lopsided results such as sold options.

**Declare the main test** (SPEC §7.2; possible from 2027-01-01). A study that wants a *research pass* holds exactly one block like this in its entry. Everything else in a study is exploration and can at most be a lead.

```yaml
main_test:
  name: my_rule_2027            # the run's name, never used before; with a config, the config's name
  rule: what is traded, in one line   # must also say so if the test's rate isn't assured for it (SPEC §7.2, "Not covered"): look-back plus holding time over a year, waits for a price, listings of hardly more than a year, a premium that changes over time
  test: daily gain over SPY after 1x costs, 2016 to 2026
  benchmark: SPY                # or cash, for a rule independent of the market; then also risk_premium, the premium it may live on. Bill interest, exposure to SPY and TLT, and what always holding the same positions would earn are never a gain (timing one fund hardly passes: SPEC §7.2)
  points: 3                     # 1, 3 or 10; more points, a lower bar
  capped_gain: false            # true for many small gains and rare large losses, such as sold options
  # largest_loss: 0.05          # then required: the largest plausible loss (not the largest seen) with everything open at once, as a share of the account
  start: 2016-01-04
  end: 2026-06-30               # not after the research cutoff
  bars: [cost_stress]           # checks that must hold too; cost_stress always
  data_seen: which related studies have looked at these data
  config: configs/strategies/my_rule_2027.yaml   # optional; needed if it may be promoted
```

1. Commit the entry (and the config). 2. A person runs `wf study register <entry's file name without .md>`: this spends the points for good. It needs git, so it runs on the Windows host, and only while no container writes the registry (as for host studies: not at minute 50,
when the agent's trials are merged, not during the 16:30 job or a retrain). 3. Run it once: `wf backtest -c <config> --study <entry>`, or a study script that ends with `Registry.record_main_run` (it passes `held`, from `holding.always_holding` with its daily positions and `gap=252`, or `flat_overnight` if nothing is ever held at a close). Every trading day between start and end needs a return (zero without a position); a sample with missing days is refused. Walk-forward runs and models can't be main tests yet.

**Keep the format:** the dashboard's Research overview page reads this file (`monitoring/dashboard_research.py`). It needs the headings "Index by type and outcome"
and "Every study", the table with outcomes as column titles, the line that starts with "Measurements", and studies written as `- date [title](file): text`, continued on lines
indented by two spaces. From the roadmap it shows the sections whose headings begin with What works, Waiting, Running, Next and Needs a human decision.

### Index by type and outcome

Search this page for a name to find its line; the file is the date plus the name. "Lead" means promising but not proven. A study with several rules stands at its best outcome.
"Failed" (or "closed" in a line below) rules out the version tested, not the category: every type stays open for new ideas.
The two passes are not proven: `month-end-abroad` isn't confirmed since 2016, and `forced-sellers` isn't significant net of the funds' leverage.

| Type | Passed its test | Lead | Failed | Waiting | Shelved, not run |
|---|---|---|---|---|---|
| Reversal (champion) | | `vol-scaled-reversal` | `regime-filters` (its lead failed the re-test `volatility-gate-clean-list`), `delayed-reversal-entry`, `sells-first-rebalance`, `staggered-reversal`, `residual-reversal`, `volume-reversal`, `reversal-overlay`, `small-cap-reversal`, `champion-at-the-close`, `volatility-gate-clean-list`, `explained-losers` | | |
| The project's models | | `cost-edge` | `lgbm-daily`, `close-horizon`, `scaled-exit-label`, `sector-relative`, `etf-intraday`, `intraday-costs`, `passive-orders`, `ml-small-caps` | `model-shadows-second-reading` | `model-shadows-reading` |
| Within the day | | `relative-gaps` | `opening-gaps`, `intraday-momentum`, `big-move-close`, `tug-of-war`, `intraday-aggressive`, `nasdaq-breakout`, `breakout-follow-up`, `six-intraday-ideas`, `first-half-hour`, `lead-lag`, `insider-real-costs`, `last-half-hour` | | `stocks-in-play`, `insider-same-day`, `insider-forward`, `filing-gaps` |
| Overnight | | | `overnight-persistence`, `bitcoin-etf-nights` | | |
| Funds, daily or weekly | | `yesterdays-losers`, `losers-in-the-auction` | `frequent-etf-rules`, `weak-close-etfs` | | |
| Stocks over days, events | | | `insider-purchases` (its lead was closed by `insider-real-costs`), `earnings-drift`, `small-cap-earnings-drift`, `expected-dates`, `short-term-momentum`, `range-breakout`, `buyback-announcements`, `frequent-stock-rules` | | `dropped-ideas` (five at once), `spac-trust-value` |
| Calendar, flows, timing | `month-end-abroad` (not confirmed since 2016), `forced-sellers` | `seven-flow-ideas`, `flow-follow-ups`, `weekly-market-timing` (only lowers risk) | `month-end-rebalancing`, `month-end-tradable`, `calendar-effects`, `ten-odd-ideas`, `combined-effects`, `diversified-core`, `crypto-trend`, `expiry-morning`, `joint-fall` | | |
| Options | | `options-second-batch` (hedged skew, weak, before costs) | `options`, `options-strategies`, `options-to-expiry`, `options-third-batch`, `weekend-spread-to-expiry`, `hedged-skew-longer`, `dealer-gamma` | | `options-term-structure` |
| Combinations | | | `weak-lead-portfolio` | | |
| Several types at once | | | | | `forward-rules` |

Measurements, not tests: `phase-averaged-champion`, `champion-clean-universe`, `small-cap-costs`, `opening-auction-cost`, `daily-closes`, `execution-rescue`, `entry-0945-measured-costs`, `demotion-reference`, `audit-month-end-and-municipal`, `audit-15-minute-ranking`.

Checks, neither studies nor trials, so not counted: [the main results recomputed by a second program](research_journal/checks/2026-12-30-recomputation-main-results.md) (2026-12-30): the headline figures agree, no verdict changes, two figures of the audit of 2026-12-28 corrected (one of them by 1 bp).

### Every study

**Waiting or running** (rules written, no result yet). One: a fixed reading of later days in January 2028.
- 2026-12-25 [do the two models still rank stocks? Second attempt](research_journal/2026-12-25-model-shadows-second-reading.md): both frozen models run once on 2028-01-10, by a frozen commit, over the 252 sessions from
  2026-12-29. Ranking before costs, t of at least 2.0 each, no claim about money. It follows the first attempt (under "Shelved"), by the project's own decision; there is no third.

**Shelved, not run** (ruled out by its costs or by a failed check of its data, or closed by another study's result, before any return was looked at; the second one was broken by the project's own repair; neither waiting nor finished):
- 2026-12-27 [which rules should be fixed now and followed on new days?](research_journal/2026-12-27-forward-rules.md): none. If half of the published gain is real, no known rule has an 80% chance to show it within three years. Reading and arithmetic, no trials.
  The exception for near misses is stricter: at least 2.2 times the yearly swing, after all real costs. The entry says what must hold before a rule may be fixed later.
- 2026-12-23 [do the two model shadows still rank stocks?](research_journal/2026-12-23-model-shadows-reading.md): Broken by the project's own repair after 1 of 252 sessions. Its rule counts that as decayed: no figure, both shadows stopped. It says nothing about the models.
  Missing dividends had to be added, which changes predictions by at most 0.00005. The second attempt is under "Waiting"; no trials.
- 2026-12-23 [do SPAC shares reach their trust value before the right to redeem ends?](research_journal/2026-12-23-spac-trust-value.md): votes and payouts of SPACs from 2016 to June 2026, read from SEC filings. Dropped on 2026-12-24 before the test, not falsified: 8 of 100 trust values were read too high (5 allowed),
  and without the interest added here, the gain needed (about 0.29% a trade) is about twice the one expected. No quote was fetched, no trials; whether the gap closes stays unanswered.
- 2026-12-23 [five ideas dropped after counting](research_journal/2026-12-23-dropped-ideas.md): earnings gaps with and without a filing, several insiders buying within ten sessions, dividend increases from the ex-date, a cost column by volatility for the intraday models,
  and the 15-minute model in the last half hour. Expected gains are below the costs or too small to be seen; no trials, no new return looked at.
- 2026-12-22 [overnight gaps with and without a filing](research_journal/2026-12-22-filing-gaps.md): closed on its costs, no return computed, no trials. Rule A (gap-ups with a non-earnings 8-K, bought at 09:35) costs 29.9 bps a round trip, measured on all 2,832 events; above 15 meant stop.
  Large companies alone cost 13.3, but picking them now is choosing after the fact and needs a new entry with its own sample.
- 2026-12-23 [insider purchases on later days](research_journal/2026-12-23-insider-forward.md): closed unread by its own first condition, because `insider-real-costs` said stop. There is no look in January 2029.
- 2026-12-22 [insider purchases, open to close](research_journal/2026-12-22-insider-same-day.md): closed for the same reason. Its second sample of 1,692 events stays unmeasured and gets no main test in January.
- 2026-12-23 [opening-range breakouts in "stocks in play"](research_journal/2026-12-23-stocks-in-play.md): a published day trade in the 20 stocks with the most unusual opening volume. Closed without a run on measured cost, no trials: published edge 7.9 bps a trade
  before costs (derived from the paper), quoted round trip 11.3 bps counted kindly and 15.7 with most trades stopped early. A spread filter doesn't rescue it. Reopened only if the project's own small orders there cost under 2 to 3 bps a round trip.
- 2026-12-22 [trades between option expiries](research_journal/2026-12-22-options-term-structure.md): two calendar spreads and a diagonal (aggressive) on index funds. The mean costs of $13 to $40 a trade (SPY) exceed
  any plausible edge, and an earlier calendar (P5 in `options-strategies`) had already failed. Reopened only if whole calendars really trade at about a third of the quoted cost.

**Finished:**

- 2026-12-31 [audit of the 15-minute model's ranking](research_journal/2026-12-31-audit-15-minute-ranking.md): measured, four runs (50 trials). Real but overstated: scored between real trades, the same predictions keep about 54% of the IC (0.011 instead of 0.020; computed in review, after the fixed rule was applied); a model trained on those prices keeps 39% (0.008, the fixed comparison).
  The published Sharpe of 0.57 at 4 bps depends on the stock list. No verdict changes; the reading of January 2028 uses the overstated measure, and its entry now says so.
- 2026-12-28 [audit of the two passes](research_journal/2026-12-28-audit-month-end-and-municipal.md): measured, two runs, no verdict changes, no lookahead found. The month-end shadow doesn't run the study's rule unchanged: by an estimate, selling SPY every five sessions costs about 0.8 of the roughly 1.2 points a year by which the switch would have beaten SPY since May 2016
  (at 4 bps a side: Sharpe 0.73 against 0.89, 7.0% a year at 2x costs). The municipal pass is lost at 26.6 bps a side; at 2x costs its t is 1.6. The paper trade differs from the study in four ways; how it is measured is fixed in the entry. Neither study can be reproduced from the registry.
- 2026-12-24 [stocks, Treasuries and gold all fall on one day](research_journal/2026-12-24-joint-fall.md): falsified, an own idea of the project explored once, three runs. All three bought near that close and held one session: +1.4 bps a trade before costs (t 0.18; 67 trades), where about 30 were needed; -6.6 after 8 bps of costs.
  Days on which SPY fell but not all three did were no worse (+6.1 a trade before costs, t 1.5). Sharpe -0.27, at 2x costs -0.60, SPY 0.89.
- 2026-12-24 [the champion's demotion reference when sales are counted first](research_journal/2026-12-24-demotion-reference.md): measured, one run, no new test of the strategy. The loss at which the champion is demoted lies 2.6 to 4.9 points lower than with today's reference
  (after 63 sessions -21.2% instead of -17.6%), so a demotion by that floor becomes less likely; the 15% limit stays. To be used only with `buy_after_sells`, which was decided against on 2026-12-28, so it isn't in use. Sharpe 0.69 against SPY's 0.89 (0.52 at 2x costs), and no better than random entries.
- 2026-12-23 [the reversal without losers that fell on results](research_journal/2026-12-23-explained-losers.md): falsified. Passing over losers whose company had just reported changes the top-100 reversal by +0.29 bps a day (t 0.51), negative in the earlier half;
  a placebo that uses the filing of 20 sessions earlier gains as much (+0.30). Sharpe 0.40 against 0.38 without the filter and SPY's 0.89; at 2x costs all lose.
- 2026-12-23 [the leaderboard's first place, the reversal bought at 09:45, at measured costs](research_journal/2026-12-23-entry-0945-measured-costs.md): the lead doesn't stand. On the corrected list and over three start dates its Sharpe is 0.86 on the leaderboard's sessions, not 0.99 (SPY 1.14), and 0.57 since July 2020 (SPY 1.01; 0.25 at 2x).
  09:45 beats the open by 1.38 bps a day (t 2.04), but only because the table charges the open more: at the same flat spread +0.53 (t 0.77). Before all costs, order size included, it would be about +0.87 (t about 1.3; worked out, not measured).
- 2026-12-23 [the last half hour when option dealers are short](research_journal/2026-12-23-dealer-gamma.md): closed. SPY from 15:30 to 15:59 in the day's direction, after negative dealer gamma: +0.80 bps before costs (t 0.80), -1.20 after; purchases alone -2.37.
  The slope on the day's move is 1.8% (95% range -1.6 to 5.2), so the published 6.63% is ruled out for these funds and years. QQQ +1.90 and IWM +0.91 before 2 bps of costs.
- 2026-12-22 [the champion's volatility gate on the cleaned list](research_journal/2026-12-22-volatility-gate-clean-list.md): fails at 1x over 15 start dates. The Sharpe gain is +0.09 (0.15 needed), at 10 of 15 starts (12 needed), and gone without 2021. With the gate 0.69, without 0.59, SPY 0.85.
  The shadow is the first to go when its place is needed. Found on the way: **the champion's reference of 0.43 is outdated, on corrected data it is about 0.59.** Never compare 0.69 with 0.43.
- 2026-12-22 [the day's losers in the last half hour](research_journal/2026-12-22-last-half-hour.md): both versions falsified, finished for good. The ten worst of the top 100 rose 1.6 bps from 15:30 to the close (5 needed) and cost 5.8; after costs -4.2 bps a day (t -4.43).
  They beat the average large stock by 1.8 bps (t 3.10), a third of the costs. The two worst (aggressive): 0.7 before costs. 2024 lost and early 2026 gained strongly; nothing can be picked from that.
- 2026-12-22 [insider purchases at real quotes](research_journal/2026-12-22-insider-real-costs.md): stop, the idea is closed. 3,100 events already seen, bought at the ask at 09:31 and sold at the bid before the close: 31.7 bps before costs, 28.3 of costs, 3.4 left and
  1.1 more than SPY (17.1 needed; t 0.27, 3.49 needed). Buying at 09:35 or 09:45 loses. No main test in January.
- 2026-12-23 [a ranking model in mid and small caps](research_journal/2026-12-23-ml-small-caps.md): falsified, eight of nine conditions failed. 31 weak daily signals combined, 20 names, on the half of the companies that isn't reserved, 2018-2026: 4.2% a year
  after costs against 9.4% for all eligible stocks and 15.2% for SPY; daily gain over the eligible stocks +0.13 bps (t 0.04). Four of ten models on shuffled labels did better before costs. No second version on these companies.
- 2026-12-22 [can cheaper trading rescue an effect that costs destroyed?](research_journal/2026-12-22-execution-rescue.md): measured, a desk study from published results, no trials. No: few effects before costs survive a correction for about 250 rules
  tried, and no well-measured one would be significant at a cost that can be expected. Insider purchases from open to close were the one still open; closed since by `insider-real-costs`. Alpaca's plan page doesn't include auction orders in the commission-free plan.
- 2026-12-22 [the night before the monthly option settlement](research_journal/2026-12-22-expiry-morning.md): falsified: nothing since 2022 (-3.4 bps net a night, 53 nights), and QQQ and IWM fail too. SPY from the last close before the third Friday to that morning's
  opening auction earned +14.6 in 2003-2021, the years of the paper that found it. Whole period: Sharpe 0.55 against SPY's 0.68; the t (2.27, 2.5 needed) depends on a setting and doesn't carry the verdict.
- 2026-12-22 [following the short trend in bitcoin and ether](research_journal/2026-12-22-crypto-trend.md): aggressive; all three rules falsified. Owning bitcoin only while above its price of four weeks earlier earned 21.8% a year more than a constant
  mix with the same average exposure (t 2.17, 2.39 needed), with the right sign in both periods and both coins. But it fell deeper than that mix (-70% against -61%), and since 2021 its gain is not significant (t 1.05) and its Sharpe
  is below SPY's (0.65 vs 0.72). The 20-day average (t 2.22) misses more conditions, one week earns nothing. Mostly years before a bitcoin fund existed. Undecided rather than disproved; not a lead, not tracked.
- 2026-12-22 [one market moves first, a related one follows late](research_journal/2026-12-22-lead-lag.md): all four rules falsified. Gold, chips or bonds to a related fund (-2.7 bps a trade before costs), funds of giants to
  funds of smaller companies (-6.6) and a lagging crypto stock (aggressive, -13.5) lost even before costs. Bitcoin falls, then an inverse Nasdaq fund: +2.2 before costs, not significant, -2.8 after (t -0.52).
- 2026-12-22 [a weekly mix of stocks, Treasuries, property and gold](research_journal/2026-12-22-diversified-core.md): all four rules falsified, no lead. Sharpe in excess of T-bills 0.55 (equal), 0.67 (inverse volatility)
  and 0.58 (trend) against SPY's 0.55 since 2005, paired t at most 0.80 (2.5 needed); trend with 3x funds (aggressive) 0.73 against 0.83 since 2009. Since 2016 every rule is below SPY. Inverse volatility and trend rest on gold (0.46 and 0.39 without its gain). The falls were smaller
  (trend -13%, SPY and cash at equal risk -24%), for less return. Too weak a test to prove that diversifying doesn't help.
- 2026-12-22 [five stock rules that trade often](research_journal/2026-12-22-frequent-stock-rules.md): all five falsified. Sharp falls without a filing (+14.8 bps a trade beyond the control
  before costs, t 1.39) and lagging small caps (+17.8, t 1.06) stay positive after costs but can't be told from chance and don't beat their SPY exposure: weak hints, not leads. Rises on filings,
  filings by noon and the leveraged-fund close (aggressive) earn nothing.
- 2026-12-22 [buyback announcements away from earnings](research_journal/2026-12-22-buyback-announcements.md): falsified. 415 events, bought at the close after the filing, five sessions: -11 bps
  beyond the control before costs, net t -0.85. The stocks rise 1.4% on the announcement day itself and nothing follows. An edge below about 50 bps would not have been seen.
- 2026-12-22 [one account switching between published calendar effects](research_journal/2026-12-22-combined-effects.md): falsified. In five other countries it earned less than the
  index (5.5% against 6.7% a year since 1989); beyond its market exposure +3.4% (t 3.29), but only t 1.27 since 2007 (needed 1.65). All five positive, Japan and Australia not significant. US: t 0.75, nothing in the second half. Aggressive (UPRO): fell 59%, less profit per unit of risk than SPY.
  The switching account is finished as an idea; the month-end trade was not part of it.
- 2026-12-22 [the hedged skew held to expiry](research_journal/2026-12-22-hedged-skew-longer.md): falsified. Nothing before costs (-$0.66 a trade, t -0.11): the gain is only in the first five sessions
  (+$1.36 a session, mostly interest on the short sale), then about zero or negative. A longer hold is ruled out; the five-session version in `options-second-batch` stays a weak lead before costs.
- 2026-12-22 [five more index option rules](research_journal/2026-12-22-options-second-batch.md): all five falsified. **A weak lead before costs:** the hedged skew (sell the 0.25-delta put, buy
  the 0.25-delta call, shares against the delta, five sessions) earns +$6.93 a trade (t 3.74), but without interest on the short sale, which small accounts usually aren't paid, +$1.20 (t 1.93; since 2020 t 0.76) against $11.97 of costs. Selling only in fear is market
  exposure, straddles before Fed statements lose the spread, the trend call spread (aggressive) keeps nothing after costs, and crash insurance with puts is worse than owning less SPY.
- 2026-12-22 [weekend put spreads held to expiry](research_journal/2026-12-22-weekend-spread-to-expiry.md): both rules falsified. Costs fell to $4.02 a trade, but the spread earns nothing before
  them (t 0.01); a single put +$3.37 after costs (t 0.28), worst trade -$1,103. The weekend idea is finished with end-of-day fills.
- 2026-12-22 [a third batch of option rules](research_journal/2026-12-22-options-third-batch.md): all five falsified. Put spreads sold over weekends only, +$3.06 a trade
  (t 2.60, bar 3.07) against $6.39 of costs; followed up in `weekend-spread-to-expiry`. Options dear or cheap against a forecast or another fund: nothing before costs.
  Call spreads after a fall and calls after fear (aggressive) earned only what SPY's rise explains.
- 2026-12-22 [yesterday's weakest funds, first half hour only](research_journal/2026-12-22-first-half-hour.md): falsified, both versions. Bought in the opening auction, sold at 10:00:
  +2.2 bps a day before costs (t 1.50), -2.8 after. Aggressive (the weakest one at three times): -24 bps a day, lost practically everything. Most of the open-to-open gain lies later.
- 2026-12-22 [yesterday's weakest funds in the opening auction](research_journal/2026-12-22-losers-in-the-auction.md): **falsified as registered, still a lead.** At real auction
  prices since 2018 the rebound is there before costs (+13.8% a year, t 3.07), but after the registered charge at $1,000 only +4.7% (t 1.06; 2x -4.3%). Weaker since June 2022. The charge is a formula, not measured.
- 2026-12-22 [options held to expiry](research_journal/2026-12-22-options-to-expiry.md): put spread, one-night condor, weekly covered call and iron fly (aggressive), one to five
  sessions, 2008-2025. All falsified: almost no premium even before costs. The put spread wins 82% of its trades and still loses; Sharpe 0.00, -0.51, 0.54, -2.88 vs SPY 0.56.
- 2026-12-22 [yesterday's weakest sector funds](research_journal/2026-12-22-yesterdays-losers.md): **fails after costs, still a lead.** Their one-day rebound shows before costs on unseen years
  and funds (t 2.95, 2.78, 0.79), but mostly in older years (country funds t 2.83 to 2017, 0.72 since May 2018; nine sectors t 1.50 since 2016; an auditor's recomputation, script not in the repo). It breaks even at only 0.3 to 2.9 bps a side, and in the nine large sector
  funds is over within half an hour of the open (not once the industry funds are included). At measured
  spreads (mean 2.5 bps a side) the original rule falls from +10.2% a year (t 3.25) to -0.5%. Followed up at opening-auction prices in `losers-in-the-auction`.
- 2026-12-22 [eight daily and weekly rules on liquid funds](research_journal/2026-12-22-frequent-etf-rules.md): none passes. Only yesterday's losers earn something in both periods
  before costs. The aggressive one (the best of seven wild funds) fell 97% and 89%.
- 2026-12-22 [two trades against forced sellers](research_journal/2026-12-22-forced-sellers.md): municipal closed-end funds at New Year **pass** (one of about 200 trials that afternoon): +152 bps net beyond MUB over
  nine sessions, 19 years, t 2.19 (without 2009 +91, t 2.57; since 2020 +56, t 1.43). The funds are
  leveraged; net of that not significant (t 1.58 to 1.90; without 2009 1.20 to 1.68). Only funds that still exist. Real spreads measured
  afterwards: 7.7 bps a side, not the 20 assumed. Threshold rebalancing fails (0.74 vs 0.67, paired t 0.65).
- 2026-12-22 [six intraday ideas on funds](research_journal/2026-12-22-six-intraday-ideas.md): none passes (bond auctions, month-end last hour, panic openings, lagging and leading sectors, midday crash).
- 2026-12-22 [the month-end trade at opens only](research_journal/2026-12-22-month-end-tradable.md): not good enough for paper. Holding only the loser meets its written rule by a hair (t 2.17),
  but since 2016 nothing is left (t 0.64). The sale at the month's last close is what pays (an ordinary order in the
  last two minutes gets that price within 0.1 bps on average, 122 month ends); the versions with SPY otherwise and at three times fail.
- 2026-12-22 [stocks before expected earnings and dividend dates](research_journal/2026-12-22-expected-dates.md): falsified on the 100 largest. At most 7 bps gross a trade against 12 bps of costs.
- 2026-12-22 [three flow ideas on unused data](research_journal/2026-12-22-flow-follow-ups.md): all fail. The winner's payback and bonds at month end don't hold abroad; the municipal
  bond trend is strong since 2016 (t 3.85 on other funds; without 2020 and 2022 t 1.43) but absent before. A lead for idle cash only.
- 2026-12-22 [seven flow ideas](research_journal/2026-12-22-seven-flow-ideas.md): one passes the two-period screen, the trend in municipal bonds (t 2.79, 3.42). Betting on calm
  with SVXY missed losing 84% in one night by a hair.
- 2026-12-22 [the breakout on other funds and on top of SPY](research_journal/2026-12-22-breakout-follow-up.md): fails. It loses on IWM and DIA (t -2.73) and adds
  return but no significant Sharpe to SPY (0.98 vs 0.89, paired t 0.58). Closed.
- 2026-12-22 [Nasdaq breakouts during the day](research_journal/2026-12-22-nasdaq-breakout.md): falsified against SPY (0.78, three times 0.91, vs 0.89), though it earns 3.4% a
  year beyond QQQ's own day (t 2.53).
- 2026-12-22 [a bitcoin ETF only overnight](research_journal/2026-12-22-bitcoin-etf-nights.md): falsified. Nights beat days by far, net t only 1.45, Sharpe 0.62 vs 0.78.
- 2026-12-22 [month-end rebalancing abroad](research_journal/2026-12-22-month-end-abroad.md): **passes on the whole period, not confirmed since 2016.** In Germany, Japan, Canada and Australia the month's laggard of
  stocks and bonds gains in the last sessions too: +2.4% a year beyond holding both, t 2.97; 2.15 beyond the US rule. But since 2016 +0.6%
  (t 0.64), without Canada -0.2% (t -0.15), Canada alone +2.7% (t 2.58). One of about 200 trials that afternoon. Not on paper: needs a shadow stage and changes in protected live files.
- 2026-12-22 [month-end rebalancing, US](research_journal/2026-12-22-month-end-rebalancing.md): falsified by its own rule (1980-2002: t 1.00). On top of SPY since 2002 it
  scores 0.86 vs 0.66 (paired t 2.62), on days the screen had already seen. Nine placebo dates in the month show nothing.
- 2026-12-22 [ten unusual timing ideas](research_journal/2026-12-22-ten-odd-ideas.md): none works both before and since 2016. Buying fear stopped paying; gold at
  night and bond auctions don't survive costs or time; month-end rebalancing misses by a little.
- 2026-12-22 [weekly market timing](research_journal/2026-12-22-weekly-market-timing.md): the US market since 1927 and SPY since 2000, held by volatility,
  by 200-day trend, or by trend at 2x. None beats the market (Sharpe 0.54 / 0.58 / 0.55 vs 0.45, paired t at most 1.96). The first two pass as "only lowers
  risk": on SPY a worst fall of -25% and -24% against -55%, for 2.1 (volatility) and 0.6 (trend) points less return a year.
- 2026-12-22 [index funds after a weak close](research_journal/2026-12-22-weak-close-etfs.md): falsified. Sharpe 0.63 vs SPY 0.89; nothing beyond its
  market exposure (intercept t 0.11).
- 2026-12-22 [company insiders buying their own stock](research_journal/2026-12-22-insider-purchases.md): 5,414 purchases of $100,000 or more in mid and
  small caps, bought at the first close after the filing, held five sessions. Falsified: +3.7 bps over similar stocks before 17.7 bps of costs (net t -0.54).
  The rise is in the next opening price (+112 bps). Open to close +27 bps over SPY before costs (t 5.88); at real quotes almost nothing is left (`insider-real-costs`).
- 2026-12-22 [seven index option strategies](research_journal/2026-12-22-options-strategies.md): 18 years of real end-of-day quotes on SPY, QQQ and
  IWM. All falsified: the best, a put spread sold at 45 days and closed at 21, has Sharpe 0.49 vs SPY 0.56 and adds nothing beyond SPY (t -0.42).
  The premium before costs was real in 2008-2013 (t 3.6) and is zero since. These seven failed; the second and third
  batches, both listed above, failed too.
- 2026-12-22 [orders that wait, for the 30-minute model](research_journal/2026-12-22-passive-orders.md): its 2,477 signals bought with a limit at the
  real SIP bid. Falsified: +0.1 bps a signal (SE 4.0), Sharpe 0.01 vs SPY 0.80; market orders at real quotes -1.7 bps. 85% fill, but the filled ones move +0.8
  bps and the missed ones +50.7. The real round trip was 9.8 bps, not the 7.3 charged. Even free fills at the midpoint give 0.75.
- 2026-12-22 [selling short-dated options](research_journal/2026-12-22-options.md): Cboe's weekly put-selling index against SPY 2006-2026, and 524 real
  SPY put spreads from 2024, five sessions. Falsified: Sharpe 0.26 vs 0.55 (paired t -2.47) and 0.35 / -0.12 at 1x / 2x vs 1.06; without market
  exposure -$2.7 a trade before costs [-13.5, +8.1]. $1,000 is too small (one $5 spread risks half of it). Not pursued.
- 2026-12-22 [what the opening auction costs](research_journal/2026-12-22-opening-auction-cost.md): a measurement. A $10,000 order in the auction of a
  top-100 stock costs about 5.5 bps a side by rule, not the 27 charged; a day order filled at the first quotes, as the paper champion sends it, about 15.
  The champion's signal at the open restates to 0.63 / 0.37 at 6 bps, 0.25 / -0.40 at 15, and 0.89 with no costs at all, vs SPY 0.85: no cost makes it a winner.
- 2026-12-22 [wrong daily closes](research_journal/2026-12-22-daily-closes.md): 1,164 of 3.98 million cached closes are over 30 bps from the official price,
  half of them on four days of March 2020. 779 confirmed by two sources are corrected on read. No verdict changes.
- 2026-12-22 [short-term momentum in mid caps](research_journal/2026-12-22-short-term-momentum.md): last month's winners with unusually
  heavy trading, held six sessions, close to close (`short_term_momentum`). Falsified: Sharpe 0.05 / -0.14 at 1x / 2x vs SPY 0.86, paired
  t -2.84; the picks did worse than the average mid cap before costs (-14 bps a hold, t -1.13).
- 2026-12-22 [first close above a one-year range in mid caps](research_journal/2026-12-22-range-breakout.md): held six sessions
  (`range_breakout`). Falsified: Sharpe -0.17 / -0.44 vs SPY 0.86, paired t -2.85, -15 bps a hold against the average mid cap (t -1.23).
- 2026-12-22 [the lean 30-minute model at measured costs](research_journal/2026-12-22-intraday-costs.md): costs by stock and time of day
  (`configs/costs/us_stocks_intraday.yaml`, 7,320 more quote windows), $1,000 cash account. Falsified: 8.1 bps gross against 7.3 charged, Sharpe 0.08 /
  -0.60 vs SPY 0.80, paired t -1.20. The picks do beat random stocks and random times: a real signal the size of its costs.
- 2026-12-22 [aggressive intraday experiment](research_journal/2026-12-22-intraday-aggressive.md): earnings-morning gap-ups, two 48% positions
  on $1,000 (`earnings_gap_go`). Falsified: +2.6% / -8.8% in total over 2021-08 to 2026-06 at 1x / 2x (SPY +77.8%), max drawdown -21.3%, no better than random
  entries on the same mornings.
- 2026-12-22 [the champion's signal at the close](research_journal/2026-12-22-champion-at-the-close.md): the top 100,
  filled at the next close (`xs_reversal_moc`) against the next opening auction, at measured costs. Not a
  winner: close 0.48 / 0.05, open -0.30 / -1.49 at 1x / 2x vs SPY 0.85. The close is better by 10.9 bps a day (t 8.80) only because the open is charged
  4.5 times the spread; at the same spread there is no difference (t -0.18). The real cost of the opening auction decides whether the
  paper champion can work.
- 2026-12-21 [post-earnings drift in mid and small caps](research_journal/2026-12-21-small-cap-earnings-drift.md): the
  top-100 study's events, bought and sold at the close, hold 4 sessions (`earnings_drift_moc`; primary: mid caps).
  Falsified: mid 0.16 / -0.05, small -0.02 / -0.43 at 1x / 2x vs SPY 0.85; excess over the average name -0.6 bps (t -0.06) and
  +9.6 bps (t 1.42).
- 2026-12-21 [reversal in mid and small caps](research_journal/2026-12-21-small-cap-reversal.md): the champion's signal,
  staggered, on ranks 101-500 and 501-1500, at the close and at the open (primary: mid caps at the close).
  Falsified: Sharpe -0.00 / -0.36 (mid) and -0.11 / -0.70 (small) at the close, worse at the open, vs SPY 0.85. Without costs the
  picks beat the average name by only 3.0 bps (t 0.25) and 7.7 bps (t 0.68).
- 2026-12-21 [trading costs for mid and small caps](research_journal/2026-12-21-small-cap-costs.md): a measurement, no
  trials. 6,795 windows of historical SIP quotes (free plan), 1,027 symbols. Half-spread a side to charge at $10 and up (75th
  percentile): 6 bps at $100M+ a day, 9 at $50-100M, 12 at $25-50M, 18 at $10-25M, 41 at $1-5M. Large-cap round trip, quoted
  median: 11.7 bps at 09:31, 5.0 at 09:50, 2.0-2.9 from midday (assumed: 8). 09:31 costs 4.1x the rest of the day. Start
  small caps at $25-100M a day. Daily-bar spread estimators (EDGE, Abdi-Ranaldo) are not usable.
- 2026-12-21 [the champion on a cleaned top-100 universe](research_journal/2026-12-21-champion-clean-universe.md): its
  rules on `us_broad:large` (no duplicate renamed tickers, dead tickers settled), a correction to the reference, not a
  candidate. **Phase-averaged Sharpe 0.43 at 1x (0.68 on the old list), max drawdown -54%, SPY 0.86: the new
  reference.** *(Outdated since 2026-12-23: about 0.59 on data corrected since, `volatility-gate-clean-list`.)* Same signal; nearly all of the gap is in windows where the parameter choice differed.
- 2026-12-21 [portfolio of the weak leads](research_journal/2026-12-21-weak-lead-portfolio.md): vol-gated reversal,
  market-relative gaps, 30-minute model and index-ETF overnight at causal equal-risk weights, unlevered, from stored
  walk-forward returns (2021-11..2026-06). Falsified: Sharpe 0.16 / -0.85 at 1x / 2x vs SPY 0.76, paired t -1.57;
  without the overnight sleeve 0.84 / 0.60 (t 0.18). Correlations at most 0.36. Trial count 22,979.
- 2026-12-21 [overnight persistence](research_journal/2026-12-21-overnight-persistence.md): the tug of war's other leg,
  buy the 10 strongest trailing-21-session overnight names at the close and sell at the next open (variant: keep them
  while in the top 20). Falsified: +10.0 bps a night gross, of which only +4.8 (t 2.17) over the average eligible name, Sharpe
  0.32 / -0.47 at 1x / 2x (variant 0.61 / 0.47, beta 1.09, excess t 0.65) vs SPY 0.86, random entry not beaten. New
  `overnight_persistence`. Trial count 23,115.
- 2026-12-21 [overnight-intraday tug of war](research_journal/2026-12-21-tug-of-war.md): rank the universe on the
  trailing 21-session overnight return, buy the 10 weakest at the open and sell at the close (variant: also short
  the 10 strongest). Falsified: +3.9 / +2.0 bps a trade gross, Sharpe -0.37 / -1.03 at 1x and -1.06 / -2.42 at 2x vs
  SPY 0.86, random entry not beaten, IC +0.008 (out-of-sample t 1.89). The overnight leg persists (IC t 4.2): an
  untested lead. New `overnight_reversal`. Trial count 22,711.
- 2026-12-21 [end-of-day momentum on big-move days](research_journal/2026-12-21-big-move-close.md): SPY and QQQ,
  15:30 -> 15:59 in the day's direction when the move exceeds 1 trailing 20-session sigma, long only and
  long/short. Falsified: +0.35 / -0.19 bps a trade gross (t 0.2 / -0.1), Sharpe -1.49 / -1.85 at 1x and -2.89 / -3.54
  at 2x vs SPY 0.86, below random entry. New `big_move_momentum`.
- 2026-12-21 [intraday momentum on SPY/QQQ](research_journal/2026-12-21-intraday-momentum.md): trade the last
  half hour (15:30 -> 15:59) in the direction of the first (previous close -> 10:00), long only and long/short,
  50% per ETF. Falsified: -0.6 / -0.4 bps a trade gross, -8.7 / -8.5 net at 8 bps, Sharpe -3.59 / -4.36 vs SPY
  0.86, below random entry. Pearson r +0.06 (t 3.9) out of sample but a tail effect (Newey-West t 1.2, rank IC
  < 0, sign right 49.5%). New `intraday_momentum`. Trial count 22,371.
- 2026-12-21 [calendar effects on SPY](research_journal/2026-12-21-calendar-effects.md): turn of month (-1..+3),
  pre-holiday, pre-FOMC (close to 13:55; dates from federalreserve.gov), SPY minute bars, cash otherwise.
  Falsified: Sharpe 0.40 / 0.32 / 0.55 at 1x (0.27 / 0.00 / 0.23 at 2x) vs SPY 0.84, none beats random entry;
  the 50% SPY + 50% windows overlays 0.81 / 0.86 / 0.88 (best paired t 1.21). New `calendar_window`,
  `configs/calendar/fomc_statements.yaml`.
- 2026-12-21 [phase-averaged champion](research_journal/2026-12-21-phase-averaged-champion.md): the champion
  walk-forward at 15 pre-registered warm-ups (10-24 sessions: every rebalance phase of holds 3 and 5 once), 1x
  and 2x, combined with the new `wf phases` (equal-weight book of the phases' daily returns). **New reference:
  Sharpe 0.68 at 1x, 0.52 at 2x** (mean single phase 0.59 / 0.45) vs SPY 0.86; single phases range 0.27-0.88
  (1x) and -0.01-0.74 (2x). The stored 0.67 / 0.71 was a lucky phase at 2x. Trial count 22,031.
- 2026-12-21 [post-earnings drift](research_journal/2026-12-21-earnings-drift.md): buy the day after an 8-K
  earnings filing whose reaction beat SPY by 3%+ (first 8-K per ticker per quarter, intraday filings excluded,
  point-in-time `EarningsStore` read), hold 5 (variant 3) sessions, `earnings_drift`. Falsified: Sharpe 0.38 /
  0.30 (hold 3: 0.45 / 0.34) at 1x / 2x vs SPY 0.86, paired t -1.24 (-1.00); +38 bps a trade net but no better
  than random entries into the same names (44th / 84th percentile, 95th needed). Rerun
  2026-12-22 with 12 tickers' filings corrected: still falsified (0.37 / 0.44 at 1x).
- 2026-12-21 [volume-conditioned reversal](research_journal/2026-12-21-volume-reversal.md): the champion
  skipping losers whose lookback volume is above 2x (alternative 1.5x) their trailing 60-session median,
  refilled to 10 names (`xs_reversal_volume`). Falsified: Sharpe 0.36 / 0.27 and 0.46 / 0.41 at 1x / 2x vs the
  champion rerun's 0.65 / 0.41 (paired t -1.00 / -0.68); skipped names not worse out of sample (per-rebalance
  t -1.05 / -0.49; pooled, the 2x-volume losers did better). Trial count 16,795.
- 2026-12-21 [residual reversal](research_journal/2026-12-21-residual-reversal.md): the champion ranked on the
  return net of 60-session beta x SPY (variant: x the sector SPDR, static map), `xs_reversal_residual`, vs the
  champion rerun at the same 80-session warm-up. Falsified: Sharpe 0.69 / 0.56 (market) and 0.59 / 0.52
  (sector) vs 0.65 / 0.41 at 1x / 2x, paired t 0.16 / -0.21 at 1x; beta 1.11-1.13, not lower (a long-only
  basket keeps the market's beta whatever it ranks on). The champion rerun itself drops to 0.41 at 2x (warm-up
  phase noise again).
- 2026-12-21 [reversal as an SPY complement](research_journal/2026-12-21-reversal-overlay.md): 50/50 SPY and
  champion (analysis), SPY plus a beta-hedged half reversal (analysis), and a tradable 50% sector-SPDR sleeve
  plus the reversal (`xs_reversal_blend`, engine). Falsified: Sharpe 0.81 / 0.77 / 0.82 at 1x and 0.84 / 0.82 /
  0.59 at 2x vs SPY 0.86, every vol-matched paired t negative. The reversal has beta 1.1 to SPY: a levered
  market bet, not a diversifier.
- 2026-12-21 [lean intraday ranker on the core ETFs](research_journal/2026-12-21-etf-intraday.md): ridge
  15m / 30m lean on the 15 core ETFs at a pre-registered 4 bps round trip (measured spreads and fills).
  Falsified: IC +0.021 (t 9.9) but 9 trades, Sharpe -0.34 / -0.35 at 1x / 2x (30m: -0.48 / -0.70) vs SPY
  0.80; the top prediction decile earns < 1 bp gross. Trial count 15,095.
- 2026-12-20 [staggered reversal](research_journal/2026-12-20-staggered-reversal.md): the champion's signal as
  `hold_sessions` overlapping sub-portfolios, one re-picked each session (`xs_reversal_staggered`). Falsified:
  Sharpe 0.45 / 0.30 at 1x / 2x vs SPY 0.86 and the champion's 0.67; the daily re-picks churn.
- 2026-12-20 [hold-to-close ranking](research_journal/2026-12-20-close-horizon.md): the lean 15-minute
  families on the to-the-close label. Falsified: IC -0.002 (all families -0.001), Sharpe -0.41 / -0.93 at
  1x / 2x (all families -0.77 / -1.35); the 15-minute ranking is gone by the close.
- 2026-12-20 [scaled-exit label](research_journal/2026-12-20-scaled-exit-label.md): ridge on the mean of
  the 15- and 30-minute net labels (half out at each). Falsified: IC +0.0166, 18 trades, Sharpe 0.08 / 0.02
  at 1x / 2x vs ridge_30m_lean's 0.34 / 0.24; wins on the cost curve only at 3 bps.
- 2026-12-20 [sector-relative returns](research_journal/2026-12-20-sector-relative.md): family J (stock
  minus its sector ETF) on the lean ranker. Mostly falsified: +0.0009 IC at 15m (t 2.4; Sharpe 0.16 / 0.05
  vs 0.10 / 0.01 on 26 vs 20 trades), but at 30m Sharpe 0.04 / -0.07 vs 0.29 / 0.19. No candidate.
- 2026-12-19 [sells-first rebalance](research_journal/2026-12-19-sells-first-rebalance.md): the champion runs
  ~70% invested because a rebalance's buys were checked against gross before its sells fill. New opt-in
  `portfolio.net_pending_sells` (engine) and `risk.net_pending_sells` (paper), default off (versions unchanged;
  default path reproduces exactly). Invested at rebalances 0.75 -> 0.92, but walk-forward Sharpe falls
  (0.55 vs 0.67 at 1x, 0.50 vs 0.71 at 2x; paired t -0.23 / -0.67): falsified. Post hoc at fixed 3/3:
  0.69 vs 0.48 (t 1.72), a lead only. Both flags stay off. Trial count 14,156.
- 2026-12-19 [vol-scaled reversal](research_journal/2026-12-19-vol-scaled-reversal.md): 5 exposure-scaling
  variants and in-sample gate selection on the champion, 16 walk-forward runs at 1x and 2x. Trading more in
  high volatility fails (Sharpe 0.37-0.64 vs 0.67; in the top vol fifth the champion is mostly beta);
  half gross in the top fifth is a weak lead (0.86 / 0.90, max DD -44%, bootstrap P 0.23); gate selection
  per window beats it at 1x only. A warm-up-only control moves the Sharpe by 0.1-0.25. Trial count 13,626.
- 2026-12-19 [delayed reversal entry](research_journal/2026-12-19-delayed-reversal-entry.md): the champion's
  picks bought at 09:45 instead of the opening auction, with and without a 15/30-minute model skip, in a new
  minute-aware harness (`intraday_entry:`; open entry reproduces the daily run exactly). 09:45 lifts Sharpe
  0.54 -> 0.99 but paired t 1.70 (< 2), mostly from exposure (the open rebalance runs ~70% invested); without
  hold 5 the gain is t 0.63. Model skips lose to plain 09:45. All falsified; trial count 12,571.
- 2026-12-18 [regime filters](research_journal/2026-12-18-regime-filters.md): 8 fixed risk-on gates
  (`gated_<strategy>`) on the champion and ORB, 36 walk-forward runs at 1x and 2x costs. At normal costs 6 of 8 lower the
  reversal's Sharpe, at 2x 7 of 8 (market breadth: 0.74 vs 0.67, then 0.45 vs 0.71); 7 of 8 fail and none rescues ORB. Only `volrank80` passed (Sharpe 0.88 vs 0.67, max DD -32% vs -55%),
  weakly: the gain sits in 2018-2021, bootstrap P(no gain) 0.23. The Hurst trade-state filter carries no
  information on ORB (t 0.9). No champion change. Trial count 7,597.
- 2026-12-18 [relative gaps](research_journal/2026-12-18-relative-gaps.md): gap-and-go on gaps net of the
  market's or the sector's gap. Primary (sector-relative) falsified: Sharpe 0.35 vs raw 0.39. Market-relative
  (0.56, +16.3 bps a trade) and beta-adjusted (0.55) miss SPY (0.78) and random entries: a weak lead at most.
  The aggressive track (50% x 2) fails: +18.9% vs SPY +77.7%, max DD -35%. Trial count 5,831.
- 2026-12-18 [opening gaps](research_journal/2026-12-18-opening-gaps.md): the opening scan and two long-only
  rules. Gap-and-go: +9.6 bps a trade, Sharpe 0.39 vs SPY 0.78, no better than random entries on gap days.
  Gap reversal loses before costs (gap-downs continue). Falsified. Trial count 1,913.
- 2026-12-17 [LightGBM on daily labels](research_journal/2026-12-17-lgbm-daily.md): out-of-sample IC
  negative (3d -0.005, 5d -0.014); the Sharpe is market beta. Falsified; these models were dropped.
- 2026-12-17 [cost edge](research_journal/2026-12-17-cost-edge.md): keeping more of the 15-minute edge. The
  30-minute label keeps more at 6-8 bps (Sharpe 0.34 vs 0.10 at 8 bps), less at 2-4; long-short helps only at
  ~2 bps; the model as an overlay on ORB doesn't help; 60 minutes is too long. Nothing beats SPY; led to the
  `ridge_30m_lean_shadow` challenger. Trial count 1,345.

## Ablations

Appended by `wf features ablate`.

- 2026-12-16 09:26 UTC: ablation (ridge_15m.yaml): family A (price_action): DROP; Sharpe at 1.5x costs -0.23 with vs 0.61 without; IC +0.0153 vs +0.0091 [ridge_15m-20261216-092230-7eeb745e / ridge_15m-noa-20261216-092656-42370a7d]

- 2026-12-16 09:38 UTC: ablation (ridge_15m.yaml): family B (trend): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.76 without; IC +0.0153 vs +0.0166 [ridge_15m-20261216-093254-7eeb745e / ridge_15m-nob-20261216-093806-10b4bfbb]

- 2026-12-16 09:49 UTC: ablation (ridge_15m.yaml): family C (momentum): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.46 without; IC +0.0153 vs +0.0157 [ridge_15m-20261216-094402-7eeb745e / ridge_15m-noc-20261216-094927-59ad0ad9]

- 2026-12-16 10:00 UTC: ablation (ridge_15m.yaml): family D (mean_reversion): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.39 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-095524-7eeb745e / ridge_15m-nod-20261216-100050-7cd1981f]

- 2026-12-16 10:11 UTC: ablation (ridge_15m.yaml): family E (volatility): DROP; Sharpe at 1.5x costs -0.23 with vs 0.01 without; IC +0.0153 vs +0.0159 [ridge_15m-20261216-100647-7eeb745e / ridge_15m-noe-20261216-101158-6b0ffb43]

- 2026-12-16 10:23 UTC: ablation (ridge_15m.yaml): family F (volume_flow): DROP; Sharpe at 1.5x costs -0.23 with vs -0.16 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-101753-7eeb745e / ridge_15m-nof-20261216-102307-0c2c31d8]

- 2026-12-16 10:33 UTC: ablation (ridge_15m.yaml): family H (relative): DROP; Sharpe at 1.5x costs -0.23 with vs 0.22 without; IC +0.0153 vs +0.0093 [ridge_15m-20261216-102904-7eeb745e / ridge_15m-noh-20261216-103353-3cfcdae1]

- 2026-12-16 10:45 UTC: ablation (ridge_15m.yaml): family I (regime): DROP; Sharpe at 1.5x costs -0.23 with vs -0.09 without; IC +0.0153 vs +0.0148 [ridge_15m-20261216-103949-7eeb745e / ridge_15m-noi-20261216-104514-6083272e]

- 2026-12-16 10:56 UTC: ablation (ridge_15m.yaml): family M (calendar): DROP; Sharpe at 1.5x costs -0.23 with vs -0.12 without; IC +0.0153 vs +0.0154 [ridge_15m-20261216-105111-7eeb745e / ridge_15m-nom-20261216-105639-cf7a44d8]

- 2026-12-16 10:58 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family A (price_action): KEEP by paired IC (trades 77/3, Sharpe needs 100); IC gain +0.0063 (t +7.8); Sharpe at 1.5x -0.23 with vs 0.61 without; IC +0.0153 vs +0.0091 [ridge_15m-20261216-092230-7eeb745e / ridge_15m-noa-20261216-092656-42370a7d]

- 2026-12-16 10:58 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family B (trend): DROP by paired IC (trades 77/81, Sharpe needs 100); IC gain -0.0012 (t -3.7); Sharpe at 1.5x -0.23 with vs -0.76 without; IC +0.0153 vs +0.0166 [ridge_15m-20261216-093254-7eeb745e / ridge_15m-nob-20261216-093806-10b4bfbb]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family C (momentum): DROP by paired IC (trades 77/53, Sharpe needs 100); IC gain -0.0004 (t -1.3); Sharpe at 1.5x -0.23 with vs -0.46 without; IC +0.0153 vs +0.0157 [ridge_15m-20261216-094402-7eeb745e / ridge_15m-noc-20261216-094927-59ad0ad9]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family D (mean_reversion): DROP by paired IC (trades 77/66, Sharpe needs 100); IC gain -0.0005 (t -2.0); Sharpe at 1.5x -0.23 with vs -0.39 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-095524-7eeb745e / ridge_15m-nod-20261216-100050-7cd1981f]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family E (volatility): DROP by paired IC (trades 77/61, Sharpe needs 100); IC gain -0.0005 (t -1.7); Sharpe at 1.5x -0.23 with vs 0.01 without; IC +0.0153 vs +0.0159 [ridge_15m-20261216-100647-7eeb745e / ridge_15m-noe-20261216-101158-6b0ffb43]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family F (volume_flow): DROP by paired IC (trades 77/78, Sharpe needs 100); IC gain -0.0005 (t -2.9); Sharpe at 1.5x -0.23 with vs -0.16 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-101753-7eeb745e / ridge_15m-nof-20261216-102307-0c2c31d8]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family H (relative): KEEP by paired IC (trades 77/52, Sharpe needs 100); IC gain +0.0060 (t +10.9); Sharpe at 1.5x -0.23 with vs 0.22 without; IC +0.0153 vs +0.0093 [ridge_15m-20261216-102904-7eeb745e / ridge_15m-noh-20261216-103353-3cfcdae1]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family I (regime): KEEP by paired IC (trades 77/54, Sharpe needs 100); IC gain +0.0005 (t +2.3); Sharpe at 1.5x -0.23 with vs -0.09 without; IC +0.0153 vs +0.0148 [ridge_15m-20261216-103949-7eeb745e / ridge_15m-noi-20261216-104514-6083272e]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family M (calendar): DROP by paired IC (trades 77/67, Sharpe needs 100); IC gain -0.0000 (t -0.6); Sharpe at 1.5x -0.23 with vs -0.12 without; IC +0.0153 vs +0.0154 [ridge_15m-20261216-105111-7eeb745e / ridge_15m-nom-20261216-105639-cf7a44d8]

- 2026-12-21 01:54 UTC: ablation (ridge_15m_lean_j.yaml): family J (cross_asset): KEEP by paired IC (trades 26/20, Sharpe needs 100); IC gain +0.0009 (t +2.4); Sharpe at 1.5x 0.10 with vs 0.05 without; IC +0.0202 vs +0.0192 [ridge_15m_lean_j-20261221-015049-7a233021 / ridge_15m_lean_j-noj-20261221-015441-e61b5eeb]

- 2026-12-21 02:15 UTC: ablation (ridge_30m_lean_j.yaml): family J (cross_asset): DROP by Sharpe at 1.5x costs; IC gain +0.0008 (t +1.8); Sharpe at 1.5x -0.01 with vs 0.24 without; IC +0.0126 vs +0.0118 [ridge_30m_lean_j-20261221-021134-f6296ef1 / ridge_30m_lean_j-noj-20261221-021516-2441f66e]
