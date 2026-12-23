# 2026-12-23: a ranking model on many weak daily signals in mid and small caps

**Closed.** It ran once, on 2026-12-23 from 02:31 to 02:45 ET, from commit 1689f20, which holds this entry's rules and the script. Eight of the nine conditions failed. The rules below are as they were written before the run; only this paragraph and "Result" were added.

## Result

2,038 sessions, 2018-05-10 to 2026-06-18 (predictions start on 2018-05-02; the books are compared once all five are invested), average of five books, run `20261223-074538-4446ea8c`, three trials in the registry.

| After costs, a year | Model (LightGBM) | Ridge | Five-session limit | All eligible stocks (basket) | SPY |
|---|---|---|---|---|---|
| Return | **4.2%** (6.2% before costs) | 5.6% | -0.2% | 9.4% | 15.2% |
| Return at 2x costs | 2.2% | 4.0% | -6.2% | | |
| Sharpe | 0.30 | 0.33 | 0.19 | 0.51 | 0.83 |
| Deepest fall | -62% | -53% | -68% | | |
| Daily gain over the basket (t) | +0.13 bps (0.04) | -0.23 (-0.08) | -1.58 (-0.44) | | |
| Daily gain over SPY (t of the worse test) | -1.60 bps (-1.33) | -1.96 (-1.35) | -3.31 (-1.77) | | |

The five books' own Sharpes range from 0.19 to 0.38 (ridge 0.28 to 0.40).

*The model's yearly return is far below the basket's although its mean daily gain is about zero,* because it picked volatile stocks: the median stock it held had swung 59% a year over the last 126 sessions, against 35% for all eligible ones. So its book swung 39.5% a year against the basket's 22.6%, and compounding takes about half the squared swing: 7.8 points a year against 2.6.
The number of names isn't the reason: random books of 20 swung about 23% (audit). The book also moved about 1.5 times as much as the basket (beta 1.49), so for the risk taken it did worse than the basket, not equally well. *The audit rebuilt both models and the basket from the stored inputs: the daily returns are the same.*

| | Rule | Found | |
|---|---|---|---|
| 1 | t of 2.58 over the basket | 0.04 | fails |
| 2 | t of 2.58 over SPY, Sharpe above SPY's | -1.33; 0.30 against 0.83 | fails |
| 3 | above both at 2x costs | -0.54 bps a day against the basket, -2.37 against SPY | fails |
| 4 | above the basket in both halves | -2.6 bps a day, then +2.8 | fails |
| 5 | with any one year left out | below zero without 2020, 2022, 2025 or 2026 | fails |
| 6 | better than 95% of the random books | 4.73 bps a day against 4.69 | holds, barely |
| 7 | before costs better than ten models on shuffled labels | +0.79 bps a day; four of the ten did better (+1.82, +1.71, +1.56, +0.96) | fails |
| 8 | without the five best names | -27% in sum instead of +2.6% | fails |
| 9 | harsher endings and no split-like jumps | -0.02 bps a day (endings alone +0.14, jumps alone -0.03) | fails |

- **The ranking itself is close to nothing:** rank correlation with the next week's return 0.011 (t 1.5), ridge 0.014 (t 1.6).
- *Rule 6 alone shows no skill,* as said before the run: the model avoids stocks that are dear to trade, the random books don't.
- *Costs* were 1.9% a year, with 6.1 of the 20 names replaced at an average decision. They aren't the reason: before costs the gain is +0.79 bps a day, about 2% a year (t about 0.2), as weak as with shuffled labels.
- *The breaks* set to zero would have cost the book 2.0% and the basket 1.3%, so leaving them out didn't hurt the model's case.

**So, by the rules set before:** no second list of inputs, no other settings, label, number of names or holding time on these companies, and the reserve isn't used for it. As expected: these published effects, combined, didn't pick better stocks here.

**Question.** No rule tried on the companies ranked 101 to 1,500 has passed; one lead is open (insider purchases, open to close). Does a model that combines 31 weak daily signals pick 20 of them that beat the average one, and SPY, after what a $1,000 account pays?

