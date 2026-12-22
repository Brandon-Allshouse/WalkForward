# Trading costs for mid and small caps (measurement and proposal, 2026-12-21)

The backtests charge 4 bps a side (8 bps a round trip), a large-cap number. This note works out what to charge
when the universe widens. No strategy was run and the registry is untouched. It has two steps: estimates from
daily bars and literature (2026-12-21), then a sample of real SIP quotes (2026-12-21/22), which **supersedes** the first.

Scripts: `scripts/2026-12-21-quote-sample.py` (quotes) and `scripts/2026-12-21-small-cap-costs.py` (daily bars).
Functions: `walkforward/research/spread_estimates.py`. Data end at the research cutoff, 2026-06-18.

## Result: the measured table

Half-spread per side, bps. The charge is the 75th percentile over regular stock-days (a pre-set rule), rounded up
and made monotone; in brackets the measured median. 6,795 windows, 1,359 stock-days, 1,027 symbols, 2016-04 to
2026-05; 22 to 51 stock-days a cell. Rows: 60-session mean dollar volume at the previous month's end.

| Dollar volume a day | $10 and up | $5-10 | $2-5 |
|---|---|---|---|
| $100M and up | **6** (2.2) | **9** (5.8) | **14** (11.9) |
| $50-100M | **9** (4.2) | **9** (6.7) | **18** (13.8) |
| $25-50M | **12** (6.6) | **12** (7.9) | **20** (14.0) |
| $10-25M | **18** (8.8) | **18** (9.1) | **22** (18.0) |
| $5-10M | **21** (10.2) | **21** (9.1) | **22** (18.4) |
| $2-5M | **41** (18.8) | **41** (12.7) | **41** (24.8) |
| $1-2M | **41** (21.5) | **41** (16.2) | **92** (27.7) |
| $0.5-1M | **80** (53.2) | **80** (49.9) | **102** (60.1) |
| under $0.5M | **143** (46.2) | **143** (55.1) | **219** (150.4) |

A strategy's break-even gross edge a round trip is 2x the cell at 1x costs and 4x at 2x, plus impact (below).
Stocks under $2 were not sampled: exclude them.

- **Start small-cap research at $25-100M a day and $10 and up** (judgement): 9-12 bps a side, so more than 18-24 bps gross a
  round trip at 1x and 36-48 at 2x. $10-25M needs 36 / 72. The first step proposed $10-50M at 8-12, which was too cheap for
  $10-25M. Trades there took place closer to the midpoint than the quotes suggest (effective median 1.8-2.9 a side).
- **Don't trade just after the open.** At 09:31 the quoted spread is **4.1x** the rest of the day's (95% 3.8-4.5; 364
  stock-days, 280 symbols, $10 and up, $10M a day and up, large caps in, ETFs out).
- **Large caps cost less than the assumed 8 bps a round trip from 09:50 on, and more at 09:31** (table below).
- **Daily-bar spread estimators are not usable** for costs (below).

### Large-cap round trip by time of day, bps

Random members of the point-in-time top 100, two random days a year, 2016-2026, 174-175 windows a slot:

| ET | Quoted median | Quoted mean | Quoted 75th pct | Quoted under 4 bps | Effective median | Effective mean |
|---|---|---|---|---|---|---|
| 09:31 | 11.7 | 17.4 | 22.9 | 11% | 6.3 | 8.7 |
| 09:50 | 5.0 | 8.4 | 9.4 | 46% | 2.6 | 4.2 |
| 12:30 | 2.9 | 5.3 | 6.3 | 63% | 1.8 | 2.5 |
| 15:30 | 2.4 | 4.1 | 4.5 | 71% | 1.5 | 2.3 |
| 15:57 | 2.0 | 2.8 | 2.9 | 82% | 1.2 | 1.6 |

- 8 bps is fair as a mean at 09:50 if every order pays the full quote, two to three times too high in the afternoon, and
  about half of the quoted mean at 09:31.
