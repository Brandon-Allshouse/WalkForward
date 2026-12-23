# 2026-12-22: the champion's volatility gate again, on the cleaned list

**Result (2026-12-23): the gate fails at 1x, the shadow is the first to go when its place is needed.** Written 2026-12-22, before any gated run on the cleaned list, committed in b9b195e, run on 2026-12-23 from 00:23 to 03:59 ET. The result is at the end; the text before it is as it was committed.

**Question.** Does it help the champion to buy nothing while SPY is volatile, when both are measured on the cleaned top-100 list and over 15 start dates instead of one?

**Why again.** The gate `volrank80` was the only one of eight that passed (2026-12-18-regime-filters): Sharpe 0.88 against 0.67. Both were measured on the old list, with its missing dividends and duplicate tickers, and at a
single start date. On the cleaned list, averaged over 15 start dates, the champion alone fell from 0.68 to 0.43 (2026-12-21-champion-clean-universe). The gated version was never repeated, yet it holds one of six shadow places.

**This is exploration and can't be a pass.** The gate was chosen on these same days, so the data has been seen. It costs no points (SPEC §7.2), and nothing can be promoted because of it. It only decides whether the shadow deserves its place.

## Pre-registration

**Known when written.** All results of the two entries above, and that the gate's gain sat in 2018-2021: the gated version trailed in each of 2022-2025. No gated result on the cleaned list exists.

**Runs.** The champion's rules, sweep (lookback and hold 1, 3, 5) and walk-forward (24 months to choose, 6 to trade) on `us_broad:large`, 2016-05-02 to 2026-06-18, out of sample from 2018-05-02:
- *without the gate* (`configs/strategies/regime/clean_list_ungated.yaml`) and *with it* (`clean_list_gated.yaml`: no purchases while SPY's 20-day volatility is in the top fifth of its last 252 sessions; the running shadow's settings);
- at the 15 start dates of the restatement: **30 runs at 1x costs first**. The same 30 at 2x follow only if (a), (b) and (d) below all hold at 1x. Otherwise the verdict is already certain, and 2x is not run.

**The start dates need a longer warm-up.** The restatement gave each window 10 to 24 sessions of history, which sets the days on which it rebalances. The gate needs 272. With 10 to 24 it would be unknown, and therefore on, in every six-month
test window, and the two versions would be the same. So both get 310 to 324 sessions. The extra 300 are a multiple of 3 and of 5, so the rebalance days out of sample stay those of the restatement. The champion is run again with
the same history, because the earlier runs also used an older table of delisted stocks. Its 15-start book should come out near 0.43; if it is more than 0.10 away, the cause is looked for before anything is concluded.

**Main question, fixed now:** the gain is the Sharpe with the gate less the Sharpe without it, at the same start and cost. The shadow **stays** if all four hold:
- (a) the mean gain over the 15 starts at 1x is at least **0.15**;
- (b) the gain is above zero in at least **12 of 15** starts at 1x;
- (c) the mean gain at 2x is above zero;
- (d) the mean gain at 1x stays above zero whichever calendar year is left out.

**Otherwise** the shadow is the first to go when another one needs its place. It isn't stopped before that, since it costs nothing, and the gate is not tried again with other thresholds. The deepest fall is reported, but a smaller one alone doesn't save
the shadow: simply holding more cash achieves that too.

**How much luck is in it.**
- The first study's gain of 0.20 came with a 23% chance of being zero or less, which means a standard error of about 0.27. For an average over 15 starts I assume 0.20 to 0.27 (not measured). A useless gate then reaches 0.15 in 23 to 29% of
  cases by (a) alone, and the best of eight useless ones, if they were independent, in about nine cases out of ten.
- On these days the chance is higher still, because the gate was picked for doing well on them. So a "stays" is weak evidence; a "goes" says more.
- The 15 starts share the same days and mostly the same stocks. 15 out of 15 is not 15 confirmations, and (b) mainly guards against one lucky start.
- Also reported: a 95% range for the gain of the two 15-start books, from 5,000 draws of 20-session blocks. It ignores that the gate was selected.

