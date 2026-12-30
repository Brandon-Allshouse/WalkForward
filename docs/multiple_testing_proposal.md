# Proposal: a multiple-testing rule that can be passed, but not by luck

Written 2026-12-22 as the basis for a decision, before anything in the code or the configs was changed.

**Decision, 2026-12-22 (evening):** a person approved both parts: the yearly error budget with one named main test a study (10% a year), and
promotion on fixed check dates only, for strategies that have passed a study.

**As built, 2026-12-22 (night), merged, deployed 2026-12-22.** The rules as built are in [SPEC](SPEC.md) §7.2 and §8.3; the rest of this file is the proposal as it was written.
- Main tests start on 2027-01-01. Only a person registers them (`wf study register`), with the declaration described at the top of [`journal.md`](journal.md).
- A challenger is judged once, on exactly its first 252 sessions after its research pass was seen by the evening review. A config gets one look ever, under any name or start date. The question of the check dates (section 7) is settled that way.
- Only a fixed strategy config tested with `wf backtest --study` can lead to a promotion. Models and walk-forward runs can't be main tests yet. No current shadow has a research pass, so none can be promoted.
- **The chance of any false research pass is about 10% a year at most in the ordinary cases simulated, not counting large losses nobody declared.** Measured: about 3 to 4% a year for independent days, 5 to 6% at an autocorrelation of 0.10, 8 to 9% at 0.20. It is no proven limit. An audit found the first version too lenient: up to 2.4 times the paid rate when days depend on each other, far more for rare large losses. Since then the standard error is multiplied by 1.10, rules with capped gains must declare their largest loss (two days with it are added), returns booked over several days can't pass, and market exposure doesn't count as gain. A long sample now needs a t of about 3.62, 3.26 or 2.83 for 1, 3 or 10 points.
- **The 5% for a false *confirmed* result belongs to a step that was not built** (a separate confirmation after the forward year). No such figure holds for the system as built.
- **Benchmark:** SPY, or `cash` for a market-neutral strategy, declared beforehand with the risk premium it earns; exposure to SPY or to long Treasury bonds (TLT) of the same or the previous day never counts as gain, nor does T-bill interest (bonds and bills: deployed 2026-12-23, 00:22 ET). Nor does a premium earned by just sitting in the same funds (built 2026-12-23): the strategy must also beat always holding its own average positions, with the same p-value. Main tests need samples that start on 2002-07-31 or later (TLT's first daily return in the prices available here).

**Why "always holding the same" and not another hedge (2026-12-23).** An ultra-short bond fund that pays 1% a year above bills passed at 10 points in 73.7% of ten-year samples just by being held. Three ways to close that were weighed:
- *More hedges:* with LQD (since 2002-07-30) a credit fund no longer passes, but the ultra-short fund still does (72.0%), as would any premium without its own hedge. HYG would move the first possible sample from 2002 to 2007.
- *Refusing `cash` for some kinds of funds:* needs a list that someone must keep, says nothing about mixes, and also refuses skill in those funds.
- *Beating always holding the same (chosen):* works for any fund, needs no list, no other data and no later start. A lower bar than the paid one isn't enough: at 5%, a timing rule without skill in a fund with a strong premium would pass in up to about 5% of samples instead of 0.5%.

Three ways to build that copy were compared:
- *The plain average share over the whole listing* is unfair to rules that buy winners: it counts the rise that got a stock picked as held. Skilled picks of the year's winners passed in 2.1 / 5.9% of samples (3 / 10 points) instead of 57.6 / 75.0%, and skill-less picks of losers looked good.
- *Leaving out the year after each day* repairs that (49.8 / 69.2%), but a fund bought halfway through a one-year listing then passed in 57.9 / 72.7% of samples, as if there were no third test. So the copy is topped up until it holds as much in total as the strategy did (0.0 / 0.2%). **This is what was built.**
- *Spreading each day held over the 504 sessions after it* showed practically no bias, but cost about half of the chance of a skilled stock rule (weekly picks: 12.0 / 22.3% instead of 31.8 / 48.2%, with 1,200 samples; over 252 sessions 17.3 / 32.2%).

The price: a premium that is always collected can't be a research pass, and timing a single fund can hardly pass. With a true Sharpe ratio of 1.0 and ten years of data, a rule that times one credit fund passes in 7.6 / 15.9% of samples (3 / 10 points) if it is in half the time, and in 0.9 / 2.8% if it is in 80% of the time; without this test in 41.3 / 58.8% and 42.4 / 60.2%. Stepping aside only to lower the risk doesn't count as a gain either. Not covered: rules whose look-back plus holding time is more than a year, or that wait for a price. The whole table and the limits are in SPEC §7.2.

## Summary

- **The problem.** Test enough useless ideas and one will look good. The deflated Sharpe check corrects for that, but it now asks for an annual
  Sharpe of about 7.7 over ten years of data. Good and useless ideas both fail it, so it says nothing about either.
- **What it blocks today: nothing automatic.** It is a red or green line in reports and the dashboard. The holdout evaluator and the promotion of a
  challenger never read it.
- **The larger risk is elsewhere.** The promotion gate is checked every evening. In the simulation a useless challenger passes its confidence rule at
  some point within a year 36% of the time. (Its other checks lower that, and a shadow without a registered backtest can't be promoted at all.)
- **Recommendation.** Each study names one main test before it runs and pays for it from a yearly budget of 200 points. The budget aims at a chance of
  *any* false research pass of **about 10% a calendar year at most in the ordinary cases simulated, not counting large losses nobody declared**. A pass must then survive a year of paper trading, which would bring a false *confirmed* result to
  about **5% a year** (a step that was not built). All 27,335 old trials stay on record, and none can become a pass afterwards.
- **What it can't do.** Small gains stay unprovable. A true Sharpe gain of 0.5 needs about 25 years of data even for one single test at the usual 5%
  level, and 0.3 needs about 69. Most honest results will read "undecided".

**Words used.** *Gain*: the strategy's return minus its benchmark's, as an annual Sharpe. *t*: how many standard errors a result is above zero; for a
gain it is about the Sharpe times the square root of the years. *False pass*: a useless idea that passes. *Power*: the chance that a good idea passes.

**Blindness.** The author of this proposal did not compute, print or look up which existing strategy, study or run would pass or fail any method here, nor their individual
Sharpes. From a copy of the registry only totals were used: counts, family sizes, session lengths and the spread of the Sharpes. The project documents that
had to be read do state some past verdicts under the old rules, so the author wasn't blind to those; they played no part in the choice. The simulation uses made-up
returns only. One of its settings (the engine studies' cost drag) was raised after a first short run, to bring the made-up spread closer to the real one.

## 1. Where the number is used

| Place | What it does | Blocks anything? |
|---|---|---|
| `walkforward/research/runner.py:701-727` | Computes it from all counted trials and their spread; check `deflated_sharpe` passes at 0.95 or more (`configs/system.yaml:152`) | No: a label stored with the run |
| `walkforward/models/train.py:204-222` | Same number for model runs, adding the run's own windows | No: no threshold is applied |
| `walkforward/reports/html_report.py:247,375-381` | Shown in the report, and in its tally of passed and failed checks | No |
| `walkforward/research/cli.py:90,145-154` | Printed by `wf backtest`, `wf run` and `wf compare` | No |
| `walkforward/monitoring/dashboard.py:373-392,436` | Leaderboard and run columns, checks passed and failed | No |
| `walkforward/research/evaluator.py:146-157` | Holdout: Sharpe, share of the research Sharpe, 2x costs, trades | **Doesn't use it** |
| `walkforward/live/promotion.py:124-156` | Challenger: weeks, trades, 90% confidence against the champion, backtest band | **Doesn't use it** |

It matters through people and the research agent: SPEC §2 and §7.2 and the agent's instructions call it the bar. The code also doesn't check that a
shadow ever passed a study: any strategy shadow in the config that passes the forward gate takes over the champion's paper account
(`walkforward/live/scheduler.py:374-406`).

**Corrections to the problem as first stated**

- The arithmetic is right: 27,335 trials with a spread of 1.74 give a luck hurdle of 7.12. The 95% certainty comes on top, so passing takes about 7.7
  with ten years of data.
- "The gate blocks every strategy" is not right. It labels every strategy as failed.
- The spread is inflated mainly by *bad* trials, less by *short* ones. Trials of up to 126 sessions are 11% of the count and 21% of the variance. The worst
  5% of all trials make up 68% of the variance. Pure luck at the trials' real lengths would give a spread of about 0.95.
- Changing the spread alone isn't enough. With the spread of luck and all trials counted, ten years of data still need a Sharpe of about 1.8.

**What the registry holds** (copy of 2026-12-22): 266 main backtests, 51 sweep points, 22,672 training windows and 4,346 test windows, so 99% are
walk-forward windows, typically two years or six months long. They come from 60 strategy names; the two largest hold 62% of all trials. In 18,885 cases
the strategy, parameters and dates repeat an earlier trial (costs or universe may differ; the trial row doesn't say). Only summary numbers are stored for a
trial, **not its daily returns**; those exist for main runs only. There is no field for a study, its main test or its benchmark. No holdout look has been
used and no promotion recorded.

## 2. The methods

| Method | Assumes | How it can be gamed | Data needed, and is it there |
|---|---|---|---|
| **1. Today**: all trials, their own spread | Trials are independent and similar | Adding terrible trials raises the bar, dropping them lowers it (in the simulation from 6.7 to 2.1) | Yes |
| **2. Effective number of trials**, spread of pure luck | Correlations are measured well; clusters mean something | Choice of clusters, window and correlation cut-off; adding near-copies | **No**: needs each trial's daily returns, so nearly all trials would have to be run again |
| **3. Count per family**, then correct across families | Families are fixed beforehand | Splitting or renaming a family; without the second step it hardly corrects at all | Partly: strategy names, no study field |
| **4. False discovery rate** over studies (Benjamini-Hochberg; Benjamini-Yekutieli for any dependence) | One honest p-value a study; the list of studies is complete | Adding easy, surely true studies buys room for weak ones; old verdicts change as new studies arrive | Partly: no p-values stored |
| **5. A higher hurdle**, t of at least 3 | About as many hidden tests as in the literature it came from | Trying more rules: the hurdle doesn't move | Yes, from each study |
| **6. One named main test, paid from a fixed budget** | The test was named before the data was seen; its p-value is honest | Naming it afterwards; reusing data already looked at; calling a second try a new study | Not yet: needs a short record per study, from now on |
| **7. Forward data only** | The market stays similar | Watching daily and stopping at a good moment; running many at once | Yes, but far too slow alone (section 5) |

## 3. Measured by simulation

`docs/research_journal/scripts/2026-12-22-multiple-testing-simulation.py`: 2,000 made-up programmes, fixed seed, about 35 seconds, about 200 MB. Each
programme has 60 studies: 50 with 1 to 8 rules over 2 to 20 years, and 10 engine studies with 24 settings refitted in walk-forward windows. That makes 240
rules and 4,230 correlated trials, with a spread of 1.83 (real: 1.74) and a hurdle of 6.7 (real: 7.1, from more trials).

*False* is the chance that at least one useless idea passes in the whole programme. The other columns are the chance that one truly good idea passes.

| Method | False | 5 years: gain 0.3 / 0.5 / 1.0 | 10 years: 0.3 / 0.5 / 1.0 | 20 years: 0.3 / 0.5 / 1.0 |
|---|---|---|---|---|
| 0. No correction, any rule with t of at least 2 | 90.5% | 9 / 19 / 60% | 15 / 33 / 88% | 25 / 59 / 99% |
| 1. Today | 0.0% | 0 / 0 / 0% | 0 / 0 / 0% | 0 / 0 / 0% |
| 2a. All trials, spread of luck | 0.0% | 0 / 0 / 0% | 0 / 0 / 2% | 0 / 0 / 19% |
| 2b. Effective trials (32), spread of luck | 1.4% | 0 / 0 / 7% | 0 / 2 / 28% | 1 / 7 / 76% |
| 3a. Each study on its own | 54.2% | 2 / 6 / 33% | 4 / 14 / 67% | 8 / 33 / 96% |
| 3b. The same, corrected across studies | 1.7% | 0 / 0 / 4% | 0 / 1 / 20% | 0 / 4 / 69% |
| 4a. False discovery rate 10%, Benjamini-Hochberg | 7.0% | 1 / 1 / 13% | 1 / 4 / 43% | 3 / 13 / 87% |
| 4b. The same, Benjamini-Yekutieli | 1.2% | 0 / 0 / 6% | 0 / 1 / 28% | 1 / 7 / 76% |
| 5. Any rule with t of at least 3 | 20.8% | 1 / 3 / 23% | 2 / 8 / 55% | 5 / 21 / 93% |
| 6a. One named test, 1 point each | 2.5% | 0 / 1 / 14% | 1 / 4 / 43% | 2 / 13 / 87% |
| **6b. One named test, 3 points each** | **7.0%** | 1 / 3 / 23% | 2 / 9 / 56% | 5 / 23 / 94% |
| 6c. One study spending 10 points | (see below) | 3 / 7 / 37% | 5 / 17 / 71% | 10 / 37 / 98% |
| 6b cheated: the best rule named afterwards | 21.9% | as 6b | as 6b | as 6b |

If all 60 studies spent 10 points the false rate would be 21.2%, but that is 600 points and the budget has 200. With the 200 points fully spent the
rate is about 10% a year at most in the ordinary cases simulated, not counting large losses nobody declared, however the points are divided.

**This table describes the test before its error factor of 1.10.** The test as built makes fewer false passes and also has less power. Calculated for
normal returns, 5, 10 and 20 years at gains of 0.3 / 0.5 / 1.0:

| As built | 5 years | 10 years | 20 years |
|---|---|---|---|
| 1 point | 0 / 1 / 8% | 0 / 2 / 32% | 1 / 8 / 80% |
| 3 points | 0 / 2 / 15% | 1 / 5 / 46% | 3 / 15 / 89% |
| 10 points | 2 / 4 / 28% | 3 / 11 / 63% | 7 / 28 / 95% |

What this shows:

- Methods 5 and 6b (before the factor) have the same power, but 6b makes a third of the false passes: naming one test is what saves the budget.
- Methods 2 and 3b are strict twice over. They ask for 95% certainty of beating the *luckiest* useless trial.
- Naming the test afterwards triples the false rate, so the record made before the run is the whole protection.
- No method finds a gain of 0.3, and none finds 0.5 reliably, even with 20 years.

**The existing forward gate**, 90% confidence only (in reality the minimum trades and the backtest band make it somewhat stricter):

| Looked at | A useless challenger passes within a year | At least one of six, if unrelated | True gain 0.5 / 1.0 passes |
|---|---|---|---|
| Every evening from week 8 (today; week 4 for intraday, so more there) | 36% | 93% | 50 / 66% |
| Once a quarter | 21% | 76% | 35 / 52% |
| Once, after a year | 10% | 46% | 22 / 39% |
| Once, after 8 weeks | 10% | 46% | 14 / 19% |

The repository's own bootstrap passed 13% of useless challengers at a single look after 40 sessions, so its "90%" is slightly generous on short records.

**Limits.** The returns are weekly, roughly bell-shaped with changing volatility, and all power is for a study's named rule. Real returns can have rarer
and larger losses, above all when selling options, and then every method here is too optimistic. The evening looks use a formula, not the full bootstrap.

## 4. Recommendation: one named test, paid from a yearly budget

**Target: about a 10% chance at most of any false research pass per calendar year in the ordinary cases simulated, not counting large losses nobody declared, and about 5% for a false confirmed result (a step that was not built).** The second figure holds
because a useless idea has about an even chance of a positive year on new data (more for strategies with many small gains and rare large losses, such as selling options). Over five years that adds up to 41% and 23% for at least one if the years are independent (never more than 50% and 25%), so
even a confirmed result is not certain.

### Constants, fixed beforehand

| Constant | Value | Why |
|---|---|---|
| Yearly error budget | 10% | A pass only opens the door to paper trading; no money is at risk yet |
| Points a year | 200, each worth 0.05% | Room for about 65 studies at 3 points; unused points expire on 31 December |
| Price of a study | 1, 3 or 10 points, chosen before the run | 1 needs t of 3.62, 3 need 3.26, 10 need 2.83 (with the error factor of 1.10; 3.29, 2.97 and 2.58 before the audit). Few and well-founded studies get a fair chance |
| Main tests per study | 1 | Several main rules must split the points; everything else in the study can only be a lead |
| Test | One-sided, on the daily gain over the benchmark named beforehand, after 1x costs, with errors that allow for five-day dependence | SPEC's trading horizon is up to five days |
| Smallest sample | 252 sessions and 30 separate trades or event dates; with fewer than 100, t is judged with that number as the sample size | t is unreliable for rare trades |
| Forward test | 252 sessions, judged once, on the date fixed at the start | Looking more often raises false passes |

### What counts as what

1. **Lead**: the study meets its own pre-registered bars (such as t of at least 2). Worth following, never called a winner.
2. **Research pass**: the named test meets the t its points bought, **and** all existing bars hold: the study's own, 2x costs, delay, random entries,
   the other robustness checks. The points replace only the deflated Sharpe line.
3. **Confirmed**: a research pass, then 252 paper sessions with a gain above zero after costs and a Sharpe inside the backtest's band.
4. **Champion**: the existing forward gate stays, but only a research pass may be promoted and the gate is judged on fixed dates (decision 2 below).
   Live trading stays a separate step that needs a person's explicit approval.

A failure in step 2 means "undecided" unless the result also rules out a useful gain; the study should give the range of gains still possible.

The holdout stays as it is, but it is a weak test: half a year is so short that a strategy with a true Sharpe of zero reaches its 0.5 floor about 36% of
the time.

### Old trials

- All 27,335 stay in the registry and the count goes on. The old deflated Sharpe stays in reports as information, without pass or fail.
- Recorded verdicts stay as they are and are **not** judged again. Nothing from before the start date can be a research pass.
- An old idea can try again only as a new study with points, on data that no earlier version of it has used: later sessions, other markets or earlier
  years. The data that suggested an idea can't confirm it.
- Studies registered but not yet run can finish under their old bars as leads, or be registered again with points before they run.

### Future trials

Before a study runs, one record is committed and entered in the registry: the question, the main rule, the benchmark, the test, the dates, the points, and
**which data has already been seen by related work**. Points are spent when the study is registered, whatever happens afterwards. A run without points is
exploration: unlimited, still counted, never a pass. Searching for parameters is allowed inside walk-forward training windows, because the main test
sees only the stitched test windows.

### Ways to cheat that remain

- Running first and registering later. Git and the registry's time stamps must show the order, and the code should refuse otherwise.
- Not admitting that data was seen. No program can detect this fully; the audit before each merge should check it.
- Starting a renamed second try. It costs new points, so the yearly cap holds, but its data is no longer unseen.
- Raising the budget in a good year. Constants may change only on 1 January, with a written reason.

### Why not the others

- **2** can't be computed from what is stored, and it depends on how clusters are drawn. **3** depends on what is called a family.
- **4** is the closest alternative. Its verdicts change as studies are added, and if several ideas really work it allows more false ones beside them. An
  "online" version for studies arriving one by one exists (Javanmard and Montanari) but is harder to explain and to check.
- **5** is the simplest. It doesn't get stricter as more is tested, and at the project's pace that matters.

## 5. How much evidence it takes

Years of data for an 80% chance to pass, with the error factor of 1.10 for the three priced tests. It is the same for a backtest and for paper trading:

| True gain (annual Sharpe) | One single test at 5% | 10 points | 3 points | 1 point |
|---|---|---|---|---|
| 0.3 | 69 | 150 | 187 | 221 |
| 0.5 | 25 | 54 | 67 | 80 |
| 1.0 | 6 | 14 | 17 | 20 |
| 2.0 | 2 | 3.4 | 4.2 | 5.0 |

- **Paper trading can't prove a gain of 0.3 or 0.5 in a useful time.** One year shows a positive gain 62% of the time for a true 0.3 and 69% for 0.5,
  against 50% for a useless idea. The forward year catches broken strategies and false backtests; it is not proof.
- It also rejects good ideas: about 31% of those with a true gain of 0.5, and 16% with 1.0.
- **What does help is staying close to the benchmark.** If a strategy with SPY's volatility has a correlation of 0.9 with SPY, raising the Sharpe by 0.5
  is a gain of about 1.1 per unit of tracking risk. That takes about 11 years with 10 points instead of 54. With a correlation of 0.5 there is no such help.
- Longer histories and other markets help. More trades help only if they raise the Sharpe itself.

## 6. Code changes, for later

All of these files are protected, so a person has to approve them.

1. **`walkforward/research/study_budget.py`** (new): points to required t, points spent in a year, the verdict. *Tests:* t for 1, 3 and 10 points against
   known values; the 201st point refused; year change; small samples; a check that made-up useless studies stay below 10%.
2. **`configs/system.yaml` and `walkforward/config.py`**: a `research.study_budget` section with the constants above. *Tests:* invalid values refused.
3. **`walkforward/research/registry.py`**: a table `studies` (registration, commit, main rule, benchmark, test, dates, data seen, points) and a table
   `study_results`; a study ID on runs and trials, empty for old rows. Registrations can't be changed or deleted. *Tests:* an old database opens unchanged with the
   same trial count; a result without an earlier registration is refused; a second result is refused.
4. **`walkforward/research/runner.py`, `models/train.py`**: accept a study ID; the deflated Sharpe becomes information (no pass or fail); store the daily gain of
   each main test. *Tests:* the tally of checks no longer includes it; `wf reproduce` still matches old runs.
5. **`wf study register`, `result` and `budget`**: one way in for engine runs and for study scripts, which now write trials by themselves.
6. **`walkforward/live/promotion.py`, `live/champion.py`**: require a research pass and judge on fixed dates. *Tests:* a good forward record without a pass
   isn't promoted; no verdict between dates; demotion still works every evening.
7. **Reports, dashboard, digest**: show lead, research pass or confirmed, and the points left. Then the protected-path list, SPEC §2, §7.2, §8.3 and
   §10, README, roadmap and the agent's instructions.

Steps 1 to 3 first, then a check on made-up studies, then the rest. Start on 1 January 2027 with a full budget.

## 7. What a person has to decide

Questions 1 and 2 were answered with yes (decision at the top of this page).

1. **Adopt method 6 with a 10% yearly budget?** With 5% (100 points) false passes halve, and either half as many studies fit or each needs a higher t.
   Keeping today's rule is also possible, but then it should be described as information, because it can't tell good from bad.
2. **Change the promotion gate?** Recommended whatever the answer to 1: judge challengers on fixed dates instead of every evening, and promote only
   strategies with a research pass. One look after 252 sessions is the strict choice; once a quarter is faster but passes useless ones twice as often.
3. **Accept that most results will be "undecided"**, and that the budget allows about 65 studies a year at 3 points. That many have already been written up.
   Exploration stays unlimited; claims don't.

## Sources

None was read in full. Those marked "abstract" were read as an abstract or a summary of it, the others only as search results or secondary descriptions.

- Bailey and López de Prado (2014), [The Deflated Sharpe Ratio](https://papers.ssrn.com/abstract=2460551) (abstract; formula as in this repository's code).
- López de Prado and Lewis, [Detection of false investment strategies using unsupervised learning methods](https://www.bohrium.com/paper-details/detection-of-false-investment-strategies-using-unsupervised-learning-methods/812756477998530561-5732) (search result): clusters as the number of trials.
- Harvey, Liu and Zhu (2016), [... and the Cross-Section of Expected Returns](https://nber.org/papers/w20592) (abstract): a new factor needs t above 3.0.
- Benjamini and Yekutieli (2001), [The control of the false discovery rate in multiple testing under dependency](https://projecteuclid.org/journals/annals-of-statistics/volume-29/issue-4/The-control-of-the-false-discovery-rate-in-multiple-testing/10.1214/aos/1013699998.pdf) (abstract).
- Javanmard and Montanari (2015), [On Online Control of False Discovery Rate](https://arxiv.org/abs/1502.06197) (abstract).
- Genovese, Roeder and Wasserman (2006), [False discovery control with p-value weighting](https://www.stat.cmu.edu/tr/tr811/tr811.html) (search result): weights fixed beforehand
  that share out one error budget, the idea behind the points.
- Romano and Wolf (2005), [Stepwise multiple testing as formalized data snooping](https://uzh.ch/cmsssl/econ/dam/jcr:ffffffff-935a-b0d6-ffff-ffffa286d4d1/etca.pdf) (search result): correction inside a study with several rules, if it is ever
  needed.
