# Ideas backlog

Untested ideas, for humans and the research agent (SPEC §10). Move an idea to `docs/journal.md` once
it has been tested (hypothesis, what was tried, result, decision), including when it failed.

## Costs and execution (the open question for short-term models)
- Passive or mid-price entries instead of marketable limits: how much of the 15-minute model's edge
  does a better entry keep? Needs real fills to calibrate fill probability.
- ~~Use the 15-minute ranking signal as an overlay on ORB's breakouts~~: tested 2026-12-17
  (journal 2026-12-17-cost-edge): no tercile of the model's prediction saves ORB (-5 to -7 bps a trade
  in each). On the reversal champion it can't apply as built: it fills at the 09:30 open, the model's
  first decision is 09:45. Open variant: delay the reversal's entry to 09:45 and skip names the model
  ranks bottom (needs a minute-aware reversal backtest).
- Exits when the signal flips, instead of a fixed 15-minute horizon. (Needs labels over variable
  holds; the 30-minute label tested on 2026-12-17 is the fixed-hold version: it keeps more of the edge
  at 6-8 bps costs, less at 2-4.)
- Ensemble the 15- and 30-minute predictions (agree-to-trade, or averaged): the 15-minute model is
  better calibrated up to ~12 bps predicted and breaks above it; the 30-minute one is monotone in the
  tail but realizes only ~30-45% of its prediction (journal 2026-12-17-cost-edge).
- Cap or drop the extreme tail of predictions (predicted gross > 12 bps, or < -8 bps): those rows
  reverse (15-minute model: realized -8 / +12 bps). Must be chosen inside the training windows.

## Labels and models
- Meta-labeling: a classifier that decides whether to take the primary model's trade.
- Triple-barrier classifiers on event bars (gaps, opening-range breaks, volume shocks), where the move
  can exceed the cost.
- 30-minute horizon (between 15m, which has signal, and 60m, which is weak).
- LightGBM on the daily labels (only ridge was tried).

## Features (later families, each with ablation)
- J: cross-asset and macro (rates, dollar, VIX, sector ETF spreads). Note: a market-wide value (e.g.
  TLT's 60-minute return) is the same for every stock at a timestamp, so a linear cross-sectional
  ranker cannot use it; J needs per-stock interactions (rolling beta to TLT/sector x its move, the
  stock's sector ETF's relative return) or a non-linear model. Core ETFs (TLT, GLD, sectors) are cached.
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
- Gap-ups relative to the market and the stock's sector ETF (a stock gapping against a flat market).
- Entries other than the range breakout, each against random entries: VWAP pullback, first-hour
  momentum, time of day.
- Aggressive track (user's direction 2026-12-18): the same events with `select_by: total_return`,
  concentrated sizing, and a drawdown / worst-day limit reported alongside; its own ~$1,000 paper
  account if anything passes.
