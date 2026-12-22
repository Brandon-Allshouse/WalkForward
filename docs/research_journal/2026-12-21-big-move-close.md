# 2026-12-21: end-of-day momentum on big-move days, SPY and QQQ (leveraged-ETF rebalancing)

**Starting point.** Roadmap "Next: cheap tests" row "End-of-day momentum on big-move days in SPY/QQQ". Leveraged
and inverse ETFs must trade near the close in the direction of the day's move to restore their leverage, by
an amount proportional to the move (L(L-1) x assets x return, the same sign for +L and -L funds; Cheng and
Madhavan 2009), and option dealers short gamma hedge the same way. Baltussen, Da, Lammers and Martens
("Hedging demand and market intraday momentum", Journal of Financial Economics 2021) report that the return
from the previous close to 30 minutes before the close predicts the last half hour. The flow is only large on
large-move days. The unconditional first-half-hour version failed today (journal
2026-12-21-intraday-momentum): zero gross edge, a positive correlation only through the tails.

**What was already seen.** That study looked at the same last-half-hour returns over the same sessions and
found that large *first-half-hour* moves carry the correlation. This test uses a different signal (the whole day's
move) and I have not computed any statistic of it, but the idea of conditioning on size is not
independent of the sample: a pass here would be weaker evidence than its t suggests.

## Data

As the earlier study: SIP 1-minute bars for SPY and QQQ from the cache, regular hours, offline; adjusted
closes for the signal, raw prices for orders.

## Pre-registration (written before any real-data run or statistic of this study)

**Strategy** `big_move_momentum` (`walkforward/strategies/big_move_momentum.py`; a sibling of
`intraday_momentum`, whose code and configs are unchanged), SPY and QQQ, fixed parameters, no sweep:
- **Signal** on the 15:29 bar (closes at 15:30; half-days 12:29): `move` = that bar's close / the previous
  session's last close - 1; `sigma` = standard deviation (ddof 1) of the 20 daily close-to-close returns ending
  the previous session.
- **Threshold, fixed in advance**: trade only if `|move| > 1.0 x sigma` (`threshold: 1.0`, `vol_sessions: 20`).
  Reason: the flow has to be large relative to what the market normally absorbs, so the move is measured in
  units of recent daily volatility, not in fixed percent (a fixed 1% would put nearly all trades in 2020 and
  2022). One sigma is the plain definition of "larger than a typical day", and 20 sessions is this repo's standard
  one-month window. Neither was chosen by looking at outcomes; no other value will be run as part of the verdict.
- **Entry** at the open of the 15:30 bar in the direction of the move; **exit** the engine's intraday flatten at
  the open of the 15:59 bar (`intraday_flatten_minutes_before_close: 1`; half-days 12:30 and 12:59). The
  closing auction is not modelled.
- **Sizing** 50% of equity per ETF, at most 100% gross, one entry per symbol a day. Cash otherwise.
- **Variants, judged separately**: **long only** (primary: up moves only) `big_move/big_move_long.yaml`; **long/short**
  (secondary; shorting is off in the accounts, so a pass would need a human decision) `big_move/big_move_ls.yaml`.
- **Runs (4 `wf run`s, one at a time)**: each at 1x and 2x costs (`_2x`: `costs.multiplier: 2.0`; 8 and 16 bps
  a round trip, conservative for these ETFs, so the gross edge is reported too). `start: 2016-05-02`,
  `end: 2026-06-18` (pinned, inside the research cutoff), `warmup_sessions: 22`, seed 7, walk-forward 24 / 6
  months without a sweep: out of sample 2018-05-02..2026-06-18.

**Metrics** (`docs/research_journal/scripts/2026-12-21-big-move-close.py runs <ids>`, the statistics of the
earlier study's script): trades, net and gross bps a trade, hit rate, Sharpe, CAGR, max drawdown, SPY's Sharpe on
the same sessions, the runner's random-entry check, the paired test vs SPY (daily `r - k r_SPY`,
`k = sd(r) / sd(r_SPY)`, naive t, 10-day block bootstrap).

