# Research journal

Dated entries: ablations, experiments, decisions.

## Studies

Each study (pre-registration, trials, results, decision) is a file in
[`research_journal/`](research_journal/); one line each here, newest first. Every result is after
costs, out of sample, at or before the research cutoff.

- 2026-12-22 [company insiders buying their own stock](research_journal/2026-12-22-insider-purchases.md): 5,414 purchases of $100,000 or more in mid and
  small caps, bought at the first close after the filing, held five sessions. Falsified: +3.7 bps over similar stocks before 17.7 bps of costs (net t -0.54).
  The rise is in the next opening price (+112 bps). Lead: open to close +27 bps over SPY before costs (t 5.88), to be tested at real quotes.
- 2026-12-22 [seven index option strategies](research_journal/2026-12-22-options-strategies.md): 18 years of real end-of-day quotes on SPY, QQQ and
  IWM. All falsified: the best, a put spread sold at 45 days and closed at 21, has Sharpe 0.49 vs SPY 0.56 and adds nothing beyond SPY (t -0.42).
  The premium before costs was real in 2008-2013 (t 3.6) and is zero since. Index options closed.
- 2026-12-22 [orders that wait, for the 30-minute model](research_journal/2026-12-22-passive-orders.md): its 2,477 signals bought with a limit at the
  real SIP bid. Falsified: +0.1 bps a signal (SE 4.0), Sharpe 0.01 vs SPY 0.80; market orders at real quotes -1.7 bps. 85% fill, but the filled ones move +0.8
  bps and the missed ones +50.7. The real round trip was 9.8 bps, not the 7.3 charged. Even free fills at the midpoint give 0.75: line closed.
- 2026-12-22 [selling short-dated options](research_journal/2026-12-22-options.md): Cboe's weekly put-selling index against SPY 2006-2026, and 524 real
  SPY put spreads from 2024, five sessions. Falsified: Sharpe 0.26 vs 0.55 (paired t -2.47) and 0.35 / -0.12 at 1x / 2x vs 1.06; without market
  exposure -$2.7 a trade before costs [-13.5, +8.1]. $1,000 is too small (one $5 spread risks half of it). Not pursued.
- 2026-12-22 [what the opening auction costs](research_journal/2026-12-22-opening-auction-cost.md): a measurement. A $10,000 order in the auction of a
  top-100 stock costs about 5.5 bps a side by rule, not the 27 charged; a day order filled at the first quotes, as the paper champion sends it, about 15.
  The champion's signal at the open restates to 0.63 / 0.37 at 6 bps, 0.25 / -0.40 at 15, and 0.89 with no costs at all, vs SPY 0.85: no cost makes it a winner.
- 2026-12-22 [wrong daily closes](research_journal/2026-12-22-daily-closes.md): 1,164 of 3.98 million cached closes are over 30 bps from the official price,
  half of them on four days of March 2020. 779 confirmed by two sources are corrected on read. No verdict changes.
- 2026-12-22 [short-term momentum in mid caps](research_journal/2026-12-22-short-term-momentum.md): last month's winners with unusually
  heavy trading, held six sessions, close to close (`short_term_momentum`). Falsified: Sharpe 0.05 / -0.14 at 1x / 2x vs SPY 0.86, paired
  t -2.84; the picks did worse than the average mid cap before costs (-14 bps a hold, t -1.13).
- 2026-12-22 [first close above a one-year range in mid caps](research_journal/2026-12-22-range-breakout.md): held six sessions
  (`range_breakout`). Falsified: Sharpe -0.17 / -0.44 vs SPY 0.86, paired t -2.85, -15 bps a hold against the average mid cap (t -1.23).
- 2026-12-22 [the lean 30-minute model at measured costs](research_journal/2026-12-22-intraday-costs.md): costs by stock and time of day
  (`configs/costs/us_stocks_intraday.yaml`, 7,320 more quote windows), $1,000 cash account. Falsified: 8.1 bps gross against 7.3 charged, Sharpe 0.08 /
  -0.60 vs SPY 0.80, paired t -1.20. The picks do beat random stocks and random times: a real signal the size of its costs.
- 2026-12-22 [aggressive intraday experiment](research_journal/2026-12-22-intraday-aggressive.md): earnings-morning gap-ups, two 48% positions
  on $1,000 (`earnings_gap_go`). Falsified: +2.6% / -8.8% in total over 2021-08 to 2026-06 at 1x / 2x (SPY +77.8%), max drawdown -21.3%, no better than random
  entries on the same mornings.