**Exploration, on the open half only.** Half of these companies are reserved (SPEC §9.4). This study loads, trains on and tests the other half. It can't earn a research pass. It can only close the idea, or make it worth one main test on the reserved half in 2027.

## Pre-registration (rules fixed before any model was fitted to real data)

**Hypothesis.** Small mispricings that no single rule can turn into money add up when a model weighs them together, more so in stocks with fewer professional investors. Gu, Kelly and Xiu (2020, "Empirical Asset Pricing via Machine Learning") found that trees and neural networks do best, "in some cases doubling the performance of leading regression-based strategies" (working paper); recent returns, liquidity and volatility mattered most.
*Mechanism:* investors react too slowly to news and results (momentum, reaction to results, insider purchases) and are paid for taking the other side of hurried trades (reversal, volume shocks).

**Why it will probably fail.**
- Later work (Avramov, Cheng and Metzker 2023, "Machine Learning vs. Economic Restrictions", Management Science 69(5)) finds that the gain shrinks a lot without microcaps, distressed stocks and volatile markets, and again after trading costs, because turnover is high. It also finds that long positions and recent years stay profitable, which speaks for this test. We have no microcaps (the smallest name trades $10 million a day) and pay costs. Both papers were checked by the auditor from abstracts and search results on 2026-12-23, not in full.
- Published effects have shrunk since publication, and all our test years are after most of them.
- In these stocks reversal, post-earnings drift, one-month momentum, breakouts, buybacks, sharp moves and lagging small caps have not passed, partly not even before costs. Insider purchases showed a gain only from open to close on the first day, which this trade doesn't catch. Models on the 100 largest stocks failed too (2026-12-17-lgbm-daily).

**Known when written.** Those studies used both halves of the companies and the same years. The choice of inputs is therefore not blind: it leans on the literature, not on what passed, because nothing did. The breaks below were found by looking at the largest price moves and the volume of the same day, never at an input next to a later return.

### Sample
- *Companies:* `us_broad:mid` and `:small`, dead ones included, without the reserved companies: 2,092 tickers, about 650 stocks a day. The script drops reserved companies through `OpenHalf` and stops if one is among the names it loads or finds in the stored panel.
- *Eligible at a close:* on the list in force, close of $10 or more, average volume of $10 million or more a day (60 sessions), 60 sessions of history, no break (below) in the last 21 sessions.
  Limits set before any result: below $10 and $10 million the measured spreads rise steeply. The cost study advised $25 million; we take $10 million for more names, and each stock pays its own tier's cost.
- *Time:* bars from 2016-01-04, training rows from 2016-05-02, predictions from **2018-05-02 to 2026-06-18** (the research cutoff). No holdout.

### Inputs: 31, one list, no selection
All known at the close of day t. Each is turned into its rank among the day's eligible stocks (-0.5 to 0.5; unknown is 0, the middle).

| Group | Inputs |
|---|---|
| Returns | 1, 5, 21, 63 sessions; 126 and 252 sessions without the last 21 |
| Against the industry (first two digits of the SEC code) | 5 and 21 sessions less the industry's mean; the industry's own 21 |
| Night and day | sum of 21 overnight moves; of 21 open-to-close moves; place of the close in the day's range |
| Risk | volatility 21; own volatility and beta to SPY 126; mean daily range 21; best day of 21 |
| Volume and liquidity | today's and the week's dollars against 60 sessions; a month's against 126; average dollars 60; price impact 21 (Amihud); price |
| Distance | from the one-year high and low |
| Results (8-K item 2.02) | sessions since the last; the stock's move on that day less the average stock's (63 sessions long); results came in the same week a year ago |
| Insiders | dollars bought by officers and directors in 21 sessions against volume; purchases in 63 |
| Season | average return of the coming 21 sessions one, two and three years ago |

A filing counts for a session if it was public 15 minutes before that session's close.

### Label
Return from the **close of t+1 to the close of t+6**, less the average eligible stock's. Dead tickers with their settled loss. For training only, the day's highest and lowest 1% are cut to the 1st and 99th percentile.

*Why closes and not opens, as first planned:* the trade must match prices whose cost we have measured. At 09:31 the table asks 42 to 63 bps a side at $25-100 million a day (57 to 69 at $10-25 million), in the last half hour 6 to 8 (8 to 10). A day's wait costs part of the fast signals, but the open would cost several times any edge seen here.

