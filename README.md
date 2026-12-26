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
| **Docs** | [Every result, in tables](#everything-we-have-tested), [`docs/results.md`](docs/results.md) (the older results in detail), [`docs/SPEC.md`](docs/SPEC.md) (the design), [`docs/progress.md`](docs/progress.md) (what's built, decisions, results), [`docs/journal.md`](docs/journal.md) (research log), [`docs/roadmap.md`](docs/roadmap.md) (what works, waits, runs and failed), [`docs/own_ideas.md`](docs/own_ideas.md) (ideas of our own, none backtested, with the reasons for the rejected ones), [`docs/known_approaches.md`](docs/known_approaches.md) (twelve well-known approaches and what they are worth here), [`docs/architecture.md`](docs/architecture.md) (how the pieces fit), [`docs/multiple_testing_proposal.md`](docs/multiple_testing_proposal.md) (the new rule against lucky results: reasons, simulation, as built) |

---

## Contents

- [How it works](#how-it-works)
- [Results so far](#results-so-far): [running now](#running-now), [everything we have tested](#everything-we-have-tested), [well-known approaches and ideas without a test](#well-known-approaches-and-ideas-without-a-test), [where to look for more](#where-to-look-for-more)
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
    E -->|fills + quotes| G[Check of the cost model<br/>against our own trades]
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
   and nothing is held more than 5 days (a research run may test up to 7, or months if its config asks, as an exploration only). A run can charge costs by liquidity and price (and time of day)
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
7. **Costs checked against our own trades.** Every paper fill is compared with the price at decision time.
   Fills decided on one day and made on the next don't count: the market's overnight move is not a cost.
   From 200 intraday marketable fills on they are compared with the cost model every month. They never change a cost,
   because the broker simulates them.

**Ground rules** (SPEC §2):
- No lookahead.
- Costs always on.
- Forward data is the final judge.
- The holdout is never tuned against.
- Every trial is counted (known gap: one engine run was never logged).
- Train the way you trade: same data feed, point in time.

---

## Results so far

**Nothing we have tested is proven to beat simply holding SPY (the S&P 500 fund) after costs.** Two small effects passed their own written test, but neither is proven, and both look weaker in recent years.
Rules that own less of the market in bad times did make the falls smaller, for a lower return. Everything below is fake money or past data.

**Quick answers**

| Approach | Tested? | What came out |
|---|---|---|
| Trend following | Yes, on the US market, five asset classes, bitcoin and ether, bond funds | [Smaller falls on the US market and across asset classes, for a lower return](#long-term-trend-and-asset-allocation); not shown to beat SPY |
| Relative strength across asset classes | Yes, held five sessions | [Failed: nothing before 2016; ahead since (+2.7% a year), but it could be luck](#long-term-trend-and-asset-allocation) |
| Momentum in stocks and country funds | Yes, held five or six sessions | [Failed](#momentum-and-relative-strength) |
| Risk parity, volatility targeting | Yes, simple forms | [Smaller falls for a lower return; not shown to beat SPY, and below it in recent years](#long-term-trend-and-asset-allocation) |
| Combining strategies | Yes, three studies | [All three failed](#combinations) |
| Options on index funds | Yes, 26 rules | [None passed; one weak lead, before costs only](#options-on-index-funds) |
| Our own prediction models | Yes | [Over the next 15 to 60 minutes they rank stocks better than chance, but not by enough to pay for trading; over days they don't. None beat SPY](#our-own-prediction-models) |
| Holding stocks for 1 to 6 months | **No** (at most 20 sessions, as a side check in two studies) | Allowed for research since 2026-12-24, and the engine can now run it (up to 126 sessions), as an exploration only; [no candidate yet](docs/own_ideas.md#holding-for-three-weeks-to-twelve-months), and no wider search in single stocks now (our judgement): the needed gain is larger than any we have found that still holds after publication and costs ([why](docs/known_approaches.md#holding-for-months-how-we-would-test-it-and-what-can-be-shown)) |

- **The seven directions:** [what we know about each](docs/known_approaches.md#the-owners-seven-directions-2026-12-24) on the owner's list (longer holds, trend, strongest asset classes, adapting, weights by volatility, combining, original strategies).
- **How much SPY?** [A table](docs/known_approaches.md#how-much-spy-a-table-for-the-owner) shows how far $10,000 could fall with 100%, 80%, 60% and so on of it in SPY, and what it might become in ten years.
- **What do the largest funds cost to trade?** SPY, QQQ and IWM really cost 2 to 5 cents for each $1,000 bought or sold from 10:00 on, our tests charge 40; whether new ideas may be tested at 10 to 15 cents is [for the owner to decide](docs/roadmap.md#needs-a-human-decision), and until then nothing changes.
- **What is certain with real money?** [Interest, fees and tax](docs/live_readiness.md#what-is-certain-interest-fees-and-tax-2026-12-26): in the US a strategy that is always invested and sells within a year must earn roughly 1 to 1.5 points a year more than SPY (2.2 to 3.6 at high tax rates), only to leave as much after federal tax as SPY held for ten years. General arithmetic with an assumed 7 to 9% for SPY, not tax advice: ask a tax professional.
- **How big must an idea's gain be?** [The entry check](docs/ideas_backlog.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) shows it for 14 kinds of trades, and [a map](docs/ideas_backlog.md#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) for brief trades, from 30 minutes to five sessions. Half of the best gain we have seen covers about 40 to 50% of what a proof needs at best.

| Section | What it answers |
|---|---|
| [Running now](#running-now) | What trades on paper today, and why |
| [Everything we have tested](#everything-we-have-tested) | Every study and strategy with its result, by theme |
| [Well-known approaches and ideas without a test](#well-known-approaches-and-ideas-without-a-test) | Twelve known approaches in short, and what was ruled out by reading and arithmetic |
| [Where to look for more](#where-to-look-for-more) | Which document answers which question |

**How to read the numbers**
- **Sharpe:** gain per unit of ups and downs; higher is better. SPY had about 0.8 to 0.9 since 2016 and about 0.5 over longer periods.
- **Drawdown** (worst fall): the largest loss from a peak to the low after it.
- **bps** (basis points): hundredths of a percent; 10 bps of $1,000 is $1. Costs **a side** are paid twice: once for buying, once for selling.
- **t:** how clearly a result differs from luck; we ask for at least 2, usually more. **Not significant** means it could be luck.
- **A rule can have the higher number and still fail:** when the lead could be luck, or is gone in recent years.
- **Aggressive:** a rule that risks large losses for a chance of a large gain. **Ridge** and **LightGBM:** two standard kinds of prediction model, a simple formula and many small decision trees.

### Running now

All on paper accounts, with fake money. None of these is a proven strategy: they run to check our assumed costs or to collect results on days nobody has seen.
Paper trading finds faults and shows whether a ranking survives. The broker simulates the fills, so they are a check of our costs, not a measurement. It can't prove a gain of the size we have measured within two years.
"Since" is the first day that counts; the services and the probe's first fills began a day earlier, on 2026-12-16.

| Name | What it does | Since | Orders? | Why it runs |
|---|---|---|---|---|
| **Champion** (`xs_reversal_long`) | Buys the ten stocks that fell most over three days, among the 100 most traded, and sells after three days | 2026-12-17 | Yes | The yardstick for the others. Its backtest is below SPY: Sharpe about 0.59 against 0.85, at an assumed 4 bps a side. Quotes just after the open suggest about 9, which would make it lower ([why](docs/ideas_backlog.md#what-the-champions-costs-really-are-2026-12-25)); even free trading would only about [equal SPY for its risk](docs/ideas_backlog.md#would-the-same-signals-earn-more-if-we-traded-them-better-2026-12-26) |
| **Execution probe** (`orb_probe`) | Buys funds that break above their range of the first half hour, and sells before the close | 2026-12-17 | Yes | Only to compare the fills of paper orders with our assumed cost. The strategy itself loses |
| **Model sleeve** (`model_sleeve`) | Buys the stocks that our 15-minute model ranks highest, if the expected gain is worth the cost | 2026-12-17 | Yes | To compare fills in stocks with our assumed cost. No trade from 2026-12-17 to 12-22: no expected gain was large enough |
| **Municipal funds at New Year** (`muni_new_year`) | Buys 25 municipal bond funds after December's tax sales and holds them for nine sessions, once a year, with $1,000 | 2026-12-23 | Yes, first decision 2026-12-24 | Passed its test, but not proven; approved by the owner to collect data |
| **Overnight shadow** (`overnight_shadow`) | Holds index funds only at night | 2026-12-17 | No | Costs ate its gain in the backtest; it collects new data |
| **Champion with a volatility switch** (`reversal_volrank80_shadow`) | The champion, but in cash while SPY swings a lot | 2026-12-23 | No | Was a lead, failed its re-test on 2026-12-23; the first to go when its place is needed |
| **Month-end switch** (`month_end_switch_shadow`) | Holds SPY, and long Treasuries in a month's last sessions if SPY did better that month | 2026-12-23 | No | Does the month-end effect still exist? Little sign of it since 2016 |
| **Yesterday's weakest funds** (`weakest_funds_shadow`) | Buys yesterday's three weakest of 16 sector and industry funds for one day | 2026-12-24 | No | A lead before costs; failed after them |

A *shadow* only writes down what it would have done. Four of six places for shadows are taken. The two of our 15- and 30-minute models are stopped since 2026-12-25; the last evening they calculated was 2026-12-24. [One calculation in January 2028](docs/research_journal/2026-12-25-model-shadows-second-reading.md) replaces them. Ideas that just missed our bar aren't followed on new days: at half their published gain a clear answer would take many years ([figures](docs/ideas_backlog.md#why-we-dont-follow-near-misses-on-new-days-2026-12-26)). Two more $1,000 paper accounts stay empty.

### Everything we have tested

**Themes:** [Long-term trend and asset allocation](#long-term-trend-and-asset-allocation) · [Momentum and relative strength](#momentum-and-relative-strength) · [Reversal: buying what fell](#reversal-buying-what-fell) · [Within the day](#within-the-day) · [Overnight](#overnight) · [Calendar and flows](#calendar-and-flows) · [Company events and insiders](#company-events-and-insiders) · [Options on index funds](#options-on-index-funds) · [Our own prediction models](#our-own-prediction-models) · [Combinations](#combinations) · [Measurements, not strategies](#measurements-not-strategies)

One file in [`docs/research_journal/`](docs/research_journal/) is one study. A study with several rules has several rows and counts once below, at its best verdict.
The first number in a row is the strategy's Sharpe after normal costs, against SPY's in the same years, unless the row says otherwise. Research data mostly run from 2016 to mid-2026.

| Verdict | What it means | Studies |
|---|---|---|
| Passed, not proven | Met the rules written for it, but isn't confirmed | 2 |
| Lead | Promising in some part; not good enough to trade, and several failed their own test | 9 |
| Failed | This version doesn't work. The idea's category stays open | 60 |
| Measured | A measurement or correction, not a strategy | 8 |
| Waiting | Rules are written, the result isn't in | 1 |
| Not run | Closed before a test, mostly because of its costs | 8 |

#### Long-term trend and asset allocation

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Own the US market only while it is above its 200-day average | decided weekly | Sharpe 0.54 against SPY's 0.41 (2000 to 2025), not significant; less than half SPY's worst fall, for a lower return | Lead (only lowers risk) | [weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md) |
| Own less of the US market when it is volatile (volatility targeting) | decided weekly | 0.44 against SPY's 0.41, not significant, and below SPY since 2017; less than half its worst fall, for a lower return | Lead (only lowers risk) | [weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md) |
| The 200-day trend with twice the money | decided weekly | 0.52 against SPY's 0.41, below the plain trend rule | Failed | [weekly-market-timing](docs/research_journal/2026-12-22-weekly-market-timing.md) |
| **Trend following across asset classes:** US stocks, foreign stocks, property, Treasuries and gold, each only above its 200-day average | weekly | 0.58 against SPY's 0.55 since 2005, but 0.65 against 0.75 since 2016. Worst fall −13% (SPY −55%, SPY and cash at equal risk −24%), for 6.1% a year against SPY's 11.1% | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| The same trend rule with 3x funds (aggressive) | weekly | 0.73 against SPY's 0.83 since 2009 | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| Equal mix of the same five asset classes | always, reset weekly | 0.55, the same as SPY's 0.55 | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| **Risk parity (simple form):** the same mix weighted by volatility | always, reset weekly | 0.67 against SPY's 0.55 since 2005, but 0.63 against 0.75 since 2016. Worst fall −22% (SPY −55%, SPY and cash at equal risk −27%), for 7.3% a year against SPY's 11.1% | Failed | [diversified-core](docs/research_journal/2026-12-22-diversified-core.md) |
| **Relative strength across asset classes:** the five strongest of 53 country, sector, bond and commodity funds | 5 sessions | +2.7% a year beyond SPY and the average fund since 2016, not distinguishable from luck (t 0.80) | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |
| Bitcoin or ether only while it trends up (aggressive) | days to weeks | Best of three rules: 0.65 against SPY's 0.72 since 2021. Undecided rather than disproved | Failed | [crypto-trend](docs/research_journal/2026-12-22-crypto-trend.md) |
| Trend in municipal bond funds, first look | days to weeks | +2.8% a year beyond holding the fund since 2016 (t 3.42) | Lead | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |
| The same trend on other funds and traded a session later | days to weeks | +3.1% a year since 2016 (t 3.85), but +0.3% before, so it failed its own test. At most a place for idle cash | Lead | [flow-follow-ups](docs/research_journal/2026-12-22-flow-follow-ups.md) |
| Trend in junk bond funds | days to weeks | −0.1% a year beyond holding the fund since 2016 | Failed | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |

#### Momentum and relative strength

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Last month's winners among mid-size companies, on heavy trading | 6 sessions | 0.05 against SPY's 0.86 | Failed | [short-term-momentum](docs/research_journal/2026-12-22-short-term-momentum.md) |
| First close above a one-year range, mid-size companies | 6 sessions | −0.17 against SPY's 0.86 | Failed | [range-breakout](docs/research_journal/2026-12-22-range-breakout.md) |
| The four strongest of 19 country funds | 5 sessions | +1.6% a year beyond SPY and the average fund since 2016 (t 0.68), negative before | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |
| The strongest of seven wild funds, alone (aggressive) | 1 session | Fell 97% and 89% at worst in the two periods | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |

#### Reversal: buying what fell

The champion buys the ten stocks that fell most among the 100 most traded. Most of its variants up to 2026-12-21 were tested on an older stock list with errors; on the corrected list the champion itself scores lower.

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| **The champion,** first test | 1 to 5 sessions | 0.67 against SPY's 0.86; averaged over start dates and on corrected data about 0.59 against 0.85, at 4 bps a side, probably too low at the open ([why](docs/ideas_backlog.md#what-the-champions-costs-really-are-2026-12-25)) | Failed (kept as reference) | [baselines](docs/results.md#baseline-strategies) |
| Buying losers and shorting winners (market-neutral) | 3 sessions | 0.20 against SPY's 0.91; about 0.18 with corrected dividends (estimate) | Failed | [baselines](docs/results.md#baseline-strategies) |
| RSI(2): funds after a sharp short fall | days | 0.20 against SPY's 0.90 | Failed | [baselines](docs/results.md#baseline-strategies) |
| Champion switched off in bad markets (8 rules); the same for opening breakouts | 1 to 5 sessions | Best rule 0.88 against SPY's 0.86; it failed its re-test (next row) | Failed | [regime-filters](docs/research_journal/2026-12-18-regime-filters.md) |
| Re-test: champion in cash while SPY is volatile | 1 to 5 sessions | 0.69 against SPY's 0.85 | Failed | [volatility-gate-clean-list](docs/research_journal/2026-12-22-volatility-gate-clean-list.md) |
| Champion sized by volatility | 1 to 5 sessions | Half size in stormy markets: 0.86, the same as SPY, on the old list only. The other four sizes failed; choosing a rule for each half-year was inconclusive | Lead | [vol-scaled-reversal](docs/research_journal/2026-12-19-vol-scaled-reversal.md) |
| Champion bought at 09:45 instead of the open | 1 to 5 sessions | 0.99 against SPY's 1.14 (mid-2022 to mid-2026); re-measured on corrected data 0.86 | Failed | [delayed-reversal-entry](docs/research_journal/2026-12-19-delayed-reversal-entry.md) |
| Champion that sells before it buys | 1 to 5 sessions | 0.55 against SPY's 0.86 | Failed | [sells-first-rebalance](docs/research_journal/2026-12-19-sells-first-rebalance.md) |
| Champion renewed a part each day | 1 to 5 sessions | 0.45 against SPY's 0.86 | Failed | [staggered-reversal](docs/research_journal/2026-12-20-staggered-reversal.md) |
| Falls beyond the market's or the sector's own | 1 to 5 sessions | 0.69 (market) and 0.59 (sector) against SPY's 0.86 | Failed | [residual-reversal](docs/research_journal/2026-12-21-residual-reversal.md) |
| Without stocks that fell on heavy volume | 1 to 5 sessions | 0.46 at best, against SPY's 0.86 | Failed | [volume-reversal](docs/research_journal/2026-12-21-volume-reversal.md) |
| Without stocks that fell on their results | 3 sessions | 0.40 against SPY's 0.89 | Failed | [explained-losers](docs/research_journal/2026-12-23-explained-losers.md) |
| Reversal in mid-size and small companies | 3 sessions | −0.00 (mid) and −0.11 (small) against SPY's 0.85 | Failed | [small-cap-reversal](docs/research_journal/2026-12-21-small-cap-reversal.md) |
| Champion traded at the close | 3 sessions | 0.48 against SPY's 0.85 | Failed | [champion-at-the-close](docs/research_journal/2026-12-22-champion-at-the-close.md) |
| Sharp falls without a company filing, mid-size and small companies | 5 sessions | 0.32 against SPY's 0.89 | Failed | [frequent-stock-rules](docs/research_journal/2026-12-22-frequent-stock-rules.md) |
| Index funds after a weak close | up to 5 sessions | 0.63 against SPY's 0.89 | Failed | [weak-close-etfs](docs/research_journal/2026-12-22-weak-close-etfs.md) |
| The week's weakest country or industry funds, and yesterday's weakest (first look) | 1 or 5 sessions | −4.2%, −2.4% and +2.9% (t 0.74) a year beyond SPY and the average fund since 2016 | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |
| Yesterday's three weakest sector and industry funds, at measured costs | 1 session | −0.5% a year after costs (+10.2% before them), beyond SPY and the average fund | Lead (before costs only) | [yesterdays-losers](docs/research_journal/2026-12-22-yesterdays-losers.md) |
| The same, bought and sold in the opening auction | 1 session | 0.81 against SPY's 0.84; failed its own test | Lead (before costs only) | [losers-in-the-auction](docs/research_journal/2026-12-22-losers-in-the-auction.md) |
| The same, sold after half an hour | 30 minutes | −0.67 against SPY's 0.84 | Failed | [first-half-hour](docs/research_journal/2026-12-22-first-half-hour.md) |
| The day's worst large stocks for the last half hour | 30 minutes | −1.52 against SPY's 0.89 | Failed | [last-half-hour](docs/research_journal/2026-12-22-last-half-hour.md) |

#### Within the day

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Opening range breakout on funds | hours | −2.40 against SPY's 0.90 | Failed | [baselines](docs/results.md#baseline-strategies) |
| VWAP reversion: back to the day's average price, on funds | minutes to hours | −6.13 against SPY's 0.90 | Failed | [baselines](docs/results.md#baseline-strategies) |
| Stocks that open far above or below yesterday's close | hours | 0.39 (up) and −0.64 (down) against SPY's 0.78 | Failed | [opening-gaps](docs/research_journal/2026-12-18-opening-gaps.md) |
| The same gaps, net of the market's or the sector's | hours | 0.56 at best, against SPY's 0.78, and no better than random entries | Lead (weak) | [relative-gaps](docs/research_journal/2026-12-18-relative-gaps.md) |
| Jumps on the morning after results, two positions (aggressive) | hours | 0.10 against SPY's 0.78 | Failed | [intraday-aggressive](docs/research_journal/2026-12-22-intraday-aggressive.md) |
| The first half hour predicts the last, SPY and QQQ | 30 minutes | −3.59 against SPY's 0.86; nothing before costs either | Failed | [intraday-momentum](docs/research_journal/2026-12-21-intraday-momentum.md) |
| The last half hour on days with a big move | 30 minutes | −1.49 against SPY's 0.86 | Failed | [big-move-close](docs/research_journal/2026-12-21-big-move-close.md) |
| Dealer hedging: the last half hour when option dealers must follow the market | 30 minutes | −1.2 bps a trade after costs | Failed | [dealer-gamma](docs/research_journal/2026-12-23-dealer-gamma.md) |
| Stocks with weak nights, held for the day | open to close | −0.37 against SPY's 0.86 | Failed | [tug-of-war](docs/research_journal/2026-12-21-tug-of-war.md) |
| Nasdaq breakouts during the day, also at three times (aggressive) | hours | 0.78, and 0.91 at three times, against SPY's 0.89. For a trade within the day the fairer test is against bills: beyond the Nasdaq fund's own day t 2.53, and 3.04 at three times, the same trades at a lower assumed cost (2.83 needed; at QQQ's cost it is missed too). Closed all the same: the rule lost on two other funds, is one of about 250, and its years are used up | Failed | [nasdaq-breakout](docs/research_journal/2026-12-22-nasdaq-breakout.md) |
| The same breakouts on other funds, and on top of SPY | hours | −0.69 on two other funds; on top of SPY 0.98 against 0.89, not significant | Failed | [breakout-follow-up](docs/research_journal/2026-12-22-breakout-follow-up.md) |
| One market moves first, a related fund follows late (4 rules) | hours | Best rule: −2.8 bps a trade after costs | Failed | [lead-lag](docs/research_journal/2026-12-22-lead-lag.md) |
| Bond auctions, month-end last hour, panic openings, lagging and leading sectors, midday crash | hours | None of six is above zero with any certainty in both periods | Failed | [six-intraday-ideas](docs/research_journal/2026-12-22-six-intraday-ideas.md) |
| Large stocks that rise after a morning filing; a stock whose leveraged fund must buy at the close (aggressive) | hours | −0.26 against SPY's 1.00; −0.54 against 1.40 | Failed | [frequent-stock-rules](docs/research_journal/2026-12-22-frequent-stock-rules.md) |
| Opening breakouts in the day's busiest stocks ("stocks in play") | hours | Costs at least 11.3 bps a trade, the published gain is 7.9 | Not run | [stocks-in-play](docs/research_journal/2026-12-23-stocks-in-play.md) |
| Overnight jumps with and without a company filing | hours | Costs 29.9 bps a trade, 15 were allowed | Not run | [filing-gaps](docs/research_journal/2026-12-22-filing-gaps.md) |

#### Overnight

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Index funds only at night | 1 night | −0.65 against SPY's 0.90 | Failed | [baselines](docs/results.md#baseline-strategies) |
| Stocks with strong nights, held overnight | 1 night, or up to 5 sessions | 0.32 against SPY's 0.86; kept up to 5 sessions 0.61 | Failed | [overnight-persistence](docs/research_journal/2026-12-21-overnight-persistence.md) |
| A bitcoin fund only at night | 1 night | 0.62 against SPY's 0.78 | Failed | [bitcoin-etf-nights](docs/research_journal/2026-12-22-bitcoin-etf-nights.md) |
| SPY in the night before the monthly option settlement | 1 night | −3.4 bps a night after costs since 2022 (+14.6 before) | Failed | [expiry-morning](docs/research_journal/2026-12-22-expiry-morning.md) |
| Gold only at night | 1 night | −4.1% a year beyond holding it, since 2016 | Failed | [ten-odd-ideas](docs/research_journal/2026-12-22-ten-odd-ideas.md) |
| Asian funds after a weak US day | 1 night | −1.5% a year beyond SPY and the average fund since 2016 | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |

#### Calendar and flows

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Turn of the month, days before holidays, days before Fed statements | 1 to 4 sessions | 0.55 at best, against SPY's 0.84 | Failed | [calendar-effects](docs/research_journal/2026-12-21-calendar-effects.md) |
| **Month-end rebalancing abroad:** the month's loser of stocks and bonds in its last sessions, four countries | 3 sessions | Passed since 2002 (t 2.97), but only +0.6% a year since 2016 (t 0.64) | Passed, not proven | [month-end-abroad](docs/research_journal/2026-12-22-month-end-abroad.md) |
| The same in the US | 3 sessions (1980 to 2002), 4 (since 2002) | Failed on the unseen years 1980 to 2002 (t 1.00, 1.65 needed). On top of SPY since 2002, on days already seen: 0.86 against 0.66 | Failed | [month-end-rebalancing](docs/research_journal/2026-12-22-month-end-rebalancing.md) |
| The same, traded only at the open | 4 nights | Met its written rule by a hair (t 2.17), but that is too small for a proof (2.83 needed), and since 2016 little is left (t 0.64) | Failed | [month-end-tradable](docs/research_journal/2026-12-22-month-end-tradable.md) |
| **Municipal closed-end funds at New Year,** after December's tax sales | 9 sessions, once a year | +1.5% each New Year beyond an ordinary municipal fund (t 2.19), about +0.6% since 2020; not significant net of the funds' borrowing | Passed, not proven | [forced-sellers](docs/research_journal/2026-12-22-forced-sellers.md) |
| Trading ahead of funds that rebalance when their mix has drifted | days | 0.74 against SPY's 0.67 (t 0.65); below SPY since 2016 | Failed | [forced-sellers](docs/research_journal/2026-12-22-forced-sellers.md) |
| Ten timing ideas: month end, three fear signals, Tuesday, option week, bond auctions, moon, gold at night, strongest industries | 1 session to weeks | None works both before and since 2016; month end came closest (t 1.77 since 2016, 2 needed) | Failed | [ten-odd-ideas](docs/research_journal/2026-12-22-ten-odd-ideas.md) |
| Stocks, Treasuries and gold bought together after a day on which all three fell | 1 session | +1.4 bps a trade before 8 of costs (t 0.18), about 30 needed. Sharpe −0.27 against SPY's 0.89 | Failed | [joint-fall](docs/research_journal/2026-12-24-joint-fall.md) |
| Month-end payback, bonds at month end, weakest of four assets, home or abroad | 4 sessions | None reaches t 2 both before and since 2016; bonds came closest (1.95 and 2.49) | Failed | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |
| Betting on calm with a volatility fund (aggressive) | days to weeks | Missed an 84% loss in one night by a hair; not significant against SPY | Failed | [seven-flow-ideas](docs/research_journal/2026-12-22-seven-flow-ideas.md) |
| Payback and bonds at month end, abroad | 4 sessions | +0.6% and +0.4% a year, not significant | Failed | [flow-follow-ups](docs/research_journal/2026-12-22-flow-follow-ups.md) |
| Junk bonds the day after stocks rise | 1 session | −3.7% a year beyond SPY and the average fund since 2016 | Failed | [frequent-etf-rules](docs/research_journal/2026-12-22-frequent-etf-rules.md) |

#### Company events and insiders

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| After good results, 100 largest companies | 3 or 5 sessions | 0.44 and 0.37 against SPY's 0.85 | Failed | [earnings-drift](docs/research_journal/2026-12-21-earnings-drift.md) |
| After good results, mid-size and small companies | 4 sessions | 0.16 (mid) and −0.02 (small) against SPY's 0.85 | Failed | [small-cap-earnings-drift](docs/research_journal/2026-12-21-small-cap-earnings-drift.md) |
| Before expected results and dividends | up to 5 sessions | At most 6.8 bps a trade before 12 of costs | Failed | [expected-dates](docs/research_journal/2026-12-22-expected-dates.md) |
| After buyback announcements | 5 sessions | 11 bps a trade worse than similar stocks, before costs | Failed | [buyback-announcements](docs/research_journal/2026-12-22-buyback-announcements.md) |
| After company insiders buy their own stock | 5 sessions | 3.7 bps a trade better than similar stocks, before 17.7 of costs | Failed | [insider-purchases](docs/research_journal/2026-12-22-insider-purchases.md) |
| The same from 09:31 to the close, at real prices | 1 day | 1.1 bps a trade more than SPY after costs, 17.1 needed | Failed | [insider-real-costs](docs/research_journal/2026-12-22-insider-real-costs.md) |
| The same on a second set of purchases | 1 day | Closed unread, because the row above failed | Not run | [insider-same-day](docs/research_journal/2026-12-22-insider-same-day.md) |
| The same on later days, a look planned for 2029 | 1 day | Closed unread, for the same reason | Not run | [insider-forward](docs/research_journal/2026-12-23-insider-forward.md) |
| Rises on a company filing; small companies that lag their industry | 5 sessions | −0.13 and 0.46 against SPY's 0.89 | Failed | [frequent-stock-rules](docs/research_journal/2026-12-22-frequent-stock-rules.md) |
| SPAC shares below their trust value | up to 5 sessions | Dropped before the test: 8 of 100 trust values read too high, 5 allowed; the gain needed is about twice the one expected. No price was looked at, so it isn't refuted | Not run | [spac-trust-value](docs/research_journal/2026-12-23-spac-trust-value.md) |
| Earnings gaps by filing, insider clusters, dividend increases, two changes to our models | hours to days | Expected gains below the costs, or too small to be seen | Not run | [dropped-ideas](docs/research_journal/2026-12-23-dropped-ideas.md) |

#### Options on index funds

See also dealer hedging, under [Within the day](#within-the-day).

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Selling options that expire within a week | 5 sessions | 0.35 against SPY's 1.06 (2024 on); 0.26 against 0.55 since 2006 | Failed | [options](docs/research_journal/2026-12-22-options.md) |
| Put spreads, condors, straddles, calendars (7 rules, 2008 to 2025) | 5 sessions to weeks | Best rule 0.49 against SPY's 0.56 | Failed | [options-strategies](docs/research_journal/2026-12-22-options-strategies.md) |
| Four rules held to expiry, one aggressive | 1 to 5 sessions | Best rule, a covered call: 0.54 against SPY's 0.56 | Failed | [options-to-expiry](docs/research_journal/2026-12-22-options-to-expiry.md) |
| **Hedged skew:** sell a put, buy a call, hedge with shares | 5 sessions | +$1.20 a trade before $11.97 of costs, for an account without interest on short sales; failed its own test | Lead (weak, before costs only) | [options-second-batch](docs/research_journal/2026-12-22-options-second-batch.md) |
| Put spreads only in fear, straddles before the Fed, call spreads in a rising market (aggressive) | 1 to 5 sessions | Best rule 0.11 against SPY's 0.56 | Failed | [options-second-batch](docs/research_journal/2026-12-22-options-second-batch.md) |
| Insuring SPY with puts | 21 sessions | 0.52 against SPY's 0.56; owning less SPY works better | Failed | [options-second-batch](docs/research_journal/2026-12-22-options-second-batch.md) |
| The hedged skew held to expiry | weeks | −0.26 against SPY's 0.56 | Failed | [hedged-skew-longer](docs/research_journal/2026-12-22-hedged-skew-longer.md) |
| Dear or cheap options, weekends, calls after falls or fear (5 rules) | up to 10 sessions | Best rule 0.11 against SPY's 0.80 | Failed | [options-third-batch](docs/research_journal/2026-12-22-options-third-batch.md) |
| Weekend put spreads held to expiry | weekend | −0.24 against SPY's 0.65; a single put 0.12 | Failed | [weekend-spread-to-expiry](docs/research_journal/2026-12-22-weekend-spread-to-expiry.md) |
| Trades between two expiries (calendars, diagonals) | 5 sessions | Costs of $13 to $40 a trade exceed any plausible gain | Not run | [options-term-structure](docs/research_journal/2026-12-22-options-term-structure.md) |

#### Our own prediction models

The first models, and eleven tests of which groups of inputs help, are in the [ablations](docs/journal.md#ablations) and the [detailed results](docs/results.md).

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Daily models for the next 1 to 5 days (ridge) | 1 to 5 sessions | 0.26 at best, against SPY's 0.81; ranking no better than chance | Failed | [models](docs/results.md#our-own-models) |
| Daily models for the next 3 and 5 days (LightGBM) | 3 or 5 sessions | 0.44 at best, against SPY's 0.81; ranking no better than chance | Failed | [lgbm-daily](docs/research_journal/2026-12-17-lgbm-daily.md) |
| 60-minute model (LightGBM) | 60 minutes | −0.20 against SPY's 0.80 | Failed | [models](docs/results.md#our-own-models) |
| 15-, 30- and 60-minute models: which keeps most after costs? | 15 to 60 minutes | 30 minutes: 0.34 against SPY's 0.80. They rank stocks better than chance, but not by enough to pay for trading | Lead | [cost-edge](docs/research_journal/2026-12-17-cost-edge.md) |
| 15-minute ranking, held to the close | hours | −0.41 against SPY's 0.80 | Failed | [close-horizon](docs/research_journal/2026-12-20-close-horizon.md) |
| Half sold after 15 minutes, half after 30 | 15 to 30 minutes | 0.08 against SPY's 0.80 | Failed | [scaled-exit-label](docs/research_journal/2026-12-20-scaled-exit-label.md) |
| Returns compared with the sector as an extra input | 15 or 30 minutes | 0.16 (15 minutes) and 0.04 (30) against SPY's 0.80 | Failed | [sector-relative](docs/research_journal/2026-12-20-sector-relative.md) |
| 15- and 30-minute models on funds | 15 or 30 minutes | −0.34 and −0.48 against SPY's 0.80 | Failed | [etf-intraday](docs/research_journal/2026-12-21-etf-intraday.md) |
| 30-minute model at measured costs | 30 minutes | 0.08 against SPY's 0.80 | Failed | [intraday-costs](docs/research_journal/2026-12-22-intraday-costs.md) |
| The same with orders that wait at the bid | 30 minutes | 0.01 against SPY's 0.80 | Failed | [passive-orders](docs/research_journal/2026-12-22-passive-orders.md) |
| 31 weak signals combined, mid-size and small companies | renewed weekly | 4.2% a year against SPY's 15.2% | Failed | [ml-small-caps](docs/research_journal/2026-12-23-ml-small-caps.md) |
| Do the 15- and 30-minute shadows still rank stocks? | 15 or 30 minutes | Broken by our own repair after 1 of 252 sessions. Its rule counts that as decayed: no figure, both shadows stopped. It says nothing about the models. | Not run | [model-shadows-reading](docs/research_journal/2026-12-23-model-shadows-reading.md) |
| The same two models on 252 later days, second attempt | 15 or 30 minutes | One calculation, on 2028-01-10 | Waiting | [model-shadows-second-reading](docs/research_journal/2026-12-25-model-shadows-second-reading.md) |

#### Combinations

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| Four weak leads in one portfolio at equal risk | mixed | 0.16 against SPY's 0.76 | Failed | [weak-lead-portfolio](docs/research_journal/2026-12-21-weak-lead-portfolio.md) |
| The champion mixed with SPY or sector funds | mixed | 0.82 at best, against SPY's 0.86 | Failed | [reversal-overlay](docs/research_journal/2026-12-21-reversal-overlay.md) |
| One account that switches between calendar effects | 1 to 5 sessions | 5.5% a year against the index's 6.7% in five other countries | Failed | [combined-effects](docs/research_journal/2026-12-22-combined-effects.md) |

#### Measurements, not strategies

| What was tested | Held for | Result | Verdict | Entry |
|---|---|---|---|---|
| The champion averaged over 15 start dates | n/a | 0.68 against SPY's 0.86, on the old stock list (outdated) | Measured | [phase-averaged-champion](docs/research_journal/2026-12-21-phase-averaged-champion.md) |
| The champion on a corrected stock list | n/a | 0.43 against SPY's 0.86 (outdated: about 0.59 against 0.85 since further corrections) | Measured | [champion-clean-universe](docs/research_journal/2026-12-21-champion-clean-universe.md) |
| The champion bought at 09:45, at measured costs | n/a | 0.57 against SPY's 1.01 since July 2020; the first test's 0.99 doesn't stand | Measured | [entry-0945-measured-costs](docs/research_journal/2026-12-23-entry-0945-measured-costs.md) |
| What smaller companies cost to trade | n/a | 9 to 12 bps a side at $25 to 100 million traded a day | Measured | [small-cap-costs](docs/research_journal/2026-12-21-small-cap-costs.md) |
| What the opening auction costs | n/a | About 5.5 bps a side for $10,000 in a large stock in the auction itself, about 15 for orders like the paper champion's, which fill just after it. Of each, 4.2 bps come from a formula, not a measurement ([more](docs/ideas_backlog.md#what-the-champions-costs-really-are-2026-12-25)) | Measured | [opening-auction-cost](docs/research_journal/2026-12-22-opening-auction-cost.md) |
| Wrong closing prices in our data | n/a | 779 corrected; no verdict changed | Measured | [daily-closes](docs/research_journal/2026-12-22-daily-closes.md) |
| Can cheaper trading rescue a failed idea? | n/a | No, by arithmetic on finished studies | Measured | [execution-rescue](docs/research_journal/2026-12-22-execution-rescue.md) |
| The champion's limit for demotion, once sales are counted first | n/a | 2.6 to 4.9 points lower than today's (after 63 sessions a loss of 21.2% instead of 17.6%), so a demotion by it is less likely; not in use yet. The run itself: 0.69 against SPY's 0.89 at 4 bps a side, 0.52 at 8, which is nearer to the measured spread ([why](docs/ideas_backlog.md#what-the-champions-costs-really-are-2026-12-25)) | Measured | [demotion-reference](docs/research_journal/2026-12-24-demotion-reference.md) |

Registry trial count: 32,482 at the last finished study (2026-12-24): every version ever tried, a lower bound, because at least one run was never logged. With so many tries some good-looking results are luck,
which is why a single good number here proves nothing.
For 22 studies of 2026-12-22, both passes among them, git can't show that the rules were written before the result ([details](docs/results.md)).

### Well-known approaches and ideas without a test

Most of these were ruled out, or parked, by reading, counting and arithmetic. Approaches marked * were also tested in some form: see the tables above.

- **About 300 ideas of our own:** [`docs/own_ideas.md`](docs/own_ideas.md), with the reasons against them. Some appear twice. None is ready for a test.
- **Twelve well-known approaches:** [`docs/known_approaches.md`](docs/known_approaches.md). About half had been tested here in some form (marked *), and none is shown to beat SPY. They are good for losing less, not for earning more. Testing them on data back to 1926 wouldn't help either ([why](docs/known_approaches.md#would-a-much-longer-history-help)).

| Approach | In short |
|---|---|
| Volatility targeting* | Smaller falls, no proven gain. A version that acts only in storms was not run: a fixed 90% in SPY does about as well |
| Several trend speeds together (fast and slow) | Later: our data would probably miss it even if it were true |
| Longer holding (weeks to months) | **Still open, no good idea yet.** Allowed for research since 2026-12-24, and the engine can hold for up to about six months, to explore, not to prove. No candidate among stocks, none in a search of events on 2026-12-25, and no wider search now (our judgement; [why](docs/known_approaches.md#holding-for-months-how-we-would-test-it-and-what-can-be-shown)). **What we can show there:** with ten years of prices only a very large or very steady gain; a rule that truly earns 4% a year more than SPY would usually be missed. Our test would find it in about 3 of 100 cases if its lead over SPY goes up and down by about 10% a year, in 35 if by 5% ([made-up data](docs/ideas_backlog.md#what-a-test-of-holds-for-months-would-find-2026-12-25)) |
| Adaptive position sizes* | By volatility yes, as a building block; by recent results no |
| Combining strategies* | Only after each has passed alone, and none has. Several weak signals in one trade: not with the ones we have now, by arithmetic ([why](docs/own_ideas.md#can-several-weak-signals-together-pay-for-one-trade)) |
| Averaging several models | A building block, not a source of gain |
| Time-series momentum (an asset's own trend)* | Smaller falls, no proven gain |
| Risk parity* | Not better than SPY since 2016 |
| A calm mix of shares and bonds, raised with borrowed money to SPY's risk* | Not expected to beat SPY, and we couldn't prove it. Of seven real funds of this kind six trailed SPY over their two to seven full years to 2025; one with gold on top of shares was far ahead (49.9 against 22.9% a year, 2023 to 2025), because gold rose strongly. A loan at our broker costs 6.75% a year, more than Treasuries pay ([figures](docs/known_approaches.md#can-a-calm-mix-with-borrowed-money-beat-spy-2026-12-26)) |
| Drawdown management (holding less after losses)* | Kept as an emergency brake only |
| Minimum variance | No: much effort for what cash does as well |
| Quality and low volatility | No: no large fund of this kind is clearly ahead of SPY. Newer figures of others agree: marks from the accounts, high profit and calm stocks were level with or behind the index ([rows 11 to 13 and 57](docs/known_rules_again.md); one unreviewed website) |
| Selling short* | Stays off. In a study of 162 known rules (2006 to 2020) the short side earned about nothing in shares that are cheap to borrow, and where it earned something, the borrow fee took it. Our own tests with short sales failed too ([why](docs/ideas_backlog.md#looked-at-and-dropped-without-a-test-2026-12-22), "Shorting on bad news") |
| Sector rotation | No, by reading; monthly rotation was never tested here, only holds of up to five days. In others' figures the best three of nine sector funds were level with all nine (8.7 against 8.9% a year since 2000; [row 34](docs/known_rules_again.md), an unreviewed website) |

- **Gains for a small account, held 3 days to 3 months** (searched 2026-12-25 by reading and counting, not backtested): eight mechanisms, **none worth a test** ([figures and reasons](docs/ideas_backlog.md#a-small-account-holds-of-3-days-to-3-months-2026-12-25)).
  - *Closed-end funds that look cheap, held for months:* half the best published gain would be enough against the average fund of this kind, but not against SPY, and SPY is what counts. For the version by discount we also found no asset values that we may use.
  - *Too little gain for their cost:* good results in the smallest companies.
  - *Too few cases or no measured gain:* companies that liquidate, offers for a company's own shares, second share sales of banks, ended US share programmes, rights offerings.
  - *Buying did worse than the market or similar shares in the one study we found:* companies that announce a "strategic review".
- **Brief trades in very liquid funds** (30 minutes to five sessions; searched 2026-12-25 by reading and arithmetic, not backtested): nine ideas, **none worth a test** ([figures and reasons](docs/ideas_backlog.md#brief-trades-in-very-liquid-funds-2026-12-25)). Judged against Treasury bills they need less than thought, but the gains we found are smaller still, old, or already tested here. The nearest were European funds after their home exchanges close, and Treasuries at month end. Cutting their noise, for example by selling SPY short against them, earns none a test; European funds (with a gain measured up to 2004) and QQQ after a weak close get there only on the kindest assumptions, and both kinds of trade failed in our own tests ([figures](docs/ideas_backlog.md#less-noise-instead-of-more-gain-2026-12-26)).
- **Our own ideas, every horizon** (searched on the evening of 2026-12-25 by reading, counting and arithmetic): **184 entries, none passes:** no published gain, halved, reaches what a proof needs. That doesn't mean that none works, only that no idea came with strong evidence of a large gain. Ten years of prices are too short to tell a gain of 2 to 5% a year beyond SPY from luck, unless it is unusually steady. Even two famous effects, buying cheap stocks (value) and buying recent winners (momentum), would have failed this check ([how strict it is](docs/ideas_backlog.md#how-strict-is-this-check-2026-12-25)). No study was run, and the trial count is unchanged. *Share* = expected gain divided by the gain a test could show; 1.0 would pass. Every idea with its reason is in the [backlog](docs/ideas_backlog.md#our-own-ideas-from-days-to-years-2026-12-25). Of 38 ideas without a published figure none is worth even a first look at our data now ([why](docs/ideas_backlog.md#which-idea-without-a-figure-deserves-a-first-look-2026-12-26)).

  | Type | Ideas | Nearest | Share |
  |---|---|---|---|
  | 2 to 10 sessions (our 5 to 7 days) | 25 | Banks that must buy a stock for notes tied to it | 0.25 to 0.6, a guess |
  | Weeks to months | 25 | Stocks that large funds must trim at a legal limit | 0.36 to 0.41 |
  | Limits on large investors, days to months | 36 | Funds that sit on large gains or losses | 0.1 to 0.2; up to 0.45 in large companies, where the effect isn't reliable |
  | 3 to 12 months | 18 | The S&P 500 with a little more of the good companies | 0.55, on a back-test by the seller of the index |
  | Core, for years | 18 | Storm insurance bonds instead of bills beside SPY | 0.39 against bills; earns less than SPY |
  | Within the day | 18 | The fall after index options settle | 0.5 |
  | Very aggressive, within the day | 18 | Volatility funds that must buy near the close | 0.6 to 0.7 on figures up to 2017, about 0.3 today (estimate) |
  | Five cheap funds, hours to three sessions | 26 | A corporate bond fund that lags Treasuries | 0.2 to 0.3, a guess |

  They are entries, not separate ideas: many are relatives of each other or of ideas closed earlier, and the legal limit on large funds alone appears four times.
- **New kinds of data** (searched in the night of 2026-12-25 by reading and arithmetic, not backtested): a search for data that few small traders use. 56 sources, from visa applications to power prices, **none good enough for a test** ([each with its reason](docs/ideas_backlog.md#new-kinds-of-data-that-few-small-traders-use-2026-12-25)). The best measured one: in a published study, large users of skilled-worker visas gained about 2.3% a year more than their industry (2008 to 2020, before costs). We count on half of a published gain, so 1.1%, and with ten years of data we could only prove about 2.5%. For one idea of our own, quiet changes in the public records of drug trials, a count without returns is still allowed.
- **Several small gains in one book** (searched in the night of 2026-12-25 with made-up returns, not backtested): could ideas that are too weak alone pass together? **Not with those we have** ([figures](docs/ideas_backlog.md#one-book-of-several-small-gains-2026-12-25)). It takes at least nine unrelated ones. Three at most fit our rules, and together they would pass our test in about 8 to 10% of cases, even if each really earned half of its published gain.
- **Known rules looked up again** (night of 2026-12-25, by reading, not backtested): over 90 published rules. 17 were measured again only after their publication by somebody who doesn't sell them, 7 more by sellers of such strategies. **None is good enough for a test:** for somebody who only buys, hardly anything is left. *Thin evidence:* 13 of the 17 come from one website that nobody has reviewed, and 15 give no measure of luck ([every rule with its figures](docs/known_rules_again.md)).
- **Strategies with a loss capped from the start** (night of 2026-12-26, by reading and arithmetic, not tested): could options, or a small stake beside bills, beat SPY clearly for the same deepest fall? **None of 19 ideas passes** ([each with its reason](docs/ideas_backlog.md#strategies-with-a-capped-loss-could-one-beat-spy-clearly-2026-12-26)). A capped loss changes the shape of the result, not the average: a clear lead takes about 10% of the stake after costs, on 50 trades a year. Single ideas are closed, options as a whole are not.
  - *One-year calls on SPY, the rest in bills:* the nearest. In made-up markets with fairly priced calls between about 1 point a year less than SPY and 1.3 more (10.7% against 9.4%), depending on how strongly falls make the market swing more; too little to show, and one contract needs an account of about $37,000 to $40,000 at the price of June 2026 (estimate).
  - *Options bought for one night (a bet on a large move in QQQ, or on a rise in SPY before economic data):* the sources contradict each other.
  - *Bets on large moves in single stocks:* buyers lost even before costs, or earned far less than a trade costs.
  - *Our own 14, from staking only the interest to early closes and oil stocks:* no better than SPY, too few cases, or no measured gain.
- **Where have we looked, and when do we look again?** [The search map](docs/search_map.md) shows it by payer, market and holding time, why ideas failed, and a monthly list of what would bring one back. Nearly every kind of idea has been touched at least once, often only by reading, and no strong evidence of a large gain is lying around. The last large blank found, yes/no contracts on events at Alpaca, falls by its costs (by reading, not tested).
- **More ideas,** open, tested and dropped, are in the [backlog](docs/ideas_backlog.md).

### Where to look for more

| Question | Document |
|---|---|
| Has this been tested, and how did it end? | The tables above, then the entry linked in the row |
| What exactly were the rules, numbers and doubts of a study? | Its entry in [`docs/research_journal/`](docs/research_journal/) |
| All studies with a summary each, newest first | [`docs/journal.md`](docs/journal.md) |
| The results told in more detail, as this page had them until 2026-12-24 | [`docs/results.md`](docs/results.md) |
| What works, waits, runs and comes next? | [`docs/roadmap.md`](docs/roadmap.md) |
| Has somebody already thought of this idea? | [`docs/own_ideas.md`](docs/own_ideas.md), [`docs/known_approaches.md`](docs/known_approaches.md), [`docs/ideas_backlog.md`](docs/ideas_backlog.md); published rules: [`docs/known_rules_again.md`](docs/known_rules_again.md) |
| Which corners have been searched, and what would make us look again? | [`docs/search_map.md`](docs/search_map.md) |
| What was built, decided and deployed, and when? | [`docs/progress.md`](docs/progress.md) |
| What are the rules of the project? | [`docs/SPEC.md`](docs/SPEC.md) |

**For AI agents**
- *Before proposing anything,* search this page and the four idea pages (`own_ideas.md`, `known_approaches.md`, `ideas_backlog.md`, `known_rules_again.md`). Then do the [entry check](docs/ideas_backlog.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24): if half of the gain a source supports (three quarters if it repeats a rule published before; conditions there) is below "needed" (measured against what the account would hold instead, usually SPY, not against similar securities), run no main test and no backtest of a known effect or of another variant of a tested idea. An idea of our own without a source may be explored once, under the conditions written there.
- *Which document counts:* for the rules [`docs/SPEC.md`](docs/SPEC.md); for a study its entry, which outranks every summary; for what is deployed [`docs/progress.md`](docs/progress.md), "Deployments since the night of 2026-12-23".
- *After a study:* its entry, its line and its place in the index of `docs/journal.md`, its row and the counts on this page, the idea struck through in `docs/ideas_backlog.md`, its place in `docs/roadmap.md`, and the trial count here and in `docs/progress.md`.
- *After an idea dropped without a test:* one line with the reason in `docs/own_ideas.md` or `docs/ideas_backlog.md`.
- *`python -m walkforward.docs_check` finds* studies missing in the journal or here, verdicts and counts that differ from the journal's index, broken links and an old trial count. *It doesn't check* the numbers inside the rows, the backlog or the roadmap.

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
make retrain-up     # nightly data refresh, the agent's data snapshot, backup; monthly retraining, if a model is listed
make agent-up       # the research agent's scheduled service and its egress proxy (optional, see below)
make dashboard      # the read-only dashboard at http://127.0.0.1:8501
```

They start again after a crash and report health to Docker (`docker ps` shows `healthy`). A hung service is shown as
`unhealthy` but not restarted: do that by hand (`docker compose restart runner`). After a code
change, run the same command again: it rebuilds the image and recreates the container. Not while a merged version waits for its deployment: then follow its section in the [runbook](docs/runbook.md) instead.

---

## Running it every day

Once the services are up there's nothing to do by hand. Times are US Eastern:

| Time | What happens |
|---|---|
| 02:00 | The agent's research data is refreshed, dated rows cut at the research cutoff (`data/research/`) |
| 07:30 and 19:00, every day | The computer's clock is compared with Alpaca's: a warning beyond 3 seconds ([what to do](docs/runbook.md#the-computers-clock-is-off)) |
| 09:00 | Intraday sleeves load their warm-up history, so their first poll is fast |
| 09:20 | The champion sends its orders for the open: day limits 3% through the last close (decided the evening before; if Alpaca can't be reached, again every minute until 09:26) |
| 09:30–16:00 | Intraday sleeves trade every minute (the model sleeve every 15); positions are reconciled with the broker every 15 minutes |
| 09:45 | Opening fills are checked; what did not fill at the open is cancelled (not the orders of `paper flatten`) |
| 15:50 | Intraday positions are closed (a forced close follows at 15:55 if needed) |
| 16:20 | The champion decides tomorrow's orders on the final daily bars (no downloads into `data/` 16:15–16:45 and 09:00–09:50) |
| 16:30 | End of day: reconciliation, challengers scored, paper vs simulation compared, costs compared, promotion gates checked, **daily summary sent** |
| 17:30 | Daily review: fixed rules over the day's alerts, fills, equity, tracking and model drift; `reports/review/<date>.md`, one alert at the worst level found |
| Mon–Fri and Sun 18:15 | The encrypted backup; its age is checked every day at 20:30. **Off until it is [set up](docs/runbook.md)** |
| Mon–Fri 21:30 | Data refresh: news, earnings filings, Alpaca's asset flags, Treasury bill rates, then the day's real spreads |
| Saturday 06:00 | Weekly digest for the research agent (`data/research/context/weekly_digest.md`) |
| Sun, Mon, Wed and Thu 20:00 | The research agent's sessions (if `make agent-up`), Opus, budget-gated |
| Monthly | Stock universe refreshed, paper fills compared with the cost model (at the month's last session), models in `retrain.configs` retrained (first Saturday; none since the model shadows were stopped). A new version is used only once it is named in `configs/` |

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
| Leaderboard | The latest research run per config with its study's outcome (blank for runs not linked to a study), failures included, with deflated Sharpe, when it ran and the global trial count; a run's commit, hashes and report. Also a column for costs below the rules; a run below them without an approval ranks last |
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
| `data/live/champion_seen.json` | The champion at the runner's last start or last promotion or demotion, to warn at the next start if it changed unnoticed (merged, not deployed) |

### When something's wrong

Step by step for every critical alert: [`docs/runbook.md`](docs/runbook.md).

```bash
wf paper halt                    # KILL SWITCH: no new orders, entries are cancelled while the runner runs; positions stay (stops and exits: see below)
wf paper halt --sleeve orb_probe # the same for one sleeve
docker compose run --rm cli paper flatten <sleeve>   # close all of a sleeve's positions now
docker compose run --rm cli paper resume <sleeve>    # clear one sleeve's halt and STOP after you've looked at why
docker compose run --rm cli paper correct --help      # enter a split or a trade made by hand (see the runbook)
docker compose run --rm cli paper resume --all       # kill switch off for all sleeves; a sleeve's own halt stays
```

`halt` only writes a file, so it works from Windows (`uv run wf paper halt`) and in Docker alike.
After a `halt` for all, `resume <sleeve>` alone starts nothing: only `resume --all` removes that file. Then resume the halted sleeves, in this order.
An order that got no answer and that Alpaca doesn't know is sent again only on the day it was first sent, before the close, and not while its sleeve is stopped or halted (`held_order`). A daily sleeve's order for the day is sent again only until 09:45 and through every check; after that it is given up with an alert, without a halt. Exits made by `flatten` or the daily loss limit are the exception: a halt doesn't hold them back, and a repeated `paper flatten` sends them again even under a `STOP` file, but only while they do no more than close the position. A day order from an earlier day is closed in our book with an alert. Any other symbol with such an order `flatten` leaves alone. A daily sleeve's lost sale it sends again and then replaces at today's price, if that only closes the position.
`flatten` names every position that has no working exit for its full size in the end, and ends with exit code 1: an unclear order, a refused one, an old one whose cancel isn't confirmed, or an order placed on Alpaca's website. A `halt` cancels entries and keeps every working order that only closes a position (stops, exits), up to the shares Alpaca shows; to cancel those, use Alpaca's website.

A sleeve halts itself in three cases, and stays halted until a human resumes it:
- its positions don't match the broker's;
- it hits its daily loss limit (daily sleeves check it every 15 minutes of the session, intraday ones every minute. A `STOP` file keeps positions: nothing is sold, and an alert says so);
- the clock is more than 5 seconds off Alpaca's when the sleeve starts or is resumed. A running sleeve isn't stopped by it.

**Alerts about missing bars** (since 2026-12-23):
- *"no bars for <date>", critical:* after four tries a daily sleeve still had no daily bars and decided nothing. Wait until Alpaca has them, then run `docker compose run --rm cli paper decide` between 16:30 and 20:00 ET. It asks for the bars again.
  If they are still missing you get the same alert; try again later. After 20:00 it can't be made up by hand, and no new orders go out the next morning. The next evening's job decides the missed session first. Its orders can then go out one session late, except for stocks that evening's decision orders again: there only the newer order is sent. A late order gets its limit from the newest close. A purchase more than one session late is dropped, and so is a late one if the last evening's decision is missing; a warning ("late orders dropped") names them. Exits are never dropped for being late. If a stock has no price that evening or may have split, its late sale keeps the old limit and a critical alert ("late exit not repriced") asks you to look: see the runbook.
- *"order not sent: split or new symbol"* and *"split check failed", critical, at 09:20:* before sending, each daily sleeve asks Alpaca whether a stock has split. In the first case the orders named were cancelled; compare a stock you hold with Alpaca's website. In the second Alpaca didn't answer and all orders went out unchecked. Both are in the runbook.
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

**Holds of weeks to months** are for research only. In a config with daily bars:

```yaml
long_hold: {max_holding_days: 63}   # sessions, 126 at most
```

Then use `wf backtest`. The run must cover at least ten times that long (here 630 sessions). `wf run`, main
tests and the holdout refuse it, so the result is an exploration, never a pass. The existing stock strategies
sell after six sessions at most, so this needs a new strategy. Details: [SPEC](docs/SPEC.md) §4.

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

To run a model forward as a challenger, add it to `paper.model_shadows` in `configs/system.yaml`. Not the two versions that are read once in January 2028 ([entry](docs/research_journal/2026-12-25-model-shadows-second-reading.md)): any ranking figure of theirs before that day ends the reading.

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

**A run may not charge less than the cost rules** (*built 2026-12-24*). A run config may raise a cost, never lower it, and a table must fit its bars. Otherwise `wf backtest`, `wf run` and `wf study register` refuse it with `costs below the rules` and the reason, before any data is loaded.
Exceptions are a person's decision, one for each exact config, in `configs/costs/approved_lower.yaml` ([runbook](docs/runbook.md#a-run-is-refused-costs-below-the-rules)). What the check doesn't see is listed in [SPEC](docs/SPEC.md) §3.3.

`wf evaluate` is deliberately scarce: one look per idea and four a month, all logged. A changed cost or a slightly changed
parameter is no new idea: after one look the whole family of the strategy is refused, unless the owner signs a line in
`configs/holdout_second_looks.yaml` (*built 2026-12-26, not deployed*; what the code can't see: [SPEC](docs/SPEC.md) §9.4). It does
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

`data/reserve/added_actions.yaml` holds the added corporate actions of reserved companies, `dividend_corrections.yaml` beside it their corrected dividends (from the next deployment on; the same rules hold). Both are part of the daily backup, once it is on, and must never get into git: the repo is public, and the agent works in a clone of it. Where the reserve list exists, research (backtests, studies, features, training, building a universe) stops with an error if one of them is missing or broken. The paper runner, the collector and the nightly data refresh go on with the public rows and send the warning `added corporate actions incomplete` once, at their start; the dashboard shows it among the alerts of the last 24 hours. After repairing the file, restart the service; after a repair of the public table rebuild it (`make retrain-up`, `make runner-up`, `make collect-up`), as `configs/` is part of the image. **If a training stopped because of it, also run `docker compose run --rm cli retrain`:** the service doesn't try again before the first Saturday of the next month (after January's: February). `python -m walkforward.data.reserve check` fails if one of them is missing or broken, or if one of the public tables (`configs/added_actions.yaml`, `configs/dividend_corrections.yaml`) holds a reserved company; run it before each commit of either and after each `extend`. How to deploy the version that brings these files: [runbook](docs/runbook.md).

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
| `wf fetch` | Download bars and corporate actions into the cache (only what's missing; corporate actions of the last 30 days again) |
| `wf data status` / `wf data quality` | What's cached / a quality report over it |
| `wf data forget-lost [--write]` | After stored prices are gone for good (a restore): drop them from the cache's list, so that they are fetched again |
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
| `wf data recheck-actions --start DATE [--write]` | Ask again for corporate actions on days already fetched; counts only, `--write` adds the missing ones. While services run, only in Docker |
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
| `configs/costs/*.yaml` | Measured costs by dollar volume and price (`us_stocks.yaml`), and also by time of day (`us_stocks_intraday.yaml`); used only by run configs that name one. `approved_lower.yaml`: the run configs that may charge less than the rules, each with its reason |
| `configs/holdout_second_looks.yaml` | Which run may look at the holdout although its strategy's family had a look. Empty; only the owner signs a line |
| `configs/daily_close_fixes.csv` | Wrong vendor closes, corrected when daily bars are read |
| `configs/added_actions.yaml` | Splits, mergers, spin-offs and dividends that Alpaca doesn't list, with a source each. Rows of reserved companies: `data/reserve/added_actions.yaml` |
| `configs/dividend_corrections.yaml` | What was really paid on days for which Alpaca lists wrong dividends, with a source each. Reserved companies: `data/reserve/dividend_corrections.yaml` |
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
  docs_check.py     documents: every study in the README's tables and the journal, same verdict, links work, trial count current
configs/            all settings (see above)
tests/              mirrors walkforward/ one-to-one
docs/               SPEC, architecture, runbook, progress, roadmap, journal and research_journal/, results in detail,
                    own ideas, known approaches, ideas backlog, broad universe, earnings coverage, live readiness,
                    multiple testing proposal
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

uv run python -m walkforward.docs_check   # part of the tests: missing studies, differing verdicts, broken links, old trial count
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
  Once on, the retrainer writes one file at 18:15 ET on weekdays and Sundays and reads it back. It holds the registries, order databases, `data/live/`, `logs/`, `agent/`, news, earnings, reference data, universe and reserve; on Sundays also `experiments/runs/`, the broad earnings store, insider data, the models in use and the two models of the reading in January 2028.
  `CLAUDE.md` and the notes need two optional settings. Never in it: `.env`. Not in it either: `data/collected/`, `reports/`, market prices and other models.
  It needs the package `cryptography`: a checkout older than 2026-12-23 needs `uv sync` once, or `uv run wf` and the tests fail there.
  Don't copy a database file by hand while services write it: a plain copy can miss the newest entries. After a restore, follow the runbook's order: an old, never sent decision could otherwise go out, and prices, which are in no backup, must be there before the paper runner starts.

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
