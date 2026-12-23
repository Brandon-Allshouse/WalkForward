# 2026-12-22: three weekly rules for how much of the market to hold

**Question.** Does deciding once a week how much of the US market to own, from its volatility or its trend, beat simply holding it?

## Pre-registration (written 2026-12-22 14:39:01 ET, run at 14:39:38, before any of these rules was computed here)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 37 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Known when written.** Published: volatility scaling raises the market's Sharpe from about 0.40 to 0.48-0.51 since 1927 (Harvey et al. 2018), disputed out of sample (Cederburg et al. 2020: p = 0.30); 200-day trend rules give much
smaller drawdowns, called "highly overstated" as timing (Zakamulin 2014); with 2x leverage above the 200-day average 0.51 against 0.30, 1928-2015, without switching costs (Gayed and Bilello). So the long sample is where these rules
were found: it can reject them but not prove them. In this project both signals were only used as gates on other strategies (2026-12-18-regime-filters).

**Data.** *Long:* Kenneth French's daily US market and T-bill returns (free library, CRSP), 1926-07 to the research cutoff. *SPY:* adjusted closes 1999-11 to 2025-12 (`data/options/eod_public`), the same T-bills.

**Timing.** Decide at the last close of each week, trade at the next session's close; the new weight earns from the session after that. The rest is in T-bills. Costs 4 bps of the traded amount (2x: 8), several times the measured cost of SPY.

**Rules, one version each, no other values tried:**
1. *Volatility:* weight = 10% / annualised volatility, at most 1; volatility from exponentially weighted squared daily returns, half-life 20 sessions.
2. *Trend:* all in the market if its total-return index is above its 200-session average, else all in T-bills.
3. *Trend at 2x (aggressive experiment):* rule 2's signal, but twice the daily market return less the T-bill return and 1% a year (a model of a leveraged fund, not checked against a real one).

All start after 200 sessions. Returns are compared in excess of T-bills.

**Verdicts, for each rule:**
- **Beats the market:** Sharpe above the market's with a paired t >= 2 at 1x in the long sample, above it at 2x, above it on SPY, and above it after publication (volatility from 2017, trend from 2007, 2x from 2015-11; long data).
  Rule 3 must also have at least rule 2's Sharpe: more return alone is only leverage.
- **Only lowers risk** (rules 1 and 2): maximum drawdown at least 10 points smaller than a constant mix with the same average weight, on both datasets, and a Sharpe not below the market's on both. Useful for sizing, not a winner.
- Otherwise falsified.

**What it can detect.** Over 99 years a Sharpe difference of about 0.15 (volatility) or 0.22 (trend); since publication only 0.5 or more, so there only the sign is asked.

**Trials logged:** six (three rules, two datasets).

**Expected.** None beats the market; the first two may lower risk.

## Results (2026-12-22): none beats the market; volatility and trend pass as "only lowers risk"

| | Sharpe 1x / 2x | Market | Paired t | A year (market) | Max drawdown | Same average weight, constant | Market | Average weight |
|---|---|---|---|---|---|---|---|---|
| **Volatility, 1927-2026** | 0.54 / 0.54 | 0.45 | 1.96 | 8.3% (9.8%) | -49% | -74% | -84% | 0.77 |
| on SPY, 2000-2025 | 0.44 / 0.44 | 0.41 | 0.39 | 6.0% (8.1%) | -25% | -41% | -55% | 0.69 |
| *since 2017* | 0.65 / 0.64 | 0.72 | -0.51 | 9.2% (15.4%) | -18% | -25% | -34% | 0.69 |
| **Trend, 1927-2026** | 0.58 / 0.57 | 0.45 | 1.52 | 9.4% (9.8%) | -37% | -72% | -84% | 0.73 |
| on SPY, 2000-2025 | 0.54 / 0.53 | 0.41 | 0.76 | 7.5% (8.1%) | -24% | -43% | -55% | 0.73 |
| *since 2007* | 0.63 / 0.62 | 0.55 | 0.40 | 9.0% (11.2%) | -21% | -44% | -55% | 0.77 |
| **Trend at 2x, 1927-2026** | 0.55 / 0.54 | 0.45 | 1.19 | 13.8% (9.8%) | -69% | -72% | -84% | 0.73 |
| on SPY, 2000-2025 | 0.52 / 0.51 | 0.41 | 0.61 | 11.5% (8.1%) | -44% | -43% | -55% | 0.73 |
| *since 2015-11* | 0.78 / 0.78 | 0.72 | 0.25 | 20.1% (14.8%) | -38% | -28% | -34% | 0.81 |

Compound returns after costs, before taxes.

- **Volatility:** misses t >= 2 by a little (1.96) in the sample where it was found, and since publication it is *below* the market. Falsified as a winner.
- **Trend:** above the market in every row, never close to significant. It gives up 0.4 to 2.2 points a year and roughly halves the worst fall.
- **Trend at 2x:** higher return through leverage; its Sharpe is below that of plain trend, so it fails its extra condition too. Worst day -35% in the long sample (October 1987), -13% on SPY.
- **"Only lowers risk" passes for both** on the written rule. It is a way to size a market position, not an edge: the return is lower than simply holding.
- **Checked by hand:** twelve trend switches of 2007-2022 against SPY's closes: each decided at a Friday close, with the right side of the average, earning two sessions later.

**Weaknesses.** Drawdowns rest on a handful of crashes. Yearly figures count 252 sessions a year; before 1952 there were more, so the long sample's yearly returns read about 0.4 points too low, rule and market alike. The long sample's market index could not be bought before index funds. Until 1952 the exchange also opened on Saturdays; there the week still ends on Friday here.
The 2x fund is a model.

Run: 20261222-193938-4337a2c1. Six trials; the registry counts 27,134.
