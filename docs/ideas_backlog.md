# Ideas backlog

Untested ideas, for humans and the research agent (SPEC §10). Once an idea is tested, write the study
up in `docs/research_journal/<date>-<slug>.md` (hypothesis, what was tried, result, decision), including
when it failed, add a line to `docs/journal.md`, and strike the idea through here with the result and
the entry's name.

## Costs and execution (the open question for short-term models)
- Passive or mid-price entries instead of marketable limits: how much of the 15-minute model's edge
  does a better entry keep? Needs real fills to calibrate fill probability.
- ~~Use the 15-minute ranking signal as an overlay on ORB's breakouts~~: tested 2026-12-17
  (journal 2026-12-17-cost-edge): no tercile of the model's prediction saves ORB (-5 to -7 bps a trade
  in each). On the reversal champion it can't apply as built: it fills at the 09:30 open, the model's
  first decision is 09:45. ~~Open variant: delay the reversal's entry to 09:45 and skip names the model
  ranks bottom~~: tested 2026-12-19 (journal 2026-12-19-delayed-reversal-entry): 09:45 entry Sharpe 0.99 vs
  0.54 but paired t 1.70, mostly an exposure effect (the open-entry rebalance is under-invested); the
  15/30-minute skips do worse than plain 09:45. Falsified.
- Net a rebalance's sells before checking its buys against gross exposure (engine, protected: a human
  change). The champion runs ~70% invested in research because new buys are checked against positions the
  same rebalance is selling (journal 2026-12-19-delayed-reversal-entry); check the OMS does the same first.
- Exits when the signal flips, instead of a fixed 15-minute horizon. (Needs labels over variable
  holds; the 30-minute label tested on 2026-12-17 is the fixed-hold version: it keeps more of the edge
  at 6-8 bps costs, less at 2-4.)
- Ensemble the 15- and 30-minute predictions (agree-to-trade, or averaged): the 15-minute model is
  better calibrated up to ~12 bps predicted and breaks above it; the 30-minute one is monotone in the
  tail but realizes only ~30-45% of its prediction (journal 2026-12-17-cost-edge).
  ~~Averaged (one model on a half-15m / half-30m scaled-exit label)~~: falsified 2026-12-20 (journal
  2026-12-20-scaled-exit-label): Sharpe 0.08 / 0.02 at 1x / 2x vs the 30-minute model's 0.34 / 0.24, 18
  trades; averaging shrinks the tail. Agree-to-trade remains open.
- Cap or drop the extreme tail of predictions (predicted gross > 12 bps, or < -8 bps): those rows
  reverse (15-minute model: realized -8 / +12 bps). Must be chosen inside the training windows.

## Labels and models
- Meta-labeling: a classifier that decides whether to take the primary model's trade.
- ~~Hurst trade-state filter ("Petri Dish", external unreviewed write-up)~~: tested 2026-12-18 as a post-hoc
  diagnostic (journal 2026-12-18-regime-filters): on ORB's 17,518 qualifying trades the ABOVE_UP state is not
  better than the rest (t 0.9, still losing); the reversal's trades are too short to qualify (N < 12).
- Triple-barrier classifiers on event bars (gaps, opening-range breaks, volume shocks), where the move
  can exceed the cost.
- ~~30-minute horizon~~: tested 2026-12-17 (journal 2026-12-17-cost-edge): IC +0.0118 (t 7.6), Sharpe 0.34
  at 8 bps vs the 15-minute model's 0.10; below SPY. Running forward as `ridge_30m_lean_shadow`.
- ~~Hold-to-close ranking (lean or all families, label `close`)~~: falsified 2026-12-20 (journal
  2026-12-20-close-horizon): IC ~0, Sharpe -0.41 / -0.77 at 1x; the 15-minute ranking is gone by the close.
- ~~LightGBM on the daily labels~~: falsified 2026-12-17 (journal 2026-12-17-lgbm-daily): out-of-sample IC
  negative for 3 and 5 days; its Sharpe is market beta.