- The 15-minute model (journal 2026-12-17-cost-edge) needed about 3-4 bps. The median large cap is there from midday on
  the quote, and from 09:50 on effective spreads; the mean is not until the last minutes. This is costs only: the model was not
  re-priced.
- 2023-2026 is slightly wider: 15.3, 6.2, 3.5, 3.0, 2.0 (quoted medians). High-priced stocks drive the tail, and there odd
  lots inside the quote matter most.
- Core ETFs: 1.7 bps at 09:31, 1.0-1.2 later. The 4 bps a side they are charged is several times too high.
- Stress days (four), quoted medians: 25.8, 10.7, 7.6, 5.2, 3.7 for large caps; 19.5 at 09:31 for ETFs, 2.3-5.0 later.

### Opening multiplier by tier (09:31 / mean of the later windows, median over stock-days, all prices)

| ETFs | Top 100 | $100M+ | $50-100M | $25-50M | $10-25M | $5-10M | $2-5M | $1-2M | $0.5-1M | under $0.5M |
|---|---|---|---|---|---|---|---|---|---|---|
| 1.4 | 3.5 | 1.8 | 2.0 | 2.7 | 3.0 | 3.4 | 3.4 | 3.2 | 2.2 | 1.7 |

Low-priced stocks sit at the one-cent tick all day, which pulls some tiers down. The multiplier is for a marketable order
at 09:31. A fill in the opening auction itself was not measured.

### Checks and surprises

- *ETF control:* passes, with one exception. Fourteen of 15 ETFs have a median of 0.17-0.96 a side, inside the documented
  0.2-1.4 or next to it; XLF is 1.64, because half a cent was about 2 bps of its price in the early years.
- 138 windows (2%) have no usable quote and 8 (thin stocks) were dropped for quotes more than 5% outside the day's bar.
  31 of the missing are every 09:50 window on 2020-03-12: the market-wide trading halt.
- *Spreads widened in thin names.* At $10 and up, the $10-25M median went from 7.8 (2016-19) to 13.3 (2023-26), $5-10M
  from 8.6 to 16.5. The table pools all years, so the recent cost is closer to its charge than the medians suggest.
- *Delisted* names are wider at $10M a day and up (e.g. 14.5 against 10.7 at $10-25M), but rest on 8-13 stock-days a tier.
- *Tail:* the 90th percentile at $10 and up is 18.5 at $25-50M and 24.4 at $10-25M. A strategy that picks stocks on
  volatile days will pay more than this table.
- An interim table was seen at 23% of the sample. The rule was fixed before collection and did not change.

### Daily-bar estimators against quotes (792 stock-months)

| | Rank correlation, all | Within tiers above $1M a day | Pooled at $25-50M (quoted rms 41) | Pooled at $1-2M (quoted rms 59) |
|---|---|---|---|---|
| EDGE | 0.31 | 0.06 to 0.25 | 101 | -35 |
| Abdi-Ranaldo | 0.21 | 0.04 to 0.23 | 99 | 20 |

They rank stocks a little below $1M a day (0.31 to 0.47) and are noise above it. Don't cost anything with them.

### Unverified

Whether our orders would do better than the quote (effective spreads include midpoint and retail trades); opening and closing
auction fills; impact, which still rests on literature; funds among the thin "stocks" (the candidate filter lets some closed-end
funds through).

Tables as files: `data/quote_sample/table-*.csv` (git-ignored). `daily-estimates.parquet` there is the input for `report`.

---

# First step (superseded for spreads): daily bars and literature

Impact, the auction discussion and the literature below still stand. The spread tables don't.

## SUPERSEDED table: half-spread per side, bps (judgement, before the quotes)

Rows: 60-session mean dollar volume at the previous month's end. Columns: raw close at the same date.