### Models: two, fixed settings, no search
- **Main: LightGBM,** 300 trees of 8 leaves, at least 5,000 rows a leaf, learning rate 0.02, half the rows and inputs for each tree, L2 penalty 10. Squared error.
- **Baseline: ridge** with a penalty of 0.01 for each row. For comparison; it can't rescue the main one.
- *Walk-forward:* refitted every 126 sessions (17 times) on all earlier rows. The label of the last training row ends five sessions before the first prediction (purge plus an embargo of 5).

### Trade
- Decide at the close of t, trade shortly before the close of t+1, every five sessions. Long only, fully invested.
- **20 names.** A held name stays while its prediction is in the best fifth of the day. Free places go to the highest predictions *after* the name's own round trip. New names share the freed money equally, at most 10% each; held ones aren't resized. A stock that doesn't trade isn't bought, and one that is halted stays until it trades.
- **Five books,** one for each start session of the week. The result is their average, so no lucky weekday. A single $1,000 account has one book and is less even: the range of the five Sharpes is reported.
- *Holding time.* The system sells after five sessions. Here a name may stay longer, because the decision is renewed each week. The row "five-session limit" shows what selling and buying back every kept name would cost.

### Costs
`configs/costs/us_stocks_intraday.yaml`, last half hour before the close (75th percentile of measured quotes), plus the table's impact for a $50 order, plus 2 cents a sale (SEC and FINRA fees, each rounded up to a cent; 4 bps of $50). About 10 bps of spread for an average eligible stock, so **14 to 15 bps a round trip**. 2x doubles everything.
The price is the official close; the order would go out a few minutes earlier, because fractional orders can't use the auction. That difference is taken as noise.

### Benchmarks
- **The basket:** all eligible open companies in equal parts, the same dates, prices, exposure and spreads (no cent fees, it holds hundreds of names). It shows whether the model can choose.
- **SPY** with distributions: whether any of this is worth having.
- **500 random books** with the same number of changes on each date, at their own costs.

### Verdict: all nine, or the idea is closed
For the main model at 1x unless stated:

| | Rule |
|---|---|
| 1 | Daily gain over the basket: **t of 2.58 or more** in the registry's own test (Newey-West, 5 lags, error times 1.10) |
| 2 | Daily gain over SPY: the same **2.58**, tested as a main test would be, with and without its exposure to SPY and TLT, the worse one; and a Sharpe above SPY's |
| 3 | At 2x costs still above the basket (at 2x) and above SPY |
| 4 | Above the basket in both halves of the sample |
| 5 | Above the basket with any one calendar year left out |
| 6 | Better than 95% of the random books |
| 7 | Before costs, a larger gain over the basket than each of 10 models trained on labels shuffled within each day |
| 8 | Above the basket without what the five best names added |
| 9 | Above the basket with unexplained endings at -60% instead of -30% and all split-like jumps left out, both at once |

- *Rule 6 partly rewards cheap names:* the model weighs costs, the random books don't. Passing it alone doesn't show skill in picking stocks; rules 1 and 7 are there for that.
- *Rule 9 also removes real news:* 11 of the 30 largest falls and 9 of the 30 largest rises look like splits, and most are real. So its two parts are also reported one by one. The verdict uses both together.

**All nine: a lead,** worth one main test of 10 points on the reserved half in 2027. **Anything less: closed.** Then there is no second list of inputs, no other settings, label, number of names or holding time on these companies, and the reserve isn't used for it.

*Where 2.58 comes from.* 10 points ask for p of 0.005, a t of 2.58 over 2,038 sessions. The reserved half has the same years and about as many companies, so the same gain passes there about half the time if it scores 2.58 here. That is a true Sharpe of the gain of about 1.0, for which the reserve's planning figure is 29 to 50%. An even chance is the least that justifies using up a sample that exists once.
It is a kind estimate: whatever passes here is probably partly luck. And the halves share their years, so a market-wide accident would help both.

*How large is that?* If the book strays 8% a year from its benchmark (an assumption, not a measurement), it needs about 8% a year after costs, or 16 bps a week.

