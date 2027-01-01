# Ideas: what to build or repair

Data and engineering, the steps before the first real $1,000, and the reviews of nine and of twelve areas, with the demotion rule and a ranking of ideas. All idea pages: [ideas backlog](ideas_backlog.md#contents).

## Data and engineering, open (audit and efficiency review of 2026-12-22)

### Still open

- **Special dividends before 2020:** those of US companies aren't marked as special in the stored corporate actions (Costco's of 2017-05-08 is stored as an ordinary one).
- **Histories that start after a bankruptcy** (HTZ, GTX, NE, SDRL, RAD, UPL): look for more, and for a source of the missing years (`docs/broad_universe.md`, bias 4).
- **The research agent's snapshot:** the leak of later listings is fixed (deployed; first full run on 2026-12-22 checked, nothing after the cutoff found). Still open: reused tickers whose earlier company the vendor overwrote (SUPN, PARA, ECHO), files in the agent's clone of the repo that
  tell of later events, and band membership decided with later listings (`docs/progress_archive.md`, "Accuracy audit").
- **Main tests:** models and walk-forward runs can't be main tests yet, so neither can lead to a promotion. The error budget aims at about 10% a year, but an audit measured more with day-to-day correlation and with rare large losses; fixed after two audits. A rare large loss that nobody declared still breaks it, and the code can't detect that (`docs/progress_archive.md`, "Main tests").
- **Snapshot, small:** labels blanked at one cutoff stay blank in a copied feature store after the cutoff has passed them, until the store is
  rebuilt; a snapshot taken while `wf earnings` rebuilds has no filings until the next night.
- **Broad universe, at the next planned rebuild, under a new table name** (`docs/broad_universe.md`, biases 4 and 6): add the common stocks left out by mistake (about 430 member-months, nearly all in `small`: BNS, AMX, BF.B and others), decide once how business
  development companies are treated, add a quality warning "listed long before its first bar", and try one bars request with Alpaca's `asof` parameter for TEVA, whose history before 2026-09-14 is gone. Not earlier: new members push others out near the band edges,
  and old runs would no longer reproduce.
