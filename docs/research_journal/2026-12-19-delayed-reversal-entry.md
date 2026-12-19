# 2026-12-19: delaying the reversal's entry to 09:45 (and the 15/30-minute model as a skip filter)

**Starting point.** The champion `xs_reversal_long` decides on the daily close and buys its 10 picks at the
next day's opening auction (SIP daily open), holding 3 sessions (walk-forward Sharpe 0.67 at 1x, 0.71 at 2x,
run 20261218-180105-1c070dc6). The 15-minute ridge model (ridge_15m_lean, IC +0.019) makes its first
decision at 09:45, so it could not filter the reversal as built (journal 2026-12-17-cost-edge). Open
questions: does entering at 09:45 instead of the open help after costs, does skipping the picks the model
ranks bottom-tercile at 09:45 help, and how much of the reversal's edge sits in the first 15 minutes?

## Pre-registration (written before any variant run)

**Harness (new code).** A run config block `intraday_entry:` keeps the reversal's daily signal but adds
minute bars where entries happen. The runner loads the daily SIP bars as usual and turns each daily bar into
two points: an *auction* bar at the session's open (all prices = the official open, volume = the day's,
as the daily engine fills at the open) and a *close* bar at the session's close (prices = the close). It
then asks the strategy which names it could pick at each close (every swept parameter set; bottom
`n_long` by the same ranking), and loads IEX minute bars from open + 1 minute to open + `minutes` for
those names on the next session only (sparse, one symbol at a time, like the event track), plus SPY as a
clock every session. IEX minute volume is scaled to the whole market's with the event track's
`market_scale` (SIP over IEX daily volume, previous 20 sessions), so fills and participation costs use
`Bar.liquidity`. No engine change.

**Strategy.** `xs_reversal_entry` = the champion's rules (same ranking, members, `min_price`, rebalance
every `hold_sessions`, equal weight `gross / len(picks)`), acting only on close bars, plus:
- `entry_minutes: 0` enters at the auction exactly like the champion (targets at the close, fills at the
  open, exits and entries together).
- `entry_minutes: k > 0`: at the decision close, held names that are not picks get sell orders (they fill
  at the next open, as the champion's exits); the picks are entered on the bar that closes at open + k
  minutes (decision on the 09:44 bar for k = 15, fill at the 09:45 bar's open or later; partial fills
  continue on later minutes, and an order with no minute bar left fills on the close bar at the close).
  Continuing picks are resized then, not at the open. If the entry bar never comes, the entry is dropped.
- `skip_predictions:` a model version's stitched out-of-sample predictions. At the entry bar, a pick that
  the model ranks in the bottom third (`skip_fraction: 1/3`, fixed) of everything it scores at that
  timestamp is not bought (its weight stays in cash; a continuing pick that is skipped is sold then).
  A pick with no prediction at that bar (not scored, or no IEX bar in that minute) is kept.

**Point-in-time models.** Saved `model.pkl` files are only each version's final window, and `latest:`
resolves to the newest version (trained up to the research cutoff): neither is point in time for earlier
dates, so neither is used. The filter reads `predictions.parquet`, stitched from 20 walk-forward windows
(12 months train / 3 months test; `summary.json` records each window's train and test dates), so a
prediction at time t comes from a model trained only on data before t's test window. Versions:
ridge_15m_lean-20261216-110235-2b980b63 and ridge_30m_lean-20261218-023009-fd0478b1, both covering
2021-07-27..2026-06-16. Caveat: the lean family selection (A, H, I) came from an ablation over that whole
out-of-sample period, a mild selection bias in the filter's favour.

**Windows.** IEX minute history starts 2020-07-27, so every variant runs `start: 2020-07-27` with the
champion's walk-forward (24 months train / 6 months test, select by Sharpe) and sweep (lookback 1/3/5 x
hold 1/3/5): tests 2022-07-27..2026-06-18. Training windows before 2021-07-27 have no predictions, so the
filter is a no-op there (it only affects parameter choice in the first windows; every test window has
predictions).

**Variants (fixed, no tuning).**
1. `entry_minutes: 0` (baseline, open entry) in the harness. Must reproduce a daily-bar champion run over
   the same windows (`xs_reversal_long` with `start: 2020-07-27`, also run); any gap is explained before
   going further.
2. `entry_minutes: 15`, no filter.
3. `entry_minutes: 15`, skip the 15-minute model's bottom tercile.
4. `entry_minutes: 15`, skip the 30-minute model's bottom tercile.

Each at 1x and 2x costs (`costs.multiplier: 2.0`): 8 harness walk-forward runs plus the daily reproduction
(1x), all in the registry.

**Reported.** Net bps per trade, Sharpe, total return, max drawdown, trades, deflated Sharpe, per-year
returns, and paired daily differences vs variant 1 (mean, t, block bootstrap). Diagnostics (no trials):
the picks' return from the auction to each minute of the first hour (how much of the edge is in the
first 15 minutes), a random-entry-minute control, and how often the filter applied.

