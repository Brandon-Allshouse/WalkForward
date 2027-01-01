# Own ideas: short trades and their costs

Searches from 2026-12-24 to 31: trades within the day and over a few days, near twins, securities with a yardstick, cheaper trading, designs with many small bets, ideas built from the project's own near misses, and quotes and single trades as signals. Terms, marks on sources and what a *chance* means: [how to read it](own_ideas.md#how-to-read-it). All ideas with their status: [own ideas](own_ideas.md#every-idea-and-search).

**On this page:** [very aggressive](#very-aggressive-trades-within-the-day) · [cheaper trading](#can-trading-be-so-cheap-that-an-old-rule-works-after-all) · [near twins](#does-short-selling-open-up-near-twins) · [with a yardstick](#ideas-with-a-yardstick) · [what a test can show](#short-trades-starting-from-what-a-test-can-show) · [weak signals together](#can-several-weak-signals-together-pay-for-one-trade) · [near the close](#cheap-trades-near-the-close-2026-12-26) · [orders that wait](#orders-that-wait-can-they-earn-the-spread-2026-12-26) · [many small bets](#designs-with-many-small-bets-do-they-give-a-test-enough-power-2026-12-27) · [own near misses](#built-from-the-projects-own-near-misses-2026-12-30) · [quotes and single trades](#quote-sizes-off-exchange-trades-and-average-price-prints-2026-12-31)

## Very aggressive trades within the day

32 situations were looked at. **None reaches 5%.**

- **Main finding: the loss limit decides the profit, not the strategy.** One stock can lose 25 to 100% through a halt. If the worst day may cost at most 2%, only 2 to 8% of the account can be in such trades at once. So even a rule that just passes its test earns about $117 a year on $10,000 (the best idea; it rests on assumptions).
- **Raising the stake doesn't help:** three times the size brings about $350 a year and a worst day of 6%.
- **The wildest moves are the worst place for a small account.** From a 4% fall in a liquid stock to a doubling in a tiny one, noise grows about sevenfold and costs tenfold.
- **The best idea here, dropped since: the lonely fall** (3%, skeptic 1%). A liquid stock drops 4% or more within an hour while market and sector stay calm and no report was filed. Wait until its quote is calm, buy, sell after an hour.
  - *For it:* in 2000 to 2002 Nasdaq stocks bought two minutes late still gained 1.27% within the hour after the spread, NYSE stocks 0.26% and not significant ([study](https://arxiv.org/pdf/cond-mat/0406696), read in part).
  - *Against it:* from 2014 to 2019, 31% of extreme one-minute falls in large Nasdaq stocks came back within the next minute ([study](https://econpapers.repec.org/RePEc:eee:quaeco:v:81:y:2021:i:c:p:123-133), extract), before the purchase. And "no report filed" doesn't mean "no news".
  - Expected after costs: about 0 bps. Needed: 15.

## Can trading be so cheap that an old rule works after all?

- **No finished rule deserves a new test for that reason.** Costs decided only three cases: insider purchases, the 15-minute ranking and yesterday's weakest funds.
- **Useful fact:** an order for less than one share gets the full quoted price at Alpaca; an order for one share or more goes to a trading firm, and a fraction in it gets the same price ([staff answer](https://forum.alpaca.markets/t/fractional-order-execution/16562), read). So never send less than one share.
- **Fees:** a day with sales costs about 2 cents through rounding (fees are added up per day). That is 2 bps if only $100 is sold that day.
- **What the project's orders would really cost** may be in Alpaca's public monthly [execution reports](https://alpaca.markets/disclosures/605-reports) from August 2026 on. They are newer than the research cutoff and haven't been opened. **Decided: no exception to the cutoff.** August may be opened from 2027-03-01, all three months (August to October) from 2027-05-01, and only the cost columns. The result can't reopen a finished study.

## Does short selling open up near twins?

- **No. It isn't worth building.** 34 kinds of twins were compared. Where the two sides are cheap to trade, the gap is smaller than the cost. Where the gap is large, one side usually can't be borrowed.
- Even the best one would bring about $100 a year on $10,000, *if* it worked.
- **A test for later ideas:** in the cheapest funds about a sixth of the daily noise between two twins must be passing, elsewhere a third to a half (simulated). Otherwise the costs win.
- *To reopen:* a published result after 2018 with at least 5 bps a trade after real spreads, or short selling built for another reason.

## Ideas with a yardstick

33 kinds of securities whose fair price can be calculated from something else were compared. **None deserves a test; the best has about 2%.**

- **Where dealers can create and redeem fund shares every day,** the gap is smaller than the spread. **Where they can't,** gaps are large but close over months. Holding for a week collects 2 to 3% of the gap and pays a full spread.
- **The best idea here, dropped since: SPY through a look-alike.** Some closed-end funds own large US stocks. Hold one instead of SPY while it is unusually cheap. SPY is then yardstick and benchmark at once, so the test is quiet without short selling.
  - *For it:* from 1985 to 2001 such funds at discounts of 10 to 15% gained 0.72% a month on their own value, before costs ([study](https://www.vassar.edu/sites/default/files/2021-07/economics-VCEWP69.pdf), read in part).
  - *Against it:* the finder's first simulation passed in 27% of cases, because it knew each fund's normal discount. With an estimated one, fees and a wandering normal, 2% are left. Nothing was found from after 2015 for such funds alone.
- **Dead by counting:** small listed bonds held through their last year. Only 28 cases in eleven years; at least 100 are needed.
- **A trap:** official fund values can be hours older than the closing price. A study using them would find gains that never existed. Compare prices of the same second.

## Short trades, starting from what a test can show

The question: in which kinds of short trades could a gain be shown at all, and is there an idea for them? **None is proposed for a test.** Arithmetic on the project's published figures and a few web searches; no return was computed. *Reviewed by the skeptic: table corrected, conclusion holds.* The table is now the [entry check for new ideas](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24).

| Idea | Who pays | Chance | Why not |
|---|---|---|---|
| **Core funds only when a move is large against the spread:** the known 15-minute ranking, only on the wildest fifth of days | People in a hurry on wild days | under 1% | About 1.7 bps before costs, -0.1 to +0.5 after them (estimates): at best a third of the need. The gain was known when the condition was chosen |
| **Insider purchases only where the quote is already narrow,** bought at 09:31 | Holders who sell into the news | under 1% | From 09:31 to 09:45 gain and cost fell together, so probably here too. The idea is closed by its own rule, and all its events are used |
| **Less SPY after a long run of strong nights** | Private optimists who pay up over night | under 1% | Published Sharpe 0.5 to 0.7, 2000 to 2023 ([paper](https://personal.lse.ac.uk/POLK/research/LPS_ClientelePerspectiveOnEquityPremium_20260603.pdf), read in part). Its average has a half-life of seven years, so there are only a handful of independent cases, and the effect is weaker in the second half (t -4.8, then -2.1) |

## Can several weak signals together pay for one trade?

The question: the project's rankings of stocks are real but too weak to pay for a trade alone. Could one book use several at once, for example the three-day reversal with strong nights, and the 15-minute model to choose the moment? **No. Chance under 1% (a judgement), no test.** Recorded figures and a simulation on made-up numbers only; no return computed, no trial. *Reviewed by the skeptic: the sums are right, the text on the ceiling was corrected, the point on opposed rankings was added; the conclusion holds.*

- **Choosing names: the gains don't add up.** The ten best by a sum aren't the ten best of each ranking. Reversal 21 bps and strong nights 6 (three nights of 2.0, t 0.65) give about 21.8 together, not 27, if the two rankings are unrelated. *Open point:* opposed rankings (one high where the other is low) can give more. With these two gains the halved ceiling would reach the need only at a correlation of about -0.8 (-0.7 with the lower error). The correlation wasn't measured.
- **Choosing the moment does add,** because the trade is made anyway. But a stock rarely has a strong 15-minute signal just then; a guess is about 1 bp a trade.
- **The ceiling is out of reach, and halved it is too low.** With a 15-minute signal above the 2 bps bar at both ends of every trade (3.7 and 3.6) and the last half hour (1.8) on top, the gain is 30.9 bps before costs. That is just above what the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) asks for: 28 bps, 2 more than in its table, because choosing the moment means trading away from the close (5.6 instead of 3.4 bps a round trip). But these are the best of many past results, so the check counts half: 0.55 of the need (0.7 with the lower error). About two thirds of it is the old reversal, on days already used.

| Tried before | Result |
|---|---|
| Trade only if the 15-minute forecast is twice the cost ([entry](research_journal/2026-12-17-cost-edge.md)) | At a cost of 8 bps 20 trades in five years, Sharpe 0.10; at 6 bps the 142 trades lost 14.6 bps before costs |
| The same model as a filter for opening breakouts (same entry) | The trades lost 5.5 to 7.2 bps each after costs, whether the forecast was low, middle or high |
| Reversal without the stocks the 15- or 30-minute model ranks lowest ([entry](research_journal/2026-12-19-delayed-reversal-entry.md)) | 3.2 and 2.6 bps a day worse than without the filter, not significant |
| One model for 15 and 30 minutes ([entry](research_journal/2026-12-20-scaled-exit-label.md)) | Sharpe 0.08; 30 minutes alone 0.34 |
| The 15-minute inputs, held to the close ([entry](research_journal/2026-12-20-close-horizon.md)) | The ranking is gone, -6.3 bps a trade after costs |
| Strong nights, kept through the day ([entry](research_journal/2026-12-21-overnight-persistence.md)) | 2.0 bps a day above the average stock, t 0.65 |
| Four weak leads in one account ([entry](research_journal/2026-12-21-weak-lead-portfolio.md)) | Sharpe 0.16, SPY 0.76 |
| 31 weak daily signals in one ranking ([entry](research_journal/2026-12-23-ml-small-caps.md)) | +0.13 bps a day above the average of all eligible stocks, t 0.04 |

*To reopen:* one ranking that lasts for days and passes alone. Then choosing the moment with the 15-minute model is a cheap extra.

## Cheap trades near the close (2026-12-26)

Eight ideas for the time of day at which trading is cheapest; O4 had been refused before, and O2 and O5 to O8 are relatives of tested ideas. Reading and arithmetic only, no backtest. **None passes the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24),** neither at 4 bps a side nor at the measured costs, which aren't approved. The closed ideas held against the same costs are on the [page about costs](ideas_costs.md#does-trading-near-the-close-bring-a-closed-idea-back-2026-12-26). *Share* = the part of the gain that is counted, divided by the need; 1.0 would pass. *(e)* = estimate.

| | Idea | Held | Gain that may be counted on | Share: 4 bps / measured cost | Why not |
|---|---|---|---|---|---|
| O1 | Wild by night, calm by day: a chip fund from close to open, a consumer staples fund by day | always invested | 3.5 bps a day *(e)*, half of a [paper's](https://www.aeaweb.org/conference/2019/preliminary/paper/G852NrtR) figure for US stocks, 1992 to 2016 | 0.1 / 0.3 | Too small: two round trips a day cost 5.9 *(e)* |
| O2 | The 3 weakest of 16 funds, bought at the *same* close at 15:55 | 1 session | none measured; 2.6 bps borrowed from the tested relative | 0.2 / 0.4 | No figure |
| O3 | The 3 strongest sectors instead of SPY in the week before month end and on the day after it | 5 sessions, then 1 | 0.5% a year, half of a [blog's](https://quantpedia.com/sectoral-intramonth-momentum-cycle/) figure (not reviewed; December 1998 to June 2026) | 0.1 / 0.15 *(e)* | Too small: real costs take 0.5% too |
| O4 | **The S&P 500's strongest stocks as a fund,** instead of the whole index | months | 1.4 to 2.0% a year; see below | 0.17 to 0.25 at either cost *(e)* | Can't be shown |
| O5 | Options, capped loss: sell an SPY put spread at 15:55, buy it back at 10:00 | 1 night | about $1 a contract *(e)*, from a [paper](https://fmai.memberclicks.net/assets/docs/Derivatives2025/Terstegge.pdf) (table A.6, hedged puts, 2011 to 2023) | below 0.1 | Too small: one round trip costs $6.39 |
| O6 | The day's worst large stocks from 15:55 to 10:00 (aggressive) | 1 night | 1.1 to 2.2 bps *(e)*, from a [paper](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf) on last *month's* losers, 1993 to 2013 | 0.1 / 0.1 to 0.2 | Too small; a [newer paper](ideas_searches.md#one-search-per-trading-style-2026-12-24) finds the day's losers behind its winners over that night |
| O7 | Trend switch on the same evening instead of a session later | months | no source | - | No figure |
| O8 | A double S&P fund at night, bills by day (aggressive) | 1 night | none beyond the market | - | Too small: SPY's nights are worse than SPY for their risk (Sharpe 0.77 against 0.86, before costs) |

**O4 isn't new here, and the evidence for it is weak:**
- An index of large companies with strong past prices was refused on 2026-12-24; its provider's own fact sheet, which was read, shows [no lead over the last ten years](known_approaches.md#holding-for-months-how-it-would-be-tested-and-what-can-be-shown).
- The lead assumed here, 2.7% a year on average for two funds, comes from comparison pages of which only search summaries were seen, and they disagree with each other and with that fact sheet. The better fund alone (4%) would reach 0.25 to 0.4, but it was picked afterwards.
- *Half or three quarters?* Three quarters give 2.0% and 0.25. The project's rule allows them only if two papers with dates are named; they weren't, so half (1.4%, 0.17) is the figure that counts.
- With a swing of 9% a year against SPY *(e)*, an even chance in a test would take about 175 years at 2.0% and 415 at 1.4%. Owning such a fund would be a preference, not a proven strategy.
- **Its final test is no longer fully unseen** ([SPEC](SPEC.md) §9.4).

*What would reopen O1, O2 and O4:* the [search map](search_map.md#look-again-when), table C. *Sources:* the figures for O1, O3, O5 and O6 were looked up again in the papers and the blog; the step from their figures to the project's is an estimate. The figures behind O3 and O4 run past the research cutoff and were used only to refuse.

## Orders that wait: can they earn the spread? (2026-12-26)

**No study.** Reading and arithmetic only, checked by a second reader; no return was computed. *Half-spread* = from the middle price to the price paid.

- **Read: private investors** ([27 million orders, 300 stocks, May 2020](https://afajof.org/management/viewp.php?n=154140), table 5, version of December 2024). Missed orders are counted as bought at the other side's quote. Orders at the best quote still cost 0.5 bps, orders that trade at once 1.1. Orders further from the price did better than free: -3.7 bps up to five spreads away, -20 beyond. The authors call that pay for providing liquidity. It is one restless month, so it isn't counted on.
- **Read: institutions** ([2012 to 2016](https://conference.nber.org/conf_papers/f145256/f145256.pdf)). 31% of their waiting limit orders were filled, and within ten seconds of a fill the price had moved 2.0 bps against them on average.
- **Computed: break-even.** If prices have no memory and a missed order is bought at once afterwards, waiting is free only when half of *all* orders are filled without the price moving on.
- **Computed: how much waiting saves is uncertain.** The project's [one test](research_journal/2026-12-22-passive-orders.md), with missed orders bought later, saved 11% of the half-spread, 41% at the upper end of the 95% range, and the saving isn't clearly different from zero. The private investors' figures give about 83% against paying the full quote. They had no signal; the project's missed orders were the winners.
- **Computed: the 14 classes of the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24).** With half the recorded gain (for closed-end funds half of an assumed one), 13 fail even if trading were free. The 16 sector funds would have to *earn* 1.9 bps a round trip; they pay 5.0. The exception, small and mid-size stocks on the day of an event, needs 94% of its costs gone. It was stopped at [real prices](research_journal/2026-12-22-insider-real-costs.md), and nothing here changes that.
- **Assumed:** that a saving measured elsewhere carries over to the project's orders. How Alpaca's trading firms fill waiting orders isn't known. Its staff wrote in 2023 that they generally don't display them ([forum](https://forum.alpaca.markets/t/alpaca-limit-orders-not-executing-in-paper-account/12032)).
- **Not answered:** small funds with wide spreads (no study found), and orders at the middle price at Alpaca. For an idea that passes the entry check at full costs, waiting may be a small extra, measured on its own trades.
- *What would reopen it:* the [search map](search_map.md#look-again-when), table C.

## Designs with many small bets: do they give a test enough power? (2026-12-27)

**No study.** Published figures and arithmetic only, checked by a second reader; no return was computed on the project's data, nothing was registered, and the trial count stays at 32,482. The question: a test sees a gain more easily if it comes from hundreds of small bets. Is there such an idea with a chance above 10%? **None of 14.**

**What a test asks for.** *Ratio* = the yearly gain after costs divided by its yearly swing. For an even chance in the first part of the easiest main test (2.83 errors):

| Years of data nobody here has used | 1 | 2.5 | 3 | 5 | 10 |
|---|---|---|---|---|---|
| Ratio needed | 2.8 | 1.8 | 1.6 | 1.3 | 0.9 |
| So a source must show about twice that, because half is counted | 5.7 | 3.6 | 3.3 | 2.5 | 1.8 |

- **More bets shrink the swing, not the cost.** Every extra trade pays the spread again.
- **Relatives have used the project's prices of stocks and funds since 2016.** A new idea on them has two to three unused years at best. The half of the companies ranked 101 to 1,500 that is kept for main tests doesn't change this: earlier studies saw both halves.

**The nearest: many small bets on large US stocks** ("statistical arbitrage"). Every day a model takes the moves of the market and of industries out of each stock's return, buys some of what is left over and sells some short, for one to a few days.
- *For it:* a [preprint of 2025](https://arxiv.org/html/2510.11616v1) (read) shows a ratio of 4.0 before and 2.3 after 5 bps a trade, 500 largest stocks, 1998 to 2021. An [earlier paper](https://ar5iv.labs.arxiv.org/html/2106.04028) (read in part) had about 0.9 to 1.2 after costs, 2002 to 2016.
- *Against it:*
  - In the same preprint a simple formula loses after costs.
  - [Another model](https://arxiv.org/pdf/2309.02205) (read in part) did worse in recent years, above all 2015 to 2019.
  - Six common models that trade at the next open reach only -0.20 to 0.68 from 2016 to 2024, buying only ([preprint](https://arxiv.org/pdf/2605.23959), read in part; its list of shares probably holds survivors only, which flatters).
  - A [student project](https://ideas.repec.org/p/arx/papers/2412.11432.html) that repeats the earlier paper for 2016 to 2024 finds ratios above 10 in some tests and doubts them itself (summary).
- *The sum (estimates):* half the gain, less 2 to 4 bps a side, leaves 3.4 to 5.7% a year at a swing of 4.2 to 5.5%, so a ratio of 0.6 to 1.4. If that half is real, it passes in 3 to 25% of cases on 2024 to mid-2026 and in 4 to 32% on three new years. **Overall about 4 to 5%, a judgement:** nobody has shown that the gain is still there.
- *And it couldn't be run here:* it needs short sales, which stay off, and dozens of shares on each side. The project's close relatives failed: [buying losers and shorting winners](../README.md#reversal-buying-what-fell) and [falls beyond the market's own](research_journal/2026-12-21-residual-reversal.md).
- *Look again when* an independent study shows a ratio of at least 2 after costs on years after 2021, with vanished companies and with trades after the signal, **and** there are about ten years of prices no relative has used. With three such years it would have to show about 3.3.
- *Following it on new days instead?* Also no ([why](research_journal/2026-12-27-forward-rules.md)).

**The other 13.** *Kept* = half the published ratio. *Chance* = passing with that half, even with ten unused years. *(x)* = extract or summary only, *(j)* = judgement. "The yardstick" = the last row of the table above, in the column for the unused years there are then.

| Idea | Published | Kept; chance | Why not | Look again when |
|---|---|---|---|---|
| The same with a simple formula | 1.44 after costs, 1997 to 2007, but 0.9 from 2003 on ([paper](https://math.nyu.edu/~avellane/AvellanedaLeeStatArb071008.pdf), abstract) | below 0; about 0 | Loses after costs in the preprint above | It pays after costs in years after 2016, at the yardstick |
| Funds after unusual inflows, one day | 0.88 after costs, 2012 to 2016 ([summary](https://quantpedia.com/?p=23023)) | 0.44; 7 to 8% | Too weak, five old years, and at the costs of dealers who create fund shares | At the yardstick after 2016, for an ordinary buyer |
| Funds investors leave against funds they enter, one month | 1.5% a month, 2007 to 2016 ([draft](https://aeaweb.org/conference/2018/preliminary/paper/HGzHsdRe), read in part) | about 0.1% a month without leveraged funds; under 3% *(j)* | Mostly leveraged and inverse funds; without them 0.19% a month. A month is too long for a main test that leads to a promotion | At the yardstick without leveraged funds, held for at most seven sessions |
| Funds above or below their own value | About 7% a year *before* costs ([summary](https://rpc.cfainstitute.org/research/financial-analysts-journal/2017/detecting-etf-mispricing)) | not known; about 1% *(j)* | Lives in funds whose home market is shut or whose holdings hardly trade, where the value is stale and trading is dear | At the yardstick after real spreads, after 2016 |
| Pairs of similar funds | Up to 11% a year, 2000 to 2024 *(x)*; the [abstract](https://ideas.repec.org/a/pal/assmgt/v26y2025i5d10.1057_s41260-025-00416-0.html) gives no figure | not known; about 2% *(j)* | "Up to" is the best case. [Closed here](own_ideas_rejected.md#near-twins-one-side-bought-the-other-sold-short) as near twins | The *average* pair, chosen beforehand, reaches the yardstick |
| Five short-term signals joined | Over 6% a year beyond known effects after 25 bps, both sides, 1985 to 2021, large companies worldwide ([seller's article](https://www.robeco.com/en-uk/insights/2022/05/beyond-fama-french-alpha-from-short-term-signals)) | about 0.4 at an assumed swing of 8%; about 5% | Too weak; needs past analyst estimates | At the yardstick after 2016, and the estimates are free |
| Against the overnight gap, within the day | A gain before costs, 2011 to 2024 *(x)* | below 0; about 0 | Negative after costs *(x)* | A gain after costs, bought at a price *after* the gap is known |
| Index options sold with a limited loss, many a year | Beyond their market risk nothing since about 2010 ([paper](https://www.chicagofed.org/-/media/publications/working-papers/2025/wp2025-17.pdf?sc_lang=en), read in part) | about 0; about 0 | No sign that buyers still overpay | A gain beyond the market's part at quoted prices, after 2020 |
| Index options that expire the same day, sold with a limited loss | A tiny premium *(x)* | below 0; about 0 | Costs; quotes within the day must be bought | As above, and the quotes are bought for another reason |
| Options sold across bond, gold and stock funds | No study after costs found | none | No figure; four spreads a trade | A study of funds after costs, at the yardstick |
| Options of single stocks, chosen by a model | A profit after costs, 1996 to 2020 ([paper](https://libra.unine.ch/server/api/core/bitstreams/22f02a64-96bf-4bdb-801d-6734fce4f7c7/content), abstract) | not known | Hundreds of contracts at once, bought and sold; past quotes cost money | A version with few contracts and a limited loss, after 2020 |
| Short an option-income fund, long its stock | They lag their stocks *(x)* | none; about 0 *(j)* | Mostly just less exposure; about three years of data; a short sale | A figure after hedging and loan fees, over five years |
| Cash takeovers, 15 at a time | Funds kept 0.6 to 1.8% a year above bills *(x)* | about 0.4; about 6% | [Closed twice](own_ideas_small_accounts_new_data.md#known-end-values-against-treasury-bills); one break costs about 1.6% | The [condition there](ideas_by_topic.md#calendar-flows-and-funds): 0.6% a month after costs, after 2010 |

**What this teaches:** a design with enough bets and years nobody has used rarely come together. New ground would be a cheap price history from before 2016 that includes vanished companies. What one costs, and whether its terms allow the project's use, isn't looked up yet.

*Limits:* the chances assume bell-shaped returns and count only the first of the main test's three parts, so real ones are lower.

## Built from the project's own near misses (2026-12-30)

**None passes, and none deserves a main test now.** Five ideas put together from finished studies that gained before costs or moved little with SPY. Reading and arithmetic only (one web search, one paper read in part); no price or return was opened, no backtest, no trial added. All five are closed first because a close relative failed; as variants of tested ideas they can't be explored as new ones either. A second agent recomputed the figures, traced them to the studies, read the paper and corrected the text; no person has reviewed it.

*Kept* = half the gain on record. Kept, needed and costs in bps before costs; costs are one round trip. *(e)* = estimate or assumption.

| | Idea | Cases a year | Kept | Needed | Costs | Kept / needed | Also refused because | Look again when |
|---|---|---|---|---|---|---|---|---|
| 1 | **Month-end cycle:** hold the month's loser of SPY and TLT (long Treasuries) into the last close, then the winner for the first four sessions (the nearest) | 12 months, two holds each | 32 a month since 2016 | 70 | 6 for both holds | 0.46; 0.73 on all years since 2002 | Can't be shown; the US years are used up | A source shows, buying only and after 2015, about 140 bps a month before costs for the whole cycle, or about the same in countries not used here, with dates fixed beforehand |
| 2 | **Stocks that open far above SPY's own gap, beside SPY** instead of in its place, within the day | about 145 trades | 12 | 46 | about 10 | 0.26 | Too small: doubled costs aren't covered | After 2015, large stocks, buying only, at a price after the first 15 minutes: about 92 bps a trade, or about 40 with several thousand cases |
| 3 | **A third of the money in a fund that moves three times as much as SPY, two thirds in the trend mix** | held always | about 0 a year after the frame's cost *(e)* | far above | about 0.7% of the account a year | about 0 | Too small; rests on gold; held too long | No condition named. The frame alone still [waits for a quiet rule](own_ideas_best.md#the-best-ideas) |
| 4 | **Canada at month end, shares only:** the fund EWC, three sessions, when Canadian shares trail bonds for the month | about 4 *(e)* | 13 | 89 or more | 1.3 to 6 *(e)* | 0.15 or less | Can't be shown: far too few dates; picked as the best of four countries | A source with data after 2015 names the rule and shows about 180 bps a case for the shares alone |
| 5 | **Yesterday's weakest funds, bought only with money that must be reinvested anyway** | about 250 purchases of a fifth of the account | 2.0 to 2.6 | 9.5 or more | 5.0 | at most 0.3 | Too small: below one round trip | As for [these funds at the same close](search_map.md#look-again-when) |

- **With the whole gain, not halved,** all five still miss their need. Only idea 1 would reach it on all years since 2002 (t about 4.3), and those years were used to find both halves.
- **Idea 1:** both halves are finished studies, the loser from [one screen](research_journal/2026-12-22-ten-odd-ideas.md), the winner from [another](research_journal/2026-12-22-seven-flow-ideas.md). Since 2016 they gained 3.3% (t 1.77) and 3.7% a year (t 1.86) after costs.
  - Together that would be about 7.0% a year, t about 2.6, *if* the halves are unrelated. That was assumed, not measured; if they move together by 0.3, t is about 2.25.
  - *Strongest arguments against:* the second half failed in [four other countries](research_journal/2026-12-22-flow-follow-ups.md) (t 0.61, 1.65 needed), and two near misses picked from the same years usually have a higher t together than either alone.
  - A [paper of January 2026](https://www.edhec.edu/sites/default/files/2026-03/Scientific%20paper.%20ssrn-5122748.pdf) (read in part) supports the mechanism: funds with fixed shares of stocks and bonds push prices before the month ends, and by its estimates nearly all of the push is gone within 15 days. It covers 1997 to 2023; no figure for buying only or for the years after 2015 was found in it.
  - If half the gain is real, an even chance to show it takes about 63 years at the swing since 2016. The 6 bps are what the studies charged; at today's default of 4 bps a side both holds cost 16.
- **Idea 2:** the [study](research_journal/2026-12-18-relative-gaps.md) has 24.5 bps before and 16.3 after costs on 694 trades, t 1.35, and random entries in the same stocks on the same days did as well at the bar used. It hardly moves with SPY (0.17). May 2016 to July 2020 wasn't used by this rule, but those years couldn't show a gain of this size: under 1% chance if half is real.
- **Idea 3:** the [trend mix](research_journal/2026-12-22-diversified-core.md) has a Sharpe of 0.65 against SPY's 0.75 since 2016, and 0.39 without gold's gain since 2005. Its correlation with SPY isn't published; 0.5 to 0.7 is assumed.
- **Idea 4:** Canada alone had +2.7% a year since 2016 (t 2.58), shares and bonds mixed; the four countries together +0.6% (t 0.64) ([study](research_journal/2026-12-22-month-end-abroad.md)). EWC's spread isn't measured. How often Canadian shares were the month's loser wasn't counted: about four cases a year is the US figure (39 of [122 months](research_journal/2026-12-22-month-end-tradable.md)) applied to Canada. The verdict doesn't rest on it: even with 12 cases a year at least 52 bps are needed, and 13 are kept.
- **Idea 5:** the [gain on record](research_journal/2026-12-22-yesterdays-losers.md) is 4.0 to 5.2 bps a session before costs. Even after the 0.8 bps saved on the trade in SPY that it replaces, the kept part is below the costs.
- **What it teaches:** lower costs alone would save none of the five. Ideas 2, 3 and 5 don't cover their costs twice, and even at no cost at all every kept part stays below what the noise asks for. Little movement with SPY helps only where a gain is shown.
- *Not checked:* how the two halves of idea 1 move together, the trend mix's correlation with SPY, whether another study touched large stocks' mornings from May 2016 to July 2020 (none with a gap rule was found by keyword), and the registry itself.

## Quote sizes, off-exchange trades and average-price prints (2026-12-31)

**None of three passes the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24).** The question: do free quotes and single trades hold a signal for trades within the day? Reading and arithmetic only, corrected by a second reader; no price or return opened, no trial added.

In bps a trade, before costs. *Kept* = half the gain. *Costs* = one round trip at measured quotes: 2.8 a side, or 6.4 at 09:35 and 1.6 at the close. The need of 12 assumes an error of about 2.2 *(e)*: 2.83 x 2.2 + 5.6. *(e)* = estimate or assumption.

| Idea | Gain, buying only | Kept | Needed | Costs | Why not | Look again when: after 2015, buying only |
|---|---|---|---|---|---|---|
| **Quote sizes in the 15-minute ranking:** prefer stocks with more shares waiting on the buying side | 5.2 *(e)*, if the sizes were as good as the whole present model and unrelated to it | 2.6 | 11 | 5.6 | No figure. Even this generous assumption is below one round trip | 22 bps in 15 minutes, from sizes at least 15 minutes old |
| **Sold off-exchange yesterday:** buy at 09:35 what was sold unusually heavily off the exchanges the day before, sell at 15:57 | 3 weighted by company size, 7 with equal weights *(e)* | 1.5 to 3.5 | 16 | 8.0 | Too small: below one round trip. Refused before, [in one line](own_ideas_rejected.md#within-the-day) | 32 bps from 09:35 to the close, large stocks |
| **After a large average-price print:** a big seller may be finished; buy 15 minutes later, hold two hours | None for the rule. Ceiling 3.3 to 10.5 *(e)*, for orders of 1 to 10% of the day's volume | at most 1.7 to 5.3 | 12 *(e)* | 5.6 | No figure | 24 bps in the two hours after such prints, large stocks |

- **Quote sizes:** the ranking earns 3.7 bps a trade. To reach 11 without any halving its IC (how well it ranks) would have to triple, from 0.019 to about 0.058 (both with prices carried forward; between real trades [it is about 0.011](research_journal/2026-12-31-audit-15-minute-ranking.md)). A [study of 100 large stocks](https://arxiv.org/pdf/2112.13213v3), 2017 to 2019 (read in part), finds that order flow at the quotes, a relative of the sizes, predicts for "up to several minutes". Its gains are before costs, bought and sold short. As one input of a later model the sizes stay possible ([roadmap](roadmap.md#builds-that-would-open-new-tests)).
- **Sold off-exchange:** a [working paper](https://afajof.org/management/viewp.php?n=199416) (2014 to 2022, read in part) has 10 bps from open to close weighted by size and 22 with equal weights, bought and sold short together, beyond usual factors. Of that 4 and 8 come in the first five minutes. The bought side isn't shown; an even split is assumed. If it earned everything, the kept 3 to 7 would still be below one round trip. The equal weights include small shares from $1 up, which usually cost far more than 8 bps to trade. The need is below the 21 in the [map](ideas_entry_check.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) because buying at 09:35 is cheaper than at the open.
- **Average-price prints:** such a print can mean that a broker has finished a client's order. It doesn't say whether the client bought or sold.
  - *The ceiling:* an order moves the price by about 0.5 times the day's swing times the square root of its share of the day's volume ([Bouchaud 2022](https://arxiv.org/pdf/2108.00242), equation 1, US stocks). About a third of that is given back by the evening ([Bucci and others](https://arxiv.org/abs/1901.05332), summary). A swing of 2% a day is assumed.
  - *How far it holds:* with the published 0.5 no order up to 10% reaches the need, at any swing. With a factor of 1, an order of 10% would, in stocks that swing more than about 2.6% a day (if the noise grows with the swing). So the missing figure decides, not the ceiling.
  - *Relatives refused before:* [the steady seller goes home](own_ideas_rejected.md#stocks-and-funds-held-for-days), and [unusual trade sizes or average prices](own_ideas_small_accounts_new_data.md#starting-from-the-stored-data).
- **The free plan's delay doesn't decide any of the three.** Full-market data are free only once they are [15 minutes old](https://docs.alpaca.markets/us/docs/about-market-data-api.md); live there is one exchange, IEX. Paid live data remove the wait, not the costs.
- **Prints of the opening auction: no figure, which is no evidence against them.** The project measured only [the first minute afterwards](research_journal/2026-12-22-opening-auction-cost.md#4-not-being-in-the-auction), for one strategy's orders: no drift on average (-0.02 bps at 09:31, range -3.2 to +3.1). Later minutes and unusually large auctions weren't measured. The print can be read for free from about 09:45.
- *Not checked:* how many average-price prints there are and when they are reported, spreads at the moments of these trades, and whether old quotes give sizes in one unit for all years.
