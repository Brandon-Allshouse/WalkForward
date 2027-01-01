# Known rules, looked up again (2026-12-25)

**Question:** which published trading rules were measured again after their publication, and is one still good enough for a test here?

**Answer: none.** Over 90 rules were looked up by reading and arithmetic. No price from the project's data was used, nothing was tested or registered. This page lists what others found, so that nobody has to search again.

## In short

- **24 are repeats by their dates, 17 of them by [the project's rule](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24):** the same rule, measured only on days after it was published. The other 7 (rows 1 to 3 and 18 to 21, marked *) come from people who sell such strategies or funds, and the project's rule doesn't accept those. They are shown because all but one speak against the rule they test. Of the 17, four start in the year of publication (marked °), so 13 are beyond doubt. None of the 24 passes the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24).
- **For a buyer hardly anything is left.** What survives sits mostly in selling short, in small companies, or needs borrowed money. In the one large study with a figure for it, the stocks one would buy were 0.04% a month *behind* the market on average (170 known rules, since 2006, the largest stocks that make up 90% of the market's value: [Chen and Welch, July 2026](https://arxiv.org/pdf/2607.06502), table read). Their t-values look like pure chance (average -0.31), and the authors conclude that any lead of the bought stocks "is entirely due to luck". That is the best evidence on this page; the single rows are weaker.
- **Whether one of the 24 reaches the t of 3.9 that would be needed is mostly unknown: 17 give no t at all.** The other 7 are about zero or negative. Without the sellers' 7 it is 15 of 17 without a t. Those rows fail because the gain is too small or missing, not because of a t.
- **The three nearest** are below their need: the Nasdaq fund after a weak close, Treasuries at month end, companies with much research spending ([sums](#the-nearest-ones)).
- **"Repeat" is a trap word.** Most papers that check an old rule start right after the *old sample's* end, years before its publication. Only half of such figures is counted.

## How far to trust this

- **The evidence is thin.** 13 of the 24 (13 of the 17 that the project's rule accepts) come from one website, QuanterLab. It runs a platform for back-tests, and nobody has reviewed it. If its method has a fault, most of the first table falls. 7 come from people who sell strategies or funds; by the project's own rule such a source never earns the higher share, and here it only speaks against the rules. The other four: a blog, a website, a collection rebuilt by AI, and one working paper.
- They have no obvious reason to talk these rules down, and where a second source exists it mostly points the same way. That is a judgement.
- **A verdict here is about the figures found,** in the stocks and years named. It is not a proof that a rule never works. "Not judged" means that no usable figure was found.
- *Not read, because behind a wall:* NBER, SSRN, Springer, S&P Global, some university pages. About 25 more packages of the collection M weren't opened.

**Marks in the tables**

| Mark | Meaning |
|---|---|
| QL | QuanterLab: one unreviewed website that sells software. Mostly S&P 500 members of the day |
| W | Another blog or web page, not reviewed |
| S | The source sells strategies or funds |
| M | [Muravyev, "Does Empirical Finance Replicate?"](https://dmurav.com/replications), September 2026: rebuilt by AI, may contain errors, before costs |
| CW | Chen and Welch, working paper |
| C | Runs past the last day research may see. Only sums over all its years were read. Nothing here may be used to choose a rule for the holdout |
| * | A repeat by its dates, but not by the project's rule: the source sells such strategies. Would keep only half |
| ° | Starts in the year of publication, so perhaps a little too early |
| # | The project's own t, from six yearly values read off a chart. Rough |
| ? | The PDF text shifts the names of this table. Assigned by the paper's authors, who stand on the same lines as the figures (checked twice); the page itself wasn't seen |
| - | Not given, or not noted |

*True repeat* = the same signal, side, kind of security, time of buying and holding time, all counted days after the first publication ([rule](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), point 2). "No" usually means that the repeat starts before the publication. *A against B* = yearly return of the rule against simply holding, unless noted. Before costs unless noted.

## The nearest ones

*Kept* = half, or three quarters for a true repeat. *Need* = from the project's [map](ideas_entry_check.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate), costs included. *Share* = kept divided by need; 1.0 would pass.

| Idea (row) | Measured, buying | Kept | Need | Share | What stands against it |
|---|---|---|---|---|---|
| Nasdaq fund QQQ after a weak close (24) | 17.3 bps beyond a normal day | 13 | 16 | 0.8 (0.5 with half, as the repeat starts a little early) | The best of the three US funds, picked afterwards; the project's own test of the rule failed (`2026-12-22-weak-close-etfs`) |
| SPY, QQQ and IWM together (24) | 10.7 | 8 | 16 | 0.5 | Failed here |
| 28 country funds (24) | 11.0 | 8.3 | 22 | 0.4 | Refused before. The best single one, South Korea, had 24.4 (share about 0.8), also picked afterwards from 31; four more were ahead of QQQ |
| Treasuries at month end (7) | 39 bps a case, from a chart | 20; 29 if it counted as a repeat | 39 | 0.5; 0.74 | Same market and years as the project's own test, closed 2026-12-22. The source calls its result "not achievable in reality" |
| Companies with much research spending (48) | 4.0% a year ? | 3.0 | 3.9 (50 stocks) to 9.2 (20) | 0.3 to 0.8 | One of the best of 170, and allowing for that choice the paper itself puts it at zero; held for months, where [a test finds little](ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25) |
| Options dearer than the stock's own swings (67) | 4.2% a year | 2.1 | 3.9 (50 stocks) to 9.2 (20) | 0.2 to 0.5 | Starts before its publication; the paper puts it at zero too; needs option prices of every stock each month |
| High volume, small companies (25) | 58 bps in 10 sessions | 29 | above 49 | below 0.6 | Never tested here. Starts before the publication; the group trails SPY |
| High volume, large companies (25) | 25 bps in 20 sessions | 12.5 | above 26 | below 0.5 | Never tested here |
| Dips with the VIX above 20 (62) | about 20 bps beyond SPY in 5 sessions, the project's estimate | 10 | 28 or more | 0.35 | The VIX part was added later; all cases lie in a few weeks |
| Week before a dividend, companies that always raise it (23) | 17 bps | 8.5 | 28 or more | 0.3 | Refused before |

**What would reopen one:** for high volume, a table from 2002 on, large stocks, buying only. For research spending, one with a t and the number of stocks held. No other broad search is planned for repeats: publication seems to remove just what is needed, a strong buying side in stocks that can be traded here.

## Rules with a buying side, rows 1 to 24

| # | Rule | First published | Repeat | Its years | Buying side only | t | True repeat? | Verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | US stocks, half cheap, half past winners | Asness, Moskowitz, Pedersen, June 2013 | [AA](https://alphaarchitect.com/value-momentum-everywhere/) S C | July 2013 to July 2026 | -0.66% a year beyond the market's risk; 12.5% against 14.2% | -0.44 | Yes * | Behind |
| 2 | Its winners half alone | The same | AA S C | The same | 15.4% against 14.2% | - | Yes * | Too small |
| 3 | Its cheap half alone | The same | AA S C | The same | 9.2% against 14.2% | - | Yes * | Behind |
| 4 | Winners of 12 months, 20 large stocks | Jegadeesh and Titman 1993 | [QL](https://quanterlab.com/research/the-number-on-every-brokerage-screen-mostly-tells-you-where-the-market-is) | 2010 to 2025 | 11.2% against 10.0% for all stocks equally | - | Yes | Too small; since 2006 behind (4.9 against 7.5) |
| 5 | Near the 52-week high | George and Hwang 2004 | QL, same page | 2010 to 2025 | 9.2% against 10.0% | - | Yes | Behind |
| 6 | Turn of the month: last day and first three | Ariel 1987; McConnell and Xu 2008 | [QL](https://quanterlab.com/research/in-search-of-the-market-s-payday) C | 2012 to June 2026 | SPY 41% in all, a fifth always in SPY 43%; IWM -2% | - (beats 58% of random days) | Yes | No gain; failed here too |
| 7 | Treasuries over a month's last sessions | Hartley and Schwarz, Nov 2019 | [Valuelytica](https://valuelytica.substack.com/p/the-hidden-calendar-pattern-in-bonds) W | 2020 to 2025 | TLT about +4.7% a year | about 2.1 # | No: fund and days differ | Below the need, see above |
| 8 | Last half hour follows the first, funds | Gao and others 2018 | [García Arano](https://deadsignalslab.substack.com/p/replication-intraday-momentum-eight) W | After 2018 | IWM +0.08 bps a day, both sides; nothing in SPY, QQQ, DIA | about 0 | Yes | No gain; failed here too |
| 9 | After good earnings surprises, S&P 500 | Bernard and Thomas 1989; Livnat and Mendenhall 2006 | [QL](https://quanterlab.com/research/post-earnings-drift-decomposed-81-walks-a-predictability-spread-that-was-market-) | 2006 to 2025 | After costs behind the index in all 36 versions, by 8.7 points a year on average (75% of the money idle) | - | Yes ° | Behind; failed here too |
| 10 | Insiders' purchases, S&P 500, held a quarter | Lakonishok and Lee 2001 | [QL](https://quanterlab.com/research/insider-buying-strategy-tested-apart-investment-manipulation-protection) | April 2006 to March 2026 | 9.1% against 9.8%, after costs | - | Yes | Behind |
| 11 | Eight or nine good marks in the accounts, large stocks | Piotroski 2000 | [QL](https://quanterlab.com/research/does-the-piotroski-f-score-have-anything-to-find-among-large-caps) C | July 2000 to July 2026 | 9.8% against 10.9%, after costs. The 10.9 is an equal mix of the same companies, not SPY; SPY was lower over all 26 years and higher from 2010 on (sums over parts of the years were read here too) | - (15% chance to be better) | Yes ° | Behind |
| 12 | "Magic Formula" | Greenblatt 2005 | [QL](https://quanterlab.com/research/one-half-of-the-magic-formula-beat-the-whole-thing-greenblatt-s-two-ranks-tested) | 2006 to 2025 | 9.55% against 9.51%, after costs | about 0 | Yes | No gain |
| 13 | High gross profit | Novy-Marx 2013 | [QL](https://quanterlab.com/research/almost-nothing-in-common-the-same-return-gross-profitability-vs-roe-across-twent) | After 2013 | +0.28% a year | - ("not distinguishable from zero") | Yes | No gain |
| 14 | Fast, smooth climbers with a market switch | Clenow 2015 | [QL](https://quanterlab.com/research/clenow-s-stocks-on-the-move-tested-apart-ten-years-after-the-book) | 2015 to 2025 | 7.5% against SPY's 13.4%, after costs | - | Yes ° | Behind |
| 15 | Steady winners rather than jumpy ones | Da, Gurun, Warachka 2014 | [QL](https://quanterlab.com/research/the-frog-in-the-pan-says-keep-the-steady-climbers-in-the-s-p-500-it-works-the) | 2016 to 2025 | 9.1% against SPY's 14.7% (jumpy ones 14.1%), after costs | - | Yes | Reversed |
| 16 | SPY and long Treasuries, threefold | Forum post, Feb 2019 | [QL](https://quanterlab.com/research/hedgefundie-s-excellent-adventure-tested-apart) | After the post | Behind SPY; -64% in 2022 | - | Yes | Behind |
| 17 | Strongest of four funds, with a warning signal | Keller, July 2022 | [QL](https://quanterlab.com/research/the-crash-switch-worked-and-the-strategy-starved-anyway-keller-s-menu-tested) | 2023 to 2025 | "About zero a year" | - | Yes | No gain, but only three years |
| 18 | No lottery-like stocks | Bali, Cakici, Whitelaw 2011 | Rodeski and Vojtko S | 2023 to 2025 | -7.7% a year beyond the market's risk, after costs | -1.7 | Yes * | Behind, but only three years |
| 19 | Large stocks that move little with the market | Frazzini and Pedersen 2014 | The same S | 2023 to 2025 | -1.6% a year, likewise | -0.3 | Yes * | Behind, but only three years |
| 20 | Fallen by half, still solvent | Arendarski 2012 | The same S | 2023 to 2025 | -24.2% a year, likewise | -1.7 | Yes * | Behind, but only three years |
| 21 | Strong RSI, large stocks | Hill 2019 | The same S | 2023 to 2025 | -7.4% a year, likewise | -1.5 | Yes * | Behind, but only three years |
| 22 | The week before a dividend, high yield | Hartzmark and Solomon 2013 (whole month, all stocks) | [QL](https://quanterlab.com/research/dividend-capture-loses-the-week-before-the-ex-date-pays) | 2014 to 2025 | 26 bps a case against 18 in a normal week | below 1.4 | No: holding time differs | Too small |
| 23 | The same, companies that always raise it | The same | QL, same page | 2014 to 2025 | 37 bps against 20 | about 1.6, all years | No: the same | Below the need |
| 24 | 31 funds after a weak close, until the next close | Pagonidis 2013/14 | [quantstr.at](https://quantstr.at/quant-strategies/mean-reversion/) W C | Dec 2013 to Nov 2026 | 14.2 bps, 11.0 beyond a normal day; QQQ 24.8 / 17.3; SPY 12.6 / 7.1 | - | Yes ° | Below the need, see above |

Rows 4 to 6: prices without dividends. Rows 10 to 17: with dividends, renewed monthly to yearly. Row 9: on the money actually at work the picks did better than all announcements (14.6 against 9.9% a year); the gain a case against the market isn't shown. Rows 18 to 21: three years in which SPY gained 22.9% a year, after 5 bps a side; no link, because the only copy found is one of an SSRN paper.

## Rules with a buying side, rows 25 to 67

Nearly all start before their publication, so half is counted.

| # | Rule | First published | Repeat | Its years | Buying side only | t | True repeat? | Verdict |
|---|---|---|---|---|---|---|---|---|
| 25 | High trading volume | Gervais and others 2001 | [M](https://dmurav.com/replications) | 1997 to 2024 | Against normal volume: small 58 bps and medium 19 in 10 sessions; large 12, in 20 sessions 25 | 3.9; 2.4; 1.6, 2.5 | No | Below the need, see above |
| 26 | No lottery-like stocks | Bali and others 2011 | M | 2006 to 2024 | +0.33% a month beyond four factors, about +0.2 against the market | 3.7 | No | Too small; see also row 18 |
| 27 | Calm stocks (own risk) | Ang and others 2006 | M | 2001 to 2024 | 0.13% a month beyond three factors | 2.4 | No | Too small |
| 28 | Low market risk | 2014 | M | April 2012 to 2024 | 0.97% a month against 1.04 for the middle tenth | 1.0 | No | Behind |
| 29 | Winners of six months, large stocks | Jegadeesh and Titman 1993 | M | 1999 to 2024 | 1.17% a month against 0.82 | - | **Yes** | Below the need: three quarters are 3.2% a year, about 9 needed |
| 30 | Winners near lows of volume | 2000 | M | 1996 to 2024 | The volume part adds about 0 | - | No | No gain |
| 31 | Near the 52-week high | 2004 | M | 2002 to 2024 | 0.86% a month against 0.76 for the losers | 0.3 | No | No gain |
| 32 | Winners among small or young firms | 2006 | M | 2002 to 2019 | 1.18% a month, no yardstick given | 3.2; 2.0, both sides | No | Tiny companies only |
| 33 | Winning industries | 1999 | M | 2002 to 2024 | 0.95% a month, 0.23 beyond the losers | 1.5 | No | Weak |
| 34 | Sector funds, best 3 of 9 | - | quantstr.at W C | 2000 to Oct 2026 | 8.7% against 8.9% for all nine | - | No | Behind |
| 35 | Analysts who agree | 2002 | M | 2001 to 2024 | 1.01% a month, large 0.87 | 1.8; 0.9, both sides | No | No lead shown |
| 36 | Little growth of assets | 2008 | M | 2003 to 2024 | -0.19% a month; large +0.01 | about 0 | No | No gain |
| 37 | Customers' good news | 2008 | M | 2005 to 2024 | 0.11% a month | 0.6 | No | No gain shown |
| 38 | Rising research spending | 2004 | M | 2002 to 2024 | 0.07 to 0.08% a month | p 0.6 to 0.7 | No | No gain shown |
| 39 | Productive research | 2013 | M | 2008 to 2024 | -0.01% a month | -0.1 | No | No gain |
| 40 | Organisation capital | 2013 | M | 2009 to 2024 | 11.7% against 11.9% a year | -0.1 | No | No gain |
| 41 | Slow reaction to news | 2005 | M | 2002 to 2024 | 0.25 to 0.32% a month | 1.0 to 1.9 | No | Weak, small companies |
| 42 | Expected skewness | 2010 | M | not noted | 0.08% a month | 1.6 | No | Too small |
| 43 | Safest companies | 2008 | M | 2004 to 2024 | -1.4% a year | -1.6 | No | Reversed |
| 44 | "Sin" stocks | 2009 | M | 2007 to 2025 | -0.11% a month | -0.6 | No | Behind |
| 45 | Buying after high investor mood | 2012 | M | 2008 to 2023 | 0.07% a month | 0.9 | No | No gain shown |
| 46 | Buybacks | 1990s | Lee, Park, Pearson | 2007 to 2014 | 0.05% a month by size, 0.20 equally | p 0.6; 0.02 | No | Ends before 2015; small companies; failed here too |
| 47 | Spin-offs | 1993 | McConnell and others | 2001 to 2013 | +17% in 22 months | - | No | Not judged: ends before 2015 |
| 48 | Much research spending for the price | Chan, Lakonishok, Sougiannis 2001 | [CW](https://arxiv.org/pdf/2607.06502) | From 2006 | +0.33% a month beyond the market ? | - | **Yes** | Below the need, see above |
| 49 | Cash profit | 2016 | CW | From 2006 | +0.40 ? | - | No | Best of 170, and starts ten years before its paper |
| 50 | Operating profit before research | 2016 | CW | From 2006 | +0.26 ? | - | No | The same |
| 51 | Same month in earlier years | 2008 | CW | From 2006 | +0.21 ? | - | No | Too small; closed here |
| 52 | Firms that raise little money | 2006 | CW | From 2006 | +0.15 to 0.16 ? | - | No | Too small |
| 53 | Few new shares | 2008 | QL | 2006 to 2025 | 10.6% against 9.5% a year | - | No | Too small |
| 54 | Cheap against profits | Basu 1977 | QL | 2006 to 2025 | 10.8% against 9.5% a year | - | **Yes** | Too small |
| 55 | Cheap against book value | - | QL | 2006 to 2025 | 8.5%; yardstick unclear (7.5 to 9.5%) | - | No | No lead shown |
| 56 | High dividend yield | - | QL | 2006 to 2025 | 9.6% against 9.5% | - | No | No gain |
| 57 | Calmest 20 large stocks | 2007 | QL | 2006 to 2025 | 9.6% against 9.9% | - | No | Calmer, no gain |
| 58 | Lowest market risk, 20 stocks | - | QL | 2006 to 2025 | 3.2% against 7.5%, without dividends | - | No | Behind |
| 59 | In stocks only above the 200-day line | 2007 | QL | 2000 to 2025 | SPY 4.1% against 5.7%, without dividends | - | No | Milder falls, less money |
| 60 | US or foreign stocks, or bonds: the strongest | 2012 to 2014 | QL | 2008 to June 2026 | 9.3% against 10.2% | - | No | Behind |
| 61 | Short dips in a rising trend, RSI(2) | 2008 | QL | 2016 to 2025 | 3.5% against SPY's 12.9%, without dividends, after costs | - | No | Behind; failed here too |
| 62 | The same when the VIX is above 20 | - | QL | 2016 to 2025 | 7.1% against 12.9%; ahead in 2020 and 2022 | - | No | Below the need, see above |
| 63 | Holding only at night | - | QL | 2000 to 2026 | SPY 7.2% a year before costs, less than holding | - | No | Behind; failed here too |
| 64 | Dropped from the Nasdaq-100 | - | QL | Before and since 2016 | +18.7 points a year before 2016, -16.3 since | - | No | Reversed |
| 65 | What the stock pickers bought | - | QL | not noted | 10.4% against 10.2%; what they sold 11.8% | - | No | No gain |
| 66 | Four books' recipes: breakouts after quiet, trend templates, CAN SLIM, Triple Screen | - | QL | not noted | Behind the index in all four | - | No | Behind |
| 67 | Options dearer than the stock's own swings: buy the stocks whose price swung least in the last 30 days compared with what their options price in, sell the opposite, renew monthly | Bali and Hovakimian 2009 | CW | From 2006 | +0.35 ? | - | No | Below the need, see above |

"A month" in M's rows: average return of the bought group in the paper's own holding time, mostly weighted by size. CW: the bought side less the market.

## No buying side, too old, or no figure found

| Rule | What was found | Verdict |
|---|---|---|
| Last half hour of single stocks: buy losers, sell winners | [Vidovich and Zerjal 2026](https://arxiv.org/pdf/2611.09286): 3.1 bps a day in 2016 to 2019 (t 7.5), 0 in 2020 to 2022, 3.1 in 2023 to 2026 (t 3.0), both sides | **Seems real, but far below costs:** half is 1.5 bps, a round trip 3.2 |
| First five minutes set the day's direction (2023) | [Krueger 2026](https://www.mql5.com/en/blogs/post/776235) W, 2015 to June 2026: Nasdaq +0.13 of the risk before costs (t 2.9), 0.00 after. [Marx 2026](https://www.quantconnect.com/forum/discussion/21814/) W: fails on 2015 to 2019 | No gain after costs |
| Night drift, 2 to 3 a.m. | New York Fed 2026: 3.7% a year, about zero since 2021 | Gone since 2021 |
| Before Fed meetings (2011) | Kurov and others 2021: 9.2 bps against 5.4 on normal days, 2016 to 2019 | No difference shown |
| Days with big economic news (2013) | Ernst and others: 12.5 bps against 1.8, from 1990. A later figure (16 bps, 2020 to 2023) is only an extract | Not judged |
| Even weeks after the Fed (2019) | Reversed in 2017 to 2021 | Reversed |
| Treasury auctions (2013) | New York Fed 2026 | Weaker after 2014 |
| Index additions (1986) | Greenwood and Sammon: under 1% in 2010 to 2020, not significant | No gain shown |
| Winners after rising markets, hedged winners, winners by country | 1.18% a month (t 4.8); 0.76 (2.0); 0.41 (1.2) | Both sides only; buying side not known |
| Trend in futures (2012) | 0.04% a month (t 0.1), 2010 to 2021 | No gain |
| Pairs of stocks (2006) | 0.40 to 0.63% a month (t about 3), a third to a half of before | Needs short sales |
| Results published on Fridays or busy days (2009) | - | Gone |
| Shares that many have sold short (2005) | -0.16 to -0.40% a month (t -2.2, -4.6) | Alive only as a rule for avoiding |
| Small analyst changes, tail risk, default risk, limits on financing (two), liquidity (two), mood, consumer confidence, dividend yield as a signal | - | About zero or reversed |
| Industry concentration, share issues, asset growth in regressions | - | Only by avoiding or selling short. *Rising* concentration, 2027-01-01: [no figure for the bought side](own_ideas_long_holds.md#few-trades-long-holds-or-another-fund-in-spys-place-2027-01-01) |
| Insurance premium in options (2009) | SPX t -3.1, QQQ t -4.1 for the buyer | Alive, but it means selling insurance; such rules failed here |
| Currency carry (2011) | 1.6% a year before, -0.9% after costs | No gain after costs |
| Value and winners worldwide (2012) | Value 0.01, winners 0.47% a month (t 2.4) | Both sides only |
| Technical rules (1992), futures basis (2006), splits (1996), dividend months abroad, steering by volatility (2017) | Nothing left, or ends before 2015, or only a summary read | Mixed; not all judged |
| Halloween, holidays, option week, analysts' upgrades, "opportunistic" insiders, mergers | No repeat with years after 2015 and a table was found | **Not judged.** No figure is no verdict |

## What to take from it

- **Newer figures now speak against:** the turn of the month, the last half hour in funds, the 52-week high, marks from the accounts, the Magic Formula, following insiders or fund managers in large stocks, steady winners, and the first five minutes. Most rest on one website.
- **Prices alone mislead.** Leaving out one week of the month looked better than holding without dividends (5.96 against 5.76% a year) and worse with them (6.26 against 7.42%).
- **Working papers are often years older than the journal.** Where the journal's year stands here, the first publication may be earlier. That could turn a few "No" into "Yes" (rows 26 to 28, 53); at three quarters none of them would reach the need either.