**Falsification.** A variant "helps" only if its stitched walk-forward Sharpe beats variant 1 at both 1x and
2x costs *and* the paired daily difference is positive with t >= 2. Otherwise it is falsified. The delay
alone (2) is falsified if 2 <= 1 at either cost level; the filters (3, 4) also need to beat variant 2
(the filter's own effect). Nothing here can become a champion directly: deflated Sharpe and SPY rules apply
as always, and a pass would mean a forward shadow first.

## What happened (after the pre-registration)

**A harness bug, found and fixed before any result was used.** The first two harness runs
(20261218-231209-a4aef4bc open, 20261218-232047-20a709d8 09:45; and 63 trials of a killed 09:45 + 15m-skip
run) loaded each symbol's minute bars over one span from its first to its last candidate session; a symbol
with any uncached month in that span got no minute bars at all, so 25% of the 09:45 entries fell through
to the close bar (bought at the day's close). Minute bars are now loaded a month at a time (a missing month
loses only that month: 279 of 28,731 candidate pairs, 1.0%, have no minute bars). Those runs stay in the
registry (their trials count) but are not reported. Every run below is after the fix.

**Post-hoc check (added after seeing the results, flagged as such).** The 09:45 runs' gain sat largely in
windows that chose `hold_sessions: 5`. Two engine behaviours treat the open entry worse there, neither
about entry prices: (1) at a rebalance the engine checks each new buy against the gross exposure *before*
that rebalance's sells fill (`order reduced to fit limits`), so the open-entry reversal buys less than its
targets; the 09:45 entry decides after the open's sells have filled; (2) with hold 5 the 5-session holding
limit force-sells every position at the rebalance's open and refuses to re-buy re-picked names, while the
09:45 entry buys them back. Measured average invested fraction at the close: open 0.70, 09:45 0.93. So I
added the same pair with the sweep restricted to hold 1 / 3 (4 more runs, `*_h13*.yaml`).

## Results

Walk-forward 24 / 6 months, tests 2022-07-27..2026-06-18 (977 sessions), SPY Sharpe 1.14 (+95.5%) over the
same sessions. Net bps a trade = mean trade P&L (after costs) over its entry notional. Invested = mean
fraction of equity in open positions at the close.

| variant | cost | run | Sharpe | return | max DD | trades | bps/trade | invested | deflated |
|---|---|---|---|---|---|---|---|---|---|
| daily champion (reference) | 1x | 20261218-230209-76d8166a | 0.54 | +57.4% | -37.5% | 1,848 | +41.0 | 0.70 | 0.00 |
| 1 open (harness) | 1x | 20261218-235440-3a5150dd | 0.54 | +57.4% | -37.6% | 1,848 | +41.0 | 0.70 | 0.00 |
| 2 09:45 | 1x | 20261219-000555-1d946dfc | 0.99 | +196.3% | -30.8% | 2,087 | +62.9 | 0.93 | 0.00 |
| 3 09:45, skip 15m bottom | 1x | 20261219-001710-8730f5d5 | 0.91 | +132.9% | -30.7% | 1,577 | +70.2 | 0.66 | 0.00 |
| 4 09:45, skip 30m bottom | 1x | 20261219-002852-d23a4cb5 | 0.96 | +148.0% | -28.6% | 1,637 | +68.3 | 0.68 | 0.00 |
| 1 open | 2x | 20261219-004005-1cddd3f5 | 0.46 | +43.3% | -39.3% | 1,855 | +33.6 | 0.70 | 0.00 |
| 2 09:45 | 2x | 20261219-005132-0292fbdf | 0.86 | +149.9% | -31.4% | 2,089 | +54.5 | 0.93 | 0.00 |
| 3 skip 15m | 2x | 20261219-010250-b6b8fbbb | 0.70 | +85.9% | -31.1% | 1,514 | +56.4 | 0.67 | 0.00 |
| 4 skip 30m | 2x | 20261219-011409-074435de | 0.85 | +119.0% | -29.1% | 1,543 | +66.6 | 0.68 | 0.00 |
| open, hold 1/3 (post hoc) | 1x | 20261219-012559-56a2655e | 0.75 | +109.1% | -37.3% | 3,183 | +34.4 | 0.78 | 0.00 |
| 09:45, hold 1/3 (post hoc) | 1x | 20261219-013603-94566cab | 0.89 | +160.5% | -30.8% | 2,840 | +47.1 | 0.91 | 0.00 |
| open, hold 1/3 (post hoc) | 2x | 20261219-014604-8ff01cbd | 0.66 | +88.6% | -37.7% | 3,168 | +27.4 | 0.80 | 0.00 |
| 09:45, hold 1/3 (post hoc) | 2x | 20261219-015559-d7d27375 | 0.73 | +109.2% | -32.3% | 2,796 | +39.4 | 0.90 | 0.00 |

Per year (1x, calendar; 2022 and 2026 partial):

| variant | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| open | -8.3% | +19.3% | -16.4% | +47.5% | +16.7% |
| 09:45 | -4.0% | +23.0% | +15.2% | +60.0% | +36.1% |
| skip 15m | -1.1% | +20.5% | +21.0% | +30.9% | +23.3% |
| skip 30m | -2.4% | +13.2% | +21.1% | +40.9% | +31.6% |
| open, hold 1/3 | +0.5% | +36.0% | +13.4% | -3.6% | +40.1% |
| 09:45, hold 1/3 | -4.0% | +47.0% | +11.8% | +10.1% | +50.0% |

Paired daily return differences (same sessions; t naive; P from a 10-day block bootstrap, 4,000 samples):

| comparison | 1x: mean bps/day (t, P <= 0) | 2x |
|---|---|---|
| 09:45 - open | +7.1 (t 1.70, P 0.04) | +6.3 (t 1.50, P 0.06) |
| skip 15m - open | +3.8 (t 0.82) | +2.5 (t 0.53) |
| skip 30m - open | +4.5 (t 0.95) | +4.2 (t 0.89) |
| skip 15m - 09:45 | -3.2 (t -0.83) | -3.8 (t -0.99) |
| skip 30m - 09:45 | -2.6 (t -0.62) | -2.1 (t -0.53) |
| 09:45 - open, hold 1/3 (post hoc) | +2.4 (t 0.63, P 0.25) | +1.3 (t 0.35, P 0.36) |

**Reproduction.** Variant 1 matches the daily champion run exactly: same 1,848 trades, same final equity
(157,364.49), zero difference in daily equity (max DD differs in the third digit: intraday marks).

**Diagnostics (no trials).** *Entry-minute curve*: for the open variant's 1,844 test entries, the IEX price
at minute k vs the auction price, averaged per entry session (214 sessions): 09:31 -4.1 bps (t -1.9),
09:35 -2.7, 09:45 -8.3 (t -1.4), 10:00 -7.6, 10:30 -3.2; net of SPY's move over the same minutes about the
same. So the picks keep falling a little after the open and buying at 09:45 is ~8 bps cheaper, not
significantly. *Random entry minute* (each pick at a uniform minute 09:32-10:29): mean -4.2 bps (5-95%:
-7.1..-1.1); 09:45's -8.2 is at the lucky end of that range. *Filter*: on the 09:45 variant's 2,087 test
trades, 88.6% had a prediction at the entry bar; the 15-minute model put 29% in its bottom tercile and those
trades did *better* (+69.9 bps net vs +59.9 for the rest; terciles +69.9 / +61.5 / +77.2); the 30-minute
model's bottom tercile did worse (+50.1 vs +67.6) but the middle tercile was the best (+116), and skipping
leaves the weight in cash (invested 0.68), which costs more than the filter saves.

## Verdicts

1. *Open entry in the harness:* **reproduces the daily champion exactly.**
2. *09:45 entry, no filter:* **falsified** by the pre-registered rule: Sharpe is higher at both cost levels
   (0.99 / 0.86 vs 0.54 / 0.46), but the paired daily difference is t 1.70 / 1.50, below 2. And the gain is
   mostly not about the entry price: the open-entry reversal is under-invested (0.70 vs 0.93) because of how
   the engine sizes a rebalance's buys, worst with hold 5. Without hold 5 (post hoc) the gain shrinks to
   +2.4 / +1.3 bps a day (t 0.63 / 0.35). The price effect alone is ~8 bps an entry (t -1.4).
3. *09:45 + 15-minute model skip:* **falsified**: below variant 2 at both costs; the bottom tercile's trades
   were the better ones.
4. *09:45 + 30-minute model skip:* **falsified**: below variant 2 at both costs (the filter points the right
   way on trade P&L but the idle cash costs more).

Nothing beats SPY over these sessions (1.14), and deflated Sharpe is 0 everywhere (registry trial count
12,571, shared with a parallel study).

## Decisions

- No challenger, no forward shadow: no variant passes its pre-registered test, and the one that looks good
  owes most of its gain to exposure, not timing.
- **For a human (engine is protected):** the champion's rebalance buys are checked against the gross
  exposure before that rebalance's sells fill, so it runs ~70% invested instead of ~100% in research;
  with hold 5 the holding limit also drops re-picked names for a whole cycle. Whether paper/live (the OMS)
  behaves the same, and whether the engine should net a rebalance's sells before checking gross, is worth a
  look: it changes the champion's measured Sharpe in this period by more than any filter tested here.
- Keep the `intraday_entry` harness and `xs_reversal_entry` (tested; the auction mode is an exact
  reproduction), useful for any daily signal that needs intraday fills.
