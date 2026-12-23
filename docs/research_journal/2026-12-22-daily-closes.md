# 2026-12-22: wrong daily closes in the SIP bars

**Found** by the options study: SPY's cached close of 2020-03-12 is 255.24, but the closing auction and every later print that day were at 248.11.
A data check, not a strategy study. The rule below was fixed before the full comparison; the six cases that led to it had been looked at.

**Rule.** A daily close is corrected when it is more than 30 bps from the official closing price of the listing exchange (the exchange
with the largest closing auction, Alpaca's auctions endpoint) *and* Yahoo's close, with later splits undone, is within 10 bps of
that official price. If the two don't agree, nothing is changed.

**Checked:** every month's members of the bands and the top 100, and the 15 core ETFs, 2016-01-04 to 2026-06-22: 3,979,943 closes of 4,209 symbols.

| Off by more than | 30 bps | 100 bps | 300 bps |
|---|---|---|---|
| Closes | 1,164 (0.03%) | 533 | 280 |

- **779 corrected** (`configs/daily_close_fixes.csv`, 434 symbols). 573 are in 2020. Four days hold 500 of all 1,164: 2020-03-12 (202), 03-18 (131), 03-09
  (104) and 03-16 (63). Half of the corrections are over 1%, a quarter over 3.6%.
- **385 left alone:** in 157 Yahoo agrees with the cached close and not with the auction (often a small auction or another exchange's), in 8 with neither, and 220
  have no Yahoo price, mostly delisted names. Up to that many wrong closes remain, 79 of them in March 2020.
- Not cause: half-days or changed listings. In the cases looked at, the cached close is an earlier price of the day.
- **Opens were not corrected.** The bar's open is the first round-lot trade on any exchange and differs from the auction all the time, without a bias
  over a round trip (journal 2026-12-22-opening-auction-cost).

**How it is applied.** `walkforward/data/close_fixes.py` replaces the close when daily SIP bars are read and widens high and low to hold it. The cached files stay
as the vendor sent them. A row applies only while the cached close is the wrong one it names. A missing table is an error: the first check run
silently used uncorrected prices because the file was not in its working directory, and gave exactly the old result (run 20261222-100641-e731cdc2).

**Effect.** The champion's signal at the close (`champion_close/reversal_large_close`, 1x): total return +134.7% instead of +136.6%, Sharpe 0.48 as before, max drawdown
-54.3% as before (run 20261222-100827-c43052d4). No verdict depends on it: the finished studies were not rerun. Runs whose symbols have a correction get a new data hash, so `wf reproduce` reports
changed data for them.

**Also found, not corrected:** dividends missing from the vendor's list. Against Yahoo, 31 of 3,389 dividends of the core ETFs and 85 large stocks are missing: 17 of
RTX (filed under its old ticker, known), 11 before 2016-09, and three more. Inside the usual test years, RTX aside: SPY 2018-06-15 ($1.25, about 46 bps once, so SPY's return is slightly understated) and SBUX 2018-11-14.

Script: `scripts/2026-12-22-daily-close-fixes.py` (`collect`, 2,900 calls; `build`). *Added 2026-12-23:* `build` can't be repeated: its Yahoo source was removed and the stored Yahoo prices were deleted. The corrections stay.
