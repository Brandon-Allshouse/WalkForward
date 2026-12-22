# 2026-12-22: the lean intraday model at measured costs, by stock and time of day

Written 2026-12-22 00:43 ET, before any return at the new costs was computed. **Run 2026-12-22: falsified** (results at the end).

**Question.** The 30-minute ranking model has a real signal (IC +0.012, t 7.6; the 15-minute one +0.019, t 15.5) that an
assumed flat 8 bps round trip eats. Costs have now been measured from historical quotes. Is there a strategy once each
trade pays what its stock costs at that time of day, on a $1,000 cash account?

**Short answer before the run.** Probably not. At the cautious 75th percentile a large-cap round trip is 22.9 bps at 09:31, 9.4
at 09:50, 6.3 at 12:30, 4.5 at 15:30 and 2.9 at 15:57. The model's edge survived only at about 3-4 bps, so under
that rule only the last minutes of the day are clearly cheap enough, and a 30-minute trade can't live there.

## What the earlier studies assumed

| Study | Universe, period | Signal and hold | Cost, round trip | Gross bps a trade | Where it made money |
|---|---|---|---|---|---|
| 12-17 cost edge | top 100 point-in-time + ETFs, 2021-07 to 2026-06 out of sample | ridge, 15 min | 8 flat | 2-7 where trades are many | Sharpe 0.72 / 0.27 / 0.57 at 2 / 3 / 4 bps; -0.43 at 6 |
| same | same | ridge, 30 min | 8 flat | 2.4 at a 4 bps bar, 34 at a 16 bps bar | 0.15 / 0.23 / 0.41 / 0.34 at 2 / 4 / 6 / 8 bps |
| same | same | ridge, 60 min | 8 flat | about 3 | nowhere (-0.25 at 8) |
| 12-20 close horizon | same | to the close | 8 flat | about 2 | nowhere (IC 0) |
| 12-20 scaled exit, sector-relative | same | 15/30 min variants | 8 flat | | below the 30-minute model |
| 12-21 ETFs | 15 ETFs | ridge, 15 / 30 min | 4 flat | under 1 in the best decile | only at 2 bps or less, Sharpe at most 0.4 |
| 12-21 intraday momentum, big-move close | SPY, QQQ, 2018-05 to 2026-06 | last half hour | 8 flat | -0.6 to +0.35 | nowhere |
| 12-18 opening gaps | top 100, 2021-08 to 2026-06 | gap-up, held to the close | 8 flat | 17.7 raw, 18.3-24.5 relative | positive, but no better than random entries |
| baselines (progress.md) | 15 ETFs | opening range, VWAP reversion | 8 flat | about 0 | nowhere |

None beat SPY (0.78-0.86). SPY's Sharpe in the models' period was 0.80.

- **Selection.** Models: predicted gross above 2x cost, largest first, at most 10 positions of 10%, any number a day. A cash
  account can't do that: a sale's proceeds settle the next day, so ten 10% buys are a whole day's trading.
- **Fills.** Bought at the next minute bar's open, sold at the close of the bar 30 minutes later, both plus a flat cost.
- **Feed.** Stock minute bars are **IEX only**: 369 symbols (354 stocks), from 2020-07-27. SIP minute bars exist only for the 15
  ETFs. IEX carries a few percent of the volume. So a "fill" is the last IEX trade, not the market's quote. If IEX had
  no trade in the minute, the price is carried forward from an earlier one: in a check of 30 random members in three
  months, 23-50% of the 10:30-15:15 entry minutes had none. A ranker that buys what just fell can earn a stale price's
  correction on paper and never in an account. Part of the IC may be this. The stocks the model picks trade more: IEX had
  a trade in 94% of the entry minutes counted below. That lessens the problem, and stage B below tests it.

## What the quote sample supports

First sample (journal 2026-12-21-small-cap-costs, final: 6,795 windows). Half-spread per side in bps, regular days, stocks
of $100M or more a day at $10 and up. Intervals resample whole days.

