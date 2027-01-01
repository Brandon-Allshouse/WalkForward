# 2026-12-31: audit of the 15-minute model's ranking (IC +0.0192, t 15.5)

**Why this one.** It is the largest t in the project, the paper account `model_sleeve` trades on it, and a [reading fixed for January 2028](2026-12-25-model-shadows-second-reading.md) will use the same measure. The [recomputation of 2026-12-30](checks/2026-12-30-recomputation-main-results.md) lists the 15- to 60-minute models as "not rebuilt". Audited before: the two passes (2026-12-28); recomputed: the two passes, the champion and several leads (2026-12-30).

## Plan (committed before any figure was computed)

**The doubt.** Stock minute bars are IEX only. In a minute without an IEX trade the price is carried forward, in the features *and* in the label's entry price (`minute_grid` in `walkforward/features/base.py`, `intraday_labels` in `walkforward/labels/forward_returns.py`). Then the "purchase" happens at a price that is minutes old and that nobody offers. A model that buys what lags can score by predicting the correction of an old price. [intraday-costs](2026-12-22-intraday-costs.md) named this ("part of the IC may be this"), left it to its stage B, and stage B was not run. Its one check on old prices covers only the trades picked by the 30-minute model.

**Run.** `wf train -c configs/models/ridge_15m_lean.yaml`, unchanged, for its out-of-sample predictions (20 window trials). Everything else is arithmetic on these predictions and the stored minute bars, in `scripts/2026-12-31-audit-15-minute-ranking.py`.

**Results measured against the same predictions.** Decision at the close of minute bar r.

| Name | Entry | Exit |
|---|---|---|
| L0, published | open of bar r+1, carried forward if there was no trade | close of bar r+15, carried forward |
| L1 | open of the first bar with a real trade from r+1 on | as L0 |
| L2, tradable | as L1 | open of the first bar with a real trade from r+16 on; without one, the session's last close |
| L3 | first real trade from r+2 on | as L2 |
| L4 | first real trade from r+6 on | as L2 |

An entry must come no later than bar r+15, else the row has no result. L3 and L4 also take away some real, fast signal, so they give an upper limit for the effect of prices jumping between bid and ask.

1. *Ranking:* mean daily IC as in `daily_ic`, simple t and Newey-West t (5 lags), for L0 to L4 **on the same rows** (those with all five results), and the paired difference to L0.
2. *By age of the price at the decision* (`stale_minutes`, known then): 0, 1, 2 to 4, 5 and more minutes.
3. *By year and by time of day.*
4. *Money:* trades as in `cost-edge` at bars of 2 and 4 bps, gross a trade under L0 and L2.
5. *Another price source:* for the 15 funds, the same predictions against results from SIP bars.

**Verdict, fixed now,** from L2 / L0 on the same rows:
- at least 3/4 kept and Newey-West t of L2 at least 2: the ranking stands as published;
- less than 3/4 kept, t at least 2: real but overstated, and the published figure needs a note;
- t below 2: the ranking isn't tradable even before costs.

**Limits known now.** IEX trades aren't quotes: a real trade can still be at the bid or the ask. L2 counts only IEX trades; the whole market traded more often. No result here can make the model tradable: its edge was already below measured costs.
