# 2026-12-22: the champion's signal in the top 100, traded at the close, with measured costs

**Question.** The champion buys and sells in the opening auction at an assumed 4 bps a side. The quote sample suggests large
caps' spreads just after the open are several times those later in the day. Does it do better filled at the close, once each
fill pays what was measured?

## Pre-registration (written before the cost table existed and before any of these runs)

**This is not clean evidence, and that limits what it can show.** The top 100 has been studied for weeks with this signal, and
two things about this very question are already known: the picks beat the average eligible name by 22 bps over three
sessions from the next open and 21 from the next close, gross (journal 2026-12-21-small-cap-reversal), and spreads are wider
at the open (interim quotes). So the direction is expected. The runs measure the size.

**Strategies.** The champion's signal, fixed at 3-session lookback, 10 picks a session, 3-session hold, raw close >= $10,
staggered in thirds so that no start date matters, on `us_broad:large`. No sweep, no parameter chosen here.
- `reversal_large_open` (`xs_reversal_staggered`): the next opening auction;
- `reversal_large_close` (`xs_reversal_moc`): ordered at the next open, filled at that session's close.

Both at 1x and 2x of `configs/costs/us_stocks.yaml` (built by the rules of journal 2026-12-21-small-cap-reversal). 4 `wf run`s,
`configs/strategies/champion_close/`, 2016-05-02 to 2026-06-18, walk-forward 24 / 6 months.

**Two separate questions, two separate verdicts:**
1. *Is the close the better fill?* Yes if the daily difference close minus open has t >= 2 at 1x and is positive at 2x.
   A yes changes how reversal variants are traded in later studies and is a reason to propose the same for the paper
   champion. It is not a finding that the strategy is good.
2. *Is it a winner?* Only if Sharpe at 1x is above SPY's on the same sessions with paired t >= 2.5, Sharpe at 2x is
   positive and `random_entry` passes. The higher bar is for a signal already tried many times on these stocks.

**Caveat fixed now:** the opening auction has one price, not a quoted spread. The 09:31 spread measures its cost only
roughly, probably too harshly. Question 1 is therefore also reported with the opening multiplier at 1 (same half-spread
all day) as an information-only recalculation from the stored trades.

**Clarified 2026-12-22 00:22, before the runs:** question 1's t is Newey-West (5 lags) on the raw daily difference of the two runs'
returns, out of sample. The exclusion after a corporate action is 3 sessions here, against the champion's 2, because
spin-offs are not price-adjusted and the third session would still show the drop.

## Results (2026-12-22)

| Run | Sharpe 1x / 2x | Total return 1x | Max drawdown 1x | Paired t to SPY 1x / 2x | `random_entry` |
|---|---|---|---|---|---|
| close | 0.48 / 0.05 | +136.6% | -54.3% | -1.50 / -3.19 | FAIL |
| open | -0.30 / -1.49 | -75.0% | -82.8% | -4.39 / -8.90 | FAIL |
| SPY | 0.85 | +220.1% | -33.7% | | |

1. **Is the close the better fill? Yes by the rule, but only because of what the open is charged.** Close minus open is +10.9 bps a day at 1x (t 8.80)
   and +21.8 at 2x. With the opening multiplier at 1 the difference is -0.2 bps a day (t -0.18; Sharpe 0.61 close, 0.62 open). So the signal is worth the
   same at both times, and the verdict stands or falls with the 4.5x multiplier. That was measured on quotes at 09:31, not on auction prices, and is
   probably too harsh for them. Reversal variants are studied at the close from now on, because it is the cost we know better.
   Moving the paper champion needs evidence about its own opening fills first.
2. **Is it a winner? No.** It is below SPY at 1x, does not beat random entries and is near zero at 2x.

- Costs were 18.2 bps a trade against 33.2 gross (1x, close). By year: -13, +15, +62, -13, -30, +19, +22, +34, +22% (2018 to 2026). Beta 1.37.
- **Consequence for the reference:** the champion's 0.43 assumes 4 bps a side in the auction. Under the measured table's opening price the same signal
  loses money, so what the opening auction really costs decides whether the paper champion can work at all.
- The first version of the script divided the stored fills by the chained equity, although each window's fills are sized for a fresh starting cash. It gave
  absurd Sharpes for the multiplier-1 case (12.5) and was corrected; the table's own numbers were not affected.
- Runs: 20261222-061748-3378f404 (close), -061852-965dcfc4 (close 2x), -061947-eebcf655 (open), -062034-d256c674 (open 2x).