| Dollar volume a day | $10 and up | $5-10 | $2-5 | under $2 |
|---|---|---|---|---|
| $100M and up | 4 (today's default) | 10 | 25 | exclude |
| $50-100M | 6 | 12 | 50 | exclude |
| $25-50M | 8 | 15 | 60 | exclude |
| $10-25M | 12 | 25 | 60 | exclude |
| $5-10M | 18 | 28 | 60 | exclude |
| $2-5M | 25 | 35 | 65 | exclude |
| $1-2M | 40 | 50 | 75 | exclude |
| $0.5-1M | 60 | 70 | 95 | exclude |
| under $0.5M | 100 | 120 | 150 | exclude |

How each cell was chosen: where our estimate is resolved, a value near it, although it is probably too high
(see below). Where it is not, about two to four times the published mean for similar dollar volume. The table
is forced to rise as volume or price falls. The $5-10 and $2-5 columns start at half a cent / price at the bottom
of their price range, the least a one-cent quote can cost. The top left cell keeps today's 4, which is slightly
under that for a $10-12 stock. The 2x run remains the test of whether a result survives a table that is too low.

### SUPERSEDED: gross edge a round trip must exceed, bps (1x / 2x, spread only)

| Dollar volume a day | $10 and up | $5-10 | $2-5 |
|---|---|---|---|
| $100M and up | 8 / 16 | 20 / 40 | 50 / 100 |
| $50-100M | 12 / 24 | 24 / 48 | 100 / 200 |
| $25-50M | 16 / 32 | 30 / 60 | 120 / 240 |
| $10-25M | 24 / 48 | 50 / 100 | 120 / 240 |
| $5-10M | 36 / 72 | 56 / 112 | 120 / 240 |
| $2-5M | 50 / 100 | 70 / 140 | 130 / 260 |
| $1-2M | 80 / 160 | 100 / 200 | 150 / 300 |
| $0.5-1M | 120 / 240 | 140 / 280 | 190 / 380 |
| under $0.5M | 200 / 400 | 240 / 480 | 300 / 600 |

This is break-even, not a target. Impact is added below.

### Size: impact on top of the spread (judgement, shape and scale from Goyal et al.)

`impact_bps = k * sqrt(order value / daily dollar volume, in percent)`, with k = 10 at $100M and up, 16 at
$10-100M, 25 at $2-10M, 45 below $2M. Per side, bps:

| Dollar volume a day | $100 order | $1,000 order | $10,000 order |
|---|---|---|---|
| $1M | 4.5 | 14 | 45 |
| $2M | 1.8 | 5.6 | 18 |
| $5M | 1.1 | 3.5 | 11 |
| $10M | 0.5 | 1.6 | 5.1 |
| $25M | 0.3 | 1.0 | 3.2 |
| $50M | 0.2 | 0.7 | 2.3 |
| $100M | 0.1 | 0.3 | 1.0 |

- **~$1,000 account:** impact is negligible from $5M a day with ten positions. The spread is the whole cost.
- **$100k paper book:** ten $10,000 positions pay 2-5 bps a side more at $10-50M a day, and 11 or more below
  $5M. Paper at $100k therefore understates what the small account could earn in the smallest names, and a
  backtest should be run at the size it will trade.
- The engine's penalty (5 bps per percentage point above 1% of the *bar's* volume) charges nothing for any of
  these orders on daily bars, except $10,000 at $1M a day, which sits exactly at the threshold. Until it
  changes, cap orders at 0.1% of daily dollar volume.

### Opening and closing auctions

- **Close:** charge the full half-spread, no discount. Literature: the closing price differs from the 4pm
  midpoint by about the half-spread (smallest size quintile 20.6 bps against a half-spread of 22.2; largest 2.7
  against 1.5). Impact at the close is lower than in continuous trading except for Nasdaq microcaps.
- **Open:** charge 4x the half-spread for a marketable order just after it (measured above; this said 1.5x) and twice the
  impact (judgement). Literature: opening-auction impact is
  "much larger" than at the close (NYSE microcaps: a coefficient of 3.34 against 1.82), and the median opening
  auction is only 0.92% of a day's volume. At $2M a day that is about $18,000, so a $10,000 order would be more
  than half of it. Prefer the close, or a fill after the first minutes, for anything below $50M a day.
