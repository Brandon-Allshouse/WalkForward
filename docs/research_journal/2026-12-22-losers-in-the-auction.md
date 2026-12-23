# 2026-12-22: yesterday's weakest funds, bought and sold in the opening auction

**Question.** Holding the three weakest of 16 sector and industry funds from open to open earned 10% a year beyond their average before costs (t 3.25), and the spread took all of it (2026-12-22-yesterdays-losers). An order for the opening auction pays no spread. Is anything left at real auction prices?

## Pre-registration (written 2026-12-22 16:15:18 ET, before any auction price of these trades was compared with a return)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 81 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**The rule is unchanged.** Signals at the close, orders before the next open, one session.

**Prices.** The official opening auction of each fund's listing exchange (Alpaca, consolidated, 2018-05-01 to 2026-06-18), for purchases and sales, instead of the first trade of the day. Closes and dividends as before. Without an auction print the trade is done at the
day's open and pays the measured half-spread.

**Charge a side** as in 2026-12-22-opening-auction-cost, without its part A because the real price is used: B, impact, 10 bps x the square root of the order as a percentage of that auction's dollars, plus C, half a cent as a share of the price. For an account of
**$1,000** (primary) and of $10,000. 2x doubles both.

**Passes with**, at $1,000: intercept against the funds' average and SPY with t >= 2 at 1x, above zero at 2x, and above zero at 1x in both halves (to 2022-05-31, after). A Sharpe above SPY's is reported, not required: the rule is meant as an addition.
Information: $10,000; the same with the 19 country funds (4 weakest).

**Known when written.** The rule's returns at official daily opens since 2016 (t 3.26 before costs). So this tests the price and the cost, not the effect. The earlier study found auction prices of stocks fair on average.
**Not covered:** whether every auction order fills. On 2026-12-17 the paper account expired 8 of 10 such orders, six of them inside their limits.

**Trials logged:** two (16 funds; countries). **Expected.** Even odds.

## Results (2026-12-22): real at auction prices, but fails after the registered charge

| 16 funds, 2018-05 to 2026-06 | Before costs (t) | Charge a side | After, 1x (t) / 2x | Sharpe, SPY |
|---|---|---|---|---|
| **$1,000 account** | **+13.8% (3.07)** | 2.3 bps | +4.7% (1.06) / -4.3% | 0.81, 0.84 |
| to May 2022 / after | +19.9% (3.01) / +8.0% (1.33) | 2.6 / 2.1 | +9.9% (1.50) / -0.2% (-0.02) | 0.86, 0.70 / 0.76, 1.04 |
| *$10,000 account* | +13.8% | 5.6 bps | -8.3% (-1.84) / -30.3% | 0.33, 0.84 |
| *19 countries, $1,000* | +1.8% (0.71) | 7.9 bps | -29.4% / -60.6% | -0.83, 0.84 |

- **The prices are real.** The official auction was on average 0.13 bps from the day's open used before (1.4 bps absolute), and hardly any auction is missing.
- **The charge decides, and it is a formula.** Most of it is impact, 10 bps x the square root of the order's share of the auction. These opening auctions are small (median $2.1 million), so $10,000 is already expensive by that formula. What a $333 order really costs
  there isn't known; simulated paper fills can't show it.
- **The effect has weakened:** +8.0% a year since June 2022, not significant.
- Country funds: nothing since 2018 at real prices, unlike at daily opens since 2006.

**Before the run:** the made-up-data check caught a wrong split factor; corrected before any result.

**Next:** the rebound happens in the first half hour (2026-12-22-yesterdays-losers). Holding only that long keeps the gain and drops most of the day's risk. Registered as 2026-12-22-first-half-hour.

Run: 20261222-211639-c49cfb2c. Two trials; the registry counts 27,252.
