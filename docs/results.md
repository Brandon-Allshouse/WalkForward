# Results in detail

**A snapshot of 2026-12-24.** This is the text that stood in the README under "Results so far" until then, word for word; only links and headings were changed. It isn't updated any more, except for the first trades of two paper sleeves, the model sleeve and `muni_new_year`, and the list of points below.
For the current state use the [README's tables](../README.md#results-so-far), for a study its entry, listed in the [journal](journal.md).

**Points where this text is unclear or differs from the entries** (found while the tables were made, the last three on 2026-12-30; the entries count):
- "7 of 8" regime gates lower the reversal's Sharpe: at normal costs it was 6 of 8. The gate on market breadth reached 0.74 against 0.67, but fell to 0.45 against 0.71 at doubled costs and failed ([entry](research_journal/2026-12-18-regime-filters.md)).
- In the table of 2026-12-22, the second number of "30-minute model with orders that wait at the bid" (-0.48) isn't the result at doubled costs. It is a harsher assumption about which orders get filled ([entry](research_journal/2026-12-22-passive-orders.md)).
- The champion's first walk-forward run is given as +270% against SPY's +223%. The later rerun, which the studies compare with, has +276.5% against +220.8%, with the same Sharpe ([entry](research_journal/2026-12-18-regime-filters.md)).
- The baselines are introduced with one Sharpe for SPY, 0.90. The two reversal backtests cover slightly other years, in which SPY had 0.91 ([archive](progress_archive.md), milestone 3).
- The market-neutral reversal's 0.20 and +18% are slightly too high: it was short XLF on 2016-09-19 and never paid the XLRE shares that were distributed. Without this error about 0.18 and +16%, an estimate by arithmetic, not a new run. The verdict stays ([progress](progress.md), "Dividends that Alpaca lists wrongly").
- "Paper trading started 2026-12-16": on that day the services started and `orb_probe` got its first fills. The champion decided that evening and sent its first orders for the open of 2026-12-17, the first day that counts for both in `configs/system.yaml`.
- The champion's figures (0.67, and about 0.59 on corrected data) assume 4 bps a side; the measured spread at 09:31 is about 9. At the 9.7 bps quoted on three paper mornings the 0.59 would be about 0.39, range 0.34 to 0.47 by judgement ([what that means](ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)).
- The champion's 0.59 is the result of 15 start days held side by side. A single account corresponds to the mean of the single starts, 0.51 (range 0.20 to 0.86). At 2x costs the 0.59 becomes 0.45, by arithmetic on the picks made at 1x, not a new run ([recomputation](research_journal/checks/2026-12-30-recomputation-main-results.md#champion-15-reference-runs)).
- The trend in municipal bonds since 2016 depends on two years: without 2020 and 2022 it is +0.9% a year (t 1.43) instead of +3.1% (t 3.85) ([recomputation](research_journal/checks/2026-12-30-recomputation-main-results.md#leads)).
- The municipal funds at New Year without 2008 and 2009: +69 bps, t 2.35, below the 80 bps its rule asked of all 19 years together ([recomputation](research_journal/checks/2026-12-30-recomputation-main-results.md#municipal-funds-at-new-year)).

All of these are after costs, on research data (2016 to mid-2026). Failures stay on the board.

## Baseline strategies

**Baseline strategies** (milestone 3). Buy-and-hold SPY: Sharpe 0.90, +338%.

| Strategy | Sharpe | Return | Max drawdown | Verdict |
|---|---|---|---|---|
| Cross-sectional reversal, stocks (walk-forward, from 2018) | 0.67 | +270% | −55% | more return than SPY over those years (0.86 / +223%), much worse risk |
| Cross-sectional reversal, stocks | 0.49 | +159% | −48% | behind SPY |
| RSI(2), core ETFs | 0.20 | +9% | −15% | behind |
| Cross-sectional reversal, market-neutral | 0.20 | +18% | −21% | behind |
| Overnight drift, index ETFs | −0.65 | −29% | −31% | real gross edge, eaten by costs |
| Opening range breakout, core ETFs | −2.40 | −81% | −82% | no edge |
| VWAP reversion, core ETFs | −6.13 | −98% | −98% | no edge |

This table shows 1x costs only. The 0.67 leaves out a loss on one delisted stock; with it, it would be about 0.66.

## Own models

**The project's own models** (milestone 5):
- **15-minute models** rank stocks better than chance. The lean
  price-action/relative/regime model has an IC of +0.019 (t 15.5), measured with
  prices carried forward through minutes without a trade. Scored between real trades, the same predictions
  keep about 54% of it, and a model trained on those prices 39%
  ([audit](research_journal/2026-12-31-audit-15-minute-ranking.md)). The edge is 1–2 basis points
  against an assumed 8 bps round trip, so it barely trades. Trained on real trades, the best tenth
  earns 0.79 bps more than the worst before costs. The few trades it picks at an assumed round trip of
  2 or 4 bps earn 2.4 or 4.5 bps before costs, much of it the market's own move; the 4.5 can't be told
  from zero ([three figures, what each measures](research_journal/2026-12-31-audit-15-minute-ranking.md#results)).
- **What costs would make it work:** that model reaches Sharpe 0.72 at 2 bps round trip and 0.57 at
  4 bps. The 0.57 is fragile: 0.45 without 49 of its 310 stocks, 0.26 when also trained without them.
- **Measured costs so far:** spreads on liquid ETFs are 0.2–1.4 bps per side. For the 100 largest
  stocks the median is about 5 bps per side at 09:35, 2 around midday and 1 just before the close.
- **60-minute LightGBM:** +6.5 bps per trade before costs, just short of break-even.
- **Daily models:** no signal beyond the market's own movement, with ridge or LightGBM.
- **30-minute model:** keeps more of the edge than the 15-minute one at 6–8 bps round trip (Sharpe
  0.34 at 8 bps), less at 2–4. Shorting doesn't help unless costs are ~2 bps.

## Opening gaps, regime gates and the champion

**Opening gaps** (event-driven intraday, long only, 2021–2026 out of sample; SPY Sharpe 0.78):
- Gap-and-go: +9.6 bps a trade after costs, Sharpe 0.39, no better than random entries on the same
  days. Gap reversal loses before costs: gap-downs keep falling.
- Gaps net of the market's or the sector's gap: the best is market-relative (+16.3 bps a trade,
  Sharpe 0.56), still below SPY and not significant. The aggressive, concentrated version loses to SPY
  with a −35% drawdown.

**Regime gates** (8 gates each on the champion and ORB, walk-forward at 1x and 2x costs): 7 of 8 lower the
reversal's Sharpe and none rescues ORB. Only a volatility-rank gate (off when SPY's volatility is in
the top fifth of its past year) passed: Sharpe 0.88 vs 0.67, max drawdown −32% vs −55%, but the gain
sits in 2018–2021 and is not significant. A lead, not an edge. Trading *more* in high volatility (as the
reversal literature suggests) fails on the project's long-only champion, which is mostly market beta in stress; half
gross in the top fifth instead of off is the same weak lead (Sharpe 0.86, max drawdown −44%), and choosing
the gate per training window helps only at 1x costs. Buying the reversal's picks at 09:45 instead of the
open lifts its Sharpe (0.99 vs 0.54 over 2022–2026) but is not significant (t 1.70) and comes mostly from
exposure: at a rebalance the buys are checked before that rebalance's sells fill, so the open entry runs
~70% invested (paper invests even less, about 55%: it adds a rebalance's purchases up and refuses what no longer fits). Re-measured on the corrected list at measured costs, over all three
start dates, its Sharpe is 0.86 on the same years against SPY's 1.14, and 0.57 against 1.01 since July 2020. Skipping the intraday models' bottom picks does not help.

**The champion's reference** is the average over 15 start dates, because one run depends on the session its
rebalance cycle starts on (`wf phases`). On the original top-100 list that was a Sharpe of 0.68 at 1x costs. On a
corrected list, with the stocks that later collapsed or vanished and without duplicates, it was 0.43. With 779 closing prices and several endings corrected since,
it is about **0.59** (2026-12-23), with a -44% drawdown, against 0.85 for SPY. Most of that step is luck in the choice of parameters. The signal is the same on both; the half-yearly choice of parameters is mostly noise.

## Studies of 2026-12-21 and 2026-12-22

**Also tested by 2026-12-21, all falsified:** staggered, residual, volume-conditioned and sells-first versions of
the reversal, and blends of it with SPY; post-earnings drift in the top 100; calendar effects, first-half-hour and
big-move-day momentum on SPY/QQQ; the overnight-intraday tug of war and overnight persistence; the 15-minute
ranker on ETFs, held to the close or with a scaled exit; and the weak leads combined in one portfolio.

**Tested 2026-12-22 at measured costs, none beats SPY** (Sharpe about 0.85 from 2018, 0.80 from 2021):

| Study | Sharpe at 1x / 2x costs |
|---|---|
| Reversal, mid / small caps, at the close | −0.00 / −0.36 and −0.11 / −0.70 |
| Post-earnings drift, mid / small caps | 0.16 / −0.05 and −0.02 / −0.43 |
| The champion's signal, traded at the close / at the open | 0.48 / 0.05 and −0.30 / −1.49 |
| Short-term momentum, mid caps, six sessions | 0.05 / −0.14 |
| First close above a one-year range, mid caps, six sessions | −0.17 / −0.44 |
| 30-minute model, $1,000 cash account | 0.08 / −0.60 |
| Aggressive: earnings-morning gap-ups, two positions | 0.10 / −0.13 |
| Selling SPY put spreads, five sessions (2024 on; SPY 1.06)* | 0.35 / −0.12 |
| 30-minute model with orders that wait at the bid, at real quotes | 0.01 / −0.48 |

\* In excess of T-bills, for SPY too (without that, SPY is at about 1.33). The other rows are not.

The 30-minute model is the only new one whose picks beat random ones: it earns 8.1 bps a trade and pays 7.3.
At real quotes that cost was 9.8, and orders that wait for a better price miss the winners, so this version failed.
The champion's signal would reach only 0.89 with no trading costs at all, so it stays on paper as a reference.
Selling options earned the market's direction and no premium of its own. On 18 years of real index option quotes,
seven strategies (put spreads, condors, straddles, calendars) all fell short of SPY; the premium before costs ended around 2013.
Four more, held to expiry over one to five sessions, failed too: the put spread won 82% of its trades and still lost money.
A third batch of five failed as well. Put spreads sold over weekends only earned $3.06 a trade before costs but paid $6.39,
and held to expiry, to pay the spread once, they earned nothing even before costs.
Five more rules failed too. One, selling a put and buying a call, hedged with shares, earned $6.93 a trade before costs (t 3.74), but mostly as interest on the short sale,
which small accounts usually aren't paid; without it $1.20 (t 1.93) against $11.97 of costs: a weak lead at best. Held to expiry it earned nothing. Insuring SPY with puts was worse than simply owning less SPY.

Stocks that company insiders buy jump at the next open and give nothing more over five sessions; a small rise between that
open and the close (+27 bps over SPY before costs) was the lead. At real quotes it is closed: bought at 09:31, the shares gained 31.7 bps before costs
and paid 28.3, which leaves 3.4, only 1.1 more than SPY in the same minutes. Buyback announcements fail: the stock jumps on the day (+1.4%) and nothing follows.
The ten worst large stocks of the day, bought for the last half hour, rose by 1.6 bps and cost 5.8. SPY in the same half hour, traded in the day's direction when option dealers are short, earned 0.8 bps before 2 of costs; the size published for futures is ruled out for the funds. Overnight gaps with a company filing were closed without a run: a round trip costs 29.9 bps at real quotes, twice what was allowed. So no idea is left for a main test in January 2027, and its points stay unspent.

SPY over the night before the monthly option settlement, a published effect, failed: nothing is left since 2022 (-3.4 bps a night after costs), and QQQ and IWM fail too. In 2003-2021, the years of the paper, it earned +14.6.

## The two passes

**Month-end rebalancing** is the first idea to pass on data not used to find it. Large funds sell what rose before a month ends, so the
month's loser of stocks and bonds gains in its last sessions: in Germany, Japan, Canada and Australia together +2.4% a year beyond holding both since 2002 (t 2.97).
**Recent years don't confirm it:** since 2016 it is +0.6% a year (t 0.64), without Canada -0.2% (t -0.15); Canada alone still shows +2.7% (t 2.58). In the US it is weak since 2016 too (t 1.77).
It must be sold at the month's last close; an ordinary order in the last two minutes gets that price on average. It is not on paper: a shadow without orders (`month_end_switch_shadow`) runs since 2026-12-22; paper orders would also need changes in protected live files.

**Municipal closed-end funds at New Year** are the second pass: sold for tax reasons in December, they recover in January. Nine sessions once a year earned
+1.5% beyond an ordinary municipal fund, net of assumed costs (19 years, t 2.19), but only about +0.6% since 2020, and only funds that still exist were tested.
The funds are leveraged, and net of that exposure the gain is not significant (t 1.58 to 1.90 depending on the method; without 2009 t 1.20 to 1.68).
The owner approved it for paper only, to collect data and not as a proven strategy, as the one exception to the five-session limit. Real spreads are lower than
assumed (7.7 bps a side, not 20). Its paper sleeve (`muni_new_year`) runs since 2026-12-22, decided for the first time on 2026-12-24 and bought on 2026-12-28 and 2026-12-29.

**How far "written beforehand" can be trusted:** for 22 studies of 2026-12-22, this municipal one and the month-end studies included, the first trial was logged 3 to 107 seconds after the time stated for the written rules, and no entry
was in git before its results. That no return was seen before the rules were fixed rests on the project's word. From now on an entry and its script are committed before the study runs.

**Luck:** about 200 trials were run in that one afternoon alone, both passes among them. With so many, a few results at a t of about 2 are expected by luck.

## More studies of 2026-12-22 and 2026-12-23

**Trading funds every day or week:** none of eight rules passes. Sector funds that fell most one day rebound the next, on unseen data too but mostly in older years, by about
what trading costs: +10.2% a year before the measured spreads, -0.5% after. At real
opening-auction prices +13.8% (since 2018) shrinks to +4.7% after an estimated charge, not significant. Held only for the first
half hour it fails even before costs. The open-to-open effect stays a lead before costs.
Alpaca's plan page doesn't include auction orders in the commission-free plan (they need $30,000 and a commission; not confirmed with Alpaca), so a $1,000 live account probably can't trade it that way.

**Cheaper trading** doesn't rescue the effects that costs destroyed: few of them are certain enough even before costs, and none of the well-measured ones would be significant at a cost that can be expected.

**Trading single stocks several times a week:** none of five rules passes. Buying sharp falls without a company filing, and small companies that lag their industry, stays slightly
positive after costs, but can't be told from chance (t 0.87 and 0.67) and doesn't beat its own exposure to SPY: weak hints, not leads.

A failed test rules out that version, not its category: tests go on in stocks, funds and options until something wins.

**Other ideas of that afternoon, all short of SPY or of their own rules:** index funds after a weak close, a bitcoin ETF only at night, Nasdaq breakouts (also at three times),
stocks before expected earnings and dividends, ten calendar and fear rules, threshold rebalancing, seven flow ideas and six intraday ideas on funds. Holding less of the
market when it is volatile or below its 200-day average roughly halves the worst fall, for a lower return: a way to size a position, not an edge.
One account switching between published calendar effects earned less than holding the index in five other countries (5.5% against 6.7% a year since 1989). Beyond its small market exposure that is
+3.4% a year (t 3.29), but it has faded since 2007 (t 1.27), and in the US nothing is left.

A weekly mix of stocks, Treasuries, property and gold (four rules, one of them aggressive with 3x funds) lowers risk, but since 2016 it did no better per unit of risk than SPY plus cash. The test was too weak to prove that
diversifying doesn't help.

Funds and stocks that should follow a related market late (gold to miners, giants to smaller companies, bitcoin to a crypto stock) lost even before costs. Buying an inverse Nasdaq fund after bitcoin falls gained a little before
costs, not significantly, and lost after them.

Owning bitcoin only while it trends up (aggressive) failed too. The closest of three rules beat a constant mix of equal average exposure, but not significantly enough (t 2.17, 2.39 needed), fell deeper than that mix, and since 2021
scores below SPY per unit of risk. It is undecided rather than disproved, and not tracked.

Registry trial count: 32,534 with the last finished study (2026-12-31; its 50 trials are counted in the research agent's copy, which an hourly job merges into the main registry), a lower bound: at least one engine run was never logged, and diagnostic reruns are not counted. Every study is in
[`docs/research_journal/`](research_journal/),
indexed in [`docs/journal.md`](journal.md).

## Paper trading

**Paper trading** started 2026-12-16. The cross-sectional reversal strategy (`xs_reversal_long`) is
the champion. A second account runs opening range breakout as an execution probe (`orb_probe`): it
collects real minute fills, not profits. The challengers, on forward data without orders, are
overnight drift and the lean 15- and 30-minute models. Three more were deployed on 2026-12-22 (20:49 ET), to collect evidence on three leads: the reversal
that stays in cash while SPY is volatile, the month-end switch, and yesterday's weakest funds. From 2026-12-17 the lean 15-minute model also
trades live on stocks in its own paper account (the **model sleeve**). Its job is to measure what
stocks really cost to trade, but it made no trade in its first four sessions (17 to 22 December): its strongest predicted edge was
3.4 bps before costs and an entry needs more than 4. All 81 fills that measured costs up to then are the probe's, on ETFs. Its first trade came on 2026-12-28 (about -$39). A fourth sleeve, `muni_new_year`, runs since 2026-12-22, decided for the first time on 2026-12-24 and bought on 2026-12-28 and 2026-12-29: the municipal fund trade
on a $1,000 account, once a year. The two other $1,000 accounts stay empty.

Full tables, decisions and dead ends are in [`docs/progress.md`](progress.md) and its [archive](progress_archive.md).