| Window | Windows | Stocks | Days | Median | 75th pct [95%] | 90th | Effective median / 75th |
|---|---|---|---|---|---|---|---|
| 09:31 | 219 | 140 | 67 | 6.2 | 13.2 [10.7, 17.7] | 22.0 | 3.2 / 5.4 |
| 09:50 | 224 | 145 | 71 | 2.8 | 6.0 [4.4, 8.1] | 13.0 | 1.4 / 2.6 |
| 12:30 | 223 | 144 | 70 | 1.5 | 3.3 [2.6, 4.0] | 6.8 | 0.9 / 1.5 |
| 15:30 | 224 | 145 | 71 | 1.3 | 2.3 [1.9, 2.8] | 4.2 | 0.8 / 1.3 |
| 15:57 | 224 | 145 | 71 | 1.0 | 1.7 [1.4, 1.9] | 2.9 | 0.6 / 1.0 |

- **Price matters as much as time.** At 12:30 the 75th percentile is 2.1 for $10-50, 2.3 for $50-200, 4.0 for $200-400 and 7.9
  for $400 and up (28 windows, 15 days, 6.1-11.7): quotes are in round lots, which are large sums in dear stocks.
- **It is thin.** 175 windows a time come from the top 100: 8 stocks on 22 days in ten years, about two days a year. The rest are
  one-stock days from the $100M cells. A year's level can't be read from it. Since 2021-07, the models' period, the
  75th percentiles are higher (14.8 / 8.2 / 4.2 / 2.8 / 2.2; 34-37 days), so the pooled table may be about 1 bp a side too low at
  midday.
- **10:30 was not sampled.** The table prices 10:30-15:30 by the 12:30 window; spreads are still falling at 10:30, and a
  quarter of the trades below enter then.
- **SIP effective spreads** are about half the quoted ones, but include midpoint and retail trades our orders may not match.
  Information only.

### The table

`configs/costs/us_stocks_intraday.yaml`, by `scripts/2026-12-22-intraday-cost-table.py`. A cell is the 75th percentile of
its windows, rounded up to a whole bp, the daily table's rule. Under 20 windows it takes the dearer of the tier's pooled $10-and-up value and the
next more liquid tier's; then less volume is never cheaper. First version (first sample; the final one is under Results), for $100M and up, bps a side:

| | $400+ | $200-400 | $50-200 | $10-50 |
|---|---|---|---|---|
| 09:30-09:45 | 22 | 14 | 13 | 6 |
| 09:45-10:30 | 14 | 8 | 5 | 3 |
| 10:30-15:30 | 8 | 5 | 3 | 3 |
| 15:30-15:55 | 6 | 3 | 2 | 3 |
| 15:55-16:00 | 3 | 2 | 1-2 | 2 |

The engine charges it when a run names the table (SPEC §3.3), and the research simulation charges each row the entry's cost
plus the exit's through the same code. The price columns and the clock boundaries were chosen after seeing quotes, not returns.

### A denser sample, to collect first

`scripts/2026-12-22-intraday-quote-sample.py`, seed 20261222, ready and not run. 7,320 calls, one a window, 73 minutes at 100 a minute:
- *Large caps:* 10 random members of the point-in-time top 100 on one random full session of each month from 2021-07 to
  2026-06 (600 stock-days, 60 days), at 09:35, 09:46, 10:00, 10:31, 11:31, 13:01, 14:31, 15:16, 15:31, 15:46 and 15:57;
- *Earnings mornings:* 120 of the 2026-12-22-intraday-aggressive study's candidate mornings at 09:46, 10:00, 10:31, 13:01, 15:31 and 15:46.
  Reported apart; they don't enter the table.

20 seconds each, same measure. **Rule, fixed now:** its large-cap windows replace the first sample's for $100M and up at $10
and up, and each time bucket is priced at its *start* (09:35, 09:46, 10:31, 15:31, 15:57), where it is dearest. If it is
collected, the table is rebuilt once, before the first run, and both studies use it. After the first run the table is fixed.

## Pre-registration

**Hypothesis.** The stocks the model ranks highest rise by more than their own measured round trip over the next 30 minutes,
often enough to beat SPY on a $1,000 cash account.