- 2026-12-22 [the champion's signal at the close](research_journal/2026-12-22-champion-at-the-close.md): the top 100,
  filled at the next close (`xs_reversal_moc`) against the next opening auction, at measured costs. Not a
  winner: close 0.48 / 0.05, open -0.30 / -1.49 at 1x / 2x vs SPY 0.85. The close is better by 10.9 bps a day (t 8.80) only because the open is charged
  4.5 times the spread; at the same spread there is no difference (t -0.18). The real cost of the opening auction decides whether the
  paper champion can work.
- 2026-12-21 [post-earnings drift in mid and small caps](research_journal/2026-12-21-small-cap-earnings-drift.md): the
  top-100 study's events, bought and sold at the close, hold 4 sessions (`earnings_drift_moc`; primary: mid caps).
  Falsified: mid 0.16 / -0.05, small -0.02 / -0.43 at 1x / 2x vs SPY 0.85; excess over the average name -0.6 bps (t -0.06) and
  +9.6 bps (t 1.42).
- 2026-12-21 [reversal in mid and small caps](research_journal/2026-12-21-small-cap-reversal.md): the champion's signal,
  staggered, on ranks 101-500 and 501-1500, at the close and at the open (primary: mid caps at the close).
  Falsified: Sharpe -0.00 / -0.36 (mid) and -0.11 / -0.70 (small) at the close, worse at the open, vs SPY 0.85. Without costs the
  picks beat the average name by only 3.0 bps (t 0.25) and 7.7 bps (t 0.68).
- 2026-12-21 [trading costs for mid and small caps](research_journal/2026-12-21-small-cap-costs.md): a measurement, no
  trials. 6,795 windows of historical SIP quotes (free plan), 1,027 symbols. Half-spread a side to charge at $10 and up (75th
  percentile): 6 bps at $100M+ a day, 9 at $50-100M, 12 at $25-50M, 18 at $10-25M, 41 at $1-5M. Large-cap round trip, quoted
  median: 11.7 bps at 09:31, 5.0 at 09:50, 2.0-2.9 from midday (assumed: 8). 09:31 costs 4.1x the rest of the day. Start
  small caps at $25-100M a day. Daily-bar spread estimators (EDGE, Abdi-Ranaldo) are not usable.
- 2026-12-21 [the champion on a cleaned top-100 universe](research_journal/2026-12-21-champion-clean-universe.md): its
  rules on `us_broad:large` (no duplicate renamed tickers, dead tickers settled), a correction to the reference, not a
  candidate. **Phase-averaged Sharpe 0.43 at 1x (0.68 on the old list), max drawdown -54%, SPY 0.86: the new
  reference.** Same signal; nearly all of the gap is in windows where the parameter choice differed.
- 2026-12-21 [portfolio of the weak leads](research_journal/2026-12-21-weak-lead-portfolio.md): vol-gated reversal,
  market-relative gaps, 30-minute model and index-ETF overnight at causal equal-risk weights, unlevered, from stored
  walk-forward returns (2021-11..2026-06). Falsified: Sharpe 0.16 / -0.85 at 1x / 2x vs SPY 0.76, paired t -1.57;
  without the overnight sleeve 0.84 / 0.60 (t 0.18). Correlations at most 0.36. Trial count 22,979.
- 2026-12-21 [overnight persistence](research_journal/2026-12-21-overnight-persistence.md): the tug of war's other leg,
  buy the 10 strongest trailing-21-session overnight names at the close and sell at the next open (variant: keep them
  while in the top 20). Falsified: +10.0 bps a night gross, of which only +4.8 (t 2.17) over the average eligible name, Sharpe
  0.32 / -0.47 at 1x / 2x (variant 0.61 / 0.47, beta 1.09, excess t 0.65) vs SPY 0.86, random entry not beaten. New
  `overnight_persistence`. Trial count 23,115.
- 2026-12-21 [overnight-intraday tug of war](research_journal/2026-12-21-tug-of-war.md): rank the universe on the
  trailing 21-session overnight return, buy the 10 weakest at the open and sell at the close (variant: also short
  the 10 strongest). Falsified: +3.9 / +2.0 bps a trade gross, Sharpe -0.37 / -1.03 at 1x and -1.06 / -2.42 at 2x vs
  SPY 0.86, random entry not beaten, IC +0.008 (out-of-sample t 1.89). The overnight leg persists (IC t 4.2): an
  untested lead. New `overnight_reversal`. Trial count 22,711.
- 2026-12-21 [end-of-day momentum on big-move days](research_journal/2026-12-21-big-move-close.md): SPY and QQQ,
  15:30 -> 15:59 in the day's direction when the move exceeds 1 trailing 20-session sigma, long only and
  long/short. Falsified: +0.35 / -0.19 bps a trade gross (t 0.2 / -0.1), Sharpe -1.49 / -1.85 at 1x and -2.89 / -3.54
  at 2x vs SPY 0.86, below random entry. New `big_move_momentum`.
- 2026-12-21 [intraday momentum on SPY/QQQ](research_journal/2026-12-21-intraday-momentum.md): trade the last
  half hour (15:30 -> 15:59) in the direction of the first (previous close -> 10:00), long only and long/short,
  50% per ETF. Falsified: -0.6 / -0.4 bps a trade gross, -8.7 / -8.5 net at 8 bps, Sharpe -3.59 / -4.36 vs SPY
  0.86, below random entry. Pearson r +0.06 (t 3.9) out of sample but a tail effect (Newey-West t 1.2, rank IC
  < 0, sign right 49.5%). New `intraday_momentum`. Trial count 22,371.
- 2026-12-21 [calendar effects on SPY](research_journal/2026-12-21-calendar-effects.md): turn of month (-1..+3),
  pre-holiday, pre-FOMC (close to 13:55; dates from federalreserve.gov), SPY minute bars, cash otherwise.
  Falsified: Sharpe 0.40 / 0.32 / 0.55 at 1x (0.27 / 0.00 / 0.23 at 2x) vs SPY 0.84, none beats random entry;
  the 50% SPY + 50% windows overlays 0.81 / 0.86 / 0.88 (best paired t 1.21). New `calendar_window`,
  `configs/calendar/fomc_statements.yaml`.
- 2026-12-21 [phase-averaged champion](research_journal/2026-12-21-phase-averaged-champion.md): the champion
  walk-forward at 15 pre-registered warm-ups (10-24 sessions: every rebalance phase of holds 3 and 5 once), 1x
  and 2x, combined with the new `wf phases` (equal-weight book of the phases' daily returns). **New reference:
  Sharpe 0.68 at 1x, 0.52 at 2x** (mean single phase 0.59 / 0.45) vs SPY 0.86; single phases range 0.27-0.88
  (1x) and -0.01-0.74 (2x). The stored 0.67 / 0.71 was a lucky phase at 2x. Trial count 22,031.
- 2026-12-21 [post-earnings drift](research_journal/2026-12-21-earnings-drift.md): buy the day after an 8-K
  earnings filing whose reaction beat SPY by 3%+ (first 8-K per ticker per quarter, intraday filings excluded,
  point-in-time `EarningsStore` read), hold 5 (variant 3) sessions, `earnings_drift`. Falsified: Sharpe 0.38 /
  0.30 (hold 3: 0.45 / 0.34) at 1x / 2x vs SPY 0.86, paired t -1.24 (-1.00); +38 bps a trade net but no better
  than random entries into the same names (44th / 84th percentile, 95th needed). Rerun
  2026-12-22 with 12 tickers' filings corrected: still falsified (0.37 / 0.44 at 1x).
- 2026-12-21 [volume-conditioned reversal](research_journal/2026-12-21-volume-reversal.md): the champion
  skipping losers whose lookback volume is above 2x (alternative 1.5x) their trailing 60-session median,
  refilled to 10 names (`xs_reversal_volume`). Falsified: Sharpe 0.36 / 0.27 and 0.46 / 0.41 at 1x / 2x vs the
  champion rerun's 0.65 / 0.41 (paired t -1.00 / -0.68); skipped names not worse out of sample (per-rebalance
  t -1.05 / -0.49; pooled, the 2x-volume losers did better). Trial count 16,795.
- 2026-12-21 [residual reversal](research_journal/2026-12-21-residual-reversal.md): the champion ranked on the
  return net of 60-session beta x SPY (variant: x the sector SPDR, static map), `xs_reversal_residual`, vs the
  champion rerun at the same 80-session warm-up. Falsified: Sharpe 0.69 / 0.56 (market) and 0.59 / 0.52
  (sector) vs 0.65 / 0.41 at 1x / 2x, paired t 0.16 / -0.21 at 1x; beta 1.11-1.13, not lower (a long-only
  basket keeps the market's beta whatever it ranks on). The champion rerun itself drops to 0.41 at 2x (warm-up
  phase noise again).
- 2026-12-21 [reversal as an SPY complement](research_journal/2026-12-21-reversal-overlay.md): 50/50 SPY and
  champion (analysis), SPY plus a beta-hedged half reversal (analysis), and a tradable 50% sector-SPDR sleeve
  plus the reversal (`xs_reversal_blend`, engine). Falsified: Sharpe 0.81 / 0.77 / 0.82 at 1x and 0.84 / 0.82 /
  0.59 at 2x vs SPY 0.86, every vol-matched paired t negative. The reversal has beta 1.1 to SPY: a levered
  market bet, not a diversifier.
- 2026-12-21 [lean intraday ranker on the core ETFs](research_journal/2026-12-21-etf-intraday.md): ridge
  15m / 30m lean on the 15 core ETFs at a pre-registered 4 bps round trip (measured spreads and fills).
  Falsified: IC +0.021 (t 9.9) but 9 trades, Sharpe -0.34 / -0.35 at 1x / 2x (30m: -0.48 / -0.70) vs SPY
  0.80; the top prediction decile earns < 1 bp gross. Trial count 15,095.
- 2026-12-20 [staggered reversal](research_journal/2026-12-20-staggered-reversal.md): the champion's signal as
  `hold_sessions` overlapping sub-portfolios, one re-picked each session (`xs_reversal_staggered`). Falsified:
  Sharpe 0.45 / 0.30 at 1x / 2x vs SPY 0.86 and the champion's 0.67; the daily re-picks churn.
- 2026-12-20 [hold-to-close ranking](research_journal/2026-12-20-close-horizon.md): the lean 15-minute
  families on the to-the-close label. Falsified: IC -0.002 (all families -0.001), Sharpe -0.41 / -0.93 at
  1x / 2x (all families -0.77 / -1.35); the 15-minute ranking is gone by the close.
- 2026-12-20 [scaled-exit label](research_journal/2026-12-20-scaled-exit-label.md): ridge on the mean of
  the 15- and 30-minute net labels (half out at each). Falsified: IC +0.0166, 18 trades, Sharpe 0.08 / 0.02
  at 1x / 2x vs ridge_30m_lean's 0.34 / 0.24; wins on the cost curve only at 3 bps.
- 2026-12-20 [sector-relative returns](research_journal/2026-12-20-sector-relative.md): family J (stock
  minus its sector ETF) on the lean ranker. Mostly falsified: +0.0009 IC at 15m (t 2.4; Sharpe 0.16 / 0.05
  vs 0.10 / 0.01 on 26 vs 20 trades), but at 30m Sharpe 0.04 / -0.07 vs 0.29 / 0.19. No candidate.
- 2026-12-19 [sells-first rebalance](research_journal/2026-12-19-sells-first-rebalance.md): the champion runs
  ~70% invested because a rebalance's buys were checked against gross before its sells fill. New opt-in
  `portfolio.net_pending_sells` (engine) and `risk.net_pending_sells` (paper), default off (versions unchanged;
  default path reproduces exactly). Invested at rebalances 0.75 -> 0.92, but walk-forward Sharpe falls
  (0.55 vs 0.67 at 1x, 0.50 vs 0.71 at 2x; paired t -0.23 / -0.67): falsified. Post hoc at fixed 3/3:
  0.69 vs 0.48 (t 1.72), a lead only. Both flags stay off. Trial count 14,156.
- 2026-12-19 [vol-scaled reversal](research_journal/2026-12-19-vol-scaled-reversal.md): 5 exposure-scaling
  variants and in-sample gate selection on the champion, 16 walk-forward runs at 1x and 2x. Trading more in
  high volatility fails (Sharpe 0.37-0.64 vs 0.67; in the top vol fifth the champion is mostly beta);
  half gross in the top fifth is a weak lead (0.86 / 0.90, max DD -44%, bootstrap P 0.23); gate selection
  per window beats it at 1x only. A warm-up-only control moves the Sharpe by 0.1-0.25. Trial count 13,626.
- 2026-12-19 [delayed reversal entry](research_journal/2026-12-19-delayed-reversal-entry.md): the champion's
  picks bought at 09:45 instead of the opening auction, with and without a 15/30-minute model skip, in a new
  minute-aware harness (`intraday_entry:`; open entry reproduces the daily run exactly). 09:45 lifts Sharpe
  0.54 -> 0.99 but paired t 1.70 (< 2), mostly from exposure (the open rebalance runs ~70% invested); without
  hold 5 the gain is t 0.63. Model skips lose to plain 09:45. All falsified; trial count 12,571.
- 2026-12-18 [regime filters](research_journal/2026-12-18-regime-filters.md): 8 fixed risk-on gates
  (`gated_<strategy>`) on the champion and ORB, 36 walk-forward runs at 1x and 2x costs. 7 of 8 lower the
  reversal's Sharpe; none rescues ORB. Only `volrank80` passed (Sharpe 0.88 vs 0.67, max DD -32% vs -55%),
  weakly: the gain sits in 2018-2021, bootstrap P(no gain) 0.23. The Hurst trade-state filter carries no
  information on ORB (t 0.9). No champion change. Trial count 7,597.
- 2026-12-18 [relative gaps](research_journal/2026-12-18-relative-gaps.md): gap-and-go on gaps net of the
  market's or the sector's gap. Primary (sector-relative) falsified: Sharpe 0.35 vs raw 0.39. Market-relative
  (0.56, +16.3 bps a trade) and beta-adjusted (0.55) miss SPY (0.78) and random entries: a weak lead at most.
  The aggressive track (50% x 2) fails: +18.9% vs SPY +77.7%, max DD -35%. Trial count 5,831.
- 2026-12-18 [opening gaps](research_journal/2026-12-18-opening-gaps.md): the opening scan and two long-only
  rules. Gap-and-go: +9.6 bps a trade, Sharpe 0.39 vs SPY 0.78, no better than random entries on gap days.
  Gap reversal loses before costs (gap-downs continue). Falsified. Trial count 1,913.
- 2026-12-17 [LightGBM on daily labels](research_journal/2026-12-17-lgbm-daily.md): out-of-sample IC
  negative (3d -0.005, 5d -0.014); the Sharpe is market beta. Falsified; daily-label models dropped.
- 2026-12-17 [cost edge](research_journal/2026-12-17-cost-edge.md): keeping more of the 15-minute edge. The
  30-minute label keeps more at 6-8 bps (Sharpe 0.34 vs 0.10 at 8 bps), less at 2-4; long-short helps only at
  ~2 bps; the model as an overlay on ORB doesn't help; 60 minutes is too long. Nothing beats SPY; led to the
  `ridge_30m_lean_shadow` challenger. Trial count 1,345.

## Ablations

Appended by `wf features ablate`.

- 2026-12-16 09:26 UTC: ablation (ridge_15m.yaml): family A (price_action): DROP; Sharpe at 1.5x costs -0.23 with vs 0.61 without; IC +0.0153 vs +0.0091 [ridge_15m-20261216-092230-7eeb745e / ridge_15m-noa-20261216-092656-42370a7d]

- 2026-12-16 09:38 UTC: ablation (ridge_15m.yaml): family B (trend): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.76 without; IC +0.0153 vs +0.0166 [ridge_15m-20261216-093254-7eeb745e / ridge_15m-nob-20261216-093806-10b4bfbb]

- 2026-12-16 09:49 UTC: ablation (ridge_15m.yaml): family C (momentum): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.46 without; IC +0.0153 vs +0.0157 [ridge_15m-20261216-094402-7eeb745e / ridge_15m-noc-20261216-094927-59ad0ad9]

- 2026-12-16 10:00 UTC: ablation (ridge_15m.yaml): family D (mean_reversion): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.39 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-095524-7eeb745e / ridge_15m-nod-20261216-100050-7cd1981f]