**Signal check (independent of the engine; not a trial).** `... signal`: recomputed from the cached minute bars with
its own code (not the strategy's functions): the traded return (15:30 open to 15:59 open) on qualifying
days, signed by the move, for the long side, the short side and both; its mean in bps, naive t, and a t
clustered by session (SPY and QQQ on the same day are nearly one observation); the same on the days inside one
sigma; the correlation of `move / sigma` with the traded return.

**Falsification (each variant separately).** Falsified if **any** of:
1. walk-forward Sharpe at 1x not above SPY's on the same sessions, or the paired t < 2;
2. walk-forward Sharpe at 2x costs not positive;
3. the runner's `random_entry` check fails at 1x;
4. (the roadmap's signal rule) the out-of-sample mean signed gross return on the variant's qualifying days has a
   session-clustered t < 2.
A pass is a forward-shadow candidate, not a promotion.

**Hypothesis.** After a day's move larger than one sigma, the last half hour continues in the same direction by
more than 8 bps on average. Obstacles, stated now: 8 bps is a third of the last half hour's standard deviation,
the flow is public and front-run, and a strategy in the market for 29 minutes on perhaps a quarter of the days
has little room to beat SPY's Sharpe on the paired test even with a real edge.

## Results (4 walk-forward runs, all in the registry)

Out of sample 2018-05-02..2026-06-18, 2,044 sessions, 17 test windows. SPY on the same sessions: Sharpe 0.86 (0.85 at
2x). Deflated Sharpe 0.00 for every run. Paired: vol-matched daily difference to SPY.

| variant | costs | run id | trades | net bps / trade | gross bps / trade | hit rate | Sharpe | CAGR | max DD | paired vs SPY bps/day (t) | random entry: P&L vs p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| long only | 1x | 20261222-012102-1364af2d | 722 | -7.7 | +0.35 | 29.1% | -1.49 | -3.4% | -26.9% | -2.1 (t -4.9) | -$24.2k vs -$20.0k: FAIL |
| long only | 2x | 20261222-012323-48000ad5 | 722 | -15.7 | +0.35 | 16.5% | -2.89 | -6.7% | -43.2% | -3.6 (t -7.5) | -$43.2k vs -$39.9k: FAIL |
| long/short | 1x | 20261222-012542-ce61e718 | 1,292 | -8.2 | -0.19 | 33.2% | -1.85 | -6.4% | -41.3% | -3.8 (t -5.5) | -$41.3k vs -$34.5k: FAIL |
| long/short | 2x | 20261222-012807-ecb8493e | 1,292 | -16.2 | -0.19 | 22.1% | -3.54 | -12.1% | -64.9% | -6.3 (t -9.0) | -$64.9k vs -$60.4k: FAIL |

Net bps by symbol and side at 1x: SPY long -9.0 (364 trades), QQQ long -6.3 (358), SPY short -8.6 (280), QQQ
short -9.1 (290).

**Signal check** (`... signal`, independent of the strategy's code; signed return from the 15:30 open to the 15:59
open, SPY and QQQ pooled, t clustered by session):

| days | 2016-02..2026-06: n, bps (t) | out of sample: n, bps (t) | out-of-sample sign right |
|---|---|---|---|
| up more than 1 sigma (long) | 910, +0.40 (0.28) | 722, **+0.35 (0.20)** | 46.3% |
| down more than 1 sigma (short side) | 678, +0.55 (0.23) | 570, -0.87 (-0.33) | 49.3% |
| both | 1,588, +0.46 (0.36) | 1,292, **-0.19 (-0.12)** | 47.6% |
| inside 1 sigma (not traded) | 3,630, +0.66 (1.17) | 2,796, +1.14 (1.61) | 53.4% |

The correlation of `move / sigma` with the traded return is 0.00 (SPY) and 0.02 (QQQ) out of sample.

**Checks that this is not a bug.** The script finds the same 722 long and 570 short trades as the engine and the same
gross edge (+0.35 and -0.19 bps). Every trade is 15:30 to 15:59 (12:30 to 12:59 on half-days), none is held
overnight, and sampled trades have the right side, size and cost. The signal has hand-computed and truncation
(lookahead) tests.

## Verdict

**Both variants falsified by all four rules.** Long only: Sharpe -1.49 vs 0.86 (paired t -4.9), -2.89 at 2x, random
entry not beaten, signal t 0.20. Long/short: -1.85 / -3.54, paired t -5.5, random entry not beaten, signal t -0.12.
Costs make the Sharpe very negative, but they are not why it fails: there is no gross edge to pay them with.
Large moves show no more continuation than small ones; if anything the untraded small-move days did
better, though not significantly. Whatever leveraged-ETF rebalancing adds to the close, in SPY and QQQ since 2016 it
is not left on the table from 15:30 to 15:59.

**Caveats.**
- The power is limited: with a clustered standard error of about 1.8 bps (long side), an edge of 1-3 bps a trade
  can't be excluded. An edge of 8 bps, what the rule needs, can.
- One threshold (1 sigma) and one window (15:30 to 15:59) were tested, as pre-registered. The closing auction, where
  part of the flow trades, is not modelled.
- The registry's `git_commit` for these runs is the main checkout's HEAD; the code ran from the uncommitted worktree.

## Decisions

- No candidate, no shadow. `big_move_momentum` stays (small, tested). No threshold sweep: with the correlation at
  zero there is nothing to tune, and picking a threshold now would be fitting.
- Together with the intraday-momentum study, direction rules on the last half hour of SPY and QQQ are done.
