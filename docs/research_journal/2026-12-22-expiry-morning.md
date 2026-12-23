# 2026-12-22: SPY over the night before the monthly option settlement

**Status: falsified.** Rules committed (43114ff) before the run.

**Question.** Monthly S&P 500 options settle at the opening prices of the third Friday. Does SPY still rise in the night before, by more than it costs to trade, also in the years after the paper that found it?

**Reason.** Someone has to act at a known time: market makers adjust their hedges before the settlement price is set, in thin overnight trading. It is a share trade, held for one night, 12 times a year, and SPY is the cheapest thing to trade.

## Pre-registration (written 2026-12-22 19:59 ET; only dates and the spread of the *other* nights were counted)

**Known when written.** Baltussen, Terstegge and Whelan, "The Derivative Payoff Bias" (2024), sample 2003-2021: prices rise from Thursday's close to the third Friday's open and fall back by about noon. The sizes, +18 bps from close to open with t 3.5, were read from parts of the paper by a helper; I saw only search summaries.
Newspapers reported the finding in September 2023, so it may be gone. Our own "option week" (2026-12-22-ten-odd-ideas, rule 6) held SPY the whole week and failed; that result includes these nights.
**So a good result on 2003-2021 would only repeat what is published.** The new evidence is 2022 onwards, QQQ and IWM.

**Rule, one version.** Buy at the last close before the month's third Friday, sell in that Friday's opening auction. If the Friday is a holiday, the settlement is the session before, and the trade moves with it. Known a year ahead.
- *SPY* is the test. *QQQ and IWM*, the same nights, are the replication (their index options settle the same morning).
- Daily prices from Yahoo, dividends included. End 2026-06-18, so June 2026's night (settled that day because of the holiday on the 19th) is left out: the script sees no third Friday by then and counts it among the 5,622 other nights.
- **Costs:** 1 bp a side, assumed: SPY's quoted spread is about 0.3 to 0.5 bps a side, and auctions have none. 2x: 2 bps a side.

**Passes if all hold for SPY** (whole = 2003-01 to 2026-05):
1. mean net return a night above zero with t >= 2.5 at 1x (Newey-West on the traded nights);
2. above zero at 2x;
3. before costs, above all other nights, t >= 2;
4. above the nights into all other Fridays, t >= 2;
5. fresh years (from 2022): net above zero, and above the other nights;
6. QQQ and IWM: net above zero, whole and fresh.

Otherwise falsified. **A pass is a lead, not a winner:** 12 nights at 16 bps are about 2% a year, so it can't beat SPY alone; it would be an addition for idle cash. The registry's check list shows these six only, and the Sharpe of the rule next to the fund's is reported.

**Counted**

| | Nights | Spread of other nights | t 2.5 reached at | Found four times in five |
|---|---|---|---|---|
| SPY, whole | 281 | 70 bps | 10.4 bps | 13.9 bps |
| SPY, fresh | 53 | 67 bps | 23.0 | 30.8 |
| QQQ, whole / fresh | 281 / 53 | 78 / 88 | 11.6 / 30.1 | 15.5 / 40.2 |
| IWM, whole / fresh | 281 / 53 | 82 / 89 | 12.3 / 30.5 | 16.4 / 40.8 |

**The fresh years can't prove anything alone:** with 18 bps still there, their t would be about 2 before costs and 1.7 after. Condition 5 only asks for the sign, which luck alone meets nearly half of the time.

**Expected.** Conditions 1 to 3 are likely if the paper is right, 5 and 6 are the hurdle. About one in four to pass.

**Weaknesses**
- Yahoo's opening prices before about 2008 are the first trade, not always the auction.
- SPY opens at 09:30, but the settlement uses each stock's own opening price, some of them minutes later. Part of the published move may come after SPY's open.
- Options that settle on Friday afternoon have grown strongly, so the morning settlement matters less today.
- The trade carries one night of full market risk; the worst night is reported.
- On paper it needs an order at Thursday's close and one in Friday's opening auction. On 2026-12-17 the paper account expired most opening-auction orders.

**Trials logged:** three.

From the main checkout: `uv run --no-sync python docs/research_journal/scripts/2026-12-22-expiry-morning.py study`

Sources: [The Derivative Payoff Bias](https://www.aeaweb.org/conference/2025/program/paper/N7rsBN2N), [press report of September 2023](https://www.advisorperspectives.com/articles/2023/09/28/sandp-500-options-quirk-mints-billions-stirring-manipulation-talk) (both as search summaries).

## Results (2026-12-22 20:34 ET)

Bps a night; t in brackets.

| | Nights | Before costs | Net, 1x | Net, 2x | Beyond other nights | Beyond other Fridays |
|---|---|---|---|---|---|---|
| **SPY, whole** | 281 | +13.2 | +11.2 (2.27) | +9.2 | +10.4 (2.45) | +12.9 (2.70) |
| SPY, 2003-2021 | 228 | +16.6 | +14.6 (2.55) | +12.6 | +13.8 (2.78) | +16.7 (3.00) |
| **SPY, from 2022** | 53 | -1.4 | **-3.4 (-0.79)** | -5.4 | -4.2 (-0.60) | -3.5 (-0.43) |
| QQQ, whole / from 2022 | 281 / 53 | +12.6 / +0.4 | +10.6 (2.38) / -1.6 (-0.31) | +8.6 / -3.6 | +8.0 (1.76) / -3.7 (-0.39) | +12.5 (2.41) / +1.4 (0.13) |
| IWM, whole / from 2022 | 281 / 53 | +14.7 / -1.0 | +12.7 (1.93) / -3.0 (-0.59) | +10.7 / -5.0 | +10.0 (1.68) / -5.2 (-0.53) | +12.5 (1.92) / -4.1 (-0.36) |

**Falsified:** conditions 5 (fresh years) and 6 (the other funds) fail clearly, and 1 narrowly (t 2.27, needs 2.5); 2, 3 and 4 hold.
*Condition 1 hangs on a setting that the rules above didn't state:* the shared t value allows for 10 lags, here ten months, as coded before the run. An audit found t 2.5 to 2.7 with 0 to 5 lags, enough to pass. The verdict rests on conditions 5 and 6.

- **The published effect is in our data** for 2003-2021, close to the paper's size.
- **No sign of it since 2022**, in any of the three funds. 53 nights can't prove that it is gone, but nothing supports trading it.
- Over the whole period SPY's rule has a Sharpe of 0.55, SPY itself 0.68.

Run: 20261223-013415-e8653886. 3 trials; the registry counts 27,338.
