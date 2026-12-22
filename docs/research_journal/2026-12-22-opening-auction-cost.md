# 2026-12-22: what the opening auction costs a small order in the top 100

**Question.** What does a $10,000 order ($100,000 paper account; $100 on a $1,000 one) cost in the opening auction of the top-100 US
stocks, and are the opening prices the backtests fill at prices it would have got? A measurement, not a strategy.

## Pre-registration (written 2026-12-22 03:15 ET, before any price was compared)

**Already known.**
- The champion's signal in thirds (`reversal_large_open`, run 20261222-061947-eebcf655) has Sharpe -0.30 at the measured table (6 bps x 4.5 at the
  open, plus impact) and 0.62 with the multiplier at 1. SPY: 0.85. So any answer near 6 bps gives about 0.6, and a lower one more.
- The 4.5 comes from continuous quotes at 09:31. An auction has one price, so half a spread may be the wrong model.
- **The paper champion does not trade in the auction order type any more.** On 2026-12-17 Alpaca paper let 8 of 10 limit-on-open orders expire, six of
  them inside their limits, because it simulates them against quotes. Since then `xs_reversal_long` sends *day* limits at 09:20, 3% through the last
  close, and cancels what is left at 09:45 (configs/system.yaml, progress.md). Read before writing this; its fills were not looked at.
- A format probe of the auctions endpoint (KO, CSCO; prices masked) worked on the free plan for 2016, 2018, 2022, 2025 and 2026: one row a
  session with every exchange's opening and closing prints, their sizes, conditions and times.

**Sample.** No sampling is needed: auctions of every `us_broad:large` member and every symbol the two runs traded, 2018-05-02 to 2026-06-18.
- *Champion fills*: all stored fills of the open run, matched by symbol and session. For the close: the 16:00 (or half-day) fills of the close run 20261222-061748-3378f404.
- *Control*: per session, as many random members of that month's list, not traded by the champion that day, as it had fills (seed 20261222).

**Definitions.**
- *Listing exchange*: the one with the largest total opening and closing auction shares that day (codes Q and T are both Nasdaq). *Official open*: its
  largest print with condition O (opening trade), else its Q (official open). *Official close*: 6, else M. No such print = missing, counted.
- *Signed gap*, bps: `side x (auction / bar price - 1)`, positive when the auction was worse for us than the bar price used by the backtest.

**Measures.**
1. Signed gap at the open: mean, median, share of exact matches, 5th/95th percentile; buys and sells, champion and control, by year and listing
   exchange. 95% intervals from 2,000 bootstraps of whole sessions. The same for the close.
2. Auction size in dollars, and $10,000 and $100 as a share of it.
3. Missed orders under the live limit rule (`round_price` of 3% through the last raw close; split days excluded): share of buys and sells whose
   auction was beyond the limit, and what those buys earned from open to exit against the filled ones.
4. The price of *not* being in the auction: SIP quotes from 1 second after the listing auction's print, and at 09:31:00, for 600 random champion buys and
   600 sells (same seed). Cost = `side x (far quote / auction - 1)`.
5. The paper account's recorded fills, read-only, against quotes or bars if they can be had. They are the broker's simulation and can show
   how the simulator behaves, not what a real order gets.

**Rule for the recommended charge, fixed now.** Per side, for an order that really is in the auction, top tier:
`charge = A + B + C`, rounded up to half a basis point, where
- A = the upper 95% bound of the mean signed gap over all champion fills (not below 0);
- B = impact: the 75th percentile over champion fills of `10 x sqrt(order as % of the auction's dollars)` at $10,000 - the table's own formula with the
  auction taken for the whole day, which is dearer than its 2 x day-volume rule;
- C = half a tick: the 75th percentile of $0.005 / price.
If the charge is below the table's daytime half-spread (6), I recommend 6 (multiplier 1) until real auction fills exist, and state the lower number as
the measurement. If A alone is above 6, the bar's open is not a tradable price and the fills themselves must change. For orders sent as *day* orders, the
charge is instead the mean of measure 4 at 1 second plus B.

