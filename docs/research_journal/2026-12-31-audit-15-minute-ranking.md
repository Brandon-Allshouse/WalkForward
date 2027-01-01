# 2026-12-31: audit of the 15-minute model's ranking (IC +0.0192, t 15.5)

**Why this one.** It is the largest t in the project, the paper account `model_sleeve` trades on it, and a [reading fixed for January 2028](2026-12-25-model-shadows-second-reading.md) will use the same measure. The [recomputation of 2026-12-30](checks/2026-12-30-recomputation-main-results.md) lists the 15- to 60-minute models as "not rebuilt". Audited before: the two passes (2026-12-28); recomputed: the two passes, the champion and several leads (2026-12-30).

**Outcome: real but overstated.** Measured between real trades, the ranking keeps 39% of its strength: IC +0.0078 (t 6.8) instead of +0.0198 (t 15.6) on the same rows. The rest comes with prices carried forward through minutes without a trade. No rule changes and nothing becomes tradable. [Results](#results) below.

## Plan (committed before the comparison was run)

**The doubt.** Stock minute bars are IEX only. In a minute without an IEX trade the price is carried forward, in the features *and* in the label's entry price (`minute_grid` in `walkforward/features/base.py`, `intraday_labels` in `walkforward/labels/forward_returns.py`). Then the "purchase" happens at a price that is minutes old and that nobody offers. A model that buys what lags can score by predicting the correction of an old price. [intraday-costs](2026-12-22-intraday-costs.md) named this ("part of the IC may be this"), left it to its stage B, and stage B was not run. Its one check on old prices covers only the trades picked by the 30-minute model.

**First plan, changed before any result (commit adf4ae0).** It asked for five kinds of result on the *same stored predictions*, split by the age of the price, by year and by time of day. That needs a script of its own, and this session may only run `wf`, pytest and the linters. So the question is now put to the project's own code: two new labels, and the same model trained and judged on them.

**Labels** (`traded_labels`, with tests). Decision at the close of minute bar r.

| Label | Bought | Sold |
|---|---|---|
| `15m`, published | open of bar r+1, carried forward if there was no trade | close of bar r+15, carried forward |
| `15m_traded` | open of the first bar with a real trade from r+1 to r+15; without one, no result | open of the first bar with a real trade from r+16 on; without one, the session's last close |
| `15m_traded_wait` | the same, from r+2 on | the same |
| `15m_carried`, control | as `15m` | as `15m`, but only on the rows where `15m_traded` has a result |

**Runs, at most 50 window trials**
1. `ridge_15m_lean`, unchanged: does the published figure come out again? (20)
2. `ridge_15m_lean_carried`: the control. Features and settings of the published model, windows of 6 months instead of 3 to stay within the limit (10).
3. `ridge_15m_lean_traded`: the same rows and windows on `15m_traded` (10). Trained on it as well, so the model gets its best chance at tradable prices.
4. `ridge_15m_lean_traded_wait`: the same on `15m_traded_wait` (10). It also gives up a minute of real signal, so it is a lower limit for what isn't due to prices jumping between bid and ask.

*Changed after run 1, before any of the others:* runs 3 and 4 were first planned against run 1 (commit c46f408). But the stored panel dates from 2026-12-16 and an older stock list, and about 28 of its stocks have no minute bars in this session's data, so they can't get the new labels. Hence the control on the same rows.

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
| 2. Control: published prices, rows of run 3 | 20270101-011929-80aeaad2 | **+0.0198 (15.6)** | 6 | -0.45 / -0.45 |
| 3. Between real trades | 20270101-011931-b1c5d642 | **+0.0078 (6.8)** | 0 | no trade |
| 4. The same, bought from the second minute on | 20270101-012120-482f51e5 | +0.0049 (4.4) | 0 | no trade |
| SPY | | | | 0.80 |

**Verdict by the rule fixed above: real but overstated.** Run 3 keeps 39% of run 2 (3/4 was asked for), at a t of 6.8. With an error 1.22 times as large, as measured on the research predictions, it would be about 5.6.

**Money** (`wf costs breakeven` on the stored predictions, a diagnostic and no trial). Gross bps a trade / Sharpe after that cost:

| Round trip | Published | 1. Again | 2. Control | 3. Real trades |
|---|---|---|---|---|
| 2 bps | 3.7 / 0.72 | 3.3 / 0.53 | 2.4 / 0.16 | 2.4 / 0.18 |
| 4 bps | 10.7 / 0.57 | 6.9 / 0.26 | 1.7 / -0.22 | 4.5 / 0.05 |
| Trades at 2 / 4 bps | 19,014 / 1,454 | 17,296 / 1,231 | 18,557 / 1,260 | 18,737 / 1,492 |

## What holds
- **The published IC comes out again,** to the fourth digit.
- **There is a ranking at real trades,** also a minute later. Chance doesn't explain a t of 4.4 to 6.8.
- **Old prices don't flatter the picked trades much.** At a 2 bps bar both labels earn 2.4 bps a trade before costs. That fits the finding of `intraday-costs` that the picked stocks trade in over 90% of the entry minutes. So the IC is overstated more than the money.

## What doesn't
1. **"IC +0.0192, t 15.5" as the strength of a ranking somebody could use.** Measured between real trades it is about +0.008. The cause is in the label: `intraday_labels` reads the entry from `opens[entry_row]`, which `minute_grid` has filled with the last close where no trade took place.
2. **"Its 4 bps figure (Sharpe 0.57, 1,454 trades) is the most credible positive number we have"** ([cost-edge](2026-12-17-cost-edge.md)). The same config now gives 0.26, and the control with windows of six months and slightly fewer rows -0.22. A figure that moves that much with the data and the windows isn't evidence. At 8 bps the trades fell from 20 to 8, so nothing should be read from those Sharpes.
3. **The model's families were chosen on the same test windows that it is judged on** ([ablation](../progress_archive.md) of 2026-12-16: IC +0.0153 with all families, +0.0192 with the three kept). So part of the published figure is selection. How much wasn't measured; it touches runs 1 to 4 alike.

## What it means for the reading of January 2028
The [fixed reading](2026-12-25-model-shadows-second-reading.md) uses the published measure, prices carried forward included. Its "alive before costs" asks for a t of 2 and a mean of at least half of +0.0192. **By the figures above such a pass could come mostly from old prices.** This audit changes nothing in that entry: its rules are frozen, and it touched no counted session and neither frozen version. *For a person to decide:* a sentence there that "alive" doesn't mean a ranking at tradable prices, and whether the same run should also print the figure between real trades, as information only.

`model_sleeve` is no better off: its orders fill at the market's price, not at IEX's last one.

## Limits
- *Run 3 differs from run 2 in both prices:* it also sells at the next real trade, usually a minute later. How much of the loss comes from each side wasn't separated.
- *Jumps between bid and ask* can still be in run 3. Run 4 has fewer of them but also a shorter hold and a later start, so +0.0049 is a cautious figure, not the true one.
- *Not done for want of a script:* the split by age of the price, by year and by time of day, and a paired t of the difference. The gap of 0.012 is about nine times the error of either figure (simple errors).
- *The 30-minute model* (IC +0.0118, t 7.6) uses the same prices and wasn't checked. With a longer hold an old entry price should weigh less; that is a guess.
- *The stored panel* holds an older stock list (built 2026-12-16). Why the reruns trade less than the published run wasn't traced; its data and list have been corrected since.

## Decision
- No candidate, no holdout look. The verdict of `cost-edge` stays "Lead", with a note on both figures.
- The new labels stay in the code for research (`wf features labels --horizon 15m_traded`). **Any new intraday model on IEX bars should be judged on them.**
- `wf features labels` now reads each stock only for its time in the universe. Before, it stopped at `AI`, whose bars start in 2023. `wf features build` still reads the whole period and would probably stop there too in the agent's data; not tested.