**Months in which the gate is unknown.** The bars start in January 2016, so the gate is on until 2017-02-01: 190 of the 504 sessions of the first training window and 61 of the 504 of the second. In no session out of sample. It can
only affect which lookback and hold the first two test windows (May 2018 to April 2019) use.

**Other limits.**
- The list starts in April 2016, so in the first three training windows all 15 starts rebalance on the same days. Their choices for May 2018 to October 2019 differ less than in the restatement, alike for both versions.
- The gate also changes which lookback and hold get chosen. Part of any difference is that choice, as in both earlier studies.
- Costs are the flat ones of the restatement.

**Trials logged:** 170 a run (17 windows x 9 settings, plus 17 tests), so **5,100** at 1x and another 5,100 only if 2x is needed, on top of the roughly 27,300 so far. A run that is stopped halfway adds its trials too. They only move the deflated Sharpe, which is information only since 2026-12-22.

**Expected:** a small gain below 0.15, from 2018 to 2021 only, with a smaller deepest fall. The shadow then goes when its place is needed.

## Commands

**Where.** The services write the experiment registry from their containers, and Windows doesn't share SQLite locks with them (`walkforward/data/container.py`). So the runs happen in a one-off container of the `cli` service, where the locks work, and `run` and `report` refuse on the host.
A private copy that is merged back later would also be safe, but needs a second program that writes the registry, and its deflated Sharpes would miss trials added meanwhile. In the container the bar manifest is opened directly, with working locks; only on the host would `open_data` read a private copy.

**Committed first.** The image has no git. `prove` checks on the host that the entry, the script, all configs and the code are committed, and writes the commit and the files' hashes to `experiments/volatility_gate_clean_list_proof.json`. `run` compares
them with the files it sees and with the package installed in the image, and refuses if one differs. The commit is stored with each run.

In PowerShell, in the main checkout, after the commit is there and the image is built from it:

```
$S = "docs/research_journal/scripts/2026-12-22-volatility-gate-clean-list.py"
$C = "compose", "run", "--rm", "--no-deps", "-v", "${PWD}/docs:/app/docs:ro", "-v", "${PWD}/configs:/app/configs:ro", "--entrypoint", "python", "cli"
uv run python $S check       # host: made-up data
uv run python $S prove       # host: committed? writes the proof
docker @C $S run 30          # container: the 30 runs at 1x
docker @C $S report          # container: the verdict, or that 2x decides
docker @C $S run 30          # only then: the 30 runs at 2x (it refuses by itself if 1x has failed)
docker @C $S report
```

The restatement took about 2.5 minutes a run; these have more history. `run` can be stopped and started again: finished runs are found in the registry and skipped. It also stops if another job holds the registry for more than five seconds; then start it again.
If this entry is changed between 1x and 2x, commit it and run `prove` again.

## Results (2026-12-23, 30 runs at 1x, all at commit b9b195e)

**The shadow doesn't earn its place: it is the first to go when another one needs it, and runs until then.** With the gate the champion's Sharpe was 0.09 higher on average, not 0.15, and at 10 of 15 start dates, not 12. The three conditions that 1x can settle all fail. So 2x was not run, as fixed above.

| Condition | Needed | Found | |
|---|---|---|---|
| (a) Mean gain in Sharpe over the 15 starts, 1x | 0.15 | +0.09 | fails |
| (b) Starts with a gain, 1x | 12 of 15 | 10 | fails |
| (c) Mean gain at 2x | above zero | not run | - |
| (d) Mean gain at 1x without any one year | always above zero | -0.04 without 2021 | fails |

| Book of all 15 starts, 1x, 2018-05-02 to 2026-06-18 | With the gate | Without | SPY |
|---|---|---|---|
| Sharpe | 0.69 | 0.59 | 0.85 |
| Return a year | +13.4% | +13.2% | +15.5% |
| Deepest fall | -30% | -44% | -34% |

