# 2026-12-18: opening gaps (event-driven intraday, long only)

**Starting point.** Every continuous intraday signal so far has an edge of a few bps a trade against
4-8 bps of costs. Events move prices by several percent, so costs matter far less: the first event is the
overnight gap, known minutes after the open. The track serves two goals (journal of the user's
direction): a low-risk strategy that beats the market, and an aggressive day-trading strategy for a
~$1,000 cash account (long only, buys per day at most the settled cash).

**Data.** The opening scan (`wf events scan`, `walkforward/events/`): 479,690 symbol-sessions, 358 universe
symbols, 2020-07-27..2026-06-18 (the research cutoff), IEX minute bars as traded live, SIP official closes,
point-in-time membership. A row is what is known 15 minutes after the open: the gap against the
previous close on the session's share basis, the opening range, relative opening volume (20 prior
sessions, split-adjusted), and SIP/IEX daily volume (`market_scale`, prior sessions) for realistic fills.
Gaps of 2%+ on member stocks with relative volume 1.5+: 9,787 (5,055 up, 4,732 down). Every member gap
beyond 30% was checked by hand against a known event.

Three data problems were found and fixed on the way (details in `docs/progress.md`): Alpaca `unit_splits`
mapped to splits (PANW 2026-02-11, a fake 2.2:1 split in every adjusted series), relative volume across
splits, and IEX bars understating liquidity ~50x (fills and participation costs now use the market's
volume; before the fix the first backtest paid ~18 bps a side instead of 4).

**Hypotheses and falsification.**
1. *Gap-and-go.* A stock that gaps up on heavy opening volume and then closes above its 15-minute opening
   range keeps going for the day. Falsified if the walk-forward Sharpe after 1x costs is not positive and
   above SPY's, or if it doesn't beat random entries on the same days.
2. *Gap reversal.* A stock that gaps down on heavy volume and then reclaims its opening range has
   exhausted its sellers and drifts back toward the previous close. Same falsification.

**Trials.** `opening_gap` (long only, 10% a position, up to 5, stop at the range low, flat before the
close, daily buys at most the starting equity), walk-forward 12-month train / 3-month test, out of
sample 2021-08-24..2026-06-18, costs 4 bps a side (1x). Sweeps: min gap {2, 3, 5%} x min relative volume
{1.5, 2, 3} (x gap-fill target {none, prev close} for the reversal). Registry trial count now 1,913.

| run | registry run | trades | win rate | gross / net bps a trade | return | Sharpe | SPY Sharpe | max DD | deflated |
|---|---|---|---|---|---|---|---|---|---|
| gap_go (backtest, defaults) | 20261218-051024-23c1be84 | 1,437 | 48% | 22.0 / 13.9 | +20.9% | 0.57 | 0.96 | -11.0% | 0.00 |
| **gap_go (walk-forward)** | 20261218-051718-0e022969 | 895 | 49% | 17.7 / 9.6 | +8.5% | 0.39 | 0.78 | -8.4% | 0.00 |
| **gap_reversal (walk-forward)** | 20261218-051718-5935b94c | 467 | 45% | -13.4 / -21.7 | -9.6% | -0.64 | 0.78 | -14.4% | 0.00 |

Robustness (walk-forward runs): both fail beats-benchmark, deflated Sharpe, bootstrap Sharpe, random
entry and positive months; gap_go also fails profit concentration.

**Conclusions.**
1. *Gap-and-go: falsified as a strategy, informative as a fact.* Gap-ups on heavy volume drift up a little
   (+9.6 bps a trade after costs out of sample), but the strategy earns half SPY's Sharpe and does **not
   beat random entries on the same gap days**: the opening-range breakout adds nothing; the small edge is
   the gap-up drift itself. The default backtest's 0.57 shrank to 0.39 once parameters were chosen on
   the past only.
2. *Gap reversal: falsified decisively.* It loses before costs (-13.4 bps a trade): gap-downs that reclaim
   their range keep falling. Continuation, not reversal, which a cash account can't trade (shorting).
   Practical rule: don't buy gap-downs in the morning.
3. The worst single trades (-12.5%, -10.9%) are stops that gapped through: overnight-style risk inside a
   day trade, which concentrated aggressive sizing would turn into large account drawdowns.

**Next (ideas backlog).** Gaps with a known cause (earnings dates, news), gap-ups conditioned on the
market and sector (a stock gapping against a flat market), entries other than the range breakout (VWAP
pullback, first-hour momentum vs random), and aggressive-track variants selected by total return with a
drawdown limit. Real stock costs (the model sleeve's fills) still decide whether thin edges survive.