**Restatement.** From the stored fills: each fill's price becomes the official auction price (bar price if missing) and its cost the new
charge (2x: twice). Checks first: the method must turn the stored 1x run into the stored 2x run (-1.49) and into the known 0.62, each within 0.05. Missed buys
are taken out in a separate line, not in the headline.
**Verdict rule.** The champion's verdict changes only as journal 2026-12-22-champion-at-the-close required: Sharpe above SPY's with paired t >= 2.5 at 1x, and
positive at 2x, at the recommended charge. No parameter is changed and no backtest is planned.

## Results (2026-12-22, 03:20 to 04:30 ET)

**Short answer.** In the auction, a $10,000 order in a top-100 stock costs about 5.5 bps a side by the rule above, not 27. Charge **6** (the daytime half-spread,
multiplier 1). The backtests' opening prices are fair on average, but in half of the cases they are not the auction's price. The paper champion does not
use auction orders: sent as day orders and filled at the first quotes, it pays about **15**. **The verdict on the champion does not change**: even
with no costs at all its Sharpe is 0.89 against SPY's 0.85 (paired t 0.14).

### 1. The bar's open is the first trade anywhere, not the auction

Signed gap in bps, positive = the auction was worse for us than the backtest's price. 95% intervals resample sessions.

| | Fills | Mean | 5th / 95th | Exact match | Mean absolute |
|---|---|---|---|---|---|
| Open, all champion fills | 35,655 | -0.04 [-0.29, +0.21] | -27 / +27 | 45.0% | 9.6 |
| buys | 18,585 | -1.22 [-1.60, -0.86] | -30 / +25 | 44.0% | |
| sells | 17,070 | +1.26 [+0.89, +1.65] | -24 / +29 | 46.1% | |
| control, as buys | 35,616 | -0.54 [-0.76, -0.32] | -23 / +21 | 49.9% | 7.6 |
| Close, all fills | 34,307 | +0.09 [-0.01, +0.23] | 0 / 0 | 99.8% | 0.2 |

| Open | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| buys | -0.5 | -0.5 | -1.6 | -2.2 | +0.6 | -1.1 | -1.6 | -2.6 | -1.3 |
| sells | +0.5 | +0.5 | +0.7 | +2.3 | +0.2 | +1.6 | +1.0 | +1.5 | +4.4 |

- The auction is about 1.2 bps below the bar's open, for buys and sells alike, so a round trip nets to zero. NYSE and Nasdaq agree (buys -1.3 and -1.2, sells
  +1.6 and +0.9).
- *Checked by hand:* in all 16 of 16 random fills that differ by more than 3 bps, the bar's open is the first round-lot trade after 09:30 on any exchange, printed
  before the auction. NYSE auctions often come late: 10% of all fills have an auction at 09:31 or later, 0.04% at 09:45 or later.
- 11 fills have no auction. Five are from 2023-01-24, when many NYSE stocks had none; the largest gaps (NIO, LLY) are that day too.
  Without that day and with each stock's usual exchange only, the mean is -0.05.

### 2. Size

| | 5th pct | Median | 75th | $10,000 at the median | $100 at the median |
|---|---|---|---|---|---|
| Opening auction | $2.6M | $10.2M | $18.9M | 0.10% | 0.001% |
| Closing auction | $7.1M | $65.0M | $130.9M | 0.015% | 0.0002% |

$10,000 is over 1% of the opening auction in 0.5% of fills. **Charge = A 0.21 + B 4.16 + C 0.91 = 5.3, rounded up to 5.5 bps** (close, same formula: 3.5; not a
registered measure). Most of it is B, a formula and not a measurement. At $100, B is 0.4.

### 3. Orders beyond the live 3% limit

