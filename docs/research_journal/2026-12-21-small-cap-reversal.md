# 2026-12-21: the reversal in mid and small caps

**Question.** The champion buys the 10 worst 3-session performers of the 100 most traded stocks (phase-averaged
walk-forward Sharpe 0.68 at 1x, below SPY). Published short-term reversal is stronger in less liquid stocks. Is there
anything left there after what those stocks really cost to trade?

## Pre-registration (written before any return, signal or backtest was looked at on these stocks)

**Known when this was written:** the champion's and its variants' results in the top 100, and *interim* quote
measurements (23% of the sample). No return statistic of any kind has been computed on `us_broad:mid` or `small`.

**Expected outcome: failure is more likely than not.** A 3-session hold pays a round trip about every 3 sessions. At a
half-spread of about 5 bps (mid) to 9-14 bps (small) that is roughly 10-28 bps a trade at the close, and two to four
times that at the open. Reversal has also weakened since it was published.

**Strategy.** The champion's signal and parameters, untouched, so nothing is tuned for the new stocks: worst
3-session return (adjusted closes), 10 picks a session, raw close >= $10, held 3 sessions, long only, no name with a
corporate action in the last 3 sessions (the champion's rule is 2: see "Amended" below). Staggered: a third of the equity is re-picked each session (up to 30 names),
which removes the rebalance-phase luck found earlier. No sweep.

| Run | Band | Strategy | Fills |
|---|---|---|---|
| **`reversal_mid_close` (primary)** | mid: ranks 101-500 | `xs_reversal_moc` | ordered at the next open, filled at that session's close |
| `reversal_mid_open` | mid | `xs_reversal_staggered` | next opening auction, as the champion |
| `reversal_small_close` | small: ranks 501-1500 | `xs_reversal_moc` | next close |
| `reversal_small_open` | small | `xs_reversal_staggered` | next opening auction |

Why mid at the close is primary: it is the cheapest to trade, and the only one of the four that could plausibly be run
with $1,000. It gives up the first session after the signal, where much of the rebound may be. That is the price of
the cheaper fill, accepted in advance.

**Costs** come from `configs/costs/us_stocks.yaml`, which does not exist yet. The runs wait for the full quote sample. Rules
fixed now: half-spreads by the decision rule in journal 2026-12-21-small-cap-costs (75th percentile of measured
stock-days per cell); the opening multiplier is the median ratio of a stock-day's 09:31 half-spread to its later
windows, over stocks at $10 and up trading $10M a day or more, rounded up to the next 0.5; impact as proposed there,
doubled at the open. The table is not changed after the first run.

**Runs (8 `wf run`s, one at a time):** each at 1x and 2x costs, `configs/strategies/small_cap_reversal/`. 2016-05-02 to
2026-06-18, walk-forward 24 / 6 months: out of sample from 2018-05-02.

**Pass, per run (all required):**
1. walk-forward Sharpe at 1x above SPY's on the same sessions with paired t >= 2 (daily difference, scaled to the
   strategy's volatility). For the three secondary runs t >= 2.5, since four are tried;
2. walk-forward Sharpe at 2x costs positive;
3. the runner's `random_entry` check passes at 1x;
4. the picks' gross return over the same three sessions minus the average eligible name's: Newey-West (5 lags) t >= 2,
   computed by a separate script;
5. **data robustness:** rules 1 and 2 still hold (a) with every trade that touches a split-like unexplained move
   (`jumps.parquet`) removed, and (b) with unexplained endings losing 60% instead of 30%.

A secondary run cannot rescue the primary. A pass is a candidate for forward paper testing, never for real money.

**Reported as information:** beta to SPY, result by year, share of profit from the best 10 trades and from `delisted`
exits, average cost a trade, and the champion's rules in the top 100 under the same cost table.

**Not done:** no other lookbacks, holds, price floors or bands. If this fails, a different version is a new study.

**Also considered and not registered:** overnight persistence in these stocks. It pays a round trip every night,
including one opening auction, and its gross edge in the top 100 was about 10 bps. Post-earnings drift will be
registered once the coverage of the earnings dates for small and delisted companies is known.

**Added 23:30, still before any mid or small number:** the rule 4 script was tried on `us_broad:large` (the top 100,
which the champion already trades). Out of sample the picks beat the average eligible name by 22 bps over three
sessions from the next open (NW t 2.75) and by 21 from the next close (t 2.66), gross; the median session's excess is
4-7 bps. So waiting a day cost little there. The variants, the primary and the rules above were fixed before this.

**Amended 23:40, still before any mid or small number**, after an independent review of the code and data:
- *Exclusion 3 sessions instead of 2.* Spin-offs are not price-adjusted, so on the third session after one the
  3-session return still held the drop and the strategy would have bought it as a loser.
- *Actions corrected* (docs/broad_universe.md): stock dividends had doubled positions, spin-offs filed as reverse splits
  had cut them, and dividends of a company that used the ticker before were paid.
- *Bankruptcy renames* (NKLA to NKLAQ) are now unexplained endings with the 30% loss, not harmless renames.
- *Rule 3's check fixed first:* `random_entry` compared raw prices, so a random hold across a split was wrong either
  way, and random holds never took a dead ticker's loss. It now adjusts for splits and settles dead tickers.
- `wf backtest`'s delay check can't test `xs_reversal_moc` (a one-bar delay still fills at the same close).

**Amended 2026-12-22 00:22, still before any mid or small number**, after a second independent review:
- *Rule 4* is judged on the out-of-sample sessions (from 2018-05-02); the full period is information. Its script used the
  champion's 2-session exclusion instead of 3, and dropped names without a price on the exit day; both fixed.
- *Rule 5b* applies to the life that ended unexplained, not to every ending of that ticker.
- *Endings:* mergers paid in shares worth far less than the last close now carry that loss (Support.com 58%, Redbox 26%), as
  do Luckin Coffee (43%, its reopening price), Longfin (77%) and Ozon (100%).
- *Known impurity of the close runs:* a name picked again and again reaches the engine's 5-session limit and is sold in the
  opening auction, at opening costs. It is charged correctly, but not every fill is at the close.

**Amended 2026-12-22 00:09, still before any mid or small number:** of the 145 members whose end was "unexplained" (30%
loss), 100 were completed deals by the companies' own 8-Ks and now settle at the last close, and Chesapeake and Sequential
Brands were bankruptcies and now lose everything. The rest keep the 30% (60% in rule 5b). Rule and list:
docs/broad_universe.md. The same table serves journal 2026-12-21-small-cap-earnings-drift.

## Results (2026-12-22)

**Falsified in both bands, at the close and at the open.** The primary fails every rule. SPY's Sharpe on the same sessions is 0.85.

| Run | Sharpe 1x / 2x | Total return 1x | Max drawdown 1x | Paired t 1x | `random_entry` | Cost / gross, bps a trade |
|---|---|---|---|---|---|---|
| **mid, close (primary)** | -0.00 / -0.36 | -49.5% | -82.6% | -3.11 | FAIL | 17.6 / 6.7 |
| small, close | -0.11 / -0.70 | -66.6% | -77.2% | -3.34 | FAIL | 30.3 / 14.5 |
| mid, open | -0.74 / -1.81 | -96.1% | -96.7% | -5.66 | FAIL | 56.6 / 10.5 |
| small, open | -1.47 / -3.27 | -99.8% | -99.8% | -7.96 | FAIL | 105.6 / 15.2 |

- **Rule 4, the signal without costs:** out of sample the picks beat the average eligible name by 3.0 bps over three sessions
  in mid caps (close to close, t 0.25; open 1.4, t 0.12) and 7.7 in small caps (t 0.68; open 7.4, t 0.66). The median session's excess
  is negative in both. In the top 100 it was 21-22 bps (t 2.7). So costs are not the main problem: the reversal isn't there.
- **Rule 5** changes nothing (primary Sharpe 0.07 without split-like moves, -0.01 with the harsher endings).
- **By year,** primary: -12, +4, +55, -50, -32, -6, -21, +10, +29% (2018 to 2026). Beta 1.50. 2020 is the only big year;
  in 2021 the picks lost 83 bps a trade against the average name.
- Dead tickers cost 5,552 of the 51,846 lost, in 10 trades. 19% of the exits were forced by the 5-session limit at the opening
  auction and carry the losses: they are the names that kept falling and were picked again.
- **Reading.** A larger reversal in smaller stocks was the reason for this study. After dead tickers are counted, there is
  no sign of one in 2018-2026 for stocks at $10 and up. Runs: 20261222-054116-d4a471cf, -054422-f94374c6 (2x), -055444-a906544d,
  -060032-dee17777, -062137-fa0eefd7, -062339-c205e867, -062612-0faf7b80, -063042-e1f6894c.
- *Added 2026-12-24:* a known engine error touches the four mid-cap runs (close and open, 1x and 2x): after a split a fraction of a share was never sold, so one stock couldn't be bought again for the last 105 sessions of a test window; at the open also a second one, for 102 sessions of another window. The effect on returns was not measured. The verdict stays, as far as can be judged; the runs aren't repeated, because that would add trials for a failed idea.
