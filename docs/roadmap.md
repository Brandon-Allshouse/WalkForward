# Research roadmap

The ordered plan for finding an edge; `docs/ideas_backlog.md` is the full list of untested ideas
and `docs/journal.md` the results. Every item here runs under the same rules as everything else
(SPEC §2): written hypothesis and falsification rule before any real-data run, walk-forward, 1x and
2x costs, every run in the registry, no holdout, a journal entry even when it fails.

Where we stand (2026-12-21): 41 studies in the journal, nothing beats SPY after costs and deflation.
The champion (5-day reversal; phase-averaged walk-forward Sharpe 0.68 at 1x, 0.52 at 2x costs, the stored
single-phase run 0.67 / 0.71) is positive but below SPY (0.86) over 2018-2026. The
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
| ~~Residual reversal (rank net of beta x SPY, or x the sector ETF)~~ | Falsified (journal 2026-12-21-residual-reversal): Sharpe 0.69 / 0.56 (market) and 0.59 / 0.52 (sector) vs the champion rerun's 0.65 / 0.41 at 1x / 2x, paired t 0.16 / -0.21; beta 1.11-1.13, not lower | Sharpe not above the champion rerun at 1x with paired t >= 2, or not above at 2x |
| ~~Volume-conditioned reversal (skip losers that fell on heavy volume)~~ | Falsified (journal 2026-12-21-volume-reversal): Sharpe 0.36 / 0.27 (ratio > 2) and 0.46 / 0.41 (> 1.5) vs 0.65 / 0.41; skipped names did not do worse out of sample | Same, plus skipped names worse than kept out of sample (t <= -2) |
| ~~Phase-averaged champion (measurement)~~ | Done (journal 2026-12-21-phase-averaged-champion, `wf phases`): 15 warm-ups, the equal-weight book of the phases scores **Sharpe 0.68 / 0.52 at 1x / 2x** (the new reference), single phases 0.27-0.88 / -0.01-0.74 | (an analysis tool, not a strategy) |
| ~~Post-earnings drift on the SEC 8-K dataset~~ | Falsified (journal 2026-12-21-earnings-drift): buy after a +3% earnings-day reaction net of SPY, hold 5 (3): Sharpe 0.38 (0.45) vs SPY 0.86, +38 bps a trade net but no better than random entries into the same names (44th / 84th percentile) | Sharpe not above SPY with paired t >= 2, or not positive at 2x, or random entry not beaten |
| ~~Calendar effects on SPY (turn of month, pre-holiday, pre-FOMC)~~ | Falsified (journal 2026-12-21-calendar-effects): in cash otherwise Sharpe 0.40 / 0.32 / 0.55 at 1x (0.27 / 0.00 / 0.23 at 2x) vs SPY 0.84, none beats random entry; the "SPY otherwise" overlays 0.81 / 0.86 / 0.88 (best paired t 1.21). FOMC dates from federalreserve.gov in `configs/calendar/fomc_statements.yaml` | Each effect separately: Sharpe not above SPY with paired t >= 2, or not positive at 2x, or random entry not beaten |
| ~~Intraday momentum on SPY/QQQ (first half hour -> last half hour)~~ | Falsified (journal 2026-12-21-intraday-momentum): -0.6 / -0.4 bps a trade gross (long only / long-short), so -8.7 bps net at 8 bps: Sharpe -3.6 / -4.4; Pearson r +0.06 (t 3.9) is a tail effect (Newey-West t 1.2, rank IC < 0, sign right 49.5%) | Out-of-sample t < 2, Sharpe <= 0 at 2x, below SPY, or random entry not beaten |
| ~~End-of-day momentum on big-move days in SPY/QQQ (leveraged-ETF rebalancing)~~ | Falsified (journal 2026-12-21-big-move-close): days beyond 1 trailing sigma, +0.35 / -0.19 bps a trade gross (long only / long-short, t 0.2 / -0.1), Sharpe -1.49 / -1.85 at 1x; big moves continue no more than small ones | Signal t < 2, Sharpe <= 0 at 2x, not above SPY with paired t >= 2, or random entry not beaten |
| ~~Overnight-intraday tug of war (weak trailing overnight returns, held open to close)~~ | Falsified (journal 2026-12-21-tug-of-war): IC +0.008 (out-of-sample t 1.89), +3.9 / +2.0 bps a trade gross (long only / long-short) against 8 bps of costs, Sharpe -0.37 / -1.03 at 1x, -1.06 / -2.42 at 2x | IC t < 2, Sharpe <= 0 at 2x, not above SPY with paired t >= 2, or random entry not beaten |
| ~~A portfolio of the weak leads (vol-gated reversal, market-relative gaps, 30m model, overnight) at equal-risk weights~~ | Falsified (journal 2026-12-21-weak-lead-portfolio, an analysis of stored returns): Sharpe 0.16 / -0.85 at 1x / 2x vs SPY 0.76, paired t -1.57; without the losing overnight sleeve 0.84 / 0.60, t 0.18. Correlations are low (at most 0.36), but the edges are too small after costs | Sharpe not above SPY with paired t >= 2 at 1x, or not above at 2x |
| ~~Overnight persistence (strong trailing overnight returns, held close to open)~~ | Falsified (journal 2026-12-21-overnight-persistence): +10.0 bps a night gross but +4.8 (t 2.17) over the average eligible name, against 8 bps of costs; Sharpe 0.32 / -0.47 at 1x / 2x; kept while in the top 20: 0.61 / 0.47, excess t 0.65 | Sharpe not above SPY with paired t >= 2, or <= 0 at 2x, or random entry not beaten, or excess over the average name t < 2 |
| ~~Point-in-time news dataset~~ | Built 2026-12-20 (`wf news fetch`, `data/news/`), but the account's news history starts 2026-04-29: about 7 weeks before the research cutoff, so it is forward data for now | (coverage and timestamp checks in docs/progress.md) |

## Next: cheap tests with a strong prior (hours each, existing data)
None left: every row was tested (table above). The next step is one of the builds below.

## Then: builds that open new edges (days each)
| Item | What it needs | First test once built |
|---|---|---|
| Mid and small-cap universe, survivorship-free | Daily and minute bars for a broader set, including delisted names (Alpaca's inactive assets), point-in-time membership by liquidity | The champion reversal and the residual reversal on mid caps, with costs scaled to their wider spreads |
| ~~Earnings events from SEC 8-K filings~~ | Built 2026-12-20: `wf earnings fetch`, `data/earnings/` (Item 2.02 from 2004-08, Item 12 from 2003-07; acceptance time + `tradable_session`); nightly news + earnings refresh in the retrainer (21:30 ET weekdays). Coverage and gap check in docs/progress.md | ~~Post-earnings drift using the earnings-day return as the surprise~~ (falsified 2026-12-21, `earnings_drift`); next: earnings gaps vs unexplained gaps (news moves tend to continue, no-news moves revert), PEAD on mid and small caps. News-count features once a year of news has accumulated |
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
- ~~Intraday momentum on QQQ with concentrated sizing~~ (dropped: the cheap test failed, journal
  2026-12-21-intraday-momentum; the big-move-day version failed too, journal 2026-12-21-big-move-close).
