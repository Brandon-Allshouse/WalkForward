# 2026-12-31: audit of the 15-minute model's ranking (IC +0.0192, t 15.5)

**Why this one.** It is the largest t in the project, the paper account `model_sleeve` trades on it, and a [reading fixed for January 2028](2026-12-25-model-shadows-second-reading.md) will use the same measure. The [recomputation of 2026-12-30](checks/2026-12-30-recomputation-main-results.md) lists the 15- to 60-minute models as "not rebuilt". Audited before: the two passes (2026-12-28); recomputed: the two passes, the champion and several leads (2026-12-30).

## Plan (committed before any figure was computed)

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