5.1% of buys (954) and 4.3% of sells (732) had an auction beyond the limit. Lots from missed buys earned +15.5 bps to exit, dollar-weighted
[-119, +168], against +29.8 [+11, +49] for the others: no sign that the limit misses the good ones, but the interval is wide. Per lot, unweighted, it is the other way round
(+113 [+13, +217] against +72). The live sleeve's day orders keep working until 09:45: by then the
price had traded inside the limit in 51% of the missed buys and 54% of the missed sells (minute bars; trades before a late auction count too). Sells beyond the limit gained by waiting: +108 bps to the next open [+27, +189], unweighted.

### 4. Not being in the auction

600 buys and 600 sells against the quotes after the auction's print; mean cost against the auction price, bps:

| | Cost | Half-spread, mean / median | Drift of the midpoint |
|---|---|---|---|
| 1 second after | 10.6 [9.3, 12.0] | 10.7 / 7.3 | -0.05 [-1.3, +1.2] |
| 09:31 (or 1 second after, if later) | 9.1 [6.0, 12.2] | 9.1 / 6.1 | -0.02 [-3.2, +3.1] |

Prices don't move for or against us after the auction: the whole cost is the spread. By the rule a day order costs 10.6 + 4.2 = **14.8 bps**.

### 5. Paper fills

Only two exist for this sleeve, both from 2026-12-17 and both limit-on-open: BKNG 68 at 145.95 (last close 146.09) and BABA 61 of 120 at 84.24 (82.92). The first day
orders were waiting for 2026-12-22 when this was written. They were not compared with that day's auction, because market data after the research cutoff were out of
bounds here. Two fills say nothing about cost, and the broker simulates them against quotes: they show whether our order type works in the simulator, never what an auction pays.

### Restatement of the open run

Checks: charging the stored fills twice gives -1.50 (stored 2x: -1.49), multiplier 1 gives 0.62 (known: 0.62). Fills at the official auction price.

| Charge a side | Sharpe 1x / 2x | Total 1x | Max drawdown 1x | Paired t to SPY 1x / 2x |
|---|---|---|---|---|
| none | 0.89 | +693% | -53% | +0.14 |
| 5.5 (measured, in the auction) | 0.65 / 0.41 | +296% | -58% | -0.77 / -1.68 |
| **6 (recommended)** | **0.63 / 0.37** | +272% | -58% | -0.85 / -1.84 |
| 14.8 (day orders, as paper trades now) | 0.25 / -0.40 | +22% | -64% | -2.31 / -4.76 |
| table today (about 27) | -0.30 / -1.49 | -75% | -83% | -4.39 / -8.90 |
| SPY | 0.85 | +220% | -34% | |

Bar opens instead of auction prices change no Sharpe by 0.01. Leaving out the buys beyond the limit costs 0.01.

### Conclusions

1. **Charge the open 6 bps for the $100M-a-day tier at $10 and up, only for orders in the auction.** The table has one multiplier for all tiers, so this
   needs an opening multiplier per tier (1.0 for this one). The others stay at 4.5: their auctions are thinner and were not measured. Marketable orders in the first minutes also stay.
   Proposal only: engine and table are unchanged.
2. **The verdict stays: not a winner.** By the rule it needs a paired t of 2.5 above SPY; it is below SPY at every charge and level with it at zero cost. What changes: the signal
   is not a money loser at the open, and open and close are again about equal (the
   like-for-like comparison is the earlier one, 0.62 against 0.61).
3. **Order type matters more than the fill model:** 0.63 in the auction, 0.25 with day orders filled at quotes. Whether a real broker sends a 09:20 day order into the auction
   is unknown. For real money, use limit-on-open orders and measure them; paper can't test it.