- 2026-12-16 10:11 UTC: ablation (ridge_15m.yaml): family E (volatility): DROP; Sharpe at 1.5x costs -0.23 with vs 0.01 without; IC +0.0153 vs +0.0159 [ridge_15m-20261216-100647-7eeb745e / ridge_15m-noe-20261216-101158-6b0ffb43]

- 2026-12-16 10:23 UTC: ablation (ridge_15m.yaml): family F (volume_flow): DROP; Sharpe at 1.5x costs -0.23 with vs -0.16 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-101753-7eeb745e / ridge_15m-nof-20261216-102307-0c2c31d8]

- 2026-12-16 10:33 UTC: ablation (ridge_15m.yaml): family H (relative): DROP; Sharpe at 1.5x costs -0.23 with vs 0.22 without; IC +0.0153 vs +0.0093 [ridge_15m-20261216-102904-7eeb745e / ridge_15m-noh-20261216-103353-3cfcdae1]

- 2026-12-16 10:45 UTC: ablation (ridge_15m.yaml): family I (regime): DROP; Sharpe at 1.5x costs -0.23 with vs -0.09 without; IC +0.0153 vs +0.0148 [ridge_15m-20261216-103949-7eeb745e / ridge_15m-noi-20261216-104514-6083272e]

- 2026-12-16 10:56 UTC: ablation (ridge_15m.yaml): family M (calendar): DROP; Sharpe at 1.5x costs -0.23 with vs -0.12 without; IC +0.0153 vs +0.0154 [ridge_15m-20261216-105111-7eeb745e / ridge_15m-nom-20261216-105639-cf7a44d8]