- Daily-bar backtests that fill at the next open are filling in the opening auction. Alpaca's paper account
  only simulates it (docs/progress.md), so paper fills will not check this.

## Literature

Opened and read for this note:

- **Ardia, Guidotti, Kroencke (2024, JFE 161, 103916), "Efficient estimation of bid-ask spreads from open,
  high, low, and close prices"** (irf.fhnw.ch copy). EDGE stays unbiased when trades are few, where
  Corwin-Schultz (high-low) and Abdi-Ranaldo (close-high-low) are biased down. From daily prices, large-cap
  estimates are negative in 41% of stock-months and, with negatives set to zero, 35 bps too high on average.
  With minute prices that bias falls to 1 bp. Roll (1984) uses the serial covariance of closes; the paper finds
  it noisier. Roll, Corwin-Schultz and Abdi-Ranaldo were read about here, not in their own papers.
- **Jahan-Parvar and Zikes (FEDS 2019-051)**: truncating negative estimates gives an upward bias driven by
  volatility. TAQ effective spreads 2003-2017, full: Dow 30 4.3 bps, S&P 500 6.1, S&P 400 9.1, S&P 600 20
  (median 15.6, 90th percentile 35.7).
- **Chen and Velikov (FEDS 2020-039)**: after 2003 low-frequency spread proxies are 25-50 bps too high (full
  spread). In 2014 the NYSE mean was 16 bps, the mode about 5, and about 20% of NYSE stocks were above 20.
- **Collver (SEC staff, 2014), 2013 data**, mean relative effective spread halved to bps a side:

  | Price | cap < $100M | $100-250M | $250-500M | $500M-1B | $1-2B | $2-5B |
  |---|---|---|---|---|---|---|
  | $2-6 | 85 | 24 | 15 | 12 | 12 | 11 |
  | $6-10 | 78 | 26 | 12 | 7 | 6 | 6 |
  | $10-20 | 75 | 31 | 13 | 7 | 4 | 4 |
  | $20-40 | 88 | 40 | 17 | 9 | 4 | 3 |
  | $40 and up | 62 | 46 | 26 | 13 | 6 | 4 |

  Median daily dollar volume at $10-20: $0.01M, $0.2M, $0.8M, $2.4M, $5.8M and $16.8M from left to right.
- **"Who Trades at the Close?" (AEA 2021 preliminary paper)**, NYSE and Nasdaq stocks above $5 and $100M,
  2010-2018: mean closing half-spread by size quintile 22.2, 8.3, 4.4, 2.7, 1.5 bps.
- **Goyal, Jegadeesh, Wu, "Price Impact in Closing Auctions, Opening Auctions, and Continuous Markets" (JFQA)**: impact
  fits a square root of size. At 1% of daily volume at the close: 18.2 / 7.4 / 4.5 bps on the NYSE and 44.7 / 12.5
  / 10.2 on Nasdaq for micro / small / large. At 0.5% in continuous trading: 10.7-11.3 for small stocks.
- **Frazzini, Israel, Moskowitz, "Trading Costs"** (NBER conference copy), institutional orders 1998-2011: mean
  market impact 11.2 bps in large caps, 21.3 in small caps.
- **SEC tick-size release (89 FR 81620)**, Table 7: 1,788 stocks averaged a quoted spread of $0.015 or less in
  early 2023, i.e. were held at the one-cent tick.

**Not verified:** any effective-spread table by size for 2023-2026 (none was found, so the levels above are 5 to
13 years old); a Nasdaq article quoted in search results as putting small-stock spreads above 100 bps (page did
not load); whether and when the half-cent tick took effect (ignored here, which errs on the high side); that
Alpaca's fractional orders can or cannot join auctions.

## Method