**Still unknown.** Impact: B is a formula from the literature's shape; our own effect on an auction was not measured and can't be without real orders. Order imbalance feeds were
not looked at. The auction's price already contains the effect of everyone else's imbalance, which the backtest pays. Small caps. Odd lots of $100 and fractional shares: Alpaca may not
accept them for the opening auction (not checked), which would leave a $1,000 account with the 15 bps case.

**Weaknesses.** Listing exchange is inferred from the largest auction, which differs from a stock's usual one on 1.0% of days. The restatement keeps the stored picks and order sizes.
Stored orders average $3,500, so $10,000 is a cautious size. Missed buys are taken out on their entry day as a whole.

## Added after a finding from outside this study: daily bars that differ from the official price

*Not pre-registered.* Another check found SPY's cached close of 2020-03-12 wrong (255.24; official 248.11). Members and traded symbols by month, 2018-05 to 2026-06, and the 15 core ETFs.

| Symbol-days off by more than | 30 bps | 100 bps | 300 bps | Compared |
|---|---|---|---|---|
| Close, stocks | 74 | 55 | 29 | 212,141 |
| of which 2020 | 70 | 54 | 28 | 26,389 |
| NYSE / Nasdaq | 62 / 12 | 51 / 4 | 28 / 1 | 122,506 / 89,511 |
| Close, ETFs | 37 | 18 | 2 | 30,669 |
| of which 2020 | 34 | 18 | 2 | 3,795 |
| Open, stocks | 14,227 | 832 | 39 | 212,074 |
| Open, ETFs | 53 | 5 | 2 | 30,666 |

Opens of stocks, by year:

| | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| over 30 bps | 824 | 880 | 2,012 | 1,818 | 2,099 | 1,254 | 1,311 | 2,293 | 1,736 |
| over 100 | 18 | 28 | 178 | 117 | 118 | 44 | 51 | 162 | 116 |
| over 300 | 1 | 2 | 16 | 2 | 1 | 13 | 1 | 2 | 1 |

By exchange: NYSE 11,044 / 733 / 39, Nasdaq 3,180 / 99 / 0.

- **Closes: a March 2020 problem.** 91 of the 111 are on four days: 2020-03-12 (26), 03-18 (24), 03-16 (22) and 03-09 (19). Outside 2020 only 7 of 213,000 closes are off by more than 30 bps,
  one of them large: PCG 2019-01-24 (bar 9.98, official 13.95). TSLA 2020-12-18 (658.34 against 695.00) is the index-inclusion auction.
- **Opens: everywhere, by construction** (first trade, not the auction), worst on 2023-01-24 and in March 2020; 2,010 sessions have at least one over 30 bps.
- Half-days don't matter for closes (none over 30 bps); nor do unusual exchanges (2 of 111).
- SPY: 03-09 276.32 (official 274.23), 03-12 255.24 (248.11), 03-13 270.20 (269.32), 03-16 241.07 (239.85), 03-17 254.19 (252.80), 03-18 235.69 (240.00), 03-24 242.00 (243.15).
  XLE 03-12 is off by 530 bps, XLF 03-12 by 351. The full list, the 20 worst and all ETF cases: `bar-check`.

| Stored run, 1x | Stored Sharpe | Official closes | Official closes and opens | Largest single-day change |
|---|---|---|---|---|
| close | 0.478 | 0.474 | 0.466 | 141 bps |
| open | -0.302 | -0.301 | -0.302 | 84 bps |
| SPY | 0.855 | 0.845 | | |

Same picks and sizes, new fill prices and daily marks. The picks also use the closes (each wrong one enters two 3-session returns), so this is not a full rerun. That needs corrected
bars. For these runs the errors are too small to change a verdict. A study of March 2020, of ETFs or of the last minutes of the day may be hit harder.

## Files

`scripts/2026-12-22-opening-auction-collect.py` (auctions, quotes, bars, ETFs, origin of the bar's open) and `-report.py` (gaps, limits, quotes, restate, bar-check). Data in
`data/opening_auction/` (git-ignored). No backtest was run, no trial added.