- *Luck:* the 95% range for the gain of the two books is -0.41 to +0.62. In 34% of the draws it is zero or less.
- *The smaller fall doesn't save it.* As fixed above, simply holding more cash achieves that too.
- Neither book reaches SPY's Sharpe.

**By start date,** Sharpe at 1x

| Start | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21 | 22 | 23 | 24 | Mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| With | 0.79 | 0.45 | 0.54 | 0.65 | 0.82 | 0.46 | 0.71 | 0.62 | 0.27 | 0.83 | 0.64 | 0.31 | 0.75 | 0.42 | 0.65 | 0.60 |
| Without | 0.55 | 0.40 | 0.46 | 0.41 | 0.72 | 0.53 | 0.56 | 0.29 | 0.36 | 0.45 | 0.20 | 0.86 | 0.51 | 0.57 | 0.75 | 0.51 |
| Gain | 0.24 | 0.05 | 0.08 | 0.24 | 0.09 | -0.07 | 0.15 | 0.33 | -0.09 | 0.38 | 0.44 | -0.55 | 0.25 | -0.15 | -0.10 | 0.09 |

**By year,** mean gain at 1x

| | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| That year alone | 0.56 | -0.01 | 0.27 | 0.81 | -0.46 | -0.08 | 0.03 | -0.52 | -0.30 |
| All years without it | 0.06 | 0.08 | 0.07 | **-0.04** | 0.11 | 0.09 | 0.09 | 0.20 | 0.10 |

As expected here: a gain below 0.15, from 2018 to 2021, and a smaller fall.

### Why the champion alone came out at 0.59 and not 0.43

The rules above ask for the cause if the reference is more than 0.10 away. It is 0.16 away. An independent check found: **the same signal, but another choice of lookback and hold in 52 of the 255 half-year windows** (17 windows x 15 starts). It ruled out the dates, the averaging, the costs, the exits and the engine. Two things changed the choices:
1. **Data corrected after the restatement:** 779 wrong closing prices of the vendor (dc13f3a, 2026-12-22) and the endings of vanished stocks (Raytheon at 116.96 instead of 81.87, also Support.com and Luckin Coffee).
2. **The longer warm-up,** which matters in the first three windows only.

| The restatement's book, with these windows replaced by the new runs | Sharpe |
|---|---|
| none | 0.43 |
| the first three (warm-up) | 0.46 |
| all later ones (corrected data) | 0.56 |
| all | 0.59 |

- *One window does most of it.* The new book earned 34.7 points more (sum of daily returns). 22.6 of them come from the window that starts in May 2022, where other pairs were chosen. That is mostly luck of the selection, not a better strategy: 34 of the 52 changed choices are in the first three windows (the longer warm-up), only 18 in the 210 later ones, 6 of them in this one. This window alone lifts the old book from 0.43 to 0.53, and without it the new book has 0.49 (audit). So 0.59 is not an improvement.
- *Not separated:* how much the closing prices did and how much the endings.
- The four Sharpes and the points were computed a second time from the stored runs for this entry, with the same result. The count of 52 choices is from the first check only.

**The comparison is fair all the same.** All 30 runs share the commit, the dates, the costs, the seed and the warm-up, so "with" less "without" isn't touched by any of this.

**What it means for the numbers**
- **0.43 is outdated.** On corrected data and with the long warm-up the champion alone has about **0.59**, still below SPY's 0.85.
- **Never compare the gate's 0.69 with 0.43.** They stand on different data. The right pair is 0.69 against 0.59.
- 0.59 isn't precise either: single starts range from 0.20 to 0.86.

**Decision, as fixed above:** `reversal_volrank80_shadow` keeps running while its place isn't needed and is the first to go. The gate is not tried again with other thresholds.

**Trials logged:** 5,100 (30 runs of 170). The registry went from 27,341 to 32,441.