### Counted trials: three
LightGBM, ridge, LightGBM with the five-session limit. Not trials: random books, shuffled labels, the 2x costs and the data checks, because none of them can be chosen. All rows are reported whatever they show.
*Also shown, never for the verdict:* what the days of a break, set to zero below, would have added to the book and to the basket.

**Expected:** closed, about nineteen times in twenty (a judgement). Most likely a small gain over the basket before costs that costs mostly eat, and nothing against SPY, because the average small company did worse than SPY in these years.

## Data, checked without looking at inputs next to returns

Built on 2026-12-23, 01:00 ET: 2,092 tickers, 2,630 sessions, 1,650,100 rows, 1,645,636 with a label.

| | 2016 | 2018 | 2020 | 2022 | 2024 | 2026 |
|---|---|---|---|---|---|---|
| Stocks a day | 660 | 658 | 631 | 644 | 643 | 651 |
| Share trading $10-25 million a day | 20% | 10% | 8% | 2% | 3% | 0% |
| Mean round trip, spread and impact, bps | 11.8 | 10.8 | 10.6 | 9.8 | 10.1 | 8.3 |
| With a results filing in 126 sessions | 90% | 89% | 88% | 88% | 88% | 87% |
| With an insider purchase in 63 sessions | 9% | 12% | 15% | 13% | 11% | 14% |

- **Lookahead:** on three days (2017, 2021, 2024) all inputs were rebuilt from bars, corporate actions and events up to that day only. None changed.
- **Industry** known for 99.7% or more of the rows. A year's return is unknown for 9%, the reaction to results for 15%.
- **Large moves while a stock could be held:** 1,207 over 25%, 129 over 50%, 12 over 100% (largest: RETA +199%, a drug approval, and RXDX +166%, trial results). 23 of the 129 came on less than three times the usual volume; the list was read, and what is left looks like real moves (March 2020, GME, TAL, RGC, SMX), without checking each one.
- **Long halts:** no stock that a book could hold came back after more than 20 sessions without having been settled first. The 41 that did come back much later (other companies with the ticker, or the same one, such as NBIS and LK) were closed at the project's estimate of the ending. The script stops if a later table holds an unsettled one.
- **Endings while a stock could be held:** 344. Of these 324 mergers, renames or quiet ends at the last price, 18 unexplained (-30%), SIVB (-100%), LK (-43%).
- **Few falls remain that look like missing splits,** but not none. Rule 9 tests that.

**Breaks.** On these days the stored price jumps although a holder gained or lost nothing like it. The return is set to zero, no label crosses the day, and the stock is out for 21 sessions. For the strategy, the basket and the random books alike.

| Day | Ticker | What happened |
|---|---|---|
| all | | spin-offs on file (228 in the main table, 31 more filed under earlier tickers) |
| 2017-05-01 | ETP | merged into Sunoco Logistics, which took the ticker: 1.5 new units for one |
| 2017-05-30 | SLGN | 2:1 split missing |
| 2017-11-02 | TWO | reverse split together with the distribution of Granite Point shares |
| 2018-07-02 | ALV, DDR | spin-offs of Veoneer and Retail Value |
| 2019-11-20 | GCI | New Media took the ticker with the merger |
| 2020-04-01 | ARNC | Howmet and Arconic separated |
| 2020-07-01 | PPLI | IAC and Match separated |
| 2020-12-01 | AAN | PROG and Aaron's separated |
| 2022-12-12 | BAM | Brookfield Asset Management separated |
| 2026-02-02 | AZN | one depositary share became half an ordinary share |
| 2026-02-27 | RNA | bought for cash by Novartis, a new small company took the ticker |
| | AQB, EVHC, HRI, UHAL | known from 2026-12-22-frequent-stock-rules |

The events are named from general knowledge and the size of the jump, not from filings. They were found among moves over 20% on calm days with ordinary volume, and moves over 15% with a corporate action the same day.

In all, 59 breaks fell on days when a stock could be held.

