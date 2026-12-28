# Progress

## Current status (2026-12-28)

**In short:** paper trading runs every market day; no real money is used. Which version runs, and since when: [deployments](#deployments-since-the-night-of-2026-12-23). Nothing tested is proven to beat SPY, and no idea is ready for a main test. For a plain overview read the [README](../README.md) first (it also explains Sharpe, t and bps); this page is the detailed log.

- **Champion reference, 2026-12-23: phase-averaged Sharpe about 0.59 at 1x, max drawdown -44%, SPY 0.85,** on the corrected top-100 list with prices corrected since (journal 2026-12-22-volatility-gate-clean-list). It replaces the 0.43 below; most of the difference is luck in the choice of parameters. Assumes 4 bps a side; the measured spread at 09:31 is about 9 ([what that means](ideas_backlog.md#what-the-champions-costs-really-are-2026-12-25)).
  It also carries some of a fault in the backtest's purchase rule: a full book swings between full and empty. What it costs isn't known; no verdict changes ("A full book swings between full and empty" below).
- **Second independent review (2026-12-22):** no lookahead found; eight faults fixed before any mid or small run (share mergers
  settled too high, forced delistings read as deals, renames far from the end, checking scripts' exclusion and rule 5b).
- *Outdated:* **champion reference restated (2026-12-22, replaced by the first point): phase-averaged Sharpe 0.43 at 1x, max drawdown -54%, on the corrected
  top-100 list** (0.68 on the original one, SPY 0.86). Same signal; the walk-forward's parameter choice is mostly noise
  (journal 2026-12-21-champion-clean-universe). The paper sleeve is unchanged.
  SPY's 0.86 is slightly too high: with corrected closes and the missing dividend of 2018-06-15 it is about 0.84, so the comparison errs against our strategies.

- Milestones 0-7 merged; milestone 8 (dashboard) in its lean version (nine pages); 9 and 10 not started.
- Paper sleeves: `xs_reversal_long` (champion, daily), `orb_probe` (intraday execution probe: collects real
  minute fills), `model_sleeve` (`live_model_15m`: ridge_15m_lean on stocks, meant to measure stock costs). The model sleeve made its first trade on 2026-12-28. From
  2026-12-17 to 22 it made none: its strongest predicted edge was 3.4 bps before costs, an entry needs more than 4. All 81 marketable fills up to then are `orb_probe`'s ETFs.
- **2026-12-28, the first session with version 5b18c82:** all orders went out as planned; the champion was halted falsely from 09:35 to 10:02 ([what happened](#the-first-session-with-5b18c82-2026-12-28)).
- **2026-12-22, 16:20 ET:** the champion's daily decision failed and was repeated at 16:42; no trade was lost. A retry is deployed since 18:27 ET ("Incident 2026-12-22" below).
- **2026-12-22, evening:** a code audit's fixes (calibration, champion judging, sleeves failing alone, pinned models) are deployed since 18:27 ET ("Code audit" below).
- Challengers (no orders): `overnight_shadow` (`vwap_reversion_shadow` dropped 2026-12-17). `ridge_15m_lean_shadow`, `ridge_30m_lean_shadow` and their monthly retraining
  are stopped since 2026-12-25, 14:02 ET; the last evening they calculated was 2026-12-24 ("The two model shadows are stopped" below).
  Three more, `reversal_volrank80_shadow`, `month_end_switch_shadow` and `weakest_funds_shadow`, are deployed since 2026-12-22, 20:49 ET ("More shadows" below).
- Research since milestone 6 (studies in `docs/research_journal/`, index in `docs/journal.md`): nothing is proven to beat
  SPY after costs and deflation. Month-end rebalancing passed in four other countries together (2026-12-22-month-end-abroad), but since 2016 nothing is significant outside Canada. It is not on paper: its shadow is deployed since 2026-12-22, 20:49 ET,
  and paper orders need changes in protected live files and a decision on the holding limit. Municipal closed-end funds at New Year passed too (2026-12-22-forced-sellers), but not significantly net of the funds' leverage:
  approved by the owner for paper only, to collect data, once a year, as the one exception to the five-session limit; measured spreads are fine (7.7 bps a side). Its sleeve `muni_new_year` is deployed, decided for the first time on Thu 2026-12-24 and bought on Mon 2026-12-28 ("Municipal New Year sleeve" below). `docs/roadmap.md` lists what works, waits and failed. Older leads: the volatility-rank gate on the reversal (switched off or at half
  gross in the top fifth of SPY volatility), market-relative gap-ups, and buying the reversal at 09:45 (falsified, t 1.70, mostly the open rebalance's
  under-investment; at measured costs its Sharpe is 0.86 against SPY's 1.14). Sells-first rebalance (2026-12-19): opt-in `portfolio.net_pending_sells` (engine) and
  `risk.net_pending_sells` (paper) fix the ~70% invested rebalance (0.92 invested) but lower the walk-forward
  Sharpe (0.55 vs 0.67, t -0.23): falsified, both flags off, paper unchanged (a lead at fixed 3/3 only).
  The day-by-day account with the trial counts is under "Research log" below.
- Research agent: Sun, Mon, Wed and Thu 20:00 ET on Opus ($8 and 100 turns a run, $150 a month; next run Sun 2026-12-27) ("Research agent, more often" below).
  The budget is notional, it runs on the subscription; switch `agent.weekly.model` back to sonnet if usage runs high.
  Since 2026-12-21 the image installs an explicit Claude Code version (`CLAUDE_CODE_VERSION` in the Dockerfile, 2.1.356 since 2026-12-22),
  so `opus` means Opus 5.6; before, a cached `latest` layer kept it on 5.5. Raise the version to get newer models.
- **Search per trading style (2026-12-24):** four desk studies, no returns looked at. Nothing for 5 to 7 days or intraday that our tests could show; one idea was left open (owning less in a storm), as a way to lower losses, not as a winner; it was dropped later the same night (`docs/roadmap.md`, "Best idea per trading style"). Iron flies over earnings were closed the same night without a run. Original strategies of our own come first from now on; the searches of that night found none ready for a test ([own ideas](own_ideas.md)).
- **Search for a small account, holds of 3 days to 3 months (2026-12-25):** a desk study, no backtest, nothing registered. None of eight mechanisms is worth a test, two versions with closed-end funds included ([backlog](ideas_backlog.md#a-small-account-holds-of-3-days-to-3-months-2026-12-25)). It showed a fault in the entry check, now corrected: need is measured against what the account would hold instead, not against similar securities.
- **All judged ideas checked against the corrected rule (2026-12-25):** by reading and arithmetic, nothing run. One verdict changed, closed-end funds held for months, from "passes" to refused; none from refused to passed. Two needs and several conditions to reopen went up, and two ideas stay closed for another reason ([entry check](ideas_backlog.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24)).
- **Search for brief trades in very liquid funds (2026-12-25):** a desk study, no backtest, nothing registered. None of nine ideas is worth a test ([backlog](ideas_backlog.md#brief-trades-in-very-liquid-funds-2026-12-25)). New is a map of the gain a brief trade needs, now the first gate for such ideas ([entry check](ideas_backlog.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate)).
- **Our own ideas, every horizon (evening of 2026-12-25):** four desk studies and a measurement of spreads; no study run, nothing registered. 184 entries, many of them relatives (the legal limit on large funds appears four times); no published gain, halved, reaches its need ([backlog](ideas_backlog.md#original-ideas-from-days-to-years-2026-12-25)). Measured: EFA, VGK, EWJ, IEF and LQD cost 0.9 to 1.4 bps a round trip at the close, so their needs in the [map](ideas_backlog.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) fell. European funds after their home close would need about 52 days a year; counted later that night are 21 to 33, so their share is 0.60 to 0.78, and no study of the rule after 2015 was found ([details](ideas_backlog.md#brief-trades-in-very-liquid-funds-2026-12-25)).
- **New kinds of data (night of 2026-12-25):** a desk search, no study run, nothing registered. 56 sources, none passes ([backlog](ideas_backlog.md#new-kinds-of-data-that-few-small-traders-use-2026-12-25)). One first check without returns is allowed, for drug trial records, after a person has read their current terms.
- **How strict is the entry check? (night of 2026-12-25):** simulated on made-up data, no return of ours looked at. No number changes, except the next point. Where the difference to SPY swings by 10% a year, true gains of up to about 6% hardly ever get through it, and with ten years of data the main test would find few of them either. If a source is recent and its gain hasn't faded, the check is stricter still. Two texts are new: the comparison at the same exposure to SPY is written down as information, and a refusal names its reason from a fixed list, from 2026-12-26 on ([backlog](ideas_backlog.md#how-strict-is-this-check-2026-12-25)). Holds of more than seven sessions: see "A main test for holds of months" below.
- **Part of a published gain we keep (night of 2026-12-25):** half, or three quarters if the same rule had been published before the source's first day. Replaces "all of it, if measured on days nobody chose from", which no waiting or running study used. Applies from 2026-12-26 on; no known idea passes because of it. Three quarters is derived, not measured ([backlog](ideas_backlog.md#which-part-of-a-published-gain-we-keep-2026-12-25)).
- **Several small gains in one book (night of 2026-12-25):** simulated on made-up returns, nothing registered. No book is worth a main test: the three ideas that fit the rules would pass in about 8 to 10% of cases ([backlog](ideas_backlog.md#one-book-of-several-small-gains-2026-12-25)).
- **A main test for holds of months: not built now (decided in the night of 2026-12-25).** On made-up data it would find a true 4% a year beyond SPY in about 3% of cases at a swing of 10%, a true 10% in 61% ([table](ideas_backlog.md#what-a-test-of-holds-for-months-would-find-2026-12-25)). It is built once an idea with outside evidence passes the sum "about 0.9 times the yearly swing" ([condition](roadmap.md#builds-that-would-open-new-tests)). Corrected: a study script without a strategy config can already run such a test, but its pass can't lead to a promotion (SPEC §4).
- **Known rules looked up again (night of 2026-12-25):** reading only, no study run, nothing registered. Over 90 published rules, 24 repeats by their dates, 17 by our rule (the other 7 come from sellers of such strategies), none passes the entry check ([list with every figure](known_rules_again.md)). Thin evidence: 13 of the 17 come from one unreviewed website, 15 give no t.
- **Selling short, looked at again (night of 2026-12-25):** stays off; the condition to reopen isn't met. Alpaca's page now names no borrow fee for shares that are easy to borrow; our cost model keeps 0.5% a year ([backlog](ideas_backlog.md#looked-at-and-dropped-without-a-test-2026-12-22), "Shorting on bad news").
- **A calm mix raised with borrowed money (night of 2026-12-26):** reading, arithmetic and made-up markets; no study run, nothing registered. Not expected to beat SPY at the same fall, and not provable; closed ([known approaches](known_approaches.md#can-a-calm-mix-with-borrowed-money-beat-spy-2026-12-26)).
- **Near misses aren't followed on new days (decided in the night of 2026-12-26):** formula and made-up results only; no study run, nothing registered. None gives a clear answer within two years. The calculation of 2028-01-10 stays the one planned forward test ([figures and the condition for an exception](ideas_backlog.md#why-near-misses-arent-followed-on-new-days-2026-12-26)).
- **Less noise instead of more gain (night of 2026-12-26):** reading and formula only; no study run, nothing registered. None of 27 entries earns a test through a hedge, a shorter window or more names; European funds (with a gain from before 2005) and QQQ after a weak close reach their need only on the kindest assumptions, and relatives or the rule itself failed here ([backlog](ideas_backlog.md#less-noise-instead-of-more-gain-2026-12-26)). Corrected on the way: the published 25 bps for Treasuries at month end are about 19 for IEF; no verdict changes.
- **Interest, fees and tax for a small live account (night of 2026-12-26):** public pages and arithmetic; nothing changed in code, limits or tests ([figures](live_readiness.md#what-is-certain-interest-fees-and-tax-2026-12-26), [proposals](roadmap.md#needs-a-human-decision)).
- **Ideas without a published figure, ranked for a first look (night of 2026-12-26):** 38 candidates, none worth it now; signal days counted, no return computed, nothing registered ([gates and the two best](ideas_backlog.md#which-idea-without-a-figure-deserves-a-first-look-2026-12-26)).
- **What funds really cost (night of 2026-12-26):** quotes of 20 funds on 60 days since 2016, 25 of them nervous; no return computed, nothing registered. SPY, QQQ and IWM cost 0.2 to 0.5 bps a side from 10:00 on, we charge 4. Nothing changed; the question is open ([figures](ideas_backlog.md#what-funds-really-cost-2026-12-26)).
- **Strategies with a capped loss (night of 2026-12-26):** 19 ideas with options or a small stake, by reading, arithmetic and made-up markets; no return computed on our data, nothing registered. None passes. The reason for closing one-year calls (K7, L9) is corrected ([figures](ideas_backlog.md#strategies-with-a-capped-loss-could-one-beat-spy-clearly-2026-12-26)).
- **Search map (night of 2026-12-26):** new page with every corner searched, why ideas failed, and a monthly list "Look again when..."; reading and arithmetic only, nothing registered. Event contracts at Alpaca refused because of their costs ([page](search_map.md)).
- **Better trading of the same signals (night of 2026-12-26):** reading and stored runs recalculated at other charges; nothing registered, the champion unchanged. Even free trading would only about equal SPY for its risk. New planning rule: large-stock strategies trade near the close, unless their gain lies in the morning ([figures](ideas_backlog.md#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26)).
- **The map's gaps read properly (night of 2026-12-26):** seven blanks again, the bought side alone; none deserves a study, but three count as unknown, not disproved. Three tests with our own data described and not run; no return computed, nothing registered ([page](search_map.md#the-other-nine-blanks)).
- **Trading near the close (night of 2026-12-26):** the closed ideas held against cheaper trading, and eight more ideas, one of them refused before; reading and arithmetic only, nothing registered. None passes, neither at 4 bps a side nor at the measured costs, which the owner hasn't approved ([closed ideas](ideas_backlog.md#does-trading-near-the-close-bring-a-closed-idea-back-2026-12-26), [the others](own_ideas.md#cheap-trades-near-the-close-2026-12-26)).
- **Forced traders and effects only a small account can use (afternoon of 2026-12-26):** three candidates by reading and arithmetic; no return computed, nothing registered. None passes ([figures](own_ideas.md#forced-traders-and-whole-dollar-prices-2026-12-26)).
- **No main test is planned for the first quarter of 2027 (decided 2026-12-27);** opened again if a clearly better idea appears. Two searches, reading and arithmetic only: the [three nearest ideas](ideas_backlog.md#which-idea-deserves-a-main-test-in-the-first-quarter-of-2027-2026-12-27) and [14 designs with many small bets](own_ideas.md#designs-with-many-small-bets-do-they-give-a-test-enough-power-2026-12-27), none above a 10% chance. Nothing registered, no points spent, count unchanged at 32,482.
- **No rule is fixed now to be followed on new days, no shadow added (decided 2026-12-27);** the exception for near misses is stricter: at least 2.2 times the yearly swing after our real costs, before 1.8 times before costs. Reading and arithmetic only, reviewed by no person; nothing registered, count unchanged at 32,482 ([entry](research_journal/2026-12-27-forward-rules.md)).
- **Nine areas reviewed (2026-12-27):** execution, costs, combining strategies, long holds, safeguards, new data, reliability. Calculations and simulations on made-up returns, reviewed by no person; nothing built, nothing registered, no rule or limit changed, count unchanged at 32,482 ([opportunities and what isn't worth it](ideas_backlog.md#nine-areas-reviewed-what-deserves-work-and-what-doesnt-2026-12-27)). One finding opens the switch planned for 2027-01-16 again: [the demotion rule removes healthy strategies too](ideas_backlog.md#the-demotion-rule-removes-healthy-strategies-too).
- **Demotion rules compared, twelve areas looked at again, five small ideas (2026-12-28):** made-up returns, reading and one count without returns; nothing built, nothing registered, no limit changed, count unchanged at 32,482. No rule tried reliably tells a healthy strategy from one whose edge is gone within a year ([table](ideas_backlog.md#the-demotion-rule-removes-healthy-strategies-too)); little is new in the [twelve areas](ideas_backlog.md#twelve-areas-looked-at-again-2026-12-28); none of the [five ideas](own_ideas.md#five-small-ideas-tax-losses-old-news-month-end-2026-12-28) is left for a study.
- **Five more by reading, arithmetic or made-up returns (2026-12-26 and 27):** [orders that wait](own_ideas.md#orders-that-wait-can-they-earn-the-spread-2026-12-26), [real records of rule-based funds](own_ideas.md#live-records-did-any-kind-of-rule-based-fund-beat-spy-2026-12-26), [how often a real gain would pass our rules](search_map.md#how-often-would-a-real-gain-pass-simulated-2026-12-26), [staying close to SPY](own_ideas.md#staying-close-to-spy-and-the-few-sure-savings-2026-12-27) and [who is forced to trade](own_ideas.md#who-is-forced-to-trade-fifteen-mechanisms-2026-12-27). No study, nothing registered, no rule changed.
- Written, not run yet: one calculation with the two frozen models, on 2028-01-10 (`docs/journal.md`, "Waiting"). The SPAC study (2026-12-23-spac-trust-value) was dropped on 2026-12-24, before the test. Filing gaps and insider purchases were both closed on 2026-12-23, so **no candidate is left for a main test in January 2027.** The points stay unspent (`docs/roadmap.md`, "Next", 3).
- Open question: what our own orders cost (paper fills can't tell, they are simulated and since 2026-12-23 never change a cost; `wf costs calibrate` only compares them, from 200 marketable fills; the daily sleeves' next-day fills no longer count). Quoted spreads are measured:
  `configs/costs/us_stocks.yaml` and `us_stocks_intraday.yaml`, from historical SIP quotes.
- News dataset (2026-12-20): `wf news fetch|status`, `data/news/` (point-in-time by `created_at`,
  `NewsStore.read(as_of=...)`). Alpaca's news starts 2026-04-29 (nothing in 2016-2026-03), source fiscal.ai
  (not Benzinga as SPEC §3.1 assumed): 64,621 articles for the 490 universe+core symbols to 2026-12-21, 433
  with news. One symbol tag per article (some wrong: Balfour Beatty -> BBY, Metacon -> META; broker actions
  tagged to the broker), published in half-hourly batches (99% at :00-:04 / :30-:34), results headlines 25 min
  to ~3 h after the release. Only ~7 weeks fall before the research cutoff: a forward dataset for now.
- Earnings dataset (2026-12-20): `wf earnings fetch|status`, `data/earnings/` (SEC 8-K Item 2.02 by EDGAR
  acceptance time, `tradable_session` = first open after it, `EarningsStore.read(as_of=...)`): 31,583 filings,
  441 CIKs, all 475 universe tickers mapped (87 `cik_overrides` entries for 76 delisted or CIK-changed
  tickers), 438 with filings (37 foreign 6-K filers and FRC have none; XOM shows only 2, a mapping fault found and fixed 2026-12-21, see the section on mid and small caps;
  since the fetch of 2026-12-22 the store has 32,101 filings, 136 of them XOM's). Daily-gap check 2016-2026: the
  largest open gap within +-3 sessions falls on `tradable_session` in 78% of big-gap filings; filings accepted
  intraday (8%) mostly lag a pre-market release (gap the session before). Nightly news + earnings refresh in
  the retrainer at 21:30 ET weekdays (`configs/data_refresh.yaml`).

## Research log (since 2026-12-20, oldest first)

One item a batch of studies, with the registry's trial count after it (a lower bound: at least one engine run was never logged, and diagnostic reruns are not counted); the count only grows, and the newest one must equal the README's
(`python -m walkforward.docs_check`). Outcomes in short; the index with every study is `docs/journal.md`. A "reference" or "lead" is as of its date.

- Agent 2026-12-20: staggered reversal falsified (Sharpe 0.45). Registry trial count 14,496.
- 2026-12-21: the lean ranker on the 15 core ETFs at a measured 4 bps round trip (IC +0.021, t 9.9, but Sharpe
  -0.34, < 1 bp gross in the top decile) and the champion blended with SPY or a sector sleeve (beta 1.1, no
  blend beats SPY's 0.86) both falsified. New: feature-set `label_round_trip_bps`, strategy
  `xs_reversal_blend`. Registry trial count 15,095.
- 2026-12-21 (later): residual reversal (rank net of beta x SPY or sector; `xs_reversal_residual`) and
  volume-conditioned reversal (skip heavy-volume losers; `xs_reversal_volume`) both falsified against the
  champion rerun at the same 80-session warm-up (best paired t 0.16; residual ranking does not lower beta).
  Registry trial count 16,795.
- 2026-12-21 (night): **phase-averaged champion: Sharpe 0.68 at 1x, 0.52 at 2x costs (the new reference, restated to 0.43 on 2026-12-22;
  SPY 0.86)**, the equal-weight book of 15 walk-forward runs at warm-ups 10-24 (every rebalance phase once);
  single phases range 0.27-0.88 (1x) and -0.01-0.74 (2x), so the stored 0.67 / 0.71 was one lucky phase at 2x.
  New `wf phases <run ids>` (`walkforward/research/phases.py`). Post-earnings drift on the SEC 8-K dataset
  (`earnings_drift`: buy after a +3% reaction net of SPY, hold 5 / 3) falsified: Sharpe 0.38 / 0.45 vs SPY
  0.86, no better than random entries into the same names. Registry trial count 22,031.
- 2026-12-21 (evening): calendar effects on SPY (`calendar_window`, SPY minute bars, cash otherwise: turn of
  month -1..+3, pre-holiday from the market calendar, pre-FOMC from the official statement dates in
  `configs/calendar/fomc_statements.yaml`) all falsified: Sharpe 0.40 / 0.32 / 0.55 vs SPY 0.84, none beats
  random entry, 50/50 SPY overlays at most 0.88 (t 1.21). Intraday momentum on SPY/QQQ (`intraday_momentum`:
  first half hour predicts the last) falsified: gross -0.6 bps a trade, Sharpe -3.6 at 8 bps; the positive
  correlation (t 3.9) is a tail effect (robust t 1.2). Registry trial count 22,371.
- 2026-12-21 (late evening): end-of-day momentum on SPY/QQQ big-move days (`big_move_momentum`: beyond 1 trailing
  sigma, 15:30 -> 15:59) falsified: gross +0.35 bps a trade, Sharpe -1.49 at 1x. Overnight-intraday tug of war
  (`overnight_reversal`: the 10 weakest trailing-overnight names, open to close, on the `intraday_entry` harness with
  daily bars only) falsified: IC +0.008 (t 1.89), gross +3.9 bps a trade, Sharpe -0.37 at 1x, -1.06 at 2x. Registry
  trial count 22,711.
- 2026-12-21 (night, last cheap test): the weak leads as an equal-risk portfolio (analysis of stored returns, script in
  `docs/research_journal/scripts/`, 2x configs in `configs/strategies/portfolio/`) falsified: Sharpe 0.16 / -0.85 at
  1x / 2x vs SPY 0.76; 0.84 / 0.60 without the overnight sleeve (t 0.18). Registry trial count 22,979.
- 2026-12-21 (night, overnight persistence): the 10 strongest trailing-overnight names, close to open
  (`overnight_persistence`: ranked at the open, bought at that day's close, on the `intraday_entry` harness; variant kept
  while in the top 20) falsified: +4.8 bps a night over the average eligible name (t 2.17) against 8 bps of costs, Sharpe
  0.32 at 1x, -0.47 at 2x (variant 0.61 / 0.47) vs SPY 0.86. Registry trial count 23,115.
- 2026-12-22: on the corrected top-100 list the champion's reference is **0.43** (was 0.68). Seven more studies at measured
  costs, none beats SPY: the reversal and post-earnings drift in mid and small caps, the champion's signal at the close,
  short-term momentum and range breakouts in mid caps held six sessions, the 30-minute model with costs by time of day (the
  only one that beats random picks; its 8.1 bps equal its costs) and an aggressive earnings-morning experiment. Built for
  them: the broad universe, its earnings filings, costs by liquidity and by time of day, and strategies that trade only at
  the close (last sections below). Registry trial count 26,971.
- 2026-12-22 (early morning): selling options falsified (weekly put index 0.26 vs SPY 0.55 since 2006; real SPY put spreads are
  market direction). The opening auction costs about 5.5 bps a side, but the champion's signal reaches only 0.89 without any
  costs, against SPY's 0.85: it stays on paper as a reference, not as a candidate. Orders that wait at the bid
  don't save the 30-minute model (0.01 vs 0.80): the winners leave without them. 779 wrong vendor closes corrected
  on read. Registry trial count 27,092.
- 2026-12-22 (morning): seven defined-risk option strategies on 18 years of real index option quotes, all falsified (best 0.49 vs
  SPY 0.56). Registry trial count 27,113.
- 2026-12-22 (midday): insider purchases (Form 4) held five sessions falsified; from the next open to the close they gain 27 bps over
  SPY before costs (exploratory), to be tested at real quotes. Registry trial count 27,123.
- 2026-12-22 (afternoon): index funds after a weak close falsified; weekly market timing by volatility or trend doesn't beat the market but
  roughly halves its worst fall. Outside requests (SEC, Nasdaq) use a generic client name. Registry trial count 27,134.
- Ten unusual timing ideas: none passes, but month-end rebalancing (stocks against bonds) was followed up and passes in four other
  countries together (t 2.97), but not since 2016 (t 0.64; without Canada -0.15). Registry trial count 27,165.
- Bitcoin ETF overnight and intraday Nasdaq breakouts (also at three times, on other funds and on top of SPY): falsified. Registry trial count 27,176.
- Seven flow ideas and their follow-ups: nothing holds on unused data; the municipal bond trend since 2016 is a small lead. Registry trial count 27,197.
- Stocks before expected earnings and dividend dates: falsified. Registry trial count 27,200.
- Month-end switch built as an engine strategy (`month_end_switch`): Sharpe 0.91 vs SPY 0.89 under the five-session holding limit, and its edge needs a sale at the closing price (an ordinary order in the last two minutes gets it on average). Not on paper. The run behind the 0.91 is not in the registry (correction at the end of journal 2026-12-22-month-end-tradable). Registry trial count 27,203.
- Six intraday ideas on index, sector and bond funds: falsified. Registry trial count 27,215.
- Forced sellers: municipal closed-end funds at New Year pass (+152 bps net beyond MUB, t 2.19; net of their leverage not significant, t 1.58 to 1.90); threshold rebalancing falsified. Registry trial count 27,217.
- Eight daily and weekly rules on liquid funds: none passes. The one-day rebound of the weakest sector funds shows before costs on unseen data, mostly in older years; a lead until spreads are measured. Registry trial count 27,236.
- Four index option rules held to expiry: falsified, almost no premium even before costs. Spreads of the municipal funds measured: 7.7 bps a side near the close. Registry trial count 27,248.
- The rebound of the weakest sector funds at measured spreads: +10.2% a year before costs, -0.5% after; a lead only if opening-auction orders avoid the spread. Registry trial count 27,250.
- The same rebound at real opening-auction prices: +13.8% a year before costs (t 3.07), +4.7% (t 1.06) after the registered charge; falsified, still a lead. Registry trial count 27,252.
- Held for the first half hour only: +2.2 bps a day before costs (t 1.50), -2.8 after; at three times -24. Falsified. Registry trial count 27,254.
- Third batch of option rules: all five falsified; put spreads over weekends only are a lead before costs (+$3.06 a trade, t 2.60, costs $6.39). Registry trial count 27,269.
- Weekend put spreads held to expiry: nothing before costs (t 0.01); a single put +$3.37 a trade after costs (t 0.28). Falsified. Registry trial count 27,275.
- Second batch of option rules (run after the third): all five falsified. The hedged skew is a weak lead before costs (+$6.93 a trade, t 3.74, with interest on the short sale; +$1.20, t 1.93, without; costs $11.97). Puts as crash insurance are worse than owning less SPY. Registry trial count 27,290.
- The hedged skew held to expiry: nothing before costs (t -0.11), the gain is only in the first five sessions. Falsified. Registry trial count 27,293.
- One account switching between published calendar effects: abroad it earned less than the index (5.5% against 6.7% a year); beyond its market exposure +3.4% (t 3.29), t 1.27 since 2007; nothing in the US. Falsified. Registry trial count 27,302.
- Buyback announcements away from earnings: 415 events, -11 bps beyond the control before costs, net t -0.85. Falsified. Registry trial count 27,309.
- Five stock rules that trade often: all falsified. Sharp falls without a filing and lagging small caps are positive after costs but not distinguishable from chance. Registry trial count 27,318.
- A weekly mix of stocks, Treasuries, property and gold: four rules falsified, no lead. Lower risk, but since 2016 no better per unit of risk than SPY plus cash; the test was too weak to prove the opposite. Registry trial count 27,325.
- One market moves first, a related one follows late: four intraday rules falsified. Three lost even before costs; bitcoin falls to an inverse Nasdaq fund had +2.2 bps a trade before costs, not significant, -2.8 after. Registry trial count 27,329.
- Short trends in bitcoin and ether (aggressive): three rules falsified. The four-week rule came closest (t 2.17, 2.39 needed) but fell deeper than a constant mix of equal exposure, and since 2021 its Sharpe is below SPY's; undecided rather than disproved, not tracked. Registry trial count 27,335.
- SPY over the night before the monthly option settlement: falsified. Nothing since 2022 (-3.4 bps net a night), and QQQ and IWM fail too; +14.6 in 2003-2021, the paper's years. The whole period's t (2.27, 2.5 needed) depends on the lag setting: 2.5 to 2.7 with 0 to 5 lags. Rules committed before the run. Registry trial count 27,338.
- Can cheaper trading rescue an effect that costs destroyed? Desk study on published results, no returns computed and no trials: no, and no new test. Found on the way: Alpaca's plan page doesn't include auction orders in the commission-free plan.
- 2026-12-23: a ranking model on 31 weak daily signals in mid and small caps: falsified, eight of nine conditions failed. 4.2% a year after costs against 9.4% for all eligible stocks; not clearly better than shuffled labels. Rules committed before the run.
  Registry trial count 27,341, without the trials of the volatility-gate study still running.
- 2026-12-23, 03:59 ET: the champion's volatility gate on the corrected list, 30 runs at 1x: fails. Sharpe +0.09 on average (0.15 needed), at 10 of 15 starts (12 needed), 0.69 against 0.59 for the champion alone. The shadow is the first to go. The champion's 0.43 is outdated: 0.59 on corrected data. Rules committed before the run.
  Registry trial count 32,441 (30 runs of 170 trials).
- 2026-12-23, 04:00 ET: insider purchases at real quotes: stop, the idea is closed. 31.7 bps before costs, 28.3 of costs, 1.1 more than SPY after them (17.1 needed). No main test in January; `insider-same-day` and `insider-forward` are closed without a look. Rules committed before the run. Registry trial count 32,445.
- 2026-12-23, 04:01 ET: the day's losers in the last half hour: both versions falsified. The ten worst +1.6 bps before 5.8 of costs, the two worst +0.7; the gate was 5. Rules committed before the run. Registry trial count 32,447.
- 2026-12-23, 04:17 ET: SPY's last half hour after negative dealer gamma: closed. +0.80 bps before 2 of costs (t 0.80), purchases alone -2.37 after costs; the published effect (6.63% of the day's move) is ruled out for these funds, 95% range -1.6 to 5.2%. Rules committed before the run. Registry trial count 32,452.
- 2026-12-23, 05:23 ET: filing gaps, costs only: stop, closed without running the study. Rule A's average round trip at real quotes is 29.9 bps (SE 0.53, 2,832 events, 18 without a quote), 15 were allowed; large companies 13.3, mid 18.6, small 37.8. No return computed. Rule committed before the run (57a128d). No trials: the count stays 32,452.
- 2026-12-23, evening (research agent): the reversal without losers that fell on results: falsified. +0.29 bps a day (t 0.51), a placebo +0.30. Rules committed before the run. Registry trial count 32,457.
- 2026-12-23, evening (research agent): the leaderboard's first place, the reversal bought at 09:45, measured again on the corrected list at measured costs: it doesn't stand. Sharpe 0.86 instead of 0.99 on its own years (SPY 1.14), 0.57 since July 2020 (SPY 1.01). Rules committed before the runs. Registry trial count 32,478.
- 2026-12-23, evening (research agent): five ideas dropped after counting, not run, no trials (2026-12-23-dropped-ideas).
- 2026-12-24, 18:26 ET: the champion's demotion reference with sales counted first, one run (`20261224-232633-8982885f`), valid. The floor is 2.6 to 4.9 points lower than with today's reference (after 63 sessions -21.2% instead of -17.6%), more than the 2 to 3 expected, so a demotion by it becomes less likely; the 15% limit stays. No pass and no lead: Sharpe 0.69 (SPY 0.89), 0.52 at 2x, no better than random entries. Nothing changes on paper until `buy_after_sells` is switched on (planned for 2027-01-02; *changed on 2026-12-27:* for 2027-01-16, and open again since that evening); the run's ID is entered in the same deployment. Rules committed before the run (bdf7dc0). Registry trial count 32,479.
- 2026-12-24, 20:07 ET (research agent): stocks, Treasuries and gold bought together after a day on which all three fell, three runs: falsified. +1.4 bps a trade before 8 of costs (t 0.18, 67 trades), 29.5 needed; days on which only some of them fell with SPY were no worse. Rules committed before the runs (1005e14). Registry trial count 32,482.

The sections below are the build log, oldest first.

## Milestone 0: repo setup (2026-12-15)

### Built
- `.gitignore` per SPEC §12.7, committed with the spec before any code. **Spec change:** the
  data/output rules are anchored to the root (`/data/`, `/models/`, `/reports/`, ...); unanchored, they
  would also have ignored the `walkforward/data`, `walkforward/models` and `walkforward/reports`
  source packages. §12.7 updated to match.
- `.gitattributes` forcing LF line endings (Windows checkouts, Docker builds).
- `walkforward.tooling.tracked_files`: fails if git tracks any Claude/agent file or secret. Runs as a
  pre-commit hook and as the first CI job. Its "claude" match is case-insensitive (stricter than
  `.gitignore`).
- `walkforward.tooling.protected_paths`: fails agent PRs (`agent/*` branches) that touch protected
  paths (SPEC §9.4), diffing with `--no-renames` so moving a protected file out of place is caught.
  Runs in `.github/workflows/protected-paths.yml`. Beyond the spec's list it also protects
  `walkforward/agent/`, `walkforward/tooling/`, `configs/system.yaml` (holds the agent budget),
  `pyproject.toml` (holds the coverage threshold), `uv.lock`, `Dockerfile`, `docker-compose.yml`
  and `.pre-commit-config.yaml`.
- Full package skeleton from SPEC §16. Unbuilt modules are docstring-only stubs naming their milestone.
- `walkforward.config`: pydantic models for `configs/system.yaml` (universe, live data cap, portfolio
  limits, agent cost caps, evaluator budget); unknown keys rejected; configs frozen; `config_hash`
  for run IDs. Validation enforces no leverage, max 5-day holds and per-run caps ≤ monthly budget.
- `wf` CLI (typer): `--version`, `wf config check`, and every SPEC §15 command registered as a stub
  that exits 2 with its milestone.
- `tests/test_layout.py` enforces "every module with code has a matching test file".
- `pyproject.toml` + `uv.lock` (Python ≥ 3.11; `.python-version` 3.12), ruff, `mypy --strict`
  (pydantic plugin), pytest with branch coverage ≥ 90% and warnings as errors.
- Multi-stage `Dockerfile` (`dev`, `prod`, `agent`), base images pinned by digest, non-root user,
  `TZ=America/New_York`. `docker-compose.yml` with all SPEC §14 services, `Makefile`, `.dockerignore`.
- CI: tracked-files check, ruff, mypy, pytest on 3.11 and 3.12, Docker builds (dev runs the suite
  with networking disabled; prod smoke test; agent build).
- README stub, MIT license, `.env.example`, local `CLAUDE.md` (git-ignored).

### Dependency note
- Added `pyyaml` (+ `types-pyyaml` for mypy), which the spec's list doesn't name but its
  "YAML configs validated with pydantic" rule requires.

### Results
- `make test` (Docker, dev image, no network): ruff clean, `mypy --strict` clean on 111 files,
  117 passed / 1 skipped (the repo self-check, which needs `.git`; it runs on the host and in CI),
  **coverage 100%** lines+branches (207 statements, 50 branches).
- Host, Python 3.12 and 3.11: 118 passed, 100% coverage. `pre-commit run --all-files` passes.
- `prod` image: runs as non-root `wf`, `wf config check` ok. `agent` image: Claude Code CLI, gh,
  Node 20, git present. `docker compose config` valid.
- `git ls-files`: 133 files, none matching the Claude/agent/secret patterns.
- CI green on GitHub after the repo was converted from git's SHA-256 object format to SHA-1
  (`actions/checkout` can't fetch SHA-256 commits); `init.defaultObjectFormat=sha1` set globally.

### Deferred / decisions
- Long-running services (`collector`, `runner`, `evaluator`, `retrainer`, `dashboard`) sit behind
  the `services` compose profile until their milestone, so `docker compose up` doesn't crash-loop
  placeholders. `runner-live` is behind `live`; `agent` behind `agent`.
- Agent container network restriction and its own git clone: milestone 7.
- Coverage badge needs an external service (e.g. Codecov account); CI badge only for now. CI uploads
  `coverage.xml` as an artifact.

### GitHub settings
- Branch protection on `main` is on: PRs required, all CI jobs and `protected-paths` required,
  no force-pushes or deletions. Admins can bypass in an emergency; the agent's token can't.
- Follow-up PR: `.env.example` must have blank secret values (tracked-files check reads the staged
  file); GitHub Actions bumped to their Node 24 releases.

## Milestone 1: data (2026-12-15)

### Built
- **Calendar** (`data/calendar.py`): NYSE sessions, holidays, half-days and one-off closures from
  `pandas_market_calendars`, offline; bar start times per session; "last final session" (closed at
  least 16 minutes ago); regular-hours mask.
- **Bar schema** (`data/bars.py`): `[timestamp, symbol]` UTC index, float columns, normalization,
  daily bars stamped at midnight New York.
- **Sources** (`data/sources/`): Alpaca bars, corporate actions and asset lists over plain HTTP
  (httpx) with a 190/min rate limiter, retries with backoff (429, 5xx, network) and page-token
  paging, every page counted; free-plan SIP 15-minute delay enforced. yfinance daily fallback (removed 2026-12-23)
  (separate dataset; its closes are split-adjusted). Wikipedia S&P 500 changes and NASDAQ Trader
  symbol directory parsers (stdlib HTML parsing, generic User-Agent).
- **Cache** (`data/cache.py`, `data/manifest.py`): `get_bars(symbols, start, end, timeframe)` per
  §3.4; fetches only missing sessions (empty sessions recorded too, so re-runs make 0 calls);
  symbols with the same gaps share requests; intraday requests chunked by month; atomic writes;
  SHA-256 per file for snapshot hashes; disk budget checked before fetching; `offline=True` never
  touches the network.
- **Adjustment** (`data/adjustments.py`, `data/corporate_actions.py`): raw bars plus corporate
  actions; split/dividend factors computed on read, point-in-time via `as_of`.
- **Quality report** (`data/quality.py`, `wf data quality`): errors for bad prices, duplicates,
  missing sessions and unexplained jumps; warnings for missing intraday bars and late starts;
  allowlist with reasons; Markdown and JSON reports.
- **Universe** (`data/symbols.py`, `data/universe.py`, `wf universe build|show`): candidates from
  Alpaca active+inactive assets plus S&P 500 removals since 2016, minus ETFs/funds and non-common
  issues; monthly top 100 by 20-day average dollar volume decided on the prior session; $10 raw-price
  and 60-session filters; daily corporate-action exclusion via `tradable_on`.
- **Secrets** (`walkforward/secrets.py`): keys from `.env`/environment as `SecretStr`; never printed.
- **CLI**: `wf fetch`, `wf data status`, `wf data quality`, `wf universe build`, `wf universe show`.

### Decisions and spec changes (SPEC updated)
- **Cache layout** `bars/<feed>/<timeframe>/symbol=<SYM>/<YYYY-MM|all>.parquet` instead of
  date/symbol (§3.2's layout would mean ~34k tiny files for minute data and millions for the
  universe's daily data). The collector (milestone 4) keeps date/symbol for its daily recordings.
- **Adjust on read, not Alpaca's `adjustment=all`:** cached adjusted bars go stale at every new
  split, and Alpaca adjusts relative to today, leaking future splits into past prices. Our factors
  match Alpaca's to within 0.2% across AAPL's 2020 4:1 split (integration test).
- **IEX history starts 2018-11-01 for daily bars and 2020-07-27 for minute bars** (probed),
  recorded in `data.history_start`; sessions before a feed's start count as unavailable.
- **Survivorship:** Alpaca's inactive list misses delisted names like TWTR, ATVI, SIVB, FRC, but
  serves their bars by symbol, so S&P 500 removals since 2016 are added to the candidate pool.
- **Renames:** Alpaca serves a renamed company's history under its current ticker (FB history is
  under META), so a renamed company appears under its current ticker throughout.
- **Quality allowlist** entries are scoped to a dataset and may use `*` for market-wide gaps.
- **Quality report** checks one symbol at a time so memory stays bounded for minute data.
- **Corporate-action exclusion** is a daily check (`tradable_on`), not only at the monthly rebalance.
- **UI requirements** added to the spec at your request (§11.1): design standard, 15 pages, safety
  rules, tests; built in milestone 8.
- Ruff: `PLR0917` (too many positional parameters) disabled project-wide; long lines and many
  returns allowed in `tests/` for literal API fixtures. mypy ignores missing types only for
  `yfinance` and `pandas_market_calendars` (no type information shipped).

### Known limitations
- Spin-offs are flagged but not price-adjusted (needs the spun-off company's price).
- A ticker reused by a different company later could mix two companies' histories under one symbol;
  rare among top-100 names, not yet detected.
- Delisted small/mid caps that were never in the S&P 500 and aren't in Alpaca's inactive list are
  still missing; they rarely reach the top 100 by dollar volume.
- Universe starts April 2016 (60 sessions of history needed from the 2016 data start).

### Results
- **Tests:** 265 passed (host, 3.12 and 3.11), 263 + 2 expected skips in Docker with networking
  off; **coverage 99.5%** lines+branches; ruff and `mypy --strict` clean (144 files); 3 live
  integration tests pass (`pytest -m integration --no-cov`).
- **Real fetch** (core ETFs; Alpaca free plan):

  | dataset | range | bars | API calls | time | size |
  |---|---|---|---|---|---|
  | sip/1Day (core) | 2016-01-04..2026-12-14 | 41,295 | 5 | seconds | 2.2 MB |
  | sip/1Min | 2016-01-04..2026-12-14 | 21,077,749 | 2,173 | 11.7 min | 710 MB |
  | iex/1Min | 2020-07-27..2026-12-14 | 7,296,195 | 787 | 4.5 min | 207 MB |
  | sip/1Day (6,819 universe candidates) | 2016..2026 | 12.1 M | 1,372 incl. actions | 8.8 min | 577 MB |

- **Re-runs hit only the cache:** every fetch and `wf universe build` re-run made 0 API calls.
- **Quality reports** (`reports/quality/`):
  - sip/1Day core: CLEAN, 0 errors, 0 warnings.
  - sip/1Min core: CLEAN, 0 errors; 15 warnings (missing minutes), including the real 14-minute
    market-wide circuit-breaker halts on 2020-03-09/12/16/18.
  - iex/1Min core: CLEAN, 0 errors, 15 allowed, 30 warnings. Allowed: Alpaca's IEX minute history
    has no bars at all on 2025-03-10 (re-queried; SIP and IEX daily exist), allowlisted with that
    reason. Warnings: IEX minute data starts 2020-07-27 (not 2018-11, which is IEX daily only),
    and quiet minutes (IEX is one exchange; also a partial gap on 2024-12-23).
- **Universe:** 6,804 candidates (of 33,616 Alpaca assets: 17,458 OTC, 6,589 ETFs/funds, 1,521
  non-common, 1,066 odd symbols excluded; +85 delisted S&P 500 names Alpaca no longer lists);
  129 monthly rebalances 2016-04..2026-12, exactly 100 members each, 475 distinct members, 14.6%
  mean monthly turnover. Sanity: META (as FB) in 2016, GME in Feb 2021; delisted TWTR, ATVI,
  FRC, MON, TWX among ~30 recovered names.

### Next
- Milestone 2 (engine) can read everything offline via `get_bars(..., offline=True)`.
- No keys beyond Alpaca were needed; FRED/SEC keys come with feature family J/L (milestone 5; FRED removed 2026-12-23).

## Milestone 2: backtest engine (2026-12-15)

### Built (`walkforward/engine/`, `walkforward/strategies/`)
- **`DataView` / `BarStore`**: bars (and any precomputed feature columns) as per-symbol numpy
  arrays; every accessor cuts at the current bar by binary search; asking for a later timestamp
  raises `LookaheadError`. Strategies never get the underlying store.
- **`Clock`**: every distinct bar timestamp across symbols, with session context.
- **Orders and fills** (`orders.py`): market, limit, stop; DAY/GTC; statuses; exit reasons
  (strategy, forced intraday close, forced holding limit); rejections log.
- **`SimBroker`**: next-bar fills; limit orders need a trade *through* the limit and never fill
  worse than it; stops fill at the worse of open and stop; partial fills capped at 10% of bar
  volume; no fills on halted/missing bars; sells before buys; buys capped by cash; with shorting
  off, sells can't overshoot into a short at fill time.
- **`DefaultCostModel`**: 4 bps per side + 5 bps per point of volume participation above 1%,
  $0 commission, borrow fee on shorts, stress multiplier (`costs:` in `configs/system.yaml`).
- **`Portfolio`**: cash, signed positions with average cost and open session, realized P&L,
  costs, dividends, fills and equity curve; splits and dividends applied to holdings.
- **`Backtest`**: the event loop; target weights or orders → orders with limits enforced (10% per
  position, 100% gross, no shorts, whole shares, no new intraday exposure near the close, no adding
  to a position being force-closed); forced exits (intraday flatten before each close including
  half-days; 5-session holding limit); corporate actions and borrow fees at session changes.
- **`Strategy` / `Context`** (`strategies/base.py`) and the **`BuyAndHold`** benchmark.

### Bugs found and fixed while building (all now covered by tests)
- DAY orders sent on a session's last bar expired before they could fill (every daily-bar order).
- With 15-minute bars no bar starts after 15:55, so the intraday flatten fired on the session's
  last bar and filled the next morning (positions held overnight). Found by the property test
  once it checked "never carried into a new session"; the exit now fills at the last bar that
  starts by the flatten time.
- Two open sell orders could both fill and oversell into a short with shorting off (found by the
  property test's independent cash replay: an unexpected borrow fee).
- The broker scanned every historical order on every bar (27M status checks for one month of
  minute bars); it now keeps an index of open orders. One month went from 5.3 s to 0.9 s.

### Results
- **Tests:** 335 pass (Python 3.12 and 3.11), 333 + 2 expected skips in Docker with networking
  off; **coverage 99.45%**; ruff and `mypy --strict` clean (158 files). Includes:
  - hand-computed accounting, fill-rule and cost tests;
  - lookahead: future access raises; an oracle that knows the next close still loses exactly the
    hand-computed $3,940 because it fills at the next bar;
  - doubling costs strictly lowers P&L;
  - property tests (hypothesis, random prices and random orders/targets, 5- and 15-minute and
    daily bars, liquid and thin volume): replaying the fill log independently reproduces cash and
    equity on every bar; cash never negative; gross never above 100% beyond price drift; costs
    never negative; no position older than 5 sessions; intraday positions flat from the flatten
    time and never carried overnight;
  - determinism.
- **Real data** (`pytest -m integration --no-cov`, needs the local cache):
  - Buy-and-hold SPY 2016-01-04 to 2026-12-14 on raw prices with real dividends: **+307.31%**
    vs SPY's adjusted return **+307.83%** over the same period, 0.13% of final wealth apart
    (costs $54, whole-share cash, dividends reinvested at the next open). Done-when met.
  - Speed: 2 years of minute bars for the 15 core ETFs (2.9M bars) with a busy intraday strategy
    (71k fills) in **~12 s** (target: a few minutes).

### Decisions
- Backtests run on raw prices with splits/dividends booked in the portfolio, not on adjusted
  prices: P&L matches a real account and order prices stay real.
- Forced exits are GTC market orders; in very thin symbols the volume cap can stretch an exit
  over more than one bar/day (documented in SPEC §4; property tests check the timing on liquid data).
- Benchmarks skip the holding-period and per-position limits only (they still can't use leverage).

### Next
- Milestone 3: baseline strategies 1-6, metrics, robustness checks, deflated Sharpe, experiment
  registry, strategy configs, run IDs, HTML reports and the `wf backtest`/`wf run`/`wf compare` CLI.

## Milestone 3: baselines and evaluation (2026-12-15)

### Built
- **Configs** (`walkforward/config.py`): `RunConfig` for `configs/strategies/*.yaml` (strategy, params,
  symbols, timeframe, feed, dates, seed, warm-up sessions, portfolio/cost overrides, sweep grid,
  walk-forward windows) and a `research:` section in `system.yaml` holding every robustness threshold.
  Seven configs: buy & hold SPY, ORB, VWAP reversion, RSI(2), overnight drift, cross-sectional
  reversal (long only) and its market-neutral variant.
- **Strategies 2–6** (`walkforward/strategies/`), each with a pydantic parameter model, causal
  vectorized signals in `prepare` (truncation-tested) and a name lookup (`registry.py`). Shared
  helpers: order sizing, flatten, a holding-period tracker, and the `adj_factor` column for
  split/dividend-adjusted signals.
- **Metrics** (`research/metrics.py`): every §7.1 metric from the equity curve and a FIFO round-trip
  trade list rebuilt from fills (splits rescale open lots); P&L by horizon and by hour of entry.
- **Deflated Sharpe** (`research/deflated_sharpe.py`): probabilistic Sharpe, expected maximum Sharpe
  of N trials, deflated Sharpe; matches the paper's worked example (0.9004).
- **Robustness** (`research/robustness.py`): block bootstrap, random-entry benchmark, delay wrapper,
  monthly/quarterly consistency, parameter plateau; verdicts as `Check`s.
- **Registry** (`research/registry.py`): SQLite runs / trials / holdout queries / model versions /
  promotions, global trial count and trial-Sharpe variance, leaderboard, `runs.csv`, champion lookup.
- **Runner** (`research/runner.py`): resolves a config against `system.yaml` and the research cutoff,
  loads exactly what's needed from the cache (offline) and hashes it, runs the strategy, the
  benchmark over the same sessions, the champion (once there is one), 2x-cost and delay reruns, the
  statistics and the sweep; walk-forward with parameter selection per training window and stitched
  test windows; artifacts per run; `reproduce`.
- **Reports** (`reports/html_report.py`): one self-contained HTML file per run (plotly.js inlined).
- **CLI**: `wf backtest` (`--fast`, `--no-report`, `--include-holdout`, `--author`), `wf run`,
  `wf compare`, `wf reproduce`.
- **Engine additions** (protected path): `DataView.cross_section` and `BarStore.bars_at` (fast
  paths), strategy cancel requests (`Context.cancel`), `portfolio.min_rebalance_fraction`.
- **Protected paths** extended to the code that judges and counts experiments: runner, registry,
  robustness, splits (research cutoff), reports, and their tests.

### Bugs found and fixed
- **Engine:** a pending intraday limit entry sent before the flatten window could fill inside it, after the
  engine's flatten check, leaving a position open at the close. Found by the property test (new random
  example); the engine now cancels the strategy's pending orders when it flattens. Regression test added.
- **Cross-sectional reversal:** the first bar (no lookback return yet) counted as a rebalance, delaying the
  first trade by `hold_sessions`.
- **Target weights** caused 1-share trades as equity drifted; fixed with the rebalance band above.
- **Speed:** a 10-year minute-bar run took 5 minutes. Profiling found per-bar calendar lookups (pandas
  indexing), per-row `Bar` construction, a per-row symbol loop in `BarStore`, a Python-level
  regular-hours filter and a second full read of the minute bars for adjustment factors. Now 2.2 minutes,
  identical results.
- Config hashes included output folders, so identical runs got different IDs in different folders.

### Decisions
- Default research period ends at the research cutoff (today minus 6 months, now 2026-06-15); the
  holdout stays unseen until the milestone 6 evaluator.
- Trials counted for the deflated Sharpe: main runs, sweep points and walk-forward windows. Diagnostic
  reruns (2x costs, delay) and benchmark runs are logged but not counted; reproductions log nothing.
- Data snapshot hash = hash of exactly what the run loaded (in-range bars, actions, benchmark, universe),
  not whole manifest partitions: daily data lives in one file per symbol that changes at every fetch,
  which would make every daily run look stale.
- `walkforward/research/walk_forward.py` stays a stub for milestone 5's model retraining; the baseline
  walk-forward (parameter selection) lives in the runner, its windows in `splits.py`.
- Baselines run on SIP bars (full-market volume for realistic fills); IEX-trained models come in milestone 5.
- Reports are light mode only (documents for reading and printing); the dashboard (milestone 8) gets
  both modes.

### Results on real data (research period 2016-01-04 to 2026-06-15; costs on; 1x unless noted)
Every config was run with `wf backtest` (benchmark, 2x costs, delay, bootstrap, random entries,
sub-periods, sweep) and `wf run` (walk-forward: 24-month training, 6-month test windows, stitched
from 2018). Registry wiped first, then all runs one at a time: **685 trials** logged in total.

| Config | Kind | Sharpe | SPY Sharpe | Return | SPY return | Max DD | Trades | Costs paid |
|---|---|---|---|---|---|---|---|---|
| Buy & hold SPY | backtest | 0.90 | 0.90 | +338% | +338% | -34% | 0 | $52 |
| Cross-sectional reversal (long) | walk-forward | 0.67 | 0.86 | +270% | +223% | -55% | 6,043 | $57,462 |
| Cross-sectional reversal (long) | backtest | 0.49 | 0.91 | +159% | +327% | -48% | 6,417 | $58,867 |
| Cross-sectional reversal (neutral) | backtest | 0.20 | 0.91 | +18% | +327% | -21% | 7,251 | $38,716 |
| RSI(2) core ETFs | backtest | 0.20 | 0.90 | +9% | +338% | -15% | 1,198 | $9,248 |
| RSI(2) core ETFs | walk-forward | 0.01 | 0.81 | -1% | +213% | -15% | 933 | $6,786 |
| Overnight drift (4 index ETFs) | walk-forward | -0.56 | 0.81 | -23% | +213% | -26% | 8,420 | $58,547 |
| Overnight drift (4 index ETFs) | backtest | -0.65 | 0.90 | -29% | +338% | -31% | 10,504 | $69,710 |
| Opening range breakout | walk-forward | -2.29 | 0.81 | -74% | +213% | -75% | 17,718 | $79,344 |
| Opening range breakout | backtest | -2.40 | 0.90 | -81% | +338% | -82% | 23,508 | $92,030 |
| VWAP reversion | walk-forward | -4.54 | 0.81 | -90% | +213% | -90% | 22,672 | $81,027 |
| VWAP reversion | backtest | -6.13 | 0.90 | -98% | +338% | -98% | 44,955 | $97,473 |

What this says (honestly: **no baseline beats buy & hold SPY after costs**):
- **Cross-sectional reversal on stocks is the only one with a signal.** It passes cost stress,
  the bootstrap (Sharpe interval above 0), the delay test and the parameter plateau, and its
  walk-forward made more money than SPY over the same period. But its Sharpe is lower than SPY's,
  its drawdown deeper (-55%), it fails the random-entry test (picking random stocks with the same
  holding times does about as well, so much of its return is market beta), and with 685 trials its
  deflated Sharpe is 0.00. The market-neutral version, which removes the beta, is left with
  Sharpe 0.20 and fails cost stress. (2026-12-25: about 0.18 and +16% instead of +18% with corrected
  dividends, an estimate; see "Dividends that Alpaca lists wrongly".)
- **Overnight drift has a gross edge that costs eat.** It is the only intraday-family strategy
  that beats random entries, and before costs it made about +$40k; after ~$70k of costs it
  lost 29%. SPY's own split over the period: $1 grew to 2.46 from overnight moves alone and
  1.79 from intraday moves alone (4.41 close to close).
- **ORB and VWAP reversion have no edge before costs** (ORB's costs ≈ its losses; VWAP's gross P&L
  is about zero) and trade so often that 8 bps per round trip destroys them.
- **RSI(2) on ETFs** is barely positive in the full-period backtest and flat out of sample.
- Walk-forward results are close to the full-period ones, i.e. the parameter choice hardly
  matters, which is what the plateau checks also show.

Takeaway for milestone 5: the bar is SPY's 0.9 Sharpe, and costs are the main enemy at short
horizons. Edges need to be large per trade (or trades rare); the overnight effect and
cross-sectional reversal are the starting points with real gross signal.

Runtime (one at a time): daily configs 2 s to 2.5 min each; minute-bar backtests with
robustness 2-15 min; the VWAP walk-forward (17 windows x 9 parameter points) 34 min. Running four
minute-bar jobs in parallel exhausted the machine's free memory (~3 GB per job); run them one
at a time.

### Tests and checks
- ruff clean, `mypy --strict` clean (180 files), pre-commit passes.
- pytest on Python 3.12 and 3.11: **457 passed**, coverage **99.0%** lines+branches.
- `make test` (Docker, network off): 455 passed, 2 skipped (they need `.git` / `.env.example`).
- Integration (`pytest -m integration --no-cov tests/integration`, real cache): 6 passed, including the
  new research check: RSI(2) on the core ETFs runs end to end, closed-trade P&L + open positions +
  dividends equals net P&L to the cent, and `reproduce` gives an identical fingerprint.
- Every strategy feature has a truncation (lookahead) test; the deflated Sharpe matches the paper's
  example; metrics are checked against hand-computed values.

### Next
Milestone 4: paper trading v1 (order management core, live runner on the best baseline, Alpaca
paper, alerts, collector, shadow comparison, feature parity checks). Candidate for the paper
champion: cross-sectional reversal (long) is the best baseline but trails SPY; it will run as the
first paper strategy to exercise the pipeline, with SPY as the bar to beat.

## Milestone 4: paper trading v1 (2026-12-16)

Goal: the best baseline trading the Alpaca **paper** account every day through the same order
management, risk and reconciliation code live trading will use; intraday data and real intraday
fills recorded from day one (user's priority: the edge has to be found at minutes-to-hours).
Nothing here can reach a live endpoint.

### Built
- **Shared sizing** (`engine/sizing.py`, protected): target weights -> share orders, used by the
  backtest *and* the live runner (the backtest was refactored onto it; results unchanged).
- **Config** (`paper:` in `system.yaml`, `PaperConfig`): schedule, guards and thresholds; **sleeves**
  (a strategy + its own paper account, order type, risk limits) and **shadows**. Two sleeves:
  `xs_reversal_long` (champion, main paper account, limit-on-open) and `orb_probe` (intraday execution
  probe, second paper account `ALPACA_INTRADAY_*`, marketable limits). Shadows: VWAP reversion and
  overnight drift on live IEX bars.
- **Mode guards** (`live/guards.py`, `live/approval.py`): the paper path accepts only Alpaca's paper
  host and refuses to start if it can see `.env.live`, `LIVE_TRADING_ENABLED` or live keys. The live
  path's two-key check (`.env.live` flag + unexpired `live_approval.yaml` naming the exact version) is
  built and tested; nothing can write an approval (milestone 10).
- **Brokers** (`live/brokers/`): one interface; `AlpacaPaperBroker` (httpx, rate-limited, reads retried,
  submits never retried blindly; errors split into rejected / unavailable / unknown-outcome) and
  `SimLiveBroker` (in-memory, engine cost model, failure injection for tests).
- **OMS** (`live/oms.py`): SQLite order state machine new -> submitted -> accepted -> partially filled ->
  filled / cancelled / rejected / expired, every transition logged, illegal ones raise. Deterministic
  `client_order_id` from (sleeve, version, decision time, symbol, side); the order is stored as
  `submitted` before the request goes out and looked up by id before any resend, so retries can't
  double-submit. Fills recorded with the decision-time price (slippage per fill). Audit events table.
- **Pre-trade risk** (`live/risk.py`): independent veto: tradable/active asset, reference price, price
  collar, no shorts, market/stop orders only to reduce, max order value, max position, max gross (1x),
  buying power, orders per minute. Reducing orders always pass the exposure limits.
- **Reconciliation** (`live/reconcile.py`): positions and open orders must match exactly (halt), cash
  against baseline minus fills (warning: dividends). First start requires a flat account. Clock drift
  and stale-data checks.
- **Runner** (`live/runner.py`, `live/driver.py`, `live/inputs.py`): runs the strategy's own code on
  live bars (same frame, same `prepare`, `on_bar` with the real account; strategy state persisted).
  Daily sleeves: decide 16:20 ET -> store orders; submit 09:20 (reconcile, risk, send); fill check 09:45.
  Intraday sleeves: minute loop, marketable limits, protective stops, no entries on stale bars or near
  the close, engine-style flatten from 5 minutes before the close with re-pricing. Kill switch (`STOP`
  file), daily loss limit (flatten + halt), holding-period exits, startup reconciliation before trading.
- **Shadows, tracking, parity** (`live/shadow.py`): nightly replay of each shadow and of each paper
  sleeve through research's runner on forward data; paper-vs-simulated equity gap and per-fill price
  difference (bps) saved per sleeve; live signal snapshots recomputed from the historical cache and
  compared (parity).
- **Service + schedule** (`live/scheduler.py`): APScheduler jobs in New York time, each checking the
  trading calendar; jobs that raise are alerted, never fatal. Month-end refresh of the stock universe.
- **Alerts + heartbeat** (`monitoring/`): Discord and/or Telegram webhooks plus `logs/alerts.log`;
  never raise; duplicates suppressed for 30 minutes. Heartbeat files drive the Docker healthchecks.
- **Collector** (`data/collector.py`, `data/live_bars.py`): core ETFs then universe stocks by rank; the
  first 30 stream bars *and quotes* over the websocket (cap never exceeded), the rest are polled each
  minute; Parquet by date/symbol; end-of-day coverage check against IEX history (gaps alert) and a
  daily cross-sectional snapshot (breadth, dispersion, sector returns).
- **CLI**: `wf paper` (service), `wf paper check|status|halt|resume|flatten|eod|health`, `wf collect`,
  `wf alerts test`. Docker: `collector` and `runner` with heartbeat healthchecks (`make collect-up`,
  `make runner-up`).

### Decisions and spec changes (SPEC updated)
- **One paper account per sleeve.** Sharing an account would mean attributing positions between
  strategies and reconciling a mix; separate accounts keep each sleeve's books exact. The intraday
  probe needs a second Alpaca paper account (keys not yet created: until then it runs as a shadow).
- **Intraday probe = ORB on core ETFs.** It lost money in the backtest; it's there for the data:
  real minute fills (decision vs fill price by time of day and order type) for the cost model, which
  milestone 3 showed is the main obstacle at short horizons. Its signal is price-based, so the IEX/SIP
  difference matters least.
- **Shadows are nightly replays**, not a parallel live loop: identical results (deterministic, causal
  simulated broker), research's code, no extra moving parts.
- **Websocket ownership:** Alpaca's free plan allows one market-data websocket per account, so the
  collector owns it; the runner polls REST once a minute (one batched call).
- **Daily orders are limit-on-open** (TIF `opg`, limit 3% through the last close; risk collar 5%) to
  get the backtest's next-open fill with a cap on gaps. Unfilled ones expire; the next decision
  re-targets.
- **Paper data is forward data**, outside the research period; shadows and tracking read it with
  `include_holdout=True` in deterministic code only. Shadow replays are monitoring, not trials: they
  are not added to the registry's trial count.
- **Halts need a human**: a reconciliation mismatch, clock drift or the daily loss limit halts the
  sleeve until `wf paper resume <sleeve>`. The kill switch keeps positions (`wf paper flatten` closes them).
- Added an APScheduler mypy override (no type information shipped), `alpaca_intraday_*`, webhook and
  Telegram fields in `Secrets`, and a public `research.runner.run_symbols`.

### Known limitations
- Halt detection uses Alpaca's asset `tradable` flag; LULD pauses aren't streamed yet (the stream has
  `subscribe_trading_statuses`; candidate for milestone 9 together with chaos tests).
- The paper account's dividends show as a cash warning in reconciliation (not modelled as orders).
- Cost-model calibration from the recorded fills, promotion gates and challenger rotation are
  milestone 6; the runner, collector and alerts run only while this machine is on (hosting: milestone 9).

### Results
- Paper account (read-only check, 2026-12-16): `xs_reversal_long` account flat, equity $100,000.00,
  clock within 5 s of Alpaca's. `orb_probe`: second paper account added the same day (separate account
  confirmed), flat, $100,000.00. Discord test alert sent.
- First trading session: 2026-12-17 (decision after the close, orders at the 2026-12-18 open).

### Tests and checks
- ruff clean, `mypy --strict` clean (209 files).
- pytest (Python 3.12): **614 passed**, coverage **98.6%** lines+branches; the new live/collector/engine
  tests also pass on 3.11. `make test` (Docker, network off): 612 passed, 2 skipped (need `.git` / `.env.example`).
- Live package coverage: risk 100%, OMS 99%, reconcile 99%, brokers 98-100%, runner 93%.
- Integration (`pytest -m integration --no-cov tests/integration/test_paper_account.py`, real paper
  account, read-only): 2 passed.
- Required tests from SPEC §13 covered: every OMS transition and illegal transitions; idempotent ids
  (timeout before/after accept, duplicate at broker, crash and restart); crash recovery reconciles
  before trading; stale data blocks entries; collar and every risk limit veto; mode guards (paper refuses
  live endpoint/keys/`.env.live`; live refuses without both keys, expired or mismatched approval); runner
  with a mocked broker places the expected orders for given targets; kill switch, loss limit, holding
  limit, intraday flatten; websocket cap never exceeded; feature parity on fixtures; alerts mocked.

### How to run
```
docker compose run --rm cli paper check    # read-only: keys, equity, positions per sleeve
make runner-up                             # the service, leave it running
make collect-up                            # the collector
docker compose run --rm cli paper status   # halts, kill switch, heartbeat, positions
uv run wf paper halt                       # kill switch, works everywhere; undo: `docker compose run --rm cli paper resume --all`
```

### Next
Let the paper runner and collector run every trading day. Milestone 5 (own models) starts from the intraday data this builds: IEX minute bars,
quotes (spreads) and real fills.

## Milestone 4 deployment fixes (2026-12-16, found in the first minutes of running in Docker)
- **SQLite across threads:** the scheduler opened each sleeve's order database on the main thread and
  ran jobs on worker threads, so the heartbeat job failed (the guarded job alerted, as designed). The
  scheduler now has a single worker (jobs never overlap) and the connection allows cross-thread use.
- **Secret in a log:** httpx's INFO logging wrote the Discord webhook URL into `logs/paper.log`. Service
  logging now keeps HTTP client loggers at WARNING (`QUIET_LOGGERS`); the URL was redacted from the
  local logs (never committed: `logs/` is git-ignored). Test added.
- **Stale Docker images:** uv's build cache keyed the project wheel on `pyproject.toml` only, so a
  code-only change produced an image with the old package. The Dockerfile now reinstalls the project
  package on every build, and `make runner-up` / `make collect-up` rebuild and recreate the container.
- Services running since 2026-12-16 02:28 ET: `walkforward-runner-1`, `walkforward-collector-1`
  (both healthy). Logs: `logs/paper.log`, `logs/collector.log`, `logs/alerts.log`.

- **Readable service log (2026-12-16, first session):** `logs/paper.log` was only APScheduler job lines
  every 30 s, and decisions, orders and fills lived only in the OMS database. The scheduler logger is now
  quiet (WARNING), and the OMS logs every order state change (rejections as warnings), every fill with
  its slippage against the decision price (positive = worse), and every non-empty decision or failed
  check. Runner redeployed at 13:28 ET mid-session and reconciled cleanly (stops stayed at the broker).

- **Intraday exits vs open stops (2026-12-16, found before the first 15:50 exit):** ORB's exit cancels
  the protective stop and sells in the same minute, but Alpaca cancels asynchronously (`pending_cancel`).
  The risk module counted the still-open stop plus the exit as a short sale and **vetoed every exit**
  (a Discord alert each, the exit a minute late; Alpaca would also reject a sell of shares a stop holds).
  The runner now waits up to `paper.cancel_confirm_seconds` (5 s) for cancels to be confirmed before
  sending new orders in those symbols, and skips a symbol to the next bar (`cancel_unconfirmed` event)
  if a cancel is still pending; the clock flatten waits the same way. The simulated broker can now model
  asynchronous cancels and shares held for open orders; regression tests cover both paths. Runner
  redeployed at 13:39 ET with 8 ORB positions open (reconciled cleanly).

## Milestone 5: own models (plan, 2026-12-16)

Goal: our own alpha models through the same evaluation as the baselines, **intraday horizons first**
(user's priority: the edge has to be found at minutes-to-hours). Bar to clear: SPY's ~0.9 Sharpe
after costs, and costs are the main enemy at short horizons (milestone 3).

### Data (one-off fetch, background)
- **IEX minute bars** (the live feed, §3.5: train the way you trade) for every stock that was in the
  point-in-time universe since 2020-07-27 (354 symbols) plus the core ETFs: an estimated ~5 GB,
  ~2 hours of rate-limited fetching. Quality report over it; allowlist verified gaps.
- Daily horizons use SIP daily bars (already cached; decisions use bars older than the delay).

### Build, in order (each with hand-computed and truncation/lookahead tests)
1. **Feature framework** (`features/base.py`, `registry.py`, `store.py`, `availability.py`):
   a feature declares family, lookback, source, **feed**, availability lag and cost; computed per symbol,
   causal, rolling/cross-sectional normalization only; feature store in Parquet keyed by feature-set
   hash; built per symbol-month so memory stays bounded (the machine has ~11 GB free).
2. **Decision grid**: intraday decisions every 15 minutes from 09:45 to 15:45 ET on IEX bars (sparse IEX
   minutes forward-filled for prices only, with a staleness feature); daily decisions at the close.
3. **Families A–F, H, I, M** (price action, trend, momentum, mean reversion, volatility, volume/flow,
   relative/cross-sectional, regime/breadth, calendar), ~50 features to start (the cap of §6.2).
4. **Labels** (`labels/`): forward return over 15 min, 60 min, to the close, 1, 3, 5 days, **net of
   estimated round-trip cost**; triple-barrier labels for classifiers.
5. **Validation** (`research/purged_cv.py`, `research/walk_forward.py`): purged, embargoed k-fold for
   tuning; walk-forward retraining (rolling train window, next block out of sample, stitched) for the
   headline numbers. Research cutoff and holdout rules unchanged; every fit counted as a trial.
6. **Models** (`models/`): regularized linear/logistic first, LightGBM only if linear shows signal;
   seeded and deterministic; permutation/SHAP importance with clustered importance and a stability check
   across folds; **model registry** (version, feature-set hash, window, data hash, commit, params, metrics).
7. **Model strategy** (`strategies/model_strategy.py`): trade only when predicted edge > 2x estimated
   round-trip cost; size by edge and inverse volatility under the portfolio limits; one strategy per
   horizon, through `wf backtest`/`wf run` like any baseline (costs 1x/2x, robustness, deflated Sharpe).
8. **Ablation** (`wf features ablate --family X`): a family stays only if walk-forward results improve
   at 1.5x costs; results in the registry and journal.
9. **`wf market`**: current regime snapshot (trend, volatility, breadth, dispersion, correlation).
10. Docs, results table (failures included) and the paper-trading hookup: a model that passes the gates
    can become a shadow in `paper.shadows` (promotion itself is milestone 6).

### Later phases of §6.2 (separate milestones/PRs, each with ablation)
J (cross-asset/macro), then G (microstructure: the collector's quotes become useful after a few
months of recording), then K and L.

### Dependencies
None new: lightgbm, shap and scikit-learn are already in the lockfile.

## Milestone 5: own models (built and first results, 2026-12-16)

### Built
- **Data:** IEX minute bars for every point-in-time universe member since 2020-07-27 plus the core ETFs
  (369 symbols, 131.5M bars, 4.0 GB); SIP daily bars refreshed for current members.
- **Feature framework** (`features/base.py`, `registry.py`, `store.py`): `@register` declares family,
  kind (intraday/daily), lookback and cost; `SymbolFrame` puts a symbol's sparse IEX minutes on the full
  session grid (prices forward-filled within the session only, plus a staleness feature); cross-sectional
  features run on the assembled panel. The feature store (`data/features/<set>-<hash12>/`) is keyed by a
  hash of the feature specs, their source code and the dataset parameters; builds are per symbol and
  resumable; membership is point-in-time.
- **Features:** 50 intraday features in families A–F, H, I, M (`intraday_v1`) and 36 daily features
  (`features/daily.py`, `daily_v1` on SIP daily bars since 2016). Each has a hand-computed test and a
  truncation test.
- **Labels** (`labels/`): forward returns net of a round-trip cost (2 × 4 bps): 15 min, 60 min and to
  the close (entry at the next bar's open, never across the session) and 1/3/5 days (next open to open);
  triple-barrier labels.
- **Validation:** purged, embargoed k-fold (`research/purged_cv.py`) for tuning inside each training
  window; walk-forward retraining (`research/walk_forward.py`) for every headline number.
- **Models** (`models/`): ridge, logistic and LightGBM (seeded, deterministic) behind one interface,
  with in-fold preprocessing (median fill, clipping, standardization); clustered importance and a
  stability check across windows; model versions in the registry; artifacts in
  `experiments/models/<version>/`, a report in `reports/models/<version>.md`.
- **Model strategy** (`strategies/model_strategy.py`, registered as `model`) for shadows and sleeves.
- **Ablation** (`wf features ablate`; Sharpe at 1.5x when both runs trade enough, otherwise paired IC), **`wf market`** (regime snapshot) and a research journal
  (`docs/journal.md`).

### Decisions and deviations
- **Out-of-sample evaluation is a panel simulation, not the event engine.** The engine can't hold the
  minute bars of a 350-stock universe in memory, so walk-forward predictions become trades with the
  §6.5 rules (edge > 2× cost, at most 10 positions, 10% each, long only) and each trade earns its net
  label, at 1x, 1.5x and 2x costs. The `model` strategy runs the same predictions through the engine for
  chosen symbols (SPEC §6.4).
- **Daily dataset added** (not in the plan): the user asked that every horizon be tested, and daily
  features on 10 years of SIP bars cost little.
- **Ablation rule changed after the first run.** The planned rule (Sharpe at 1.5x decides) dropped price
  action because the run without it made **3 trades** in five years and scored a Sharpe of 0.61. Now
  Sharpe decides only when both runs make at least `ablation_min_trades` (100) trades; otherwise the
  paired per-session IC difference decides. The nine ablations were re-judged from their saved
  predictions (no retraining); both verdicts are in the journal.

### Results (out of sample, walk-forward, research period only; SPY Sharpe 0.80 over the intraday sessions, 0.81 over the daily ones)
| Model | Label | IC (t) | Trades | Sharpe 1x / 1.5x / 2x | Verdict |
|---|---|---|---|---|---|
| ridge_15m | 15 min | +0.0153 (13.4) | 77 | −0.17 / −0.23 / −0.29 | real ranking signal, too small for costs |
| lgbm_15m | 15 min | +0.0125 (11.1) | 8,373 | −1.07 / −1.69 / −2.26 | trades far more, loses −6.4 bps/trade |
| ridge_60m | 60 min | +0.0054 (2.7) | 4,431 | −0.54 / −0.90 / −1.25 | weak signal |
| lgbm_60m | 60 min | +0.0067 (3.2) | 13,141 | −0.20 / −0.73 / −1.25 | −1.5 bps/trade net (+6.5 gross): closest to break-even |
| ridge_close | to close | −0.0008 (−0.2) | 9,464 | −0.77 / −1.06 / −1.35 | no signal |
| ridge_1d | 1 day | −0.0002 (−0.1) | 8,946 | −0.06 / −0.23 / −0.41 | no signal |
| ridge_3d | 3 days | −0.0027 (−0.6) | 5,001 | 0.26 / 0.16 / 0.05 | positive from market beta, not the model |
| ridge_5d | 5 days | −0.0059 (−1.3) | 3,444 | 0.13 / 0.07 / 0.01 | deciles hint at reversal |

Deflated Sharpe is 0.00 for all of them: **no model passes**, and nothing goes to the shadows.
The deciles of ridge_15m are monotonic, but the spread between the top and bottom decile is about
1.2 bps gross against 8 bps of round-trip cost. The signal is real but much smaller than the cost of
trading it.

Ablation on ridge_15m (paired-IC rule): **price action (A)** +0.0063 IC (t 7.8) and **relative to
market (H)** +0.0060 (t 10.9) carry the signal; regime (I) +0.0005 (t 2.3) keep; trend (B) −0.0012
(t −3.7), momentum, mean reversion, volatility, volume/flow and calendar drop (all |gain| ≤ 0.0005).

Follow-up: **ridge_15m_lean** (families A, H and I only, 24 features) raised the IC to **+0.0192 (t 15.5)**,
the strongest ranking signal so far. But its predicted edge cleared 2× cost only 20 times in five years:
Sharpe 0.10 / 0.06 / 0.01, total return +0.2%. That is still no pass.

### What this says, and next steps
1. **The intraday signal is real and stable; the problem is cost.** A 15-minute stock-picking edge of about
   1–2 bps gross can't pay 8 bps round-trip with marketable orders. Ways to use it anyway:
   (a) **cut the cost**: passive limit entries, with fill rates calibrated from the ORB probe's real
   paper fills (the probe exists for exactly this);
   (b) **use it as an overlay** at no extra cost: time the entries of strategies that trade anyway
   (the reversal champion's open, ORB) or veto bad ones;
   (c) **longer holds with the same ranking**: the 60m IC is weak, so look at 30m and at exits
   triggered by the signal flipping rather than a fixed horizon.
2. **Labels for larger moves**: meta-labeling and triple-barrier classifiers on event bars (gaps, opening
   range breaks, volume shocks), where a gross move can exceed the cost.
3. **Daily horizons**: no linear signal from these features. The 5-day deciles point to reversal, which
   the cross-sectional reversal champion already trades. Next is LightGBM on daily labels, then
   families J (cross-asset) and K/L (events), with ablation.
4. **Trial hygiene (fixed)**: the overnight ablations retrained the base model for every family
   (ridge_15m was fit 10 times with an identical config, each fit a counted trial, which makes deflated
   Sharpe needlessly harsh). `wf features ablate` now takes several `--family` options and trains the
   base model once.
   *Note of 2026-12-22:* with 27,335 trials (standard deviation of annual Sharpes 1.74) the hurdle is an annual Sharpe of about 7.1, to be exceeded with 95% certainty. No realistic strategy can pass, so a failed
   deflated Sharpe says little; it errs on the strict side. The owner approved a new rule the same evening ([proposal](multiple_testing_proposal.md); "Main tests" below).
5. **lgbm_60m is the closest to break-even** (+6.5 bps gross per trade vs 8 bps cost, 13k trades). A
   few basis points of cost saved, or a stricter edge threshold, could tip it: the first target for (1a).

### Tests
774 passed (9 integration deselected), coverage 98.7%; ruff, ruff format and mypy --strict clean.

## Milestone 6: champion and challengers (plan, 2026-12-16)

Goal (SPEC §8, §3.3, §9.4): forward data decides. Challengers run as shadows next to the champion,
costs come from our own fills and quotes instead of a fixed guess, the holdout is queried only through a
budgeted evaluator, and promotion/demotion follows §8.3 automatically (paper only). Ordered by what
helps the short-term edge soonest: M5 showed **cost** is what blocks the intraday models.

### Build, in order
1. **Cost calibration** (`costs/calibration.py`, `wf costs report|calibrate`):
   - *Spreads now*: the collector has recorded IEX quotes since 12-16. Estimate the half-spread by symbol
     and time of day (quoted, and effective from our fills), and the share of minutes with a usable quote.
   - *Slippage from fills*: every paper fill has its decision price. Fit slippage against spread,
     volatility, time of day and order size once ≥ 200 fills exist (§3.3; the ORB probe makes about
     5–10 a day). Below that, report only and keep the default model. Monthly re-fit via the scheduler.
   - A calibrated `CostModel` (per-symbol/time-of-day half-spread plus impact) usable by the engine,
     shadows and model labels (`round_trip_cost` becomes the calibrated cost), versioned and hashed into
     runs so results stay reproducible.
   - Re-evaluate the M5 intraday models at calibrated costs (new counted trials). If real large-cap
     costs are nearer 2 bps a side than 4, lgbm_60m's +6.5 bps gross edge may clear them.
2. **Holdout evaluator** (`research/evaluator.py`, `wf evaluate --candidate <run|model version>`):
   deterministic, runs the candidate once on the holdout (the last 6 months) and returns only pass/fail
   plus a few metrics; one query per candidate, max 4 a month (config); every query logged in the
   registry's holdout table. Protected path.
3. **Model challengers in shadow**: the live side of §6.6. Compute features on forward bars with the
   feature code (parity check against the store), load models only by registry version, predict, and
   trade them with the `model` strategy in the nightly shadow replay. Max 3 challengers (config).
4. **Promotion and demotion** (`live/promotion.py`, protected): §8.3 gates on forward data (≥ 4/8 weeks,
   ≥ 100 trades, beats the champion with block-bootstrap confidence ≥ 90%, forward Sharpe inside the
   backtest's range; demote below the 5th percentile or past the drawdown limit). Decisions are logged
   in the registry's promotions table, journaled and alerted. The champion is a state file the paper
   runner reads at startup. Paper only: nothing here can touch live trading.
   *Changed 2026-12-22:* a research pass and one look after 252 sessions replace the weekly minimum, see "Main tests" below.
5. **Deterministic retrainer** (`wf retrain`): retrain a registered model on a rolling window on a
   schedule, same config and seed, as a new registry version; it becomes a challenger, never the champion
   directly.
6. Docs (SPEC deviations, README, results), scheduler jobs, tests (unit + property tests for the
   gates), Docker redeploy.

### Not in this milestone
Families J, G, K, L (later M5 phases, each with ablation), the research agent (M7), the UI (M8).

## Milestone 6: build log

### 1. Cost calibration (done)
- `walkforward/costs/`: `fills.py` (every sleeve's fills with slippage vs the decision price, or vs
  the stop price for stops; + = cost), `quotes.py` (collector IEX quotes reduced once per closed
  session to per-symbol, per-30-minute half-spread summaries in `data/costs/spreads/`),
  `calibration.py` (per-symbol cost = mean slippage shrunk toward the pooled mean, floored at 0;
  needs `cost_calibration.min_fills` = 200 marketable fills; a Huber regression on spread, size and
  time of day is reported as a diagnostic), `breakeven.py` (re-prices a model's saved predictions at
  other costs), `service.py` and `wf costs spreads|report|calibrate|breakeven`.
- The fitted table is written to `costs.calibration_file` and merged into `costs.half_spread_by_symbol`
  when the system config loads; `DefaultCostModel` charges a symbol's calibrated cost, else the default.
  So every backtest, shadow and replay uses it, and each run's stored resolved config records it.
- Runner: a costs line in each daily summary, the cost report in `reports/costs/`, and a monthly re-fit
  (with the universe refresh). Costs are now a protected path (results are judged at these costs).
- **Deviation:** no time-of-day term in the engine's cost (the `CostModel` interface has no timestamp);
  per-symbol only, time of day stays in the report and regression.
- **First data (12-16):** IEX half-spreads for the liquid ETFs are 0.2-1.4 bps (SPY 0.22), far below the
  4 bps default; IEX quotes for single stocks are not usable as costs (IEX's own thin book: TSLA 33 bps,
  META 19 bps), so stock costs must come from fills. First 11 ORB fills: +0.7 bps mean slippage.
- **Break-even (a diagnostic, not trials):** ridge_15m_lean earns Sharpe 0.72 at 2 bps round trip and
  0.57 at 4 bps (vs 0.10 at 8); lgbm_60m breaks even near 2 bps; lgbm_15m and ridge_60m lose at any cost
  tested. Whether the short-term models work depends on real stock costs, which only stock fills
  can tell: the ORB probe trades ETFs only.

### 2. Holdout evaluator (done)
- `research/evaluator.py`, `wf evaluate --candidate <run>`: runs a recorded research run once over the
  holdout (after the research cutoff, to the newest cached session) at 1x and 2x costs; returns only
  pass/fail and a few metrics. Pass: Sharpe >= 0.5, >= 0.5 x its research Sharpe, positive at 2x costs,
  >= 10 trades (`evaluator:` in system.yaml). Budget: one look per candidate (keyed by strategy, params,
  symbols, timeframe, feed and costs, so a renamed rerun doesn't buy another look; *fault found 2026-12-26:* one with another cost or a slightly changed parameter would; [repair merged, not deployed](#one-look-at-the-holdout-per-family-2026-12-26-merged-with-pr-130-not-deployed), until then a person must refuse it) and 4 a month; every
  query logged in `holdout_queries`. Model runs are refused (they go through the `model` strategy).
- Verified on synthetic data only. Running it on real data spends a holdout look, which is the
  human's call.

### 3. Model challengers in shadow (done)
- `models/forward.py` + `paper.model_shadows`: each evening the model's features are computed for the
  last `lookback_sessions` sessions by the training `DatasetBuilder` (a test checks the nightly window
  reproduces the full build's features and predictions exactly), predicted with the saved model (by
  version), upserted with labels, and scored: forward IC and the research trade simulation at
  1x/1.5x/2x costs. Daily returns go to `data/live/models/<name>/daily.csv` for promotion.
- **Deviation:** model challengers are scored with the label-based panel simulation, not an event-engine
  replay (the engine can't hold a 350-stock minute universe; it's also exactly how research judged
  them). Shadows + model shadows are capped at 3 (`paper.max_challengers`).
- First model challenger: `ridge_15m_lean_shadow` from 2026-12-17 (about 26 s a night for ~115 symbols).

### 4. Promotion and demotion (done)
- `live/promotion.py` (statistics, protected) and `live/champion.py` (the desk): every evening the
  champion (the `promotion.champion_sleeve` sleeve's paper equity) and each challenger (strategy shadows'
  replays, model shadows' forward simulations) are judged on forward data against §8.3:
  - challenger: >= 4 weeks (intraday) / 8 weeks (swing), >= 100 trades, beats the champion on P&L and
    Sharpe with paired block-bootstrap confidence >= 90%, and its forward Sharpe sits inside the
    5th-95th percentile band of its own backtest's Sharpe over the same number of sessions;
  - champion: demoted below the 5th percentile of its backtest's bootstrapped return over the same
    number of sessions (after 10 sessions), or past a 15% drawdown.
- A passing **strategy** challenger is promoted in place: the champion sleeve swaps strategy inside the
  evening job (jobs run one at a time); positions carry over and the new strategy's targets rebalance
  them at its next decision; the old strategy's saved state is set aside. A demotion falls back to the
  previous champion, else to the new `cash` strategy (empty targets: everything is sold at the next
  open). The choice persists in `data/live/champion.yaml` (read at startup), is recorded in the
  registry's promotions table by research run ID (so `registry.champion()` stays the research
  comparison), journaled to `data/live/journal.md` and alerted.
- A passing **model** challenger is alerted as eligible but can't take the sleeve yet: that needs a live
  model sleeve (intraday features in real time), which is a later step.
- Run symbols accept `universe+core` (the cash strategy needs a price for anything the sleeve may hold).
- Every number is seeded; tests cover each gate, both directions of the swap and the startup override.

### 5. Deterministic retrainer (done)
- `models/retrain.py`, `wf retrain [--config ...] [--scheduled]`, the `retrainer` service
  (`make retrain-up`): on the first `retrain.weekday` (Saturday) of each month at `retrain.hour`, for each
  of `retrain.configs`: fetch what the cache lacks up to the new research cutoff, rebuild the feature
  store if its manifest ends earlier, and train the config walk-forward with its seed (a new, counted
  model version). Model shadows can follow `model_version: latest:<config name>`, so the new version
  becomes the challenger; it never becomes the champion directly. (Changed 2026-12-22: versions are pinned, unchanged windows are skipped; "Code audit" below.)
- `docker-compose.yml`: the placeholder `evaluator` service is gone (the evaluator is a human-run
  command, `wf evaluate`), the `retrainer` runs `wf retrain --scheduled`.

### First live session with milestone 6 (2026-12-16)
- **ORB exits at 15:50 worked** with the cancel-confirmation fix: all 10 stops cancelled and 10 exits
  sent in the same minute, filled by 15:52, no vetoes; exit slippage -4.2 to +4.4 bps (mean -0.1).
  Day: +$278 on the probe account, 22 fills, +1.6 bps mean slippage. The reversal champion decided
  its first 10 orders for the 12-17 open.
- **Incident: ORB parity check failed** (`CacheMissError`): the check rebuilds the day's signals from
  cached IEX minutes but, unlike the shadows, didn't refresh the cache first. Fixed: it refreshes, then
  compares. Re-run by hand on 12-16: 52,060 of 52,090 values matched.
- **Incident: the 30 mismatches were real.** At the session's first bar a live intraday window with no
  warm-up holds a single bar; `bar_length` inferred "1 day" from it, so ORB's opening range read as
  complete at 09:30 (orb_high/orb_low = the first bar's range) while the backtest pipeline gives NaN.
  No trade was affected (entries also need the bar to close an hour before the close, which a "1 day"
  bar can't), but it's a training/serving mismatch. Fixed: strategies get the run's bar size
  (`StrategyEnv.bar`, from the timeframe) and only infer it when it's unknown. `wf reproduce` of the
  recorded ORB and overnight backtests is identical (fills and equity), so research results don't move.
- **Observation (end-of-day check, 12-16):** the collector's 16:40 job (flush, integrity, market
  snapshot) ran about 26 minutes, until 17:06, blocking its every-minute poll after the close
  (harmless at that hour). It passed: no gap alert, snapshot of 100 stocks written. It logged neither
  its result nor its duration, so it now logs both (`end of day <session> (<s> s): <integrity line>`).
  If it keeps taking this long, profile the integrity check next.

## Live model sleeve (plan, 2026-12-16; branch `model-sleeve`)

Why: whether the short-term models work depends on what **stocks** cost us to trade. The lean
15-minute model has Sharpe 0.72 at 2 bps round trip and 0.10 at 8. Nothing measures stock costs
today (the intraday probe trades ETFs, and IEX's stock quotes are too thin to use). A sleeve that
trades the model live on stocks gives real stock fills for calibration, a live forward test of
the best model, and a way for a model challenger to actually hold a sleeve.

### Build, in order
1. **One feature function for both worlds.** Move the per-symbol and cross-sectional feature code
   out of `DatasetBuilder` into a pure function over bars, used by the dataset builder (training)
   and by the live strategy (serving): parity by construction, plus the existing truncation tests.
2. **`live_model` strategy**: `prepare` computes the model's features on the bars it's given (point-in-time
   universe members plus core ETFs), predicts with the saved model (by version, or `latest:<name>`),
   on the 15-minute decision grid; `on_bar` trades like `model` (enter when the predicted edge clears
   k x the configured round-trip cost, best first, at most N positions, exit after the label horizon,
   flat by the close). The same class runs in backtests, so it can be checked against the walk-forward
   simulation.
3. **Live window for a stock universe**: symbol spec `members+core` (the universe's latest
   point-in-time members plus the core ETFs, about 115 symbols); the warm-up history (25 sessions of
   minute bars) is loaded once per session and cached; the sleeve polls on its own cadence
   (`poll_minutes: 15`, its decision grid) rather than every minute.
4. **The sleeve**: `ridge_15m_lean` on the third paper account (`ALPACA_MODEL_*`). Small and many:
   3% per position, up to 10 positions, marketable limits, 15-minute holds, flat by the close. It
   trades at a deliberately low cost bar (edge > 2 x 2 bps round trip) because its first job is to
   measure stock fills. The nightly parity check compares its live features with the rebuild.
5. **Costs feedback**: its fills go into `wf costs`; at 200 marketable stock fills the calibrated
   table prices every backtest, and the break-even analysis says whether the edge survives.
6. **Promotion**: the model challenger can then take a sleeve the same way strategies do.
7. Docs, tests, deploy, `.env.example`, secrets.

### Also recorded
- Real money is expected to start around $1,000. (Since 2026-12-24 the plan reaches up to $10,000, depending on the confidence in the strategy, in the steps of SPEC §12.4.) Paper research stays at $100k (costs in basis points
  don't depend on size; at $1,000, share rounding would swamp the edge). A dress rehearsal at live
  size became a go-live gate in SPEC §12.3.

### Live model sleeve: build log (2026-12-16)
- **Shared feature code** (`features/compute.py`): the minute grid, symbol features, decision grid,
  cross-sectional features and point-in-time membership now live in one module used by both the
  training `DatasetBuilder` and the live strategy. The store's tests and the nightly forward parity
  test are unchanged and pass.
- **`live_model` strategy** (`strategies/live_model.py`): computes the model's features on the bars it's
  given, predicts with the saved version (`latest:<name>`), and trades with the `model` strategy's rules
  (now shared, `trade_predictions`). Tests: on the same bars its features equal the training
  pipeline's exactly; predictions never change when later bars arrive (no lookahead); point-in-time
  membership; error paths.
- **Live window for a stock universe**: symbol spec `members+core` (the latest month's members plus core
  ETFs; for live sleeves only, it isn't point-in-time); the intraday warm-up history is loaded once
  per session and cached; `poll_minutes` steps a sleeve on its decision grid (first two minutes of
  each block; reconciliation, the loss check and the flatten still run every minute; the stale-data
  alarm only runs after a step).
- **Bug found by the real-data parity check, fixed:** the intraday warm-up history was adjusted for
  splits and dividends as of the *previous* session, while today's bars are raw. On KLAC's 10-for-1
  split day (2026-06-12) the history sat 10x above today's prices, so every multi-day feature saw a
  90% drop (predictions off by up to 2 bps). The training set adjusts as of each decision date, so
  the live history is now adjusted as of the session being traded (`adjustment_factor(..., as_of=)`).
  Re-check on that day: 647 decisions, max difference 7e-11. It applied to any intraday sleeve with
  warm-up history (today: none besides this one).
- **The sleeve** (`model_sleeve`, `configs/strategies/live_model_15m.yaml`, account `ALPACA_MODEL_*`):
  ridge_15m_lean on about 115 stocks and ETFs, 3% a position, up to 10, 15-minute holds, entries
  need a predicted gross edge above 2 x 2 bps; risk: 4% per position, 35% gross, $5k per order,
  1% price collar, 2% daily loss. Starts 2026-12-17.
- **Real-data checks:** live window build about 14 s for history (once a day) + about 10 s per poll;
  an engine replay of 5 research-period sessions: 98 round trips (about 40 fills a day, so about a
  week to the 200 fills calibration needs), 15-minute holds, 2% average exposure.

## Milestone 7: research agent (plan, 2026-12-16; branch `m7-agent`)

Goal (SPEC §9): the system improves itself between human check-ins. Routine checks are deterministic
code (no LLM, no cost); the LLM is used once a week for what code can't do: forming hypotheses and
writing new experiments. It proposes; counted trials, the holdout evaluator and forward data decide.

### Build, in order
1. **Daily review** (`wf review daily`, `monitoring/review.py`, a 17:15 ET runner job): reads the
   day's paper fills and equity, alerts, the collector's integrity result, tracking and parity, the
   challengers' forward records and the cost picture, and flags anomalies with fixed rules
   (`review:` thresholds in system.yaml):
   - **Data:** stale-data or parity alerts, collector gaps, a missing market snapshot.
   - **Execution:** unusual slippage (sleeve mean, or a single fill far from its decision price),
     rejections and vetoes.
   - **P&L outside the expected range:** a sleeve's day beyond the 1st/99th percentile of its own
     backtest's daily returns.
   - **Model drift:** the live/forward predictions' distribution against the training predictions,
     and forward IC turning significantly negative.
   - **Operations:** halts, critical alerts, broker errors.

   Output: `reports/review/<date>.md`, an alert (info when clean, warn/critical listing anomalies)
   and a templated entry in the journal.
2. **Weekly digest** (`wf review weekly` -> `agent/context/weekly_digest.md`, under ~5,000 words):
   leaderboard, champion/challenger forward results, the week's anomalies, cost calibration status,
   recent journal entries, the ideas backlog (`docs/ideas_backlog.md`), past hypotheses.
3. **Budget gate and cost log** (`wf agent budget`, registry table `agent_runs`): every LLM run's cost,
   turns and duration are logged; before a run, this month's spend plus the run's cap must fit
   the hard monthly budget ($15 default), or the run doesn't start and an alert goes out.
4. **The agent** (`wf agent run --mode weekly`, the `agent` container): Claude Code headless with
   `agent/AGENT.md`, `agent/settings.json` (deny rules) and `agent/prompts/` (local only, git-ignored);
   mounts only `data/research/` (a nightly snapshot cut at the research cutoff, derived artifacts
   included) and the repo with protected paths read-only; its own clone; pushes `agent/*` branches
   and opens PRs; CI's protected-path check fails any agent PR touching protected code. Autonomy
   `propose` for the first ~4 weeks (a human merges), then `auto_shadow`. Needs a token from the user
   (`CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`) at step 4.
5. Docs, tests, deploy.

### M7 build log
1. **Daily review (done, deployed 12-16):** `monitoring/review.py`, `wf review daily [--date]`, a runner
   job at `review.run_at` (17:30 ET). Fixed rules over the day's alerts (operations / data / execution),
   fills (sleeve mean slippage, single fills far from their decision price), equity (a day outside the
   research backtest's 1st-99th percentile band), tracking gaps, model drift (prediction mean and spread
   vs the version's walk-forward predictions; forward IC significantly negative) and the collector's
   market snapshot. Writes `reports/review/<date>.md`, appends a journal line to `data/live/journal.md`
   and sends one alert at the worst level found (identical anomalies collapsed with a count). A dry run
   on 12-16 flagged that day's real incidents: the 02:21 heartbeat failures (x4) from the first deploy,
   the ORB gross-exposure veto and the parity failure.
2. **Weekly digest (done, deployed 12-16):** `monitoring/digest.py`, `wf review weekly`, a runner job on
   Saturdays at 06:00 ET writing `data/research/context/weekly_digest.md` (the folder the agent
   container will mount). Sections: research context (cutoff, trial count, holdout looks used), the
   leaderboard, the latest version of each model config (ablation variants left out), each sleeve's and
   model shadow's forward week, the promotion gates, costs from fills, and every anomaly the daily
   reviews raised that week; capped at 5,000 words. The agent reads the journal and ideas backlog
   (`docs/ideas_backlog.md`, new) from its own clone.
   - **Bug found while building it: `wf compare` (the leaderboard) crashed since milestone 5.**
     Model runs store Sharpe and total return per cost multiple (a dict), strategy runs as numbers;
     sorting the mix failed. The registry now reads those metrics at 1x costs (`at_1x`), and model
     runs' SPY Sharpe is found under either key. Regression test added.
   - The missing-snapshot anomaly now fires only once the collector has written an earlier snapshot
     (the days before it existed aren't gaps).
3. **Budget gate and cost log (done):** registry table `agent_runs`, `agent/guardrails.py` (protected):
   this month's logged spend plus the run's cap must fit the monthly budget ($15); event-triggered
   (triage) runs capped at 2 a month; autonomy `off` refuses all. `wf agent budget` shows the gate and
   recent runs. The repo config now starts the agent in `propose` (SPEC §9.4 updated).

### M7 step 4: the agent (branch `m7-agent-runner`, 2026-12-17)
1. **Research snapshot (done):** `walkforward/agent/snapshot.py`, `wf agent snapshot`, and a nightly
   job (02:00 ET, `agent.snapshot_hour`) in the retrainer service (one worker: never alongside a
   retrain). Writes `data/research/` from `data/`, cut at the research cutoff:
   - bars: minute months wholly before the cutoff copied once (again only when their hash changes),
     the cutoff's month and the daily files rewritten truncated, later months dropped; its own
     `manifest.sqlite` (hashes of the copies, coverage clipped at the cutoff);
   - actions (ex_date), universe (decision and effective date) and S&P changes (date) cut;
     Alpaca assets and the symbol directory copied whole (current listings, no dates to cut by;
     *found on 2026-12-22:* they show which stocks disappeared after the cutoff; the fix leaves them out, see the accuracy audit below);
   - feature stores: copied when rebuilt; **stores built past the cutoff are left out** (their prices
     are adjusted as of their end, so a later split would show in earlier rows); labels resolving
     after the cutoff are blanked (defence in depth: the builder blanks them at its end already).
   First real run: about 7 GB; later nights touch only the cutoff's month and the daily files.
2. **Launcher (done):** `walkforward/agent/runner.py`, `wf agent run [--mode weekly|triage]
   [--scheduled]`. Budget gate -> clone reset -> `claude -p <prompt> --model --append-system-prompt-file
   AGENT.md --settings settings.json --permission-mode dontAsk --allowedTools <agent.allowed_tools>
   --max-turns --max-budget-usd --output-format json --no-session-persistence` (flags checked against
   the Claude Code CLI reference, 2026-12-17) -> result judged by `is_error`/`subtype`, not the exit
   code -> registry `agent_runs` -> raw output in `logs/agent/` -> one alert. A timeout
   (`agent.timeout_minutes`, 120) is counted at the run's cap. Subscription auth passes only
   `CLAUDE_CODE_OAUTH_TOKEN` (an API key would take precedence) and never `--bare` (it ignores the
   OAuth token). **The agent's process gets an environment allowlist** (no broker keys, no webhook)
   and `PYTHONPATH` on its clone: its own code, the image's dependencies; the launcher and guardrails
   always run from the image.
3. **Clone (done):** `walkforward/agent/clone.py`: before each run the container's clone is reset
   to `origin/main` (`gh auth setup-git` with `GH_TOKEN`, so the token is never written to disk);
   `--clone-url` is refused when `--workdir` is the folder `wf` runs in (it would reset the human's
   tree).
4. **Settings (done):** `walkforward/agent/settings.py`, `wf agent settings` writes the local
   `agent/settings.json`: an `Edit` deny for every protected path (from `protected_paths.PROTECTED`,
   so it can't drift from CI), `Read` denies for `.env` and `/proc`, and denied commands (`wf
   evaluate`, `wf paper`, `wf live`, `wf fetch`, force pushes, pushes to main, `gh pr merge`, `gh
   api`). The agent never runs the holdout evaluator: its PR names a candidate and a human decides.
5. **Container (built, not yet run end to end):** Dockerfile `agent` target (deps with dev tools,
   Node, Claude Code, git, gh); compose `agent` on an internal network (no route out) and
   `agent-proxy` (squid allowlist: Anthropic, GitHub, Discord); only the needed variables are passed
   (never the whole `.env`); mounts: its clone (named volume), `data/research` as the clone's
   `data/`, `experiments/` (registry), `logs/`, `agent/` read-only. `make agent-up`, `make agent-run`.
6. **Local instructions (done, git-ignored):** `agent/AGENT.md`, `agent/prompts/weekly.md`,
   `agent/prompts/triage.md`.
7. **GitHub identity (done):** a user's own token acts with its owner's role, and the owner is an
   admin whom `main`'s protection doesn't bind: such a token could merge a PR with failing checks
   (the protected-path check included). So the agent has its own account, `walkforward-agent`, a
   **Write** collaborator with a classic token (scope `repo`; fine-grained tokens can't contribute
   to a repository the account only collaborates on), and `main` requires one approval: the agent
   can neither bypass checks nor merge its own PRs.
8. **First run (2026-12-17 14:33 ET, merged code, `make agent-run`):** ok, $0.15, 14 turns,
   1.1 minutes. One hypothesis (LightGBM on the 3d/5d daily labels), two trials, falsified (IC
   -0.005 and -0.014; Sharpe 0.40/0.44 at 1x, below SPY 0.81 and the champion 0.67); PR #13 from
   `walkforward-agent` with two model configs and a journal entry; protected-path check passed.
   Its numbers match the saved model summaries. It skipped an idea believing the model label list
   was protected (only the research registry is): `AGENT.md` now says so, and asks it to use the
   session's budget for depth. Weekly service started (`make agent-up`, Sundays 08:00 ET).

## Incident 2026-12-17: model sleeve's first session

1. **09:30 ET, every intraday cycle failed with `FileNotFoundError: configs\features\intraday_v1.yaml`.**
   Models trained on Windows saved `config.json` with the feature-set path in Windows form; the Linux
   runner could not open it. `ModelConfig` now normalises backslashes in `feature_set` on load
   (regression test in `tests/models/test_registry.py`). Redeployed 09:36.
2. **09:45, the model sleeve's first real poll hung the single scheduler worker** (every thread waiting
   on a futex, 0% CPU, no network) and with it every other job: the ORB loop, heartbeat, reconciles.
   Nothing alerted. The sleeve was halted (`data/live/model_sleeve/STOP`) and the runner restarted at
   09:49; ORB and the reversal sleeve were unaffected after that. The same poll does **not** hang in a
   one-off container (window 35 s, prepare 10 s), nor inside a full `PaperService` with sim brokers
   (44 s): the cause is still unknown.
3. **Job watchdog (new, deployed 10:08):** `guarded` jobs past `paper.stall_seconds` (intraday 180 s,
   heartbeat 120 s, others `default_stall_seconds` 3600 s) get every thread's stack written to
   `logs/stalls.log` and a critical alert, while still stuck. A timer thread does it; faulthandler
   (needs no GIL) is armed `stall_fallback_seconds` (30 s) later as a fallback and cancelled whenever
   the timer runs: its unlocked frame reads crash the process if another thread is running Python
   (seen in the first test version).
4. **Diagnosis, after resuming the sleeve at 12:34: slow, not deadlocked.** The 12:45 poll (the first
   after a restart) ran 2 min 21 s at ~400% CPU and finished, just under the watchdog; the 13:00 poll,
   with the history cached, took ~31 s. The first poll of a process loads 25+ sessions of minute
   history for ~115 symbols (refresh, as-of adjustment); the 09:45 run was restarted after ~4 min,
   probably before it finished (the 0%-CPU sample then is unexplained). **Fix: a 09:00 `warm_up` job**
   (`paper.warmup_time`) loads each intraday sleeve's warm-up history before the open
   (`CacheData.warm`), so polls during the session take ~30 s. A restart mid-session still makes the
   next poll slow once. The sleeve made no trades today: every prediction was below its entry bar
   (net prediction mean -3.2 bps, max +0.13 bps, bar +2 bps); to watch in the forward results.
5. **Reversal sleeve: 8 of 10 limit-on-open orders expired** (2 filled: BKNG, BABA 61/120). Six of
   the eight opened well inside their limits (3% above the close; e.g. HD limit 338.40, open 323.75);
   MRNA and MSTR gapped past theirs. Alpaca paper does not run the auction: OPG orders are simulated
   against quotes, with random partial fills and unexplained cancellations (Alpaca forum, staff
   replies). **Fix: the sleeve now sends day limits** (`order_type: marketable_limit`, same 3% limit
   through the last close, still submitted at 09:20), which fill at the open against the first quotes;
   the 09:45 fill check cancels whatever is still working (`SleeveRunner.check_fills`), as the
   backtest fills at the next open or not at all. Takes effect for the orders decided at 16:20 today.
   Opening-auction support stays in the code (live orders reach the real auction).
   *Caveat, 2026-12-22:* Alpaca's plan page lists auction orders as "Not included" in the commission-free plan ($30,000 minimum and a commission elsewhere), and paper accepts them anyway. Not confirmed with Alpaca (SPEC §8.2, roadmap).
6. ORB reconciliation warns of a $2.25 cash gap since the 12-16 session (likely regulatory sell fees the
   ledger does not model).
7. **After the close (branch `fix/tracking-empty-fills`).** The alert-noise fix (`sell_fee_bps`,
   `quiet_veto_rules`) was deployed at 16:05; ORB's cash warning did not come back. The 16:30 EOD
   then failed paper-vs-simulated **tracking** for two sleeves: `xs_reversal_long` (`ValueError:
   cannot join with no overlapping index names`) and `model_sleeve` (`KeyError: ... level (side)`).
   Cause: `shadow._group_fills` returned a frame with a plain index when one side had no fills
   (the model sleeve's paper account, or the reversal's simulation, had none), so the outer join
   on (session, symbol, side) failed. **Fix:** the empty frame keeps that index; regression test
   `test_compare_with_no_fills_on_one_side`. The runner was redeployed at 17:25. The reversal sleeve's
   16:20 decision stored no orders, as expected: it holds for 3 sessions after the 12-16 rebalance,
   so the first day-limit orders are decided Friday 12-19.
8. **The 17:30 daily review had three false anomalies** (same branch). (a) Tracking: the tracker's
   `gap` column is in dollars but `tracking_anomaly` read it as a fraction, so ORB's $567 gap
   (0.57%) was reported as "+56668.76%"; it now divides by the simulated equity. (b) Drift: the model
   sleeve's live `pred` is net of its 2 bps cost bar, the training predictions net of the 8 bps label
   cost, so a 6 bps offset read as a 3.34-standard-deviation drift; `on_label_basis` puts the live
   predictions on the training basis (real 12-17 data: 0.64 SD, the same as the model shadow's 0.63).
   (c) A rerun counted the review's own "Daily review" alert; it is skipped now. 902 tests on both
   Pythons; the runner was redeployed at 17:40.
9. **The model sleeve's zero trades are not a fault.** Gross predictions on 12-17 had mean -0.9 bps,
   SD 1.1 and max +2.1 bps, against the +4 bps an entry needs (a 2 bps bar x 2). In the walk-forward
   predictions, 97 of the last 120 sessions had at least one entry, so a day with none is unusual
   but plausible on a quiet tape. Live/historical parity matched. To revisit if it stays flat for
   several sessions.

## Milestone 8: UI (lean first version, branch `m8-dashboard`, 2026-12-17)

Approved by the user as "lean" ("we can do m8 right now and keep it lean"). Streamlit (the SPEC
default, already a dependency); nothing new added.

### Built
- **`monitoring/dashboard_data.py`**: read-only readers over what the pipelines already write: each
  sleeve's `oms.sqlite` (opened `mode=ro`: orders, transitions, fills, the halt flag), `equity.jsonl`,
  `tracking/sessions.csv`, heartbeats, `logs/alerts.log`, the collector's snapshots (SPY's daily return),
  the registry (leaderboard, trial count, agent runs and spend), model folders and the review and journal
  markdown. One set of number formats: `$100,173`, `+0.17%`, `+3.4 bps`, `2026-12-17 16:05 ET`; gain and
  loss carry a sign or an arrow, never color alone.
- **`monitoring/dashboard_charts.py`**: the visual system: the validated default categorical palette
  (dataviz reference, light and dark steps), a fixed color per sleeve by its position in `system.yaml`,
  SPY in neutral gray and dashed, one axis per chart (equity indexed to 100 so SPY is comparable),
  titled and labelled axes, exact-value tooltips.
- **`monitoring/dashboard.py`**: six pages: Overview, Trading, Leaderboard, Models, Research agent,
  Journal & reviews. Each states its data freshness and flags stale heartbeats and the kill switch;
  empty and error states are explicit; filters live in the URL (`?sleeve=`, `?kind=`, `?run=`, `?doc=`);
  tables download as CSV, charts as PNG.
- **`.streamlit/config.toml`**: the theme (neutral base, one blue accent, light and dark).
- **Compose `dashboard` service**: every mount read-only, plus `docs/` and `.streamlit/`; **no `.env`**
  (the shared template passes it to every service; the UI needs no secrets); `make dashboard` rebuilds
  and recreates like the other services.
- **`docs/architecture.md`**: services, data flow, packages, invariants.
- Tests: number formats by hand, every reader on a fixture tree (`tests/monitoring/conftest.py`), the
  figures' anatomy and colors, and every page rendered with Streamlit's `AppTest` (states, URL filters,
  navigation). Coverage: dashboard 98%, charts 100%, data 99%.
- Visual review: every page screenshot in light and dark (Playwright driving Edge, scratch environment
  only) against §11.1; fixed from it: Streamlit's own delta arrow doubled ours, daily charts showed
  hourly ticks, the month axis of the spend chart was read as a timestamp, raw UTC times and `None`
  cells in the orders table, and Streamlit 1.68's warm default theme (now pinned).

### Added the same evening (branch `m8-dashboard-pages`)
- **Champion & challengers:** `dashboard_data.standings` builds the same tracks as the end-of-day job
  (`ChampionDesk`) and judges them with `judge_champion` / `judge_challenger`, so the page shows exactly
  what the gates decide: the champion's status (judged after `min_sessions_demotion` sessions), each
  challenger's weeks and trades as progress bars, its bootstrap confidence of beating the champion, its
  backtest range and what it still needs; forward records indexed to 100; promotion history.
- **Costs:** calibration progress (41 of 200 marketable fills on 12-17), mean slippage by 30-minute
  bucket and by order size per sleeve (with fill counts), paper vs simulated equity in % over time, the
  latest `wf costs report`.
- `.streamlit/config.toml`: `base` removed from `[theme.light]`/`[theme.dark]` (not valid there).

### Deferred (the full §11.1 list)
Global search; run detail beyond metadata (the interactive §15 report: drawdown, heatmaps, robustness);
Features; Market state; Data; Experiments
reproducibility browser; Live readiness; Tax; next-scheduled-jobs on the overview. Each reads data
the pipelines already write, so they can be added page by page.

## 30-minute model shadow (branch `model-shadow-30m`, 2026-12-17)

Following the cost-edge study (`docs/research_journal/2026-12-17-cost-edge.md`): `ridge_30m_lean` is the
best-calibrated intraday model and keeps the most edge at realistic costs, so it gets a forward record.
- `paper.model_shadows`: **`ridge_30m_lean_shadow`** (`latest:ridge_30m_lean`, today
  `ridge_30m_lean-20261218-023009-fd0478b1`), from 2026-12-18.
- The three-challenger cap (`max_challengers`) is full, so **`vwap_reversion_shadow` is dropped**: its
  research is the worst on the leaderboard (Sharpe -6.1 backtest, -4.5 walk-forward, -98% after costs);
  it could not pass the gates. Its old forward files stay in `data/live/shadows/` (unused).
- `retrain.configs` adds `ridge_30m_lean.yaml`, so the monthly retrainer refreshes it like the 15-minute one.
- Dry run of the nightly update for 12-17 (offline, scratch state dir): 2,875 forward rows in 27 s,
  labels known for 2,760, forward IC computed. No simulated trades: at the model's 8 bps trade bar its
  predictions (max -4.4 bps net) never cleared the entry threshold, as in research (~21 trades a year).
- **Caveat:** both model shadows trade so rarely at an 8 bps bar that the 100-trade promotion gate is
  years away; their forward value is the IC (does the signal hold out of sample?). Whether either can
  trade profitably depends on real costs, which the model sleeve's fills will measure (`wf costs
  calibrate` at 200 marketable fills; 41 on 12-17).
- Dashboard fixtures follow the new challenger list.

## Event-driven intraday track (branch `intraday-events`, 2026-12-17/18)

Approved by the user ("lets build that ... try to maintain consistency across training so all of our data
is completely true, also make sure everything has unit tests"). Goal: day trading that could fit a
$1,000 cash account: few, high-conviction trades on events whose moves (several %) dwarf costs.
Long only (a cash account can't short); buys per day capped at the settled cash.

### Built
- **`walkforward/events/opening.py`**: what is known `minutes` after each open, per symbol: opening range,
  close, volume, VWAP; the gap against the previous **official** close on the session's own share basis
  (`/ split ratio - dividend` for that morning's ex-date actions, announced in advance); relative opening
  volume against the previous 20 sessions **in the same share basis** (splits rescale earlier volumes).
  Hand-computed tests and truncation tests: a row computed from bars cut at its `known_at` is identical.
- **`walkforward/events/scan.py`** (`wf events scan|show`): the table for every universe symbol and session
  (IEX minute bars as traded live, SIP daily closes, point-in-time membership via the feature store's
  `Membership`), offline, ending at the research cutoff; a manifest with the table's hash. Sessions whose
  gap can't be trusted are flagged: spin-offs and other unmodelled actions, and split days whose adjusted
  gap is still beyond `events.split_gap_guard` (25%), recomputed without the bogus split so it doesn't
  rescale prices or volumes either. Real run: 479,690 rows, 358 symbols, 2020-07-27..2026-06-18, ~7 min.
- **Runner** (`research/runner.py`): `events:` in a run config (`EventFilter`) loads minute bars **only for
  candidate sessions**, one symbol at a time (six years of the stock universe in a few hundred MB), plus
  every session of a clock symbol (SPY) so daily returns include the days without events (otherwise the
  Sharpe would be annualized over event days only). The filter must be no stricter than any swept
  parameter set's entry rules (`check_event_bounds` refuses), and the candidate rows are part of the data
  hash. Runs without `events:` keep their exact config hashes (tested against the old formula).
- **`walkforward/strategies/opening_gap.py`**: long-only gap-and-go (`direction: up`) and gap reversal
  (`down`, optional exit at the gap fill); entry on the first close above the opening range after the
  window; stop at the range low; time exit before the close; `max_positions`; a cash account's daily
  buy budget. It recomputes the event from the session's bars plus the two pre-open context values the
  scan's function provides, so research and a future live sleeve compute it one way.
- Configs `gap_go.yaml`, `gap_reversal.yaml` (sweeps of min gap x min relative volume (x target)).

### Data fixes found on the way (the "completely true" requirement)
- **Alpaca `unit_splits` are not splits.** PANW 2026-02-11 carries a `unit_splits` action with ratio 2.2005
  (apparently the CyberArk exchange ratio) but its price didn't move; the cache mapped it to `split`, so
  every adjusted series divided PANW's history before that date by 2.2 (a fake 2.2x jump in research
  data, features and backtests). Now `unit_splits` map to `other` (flagged, never price-adjusted), and
  cached rows are corrected on read (`corporate_actions.normalize_actions`), so every consumer agrees.
  Effect on existing results: PANW's adjusted history from before 2026-02-11 changes; the intraday_v1
  feature store and models trained on it keep the old values until the next rebuild/retrain.
- Relative volume across splits (NVDA 2024-06-10: 4.1x from a 10:1 split) fixed by the share basis.
- **IEX bars understate liquidity ~50x.** The engine capped fills at a share of the bar's volume and priced
  participation on it; on IEX minute bars (IEX trades ~1.5-2% of the market: SIP/IEX daily volume ~50-60
  for NVDA, AAL, SPY, UPST) a $9k order looked like 5% of a bar and paid ~18 bps a side instead of the
  4 bps spread (first gap_go backtest: $42k of costs on 1,446 trades), and was split into partial fills.
  Now the scan records `market_scale` (SIP over IEX daily volume, mean of the previous 20 sessions: point-
  in-time), the runner adds `market_volume` = IEX volume x scale to event runs, and the engine's broker
  fills and prices participation on `Bar.liquidity` (`market_volume` when present, else `volume`). Runs
  without the column are unchanged (engine property tests pass). The strategy still reads IEX volume for
  its own signal (relative volume), as it will live.
- The real scan's extreme gaps were checked by hand: every member gap beyond 30% is a known event
  (GME/AMC 2021, NFLX 2022-04-20, UPST 2022-05-10, ORCL 2025-09-10, AMD 2025-10-06, ...).

### Results (journal `docs/research_journal/2026-12-18-opening-gaps.md`)
- `gap_go` walk-forward (2021-08-24..2026-06-18, out of sample): +8.5%, Sharpe 0.39 (SPY 0.78), 895 trades,
  +17.7 / +9.6 bps a trade gross / net, max DD -8.4%, deflated 0; fails random-entry and bootstrap checks.
  Falsified: the small edge is the gap-up drift, not the breakout entry.
- `gap_reversal` walk-forward: -9.6%, Sharpe -0.64, -13.4 bps a trade before costs. Falsified: gap-downs
  continue.
- Registry trial count 1,913. Next: gaps with a cause (earnings, news), sector-relative gaps, other entries,
  aggressive-track variants (see `docs/ideas_backlog.md`, Events).
- Engine and data changes are covered by tests (977 on both Pythons); the runner, retrainer and dashboard
  run the branch's code (strategy versions unchanged).

## Regime filters (meta-filtration), 2026-12-18

Question from the user (a friend's claim that regime filters on existing strategies are where the edge is).
Pre-registered before any gated run; journal `docs/research_journal/2026-12-18-regime-filters.md`.

### Built
- **`walkforward/strategies/regime_gate.py`**: `strategy: gated_<name>` wraps any non-benchmark strategy
  (resolved in `strategies/registry.py`; one generated class per inner strategy, its params plus a required
  `regime:` block, so sweeps and walk-forward are unchanged). Signals: SPY trend vs SMA, realized volatility
  (absolute or trailing-rank), breadth (point-in-time members for universe strategies), drawdown from a
  trailing high. The gate for session d uses closes through d-1. Off: no new exposure (entries, adds and
  flips dropped; target weights capped at the current holding), exits always pass; unknown signal: on.
  No engine or runner change.
- **`walkforward/features/regime_daily.py`**: the causal daily signals (hand-computed and truncation tests).
- **`walkforward/research/trade_state.py`**: post-hoc trade-state diagnostic (Hurst "Petri Dish" filter from an
  external unreviewed write-up, and the previous-trade control): `python -m walkforward.research.trade_state <run_id>`.
- Configs `configs/strategies/regime/` (8 gates x reversal and ORB; 300 warm-up sessions so gates are
  defined in every test window). Tests: 1,010 passed, coverage 98.7%.

### Results
- 36 walk-forward runs (ungated + 8 gates, x 2 strategies, x 1x/2x costs), registry trial count 7,597.
- Reversal: 7 of 8 gates lower the Sharpe (0.42-0.56 vs 0.67) (*corrected 2026-12-24:* at 1x six do; breadth50 has 0.74, but 0.45 vs 0.71 at 2x, and fails). Only **volrank80** (off when SPY's 20-day
  volatility is in the top fifth of its trailing year) passes the pre-registered rules: Sharpe 0.88 / 0.92 at
  1x / 2x vs 0.67 / 0.71, max drawdown -31.6% vs -55.0%, off 21% of sessions. Weak: the gain sits in
  2018-2021 (it trails in 2022-2025), paired bootstrap P(no gain) 0.23, deflated Sharpe 0, Sharpe equal to SPY's.
  *Added 2026-12-23:* Runs on the old top-100 list never settled tickers that stopped trading; at least 77 of 271 stored runs carry such a position. The largest case is Support.com: holders got 0.115 Greenidge shares, 58% below the last close, and 53 runs never booked that loss. Booked on 2021-09-15, it lowers the Sharpe by at most 0.02: champion 0.67 to 0.66, volrank80 0.88 to 0.86, volrank80_half 0.86 to 0.85, SPY 0.86. No verdict changes. This is an estimate from stored runs: only this loss was subtracted, and later trades were not rerun.
- ORB: no gate makes it profitable (all -2.2 to -3.0 Sharpe at 1x).
- Hurst trade-state: untestable on the reversal (trades 2-6 bars < Nmin 12); on ORB the taken state is not
  better (t 0.9). Not a trial (diagnostic only).
- No champion change. Possible next step: a forward shadow of `xs_reversal_long_volrank80` when a challenger
  slot frees up (a human change to `paper.shadows`).

## Relative opening gaps (2026-12-18, same event track)

Pre-registered test (journal `docs/research_journal/2026-12-18-relative-gaps.md`): do gaps net of the
market's and the sector's gap continue better than raw gaps?

### Built
- **`walkforward/events/relative.py`**: per symbol-session, SPY's and the sector ETF's gap over the same
  opening window (`gap_mkt`, `gap_sec`, from the ETFs' own scan rows), a trailing beta of the stock's gap on
  its sector's (previous 60 unflagged sessions only), and the residuals `resid_mkt`, `resid_sec`,
  `resid_beta`. Hand-computed and truncation tests (`tests/events/test_relative.py`).
- **Sector map** `configs/events/relative_gaps.yaml` (pydantic `RelativeGapConfig`): static, today's GICS
  sectors by hand for the 358 scanned symbols; **not point-in-time** (2023 GICS moves: V, MA, PYPL, FIS,
  FISV, Block, Affirm to Financials; TGT, DG, DLTR to Staples); no XLC/XLRE cached, so communication-services,
  real-estate and unmapped stocks use SPY. No sector source exists in the cache or reference data.
- **Scan**: `wf events scan --relative <yaml>` (default the file above) adds the columns; manifest
  `version: 2` plus the map's settings and hash. The original columns are unchanged (same frame hash).
- **Runner/strategy**: `EventFilter.gap_basis` (raw | market | sector | sector_beta; left out of the dump
  when raw, so `gap_go`/`gap_reversal` and every other strategy version is unchanged, tested) selects the
  candidate column; `OpeningGapParams.gap_basis` subtracts the runner's `ref_gap`, which `after_known` puts
  only on bars that start at or after the row's `known_at`. `check_event_bounds` refuses a basis mismatch;
  `event_candidates` refuses a scan without the column ("re-scan"), and drops the relative columns for raw
  runs so their candidate hash (and data hash) is the same as before.
- Configs: `gap_go_rel_sector`, `gap_go_rel_market`, `gap_go_rel_beta`, `gap_rev_rel_sector`,
  `gap_rev_rel_market`, and the aggressive `gap_go_aggr`, `gap_go_rel_sector_aggr` (50% x 2, select by total
  return).

### Results (walk-forward 2021-08-24..2026-06-18, 1x costs)
- Primary, sector-relative gap-and-go: Sharpe 0.35 (raw 0.39, SPY 0.78), +10.2 bps a trade (raw 9.6), fails
  random entries: **falsified**. Market-relative 0.56 / +16.3 bps and beta-adjusted 0.55 / +14.9 bps are the
  best gap results so far but miss SPY, fail random entries (per-trade t ~1.35): not a pass. Residual
  gap-down reversals lose before costs. Aggressive: +18.9% vs SPY +77.7%, max DD -35%, worst day -8.9%:
  fail. Registry trial count 5,831.
- Real-data commands ran the worktree's code against the main checkout's data and registry (cwd = main
  checkout; the runs record the worktree's commit, `-dirty`).

## Vol-scaled reversal and in-sample gate selection (2026-12-19)

Pre-registered follow-up of the regime filters (journal `docs/research_journal/2026-12-19-vol-scaled-reversal.md`):
does the reversal pay more in high volatility (the literature), and does choosing the gate per training
window beat a fixed gate?

### Built
- **`walkforward/strategies/regime_gate.py`**: optional exposure scaling in the `regime:` block: `low_gross`
  (multiplier while off; 0, the default, keeps the no-new-exposure rule), `invert`, `mode: ramp`
  (`low_gross + (1 - low_gross) x value`) and `mode: target_vol` (`min(1, median / vol)`, median over
  `rank_window`). The multiplier for session d uses closes through d-1 and scales target weights when the
  strategy rebalances (in [0, 1]: long only, 1x gross); order-list strategies are refused. `regime: null` is
  ungated, so `sweep: {regime: [null, {...}]}` selects gate or no gate per walk-forward window (no runner
  change). New fields are dropped from dumps at their defaults: existing configs and strategy versions are
  unchanged (tested). `features/regime_daily.py`: `trailing_median`. Hand-computed and truncation tests.
- Configs `configs/strategies/regime/xs_reversal_long_{invvol50,volstep50,volramp,targetvol,volrank80_half,
  select_vr80,select_all,ungated_w300}.yaml`.

### Results
- 16 walk-forward runs (8 variants x 1x/2x), registry trial count 13,626.
- Trade more in stress (inverted gate, step, ramp): all fail (Sharpe 0.37-0.64 vs 0.67). In the top fifth of
  SPY volatility the champion earns +3.9 vs +9.5 bps a day at twice the volatility, beta 1.2, negative
  residual: a long-only basket of large losers is mostly market beta in stress.
- Target-vol scaling fails (0.61). Half gross in the top fifth (`volrank80_half`): Sharpe 0.86 / 0.90, max DD
  -44%, bootstrap P(no gain) 0.23: weak lead. Gate selection per window: 0.82 / 0.84 at 1x, but below the
  champion at 2x (0.70 / 0.63): inconclusive; the choices are unstable.
- The control (same strategy, 300 warm-up sessions) scores 0.58 / 0.46: the rebalance phase alone moves the
  Sharpe by 0.1-0.25 and single years by up to 1.2; against it the vol-tail cut is more consistent but not
  significant. No champion change, no challenger change.

## Research: delayed reversal entry (2026-12-19)

Study: `docs/research_journal/2026-12-19-delayed-reversal-entry.md`.

### Built
- **`RunConfig.intraday_entry`** (`IntradayEntry`: `minutes`, `feed`, `clock_symbol`, `scale_lookback`; left
  out of the dump when unset, so every existing strategy version and run hash is unchanged) and
  **`walkforward/research/intraday_entry.py`**: daily SIP bars become an auction bar at each open and a close
  bar at each close (`SESSION_POINT`); IEX minute bars from open + 1 to open + `minutes` only for the
  (symbol, session) pairs the strategy could buy (`entry_candidates`, every swept parameter set), loaded a
  month at a time, plus a clock symbol; minute volume scaled to the market's with the event track's
  `market_scale` (previous sessions only). `check_entry_bounds` refuses an entry outside the window. Runner
  hook in `load_inputs` (a few lines); `StrategyEnv.first_session` (set by `run_backtest`) lets a strategy
  drop a warm-up decision whose fill would land in the run.
- **`xs_reversal_entry`** (`walkforward/strategies/xs_reversal_entry.py`): the champion's rules with
  `entry_minutes` (0 = the auction, an exact reproduction of the daily run) and `skip_predictions` /
  `skip_fraction` (a model version's stitched out-of-sample predictions; skip picks ranked bottom at the
  entry bar). `xs_reversal`'s ranking moved into `bottom_picks` (same behaviour, same version).
- Configs `configs/strategies/entry/` (4 variants x 1x/2x, the post-hoc hold 1/3 pair, the daily reference).
- Tests: `tests/research/test_intraday_entry.py`, `tests/strategies/test_xs_reversal_entry.py`
  (hand-computed fills and flags, auction = daily strategy, truncation test).

### Results
- Open entry reproduces the daily champion exactly (same trades, same equity). 09:45 entry: Sharpe 0.99 / 0.86
  (1x / 2x) vs 0.54 / 0.46, paired t 1.70 / 1.50: falsified by the pre-registered t >= 2 rule; mostly an
  exposure effect (open-entry rebalances run ~70% invested, 09:45 ~93%); without hold 5 the gain is t 0.63.
  The 15/30-minute model skips do worse than plain 09:45. No challenger, no shadow. Trial count 12,571.
- For a human: the engine checks a rebalance's buys against gross exposure before that rebalance's sells
  fill (and the holding limit drops re-picked names at hold 5), so the champion is under-invested in
  research. Engine is protected; not changed. Live paper does the same (`live/risk.py` counts current
  positions in gross, without netting the same rebalance's pending sells, and vetoes rather than reduces);
  a sells-first rebalance would change both (a proposal, not a bug). *Corrected 2026-12-23:* research does not match how
  the sleeve trades. The backtest checks each purchase alone against
  the room and trims it; paper adds the purchases up and refuses whole orders. Counted along each rule's own path at 3/3
  (holdings only, no returns, 2016-04 to 2026-06, three start dates): paper refuses about 47% of the purchases (backtest 5 to 8%)
  and is invested 54 to 55% on average (backtest 73 to 76%).

## Earnings dates from SEC 8-K Item 2.02 (2026-12-20)

### Built
- `walkforward/data/sources/sec.py` (EDGAR client: User-Agent from config, requests spaced evenly by
  `ratelimit.IntervalLimiter` at 5/s, retries on 429/5xx and on the search's HTTP-200 backend errors; ticker
  lookup; Item 2.02 filter; acceptance-time parsing), `walkforward/data/earnings.py` (store, ticker map with
  validity windows, `tradable_session`, resumable fetch, coverage), `earnings_cli.py` (`wf earnings
  fetch|status`), `configs/earnings.yaml`. `walkforward/data/refresh.py` + `configs/data_refresh.yaml`: the
  retrainer's nightly news (current month) and earnings refresh, 21:30 ET weekdays.
- Tests (mocked HTTP only): `tests/data/sources/test_sec.py`, `tests/data/test_earnings.py`,
  `tests/data/test_earnings_cli.py`, `tests/data/test_refresh.py`; ET->UTC with DST (both transitions),
  `tradable_session` at 09:29:59 / 09:30 / 16:00, weekends, holidays, half days; pagination; resume after
  an interrupted run; `as_of` truncation; cache round trip.

### Facts found (probed 2026-12-20)
- `acceptanceDateTime` in the submissions JSON is real UTC (Apple's 16:30 ET releases: 20:30Z in summer,
  21:30Z in winter). Filings before ~2001 carry a date only (midnight ET): flagged, available at day's end.
- `data.sec.gov` and EDGAR's company search accept our generic User-Agent; `www.sec.gov/files/
  company_tickers.json` returns 403 without an e-mail in it. No e-mail was used: tickers resolve through the
  search (exact ticker match) and `cik_overrides`; setting `contact_email` to your own address enables the
  bulk file. The search misses delisted tickers, ranks some exact tickers out of its top 10 (K, EA), lacks
  KVUE's ticker and fails for "CLS": all in the overrides, each CIK checked against its filing history.
- Item 12 ("Results of Operations") began 2003-03-28 but EDGAR tags only show it from 2003-07-28 (earlier
  2003 releases were furnished under Item 9, e.g. Apple's April/July 2003 8-Ks are "7,9"); Item 2.02 from
  2004-08-24. Nothing for 2001-2002: earnings releases then were voluntary 8-Ks under other items.
- Tickers whose company changed CIK need windows (Alpaca serves the history under today's ticker): DIS, FOXA,
  CI, DD, DOW, DINO, FERG, AVGO, DKNG, BLK, APA; LB was reused by LandBridge. A check of every universe
  month for a filing within 100 days now leaves only foreign filers (SHOP, NXPI, CGC, ...), XOM, pre-merger
  SPACs (LCID, DJT) and a few sparse filers (BRK.B, APC, MARA, OKLO).

### Coverage (31,583 filings, 441 CIKs)
- Per year: 2003 349 (Jul-Dec), 2004 1,013, 2005-2015 1,117-1,396, 2016-2026 1,383-1,603 (207 companies in
  2003 to 375 in 2025; universe companies that were public then). 8-K/A 6-20 a year. 2 without a time.
- Per ticker: median 85, quartiles 41 / 98; most PNC 279 (it also files BlackRock's results), fewest XOM 2.
- Timing: pre-open 47%, post-close 45%, intraday 8%, weekend/holiday 0.1%.
- Several Item 2.02 filings per quarter are common (preliminary results, investor days, a subsidiary's
  results): studies should take the first filing per fiscal period.

### Plausibility: daily open gaps (SIP, split/dividend-adjusted) around `tradable_session`, 2016-2026
- 7,618 8-K filings of 419 tickers inside their universe months; 5,123 (67%) have a big gap (>= 3x the
  ticker's median absolute open gap and >= 2%) within +-3 sessions. The largest falls on `tradable_session`
  in 78.2% (random: 14%); the session before 5.0%, other days 3.0-3.7% each (noise level).
- By timing: post-close filings 80.1% on the session / 4.5% the session before; pre-open 78.5% / 3.4%;
  intraday 4.8% / 68.7%. Intraday acceptances (2.3% of these, 8% overall) mostly follow a release before the
  open or the prior evening (Costco 2022-03-04 12:47, PNC 2022-07-15 11:04, Berkshire's Saturday releases
  filed Monday): the reaction is already in the acceptance day's open, so `tradable_session` is a session
  after it. That errs safe for lookahead but understates availability; a study must not move these to the
  acceptance day's open (the filing came later), but should flag them (the gap is not news to the filing)
  or take the release time from news.
- Excess "gap before `tradable_session`" over the noise level: about 1.7 points of big-gap filings.

## Broad universe: mid and small caps with delisted names (2026-12-21)

`wf universe broad` and `configs/universe/us_broad.yaml`; data under `data/universe/us_broad/`, daily bars and
actions added to the shared cache. 129 months, 4,268 distinct members, 0.02% of symbol-months of unknown type.
No backtest or signal statistic was run on it. Runs select it with `symbols: us_broad:mid`; existing configs,
hashes and the top-100 universe are unchanged. Details, limits and biases: `docs/broad_universe.md`.
- **Dead tickers (protected engine, approved 2026-12-21):** the engine never closed a position whose ticker stopped
  trading. Band runs settle it on the next session (`Backtest(endings=...)`, exit reason `delisted`; from version
  791ee63 on every run does) from `wf universe broad endings`: 1,525 finished lives since the rebuild of 2026-12-24 (causes: [broad universe](broad_universe.md), "Biases"). First count: 674 deals, 308 calm, 45 renames, 491 unexplained, 3 known
  failures; until 2026-12-24: 1,521 lives, 672 deals, 308 calm, 42 renames, 138 deals and 112 bankruptcies from filings, 8 known losses, 241 unexplained. The 30% loss on unexplained endings is a judgement that errs against the strategy.
- **Endings from the companies' own 8-Ks (2026-12-22):** 250 of the 491 unexplained endings are decided by a filing: 138
  completed deals (last close) and 112 bankruptcies (everything lost), one accession number each in
  `configs/universe/us_broad_filed_endings.csv` (rule in `docs/research_journal/scripts/2026-12-22-filed-endings.py`).
  Eight more endings carry their own known loss (`known_losses`). The table was rebuilt with both the same night.
- **Corporate-action faults found by an independent review, fixed:** Alpaca's stock-dividend rate is already the
  multiplier, and we added 1: a 5% stock dividend doubled a holding (122 rows, none on a top-100 member; corrected on
  read for every run, so runs whose symbols have one get a new data hash). A split filed twice counts once. In band
  runs only: another company's actions under a reused ticker are dropped and spin-offs filed as splits flagged.
- **`random_entry` check fixed (protected `research/robustness.py`, approved 2026-12-21):** it compared raw prices, so
  random holds across a split were wrong, and ignored dead tickers. It now adjusts for splits, skips bars without
  trades and settles a hold at the end of a ticker's life with its loss. On run 20261222-043755-760e64ef the bar fell
  from $483k to $374k (still a fail). Stored verdicts are not rewritten; of 168 stored runs that failed the check, 5
  had beaten SPY's Sharpe, all champion variants, all 5 also failing the deflated Sharpe. Re-judged with the fixed check
  they still fail (80th to 91st percentile of the random runs; the champion 59th).
- **Loading:** adjustment factors and dollar volumes in one pass: 1,747 symbols in 37 s instead of over 2 minutes.
- **Costs by liquidity (protected engine, approved 2026-12-21):** optional `TieredCostModel` (SPEC §3.3). The table is
  `configs/costs/us_stocks.yaml`, from the quote sample. All 130 config hashes are unchanged.
- **Strategies traded only at the close:** `xs_reversal_moc` (the staggered reversal) and `earnings_drift_moc` send the
  order at the next open and fill at that session's close, to avoid the opening auction. New reversal parameter
  `action_exclusion`: 3 sessions in the new studies, because spin-offs are not price-adjusted.
- **Studies run 2026-12-22:** configs in `configs/strategies/clean_top100/`, `small_cap_reversal/`,
  `small_cap_earnings/` and `champion_close/` (all falsified, or no candidate); the last three use `configs/costs/us_stocks.yaml`.
- Found in the existing top-100 universe (not changed): 33 duplicate symbol-months from renames (DD/DWDP 19,
  DD/DOW 11, CCE/CCEP, DINO/HFC, DPS/KDP), and 30 actions inside member months filed under an old ticker and
  so not applied (RTX 14, DD 10, ELV 5, KDP 1).
  *Counted on 2026-12-22:* it also lacks 104 of the 12,300 slots with effective dates from 2016-04 to 2026-06 (0.85%), above all ROKU (50 months, 2018-2024), X, VIAC, NKLA and EMC; `us_broad:large` has them. By judgement, not by a rerun, no finished verdict is at risk (`docs/broad_universe.md`).

## Earnings filings for mid and small caps (2026-12-21)
Data only, no study was run. Full report: `docs/earnings_coverage.md`.
- Built: `wf earnings broad map|fetch|status` (`data/cik_map.py`, `data/earnings_broad.py`,
  `data/earnings_broad_cli.py`, `data/sources/sec_archive.py`; `configs/earnings_broad.yaml`). Maps ticker listings to
  dated CIKs from at least two kinds of evidence and stores Item 2.02 filings in `data/earnings_broad/`.
- Run on the real universe 2026-12-22 (every ticker ever in the mid or small band, 4,263 lives, 1,425 delisted):
  213,120 filings. A company is known for 99.9% of live and 99.1% of delisted member months; 98.6% and 97.2% of the
  domestic ones have an Item 2.02 filing in the 125 days before. 6-K filers (450 live, 146 delisted) have none.
- `map --renames` maps bars that traded under an earlier ticker by that ticker (TDAY was GCI).
- XOM: its 2026 holding company has a new CIK, so `data/earnings` has 2 filings instead of 136. Eleven more tickers
  there are wrong or incomplete (APC, APO, AVGO, BBBY, FERG, JCI, LB, MRVL, MTCH, SE, XL). Fixed in
  `configs/earnings.yaml`, and in `data/earnings` since the fetch of 2026-12-22.

## Trading costs for mid and small caps (2026-12-21/22)

- **Built:** `walkforward/research/spread_estimates.py` (time-weighted quoted half-spread; EDGE and Abdi-Ranaldo with signed
  pooling) with `tests/research/test_spread_estimates.py`; scripts `2026-12-21-quote-sample.py` (plan, resumable collect,
  report) and `2026-12-21-small-cap-costs.py` in `docs/research_journal/scripts/`. No strategy runs, no registry trials.
- **Fact found:** Alpaca's free plan serves historical SIP quotes and trades. Only real-time SIP needs a paid plan.
- **Data:** `data/quote_sample/` (git-ignored, 30 MB): 6,795 windows of quotes, trades for about 60% of them, tables as CSV.
- **Measured:** the cost table by dollar volume and price, the round trip by time of day and the 09:31 multiplier (4.1x) are in
  `docs/research_journal/2026-12-21-small-cap-costs.md`. The core ETF control reads 0.17-1.64 bps a side.
- **Applied only where a run config names the table** (`costs.tiers_file`); `configs/system.yaml` is unchanged. Auction
  fills and impact are not measured.

## Holds of up to a week, and costs by time of day (2026-12-22)

- **Holding limit:** research runs may hold up to 7 trading days (`RESEARCH_MAX_HOLDING_DAYS`); everything that trades, on paper or
  as a shadow, stays at 5 (`TRADING_MAX_HOLDING_DAYS`), and the live runner and shadows refuse a longer config.
- **Strategies:** `short_term_momentum` and `range_breakout` on a shared close-to-close book of overlapping tranches
  (`strategies/close_book.py`); configs in `configs/strategies/week_hold/`.
- **Costs by time of day (protected engine):** optional `time_of_day` in a cost table (SPEC §3.3), used by
  `configs/costs/us_stocks_intraday.yaml`. Existing configs, hashes and results are unchanged.
- **Intraday studies:** `research/intraday_costs.py` simulates day trades on a settled-cash account with costs by stock and
  time; `opening_gap` can buy fractional shares and read a chosen earnings store; configs in `configs/strategies/intraday_costs/`.
- **Data:** `data/quote_sample_intraday/` (git-ignored): 7,320 more quote windows, 60 days since 2021-07 in the top 100 at 11 times of day, and 120
  earnings mornings.
- **Results:** four studies, all falsified (journals 2026-12-22-*).
- **Paper accounts:** `.env.example` has places for three $1,000 accounts (day, aggressive, week). Only the week account is used, by `muni_new_year` (see "Municipal New Year sleeve").

## Data corrections and early-morning studies (2026-12-22)

- **Wrong vendor closes:** `data/close_fixes.py` with `configs/daily_close_fixes.csv` (both protected). Applied by `BarCache` to daily SIP
  bars; the files stay raw. A missing table stops the run.
- **Test that failed on Linux:** the pinned hash of `system.yaml` was the Windows one (paths are hashed with the platform's separator). Both are
  pinned now. The suite is run in the Linux image before every handover.
- **Known, not corrected:** vendor dividends missing in the test years (SPY 2018-06-15, SBUX 2018-11-14).
- **Accounts:** Alpaca says it has no cash accounts; under $2,000 it is a "limited margin" account. The settled-cash rule in the $1,000 studies is stricter than that.
- **Data:** `data/options/`, `data/insiders/`, `data/opening_auction/`, `data/official_closes/`, `data/passive_orders/` (git-ignored).

## Month-end switch and document check (2026-12-22, afternoon)

- **`month_end_switch`** (`strategies/month_end_switch.py`, `configs/strategies/month_end_switch.yaml`): SPY, or TLT in the month's last four sessions when SPY is
  the month's winner; sold one minute before the close. Research only.
- **`walkforward/docs_check.py`** (`python -m walkforward.docs_check`, run by `tests/test_docs_check.py`): every study is linked from the journal, once, and named in its index table;
  relative links in the README and `docs/*.md` work, upper and lower case included; the README's trial count is the newest one here. It is not in
  `walkforward/tooling/` because that folder is protected. The Docker test image has no `docs/`, so there only its unit tests run; CI's own test jobs check the documents.

## Municipal New Year sleeve (2026-12-22): deployed 18:27 ET

- **What:** the municipal fund trade of `2026-12-22-forced-sellers`, part A, with its rule and its 25 funds unchanged. `strategies/muni_new_year.py`,
  `configs/strategies/muni_new_year.yaml`, sleeve `muni_new_year` in `configs/system.yaml`. Paper only, on the $1,000 account `ALPACA_WEEK`; the other two $1,000 accounts stay empty.
- **State:** deployed. The `ALPACA_WEEK` account was checked on 2026-12-22 at 18:28 ET: $1,000.00 in cash, no positions, no open orders. All 25 funds were active and tradable at Alpaca at about 18:30 ET. It decides on **Thu 2026-12-24, 16:20 ET**.
- **Dates:** decided at the close of Thu 2026-12-24, bought at the open of Mon 2026-12-28 (a missed purchase may still fill through Wed 12-30), sold at the open of
  Mon 2027-01-11. Cash the rest of the year.
- **Limits at $1,000:** $60 an order, 5.5% a fund, 97% invested, a 3% daily loss. Whole shares; no purchase with fewer than 20 funds priced.
- **Holding exception:** nine sessions, for this sleeve and account only (`holding_exception`; SPEC §4). Everything else stays at five.
- **Known gaps:**
  - `wf backtest` on this config sells after five sessions, so it does not reproduce the study.
  - A fund delisted while held needs a person.
  - *Checked at Alpaca on 2026-12-23:* no split or merger is announced for the 25 funds up to 2027-01-31. One distribution falls inside the window this year (MFM, ex-date 2026-12-31, about 2 cents a share); in the ten past windows there was none.
  - Spreads just after the open, where it trades, are not measured; near the close they are 7.7 bps a side.
- **Rehearsed on 2026-12-23** for Thu 12-24 and Mon 12-28, with a564773 (running that day) and with 678defc: passed. On copies, with a fake clock, a simulated broker and made-up prices, so it shows the steps, not the result.
  - *Expected:* 25 purchases of about $944 in all are stored on Thu 12-24 at 16:20 ET and sent for the open of Mon 12-28. The exit is decided on Fri 2027-01-08 and sent on Mon 01-11. Not every limit order fills at once: in the rehearsal 22 of 25 purchases filled on 12-28 and the other 3 a session later; 19 of 25 sales filled on 01-11 and the other 6 on 01-12. With made-up prices these counts are only an example.
  - *The computer must be awake* on Thu 12-24 from 12:45 to 13:00 (the market closes at 13:00) and from 16:15 to 17:35 ET.
  - *If an alert says "no bars" or "decide missed":* `docker compose run --rm cli paper decide` the same day between 16:30 and 20:00 ET ([runbook](runbook.md)). Since version 8c8be8d a decision that never ran is only reported from 20:00 ET, as `missed session`, when `paper decide` no longer works. So check before 20:00 that the evening's decision was made.

## Dashboard: research overview (2026-12-22): deployed 18:27 ET

- **New page, Research overview** (`monitoring/dashboard_research.py`): every study with type, outcome and summary, and the roadmap's sections. It reads `docs/journal.md`,
  `docs/roadmap.md` and the registry, and depends on the journal's table and line format (described at the top of `docs/journal.md`).
- **Leaderboard:** shows each study's outcome, blank for runs not linked to a study. **Sleeves and the $1,000 accounts by role** come from `configs/system.yaml` and the new `configs/dashboard.yaml`.
- Nine pages now. `make dashboard` rebuilds the image.

## Incident 2026-12-22: the champion's daily decision failed

1. **16:20 ET:** the paper champion's decision stopped with "unable to open database file", on the bar cache's database.
2. **Likely cause, not proven:** a minute-bar download from Windows was writing the same file at that moment.
3. **Outcome: no trade was lost.** The decision was repeated at 16:42 ET, after the end-of-day job. The bar of 2026-12-22 is recorded as decided, with no orders for
   2026-12-23: the eight positions bought that morning are kept. The account is reconciled and the runner healthy.
   *Side effect:* that day's daily summary says "no live decisions today" for this sleeve, because it ran before the repeat.
4. **Fix, deployed at 18:27 ET:** a daily sleeve reads its bars up to 4 times, 30 s apart, before anything is decided or stored (`paper.decision_attempts`,
   `paper.decision_retry_seconds` in `configs/system.yaml`; `live/runner.py`).
5. **Operating rule from now on:** no downloads into the data cache from the host around the paper jobs, on weekdays 09:00-09:50 and 16:15-16:45 ET (now in the [manual](manual.md#3-download-history-one-off)).
   *Stricter since the same evening:* none from the host at all while the services run ("Fixes from the efficiency review" below).

## Code audit (2026-12-22, evening): fixes deployed 18:27 ET

An independent audit of the code. No published research result changes.

| What was wrong | Consequence | Fix |
|---|---|---|
| Fills decided at the close and made at the next open counted as marketable | The first cost calibration would have taken the market's overnight moves for trading costs. The champion's 11 fills of 2026-12-22 were such fills | Marked `overnight`, left out of the calibration and of the daily review's slippage check (`costs/fills.py`, `monitoring/review.py`) |
| A new champion was judged on its predecessor's equity and sales too | One demotion would have caused more on the next evenings, down to cash | Judged only since it became champion (`live/champion.py`) |
| An error in one sleeve ended the job for all | The sleeves after it did not decide, trade or reconcile | Alerted, and the others still run (`live/scheduler.py`) |
| A sleeve that couldn't start stayed out until a restart | A broker outage at startup cost trading days | It tries again before each job (`recover` in `live/runner.py`) |
| Slippage was averaged by shares | Cheap stocks weighed too much | Weighted by dollars. A daily sleeve's line now reads "x bps against the last close" |
| 30-minute and scaled-exit (15m30m) models counted as swing | They would have needed 8 weeks as challengers, not 4 | Intraday: 4 weeks. The dashboard shows the judge's own number |
| Retraining ran every month, though windows move only every `test_months` | The same model was fitted again and trials added | Skipped while the newest version has the newest training window (`models/retrain.py`) |
| Live configs followed `latest:` | Any training run could change what the paper sleeve and shadows load | Versions pinned in `configs/system.yaml` and `configs/strategies/live_model_15m.yaml` |
| Texts promised that a hung service restarts; the runner didn't beat during the evening reports | A hang needs a person; a healthy runner could look unhealthy | Texts corrected; it beats between the reports |
| Model runs' deflated Sharpe was blank in the registry's list; random entries paid the flat cost even where costs are set per symbol | Missing on the leaderboard; no registered run was affected by the second | Both fixed; an unused function removed |

## More shadows (2026-12-22): deployed 20:49 ET

- **Limit:** `paper.max_challengers` is 6 (was 3), approved by the owner on 2026-12-22 (SPEC §8.1). All six are now configured.
- **New, from 2026-12-23, without orders:** `reversal_volrank80_shadow` (`xs_reversal_long_volrank80`, journal 2026-12-18-regime-filters) and `month_end_switch_shadow`
  (`month_end_switch`, journal 2026-12-22-month-end-rebalancing). Both are leads, not winners.
- **New, from 2026-12-24, without orders:** `weakest_funds_shadow` (`weakest_funds`, `strategies/weakest_funds.py`): the rule of journal 2026-12-22-losers-in-the-auction, a lead that was falsified after costs (+13.8% a year before,
  +4.7% after, t 1.06; about zero after costs since June 2022). It will probably take years to settle, and it can't measure what a real auction order costs. The engine charged a flat 2.3 bps a side, the study's average; that exception was refused with the owner's agreement on 2026-12-24, so it gets the normal 4 bps from the evening of Mon 2026-12-28 on ("A run may not charge less than the cost rules" below). The engine also
  sells a fund held for five sessions, which the study did not.
- **They can't be promoted yet:** the gates need the newest registered run of kind `backtest` with the config's name (`research_run` in `live/champion.py`), and none of the three has one
  (`xs_reversal_long_volrank80` has only a walk-forward run). `live/promotion.py` then answers "no backtest reference". Registering such a backtest would switch the gates on.
  With the new rule ("Main tests" below) a research pass is needed instead, so that no longer helps.

## Research agent, more often (2026-12-22): deployed 20:49 ET

Approved by the owner on 2026-12-22, because the agent runs on the subscription and used little of it.

- **Schedule and budget** (`configs/system.yaml`, SPEC §9): Sunday, Monday, Wednesday and Thursday at 20:00 ET (was Wednesday and Sunday); $150 a month (was $80), notional. Still $8 and 100 turns a run.
- **More data** (`agent/snapshot.py`): its copy also gets the mid and small-cap bands with endings and action fixes, both earnings stores and the insider purchases, all cut at the research cutoff; an end date after the cutoff
  is blanked. Checked on the real tables: no date is after the cutoff except our own download time (`first_seen_at`). That alone didn't make it free of later information (next section, with the fix). Not included: option quotes and raw 8-K submissions.
- **Dashboard:** "Finished studies" no longer counts studies shelved without a run.
- **Already active, local only:** its instructions (git-ignored, read at each run). Count events, costs and the detectable edge before a backtest and drop what can't pay; use the measured cost tables; keep going while much of the
  allowance is left; leave the waiting studies alone; don't switch the promotion gates on for a shadow by registering its backtest. Mondays are for auditing our own best results.

## Accuracy audit of the whole repo (2026-12-22, evening)

A separate agent recomputed numbers and checked claims. It found no wrong verdict, and no lookahead in the code it read. It did find claims that were too strong; corrected:

- **"Written beforehand" can't be proven** for 22 studies of 2026-12-22, the municipal trade that is on paper included: the first trial was logged 3 to 107 seconds after the stated time, and no entry was in git before its results.
  From now on an entry and its script are committed before the study runs (`docs/journal.md`).
- **Deflated Sharpe:** the hurdle is now an annual Sharpe of about 7.1, so a failure says little. It is a label only: neither the evaluator nor the promotion reads it.
  The larger risk is the promotion gate, which is checked every evening. Approved by the owner the same evening ([proposal](multiple_testing_proposal.md)) and built since: "Main tests" below.
- **Mid and small caps:** some companies' stored history starts only after a bankruptcy (`docs/broad_universe.md`, bias 4).
- **SPY's reference** of 0.86 is about 0.84 with corrected closes and the missing dividend of 2018-06-15.
- **Trial counts are a lower bound:** at least one engine run was never logged, and diagnostic reruns are not counted.
- **The research agent's data was not free of later information.** Dates are cut, but the current asset lists (`alpaca_assets`, `symbol_directory`) show which stocks disappeared after the cutoff.
  *Fix, deployed* (`agent/snapshot.py`; approved by the owner): which rows and files exist now also follows from what was known by the cutoff. Kept are funds and members of the top 100 or a broad band by then;
  companies renamed later go back to the ticker of their day; later ends, today's company names and the asset lists are left out, and files of earlier snapshots are removed. It refuses to run, and deletes nothing, if the main folder's manifest or universe table is missing or one of its own folders is a link.
  *First full run,* finished 2026-12-22 21:16 ET (exit 0, 1,489 s): 875 partitions copied, 4,974 truncated, 25,398 unchanged, 588 member rows moved off later tickers, 0 dropped, 7,531 old files removed. A separate check found no date after 2026-06-22 in any of 32,133 parquet files,
  4,217 daily symbol folders instead of 10,678, and no asset list or symbol directory. All 49 tickers in the folder with a later name change were listed before the cutoff.
  *Still open:* (0) closed since 2026-12-22, 22:26 ET: the agent's container also mounted `experiments/` and `logs/`, where run files hold later tickers (such as VMRK) and `logs/paper.log` holds current fill prices ("The research agent's own folder" below). (a) a ticker reused by another company, whose earlier bars the vendor overwrote, is missing: SUPN, still trading at the cutoff, and PARA and ECHO, which were dead by then. (b) Files in the agent's clone of the repo tell of later events:
  `configs/universe/us_broad_filed_endings.csv`, `configs/earnings.yaml`, `configs/earnings_cik_fixes.yaml`, `configs/daily_close_fixes.csv`, `docs/earnings_coverage.md`, the journals and git history. (c) Band membership was decided with
  listings seen later; no affected member was found at this cutoff.
- What the audit and an efficiency review left open is in `docs/ideas_backlog.md`, "Data and engineering, open".
- **Old studies re-read for look-ahead errors** (2026-12-22, night; reading and counts, no returns): no verdict is in doubt, with one exception. The volatility gate's Sharpe of 0.88 (`volrank80`) was measured on the old top-100 list at one start date;
  its re-test, written beforehand (`2026-12-22-volatility-gate-clean-list`), failed on 2026-12-23. Small errors that change no verdict are noted in `2026-12-22-frequent-stock-rules` and `2026-12-22-insider-purchases`.
  *Not read:* how `overnight_reversal.py` handles expiry, the earnings, calendar and big-move strategies, `insider-same-day` (on purpose), and parts of a few cost scripts.

## Fixes from the efficiency review (2026-12-22): deployed 20:49 ET

Merged with PR #43. All services ran main 2630de6 from 20:49 to 22:26 ET, then cd0879b ("The research agent's own folder" below).

- **Database locks** (`data/container.py`): Windows and the containers don't share SQLite locks. Measured on a copy of the manifest: while Windows only read it, a third of a container's writes failed with "disk I/O error".
  Outside a container, offline work now reads a private copy of the manifest, and downloads are refused while a service's heartbeat is at most 15 minutes old. `wf paper` and its `check`, `status`, `decide`, `resume`, `flatten` and `eod` run only in a
  container (`docker compose run --rm cli paper status`); `halt` and `health` work everywhere.
- **Missed and failed jobs send an alert** (`live/jobs.py`; runner, collector, retrainer). Latest starts: the orders 09:27 ET; the decision, end of day, daily review and the collector's end of day 20:00. When the runner starts, it alerts if
  today's orders were not sent, or if the fill check, the decision or the end of day is missing. Nothing is caught up automatically.
- **A missed decision by hand:** `docker compose run --rm cli paper decide`, on a trading day from 16:30 to 20:00 ET. Only for daily sleeves without a decision for that session (halted ones and those not started yet are left out), never a second one. The review before the commit found that a repeated try cancelled the orders of the first one and still said "decided"; fixed in `live/runner.py`, with two tests.
- **Logs and stopping:** each job is logged with its name and duration (frequent ones only when slow). The services stop on SIGINT: a running job gets 20 s, the container up to 45 s.
- **Collector:** the day's quote count comes from the file footers and includes repeated timestamps, so it is about 3.6% higher than before: a break in the series, not more data. Polling asks only from the earliest of the symbols' last
  recorded bars.
- Still open: `docs/ideas_backlog.md`, "Data and engineering, open".

## Paper check (2026-12-22, night): fixes deployed 22:26 ET

The first evening jobs with the new code ran on 2026-12-23: the decision was made and the end of day was complete. The new figures of the comparison itself weren't checked for this note.

- **Champion:** the slippage shown was mostly the overnight move. Against the open it paid +6.1 bps a side over 12 orders (standard error 14.5), so nothing is proven. At this spread of results, a standard error of 2 bps a side takes about 630 orders, and showing a cost of 2 bps (t 2) about 2,500. From only 12 orders these numbers are themselves uncertain: plausibly 320 to 1,800, and 1,300 to 7,300.
- **`orb_probe`:** +0.47 bps against the mid over 81 limit orders in 5 days, on liquid ETFs. Paper fills are simulated, so this is no reason to lower the costs in studies.
- **Fault in the replay:** `orb_probe` was $1,303 ahead of its replay, mostly because of the replay itself. It took the minute volume of IEX, a small part of the market, for the whole market's. This had been fixed only for event runs.
  `overnight_shadow` was hardly affected (about $7). A search of a copy of the registry (318 runs) found no finished study affected.
- **Five fixes** (`live/shadow.py`, `live/runner.py`, `live/oms.py`, `live/scheduler.py`; rules in SPEC §3.5 and §8.2):
  1. A replay on IEX minute bars prices orders against the whole market's volume, estimated from previous sessions only. Where that is unknown it uses the IEX volume and says so.
  2. Paper and simulation start from the last equity before the sleeve's start. Fills of positions decided before it are left out and shown separately.
  3. Daily sleeves report the overnight move ("the market, not a cost") and the fill against the open separately, with order count and standard error. Intraday sleeves still compare with the last bar's close.
  4. Fills are stored with the broker's fill time, ours only if that is missing or impossible.
  5. Parity: every difference is counted. Alerts only for missing bars or values, prices off by more than 5 bps, signals also off by more than a quarter of their own spread, and purchases that only paper or only the replay decided.
- **From the final review, fixed too:** a missing daily bar leaves only the sessions that use it without the market's volume. A halted sleeve, a `STOP` file or a missed decision gives a note instead of a false order alert.
  A fill noticed a day late now counts from its real day, so an exit at the maximum hold can come one session earlier than before, which is correct. *Limit:* after a halt partway through a day the 15-minute model can still give one false order alert.
- **Effect, measured on copies:** `orb_probe`'s gap went from +$1,303 to +$205. The rest is almost all the difference between assumed costs and paper fills; 8 simulated fills have no match on paper.
- **Parity alert of 2026-12-16:** a bug in the live code, fixed that day (51ab021). No data lost.
- **Champion on Mon 2026-12-28:** its purchases have room for about two new names, because sales free money only once they are filled, and refused orders aren't tried again. It will probably be only about 20% invested, 10 points more for each old name picked again. Nothing is broken: this follows from how purchases are checked ("A full book swings between full and empty" below).
  Paper refuses an order that is too large, the backtest trims it. Left as it is: selling first was tested on 2026-12-19 and was worse.

## Rehearsal of the next evenings (2026-12-22, night): three faults fixed, deployed 2026-12-23, 00:22 ET

The first evening jobs with these fixes ran on Wed 2026-12-23, 16:20 and 16:30 ET, as they should: the decision was made, all 25 municipal funds had the day's bar (counted in the bar files afterwards), the end of day was complete and `end_of_day.json` was written. The daily review at 17:30 ET came as a warning with 2 drift findings: the predictions of `model_sleeve` and `ridge_15m_lean_shadow` spread only 0.46 and 0.45 times as much as in training. `orb_probe`'s paper result was 310 dollars above the simulated one. That is not a gain from the strategy: 22 fills of lots from before the start are left out, and 8 simulated fills had no paper fill.

On copies of the data, with a fake clock and a simulated broker. If the bars come on time, the evening jobs of Wed 12-23 and Thu 12-24 work; in the rehearsal `muni_new_year` stored its 25 orders for Mon 12-28. The 21:30 data refresh was not rehearsed.
The fixes were approved by the owner. The code review found four more points in them, one of them serious (a broker error in the middle of an intraday step could have sold what was just bought); all four are fixed, and the second review found nothing to change.

| What was wrong | Fix |
|---|---|
| Daily bars that came late were marked as fetched. So neither the retries nor `wf paper decide` could get them | Missing daily bars are asked for again until midnight at the end of the next session (`data/cache.py`). After the fourth try one critical alert; `paper decide` then works |
| If part of the bars was missing, nobody was told | A warning from 5% of the sleeve's current symbols, or any it holds. It still decides on the others (`live/runner.py`) |
| A crash while orders were being stored left a partial basket, taken for complete after the restart | Orders are stored first, then the state, then the last tick (`live/runner.py`, `live/driver.py`). The basket is completed by `paper decide`, not by the restart itself |

*Also seen:* with Alpaca unreachable, two sleeves together kept retrying for 7 min 8 s.
What to do at each alert: [manual](manual.md#when-somethings-wrong), "When something's wrong".

## Main tests and one promotion look (2026-12-22, night): deployed 22:26 ET

Approved by the owner that evening. Rules: SPEC §7.2 and §8.3; reasons: [proposal](multiple_testing_proposal.md); how a study declares its test: top of [`journal.md`](journal.md). The first evening review under the new gates is that of 2026-12-23. It has not been seen yet.

- **One main test a study** (`research/registry.py`, `research/runner.py`, `wf study register|list`, `study_budget:` in `configs/system.yaml`): declared in the committed journal entry, registered by a person, paid with 1, 3 or 10 of 200 points a year. The registry computes the
  p-value itself. The outcome is *research pass*, *lead* or *undecided*, and can't be changed. All other runs, and all earlier ones, are exploration. The deflated Sharpe is no longer a check.
- **Starts on 2027-01-01.** Before that every registration is refused.
- **Promotion** (`live/promotion.py`, `live/champion.py`): only with a research pass of exactly that strategy config. 252 sessions count from the first evening review after the pass; then one look. A strategy config gets one look ever, under any name or start date. The research agent's own runs are never the champion's reference. Demotion of the champion still works every evening.
- **Limits:** only `wf backtest --study` with a fixed strategy config can lead to a promotion; models and walk-forward runs can't be main tests yet. **No current shadow can be promoted:** none has a research pass.
- **The budget aims at about 10% a year; it is no proven limit.** The first version was audited: about 9 to 10% a year when days are nearly independent, 11 to 16% with mild and up to 24% with stronger day-to-day correlation, and about 21% for a single study of a rule with rare large losses (30 trades).
- **Fixed after two audits:**
  - The standard error is multiplied by 1.10. A long sample needs a t of about 3.62, 3.26 or 2.83 for 1, 3 or 10 points.
  - A rule with capped gains and rare large losses declares its largest loss, and the test adds it twice.
  - Returns that look booked over several days can't pass (autocorrelation above 0.40).
  - Exposure to SPY, today's and yesterday's, is removed and doesn't count as gain. The same for long Treasury bonds (TLT), deployed 2026-12-23, 00:22 ET.
  - Found by the second audit: plain SPY could pass against cash returns of zero through rounding, and exposure booked a day late escaped. Samples with missing trading days and two checks of the same name are now refused; bad inputs are refused before any trial is logged.
- **`cash` as the benchmark** is allowed if the study declares it beforehand, with the risk premium its rule may live on. Since 2026-12-23, 00:22 ET, `wf backtest --study` takes T-bill interest off the invested share, and a cash series of zeros is refused. Premiums that neither SPY nor TLT shares, such as those of short bonds or credit, no longer pass by being held: the strategy must beat always holding its own average positions (`research/holding.py`, built 2026-12-23; table in SPEC §7.2). The average leaves out the year after each day and is topped up to the strategy's total. With a true Sharpe ratio of 1.0 and ten years of data, a rule that times one credit fund passes in 7.6 / 15.9% of samples (3 / 10 points) if it is in half the time, and in 0.9 / 2.8% if it is in 80% of the time; without this test in 41.3 / 58.8% and 42.4 / 60.2%. Stepping aside only to lower the risk doesn't count as a gain either. Rules whose look-back plus holding time is more than a year, or that wait for a price, aren't covered.
- **Chance to pass, ten years of data, 3 points:** a true Sharpe of 1.0 passes a bit under half the time, 1.5 more than nine times in ten, 0.5 almost never; a market-neutral rule judged against SPY practically never (table in SPEC §7.2).
- **Measured after the change, in made-up data (one year):** false passes at about 0.25 to 0.9 of the rate paid for, up to a day-to-day correlation of 0.20; about 1.0 to 1.1 times at 0.30.
- **Known limit:** a large loss that nobody declared. With a one-day crash of 20 daily standard deviations once a year, false passes come at 4 to 5 times the rate paid for; with 30 trades, of which 5% lose 19 times the usual win, up to 393 times. The code can't detect a wrong declaration; the audit before each merge must.
- **`wf study register` needs git,** which the service image doesn't have. So it runs on the Windows host, only while no container writes the registry (Windows and the containers don't share its locks).
- **Protected:** `walkforward/research/cli.py` and its test are on the list of files the agent may not change, because the command checks who registers and that the entry is committed.

## The research agent's own folder (2026-12-22, night): deployed 22:26 ET

Merged with PR #44. Main cd0879b runs since 22:26 ET, GitHub's checks green, the registry backed up first. The retrainer started first and its first merge was clean ("nothing new"); both registries hold 27,338 counted trials.
All services run and are healthy, the agent with a fresh clone.

- **What:** the agent works in `experiments/agent/` with its own registry, runs and launcher logs. The main `experiments/` and `logs/` are no longer mounted (`docker-compose.yml`). Its raw outputs are then in `experiments/agent/logs/agent/`.
- **Merge** (`agent/merge.py`, `wf agent merge`): the retrainer joins the two registries every hour at minute 50, ten minutes before a session. New trials, runs, model entries and spend go into the main registry, each row once. Back go all trials (those that end after the
  cutoff without name and result), runs up to the cutoff, main tests and verdicts, and the spend. Main tests, promotions and holdout looks written by the agent are refused and reported.
  The retrainer also merges once when it starts.
- **Nothing in the agent's registry is trusted** (`agent/untrusted.py`): each row is checked first. An unusable trial still counts, without its result; other unusable rows stay out. Both are reported. Links, foreign views or triggers, an oversized registry and work over 120 s stop the merge with an alert; a run folder above 300 MB is refused alone.
- **Second review:** five small faults, all fixed with tests: a run without a usable id, very deeply nested JSON, a journal file that vanishes during the check, one oversized run folder that stopped everything, and two shadows of one config that each got a promotion look.
  `tests/agent` passes on Linux (118 tests).
- **Missed sessions:** the launcher now also alerts when a session was missed because the computer slept or was busy.
- **No start without it:** the launcher refuses a run if the last merge is more than 24 hours old, because the trial count and the spend would be too low.
- **Known limits:** the weekly digest shows current paper results by design (SPEC §9). Files in the agent's clone and git history tell of later events (accuracy audit above). A deleted agent registry is noticed, but not how many trials since the last merge were lost.
  Trials deleted before a merge are reported from the gap in their numbers, but an agent that also edits SQLite's own counter could hide them.
  The launcher's alerts reach Discord but not the daily review.

## The company reserve (2026-12-22, night): deployed 2026-12-23, 00:22 ET

Decided by the owner on 2026-12-22. Rules: SPEC §9.4; code: `data/reserve.py`, `agent/snapshot.py`; steps to switch it on: [manual](manual.md#the-research-agent), "The company reserve". The table was frozen on 2026-12-23 (founding hash 286a6739...) and the code runs as commit b9b195e.
The agent's data was rebuilt without the reserved companies (complete 2026-12-23, 00:42 ET, with the founding hash; no reserved company among its mid and small members), and its container has been running since 00:43 ET.

- **What:** half of the companies ranked 101 to 1,500 are kept for main tests in all years. A fixed hash of the company number decides, so nobody can choose. Drawn were 2,050 of the 4,122 companies that were ever in the mid or small band (2,070 of 4,152 with the large band). Tickers, share classes and renamed companies count together. The large band, the top 100 and funds stay open.
- **Why:** an idea found on one half can then be proven on companies that nobody explores from now on.
- **The research agent** can't see them: its nightly snapshot leaves them out of every table while they are closed (small leftovers are listed in SPEC §9.4). Its launcher refuses a session, with an alert, if the last snapshot wasn't completed with the configured reserve, and it may not change `data/reserve.py` or its test.
- **On the host it is a rule, not a barrier.** Study scripts skip them through a helper (`OpenHalf`); `wf backtest` on a `us_broad` band still sees both halves.
- **Exceptions, promised before:** the second sample of insider purchases and the filing gaps keep their full samples. The check on the 3,100 insider events already seen also uses both halves and can't earn a pass.
- **Limits:** both halves share the same years, so nothing market-wide is protected. Kinds of rule that earlier studies tried on all companies can't be proven here either. Half the companies also mean less power (backlog, "Which data are still unseen?").
- **By a person only:** the table is drawn once and extended after each rebuild of the broad universe. No service writes it.

## The night of 2026-12-23

**Merged and deployed at about 00:22 ET:** commit b9b195e (merged by the owner at 00:15). It holds the company reserve, the launcher's check, the main test's rules for bills and bonds, the paper fixes for late bars and partial baskets, and three committed studies or amendments.
For this night only, the owner allows the coordinating agent to commit and merge.

**Merged and deployed at 01:16 ET:** commit 798bca9 (PR #45, merge 367d7a6). The coordinating agent merged it on the owner's permission for this night, bypassing the one-review rule; no person reviewed it; all automatic checks were green.
That recording is off was confirmed in the running collector. The first evening refresh with the new steps was that of Wed 2026-12-23, 21:30 ET: done without errors ("Deployments"). What the merge holds:
- **Orders after a missed evening** (`live/runner.py`, `live/driver.py`): for each stock only the newest decision's unsent orders are sent. An exit at the holding limit replaces the strategy's order in that stock, unless that already closes the whole position at the market. A repeated decision no longer sees the orders of its own first try. What is left: backlog, "Late orders after a missed evening".
- **Recording live IEX bars and quotes is switched off** (`live_data.record_bars`, `record_quotes`). Alpaca's history held everything we had recorded in the samples compared: quotes of 3 symbols on 2 days, bars of 115 symbols on 2 days. A few bars had been corrected since they were recorded. The day's minute bars are still downloaded every evening.
- **New in the nightly refresh** (21:30 ET): a dated copy of Alpaca's asset flags (`data/reference/assets_daily`), a sample of the day's full-market spreads (`costs/nbbo.py`, `data/costs/spreads_sip`), which the cost report now uses, and T-bill rates.
- **T-bill rates come from the US Treasury,** not from FRED, whose terms, as we read them, forbid storing its data. On 6,121 common days the largest difference was 0.0. By hand: `wf data bills [--full]`.

**PR #46** (merge c1d0ad9, 01:35 ET) brought in the study below. The coordinating agent merged it, bypassing the one-review rule; no person reviewed it; all automatic checks were green.

**The nightly research snapshot (02:00 ET) ran with the new code** in 754 s. No reserved company is in the agent's mid and small lists (the reserve doesn't cover the large list).

**Searches for new ideas:** none of these groups is worth a study. Reasons, numbers and what would reopen each: backlog, "Looked at and dropped without a test"; for the last two, "Costs and execution" and "How big must an edge be?".
- attention and news data
- the volatility curve and credit signals, to time SPY
- spot crypto
- trading outside regular hours (by measured cost)
- quiet bond funds and near-identical pairs
- patient orders for closed leads, asked again
- longer histories for short-horizon rules

**Closed without a run:** opening-range breakouts in stocks in play (journal 2026-12-23-stocks-in-play). The published edge is 7.9 bps a trade before costs (derived), the quoted round trip 11.3 to 15.7 bps, measured on 44 random days without the reserved companies.

**Run and closed:** a ranking model on 31 weak daily signals in mid and small caps (journal 2026-12-23-ml-small-caps). Committed in 1689f20, run once from 02:31 to 02:45 ET. Eight of nine conditions failed; three trials. The reserved companies were not used.

**Merged and deployed: PR #47** (merge 385f4e9 at 04:19 ET, deployed at about 04:24 ET). The coordinating agent merged it on the owner's permission for this night, bypassing the one-review rule; no person reviewed it; all six automatic checks were green.
The services and the agent's image were rebuilt; `uv sync` and `uv run wf agent settings` were run on the host. What the merge holds:
- **Faster backtests.** Universe lookups, signals, bars and metrics no longer repeat work, and `wf run --workers N` can run walk-forward windows in parallel (SPEC, `wf run`). Two stored real runs were repeated in a container with exactly the same results, in about 160 to 180 seconds each on a busy computer instead of 5 to 6 minutes.
- **Main tests must also beat always holding the same positions** (`research/holding.py`; "Main tests and one promotion look" above, SPEC §7.2).
- **The kill switch stays on** when a single sleeve is resumed (own section below).
- **Encrypted backups,** off until the owner sets them up (own section below). Until then the missing backup outside this computer stays a known gap.
- **Yahoo and FRED are gone** as data sources: their terms, as we read them, forbid our use. There is no daily fallback source any more. Part of the stored Yahoo files was deleted later that day; other files from Yahoo, FRED and Cboe are still stored (backlog, "Data and engineering, open").
- **Light health check:** Docker's check every minute reads one small file instead of starting the whole program, about 0.4 s instead of 8. A heartbeat more than 60 seconds in the future counts as unhealthy.
- **Long jobs beat too** (`JobBeat` in `monitoring/heartbeat.py`; built 2026-12-23): on progress only, so a hung job still shows. `paper eod` by hand no longer writes the runner's heartbeat, which made a stopped runner look alive. Docker marks a service unhealthy after three failed checks, about five minutes without a beat.
  The collector's evening job took 1,138 to 1,268 s. On 2026-12-22 at most the last 6 s went into the market snapshot; the minute bars were already there (the runner had fetched them at 16:31). The rest was mostly opening some 57,000 small files of recorded quotes and bars, which ended when recording was switched off. The next evening job, Wed 2026-12-23, should take seconds.
  In the runner the job that needs it is the universe refresh on a month's last session (next: Thu 2026-12-31): it asks for new daily bars of some 6,800 symbols, rewrites the file of each that still trades and then reads them all. At the 0.12 s a file seen on 2026-12-22 that is up to about 12 minutes of writing, until now without a beat.
- **Record of the model shadows:** each evening adds a line to `predictions.log.jsonl` with version, code hash and checksums, and never rewrites another version's sessions.
- **New rules written, not run** (the insider look was closed unread at 04:00 ET the same night): one reading of the two model shadows in January 2028 (2026-12-23-model-shadows-reading) and one look at insider purchases on later days in January 2029 (2026-12-23-insider-forward). The minute bars for the last half hour were complete at 03:02 ET, before any return was computed.
- **Plan for January's 10 points** (roadmap, "Next", 3): eleven known effects were ranked by their chance to pass a main test; on the assumptions used, none is above 10% (backlog, "Which known effect deserves a main test in January 2027?"). The filing gaps get a check of their costs first, which stops them above 15 bps a round trip and reads no returns. It was committed (57a128d) before its run, which said stop at 05:23 ET.

**After PR #47** (built and studied later that night, merged as PR #48, a564773, 05:25 ET, again with the administrator override; all six checks green, no person reviewed it; deployed 05:28 ET, all services and the agent's image, retrainer healthy):
- **The retrainer has a heartbeat too** (built 2026-12-23): before, a hung job there was seen by nobody. It beats every minute, and during a job after each request, file, company, symbol or training window. Docker's check and the dashboard show it. The daily review (17:30 ET) warns if the last beat is more than 15 minutes old, so a job that hangs in the evening or at night shows in Docker after about five minutes but is reported only at the next review.
  A job's beats stop after `retrain.job_minutes` (snapshot and refresh 2 hours, retraining 12). Nothing restarts or stops a job because of its heartbeat. The retrainer's fresh beat now also keeps programs on Windows from downloading into the shared data folder. After a sleep, the review waits up to 90 seconds for its first new beat.
- **Four studies run and closed:** the volatility gate on the corrected list, insider purchases at real quotes, the day's losers in the last half hour, and dealer gamma. Numbers: "Research log" above. A fifth, `2026-12-23-insider-forward`, was closed unread because the insider check said stop.
- **Three kinds of ideas looked at for the first time** (backlog): company accounts (quality, value, profitability) and weather forecasts for natural gas are closed by reading. SPACs below their trust value are not recommended for live money: about $20 a year on $1,000. One check on past prices was left, as a draft on hold ("The day of 2026-12-23" below); it was dropped on 2026-12-24.

## Encrypted backups (2026-12-23, night): built, off until the owner sets them up

SPEC §12.6; set-up and restore: [`runbook.md`](runbook.md); code: `walkforward/backup/`.

- **Off by default.** Without `BACKUP_DIR` and `BACKUP_PASSWORD` in `.env` there is no job, no alert and no file; an empty Docker volume stands in for the folder. With only one of them, or a weak password, the retrainer alerts when it starts.
- **Where it runs:** in the retrainer, the only scheduled service besides the runner that sees every database. The backup folder isn't mounted into the runner, so a missing drive can't stop trading. The runner only reads the age of the last good backup.
- **New dependency:** `cryptography` (AES-256-GCM). Python's standard library has no authenticated cipher, and none was in the lock file.
- **Decisions:** a fall in the row counts stops the backup instead of only warning, so the good old ones are never rotated away. The agent's registry is read with the merge's guards; if it can't be, the backup is made without it and alerts. One backup on the weekend (Sunday), so Saturday doesn't count for the 26 hours.
- **From the review, fixed:** with `data/backup/state.json` lost, the row counts were not compared, and later backups of an emptied registry would have pushed out every good one. The counts now come from the newest readable archive. The new archive is never deleted, dates in the future are reported and stop all deleting, and the backup has its own process with a limit of 90 minutes.
- **Not tested yet:** a run in the containers with the real data, how long the Sunday backup takes there, and how a sync program reacts to the finished file.

## The kill switch stays on until it is switched off (2026-12-23, night)

- `wf paper resume <sleeve>` used to remove the `STOP` file for all sleeves too, so resuming one started every other one. Now it removes only that sleeve's file and halt, and says if everything is still stopped. `wf paper resume --all` removes only the file for all.
- An order marked `submitted` that Alpaca doesn't know (after a timeout, or in a restored order book) is sent again only on the New York day it was first sent, before the close, and not while its sleeve is stopped or halted (`live/oms.py`). Until then it stays `submitted`, and reconciliation reports it as `held_order` and halts the sleeve.
- From an earlier day it is never sent again. Alpaca is asked once more; then a day order is closed in our book with an alert: had it arrived, Alpaca would know it, and it could no longer trade. In the first hour, and for good-till-cancelled orders always, it stays open and halts the sleeve.
- **Exits that protect** (made by `flatten`, by hand or by the daily loss limit) are sent again despite a halt, and by a repeated `paper flatten` despite the `STOP` file: the same order with the same id, and only while it and the other open orders on its side do no more than close the position Alpaca shows now. Otherwise it is held and reported, for example after a sale by hand.
- `paper flatten` leaves a symbol alone whose order's fate stays unclear, names it, alerts and ends with exit code 1.
- **The runner keeps a person's exits** (found in the last review): a halt, or the runner's first look at the `STOP` file, used to cancel exits that `paper flatten` had just sent. Now a halt leaves them, the check at 09:45 too, and the kill switch cancels only those made before the newest `STOP` file. A second `paper halt` counts anew. Up to 30 seconds of clock difference count in favour of the exit: it only closes a position.
- `paper halt` now prints that 30-second rule. A `paper halt` also counts anew after a `STOP` file dated in the future. While a `STOP` file is there, the daily loss limit isn't checked, now also not at 09:45: it neither sells nor halts.
- **No silent rest:** `flatten` looks at every position at the end. One without a working exit for its full size is named, with an alert and exit code 1. New exits also count orders placed on Alpaca's website. An exit that an error left unsent goes out when `flatten` is repeated in the same minute.
- **Not verified:** that Alpaca refuses a used order id also after that order was filled (tried on 2026-12-23 only for an open and a cancelled order: both refused). The protection against a double sale relies on it if the first request arrives late. The new behaviour was tested only against simulated brokers, not at Alpaca.


## Paper fills against the simulation (2026-12-23, night): deployed 05:28 ET with PR #48

- **Costs can't be lowered by paper fills any more.** The broker simulates them. Checked on a copy of the order databases with the old code: at 200 marketable fills (81 on 2026-12-22) a month's last evening job, or `wf costs calibrate` at any time, would have written `data/costs/calibrated.yaml`. For the 14 ETFs of `orb_probe` the 81 fills so far give 0.7 to 1.9 bps a side instead of 4 (SPY 1.23), in every backtest, replay and strategy shadow: 170 of 172 strategy configs, those with cost tables by liquidity too. The labels of the models use the flat 4 bps and would not have changed. No such file exists.
- **Now:** the fills are compared monthly, with an alert where they are worse than the model. A cost table counts only with `source: sip_quotes` or `live_fills` and `approved_by`; nothing in the code writes one (SPEC §3.3). A mistake in an approved table stops the program (changed in the next section). An ignored table is reported when the runner starts.
- **The research agent uses no cost table:** it could write one into its own `data/` folder. Its image and its launcher say `WF_AUTHOR=agent`, and `data/costs/` is a protected path. The agent's image and `agent/settings.json` (`wf agent settings`) must be renewed for this.
- **Stops:** the daily summary measured `orb_probe`'s stop exits from the decision price, so the market's way to the stop counted as slippage. They count from the stop price now, as in the cost report.
- **Equity:** the paper account was valued at 16:30 at after-hours prices, its replay at the close. The comparison now uses the official close and shows the broker's figure beside it (SPEC §8.2). Old rows are not rewritten, so the gap can jump once on the first new evening. The loss limit, risk checks and promotion gates still use the broker's figure.

## A broken cost table and the emergency commands (2026-12-23, night): merged with PR #49 (running since: "Deployments")

Commits 069642b, 03d99f9 and 3b87cfe, merged with PR #49 (678defc). They change protected live code; nothing changes while no cost table exists. Rules: SPEC §3.3; what to do: [`runbook.md`](runbook.md), `cost table broken`.

- **Why:** a mistake in an approved cost table stopped every command that loads the settings, `paper halt` and `paper flatten` too.
- **Now** the emergency commands, `paper check`, `health`, the collector, the backups and the data refresh go on without the table. Commands that count with costs still stop.
- **The runner opens no positions.** It starts with the default costs and a critical alert, and refuses every order that adds to a position or turns it around. Exits, stops and the kill switch work. The ban also holds after a change of champion and for an order sent again.
- **Limits:**
  - Entries that Alpaca has already accepted stay working. `paper halt` cancels them, but also every other open order, protective stops included, and no exits are sent until `paper resume --all`.
  - An entry that got no answer isn't sent again. That is a warning and doesn't halt the sleeve, also not after the close.
  - Sleeves that rotate sell without buying and drift into cash.
  - No challenger is judged or promoted; the champion can still be demoted. The retrainer trains nothing.
  - After the file is corrected or moved away, the runner and the retrainer must be restarted.

## The day of 2026-12-23

- **PR #49 merged at 05:53 ET** (678defc), by the coordinating agent with the administrator override; all six checks green, no person reviewed it.
- **PRs #54 to #57 merged on 2026-12-23,** in one step with #57, which contains the others; also with the administrator override, all automatic checks green, no person reviewed them. PR #60 (the second try for the morning's orders) followed at 21:04, and #62 to #65 (the research agent's results, small fixes and the two switches, both off) between 21:15 and 22:29, #66 (orders without an answer) at 23:31, and on 2026-12-24 #67 to #70 between 00:19 and 01:34, #71 (documents and one study script, nothing to deploy) at 02:00 and #72 (a helper for study scripts, not used by any service) at 03:00 and #73 (documents only) at 03:30.
- **PRs #50 to #53 merged between 13:05 and 13:43 ET** in the same way: all automatic checks green each time, no person reviewed them.
- **Permission to commit and merge:** the one for the night ended in the morning. The owner gave it again at about 11:45 ET, ended it at 14:34 ET, and gave it once more at 15:57 ET.
- **Market open:** no alerts at 09:20 and 09:45 ET, all four sleeves ready.
- **Decided at about 11:00 ET** by the coordinating agent, after the owner said "do what you think is best":
  - *Part of Yahoo's stored data is deleted; 108 files in `data/odd_ideas` stay until the `muni_new_year` trade has ended in January 2027.* The closed option studies, the script of the weak-close funds and the daily-close confirmation can't be run again from stored files; their results stay (list: backlog, "Yahoo's data").
  - *Option quotes from DoltHub* may be used for rough checks only, never as the basis of a pass, because their source isn't stated. A quality check that day found consistent prices but thin coverage (backlog, "DoltHub").
  - *The rule that main tests must beat always holding the same positions stays* (SPEC §7.2).
- **Shorting stays off.** One idea was looked at and closed without a run: a long-short reversal only in market panics. There are at most 86 separate holds, so even a gain of about 77 to 152 bps a hold after costs would reach t 2.5 only half the time, and about 3 to 40 can be expected. It is no cover against a falling market either (backlog).
- **Also closed without a run:** small cash mergers, and eight flows with a known date (backlog). For one of the flows, the vesting of stock pay, the volume was checked too: 1.2% above a normal day where companies keep shares for the tax, 6.8% where shares are sold; 20% was needed to reopen it.
- **SPACs** were the only new idea still open that day. The study is written, audited and corrected (`2026-12-23-spac-trust-value`), on hold until 2027-01-01 (decided on 2026-12-24: it runs as an exploration on 2027-01-09; dropped the same night, because its reading check failed; changed four times that day, see "The SPAC study, amended before its run" below). No past quote has been fetched.

## Deployments since the night of 2026-12-23

The one place that says what the services run. Sections below and in the runbook point here.

**No comparison of the model shadows before a deployment any more** (since 2026-12-25): their reading is closed ("The two model shadows are stopped" below). The comparisons made until then are in its [entry](research_journal/2026-12-23-model-shadows-reading.md), "Changes of the running code". What must be kept for the calculation in January 2028: [runbook](runbook.md#the-model-reading-in-january-2028-what-to-keep).

| Version | What is new for the services | State |
|---|---|---|
| a564773 (PR #48) | paper fills never lower costs, heartbeat of the retrainer | ran on 2026-12-23 from 05:28 to 17:45 ET |
| 8c8be8d (PRs #49 to #53) | broken cost table, fixed poll second, missed sessions, positions held over a close, resent alerts | ran from 2026-12-23, 17:45 ET, to 2026-12-24, 17:58 ET |
| 791ee63 (PRs #54 to #77 without #75: it isn't in this version, so a run config could still charge less than the cost rules) | **Orders:** late ones at the newest close, a check for splits, new tries until 09:27, none without an answer after 09:45. **Safety:** a halt that keeps the stops, loss limit all day, blocked account, fractions (off), `paper correct`, resent alerts that were cut off, refused orders found late no longer hold up the stop checks. **Champion:** splits that Alpaca's paper doesn't book no longer demote it, an alert if a demotion can't be recorded. **Data:** added corporate actions, tickers that stopped trading are settled on the old list too. **Switches, all off:** purchases that wait for the morning's sales, a fairer comparison for promotion and demotion, a backtest option that counts purchases like paper | ran from 2026-12-24, 17:58 ET, to 2026-12-25, 08:35 ET |
| c2de7bd (PRs #75 and #78 to #87) | **Research:** a run may not charge less than the cost rules (a stored run that did can't be the champion's reference or pass a test), runs may hold for weeks to months as an exploration, a fraction of a share left by a split is paid in cash (also in the shadows' and evening replays). **Shadow:** `weakest_funds_shadow` pays the normal cost, 4 instead of 2.3 bps a side. **Clock:** a warning before the computer's clock is so far off that a sleeve halts. **Dashboard:** a column for costs below the rules. Orders, risk limits and the switches (all off) are unchanged | ran on 2026-12-25 from 08:35 to 14:02 ET |
| d64d2cb (PRs #94, #95 and #97; #88 to #93 are studies and documents) | **Data:** corporate actions that Alpaca lists late, mostly dividends, are no longer lost; the last 30 days are asked for again. **Model shadows:** both stopped, and nothing is retrained. **Small:** the clock warning comes after the registry's entry of a new champion, a clearer alert for a demotion that isn't in the registry, `wf reproduce` names more of the reason. Orders, risk limits and the switches (all off) are unchanged | ran from 2026-12-25, 14:02 ET, to 2026-12-26, 12:13 ET |
| 5b18c82 (PRs #96, #98, #104, #107 and #118; the other merges in it are studies and documents) | **Orders:** open purchases no longer count twice against Alpaca's buying power (this loosens a check; no limit's value changes). **Data:** dividends that Alpaca lists twice or wrongly are corrected when read; an alert, and no decision, if all stored prices of a kind are missing. **Champion:** an alert at a start if it changed unnoticed. **Saved variables** of another strategy aren't loaded any more. The switches are all off, as before | **running** since 2026-12-26, 12:13 ET |

- **Merged on 2026-12-26, not deployed:** eleven pull requests with code, #114, #119, #122, #128, #130 to #134, #136 and #137 (their sections are at the end of this page). The services still run 5b18c82. Planned for the evening of Tue 2026-12-29: b142bb8, which holds all eleven; what was merged after it up to 2026-12-27 is documents only.
  - **Build nothing on this computer** until new images have passed a rehearsal of their own ([runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once), "Until it was done, nothing could be built").
  - *Two places use the merged code without a deployment:* `uv run wf ...` in the project folder once this `main` is pulled there, and the research agent, whose clone is set to `main` before each session (the next one: Sun 2026-12-27, 20:00 ET). Its new runs on the top 100 therefore read other corporate actions than the stored ones: compare them only with runs repeated by the same code. `wf reproduce` in the containers of 5b18c82 reads the old rows and can't reproduce them.
  - *The agent's deny rules* don't name the two paths protected since then (`configs/holdout_second_looks.yaml`, `configs/features/checks/`) until `uv run wf agent settings` has run in the project folder, after the pull (before it, the command writes the old list again). The check on GitHub refuses such a change anyway.
  - **No person has reviewed them;** agents did, and the automatic checks passed.
- **The deployment of 791ee63, 2026-12-24:**
  - *Order:* retrainer, table of tickers that stopped trading, the agent's copy of the data, then runner, collector and dashboard (17:58 ET), the agent last (18:00 ET).
  - *Table of tickers that stopped trading:* 1,521 lives before, 1,525 after, 51 with an entry of their own (8 before), both as expected.
  - *The agent's copy:* rebuilt by 17:57 ET, data up to 2026-06-24, after the new table and before the new runner.
  - *After it:* runner, collector and retrainer healthy, dashboard and agent running, four sleeves ready, open orders (18 and 25) and positions the same as before, no alert except `paper runner started`.
  - *Model shadows, old version and data against new:* equal, both models, compared from 18:00 to 18:09 ET ([entry](research_journal/2026-12-23-model-shadows-reading.md), "Changes of the running code").
  - *Problems:* none.
  - *No trading session ran with it:* it was replaced on the holiday after it, so only evening and night jobs did.
- **The deployment of c2de7bd, 2026-12-25** (a holiday, markets closed):
  - *Order:* retrainer, then runner, collector and dashboard, then the agent, its settings renewed first (runner 08:35 ET, agent 08:38 ET). No stored data had to be rebuilt.
  - *Model shadows, 791ee63 against the new version,* before the deployment: equal, both models ([entry](research_journal/2026-12-23-model-shadows-reading.md), "Changes of the running code").
  - *Replays of the shadows and the paper sleeves, old and new engine,* before the deployment: the same fills, equity and orders in all eight replays (four sleeves, four strategy shadows; sessions up to 2026-12-24, 171 fills, none of them after a split with a fraction). `weakest_funds_shadow` has no fill yet, so its new cost doesn't show.
  - *Clock before the start:* 1.0 s fast, measured against a time server.
  - *After it:* services healthy where they have a health check (dashboard and agent have none, both run), all four sleeves ready, 43 open orders (18 and 25) and 8 positions as before, one alert: "paper runner started".
  - *Problems:* none.
  - *No trading session ran with it,* and no evening job: it was replaced the same afternoon.
- **The deployment of d64d2cb, 2026-12-25** (the same holiday):
  - *Order:* old file of corporate actions copied, retrainer (14:01 ET), runner, collector and dashboard (14:02), the missing corporate actions added (14:03), the agent last (14:06).
  - *Replays, c2de7bd against the new version,* before the deployment: identical in all eight (four sleeves, four strategy shadows).
  - *The repair:* `recheck-actions --start 2026-07-01` found 609 missing rows (595 dividends, 12 other, 1 split, 1 spin-off), 242 changed and 1 gone, as on the copies; after adding them, 0 missing. The file went from 117,132 to 117,741 rows. No old row changed, nothing changed up to 2026-06-25, no id is there twice for the same symbol.
  - *After it:* four sleeves running, 43 open orders (18 and 25), 8 positions and the accounts as before.
  - *Way back:* images `rollback-c2de7bd` and `agent-rollback-c2de7bd`. They start the model shadows again, so read the [runbook](runbook.md#deploy-the-late-corporate-actions-once), step 7, first.
  - *No trading session ran with it:* it was replaced on Saturday 2026-12-26.
- **The deployment of 5b18c82, 2026-12-26** (a Saturday, markets closed), by the [runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once):
  - *Order:* the four services stopped from 12:13:26 to 12:13:29 ET, `data/live` copied to a folder outside the project (an extra step, not in the runbook), then retrainer, collector, dashboard and runner started (12:13:31 to 12:13:34). The agent ran on until 12:13:50 and started last, with the new version (12:13:51); its proxy, unchanged, went on. The images are those of the dry run, `77bd6bbaf12a` and for the agent `09759f5d8be8`; nothing was built.
  - *Before the start:* `forget-lost` said `nothing to forget`, and the clock was within 2 seconds of Alpaca's.
  - *After it:* runner, collector and retrainer healthy, dashboard and agent running, no restarts, no errors in the logs. Four sleeves ready, 43 open orders (18 and 25) and 8 positions as before; `paper status` differs only in the heartbeat. One alert: `paper runner started`. `champion_seen.json` was written, with the champion's version ec08b5c455c0.
  - *Problems:* none.
  - *Way back:* images `rollback-d64d2cb` and `agent-rollback-d64d2cb`, by step 8 of the runbook section. Before Mon 2026-12-28, 09:20 ET, it has a price: probably only 13 of the 25 municipal purchases would go out.
  - *First session with it:* Mon 2026-12-28 ([what happened](#the-first-session-with-5b18c82-2026-12-28)). At 09:20 it sent the orders that 8c8be8d decided on 2026-12-24, among them 25 purchases of municipal funds. That evening it decides for the first time.
  - *Not shown yet:* the evening jobs. **No person has reviewed these changes;** agents did, and the automatic checks passed.
- **A planned restart of the computer, 2026-12-26** (the owner's; a Saturday, markets closed), with 5b18c82 before and after it:
  - *Off:* the services were stopped at 13:12 ET. Windows was switched off at 14:01, on again at 15:38, and restarted once more at 16:04.
  - *Before the start:* the clock was 0.1 s off, and all 224 files on the list of checksums were unchanged.
  - *On:* the same containers with the same images started at 16:08; nothing was built.
  - *After it:* runner, collector and retrainer healthy, dashboard and agent running, four sleeves ready. 43 open orders (18 and 25) and 8 positions as before. No row is missing in the order books, the manifest or the two registries; each order book has two rows more, from the check at the start.
  - *Missed:* no daily or weekly job was due between 13:12 and 16:08. Only the retrainer's hourly merge of the research agent's results was left out; it ran at the start and found nothing new.
- **Before the deployment of 8c8be8d** a rehearsal with a simulated broker and made-up later prices passed: the normal course up to 2027-01-12, a computer asleep over Thursday's close, a short sleep and a restart. With a network outage it showed the two faults below. Alpaca itself was not part of it.
- **After it:** all services healthy, four sleeves ready, positions unchanged, no alert except `paper runner started`.
- **Break in `orb_probe`'s series:** Thu 2026-12-24, a short day, is the first session with it. From then on the polls come at second 8 of each minute ("A fixed second for the intraday polls").
- **Two faults found in the rehearsal,** neither a reason to wait. The fix is PR #60, running from version 791ee63 on ("A second try for the morning's orders"):
  - orders due at 09:20 aren't sent if Alpaca can't be reached then;
  - an alert can be lost if a restart cuts off its second sending.
- **Rehearsal for the deployment of 791ee63 (2026-12-23, evening): passed, with open points.** Changes merged after it, PRs #63 to #70, were not part of it. PRs #54 to #57 and the second try together, on copies of the order books, with a fake clock, a simulated broker and made-up later prices. It shows the steps, not the results.
  - *Start and course:* first start on Thu 12-24 at 17:50, run to Wed 2027-01-13 (evening jobs after 12-28 left out), and first start on Mon 12-28 at 09:15 with the file of the added corporate actions missing (one warning, all 35 orders sent at 09:20). The funds were all bought by 12-30 and all sold by 01-12.
  - *Faults:* a halt that keeps the stops, the loss limit during the session, STOP files, splits on the day of the orders and of the exits, `paper correct` for a split and a sale by hand, network outages, a sleeping computer, a restart.
  - *Going back to 8c8be8d* worked without a correction in the book. **Once a `paper correct` has been entered, don't go back:** the old version ignores corrections and halted that sleeve at its start (position mismatch). The new version read a second copy of the same book without a halt. The new version after the old one, on one book, was not rehearsed; the halt would stay until `paper resume`.
  - *Found, not fixed:* `muni_new_year` doesn't convert its planned share counts after a split. After a made-up 1:5 reverse split of DSM it ordered 6 shares for about $156 instead of 1; the order limit of $60 refused it. After a forward split it would buy too few. Only funds not bought yet are affected.
  - *Explained afterwards:* in the long run three purchases of the champion were refused for lack of buying power (short by about 550 to 800 dollars of 80,000 to 90,000; the earlier rehearsal had four). The simulated broker lends nothing, and purchases count at their limit, 3% above the close. Alpaca's paper account lends: on 2026-12-17 it took orders for $102,247 with $100,000 in cash.
  - *Not read in full:* the outage until 09:40 left 20 tracebacks, counted by the script. Not all were read; those printed are "no network".
  - *Not part of it:* Alpaca itself (every fill and answer came from the simulated broker), a connection that hangs, the containers, the earnings download, and in the long run the end-of-day jobs after 12-28.
- **First evening session of the research agent on 8c8be8d:** 2026-12-23, 20:00 to about 20:58 ET, 58.7 minutes, $6.70 (notional), 26 trials, three pull requests: #58 (explained losers), #61 (entry at 09:45) and #59 (dropped ideas). The titles of #58 and #61 first stated the hypothesis as if it were the result, because its instructions asked for that; the instructions were changed on 2026-12-23.
- **First nightly refresh of the retrainer on 8c8be8d:** 2026-12-23, 21:30 ET, done in 839 seconds without errors: news, earnings filings, asset flags, bill rates, and spreads of 30 symbols for each of the last three sessions. The minute heartbeat is skipped while a job runs (one warning in the log); the job beats itself after each step instead.
- **New backtests are allowed again on this computer since 2026-12-24, 18:00 ET.** Until then there were to be none, because an older retrainer would copy the added corporate actions of such a run into the agent's registry, reserved companies among them ("Corporate actions that Alpaca doesn't list"). Only with code from 791ee63 on; older worktrees still settle dead tickers the old way.

### The first session with 5b18c82 (2026-12-28)

Paper only. Times are New York time.

- **09:20, the orders decided on 2026-12-24:** of 43, 35 went out and Alpaca took them: 25 purchases of `muni_new_year`, 8 sales and 2 purchases of the champion. The gross limit refused the champion's other 8 purchases, as expected.
- **Buying power:** Alpaca's figure fell after every open purchase whose effect can be seen: 24 of 24 for `muni_new_year` (by $917, $916 at the limits) and 2 of 2 for the champion ($20,352 and $20,350). This settles the open point in ["Buying power counted open purchases twice"](#buying-power-counted-open-purchases-twice-2026-12-26-merged-with-pr-118-running-since-deployments), for paper accounts.
- **False halt of the champion, 09:35:18.** The last share of a sale filled while the runner was comparing its book with Alpaca. The book still had that share and the open order, Alpaca neither; the fill was booked at 09:35:23. It is the first fault of ["Three faults around orders"](#three-faults-around-orders-2026-12-26-merged-with-pr-122-not-deployed), known since 2026-12-26 and seen on paper for the first time.
  - *What it cost:* the halt cancelled what was left of the two purchases. 27 of 48 and 15 of 33 shares had been bought; the missing 39 are worth about $9,500 at the prices paid. Whether they would have filled by 09:45 isn't known.
  - *09:45:00, a second mismatch,* also timing: Alpaca still listed as open a sale that had just been cancelled for not filling.
  - *10:00:38:* the book and Alpaca agreed share by share. The sleeve was resumed at 10:02 and ready at 10:03.
  - *Sales:* 7 of 8 filled. The eighth, with its limit 3% below the last close, didn't; that stock is still held.
  - *The repair* is in b142bb8, which isn't installed yet: it looks a second time before it halts. A fill in both looks can still halt a sleeve falsely. Whether it also covers the case of 09:45 wasn't tried.
- **`muni_new_year`:** 22 funds bought in full, 3 in part, about $882 in all. 11 shares are missing; the rule orders them again at the next closes, for the last time for the open of Wed 12-30. The prices paid were about 66 bps above the last close, that of 12-24. That includes the price move since then, so it is not a measured cost.
- **`model_sleeve` made its first trade:** 217 shares of one stock, bought at 10:31 at $13.78, sold at 10:46 at $13.60, about -$39 (-1.3%).
- **What b142bb8 does about the false halt** (tried the same day with a simulated broker only; no person has reviewed it). Its second look starts at once.
  - *Cured:* the case of 09:35, one order filling during the comparison, and the case of 09:45, if Alpaca's list is right again at the second look.
  - *Not cured:* another order filling during the second look as well, and a list that still shows the cancelled order then. At 57 ms a request, a list 0.3 s behind the cancel passes and one 0.4 s behind halts. How far it lagged that morning isn't known, only that it was more than about 0.17 s.
  - *Planned:* a repair for both, with the version of 2027-01-12. It isn't merged.

## Faster checks on GitHub (2026-12-23): merged with PR #51

- **What:** tests run on four workers, and the Docker job is split in two. "Docker build" stays a required check and is green only if both parts succeeded.
- **Time:** the last four finished runs before took 16 to 22 minutes. The first seven green runs since took about 6 to 8.5, from start to last update (2026-12-23, 13:19 to 14:47 ET). Two runs failed: the very first on four workers on one test (next point), and PR #54's first one on the fingerprint of the settings, since corrected.
- **Found by the first run:** one test failed in two of the three test jobs. It counted every pause of the process, also those Python makes while it waits for `git` on a busy computer. The test was at fault, not the code; it and one like it now count only their own module's pauses.
- **Late errors:** a parallel worker loses errors that show up only after its last test. `tests/conftest.py` makes them fail the run. Known gap: a worker that crashes while it shuts down, after its last test, stays green (more cases in that file).

## A fixed second for the intraday polls (2026-12-23): merged with PR #50 (running since: "Deployments")

- **Why:** the minute polls counted from the start of the runner. So the second at which orders go out changed with every restart, while the simulation always fills at the open of the next minute.
- **Measured** on copies of `orb_probe`'s order database (bar's end to decision; most orders follow within about a second, the closing exits one after another within up to 5 s, and on 2026-12-17 a minute late):

  | Session | Usual delay | Values that differed from the later download |
  |---|---|---|
  | 2026-12-16 | 36 to 46 s | not checked |
  | 2026-12-17 | 8 to 17 s (some up to 129 s) | 21 of 52,790 |
  | 2026-12-18 | 36 s | 0 of 51,720 |
  | 2026-12-21 | 12 s | 39 of 48,870 |
  | 2026-12-22 | 17 s | 19 of 48,700 |
  | 2026-12-23, to 11:49 ET | 35 s | open |

  Not 95 s, as first thought: a decision carries the time its bar *starts*, a minute before it ends. No poll missed the newest bar, but on 12-16 and 12-17 seven polls came late and caught up on two or three bars at once.
- **When a bar is there:** 30 calls over five minutes for SPY, QQQ, XLE and IWM. The bar was missing in every call up to second 1.3, there in every call from second 1.5 on, and didn't change after that (looked at up to second 30). The computer's clock ran about 1.3 s ahead, so this is within a second after the minute. A minute without a trade on IEX has no bar at all (XLE once).
- **Now** the polls come at second 8 of every minute (`paper.poll_second`, allowed 6 to 30; it replaces `poll_seconds`). A bar counts as complete 5 s after its end, and a sleeve starts only if the clock is at most 5 s off: 8 leaves 3 s even then. A sleeve that is already running isn't stopped by the clock (found 2026-12-24).
- **No second try** if the newest bar is missing: that never happened, the next poll makes up for it (entries on bars that ended up to 180 s ago), and a pause would hold up every other job.
- **Unchanged:** the jobs at 09:20 and 09:45 take under a second and are done before second 8. The model's step of 10 to 23 s every 15 minutes ends before the next poll (both measured on 2026-12-23 only). The closing of positions starts at second 8 of the sixth minute before the close, on half days too. Heartbeat, stall alert and collector are as before.
- **For the comparison of paper with simulation:** orders should go out about 9 s into the minute, the closing exits up to about 13 s. Before, it was usually 9 to 48 s, and up to 79 s on 2026-12-17, when polls were held up. What is left still counts against paper or for it. Polling early may mean that a few more values change afterwards: 19 to 39 of about 50,000 a day in the three sessions with short delays, none in the one at 36 s. Four sessions can't show that the delay is the reason.
- **`orb_probe`'s series:** the deployment is a break; its day is noted under "Deployments". The sessions before weren't alike either, so compare by delay, not just before and after.

## Missed sessions and positions held over a close (2026-12-23): merged with PR #52, resent alerts with PR #53 (running since: "Deployments")

- **Why:** a rehearsal of 12-24 and 12-28 showed that a runner switched on again on Monday didn't mention Thursday's missed decision.
- **One alert per missed session** (`check_missed_sessions` in `live/scheduler.py`): judged once by the order databases, from 20:00 New York time or when the computer is back, and noted in `data/live/sessions_checked.json`. It names the sleeves, the evening that makes the decision up, and what an intraday sleeve still holds. It replaces the alerts `paper job decide missed` and `paper job eod missed`, which could only come after 20:00, when nothing can be done any more that evening. The first start after the deployment looks at the last session only.
- **Positions left open over a close** (`_close_held_over` in `live/runner.py`): before, the sleeve stepped through the old day's bars at the next open and priced its exits by them. In a test with a price 5% lower the next morning, the exit never filled and the position stayed until ten minutes before that day's close, without a stop and without an alert. Now the sleeve sells at the first poll after the open, at today's price and anew every minute, sends one warning and buys nothing until it is flat. A halt or a `STOP` file still keeps the positions.
- **What is left:** a stock that can't be sold (its trading is halted, say) keeps its sleeve from buying for as long as that lasts. A large gap can trip the daily loss limit at the first poll: the sleeve then halts after one exit that is not priced anew, and `paper flatten <sleeve>` is needed. A sale made on Alpaca's website goes into the order book with `paper correct` (section "Correcting a sleeve's order book"). All in the runbook.
- **Critical alerts that didn't arrive** (`Alerter.keep_unsent` in `monitoring/alerts.py`): after a sleep the first alert may go out before the network is back, and it was tried only once. The runner now stores such an alert in `logs/unsent_runner.json` (no webhook address) and tries again every minute in its own thread, for up to 24 hours. At most 20 wait at a time (one per alert and channel); beyond that the oldest is dropped. Only what surely didn't arrive is sent again: no connection, or an answer 429 or 503. **An alert can still be lost:** after an unclear failure (no answer, any other error), after 24 hours, as one too many, or if the runner stops during a later try (the next start then notes it in the log as "possibly not delivered"; changed since, see "A second try for the morning's orders" below). It is then only in `logs/alerts.log`; we chose that over sending one twice. An alert can come twice only if `logs/unsent_runner.json` can't be written (then after a restart), or if the same alert is raised again during a later try. Warnings and daily summaries are not sent again. Only the runner does this, not the collector, the retrainer, the agent's launcher or commands by hand.
- **A fill noticed only after a sleep** counts, in an intraday sleeve, for the session of its order. Before, a purchase whose fill time from the broker was missing or unusable got the date of the wake-up and wouldn't have been sold as left over.
- **Tested** with new unit tests for the first two changes and all of `tests/live`. The full test suite was green on GitHub before each merge; the rehearsal was repeated with this code before its deployment and passed. No real case is known, but the order history wasn't searched for one: both faults were found in a rehearsal and in tests. For the two later changes (alerts, fills noticed after a sleep) only the test files of the alerts and the command line (58 tests), the sleeves (125) and the schedule (60) were run on the final code.

## Late orders get the newest close (2026-12-23): merged with PR #54 (running since: "Deployments")

- **Why:** an order left unsent by a missed morning kept the limit of its own evening. Once the price had moved about 2% in its favour (1% for the municipal funds), the price collar refused it. In the rehearsal two of the champion's orders were lost that way. Unsent orders also had no age limit.
- **Now** (`live/runner.py`, `live/oms.py`): the next evening's decision gives such an order a limit from that evening's close, by the same rule as for a new one. Its size, id and decision stay. The new price is stored, so it survives a restart.
- **Only if the price can be trusted:** the stock has a bar that evening, and the new close is 0.75 to 1.33 times the old one (`paper.late_price_low`, `late_price_high`). Beyond that it may be a split, and the order's number of shares would be wrong. Then a purchase is dropped, and an exit keeps its old limit; one critical alert (`late exit not repriced`) names it. After a split the price collar refuses that old limit the next morning, now also after a restart: the evening's closes are stored for it. Tested with 2:1, 1:2 and 1:10 while the broker still shows the old number of shares: the late order itself sells nothing. A new exit is another matter, see "What stays open".
- **Purchases** go out at most one session late, and late only if the last evening's decision ran. Otherwise they are dropped, with a warning. The champion holds three sessions; a later purchase would pay both spreads for one session.
- **Exits** are never dropped for being late. The municipal sleeve still never buys late.
- **Not changed:** every risk limit, the number of shares (the backtest doesn't resize an order either), and limits a strategy chose itself.
- **For the reports:** a late order's slippage now counts from the newer close. The cost of the lost session is in the `repriced` event of the order database, not in the slippage. The comparison with the simulation matches fills by date, symbol and side, so a late fill still shows as unmatched on both sides, as before.
- **Decided against:** a wider collar (a risk limit); pricing in the morning (the newest close would have to be fetched again, minutes before the open); new orders instead of repriced ones (they would carry tonight's session and count as tonight's decision in the checks that go by it: entries compared with the simulation, orders left over); dropping every late purchase (the strategy believes it holds them, and the money would stay idle until the next rebalance).
- **Tested** with new unit tests. All of `tests/live` and the config tests: 468 passed, run in two parts. The full test suite is green on GitHub (PR #54); the rehearsal was not run with this code.
- **What stays open** (the first three points are closed by the next section, as far as Alpaca lists the split in time and answers):
  - A split whose first day is the morning of sending: no close shows it yet. If the broker still counts the old shares, an exit can sell too many after a reverse split. That holds for orders in time too, and it was so before. The same if the evening after the missed morning is missed as well, or if the stock has no bar that evening: the exit then goes out at its old limit.
  - Small splits inside the band, 5:4 for example (0.8): the order is repriced with its old number of shares. An exit then leaves a rest; after a small reverse split (4:5) it can sell too many, if the broker still counts the old shares.
  - An exit decided on the evening of a split's first day, or later (also the holding-limit exit after a refused late exit), takes its number of shares from the broker. If the broker still shows the old number, the exit is wrong by the split's ratio: too many shares after a reverse split, a rest left after a normal one. Its limit comes from the new close, so the price collar doesn't stop it, and no alert comes. This affects every new exit, not only late ones, and it was so before.
  - An exit that was held back needs a person: the collar cancels it in the morning, and the position stays until the holding limit's exit or `paper flatten`.

## A check for splits before the orders go out (2026-12-23): merged with PR #54 (running since: "Deployments")

- **Why:** a split changes the number of shares, but an unsent order keeps the old one. The price collar notices only what a close already shows. An exit decided after the split has a good limit and a wrong number as long as the broker shows the old one.
- **Now** (`_without_splits` in `live/runner.py`, `share_changes` in `live/inputs.py`): at 09:20 each daily sleeve asks Alpaca about all stocks with an unsent order, on time or late, exits included, up to and including today:

  | Alpaca lists | Purchase | Exit |
  |---|---|---|
  | split into more shares, stock dividend | cancelled, critical alert | goes out, with a warning: a rest may be left, or it may not fill |
  | reverse split, new symbol | cancelled, critical alert | cancelled, critical alert, but not for ever (below) |
  | ratio of 1, name or CUSIP change with the same symbol | goes out | goes out |
  | no answer | goes out, one critical alert for all | goes out, the same alert |

- **The end of a stopped exit:** from the third session after the ex-date (`paper.split_stop_sessions`) it goes out with a critical alert. By then our number, the broker's and the symbol still agree, so the change did not touch the position; otherwise the books would differ and the sleeve would be halted. One exception: if the price shows the reverse split, the broker is late, and a 1:10 would sell ten times the position. Then it stays stopped, with an alert each morning, until the broker enters the split. The same without a close since the reverse split, because then the price can't tell.
- **If something fails in the check itself:** an exit that can't be judged is stopped like after a reverse split, and the other orders go out. An order that can't be cancelled is not sent that day; it stays unsent in our order book and is checked again the next morning. The alert `order not sent` names both, and says if one could not be judged.
- **Why purchases go out without an answer:** a purchase decided before a 2:1 buys half the money's worth; before a 1:10 its limit is far below the price, and it doesn't fill. Holding it back costs a session, and the municipal funds the whole year. The worst case is a top-up of a stock already held, decided on the split's first evening while the broker shows the old number: up to twice the wanted position.
- **From which day on:** after the close the order was decided on, or, for a stock already held, after the day its position was opened. Not "after the last session in which our books agreed with the broker": until the broker enters a split, both show the old number and agree, so that would miss the exit decided on the split's first evening. Once the broker has entered it, the books differ and the sleeve halts anyway.
- **Asked directly,** not through the stored actions: those were asked for once per day covered (since the change of 2026-12-25 again, but at most every 4 hours), so a split entered after the evening's fetch would stay hidden.
- **Time:** at most 10 s per sleeve (`paper.split_check_seconds`) with about four tries, and never past 09:27, the job's latest start; a sleeve leaves those after it their share. The check counts against our limit of 190 calls a minute but doesn't wait for it (Alpaca allows 200). The alerts go out after the orders, since without a network one can take half a minute; critical ones are sent again if they didn't arrive.
- **For the research agent:** the stored `detail` of a name change now names both symbols. `agent/snapshot.py` cuts it back to `name_changes`, so a row doesn't show the ticker of a company set aside for the main tests.
- **Not changed:** no limit and no collar.
- **Closes from the section above:** the split on the morning of sending, small splits, the missing close, and the new exit with an old number, as far as Alpaca lists the split in time and answers. An exit after a split into more shares can still leave a rest.
- **Tested** with new unit tests and a fake Alpaca. Together with the late orders and the resent alerts, all of `tests/live` and `tests/monitoring` and the tests of the config, `tests/data`, `tests/agent`, the file layout and the docs: 1,306 passed, run in three parts on the final code. After a last change to the alert's text only `test_runner.py`, the config, layout and docs tests were run again (239 passed). The full test suite is green on GitHub (PR #54); the rehearsal was not run with this code.
- **What stays open:**
  - Whether Alpaca lists every split by 09:20 on its first day is not known: no real call was made.
  - Exits of `paper flatten`, the daily loss limit and shares an intraday sleeve held over a night don't pass this check. They have one of their own since the next section, for a split's first day only.
  - Mergers, spin-offs and unit splits (units or shares exchanged for another security) don't stop an order.
  - A reverse split of a small ratio (4:5) counts as shown by the price from a rise of 12% on. After an ordinary rise of that size a sale stays stopped until a person looks.
  - A purchase whose fill has no usable time from the broker, noticed only after a sleep, dates the position too late; a split in between would be missed.
  - A position with a split stays until a person settles it (`paper correct`, two sections below).

## A halt keeps the stops, and the loss limit runs all day (2026-12-23): merged with PR #55 (running since: "Deployments")

From the review [`live_readiness.md`](live_readiness.md), gaps 2 and 3. Code: `live/runner.py`, small parts in `live/scheduler.py`, `live/oms.py`, `live/cli.py` and `live/brokers/`.

- **Before:** any halt cancelled protective stops, and a halted intraday sleeve neither checked its loss nor went flat before the close. Daily sleeves checked their loss only at 09:20 and 09:45. A fall later in the day never counted, because the next morning compares with the new, lower close.
- **One rule for cancelling:** stopped or halted, a sleeve cancels every order except those that only close a position. The broker's shares decide, not our book. Together the kept orders never exceed them: website orders count first, then our newest; one that is too large is cancelled with a critical alert (`exit cancelled`) and takes nothing from a smaller stop. Every check repeats this. One failed cancel doesn't keep the others from going out.
- **Two kinds of stop:** a STOP file (`paper halt`) means that nothing new is sent, also at the loss limit or before the close, and also if the file appears while orders are going out. Only `flatten` by hand sends. A sleeve that halted itself still sells to protect: at the loss limit; if it is intraday, also before the close, and from the open on what it held over a night.
- **Noticed every minute** from 09:20 to the close, now also by daily sleeves (before: at 09:20 and 16:20 only).
- **In doubt, no order:** a stock whose shares differ between our book and the broker gets no automatic exit, and an unanswered one isn't sent again. Its stop stays, and a critical alert names it. `paper flatten` by hand still sells what the broker shows.
- **No double sale:** the stop's cancel must be confirmed before the exit is sent, as before.
- **Without protection:** if stops and exits don't cover all shares of a stopped or halted intraday sleeve, one critical alert a day for each stock says so (`not fully protected`).
- **Dropped:** a `paper halt` more than 30 seconds after `flatten` used to cancel its exits. Now they stay, and the comparison of file and container clocks is gone. To cancel them: Alpaca's website.
- **Loss limit:** the same value and basis (the broker's equity against its last close), checked at every reconciliation in the session, so every 15 minutes for daily sleeves.
  - *Second look* before it trips: daily sleeves at the next minute, intraday ones and the check at 09:20 after 5 seconds. If a daily sleeve's second look comes more than three minutes after the first, because the runner is slow, it reads once more after 5 seconds and then trips. One wrong reading no longer sells everything; a real loss is acted on up to a minute later.
  - *Splits:* before it trips, the sleeve asks Alpaca about splits, as described below. A listed one counts at the new number of shares, if the price shows it and the broker still has the old number. Not listed or no answer: the limit trips.
  - *Finished only when every position has its exit:* the trip is stored before the first cancel. If the broker fails in between or a cancel is slow, the sleeve goes on every minute, whatever the equity is by then. An exit that works stays in place for five minutes, unless the price moves beyond its limit. After that each exit stands once for the day. An unfinished one goes on at the next open, with one alert (`loss exit goes on`). `paper resume` ends it, and so does a STOP file: when the file is gone, the limit is judged by the equity of that time.
- **Why not a new price every minute:** the old exit was still at a price that fills, and each new one loses its place in the queue. A test with 25 funds and one stock in doubt counts 333 calls in such a minute, and our limit is 190: the runner would have waited, and the other sleeves with it. Now it is 83 while the prices hold. If many prices move beyond their limits at once, it can still be more than 190, as in the minute of the trip itself.
- **Splits, the same question as at 09:20** (`share_changes`): asked before the loss limit trips, before an intraday sleeve sells what it held over a night, and by `paper flatten`. Only about stocks held over the night, and only for splits whose first day is today.

  | Listed today, and the broker still shows the old number | Automatic exits | `paper flatten` by hand |
  |---|---|---|
  | split into more shares | none for that stock; its stop stays | goes out with the old number, a rest may be left |
  | reverse split | none for that stock | none for that stock; it is named, and the exit code is 1 |
  | no answer | go out, one warning a day | goes out, and the command says that splits could not be checked |

  After a reverse split our working orders for more shares than are left are cancelled, stops too, and the alert names them: the position may then have no stop. A stock sold and bought again on the split's day has the new number and is treated as any other.

  A question waits at most 10 s (`paper.split_check_seconds`) and is repeated after five minutes at the earliest. An intraday sleeve that keeps such a stock from the night before doesn't step its strategy that day.
- **What a trip does to a daily sleeve in mid-session:** it sells everything at once (the champion's limit is 3% below the price), cancels its unsent orders and stays halted until a person resumes it. If every position had its exit, what doesn't fill by the close stays. If one had none, because of a failure or a stock in doubt, the sleeve goes on from the next open, until all have one, a person resumes it or a STOP file is there.
- **The backtest doesn't model this limit,** so a trip makes paper differ from its simulation, and nobody has measured whether it helps or hurts. More checks mean more trips, also on a day that recovers.
- **Tested** with new unit tests, not all of them written before the code. For the fixes after the first review, 14 of 18 tests failed before the code was changed and 4 passed already; of two written later, one failed first and one came with its code. For the corrections after the last review 13 tests failed first. Run on the final code, together with the next section (fractional shares) and without measuring coverage: `tests/live` (568 passed, two parts), `tests/monitoring` (147), and the tests of the config, the file layout and the docs (73). Before those last corrections also `tests/data`, `tests/agent` and `tests/research/test_cli.py`, all passed. The full test suite is green on GitHub (PR #55). Not run: the integration tests and the rehearsal.
- **What stays open:**
  - How Alpaca shows a split on its first morning (price, shares and the last close it reports) is not known; the loss limit relies on it. A reverse split looks like a gain and can hide a loss elsewhere. A deposit or withdrawal may look like a loss (not verified).
  - Without an answer about splits an exit goes out with the broker's number of shares: after a reverse split that can be too many. A warning says so, but only after the exits.
  - Only a split's first day is checked. If the broker still shows the old number the day after, these exits sell it. New symbols, mergers and spin-offs aren't checked.
  - While a stock in doubt is held, a loss exit never counts as finished: the sleeve's other exits get a new price every five minutes until they fill.
  - After the last check of the day, 15:45 to 15:59, a daily sleeve doesn't see a fall.
  - A limit on the loss since the account's high isn't built: its number is the owner's decision.

## Fractional shares and a blocked account (2026-12-23): merged with PR #55 (running since: "Deployments")

Four small gaps from the review for real money. `fractional_shares` stays off, and no limit or size changes. Still, a sleeve with whole shares can come to hold a fraction, after a stock dividend for example, so these rules go by the number of shares and not by the setting.

- **Share numbers** go to Alpaca with up to 9 decimals, rounded down and never as `1e-05` (`live/fractions.py`). A number within a float error of a whole one (nearer than half a billionth, so no real holding) is sent as the whole one. Before, six digits were kept and sometimes rounded up: 12.3456789 held became a sale of 12.3457. Whole shares are written as before, tested up to 999,999; from a million on the old text was wrong (`1.23457e+06`).
- **Under $1:** a fraction worth less, at the last price we know, is not sent; the event log says so (`not_sent`). A leftover is a fraction worth under $1 both now and at the last close (at the entry price if that is missing): one false price must not hide a position. If it is under $1 only now, it is still a position: no order goes out, and the alert `not everything could be closed` names it once a day. An intraday sleeve that held it over the night buys nothing that day; from the next day on it counts as a leftover if its last close is under $1 too. A leftover is reported once. The strategy doesn't see it, it doesn't stop an intraday sleeve in the morning, doesn't count for the holding limit or as "not flat", and a later purchase starts a new holding period. The reconciliation still compares it. If it is worth $1 or more again, it is a position again, and the usual exits apply.
- **Order types:** a sleeve with fractional shares and `limit_on_open` is refused when the runner starts. Good-till-cancelled can't be set in a config, only by a strategy: such an order for a fraction is not sent, with a warning. Alpaca's closing-auction orders (cls) don't exist in our code.
- **Alpaca's own words:** a refusal with HTTP 403 now shows them ("potential wash trade", for example) instead of "check the paper keys". The keys and the number of a paper account (PA...) are removed from every such text first.
- **Blocked account:** entries stop and one critical alert comes, after the orders. Exits are still tried. The flags are read with the loss check and before each order.
- **Alpaca's pages, read 2026-12-23** ([fractions](https://docs.alpaca.markets/docs/fractional-trading), [orders](https://docs.alpaca.markets/docs/orders-at-alpaca), [account](https://docs.alpaca.markets/docs/account-plans)): 9 decimals, more are cut off, and orders for the day only. **On order types they contradict each other:** the guide lists market, limit, stop and stop-limit orders, but also says "only ... with market orders"; the [API reference](https://docs.alpaca.markets/reference/postorder) allows fractions "for only market and day order types". Our sleeves send limit orders, so one must be tried on paper before relying on it. The minimum is "orders starting at $1"; sales are not mentioned separately, so whether a leftover under $1 can be sold is not known.
- **For today's paper sleeves** the blocked account and the text of a 403 are new, and the rules for a fraction if one ever holds one. A test checks that none of them trades fractions. The refusal of `limit_on_open` at the start applies only to a sleeve that does.
- **Tested** with new unit tests, written after the code (the corrections of the last review before it), and a fake Alpaca, together with the section above: its numbers hold for both. The full test suite is green on GitHub (PR #55); the rehearsal was not run, and no call was made to an Alpaca account.
- **What stays open:** a stock that Alpaca doesn't trade in fractions (`fractionable`) isn't checked before the order; Alpaca would refuse it. A user's own stop (`trade_suspended_by_user`) isn't read. If the price now is false and the last close is false too, or missing with a wrong or very low entry price, a real position can be taken for a leftover: then it isn't sold, and only the one report of the leftover names it. Room in the buying power (gap 11), and dividends and transfers in the books (rest of gap 14).

## Correcting a sleeve's order book (2026-12-23): merged with PR #56 (running since: "Deployments")

- **Why:** a split, a new symbol or a sale on Alpaca's website makes our book differ from the account. The sleeve halts, rightly, but nothing could enter the change, so it stood still for good.
- **Now:** `wf paper correct split|symbol|trade|undo|list` (`live/correct.py`; steps in the runbook, "Correct the order book"). It shows the change and writes only with `--write`.
- **When it refuses:** the sleeve isn't halted, there is an open order (in our book or at Alpaca), our number of shares would not equal Alpaca's, Alpaca doesn't list the split with this ratio and day or doesn't answer, the date is in the future, or there is no reason. For a new symbol Alpaca's list isn't asked: the shares must be gone under the old symbol and there under the new one.
- **How it is stored:** one row each in the new table `corrections`, with time and reason, and an event in the log. No fill is changed or deleted. `OrderManager.fills` applies the rows on reading: fills before the ex-date count in new shares at a price that keeps the dollars the same; a trade by hand and the cash for a fraction are fills of their own, marked `by_hand`. All checks run again inside the write transaction, against the account as read just before, so an order that the runner writes in between makes it fail.
- **What uses the corrected count:** positions, reconciliation (shares and cash), the holding period (a split or new symbol doesn't restart it), and the dashboard's positions. The check for splits at 09:20 counts from the day of the correction, so the split already entered doesn't stop the exit.
- **What uses the shares of the day:** the comparison with the simulation, since the replay has the old shares and price. A trade by hand shows there as an unmatched paper fill.
- **Left out for trades by hand:** slippage and the number of fills in the daily summary, the comparison of costs, and the champion's number of trades. They are not the strategy's.
- **The strategy's saved state needs no correction.** Champion, `orb_probe` and `model_sleeve` save dates and times, and read the shares from the account at every decision. `muni_new_year` saves its plan in shares: after a split it buys too few or nothing more, never twice. Only a reverse split within the few days of its purchases, with a purchase still unfinished, could make it buy more than planned; the position limit (5.5% of the account) still holds.
- **Not changed:** no limit. Without a correction every number is as before.
- **Two events in one stock** (a split, then a sale on the website): the first is entered with `--more-to-come`, which accepts that Alpaca shows another number; the last entry must match. Alpaca's list still checks the split's day and ratio. If Alpaca shows exactly the number from before the split, it refuses unless `--sold-meanwhile` says that a sale left it: entered before Alpaca booked the split, the loss limit took the difference for a loss and sold the other stocks (found by the code review). It can't notice this if a part was already sold; the runbook says to look first. One split per stock and day.
- **A reverse split rounded up** (21.2 shares became 22): `--rounded-up` enters the missing part, less than one share, as bought for nothing.
- **It sends no order:** it reads our open orders at the broker but doesn't resolve an unanswered one, which could send an exit again.
- **After every halt the startup check comes first** (`halt` in `live/runner.py`): before, a resumed sleeve whose books still differed could decide for up to 15 minutes, until the next reconciliation. Now the next job checks before anything else and halts it again. Exits during a halt don't ask for this check. If the broker doesn't answer then, the sleeve waits and tries again with the next job, as after a restart. An intraday sleeve then still sells before the close, except for stocks whose shares differ between our book and Alpaca; its loss limit and the sale of shares held over a night wait for the check, and no `not fully protected` alert names shares without a stop in that time. What does come is `broker unavailable at startup`, at each failed try.
- **Together with the section above:** its check for splits takes "Alpaca shows as many shares as our book" to mean the old number, and leaves the stock alone. Once the split is entered, both show the new number. So a stock with a split entered for today is no longer left out: the loss limit counts it once, and its exit goes out (`_split_stocks` in `live/runner.py`). A new symbol alone doesn't lift that.
- **Backup:** `corrections` belongs to the tables that may never have fewer rows than in the last backup.
- **Tested** with a simulated broker, the tests written before the code (some were red only because the module didn't exist yet). All of `tests/live`, `tests/monitoring`, `tests/costs` and `tests/backup`, and the config, layout and docs tests: 986 passed, 1 skipped, run in three parts on the final code, together with the section above. The full test suite is green on GitHub (PR #56); the rehearsal was not run, and no call was made to an Alpaca account.
- **What stays open:**
  - Mergers, spin-offs and exchanges into another security.
  - Cash for a fraction that arrives after `resume`: entering it needs a halted sleeve, and a cash difference alone only warns. Nothing halts a sleeve on purpose without a mismatch (`paper halt` sets a STOP file, which doesn't count as halted).
  - Several trades by hand in one stock go in as one, at their average price and one time.
  - After a new symbol a strategy that doesn't know it can't sell the stock; `paper flatten` does.
  - How soon Alpaca lists a split and books its cash is not known: no real call was made.

## Corporate actions that Alpaca doesn't list (2026-12-23): merged with PR #57 (running since: "Deployments")

- **Why:** a scan of all members' prices found breaks without an action: a split or a spin-off looked like a crash or a jump. A holder lost money in the backtest that nobody lost, and reversal rules bought stocks that hadn't fallen.
- **The table** (`configs/added_actions.yaml`, checked by `data/added_actions.py`, both protected): a row with a link for each event. It is active only if its source was read and states the event: splits, mergers, cash payments, and spin-offs (only flagged, like Alpaca's). One public row is inactive: ITUB 2021-10-04, whose source gives the ex-date in Brazil only.
- **Reserved companies stay out of the repo** (SPEC §9.4): their rows are in `data/reserve/added_actions.yaml`, beside the reserve list. Git ignores that folder, the agent's container never mounts it, and the daily backup holds it once it is switched on. On this computer both files are joined. The agent, CI and worktrees read the public one alone. `reserve check` looks for reserved companies in the public table and prints only their number.
- **If a table is missing or broken:** research stops with an error. The paper runner, the collector and the retrainer's data refresh go on with the public rows (with none, if the public table is the broken one) and warn once at their start; nothing is retrained. Exits never depend on these files: tested by closing a position with both tables unusable. No message or traceback names a company. The dashboard doesn't read these tables; it shows the warning among the alerts of the last 24 hours.
- **Order of the deployment** (also in the runbook): 1. pull the merged version and put the second file in place, 2. `reserve check`, which fails if it is missing or broken, 3. rebuild and restart the retrainer, 4. rebuild the endings table and the agent's snapshot ("Tickers that stopped trading" below), 5. the other services and the agent, 6. only then the first new run. Done this way on 2026-12-24. A retrainer of the older version would copy the added rows of such a run into the agent's registry, with reserved companies among them. If that happens, the new version removes them at its next hourly merge, but until then the agent could read them.
- **After a training that stopped because of a broken table:** repair it, restart the retrainer (rebuild it if the public table was the broken one, as `configs/` is part of the image; while merged code waits for its deployment, ask Claude first), then `wf retrain` by hand. Else the next one is a month later.
- **How it joins:** when actions are read, for the top 100 and the bands. It is never written into the cache. If Alpaca lists the same event later (same symbol and kind within three sessions; for a dividend also the cash within 10%), its row wins and a warning is logged. For a split it wins whatever its ratio, else the split would count twice, and the warning gives both ratios. An ordinary dividend beside a merger's cash is another event, so both count. On the real files (2026-12-23, top 100 and bands) no added row is ignored. A row counts from its ex-date on, like any other.
- **Cash and shares on one day** (GCI): the cash is paid for each old share, then the shares are exchanged. Tested with a holder who loses nothing. A split on the day of a separation is only flagged: the split alone would show a large fall.
- **Approximate:** where a company gave out a second, cheaper share class, too much is credited (UA about 5%).
- **AQB** starts on 2017-01-19 with its own history (`own_history_from` in `configs/universe/us_broad.yaml`); before, its bars were Intrexon's (XON). This changes nothing until the broad universe is rebuilt. Runs that name AQB directly still see the old bars. Of all renamed pairs only one other trades on in both tickers after the last common bar, and that is a real spin-off, so AQB is the only case of this kind found.
- **To repeat the check:** `wf universe broad missing` after each rebuild. With the table it still lists about 100 breaks, nearly all news by the look of them (results, March 2020). It found four events that the first scan had missed. It doesn't see breaks under 20%, very busy or wild days, or events outside a ticker's months as a member.
- **Old runs stay reproducible:** a new run records the added rows it used, and `wf reproduce` replays exactly those. A run from before the table recorded none and is replayed without any, so its data hash and result stay as they were. This holds for runs through `research/runner.py`. A study script is repeated at its own commit, as before. The rebuild for AQB changes the membership lists, and no older run on a band is protected from that, as with every rebuild.
- **The agent's registry** gets our runs without these rows (`agent/merge.py`). So `wf reproduce` of such a run in the agent's folder replays it without any added row and can report changed data.
- **What changes for new runs:** the data hash of a run with an affected symbol, and of every run with SPY as benchmark that covers 2018-06-15. SPY's Sharpe since May 2018 rises by about 0.003. Stored feature sets and event tables don't notice the table: they keep the old prices until they are built again.
- **Finished studies, an estimate, nothing run again:** the errors made ideas look worse than they were. One loss that never happened, once per run: volume reversal about 3.8% of the account, the sector blend 1.9%, the champion at close and open 1.4%, the champion on the old list 1.9% in three of its starting weeks. For volume reversal that is about 0.02 of Sharpe (0.36 and 0.46 against 0.65 needed). No verdict changes. The champion on the corrected list (0.43) had no such loss. No stored run held the four events found later over their break. Not estimated: the effect on trained models through wrong features and labels.
- **What the agent can still find out:** Older public versions of this repo and some files of the research journal still name some of these breaks, so the separation isn't airtight. On the few days when a reserved company is open to the agent because it was large, the agent sees the break without the action.
- **Tested** with new unit tests. On the final code, joined with the sections above, in five parts: 2,500 passed, 2 skipped (data and backup 638; agent, tooling, monitoring, costs and the top-level tests 551; models, the research runner and its commands 134; engine, strategies, features and events 550; live 627). The full test suite with coverage and the image tests are green on GitHub (PR #57). Not run: integration tests, a real rebuild or backtest.

## A second try for the morning's orders (2026-12-23): merged with PR #60 (running since: "Deployments")

- **Why:** two gaps found in a rehearsal with a simulated broker. The network was down from 09:15 to 09:25, and the 43 orders due at 09:20 were not sent, although five minutes were left before the open. And a critical alert was lost because the restart came while it was being sent again.
- **Now** (`submit_again` in `live/scheduler.py`, `submit_pending` in `live/runner.py`): a sleeve that can't reach the broker at 09:20 tries again every minute, the last time at 09:26. From 09:27 a later try begins no further order, also in the middle of a basket; the first one, of 09:20, is not cut off. Each try is a job run of its own, so the intraday polls and the heartbeat get their turn in between. A restart between 09:20 and 09:27 goes on with the orders that are still stored; before, it only alerted.
- **Checked afresh each time:** STOP file, halt, loss limit, positions, splits and every risk rule. No limit has changed.
- **Never twice:** an order that got no answer is looked up at the broker by its client order id, two times, before it is sent again with the same id. It then goes through the same checks, after the other orders. Before, the reconciliation sent it again without the split and risk checks. If a check refuses it now, it is not sent again, also not after the open or after a restart. It may still reach the broker late: until 09:45 it is looked for every minute, later at each check, and cancelled. If shares have traded by then, a critical alert says so (`refused order was filled`), and the position stays. If the cancel fails, `cancel failed` comes and it is tried again. As before, this relies on Alpaca refusing a used id (tried on 2026-12-23 for an open and a cancelled order, see below).
- **Less waiting:** if an order can't get through at all, the try ends there, because each further one could hold up all jobs for up to 15 seconds. After an order that merely got no answer the others still go out, but from 09:27 the first try ends at the next such order.
- **Alerts:** one critical alert at 09:27 (`orders not sent for <date>`) with the number of tries and the reason, or one info alert (`orders sent at a later try`). A single failed try is only in the log. An error that isn't the broker's is alerted at once and not repeated. If the split check failed and then no order went out, "all orders go out unchecked" is no longer claimed.
- **After the open nothing new is sent.** As before, an order without an answer is looked for after the open and sent if the broker doesn't know it. New: that check comes at the first minute after the open, no longer up to 15 minutes after the last try. Also new: after a break in the connection that can be one order a sleeve, no longer all of them, since the others were never tried.
- **How long a try can take:** if the connection hangs instead of failing, one read takes up to about 67 seconds (four tries of 15 s and the pauses), so with two daily sleeves a try started at 09:26 can end after 09:28. That is before the open, but the alert comes later.
- **A cut-off alert is sent again** (`monitoring/alerts.py`): for a critical alert a second copy is better than none. It says "perhaps a second copy". After four such stops it is only named in the log, so a crash loop can't repeat it for ever. An alert that failed in an unclear way (no answer) is still not sent again.
- **Tested** with new unit tests, nearly all seen failing before the code was written (not `test_a_try_that_takes_too_long_leaves_the_next_sleeve_out` and `test_a_restart_with_nothing_to_send_starts_no_later_try`; for the three on cut-off alerts no failing run was kept). Of the tests for the corrections of the code review, 10 of 11 were seen failing first. One old test was turned round, because a cut-off alert is now sent again. All of `tests/live` and `tests/monitoring`, with the config, layout and docs tests: 893 passed on the final code. Rehearsed for Mon 12-28 with a simulated broker and made-up later prices: no network from 09:15 and a restart at 09:22. Back at 09:25: all 35 orders that go out without an outage were sent at 09:25 (10 of the champion's 18 and 25 funds), each once. Back at 09:40: nothing was sent, one alert at 09:27. With only Discord and Alpaca's data down and the broker reachable, the orders went out at 09:20 unchecked for splits, and an alert cut off by the restart arrived at 09:30, marked as a possible second copy. The outage cases were repeated on the final code with the same result. Alpaca itself, a connection that hangs, and the full test suite were not tried.

## A backtest option that counts purchases like paper (2026-12-23): off, merged with PR #64 (running since: "Deployments")

- **Why:** the champion buys differently on paper than in its backtest (`docs/live_readiness.md`, point 16). Which side to change is a decision; making the backtest count like paper loosens no risk limit.
- **Built:** `portfolio.gross_counts_pending` (engine, off). Purchases of a decision are checked one after the other on top of the waiting and already accepted ones, shares being sold still count, and an order that doesn't fit is refused whole. `paper.replay_gross_counts_pending` (off) uses it in the daily replay that a paper sleeve is compared with, not in the shadows' replays.
- **Not modelled:** paper's limits in dollars, its buying power, a sleeve's own position and gross limits, the account's value at 09:20. At the fill a purchase is still cut to the cash left.
- **Tested:** 60 made-up cases, now also with waiting sales, go through both the engine and paper's risk check, with the same orders let through; the real case of 2026-12-22 is typed in. The code review found that a sale could be refused for the wrong reason while a stop was waiting (corrected). It also ran 200 made-up backtests on the old and the new engine with the option off: all 18,106 orders, 11,856 refusals and every equity value were the same. No backtest was run on real data.
- **Open:** promotion and demotion still compare the two rules. The champion's reference is not run again with the option: that would only have measured the swing described in the next section. The plan was dropped before any run.

## A full book swings between full and empty (2026-12-23): found, a change is built, off

- **On paper:** if the champion's book is full, nearly every purchase is refused while its sales go through. So it is nearly empty in the next cycle, then buys everything, and so on. Worked by hand with made-up prices, a full book of 10 names, all replaced each time: 100, 0, 100, 0% invested.
- **Counted along the champion's own path at 3/3** (holdings only, no returns, nothing logged): under 25% invested on 36 to 44% of days, over 75% on 43 to 50%. 70 to 84% of the refusals fall in rebalances where every purchase is refused. The alphabet, the order in which purchases are checked, therefore decides only within one rebalance, not over time.
- **The backtest's default rule swings too** when the book is full or nearly full: 100, 0, 100, 0% with the same made-up prices, and 80, 100, 0, 100% from a book that is 80% full. Along the champion's own path at 3/3 (holdings only) it is under 25% invested on 18 to 22% of days and over 75% on 69 to 72%, so less often than paper. Only `portfolio.net_pending_sells` is free of it.
- **So the old references carry some of it** (0.48 at 3/3, 0.59 in the walk-forward). In the stored runs, only the reversal family swings between full and empty under the default purchase rule (ungated: about 17 to 24% of days under 25% invested). What this costs is not known. Uneven investment alone would take about 10% off the Sharpe if returns did not depend on how much is invested. Stored runs that count sales first differ by -0.12 to +0.35, partly for other reasons. All of them stay below SPY on the same sessions, so no verdict is reopened and nothing is re-tested. By their configs, the reversal studies up to 2026-12-22 that trade a full book at the open without that option can be affected: regime filters, vol-scaled reversal, delayed entry (its runs at the open), residual, volume and blended reversal, the averages over start days, the clean list, the volatility gate, the overlay and the staggered reversal. Other strategies were not checked.
- **Mon 2026-12-28:** the champion will probably be only about 20% invested. It holds 8 names and 21.7% cash, so about two new purchases fit; each old name picked again adds about 10 points. Nothing is broken: this follows from how purchases are checked. Names picked again are sold at the open of 12-30 by the five-session limit. The next rebalance is decided on Wed 12-30 and traded on Thu 12-31.
- **Built the same evening, behind a switch, off (next section):** purchases refused only for lack of room wait until the morning's sales have filled (from 09:31, last at 09:40). Each goes through every risk check, and no limit changes. Counting sales in paper's check before they fill can take the account over 1x and stays the owner's decision.

## Purchases that wait for the morning's sales (2026-12-23): merged with PR #65, off (running since: "Deployments")

- **What:** `buy_after_sells` on a daily paper sleeve. A purchase refused at 09:20 only for lack of room (`gross` or `buying_power`) waits. From one minute after the open until ten minutes after it, it goes through every risk check again each minute, in the decision's order, and is sent once the sales have made room. The 09:45 check cancels the rest with a warning. No limit changes, and no sleeve has the switch on.
- **Corrected after the code review:** a waiting purchase that got no answer could be sent again after 09:45 without a check (shown with a lost answer at 09:40 and a sleep, and with an outage over 09:45); now it is not sent again after 09:40. An order without an answer that a check had refused blocked all waiting purchases. Splits are asked about once after the open instead of every minute. The switch can't be combined with `risk.net_pending_sells`.
- **Rehearsed** on a simulated broker with made-up prices (all names replaced by ten new ones, one of them opening 4% up, beyond the price limit, so it never filled). With $100,000 and ten names, 99.5% invested before: on time, all ten purchases were sent at 09:31 and the sleeve was 89.1% invested afterwards. One sale unfilled: 9 sent, 89.5%, the unsold old stock included. Network down from 09:25 to 09:50: none sent, 0%, as without the switch. With $1,000 and no borrowing: with fractions 70.0% (nine names and 90.0% before, 8 of 10 purchases sent), with whole shares 74.1% (ten names and 80.8% before, all ten sent, one of them already at 09:20). Held shares and purchases already sent were together never above 99.6% at the last closes, and no old purchase went out the next morning.
- **Off:** in five cases compared with the version before, orders, main events, alerts and request counts were the same.
- **Not tried:** Alpaca itself, real partial fills and its real figure for buying power. The full test suite is green on GitHub (PR #65).
- **What stays different from the daily replay:** the replay buys at the open, paper from 09:31; paper misses names more than 3% up. Promotion, demotion and the shadows don't know the switch.
- **Before it is switched on:** a deployment (done: 791ee63), one run for the demotion rule with `net_pending_sells` (done 2026-12-24, [entry](research_journal/2026-12-24-demotion-reference.md); its ID is entered when the switch is turned on), and a morning watched on paper. Switching it on also changes the daily replay for the sleeve's whole history, the days before the switch included: from then on the comparison of paper and replay shows a gap for those days that comes from the rule, not from costs.
- **How it will be judged, fixed on 2026-12-25, before any purchase with the switch.** If it is switched on for Wed 2027-01-06: looks after 16:30 on Wed 01-20 and Thu 01-28, each over all sessions from 01-06 to that day. Four and six rebalances are planned by then; with another number the dates stay, and the number is written down. If the switch comes later, both looks move by as many sessions.
  - **Amended on 2026-12-27: the dates move, by nine sessions** (no person has reviewed this yet). No purchase with the switch had been made, and no result had been seen.
    - *New dates:* the switch is planned for Sat 2027-01-16, 10:00 New York time (spare day Sun 01-17), instead of 01-02. First morning Wed 01-20 instead of 01-06; looks after 16:30 on **Tue 02-02 and Wed 02-10** instead of 01-20 and 01-28. All counts start on 01-20, also where 01-06 stands below.
    - *Why:* a version with repairs only is installed first, planned for Tue 01-12 from 22:01 (spare day Sat 01-16). Both looks then measure one version, and the way back is a version that has already run.
    - *The same as before:* every limit below, and the sizes (one way of counting changes: a halt or a STOP file, see the decision of 2026-12-26 below): 10 and 16 sessions, four and six planned rebalances (01-20, 01-25, 01-28, 02-02; then 02-05 and 02-10). Counted with the project's calendar, every third session from 2026-12-28 on, 01-18 closed; it assumes that no decision of the champion is missed.
    - *If the repairs slip to 01-16:* the switch on Sat 01-23, first morning Mon 01-25, looks Fri 02-05 and Tue 02-16 (02-15 closed); again 10 and 16 sessions, four and six rebalances. If it comes later still, the rule above holds: both looks move by as many sessions. The first morning is the first rebalance morning with the switch. If it isn't 01-20, every 01-20, 02-02 and 02-10 in this rule, the decision of 2026-12-26 included, means the new first morning, first look and second look.
    - **It loosens a loss limit:** the champion's demotion floor gets 2.6 to 4.9 points lower. The 15% limit stays. The owner was asked on 2026-12-27, the lower floor included, and left the decision to Claude; decided the same day: it is switched on as planned, once the repairs run without a fault. If the owner objects before then, the switch stays off, and there are no looks.
    - **Open again since the evening of 2026-12-27:** whether the switch comes on 01-16 is decided by Thu 2027-01-14, evening. In a simulation with made-up returns, a champion that is fully invested and behaves exactly like its backtest is demoted within a year in 82 to 84% of cases, nearly always by the 15% limit, which stays. As it buys today, about half invested, it is 67 to 73%: the switch adds roughly 10 to 15 points but doesn't create the problem ([figures](ideas_backlog.md#the-demotion-rule-removes-healthy-strategies-too)). The version with repairs only stays planned for 01-12. If the switch comes, every date and limit here holds; if not, today's reference stays and there are no looks.
    - *The price of waiting:* the paper account stays about half invested for longer, and more of the sessions that count for the champion's demotion were traded the old way, which the new floor fits less well.
  - *Works,* if all three hold: at least 80% invested at the close on average, no day under 25%, at most 1 in 10 purchases not made.
  - *Go back or ask,* if one of these holds: under 70% invested on average, a day under 25% without an outage, or more than 2 in 10 not made.
  - *Anything in between* is neither: it is written down, the switch stays on, and after the second look a person decides.
  - *How the three are counted.* Invested: 1 - cash / equity from the sleeve's `equity.jsonl`, the last record of each session, plain average over the sessions. Not made: purchases the strategy decided for a morning of which not one share was bought by the 09:45 check, whatever the reason, as a share of all purchases decided; one bought in part counts as made. Outage: the computer, the network or Alpaca was down at some time from 09:15 to 09:45 on the morning of the last rebalance; such days still count in the average.
  - *Decided on 2026-12-26, before any purchase with the switch and before any result* (published on 2026-12-27 with its dates moved like those above: 01-06 became 01-20, 01-28 became 02-10; with the switch on 01-23 they are 01-25 and 02-16; "a planned stop" was made stricter: its reason must be written down before it begins; no person has reviewed it). The owner can change it before Wed 2027-01-20, 09:20; after that nobody changes it for these two looks:
    - *A halt or a STOP file. This loosens the rule of 2026-12-25,* by which such a day always counted against the switch. If a halt or STOP file is the reason why not one purchase was made on a morning, the morning now counts as an outage, but only if the switch wasn't the cause.
      - *The switch is the cause* if the halt's reason names an order, a fill, a position, cash or a loss of the champion's sleeve since 01-20, or if somebody stopped the sleeve because of what it did with the switch. *Not the cause:* for example the computer's clock, missing data, another sleeve, or a stop whose reason was written down here before it began. In doubt the switch is the cause. So it is too if the cause isn't written down here by 23:59 ET of that day; it isn't changed later.
      - *What "outage" excuses, here and above:* only the line "a day under 25%" under *Go back or ask* (*Works* still needs no day under 25%), for the days until the next rebalance morning. They stay in the average, and the morning's purchases count as decided and not made. So one such morning can by itself give "go back or ask" at the first look (three of ten sessions empty: about 69% invested, 10 of 40 not made). That result stands, with the cause beside it.
      - *Why:* with b142bb8 (planned for 2026-12-29), and with the later repairs too, a halt between the 16:20 decision and 09:20, or a STOP file that the evening's jobs still see, cancels the purchases for good but holds the sales back, and they go out if it ends before 09:20. The account can then stay empty until the next rebalance, three sessions later. A STOP file written after the evening's jobs is seen only at 09:20: removed before that, it changes nothing; still there, it cancels unsent sales too, and those positions stay. That comes from the halt and says nothing about the switch.
      - *A rebalance morning without any decision* (for example because the 16:20 job didn't run) follows the same rule: an outage only if the switch wasn't the cause, written down the same day, in doubt the switch. It has no purchases to count as decided or not made; its days stay in the average.
    - *The line "at most 1 in 10 not made" stays, and so does "more than 2 in 10",* although a switch that works may well miss them. Estimated from the stored reference run, 626 rebalance mornings from 2019 to 2026-06-18, opening prices only: 5.0% of its purchases opened more than 3% up and 4.7% of its sales more than 3% down (4.4% of those on rebalance mornings), and such a sale makes no room for a purchase. Added up that is 8.4% not made. With paper's rule for room and $100,000 it is about 10%, because a fall overnight can leave no room for the last purchase. Prices that come back by 09:45 make it less; 3% is the least, by the day's highs and lows.
      - *By chance alone,* with four or six of those mornings: more than 1 in 10 at a look in about 32 to 42% of cases, more than 2 in 10 in about 6 to 13%, and more than 2 in 10 at one look or the other in about 11 to 15%.
      - *What follows doesn't change:* over 1 in 10 is "in between", the switch stays on, and the owner decides after 02-10. Over 2 in 10 is "go back or ask", also if it may be chance.
  - *Price of the purchases against the open:* written down at both looks, but no proof either way. A working switch pays about 9 bps of spread, and after six mornings the error is 12 to 21 bps. Only more than 25 bps at the second look has a consequence: spread and waiting are then separated with the quotes at the fills, and a person decides. The switch stays on meanwhile. Counted from 01-06 on: purchases with a fill only, each order once at its average price, plain average over the orders, against the opening price the evening report uses (the open of the day's full-market bar, which is the first trade and not always the auction's price); an order without that price is left out and named. The error is the scatter (standard deviation) of the mornings' averages divided by the square root of the number of mornings.
  - *Changed on 2026-12-25:* the first draft (2026-12-24, not published) called "within 10 bps" working; a perfect switch would miss that about half the time. Known then: ten purchases without the switch, 14.8 bps above the opening auction's price on average (error 19), so already above the old line. The reason doesn't rest on them, but on the measured spread and the scatter of 170 earlier mornings. Also softer than the draft: above 25 bps it said "go back or ask", now only a person's look, because chance alone would exceed 25 with a working switch in about 9 to 22% of cases.
  - Four weeks of profit or loss say nothing about the strategy.

## Orders without an answer end at the fill check (2026-12-23): merged with PR #66 (running since: "Deployments")

- **The gap:** a daily sleeve's 09:20 order without an answer was sent again after the open without the split and risk checks. After a sleep or an outage over 09:45 that could happen until the close (tried: 10:00 and 15:59), and nothing cancelled it that day. Not found after the close, it halted the sleeve.
- **Now:** between the open and 09:45 it is sent again only through these checks, once a minute. From 09:45 on it is looked for first: filled, it is an ordinary order; still open, it is cancelled; unknown, it is given up for good. No halt from it. Exits of `flatten`, stops and intraday sleeves are as before.
- **The price:** a sale that never arrived is not made that day (critical alert), and the stock is held on. Unlike a sale that was never sent, it does not go out the next morning. The strategy may sell it at its next decision; otherwise the five-session holding limit orders the sale. The alert names that evening; the sale goes out for the next open and, like every sale, needs its limit to be reached.
- **`flatten` and the loss limit** still sell such a stock the same day (corrected after the code review: the open order in our book had kept them from it). The lost sale goes out again under its own id, then a new exit at today's price replaces it. A new order at once would not be safe: if the first request still arrived after it had filled, it could make a short position. As before, this relies on Alpaca refusing a used id. Tried on a paper account on 2026-12-23 at 23:11 ET: refused while the first order was open and after it was cancelled (HTTP 422, "client_order_id must be unique"). Also refused for two filled orders (2026-12-23, paper), the case that matters most: the sale sent again can fill before the first request arrives. After the close `flatten` leaves the lost sale given up: nothing can be sent then.
- **For all daily sleeves,** without a switch.

## Tickers that stopped trading (2026-12-23): merged with PR #67 (running since: "Deployments")

- **The gap:** only runs on a band (`us_broad:...`) settled a ticker that stopped trading. Runs on the old top-100 list kept the dead shares, some to the end. Effect on stored runs: note in "Results" of the regime filters above, at most 0.02 of Sharpe, no verdict changes. The newer references (0.43, 0.59, 0.69) were measured on the band and aren't affected.
- **Now** every run settles them from the same table. A run also notes a holding without a trade for more than 10 sessions (`research.stale_after_sessions`), and `wf backtest` and `wf run` print it as `warning:`. `wf reproduce` replays older runs as they were, and says so if there would be endings.
- **Losses that nobody had:** some ticker changes and deals were booked with 30%, because Alpaca lists neither. Seven stored band runs carry one: the five of `2026-12-23-explained-losers` and two of `2026-12-22-short-term-momentum`. It cost each 1 to 3% of equity once, at most about 0.01 of Sharpe. No verdict changes, nothing is rerun. With the next rebuild 43 of the 241 rows at 30% change (42 to no loss, TTM to 20%), and four ticker changes are added ([broad universe](broad_universe.md)). 198 rows stay at 30%; some of them are still too harsh.
- **Rebuilt on 2026-12-24, before any new run:** 1,525 rows, as expected (1,521 before), then the agent's snapshot ([runbook](runbook.md), "Deploy the added corporate actions"). With the old table, runs outside a band would have booked the wrong 30%, and that would have stayed in the registry.

## Smaller findings of the evening of 2026-12-23

- **Closed-end funds after a sudden discount, bought at the next close:** withdrawn before any return was looked at, for lack of power ([backlog](ideas_backlog.md)).
- **Paper accounts and corporate actions:** Alpaca's staff say that paper accounts don't carry them out ([forum, 2026-07-15](https://forum.alpaca.markets/t/corporate-actions-handeling/19325)); they name splits and dividends as examples. None of our four paper accounts has ever booked a dividend or a split, only fees and the opening deposit. That proves nothing: none had held a stock over an ex-date. What follows from it: "Splits and dividends in paper accounts" below.

## A fairer comparison for promotion and demotion (2026-12-23): merged with PR #68, options off (running since: "Deployments")

- **Why:** a challenger's nightly replay buys by the backtest's rule, the champion's account by paper's, which refuses many purchases. In rising markets that favours the challenger. And any new backtest a person made under the champion's name silently became its demotion reference.
- **`paper.promotion.same_purchase_rule` (off):** strategy shadows' replays buy by the rule of the champion's sleeve. The rule is then part of a challenger's clock: a change starts a new year, and until the look the evening summary shows how often a clock was restarted.
- **`paper.promotion.demotion_runs` (off):** pins the demotion reference to one run. It must be a person's backtest without the holdout, at 1x costs, with at least 252 daily returns and the champion's strategy, parameters, symbols, timeframe and feed. Otherwise the newest run is used, with a warning. A newer run or another purchase rule is also pointed out.
- **A bug found on the way:** promoting a strategy on minute bars into a sleeve with `buy_after_sells` would have saved it as champion and then failed, and after that no sleeve would have started. It could not happen yet, because no sleeve has that switch on.
- **Corrected, always active:** one check whether a strategy fits the sleeve. A challenger that doesn't fit isn't judged and keeps its one look. A demotion goes to cash if the previous champion doesn't fit. A saved champion that no longer fits halts only its own sleeve, which is still reconciled, keeps its loss limit and can be flattened; the others start. All of today's strategy shadows fit.
- **No threshold or limit changed,** and no gate was loosened; the fit check above is new. Config hashes are the same.
- **Still not comparable:** the champion's sessions from before a rule change, real paper fills against modelled ones, paper's dollar limits and buying power, a backtest range from a study run with another purchase rule, and model shadows.
- **Tested** with made-up data and a simulated broker only: no backtest on real data, not on Alpaca.
- **Before switching on:** one reference run with `net_pending_sells` under its own name, fixed beforehand (one trial), and pinned. *Run on 2026-12-24* ([entry](research_journal/2026-12-24-demotion-reference.md)), not pinned yet. Then `buy_after_sells` and `same_purchase_rule` in the same deployment. Going back to an older image brings back its config too (`configs/` is copied into the image, mounted nowhere): switches that are on only in the newer one are then off (corrected 2026-12-24).

## Splits and dividends in paper accounts (2026-12-24): merged with PR #70 (running since: "Deployments")

- **Alpaca's paper accounts book neither** (its documentation for dividends, its staff in the forum for splits; read through a summary). Up to 2026-12-24 none of our accounts had held a stock over an ex-date, so we haven't seen it ourselves.
- **Dividends** cost the champion about 1% a year against its replay (one stored run, 2018 to 2026, made before later data corrections).
- **A split leaves a lasting false loss.** In a resampling of that run, a false loss of 9% put the champion below the demotion floor in about 43% of cases after 10 sessions, against the normal 5%. One split was held in those eight years (MSTR, 10:1).
- **Now:** the evening summary names dividends. A split's false amount is stored and alerted every evening until a person confirms it (`paper correct equity`); the gates then leave it out. Until then no challenger is judged, and the champion is demoted only if it fails with the amount and without it.
- **After the review:** a person's amount is limited to 1.5 times the computed one; a split that Alpaca books later waits for a person again; the amount always has a number, estimated if the official open is missing; a failed evening check holds back demotions and judging for three sessions at most.
- **Open:** look for MU's $1.80 in the champion's account on 2027-01-15 (ex-date 2026-12-28, paid 2027-01-13). The stock was held after the close on 2026-12-24, so the check stands. None is expected.

## A run may not charge less than the cost rules (2026-12-24): merged with PR #75 (running since: "Deployments")

- **The gap:** a run config's `costs:` could lower any cost, down to zero, and nobody was told. The lower rate was stored with the run but compared nowhere; the 2x check doubled the lower rate; the leaderboard ranked such a run like any other. The table of costs by symbol was closed to the research agent, this way round it was open.
- **Now refused,** with the reason, before any data are loaded. Rules and exceptions: SPEC §3.3.
- **After the review:** other spellings of a band (`US_BROAD:mid`) got around the table rule, and so did the table by time of day on daily bars; both are refused now. No existing config mixes them wrongly: the 15 in `entry_clean/` fill on bars with a time.
- **Models:** simulated trades now pay at least the system's cost, whatever the labels are net of. Two registered results were judged at 4 instead of 8 bps round trip, as written down beforehand: `ridge_15m_lean_etf` and `ridge_30m_lean_etf` ([journal](research_journal/2026-12-21-etf-intraday.md)). Both lost money even so (Sharpe -0.34 and -0.48) and were rejected. Their stress test at 8 bps is today's normal cost: -0.35 and -0.70, against SPY's 0.80. No paper model or shadow uses them. Training them again would now show the higher cost.
- **Two of 199 run configs charged less than the default,** both for funds. An agent entered both as exceptions and recommended what to do; **the owner, asked about both, agreed on 2026-12-24.** `month_end_switch` (SPY 1, TLT 2 bps a side) stays, because full-market quotes on three days were even cheaper. `weakest_funds` (2.3) is refused until the real cost of an order in the opening auction is measured; its config now has the normal 4 bps. The shadow is replayed from its first session every evening, so from the evening of Mon 2026-12-28 on all its sessions count at the normal cost. At the normal 4 bps neither would look better. `weakest_funds`: about -2% a year instead of +4.7% (scaled from the published figures). `month_end_switch` sells SPY every fifth session, so it would lose up to about 3 points a year more; its Sharpe of 0.91 against SPY's 0.89 would fall clearly below SPY's (estimate, not run). Both run only as shadows without orders.
- **Stored runs** keep their config, costs and result, and reproduce. Only how they are listed and judged changes.
- **Tested** with made-up data and temporary registries. **A read-only check of the real registry (2026-12-24) could judge only 271 of 378 runs.** None of those charged less than the rules. **The other 107 (models and study scripts) store no costs that could be checked, so nothing is known about them from the registry;** two of the models were below, see above. "None below" also doesn't mean "charged enough": the flat 4 bps just after the open counts as fine.
- **Before the deployment that contained this** (2026-12-25): it changes `models/train.py`, `models/forward.py` and `features/store.py`, which the [model-shadow reading](research_journal/2026-12-23-model-shadows-reading.md) watches. The comparison of 2026-12-24 (b894fe2 against 95c6847, this change) was equal for both models. Other changes were merged after it, so it was made again with c2de7bd, the version deployed that morning: equal, both models. Had the predictions differed, the reading would have counted as broken by choice, which means **decayed**.

## How often would a useless rule pass? (2026-12-24): merged with PR #72

- **`research/placebo.py`,** a helper for study scripts: it takes out the average gain, flips the sign of whole blocks of days and judges every shuffle by the study's own bars. It is never a pass and writes nothing to the registry. Protected.
- **Limits:** its answer is too low with overlapping holds and short blocks, wrong for lopsided results such as sold options, and blind to choices made before the table (SPEC §7.2).
- **Tested** with made-up numbers only. No study has used it yet.

## Our own ideas, known approaches and a cost map (2026-12-24)

- **Merged with PR #73:** [own ideas](own_ideas.md), every idea of our own from the night's searches with the reasons for the rejected ones.
- **With this change,** documents only: the later searches on that page (holds of months, the calm core on long history, reactions to filings), a new page on [twelve known approaches](known_approaches.md), and the cost map in the [backlog](ideas_backlog.md). Nothing was backtested or registered, no cost, limit or verdict changed, and there is nothing to deploy.
- **Eleven more ideas dropped on 2026-12-24, before any backtest:** first the preferred share behind its siblings (by judgement: costs passed, probably too few cases) and the wild earnings season (late reporters moved more after wild early ones, 10.7%, but less than the 13% we estimate the options need; no option price was looked at). Then a skeptic dropped nine of the ten trading ideas left, by reading and arithmetic. A new search, from rule changes and new products since 2024, found nothing ready for a test. Details in [own ideas](own_ideas.md). Documents only.

## Longer holds: what is allowed and what is missing (2026-12-24)

- **Decided by the owner:** research may hold for longer than a week, in addition to all the shorter horizons.
- **Unchanged:** paper, live and shadows keep five sessions (the one written exception stays). Research runs stopped at seven sessions; the first point below changes that.
- **What was missing,** in protected files. Point 1 is built, see the next section; 2 to 5 are open or only partly built. A run stops at a spin-off, rights issue or dead stock it can't book; it doesn't stop for missing interest, taxes or a long pause (weak spots below):
  1. A holding limit above seven sessions for a single strategy: **built 2026-12-24** (running since: "Deployments").
  2. A test for events with overlapping holds, against similar shares *and* against an account that waits in SPY.
  3. Another yardstick for the promotion clock: a six-month hold gives two rounds a year.
  4. Dividends, interest and tax lots booked on both sides. Alpaca's paper account books no dividends. *Partly built:* research runs book dividends; interest and tax lots are missing.
  5. Takeovers, spin-offs, new tickers and delistings. They are rare in five sessions and routine in six months; mergers and spin-offs can't be entered in the order book yet. *Partly built:* research runs settle delistings and takeovers, and end a holding at a new ticker; spin-offs stop the run, and share exchanges aren't booked.
- **No tested rule is waiting for it.** The storm rule would need it too, but it isn't being run. The best idea for months has about 1 to 2%.

## Research runs may hold for months (2026-12-24): merged with PR #80 (running since: "Deployments")

- **Now possible:** a research run asks for it with `long_hold: {max_holding_days: N}`, up to 126 sessions (`configs/long_holds.yaml`). Rules: SPEC §4.
- **Nothing else changes.** All 199 run configs have the same two hashes as on `main`, and four made-up runs have the same fills, equity and checks. A test guards the hashes of all configs.
- **Refused by paper, shadows and a new champion;** the municipal New Year sleeve stays as it was. A long run is never what a champion is judged by (`live/champion.py`). A test reads every config that paper uses.
- **A long run can't prove anything yet** (inexact, corrected on 2026-12-25: a study script without a strategy config can still run a main test, SPEC §4). Main tests, walk-forward runs and the holdout refuse it, so its result is an exploration.
- **It often won't finish on many stocks:** it stops if a holding has a spin-off or rights issue, because the new shares aren't in our data. Over ten years and hundreds of companies that is likely. Funds and short lists are the practical use until point 5 is built.
- **No strategy uses it.** The stock strategies limit their own holds to six sessions or fewer, so a longer rule needs a new strategy.
- **Known weak spots that don't stop a run:**
  - Idle cash earns no interest, while SPY is always fully invested and its dividends are reinvested. A rule that waits in cash for long looks worse than it is, and the first months, while the book fills, count too.
  - The trade list (win rate, average gain) leaves out dividends and what is still open; the account has both.
  - A holding that stops trading for more than ten sessions and then goes on is only named in the notes. That may be a halt, or another company under the same ticker.
  - In a share exchange where the ticker goes on, the exchange isn't booked and nothing warns, because the merger data don't say which company was bought. 214 of 417 stock mergers concern a ticker still on our lists 40 days later; most are probably buyers, for whom nothing is missing.
  - A split or dividend that the vendor doesn't list isn't noticed by the run. Taxes aren't counted.
  - The dashboard's leaderboard doesn't mark long runs; `wf compare` does.
- **Found on the way:** in normal runs a 3:2 split also left half a share that was never sold. Fixed in a change of its own, see the next section.
- **Tested** with made-up data and temporary registries only. No backtest on real data.
- **Done at the deployment:** `uv run wf agent settings` was run and the agent's image renewed, because `configs/long_holds.yaml` is a new protected path.

## Fractions of a share after a split are paid out (2026-12-24): merged with PR #82 (running since: "Deployments")

- **The error:** in whole-share accounts a split could leave a fraction of a share. It was never sold, and the stock couldn't be bought again in that run or test window.
- **Now** the engine pays the fraction in cash on the split's day, at the last price and without costs; a short pays it. It pays once, after all of the day's splits and dividends, and takes the day's dividends off that price, or they would be paid twice. This holds for long holds too. Accounts with fractional shares are unchanged.
- **Past results:** 12 of 271 stored runs with fills have the error, 14 cases with 4 stocks. The champion's current reference (about 0.59) doesn't rest on them. Some quoted study results do: short-term momentum in mid caps (Sharpe 0.05), the reversal in mid caps, the reversal beside its sector, the staggered reversal at 2x, and the old phase averages at 2x. In 8 of the 14 the last sale was an ordinary one, in 6 the one at the holding limit. The five journal entries have a note. The effect on returns was not measured, and the runs aren't repeated. The champion's new demotion reference (run `20261224-232633-8982885f`, 2026-12-24) was also made with the old engine and doesn't have the error.
- **Runs without such a split are identical:** 60 made-up runs with the old and the new engine. All 45 without a fraction to pay (no split, a 2:1 split, or fractional shares) have the same fills and equity; the 15 others differ, and no fraction is left.
- **`wf reproduce` of the 12 runs** says "DIFFERENT from the recorded run" and shows the two commits. Since the change of 2026-12-25 ("Small follow-ups" below) it also names `cash_in_lieu` if the fills first differ there. A list of the engine's commits in between was proposed too, but not built.
- **Shadows and evening replays use this engine.** None of their stored fills up to 2026-12-23 has a split during a hold or a fraction of a share, by our table of actions (latest split 2026-12-15), so nothing should change on the day it is deployed. **Compared before the deployment,** replays with the old and the new code: the same fills, equity and orders in all eight replays (four sleeves, four strategy shadows; sessions up to 2026-12-24, 171 fills, none of them after a split with a fraction).
- **After that,** a split that leaves a fraction adds a small sale to the replay that paper doesn't have. The evening comparison counts it as an unmatched simulated fill, or adds it to a sale of the same stock on the same day. In reports the fraction is one more line in the trade list and one more forced exit. It doesn't count towards the trades a shadow needs before it is judged (`live/champion.py`).

## The SPAC study, amended before its run (2026-12-24)

- **What:** four amendments to `2026-12-23-spac-trust-value`, all before any quote was fetched. Its first form is void, because it had promised no changes after the commit. The amended version is an exploration; a lead would be no proof.
- **Why:** a skeptic found that the median gap could close the study whatever the trades had earned. Comparing 49 trust values with what was paid later also showed values read too high.
- **Now:** the trades decide a lead, and it must survive one further large loss. Values that may still hold tax money aren't bought. The second and third amendment make a lead easier, the fourth harder; the guess is about 15%.
- **Before the first quote:** 100 trust values are compared with what was paid later. More than 5 too high, or fewer than 100 compared by Thu 2027-01-07: the run moves from 01-09 to 01-16 or later. The script refuses before 01-09 and without the result. First the SEC is asked once more for 44 missing symbols. *(Done the same night: none found, and the check failed, so the study was dropped, see "The SPAC study dropped before its test" below.)*
- **Frozen after the merge.** Only the reader of the trust values may still change, after a failed check; technical failures have rules of their own. Every step with its date: end of the [entry](research_journal/2026-12-23-spac-trust-value.md).
- **Nothing to deploy.** No service uses the script.

## README: an overview of everything tested (2026-12-24)

- **Why:** the README didn't show that ideas such as trend following across asset classes had already been tested.
- **README, "Results so far":** the bottom line, what runs now and why, a short table of quick answers ("was X tested?"), a table row for every study by theme (all 86 entries, plus the baselines and first models without one), the well-known approaches and the ideas without a test, and which document answers which question. Verdicts and numbers come from the entries.
- **[Results in detail](results.md)** keeps the former text word for word, with notes above it where it is unclear or differs from the entries. It isn't updated any more.
- **`docs_check`** now also fails when a study has no row in the README's tables, when its verdict there differs from the journal's index, when a study has no outcome or several in that index, or when the number of studies per verdict is wrong. The dashboard now reads the journal's table with the functions of `docs_check`. So a new study needs a journal line *and* a README row. The numbers inside the rows aren't checked.
- **Corrected in the older documents,** each against its entry or config: how many regime gates lower the reversal's Sharpe, the champion's three sessions (not five), what market timing costs a year, the earnings drift after its rerun, and in `2026-12-22-options-strategies` two dated notes (seven strategies, and options stay open as a category).
- **Agent instructions not changed:** `agent/AGENT.md` tells the research agent only about the journal; it should also name the README row. That file is protected and not in git.
- **No deployment needed.** One file of the dashboard changed (`dashboard_research.py`), without a change in what it shows; it runs from version c2de7bd on. No backtest was run; no cost, limit or verdict changed.
- **Shortened on 2026-12-26** (so that the results can be seen at a glance): a plain beginning, words explained once, what comes next, each study's result in everyday words, one row for each search by reading. Set-up, commands, settings and safety details moved to the new [manual](manual.md), "How it works" and the milestones to [architecture](architecture.md). A script compared both versions: every study row is still there with the same verdict and entry, and every link is there or on a page linked from it. No code changed.

## Seven directions for longer holds, and how much SPY (2026-12-24)

- **New sections** in [known approaches](known_approaches.md#seven-directions-for-longer-holds-2026-12-24), linked from the README: what was tested in each of the seven directions, why no new test is planned, and a table of how far $10,000 could fall with 100%, 80%, 60% and so on of it in SPY, and what it might become in ten years.
- **How it was made:** by reading, arithmetic and simulations on made-up numbers, then corrected by a skeptic. The figures of our own studies were checked against their entries. No backtest was run, no return was computed from real prices, nothing was registered.
- **One set of numbers:** the typical worst fall on $10,000 is now $3,300 in SPY alone and $1,900 with 60% SPY, over ten years. The older $3,800 and $2,300 were for 20 years.
- **Open decision:** the bearable loss in dollars, then the share of SPY ([roadmap](roadmap.md#needs-a-human-decision)). No trading limit changes.
- **Nothing to deploy.**

## Holding for months: the test and the verdict (2026-12-24)

- **New section** in [known approaches](known_approaches.md#holding-for-months-how-it-would-be-tested-and-what-can-be-shown): how a rule that holds for months would be tested, what it would have to earn, and why we don't search for one among single stocks now (our judgement; the category stays open). Checked by simulations on made-up numbers, then attacked by a skeptic.
- **New sum before any such study:** the gain that a source outside our data supports must give at least an even chance (our choice).
- **Contractual end values against Treasury bills,** searched the same day by reading, arithmetic and a count: none reaches an even chance, no study ([own ideas](own_ideas.md#known-end-values-against-treasury-bills)).
- **Not run:** a measurement of how much random shares swing around SPY was prepared and dropped, because we expect no result that would change the judgement. No real price was read, nothing was registered.
- **Nothing to deploy.**

## Weak signals together, and what going back does to the config (2026-12-24, evening)

- **Search:** can several of our weak rankings together pay for one trade? No idea came out of it; chance under 1%, a judgement ([own ideas](own_ideas.md#can-several-weak-signals-together-pay-for-one-trade)). Recorded figures and a simulation on made-up numbers only: no study, no trial. Reviewed by the skeptic: two texts corrected, conclusion holds.
- **Corrected** in SPEC §8.3 and in "A fairer comparison for promotion and demotion": the config isn't rolled back separately. It is part of the image, so a switch that is on only in the newer image is off after going back.
- **Nothing to deploy.**

## Entry check for new ideas (2026-12-24)

- **New section** at the top of the [ideas backlog](ideas_backlog.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24): how large a gain must be, for 14 kinds of trades, before a main test has an even chance. It counts the rule that the account must also earn money at 2x costs. Half of our best gain covers about 40 to 50% of the need at best.
- **Named in** the README (for people, and for AI agents before they propose anything) and in SPEC §8.3: passing the paper comparison means "not refuted". No gate, cost or limit changes.
- **Below the need:** no main test, and no backtest of a known effect or of another variant of a tested idea. An idea of our own without a source may be explored once, with conditions. No category is closed. The rule is our choice; exploration stays unlimited in SPEC §7.2.
- **Corrected while checking the figures:** the error of the three-session trades in large stocks is 7.9 bps by its entry, not 5.9, so the need is 26 bps, not 20.
- **The search behind it** rejected three ideas ([own ideas](own_ideas.md#short-trades-starting-from-what-a-test-can-show)). Arithmetic only: no study, no trial, no journal entry. Reviewed by a skeptic.
- **Nothing to deploy.** `agent/AGENT.md` should tell the research agent to do the check; that file is protected and not in git.

## An early warning for the computer's clock (2026-12-24): merged with PR #86 (running since: "Deployments")

- **Why:** the computer's clock runs about 3 seconds a day fast (2.9 to 3.3 s in each of the seven nights from 12-18 to 12-24, by the Windows event log), and Windows corrects it only once a night, between about 01:15 and 02:30. More than 5 seconds off, a sleeve halts at its start check until a person resumes it. One missed correction is enough. On 12-16 nothing was corrected, and the next night it was 3.9 s. Nothing warned before.
- **What it does:** beyond 3 seconds (`paper.warn_clock_drift_seconds`, which must be below the halt limit) a warning says what to do. It comes at most once a New York day for each kind of check (start check, 07:30, 19:00), also over restarts (`data/live/clock_warned.json`), so an early warning doesn't silence a later check.
- **When:** at 07:30 and 19:00 ET every day (`paper.clock_check_times`), and when a sleeve's start check passes with more than 3 seconds. At 07:30 and 19:00 a large difference is read twice, as a slow answer from Alpaca looks like a clock that is behind. Only the first sleeve's broker is asked, as all sleeves ask the same Alpaca. If it doesn't answer, that check is skipped with a line in the log, without an alert. After a start check Alpaca isn't asked again, so that no job waits for it: there a slow answer can cause a false alarm.
- **Found while building:** the halt limit is checked only when a sleeve starts, restarts, is resumed, tries again after a failed start, or gets another champion. A sleeve that is already running isn't halted by the clock, however far it is off; the warning still comes.
- **Unchanged:** the halt limit (5 s) and what it does, all orders and all risk limits.
- **Going back** needs no extra step: `configs/` is part of each image, so an older image brings its own `system.yaml` without the two options. [Runbook](runbook.md#the-computers-clock-is-off).

## The SPAC study dropped before its test (2026-12-24, night)

- **Result:** 100 trust values were compared with what was paid later. 8 were more than 0.3% too high, 5 are allowed; a second reader confirmed 6 of the 8. No quote or price of an event was fetched.
- **Decision: dropped, not falsified.** Without the interest that we add, about 0.29% a trade before costs is needed and about 0.15% expected. That would be about $5 to $18 a year on $1,000; even a hoped-for 0.2% after costs only $20 to $70. No step of the study is left; what would reopen the idea is in the [entry](research_journal/2026-12-23-spac-trust-value.md#decision-of-2026-12-24-dropped-before-the-test).
- **Cause:** in the five clear cases, the interest that we add to an older number. Less than that was paid, and we can't show why: it may not have reached the holders, or the number may already have been meant for the day of the vote. We found no sign that tells such cases apart. The values aren't too high on average.
- **Not changed:** script, reader and rules. A clearer rule for the comparison isn't allowed by the freeze, and it would have turned the failure into a pass.
- **The sample stays unseen,** and the filings are kept. `quotes` and `study` keep refusing without a change of the script, since no accepted result of the reading check stands in the entry.
- **Nothing to deploy.**

## Dividends that were never stored (2026-12-25): merged with PR #95 (running since: "Deployments")

- **The fault:** Alpaca filters its list of corporate actions by the day it processes them, for a dividend the pay date. We asked for the days wanted and then kept only rows whose ex-date also lay in them. So a daily request lost every dividend that is paid later: SPY's of 12-18 is paid on 01-29. HD's (ex 12-03) was in the answer of 12-17 and was thrown away. The days counted as fetched and were never asked for again.
- **How much was missing:** 613 rows for the 10,789 stored stocks, 126 of them for the 522 that are used daily (125 dividends, 1 merger). 4 of the 613 have an ex-date before the research cutoff of 2026-06-25, all dividends of stocks outside daily use; the research agent's copy knows 1 of these 4 stocks. Where a bulk download ended (12-01 and 12-15) the same happened to its last weeks. No split of a stock in daily use was missing: splits are processed within 5 days of the ex-date, nearly always on it. One stock dividend, counted as a split, was missing for a stock outside daily use.
- **What it did since 12-16:**
  - *Champion, one of three decisions:* on 12-16 it chose GILD, which had gone ex-dividend the day before and should have been left out for two sessions; CRM would have taken its place. The GILD order expired unfilled, so nothing was bought wrongly. The decisions of 12-21 and 12-24 choose the same ten stocks with the dividends. It held no stock into an ex-date whose dividend was missing. Paper trading began on the evening of 12-16, so no earlier decision exists. The lists stored on 12-17 and 12-18 were wrong too, but nothing was traded on them.
  - *`overnight_shadow`:* $69.68 of dividends missing on $100,000 (DIA $22.77 and SPY $30.37 on 12-18, QQQ $16.54 on 12-21). It is calculated anew every evening, so its past figures rise with the first evening job after the repair (Mon 2026-12-28).
  - *Other shadows:* `month_end_switch_shadow` compares SPY with TLT over the month, and both lacked December's dividend; it has bought once, SPY on 12-23, and held it over no ex-date. `reversal_volrank80_shadow` and `weakest_funds_shadow` have no fill yet.
  - *Model shadows and the model sleeve:* their inputs are adjusted with the stored dividends, so those of recent sessions were slightly wrong. A comparison on copies with the repaired file was unequal: 44 of 132 stocks have another adjustment factor, and predictions move by at most 0.00005. By the reading's own rule the repair breaks it, so the [entry](research_journal/2026-12-23-model-shadows-reading.md) is closed and both shadows are stopped (PR #97), deployed together with this. The model sleeve has not traded.
  - *Evening replay of the champion:* it bought the same stocks on 12-22 and missed no dividend. The dashboard shows the shadows' figures, so it is wrong by the same amounts.
- **The fix:** requests reach 1,100 days ahead and 10 back. Measured on 7,114 dividends processed since June: 5 days before to 1,041 days after the ex-date, half within 15, 99% within 75 (chosen by process date, so late payments are in it; payments still to come only if already listed. When Alpaca first lists an entry was not measured). The last 30 days are asked for again, at most every 4 hours: Alpaca promises no time for its entries, and one reverse split moved from 12-04 to 12-17 under the same id. Rows are added or replaced, by the same id or by their successor under a new one, never just removed. If such a repeat fails, trading goes on with the stored actions, the next try comes after 30 minutes at the earliest, and the runner warns once a day. Nothing is stored before its ex-date ([SPEC §3.4](SPEC.md)).
- **Cost:** 9 requests and about 2 seconds for the 522 stocks at the first request of a day (about 6 before, by calculation), and the same at most once more every 4 hours. Polls in between ask nothing.
- **Repair:** `wf data recheck-actions` ([runbook](runbook.md#deploy-the-late-corporate-actions-once)). Tried on copies: 111 requests, 609 rows added from 07-02 on, all old rows unchanged, nothing changed up to the cutoff, a second run added none. **Done on the real data on 2026-12-25, 14:03 ET,** with the same 609 rows ("Deployments"). The 4 older rows are left out on purpose, so that no backtest changes; backtests that hold these stocks go on without those four dividends. One dividend amount and the moved split stay as stored; both belong to stocks outside daily use.
- **What replays see now:** the added rows, which the live run didn't have. `data/actions/changes.jsonl` lists them with the time. Stored decisions and signals stay as they were.
- **Known limits:** an action processed more than 1,100 days after its ex-date is still missed. Among those processed since June, no dividend was that late, but at least one reorganization was (3,113 days). An entry that changes after 30 days is noticed only if its id comes back in a later answer. An entry that Alpaca withdraws stays stored, noted as gone in `changes.jsonl`: an incomplete answer must not remove a split. A moved split counts at its old date until the new one has come. If an incomplete answer brings a new split with the same ratio, it replaces the old one, which comes back with the next complete answer within the 30 days. Three splits are already stored twice under two ids, 1 to 26 days apart, while the price moved only once (2016 and two in 2019); the repair doesn't touch them. None was ever in the top 100, one is in the list of small companies. A fourth pair, in 2026, is two real splits. Two services that write at the same moment can still lose rows, as before; the next request within 30 days brings them back.

## Dividends that Alpaca lists wrongly (2026-12-25): merged with PR #98 (running since: "Deployments")

Splits that were listed twice were already counted once. Dividends weren't. Corrected when actions are read; `data/actions/actions.parquet` stays as Alpaca sent it.

**All counts here are from before the repair of 2026-12-25** ("Dividends that were never stored"), which adds 609 rows. With them, counted on the repaired file, there is one more of each kind: 155 rows of 67 stocks instead of 154, and 100 share ratios of 42 stocks instead of 99. Both new ones are from December 2026 and of stocks that were never in the top 100, so no figure below on past results changes.

- **The same dividend twice:** 154 rows of 67 stocks have the same stock, ex-date, amount and label as another under a second or third id. In 7 of them the amounts differ only by a rounding (less than 0.01%, such as $1.032329 and $1.0323297). For these seven, each 0.4 to 1.7% of the price, the price is too noisy to decide; one or more could be a real second instalment. Where the payment is large enough to see, the price falls by about one payment, not two (0.84 of one, SE 0.02). So such a row counts once. Six of the 154 are real second payments and come back through the private file.
- **The share ratio as dollars:** 99 stock dividends of 42 stocks (2020 to 2026) also stand there as cash: a 5% stock dividend, ratio 1.05, as $1.05. We applied both. **This rule rests on a measurement, not on a source for each case:** in the 32 cases with a price above $3 of stocks that were ever in one of our lists, the fall beyond the stock dividend holds -0.01 (SE 0.04) of that cash. Three were compared with the companies' announcements, and all three were paid in shares: PHG 2023 (1 for 22.3906, ratio 1.04466) and 2024 (1 for 29.2684, ratio 1.03417), ITUB 2025 (1 for 10). The rule applies only if the amount equals the ratio of that day's stock dividend to 0.0001. A cash dividend of another amount on the same day stays.
  Cases outside the reserve: TR 5, METCB 6, CLAR 2, PHG 2, SBS 2, and one each of AMC, CYN, GNTY, ITUB, MDC, SUM and ZYXI. The other 75 belong to 30 stocks that are reserved or have no half yet, so they aren't named.
- **Single corrections with a source** (new file `configs/dividend_corrections.yaml`: all that was paid on a day):
  - *XLF 2016-09-19:* Alpaca's $0.139146 is the number of XLRE shares paid for each share. They were worth $4.44356. The price went from $23.63 to $19.31: with the old number an adjusted loss of 17.8% that day, now a gain of 0.6%.
  - *XLF 2016-03-18:* one payment, listed three times under two labels. Alpaca's amount ($0.123) is kept, though it is probably too high: by the scale of the only list we could read it was about $0.10. No source states that amount, and the difference is 0.1% of the price.
  - *CG 2017-09-13:* $25 that was never paid. The company issued preferred units at $25 that day.
  - *QRTEA 2021-02-26 and 2024-12-02:* $2.00 each that the common share never got. It is the quarterly dividend of the 8% preferred stock, by the company's announcements.
  - *Reserved companies* (6 stocks, in the private file): 7 days with two real payments of the same amount and label, 3 single payments listed under two labels, 3 days with wrong amounts.
- **Two labels** (such as "special" beside the regular dividend) count as two payments unless a source says otherwise. 16 such pairs on 15 days are left, two of them proven to be two payments. A few others are probably one; none is of a core fund or of a stock while in the top 100. Some more pairs have one label and amounts 0.2 to 1% apart. Both count, and that is probably right: on these days the price fell by about all listed payments together, and at least one such pair is a foreign company's two instalments, converted at different exchange rates. The other side of it: if Alpaca corrects the amount of only one of two doubled ids, both count again, and no new warning comes.
- **Search for more errors like XLF's:** 37,141 ex-dates of the core funds and of stocks while in the top 100 or the broad list. In 101 the price moved by more than 5% of itself away from what the dividend explains, at the open and at the close, after taking off SPY's move. Core funds 2 (XLF and a bond fund in April 2020), top 100 2, broad list 97. Two of these moves are splits that are already in our table, six are days that are corrected above. Most others look like market crashes or company news; they weren't looked up one by one. At least two are left uncorrected. QRTEA 2020-09-15 paid $1.50 and 0.03 preferred shares, and Alpaca lists $1.50 and $1.03; we found no source for the value of the preferred shares. On 2022-09-30 a stock's price did not fall by its $2.00 special dividend, which was listed just before a merger closed; not looked into. Others may be hidden among the rest.
- **What it changes in our results** (by arithmetic from the stored trades; nothing was rerun, and changed signals aren't in it):
  - *Market-neutral reversal:* it was short XLF on 2016-09-19 and never paid the $4.44. Its +18% should be about +16%, its Sharpe about 0.18 instead of 0.20, its drawdown about -21.5% instead of -20.8%. **An estimate. The verdict (failed) stays.**
  - *All other stored runs* whose trades have a day of purchase and sale (about 300): at most 4 bps over the whole run, most 0. Four of them are runs of a 30-minute model that holds nothing overnight. **Not covered by this count:** 32 runs of studies with their own scripts, which store no such trades, and 45 early model runs without stored trades. For five of those studies (insider purchases, the same at real costs, buybacks, expected dates, frequent stock rules) a review compared the stored events with the corrected days: at most 0.2 bps on an average trade (QRTEA's two days weren't in it). The small-company model, the fund rules that use our prices (weak close, 6 bps at most) and the early daily models were not checked one by one.
  - *Studies of mid caps and small caps:* 18 share ratios fall into months in which the stock was in one of these lists, 2 in mid and 16 in small, mostly 1 to 2% too much return once, at most 22%. Holding the whole list with equal weights, that is less than 0.5 bps in all for mid caps and about 6 bps for small caps; the doubled dividends add about 5 and 8, and QRTEA's of 2021 about 2 for small caps. Only one is in a stored run, short-term momentum in mid caps, with 1.5 bps. No verdict changes.
  - *The champion's demotion reference* (run `20261224-232633-8982885f`) was made before this correction and isn't rerun. The two doubled dividends of stocks while in the top 100 (GE 2021-06-25 and a reserved company's) could have given it at most about 5 bps once. Its stored trades show that it held neither on that day, so it got nothing from them. What it would have chosen with corrected signals isn't known.
- **The switch on 2027-01-02 isn't affected** (*since 2026-12-27* moved to 2027-01-16, and open again since that evening)**:** the desk reads the reference's stored daily results and compares strategy, parameters and author. No gate compares a run's data hash with today's data.
- **`wf reproduce`:** new runs record that wrong dividends were left out. A run without this mark is repeated as it was, with them, so this correction alone doesn't make it differ. A new run of the same strategy gets another data hash if one of its stocks has such a row, held or not.
- **From now on:** a wrong dividend with an ex-date in the last 30 days gives the warning `dividend counted once or not at all`, but only for stocks that the runner asks for. For all others it stands only in the log of the process that fetched it. A new real pair is counted once until someone adds it with a source, so the private file must be looked through before a study of mid or small caps uses days after 2026-12-25.
- **Known limits:** the warning comes once a process, so again after each restart of the runner, until the day is in the table or 30 days old. An added dividend and a correction for the same day are an error, as both would be paid: research stops, the services use the correction and warn.
- **Tables that are already built stay as they are:** `data/features` keeps the features made with the old dividends until `rebuild`. Stocks that are added later get corrected values beside them.
- **Paper trading:** none of the stocks in today's top 100 has such a row since October 2025.
- **Before the deployment:** the private file for reserved companies, `data/reserve/dividend_corrections.yaml`, must be in place before the pull (done on this computer on 2026-12-25; [runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once)). The versions that ran before 5b18c82 don't read it. The daily backup covers the folder once it is switched on; until then the only copies are on this computer.
- **What code frozen on 2026-12-25 can still read:** the reading of January 2028 runs version c2de7bd on the files in `data/`. That is why the corrections have files of their own: the form of the added actions doesn't change until 2028-01-10, and a test holds it. That version also reads `actions.parquet` (same columns) and the manifest (same tables) as the late corporate actions write them, tried on a small copy. It doesn't know `changes.jsonl` or the new file. So it still counts wrong dividends as Alpaca lists them, but sees the repaired rows.

## Small follow-ups (2026-12-25): merged with PR #94 (running since: "Deployments")

No order, limit or halt changes. The first two points needed a new runner.

- **Clock warning after a change of champion:** it now comes after the registry's entry, not before. For a demotion, a crash during that alert could have cost the entry. A smaller gap stays: the alert `champion changed` and the start of the new strategy still come before a demotion's entry. A promotion was recorded first already.
- **Alert `demoted, but not in the registry`:** its text now says that the demotion holds and what to do. Before, only the runbook did.
- **`wf reproduce`:** if a result differs, the line that says so now names the recorded commit and the one it was repeated with. In the services' containers the second one is `unknown`, because they have no git; for the same reason it doesn't list the commits in between. It names `cash_in_lieu` as the first difference in the fills if the data is the same, the stored fills have none and equal the new ones (time, stock, side, number, price) up to the first such payment. If the data is the same but the stored fills are missing, it says that the reason can't be named. Paths that Windows stored work in the containers too. Later differences can have other causes too. Tested on made-up runs, not on the 12 real ones.
- **SPEC §3.3:** raising the system's costs also marks older runs `NOT ALLOWED`. This was so already, and a test now holds it.
- **Tests for `joint_fall`:** minute bars, a half day as the day of the purchase and of the sale, and `vwap` in the lookahead test within a day.

## The two model shadows are stopped, one calculation in 2028 instead (2026-12-25): merged with PR #97 (running since: "Deployments")

- **Why:** some dividends were never stored. Repairing them changes both models' predictions (at most 0.00005), and by the [reading's own rule](research_journal/2026-12-23-model-shadows-reading.md) a repair of our error breaks it. So it counts as decayed, without a figure.
- **What replaces it:** a [second reading](research_journal/2026-12-25-model-shadows-second-reading.md), one run on 2028-01-10 with frozen code, models and image over the 252 sessions from 2026-12-29. Its script reproduced the rows that the evening job of 2026-12-24 stored, to the last bit; it refuses to run early. The whole run takes up to about 5.5 hours (extrapolated from five sessions).
- **Config:** `paper.model_shadows` and `retrain.configs` are empty, so two of the six places for shadows are free. `model_sleeve` stays as it is: it names the same 15-minute version, but nothing of the shadow's job.
- **The retrainer with nothing to retrain** used to stop with an error, and with it the nightly refresh, the agent's snapshot, the merge and the backup. Now it runs on without the retraining job.
- **Backup:** both model folders stand in `backup.weekly`, since no shadow names them any more.
- **Minute bars until 2028:** `model_sleeve` fetches the same ones before every open. A test fails if that ends.
- **Deployment:** on 2026-12-25, new retrainer (14:01 ET) and runner (14:02), together with the repair of the dividends (14:03). The entry's limits were the repair before Monday's open and the new runner before Tuesday's, so the 252 sessions start on 2026-12-29 as planned.
- **The image is saved as a file** since 2026-12-25, on this computer only, like the folder it is in ([runbook](runbook.md#the-model-reading-in-january-2028-what-to-keep)). `docker load` of it gave the image `f98d5e20…` the same day, but here, where it was still present, so not on an empty Docker. *Not done:* a copy on a second disk.

## Prices after a restore (2026-12-25): merged with PR #96 (running since: "Deployments")

- **Fault:** the backup holds the list of fetched prices (`data/manifest.sqlite`), but not the prices. On an empty disk the program believed the list and downloaded nothing old. No restore was ever done, so nothing happened.
- **Tried on made-up data** (15 stocks, daily reversal): reading offline gave an empty table without an error. On the evening of the backup's own day the decision was refused (`no bars`). From the next day on it went through, because that day's bar was fetched: for three sessions the strategy bought the one stock that was new to the list, instead of five; from the fourth on its picks were right again, but an older split stayed unknown. No guard stopped it: the check for missing bars looks only at the day of the decision. The `STOP` file of the restore holds orders back only until a person resumes.
- **Fix:** if the list names stored files of one kind and none are there, the program refuses to use them. Commands that need prices stop with an error. The runner and the collector send a critical alert at their start (`stored prices are missing`) and go on running, the runner for stops, loss limits and `paper flatten`. In the retrainer the job that needs the prices fails, with its usual warning. It looks six times within 10 seconds first. In a test with the sleeves' own data code the decision of the next day was refused.
- **A person clears the list:** `wf data forget-lost` shows what is gone, `--write` removes it after saving a copy. After that everything was fetched again and equalled the old data. A first version cleared the list by itself; the review found that a folder away for a moment was enough for that, so it was dropped.
- **The research agent's data:** the nightly copy would have been emptied without an error. It now stays as it is.
- **Files that come back or go while a service runs** (code review): copying back one of three stocks had been enough to go on, with 11, 1 and 1 days of prices in a trial. Now every file on the list must be there. And if a whole kind of prices goes while a service runs, the next download refuses; before, its new files hid the loss, also after a restart. If the file of the corporate actions goes, already the next reading refuses, and so does a request that is running.
- **Not noticed:** data lost in part, for example after an interrupted copy, or old prices beside a newer list. A service that needs no new prices from Alpaca doesn't notice either that price files went meanwhile.
- **Runbook:** prices now come before the start of the runner, not at the very end; new are the time it takes and what stays lost ([restore](runbook.md#restore-after-a-lost-disk)).
- **Backup:** once it is switched on, the daily one also holds `data/actions/changes.jsonl`, the list of late corporate actions, which can't be fetched again.
- **Deployed on 2026-12-26** together with the corrected dividends, by the [runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once); no order or limit changed. Between the build and the first start `data forget-lost`, without `--write`, had to say `nothing to forget`, and did. If it names a kind of prices whose folder was once deleted on purpose, commands that need prices would refuse, and the runner and the collector would alert at every start, until `--write` has removed it from the list. Two new settings, `data.lost_files_looks` and `data.lost_files_look_seconds`, and the new entry of the backup change the config's hash.
- **Dry run of this deployment, 2026-12-25** (15:14 to 15:28 ET, version 6b4fd98 with both changes, on copies, in containers without network and keys; nothing was deployed):
  - *Replays, d64d2cb against the new version:* fills, equity, orders and rejections of all eight (four sleeves, four strategy shadows) identical through 2026-12-24. They cover only the few days since each began, and four of them have no fills.
  - *Lost prices:* `forget-lost` found `nothing to forget`, also in the research agent's data. The check at a start takes 0.1 seconds. After files were put back, the first job that uses them can wait once: about 51 seconds for the IEX minute bars, 20 for the SIP daily bars.
  - *Dividends:* 155 repeated rows and 100 share ratios left out, as counted above. `reserve check` passed, and the research agent's data opened without the private file.
  - *Going back:* d64d2cb opened the copy that the new version had used.
  - *Not tried:* the real start of the services, the agent's image, the nightly copy for the agent, and how the new version behaves without the private file (only the tests of PR #98 cover that).

## Warning if the champion changed unnoticed (2026-12-25): merged with PR #104 (running since: "Deployments")

- **Before:** a promotion or demotion sends `champion changed`. Three other changes said nothing: an edited `champion.yaml` or another `strategy_config` for the champion's sleeve, changed content of the champion's config under the same name, and a crash between saving a new champion and its alert.
- **Now:** at each start the runner compares the champion's name, config path and version with `data/live/champion_seen.json` and sends the critical alert `champion differs from the last start` once, with old, new, since when, and the file that sets it ([runbook](runbook.md#what-to-do-at-a-critical-alert)). A promotion or demotion updates the record after its own alert, so it isn't reported twice.
- **What it can't do:** it stops nothing and decides nothing. A failure of the check is a line in the log; the start goes on. The first start records silently, and so does one that finds a damaged record.
- **Critical, not a warning,** because it is said only once: after a power cut the runner can start before the internet is back, and only critical alerts are sent again if they didn't arrive. A slow Discord delays the start by this one message, like the start's other alerts.
- **A crash between an alert and its record** reports the change twice, never not at all.
- **After a crash in the middle of a change,** or an edit by hand, the new strategy could also start with the old one's saved notes (`strategy_state.pkl`). That was so before; the next section closes it.
- **Not noticed:** changed code of a strategy (the version is a hash of its config), an edited `since` or `previous` in `champion.yaml` (from `since` on the champion is judged), and an edit while the runner runs, until its next start. Until then the sleeve trades the old strategy, but the evening review already judges by the edited file; that was so before and isn't changed here. After a restore from a backup the record is as old as the champion file, so an older champion that comes back isn't reported.
- **The version** also changes after a deployment that touched the strategy's config or the form of all run configs. The alert says so.
- **Other programs:** the file is in the daily backup with the rest of `data/live` (once the backup is on). No other program reads it, nor does c2de7bd, the version kept for January 2028: in the main folder of `data/live` it opens only files that it knows by name (looked up in its code, not run).
- **Deployed on 2026-12-26** together with the corrected dividends and the check for lost prices, by the [runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once). The dry run of 2026-12-25 was made without this change and was repeated on 2026-12-26. An older version ignores the file. If the champion changes while an older one runs, the first start of a newer one reports it once more.

## Saved variables of another strategy (2026-12-25): merged with PR #107 (running since: "Deployments")

- **Fault, confirmed by a test that failed first:** a sleeve's saved variables (`strategy_state.pkl`) didn't say whose they are, and a change of champion set them aside only near its end. After a crash before that, or another strategy written into a config by hand, the new strategy loaded the old one's variables. A last rebalance that isn't its own can delay its first decision. It isn't known to have happened.
- **Now** the file ends with a mark: name, code, version and settings of the strategy, and the bar it decided last. If the variables belong to another strategy, nothing is loaded. At the next decision the file is renamed (never over an earlier one), just before the new variables take its place, and the critical alert `saved state of another strategy not used` is sent once the orders are stored ([runbook](runbook.md#what-to-do-at-a-critical-alert)). The bar that the old strategy had decided isn't decided again.
- **A changed version of the same strategy** (same name and code, other parameters) keeps its variables, as before. They say since when the account holds something and what is planned. Without them the strategy would trade at once, outside its rhythm (extra orders), or forget planned sales (missing orders). The same settings under a new name count as the same strategy too. The same name with other code doesn't.
- **Files without a mark**, all of today's, load as before, so the first start after the deployment changes nothing. The protection begins, for each sleeve, with the first decision saved by the new version: for a daily sleeve the first evening, 16:20.
- **Going back works:** the mark stands behind the pickle, which older versions don't read. The driver code of d64d2cb and c2de7bd read files of the new version for the strategies of all four sleeves (`xs_reversal`, `orb`, `muni_new_year`, `live_model`; from copies of their real files, on Windows). When they save, the mark is gone, and the new version later loads that file as unmarked.
- **Critical, not a warning,** because it is said only once: only critical alerts are sent again if Discord or Telegram can't be reached. After a crash before the new variables are saved, the old file is still in place, and the next try finds and tells the same.
- **Failures:** a mark that can't be read counts as none. If the file can't be renamed, the new variables replace it, and the alert says so.
- **Older fault, not changed here:** a sleeve's file also brings back settings, for example the model of `live_model`. *Corrected 2026-12-26:* this entry said that no sleeve is affected. That was wrong: "Settings that came back from the saved state" below. Until that correction runs: before an edit of `model_version`, or of a gated strategy's settings, stop the runner after the close and rename the sleeve's `strategy_state.pkl`.
- **Deployed on 2026-12-26** together with the three changes before it, by the [runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once). The dry run of 2026-12-25 doesn't cover it; in the one of 2026-12-26 both versions worked with the sleeves' files (next section). No change to limits, promotion rules or the orders of a strategy that stays.

## Buying power counted open purchases twice (2026-12-26): merged with PR #118 (running since: "Deployments")

- **This loosens a protected check, in favour of our own paper orders.** An agent built it and agents checked it; no person has reviewed it. No limit's value changes. Live trading stays off, but it would use the same check, so a person should read this change before any real money.
- **Fault:** the risk check compared Alpaca's `buying_power` with the new purchase plus all our open ones. By its page on orders, Alpaca's figure is [already reduced](https://docs.alpaca.markets/us/docs/orders-at-alpaca) by open purchases, so they counted twice. In all versions before 5b18c82.
- **What it would have done:** the week account has $1,000 of buying power and multiplier 1 (asked on 2026-12-26). On a copy of its order book, with a simulated broker that counts as that page says, 13 of the 25 purchases of Mon 2026-12-28 go out and 12 are cancelled, although all 25 together need only $957.10 at their limits. The strategy orders missing funds again at the next two closes, for 12-29 and 12-30; by our arithmetic about two would still be missing in the end. So it would have been with d64d2cb, the version that ran until 2026-12-26, and with 7e0978c too. The champion isn't affected at 2x or 4x.
- **Not seen before,** because the simulated broker didn't reduce its figure. It does now, and with the old check the new test of the basket and the existing one of a whole New Year fail.
- **Now** only purchases without an answer from Alpaca are added. A confirmed one (accepted, partly filled, cancel under way) is in Alpaca's figure by that page, and so is one placed by hand on the website. One without an answer may be in it or not: it is counted, so at worst purchases are missing. If the figure is late after an acceptance, an order too many goes out, and we expect Alpaca to refuse it (not tried). The gross limit still counts every open purchase of ours, at the last price. For the week account it is 97% and limits lie at most 1% higher, so its purchases stay below the $1,000 in any case. A sleeve with a gross limit of 100% could order a few percent more than its cash if Alpaca's figure doesn't fall.
- **Purchases that wait for the sales** (`buy_after_sells`, off): the same check, each minute, with Alpaca's figure of that minute. A sale adds to it only once it has filled.
- **Not certain until 2026-12-28, now settled for paper accounts:** Alpaca takes open purchases off. Its figure fell with each one, at multiplier 1 and on the champion's account ([figures](#the-first-session-with-5b18c82-2026-12-28)). A real account hasn't been tried. Before that, Alpaca's pages contradicted each other for multiplier 1. The one on orders says that open purchases reduce the figure; the one on [the account](https://docs.alpaca.markets/us/docs/account-plans) says `buying_power = cash`. If it didn't take open purchases off, all 25 would go out as well; both are tested. The new event `sending` stores the figure read before each order and showed it. It is written after the order, and an error in writing it stops no order.
- **Deployed on 2026-12-26** together with the four changes before it, by the [runbook](runbook.md#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once).
- **Dry run of that deployment, 2026-12-26** (02:31 to 02:45 ET, version 5b18c82, on copies of the state of 2026-12-25, 18:15, in containers without network and with invented keys; the deployment itself came later that day):
  - In code and configs the images differ from those of 7e0978c only in the three changed files.
  - The orders waiting for Monday, sent to a simulated broker that takes open purchases off the buying power: the new version sends all 25 purchases of the municipal sleeve, d64d2cb 13. The champion's 8 sales and 2 purchases go out with both; its other 8 purchases are refused by the gross limit, also with both. All of it took 1.2 s, without Alpaca's answering time.
  - Replays of the eight sleeves and shadows through 2026-12-24, and a simulated Monday from 09:35 to 12:00 with the evening decision: identical to d64d2cb.
  - Going back: d64d2cb went on for five simulated sessions with the new version's files, with the same orders and positions as the new version, and its status, daily review and dashboard read an order book with the new event.
  - Not tried: Alpaca and Discord, the evening jobs and an agent's run.

## Settings that came back from the saved state (2026-12-26): merged with PR #114, not deployed

- **Fault, confirmed by tests that failed first:** a sleeve's saved variables (`strategy_state.pkl`) also hold what comes from the settings, and loading them put the old values over the new ones. `live_model` got back its model, its version, its feature set and its costs. A `gated_` strategy got back its gate and its inner strategy, with the old parameters and the old list of stocks.
- **An ordinary change of model triggers it, and one did:** the model sleeve's config followed the latest `ridge_15m_lean`, from 2026-12-21 on `ridge_15m_lean-20261221-010552-15cc7844`, and names that version since 2026-12-22. Its file of 2026-12-24 still holds `ridge_15m_lean-20261216-110235-2b980b63`. **Nothing was traded wrongly:** the `model.pkl` of both versions is the same to the byte, and costs and holding time are the same. With another model the sleeve would have gone on with the old one, without a word.
- **A gated strategy on a sleeve wouldn't even need an edit:** it would have kept the stock list and the excluded stocks of its first day. None is on a sleeve, but `reversal_volrank80_shadow` could be promoted to one. The shadows themselves are replays and don't use this file.
- **Fix:** only the loading changed. Each strategy names what its settings rebuild (`rebuilt`), and that isn't taken from the file. What it remembers still is: entries, the last rebalance, counters. An inner strategy is handled the same way; one of another kind stays as built.
- **What is saved is unchanged,** so going back needs nothing. An older version still has the fault.
- **Tried on copies** of the four sleeves' files of 2026-12-24, with made-up prices, on Windows, with the source of d64d2cb, 7e0978c and this version: the same orders from all three, and the same variables apart from the model's version name and the order of its 50 features, which are looked up by name. Files saved by this version were read by both older ones, and theirs by this one, again with the same orders. The strategies of the four shadows, replayed on made-up prices with 7e0978c and this version, gave the same fills.
- **Still not covered** (no sleeve uses them): the number of kept tranches in `close_book` strategies and `xs_reversal_staggered` after an edit of `hold_sessions`, and the month's choice that `month_end_switch` has already made, after an edit of its two funds. Neither can be reached without an edit of the config: a promotion starts with a new file, and `buy_after_sells` is an option of the sleeve, not of the strategy.
- **To deploy:** a new runner, no other step. It is not in 5b18c82.

## Five faults of a fresh review (2026-12-26): merged with PR #119, not deployed

A new reviewer read the combined code and showed five faults with made-up data. Each was checked again before anything was changed: four are fixed here, the fifth in the next section. **No stored result and no paper order of today changes** (107 of the 382 stored runs, of models, options and single studies, keep no fills, so their trade lists can't be checked). Agents wrote and checked this; no person has reviewed it, although four of the files are protected. Not in 5b18c82; images built from `main` contain it.

- **A corrected split or dividend stayed beside its successor, for good.** It was replaced only if the successor was new in the very answer in which the old one was missing. If one answer listed both, both stayed: a 1:10 reverse split counted twice, adjusted prices 10 times too high, and an account of $100,000 with $10,000 in the stock falls to $91,000 although nothing happened.
  - *Now:* the old one goes once it is missing in two answers in a row that list the successor, at least two hours apart (half of `data.actions_recheck_hours`), with the warning `corporate action replaced` and a line in `changes.jsonl`. A split's successor has the same ratio and is at most 30 days away; a dividend's has the same ex-date and label and another amount. `data/actions/missing.json` remembers the first of the two answers, also over a restart, for a week; older versions ignore it. If a process without alerts notices it (retrainer, commands), `data/actions/untold.jsonl` keeps the warning until the runner's next request.
  - *Real repeats:* one incomplete answer takes nothing out. If two in a row leave out the same real payment, it goes, with the warning, and returns when it is listed again within the 30 days. In the 859 rows of the last 30 days this could concern 26, all dividends: 12 days of 12 stocks on which two or three different amounts stand under the same label. Probably most of them are real payments (not checked). A wrong removal takes that payment out of adjusted prices and backtests; after the 30 days nothing brings it back but a person.
  - *A dividend moved to another day under a new id* is only reported (`dividend listed on another day`), because a fund can pay the same amount again.
  - *On a copy of the real file* (117,741 rows, 8,066 stocks), four rounds of requests that answer what is stored left it the same to the byte. `changes.jsonl` shows no such case so far. The three pairs of splits stored twice since 2016 and 2019 stay: they are outside the 30 days.
  - *Still open:* an entry whose ex-date leaves the 30 days before the second answer stays. A successor that is new replaces a dividend of the same day at once, as before, even if the label differs.
- **The trade list applied a split before the settlement of an ended ticker** (`round_trips`); the account itself was right. In the example a trade without profit showed +$5,000 or -$9,000. Now the old shares are settled first. *Touched:* nothing. Four tickers in our data have a split on that day. Of the 275 stored runs with fills none ever traded one of them, and the trade lists of the 62 runs with a settled ticker come out the same with the old and the new code.
- **A dividend at or above the last price** was paid by the engine but left out of the adjusted prices. A run with a long hold now stops with an error if it holds such a stock on that day. Ordinary runs go on as before. *Touched:* nothing, as no stored run has a long hold.
- **A split and a dividend on one day: `events/opening.py` stays as it is.** The review wanted the dividend per old share, as the engine counts it. We have 56 such days, 51 of them with prices. In only one of these do the two readings differ by more than 0.5% of the price, so the other 50 say nothing about which is right. **That one case (FSK, 2020-06-16, reverse split 1:4) doesn't decide it either: Alpaca lists the same payment twice,** as $0.15 for each old share and as $0.60 for each new one. The company [declared $0.15](https://fskkrcapitalcorp.gcs-web.com/news-releases/news-release-details/fsk-announces-first-quarter-2020-results-250-million-unsecured) before the split (read only in a search result, as the page refuses programs), and a [dividend list](https://equibles.com/stocks/fsk/dividends) in today's shares shows one payment of $0.60. The labels are the same and the amounts differ, so `mislisted` keeps both. All our code adds them up to $0.75: the engine and the adjusted prices take that for each old share, **five times too much**, and the opening gap for each new share, a quarter too much. With the right amount the open is 2.0% above the expected price; with the engine's it is 20% above. No stored run held the stock into that day. Whether the false price jump of that day changed a signal in a run wasn't checked.
  - *Done later the same day:* see the next section.
  - *Not done here, belongs together:* a row in `configs/dividend_corrections.yaml` with `paid: [0.15]` (that file counts dollars for each old share), and `(close - dividend) / ratio` in `opening.py`, as the review wanted. The row alone would leave the opening gap of that day 2.8 points off. Alpaca's pages that we read don't say which share an amount refers to.
- **The alert `saved state of another strategy not used` could get lost** if the runner stopped between two renames. The old file is now copied first and then replaced in one step, so after a stop it is still there and the next try tells the same. *Left:* a stop after that step and before the alert still loses the alert; the copy in the sleeve's folder and the log remain.
- **To deploy:** a new runner, collector and retrainer, no other step. Not deployed.

## One dividend listed for old and for new shares (2026-12-26): merged with PR #128, not deployed

FSK on 2020-06-16, the open point of the section above. Agents wrote and checked this; no person has reviewed it, although two of the files are protected (`corporate_actions.py`, `dividend_corrections.yaml`). **Not in the running version, 5b18c82.**

- **Source, read by us:** the company's [release of 2020-06-05](https://www.prnewswire.com/news-releases/fs-kkr-capital-corp-announces-further-detail-on-expected-reverse-stock-split-301071503.html) names both amounts. It had declared $0.15; because of the reverse split 1:4 the payment of July 2 "will instead be $0.60 per share". So it was one payment. The release is an announcement made before the payment. It gives the record date (June 17), not the ex-date; that is Alpaca's, and a [dividend list](https://equibles.com/stocks/fsk/dividends) has the same.
- **Correction:** `configs/dividend_corrections.yaml` has the day with $0.15 for each old share, evidence `proven`.
- **`events/opening.py`** now takes the dividend off before the split, as the engine does: `(close - dividend) / ratio`. With both, the price expected that morning is $16.20 and the open is 2.0% above it (before: $13.80 in the engine, 20%).
- **In general:** on the day of a split (or a stock dividend), an amount that equals another one of the same label divided by the split's ratio (to 0.5%) no longer counts, and the runner says so if it is new (`dividend counted once or not at all`). The version of the rule in a run's record is now 2026-12-26. `wf reproduce` only looks whether there is one: a run recorded with the rule of 2026-12-25 is repeated with the new one, which matters only for a day like this.
  - In the 117,741 stored rows it leaves out one more row than before: FSK's $0.60. That is one case in the 56 days with a split and a dividend, and 51 of these are stock dividends, only 5 reverse splits. So how often the rule would be wrong is hardly known. If two real payments ever stand in that ratio, one is missing until a person enters both.
  - It can't notice a payment that is listed only for new shares. Nor a pair whose amounts were rounded to whole cents after a forward split ($0.10 and $0.03 at 3:1): both still count, and no alert says so. A wider tolerance would drop real payments.
- **Stored backtests with orders (275 with a configuration): nothing changes.** Only the band `small` ever contained FSK, from 2021-11-01 on, 348 sessions after the jump. Recomputed on a copy, returns over 1 to 348 sessions differ on no day on which it was a member. The six runs with that band look back 3 sessions, or at the reaction to results; four of them traded FSK, from 2024 on.
- **One closed study was touched, by very little:** the small-cap model (`2026-12-23-ml-small-caps`) also looks at the same month one to three years back. In 10 of its 1,650,100 rows (FSK, 2022-06-01 to 2022-06-14) this one of 31 inputs was 4 to 5 points too high. The model wasn't fitted again; it failed eight of nine conditions.
- **Other studies without a stored configuration:** FSK stands in the tables of two, insider purchases and the frequent stock rules, first on 2021-11-22. Their prices look back 60 sessions at most. Studies that keep no table for each stock weren't checked.
- **The stored opening scan** (479,690 rows) has none of the 56 days, so the new formula changes none of its rows.
- **To deploy:** new images, no other step.

## Eight dividends that were not paid as listed (2026-12-26): merged with PR #131, not deployed

Found in a search through the half open to research. Agents wrote and checked this; no person has reviewed it, although `configs/dividend_corrections.yaml` is protected. **Not in the running version, 5b18c82.**

- **New rows in `configs/dividend_corrections.yaml`,** each with a page that we opened:
  - *Cancelled or put off in spring 2020:* LYG 2020-04-16, AEG 2020-05-19, IHG 2020-04-02, OSW 2020-04-08, MFGP 2020-04-13. OSW's was still owed at the end of 2022 (search summary of its filing, not opened).
  - *Paid in shares that are also listed as a stock dividend:* METCB 2025-09-05 and 2025-12-05. A holder got the payment twice.
  - *Wrong amount beside the right one:* GLPI 2020-05-12, $0.60 ($0.12 in cash and $0.48 in shares, counted at their value), not also $1.48.
- **Stored rows:** exactly these eight payments no longer count (107,095 dividends read before, 107,087 after). The stored file stays as it is.
- **The rule for wrong dividends and its version (2026-12-26) stay the same.** A run records the rows by hand it used, so `wf reproduce` repeats older runs without them.
- **Stored runs:** no trade was open over one of these days in the 277 trade lists with entry and exit. Only IHG and GLPI were in the broad list at the time, both in `small`. The four reversal runs there left both out for the three sessions whose returns contain the day. Without its row IHG is no longer left out, so a new run could pick it then; that wasn't recomputed. The closed small-cap model has 40 rows of IHG and 252 of GLPI within a year after the day, whose inputs can be slightly off; it wasn't fitted again.
- **Foreign dividends stay as Alpaca lists them (decided 2026-12-26).** From spring 2023 on many are listed after withholding tax: Magna declared $0.475 in 2024, we store $0.4037, 85% of it. Before that most are listed in full, but not all: Aegon's EUR 0.16 and Philips's EUR 0.85 of May 2020 stand there as $0.147 and $0.795, which only fits after 15% Dutch tax. The bank's fee for foreign receipts is probably taken off too: IHG's and Micro Focus's amounts are $0.02 below the declared ones. A US account usually receives the smaller amount. A taxable one can mostly claim the tax as a credit, a retirement account can't. As a price falls by about the full amount, the adjusted return of a holder is slightly too low before tax (median 0.09% of the price for each payment found) and about right for a retirement account. Where the full amount is listed, it is slightly too high for that one.
- **No warning added.** It would need prices while actions are fetched, and the only clear pattern (cash equal to the value of the new shares) comes from one company.
- **Open:** QRTEA 2020-09-15 ($1.03 stands for 0.03 preferred share; its price that day is missing), and without a source AEG 2024-12-02. METCB 2024-12-02 is in the next section. A source for one more was found, its row isn't added yet: PHG 2020-05-05 ([replaced by shares on 2020-06-30](https://www.philips.com/about/news-and-insights/press-release/philips-to-convene-extraordinary-general-meeting-of-shareholders)).
- **To deploy:** new images, no other step.

## The top 100 leaves out a ticker's earlier owner (2026-12-26): merged with PR #133, not deployed

Alpaca files corporate actions under the ticker of the day, but prices under the company that has the ticker now. So dividends of an earlier owner stand beside another company's prices. Band runs already left them out (`action_fixes`); top-100 runs didn't. Agents wrote and checked this; no person has reviewed it, although `corporate_actions.py`, `runner.py` and `dividend_corrections.yaml` are protected. **Not in the running version, 5b18c82.**

- **Now** `bind_universe` gives the same table to the top 100 and to fixed lists of symbols. Without the table they read all rows, as before.
- **What changes in the top 100:** 11 rows of five tickers. 8 dividends and one name change (META 2022-01-31, filed by the ticker's earlier owner) are gone. 2 splits that the prices contradict are only flagged. Rows read for all members ever: 9,798 before, 9,789 after.
  - The name change matters although it moves no price: rules that skip stocks with a recent action skipped META around that day.
  - All 135 stored top-100 runs have at least two of these rows in their time: 105 have at least nine, 30 have two. A new run of the same configuration therefore gets another data hash and can give another result. None was repeated, so how much changes isn't known. For the champion's rule (reversal over 1, 3 or 5 sessions) the picks were computed both ways: the same on all 2,546 days, and no position in any of the 135 runs was held over one of these dividends. Two stocks with the same return can swap places by rounding; such a tie is no effect of the rows.
- **Paper sleeves: nothing changes.** They don't call `bind_universe`. Checked on copies of 2026-12-25 for 140 symbols (members, core funds, everything in the four order books): the four corrections below concern none of them. If the sleeves did read the table, META's row of 2022 would be the only difference.
- **`wf reproduce`:**
  - A run records `action_fixes`. Outside a band, a run without that mark is repeated with all rows.
  - It only looked whether a run had recorded a rule for wrong dividends, not which one. A run with the rule of 2026-12-25 would have been repeated with that of 2026-12-26. Now it uses the recorded one and refuses one it doesn't know. None of the 275 stored runs with a configuration has recorded a rule yet: all are repeated with all rows, and for each the same rows are read as before this change (checked with their settings on copies, without repeating a run).
- **Four more days in `configs/dividend_corrections.yaml`** on which no cash was paid:
  - TAL 2016-03-08, 2016-05-10 and 2016-06-15: dividends of TAL International. The prices are TAL Education's, whose [annual report](https://ir.tal.com/image/Fiscal+Year+2022+Annual+Report.pdf) names dividends in 2010, 2012 and 2017 only, and the new ticker from 2016-12-01. The broad universe's table misses these rows.
  - METCB 2024-12-02: [paid in class B shares](https://itiger.com/hant/news/2484019228), which are also listed as a stock dividend.
  - Dividends read, over all symbols (without the added actions): 107,087 before, 107,083 after.
- **Still read with the old rows:** model training and the features built for it. A new research run of a model on the top 100 therefore computes its features without these rows, although the model was trained with them. `wf evaluate` did so too; [changed the same day](#wf-evaluate-reads-the-judged-runs-data-2026-12-26-merged-with-pr-134-not-deployed).

## Three faults around orders (2026-12-26): merged with PR #122, not deployed

Found in a review of the order code, by simulation on copies of the order books. They aren't in 5b18c82, which sends the orders of Mon 2026-12-28 unless a newer version is deployed before.

**These change protected checks.** An agent built them; no person has reviewed them. No limit's value changes.

- *Looser:* a first difference in the reconciliation no longer halts, only one in the second look. An answer about an order that doesn't fit our book is an alert and no longer an error that stops everything. After a halt that ends in time, sales go out that were cancelled before; no purchase does. An open order missing in Alpaca's list no longer halts if Alpaca calls it stopped, suspended or something we don't know, unless it is a protective stop or has no end. `paper correct` works while sales wait.
- *Tighter:* a suspended, stopped or unknown order counts as open and is cancelled at 09:45. A suspended one no longer counts as protection. Sales that a halt cancels are named in an alert.

**1. A fill during a reconciliation halted the sleeve.**

- **Fault:** the reconciliation asks for each open order, then the account, the positions and the open orders. An order that filled in between made our book and Alpaca differ, and the first difference halted the sleeve and cancelled its open purchases. It hadn't happened on paper by 2026-12-26; it did on [2026-12-28](#the-first-session-with-5b18c82-2026-12-28).
- **Now** everything is read a second time at once, and only what that look finds counts. A real difference still halts in the same check, also while other orders fill; there is no third look, so a sleeve could still halt falsely if orders fill in both.
- **How long:** the second look takes about as long as the first. On 2026-12-22 that was about 5 seconds for the champion's 10 orders; 25 orders would take about 12 by proportion. No order is sent in it. An order refused earlier that turns up is still cancelled.
- **Seen in the order book:** the event `reconcile_again` with what the first look found.

**2. One order that Alpaca rejected after a partial fill blocked its whole sleeve.**

- **Fault:** our order book didn't allow the step from partly filled to rejected, so every look at the orders ended with an error. The check at 09:45 cancelled nothing, nor did a STOP file or a halt, the loss limit didn't act, and a restart failed too. A status we don't know did the same. Rare: Alpaca says such states occur "on rare occasions", and our books have none.
- **Now** the step is allowed, and nothing that Alpaca says about one order raises an error any more. If its state can't follow ours, the shares it traded are booked, our state stays, and the reconciliation judges the rest.
- **Three statuses are read differently**, after [Alpaca's list](https://docs.alpaca.markets/us/docs/orders-at-alpaca): `stopped` was taken for cancelled, but means that a trade is guaranteed and still to come; `suspended` was taken for rejected, but Alpaca only calls it "not eligible for trading" (that it isn't final is our reading; whether such an order can be cancelled isn't documented); an unknown one was an error. All three now stay open in our book, so they are looked at again, cancelled at 09:45 and counted by the limits.
- **Told once** for each order, as the critical alert `order in trouble` ([runbook](runbook.md#what-to-do-at-a-critical-alert)), also if Alpaca rejects an accepted order that hasn't traded; before, that was only a line in the log.
- **An order placed on the website for an amount in dollars** has no number of shares, and reading it ended with an error (tried with a made-up answer). Alpaca's pages say that such an order is for the day only and never sells short ([source](https://docs.alpaca.markets/us/docs/fractional-trading)). How many shares it holds back they don't say. So our book assumes the worst: it counts as large enough to close the whole position, and no exit of ours is sent beside it. A protective stop that works already stays, also at a halt: cancelling it for an order of perhaps $50 would leave the whole position open. The reconciliation still halts, as for every unknown order.
- **Whether Alpaca lists a suspended or stopped order among the open ones isn't known.** If it doesn't, that alone doesn't halt the sleeve any more; `order in trouble` says so, also for `stopped`. After its day an order for the day or for the opening is closed in our book, with the same alert (one sent after the close counts for the next session, as [Alpaca describes it](https://docs.alpaca.markets/us/docs/orders-at-alpaca)). *Exceptions:* a protective stop, or an order without an end, still halts, because a position may count on it; a stop for the day until it is closed, one without an end until it is cancelled (by a person, or by Alpaca itself 90 days after it was placed, as the same page says).
- **An order rejected without an answer reaching us** was told to nobody. Now `order in trouble` names it.

**3. A halt before the open cancelled the sales too.**

- **Fault:** a halt or a STOP file between the evening's decision and 09:20 cancelled every order not sent yet, for example after a start with the clock 6 seconds off. For purchases that is safe. A cancelled sale leaves a position open that should have been closed, and the alert didn't say so; `paper resume` brought nothing back.
- **Now** the purchases are still cancelled, and the sales wait. If the stop ends before 09:20 of the morning they were decided for, they go out then through every check: reconciliation, loss limit, splits, price, position. The alert `sales held back` names them and the day.
- **Never on a later day:** from 09:27 of that morning they are cancelled, whether the stop has ended or not, and the alert `sales not made` names them. The strategy decides anew, or the holding limit sells.
- **A stop while the orders go out** (09:20 to 09:27) cancels the rest, sales too, as before; new is that `sales not made` says so.
- **`paper correct` works while they wait.** The waiting sale of the corrected stock is cancelled first, because its number is from before; the preview says so. If the entry then fails, the error says that the sale is gone. The sales of other stocks wait on.
- **Not held back:** a sale larger than Alpaca's position, any order of an intraday sleeve, and every order once the loss limit has tripped, as that sells every position itself.
- **What a person will notice:** after `resume` the sales go out without their purchases, so the sleeve holds more cash until its next rebalance.
- **On Mon 2026-12-28 the old rule still holds:** a halt before 09:20 cancels the champion's 8 sales.

**Checked together** on copies of the order books of 2026-12-25, 18:15, with a simulated broker and made-up prices:

- 320 random Mondays with lost answers, restarts, partial fills and slow cancels: no order sent twice, no fill lost or counted twice, and no halt (one before).
- 80 more in which orders also fill between two answers, far more often than in real trading: 7 false halts, 37 without these changes. The 7 are fills in both looks.
- A clock 6 seconds off at the start: after `resume` the champion's 8 sales go out on Monday at 09:20 (none before). The 25 purchases of the municipal funds and the champion's 10 stay cancelled.

## `flatten` beside an order from the website (2026-12-26): merged with PR #132, not deployed

**This changes a protected check.** An agent built it; no person has reviewed it. No limit's value changes. Not in the running version, 5b18c82.

- **Fault, shown by tests that failed first:** `flatten` cancelled our own stop, then sent no exit if an order placed on Alpaca's website was open for the same stock, even for one share. An alert named the position, but it had neither stop nor exit. The loss limit, the close of an intraday sleeve, positions held over a close and `paper flatten` all use this path. It isn't known to have happened.
- **Now** `flatten` first looks at what the website orders leave:
  - *Some shares left:* our stop is cancelled and the exit is for exactly those. Together with the website orders it is never more than the position.
  - *Nothing left,* or an order for an amount in dollars, whose size isn't known: no exit goes out, and our own working stop or exit in the stock stays. Purchases and unsent orders are cancelled as before.
- **Either way the alert `not everything could be closed` names the position** and says why. The loss exit counts as unfinished, so it goes on by itself: once the website order is gone, the next check sends the full exit.
- *Looser:* an exit goes out beside a website order for a part, where none did before; and our stop may work beside a website order that could sell the same shares. Both already worked before `flatten`, which now adds nothing.
- *Tighter:* no stop is given up without an exit that can follow.
- **So our stop may stay only for minutes.** Our book doesn't know a website order, so the next reconciliation (every 15 minutes in an intraday sleeve) halts the sleeve. **At a halt** the older rule still holds: if website orders for a number of shares cover the position, the next check cancels our stop, with the alert `exit cancelled`. Beside an order in dollars it stays. The loss limit halts the sleeve too, so there the website order alone remains.
- **Why not send the exit first and cancel the stop afterwards:** Alpaca holds shares for open sales until these are filled or cancelled, so the exit would be refused ([its guide](https://alpaca.markets/learn/how-to-fix-common-trading-api-errors-at-alpaca); documented, not tried by us). If both were accepted, both could sell.
- **Not solved:** if Alpaca or a check refuses the exit after the stop is gone (trading halted, for example), the position is open until the next try. The loss limit, the intraday close and the sale of shares held over a close try again by themselves, but not under a STOP file; after `paper flatten` a person must ([runbook](runbook.md#what-to-do-at-a-critical-alert), `not everything could be closed`). The same holds for a website order that arrives between our look and our exit, and for an earlier order of ours without an answer in the same stock.
- **Checked** with the simulated broker only, on made-up positions; no order book was opened.

## One look at the holdout per family (2026-12-26): merged with PR #130, not deployed

- **Stricter than before, never looser.** An agent built it in away mode; no person has reviewed it. Neither `wf evaluate` nor the real registry was used for it: made-up runs and temporary registries only.
- **Fault:** the key of a look (`candidate_key`) contains costs, parameters and spelling. A cost of 4.01 instead of 4 bps, a parameter changed by 0.1% or `UNIVERSE` for `universe` bought another look. Nobody used it.
- **Now** the key is compared as before. Behind it, `check_family` refuses a candidate if a strategy of its family had a look, before any price is loaded. The rule is in [SPEC](SPEC.md) §9.4.
- **The family is stored with each look,** in the existing summary; the database is unchanged. Stored and today's family both count. Today's ten relatives are also pinned in the code, and a test fails if a new relative isn't.
- **The owner's file** `configs/holdout_second_looks.yaml` is empty and protected. A line names the full run IDs, because a run with `--include-holdout` has no number among the looks. It never lifts the same key, nor a run that already had its look, so it works once. A missing or damaged file allows nothing. The code can't tell who signed; that is what the review of the change is for.
- **A line counts only once it is committed** (and the file unchanged since), and the look stores the line with the commit. The containers have no git, so no line counts there: that look needs `uv run wf evaluate` in the repository, which hasn't been tried on real data.
- **`wf evaluate` outside the containers is refused while the services run,** before the registry is opened: the check on heartbeats that already protects the manifest (`refuse_shared_folder`). So a look with a signed line needs all services stopped for 15 minutes ([runbook](runbook.md#a-run-is-refused-costs-below-the-rules)). *Not seen:* the dashboard and a single `docker compose run`, which have no heartbeat. The other commands on the registry are still not guarded.
- **Looks at other families stop the command** before any price is loaded: it shows the list and uses no look. It goes on only if `--not-the-same-idea` names exactly the listed runs by their full IDs, once for each; a missing, extra or shortened one stops it again. So a look entered in between is never accepted unread. The look stores these IDs. Without such looks nothing stops.
- **A side effect to know:** a run marked as reaching into the holdout whose strategy can't be read blocks every candidate until the owner signs. Today's commands make none: `--include-holdout` exists only for `wf backtest` and `wf run`, and their runs name their strategy.
- **Tests:** 52 new cases in `test_evaluator.py`. The first 37 failed with the old code (four of them only because the function or file was missing), and those for the list, the commit, the named runs and the refusal on Windows failed before these were built. In 3,000 made-up histories without a signed line, everything the key refuses is refused by the family too, and the family refuses exactly what a separate list of relatives says.
- **Not covered:** listed in SPEC §9.4. The weakest point is a rule copied under a new name: the list helps only if the person judges it well: the option asks for the listed IDs, not for a reason. A commit doesn't show who signed, nor that it was reviewed or is on `main`.
- **To deploy:** nothing runs it as a service; it is a command. `docker compose run --rm cli evaluate` has the check only after new images; until then a person must refuse a second look. Not in the running version, 5b18c82.
- **For the owner:** `agent/AGENT.md` isn't in git and wasn't changed. Proposed sentence: "Beside `Holdout candidate`, name the strategy and what it is built on; a person compares it with earlier looks." The research agent can't know which families had a look, because looks are kept from it on purpose.

## `wf evaluate` reads the judged run's data (2026-12-26): merged with PR #134, not deployed

`wf evaluate` opened the data without telling it which symbols the run used. So it read dividends and splits of a ticker's earlier owner that `wf backtest` leaves out, and it refused every run on a band. Agents wrote this; **no person has reviewed it**, although `research/evaluator.py` is protected. **Not in the running version, 5b18c82.** It needs PRs #133 and #130, both merged.

- **Now** the evaluation is bound to the run's symbols, as `wf backtest` does it: same band, same corrections, same table of finished tickers.
- **Before any price of the holdout is loaded,** it loads the run's own time once more and compares the fingerprint of the data (`data_hash`) with the one stored in the run. If they differ, it refuses and uses no look. So the research Sharpe and the holdout Sharpe that are compared come from the same data rules.
- **Why it doesn't repeat an old run's old rows,** as `wf reproduce` does: the holdout would be judged with rows known to be wrong, and hand-kept rows are stored only up to the run's end, so for the holdout nothing says what the run would have read.
- **What to do with an older run:** repeat it in research (one more trial, no look) and evaluate the new run. All 135 stored top-100 runs have at least two corrected rows in their time, so expect a refusal; how many of the other runs are refused isn't known, none was tried.
- **Runs on a band can now be evaluated.** The rules on looks apply to them as to any run. If a file of the band is missing, it stops and uses no look.
- **New members don't refuse a run.** `universe` and the bands mean every stock that was ever a member, and that list grows with the monthly refresh (in 28 of the 36 months to June 2026). Without the change a top-100 run would have been refused after the next refresh with a new stock. A run now records the newest month of the file (`members_to`); `wf evaluate` and `wf reproduce` read its symbols up to there. A run without that mark gets today's list, as before, so it is refused once a stock has joined since. The holdout is read with today's list: a stock that joined later is in it, and can be traded from the month it joined.
  - *Still refused:* a run whose list changed in an earlier month (the refresh computes all months anew), and one made while the file was being replaced. Then repeat the run.
  - *Older limit, not changed:* only strategies that know the members wait for that month. Any other on `universe` or a band would trade every stock on the list from the first day, also those that joined later. None of the 275 stored runs is of that kind; for a new one a person must refuse the look. *Closed since:* such a run now stops, see "No order before a stock joins the list" below.
- **Costs:** the research time is loaded a second time, for runs on minute bars some minutes.
- **Not covered:** a model's stored predictions aren't in the fingerprint; the program code may have changed since the run; corrections that lie only after the run's end don't refuse it, they simply count. Runs of the research agent on stock lists are probably refused, because its copy of the data has only the open half of the companies (read in the code, not tried): a person must repeat such a run on the main data first.
- **Tests:** nine new cases on made-up data and temporary registries, all failing before, and three from the code review for new members. No `wf evaluate` on real data, the real registry not opened.

**Model training and features: only described, nothing built.** The command opens its data without symbols (`_context` in `models/cli.py`).

- *What would change on the top 100:* eight dividends up to June 2022 (seven of 2016 and 2017, one of 2022) would no longer enter the adjusted prices. The name change of 2022 moves no price. A flagged split is no longer applied either; the one of 2018 belongs to a stock that wasn't a member then.
- *Stored models (45), counted on 2026-12-26 by computing the rows of `daily_v1`, `intraday_v1` and `intraday_lean_j` both ways:* 40 intraday models are not touched. The dividend of 2022 lies before its stock became a member; in the rows used it changes nothing but rounding. The two that wait for January 2028 are among them. 5 daily models: 286 of 295,862 training rows (0.1%) change by more than 1% of a standard deviation, 1,616 (0.5%) with the comparisons between stocks, all from 2016 to 2018. The final fit of each uses 2024-01-04 to 2026-01-03 only, so just its oldest test windows are affected. No daily model is traded. *The wrong dividends corrected earlier weigh more there:* they change about 7,070 rows (2.4%), also all from 2016 to 2018, one label by 18%. So the oldest test windows of the 5 daily models are not to be relied on.
- *Why not now:* there is nothing to gain for the intraday models, and those two and their files must stay as version c2de7bd reads them until 2028-01-10. The fingerprint of a feature set doesn't contain the corrections, so new and old features would share one folder. Paper trading (`live/inputs.py`) and the nightly predictions (`models/forward.py`) compute the same features and would have to change at the same moment.

## No order before a stock joins the list (2026-12-26): merged with PR #136, not deployed

`universe` and the bands mean every stock that was ever a member. A strategy that didn't ask for the members of the day could buy a stock years before it joined, when nobody could know that it would: lookahead. No code refused that. Agents wrote this; **no person has reviewed it**, although `research/runner.py` and `research/evaluator.py` are protected. **Not in the running version, 5b18c82.**

- **Now** a run stops with an error at the first order (or target weight above or below zero) in a stock before its first month on the list. It looks at the orders themselves, so a strategy has nothing to declare. The day of the decision counts, also with delayed orders.
- **Why not "must be a member that day":** the stored runs show that this would be wrong. In 21 of the 230 on `universe` or a band, trades were opened up to 40 days after the start of the stock's last month on the list, when it was a member neither that day nor the session before, by rules that pick it as a member and keep the pick for several days. That uses no later knowledge. (A first count said 39: in 18 of them only because one stock isn't on today's list, see below.) Sales after a stock left need no exception either.
- **Checked against the stored runs, without a backtest:** 1,656,267 trades and 2,978,196 fills of these 230 runs, compared with today's lists. None comes before the stock's first month. Counted by the day of the decision too: no trade that opened at the open was decided the evening before the stock joined. So none of the 230 would be refused, as far as stored trades show. **No stored result shows the fault, so none needs correcting.**
  - One stock, in 109 of the trades (170 fills, 23 runs), isn't on today's `large` list, which was built anew since, so its trades couldn't be compared. In a repeat the strategy and the check would read the same list.
  - Only final trades are stored. Settings that were tried on training windows but not chosen aren't covered by this count; they use the same choice of members. Neither are the repeats at doubled costs and with delay, nor studies with a script of their own: 62 run folders hold no settings, and this check doesn't see such scripts. The other 45 of the 275 runs with settings are on core funds or fixed lists.
- **Only stricter:** nothing that was refused before is allowed now.
- **Left alone:** core funds, fixed lists, and symbols that aren't in the membership file (hedges, the clock symbol). The 15 opening-gap runs filter by member themselves and pass. `data_hash` and results don't change.
- **Paper sleeves:** the orders of the live runner don't pass this code. The comparison with a backtest (`live/shadow.py`) does; the paper strategies on `universe` ask for the members of the day, so nothing stops there.
- **`wf evaluate`:** if it happens in the holdout, there is no result and no look is used. The message names neither the stock nor the day.
- **Not covered:**
  - A *signal* that uses stocks before they join, for example a rank or an average over all bars. No order shows that; a review must.
  - A ticker that belonged to another company before: it counts from the first owner's month, so the later company could be bought before it joined itself. Small, and found by reading the code only.
  - `members+core`, this month's members, used in a backtest. It is made for paper sleeves; the live model uses it. Refusing it in research would be a separate change.

## A model's features checked against its training (2026-12-26): merged with PR #137, not deployed

- **Fault:** `live_model` computes its features with today's code and never compared anything with the training. An edited feature function would have given a model other inputs without a word.
- **No model trades real money. One trades on paper:** the model sleeve, `ridge_15m_lean-20261221-010552-15cc7844`, one of the two frozen for January 2028 (it had bought nothing up to 2026-12-22). It passes the check, so nothing changes for it.
- **Comparing the stored hash wouldn't do.** It covers the text of the feature functions, but not the code they share. It changes with a comment, and even with the order in which a program imports the feature modules: with the same code, `intraday_v1` has the hash eeec3acf18cf in `wf` and d596e5edcb5b in the runner. The sleeve would have been stopped for nothing.
- **Now values are compared:** the features are computed on small made-up bars (four symbols, 26 sessions) and compared with those kept at the training, with a tolerance of 1e-4. Comments, formatting, line endings and rounding are no alarm.
- **If they differ, or the check itself fails:** no new positions, exits go on, a critical alert once a session.
- **New models** get the file `feature_check.json` at their training. **Older models of `intraday_v1`** (33 of the 45 stored) are compared with `configs/features/checks/intraday_v1-eeec3acf18cf.json`, found by the hash stored with them. Their folders and `data/` are untouched. The 7 of the three other intraday sets have nothing to compare with and would trade as before; none is on a sleeve. The 5 daily ones can't be traded by `live_model` at all.
- **The file for the older models was written with today's code,** not at their training. The two frozen models were trained on 2026-12-20 at about 20:05 and 20:23 ET (the times in their names are UTC). The code of eb6ca5f, the last commit before that, of ad05e71 and e3ed87d later that evening, and of c2de7bd gives the same values for all 50 features. So does the first commit with the feature code (9030bc0, 2026-12-16, 13:31 ET). The models of 2026-12-16 were trained some hours before it, with code that no commit holds, so for them it isn't shown.
- **Tried** with the two frozen models, read only, on Windows and in the Linux image `new-5b18c82`: no alarm. The check takes 1 to 2 seconds once per process.
- **Not noticed:** changes below the tolerance; code that the made-up bars don't reach (only ten decision times of two sessions are kept, none of them on a half-day; three features have only one value there: `breadth_ma_20d`, which the paper model uses, `month_turn` and `half_day`, which it doesn't); how real prices are loaded and corrected; the model's own code. The evening calculation for model shadows (`models/forward.py`) isn't checked; those shadows are stopped.
- **`summary.json` of the model** is now always read. Missing or damaged, it ends like a failed check (code review): no new positions, exits go on, one alert a session. A failed check is tried again at the next poll, so a file that was locked for a moment doesn't stop a healthy sleeve; it then buys again without a second message. A real difference stays until the restart. A damaged `config.json` or `model.pkl` still stops the strategy, as in every version so far.
- **In a backtest or a replay** a stopped model simply makes no trades; only the log says why.
- **On a day with a failed check** the evening adds messages of its own. If the check works again by then, the replay has predictions where the sleeve had none: `feature parity mismatch`, and trades that only the simulation made. While `summary.json` is damaged (not when it is missing), the daily review of that day fails, as before this change. A `summary.json` that can be read but is empty (`{}`) isn't noticed: without a hash an older model isn't checked.
- **After this, a changed feature needs a new name.** A test fails if today's code no longer gives the kept values.
- **To deploy:** a new runner and retrainer, no other step. It isn't in the running version, 5b18c82.