- **Databases opened from Windows:** `wf costs report|calibrate`, `wf review daily`, a dashboard started on Windows, `wf agent snapshot` on the host and `experiments/registry.db` (but for `wf evaluate`, refused there while the services run, since PR #130 of 2026-12-26) still have the lock problem
  (`walkforward/data/container.py`). Until that is fixed, run them in Docker, and run no study on the host while a service writes the registry.
- **Speed:** ~~merge the collector's many small files, faster spread summary~~ (not needed once live recording is off); compute features shared by several jobs only once at the end of the day; `rel_dvol_tod`; the parity check's loop; the nightly snapshot (22 minutes).
- **Yahoo's data:** its terms, as read here, forbid automated collection and building a database, so the `yfinance` source and package were removed on 2026-12-23. Old study scripts stay as they were run.
  - `docs/research_journal/scripts/2026-12-22-options-data.py history` and `2026-12-22-daily-close-fixes.py build` therefore can't be repeated.
  - Part of the stored files was deleted on 2026-12-23: three `data/options/yahoo_*.json`, the column `SPY_TR` of `data/options/history.parquet`, and `yahoo` and `yahoo_bps` of `data/official_closes_flagged.parquet`. The corrected closing prices stay.
  - So the closed option studies, `2026-12-22-weak-close-etfs.py` and the daily-close confirmation can't be run again from stored files. Their results stay as written.
  - **Still stored:** 108 price files from Yahoo in `data/odd_ideas` (with `abroad`, `etf` and `muni_cef`). Several studies of 2026-12-22 rest on them, among them `forced-sellers` and `month-end-abroad`, the two passes. Without them these can't be recomputed. They stay until the `muni_new_year` trade has ended in January 2027 and are deleted then (decided 2026-12-23).
- **Alpaca's call limit** is counted per process, so several processes together can exceed it.
- **The model sleeve decides twice.** **CI** runs the whole test suite three times: with Python 3.11, with 3.12 and in the Docker image. Since PR #51 they run side by side.

### Built or deployed, with what is left over

- ~~**Main tests against `cash`, before 2027-01-01**~~: closed on 2026-12-23. The guard removes exposure to SPY, TLT and bills but not credit risk. Calculated: a fund that pays 1% a year above bills would have passed at 10 points about 70 to 80% of the time just by being held. Since then every main test must also beat holding the same funds all the time ([SPEC](SPEC.md) §7.2).
- ~~A fraction of a share left by a split (engine)~~: fixed 2026-12-24, running from version c2de7bd on (`docs/progress_archive.md`, "Fractions of a share after a split are paid out"). The fraction is now paid in cash.
  12 of 271 stored runs had the error, all of studies that failed or of the old top-100 list. The champion's current reference (about 0.59) doesn't rest on them; some quoted study results do: short-term momentum in mid caps (0.05), the reversal in mid caps and beside its sector, the staggered reversal at 2x and the old phase averages at 2x. The effect on their returns was not measured (estimated 0.02 to 0.05 of Sharpe).
  Five entries have a note; the runs aren't repeated, because that would add trials for ideas already failed. `wf reproduce` names this reason if the fills first differ there (built 2026-12-25, in the containers from version d64d2cb on; `docs/progress_archive.md`, "Small follow-ups").
- **Late orders after a missed evening:** solved 2026-12-23 with PR #54, running from version 791ee63 on (`docs/progress_archive.md`, "Late orders get the newest close"). Left: if a morning and the evening after it are both missed, an exit goes out at its old limit and may not fill after a fall of more than the sleeve's offset (3% for the champion, 1% for the municipal funds). The exit at the holding limit then closes the position. Splits that no close shows yet, and small ones such as 5:4, are now caught by the check at 09:20, if Alpaca lists them in time and answers: purchases are stopped, and so are sales after a reverse split. A sale after a 5:4 goes out with a warning and can leave a rest.
- **A command that enters a split in the order book:** built 2026-12-23, running from version 791ee63 on (`wf paper correct`; `docs/progress_archive.md`, "Correcting a sleeve's order book"). Left: mergers, spin-offs and units exchanged for other securities.
- **Missing price adjustments:** built 2026-12-23 with PR #57, running from version 791ee63 on (`docs/progress_archive.md`, "Corporate actions that Alpaca doesn't list"): a table kept by hand, SPY's dividend of 2018-06-15 in it, and AQB's own history. Left:
  - *Still to do:* rebuild the lists of the broad universe (`build`, then `endings` and `report`), because AQB and XON change only then; then read `wf universe broad missing`. On 2026-12-24 only `endings` was rebuilt.
  - *ITUB 2021-10-04* (its stake in XP) is in the table but inactive: the source gives the ex-date in Brazil, not in New York.
  - *Spin-offs are only flagged:* the price still falls by the value of the new company, for the added ones as for Alpaca's own. That needs the first prices of the new companies.
  - *The same for wrong closes* (sketch): `configs/daily_close_fixes.csv` has 392 of 779 rows for reserved companies. They could move beside the reserve list in the same way: `load_close_fixes` joins a second file, `reserve check` counts what is left in the public one. Two costs: 62 of those rows lie on days the agent may see, and it would read the wrong closes there; and the names stay in the public git history.
  - *Not looked for:* breaks under 20% (so no missing ordinary dividends), on busy days, or outside a ticker's months as a member.
- **The research agent's own folder** (`experiments/agent/`) is deployed since 2026-12-22, 22:26 ET. Limits that stay: if the agent deletes its registry, that is
  noticed, but not how many trials since the last merge were lost; the launcher's alerts reach Discord but not the daily review.
- ~~Recording: keep dated asset flags, stop recording live bars and quotes~~: deployed 2026-12-23, 01:16 ET (`docs/progress_archive.md`, "The night of 2026-12-23"). Left over:
  - `data/options/history.parquet` and `data/odd_ideas/` (`vix.csv`, `vix3m.csv`, `DGS10.csv`) still hold data from FRED and Cboe; their terms, as read here, don't allow that. The script that downloaded the first no longer runs, because it needs the removed `yfinance` package.
  - ~~`fredapi` and `FRED_API_KEY` are unused~~: removed 2026-12-23. A `FRED_API_KEY` left in `.env` is ignored.
  - One year of fresh data decides little: even a true Sharpe of 2.0 passes only about 20% of the time.

## Before the first real $1,000 (review of 2026-12-23)

The gaps with file, line and example: [`live_readiness.md`](live_readiness.md). The order is a judgement.

- **Done, running from version 791ee63 on:** a halt keeps protective stops and still closes intraday positions; the daily loss limit is checked all day, also for daily sleeves; and `flatten`, the loss limit and shares held over a night ask about splits on their first day. Fractions of shares go out with 9 decimals, rounded down; orders under $1 are skipped, and tiny leftovers don't block a sleeve; order types that fractions don't allow are refused; Alpaca's own words are shown when it refuses an order, and a blocked account buys nothing.
- **First, small:** invest about 95% of the account.
- **Then, medium:** exits that didn't fill get a new price the same day. A command enters splits and sales by hand. The split check of `flatten`, the loss limit and shares held over a night (built 2026-12-23) also covers the days after a split's first, and new symbols. The approved amount of money, a weekly loss limit and a daily limit on orders are enforced. Fractions are used in backtest and paper alike.
- **Last, large:** a computer that is always on, an outside check that it is alive, and a stop button on the phone.
- **After that** the four weeks of rehearsal at the stage-1 capital (about $1,000) begin, with one sleeve and exactly the live settings. The gates of SPEC 12.3 stay: three months on paper, chaos tests, a written note.
- **Can wait:** booking dividends, the tax export.
- **A person decides:** the numbers for the live limits, among them one for the loss since the account's high.
- **Ask Alpaca:** may this account send auction orders? When does a split show in the account? Does the equity of the last close change with deposits?

## Nine areas reviewed: what deserves work, and what doesn't (2026-12-27)
Nine areas of possible work were reviewed. **Nothing was built, and no rule or limit has changed.** Reading, calculations and simulations on made-up returns: no backtest, nothing registered, the count stays at 32,482. AI agents wrote it and others checked and corrected it. **No person has reviewed it.**

**In short:** no new strategy came out of it, and there is no urgent build. The largest known gap between paper and backtest is how much gets bought, not the price: the champion plans to be 100% invested and was 39.8% invested on average at the close of its first eight sessions, 2026-12-17 to 12-29 ([order book](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)). Ten years of data are too few to show small gains or smaller falls. The order in each table is a judgement by urgency, cost and fairness of the test, **not by size of benefit**.

### Execution, costs and reliability

| # | Opportunity | Evidence | When, first step | Stop when |
|---|---|---|---|---|
| 1 | **The switch that lets purchases wait for the sales** | Measured in the account without it: 39.8% (above). Counted on a backtest's holdings, 2016 to 2026: about 55% by paper's purchase rule, about 95% in the run that counts sales first. The count knows only the refusals for lack of room; the account also lost purchases to an order type given up since, to price limits and to a false halt. Gains and losses both grow; a better return for the risk isn't shown | **Decided against on 2026-12-28:** 2 of 8 sales were complete by 09:35, 7 were needed ([outcome](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)). The review had ranked it first, before its last finding ([below](#the-demotion-rule-removes-healthy-strategies-too)) was weighed | A new attempt needs a new condition, written down before its data, and an explicit approval of the looser loss limit. *2026-12-29:* a [new condition](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments) for the switch alone, without the looser limit, is read once on 2027-02-10; missed, it stays off for this champion |
| 2 | **One failed request to the broker must not switch off other protection** | Shown in simulation only; how often it happens is unknown | Built on a branch, not deployed. Planned for the version after 2027-02-10, so that the reading of the [condition for `buy_after_sells`](progress.md) sees as few version changes as possible | Nothing, before real money. For paper alone it can wait |
| 3 | **Compare each of the champion's fills with the quote of that second,** not with the opening price | A fault of 2 bps would show in about 11 mornings instead of about 270 (from 12 fills, so rough). *Corrected 2027-01-01:* at the scatter of three mornings it takes about 480 orders. It finds faults of the project and of the simulator, not what a real broker charges | Measured for the first time for [2026-12-28](ideas_costs.md#paper-fills-against-the-quote-of-their-moment-2026-12-28-and-29): 9 orders, no deviation from the quoted side. Three mornings by 2026-12-31: 20 orders, half-spread 9.7 bps, no sign of a fault. A separate script that only reads, on a copy | Half-spread within 2 bps of the measured 9 to 11 after 60 orders: then only monthly |
| 4 | **An alarm from outside** when the computer is silent | Today every alert comes from the same computer. It reports, it repairs nothing | Not built. It needs a service outside this computer, and none has been chosen ([open question](roadmap.md#needs-a-human-decision)). Not before a version after 02-10; first a test signal for a week | More than one false alarm a week |
| 5 | **Ask Alpaca: does a live order sent before the open join the auction, or pay the quote?** | About 5.5 or up to 15 bps a side for $10,000 orders; at most about 10% of the account a year for the champion's own rules, fully invested. Alpaca's staff point to the dear case ([2024](https://forum.alpaca.markets/t/frustration-with-the-execution-of-pre-market-orders/13787), [2026](https://forum.alpaca.markets/t/considering-alpaca-elite-have-questions/18680), extracts), so probably no gain, only certainty | The question any time; about ten small real orders only once live trading is approved | A clear answer, and ten fills that agree |
| 6 | **A second line "at 9 bps"** beside the charged 4 | A challenger that trades large stocks at the open as often as the champion would have a head start of about 5 to 8% a year over the champion's account | After 01-28, before a challenger's clock starts ([known limit](ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)) | No challenger that trades at the open |
| 7 | **A way to send orders near the close** for daily strategies | Half-spread 1.6 bps at 15:57 against 8.7 at 09:31 (measured) | When a strategy that needs it has passed | No strategy passes |
| 8 | **Alpaca's own execution reports** | Would show the share of the spread really paid. Saves perhaps $7 to $75 a year on $1,000 to $10,000 | August's from 2027-03-01, all three months from 05-01 | Over 80% of the spread is paid |
| 9 | **A computer that is always on** | Removes the largest risk with real money: nothing sells while it is off | Before real money, not for paper | None; SPEC 12.6 asks for it |

**Building costs in from the start** mostly exists: the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), the cost tables, and planning large-stock strategies near the close.

### Combining strategies, smaller falls, long holds

| # | Opportunity | Evidence | When, first step | Stop when |
|---|---|---|---|---|
| 1 | **A yardstick for "smaller falls":** beside each result, SPY with Treasury bills at the same swing, and its worst fall | Shows whether a rule offers more than owning less SPY. It lowers no fall by itself | The bearable loss is decided: planning figure 30% since 2026-12-27 ([table](known_approaches.md#how-much-spy-a-table)) | Only the largest gain counts |
| 2 | **The demotion rule's false alarms** | Next section | It is decided which rate of false alarms is acceptable | The strict rule is preferred |
| 3 | **Write down how to combine before there is anything to combine** | Prevents a later search for flattering weights | One paragraph: only strategies that passed alone, weighted equally or by their swings, set once a year, never by recent results | - |
| 4 | **Long holds: keep the [list of repairs](roadmap.md#builds-that-would-open-new-tests), build nothing** | Holds up to 126 sessions can be explored, not proven or traded. In stocks they weren't tested, so they haven't failed | An idea whose kept gain is at least about 0.9 times its yearly swing | The sum fails, as for every idea so far |

- **Combining needs proven strategies, and there are none here.** To reach SPY's Sharpe of 0.85 it takes 3 unrelated strategies of 0.5, or 9 of 0.3; at a correlation of 0.1 it takes 4 and 37.
- **"Similar return, much smaller fall" can't be shown with ten years.** In made-up markets the deepest fall reveals a real benefit in 12% of cases, the Sharpe in 23%; less if wild times pay more. A new test wouldn't cure that. Owning less SPY lowers the fall without any proof.

#### The demotion rule removes healthy strategies too
The champion is judged every evening from session 10 on: out if it is below the 5th percentile of its backtest, or 15% below its high. The project's own code was run on made-up strategies that behave **exactly** like their backtest:

| Yearly swing | Falls more than 15% within a year | Below the 5% floor on at least one evening | **Removed by either within a year** |
|---|---|---|---|
| 7% | 3% | 27% | **27%** |
| 12% | 17% | 26% | **32%** |
| 17% (like SPY) | 35% | 26% | **43%** |
| 25 to 26.5% (like the champion as it buys today, about half invested) | 65 to 71% | 21 to 28% | **67 to 73%** |
| 35% (like the champion, fully invested) | 82% | 25 to 28% | **82%** |

- **So the champion would probably be demoted within a year even if nothing is wrong with it, with the switch or without:** about 70% as it buys today, 82 to 84% fully invested, whichever reference is used. The switch adds roughly 10 to 15 points. The 15% limit does nearly all of that, the floor hardly matters.
- **How sure:** the level depends on the made-up world, the order doesn't. These years have calm and wild spells. With plain, even days the 15% limit alone strikes in 79 to 86% of years as it buys today, and in 94 to 96% fully invested. Partly known before: of one-year stretches drawn from an earlier run with the new purchase rule, [91%](research_journal/2026-12-24-demotion-reference.md#pre-registration-written-before-the-run) fall more than 15%. The swing for today is that of the old reference run (26.5%) or an estimate (25%), not measured in the account.
- **"About half invested"** here and in the tables below is the count on a backtest's holdings (54 to 55%), not the 39.8% measured in the account's first eight sessions. The simulations rest on the count and were not repeated.
- **The 5% holds for one evening, not for a year of evenings.**
- **The 15% limit stays.** It is also a protection. Any loosening needs a person's explicit approval.

**Would a gentler rule do better? (2026-12-28)** Simulated on made-up returns only, no backtest; a second agent rebuilt it with a script of its own. **No limit was changed.** Share removed within a year (252 sessions); ranges cover four runs:

| Yearly swing | Rule | Healthy (Sharpe 0.48) | Edge gone (0) | Losing (-1) | Broken (-3) |
|---|---|---|---|---|---|
| 26.5% (the champion as it buys today) | Today: 5% floor and 15% fall | 72 to 73% | 82 to 83% | 97 to 98% | 100% |
| 26.5% | Floor for the whole year, 25% fall | 33 to 34% | 44 to 46% | 78 to 79% | 100% |
| 26.5% | Floor for the whole year, fall limit from the own backtest (about 40%) | 11 to 13% | 15 to 18% | 34 to 39% | 90 to 95% |
| 12% | Today | 31 to 33% | 42 to 43% | 74 to 75% | 100% |
| 12% | Floor for the whole year, 25% fall | 7 to 10% | 12 to 13% | 30 to 33% | 92 to 93% |
| 12% | Floor for the whole year, fall limit from the own backtest (about 20%) | 10 to 14% | 16 to 18% | 36 to 40% | 90 to 93% |

*Floor for the whole year* and *own fall limit* are each set so that 5% of years drawn from the backtest break them.

- **None of the rules tried reliably tells "healthy" from "edge gone" within a year:** the shares removed differ by 4 to 13 points. With daily returns alone and an even swing, no rule can get beyond 19 points; with 5% of the healthy ones removed it catches at most 12%. If each day's true swing were known exactly, the ceiling in this made-up world would be about 32 points. To be wrong in 5% and right in 80% of cases takes about 27 years with an even swing.
- **The gentler rules tried miss more losing strategies,** and those they remove have fallen further. At a swing of 26.5% the worst 1 in 20 healthy ones were down 27 to 28% (25% limit) or 38 to 39% (own limit) when removed or at the end of the year, against 19% today.
- **A smaller swing has the same effect as a looser limit.** A swing of 12% instead of 26.5% removes fewer healthy ones (about 32 instead of 72%) with the limits in the file unchanged, but also fewer losing ones (75 instead of 98%). At 26.5% a limit of 33% does the same (30% healthy, 70 to 71% losing). A smaller swing also earns less in proportion.
- **Other made-up worlds,** healthy ones removed at a swing of 26.5%, then 12%: today 71 to 87% and 31 to 38%; whole-year floor with 25% 32 to 39% and 6 to 11%; with the own limit 10 to 15% and 9 to 15%. The order of the rules at 26.5% stays the same.
- *Limits:* the healthy strategy has the same true Sharpe as its backtest; no costs, and no gap between paper and backtest. The rows with an own limit move most, because each run had only 24 made-up backtests (120 in the second agent's).

#### Other ways to detect a lost edge

- **Not tested:** Bayesian monitoring (a running estimate of how likely the edge is gone) and change point detection (a search for the day on which returns changed). A search of the code, configs and documents found neither.
- **Thresholds adjusted to volatility:** only the fall limit taken from the strategy's own backtest, in the table above (about 40% at a swing of 26.5%, about 20% at 12%). It removes 11 to 13% of the healthy and 15 to 18% of those without an edge at the larger swing, so it doesn't tell them apart either.
- **What limits all of them:** the ceilings above (19 points with an even swing, about 32 if each day's true swing were known) hold for any rule that uses daily returns alone, within a year and in that made-up world.
- **What runs:** for the champion the 5% floor and the 15% limit, every evening from session 10 on, and a warning in the daily review when a sleeve's day lies outside its backtest's usual range.

### Safeguards and new data

| # | Opportunity | Evidence | When, first step | Stop when |
|---|---|---|---|---|
| 1 | **Let the year on paper compare with the strategy's own benchmark,** in a corrected form. **Decided 2026-12-31: the rule stays as it is for now** | Next section | Looked at again before the first main test that names a strategy config is registered. No idea is ready, so waiting costs nothing | Dead gains pass in more than 12%, whatever benchmark is declared, or really strong rules gain fewer than 10 points |
| 2 | **Older prices** ([Sharadar](https://www.sharadar.com/pricing), $299) | 13 more unused years: in the first part of the main test alone, a true extra Sharpe of 1.0 would pass in 79 instead of 63 to 66% of cases | Only with a written, frozen rule of the project's own that expects at least 0.8 after costs | No such rule: never buy |
| 3 | **Did the champion's falling stocks have news?** | Tested once with company filings instead of news: [no better than a placebo](research_journal/2026-12-23-explained-losers.md). A second study was [closed on costs](research_journal/2026-12-22-filing-gaps.md), not run. At best a lead; chance 2 to 4%, a judgement | Free, a count without returns: how many of the picks had news that the stored filings miss, up to the research cutoff. One more column since 2026-12-28: new news, only repeats of old news, or none ([why](own_ideas_forced_traders.md#five-small-ideas-tax-losses-old-news-month-end-2026-12-28)) | Under 2 or over 8 of 10 had news, or half of the tags or times are wrong |

**The research test stays as it is.** *Extra Sharpe* = yearly gain over the benchmark / yearly swing of that gain. Checked with the project's own functions on made-up returns, ten unused years, rules that follow SPY / rules unrelated to it:

| True extra Sharpe | 0 (useless) | 0.5 | 1.0 |
|---|---|---|---|
| Passes the main test and the robustness checks | 0.04 / 0.06% | 3.8 / 3.8% | 36 / 37% |
| Passes everything, the year on paper included | about 0.003 / 0.001% | 0.4 / 0.1% | 6 / 2% |

The figures for useless rules rest on two or three passes in almost 5,000 tries each, so only their size is known. The last row assumes that the champion isn't demoted during the year.

- **The main cause is short history:** even one plain test at 5% finds a true 0.5 in fewer than half of the cases. An earlier simulation with other assumptions [says the same](search_map.md#how-often-would-a-real-gain-pass-simulated-2026-12-26).
- **"About 0.9 times the swing for an even chance"** in the project's other notes covers the first of the main test's three parts. With all three, costs and the robustness checks, 1.0 isn't enough for a rule that trades every week, as assumed here. For [holds of months](ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25) it still fits: there a true 1.0 passed all three parts in 61%.

#### What the year on paper compares with: unchanged, looked at again on 2026-12-31
**Decision of 2026-12-31: the rule for the year on paper stays as it is.** It is looked at again before the first main test that names a strategy config, with a simulation by the project's own functions, a bar of t 1.35 (explained below) and one year, not two. First the proposal of 2026-12-27, then the [five options](#five-options-for-finding-more-small-gains-2026-12-31) behind the decision.

Today a challenger must beat the champion, which is itself no proven winner. So the bar depends on what the champion happens to do. Chance to pass this one step, in % (made-up returns; each row keeps its champion for the whole year, without a demotion on the way):

| Rule | Follows SPY, tested against SPY: 1.0 / 0.5 / gain died | Unrelated, against cash | Follows SPY, but declares cash |
|---|---|---|---|
| Today, champion about half invested, as now | 27 / 20 / 12 | 11 / 7 / 4 | 27 / 20 / 12 |
| Today, champion by its published test (Sharpe 0.59, swing 24%) | 25 / 16 / 10 | 9 / 6 / 3 | 26 / 16 / 10 |
| Today, champion almost fully invested | 9 / 6 / 4 | 5 / 4 / 2 | 9 / 6 / 4 |
| Today, champion in cash | 49 / 40 / 31 | 47 / 31 / 15 | 50 / 40 / 32 |
| First version: beat the own benchmark (**has two holes**) | 43 / 24 / 10 | 44 / 25 / 10 | 49 / 39 / 29 |
| **Corrected form** | 38 / 22 / 9 | 40 / 23 / 10 | 27 / 14 / 6 |

- **Corrected form:** better than its own benchmark with 90% certainty, also after its share of SPY is taken out, and inside its backtest's range on both sides. **Only while the champion hasn't passed a main test itself.**
- **The two holes:** a rule that moves with SPY could declare cash and pass on SPY's rise alone; and a worse strategy could replace a proven champion.
- **The price:** for quiet rules dead gains pass more often (10 instead of 3 to 4%), and a quiet strategy could replace a champion that earned more dollars that year.
- **Before it is final:** it must also take out the share in long bonds and what always holding the same would earn. That wasn't simulated. It is a protected change with its own reviews, and a person decides. The finished studies stay closed either way.

#### Five options for finding more small gains (2026-12-31)
**Question:** can the procedure recognise more small real gains without letting more lucky ones through? **Answer: somewhat, only in the year on paper;** most gains of 2 to 4% a year would still be missed. Made-up returns only; no price, registry or holdout was opened, no rule changed.

Every bar was set so that useless rules pass as often as today. "Today" assumes a champion that is never demoted, unless the table says otherwise. Shares for a true gain of 4% a year over SPY, at equal risk:

| Option | Today | With the option | Verdict |
|---|---|---|---|
| 1. Less noise: compare with a fitted share of SPY, or also with similar stocks | main test 28%; 37% in the world assumed for similar stocks | 28%; 49% | The first gains almost nothing. The second lets more useless rules through once the similar stocks lag SPY |
| 2. Four related rules tested as one | main test 28% | 63% if all four are real and move together by 0.3 (44% at 0.6), 10% if only two are real | Harms unless nearly all are real |
| 3. Past, holdout and paper year added up | everything 2.4% | 11% | Gains that have died out pass too: 17 instead of 1.9% for a former 8% |
| 4. **Paper year judged by the strategy's own lead** | everything 2.4%; 4.6 to 5.4% if the champion can be demoted | 5.1% (audit: 5.0 to 5.5%) | The best place, but see below |
| 5. More budget for ideas with better prior evidence | main test 28% | 31%; 25% if the prior is worth nothing | Small |

- **Own lead** = the gain beyond bills after the strategy's share of SPY is taken out; it must have t above 1.35 (after the safety factor of 1.10, roughly 93% confidence).
- **What option 4 brings depends on the champion.** If it survives the year, about twice as many real gains pass, with as many useless ones. If it can be demoted, as in the code, about as many real gains pass, but less than half as many useless and died-out ones ([today's figures for both cases](search_map.md#how-often-would-a-real-gain-pass-simulated-2026-12-26)).
- **Its risks:** a quiet strategy that earns fewer dollars could replace the champion. In a very strong year for SPY more useless rules pass this step than today if the champion survives (7 instead of 4%). Beside a champion that has passed a main test itself, today's comparison would have to stay.
- **Two years instead of one** find more (7.5 instead of 5.1%), but the longer wait pays only for gains that hardly fade.
- **What was checked:** a second simulation, written from the rules' text, rebuilt only the year on paper and corrected it. Options 1, 2, 3 and 5 weren't recalculated. The share of long bonds and always holding the same weren't simulated in that check.
- **The holdout isn't asked for in the code:** the promotion code asks only for the research pass, not for a passed holdout. In the simulation about twice as many useless rules pass without it, under both rules. A repair is planned with the February version ([roadmap](roadmap.md#waiting-pre-registered-or-written-not-run)). "Passes everything" here and in the search map includes the holdout.

### Judged not worth it, so that nobody repeats it

| Idea | Why not |
|---|---|
| Rescuing failed strategies by cheaper trading; patient limit orders; moving the champion to 09:45 or the close | [Looked at before](ideas_costs.md#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26). Limit orders kept only 13 to 40% of the half-spread, and the missed orders ran away by 51 bps |
| A better model of the orders' own price effect; splitting orders | Too small to matter at $1,000 to $10,000 |
| Learning real costs from paper profit or from more paper fills | They are simulated |
| Paid real-time data ($99 a month), the paid order plan ($30,000 deposit) | Too dear at this size |
| An optimiser, a risk or correlation model across strategies | Nothing to combine. In a published comparison none of 14 methods consistently beat equal weights ([abstract](https://econpapers.repec.org/RePEc:oup:rfinst:v:22:y:2009:i:5:p:1915-1953)) |
| Moving money to recent winners | Helps only if most strategies are useless; among good ones it mostly hurts (made-up data). With four useless ones, the best of 24 such rules looks 0.35 of Sharpe better by luck alone |
| Volatility targeting, trend or asset mixes once more on the same funds | Those years are used, and the test is too weak |
| The main test, walk-forward or models for long holds | Not before an idea passes the sum |
| Lower thresholds; a false discovery rate; testing families first; pooling all evidence; one test for holdout and paper year | Each finds more winners mainly by letting more luck or faded gains through |
| "Better than cash with half of SPY's fall" as a pass | 45% SPY and the rest in bills, without any skill, would pass in 38% of cases |
| Several looks at new days | Two early looks save about 0.3 years on average; without a correction they double the luck |
| Taking out robustness checks that overlap | Harmless, but gains nothing |
| News read by a language model as a signal | Fading fast: Sharpe (bought and sold short) 6.54 at the end of 2021, 1.22 in 2024, nothing left at 20 bps a round trip ([paper](https://arxiv.org/pdf/2304.07619v6)) |
| Dated news now ([Benzinga through Massive](https://massive.com/partners/benzinga), $99 a month; [Tiingo at QuantConnect](https://www.quantconnect.com/data/tiingo-news-feed), listed as free) | Only after the free count above, and if a source after 2015 also shows a gain |
| Buying estimates, option quotes, short interest or fund flows | No figure after costs for somebody who only buys, too small, or old |
| More work on earnings drift, filing text or attention | Drift is [gone](https://cfr.ivo-welch.org/published/papers/martineau2021rest.pdf), since 2016 in tiny companies too; the others don't cover their costs |

### Twelve areas looked at again (2026-12-28)
Exploration only: nothing was built and no limit changed. Most of the twelve are covered above. Only the simulation of the [demotion rules](#the-demotion-rule-removes-healthy-strategies-too) was checked by a second agent, the rest by nobody. What is new:

| Area | Verdict |
|---|---|
| Planned against actual holdings | Risk limits exist. The running version has no daily line that compares the share meant to be invested with the share really invested. Built on a branch, not merged; planned for a version after 2027-02-10 |
| How long strategies survive | Can't be studied yet: there are no proven strategies |
| Demotion judged for the whole portfolio | Needs several proven strategies; there are none |
| Order size by market depth | Little effect at $1,000 to $10,000 |
| Ranking the research agent's ideas by what a test could teach and what it costs | Looked at on 2026-12-30, [not built](#would-a-ranking-of-research-ideas-help-2026-12-30) |

**Limits of the review of 2026-12-27:** simple made-up worlds with steady gains; ten *unused* years, which aren't there for relatives of what was tried here. Some papers, prices and forum pages were read only as abstracts or extracts. How often requests fail was not counted.

### Would a ranking of research ideas help? (2026-12-30)
**Not built: not shown to help, and there is nothing to order.** The score tried is the share of the need: half the gain known before a study, divided by what the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) asks for. Reading and arithmetic only, no trial added. A second agent checked it: the decision stayed, its reason was corrected.

- **Sample:** 28 rules from finished studies with a gain stated beforehand: 2 passed (not proven), 4 leads, 22 failed. One of the gains was the project's own guess, and in four rows part of the noise or cost became known only later.
- **Result:** a passed rule scored higher than another one in 84% of pairs (50% is chance); luck does as well in 7% of random orders. Passes and leads together against the failures: 54%, luck 39%.
- **Uncertainty:** other defensible inputs give 62 to 88% for the passes, a stricter meaning of "lead" up to 78% for both together. With two passes only about 85% or more would stand out from luck, so the sample shows neither that a ranking helps nor that it doesn't. One reader who knew the outcomes chose and scored the rows, and at least three rules with a figure, all failed, are missing.
- **Why not build it:** no known idea is above the line and ready for a test; the score is the figure the entry check already gives; before a source is read there is only a guess to rank.
- **Reconsider when** three or more ideas reach their need at the same time and there are fewer main tests or evenings than ideas. Ordering them by hand by this share is then enough.
- *Not tested:* whether the data are ready (every finished study had its data) and effort (no hours are recorded).
