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

## Added on 2027-01-01: the trend rule against a constant mix

Arithmetic on this study's stored daily results: no new rule, run or trial. Everything above, the label "only lowers risk" and the verdict stay as they are. *(m)* measured by this study, *(d)* derived now from its stored series, *(j)* judged.
*Mix* = SPY and Treasury bills at a constant share of 73% SPY, the rule's own average. That share is known only afterwards, but the one known before 2000 (72%) or 2010 (71%) gives nearly the same mix (6.7% and 10.5% a year) *(d)*.

**In one sentence:** since 1927 the 200-day rule fell less than a constant mix of stocks and bills in most large falls (13 of 16), but from 2010 to 2025 it earned less (8.9% against 10.8% a year before tax) with a similar worst fall (24% and 25%), and neither difference in gain can be told from chance.

Each cell: rule / mix / SPY.

| Period | Gain a year before tax | After tax, 12% income / 0% long-term | After tax, 24% / 15% | Worst fall, before tax |
|---|---|---|---|---|
| 2000 to 2025 | 7.5 / 6.8 / 8.1% | 7.5 / 6.7 / 8.1% | 6.5 / 6.0 / 7.3% | 24 / 43 / 55% |
| 2010 to 2025 | 8.9 / 10.8 / 14.1% | not calculated | 7.7 / 9.7 / 12.9% | 24 / 25 / 34% |
| 1927 to 2026, US market in SPY's place | 9.4 / 8.2 / 9.8% | not calculated | not calculated | 37 / 72 / 84% |

*(m)*: the first and third row before tax, without the mix's gains. *(d)*: everything else. After costs of 4 bps a side. The first row runs from 2000-08-22 to 2025-12-12, because the average needs 200 sessions first. The mix is reset daily without costs before tax, yearly after tax; reset yearly with costs it gains the same 6.8%.

- **The gain since 2000 rests on two slumps** *(d)*. Without 2000-03 and late 2007-09 the rule gained 8.5% a year, the mix 10.6% (the remaining years joined, so rough). The lead over the mix is 0.4 points a year on average, give or take 2.4; from 2010 to 2025 the deficit is 1.8, give or take 2.4. That period was also picked afterwards and holds no slump like those two.
- **The start flatters the rule** *(d)*. Its record on SPY begins five months after the high of March 2000. On the whole US market it fell 22% from that high to the bottom of 2002, not 6% as on SPY from the later start (mix 36%). From that high to June 2026 it gained 7.2% a year, the mix 7.0%.
- **The worst fall is uncertain too** *(d)*: 2000 to 2025 it was 19 points smaller than the mix's, give or take 11; in 7 to 15% of redrawn records the rule had no advantage.
- **All 16 falls over 20% since 1927** *(d)*: on average 8.9 points smaller than the mix's (error 2.6). This is the sample in which the rule was found. The ten since 1970: 7.1 points (error 3.1); without 2000 and 2007 4.8 (error 3.2), smaller in 5 of 8, so not clear. In 1987, 1998 and 2018 the rule fell 3 to 5 points more than the mix.
- **At the same swings instead of the same share** *(d)*: 7.5% a year against 5.9% for that mix, 2000 to 2025. This lead could be luck (t 0.76 *(m)*).
- **Years behind** *(d)*: from 2001 to 2025 the rule was behind SPY in 16 of 25 years and behind the mix in 12. From 2009 to 2025 it stayed behind both. Of 42 exits 33 were false: stocks did better than bills while it was out.
- **Tax** *(d)*: a simulated account, US federal tax only, with losses set off, wash sales, dividends of 1.8% a year (assumed) and everything sold at the end. State tax and the fee of a bill fund are left out. The period decides which is ahead, not the tax.
- **A stricter test can't be run now** *(j)*: it would need falls in ten or more other countries over 50 years, which the project doesn't have. Even then a simulation showed a strong effect on the deepest fall in only 47% of cases (12 countries) *(d)*.
- **For the rule:** few long slumps came after 2010, and there it helps. To fall only 24% from 2000 to 2025 a mix could have held just 40% SPY, for 4.8% a year *(d)*.

**Data.** The years before 2000, the US market to 2026 and all bill rates come from [Kenneth French's library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), the file stored for this study; SPY from the stored closes named above. French's data may be used "as academics would, to produce summary statistics, charts, and figures", and may not be passed on; trading rules aren't mentioned (the project's reading, not legal advice; [table of sources](../own_ideas_long_holds.md#the-calm-core-on-long-history)). Most of that time an index could not be bought.

**Checked** on 2027-01-01 by a second program from the stored prices: signal, timing, dividends, bill interest, falls and tax of the 200-day rule. **Not recomputed:** the 47%, and the other rules the source compares (volatility switch, trend on five funds, risk parity, month-end switch), which are left out here.
