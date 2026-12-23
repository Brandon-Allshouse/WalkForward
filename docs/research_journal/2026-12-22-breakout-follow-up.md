# 2026-12-22: the intraday breakout on other funds, and on top of SPY

**Question.** The rule of 2026-12-22-nasdaq-breakout earned 3.4% a year beyond QQQ's own daytime return (t 2.53). Does it work on index funds it was not run on here, and does it improve a SPY position?

## Pre-registration (written 2026-12-22 15:32:38 ET, before any number below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 40 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Known when written.** All results of the first study. The paper it comes from used SPY itself up to early 2024, so SPY is not new evidence; IWM and DIA are, though they move with QQQ.

**A. Other funds.** The same rule, unchanged, long only, 1 bp a side, on IWM and DIA (SPY for information), 2016-05-02 to 2026-06-18. The average of IWM and DIA passes with an intercept against their own open-to-close returns above
zero, Newey-West t >= 1.65 (one direction), above zero at 2x.

**B. On top of SPY.** Own SPY, always, also at night. While the QQQ rule is on, own the three-times Nasdaq fund instead (sell SPY, buy it, and back; same model and costs: 1 bp and 2 bps a side), out of it by the close.
Passes with a Sharpe above SPY's with paired t >= 2 at 1x, above it at 2x, and above it in 2016-2020 and in 2021-2026. *Not blind:* its parts are known.
Information: the same with QQQ instead of the three-times fund.

**Verdict.** A and B: a candidate for paper, once the real cost of the three-times fund at these minutes is measured from quotes (to be done after today's close) and is no more than assumed. Only one of them: a lead.

**Trials logged:** six (average, IWM, DIA, SPY, B, B with QQQ). **Expected.** A about even odds; B fails on t.

## Results (2026-12-22): both parts fail; the idea is closed

**A. Other funds: the rule loses.**

| | IWM | DIA | **Average of the two** | *SPY* |
|---|---|---|---|---|
| Gross / net a traded day, bps | -2.5 / -5.4 | 1.4 / -1.5 | -0.4 / -2.5 | 4.8 / 2.0 |
| Beyond the fund's own day, a year (t) | -4.2% (-2.46) | -1.7% (-1.55) | **-2.9% (-2.73)** | +1.1% (1.17) |
| Sharpe | -0.77 | -0.29 | -0.69 | 0.42 |

**B. On top of SPY: more return, not more for the risk.**

| | Sharpe 1x / 2x | SPY | Paired t | Mean a year (SPY 15.9%) | Deepest fall (SPY -34%) |
|---|---|---|---|---|---|
| **Three-times fund during breakouts** | 0.98 / 0.71 | 0.89 | 0.58 | 24.1% | -37% |
| *QQQ during breakouts* | 0.74 / 0.50 | 0.89 | -4.23 | 13.5% | -35% |

2016-2020 it is below SPY (0.78 against 0.87), 2021-2026 above (1.16 against 0.92).

- An intraday habit of the market would show in small caps or the Dow as well. It doesn't, so QQQ's t of 2.5 is best read as luck or as that decade's technology rise.
- The real cost of TQQQ is no longer worth measuring for this.
- **Checked by hand:** the first study's trades of 2018-02-14 and 2023-10-06, from raw minute bars: same times, same returns to 0.01 bps.

Run: 20261222-203318-7f8a342a. Six trials; the registry counts 27,176.
