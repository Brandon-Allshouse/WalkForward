# 2026-12-31: audit of the 15-minute model's ranking: between real trades about half of it is left

**Why this one.** IC +0.0192, t 15.5: it is the largest t in the project, the paper account `model_sleeve` trades on it, and a [reading fixed for January 2028](2026-12-25-model-shadows-second-reading.md) will use the same measure. The [recomputation of 2026-12-30](checks/2026-12-30-recomputation-main-results.md) lists the 15- to 60-minute models as "not rebuilt". Audited before: the two passes (2026-12-28); recomputed: the two passes, the champion and several leads (2026-12-30).

**Outcome: real but overstated.** IC is the mean daily rank correlation; both figures are on nearly the same rows (270 of about 3.3 million differ, [why](#results)).
- **The same predictions, scored between real trades, keep about 54%** (95% interval 45 to 60%): IC +0.0106 (t 8.7) instead of +0.0198 (t 15.6). This is the figure for the published model. It was computed in review, after the fixed rule had been applied.
- **A model also trained on those prices keeps 39%** (30 to 48%): IC +0.0078 (t 6.8). This is the comparison fixed before the runs. It changes two things at once, the scoring and the training.

The verdict is the same by either figure. No rule changes and nothing becomes tradable. [Results](#results) below.

## Plan (committed before the comparison was run)

**The doubt.** Stock minute bars are IEX only. In a minute without an IEX trade the price is carried forward, in the features *and* in the label's entry price (`minute_grid` in `walkforward/features/base.py`, `intraday_labels` in `walkforward/labels/forward_returns.py`). Then the "purchase" happens at a price that is minutes old and that nobody offers. A model that buys what lags can score by predicting the correction of an old price. [intraday-costs](2026-12-22-intraday-costs.md) named this ("part of the IC may be this"), left it to its stage B, and stage B was not run. Its one check on old prices covers only the trades picked by the 30-minute model.

**First plan, changed before any result (commit adf4ae0).** It asked for five kinds of result on the *same stored predictions*, split by the age of the price, by year and by time of day. That needs a script of its own, and this session may only run `wf`, pytest and the linters. So the question is now put to the project's own code: two new labels, and the same model trained and judged on them.

**Labels** (`traded_labels`, with tests). Decision at the close of minute bar r. The code of the three new labels and the three new configs is in PR #183, not yet in `main`; it is to join with the version of February 2027.

| Label | Bought | Sold |
|---|---|---|
| `15m`, published | open of bar r+1, carried forward if there was no trade | close of bar r+15, carried forward |
| `15m_traded` | open of the first bar with a real trade from r+1 to r+15; without one, no result | open of the first bar with a real trade from r+16 on; without one, the session's last close |
| `15m_traded_wait` | the same, from r+2 on | the same |
| `15m_carried`, control | as `15m` | as `15m`, but only on rows where `15m_traded` has a result; none before a stock's first trade of the day |

**Runs, at most 50 window trials**
1. `ridge_15m_lean`, unchanged: does the published figure come out again? (20)
2. `ridge_15m_lean_carried`: the control. Features and settings of the published model, windows of 6 months instead of 3 to stay within the limit (10).
3. `ridge_15m_lean_traded`: the same windows and nearly the same rows on `15m_traded` (10). Trained on it as well, so the model gets its best chance at tradable prices. *(This expectation was wrong: trained on the published label it ranks better, [also on real trades](#results).)*
4. `ridge_15m_lean_traded_wait`: the same on `15m_traded_wait` (10). It also gives up a minute of real signal, so it is a lower limit for what isn't due to prices jumping between bid and ask.

*Changed after run 1, before any of the others:* runs 3 and 4 were first planned against run 1 (commit c46f408). The reason given then was that about 28 stocks of the stored panel have no minute bars and can't get the new labels. *Corrected in review: that is false.* Every one of the panel's 4,036,381 rows has a row in the label file; the reverse holds, 27 stocks of the label file aren't in the panel. Rows without a result are rows without a purchase, as designed. A control on nearly the same rows is right all the same.

**Verdict, fixed now,** from the mean daily IC of run 3 against run 2:
- at least 3/4 kept and t at least 2: the ranking stands as published;
- less than 3/4 kept, t at least 2: real but overstated, and the published figure needs a note;
- t below 2: the ranking can't be shown at tradable prices, even before costs.

**Limits known now.** The t is the simple one that `wf train` prints; the Newey-West error was 1.22 times as large on the research predictions ([reading](2026-12-23-model-shadows-reading.md)). IEX trades aren't quotes: a real trade can still be at the bid or the ask. The whole market traded more often than IEX. Rows without any trade to buy drop out, which nobody knows at the decision. No result here can make the model tradable: its edge was already below measured costs.

## Results

Out of sample 2021-07-27 to 2026-06-16, 1,228 sessions, 50 window trials. t is the simple one.

| Run | Registry id | IC (t) | Trades | Sharpe 1x / 2x |
|---|---|---|---|---|
| Published, 2026-12-21 | 20261221-010552-15cc7844 | +0.0192 (15.5) | 20 | 0.10 / 0.01 |
| 1. The same config again | 20270101-010552-15cc7844 | +0.0192 (15.3) | 8 | 0.42 / 0.37 |
| 2. Control: published prices, nearly the rows of run 3 | 20270101-011929-80aeaad2 | **+0.0198 (15.6)** | 6 | -0.45 / -0.45 |
| 3. Between real trades | 20270101-011931-b1c5d642 | **+0.0078 (6.8)** | 0 | no trade |
| 4. The same, bought from the second minute on | 20270101-012120-482f51e5 | +0.0049 (4.4) | 0 | no trade |
| SPY | | | | 0.80 |

**Verdict by the rule fixed above: real but overstated.** Run 3 keeps 39% of run 2 (3/4 was asked for), at a t of 6.8 (Newey-West, 5 lags: 6.2). The paired t of the difference is 19.4 (Newey-West 14.6).

*Runs 2 to 4 are recorded with uncommitted changes on top of df4812b. Only documents and one test file differ between that commit and the final one, so the code in git is most likely what ran; that can't be proven.*

**Scoring and training taken apart** (in review, from the stored predictions: no training, no trial). t simple / Newey-West:

| Predictions | Scored on | IC | t |
|---|---|---|---|
| Run 2, trained on the published label | published label | 0.0198 | 15.6 / 12.7 |
| **Run 2, the same predictions** | **real trades** | **0.0106** | **8.7 / 7.5** |
| Run 1, the same predictions | real trades | 0.0107 | 8.8 / 7.5 |
| Run 3, trained on real trades | real trades | 0.0078 | 6.8 / 6.2 |
| Run 2 | real trades, from the second minute on | 0.0070 | 5.9 / 5.3 |
| Run 3 | the same | 0.0055 | 4.8 / 4.6 |
| Run 4, trained on it | the same | 0.0049 | 4.4 / 4.1 |

- **About 46% of the IC goes with the scoring, another 15 points with training again.** Trained on real trades, the model ranks worse by 0.0028 (paired t 6.2 / 5.2), even on real trades. The cause wasn't found.
  - *Added 2027-01-01, from the stored predictions, no training and no trial:* partly explained, cause not proven. Most of the loss (0.0022 of 0.0028) is there inside the training periods too (measured), so it isn't mainly chance in the weights. Likely reason (judged): the fit minimises squared error over all rows, the IC counts ranks and every moment equally. No run has tested this. No fault was found in the code read; the labels weren't rebuilt from the bars.
  - *No difference in money is shown* (measured): between real trades, before costs, the best tenth earns 0.81 to 0.82 bps more than the worst when trained on the published label, 0.78 to 0.79 when trained on real trades (difference 0.02, 95% interval -0.14 to +0.19). An exact tie isn't shown either.
  - *A study that would test the reason isn't planned:* the same model trained on each result's rank among the stocks of its moment (10 trials). It would change no decision, because about 0.8 bps before costs is far below the round trips of 2 to 4 bps examined (judged), and no unseen data before July 2026 is left for it.
- **The rows left out don't explain it:** 0.8% of them have no real-trade result. On the published label run 1 has 0.01925 on all rows and 0.01935 on those with such a result.
- **The control's rows aren't exactly those of run 3** (found in review). Before a stock's first trade of the day `15m_traded` can have a result and `15m_carried` has none. In the stored predictions the two runs differ by 270 rows (0.01%). That is too few to change the 54% or the 39% noticeably; the 54% also scores the same predictions, so training can't affect it. How many such rows the training windows before the first test day hold wasn't counted.
- **Old prices fit as the cause of the scoring part:** the older the last trade at the decision, the more is lost (run 2's predictions). A last price used twice, which adds the jump between bid and ask, is part of it too.

| Age of the last trade at the decision | Published label | Real trades |
|---|---|---|
| 0 minutes (76% of rows) | 0.0137 | 0.0118 |
| 1 minute | 0.0146 | 0.0074 |
| 2 to 4 minutes | 0.0218 | 0.0093 |
| 5 minutes or more | 0.0227 | 0.0045 |

- **Liquid and less liquid half alike,** run 2 on the published label to run 3 on real trades: 0.0202 to 0.0085, and 0.0189 to 0.0067.
- **Run 3 by year, 2021 to 2026** (first and last partial): 0.0024, 0.0173, 0.0065, 0.0069, 0.0074, -0.0018. The year 2022 carries much of it.

**Money** (`wf costs breakeven` on the stored predictions, a diagnostic and no trial). Gross bps a trade / Sharpe after that cost:

| Round trip | Published | 1. Again | 2. Control | 3. Real trades |
|---|---|---|---|---|
| 2 bps | 3.7 / 0.72 | 3.3 / 0.53 | 2.4 / 0.16 | 2.4 / 0.18 |
| 4 bps | 10.7 / 0.57 | 6.9 / 0.26 | 1.7 / -0.22 | 4.5 / 0.05 |
| Trades at 2 / 4 bps | 19,014 / 1,454 | 17,296 / 1,231 | 18,557 / 1,260 | 18,737 / 1,492 |

*Added 2027-01-01:* **three profit figures of run 3 that measure different things** (measured, between real trades, before costs; t in brackets):

| | Best minus worst tenth | Purchases, 2 bps bar | Purchases, 4 bps bar |
|---|---|---|---|
| What it is | top tenth of the ranking minus bottom tenth, at every moment; two sides | purchases only, predicted gain above twice the cost, at most 10 held | the same |
| Share of rows | 20% | 0.56% | 0.04% |
| Return, bps | 0.79 (4.3) | 2.42 (2.3) | 4.51 (0.9) |
| of it, against the other stocks at that moment | all | 1.31 (1.8) | 0.86 (0.3) |
| of it, the whole market's move | none | 1.12 (2.2) | 3.65 (1.6) |

The purchases are the most extreme predictions and contain the market's own move, which the tenths leave out. The 4.5 can't be told from zero.

## What holds
- **The published IC comes out again,** to the fourth digit, on 49 fewer stocks (see [below](#what-doesnt), 2).
- **There is a ranking at real trades,** also a minute later. Chance doesn't explain a t of 4.4 to 8.7.
- **Old prices don't flatter the picked trades much.** At a 2 bps bar the control earns 2.4 bps a trade before costs, the same picks between real trades 2.6, and run 3 2.4. That fits the finding of `intraday-costs` that the picked stocks trade in over 90% of the entry minutes. So the IC is overstated more than the money.

## What doesn't
1. **"IC +0.0192, t 15.5" as the strength of a ranking somebody could use.** Scored between real trades it is about +0.011, and +0.008 if also trained on them. The published label allows it: `intraday_labels` reads the entry from `opens[entry_row]`, which `minute_grid` has filled with the last close where no trade took place.
2. **"Its 4 bps figure (Sharpe 0.57, 1,454 trades) is the most credible positive number we have"** ([cost-edge](2026-12-17-cost-edge.md)). It depends on the stock list. The copy of the data used for the reruns lacks 49 of the 310 stocks of the published run (144,203 of 3,491,297 rows, 4.1%). The stored predictions without these 49 give 0.45; trained without them too (run 1), 0.26. The control, with windows of six months, gives -0.22. So 0.57 is fragile; that it is too high isn't shown. On the common rows the IC is equal (0.01926 published, 0.01925 run 1). At 8 bps there are 20 and 8 trades, so nothing should be read from those Sharpes.
3. **The model's families were chosen on the same test windows that it is judged on** ([ablation](../progress_archive.md) of 2026-12-16: IC +0.0153 with all families, +0.0192 with the three kept). So part of the published figure is selection. How much wasn't measured; it touches runs 1 to 4 alike.

## What it means for the reading of January 2028
The [fixed reading](2026-12-25-model-shadows-second-reading.md) uses the published measure, prices carried forward included. **A pass could come about half, and possibly all, from old prices:** their part alone, 0.0092 here, is about 2.8 errors over 252 sessions, so it could reach t 2.0 by itself, as "alive, but weak". The reading's rules, day and code stay as they are. Its entry now [says this, and adds one figure for information](2026-12-25-model-shadows-second-reading.md#added-on-2026-12-31-what-alive-doesnt-say), from a separate script after the fixed figures are written down. This audit touched no counted session and neither frozen version.

`model_sleeve` is no better off: its orders fill at the market's price, not at IEX's last one.

## Limits
- *Open: why training on real trades ranks worse.* Since 2027-01-01 partly explained, see the note under [Results](#results).
- *Why the panel is smaller:* the copy of the data used for research leaves out closed days of reserved companies on purpose (SPEC 9.4), and their feature rows of the first 30 sessions after an opening (`configs/system.yaml`). Of the 310 stocks of the published run, 49 are missing and 38 lack some rows. None of the 144,203 missing rows has another cause. The published run is older than the reserve, so it broke no rule. A rerun in that copy is therefore on other stocks than a published figure; only runs on the same copy can be compared.
- *Entry against exit:* between real trades the sale comes later too, usually by a minute. How much of the loss comes from each side wasn't separated.
- *Jumps between bid and ask* can still be in the figures between real trades. Bought from the second minute on there are fewer, but the hold is shorter and starts later, so +0.0049 is a cautious figure, not the true one.
- *The 30- and 60-minute models* use the same kind of label and weren't checked. With a longer hold an old entry price should weigh less; that is a guess.
- *Not done:* the split by time of day.

## Decision
- No candidate, no holdout look. The verdict of `cost-edge` stays "Lead", with a note on both figures.
- The new labels are for research only, and not usable from `main` yet: code and configs wait in PR #183 for the version of February 2027. **Once they are in, any new intraday model on IEX bars should be judged on them.**
- The same waiting code makes `wf features labels` read each stock only for its time in the universe. The version in `main` reads the whole period, and in the copy of the data used here it stopped at a stock that is only partly stored there. `wf features build` reads the whole period in both versions and would probably stop there too; not tested.
