# Twelve known approaches: what they are worth here (2026-12-24)

Twelve well-known approaches, checked by reading, arithmetic and simulations on made-up numbers. **No backtest was run for this page, no return was computed from the project's data, and nothing was registered.** Results marked with a study's name are older and stand in the [journal](journal.md). The project's own ideas are on [other pages](own_ideas.md).

## The short answer

- **Most of the twelve are ways to lose less, not to earn more.** Nearly every approach has published research behind it.
- **None is likely to be shown better than SPY.** The best has about 1% on its own. Combining strategies has 3%, but only if a new strategy passes first.
- **The simple mix is the yardstick.** Part SPY and part Treasury bills lowers gain and risk together, for free. Each approach has to beat that, and most don't.
- **About half was already tested here** in some form. None beat SPY. Volatility targeting and trend did make the worst falls clearly smaller.
- **New here:** cutting the holding *only* in storms, a fast and a slow trend signal together on the market itself, and holding for months.
- **The simplest tool for smaller falls is the share of SPY.** Nothing here replaces SPY with as much in bills as the bearable loss requires. On $10,000 a typical worst fall in ten years is about $3,300 in SPY alone and $1,900 with 60% SPY and 40% bills, for about two points a year less (simulated); if 2007 to 2009 came again, about $5,500 and $3,700 ([table](#how-much-spy-a-table)). This page first said $3,800 and $2,300: those were for made-up periods of 20 years, in which a deep crash has more time to come.
- **Over 90 other published rules** were looked up again on 2026-12-25; none is good enough for a test ([list](known_rules_again.md)).
- **A second list,** seven directions for longer holds and for dividing the money, has [a section of its own](#seven-directions-for-longer-holds-2026-12-24).
- **Holding single stocks for months:** open for ideas, but no search now. With 30 large companies a rule would need about 6% a year more than SPY to have an even chance of being noticed in ten years ([why](#holding-for-months-how-it-would-be-tested-and-what-can-be-shown)).
- **A longer history, back to 1926, wouldn't help the slower rules looked at here:** the one very large gain has mostly gone since about 2005, and the halved small ones are too small even for 95 years ([why](#would-a-much-longer-history-help)).

## How to read it

- **Better** = chance to be shown better than SPY after costs. **Smaller falls** = chance to be shown to have a smaller worst fall than SPY with bills, at about the same gain. Both are judgements.
- **Sharpe** = gain above bills divided by its yearly swing. SPY with bills has SPY's Sharpe, so a higher one means "better than the simple mix".
- **t** = how clearly a result differs from luck; the project asks for 2.5 or more. **bp** = 0.01%.
- *(read)* = the relevant tables were read, no paper in full; *(extract)* = abstract, summary or search result only. Some sources have no link, because the address names a company.

## The twelve in order

| Rank | Approach | Verdict | Better | Smaller falls |
|---|---|---|---|---|
| 1 | **Volatility targeting,** only in storms | Not run: in three made-up decades its worst fall was between 3 points smaller and 2 points larger than that of a fixed 90% SPY (draft A below) | under 1% | 15 to 20%; skeptic about 12% |
| 2 | **Several trend speeds together** | Later: the project's data would probably miss it even if true. Draft B | 1% | 10% |
| 3 | **Longer holding** | Allowed for research since 2026-12-24. No candidate among stocks | 1% | - |
| 4 | **Adaptive position sizes** | Building block: by volatility yes, by recent results no | - | - |
| 5 | **Combining strategies** | Building block, after each has passed alone | 3%, only through a new rule that passes | - |
| 6 | **Averaging several models** | Building block; claim nothing | under 1% | - |
| 7 | **An asset's own trend** (time-series momentum) | Answered for the US market; the rest belongs to rank 2 | under 1% | in rank 2 |
| 8 | **Risk parity** | Answered | under 1% | 5% |
| 9 | **Drawdown management** | Answered as a way to earn for the reversal, otherwise by simulation; kept as an emergency brake | under 1% | 3% |
| 10 | **Minimum variance** | No, by reading and judgement; never tested here: much effort for what bills do | under 1% | 5% |
| 11 | **Quality and low volatility** | No, closed on 2026-12-23 | under 1% | 5% |
| 12 | **Sector rotation** | No, by reading; monthly rotation never tested here | 1% | 2% |

A verdict closes one form of an idea, never the whole approach.

## One by one

### 1. Volatility targeting
Hold less of the market when it swings more.
- **Tested here:** scaling the market at all times: Sharpe 0.54 against 0.45 since 1927 (t 1.96), but 0.65 against 0.72 since 2017; worst fall -49% against -74% for the same average holding (`2026-12-22-weekly-market-timing`). On the project's reversal strategy 0.61 against 0.67 (`2026-12-19-vol-scaled-reversal`).
- **For:** cutting only in storms made the worst fall 6.6 points smaller on average in ten countries, 1982 to 2019, after costs ([paper](https://static1.squarespace.com/static/531afe04e4b0b17f973f5962/t/5f55fc89f7214e5c42a46baf/1599470734276/Bongaerts%2C+Kang+%26+van+Dijk+-+Conditional+volatility+targeting+2020+FAJ.pdf), read).
- **Against:** that version also borrows in calm months. Scaling at all times helped in 53 of 103 cases, a coin toss ([paper](https://www.lehigh.edu/~xuy219/research/COWY.pdf), read).

### 2. Several trend speeds together
Half the money follows the last 12 months, the other half the last month.
- **Tested here:** never on the market itself.
- **For:** the project's conversion of [published tables](https://benny.aeaweb.org/conference/2021/preliminary/paper/492Ds6fk) (read) to buying only, before costs: Sharpe 0.59 against the market's 0.42 in 1927 to 2018.
- **Against:** in 2004 to 2018 the fast signal added nothing to the slow one, and the lead over the market has a t of about 1.0 there.

### 3. Longer holding
- **It cuts costs a lot:** at 10 bps a round trip, 5.0% a year with weekly trades, 1.2% with monthly ones, 0.1% with yearly ones.
- **It doesn't make the proof easier.** A book of 30 large stocks strays about 7% a year from SPY however long each is held. So about 6% a year must be earned on top to be seen in ten years, 4% in 25 ([the sum](#holding-for-months-how-it-would-be-tested-and-what-can-be-shown)).
- **No gain in the project's finished studies was clearly still growing at the sale,** where an entry shows several holding times.
- **Tax:** the lower rate needs more than one year. One or three months bring nothing.
- The project's own ideas for months: [here](own_ideas_long_holds.md#holding-for-three-weeks-to-twelve-months).

### 4. Adaptive position sizes
- **By volatility: use it.** It lowers the noise of stock books by 10 to 30%, so tests need fewer years. It adds no gain.
- **By confidence in the signal:** not until a model passes (`2026-12-17-cost-edge`).
- **By recent results: no.** Breakout trades after a winner did worse, -9.3 against -6.7 bps (`2026-12-18-regime-filters`).

### 5. Combining strategies
- **Tested here:** four leads in one portfolio: Sharpe 0.16 against SPY's 0.76 (`2026-12-21-weak-lead-portfolio`). One account switching between calendar effects failed too (`2026-12-22-combined-effects`). By arithmetic only: [month end, New Year and opening gaps in one account](own_ideas_long_holds.md#can-several-small-gains-together-beat-spy), refused on 2026-12-31.
- **For:** ten *real* unrelated strategies with small gains would strengthen each other. **Against:** there are none here, and useless ones don't become good by mixing.
- **The project's rule: prove singly, combine afterwards.**

### 6. Averaging several models
- **Tested here:** ridge and LightGBM side by side. In mid and small companies 5.6% and 4.2% a year against SPY's 15.2% (`2026-12-23-ml-small-caps`); no signal in large stocks (`2026-12-17-lgbm-daily`). Averaging their finished predictions was never tested.
- **For:** averaging forecasts [beats picking one](https://ideas.repec.org/a/oup/rfinst/v23y2010i2p821-862.html) (extract). **Against:** it can't create a signal that no member has.
- **Use:** if a model is built again, average both instead of choosing. That saves a choice, and each choice counts as a trial.

### 7. An asset's own trend
- **Tested here:** the market above its 200-day average, otherwise bills: Sharpe 0.58 against 0.45 since 1927 (t 1.52); worst fall -37% against -72% for the same average holding (`2026-12-22-weekly-market-timing`). Bitcoin over four weeks: t 2.17, needed 2.39 (`2026-12-22-crypto-trend`).
- **For:** gains on average in 67 markets since 1880 ([paper](https://fairmodel.econ.yale.edu/ec439/hurst.pdf), read in part; the authors sell such funds). That needs futures and short sales. **Against:** [little sign](https://econpapers.repec.org/RePEc:eee:jfinec:v:135:y:2020:i:3:p:774-794) that one asset's past predicts it (extract).
- **Expected:** 0.5 to 2 points a year less than SPY, about half its worst fall in slow slumps.

### 8. Risk parity
Give each asset class the same share of the risk, not of the money.
- **Tested here:** Sharpe 0.67 against 0.55 since 2005 (t 0.80), but 0.63 against 0.75 since 2016. Without gold's rise 0.46 (`2026-12-22-diversified-core`).
- **Against:** real funds [fell more than a plain 60/40 mix in 2022](https://caia.org/node/7312) (extract), and reaching SPY's gain needs borrowing. That doesn't help either, as far as can be told here ([sum and real funds](#can-a-calm-mix-with-borrowed-money-beat-spy-2026-12-26)).

### 9. Drawdown management
Hold less after losses.
- **Tested here:** only on the project's reversal strategy: no new purchases while SPY is 10 or 20% below its high, Sharpe 0.56 and 0.52 against 0.67 without the rule (`2026-12-18-regime-filters`). Never tested on the market itself or on an account's own losses; there the "no" rests on simulation and one extract.
- **Against:** without trends it always lowers the expected gain ([study](https://dspace.mit.edu/handle/1721.1/114876), extract). In the project's simulated markets it passed in 0 to 9% of cases, even with long slumps.
- **Kept** as protection against faults and broken strategies (loss limits in [SPEC](SPEC.md)), not as a source of profit.

### 10. Minimum variance
Choose the mix of stocks that swings least.
- **Tested here:** never. **For:** about [three quarters of the market's risk](https://scilit.com/publications/7f394c2d80bc941117252261721349f0) with higher average gains since 1968 (extract).
- **Against:** [errors in the estimates eat the benefit](https://econpapers.repec.org/RePEc:oup:rfinst:v:22:y:2009:i:5:p:1915-1953) (extract), and in practice it buys low-volatility stocks. The funds that do this don't beat SPY with some bills.

### 11. Quality and low volatility
- **Closed by reading on 2026-12-23** ([dropped ideas](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22), "Company accounts"): no large fund of this kind is ahead of SPY by 2% a year since 2013.
- **For:** profitable companies beat unprofitable ones by 0.37% a month after costs, 1963 to 2013 ([paper](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf), read). That needs short sales.
- *To reopen:* a buy-only rule that beats SPY by 2% a year after its publication, and passes [the sum for long holds](#holding-for-months-how-it-would-be-tested-and-what-can-be-shown).
- *Newer figures of others* ([list](known_rules_again.md), mostly one unreviewed website): good marks from the accounts, the Magic Formula, high gross profit and calm stocks were level with or behind the index (for the good marks: behind an equal mix of the same companies).
- *The condition above is shorter in the [search map](search_map.md#look-again-when) and in the dropped ideas:* there the second half, passing the sum for long holds, is missing. On 2026-12-30 three lists of one seller met the shorter wording but not this one ([why it stays closed](own_ideas_long_holds.md#four-of-them-by-reading-and-arithmetic-2026-12-30)).

### 12. Sector rotation
- **Tested here:** only short forms; the weakest sectors for a day gained 2.9% a year after costs (t 0.74) and faded (`2026-12-22-frequent-etf-rules`). Monthly rotation by strength was never tested.
- **For:** the strongest industries beat the market from 2000 to 2021, says a seller of such indexes (extract). **Against:** with stocks, 1963 to 2013, +0.93% a month becomes -0.29% after costs ([paper](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf), read). [No momentum in sector funds after 2000](https://experts.nau.edu/en/publications/market-states-and-momentum-in-sector-exchange-traded-funds/) (extract).
- *Newer figure* ([row 34](known_rules_again.md), an unreviewed website): the best three of nine sector funds 8.7% a year, all nine 8.9%, since 2000.
- Only about 7% a year would be visible in ten years. Nobody claims that much.

## Two drafts, in short

Neither is registered. Passing would never mean "beats SPY".

### Draft A: own less only in a storm
**State: not run (2026-12-24), after a skeptic's review.** The deciding reason: the answer would change nothing. The rule holds about 93% SPY on average, and in the three made-up decades below its worst fall was between 3 points smaller and 2 points larger than that of a fixed 90% SPY, which needs no proof and no monthly decisions. Against a mix of equal risk it was 0 to 3 points smaller. It clearly helps only in a lasting slump; after a sharp crash with a quick rebound it brings nothing over the fixed 90%. The skeptic gives it about 12% to pass and under 0.5% to be shown better than SPY.

$10,000 after ten **made-up** years, with the worst fall on the way (the slow crash was built with lasting slumps, which favours the rule). Three examples; for a decision use [the table below](#how-much-spy-a-table):

| | Calm | Slow crash | Fast crash |
|---|---|---|---|
| SPY | $27,500, 17% | $10,600, 52% | $23,300, 30% |
| Storm rule | $27,400, 17% | $13,000, 44% | $22,300, 29% |
| 90% SPY, 10% bills | $25,800, 15% | $11,000, 47% | $22,300, 28% |
| 70% SPY, 30% bills | $22,600, 12% | $11,800, 38% | $20,200, 21% |

- **Why the test would be weak:** only about nine storms shared by all countries since 1996, three of them with deep falls (from memory). A real effect passes in 8 to 38% of simulated cases, a useless rule in 2%, and in panics with a quick rebound a real effect in 1%.
- **The deepest fall is the wrong measure:** in 29 to 52% of simulated samples with a real effect, the advantage vanished without the three years around the worst fall.
- *To reopen:* somebody publishes the rule without borrowing on years after 2019 in several countries, or draft B gets its data and runs anyway. *Then with these repairs:* count shared storms once, stop below 12, or if the median storm lasts only one month; judge one measure, the yearly gain at equal risk, above 95% of common date shifts and above zero at doubled costs; the sign must hold with each storm left out; test it together with draft B at 97.5% each, because both need the same unused foreign history; settle the data terms before real money.

The draft as it stood (its simulation used longer storms, a shorter learning time and left out the check since April 2019):
- **Rule, one version, from the paper:** at each month's end, a storm is a month whose volatility is in the top fifth of all earlier months (after ten years of them). In a storm hold less, in proportion to how far volatility is above normal; otherwise everything. Never borrow.
- **Judged against** a constant mix of the market and bills *of equal risk*, averaged over five foreign markets: worst fall at least 2 points smaller; smaller than in 95% of 1,000 runs with shifted storm months; gain not lower at doubled costs; no deeper fall since April 2019, after the paper.
- **Data:** Global Factor Data instead of the stored Yahoo files, which are to be deleted. Its licence allows non-commercial research, as read here. The years to judge shrink to about 30, and the US since 1926 would become a second check.
- **First step, without returns:** count the storms. Stop with fewer than 15 separate ones, or if the median storm lasts only one month.
- **Its enemy is a quick panic** like March 2020: there it passes in 2% of simulated cases, in lasting storms in 31 to 83%.
- **A pass** could size a SPY holding on paper, once the five-session limit allows it.

### Draft B: two trend speeds, parked
- **Rule:** half the money is in the market if the last 12 months rose, the other half if the last month rose. Yardstick and bars as in draft A.
- **Why parked:** even a real effect would be seen in only 37% of simulated cases, and a useless version passes in 8%.
- *To reopen:* monthly returns with dividends of ten or more countries over 50 years or more, under terms that allow the project's use, and at least 60% of the simulated cases found.

## Seven directions for longer holds (2026-12-24)

Seven directions for longer holds and for dividing the money, checked against the project's own studies, by reading and on made-up numbers. **No new backtest was run and no return was computed from real prices for this section.**

- **Most of it had already been tested, and nothing was shown to beat SPY.** Some rules did fall less.
- **No new test is planned.** On the project's five asset classes a gain of the published size can't be told from luck. On 99 years of one market it could, but that market has already been looked at here: trend had t 1.52, 2 was needed. The fall is a weak measure everywhere.
- **The sure way to smaller falls is to own less SPY** and keep the rest in Treasury bills ([table](#how-much-spy-a-table)).

*Sharpe* = gain above bills divided by its yearly swing; SPY with bills has SPY's. *Mix* = SPY and bills with the same swings as the rule. *t* = how clearly a result differs from luck; the project asks for 2 to 2.5 or more.

| # | Direction | Tested here | Result after costs | Verdict |
|---|---|---|---|---|
| 1 | Holding 1 to 6 months | Not in stocks. The longest rule held 6 sessions ([short-term momentum](research_journal/2026-12-22-short-term-momentum.md)); 20 sessions only as a side check after [insider purchases](research_journal/2026-12-22-insider-purchases.md) and [buybacks](research_journal/2026-12-22-buyback-announcements.md). Rules that often hold for months: rows 2, 4 and 5 | 6 sessions: Sharpe 0.05, SPY 0.86. 20 sessions, before costs, against similar stocks: +0.8 and -29.6 bps a trade, with 17.7 bps of costs | **Open for ideas, no search now** (a judgement): the needed gain is larger than any found here that still holds after publication and costs ([why](#holding-for-months-how-it-would-be-tested-and-what-can-be-shown)). The project's own [ideas for months](own_ideas_long_holds.md#holding-for-three-weeks-to-twelve-months) have 1 to 2% at best |
| 2 | Trend across asset classes | [Five funds](research_journal/2026-12-22-diversified-core.md), 2005 to 2026; [bitcoin](research_journal/2026-12-22-crypto-trend.md) | Sharpe 0.58, SPY 0.55 (t 0.12); since 2016 0.65 against 0.75. 6.1% a year, SPY 11.1%, mix 5.9%. Worst fall 13%, SPY 55%, mix 24%. **Without gold's gain 0.39.** Bitcoin: t 2.17, needed 2.39; it fell 70%, a constant smaller holding 61% | **Failed.** The small fall is a hint, not proof |
| 3 | Strongest asset classes | [The 5 best of 53 funds](research_journal/2026-12-22-frequent-etf-rules.md) over 20 sessions, held 5 | Beyond the funds' average and SPY +0.1% a year to 2015 (t 0.02), +2.7% since (t 0.80) | **Failed.** Strength over 12 months: never tested, the project's data are too short |
| 4 | Adapting to volatility, market or results | [How much of the market to hold](research_journal/2026-12-22-weekly-market-timing.md), 1927 to 2026; [filters](research_journal/2026-12-18-regime-filters.md) and [volatility sizing](research_journal/2026-12-19-vol-scaled-reversal.md) on the reversal; [switching between calendar effects](research_journal/2026-12-22-combined-effects.md) | By volatility: Sharpe 0.54, market 0.45 (t 1.96), but 0.65 against 0.72 since 2017. By trend: 0.58 against 0.45 (t 1.52); since 2007 0.63 against 0.55 (t 0.40). Worst falls 49% and 37%; market 84%, a constant holding of the same average size 74% and 72%. Switching in five other countries: 0.77, their index 0.51, but not significant since 2007 (t 1.27, needed 1.65); in the US 0.40, SPY 0.52 | **Lowers risk, no proven gain.** Moving money between strategies towards recent winners: never tested. Choosing the reversal's size by past results: inconclusive |
| 5 | Weights by volatility | [The same five funds](research_journal/2026-12-22-diversified-core.md) | Sharpe 0.67, SPY 0.55 (t 0.80); since 2016 0.63 against 0.75; without gold's gain 0.46. Worst fall 22%, mix 27% | **Failed as a gain,** useful for position sizes |
| 6 | Combining strategies | [Four weak leads](research_journal/2026-12-21-weak-lead-portfolio.md); [half reversal, half SPY](research_journal/2026-12-21-reversal-overlay.md) | Four leads: Sharpe 0.16, SPY 0.76; at doubled costs -0.85. Without the worst one, removed afterwards, 0.84 (0.60 at doubled costs). Half and half: 0.81, SPY 0.86, calculated on an older stock list, not tradable under the project's limits | **Wait** until one strategy has passed alone |
| 7 | Original strategies | [Own ideas](own_ideas.md); [31 signals in one model](research_journal/2026-12-23-ml-small-caps.md) | The model: 4.2% a year, SPY 15.2% | **Goes on.** No candidate now |

**Why not test the fall itself?** It was simulated: a trend rule judged by its deepest fall, its worst years or its Sharpe. The bar was set so that a rule without skill passes in 5% of cases.

| Made-up data | Real effect | The deepest fall shows it | Worst years show it | Sharpe shows it |
|---|---|---|---|---|
| The project's five asset classes, 21 years | small | 9 to 16% | 8 to 15% | not simulated with this bar |
| One market, 99 years | small | 7 to 13% | 10 to 20% | 20 to 49% |
| | strong | 28% | 46% | **82%** |
| Five countries, 37 years | small | 10 to 19% | 13 to 20% | 15 to 38% |
| | strong | 35% | 35% | **68%** |
| Twelve countries, 50 years | small | 10 to 21% | 10 to 21% | 22 to 56% |
| | strong | 47% | 50% | **90%** |

- **Small** means: with countries or one market, Sharpe about 0.05 to 0.12 better than the no-skill rule that sets the bar, only 0.01 to 0.08 better than SPY with bills; with the project's five asset classes about 0.1 to 0.2 better than both, so for the asset classes this already includes the published size.
- **Strong** means: Sharpe 0.15 to 0.17 better than SPY with bills, about the published size.
- **The fall is the weaker measure,** because one or two crashes decide it.
- **A lead as large as the project's trend mix's (11 points) appears in 10% of samples without any skill,** and in 17 to 26% with a small real effect. On one market over 99 years a trend rule without skill also cost 0.03 to 0.1 of Sharpe, roughly 0.3 to 1% a year.
- *To reopen:* as for draft B above: ten or more countries over 50 years or more, under terms that allow the project's use, and a rule not judged on them before.

### How much SPY? A table

**The starting point is the loss that can be borne without selling.** Example: if $2,500 of $10,000 is the most, take the row with 25% in the bold column: 40% SPY, $4,000, and $6,000 in Treasury bills. At $1,000 divide the dollars by ten.

**This is a calculation, not a promise, and not the worst case:** from 1929 to 1932 the US market fell by more than 80% (84% in [the project's own record](research_journal/2026-12-22-weekly-market-timing.md)). It changes no trading limit; paper and live keep theirs.

| SPY | **Fall if 2007 to 2009 came again** | Typical worst fall in ten years | One decade in ten falls more than | After ten years, SPY at 9% | After ten years, SPY at 6% | Bad decade (one in ten), 9% / 6% |
|---|---|---|---|---|---|---|
| 100% | **55%** | 33% | 50% | $23,600 | $17,700 | $11,400 / $8,400 |
| 80% | **47%** | 26% | 41% | $21,800 | $17,400 | $12,200 / $9,600 |
| 60% | **37%** | 19% | 30% | $19,900 | $16,800 | $12,900 / $10,700 |
| 50% | **31%** | 16% | 25% | $18,900 | $16,400 | $13,200 / $11,300 |
| 40% | **25%** | 12% | 20% | $18,000 | $16,000 | $13,400 / $11,900 |
| 20% | **12%** | 5% | 9% | $16,100 | $15,200 | $13,900 / $13,100 |

The last three columns show what $10,000 typically becomes, and what one decade in ten ends below. The falls are measured from the highest value reached, so in dollars they can be larger than the example once the money has grown.

**Read this with it:**
1. **Where it comes from.** Every column but the bold one comes from made-up decades. The bold one is calculated from the real fall of 55.25% with dividends ([table](https://portfolioslab.com/symbol/%5ESP500TR), extract); it reproduces two mixes from the project's own record (69% SPY fell 41%, 73% fell 43%).
2. **Rebalancing.** Both kinds of figures assume that the mix is set back to its share about once a month, which means buying SPY while it falls. Without that, the fall in a repeat of 2007 to 2009 is 3 to 5 points smaller from the same starting share, but after good years the share of SPY, and with it the next fall, is larger than chosen.
3. **Large crashes are too rare in the made-up decades.** A fall of 45% or more comes in 16% of them. Of the calendar decades that began in 1950 to 2016, about 40% had one. This is rough: only three separate crashes, from memory, and without dividends, while the made-up falls include them.
4. **SPY may earn less than 9%.** Two fund houses expect 5.2% and 5.9% a year for large US companies over ten years (extracts; no links, because the addresses name companies). Hence the columns for 6%. The falls in the table assume 9%; at 6% the made-up ones are up to 3 points deeper (typical) and up to 5 (one decade in ten).
5. **Bills are assumed to pay 3.5% a year for ten years.** They pay about [4.3% now](https://fedratecalc.com/3-month-treasury-bill-rate/) (read; 4.34% on 2026-12-03) and paid almost nothing for much of 2009 to 2021 (from memory). If they paid 1%, 40% SPY would typically end near $15,500 with SPY still at 9%, and near $14,100 if SPY earned 2.5 points less as well.
6. **Falls count from the highest value reached,** not from the money paid in. After growth to $20,000, a fall of 25% is $5,000.
7. **It can take years to recover** (all from memory). With dividends SPY's index needed until 2006 to regain its high of 2000 and until 2012 for that of 2007. From 2000 to 2009 it lost about 1% a year.
8. **Left out:** taxes, and inflation: at 2.5% a year, $23,600 in ten years buys what $18,400 buys today.

### Can a calm mix with borrowed money beat SPY? (2026-12-26)

**The question:** a mix such as 60% shares and 40% bonds falls less than SPY. If money is borrowed to raise it until it falls as much as SPY, does it then earn more?

**The answer: not expected, and it couldn't be shown.** By reading, arithmetic and made-up markets; no study was run on the project's prices, nothing was registered. This describes what was found. It is no recommendation to buy, sell or borrow.

**Real funds, full calendar years to 2025,** after fees, with dividends. SPY over the same years.

| Fund | What it holds | Years | Fund a year | SPY a year | Fund / SPY in 2022 | Deepest fall, fund / SPY |
|---|---|---|---|---|---|---|
| [NTSX](https://totalrealreturns.com/n/SPY,NTSX) | 90% US shares, 60% Treasuries | 2019 to 2025 | 14.8% | 17.2% | -25.8 / -18.2% | -31% (2022) / -34% (2020) |
| [RPAR](https://totalrealreturns.com/n/SPY,RPAR) | Risk parity, about 1.2 times invested | 2020 to 2025 | 3.6% | 15.0% | -22.8 / -18.2% | -30% (2022) / -34% (2020) |
| [UPAR](https://totalrealreturns.com/n/SPY,UPAR) | The same, more borrowed | 2023 to 2025 | 8.6% | 22.9% | -30.3 / -18.2% ¹ | -39% (2023) / -24% (2022) |
| [SWAN](https://totalrealreturns.com/n/SPY,SWAN) | Treasuries and options on SPY | 2019 to 2025 | 7.3% | 17.2% | -27.8 / -18.2% | -31% (2023) / -34% (2020) |
| [RSSB](https://totalrealreturns.com/n/SPY,RSSB) | 100% world shares, 100% Treasuries | **2024 and 2025 only** | 17.7% | 21.3% | - | -16 / -19% (2025) |
| [RSST](https://totalrealreturns.com/n/SPY,RSST) | 100% US shares, 100% managed futures | **2024 and 2025 only** | 19.1% | 21.3% | - | -31 / -19% (2025) |
| **[GDE](https://totalrealreturns.com/n/SPY,GDE)** | 90% US shares, 90% gold | 2023 to 2025 | **49.9%** | 22.9% | -18.7 / -18.2% ¹ | ² |
| [DBMF](https://totalrealreturns.com/n/SPY,DBMF) | Managed futures alone | 2020 to 2025 | 7.4% | 15.0% | **+21.6** / -18.2% | -20% (2023) / -34% (2020) |
| [KMLM](https://totalrealreturns.com/n/SPY,KMLM) | Managed futures alone | 2021 to 2025 | 3.7% | 14.3% | **+24.2** / -18.2% | -31% (2025) / -24% (2022) |
| [VBIAX](https://totalrealreturns.com/n/SPY,VBIAX) | Plain 60/40, nothing borrowed | 2016 to 2025 | 9.5% | 14.7% | -16.9 / -18.2% | -36 / -55% (2009) |

¹ The fund's year begins at its start early in 2022, SPY's is the whole year. ² Not given: the page's figure lies past the research cutoff.

- **One fund beat SPY, and by far: GDE,** shares with gold on top. Gold rose strongly in just these three years. That is one asset and a short time, so it doesn't tell whether it goes on. The project's own mixes also owed their lead to gold (`2026-12-22-diversified-core`).
- **The others trailed SPY,** though not every year: NTSX was ahead in 2019, 2020 and 2025, and in 2025 all funds with borrowed money but SWAN were ahead of SPY.
- **Similar deepest falls hide different crashes.** SPY's came in 2020. The funds with bonds had theirs in 2022 and 2023, when bonds fell too: NTSX fell 31% then, SPY about 24%. Over the year 2020 the bonds helped.
- **Two or three years say little,** and the years since 2016 were unusually good for US shares. A fair future might be kinder to such funds.
- *Funds seen only in summaries:* three mutual funds of this kind trailed SPY or a plain 60/40 mix over about ten years (for two of them these years run into 2026, past the research cutoff). At least three risk parity funds have closed; one of them, with about $1.3 billion, had lost 2.2% in all from 2018 to 2024. The list isn't complete.
- *A century instead:* 60/40 raised to the swings of shares earned 10.7% a year against 10.2%, 1926 to February 2024 (a fund house's paper that argues against the idea, one table read; same swings, not same fall; cheap borrowing, no trading costs).

**What borrowing costs**

| Way | A year | With a small account |
|---|---|---|
| Loan at Alpaca | **6.75%** (5.25% for "Elite" accounts), about 2.5 points above Treasury bills | $1,000: not possible, $2,000 needed. Half as much again borrowed on $5,000 or $10,000: $169 or $338 of interest a year |
| Inside funds that use futures | Usually about 0.3 to 0.4 points above bills, over 1.4 in December 2024 (a hedge fund's paper), plus the fund's fee | Possible, by fractions |
| Funds with two or three times the daily move | About 0.9% fee (extract) plus similar financing. In a market that swings without a trend, daily resetting costs about 3 and 9 points a year more; in a steady rise it helps | Possible |

- *Alpaca's rate* stands in its [fee schedule](https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf) (revised 2026-12-11) and in its [documents](https://docs.alpaca.markets/docs/margin-and-short-selling), both read on 2026-12-26. Search results also showed 6.50%; neither page has it. The rate may change at any time.
- *The loan costs more than the bonds bought with it pay:* ten-year Treasuries yield about 5.0% (extract).

**The sum looking forward: made-up markets, and only as good as its assumptions.** 3,000 invented decades. Each mix is raised until its typical deepest fall in ten years is SPY's, about 33%. Assumed, a year above bills: shares 3.5 points, bonds 0.8, gold 0, managed futures 1.5; shares and bonds move somewhat together (0.3). Points a year against SPY:

| Mix | Invested | Borrowed inside funds (0.8 points above bills, fee included) | Borrowed at Alpaca |
|---|---|---|---|
| 60 shares, 40 bonds | 1.5 times | -0.3 | -1.1 |
| 50 shares, 30 bonds, 20 managed futures | 1.8 times | 0.0 | -1.4 |
| 40 shares, 40 bonds, 10 gold, 10 managed futures | 1.9 to 2.0 times | -0.5 | -2.1 |
| Equal risk in all four | 2.4 times | -1.5 | -3.6 |

- **Other assumptions move the best mix** (the second row, inside funds) from about -1.4, if bonds, gold and managed futures pay no more than bills, to +1.1, if all are kind to it. With the cheapest borrowing as well (0.35 points) it is about +1.3 or a little more. At Alpaca it stayed below SPY in every case tried.
- **It couldn't be shown:** the gap to SPY swings by about 6 points a year, so even the +1.1 would take about 265 years. A year on paper would tell nothing. The project's main test couldn't pass it either, because it asks for more than always holding the same funds, and a fixed mix is just that.
- *Without borrowing* the same sum gives 60/40 6.3% a year, and SPY with bills 6.2% at the same fall: no difference.
- *Left out:* taxes, and margin calls after a deep fall.

**Verdict: closed, no study and no paper sleeve.** First reason on [the list](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24): a close relative failed here. In `2026-12-22-diversified-core` all four mixes, one of them with threefold funds, had a lower Sharpe than SPY since 2016 (0.63 to 0.67 against 0.75). A mix with a lower Sharpe can't beat SPY at SPY's swings, even if borrowing costs no more than bills. *For the idea:* since 2005 the best of them had 0.67 against SPY's 0.55, but that lead is well within luck (t 0.80) and is gone without gold's gain (0.46).

*To reopen, one of the two:* borrowing at no more than 0.5 points above bills **and** ten-year Treasuries that pay at least 2 points more than bills (a judgement); or a published gain of at least 2% a year (also a judgement; far below what a test could show) over SPY at the same fall, over ten years from after 2015, after fees, that doesn't rest on gold.

*Sources and limits:* fund figures from a public return calculator (each fund's link; yearly tables read, averages calculated here). The pages run to December 2026, past the research cutoff; the table uses only full years to 2025 and falls that ended before the cutoff; the mutual funds seen in summaries are the exception. Nothing in this section may be used to choose a rule for the holdout. What the funds hold is from memory and page titles.

### Holding for months: how it would be tested, and what can be shown

**The judgement for now: no search for single stocks to hold for months.**
- *Why:* by luck alone 30 large stocks stray so far from SPY (about 7% a year) that a rule must earn about 6% a year more than SPY to have an even chance of being noticed in ten years. The best published figure found that reaches to the present is 2.3% a year since 1994 (large companies, partly a backtest), and over the last ten years even that index was slightly behind.
- *The category stays open.* An idea is looked at if an outside source supports a gain that passes the sum below, or if it is quieter than these books: a fixed end value, funds, a very broad book. Quieter means against what the account would hold instead, not only against similar shares ([corrected rule](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24)). A person can decide otherwise. Explorations of long holds stay allowed; an exploration can't prove anything.

*Basis:* made-up numbers, arithmetic and published figures of 2026-12-24, attacked by a skeptic with worlds of his own. No strategy was tested.

**The test:**
- **First comparison, against SPY:** the daily gain of the whole account, with idle money in SPY, so overlapping holds aren't counted twice. Counting each trade as a separate result is wrong: useless rules then passed in up to 28% of samples instead of 0.5%.
- **Second comparison, useful too** (called required until 2026-12-25): the same test against similar shares. A whole kind of share can do well for years by luck. But the main test's own third part, always holding the same shares, already takes most of that off.
- **As a proof only through a study script:** `wf backtest`, walk-forward runs and the holdout refuse such runs ([SPEC](SPEC.md) §4). The comparison with similar shares isn't built. On made-up data the main test's third part did its work: at most 0.6% of worthless rules passed in any of the worlds tried, where 0.5% was paid for (1.0% if the shares are listed for only one to four years). Against SPY alone it was up to 20%.
- **No own build for now** (decided 2026-12-25): [how often a true gain would be found](ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25), and [when it would be built](roadmap.md#builds-that-would-open-new-tests).

**What a rule must earn above its yardstick to have an even chance** (always invested, evenly spread entries). *Noise* = yearly swing of the difference; only published figures are measured. The test is set at 10 points of the project's yearly error budget: not a gain, but its strictness. A useless rule may pass in 0.5% of cases. One simple test was assumed; all three parts of the main test together find a little less ([newer table](ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25)).

| Holding | Noise | Needed a year: 10.5 years / 24 years of data | Chance if it truly earns 4% |
|---|---|---|---|
| 30 small and mid companies, against SPY | 11% | 9.8% / 6.5% | 5% / 14% |
| 30 large companies, against SPY (a bank's study of 5,000 random portfolios, 2002 to 2021: 7.0% noise) | 7.5%, assumed | 6.6% / 4.3% | 13% / 41% |
| 100 large companies, industries balanced, against SPY | 4.9% | 4.3% / 2.8% | 43% / 88% |
| 100 small and mid companies, industries balanced, against a fund of their kind. **Says nothing about SPY** | 3.5% | 3.1% / 2.0% | 81% / nearly 100% |

- **Events that come in clusters need more:** 10 to 39% a year for small and mid companies, 7 to 32% for large ones, in the project's simulations of 100 to 1,000 events in ten years. At a true 4% the chance is then at most 5% with small and mid companies and at most 15% with large ones.
- **Known rules don't earn that much.** An index of large companies with strong past prices gained 2.3 points a year on its parent since 1994 (13.8% against 14.1% a year in the last ten years), with 8.6% noise (the index provider's fact sheet, *read*): a 2% chance in ten years, 6% in 24. An industry-balanced quality index gained 0.4 points since 1998 with 3.1% noise (the same provider, *read*): 1 and 2%. Both are partly backtests by the seller, before the project's costs. They run past the research cutoff and were used only to reject. (Looked at again on 2026-12-26 as a [fund](own_ideas_short_trades.md#cheap-trades-near-the-close-2026-12-26): refused again.) The largest older figure known here, about 8.5% a year in small cash merger targets, ends in 2010 and is before costs ([figures](ideas_by_topic.md#calendar-flows-and-funds)).
- **Buying older prices doesn't change this.** 24 years instead of 10.5 cut the needed gain by a third.

**When useless rules pass** (made-up; 300 events held six months, 4,000 samples a row; 0.5% should pass):

| World | Against SPY | Against similar shares | Both |
|---|---|---|---|
| Entries after falls or gains; takeovers; failures | 0.1 to 0.3% | 0.1 to 0.4% | at most 0.1% |
| The kind of share drifts for years (typically 6 / 10 points a year) | 1.2 to 3.0 / 6.2 to 9.9% | up to 0.6 / 0.3% | up to 0.2 / 0.1% |
| The similar shares lack a trait that itself earns 3 / 6 points | 1.1 / 6.2% | 2.0 / 12.5% | 0.5 / 4.5% |
| A missing trait drifts for years (typically 6 points a year) without earning anything | 1.7% | 2.9% | 1.1% |
| Drift and a missing trait together | up to 7.6% | up to 2.6% | up to 1.3% |

**1,000 events held a year are worse.** Drifts: 4 to 15% pass against SPY, 0 to 0.9% both. A missing trait that earns 3 / 6 points lets 1.3 / 10.4% pass both, and a rare crash (-50% every 15 years) that may not lie in the sample 1.4% (1,500 samples a row).

**Ten yearly blocks added to the test against SPY are no safe way out.** They cut the false passes, but in strongly drifting worlds (typically 10 points a year) 3 to 10% of useless rules still pass. Of the comparisons tried here, only the second helps there; always holding the same shares wasn't among them.

**Rules, should an idea ever qualify:** one rule and one hold, fixed beforehand. Similar shares, if they are compared, match in size, industry, past-year gain and volatility, and are held like the position, not evened out daily, which inflates small shares' returns. Estimate the noise first, without looking at the gain; **run the study only if the gain that a source outside the project's data supports gives at least an even chance** (the project's choice; needed gain = 0.9 x noise over ten years).

**A contractual end value, judged against bills, is the one kind of long hold found here where it could work:** the noise is small enough. But [no case looked at](own_ideas_small_accounts_new_data.md#known-end-values-against-treasury-bills) has enough supported gain: bond funds that pay out have a chance of about 15%, cash mergers about 6%, the rest 3% or less. The [SPAC trust study](research_journal/2026-12-23-spac-trust-value.md), the only one planned, was dropped on 2026-12-24 before its test. All of this would be a better place for cash, not a replacement for SPY.

**One idea that looked quieter was looked at on 2026-12-25: closed-end funds that look cheap, held for months.** It isn't worth a test. It is quiet only against the average fund of this kind. Against SPY, which the account would hold instead, about 8.5% a year before costs is needed even if these funds as a group kept up with SPY, and half the best published gain is 7.4%. For the version by discount no asset values that may be used were found either ([figures and what would reopen it](ideas_searches.md#a-small-account-holds-of-3-days-to-3-months-2026-12-25)).

**For the other end, trades of 30 minutes to five sessions,** the entry check has a [map of the gain needed](ideas_entry_check.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) in funds and large stocks, by holding time. Nine ideas for very liquid funds were held against it on 2026-12-25; [none is worth a test](ideas_searches.md#brief-trades-in-very-liquid-funds-2026-12-25).

**A noise measurement on the project's own prices was prepared and not run,** because no result is expected that would change the judgement:
- A gain of 2.3 points needs a noise of 2.6% or less. The published 7.0% is the median of 5,000 random, equally weighted portfolios of 30 S&P 500 shares, 2002 to 2021. By arithmetic, 100 such shares would still have about 3.5%, even if nothing moved them together. Only with more than about 150 would the noise fall below 2.6%. The prepared measurement went to 50 positions, and an account of $1,000 to $10,000 in whole shares can hardly hold more.
- For small and mid companies no source for a lasting gain is known here, and that they are noisier is a judgement.
- What could reopen it is a source for a larger gain: from about 6% a year with 30 large companies, at the very least 3.1% with 100. Then the noise of *that idea's own entries* has to be measured, from days and from months. Random shares don't replace that.

*Limits:* the worlds are invented and the size of real drifts is unknown. Two of the published figures are for indexes, not for accounts like the project's.

### Would a much longer history help?

**Not for the classes below** (desk study 2026-12-25: reading and arithmetic; no data file was loaded, no return computed; other rankings, such as value or quality, weren't looked at). Ten years of data are too noisy for small gains, and US data reaches back to 1926. But the one class with a very large published gain, industries by trend, lost most of it after about 2005, and the halved gains of the others are too small even for 95 years. Short-term reversal in large stocks looked better on paper (36% with 60 years), but its figure comes from years searched here, and recent papers find less than it costs.

*Lead* = Sharpe above a mix of SPY and bills with the same swings. *Chance* = that a test passes if the halved gain is real and held in every year, which flatters. The leads of trend and volatility are from [the project's own study](research_journal/2026-12-22-weekly-market-timing.md) of 1927 to 2026, the others are published. The one for calm stocks comes from a single sentence about minimum-variance portfolios, 1968 to 2005, not from a study that was read; an index of calm stocks showed no lead from 2011 to 2026 (extract). How closely each class moves with SPY is partly guessed. The extra 10% the project's main test adds to the error is left out.

| Class | Lead needed with 30 / 60 / 95 years | Halved lead | Chance with 60 / 95 years |
|---|---|---|---|
| Index by its own trend (200 days) | 0.44 / 0.31 / 0.25 | 0.065 | 1% / 2% |
| Index by volatility | 0.23 / 0.16 / 0.13 | 0.045 | 2% / 3% |
| Index by two trend speeds (draft B) | 0.40 / 0.28 / 0.22 | 0.085 | 2% / 4% |
| Stocks and bonds, weighted by their swings | 0.40 / 0.28 / 0.22 | 0.085 | 2% / 4% |
| Industries by trend (sector funds since 2005) | 0.48 / 0.34 / 0.27 | 0 | 0.2%, by luck |
| Calm large stocks | 0.28 / 0.20 / 0.16 | 0.095 | 7% / 13% |

- **Why calm large stocks still aren't worth a test:** their 7% and 13% assume that the gain lasted until today. The estimate is about 3%. The live index since 2011 earned about 10.5% a year against 13.2% for the S&P 500 (extract; it runs past the research cutoff and is used only to reject). See also approach 11.
- **Why the 82% for trend over 99 years in the table further up is no contradiction:** there the gain was of the full published size and 5% of useless rules could pass. Here the gain is halved and the bar is a main test's.
- **The trap:** 48 industries by trend, partly with borrowed money, had a Sharpe of 1.39 against the market's 0.63 from 1926 to 2024, before costs. Since 2005 the same industries had 0.71 before costs, and 31 sector funds 0.61 after costs, against SPY's 0.59. The funds earned 7.7% a year against 10.0%, with a worst fall of 24% against 55% ([Zarattini and Antonacci](https://concretumgroup.com/wp-content/uploads/2026/02/A-Century-of-Profitable-Industry-Trends.pdf), tables read). A test over the whole century would pass easily on gains that have mostly gone.
- **Proposed rule, not adopted, to be fixed before any look at a long history:** all four must hold. (1) A lead before 2000. (2) All years together, where a year counts half as much for every 20 years it lies back, t 2.83. (3) The years since 2000 alone, after today's costs, t 1.96. (4) A lead above zero since 2016. The third is the real gate: an effect that died in 2000 passes it at most 2.5% of the time, however strong it was. The price: a small gain that is real, like the halved lead of calm stocks, would pass all four only about 5% of the time. Years already used here don't count (US index timing since 1926, month-end and stocks with bonds since 1962, industries partly since 1926).
- **The project's own rules would have to change first:** main tests can't start before 2002-07-31 and judge daily gains (SPEC §7.2). Older years stay open to exploration.
- **Licences:** [Global Factor Data](https://jkpfactors.com/) is under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/legalcode.en), so for non-commercial use only. [French's library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) may be used "as academics would, to produce summary statistics, charts, and figures", and may not be passed on. Choosing what to buy with real money is doubtful under both (the project's reading, not legal advice; [table of sources](own_ideas_long_holds.md#the-calm-core-on-long-history)). Several of the project's earlier studies already used French's data. Ask both in writing before more is loaded or anything based on it steers real money.
- *To reopen:* a published lead of at least about 0.3, buying only, after costs, in years since 2000, on a market not used here. For many countries together, the conditions of draft B hold.

## What was not checked

- No return of any rule. The figures for buying only in approach 2 are the project's conversion of published tables.
- No paper was read in full; many sources only as extracts. Results after 2018 for the two trend speeds and after 2019 for the storm rule were not found.
- Some fund comparisons and search results run past the research cutoff. No rule or number in the drafts uses them.
- Personal tax questions.
