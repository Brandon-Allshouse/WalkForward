# 2026-12-22: holding a bitcoin ETF only overnight

**Question.** Bitcoin is said to earn its return outside US trading hours. Does owning a bitcoin ETF from each close to the next open beat SPY, and beat owning the ETF all the time?

## Pre-registration (written 2026-12-22 15:31:12 ET, before any return of these funds was computed here)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 26 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Known when written.** Press reports: IBIT about +200% overnight against +40% held since January 2024, before costs; bitcoin 2018-2023 +9.3 bps a night and -2.9 in US hours. A 2026 paper finds no significant session rule.
A fund selling exactly this started in April 2026. So the idea was chosen because it worked in these very years: only a wide margin would mean something. The owner allowed bitcoin ETFs for tests and paper on 2026-12-22.

**Rule.** Buy at every close, sell at the next open, all capital. BITO (futures) from 2021-10-20 until IBIT (spot) starts in 2024-01, IBIT after. Daily opens and closes with dividends (Yahoo), to 2026-06-18.
**Costs:** 2 bps a side, not measured; 2x: 4. Two trades a day.

**Passes if all hold:** (1) mean net return above zero with Newey-West t >= 2; (2) above zero at 2x; (3) Sharpe above SPY's with paired t >= 2; (4) nights beat days (open to close), net of the same costs, in the BITO part and in the
IBIT part; (5) the ether fund ETHA (from 2024-07) has a positive net mean too.

**Trials logged:** two (the rule, ETHA). **Expected.** Fails (3): under five years can only detect a Sharpe difference near 1.

## Results (2026-12-22): falsified (rules 1 and 3)

| | Nights | Gross / net bps a night | Net t | Days, net | Sharpe | ETF held | SPY | Paired t | Deepest fall | Total | ETF held |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **BITO, then IBIT** | 1,169 | 14.5 / 10.5 | 1.45 | -14.0 | 0.62 | 0.20 | 0.78 | -0.28 | -58% | +124% | -17% |
| BITO, 2021-10 to 2024-01 | 559 | 8.5 / 4.5 | 0.38 | -13.8 | 0.24 | -0.06 | 0.30 | -0.07 | -58% | +1% | -38% |
| IBIT, from 2024-01 | 610 | 20.0 / 16.0 | 1.83 | -14.2 | 1.06 | 0.49 | 1.32 | -0.33 | -31% | +121% | +34% |
| *ETHA, from 2024-07* | 478 | 17.6 / 13.6 | 0.88 | -25.8 | 0.60 | -0.15 | 1.07 | -0.55 | -46% | +39% | -51% |

Nights beat days in every part: better than owning these funds all day, still worse than SPY for the risk. One night lost 20%. The reported gains are gross and mostly IBIT's.

Run: 20261222-203138-db4831e2. Two trials; the registry then counted 27,167.