## Features (later families, each with ablation)
- J: cross-asset and macro (rates, dollar, VIX, sector ETF spreads). Note: a market-wide value (e.g.
  TLT's 60-minute return) is the same for every stock at a timestamp, so a linear cross-sectional
  ranker cannot use it; J needs per-stock interactions (rolling beta to TLT/sector x its move, the
  stock's sector ETF's relative return) or a non-linear model. Core ETFs (TLT, GLD, sectors) are cached.
  ~~Sector-relative returns (stock minus its sector ETF, 15m / 60m / session)~~: tested 2026-12-20
  (journal 2026-12-20-sector-relative): +0.0009 IC at 15m (t 2.4, KEEP by paired IC) and +0.0008 at 30m
  (t 1.8, DROP: Sharpe 0.29 -> 0.04); no trading gain at 8 bps. Open: point-in-time sectors, XLC/XLRE,
  rolling betas to TLT/sector x their move.
- G: microstructure from the collector's quotes (spread, quote imbalance), once months are recorded.
- K/L: events (earnings, filings, news), positioning.

## Portfolio
- ~~Market-neutral 15-minute model~~: tested 2026-12-17 (ridge_15m_lean_ls, ridge_30m_lean_ls).
  Shorts earn as much as longs at a 2 bps bar (+3.6 vs +3.4 bps gross) but the high-conviction
  shorts lose (-2.2 bps gross at the 4 bps bar): long-short helps only if costs are ~2 bps.
- Combine horizons: a 15m signal and a 5-day reversal signal in one book.

## Events (opening scan: `wf events scan`; journal 2026-12-18-opening-gaps)
- ~~Gap-and-go~~ (falsified 2026-12-18: +9.6 bps a trade after costs, Sharpe 0.39 < SPY, loses to random
  entries on the same days) and ~~gap reversal~~ (loses before costs: gap-downs continue).
- Gaps with a known cause: earnings dates (scheduled, known in advance: a calendar source needed) and
  news, versus unexplained gaps.
- ~~Gap-ups relative to the market and the stock's sector ETF~~ (tested 2026-12-18, journal
  2026-12-18-relative-gaps): sector-relative falsified (Sharpe 0.35 < raw 0.39); market-relative and
  beta-adjusted +15-16 bps a trade, Sharpe ~0.55 < SPY, fail random entries (t ~1.35): a weak lead at best.
  Open: a point-in-time sector source (and XLC/XLRE bars) would remove the static map's bias; residual gaps
  as a *feature* (per-stock, for the ranking models' family J) rather than a standalone rule.
- Entries other than the range breakout, each against random entries: VWAP pullback, first-hour
  momentum, time of day.
- Aggressive track (user's direction 2026-12-18): the same events with `select_by: total_return`,
  concentrated sizing, and a drawdown / worst-day limit reported alongside; its own ~$1,000 paper
  account if anything passes.
  First try 2026-12-18 (gap_go_aggr, gap_go_rel_sector_aggr; 50% x 2): +19% vs SPY +78%, max DD -35 to
  -41%, worst day -6 to -9%, negative at 2x costs: concentration amplifies gapped-through stops and
  participation costs without adding edge.

## Regime gates (`gated_<strategy>`; journal 2026-12-18-regime-filters)
- ~~Fixed risk-on gates on the champion and ORB~~ (tested 2026-12-18, 16 gated walk-forwards at 1x and 2x):
  7 of 8 gates lower the reversal's Sharpe; none rescues ORB. Only SPY's volatility rank (< 80th percentile of
  its trailing year) passed the pre-registered rules (Sharpe 0.88 vs 0.67, max DD -32% vs -55%), but its
  gain sits in 2018-2021, it trails the ungated strategy in each of 2022-2026, and a paired bootstrap gives
  only ~77% confidence: a lead, not an edge.
- If revisited: a forward shadow of `xs_reversal_long_volrank80` (no orders) to see whether the gate's
  drawdown cut holds out of sample; it costs a challenger slot.
- ~~The opposite direction (trade more in stress), exposure scaling, gate selection per window~~ (tested
  2026-12-19, journal 2026-12-19-vol-scaled-reversal): trading more in high volatility fails (the long-only
  champion is mostly beta in stress); target-vol scaling fails; half gross in the top fifth of volatility
  (`volrank80_half`) is a weak lead (Sharpe 0.86 / 0.90, max DD -44%); in-sample gate selection beats the
  champion only at 1x. A shadow candidate if a challenger slot frees up: `volrank80_half` or `volrank80`.
- Rebalance-phase noise: the reversal's result depends on which session its 1-5-session rebalance cycle
  starts (warm-up 10 vs 300: Sharpe 0.67 vs 0.58). Averaging several phases (or staggered sub-portfolios,
  each a fraction of the gross) would make every reversal comparison less noisy; a candidate engine-free
  change to the strategy, pre-registered as its own trial.
- A market-neutral reversal at volatility peaks (the literature's actual claim) needs shorting, off in this
  account.
