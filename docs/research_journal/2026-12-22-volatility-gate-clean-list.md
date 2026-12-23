# 2026-12-22: the champion's volatility gate again, on the cleaned list

**Not run yet.** Written 2026-12-22, before any gated run on the cleaned list. This entry, its script and its two configs must be committed first; the script refuses otherwise.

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

## Results

Not run.
