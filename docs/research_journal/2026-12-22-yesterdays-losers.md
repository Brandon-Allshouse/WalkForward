# 2026-12-22: yesterday's weakest sector funds, on years and funds not used yet

**Question.** Buying the three weakest of 16 sector and industry funds at the next open and holding a session earned 7% and 13% a year beyond their average before costs (rule 3 of 2026-12-22-frequent-etf-rules), but costs took it. Is the effect real, and what may a trade cost?

## Pre-registration (written 2026-12-22 16:02:12 ET, before any number below was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 3 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

The rule is unchanged: the weakest by the session's total return, equal weights, next open to the open after. Judged *before costs*, because the question is whether there is anything; intercept against the funds' average and SPY.

- **A. Unseen years.** The nine sector funds alone, 1999-01-04 to 2006-06-30, the three weakest.
- **B. Unseen funds.** 19 country funds, 2006-07-03 to 2026-06-18, the four weakest.
- **C. Unseen funds.** The broad US funds DIA, QQQ, IWM, MDY and SPY, 2006-07-03 to 2026-06-18, the weakest one.

**Real** if at least two of three have t >= 2 and all three are above zero. Then the spreads of the 16 funds at the open are measured from past quotes and the original rule is judged again at those costs. If not: closed.
Information: the largest cost a side at which each still breaks even.

**Known when written.** The first study. In 1999-2006 opening prices of these funds were less reliable (thin trading), which can flatter a reversal: a stale or odd open is bought cheap. A pass in A alone means little.

**Trials logged:** three. **Expected.** One in four that it is real.

## Results (2026-12-22): the effect is real before costs; costs still decide

| | Beyond the funds' average and SPY, before costs (t) | Breaks even at, a side |
|---|---|---|
| **A. Nine sectors, 1999 to June 2006** | +9.9% a year (**2.95**) | 2.9 bps |
| **B. 19 countries, 2006-2026** | +4.9% (**2.78**) | 1.2 bps |
| **C. Five broad US funds, 2006-2026** | +1.3% (0.79) | 0.3 bps |

Two of three above t 2, all above zero: **real by the rule set above**. At the *assumed* costs (2 bps, countries 5) the rule still loses in B and C and is not significant in A (t 0.93).

**Can the price be had?** (diagnostic, nine sectors, 2016-05 to 2026-06, minute bars): bought at the official open +3.4% a year (t 1.34), at 09:31 +3.7% (1.43), at 09:35 +3.1% (1.23), at 10:00 +1.1% (0.45), at noon +0.5% (0.23).
- So it is no artefact of opening prints, and the rebound is over within about half an hour.
- In the large sector funds alone it is not significant since 2016. The +13% since 2016 in the first study came mostly from the industry funds, whose spreads are wider.

**Next, as registered:** spreads of the 16 funds just after the open, from past quotes (`2026-12-22-yesterdays-losers-spreads.py`), then the original rule at those costs. Until then this is a lead, not a strategy.

Run: 20261222-210215-4c127fa7. Three trials; the registry counts 27,236.

## The original rule at measured spreads (2026-12-22): falsified as a strategy that pays the spread

Quotes of 09:30:30 to 09:32 on 42 sessions, 2016 to 2026, 672 windows. Half-spread a side, bps: XLP, XLE, XLI, XLK, XLV, XLU 1.0-1.2; XLB, XLF, XLY 1.5-1.8; GDX 2.0; SMH 2.6; KRE, XBI, XOP 3.3-3.4; XRT 6.9; XHB 7.4; mean 2.5.

| 16 funds, the three weakest | Before costs (t) | After costs 1x (t) | 2x | Sharpe, SPY |
|---|---|---|---|---|
| 2006-07 to 2015 | +7.2% (1.47) | -3.6% (-0.75) | -14.5% | 0.24, 0.44 |
| 2016 to 2026-06 | +13.0% (3.26) | +2.5% (0.64) | -7.9% | 0.77, 0.88 |
| all | +10.2% (**3.25**) | -0.5% (-0.16) | -11.1% | 0.50, 0.65 |

Spreads before 2016 are not measured; the same ones were charged. The rebound is there and the spread takes all of it, at nearly 400 fund trades a year.

**Open question:** the prices are official opens. An order in the opening auction gets that price without paying a spread. Whether such orders fill, and at the price used here, decides whether anything is left; to be registered separately.

Run: 20261222-211342-6f4c6773. Two trials; the registry counts 27,250.