**Known faults that stay in**
- *Doubtful, left as they are:* DVMT 2018-12-24 (-22%, during its exchange for Dell shares), QRTEA 2020-09-15 (-28%, a distribution of preferred shares), LNW 2025-11-13 (moved to Sydney, settled as an unexplained ending with a loss of 30%). All three only take money away.
- Longer inputs (a year's return, distance from the high) still contain the breaks after the 21 sessions.
- *Industry codes are today's.* A company that changed its business has its new code in all years. Only the three industry inputs use it, but it is a small look ahead.
- Results dates are unknown for about 12% of the rows, 6-K filers among them. "Results came in the same week a year ago" is then 0, not unknown.
- The history of some companies starts only after a restructuring (docs/broad_universe.md), which flatters every long-only book, the basket included.
- The vendor's data is as stored today. The truncation test rebuilds prices with the corporate actions known on the day, but can't undo later corrections.

## What this uses up
Backlog and SPEC keep volatility, liquidity and overnight rankings in mid and small caps as unseen. On the open half they won't be any more, and only as inputs of this model: no table by single input is made, before or after the run. Insider **sales**, 10-K, 10-Q and 13G filings stay untouched.
The insider purchases kept for January (2026-12-22-insider-same-day) are partly among the two insider inputs, for open companies. The trade here starts at the close after the filing is known, so their return from open to close on the first day is never measured next to the purchase.

## If it becomes a lead: the main test in 2027 (a plan, not a registration)
Its own entry. The same script, inputs, settings and trade; models trained **on the open half only**, as here, and used on the reserved companies. So no reserved return is seen in training. Benchmark SPY, 10 points, bars `cost_stress` and the basket of the reserved companies. The script then ends with `Registry.record_main_run`.
*Known gap:* a pass from a script has no strategy config, so it can't lead to a promotion yet (roadmap, "Next", 9). An engine version would be needed, and the owner's decision on holding longer than five sessions.

## Commands
The study writes the registry, so it runs in a one-off container, as in 2026-12-22-volatility-gate-clean-list. Code, entry and configs come from a **frozen worktree** at the commit and an image built from it; data and experiments stay in the main checkout, because the main checkout's compose file mounts them.

- `prove` runs **in the frozen worktree**. It checks that everything is committed and writes the commit and the files' hashes to the main checkout's `experiments/`, where the container reads them.
- `build` stores the commit it was proven for. `study` refuses if a file differs from the proof (code, configs, the cost table), if the panel comes from another commit or version of the script, or if the study has already run.

In PowerShell. `$F` is the frozen worktree, `$O` a compose file that sets `services: cli: image:` to the tag built from the commit:

```
$M = "C:/Repos/WalkForward"; $F = "<frozen worktree>"; $O = "<override file>"
$S = "docs/research_journal/scripts/2026-12-23-ml-small-caps.py"
$C = "compose", "-f", "$M/docker-compose.yml", "-f", $O, "run", "--rm", "--no-deps", "-v", "${F}/docs:/app/docs:ro", "-v", "${F}/configs:/app/configs:ro", "--entrypoint", "python", "cli"
Set-Location $F; $env:PYTHONPATH = $F             # the worktree's own code, not the main checkout's
& "$M/.venv/Scripts/python.exe" $S check          # host, 1 minute: made-up data
& "$M/.venv/Scripts/python.exe" $S prove "$M/experiments"
docker @C $S build                                # 2 to 5 minutes: data/ml_small_caps/, about 430 MB
docker @C $S study                                # once; 12 minutes on the host with random numbers of the same size, allow 15 to 30
docker @C $S report                               # prints the stored result again
docker @C $S register                             # only if the report says so
```

**If the registry is locked,** `study` tries again for five minutes. The result and its run id are stored before, so nothing is lost: `report` then warns "NOT FULLY IN THE REGISTRY", and `register` finishes the job without logging a trial twice. Nothing may be written about the result before that. Never delete `ran.txt` for this reason.
**If the study stops before it has a result** (`report` says so), a person may delete `data/ml_small_caps/ran.txt` and start it again, only on the same commit and only if nothing but progress lines was seen, and notes it here.

The study uses 12 threads and about 2 GB of memory, `build` up to 6.5 GB for a minute. Not between 01:45 and 02:30 ET.