**Model.** `ridge_30m_lean-20261218-023009-fd0478b1`, its stored out-of-sample predictions, no retraining. Why 30 minutes and
not 15: at the 75th percentile a midday round trip is 6-7 bps, so only strong predictions qualify, and there the 15-minute
model is known to break (it loses at 6 bps, and realized returns fall for predictions above 12 bps) while the 30-minute one
keeps rising. This choice uses past results and is part of the contamination.

**Rules.**
- Buy when predicted gross return > this stock's round trip now: the table's half-spread at the entry's time plus at the
  exit's, impact, and one cent of fees on the sale (1 bp of $100). Price column from the last official close.
- Market order at the next minute's open. No entry before 10:30, and every exit at least 5 minutes before the close (last
  decision 15:15, half-days follow their own close). Hold 30 minutes. Long only.
- Positions of 10%, at most ten buys a session, the largest edge first, first come first served.
- 1x, and 2x of the cost on the same trades.

**Variants.** *Primary:* the rule above. *Strict (secondary, information only):* predicted return > 2x the round trip, the model's
old rule. The strict one was written first; a count of its trades, without returns, gave 167 on 41 days, under the 200 I
had already set as the minimum, so it can't pass. The primary is the rule as the question was asked.

**Counted beforehand, without returns** (first table): primary 2,922 trades on 532 of 1,228 sessions, 203 stocks, by year from 2021:
232 / 1,152 / 193 / 66 / 897 / 382. Average round trip charged 7.1 bps. The ten-buy limit binds on 189 days. A dearer table lowers these counts.

**Period.** 2021-07-27 to 2026-06-16, the model's 20 walk-forward windows (12 months training, 3 testing). No parameter is chosen here.

**Stage A passes only if all hold:** Sharpe at 1x above SPY's on the same sessions; paired t (daily, SPY scaled to the strategy's volatility)
at least 2.5, higher than usual because these models were studied for a week; Sharpe at 2x positive; at least
200 trades; mean gross return above the 95th percentile of 500 random draws, both for a random stock at the same time and
for the same stock at the same clock time on a random day. Deflated Sharpe is reported.

**Stage B, only after stage A passes:** the same trades at the real SIP quote one second after each entry and exit, bought at the ask and
sold at the bid (two calls a trade). It must meet the same Sharpe, paired and 2x rules. Until then a pass is only a pass on IEX prices.

**Contamination.** Results of these exact predictions at flat costs are known. At a flat 4 bps with the 2x rule, so a similar 8 bps bar, 5,008 trades
earned 6.1 bps gross. The model realized only 30-45% of what it predicted. New here: cost by stock and time, no early entries,
the cash limit, fees.

**Expected outcome: falsified.** From those numbers the primary should earn about 4-7 bps gross against 7 charged: around zero or a small
loss, and far below SPY's Sharpe. Passing would need the midday picks to be much better than the average ones.

## The $1,000 account

- **Cash account, T+1.** Buying with settled cash and selling the same day is allowed; the proceeds can't pay for
  another buy until the next session. Selling something bought with unsettled proceeds before they settle is a good-faith
  violation. The simulation never spends more in a session than it started with, so every buy uses settled cash.
- **Pattern-day-trader rule.** It capped margin accounts under $25,000 at three day trades in five sessions and never applied
  to cash accounts. SPEC §12.5 records that it was replaced from 2026-06-04.
- **To verify with the broker before real money:** the replacement rule and the broker's own policy; that the account is really a
  cash one; its good-faith count and penalty; regulatory fees on small sales and how they round; that fractional
  market orders fill at the quote. A paper account may not enforce settlement, so our own code has to.
- Margin of 2-4x would multiply losses as well as gains, isn't allowed by SPEC and isn't tested.

## Commands

From the main checkout, after the merge, in this order. Only `collect` and `quotes` use the network.

```
S=docs/research_journal/scripts
python $S/2026-12-22-intraday-quote-sample.py plan
python $S/2026-12-22-intraday-quote-sample.py collect
python $S/2026-12-22-intraday-cost-table.py --large data/quote_sample_intraday --write configs/costs/us_stocks_intraday.yaml
python $S/2026-12-22-intraday-study.py count
python $S/2026-12-22-intraday-study.py run
python $S/2026-12-22-intraday-study.py quotes <run id>   # only if stage A passes
python $S/2026-12-22-intraday-study.py fills <run id>
```

