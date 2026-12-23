# 2026-12-22: buying index funds after a weak close

**Question.** Index funds that close near the low of their day tend to bounce over the next days ("internal bar strength", IBS). Does buying SPY, QQQ and IWM then, at the close, beat holding SPY?

## Pre-registration (written 2026-12-22 14:35:08 ET, run at 14:35:33, before any IBS value or return was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 25 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Known when written.** The pattern is widely published (from about 2010 on, mostly on data before that), so all of the main sample is after publication. A close relative, RSI(2) on the core ETFs,
was one of the first baselines here: Sharpe 0.20 over 2016-2026 and 0.01 walk-forward, bought at the *next open* and with higher assumed costs. No IBS rule was ever run here.

**Signal.** 15 minutes before the close: IBS = (last price - low of the day) / (high - low), from regular-session minute bars up to that minute. The day's own close is not used.

**Trade.** One third of the capital for each of SPY, QQQ, IWM. Not held and IBS below 0.2: buy at that day's close. Held: sell at the first close with IBS above 0.8, or at the fifth close after the purchase. Otherwise cash, without interest.
The standard published thresholds; no other values are tried.

**Sample.** 2016-05-02 to 2026-06-18, daily bars with dividends. **Costs:** 1 bp a side (measured round trips in these funds: 1.0 to 1.7 bps), 2 bps at 2x.

**Rules, all must hold:**
1. Sharpe above SPY's with a paired t >= 2 at 1x;
2. Sharpe above SPY's at 2x;
3. mean above zero at 1x in 2016-2020 and in 2021-2026;
4. it is timing and not just being in the market: intercept against holding the same three funds above zero, Newey-West t >= 2.

Rule 4 alone would be a lead (something to combine with SPY), not a pass.

**Information, logged as trials:** each fund alone; and 2007-09 to 2016-04 from public daily bars, where the signal has to use the close itself (slightly flattering).

**Expected.** Failure of rule 1: in cash about two days of three, it gives up most of a bull market. Rule 4 is open.

## Results (2026-12-22): falsified (rules 1, 2 and 4)

| | Sharpe 1x / 2x | SPY | Paired t | A year | Time invested | A held day / any day, bps | Intercept a year (t) | Beta | Max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| **Primary** | 0.63 / 0.58 | 0.89 | -1.07 | +7.7% | 32% | 10.2 / 6.8 | +0.3% (0.11) | 0.43 | -19% |
| *SPY alone* | 0.69 / 0.65 | 0.89 | -0.74 | +8.2% | 31% | 11.1 / 6.3 | +1.3% (0.51) | 0.43 | -15% |
| *QQQ alone* | 0.93 / 0.89 | 0.89 | 0.17 | +14.0% | 30% | 19.0 / 8.9 | +3.9% (1.24) | 0.45 | -17% |
| *IWM alone* | 0.07 / 0.03 | 0.89 | -2.89 | +1.0% | 35% | 1.8 / 5.3 | -4.2% (-1.26) | 0.39 | -32% |
| *2007-09 to 2016-04* | 0.77 / 0.73 | 0.38 | 1.51 | +10.9% | 32% | 14.1 / 4.0 | +6.4% (1.94) | 0.45 | -27% |

2016-2020 +8.8% a year, 2021-2026 +6.8% (rule 3 holds). "A year" is the mean daily return times 252.

- **What it earns is market exposure.** Invested a third of the time with a beta of 0.43, it earns what that beta pays and nothing measurable on top.
- **The older sample looks much better** (intercept 6.4% a year, t 1.94), partly because its signal uses the close itself. That fits an effect that was published and then faded; it isn't proof of it.
- **QQQ alone is not a lead:** the best of three funds, intercept t 1.24.
- **Checked by hand:** two SPY purchases recomputed from the minute and daily bars.

Run: 20261222-193533-6f78d61f. Five trials; the registry counts 27,128.
