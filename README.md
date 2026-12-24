# walkforward

[![CI](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml/badge.svg)](https://github.com/Brandon-Allshouse/WalkForward/actions/workflows/ci.yml)

**A research system that looks for short-term trading edges in US stocks and ETFs (minutes to a few
days), refuses to fool itself about them, and paper-trades the survivors.**

It has its own backtester, its own machine-learning models and its own paper-trading service. Every
idea is held to the same evidence: costs always on, no peeking at the future, every experiment
counted, a holdout nobody tunes against, and finally real forward trading with fake money. The goal
is a strategy that wins consistently enough to trust with a small amount of real money. "Nothing
works yet" is a valid answer, and the results below say so when it is.

| | |
|---|---|
| **Status** | Milestones 0–7 done, milestone 8 (dashboard) in its lean version. Paper trading runs every market day; research continues |
| **Best result so far** | Nothing is proven to beat buy-and-hold SPY after costs yet ([results](#results-so-far)); two small effects passed their written tests, neither proven: month-end rebalancing (abroad nothing significant since 2016 outside Canada) and municipal funds at New Year (not significant net of the funds' leverage) |
| **Money at risk** | None: paper accounts only. Live trading is locked behind human-only gates (SPEC §12) |
| **Docs** | [`docs/SPEC.md`](docs/SPEC.md) (the design), [`docs/progress.md`](docs/progress.md) (what's built, decisions, results), [`docs/journal.md`](docs/journal.md) (research log), [`docs/roadmap.md`](docs/roadmap.md) (what works, waits, runs and failed), [`docs/own_ideas.md`](docs/own_ideas.md) (ideas of our own, none backtested, with the reasons for the rejected ones), [`docs/known_approaches.md`](docs/known_approaches.md) (twelve well-known approaches and what they are worth here), [`docs/architecture.md`](docs/architecture.md) (how the pieces fit), [`docs/multiple_testing_proposal.md`](docs/multiple_testing_proposal.md) (the new rule against lucky results: reasons, simulation, as built) |

---

## Contents

- [How it works](#how-it-works)
- [Results so far](#results-so-far)
- [Getting started](#getting-started)
- [Running it every day](#running-it-every-day)
- [Doing research](#doing-research)
- [The research agent](#the-research-agent)
- [Command reference](#command-reference)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [Development](#development)
- [Safety](#safety)
- [Roadmap](#roadmap)

---

## How it works

```mermaid
flowchart LR
    A[Market data<br/>Alpaca SIP + IEX,<br/>our own collector] --> B[Features + labels<br/>causal, net of costs]
    B --> C[Strategies + models<br/>baselines, ridge, LightGBM]
    C --> D[Backtest + evaluation<br/>walk-forward, robustness,<br/>deflated Sharpe]
    D --> E[Paper trading<br/>champion + up to 6 challengers]
    E --> F{Promotion gates<br/>on forward data}
    F -->|beats champion| E
    E -->|fills + quotes| G[Cost model<br/>from our own trades]
    G --> D
    F -.->|years later, human approval| H[Live, small capital]
```

1. **Data.** Daily and minute bars come from Alpaca: the full market (SIP) for history and IEX for
   what the live feed sees. Corporate actions are applied point in time, so a later split never
   rewrites earlier prices. There's a monthly point-in-time universe of the 100 most liquid stocks,
   plus 15 core ETFs, and for research a wider one of mid and small caps that keeps delisted stocks
   ([`docs/broad_universe.md`](docs/broad_universe.md)). Every evening the day's
   IEX minute bars are added, and what can't be fetched later is recorded: Alpaca's asset flags.
2. **Backtester.** It's event-driven and written from scratch. A strategy sees data only up to the
   current bar (asking for a later one raises an error), and orders fill at the next bar or later.
   Fills include spread costs, volume caps, partial fills and limit orders that trade through. It
   uses real splits and dividends and no leverage. Intraday positions are closed before the bell,
   and nothing is held more than 5 days (a research run may test up to 7). A run can charge costs by liquidity and price (and time of day)
   instead of one flat number, and broad-universe runs settle a position whose ticker stops trading.
3. **Strategies and models.**
   - Six classic baselines: opening range breakout, VWAP reversion, RSI(2), overnight drift, and
     cross-sectional reversal in long-only and market-neutral forms.
   - Event-driven intraday: opening gaps (gap-and-go, gap reversal), on raw gaps or gaps net of the
     market's and the sector's.
   - Rules tested in the research journal: variants of the reversal, post-earnings drift, calendar and
     time-of-day effects, overnight effects, short-term momentum, range breakouts, the month-end switch,
     municipal funds at New Year and yesterday's weakest funds.
   - Regime gates that switch any of them off in chosen market states (trend, volatility, breadth,
     drawdown).
   - Our own models, which predict 15-, 30- and 60-minute, to-the-close and 1–5 day returns **net of
     costs**. They choose from 89 features across price action, trend, momentum, mean reversion, volatility,
     volume, relative strength (also against the sector), market regime and calendar.
4. **Evaluation.** Parameters are chosen on past windows and tested on the next one (walk-forward).
   Every result is shown at 1x and 2x costs, with a bootstrap, random-entry and one-bar-delay
   checks, monthly consistency and parameter plateaus. Every variant ever tried counts toward the
   **deflated Sharpe ratio**, so trying thousands of variants and reporting the best one doesn't look like skill.
   With today's count it asks for an annual Sharpe above about 7, which no realistic strategy reaches: failing it says little, and it errs on the strict side.
   It is only a label: neither the holdout evaluator nor the promotion reads it. What will decide instead is **one main test a study**, deployed since 2026-12-22 ([SPEC](docs/SPEC.md) §7.2, [proposal](docs/multiple_testing_proposal.md)): named, committed and paid for
   from a yearly error budget before the study runs. The budget aims at about a 10% chance of any false pass a year. An audit measured more when returns depend on each other from day to day or a rule has rare large losses; fixed after two audits. A long sample now needs a t of about 3.62, 3.26 or 2.83 for 1, 3 or 10 points.
   Known limit: the code can't detect a wrong declaration, such as a rare large loss that nobody named. The audit before each merge must. The bar is high: with ten years of data and 3 points, a true Sharpe of 1.0 passes a bit under half the time, 1.5 more than nine times in ten and 0.5 almost never. The first main tests are possible on 2027-01-01.
   The last 6 months are a **holdout** that research never touches; only a budgeted evaluator may
   look at it.
5. **Paper trading.** The **champion** (best strategy so far) trades an Alpaca paper account. The
   service uses the backtest's own strategy code on live bars, an order database whose retries can
   never double-submit, an independent risk check on every order, and reconciliation with the
   broker. A second account runs an **intraday execution probe** that measures real minute-level
   fills. Up to six **challengers** run on the same forward data without placing orders.
6. **Promotion.** Only a challenger with a research pass (item 4) can be promoted, and it is judged once, ever, on
   its first 252 sessions after that pass. It takes over if it has at least 100 trades, beats the champion with 90%
   confidence and its results stay within the range its backtest predicted. No current challenger has a pass, so all of them only collect data.
   A champion that falls below its own backtest's 5th percentile is demoted, judged only on its own time as champion.
7. **Costs from our own trades.** Every paper fill is compared with the price at decision time.
   Fills decided on one day and made on the next don't count: the market's overnight move is not a cost.
   Once 200 intraday marketable fills exist, per-symbol costs are fitted and every backtest uses them. Short-term edges
   live or die on costs, so this loop matters most.

**Ground rules** (SPEC §2):
- No lookahead.
- Costs always on.
- Forward data is the final judge.
- The holdout is never tuned against.
- Every trial is counted (known gap: one engine run was never logged).
- Train the way you trade: same data feed, point in time.

---

## Results so far

All of these are after costs, on research data (2016 to mid-2026). Failures stay on the board.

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

**Our own models** (milestone 5):
- **15-minute models** rank stocks better than chance, and the signal is stable. The lean
  price-action/relative/regime model has an IC of +0.019 (t 15.5). But the edge is 1–2 basis points
  against an assumed 8 bps round trip, so it barely trades.
- **What costs would make it work:** that model reaches Sharpe 0.72 at 2 bps round trip and 0.57 at
  4 bps.
- **Measured costs so far:** spreads on liquid ETFs are 0.2–1.4 bps per side. For the 100 largest
  stocks the median is about 5 bps per side at 09:35, 2 around midday and 1 just before the close.
- **60-minute LightGBM:** +6.5 bps per trade before costs, just short of break-even.
- **Daily models:** no signal beyond the market's own movement, with ridge or LightGBM.
- **30-minute model:** keeps more of the edge than the 15-minute one at 6–8 bps round trip (Sharpe
  0.34 at 8 bps), less at 2–4. Shorting doesn't help unless costs are ~2 bps.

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
reversal literature suggests) fails on our long-only champion, which is mostly market beta in stress; half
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

**Month-end rebalancing** is the first idea to pass on data not used to find it. Large funds sell what rose before a month ends, so the
month's loser of stocks and bonds gains in its last sessions: in Germany, Japan, Canada and Australia together +2.4% a year beyond holding both since 2002 (t 2.97).
**Recent years don't confirm it:** since 2016 it is +0.6% a year (t 0.64), without Canada -0.2% (t -0.15); Canada alone still shows +2.7% (t 2.58). In the US it is weak since 2016 too (t 1.77).
It must be sold at the month's last close; an ordinary order in the last two minutes gets that price on average. It is not on paper: a shadow without orders (`month_end_switch_shadow`) runs since 2026-12-22; paper orders would also need changes in protected live files.

**Municipal closed-end funds at New Year** are the second pass: sold for tax reasons in December, they recover in January. Nine sessions once a year earned
+1.5% beyond an ordinary municipal fund, net of assumed costs (19 years, t 2.19), but only about +0.6% since 2020, and only funds that still exist were tested.
The funds are leveraged, and net of that exposure the gain is not significant (t 1.58 to 1.90 depending on the method; without 2009 t 1.20 to 1.68).
The owner approved it for paper only, to collect data and not as a proven strategy, as the one exception to the five-session limit. Real spreads are lower than
assumed (7.7 bps a side, not 20). Its paper sleeve (`muni_new_year`) runs since 2026-12-22 and decides for the first time on 2026-12-24.

**How far "written beforehand" can be trusted:** for 22 studies of 2026-12-22, this municipal one and the month-end studies included, the first trial was logged 3 to 107 seconds after the time stated for the written rules, and no entry
was in git before its results. That no return was seen before the rules were fixed rests on our word. From now on an entry and its script are committed before the study runs.

**Luck:** about 200 trials were run in that one afternoon alone, both passes among them. With so many, a few results at a t of about 2 are expected by luck.

**Trading funds every day or week:** none of eight rules passes. Sector funds that fell most one day rebound the next, on unseen data too but mostly in older years, by about
what trading costs: +10.2% a year before the measured spreads, -0.5% after. At real
opening-auction prices +13.8% (since 2018) shrinks to +4.7% after an estimated charge, not significant. Held only for the first
half hour it fails even before costs. The open-to-open effect stays a lead before costs.
Alpaca's plan page doesn't include auction orders in the commission-free plan (they need $30,000 and a commission; not confirmed with Alpaca), so a $1,000 live account probably can't trade it that way.

**Cheaper trading** doesn't rescue the effects that costs destroyed: few of them are certain enough even before costs, and none of the well-measured ones would be significant at a cost we can expect.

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

Registry trial count: 32,478 at the last finished study (2026-12-23), a lower bound: at least one engine run was never logged, and diagnostic reruns are not counted. Every study is in
[`docs/research_journal/`](docs/research_journal/),
indexed in [`docs/journal.md`](docs/journal.md).

**Paper trading** started 2026-12-16. The cross-sectional reversal strategy (`xs_reversal_long`) is
the champion. A second account runs opening range breakout as an execution probe (`orb_probe`): it
collects real minute fills, not profits. The challengers, on forward data without orders, are
overnight drift and the lean 15- and 30-minute models. Three more were deployed on 2026-12-22 (20:49 ET), to collect evidence on three leads: the reversal
that stays in cash while SPY is volatile, the month-end switch, and yesterday's weakest funds. From 2026-12-17 the lean 15-minute model also
trades live on stocks in its own paper account (the **model sleeve**). Its job is to measure what
stocks really cost to trade, but it made no trade in its first four sessions (17 to 22 December): its strongest predicted edge was
3.4 bps before costs and an entry needs more than 4. All 81 fills that measure costs so far are the probe's, on ETFs. A fourth sleeve, `muni_new_year`, runs since 2026-12-22, in cash until its first decision on 2026-12-24: the municipal fund trade
on a $1,000 account, once a year. The two other $1,000 accounts stay empty.

Full tables, decisions and dead ends are in [`docs/progress.md`](docs/progress.md).

---

## Getting started

### What you need

- **Docker** (Docker Desktop on Windows/macOS). Everything runs in containers.
- **`make`** is optional but convenient. On Windows: `winget install ezwinports.make`.
- **An Alpaca account** (free) with **paper trading** API keys. These are used for market data and
  paper orders.
- Optional:
  - a **second Alpaca paper account** for the intraday execution probe;
  - a **Discord webhook** for alerts and daily summaries.

### 1. Configure secrets

```bash
cp .env.example .env
```

| Variable | Needed for | Required |
|---|---|---|
| `ALPACA_API_KEY`, `ALPACA_SECRET_KEY` | data and the champion's paper account | yes |
| `ALPACA_INTRADAY_API_KEY`, `ALPACA_INTRADAY_SECRET_KEY` | the intraday probe's own paper account | no (it runs as a shadow without them) |
| `ALPACA_MODEL_API_KEY`, `ALPACA_MODEL_SECRET_KEY` | the model sleeve's own paper account | no (likewise) |
| `ALPACA_AGGRO_API_KEY`, `ALPACA_AGGRO_SECRET_KEY` | $1,000 paper account for the aggressive intraday experiment | no (not used yet) |
| `ALPACA_WEEK_API_KEY`, `ALPACA_WEEK_SECRET_KEY` | $1,000 paper account of the municipal New Year sleeve (`muni_new_year`) | no (it runs as a shadow without them) |
| `ALPACA_DAY_API_KEY`, `ALPACA_DAY_SECRET_KEY` | $1,000 paper account for the normal intraday strategy | no (not used yet) |
| `DISCORD_WEBHOOK_URL` | alerts and the daily summary | no (alerts also go to `logs/alerts.log`) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | alerts on Telegram instead | no |
| `SEC_USER_AGENT` | filings data | not yet |
| `BACKUP_DIR`, `BACKUP_PASSWORD` | the encrypted daily backup ([runbook](docs/runbook.md)); off without them. Optional: `BACKUP_NOTES_DIR`, `BACKUP_RULES_FILE` | no |

`.env` is git-ignored and never baked into images. **Never put live-trading keys in it.**

### 2. Check that everything works

```bash
make test                               # lint, type checks and the full test suite, in Docker
docker compose run --rm cli --help      # the `wf` command line
docker compose run --rm cli paper check # read-only: can each paper account be reached? equity? positions?
docker compose run --rm cli alerts test # sends a test message to your alert channels
```

The examples below write `wf ...` as shorthand. In Docker that's `docker compose run --rm cli ...`.
With uv installed locally it's `uv run wf ...` (see [Development](#development)), but use that only for tests and offline research.
**While the services run, use the Docker form** for downloads, `wf paper` (except `halt` and `health`), `wf costs report|calibrate`, `wf review daily`
and `wf agent snapshot`: Windows and the containers don't see each other's database locks, so a command from Windows can make a service's write fail or lose
orders and fills. Since 2026-12-22 this is enforced: from Windows, `wf paper` and its `check`, `status`, `decide`, `resume`, `flatten` and `eod` are refused, and so
are downloads while a service runs; offline commands read a private copy of the cache's manifest.

### 3. Download history (one-off)

In Docker, as above (`docker compose run --rm cli fetch ...`):

```bash
wf fetch --universe core --timeframe 1Day                 # 15 core ETFs, daily, since 2016 (minutes)
wf fetch --universe core --timeframe 1Min --feed iex      # minute bars from the live feed (longer)
wf universe build                                         # monthly point-in-time top-100 stock universe
wf fetch --universe universe --timeframe 1Day             # daily bars for every universe member
wf data quality --universe core --timeframe 1Min          # quality report; exits 1 on errors
wf data status                                            # what's cached, sizes, date ranges
wf news fetch --symbols universe+core                     # point-in-time news (Alpaca; from 2026-04-29 only)
wf news status                                            # news coverage per month and per symbol
wf earnings fetch                                         # earnings dates: SEC 8-K Item 2.02 acceptance times
wf earnings status                                        # earnings filings per year and per ticker
```

Research below the top 100 also needs the broad universe and its earnings filings, built in several resumable
steps: [`docs/broad_universe.md`](docs/broad_universe.md), [`docs/earnings_coverage.md`](docs/earnings_coverage.md).

**Don't download into `data/` from the host while the services run**, and in Docker not on weekdays between 09:00 and 09:50 or between 16:15 and 16:45 ET, when the paper jobs need the
data. The paper service uses the same cache database, and a download from Windows at 16:20 on 2026-12-22 is the likely cause of a failed daily decision.

Data lands in `data/` (git-ignored). Re-running a fetch only downloads what's missing. The full IEX
minute history for the stock universe is about 4 GB and 2 hours (milestone 5 notes in
`docs/progress.md`).

**News** (`wf news fetch`, `walkforward/data/news.py`, `configs/news.yaml`): Alpaca's historical news,
one parquet file per UTC month in `data/news/`, deduplicated by article id, resumable. The point-in-time
stamp is `created_at` (publication time in the feed); research reads it offline with
`NewsStore(...).read(as_of=t)`, which returns only articles with `created_at <= t` (`strict=True` also
requires that we had fetched it by `t`). `updated_at` (last edit) is never used for timing. The API's
history starts on 2026-04-29 and its articles come from fiscal.ai, not Benzinga, as the spec assumed:
little of it falls inside the research period (it ends six months before today), so the dataset is for
forward studies first. Re-run `wf news fetch` to extend it; only the current month is fetched again.

**Earnings dates** (`wf earnings fetch`, `walkforward/data/earnings.py`, `walkforward/data/sources/sec.py`,
`configs/earnings.yaml`): every 8-K / 8-K/A with Item 2.02 ("Results of Operations"; Item 12 before the
2004-08-23 renumbering) for the universe's companies, from SEC EDGAR's free submissions index (no key; a
descriptive User-Agent, requests spaced at 5/s, under SEC's 10/s). Stored in `data/earnings/`
(`filings.parquet` one row per CIK and accession, `tickers.parquet` the ticker -> CIK map, `manifest.json`),
resumable and incremental. The point-in-time stamp is EDGAR's acceptance time (`acceptance_at`, UTC);
`tradable_session` is the first regular session whose open is after it (16:05 ET -> next session, 08:00 ET
-> that day). Read offline with `EarningsStore(...).read(as_of=t)` (only filings with `available_at <= t`).
Tickers EDGAR no longer knows (delisted, or a company that changed CIK) are mapped in `cik_overrides`,
with validity windows where a ticker's company changed. Companies often release results by press release
before the 8-K is accepted, so the filing is an upper bound on when the news was out (coverage and the
gap check in `docs/progress.md`). Foreign filers (6-K) have none.

**Nightly refresh** (`configs/data_refresh.yaml`, `walkforward/data/refresh.py`): the retrainer service
runs `wf news fetch` for the current month and the incremental `wf earnings fetch` at 21:30 ET on weekdays,
so both datasets keep growing with honest `first_seen_at` times. Then it stores a dated copy of Alpaca's asset flags (`data/reference/assets_daily`), updates the US Treasury's 3-month bill rates
(`data/reference/bill_rates.parquet`; by hand: `wf data bills`, `--full` for all years since 2002) and samples the day's real spreads from full-market quotes (`data/costs/spreads_sip`, about five minutes). One that fails is alerted, the others still run. Rebuild the image to pick up a change.

### 4. Start the services

```bash
make runner-up      # the paper trading service
make collect-up     # the collector: every evening the day's IEX minute bars and a market snapshot
make retrain-up     # the monthly model retrainer and the agent's nightly data snapshot
make agent-up       # the research agent's scheduled service and its egress proxy (optional, see below)
make dashboard      # the read-only dashboard at http://127.0.0.1:8501
```

They start again after a crash and report health to Docker (`docker ps` shows `healthy`). A hung service is shown as
`unhealthy` but not restarted: do that by hand (`docker compose restart runner`). After a code
change, run the same command again: it rebuilds the image and recreates the container.

---

## Running it every day

Once the services are up there's nothing to do by hand. Times are US Eastern:

| Time | What happens |
|---|---|
| 02:00 | The agent's research data is refreshed, dated rows cut at the research cutoff (`data/research/`) |
| 09:00 | Intraday sleeves load their warm-up history, so their first poll is fast |
| 09:20 | The champion sends its orders for the open: day limits 3% through the last close (decided the evening before) (*built 2026-12-23, not deployed yet:* if Alpaca can't be reached, again every minute until 09:26) |
| 09:30–16:00 | Intraday sleeves trade every minute (the model sleeve every 15); positions are reconciled with the broker every 15 minutes |
| 09:45 | Opening fills are checked; what did not fill at the open is cancelled (not the orders of `paper flatten`) |
| 15:50 | Intraday positions are closed (a forced close follows at 15:55 if needed) |
| 16:20 | The champion decides tomorrow's orders on the final daily bars (no downloads into `data/` 16:15–16:45 and 09:00–09:50) |
| 16:30 | End of day: reconciliation, challengers scored, paper vs simulation compared, costs updated, promotion gates checked, **daily summary sent** |
| 17:30 | Daily review: fixed rules over the day's alerts, fills, equity, tracking and model drift; `reports/review/<date>.md`, one alert at the worst level found |
| Mon–Fri and Sun 18:15 | The encrypted backup; its age is checked every day at 20:30. **Off until it is [set up](docs/runbook.md)** |
| Mon–Fri 21:30 | Data refresh: news, earnings filings, Alpaca's asset flags, Treasury bill rates, then the day's real spreads |
| Saturday 06:00 | Weekly digest for the research agent (`data/research/context/weekly_digest.md`) |
| Sun, Mon, Wed and Thu 20:00 | The research agent's sessions (if `make agent-up`), Opus, budget-gated |
| Monthly | Stock universe refreshed, cost model refitted (at the month's last session), models retrained (first Saturday; skipped while the training window is unchanged). A new version is used only once it is named in `configs/` |

A job that comes up late still starts until 09:27 (the orders for the open) or 20:00 (the decision, end of day,
daily review and the collector's end of day). A missed or failed job sends an alert, and so does a start of the runner when today's orders, fill
check, decision or end of day are missing. Nothing is caught up automatically: the alert says what it means and, where possible, what to do. A missed decision can be made by hand the same day
from 16:30 to 20:00: `docker compose run --rm cli paper decide` (daily sleeves only, never a second decision).

### Watching it

The dashboard (`make dashboard`, http://127.0.0.1:8501) shows it all in one place, read-only:

| Page | What |
|---|---|
| Overview | Each sleeve's equity and day P&L, month to date and against SPY, equity indexed against SPY, open positions, the last 24 hours' warnings, the latest review's status, and a pipelines table: when the collector's evening minute bars and market snapshot, alerts, daily review, nightly research snapshot, research runs (with the trial count), model training, opening-event dataset, research agent and research journal last produced something |
| Trading | Per sleeve (`?sleeve=`): positions, orders with their state history, fills with slippage, paper vs simulated equity |
| Costs | Marketable fills toward the 200 the comparison with the cost model needs, slippage by time of day and by order size, paper vs simulated equity over time, the latest cost report |
| Research overview | Every study with its type, outcome and one-line summary, and what works, waits, runs and comes next: read from `docs/journal.md`, `docs/roadmap.md` and the registry |
| Champion & challengers | The §8.3 gates as the 16:30 job judges them: the champion's status, each challenger's count towards its one look and what it still needs, forward records, promotion history |
| Leaderboard | The latest research run per config with its study's outcome (blank for runs not linked to a study), failures included, with deflated Sharpe, when it ran and the global trial count; a run's commit, hashes and report. From the change of 2026-12-24 on (not deployed) also a column for costs below the rules; runs without an approval rank last |
| Models | Every saved model version's walk-forward evaluation; each forward model shadow's resolved version and forward record (sessions, trades, IC, return) |
| Research agent | Every run's cost, turns and outcome; spend against the monthly budget |
| Journal & reviews | Daily reviews, the trading journal, the research journal's index (`docs/journal.md`), the ideas backlog and research journal entries |

Every page states how fresh its data is and flags a stale heartbeat or the kill switch. Filters live in
the URL, tables download as CSV and charts as PNG. Light and dark themes follow the browser.

```bash
docker compose run --rm cli paper status   # each sleeve: running / halted, open orders, positions; heartbeat age
docker compose run --rm cli costs report   # fills, slippage, quoted spreads (also written to reports/costs/)
docker compose logs -f runner
```

Where to look:

| Where | What |
|---|---|
| Discord (or `logs/alerts.log`) | Startup, halts, vetoed or rejected orders, the daily summary, promotions |
| `logs/paper.log` | Every order state change, every fill with its slippage, every decision |
| `data/live/<sleeve>/` | The sleeve's order database, daily equity, decision signals, paper-vs-simulation tracking |
| `data/live/shadows/`, `data/live/models/` | Challenger results |
| `data/live/champion.yaml`, `data/live/journal.md` | The current champion (written at the first promotion or demotion) and the promotion history |

### When something's wrong

Step by step for every critical alert: [`docs/runbook.md`](docs/runbook.md).

```bash
wf paper halt                    # KILL SWITCH: no new orders, entries are cancelled while the runner runs; positions stay (stops and exits: see below)
wf paper halt --sleeve orb_probe # the same for one sleeve
docker compose run --rm cli paper flatten <sleeve>   # close all of a sleeve's positions now
docker compose run --rm cli paper resume <sleeve>    # clear one sleeve's halt and STOP after you've looked at why
docker compose run --rm cli paper correct --help      # enter a split or a trade made by hand (built, not deployed yet; see the runbook)
docker compose run --rm cli paper resume --all       # kill switch off for all sleeves; a sleeve's own halt stays
```

`halt` only writes a file, so it works from Windows (`uv run wf paper halt`) and in Docker alike.
After a `halt` for all, `resume <sleeve>` alone starts nothing: only `resume --all` removes that file. Then resume the halted sleeves, in this order.
An order that got no answer and that Alpaca doesn't know is sent again only on the day it was first sent, before the close, and not while its sleeve is stopped or halted (`held_order`). *Built 2026-12-23, not deployed yet:* a daily sleeve's order for the day is sent again only until 09:45 and through every check; after that it is given up with an alert, without a halt. Exits made by `flatten` or the daily loss limit are the exception: a halt doesn't hold them back, and a repeated `paper flatten` sends them again even under a `STOP` file, but only while they do no more than close the position. A day order from an earlier day is closed in our book with an alert. Any other symbol with such an order `flatten` leaves alone. *Built 2026-12-23, not deployed yet:* a daily sleeve's lost sale it sends again and then replaces at today's price, if that only closes the position.
`flatten` names every position that has no working exit for its full size in the end, and ends with exit code 1: an unclear order, a refused one, an old one whose cancel isn't confirmed, or an order placed on Alpaca's website. *Built 2026-12-23, not deployed yet:* a `halt` cancels entries and keeps every working order that only closes a position (stops, exits), up to the shares Alpaca shows; to cancel those, use Alpaca's website. Until then it cancels stops too, and exits of `flatten` sent more than 30 seconds before it.

A sleeve halts itself in three cases, and stays halted until a human resumes it:
- its positions don't match the broker's;
- it hits its daily loss limit (*Built 2026-12-23, not deployed yet:* daily sleeves check it every 15 minutes of the session, until then at 09:20 and 09:45 only; intraday ones every minute. A `STOP` file keeps positions: nothing is sold, and once this is deployed an alert says so);
- the clock drifts.

**Alerts about missing bars** (since 2026-12-23):
- *"no bars for <date>", critical:* after four tries a daily sleeve still had no daily bars and decided nothing. Wait until Alpaca has them, then run `docker compose run --rm cli paper decide` between 16:30 and 20:00 ET. It asks for the bars again.
  If they are still missing you get the same alert; try again later. After 20:00 it can't be made up by hand, and no new orders go out the next morning. The next evening's job decides the missed session first. Its orders can then go out one session late, except for stocks that evening's decision orders again: there only the newer order is sent. A late order gets its limit from the newest close. A purchase more than one session late is dropped, and so is a late one if the last evening's decision is missing; a warning ("late orders dropped") names them. Exits are never dropped for being late. If a stock has no price that evening or may have split, its late sale keeps the old limit and a critical alert ("late exit not repriced") asks you to look: see the runbook. *Built 2026-12-23, not deployed yet:* until then a late order keeps its old limit and can be refused (`price_collar`) after a move of about 2% in its favour (1% for the municipal funds).
- *"order not sent: split or new symbol"* and *"split check failed", critical, at 09:20 (built 2026-12-23, not deployed yet):* before sending, each daily sleeve asks Alpaca whether a stock has split. In the first case the orders named were cancelled; compare a stock you hold with Alpaca's website. In the second Alpaca didn't answer and all orders went out unchecked. Both are in the runbook.
- *"stale data, no bar for <date> in part of the symbols", warning:* at least 5% of the sleeve's symbols, or one it holds, had no bar. It has decided on the others, so there is nothing to repeat. Check whether the named stocks are halted or delisted.
- *"no decision for <date>", critical, when the runner starts:* run `docker compose run --rm cli paper decide` before 20:00 ET. After a crash part of the orders may already be stored; if nobody repeats the decision, that part is sent at 09:20.
- *"repeated decision kept earlier sizes", warning:* a repeated decision keeps the first try's size for the same stock and side. Nothing to do; the next rebalance corrects the rest.

---

## Doing research

### Strategies

```bash
wf backtest -c configs/strategies/rsi2.yaml   # backtest + SPY benchmark + robustness checks + HTML report
wf run      -c configs/strategies/rsi2.yaml   # walk-forward: choose parameters per window, test on the next
wf run      -c ... --workers 4                # the same result, windows in 4 processes (`wf run` also reads WF_RESEARCH_WORKERS)
wf compare                                    # leaderboard: latest run per config, failures included
wf reproduce <run_id>                         # re-run from the stored config; checks the result is identical
wf phases <run_id> <run_id> ...               # average runs that differ only in their start session
```

Every run is recorded in `experiments/registry.db` with its config, data snapshot hash, code commit
and seed, and gets a report in `reports/runs/<run_id>.html`. Research runs stop at the **research
cutoff**, 6 months before today. A new strategy is a class in `walkforward/strategies/` plus a YAML
file in `configs/strategies/`.

`symbols:` in a run config picks the stocks: `universe` (the top 100), `core`, a list, or a band of the broad
universe (`us_broad:large`, `us_broad:mid`, `us_broad:small`, with `+core` for the ETFs). Band runs settle
positions in tickers that stop trading; other runs are unchanged.

### Models

```bash
wf features build --set intraday_v1                     # dataset up to the research cutoff (resumable)
wf features labels --set intraday_v1 --horizon 30m      # add a label to a built store (no rebuild)
wf train -c configs/models/ridge_15m.yaml               # walk-forward train + out-of-sample evaluation
wf features ablate --family A --family trend -c configs/models/ridge_15m.yaml   # does a family help?
wf costs breakeven --model <version>                    # what would it earn at 1-8 bps round trip?
wf market                                               # today's regime: trend, volatility, breadth
```

Each training run saves:
- the model, predictions, trades and importances under `experiments/models/<version>/`;
- a report in `reports/models/<version>.md`;
- a model version in the registry.

To run a model forward as a challenger, add it to `paper.model_shadows` in `configs/system.yaml`.

### Event-driven intraday (opening gaps)

```bash
wf events scan                                          # what's known 15 min after every open, per stock (offline, research period)
wf events scan --relative configs/events/relative_gaps.yaml   # (the default) sector map for the relative gaps
wf events show                                          # how often raw and relative gaps of 2/4/8% happen
wf run -c configs/strategies/gap_go.yaml                # gap-and-go walk-forward (gap-ups that break the opening range)
wf run -c configs/strategies/gap_reversal.yaml          # gap reversal (gap-downs that reclaim the opening range)
wf run -c configs/strategies/gap_go_rel_sector.yaml     # gap-and-go on the gap net of the sector ETF's gap
```

The **opening scan** (`walkforward/events/`) records, for every universe stock and session, what is known
`events.minutes` after the open: the gap against the previous official close (adjusted for that morning's
splits and dividends, which are announced in advance), the opening range, and the opening volume against
its 20-session base (split-adjusted). It reads the cache only, ends at the research cutoff, uses
point-in-time universe membership, and flags sessions whose gap can't be trusted (spin-offs and other
unmodelled actions, or a recorded split the prices don't show).

An opening-event run (`events:` in its config) loads minute bars **only for the candidate sessions**,
one symbol at a time, so six years of the stock universe fit in memory. The filter must be no stricter
than every swept parameter set's entry rules (the runner refuses otherwise), and a clock symbol (SPY)
is loaded every session so returns include the days without events. IEX bars carry only ~2% of the market's
volume, so event runs also get `market_volume` (IEX volume times the stock's recent SIP/IEX daily volume
ratio), which the engine fills against and prices participation on. The strategy recomputes the event
from the session's own bars plus two pre-open values (`prev_close`, `rvol_base`) from the same function
the scan uses; it trades long only with a cash account's limit (buys per day at most the settled cash).

### Regime gates

```bash
wf run -c configs/strategies/regime/xs_reversal_long_trend200.yaml   # the reversal, only while SPY > its 200-day average
python -m walkforward.research.trade_state <run_id>                  # Hurst trade-state / previous-trade diagnostic on a run's trades
```

`strategy: gated_<name>` wraps any (non-benchmark) strategy behind a `regime:` block in its params
(`walkforward/strategies/regime_gate.py`): SPY's trend against a moving average, its realized volatility
(absolute or ranked against its trailing year), breadth (share of symbols above their moving average,
point-in-time members for universe strategies) or its drawdown from a trailing high. The gate for a
session uses closes up to the session before; while it is off the strategy opens nothing new, but its
exits (stops, rebalances, the end-of-day flatten) still run. The other params, sweep and walk-forward
windows are the wrapped strategy's own. Results: `docs/research_journal/2026-12-18-regime-filters.md`.

Optional exposure scaling instead of on/off (target-weight strategies only; the multiplier is in [0, 1]
because the account is long only at 1x gross, and applies when the strategy rebalances):
`low_gross: 0.5` trades at half size while the gate is off instead of opening nothing; `invert: true`
swaps on and off; `mode: ramp` scales by the signal (`low_gross + (1 - low_gross) x value`, for vol_rank or
breadth); `mode: target_vol` (signal `vol`) scales by `min(1, median / vol)` with the median over
`rank_window` sessions. `regime: null` is ungated, so a sweep such as `regime: [null, {...}]` lets each
walk-forward training window choose gate or no gate. Results:
`docs/research_journal/2026-12-19-vol-scaled-reversal.md`.

**Relative gaps** (`walkforward/events/relative.py`): the scan also stores each gap net of SPY's gap
(`resid_mkt`), of the stock's sector ETF's gap (`resid_sec`) and of a trailing beta times the sector's gap
(`resid_beta`; beta from the previous 60 sessions only), all over the same opening window. The sector map
is `configs/events/relative_gaps.yaml`: static, today's sectors (not point-in-time; unmapped stocks use
SPY). A run selects on one with `gap_basis` in both `events:` and the strategy's params (the runner checks
they match); the reference gap reaches the strategy as `ref_gap`, only on bars after the window. The scan
manifest's `version` is 2; relative-gap runs refuse an older scan.

### Intraday entries for a daily signal

```bash
wf run -c configs/strategies/entry/xs_reversal_entry_0945.yaml   # the reversal's picks bought at 09:45, not the open
```

An `intraday_entry:` block (daily SIP runs only) turns each daily bar into an auction bar at the open and
a close bar at the close, and adds the entry feed's minute bars (open + 1 minute to open + `minutes`) only
for the names the strategy could buy the next session (every swept parameter set), plus a clock symbol;
minute volume is scaled to the market's like event runs. `strategy: xs_reversal_entry` is the champion's
reversal with `entry_minutes` (0: the opening auction, which reproduces the daily run exactly) and an
optional `skip_predictions` filter (a model version's stitched out-of-sample predictions: skip picks the
model ranks bottom `skip_fraction` at the entry bar). Exits stay at the open. Results:
`docs/research_journal/2026-12-19-delayed-reversal-entry.md`.

`xs_reversal_moc` and `earnings_drift_moc` use the same two points a session to trade only at the close: the
order goes out at the next session's open and fills at that session's close, which avoids the opening
auction. They load no minute bars for the names. Live, this would need closing-auction orders, which Alpaca's commission-free plan doesn't list as included.

### Costs and the holdout

```bash
docker compose run --rm cli costs report      # slippage of every paper fill, quoted spreads by symbol
docker compose run --rm cli costs calibrate   # compare paper fills with the cost model (from 200 marketable fills); changes no cost
wf evaluate --candidate <run_id> # one look at the holdout: pass/fail + a few numbers
```

A run config can replace the flat cost with a table by dollar volume and price
(`costs: {tiers_file: ...}`, SPEC §3.3), which stocks outside the top 100 need. Two tables exist, both measured
from historical quotes: `configs/costs/us_stocks.yaml`, and `us_stocks_intraday.yaml`, which adds the time of day.

**A run may not charge less than the cost rules** (*built 2026-12-24, not deployed*). A run config may raise a cost, never lower it, and a table must fit its bars. Otherwise `wf backtest`, `wf run` and `wf study register` refuse it with `costs below the rules` and the reason, before any data is loaded.
Exceptions are a person's decision, one for each exact config, in `configs/costs/approved_lower.yaml` ([runbook](docs/runbook.md#a-run-is-refused-costs-below-the-rules)). What the check doesn't see is listed in [SPEC](docs/SPEC.md) §3.3.

`wf evaluate` is deliberately scarce: one look per candidate and four a month, all logged. It does
not take broad-universe runs yet. Use it for a finished candidate, never to tune one.

---

## The research agent

Four evenings a week (Sunday, Monday, Wednesday and Thursday) a headless Claude Code session acts as the research team: it
reads the weekly digest,
picks its hypotheses, writes each down before testing it, implements it with tests on an
`agent/<date>-<slug>` branch, runs experiments through `wf` (every trial lands in the registry), and
opens one pull request per hypothesis with a journal entry, failures included. **It proposes; you
merge.** It gets no prices from the holdout (known gaps: see Data below): when a PR names a holdout candidate, you decide whether to spend
a `wf evaluate` look on it.

Its instructions ask it to count events, costs and the smallest detectable edge before any backtest, and to drop ideas that can't pay. The Monday session audits our own best results instead of trying new ideas.

The guardrails are code and infrastructure, not just its instructions:

| Guardrail | How |
|---|---|
| Data | Its market data is only `data/research/`: dated rows are cut at the research cutoff (today − 6 months), refreshed nightly by `wf agent snapshot`. It holds only symbols known by the cutoff, under the ticker of their day, and no current asset lists (deployed; first full run on 2026-12-22 checked, nothing after the cutoff found). The agent sees only its own results, `experiments/agent/`, not the main `experiments/` and `logs/` (since 2026-12-22, 22:26 ET); the retrainer merges its trials into the main registry every hour and gives back what the agent may know. Known limits: some files in its clone of the repo, and git history, tell of later events, and the weekly digest shows current paper results on purpose (`docs/progress.md`, last sections). Feature stores built past the cutoff are left out. The mid and small-cap bands, earnings filings and insider purchases are included; option quotes are not included. |
| Money | `wf agent run` checks the monthly budget first ($150, notional on the subscription; $8 and 100 turns a run); every run's cost and turns are logged (`wf agent budget`) |
| Code | Protected paths are denied in its settings (generated by `wf agent settings`), and CI fails any `agent/*` PR that touches them |
| Network | Its container has no route out; a proxy allows only Anthropic, GitHub and Discord |
| Secrets | It gets its Claude credential and its GitHub token only: never the broker keys |
| Review | Its token can push branches and open PRs, never merge; `main` is branch-protected |

Setup, once:

1. A Claude credential in `.env`: `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`; counts
   against your subscription) or `ANTHROPIC_API_KEY` with `agent.auth: api`.
2. A GitHub account of its own, added to the repository as a **Write** collaborator, with a classic
   token (scope `repo`) in `.env` as `AGENT_GITHUB_TOKEN`. Not your own token: an admin's token could
   merge past the checks. `main` requires one approval, so the agent can't merge its own PRs.
3. Its local, git-ignored instructions: `agent/AGENT.md`, `agent/prompts/weekly.md` and
   `triage.md`, and `wf agent settings` to generate `agent/settings.json`. Run it again whenever the list of
   protected paths has changed (last done on 2026-12-23).
4. `make retrain-up` (nightly snapshot), then `make agent-up` (the scheduled service) or `make agent-run`
   (one run now).

**The company reserve** (in force since 2026-12-23; [SPEC](docs/SPEC.md) §9.4). Half of the companies ranked 101 to 1,500 are kept for main tests, so that an idea found on one half can be proven on companies that nobody explores from now on. Earlier studies saw both halves.
The agent's folder leaves them out. On the host it is only a rule: study scripts skip them through a helper, `wf backtest` on a `us_broad` band still sees both halves. All steps were done on 2026-12-23. For the record:

1. Draw the halves: `uv run python -m walkforward.data.reserve freeze`. It refuses if the result differs from the hash in `configs/system.yaml`, or if a table exists. If it refuses because the source tables have changed since the draw, copy the saved table to `data/reserve/assignment.parquet` and run `check`.
2. Back up `data/reserve/assignment.parquet` outside the repo.
3. Stop the agent: `docker compose stop agent`.
4. Deploy the new version (`make retrain-up` rebuilds the retrainer). Not before step 1: without the table the nightly snapshot stops and changes nothing.
5. `docker compose run --rm cli agent snapshot`. This first run also deletes the feature stores the agent built from data that is now closed.
6. Check: the snapshot's line must say `reserve: ... tickers left out`, and `uv run python -m walkforward.data.reserve check` must accept the table.
7. Start the agent: `make agent-up`. Its launcher refuses a session, with an alert, unless the last snapshot in its folder was completed with the configured reserve.

After each rebuild of the broad universe a person runs `uv run python -m walkforward.data.reserve extend` and backs the table up again. Until then new companies count as reserved.

`data/reserve/added_actions.yaml` holds the added corporate actions of reserved companies. It is part of the daily backup and must never get into git: the repo is public, and the agent works in a clone of it. Where the reserve list exists, research (backtests, studies, features, training, building a universe) stops with an error if this file is missing or broken. The paper runner, the collector and the nightly data refresh go on with the public rows and send the warning `added corporate actions incomplete` once, at their start; the dashboard shows it among the alerts of the last 24 hours. After repairing the file, restart the service; after a repair of the public table rebuild it (`make retrain-up`, `make runner-up`, `make collect-up`), as `configs/` is part of the image. **If a training stopped because of it, also run `docker compose run --rm cli retrain`:** the service doesn't try again before the first Saturday of the next month (after January's: February). `python -m walkforward.data.reserve check` fails if this file is missing or broken, or if the public table `configs/added_actions.yaml` holds a reserved company; run it before each commit of that table and after each `extend`. How to deploy the version that brings these files: [runbook](docs/runbook.md).

```bash
wf agent budget     # this month's spend, the gate for the next run, recent runs
wf agent snapshot   # refresh data/research now
make agent-run      # one budget-gated run now, in the container
```

Each run's raw output is in `experiments/agent/logs/agent/` (before 2026-12-22, 22:26 ET, in `logs/agent/`). A run starts only if
the retrainer has merged the registries in the last 24 hours (when it starts and every hour at minute 50; by hand: `docker compose run --rm cli agent merge`). Autonomy starts at `propose` (`agent.autonomy` in
`configs/system.yaml`).

---

## Command reference

| Command | What it does |
|---|---|
| `wf fetch` | Download bars and corporate actions into the cache (only what's missing) |
| `wf data status` / `wf data quality` | What's cached / a quality report over it |
| `wf universe build` / `wf universe show --date D` | Point-in-time stock universe |
| `wf universe broad sweep`, `listings`, `fetch`, `build`, `endings`, `report`, `missing` | Mid and small-cap universe with delisted names, in that order (`fetch --plan` only estimates; `endings` settles tickers that stopped trading, from the change of 2026-12-23 on also for the top-100 list; `missing` lists price breaks that no corporate action explains); a run selects a band with `symbols: us_broad:mid` ([`docs/broad_universe.md`](docs/broad_universe.md)) |
| `wf news fetch` / `wf news status` | Download point-in-time news (resumable) / its coverage per month and symbol |
| `wf earnings fetch` / `wf earnings status` | Download SEC 8-K Item 2.02 earnings filings (resumable, incremental) / coverage per year and ticker |
| `wf earnings broad map \| fetch \| status` | The same for mid and small caps, delisted ones included, in a separate store ([`docs/earnings_coverage.md`](docs/earnings_coverage.md)) |
| `wf backtest` / `wf run` | Backtest / walk-forward a strategy config |
| `wf compare` / `wf reproduce <run>` | Leaderboard / exact re-run |
| `wf phases <runs>` | Phase average: each run, their spread, and the equal-weight book of their daily returns |
| `wf features build \| labels \| list \| ablate` | Feature datasets, their contents, family ablation |
| `wf events scan \| show` | The opening scan (gaps, opening range, volume; raw and relative) / how often gaps happen |
| `wf train` / `wf retrain [--scheduled]` | Train a model walk-forward / retrain on newer data |
| `wf market` | Current market regime |
| `wf costs spreads \| report \| calibrate \| breakeven` | Quoted spreads, slippage report, cost model, cost sensitivity |
| `wf evaluate --candidate <run>` | Budgeted holdout evaluation |
| `wf review daily \| weekly` | The daily review / the agent's weekly digest, now |
| `wf agent budget \| snapshot \| settings \| run` | The research agent: spend and gate, its data, its deny rules, one run |
| `wf agent merge` | Join the agent's own registry to the main one now. Only in Docker |
| `wf study register <entry>` / `wf study list` | Pay for a study's one main test before it runs / the year's points and all main tests (possible from 2027-01-01) |
| `wf paper` | Run the paper trading service (what `make runner-up` starts) |
| `wf paper check \| status \| halt \| resume \| flatten \| decide \| eod \| health` | Inspect and control paper trading. Only in Docker, except `halt` and `health`. |
| `wf collect` | Run the collector (what `make collect-up` starts). Recording live bars and quotes is off: `live_data.record_bars`, `record_quotes` in `configs/system.yaml` |
| `wf data bills [--full]` | Update the US Treasury's 3-month bill rates (the nightly refresh does it too) |
| `wf backup run \| list \| verify \| restore` | Encrypted backups: make one, list, check, unpack into an empty folder ([runbook](docs/runbook.md)). Off until set up. `run` only in Docker; on Windows the others need `--folder` |
| `wf alerts test` | Test message to every alert channel |
| `wf config check` | Validate `configs/system.yaml` |

Every command has `--help`. Commands for later milestones (`wf live`, `wf tax`) exist and say which
milestone delivers them. `wf promote` is still a placeholder: the promotion gates run in the 16:30 job,
and their status is in the daily summary and on the dashboard's Champion & challengers page.

---

## Configuration

Nothing is hard-coded: every number lives in YAML under `configs/` and is validated when loaded.

| File | What it controls |
|---|---|
| `configs/system.yaml` | The universe, portfolio limits, costs, data, research thresholds, the holdout, paper trading (sleeves, shadows, model shadows, schedule, risk limits, promotion gates), the retrainer, what a backup holds and how long it is kept |
| `configs/strategies/*.yaml` | One strategy each: parameters, symbols, timeframe, sweep grid, walk-forward windows (`regime/`: the same strategies behind regime gates; `entry/`: the reversal with intraday entries; other subfolders hold one study each) |
| `configs/universe/us_broad.yaml` | The broad universe: bands, membership rule, sweep, Alpaca call rate and size limit, how a dead ticker is settled (`us_broad_filed_endings.csv`: deals and bankruptcies shown by the companies' 8-Ks) |
| `configs/costs/*.yaml` | Measured costs by dollar volume and price (`us_stocks.yaml`), and also by time of day (`us_stocks_intraday.yaml`); used only by run configs that name one. `approved_lower.yaml`: the run configs that may charge less than the rules, each with its reason (built 2026-12-24, not deployed) |
| `configs/daily_close_fixes.csv` | Wrong vendor closes, corrected when daily bars are read |
| `configs/added_actions.yaml` | Splits, mergers, spin-offs and dividends that Alpaca doesn't list, with a source each. Rows of reserved companies: `data/reserve/added_actions.yaml` |
| `configs/news.yaml` | The news cache: directory, page size, symbols per request, rate limit |
| `configs/earnings.yaml` | The earnings cache: directory, EDGAR User-Agent (and optional contact e-mail), request rate, ticker -> CIK overrides |
| `configs/earnings_broad.yaml`, `configs/earnings_cik_fixes.yaml` | The mid and small-cap earnings store: how much evidence a ticker's company needs, hand-checked CIKs (`earnings_broad_store.yaml` is what a strategy config names to read it) |
| `configs/calendar/fomc_statements.yaml` | FOMC statement dates for the calendar study |
| `configs/data_refresh.yaml` | The nightly data refresh run by the retrainer: days, time, symbols, which steps run |
| `configs/dashboard.yaml` | The dashboard's own settings: which paper accounts are reserved for what |
| `configs/events/*.yaml` | The opening scan's relative gaps: each stock's sector ETF |
| `configs/features/*.yaml` | Feature sets: which families and features, feed, decision grid |
| `configs/models/*.yaml` | Model configs: feature set, label horizon, model type and parameters, trade rules |
| `configs/data_quality_allowlist.yaml` | Known, checked data-quality findings the report doesn't count as errors |

`wf config check` validates `system.yaml`. Each run stores the fully resolved config, so changing a
YAML file never changes an old result.

---

## Project layout

```
walkforward/        the package (the `wf` command line is walkforward/cli.py)
  data/             data sources, cache, calendar, corporate actions, universe (top 100 and broad), news, earnings, collector
  engine/           the backtester: clock, data view, broker, costs, portfolio, sizing
  strategies/       baselines, reversal variants, earnings drift, opening gaps, time-of-day and calendar rules,
                    regime gates, the model strategies, cash
  events/           the opening scan: gaps, opening range, relative gaps
  features/         feature families, registry, feature store, ablation, market state, daily regime signals
  labels/           forward returns net of cost, triple barrier
  models/           ridge/logistic/LightGBM, training, forward (shadow) runs, retraining
  research/         runner, walk-forward, purged CV, metrics, robustness, deflated Sharpe, registry, evaluator,
                    intraday entries, phase averages, intraday costs, spread estimates, trade-state diagnostic,
                    placebo (how often luck clears a study's bars)
  costs/            fills, quoted spreads, comparison with the cost model, break-even
  live/             paper trading: orders, risk, reconciliation, runner, scheduler, shadows, promotion
  monitoring/       alerts, heartbeat, daily review, weekly digest, dashboard
  agent/            the research agent: data snapshot, launcher, settings, budget gate
  reports/          HTML run reports
  backup/           encrypted backups: contents, database copies, archive, retention, restore
  tooling/          protected paths, tracked-files check
  docs_check.py     documents: every study indexed, links work, trial count current
configs/            all settings (see above)
tests/              mirrors walkforward/ one-to-one
docs/               SPEC, architecture, runbook, progress, roadmap, journal and research_journal/, ideas backlog,
                    broad universe, earnings coverage
data/ experiments/ reports/ logs/   generated, git-ignored, mounted into the containers
```

---

## Development

Local development uses [uv](https://docs.astral.sh/uv/) and Python 3.12. CI also tests 3.11.

```bash
uv sync                      # create .venv with all dependencies
uv run pre-commit install    # lint, type checks and the tracked-files check on every commit
uv run wf --help

# the checks CI runs
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
# the tests on four workers, as in CI; on the computer that trades only while the market is closed
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run pytest -n 4 --dist worksteal

uv run python -m walkforward.docs_check   # part of the tests: missing studies, broken links, old trial count
```

Conventions:
- **Tests:**
  - every module has a matching test file (`tests/<same path>/test_<module>.py`, enforced);
  - coverage stays at or above 90% (currently ~99%);
  - unit tests never use the network;
  - CI runs them in parallel, in any order: each one needs its own folder (`tmp_path`) and no state from another;
  - known gap: a parallel worker that crashes while it shuts down, after its last test, isn't noticed (`tests/conftest.py`).
- **Features:** every feature needs a hand-computed test and a truncation test. Recomputing on data
  cut at any point must reproduce the same past values, which proves there's no lookahead.
- **Real-data checks** need the local cache: `uv run pytest -m integration --no-cov`.
- **Docker:** `make test` runs everything in Docker, in one process. CI runs the same tests in the image with four workers.

---

## Safety

- **Paper only.** The paper service refuses to start if it can see live keys or `.env.live`.
- **Live trading is locked** behind human-only steps: a separate live host, `.env.live`, a signed
  `live_approval.yaml` and `wf live approve` (milestone 10), after the go-live gates in SPEC §12.3.
  Nothing in this repo can switch it on by itself.
- **Every order passes a risk check:**
  - position and order size limits;
  - gross exposure;
  - a price collar;
  - an order rate limit;
  - a daily loss limit.

  On top of that there's a kill switch, and reconciliation halts a sleeve on any mismatch.
- **Protected paths.** The research agent can't change the engine, metrics, evaluator, live
  trading code, cost model, promotion gates, its own guardrails, their tests or the CI config. CI
  enforces this (`walkforward/tooling/protected_paths.py`), and its settings deny the edits.
- **Secrets and local-only files are never committed.** A pre-commit hook and CI check every tracked
  file (`make check-tracked`). Local-only files to back up privately:

  | Path | What it is |
  |---|---|
  | `.env` | API keys |
  | `CLAUDE.md` | Ground rules for Claude Code sessions |
  | `agent/` | The research agent's instructions, settings and prompts (milestone 7) |
  | `data/reserve/assignment.parquet` | Which companies are kept for main tests |
  | `experiments/registry.db` | Every trial ever run: can't be recreated |
  | `data/live/` | The paper accounts' order books, state and forward records: can't be recreated |
  | `logs/` | Alerts and the agent's run records |
  | `data/collected/` | Live bars and quotes recorded up to 2026-12 (large), and the daily market snapshots |
  | `data/reference/assets_daily/` | Alpaca's asset flags, one dated file a day: can't be recreated |
  | `models/`, `experiments/models/`, `experiments/runs/` | Trained models and run results: can be made again, but it takes hours |
  | Claude Code's notes for this project (outside the repo) | Working notes |

  **Backups:** an encrypted daily backup is built and tested on small made-up projects, not yet with the real data, and **off until the owner sets a folder and a password** ([`docs/runbook.md`](docs/runbook.md): set-up, restore, alerts). Until then every copy is on the same disk and wouldn't survive its failure.
  Once on, the retrainer writes one file at 18:15 ET on weekdays and Sundays and reads it back. It holds the registries, order databases, `data/live/`, `logs/`, `agent/`, news, earnings, reference data, universe and reserve; on Sundays also `experiments/runs/`, the broad earnings store, insider data and the models in use.
  `CLAUDE.md` and the notes need two optional settings. Never in it: `.env`. Not in it either: `data/collected/`, `reports/`, market prices and other models.
  It needs the package `cryptography`: a checkout older than 2026-12-23 needs `uv sync` once, or `uv run wf` and the tests fail there.
  Don't copy a database file by hand while services write it: a plain copy can miss the newest entries. After a restore, follow the runbook's order: an old, never sent decision could otherwise go out.

---

## Roadmap

| # | Milestone | Status |
|---|---|---|
| 0 | Repo setup: tooling, Docker, CI, git hygiene | ✅ |
| 1 | Data: historical cache, quality report, point-in-time universe | ✅ |
| 2 | Backtest engine | ✅ |
| 3 | Baseline strategies, evaluation, registry, reports | ✅ |
| 4 | Paper trading v1: order management, risk, reconciliation, collector, alerts | ✅ |
| 5 | Own models: features, labels, purged CV, ridge/LightGBM, ablation | ✅ |
| 6 | Champion/challenger: model shadows, holdout evaluator, promotion, retrainer, costs from fills | ✅ |
| 7 | Research agent: daily review, AI research sessions several evenings a week under guardrails | ✅ (supervised `propose` weeks running) |
| 8 | UI: dashboard for every result, trade and decision | 🚧 (lean version: nine pages) |
| 9 | Live readiness (still paper): chaos tests, runbook, 3 months incident-free | |
| 10 | Live stage 1: small capital, human-approved, hard limits | |

Details for each are in [`docs/SPEC.md`](docs/SPEC.md) §17.

## License

MIT
