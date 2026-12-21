# Research roadmap

The ordered plan for finding an edge; `docs/ideas_backlog.md` is the full list of untested ideas
and `docs/journal.md` the results. Every item here runs under the same rules as everything else
(SPEC §2): written hypothesis and falsification rule before any real-data run, walk-forward, 1x and
2x costs, every run in the registry, no holdout, a journal entry even when it fails.

Where we stand (2026-12-20): 31 studies in the journal, nothing beats SPY after costs and deflation.
The champion (5-day reversal, Sharpe 0.67) is positive but below SPY (0.86) over 2018-2026. The
15-minute model has a real ranking signal (IC t 15.5) that the assumed 8 bps round trip eats.

Why the search has been hard, and what the plan changes:
- **The universe is the most efficient corner of the market** (115 large caps and ETFs). Edges are
  larger where big funds can't trade: mid and small caps (a $1,000 account has no capacity limit).
- **Most tests reshuffle the same price and volume bars.** New edges usually need new information
  (news, earnings, calendar events) or a structural flow (rebalancing, auctions), not new transforms.
- **Single strategies are judged alone against SPY in a strong bull market.** Several weak,
  uncorrelated leads combined, or a strategy as an overlay on SPY, are fairer tests of "beat the
  market with low risk".
- **Costs are assumed, not measured, for stocks.** The free IEX quotes are unreliable for stocks;
  ETFs measure at ~0.2-0.6 bps half-spread.

## Done this round (2026-12-21)
| Item | Why it could work | Falsified if |
|---|---|---|
| ~~Intraday ranker on liquid ETFs at measured costs~~ | Falsified (journal 2026-12-21-etf-intraday): IC t 9.9 but the top decile earns ~0.9 bps gross, below even a 1.2 bps round trip; Sharpe -0.34 at 4 bps | IC t < 2, or Sharpe <= 0 at 2x the pre-registered cost, or below SPY |
| ~~Reversal as an SPY overlay (fixed blends)~~ | Falsified (journal 2026-12-21-reversal-overlay): blends 0.77-0.84 vs SPY 0.86; the champion is a levered market bet (beta 1.1), not a diversifier | Sharpe not above SPY's with paired t >= 2 at 1x and 2x |
| ~~Point-in-time news dataset~~ | Built 2026-12-20 (`wf news fetch`, `data/news/`), but the account's news history starts 2026-04-29: about 7 weeks before the research cutoff, so it is forward data for now | (coverage and timestamp checks in docs/progress.md) |

## Next: cheap tests with a strong prior (hours each, existing data)
| Item | Why it could work | Falsified if |
|---|---|---|
| Residual reversal: rank on return net of beta x SPY (and sector) instead of raw return | The literature's reversal is much stronger on residuals; raw reversal mixes in market and sector moves | Walk-forward Sharpe not above the champion rerun at the same windows and warm-up, at 1x and 2x |
| Volume-conditioned reversal: skip losers that fell on heavy volume | Low-volume drops tend to revert (liquidity), high-volume drops tend to continue (information) | Same as above, plus the skipped names must do worse out of sample |
| Intraday momentum on SPY/QQQ: the first half hour predicts the last half hour | Documented on index ETFs (hedging and late-informed flows); one trade a day at ETF costs | Out-of-sample t < 2 on the last-half-hour return, or Sharpe <= 0 at 2x costs |
| End-of-day momentum on big-move days in SPY/QQQ (leveraged-ETF rebalancing) | Leveraged ETFs must buy into the close on up days and sell on down days | Same as above, conditional on the day's move being large (threshold fixed in advance) |
| Calendar effects on SPY: pre-FOMC drift, turn of month, pre-holiday | Documented, rare enough to be cheap; FOMC dates are published in advance | Each effect tested separately; t < 2 out of sample, or not positive at 2x costs |
| Overnight-intraday tug of war: stocks with strong overnight returns revert intraday | Documented cross-sectional effect; we already run an overnight shadow | Sharpe <= 0 at 2x costs or IC t < 2 |
| A portfolio of the weak leads (vol-gated reversal, market-relative gaps, 30m model, overnight) at fixed equal-risk weights | Weak, uncorrelated edges add up; each alone is below SPY | Combined Sharpe not above SPY with paired t >= 2; weights fixed before the run |
| Phase-averaged reversal: average the champion over several rebalance start dates | Removes the 0.1-0.25 Sharpe noise from the start date, so every later comparison is fairer | (an analysis tool, not a strategy) |

## Then: builds that open new edges (days each)
| Item | What it needs | First test once built |
|---|---|---|
| Mid and small-cap universe, survivorship-free | Daily and minute bars for a broader set, including delisted names (Alpaca's inactive assets), point-in-time membership by liquidity | The champion reversal and the residual reversal on mid caps, with costs scaled to their wider spreads |
| Earnings events from SEC 8-K filings | Item 2.02 filings from EDGAR (free, back to 2001, with an acceptance timestamp: point-in-time); a nightly `wf news fetch` so the news dataset grows with honest first-seen times | Post-earnings drift using the earnings-day return as the surprise; earnings gaps vs unexplained gaps (news moves tend to continue, no-news moves revert). News-count features once a year of news has accumulated |
| Point-in-time sectors and XLC/XLRE bars | A dated sector source; two more ETF histories | Re-run the sector-relative studies without the static map's bias |
| Microstructure features from the collector (family G) | Months of recorded quotes | Spread and quote-imbalance features in the 15-minute ranker |

## Later: needs a human decision
- **Accurate stock costs.** SIP quotes (a paid Alpaca data plan) would measure stock spreads
  properly; paper fills are simulated, so only real orders measure real costs.
- **More forward shadows.** The challenger cap is 3; shadows place no orders, so a higher cap would let
  more leads (e.g. `volrank80_half`) build forward evidence in parallel.
- **Overfitting metrics.** Probability of backtest overfitting (combinatorially purged CV) alongside
  the deflated Sharpe: the research metrics are protected, so a human change.
- **Shorting.** Market-neutral versions (the reversal at volatility peaks, pairs) need shorting,
  which is off in this account.

## Aggressive track (same rules, its own ~$1,000 paper account if anything passes)
- News-catalyst gappers in small caps (after both builds), with a drawdown and worst-day limit
  reported alongside.
- Intraday momentum on QQQ with concentrated sizing (after the cheap test, only if it passes).
