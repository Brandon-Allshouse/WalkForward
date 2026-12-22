# 2026-12-22: aggressive intraday experiment, earnings-morning gap-ups on $1,000

Written 2026-12-22 00:43 ET, before any run. **Run 2026-12-22: falsified** (results at the end). A labelled experiment: it is meant to show whether this can be done at all and what it
costs, and it is known to be very risky.

## Is there a candidate?

Gross edges already in the journals against the new costs (75th percentile, large caps):

| Tried | Gross bps a trade | Measured round trip | Clearly above it? |
|---|---|---|---|
| Gap-and-go, raw | 17.7 | about 8-10 (in at 09:45-10:30, out before the close) | On average yes, but a trade's spread of about 300 bps makes the t about 1.7, and random entries on the same days did as well |
| Gap-and-go, market-relative | 24.5 | same | same, t about 2.1; the best of five tries |
| Gap reversal | -13.4 | same | no, it loses before costs |
| Opening range, VWAP reversion (ETFs) | about 0 | 1-2 | no |
| First half hour, big-move close (SPY, QQQ) | -0.6 to +0.35 | 1-2 | no |

So lower costs rescue none of them. They turned the gap trades' problem from cost into luck: nothing showed the entries were better than chance.

**Chosen: stocks in play.** Published work (Zarattini, Barbon and Aziz 2024, on opening-range breakouts; from memory, to verify) finds the breakout pays only in
stocks with unusual opening volume and news, over thousands of stocks. The gap study named "gaps with a known cause" as its next
step and it was never tested. An earnings filing accepted before the open is a cause we can date.
The alternative, study 1's signal in two 50% positions, is less informative: the same trades with more noise.

**Against it.** Our stocks are only the top 100, the least likely place for this effect. Buying the day *after* a good earnings reaction
was no better than random (journal 2026-12-21-earnings-drift). This is a sixth look at gap-ups in the same years.

**Data.** IEX minute bars, 354 stocks from 2020-07-27. Earnings: `data/earnings`, 8-K acceptance times. Member mornings with an earnings filing since the evening before:
1,938. With a gap of 3% and twice the usual opening volume: 510 on 340 days, 447 of them out of sample, 48-106 a full year. The breakout filter leaves fewer. The news store
starts in 2026-04, too short to use.

## Pre-registration

**Strategy.** `earnings_gap_go` (`opening_gap` with `events.earnings_config`), all parameters its existing defaults, none chosen here and no sweep:
- the first session after the quarter's first 8-K (Item 2.02); filings accepted during a session are left out;
- at 09:45 the stock is up 3% or more on the previous close with at least twice its usual opening volume;
- buy the next bar after the first close above the 15-minute range; stop at the range's low; flat 10 minutes before the close;
- **two positions of 48%**, fractional shares, $1,000 to start. Both together stay under the session's starting cash, so every buy uses settled cash: one round trip of
  the account a day. No margin, options or shorts.

**Costs.** `configs/costs/us_stocks_intraday.yaml` at 1x (primary) and 2x. The table is measured on random days. Spreads on an earnings morning are surely wider, so 2x is the
more honest number until the denser sample's earnings windows are read. Sale fees (0.2 bp of $480) are not charged.

**Period.** From 2020-08-24, walk-forward 12 / 3 months, out of sample 2021-08-24 to 2026-06-18.

**Pass only if all hold:**
1. expected growth (mean daily log return) positive at 1x and at 2x;
2. `random_entry` passes at 1x: trade P&L above the 95th percentile of 500 random entries in the same stocks on the same event days;
3. at least 100 trades;
4. chance of being down to half the $1,000 at some point in a year under 10% (10,000 years of 10-session blocks).

Reported whatever happens: max drawdown, worst trade, day and month, chance of a losing year, 5th percentile year, deflated Sharpe, and SPY for comparison. A deep drawdown is not a failure by
itself. The resampled years can't contain a crash the sample doesn't.

**Amended 2026-12-22 00:48, before any run:** `data/earnings` still holds the filings of 12 wrongly mapped tickers until the next fetch
(journal 2026-12-21-earnings-drift). The runs read the corrected copy instead (`data/earnings_fixed/`, configs identical but for that path),
so the event counts above can change slightly.

**Expected outcome: falsified**, most likely on rule 2, with a small positive or negative growth that can't be told from zero. At 300 bps a trade and some 250-350 trades,
only an average edge above roughly 35 bps would be visible. Raw gap-and-go at 50% x 2 had a -41% drawdown and a -6.1% worst day.

## What a paper sleeve would teach, even while losing

Described only; nothing is built or enabled. On its own $1,000 paper account it would record, for each order: the decision time and price, the quote (bid, ask, sizes) at the decision, at
submission and at the fill, the fill price and delay, whether the stop filled at its price or through it, and partial or rejected
fractional orders. About one or two trades a week, mostly in earnings seasons.

What we would learn: the real spread in stocks in play between 09:45 and 10:30, which no sample covers; how far stops slip on such days; how much IEX prices differ from the fills;
and whether the settled-cash rule works in practice. At that rate 100 fills take about a year, and paper fills are simulated: they show spreads and delays, not whether our
order would have been filled at that size. Quotes answer the first question sooner (the denser sample).

## Commands

From the main checkout, after the merge and after the table is final (journal 2026-12-22-intraday-costs):

```
wf run -c configs/strategies/intraday_costs/earnings_gap_go.yaml
wf run -c configs/strategies/intraday_costs/earnings_gap_go_2x.yaml
python docs/research_journal/scripts/2026-12-22-intraday-aggressive.py <1x run id> <2x run id>
```

## Results (2026-12-22)

**Falsified:** rule 2 fails, and rule 1 at 2x. Rules 3 and 4 hold.

| | Growth a year | Total return | Max drawdown | Sharpe | Trades | Gross / cost / net, bps a trade |
|---|---|---|---|---|---|---|
| 1x (primary) | +0.5% | +2.6% | -21.3% | 0.10 | 246 on 201 days | 14.3 / 10.0 / 4.3 |
| 2x | -1.9% | -8.8% | -23.7% | -0.13 | 246 | 14.3 / 19.9 / -5.6 |
| SPY | +12.7% | +77.8% | -24.4% | 0.78 | | |

- **Rule 2:** $26 of trade profit on $1,000 in nearly five years; random entries in the same stocks on the same mornings reach $766 at the 95th percentile.
- **The average can't be told from zero:** a trade's result varies by 301 bps, so 4.3 bps net has a t of 0.23. 51% of the trades won. Net by year, bps a trade: 24 / -38 / 47 / 40 / -81 / 63 (2021 to 2026).
- **Risk** at 1x (2x): worst trade -8.4% (-8.4%), worst day -5.6% (-5.7%), worst month -6.2% (-6.5%). In 10,000 resampled years: 47% (58%) lose money, the 5th percentile
  year is -13.9% (-16.1%), none was down to half. A crash the sample doesn't contain would not show here.
- Deflated Sharpe 0. The measured earnings-morning spreads (journal 2026-12-22-intraday-costs) are about a fifth above random mornings until 10:31 (median), so the honest cost is nearer to 1x than to 2x.
- The drawdown in the table is marked at every bar; on daily closes it is -17.9% (-20.2% at 2x).
- **Reading.** It can be done mechanically and it isn't ruinous in this sample, but the entries add nothing. As a paper sleeve it would only be a measuring instrument for fills and slippage, as
  described above, not a strategy expected to earn. Nothing was started.
  Runs: 20261222-075612-e73b85cc, 20261222-075852-6302b786 (2x).