- 2026-12-16 10:58 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family A (price_action): KEEP by paired IC (trades 77/3, Sharpe needs 100); IC gain +0.0063 (t +7.8); Sharpe at 1.5x -0.23 with vs 0.61 without; IC +0.0153 vs +0.0091 [ridge_15m-20261216-092230-7eeb745e / ridge_15m-noa-20261216-092656-42370a7d]

- 2026-12-16 10:58 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family B (trend): DROP by paired IC (trades 77/81, Sharpe needs 100); IC gain -0.0012 (t -3.7); Sharpe at 1.5x -0.23 with vs -0.76 without; IC +0.0153 vs +0.0166 [ridge_15m-20261216-093254-7eeb745e / ridge_15m-nob-20261216-093806-10b4bfbb]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family C (momentum): DROP by paired IC (trades 77/53, Sharpe needs 100); IC gain -0.0004 (t -1.3); Sharpe at 1.5x -0.23 with vs -0.46 without; IC +0.0153 vs +0.0157 [ridge_15m-20261216-094402-7eeb745e / ridge_15m-noc-20261216-094927-59ad0ad9]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family D (mean_reversion): DROP by paired IC (trades 77/66, Sharpe needs 100); IC gain -0.0005 (t -2.0); Sharpe at 1.5x -0.23 with vs -0.39 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-095524-7eeb745e / ridge_15m-nod-20261216-100050-7cd1981f]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family E (volatility): DROP by paired IC (trades 77/61, Sharpe needs 100); IC gain -0.0005 (t -1.7); Sharpe at 1.5x -0.23 with vs 0.01 without; IC +0.0153 vs +0.0159 [ridge_15m-20261216-100647-7eeb745e / ridge_15m-noe-20261216-101158-6b0ffb43]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family F (volume_flow): DROP by paired IC (trades 77/78, Sharpe needs 100); IC gain -0.0005 (t -2.9); Sharpe at 1.5x -0.23 with vs -0.16 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-101753-7eeb745e / ridge_15m-nof-20261216-102307-0c2c31d8]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family H (relative): KEEP by paired IC (trades 77/52, Sharpe needs 100); IC gain +0.0060 (t +10.9); Sharpe at 1.5x -0.23 with vs 0.22 without; IC +0.0153 vs +0.0093 [ridge_15m-20261216-102904-7eeb745e / ridge_15m-noh-20261216-103353-3cfcdae1]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family I (regime): KEEP by paired IC (trades 77/54, Sharpe needs 100); IC gain +0.0005 (t +2.3); Sharpe at 1.5x -0.23 with vs -0.09 without; IC +0.0153 vs +0.0148 [ridge_15m-20261216-103949-7eeb745e / ridge_15m-noi-20261216-104514-6083272e]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family M (calendar): DROP by paired IC (trades 77/67, Sharpe needs 100); IC gain -0.0000 (t -0.6); Sharpe at 1.5x -0.23 with vs -0.12 without; IC +0.0153 vs +0.0154 [ridge_15m-20261216-105111-7eeb745e / ridge_15m-nom-20261216-105639-cf7a44d8]

- 2026-12-21 01:54 UTC: ablation (ridge_15m_lean_j.yaml): family J (cross_asset): KEEP by paired IC (trades 26/20, Sharpe needs 100); IC gain +0.0009 (t +2.4); Sharpe at 1.5x 0.10 with vs 0.05 without; IC +0.0202 vs +0.0192 [ridge_15m_lean_j-20261221-015049-7a233021 / ridge_15m_lean_j-noj-20261221-015441-e61b5eeb]

- 2026-12-21 02:15 UTC: ablation (ridge_30m_lean_j.yaml): family J (cross_asset): DROP by Sharpe at 1.5x costs; IC gain +0.0008 (t +1.8); Sharpe at 1.5x -0.01 with vs 0.24 without; IC +0.0126 vs +0.0118 [ridge_30m_lean_j-20261221-021134-f6296ef1 / ridge_30m_lean_j-noj-20261221-021516-2441f66e]