`edge` and `abdi_ranaldo` return the *squared* spread, signed. Single estimates are averaged over stocks and
months first; only the pooled value is rooted, keeping its sign. Negative results are shown as negative. The
pooled value is a root mean square, so when spreads differ within a bucket it is above their mean (an upward
tilt that is stated, not hidden). Intervals are 95%, clustered by month. Pairs of days across an ex-date are
dropped. On simulated prices both recover 1% and 3% spreads; with a true full spread of 1 bp and 2% daily
volatility, pooled EDGE is consistent with zero while setting negatives to zero claims about 8 bps a side.

The EDGE code follows the authors' published Python file and is tested against a hand-worked example and
simulations. A direct numerical comparison with their file was **not** run: the command that would have executed
the downloaded file was blocked by the session's permission check.

## Validation (measured): the estimator does not resolve small spreads

| Sample | Known half-spread | Daily EDGE | Daily Abdi-Ranaldo | Minute EDGE |
|---|---|---|---|---|
| 15 core ETFs | 0.2-1.4 (IEX quotes, docs/progress.md) | 17 [-8, 26] | 21 [-15, 34] | -0.15 to 0.38 each (SIP) |
| 14 large caps | a few bps at most (literature) | 23 [2, 33] | 27 [-12, 40] | -0.42 to 0.44 each (IEX) |
| Liquid stocks, half a cent / price of 5-10 bps | about 7 | - | - | -1.8 [-3.0, 1.6] (IEX) |
| Low-priced stocks, half a cent / price above 10 bps | about 25 | - | - | 11.9 [9.6, 13.8] (IEX) |

- **Daily bars read 11-28 bps a side on ETFs that cost under 1.4** (GLD: -5). It is not only noise: SPY, IWM, QQQ,
  TLT and XLY are individually "significant". Daily bars confuse market-wide price reversal with spread. A daily estimate
  under about 20 bps a side says nothing.
- **Minute bars get the ETFs near zero but fail the positive control.** On stocks where the one-cent tick sets
  the spread they return nothing, or half of it. IEX minute bars must not be used to argue that stock costs are low.

## Estimates by bucket (measured)

6,751 cached common stocks and ADRs, 6,389 with estimates, 492,430 stock-months, 2016-04 to 2026-06. "Net" subtracts,
month by month, the mean squared estimate of stocks trading $100M or more, to remove the market-wide part.
Half-spread per side, bps:

| Dollar volume | Stocks a month | EDGE | Net of large caps | Abdi-Ranaldo | Negatives set to zero (biased) |
|---|---|---|---|---|---|
| under $0.5M | 752 | 123 [118, 128] | 122 [117, 126] | 102 [95, 108] | 98 |
| $0.5-1M | 266 | 81 [59, 98] | 79 [57, 97] | 69 [60, 77] | 58 |
| $1-2M | 292 | 57 [51, 62] | 54 [49, 59] | 57 [45, 67] | 46 |
| $2-5M | 440 | 38 [30, 44] | 34 [27, 39] | 44 [29, 55] | 37 |
| $5-10M | 371 | 33 [21, 41] | 28 [15, 37] | 35 [-14, 51] | 33 |
| $10-25M | 528 | 27 [18, 34] | 21 [14, 27] | 28 [5, 40] | 28 |
| $25-50M | 397 | 10 [-24, 27] | -14 [-28, 20] | 15 [-20, 29] | 26 |
| $50-100M | 346 | 13 [-12, 22] | -11 [-17, 7] | 10 [-22, 26] | 23 |
| $100-500M | 521 | 17 [2, 23] | -5 [-9, 5] | 16 [-19, 30] | 21 |
| $500M and up | 123 | 21 [2, 30] | 11 [-10, 18] | 14 [-26, 33] | 23 |

Net of large caps, by price:

| Dollar volume | $1-2 | $2-5 | $5-10 | $10-20 | $20-50 | $50 and up |
|---|---|---|---|---|---|---|
| under $0.5M | 160 | 140 | 111 | 86 | 79 | 99 |
| $0.5-1M | 101 | 87 | 62 | 93 (unresolved) | 50 | 54 |
| $1-2M | 104 | 65 | 43 | 36 | 37 | 36 |
| $2-5M | 88 | 58 | unresolved | unresolved | unresolved | unresolved |
| $5-10M | 91 | unresolved | unresolved | unresolved | unresolved | unresolved |
| $10-25M | 105 | 58 | 29 | unresolved | unresolved | unresolved |
| $25-50M | - | 63 | unresolved | unresolved | unresolved | unresolved |
| $50M and up | - | unresolved | unresolved | unresolved | unresolved | unresolved |

"Unresolved": the 95% interval includes zero. (One cell, $50-100M at $50 and up, is significantly *negative*, -14
[-19, -6]: the subtraction overshoots there.) The $10-25M row's 21 bps comes mostly from its names under $10.

By year, EDGE, not net:

| Dollar volume | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| under $0.5M | 107 | 98 | 114 | 112 | 148 | 94 | 130 | 134 | 131 | 132 | 131 |
| $0.5-1M | 48 | 62 | 67 | 59 | 75 | 70 | 79 | 142 | 76 | 70 | 86 |
| $1-2M | 33 | 38 | 39 | 40 | 77 | 49 | 70 | 58 | 48 | 72 | 70 |
| $2-5M | 21 | 30 | 36 | 8 | 47 | 40 | 50 | 34 | 28 | 52 | 29 |
| $5-10M | 21 | 23 | 24 | 20 | 45 | 39 | 23 | 21 | 21 | 39 | 70 |
| $10-25M | 20 | 16 | 21 | -16 | 40 | 31 | 20 | -17 | 30 | 50 | 34 |

Above $25M the yearly values are noise (-57 to 46). Below $2M spreads look wider since 2020 than before, so a
table fitted to old literature could be too low there. 2026 covers January to 18 June.

## What could be wrong

- **Survivorship.** The cache misses roughly 1,800 delisted stocks. Failing companies trade wide before they
  go, so the low-volume, low-price buckets are understated. Once their bars and corporate actions are cached,
  repeat `estimate` and `tables`: every cached symbol is picked up.
- **The measured values are probably too high for a typical stock.** They are 2-5x Collver's at similar dollar
  volume. Pooling squares favours wide names, and small stocks have price reversals of their own that subtracting
  large caps doesn't remove. 2013 was also a calm year and the SEC figures weight trades by dollars.
- **The middle of the table is judgement.** At $10-50M and $10 or more, literature says 3-7 bps and our data
  only that it is not far above 20. The proposed 8-12 could be off by a factor of two either way.
- A flat charge ignores the widening in stress, at the open and around news, when many strategies trade.

**The better measurement** is quotes: done, see the top of this note.

## Engine and config change needed (protected, not made)

- `CostConfig`: a list of tiers (minimum dollar volume, minimum price, half-spread, k), an opening-auction
  multiplier, validated to be monotone; the current `half_spread_bps` stays the default for ETFs and large caps.
- `CostModel.slippage_bps(symbol, quantity, price, bar_volume)` receives neither trailing dollar volume nor whether
  the fill is an auction. The broker would pass both, with dollar volume known at the decision, never the fill bar's.
- Replace the linear penalty by the square-root term, and apply the multiplier to it for 2x.
- Don't put today's buckets into `half_spread_by_symbol`: it is one number per symbol for all years, so it would
  use today's liquidity in the past.
- **Until then:** restrict a study's universe to one bucket and set a flat `half_spread_bps` for it (18 for $10-25M,
  12 for $25-50M, 9 for $50-100M, all at $10 and up), with the ETFs' own 4 in `half_spread_by_symbol` so that the SPY benchmark
  is not overcharged. Run configs can already override `costs`.

## Second step: real quotes (plan fixed before collecting, 2026-12-21 22:05 ET)