## Results (2026-12-22)

### The final cost table

The denser sample was collected (7,320 windows, 27 without a usable quote) and the table rebuilt once from it, before the first run. Half-spread a side in
bps, top 100, 60 days from 2021-07 to 2026-06, about 180 stocks:

| | 09:35 | 09:46 | 10:00 | 10:31 | 11:31 | 13:01 | 14:31 | 15:16 | 15:31 | 15:46 | 15:57 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Median | 4.6 | 3.4 | 3.4 | 2.4 | 2.1 | 2.0 | 1.8 | 1.6 | 1.5 | 1.4 | 1.1 |
| 75th percentile | 8.7 | 6.6 | 6.8 | 5.2 | 4.1 | 3.7 | 3.6 | 3.1 | 3.0 | 2.6 | 2.0 |
| Earnings-morning gap-ups, median | | 4.2 | 4.1 | 2.9 | | 2.0 | | | 1.5 | 1.3 | |
| same, 75th percentile | | 8.0 | 7.4 | 5.1 | | 3.9 | | | 2.9 | 2.9 | |

By the median, earnings mornings cost about a fifth more until 10:31 and the same from 13:01. Charged for $100M a day and up, bps a side:

| | $400+ | $200-400 | $50-200 | $10-50 |
|---|---|---|---|---|
| 09:30-09:45 | 18 | 12 | 7 | 4 |
| 09:45-10:30 | 11 | 8 | 5 | 4 |
| 10:30-15:30 | 9 | 6 | 3 | 4 |
| 15:30-15:55 | 6 | 3 | 2 | 3 |
| 15:55-16:00 | 4 | 2 | 1 | 3 |

Counted again without returns at this table: primary 2,477 trades on 459 of 1,228 sessions, strict 133 on 28.

### Study 1: falsified at stage A

| | Sharpe 1x / 2x | Total return 1x / 2x | Max drawdown 1x | Paired t 1x | Trades | Gross / cost / net 1x, bps a trade |
|---|---|---|---|---|---|---|
| **primary** | 0.08 / -0.60 | +1.4% / -15.3% | -10.6% | -1.20 | 2,477 | 8.1 / 7.3 / 0.9 |
| strict (information) | -0.04 / -0.19 | -0.3% / -1.2% | -3.5% | -1.40 | 133 | 5.0 / 7.0 / -2.0 |
| SPY | 0.80 | | | | | |

- **Fails:** Sharpe above SPY's, paired t, and positive at 2x. **Holds:** enough trades, and both random controls. The primary's 8.1 bps gross beat 97.4% of
  the draws of a random stock at the same time (median 6.1, 95th percentile 7.9) and all 500 of the same stock on a random day (median -0.6,
  95th percentile 2.5).
- So the model does pick something, mostly the *moment*: any member bought at those times would have earned 6.1 bps. The choice of stock adds
  about 2. Together that pays the measured round trip and nothing more.
- Net by year, bps a trade: 5.8 / 2.0 / 17.2 / 9.3 / -12.8 / 14.6 (2021 to 2026). The 719 trades of 2025 lose.
- IEX traded in the entry minute for 92.4% of the trades: 1.0 bps net there, -0.9 in the others, so stale prices do not flatter the result.
- The strict rule did worse than a random stock at the same times (0.8% rank): the model's most extreme predictions are not its best ones.
- **Stage B was not run:** stage A failed.
- **Reading.** The same answer as before with real costs instead of assumed ones: a small, real signal that a market order can't harvest. The table charges the 75th
  percentile of quoted spreads; the median and the effective spreads are lower. Whether orders that wait inside the spread could
  keep part of the 8 bps is a question about fills, which only quotes and our own paper orders can answer, and would be a new study.
  *Later the same day (journal 2026-12-22-passive-orders):* at real quotes these trades cost 9.8 bps, so the net was about -1.7, and waiting orders
  do not help.
  Runs: 20261222-075334-efe487a6, 20261222-075406-6b78c207 (strict).
