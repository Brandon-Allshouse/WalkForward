# walkforward

[![CI](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml/badge.svg)](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml)

**A system that looks for trading rules that beat simply holding SPY, the fund that follows the 500 largest US companies.** It checks ideas by arithmetic first, tests the better ones on past prices under rules that make lucky results less likely to pass, and lets a few rules trade with fake money.

## In two minutes

Studies and searches: as of 2027-01-01. Paper trading: up to the session of 2026-12-29, unless another date is given.

| Question | Answer |
|---|---|
| **Is anything good enough for real money?** | **No.** Nothing tested so far is proven to beat SPY after costs. Two small effects passed their own test, but neither is proven and both look weaker in recent years. The search may also end without a rule that beats SPY |
| **Is money at risk?** | No, only fake money on paper accounts. Real trading is locked and needs a person's approval ([safety](#safety)) |
| **What runs now?** | Four rules may place paper orders, four more only write down what they would do ([list](#running-now)) |
| **How is it started?** | With Docker and a free Alpaca paper account ([steps](#using-it)) |
| **What was tested?** | 81 finished studies: 2 passed but not proven, 9 leads (positive in some part, but not good enough), 60 failed, 10 measurements. One more is waiting, and 9 were closed without a result ([every one with its result](#everything-tested)). Hundreds more ideas were dropped [by reading and arithmetic only](#well-known-approaches-and-ideas-without-a-test) |
| **What comes next?** | A few fixed dates, and the search goes on ([dates](#what-comes-next)). No idea is ready for a decisive test |
| **Which decisions are open?** | [Open questions](docs/roadmap.md#needs-a-human-decision). A known risk beside them: there is no backup outside this computer |

**On this page:** [words](#words-used-here) · [results](#results-so-far): [running now](#running-now), [what comes next](#what-comes-next), [eight areas of improvement](#eight-areas-of-improvement), [everything tested](#everything-tested), [ideas without a test](#well-known-approaches-and-ideas-without-a-test), [which document answers what](#where-to-look-for-more), [for AI agents](#for-ai-agents) · [using it](#using-it) · [how it works](#how-it-works) · [safety](#safety)

## Words used here

| Word | Meaning |
|---|---|
| **SPY** | The yardstick: a fund that holds the 500 largest US companies |
| **Study** | One idea (or a few related ones) with rules written down first, then tested on past prices. One file each in [`docs/research_journal/`](docs/research_journal/); a name such as `2026-12-22-options` is its file |
| **Sharpe** | Gain for the ups and downs taken; higher is better. **(0.54 vs 0.41)** always means: the rule 0.54, SPY 0.41 in the same years, after normal costs (the usual 4 bps a side is about half of what is quoted just after the open). SPY had 0.75 to 0.91 in tests of the years since 2016 (lowest [diversified-core](docs/research_journal/2026-12-22-diversified-core.md), highest [baselines](docs/results.md#baseline-strategies)) and 0.41 to 0.67 in tests that start between 2000 and 2005 ([weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md), [forced-sellers](docs/research_journal/2026-12-22-forced-sellers.md)) |
| **Could be luck, t** | *t* says how clearly a result differs from luck. At least 2 is required, usually more. A rule can have the higher number and still fail, because the lead could be luck or is gone in recent years |
| **bps** | Hundredths of a percent; 10 bps of $1,000 is $1. Costs **a side** are paid twice, for buying and for selling |
| **Worst fall** | The largest loss from a peak to the low after it (also "drawdown") |
| **Session** | A day on which the market is open |
| **Paper trading** | Orders with fake money at the broker Alpaca, which simulates the fills |
| **Champion** | The paper strategy that a new one would have to beat. It is a yardstick, not a winner |
| **Shadow** | A rule that runs on live data without orders and only writes down what it would have done |
| **Sleeve** | A strategy that places paper orders, with a paper account and an order book of its own |
| **Holdout** | The last six months of prices. Research never sees them; a finished candidate gets one look |
| **Main test** | The one decisive test a study may announce and pay for with **points** from a yearly budget, so that luck can't pass by many tries. Possible from 2027-01-01 |
| **Aggressive** | A rule that risks large losses for a chance of a large gain |
| **Ridge, LightGBM** | Two standard kinds of prediction model: a simple formula, and many small decision trees |
| **SPAC, VWAP, skew** | A shell company that holds cash until it buys a firm; the day's average price weighted by volume; the price gap between insurance against falls and bets on rises in options |

## Results so far

No rule is proven to beat SPY after costs. Rules that own less of the market in bad times made the falls smaller, for a lower return.

**Quick answers**

| Approach | Tested? | What came out |
|---|---|---|
| Trend following | Yes: US market, five asset classes, bitcoin and ether, bond funds | [Smaller falls on the US market and across asset classes, for a lower return](#long-term-trend-and-asset-allocation); not shown to beat SPY |
| The strongest asset classes | Yes, held five sessions | [Failed](#long-term-trend-and-asset-allocation): nothing before 2016; ahead since (+2.7% a year), but it could be luck |
| Momentum in stocks and country funds | Yes, held five or six sessions | [Failed](#momentum-and-relative-strength) |
| Weights by volatility (risk parity, volatility targeting) | Yes, simple forms | [Smaller falls for a lower return](#long-term-trend-and-asset-allocation); not shown to beat SPY, and behind it in recent years |
| Combining strategies | Yes, three studies | [All three failed](#combinations) |
| Options on index funds | Yes, 26 rules | [None passed](#options-on-index-funds); one weak lead, before costs only |
| Prediction models built here | Yes | [None beat SPY](#prediction-models-built-here). Over 15 to 60 minutes they rank stocks better than chance, but not by enough to pay for trading (for the 15-minute model about half of the ranking is left at real prices); over days they don't |
| Holding stocks for 1 to 6 months | **No** (at most 20 sessions, as a side check in two studies) | Allowed for research, [no candidate yet](docs/own_ideas_long_holds.md#holding-for-three-weeks-to-twelve-months) |

**Useful pages**

| Question | Page |
|---|---|
| How far could an account fall, and what might it become? | [How much SPY?](docs/known_approaches.md#how-much-spy-a-table) |
| What came out of the seven directions for longer holds? | [The seven directions](docs/known_approaches.md#seven-directions-for-longer-holds-2026-12-24) |
| What do interest, fees and tax take from real money? | [What is certain](docs/live_readiness.md#what-is-certain-interest-fees-and-tax-2026-12-26). A rule that sells within a year must earn roughly 1 to 1.5 points a year more than SPY just to end level after US federal tax, more at high tax rates (general arithmetic with an assumed 7 to 9% a year for SPY, not tax advice) |
| What do the largest funds cost to trade? | [Far less than the tests charge](docs/ideas_costs.md#what-funds-really-cost-2026-12-26); whether new ideas may use lower costs is [an open decision](docs/roadmap.md#needs-a-human-decision) |
| Would the test rules miss a real winner? | [Usually, if its gain is small](docs/search_map.md#how-often-would-a-real-gain-pass-simulated-2026-12-26) (simulated on made-up returns): a true 4% a year over SPY passes the main test in about 28% of cases, and all steps in about 2.5%, or about 5% if the champion can be demoted meanwhile, which also lets more useless rules through. [Five ways to find more](docs/ideas_engineering.md#five-options-for-finding-more-small-gains-2026-12-31) change no rule. [What can be found, and where](docs/search_map.md#how-much-can-be-found-and-where-2027-01-01) |
| How large must an idea's gain be before it is tested? | [The entry check](docs/ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), and [a map for brief trades](docs/ideas_entry_check.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) |

### Running now

None of these is a proven strategy: they run to compare the assumed costs with paper orders, or to collect results on new days. Paper trading finds faults; it can't prove a gain of the size measured so far within two years. "Since" is the first day that counts.

| Name | What it does | Since | Orders? | Why it runs |
|---|---|---|---|---|
| **Champion** (`xs_reversal_long`) | Buys the ten stocks that fell most over three days, among the 100 most traded, and sells after three days | 2026-12-17 | Yes | The yardstick for the others. Its test on past prices is [behind SPY](#reversal-buying-what-fell) (about 0.59 vs 0.85; a single account 0.51), and its [real costs are probably higher](docs/ideas_costs.md#what-the-champions-costs-really-are-2026-12-25): at the spreads quoted on three paper mornings the 0.59 would be about 0.39 (range 0.34 to 0.47, judged; a real account's costs are unmeasured); even free trading would only about [equal SPY for its risk](docs/ideas_costs.md#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26) |
| **Execution probe** (`orb_probe`) | Buys funds that rise above their range of the first half hour, and sells before the close | 2026-12-17 | Yes | Only to compare the fills of paper orders with the assumed cost. The strategy itself loses |
| **Model sleeve** (`model_sleeve`) | Buys the stocks that the 15-minute model ranks highest, if the expected gain is worth the cost | 2026-12-17 | Yes | The same for stocks. First trade on 2026-12-28: one stock, bought and sold 15 minutes later, about -$39. One trade says nothing about the rule |
| **Municipal funds at New Year** (`muni_new_year`) | Buys 25 municipal bond funds after December's tax sales and holds them for nine sessions, once a year, with $1,000 | 2026-12-23 | Yes. Bought on 2026-12-28 and 2026-12-29: all 25 funds, about $948 | Passed its test, but not proven; approved for paper trading only, to collect data |
| **Overnight shadow** (`overnight_shadow`) | Holds index funds only at night | 2026-12-17 | No | Costs ate its gain on past prices; it collects new data |
| **Champion with a volatility switch** (`reversal_volrank80_shadow`) | The champion, but in cash while SPY swings a lot | 2026-12-23 | No | Was a lead, failed its re-test; ends with the other shadows ([dates](#what-comes-next)) |
| **Month-end switch** (`month_end_switch_shadow`) | Holds SPY, and long Treasuries in a month's last sessions if SPY did better that month | 2026-12-23 | No | Collects data only. Since 2026-12-28 no longer read as a test of the month-end effect: forced sales every five sessions take most of its small lead, and a proof would take decades ([audit](docs/research_journal/2026-12-28-audit-month-end-and-municipal.md)) |
| **Yesterday's weakest funds** (`weakest_funds_shadow`) | Buys yesterday's three weakest of 16 sector and industry funds for one day | 2026-12-24 | No | A lead before costs; failed after them |

- **Also running:** a [research agent](docs/manual.md#the-research-agent) that looks for new ideas four evenings a week. Its proposals change nothing until a person merges them.
- **Stopped since 2026-12-25:** the two shadows of the 15- and 30-minute models; [one calculation in January 2028](docs/research_journal/2026-12-25-model-shadows-second-reading.md) replaces them.
- **Which version of the software runs:** [progress](docs/progress.md#deployments-since-the-night-of-2026-12-23).

### What comes next

| When | What |
|---|---|
| From Fri 2027-01-01 | Main tests become possible. **No idea is ready for one, and none is planned for the first quarter** ([why](docs/ideas_searches.md#which-idea-deserves-a-main-test-in-the-first-quarter-of-2027-2026-12-27)) |
| Mon 2027-01-11, at the open | The municipal funds are sold |
| Tue 2027-01-12, evening (spare day Sat 01-16) | Planned: a version with repairs only |
| Wed 2027-02-10, evening | One reading: do the champion's sales fill early enough for purchases to wait for them? ([condition](docs/progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)) |
| After that, no date yet | Planned: [repairs](docs/roadmap.md#waiting-pre-registered-or-written-not-run), and the four shadows end; their days can be calculated later |
| In set months, next March 2027 | Somebody goes through the list ["Look again when..."](docs/search_map.md#look-again-when); searches for new studies start in July 2027 |
| Mon 2028-01-10 | One calculation: did the two stopped models still rank stocks better than chance? |

More: [roadmap](docs/roadmap.md). Ideas that just missed the bar aren't followed on new days, because a clear answer would take many years ([figures](docs/ideas_entry_check.md#why-near-misses-arent-followed-on-new-days-2026-12-26)); nor is any new rule ([decision of 2026-12-27](docs/research_journal/2026-12-27-forward-rules.md)).

### Eight areas of improvement

As of 2026-12-31. *Built on a branch* means written, but neither merged nor running.

| Area | Done | Result | Open |
|---|---|---|---|
| **1. Planned against actual holdings** | Paper orders compared with the plan, once. A setting that lets purchases wait for the morning's sales is built, off | **On average 39.8% invested at the close instead of 100%** (first eight sessions). Of 30 purchases 9 were bought in full, 3 in part, 18 not at all; 10 of the 18 were refused because unsold shares still counted | The setting was decided against on 2026-12-28; a new condition is read once on [2027-02-10](#what-comes-next). A daily line, planned against actual share: built on a branch, planned after that day |
| **2. Historical data** | Monthly stock lists with vanished companies and what their holders got, partly estimated; missing splits and dividends added; dividends of a ticker's earlier owner left out | [779 wrong closing prices corrected](docs/research_journal/2026-12-22-daily-closes.md), no verdict changed | [Special dividends before 2020 aren't marked, and some histories start only after a bankruptcy](docs/ideas_engineering.md#still-open); some vanished companies are [still missing](docs/broad_universe.md#biases-by-how-much-they-could-flatter-a-backtest) |
| **3. Trading costs** | Tables by traded volume, price and time of day, from past quotes; order size by a formula | [Large stocks cost 8.7 bps a side at 09:31 and 1.6 at 15:57](docs/ideas_costs.md#cost-map-what-the-tests-charge-against-real-quotes-2026-12-24). The champion is charged 4 | Volatility is in no table. What a real order before the open pays, only real orders can show |
| **4. Normal fall or lost edge?** | Today's rule for removing (demoting) a champion and gentler ones, on made-up returns | [None tells the two apart within a year](docs/ideas_engineering.md#the-demotion-rule-removes-healthy-strategies-too). Today's removes 43% of healthy ones that swing like SPY, 67 to 73% of those that swing like the champion as simulated | How many false alarms are acceptable; the 15% limit stays. [Repairs of the daily check](docs/progress.md#dry-run-of-the-first-demotion-check-2026-12-30): built on a branch. Bayesian monitoring and change point detection were [not tested](docs/ideas_engineering.md#other-ways-to-detect-a-lost-edge) |
| **5. Holds of 20 to 126 sessions** | Allowed in research, to explore only. Ideas checked by reading and arithmetic | No study of the project held single stocks that long for a fixed time. The project's own best ideas have a chance of 1 to 2% | Four usual ideas were [checked by reading on 2026-12-30](docs/own_ideas_long_holds.md#four-of-them-by-reading-and-arithmetic-2026-12-30), [ten mechanisms](docs/own_ideas_long_holds.md#ten-mechanisms-for-holds-of-one-week-to-six-months-2026-12-31) on 2026-12-31: none passes. That isn't *failed*: none was tested here for longer than five sessions |
| **6. Original strategies** | More than 500 entries, many related (220 and 184 in the [first two searches](#well-known-approaches-and-ideas-without-a-test)), among them [forced buyers and sellers](docs/own_ideas_forced_traders.md), late information and market rules | [None is ready for a test](docs/own_ideas.md#every-idea-and-search) | The search goes on |
| **7. How the research agent chooses** | Its instructions ask for the [entry check](docs/ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) first: expected gain, costs, and what a test could detect | Ideas are dropped before a test, for example [five on 2026-12-23](docs/research_journal/2026-12-23-dropped-ideas.md) | A ranking of its ideas: [looked at on 2026-12-30, not built](docs/ideas_engineering.md#would-a-ranking-of-research-ideas-help-2026-12-30). The sample is too small to show whether it helps |
| **8. Reliability** | Restart after a crash (a hung service is [only reported](docs/progress.md#should-a-hung-service-restart-itself-2026-12-30)); alerts for missed jobs; orders and positions compared with the broker at the start, in the session and in the evening; encrypted backup built | One false halt of the champion, [27 minutes on 2026-12-28](docs/progress.md#the-first-session-with-5b18c82-2026-12-28) | **[The backup is off](docs/runbook.md#set-up-the-backup).** [Protection that survives a failed request](docs/ideas_engineering.md#execution-costs-and-reliability): built on a branch, planned after 2027-02-10. Earlier alerts for a hung job, and a time limit for minute bars: built on a branch. An alarm from outside: not built, needs an outside service that nobody has chosen. A computer that is always on: before real money |

More on these and other areas: [review of nine areas, 2026-12-27](docs/ideas_engineering.md#nine-areas-reviewed-what-deserves-work-and-what-doesnt-2026-12-27) (calculations and made-up returns, no person checked them).

### Everything tested

Tested on past prices, mostly from 2016 to mid-2026. Pairs such as (0.54 vs 0.41) are the rule's Sharpe and SPY's ([words](#words-used-here)). The last column leads to the details.

**Themes:** [Long-term trend and asset allocation](#long-term-trend-and-asset-allocation) · [Momentum and relative strength](#momentum-and-relative-strength) · [Reversal: buying what fell](#reversal-buying-what-fell) · [Within the day](#within-the-day) · [Overnight](#overnight) · [Calendar and flows](#calendar-and-flows) · [Company events and insiders](#company-events-and-insiders) · [Options on index funds](#options-on-index-funds) · [Prediction models built here](#prediction-models-built-here) · [Combinations](#combinations) · [Measurements, not strategies](#measurements-not-strategies)

A study with several rules has several rows and counts once here, at its best verdict.

| Verdict | What it means | Studies |
|---|---|---|
| Passed, not proven | Met the rules written for it, but isn't confirmed. At t 2 about 1.6 of 71 useless ideas would pass by luck (derived; independent, one try each) | 2 |
| Lead | Positive in some part; not good enough to trade, and several failed their own test | 9 |
| Failed | This version doesn't work. The idea's category stays open | 60 |
| Measured | A measurement or correction, not a strategy | 10 |
| Waiting | Rules are written, the result isn't in | 1 |
| Not run | Closed before a test, mostly because of its costs | 9 |

#### Long-term trend and asset allocation

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Own the US market only while it is above its 200-day average | decided weekly | Less than half SPY's worst fall, for a lower return. Its lead for the risk taken could be luck (0.54 vs 0.41, 2000 to 2025); since 2010 behind a constant mix of SPY and bills (8.9% against 10.8% a year before tax, to 2025), which could be chance too | Lead (only lowers risk) | [weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md) |
| Own less of the US market when it is volatile (volatility targeting) | decided weekly | Less than half SPY's worst fall, for a lower return. Level with SPY for the risk taken (0.44 vs 0.41), and behind it since 2017 | Lead (only lowers risk) | [weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md) |
| The 200-day trend with twice the money | decided weekly | Slightly worse than the plain trend rule (0.52; plain 0.54, SPY 0.41), with a much deeper fall (−44%, plain −24%) | Failed | [weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md) |
| **Trend following across asset classes:** US stocks, foreign stocks, property, Treasuries and gold, each only above its 200-day average | weekly | Smaller falls (worst −13%, SPY −55%, a mix of SPY and cash with the same swings −24%), but 6.1% a year against SPY's 11.1%. For the risk taken level with SPY since 2005 (0.58 vs 0.55), behind it since 2016 (0.65 vs 0.75) | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| The same trend rule with 3x funds (aggressive) | weekly | Behind SPY (0.73 vs 0.83, since 2009) | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| Equal mix of the same five asset classes | always, reset weekly | Level with SPY for the risk taken (0.55 vs 0.55) | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| **Risk parity (simple form):** the same mix weighted by volatility | always, reset weekly | Smaller falls (worst −22%, SPY −55%, a mix of SPY and cash with the same swings −27%), but 7.3% a year against SPY's 11.1%. Ahead for the risk taken since 2005 (0.67 vs 0.55), behind since 2016 (0.63 vs 0.75) | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| **Relative strength across asset classes:** the five strongest of 53 country, sector, bond and commodity funds | 5 sessions | +2.7% a year beyond SPY and the average fund since 2016, but that could easily be luck (t 0.80) | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |
| Bitcoin or ether only while it trends up (aggressive) | days to weeks | Behind SPY (best of three rules: 0.65 vs 0.72, since 2021). Undecided rather than disproved | Failed | [crypto-trend](docs/research_journal/2026-12-22-crypto-trend.md) |
| Trend in municipal bond funds, first look | days to weeks | +2.8% a year beyond holding the fund since 2016 (t 3.42), in a first look only | Lead | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |
| The same trend on other funds and traded a session later | days to weeks | +3.1% a year since 2016 (t 3.85), but +0.3% before, so it failed its own test. Without 2020 and 2022 [+0.9% (t 1.43)](docs/research_journal/checks/2026-12-30-recomputation-main-results.md#leads). At most a place for idle cash | Lead | [flow-follow-ups](docs/research_journal/2026-12-22-flow-follow-ups.md) |
| Trend in junk bond funds | days to weeks | Nothing gained: −0.1% a year beyond holding the fund since 2016 | Failed | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |

#### Momentum and relative strength

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Last month's winners among mid-size companies, on heavy trading | 6 sessions | Lost money, far behind SPY (0.05 vs 0.86; −18% in all) | Failed | [short-term-momentum](docs/research_journal/2026-12-22-short-term-momentum.md) |
| First close above a one-year range, mid-size companies | 6 sessions | Lost money (−0.17 vs 0.86) | Failed | [range-breakout](docs/research_journal/2026-12-22-range-breakout.md) |
| The four strongest of 19 country funds | 5 sessions | +1.6% a year beyond SPY and the average fund since 2016, could be luck (t 0.68); behind them before | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |
| The strongest of seven wild funds, alone (aggressive) | 1 session | Ruinous: fell 97% and 89% at worst in the two periods | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |

#### Reversal: buying what fell

The champion buys the ten stocks that fell most among the 100 most traded. Most of its variants up to 2026-12-21 were tested on an older stock list with errors; on the corrected list the champion itself scores lower.

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| **The champion,** first test | 1 to 5 sessions | Behind SPY: 0.67 vs 0.86 at first, about 0.59 vs 0.85 on corrected data (0.45 at 2x costs, by arithmetic, not a new run). That is 15 start days held side by side; a single account has their mean, 0.51 (range 0.20 to 0.86) ([recomputed](docs/research_journal/checks/2026-12-30-recomputation-main-results.md#champion-15-reference-runs)). Real costs are probably higher ([about 0.39 at quoted spreads](docs/ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)) | Failed (kept as reference) | [baselines](docs/results.md#baseline-strategies) |
| Buying losers and shorting winners (market-neutral) | 3 sessions | Far behind SPY (0.20 vs 0.91; about 0.18 with corrected dividends, an estimate) | Failed | [baselines](docs/results.md#baseline-strategies) |
| RSI(2): funds after a sharp short fall | days | Far behind SPY (0.20 vs 0.90) | Failed | [baselines](docs/results.md#baseline-strategies) |
| Champion switched off in bad markets (8 rules); the same for opening breakouts | 1 to 5 sessions | The best rule was level with SPY (0.88 vs 0.86), then failed its re-test (next row) | Failed | [regime-filters](docs/research_journal/2026-12-18-regime-filters.md) |
| Re-test: champion in cash while SPY is volatile | 1 to 5 sessions | Behind SPY (0.69 at 4 bps a side vs 0.85) | Failed | [volatility-gate-clean-list](docs/research_journal/2026-12-22-volatility-gate-clean-list.md) |
| Champion sized by volatility | 1 to 5 sessions | Half size in stormy markets: level with SPY (0.86 at 4 bps a side vs 0.86), on the old stock list only. The other four sizes failed; choosing a rule for each half-year was inconclusive | Lead | [vol-scaled-reversal](docs/research_journal/2026-12-19-vol-scaled-reversal.md) |
| Champion bought at 09:45 instead of the open | 1 to 5 sessions | Behind SPY (0.99 vs 1.14, mid-2022 to mid-2026); [re-measured](docs/research_journal/2026-12-23-entry-0945-measured-costs.md) on corrected data and at measured costs 0.86 | Failed | [delayed-reversal-entry](docs/research_journal/2026-12-19-delayed-reversal-entry.md) |
| Champion that sells before it buys | 1 to 5 sessions | Behind SPY (0.55 vs 0.86) | Failed | [sells-first-rebalance](docs/research_journal/2026-12-19-sells-first-rebalance.md) |
| Champion renewed a part each day | 1 to 5 sessions | Behind SPY (0.45 vs 0.86) | Failed | [staggered-reversal](docs/research_journal/2026-12-20-staggered-reversal.md) |
| Falls beyond the market's or the sector's own | 1 to 5 sessions | Behind SPY (0.69 beyond the market's, 0.59 beyond the sector's, both at 4 bps a side, vs 0.86) | Failed | [residual-reversal](docs/research_journal/2026-12-21-residual-reversal.md) |
| Without stocks that fell on heavy volume | 1 to 5 sessions | Behind SPY (0.46 at best vs 0.86) | Failed | [volume-reversal](docs/research_journal/2026-12-21-volume-reversal.md) |
| Without stocks that fell on their results | 3 sessions | Behind SPY (0.40 vs 0.89) | Failed | [explained-losers](docs/research_journal/2026-12-23-explained-losers.md) |
| Reversal in mid-size and small companies | 3 sessions | Lost half the money in mid-size and two thirds in small companies (−0.00 and −0.11 vs 0.85) | Failed | [small-cap-reversal](docs/research_journal/2026-12-21-small-cap-reversal.md) |
| Champion traded at the close | 3 sessions | Behind SPY (0.48 vs 0.85) | Failed | [champion-at-the-close](docs/research_journal/2026-12-22-champion-at-the-close.md) |
| Sharp falls without a company filing, mid-size and small companies | 5 sessions | Behind SPY (0.32 vs 0.89) | Failed | [frequent-stock-rules](docs/research_journal/2026-12-22-frequent-stock-rules.md) |
| Index funds after a weak close | up to 5 sessions | Behind SPY (0.63 vs 0.89) | Failed | [weak-close-etfs](docs/research_journal/2026-12-22-weak-close-etfs.md) |
| The week's weakest country or industry funds, and yesterday's weakest (first look) | 1 or 5 sessions | Beyond SPY and the average fund since 2016: −4.2%, −2.4% and +2.9% a year; the last could be luck (t 0.74) | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |
| Yesterday's three weakest sector and industry funds, at measured costs | 1 session | Costs take the gain: +10.2% a year before them, −0.5% after, beyond SPY and the average fund | Lead (before costs only) | [yesterdays-losers](docs/research_journal/2026-12-22-yesterdays-losers.md) |
| The same, bought and sold in the opening auction | 1 session | A little behind SPY with $1,000 (0.81 vs 0.84), far behind with $10,000 (0.33 vs 0.84); most of the charge is a formula, not a measurement. Failed its own test | Lead (before costs only) | [losers-in-the-auction](docs/research_journal/2026-12-22-losers-in-the-auction.md) |
| The same, sold after half an hour | 30 minutes | Lost money (−0.67 vs 0.84) | Failed | [first-half-hour](docs/research_journal/2026-12-22-first-half-hour.md) |
| The day's worst large stocks for the last half hour | 30 minutes | Lost money (−1.52 vs 0.89) | Failed | [last-half-hour](docs/research_journal/2026-12-22-last-half-hour.md) |

#### Within the day

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Opening range breakout on funds | hours | Lost money (−2.40 vs 0.90) | Failed | [baselines](docs/results.md#baseline-strategies) |
| VWAP reversion: back to the day's average price, on funds | minutes to hours | Lost money (−6.13 vs 0.90) | Failed | [baselines](docs/results.md#baseline-strategies) |
| Stocks that open far above or below yesterday's close | hours | Behind SPY after jumps up (0.39 vs 0.78), lost money after falls (−0.64) | Failed | [opening-gaps](docs/research_journal/2026-12-18-opening-gaps.md) |
| The same gaps, net of the market's or the sector's | hours | Behind SPY (0.56 at best vs 0.78), and no better than random entries | Lead (weak) | [relative-gaps](docs/research_journal/2026-12-18-relative-gaps.md) |
| Jumps on the morning after results, two positions (aggressive) | hours | Far behind SPY (0.10 vs 0.78) | Failed | [intraday-aggressive](docs/research_journal/2026-12-22-intraday-aggressive.md) |
| The first half hour predicts the last, SPY and QQQ | 30 minutes | Lost money (−3.59 vs 0.86); nothing before costs either | Failed | [intraday-momentum](docs/research_journal/2026-12-21-intraday-momentum.md) |
| The last half hour on days with a big move | 30 minutes | Lost money (−1.49 vs 0.86) | Failed | [big-move-close](docs/research_journal/2026-12-21-big-move-close.md) |
| Dealer hedging: the last half hour when option dealers must follow the market | 30 minutes | Lost money: −1.2 bps a trade after costs, −2.4 for purchases alone | Failed | [dealer-gamma](docs/research_journal/2026-12-23-dealer-gamma.md) |
| Stocks with weak nights, held for the day | open to close | Lost money (−0.37 vs 0.86) | Failed | [tug-of-war](docs/research_journal/2026-12-21-tug-of-war.md) |
| Nasdaq breakouts during the day, also at three times (aggressive) | hours | Behind SPY (0.78 vs 0.89), about level at three times (0.91). Compared with bills the version at three times looks better, but only at an assumed cost. Closed all the same: the rule lost on two other funds and is one of about 250 | Failed | [nasdaq-breakout](docs/research_journal/2026-12-22-nasdaq-breakout.md) |
| The same breakouts on other funds, and on top of SPY | hours | Lost money on two other funds (−0.69). On top of SPY a little better (0.98 vs 0.89), could be luck | Failed | [breakout-follow-up](docs/research_journal/2026-12-22-breakout-follow-up.md) |
| One market moves first, a related fund follows late (4 rules) | hours | Lost money: the best rule −2.8 bps a trade after costs | Failed | [lead-lag](docs/research_journal/2026-12-22-lead-lag.md) |
| Bond auctions, month-end last hour, panic openings, lagging and leading sectors, midday crash | hours | None of the six is above zero with any certainty in both periods | Failed | [six-intraday-ideas](docs/research_journal/2026-12-22-six-intraday-ideas.md) |
| Large stocks that rise after a morning filing; a stock whose leveraged fund must buy at the close (aggressive) | hours | Lost money (−0.26 vs 1.00, and −0.54 vs 1.40) | Failed | [frequent-stock-rules](docs/research_journal/2026-12-22-frequent-stock-rules.md) |
| Opening breakouts in the day's busiest stocks ("stocks in play") | hours | Costs are higher than the gain: at least 11.3 bps a trade against a published gain of 7.9 | Not run | [stocks-in-play](docs/research_journal/2026-12-23-stocks-in-play.md) |
| Overnight jumps with and without a company filing | hours | Too dear to trade: 29.9 bps a trade, 15 were allowed | Not run | [filing-gaps](docs/research_journal/2026-12-22-filing-gaps.md) |

#### Overnight

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Index funds only at night | 1 night | Lost money (−0.65 vs 0.90) | Failed | [baselines](docs/results.md#baseline-strategies) |
| Stocks with strong nights, held overnight | 1 night, or up to 5 sessions | Behind SPY (0.32 vs 0.86; kept up to 5 sessions 0.61) | Failed | [overnight-persistence](docs/research_journal/2026-12-21-overnight-persistence.md) |
| A bitcoin fund only at night | 1 night | Behind SPY (0.62 vs 0.78) | Failed | [bitcoin-etf-nights](docs/research_journal/2026-12-22-bitcoin-etf-nights.md) |
| SPY in the night before the monthly option settlement | 1 night | Gone: −3.4 bps a night after costs since 2022 (+14.6 before) | Failed | [expiry-morning](docs/research_journal/2026-12-22-expiry-morning.md) |
| Gold only at night | 1 night | Worse than simply holding gold: −4.1% a year since 2016 | Failed | [ten-odd-ideas](docs/research_journal/2026-12-22-ten-odd-ideas.md) |
| Asian funds after a weak US day | 1 night | Behind: −1.5% a year beyond SPY and the average fund since 2016 | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |

#### Calendar and flows

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Turn of the month, days before holidays, days before Fed statements | 1 to 4 sessions | Behind SPY (0.55 at best vs 0.84) | Failed | [calendar-effects](docs/research_journal/2026-12-21-calendar-effects.md) |
| **Month-end rebalancing abroad:** the month's loser of stocks and bonds in its last sessions, four countries | 3 sessions | Passed over all years since 2002 (t 2.97), but little is left: +0.6% a year since 2016 (t 0.64) | Passed, not proven | [month-end-abroad](docs/research_journal/2026-12-22-month-end-abroad.md) |
| The same in the US | 3 sessions (1980 to 2002), 4 (since 2002) | Failed on the unseen years 1980 to 2002 (t 1.00, 1.65 needed). Ahead on top of SPY since 2002 (0.86 vs 0.66), but on days already looked at | Failed | [month-end-rebalancing](docs/research_journal/2026-12-22-month-end-rebalancing.md) |
| The same, traded only at the open | 4 nights | Met its own rule by a hair (t 2.17), too little for a proof (2.83 needed); since 2016 little is left (t 0.64) | Failed | [month-end-tradable](docs/research_journal/2026-12-22-month-end-tradable.md) |
| **Municipal closed-end funds at New Year,** after December's tax sales | 9 sessions, once a year | +1.5% each New Year beyond an ordinary municipal fund (t 2.19), about +0.6% since 2020, +0.7% without 2008 and 2009 (t 2.35). Could be luck once the funds' borrowing is taken into account | Passed, not proven | [forced-sellers](docs/research_journal/2026-12-22-forced-sellers.md) |
| Trading ahead of funds that rebalance when their mix has drifted | days | Level with SPY (0.74 vs 0.67, could be luck: t 0.65); behind it since 2016 | Failed | [forced-sellers](docs/research_journal/2026-12-22-forced-sellers.md) |
| Ten timing ideas: month end, three fear signals, Tuesday, option week, bond auctions, moon, gold at night, strongest industries | 1 session to weeks | None works both before and since 2016. Month end came closest (t 1.77 since 2016, 2 needed) | Failed | [ten-odd-ideas](docs/research_journal/2026-12-22-ten-odd-ideas.md) |
| Stocks, Treasuries and gold bought together after a day on which all three fell | 1 session | Nothing: +1.4 bps a trade before 8 of costs, about 30 needed (−0.27 vs 0.89) | Failed | [joint-fall](docs/research_journal/2026-12-24-joint-fall.md) |
| Month-end payback, bonds at month end, weakest of four assets, home or abroad | 4 sessions | None is clear both before and since 2016. Bonds came closest (t 1.95 and 2.49, 2 needed in both) | Failed | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |
| Betting on calm with a volatility fund (aggressive) | days to weeks | Missed an 84% loss in one night by a hair; a lead over SPY could be luck | Failed | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |
| Payback and bonds at month end, abroad | 4 sessions | Almost nothing: +0.6% and +0.4% a year, could be luck | Failed | [flow-follow-ups](docs/research_journal/2026-12-22-flow-follow-ups.md) |
| Junk bonds the day after stocks rise | 1 session | Behind: −3.7% a year beyond SPY and the average fund since 2016 | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |

#### Company events and insiders

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| After good results, 100 largest companies | 3 or 5 sessions | Behind SPY (0.44 and 0.37 vs 0.85) | Failed | [earnings-drift](docs/research_journal/2026-12-21-earnings-drift.md) |
| After good results, mid-size and small companies | 4 sessions | Far behind SPY (0.16 in mid-size, −0.02 in small companies, vs 0.85) | Failed | [small-cap-earnings-drift](docs/research_journal/2026-12-21-small-cap-earnings-drift.md) |
| Before expected results and dividends | up to 5 sessions | Costs are higher than the gain: at most 6.8 bps a trade before 12 of costs | Failed | [expected-dates](docs/research_journal/2026-12-22-expected-dates.md) |
| After buyback announcements | 5 sessions | Worse than similar stocks by 11 bps a trade, before costs | Failed | [buyback-announcements](docs/research_journal/2026-12-22-buyback-announcements.md) |
| After company insiders buy their own stock | 5 sessions | Costs are higher than the gain: 3.7 bps a trade beyond similar stocks, before 17.7 of costs | Failed | [insider-purchases](docs/research_journal/2026-12-22-insider-purchases.md) |
| The same from 09:31 to the close, at real prices | 1 day | Almost nothing: 1.1 bps a trade more than SPY after costs, 17.1 needed | Failed | [insider-real-costs](docs/research_journal/2026-12-22-insider-real-costs.md) |
| The same on a second set of purchases | 1 day | Closed unread, because the row above failed | Not run | [insider-same-day](docs/research_journal/2026-12-22-insider-same-day.md) |
| The same on later days, a look planned for 2029 | 1 day | Closed unread, for the same reason | Not run | [insider-forward](docs/research_journal/2026-12-23-insider-forward.md) |
| Rises on a company filing; small companies that lag their industry | 5 sessions | Lost money after filings (−0.13), behind SPY for the small companies (0.46 vs 0.89) | Failed | [frequent-stock-rules](docs/research_journal/2026-12-22-frequent-stock-rules.md) |
| SPAC shares below their trust value | up to 5 sessions | Dropped before any price was looked at, so not refuted: 8 of 100 trust values were read too high (5 allowed), and the gain needed is about twice the one expected | Not run | [spac-trust-value](docs/research_journal/2026-12-23-spac-trust-value.md) |
| Earnings gaps by filing, insider clusters, dividend increases, two changes to the models | hours to days | Expected gains below the costs, or too small to be seen; [newer evidence](docs/ideas_dropped.md#three-waiting-ideas-published-evidence-from-after-2015-2026-12-30) of 2026-12-30 reopens none of the first three | Not run | [dropped-ideas](docs/research_journal/2026-12-23-dropped-ideas.md) |

#### Options on index funds

See also dealer hedging, under [Within the day](#within-the-day).

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Selling options that expire within a week | 5 sessions | Behind SPY (0.35 vs 1.06 from 2024 on; 0.26 vs 0.55 since 2006) | Failed | [options](docs/research_journal/2026-12-22-options.md) |
| Put spreads, condors, straddles, calendars (7 rules, 2008 to 2025) | 5 sessions to weeks | Behind SPY (best rule 0.49 vs 0.56) | Failed | [options-strategies](docs/research_journal/2026-12-22-options-strategies.md) |
| Four rules held to expiry, one aggressive | 1 to 5 sessions | A little behind SPY at best: a covered call, 0.54 vs 0.56 | Failed | [options-to-expiry](docs/research_journal/2026-12-22-options-to-expiry.md) |
| **Hedged skew:** sell a put, buy a call, hedge with shares | 5 sessions | Costs take the gain: +$1.20 a trade before $11.97 of costs, for an account without interest on short sales; failed its own test | Lead (weak, before costs only) | [options-second-batch](docs/research_journal/2026-12-22-options-second-batch.md) |
| Put spreads only in fear, straddles before the Fed, call spreads in a rising market (aggressive) | 1 to 5 sessions | Far behind SPY (best rule 0.11 vs 0.56) | Failed | [options-second-batch](docs/research_journal/2026-12-22-options-second-batch.md) |
| Insuring SPY with puts | 21 sessions | Behind SPY (0.52 vs 0.56); simply owning less SPY works better | Failed | [options-second-batch](docs/research_journal/2026-12-22-options-second-batch.md) |
| The hedged skew held to expiry | weeks | No gain (−0.26 vs 0.56) | Failed | [hedged-skew-longer](docs/research_journal/2026-12-22-hedged-skew-longer.md) |
| Dear or cheap options, weekends, calls after falls or fear (5 rules) | up to 10 sessions | Far behind SPY (best rule 0.11 vs 0.80) | Failed | [options-third-batch](docs/research_journal/2026-12-22-options-third-batch.md) |
| Weekend put spreads held to expiry | weekend | No gain (−0.24 vs 0.65); a single put 0.12 | Failed | [weekend-spread-to-expiry](docs/research_journal/2026-12-22-weekend-spread-to-expiry.md) |
| Trades between two expiries (calendars, diagonals) | 5 sessions | Costs of $13 to $40 a trade exceed any plausible gain | Not run | [options-term-structure](docs/research_journal/2026-12-22-options-term-structure.md) |

#### Prediction models built here

The first models, and eleven tests of which groups of inputs help, are in the [ablations](docs/journal.md#ablations) and the [detailed results](docs/results.md).

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Daily models for the next 1 to 5 days (ridge) | 1 to 5 sessions | Behind SPY (0.26 at best vs 0.81); ranks stocks no better than chance | Failed | [models](docs/progress_archive.md#milestone-5-own-models-built-and-first-results-2026-12-16) |
| Daily models for the next 3 and 5 days (LightGBM) | 3 or 5 sessions | Behind SPY (0.44 at best vs 0.81); ranks stocks no better than chance | Failed | [lgbm-daily](docs/research_journal/2026-12-17-lgbm-daily.md) |
| 60-minute model (LightGBM) | 60 minutes | Lost money (−0.20 vs 0.80) | Failed | [models](docs/progress_archive.md#milestone-5-own-models-built-and-first-results-2026-12-16) |
| 15-, 30- and 60-minute models: which keeps most after costs? | 15 to 60 minutes | They rank stocks better than chance, but not by enough to pay for trading (best, 30 minutes: 0.34 vs 0.80) | Lead | [cost-edge](docs/research_journal/2026-12-17-cost-edge.md) |
| 15-minute ranking, held to the close | hours | Lost money (−0.41 vs 0.80) | Failed | [close-horizon](docs/research_journal/2026-12-20-close-horizon.md) |
| Half sold after 15 minutes, half after 30 | 15 to 30 minutes | Far behind SPY (0.08 vs 0.80) | Failed | [scaled-exit-label](docs/research_journal/2026-12-20-scaled-exit-label.md) |
| Returns compared with the sector as an extra input | 15 or 30 minutes | Far behind SPY (0.16 for 15 minutes, 0.04 for 30, vs 0.80) | Failed | [sector-relative](docs/research_journal/2026-12-20-sector-relative.md) |
| 15- and 30-minute models on funds | 15 or 30 minutes | Lost money (−0.34 and −0.48 vs 0.80) | Failed | [etf-intraday](docs/research_journal/2026-12-21-etf-intraday.md) |
| 30-minute model at measured costs | 30 minutes | Far behind SPY (0.08 vs 0.80) | Failed | [intraday-costs](docs/research_journal/2026-12-22-intraday-costs.md) |
| The same with orders that wait at the bid | 30 minutes | Earned almost nothing (0.01 vs 0.80) | Failed | [passive-orders](docs/research_journal/2026-12-22-passive-orders.md) |
| 31 weak signals combined, mid-size and small companies | renewed weekly | Far behind SPY: 4.2% a year against 15.2% | Failed | [ml-small-caps](docs/research_journal/2026-12-23-ml-small-caps.md) |
| Do the 15- and 30-minute shadows still rank stocks? | 15 or 30 minutes | No answer: broken by a repair of the program after 1 of 252 sessions. Its rule counts that as decayed, so both shadows were stopped; it says nothing about the models | Not run | [model-shadows-reading](docs/research_journal/2026-12-23-model-shadows-reading.md) |
| The same two models on 252 later days, second attempt | 15 or 30 minutes | One calculation, on 2028-01-10 | Waiting | [model-shadows-second-reading](docs/research_journal/2026-12-25-model-shadows-second-reading.md) |

#### Combinations

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Four weak leads in one portfolio at equal risk | mixed | Far behind SPY (0.16 vs 0.76) | Failed | [weak-lead-portfolio](docs/research_journal/2026-12-21-weak-lead-portfolio.md) |
| The champion mixed with SPY or sector funds | mixed | A little behind SPY at best (0.82 vs 0.86) | Failed | [reversal-overlay](docs/research_journal/2026-12-21-reversal-overlay.md) |
| One account that switches between calendar effects | 1 to 5 sessions | Behind: 5.5% a year against the index's 6.7% in five other countries | Failed | [combined-effects](docs/research_journal/2026-12-22-combined-effects.md) |

#### Measurements, not strategies

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| The champion averaged over 15 start dates | n/a | Behind SPY (0.68 vs 0.86), on the old stock list; outdated | Measured | [phase-averaged-champion](docs/research_journal/2026-12-21-phase-averaged-champion.md) |
| The champion on a corrected stock list | n/a | Behind SPY (0.43 vs 0.86); outdated, about 0.59 vs 0.85 since further corrections | Measured | [champion-clean-universe](docs/research_journal/2026-12-21-champion-clean-universe.md) |
| The champion bought at 09:45, at measured costs | n/a | Behind SPY (0.57 vs 1.01, since July 2020); the first test's 0.99 doesn't stand | Measured | [entry-0945-measured-costs](docs/research_journal/2026-12-23-entry-0945-measured-costs.md) |
| What smaller companies cost to trade | n/a | 9 to 12 bps a side at $25 to 100 million traded a day | Measured | [small-cap-costs](docs/research_journal/2026-12-21-small-cap-costs.md) |
| What the opening auction costs | n/a | For $10,000 in a large stock about 5.5 bps a side in the auction itself, about 15 for orders like the champion's, which fill just after it. Of each, 4.2 come from a formula, not a measurement ([more](docs/ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)) | Measured | [opening-auction-cost](docs/research_journal/2026-12-22-opening-auction-cost.md) |
| Wrong closing prices in the stored data | n/a | 779 corrected; no verdict changed | Measured | [daily-closes](docs/research_journal/2026-12-22-daily-closes.md) |
| Can cheaper trading rescue a failed idea? | n/a | No, by arithmetic on finished studies | Measured | [execution-rescue](docs/research_journal/2026-12-22-execution-rescue.md) |
| The champion's limit for demotion, once sales are counted first | n/a | The limit would lie 2.6 to 4.9 points lower, so a demotion by it is less likely. Not in use: the switch it belongs to was decided against on 2026-12-28. The run itself is behind SPY (0.69 at 4 bps a side vs 0.89, and 0.52 at 2x costs) | Measured | [demotion-reference](docs/research_journal/2026-12-24-demotion-reference.md) |
| Do the two passed results hold, and do their forward tests measure them? | n/a | No error found that changes them; their figures were [recomputed from prices on 2026-12-30](docs/research_journal/checks/2026-12-30-recomputation-main-results.md) and agree, except two figures, now corrected. The month-end shadow must sell SPY every five sessions, which by an estimate takes about 0.8 of 1.2 points a year of its lead (at normal costs 0.73 vs 0.89). The municipal trade isn't significant at twice its assumed costs (t 1.6) | Measured | [audit-month-end-and-municipal](docs/research_journal/2026-12-28-audit-month-end-and-municipal.md) |
| Does the 15-minute model's ranking hold at prices somebody traded at? | 15 minutes | Partly: scored between real trades, the same predictions keep about 54% of the IC (0.011 instead of 0.020); a model trained on those prices keeps 39% (0.008). The published figure uses old prices in minutes without a trade | Measured | [audit-15-minute-ranking](docs/research_journal/2026-12-31-audit-15-minute-ranking.md) |
| Rules to fix now and follow on new days | n/a | None: if half of its published gain is real, no known rule has an 80% chance to show it within three years (arithmetic) | Not run | [forward-rules](docs/research_journal/2026-12-27-forward-rules.md) |

### Well-known approaches and ideas without a test

Ruled out or parked by reading, counting, arithmetic, made-up numbers or (one row) by recalculating stored runs, not by a new test on past prices. "None passes" means: none came with evidence of a gain large enough for the tests to see, not that none works. Approaches marked * were tested in some form (above).

**Searches** (none led to a test)

| What was searched | How much | Result |
|---|---|---|
| Original ideas, first round | 220 one-line rejections of 2026-12-24 (the table rows of [this list](docs/own_ideas_rejected.md)), and the best ideas beside them | None is ready for a test ([own ideas](docs/own_ideas.md)) |
| Original ideas, from minutes to years | 184 entries, many related | None passes. The nearest reaches 0.6 to 0.7 of what a proof needs on figures up to 2017, about 0.3 today (estimate) ([list](docs/ideas_original.md#original-ideas-from-days-to-years-2026-12-25)) |
| Of all these, ideas without a published figure | 38 | None is worth even a first look at the data now ([why](docs/ideas_original.md#which-idea-without-a-figure-deserves-a-first-look-2026-12-26)) |
| Published rules, looked up again | over 90 | None is good enough for a test; for somebody who only buys hardly anything is left. Thin evidence, mostly one unreviewed website ([every rule](docs/known_rules_again.md)) |
| Small account, holds of 3 days to 3 months | 8 mechanisms | None is worth a test ([figures](docs/ideas_searches.md#a-small-account-holds-of-3-days-to-3-months-2026-12-25)) |
| Brief trades in very liquid funds | 9 ideas | None is worth a test: the gains are too small, old, or already tested here ([figures](docs/ideas_searches.md#brief-trades-in-very-liquid-funds-2026-12-25)) |
| The same with less noise, for example hedged with SPY | 27 entries | None earns a test ([figures](docs/ideas_entry_check.md#less-noise-instead-of-more-gain-2026-12-26)) |
| New kinds of data, from visas to power prices | 56 sources | None is good enough. A count without returns is still allowed for drug trial records ([each source](docs/ideas_searches.md#new-kinds-of-data-that-few-small-traders-use-2026-12-25)) |
| Several small gains in one book | published ideas with made-up returns; six original near misses by arithmetic | Not with the ideas found so far. The published ones that fit the rules have an 8 to 10% chance to pass if each keeps half its gain, 4% if half of them are worthless ([figures](docs/ideas_original.md#one-book-of-several-small-gains-2026-12-25)), the original ones need about 14 to 70 years of new days for an even chance, if a third to a half of the gain is real ([figures](docs/own_ideas_long_holds.md#can-several-small-gains-together-beat-spy)). Month end and New Year beside SPY: behind SPY by an estimate if half of the effects is kept and SPY earns 15.4% a year as in 2016 to 2026 ([figures](docs/own_ideas_long_holds.md#month-end-and-new-year-beside-spy-doubled-costs-sharpe-and-tax-2026-12-31)). With opening gaps added: refused, +3.6 points a year beyond SPY as seen, -0.2 with half kept, 43 to 60 years for an even chance even if all of it is real ([figures](docs/own_ideas_long_holds.md#can-several-small-gains-together-beat-spy)) |
| Losses capped from the start (options, small stakes) | 19 ideas | None passes; options as a whole stay open ([each one](docs/ideas_options.md#strategies-with-a-capped-loss-could-one-beat-spy-clearly-2026-12-26)) |
| Better trading of the same signals | stored runs recalculated | Even free trading wouldn't make the champion a winner ([figures](docs/ideas_costs.md#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26)). At the next session's close, the cheapest way found, its Sharpe would be about 0.67 instead of 0.39 at quoted spreads; SPY 0.85 (arithmetic, not a run) ([ways compared](docs/ideas_costs.md#cheaper-ways-of-trading-the-champion-2027-01-01)) |
| Trading near the close, where it is cheapest | the closed ideas again, and 8 more | None passes, not even at the lower measured costs, which aren't approved for tests ([closed ideas](docs/ideas_costs.md#does-trading-near-the-close-bring-a-closed-idea-back-2026-12-26), [the 8 others](docs/own_ideas_short_trades.md#cheap-trades-near-the-close-2026-12-26)) |
| Forced traders, and effects only a small account can use | 3 candidates | None passes: no gain for the buyer at whole-dollar prices, too little after staff sell their plan shares and too few funds that must cut their debt (both estimates) ([figures](docs/own_ideas_forced_traders.md#forced-traders-and-whole-dollar-prices-2026-12-26)) |
| Orders that wait, to earn the bid-ask spread or avoid it | the 14 classes of the entry check, two published studies | No study. Even with free trading 13 of the 14 classes fail, and the last was stopped at real prices ([figures](docs/own_ideas_short_trades.md#orders-that-wait-can-they-earn-the-spread-2026-12-26)) |
| Funds that follow fixed rules: did any kind beat SPY with real money? | published records of about a dozen kinds | No kind that a private person can buy was clearly ahead for its risk ([figures](docs/own_ideas_long_holds.md#live-records-did-any-kind-of-rule-based-fund-beat-spy-2026-12-26)) |
| Staying close to SPY: is a small gain easier to prove, or even sure? | seven funds, one published count of 123, and fund fees | No study: closeness doesn't make a gain easier to prove. The sure saving is small, about $0.75 a year on $1,000 of new money in a cheaper S&P 500 fund (arithmetic, no advice) ([figures](docs/own_ideas_long_holds.md#staying-close-to-spy-and-the-few-sure-savings-2026-12-27)) |
| Who is forced to trade, or overpays? | 15 mechanisms, 8 of them handled before | No study. The only large published gain, companies priced below their net current assets, is old or from looser rules, and can't be shown (at most about 2% chance, estimate) ([figures](docs/own_ideas_forced_traders.md#who-is-forced-to-trade-fifteen-mechanisms-2026-12-27)) |
| Which idea deserves a main test in early 2027? | the three nearest ideas | None yet. The nearest, large new listings before index funds buy, passes in at most about 9% of cases with equal positions if half its published gain is real ([figures](docs/ideas_searches.md#which-idea-deserves-a-main-test-in-the-first-quarter-of-2027-2026-12-27)) |
| Many small bets, so that a test can see the gain | 14 designs | No study, none above a 10% chance. The nearest, hundreds of small bets a day on large stocks, has about 4 to 5% (a judgement) and needs short sales ([figures](docs/own_ideas_short_trades.md#designs-with-many-small-bets-do-they-give-a-test-enough-power-2026-12-27)) |
| Tax losses, old news, month end | 5 small ideas | None is left. The best was closed by a count without returns: 2 of 19 years good enough, 12 needed. Nobody has re-checked this search ([figures](docs/own_ideas_forced_traders.md#five-small-ideas-tax-losses-old-news-month-end-2026-12-28)) |
| Interest-rate hedging around new company bonds and mortgages, and currency funds | 5 ideas | None passes. The nearest, a company bond fund after days with many new bonds, was closed by a count without returns: 20 to 37 cases a year, 50 needed ([figures](docs/own_ideas_rates_coins_commodities.md#interest-rate-hedgers-and-currency-funds-2026-12-28)) |
| Shares delivered at option expiry, and investors who wait for a legal number of days | 6 ideas | None passes. For the nearest, stocks with many exercised calls bought on expiry Friday, only the fall is published, not the rebound; a related fall was gone in 2006 to 2016 ([figures](docs/own_ideas_forced_traders.md#shares-delivered-at-option-expiry-and-legal-waiting-periods-2026-12-29)) |
| Coins and bitcoin funds: forced sales, scheduled releases, option expiry, miners | 6 ideas | None passes. For the nearest, a bitcoin fund after a month in which short sellers paid, there are about nine dates and 30 are needed; for most of the others no figure was found ([figures](docs/own_ideas_rates_coins_commodities.md#forced-sales-and-dated-events-in-coins-2026-12-30)) |
| Commodity funds: the other side of speculators, producers and a large oil fund | 6 ideas | None passes. For the nearest, commodities that speculators just sold where producers hedge most, half the published gain is 41 bps in 16 sessions; 102 are needed beside Treasury bills, 169 beside SPY ([figures](docs/own_ideas_rates_coins_commodities.md#commodity-hedgers-and-futures-traders-2026-12-30)) |
| Ideas built from the project's own near misses | 5 ideas | None passes. The nearest, holding the month's loser of stocks and long Treasuries and then the winner, reaches 0.46 of what a test needs since 2016 (half its gain counted), and its second half failed in four other countries ([figures](docs/own_ideas_short_trades.md#built-from-the-projects-own-near-misses-2026-12-30)) |
| Bank reports to regulators, shareholder meetings, investor conferences | 5 ideas | None passes. For bank reports no published gain was found. For the past year's worst stocks before their annual meeting half the published gain is 1.7%, on old data; 2.8 to 3.9% are needed ([figures](docs/own_ideas_small_accounts_new_data.md#bank-reports-shareholder-meetings-and-investor-conferences-2026-12-30)) |
| The usual ideas for holds of 20 to 126 sessions: growing profits, raised estimates, earnings drift, strongest industries | 4 ideas | None passes; for such long holds untested here, not failed. The nearest, growing profits joined with rising prices, was 6.6 points a year ahead of the S&P 500 in one seller's list, partly back-tested and without costs; half of that is about a quarter of what is needed ([figures](docs/own_ideas_long_holds.md#four-of-them-by-reading-and-arithmetic-2026-12-30)) |
| Forced trades on dates known in advance: index changes, tax day, pension funds, fund payouts | 5 ideas | None passes; most of the area was covered before. The nearest, stocks dropped from an index of calm stocks, can't be shown: half the published gain is 24.5 bps in 15 sessions, on old data and not significant; about 60 to 114 are needed ([figures](docs/own_ideas_forced_traders.md#forced-trades-on-dates-known-in-advance-2026-12-30)) |
| Forced trades abroad and in indexes: foreign holidays, central bank decisions, fund payouts in Japan, index weights, bonds that leave an index | 8 ideas | None passes; for four no usable figure was found, and two of these also have relatives that failed here. The nearest by evidence, Europe funds over US holidays, reaches about 0.3 of what is needed, on figures up to 2008 and 7 dates a year. Country funds before their own holidays are related to the failed `2026-12-22-combined-effects` ([figures](docs/own_ideas_forced_traders.md#forced-trades-in-foreign-funds-indexes-and-bonds-2026-12-30)) |
| What a small account can do and a large fund can't: takeover bids by majority owners, listed notes, half-converted banks, shares left behind | 8 ideas, 2 of them refused before | None passes; for five no figure was found, which is no evidence against them. The nearest by evidence, a majority owner's first bid, brought a buyer after the news about nothing beyond the market in six weeks, 2005 to 2012 ([figures](docs/own_ideas_small_accounts_new_data.md#advantages-of-a-small-account-2026-12-31)) |
| Nine cells of the search map that were still blank: currency funds, listed property, contracts and options held for years | 9 cells, 3 designs | None of the designs passes. For the dollar over night half the published gain is 0.5 bps; 7.2 are needed. Four cells stay open, because no figure was found ([figures](docs/own_ideas_rates_coins_commodities.md#blank-cells-of-the-search-map-2026-12-31)) |
| Trades within the day from quotes and single trades: quote sizes, off-exchange trades, average-price prints | 3 ideas | None passes. For stocks sold heavily off the exchanges the day before, half of the buyer's estimated share of the published gain is 1.5 to 3.5 bps; 16 are needed. For the two others no figure was found ([figures](docs/own_ideas_short_trades.md#quote-sizes-off-exchange-trades-and-average-price-prints-2026-12-31)) |
| Holds of one week to six months: who accepts a bad price? Takeovers paid in shares, shares that are hard to sell, lost analyst coverage, suspended preferred dividends | 10 mechanisms, some named before | None passes. For the nearest, the buyer in a share-paid takeover after merger funds have sold it short, half the published gain is 1.27% in a month, on figures of 1994 to 2000; about 3.1% is needed ([figures](docs/own_ideas_long_holds.md#ten-mechanisms-for-holds-of-one-week-to-six-months-2026-12-31)) |
| Small effects used only on trades that are due anyway: which shares are sold first, a fund after its dividend day, new money for the month's loser, a municipal fund bought in December | 10 uses, 4 checked | None passes. The largest, selling the shares with the smallest gain first, brings about $0.40 to $0.50 a year on $10,000 once everything is sold and taxed (made-up returns, no advice) ([figures](docs/own_ideas_long_holds.md#small-effects-on-trades-that-are-due-anyway-2026-12-31)) |
| Relatives of the two effects that passed: SPY after a fall before the month's end, other countries, an ordinary municipal fund at New Year | 10 relatives, each a further try on its cousin | None passes. The nearest, SPY after a fall before a month's end that is a Friday, keeps 70 to 82 bps, derived from data to 2013; 116 to 144 are needed. For three no figure was found ([figures](docs/own_ideas_forced_traders.md#relatives-of-the-two-effects-that-passed-2026-12-31)) |
| Effects that start only above a limit: farm futures at their daily price limit, broken loan covenants, a tax limit for municipal bonds, commodities with low stocks | 10 mechanisms, 4 checked | None passes. A corn future that closes at its limit goes on rising (half the published gain is 57 bps; 146 to 234 are needed), but the fund that can be bought keeps about nothing (derived). The nearest miss, [shares under the short-sale rule after a 10% fall](docs/own_ideas_forced_traders.md#short-sales-restricted-after-a-10-fall-sec-rule-201), was refused at a third look: no figure against SPY for liquid stocks after 2015 ([figures](docs/own_ideas_forced_traders.md#effects-that-start-only-above-a-limit-2026-12-31)) |
| Effects of recent market rules and products: insiders who cancel a plan to sell, hacked companies, double funds on one stock, option-income funds on one stock | 10 mechanisms, 4 checked | None passes. Companies must report since 2023 when an insider cancels a plan to sell, but on average 82 days later: half of the gain left for a buyer is about 23 bps in five sessions (derived); about 120 are needed ([figures](docs/own_ideas_small_accounts_new_data.md#effects-of-recent-market-rules-and-products-2027-01-01)) |
| Ideas that trade once a year or never: best employers, an index that rebalances late, the largest companies, industries with fewer rivals | 12 mechanisms, 4 checked | None passes as a strategy: costs hardly matter, noise does. Best employers keep about 0.85 points a year beyond SPY (half the published lead); about 6.4 are needed. A fund that delays index trades isn't shown to beat SPY; for new money it is a choice by fee, tracking and tax ([figures](docs/own_ideas_long_holds.md#few-trades-long-holds-or-another-fund-in-spys-place-2027-01-01)) |
| Corners nobody had looked at, among them yes/no contracts on events | the whole map | No strong evidence of a large gain was found ([search map](docs/search_map.md)) |
| Is the entry check too strict? | made-up data | It can't see small gains; even two famous effects, cheap stocks and recent winners, would fail it ([how strict it is](docs/ideas_entry_check.md#how-strict-is-this-check-2026-12-25)) |

**Well-known approaches** (all with reasons in [known approaches](docs/known_approaches.md))

| Approach | In short |
|---|---|
| Volatility targeting* | Smaller falls, no proven gain. A version that acts only in storms was not run: a fixed 90% in SPY does about as well |
| Several trend speeds together (fast and slow) | Later: the data would probably miss it even if it were true |
| Longer holding (weeks to months) | **Still open, no good idea yet.** The engine can hold up to 126 sessions, to explore, not to prove; [why there is no wider search now](docs/known_approaches.md#holding-for-months-how-it-would-be-tested-and-what-can-be-shown), and [what a test would find](docs/ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25) |
| Adaptive position sizes* | By volatility yes, as a building block; by recent results no |
| Combining strategies* | Only after each has passed alone, and none has. [Several weak signals in one trade](docs/own_ideas_short_trades.md#can-several-weak-signals-together-pay-for-one-trade): not with the ones found so far |
| Averaging several models | A building block, not a source of gain |
| Time-series momentum (an asset's own trend)* | Smaller falls, no proven gain |
| Risk parity* | Not better than SPY since 2016 |
| A calm mix of shares and bonds, raised with borrowed money to SPY's risk* | Not expected to beat SPY, and it couldn't be proven ([figures](docs/known_approaches.md#can-a-calm-mix-with-borrowed-money-beat-spy-2026-12-26)) |
| Drawdown management (holding less after losses)* | Kept as an emergency brake only |
| Minimum variance | No: much effort for what cash does as well |
| Quality and low volatility | No: no large fund of this kind is clearly ahead of SPY |
| Selling short* | Stays off; what the short side earns, the fee for borrowing takes ([why](docs/ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22), "Shorting on bad news") |
| Sector rotation | No, by reading; monthly rotation was never tested here, only holds of up to five days |

A history back to 1926 [wouldn't help](docs/known_approaches.md#would-a-much-longer-history-help). All ideas, open, tested and dropped: [backlog](docs/ideas_backlog.md).

### Where to look for more

| Question | Document |
|---|---|
| Has this been tested, and how did it end? | The tables above, then the entry linked in the row |
| What exactly were the rules, numbers and doubts of a study? | Its entry in [`docs/research_journal/`](docs/research_journal/) |
| All studies with a summary each, newest first | [`docs/journal.md`](docs/journal.md) |
| What came closest, waits, runs and comes next? | [`docs/roadmap.md`](docs/roadmap.md) |
| Has somebody already thought of this idea? | [`docs/ideas_backlog.md`](docs/ideas_backlog.md) with the pages it lists, [`docs/own_ideas.md`](docs/own_ideas.md) with its seven pages, [`docs/known_approaches.md`](docs/known_approaches.md), [`docs/known_rules_again.md`](docs/known_rules_again.md) |
| Which corners have been searched, and what would reopen a question? | [`docs/search_map.md`](docs/search_map.md) |
| What was built, decided and deployed, and when? | [`docs/progress.md`](docs/progress.md); from 2026-12-15 to 23: [`docs/progress_archive.md`](docs/progress_archive.md) |
| How is it set up and used? Every command and setting | [`docs/manual.md`](docs/manual.md) |
| An alert came, or the disk is lost. What now? | [`docs/runbook.md`](docs/runbook.md) |
| How do the pieces fit together, and how is a result judged? | [`docs/architecture.md`](docs/architecture.md) |
| What are the rules of the project? | [`docs/SPEC.md`](docs/SPEC.md); the rule against lucky results: [`docs/multiple_testing_proposal.md`](docs/multiple_testing_proposal.md) |
| What is missing before real money? | [`docs/live_readiness.md`](docs/live_readiness.md) |
| How good are the data on smaller companies? | [`docs/broad_universe.md`](docs/broad_universe.md), [`docs/earnings_coverage.md`](docs/earnings_coverage.md) |
| The older results in more detail (a snapshot of 2026-12-24) | [`docs/results.md`](docs/results.md) |

### For AI agents

- *Before proposing anything,* search this page and the idea pages (`own_ideas*.md`, `known_*.md`, `ideas_*.md` in `docs/`).
- *Then do the [entry check](docs/ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24):* if half of the gain a source supports (three quarters if it repeats a rule published before; conditions there) is below "needed" (measured against what the account would hold instead, usually SPY, not against similar securities), run no main test and no backtest of a known effect or of another variant of a tested idea.
- *An original idea without a source* may be explored once, under the conditions written there.
- *Which document counts:* for the rules [`docs/SPEC.md`](docs/SPEC.md); for a study its entry, which outranks every summary; for what is deployed [`docs/progress.md`](docs/progress.md), "Deployments since the night of 2026-12-23".
- *After a study:* its entry, its line and its place in the index of `docs/journal.md`, its row and the counts here, the idea struck through on its `docs/ideas_*.md` page, its place in `docs/roadmap.md`, and the trial count here and in `docs/progress.md`.
- *After an idea dropped without a test:* one line with the reason on the fitting `docs/own_ideas_*.md` page or in `docs/ideas_dropped.md`; after a whole search also one row under "Searches" above. Details go there, not on this page.
- *`python -m walkforward.docs_check` finds* studies missing in the journal or here, verdicts and counts that differ from the journal's index, links to a missing file or heading and an old trial count. *It doesn't check* the numbers inside the rows, the links inside the entries, or what the backlog and the roadmap say.

## Using it

Needed: Docker, `make` and a free Alpaca account with paper trading keys. Every step, command and setting: [manual](docs/manual.md).

```bash
git clone https://github.com/Brandon-Allshouse/WalkForward.git && cd WalkForward
cp .env.example .env      # then fill in the paper trading keys, never keys for real trading
make test                 # does everything work?
# price history, once, before the services start
docker compose run --rm cli fetch                             # 15 funds, daily
docker compose run --rm cli fetch --timeframe 1Min --feed iex # by the minute (longer)
docker compose run --rm cli universe build                    # monthly list of stocks
docker compose run --rm cli fetch --universe universe         # their daily prices
make runner-up            # paper trading
make collect-up           # collects the day's data every evening
make retrain-up           # nightly data refresh
make agent-up             # the research agent (not from a fresh clone: it needs private files, see the manual)
make dashboard            # everything at a glance: http://127.0.0.1:8501
```

Only the first pair of keys is required. Leave the `ALPACA_MODEL_` keys empty: the model sleeve needs a trained model, which isn't in the repository. It then runs as a shadow and warns every evening (`model_sleeve failed`); that can be ignored.

All `make` commands above build from the code in the folder. **On the computer where the services run, build nothing in the project folder:** only rehearsed images are installed there ([which commands](docs/manual.md#before-you-build), [runbook](docs/runbook.md)).

Once the services run there is nothing to do by hand. A daily summary comes at 16:30 New York time, alerts at any time; [what to do at a critical alert](docs/runbook.md#what-to-do-at-a-critical-alert).

```bash
docker compose run --rm cli paper status       # what runs, what is halted, open orders, positions
docker compose run --rm cli paper halt         # STOP: no new orders; positions stay
docker compose run --rm cli paper resume --all # ends that stop, not before 09:50 ET (runbook); a sleeve's own halt needs its own resume
docker compose run --rm cli backtest -c configs/strategies/rsi2.yaml  # test one rule on past prices
```

The other pages write `wf ...` for `docker compose run --rm cli ...`. While the services run, use the Docker form ([why](docs/manual.md#2-check-that-everything-works)).

More: [the day by the clock](docs/manual.md#running-it-every-day) · [stopping and resuming](docs/manual.md#when-somethings-wrong) · [doing research](docs/manual.md#doing-research) · [the research agent](docs/manual.md#the-research-agent) · [commands](docs/manual.md#command-reference) · [settings](docs/manual.md#configuration) · [development](docs/manual.md#development)

## How it works

```mermaid
flowchart LR
    A[Market data<br/>Alpaca] --> B[Strategies + models]
    B --> C[Test on past prices<br/>costs on, no look ahead]
    C --> M{Main test<br/>passed?}
    M -->|yes| D[Paper trading]
    M -.->|no: only to measure<br/>or as the yardstick| D
    D --> E{Main test passed, and<br/>beats the champion<br/>on new days?}
    E -->|yes| D
    E -.->|years later, a person approves| F[Real trading, small amount]
```

- **No looking ahead.** A rule sees prices only up to its own moment, and its orders fill later. Asking for later data raises an error.
- **Costs are always on,** and every result is shown again at doubled costs.
- **The last six months stay locked** (the [holdout](#words-used-here)), and nothing is tuned on them.
- **Every try is counted,** because with enough tries something always looks good. Registry trial count: 32,534 with the last finished study (2026-12-31; its 50 trials are counted in the research agent's copy, merged hourly into the main registry), a lower bound: at least one run was never logged.
- **The rules come first.** They are now stored in git before a study runs. For 22 studies of 2026-12-22, both passes among them, git can't show that ([details](docs/results.md)).
- **New days are the last hurdle:** they can stop a rule, they don't prove one. A strategy with a passed main test is judged once, on its first 252 sessions after it. None has one, so nothing can be promoted now.
- **The research agent proposes, a person decides.** It works on a copy of the data without the last six months.

Step by step: [architecture](docs/architecture.md#from-data-to-paper-trading-step-by-step). Built so far: all parts up to the research agent and a lean dashboard; readiness for real money isn't started ([milestones](docs/architecture.md#milestones)).

## Safety

- **Paper only.** The service refuses to start if it can see keys for real trading. Real trading needs steps that only a person can take ([SPEC](docs/SPEC.md) §12).
- **Every order passes a risk check** (size, price, number of orders, daily loss); one switch stops all new orders.
- **Protected files.** The research agent can't change the engine, the risk checks, the cost model or its own limits.
- **Known gaps:** **no backup outside this computer.** The encrypted one is built but off until [set up](docs/runbook.md#set-up-the-backup); the nightly "research snapshot" isn't a backup. Paper trading runs only while its computer is on.

Details, and which files must be backed up privately: [manual](docs/manual.md#safety).

## License

MIT