A probe showed the free plan serves historical SIP quotes (`/v2/stocks/{symbol}/quotes`, `feed=sip`). This sample
replaces the guesswork above. Script: `scripts/2026-12-21-quote-sample.py` (seed 20261221), data in
`data/quote_sample/` (git-ignored). At most 40 calls a minute. No strategy, signal or return is computed.

**Sample:** 1,359 stock-days of 1,027 symbols, five windows each (6,795 windows), 2016-04 to 2026-06-18, no half days.
- *Control:* the 15 core ETFs on one random day in each even year.
- *Large caps:* 8 random members of the point-in-time top-100 universe on 2 random days of every year.
- *Mid and small caps:* random stock-months in each dollar-volume x price x year cell of the proposed table (4 a cell at
  $10 and up, 2 below), one random day in the month. Buckets as of the previous month's end.
- *Delisted:* 5 a cell from tickers our cache lacks that stopped trading before 2026 (from the unfinished ticker
  sweep). Placed by the previous *year's* volume and close, so more loosely. Some may be funds.
- *Stress days*, reported apart: 2018-02-06, 2020-03-12, 2020-03-18, 2025-04-07.

**Windows (ET):** 09:31, 09:50, 12:30, 15:30, 15:57; 20 seconds from each for ETFs and $100M and up, 60 at $25-100M,
120 below. One page of at most 3,000 quotes; if it fills, the window ends at its last quote. Windows are fetched in
random order, so an early stop leaves a balanced sample.

**Measure:** quoted half-spread / midpoint, weighted by how long each quote stood (median and mean per window).
One-sided, zero, locked and crossed quotes, and half-spreads above 2,000 bps, get no weight and their share is
reported. A window with no usable quote is missing, and missing windows are counted: they are the illiquid ones.
A quote stands until the next, so within a window none is stale; the quote standing at its start is unknown.

**Decision rule for the table:** a stock-day's cost is the mean over 09:50, 12:30, 15:30 and 15:57 of the time-weighted
mean half-spread. A cell becomes the **75th percentile** over its regular stock-days (cached and delisted), rounded
up to a whole bp, then raised where needed so that cost never falls as volume or price falls. A cell with fewer
than 20 stock-days keeps its old value. Medians and bootstrap intervals (resampling symbols) are shown beside it.
09:31 gives the opening multiplier. The ETF control should land in the documented 0.2-1.4 bps.

**Reading it:** half the quoted spread is what a small marketable order pays, before impact and before any price
improvement. SIP quotes are the best bid and offer in round lots, so odd lots inside them (common in high-priced
stocks) make the true cost lower. About 8% of windows also fetch trades, for an effective-spread check.

**Changes made at 22:10, before the real collection.** A 25-window trial (discarded, nothing averaged) and three
probes showed two faults, so:
- *Thin stocks* (under $25M) often have no new quote in 120 seconds. The query now runs backwards to 09:30, so it finds
  the quote already standing when the window opens. A missing window now means no quote since the open.
- *Trades* are fetched for every ETF and large-cap window and half of the others, not 8%. In the probes trades took
  place well inside the quotes (Mastercard: quoted half-spread 7.9 bps, effective 2.0), so quoted spreads alone would
  overstate the cost. Effective = |trade price - midpoint of the latest quote| / midpoint. It includes midpoint and
  retail trades that our orders may not match, so it is a lower guide and quoted is the upper one.
- *Delisted* names use the price observed in their windows for the price bucket (last year's close can be far off).
The sample, the windows and the decision rule are unchanged.

**Added at 23:25, with 1,940 windows collected.** An interim table at 23% had been seen by then. The call rate goes from
40 to 110 a minute (60 after any retry); sample, windows and rule stay the same. One more number, defined now: the
**opening multiplier**, the median over regular stock-days of the 09:31 half-spread divided by the mean of that
stock-day's later windows, for prices of $10 and up and $10M a day and up, large caps included, ETFs excluded, with its count
and a bootstrap interval over symbols. Status: collection finished at 00:37 ET on 2026-12-22, all
6,795 windows, no retries. Results are at the top of this note.
