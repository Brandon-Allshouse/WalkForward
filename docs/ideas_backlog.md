# Ideas backlog

Untested ideas, for humans and the research agent (SPEC §10). Move an idea to `docs/journal.md` once
it has been tested (hypothesis, what was tried, result, decision), including when it failed.

## Costs and execution (the open question for short-term models)
- Passive or mid-price entries instead of marketable limits: how much of the 15-minute model's edge
  does a better entry keep? Needs real fills to calibrate fill probability.
- Use the 15-minute ranking signal as an overlay: time the entries of strategies that trade anyway
  (the reversal champion's open, ORB's breakout) instead of trading it standalone.
- Exits when the signal flips, instead of a fixed 15-minute horizon.

## Labels and models
- Meta-labeling: a classifier that decides whether to take the primary model's trade.
- Triple-barrier classifiers on event bars (gaps, opening-range breaks, volume shocks), where the move
  can exceed the cost.
- 30-minute horizon (between 15m, which has signal, and 60m, which is weak).
- LightGBM on the daily labels (only ridge was tried).

## Features (later families, each with ablation)
- J: cross-asset and macro (rates, dollar, VIX, sector ETF spreads).
- G: microstructure from the collector's quotes (spread, quote imbalance), once months are recorded.
- K/L: events (earnings, filings, news), positioning.

## Portfolio
- Market-neutral version of the 15-minute model (long top, short bottom) to remove market beta.
- Combine horizons: a 15m signal and a 5-day reversal signal in one book.
