# Ideas: what trading costs

Costs and execution: the cost map, funds, the champion, better trading of the same signals, [cheaper ways for the champion](#cheaper-ways-of-trading-the-champion-2027-01-01), [whether the measured costs change a verdict](#do-the-measured-costs-change-a-verdict-2027-01-01), trading near the close. All idea pages: [ideas backlog](ideas_backlog.md#contents).

## Costs and execution (the open question for short-term models)
- ~~Guard for main tests against `cash`~~: deployed 2026-12-23, 00:22 ET. Bill interest and exposure to long Treasury bonds no longer count as gain (SPEC §7.2). The premiums of short bonds, credit and any other fund that is just held: closed by a third test, beating always holding the same positions (built 2026-12-23). Left to the audit: rules whose look-back plus holding time is more than a year, or that wait for a price; trades within a day, and the positions that study scripts hand in. Timing a single fund that is held half the time or more can hardly pass now, so such ideas are at best leads.
- ~~Rescue a finished study by trading it more cheaply~~ (passive orders, auctions, fewer trades, longer holds): closed 2026-12-22 by a desk study (journal 2026-12-22-execution-rescue). Measured price improvement of the project's own small live orders, clearly
  better than 44% of the spread, could perhaps reopen the 15-minute model (insider purchases were closed at real quotes on 2026-12-23). The 30-minute model and the strong nights fail even with free trading, and the weakest funds have faded since 2022. For new ideas: ask for an edge before costs of at least three times the round trip before running.
- **Forward evidence** (2026-12-23; reading and arithmetic; [with figures since 2026-12-26](ideas_entry_check.md#why-near-misses-arent-followed-on-new-days-2026-12-26)): no extra paper sleeve and no nightly recorder. Filing times and SIP quotes of past days can be fetched later, so a rule committed today and run once later gives the same evidence. No present lead can be shown to earn money after costs within 24 months; the insider rise before costs could have been, but that look is closed unread, because the rise doesn't pay (journal 2026-12-23-insider-forward). The two model shadows were stopped on 2026-12-25: their one fixed reading (2026-12-23-model-shadows-reading) was broken by a repair of missing dividends, and [one calculation on 2028-01-10](research_journal/2026-12-25-model-shadows-second-reading.md) replaces it.
  - *Paper fills* teach operations (rejections, halts, late jobs), not prices: Alpaca simulates them from the quote.
- **Patient orders for closed leads, asked again** (2026-12-23; reading and arithmetic, no returns, no new quotes): still no. At the main test's bar (t 3.26) insider purchases from open to close could pay about 12 bps a round trip (about 10 by the "go" rule of `insider-real-costs`), against 15 to 25 expected; waiting at the bid kept only 13 to 40% of the entry's half-spread in the project's one measurement (+1.8 bps, SE 2.0).
  The 15-minute model could pay about 0.2 bps (1.0 at t 2.5; rough), at or below the one-cent fee on a $100 sale. The others need a cost near zero or fail even at zero. Never measured: orders at the midpoint or a step inside, and resting exits.
  A random sample of stocks would only show a best case, because the missed orders are the signal's winners.
  - *To reopen:* not insider purchases: `insider-real-costs` missed its limit by 16 bps, and less than about 5 was asked for here. Only a new idea with an edge before costs that is significant on its own and whose price doesn't run away at once. Then measure at that idea's own trades.
- **Orders for the opening or closing auction** may not be open to a commission-free live account, and never take fractional shares (roadmap, "Needs a human decision"). An idea that needs them must say so.
- ~~The lean intraday ranker on the cheap-to-trade core ETFs~~: falsified 2026-12-21 (journal
  2026-12-21-etf-intraday): IC +0.021 (t 9.9) but ETF 15-30 minute moves are too small (top decile < 1 bp
  gross), Sharpe -0.34 at 4 bps, positive only at <= 2 bps and then +0.2-0.5 bps a trade.
- ~~Passive or mid-price entries instead of marketable limits~~: falsified 2026-12-22 for the 30-minute model (journal
  2026-12-22-passive-orders): 85% of the orders that wait at the bid fill, but the missed ones are the winners; Sharpe 0.01
  at real quotes, 0.75 even with free fills at the midpoint, against SPY's 0.80.
- ~~Use the 15-minute ranking signal as an overlay on ORB's breakouts~~: tested 2026-12-17
  (journal 2026-12-17-cost-edge): no tercile of the model's prediction saves ORB (-5 to -7 bps a trade
  in each). On the reversal champion it can't apply as built: it fills at the 09:30 open, the model's
  first decision is 09:45. ~~Open variant: delay the reversal's entry to 09:45 and skip names the model
  ranks bottom~~: tested 2026-12-19 (journal 2026-12-19-delayed-reversal-entry): 09:45 entry Sharpe 0.99 vs
  0.54 but paired t 1.70, mostly an exposure effect (the open-entry rebalance is under-invested); the
  15/30-minute skips do worse than plain 09:45. Falsified. The 0.99 is outdated: 0.86 against SPY's 1.14 at measured costs (journal 2026-12-23-entry-0945-measured-costs).
- ~~Net a rebalance's sells before checking its buys against gross exposure~~: built opt-in
  (`portfolio.net_pending_sells`, `risk.net_pending_sells`, both off) and tested 2026-12-19 (journal
  2026-12-19-sells-first-rebalance): invested 0.75 -> 0.92 but Sharpe 0.67 -> 0.55 (1x). Falsified.
- ~~Exits when the signal flips, instead of a fixed 15-minute horizon.~~ (Needs labels over variable
  holds; the 30-minute label tested on 2026-12-17 is the fixed-hold version: it keeps more of the edge
  at 6-8 bps costs, less at 2-4.) Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).
- Ensemble the 15- and 30-minute predictions (agree-to-trade, or averaged): the 15-minute model is
  better calibrated up to ~12 bps predicted and breaks above it; the 30-minute one is monotone in the
  tail but realizes only ~30-45% of its prediction (journal 2026-12-17-cost-edge).
  ~~Averaged (one model on a half-15m / half-30m scaled-exit label)~~: falsified 2026-12-20 (journal
  2026-12-20-scaled-exit-label): Sharpe 0.08 / 0.02 at 1x / 2x vs the 30-minute model's 0.34 / 0.24, 18
  trades; averaging shrinks the tail. ~~Agree-to-trade~~: not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~Cap or drop the extreme tail of predictions (predicted gross > 12 bps, or < -8 bps)~~: those rows
  reverse (15-minute model: realized -8 / +12 bps). Must be chosen inside the training windows. Not run, [counted 2026-12-27](ideas_dropped.md#old-open-items-put-through-the-entry-check-2026-12-27).

<a id="cost-map-what-we-charge-against-real-quotes-2026-12-24"></a>

## Cost map: what the tests charge against real quotes (2026-12-24)
A measurement without returns, on the stored quote samples up to the research cutoff; rules written down before any spread was compared. An auditor recomputed the figures. The script's hash was taken after the run, not before. It is not a finished study and has no journal entry.

| Half-spread a side, average | Real | Charged by the daily table |
|---|---|---|
| Top 100 at 09:31 | 8.7 bps | 27 bps |
| Top 100 at 15:57 | 1.6 bps | 6 bps |

- **The daily table is a deliberate reserve,** not a mistake: it takes the 75th percentile and rounds up. Most of this was known from `2026-12-21-small-cap-costs` and `2026-12-22-opening-auction-cost`.
- **The flat 4 bps are too low for smaller stocks** (the real average at midday was 8.5 bps a side at $10M a day and more, on about 160 stock-days, and far more below that) and too high for core funds (about 0.6, but only six days; [measured again on 60 days](#what-funds-really-cost-2026-12-26): 0.65 from 10:00 on, 1.0 at 09:31, average of the 15). No config on mid or small stocks uses them. They are also too low for the top 100 at the open: 8.7 at 09:31, 8.9 at the champion's fill moments of an earlier backtest. The champion, its replay, its reference and most of its variants use them ([below](#what-the-champions-costs-really-are-2026-12-25)).
- **New:** in the top 100 volatility matters. Calm stocks cost about a third of what the intraday table charges, volatile ones all of it. In smaller stocks this failed its check.
- **Missing:** market impact. Quotes only show what a tiny order pays, and nothing about auction fills.
- **What the cost model covers:** traded volume and price (both tables), time of day (`us_stocks_intraday.yaml`, made for trades within the day and also used by some studies with longer holds; the daily table only has a surcharge at the open), order size (a square-root formula from the literature, not measured). Volatility is in no table: a column for the daily table is proposed ([below](#what-the-champions-costs-really-are-2026-12-25)), one for the intraday models was [dropped on 2026-12-23](research_journal/2026-12-23-dropped-ideas.md). A run without a table pays a flat 4 bps a side, unless its config names another figure, plus a surcharge for orders above 1% of the bar's volume.
- **No verdict changes.** Ten finished studies charged clearly too much at their main fills. The closest, the overlay before Fed statements (`2026-12-21-calendar-effects`), would nominally reach t 2.04 against 2. That is the best of three, and 1.88 at 1 bp a side, so it stays closed.
- **Not a reason to rerun anything:** no finished study is run again at lower costs, and no config may charge less than the tables or defaults because of this map. New studies use the costs in force. For run configs the code now enforces this (built 2026-12-24, running from version c2de7bd on; SPEC §3.3, with the exceptions and with what it can't check, such as costs that a study script calculates itself).

### What funds really cost (2026-12-26)
**Nothing is decided. Today's 4 bps a side stay for every fund until a person has decided the [question](roadmap.md#needs-a-human-decision).** No idea is waiting for it.

**How it was measured:** 20 funds on 60 full days from May 2016 to May 2026, 25 of them nervous (VIX, the market's fear gauge, at 25 or more). Five times a day (09:31, 10:00, 12:30, 15:30, 15:55), three moments each: 900 requests for past full-market quotes, 98% of the quotes usable. Days, moments and the rule for the values were written down before the first request (by the file times on this computer, the last change 12 seconds before it), but with the earlier, smaller samples known. Nervous days are 42% of the sample and 14% of history, so averages over all 60 days are a little too high. Spreads only, no return. The crash mornings are 12 and 18 March 2020, from the older quote sample.

Half-spread **a side** in bps, average:

| Fund | Calm day, from 10:00 | Nervous day, from 10:00 | Nervous day, 09:31 | Crash mornings, 09:31: average / worse | Value by the rule | *The same, only from 10:00* |
|---|---|---|---|---|---|---|
| **SPY** | 0.2 | 0.3 | 0.2 | 0.8 / 1.1 | **1.0** | 1.0 |
| **QQQ** | 0.3 | 0.3 | 0.4 | 2.7 / 3.1 | **1.0** | 1.0 |
| **IWM** | 0.3 | 0.5 | 0.6 | 3.3 / 4.0 | **1.5** | 1.5 |
| DIA | 0.4 | 0.7 | 0.9 | 7.2 / 10 | 2.0 | 1.5 |
| TLT | 0.5 | 0.5 | 0.6 | 6.4 / 9.1 | 1.0 | 1.0 |
| GLD | 0.4 | 0.4 | 0.6 | 1.3 / 1.9 | 1.5 | 1.5 |
| IEF | 0.5 | 0.5 | 0.6 | not measured | 1.5 | 1.0 |
| LQD | 0.4 | 0.5 | 1.5 | not measured | 2.5 | 1.0 |
| EFA | 0.7 | 0.8 | 0.8 | not measured | 2.0 | 2.0 |
| VGK | 0.9 | 1.0 | 1.5 | not measured | 3.0 | 2.5 |
| EWJ | 1.3 | 0.9 | 1.6 | not measured | 4 | 4 |
| XLP | 0.8 | 0.8 | 1.2 | 18 / 18 | 2.5 | 2.0 |
| XLK | 0.7 | 0.6 | 1.5 | 8.3 / 11 | 3.0 | 2.5 |
| XLU | 0.9 | 0.8 | 1.6 | 14 / 15 | 3.0 | 2.0 |
| XLI | 0.6 | 0.7 | 1.4 | 16 / 17 | 3.5 | 2.0 |
| XLE | 0.8 | 1.0 | 1.4 | 10 / 11 | 3.5 | 3.5 |
| XLB | 0.8 | 0.8 | 2.5 | 30 / 37 | 4 | 2.0 |
| XLF | 1.6 | 1.7 | 1.7 | 9.8 / 16 | 4 | 4 |
| XLV | 0.5 | 0.5 | 1.5 | 11 / 15 | 4 | 1.5 |
| XLY | 0.5 | 0.8 | 3.0 | 13 / 16 | 4 | 2.5 |

- **The rule for the value is careful on purpose:** the dearest of the five times of day, there the dearest tenth of days; or half a cent at the fund's lowest price, if that is more. Times 1.5, rounded up to the next half, at least 1.0, at most 4. The last column isn't part of the rule: information, not a proposal of its own.
- **10:00 itself is a dear moment** (SPY 0.26 against 0.19 at 12:30, all days). The values contain it.
- **On the crash mornings the 15 core funds cost 9 to 11 bps a side at 09:31,** more than twice the 4 charged in the tests. Quotes show what a tiny order pays, not delay.
- **The limit of 10:00 doesn't cover every bad hour.** On 18 March 2020 IWM still cost 2.1 at 12:30 and 1.5 at 15:30, QQQ 1.1 at 15:30. In the 60 days each of the three was dearer than its value once from 10:00 on, always at 10:00: SPY 1.2 and QQQ 2.2 on 2025-04-11, IWM 2.3 on 2020-03-23.
- Six industry funds (such as KRE or XBI) weren't in this sample. They stay at 4, and an older sample shows most of them dearer than that at the open.

**What a lower cost would open in the three funds of the question:** only brief trades in SPY and QQQ, and somewhat less in IWM. (TLT comes out at 1.0 by the rule too, but isn't in the question.) Needed gain a trade in bps, before costs and **before halving**, so a source must show about twice as much:

| Held | Today, 4 a side: 150 / 50 trades a year | At 1.0 a side: 150 / 50 trades a year | A source must show, at 1.0: 150 / 50 |
|---|---|---|---|
| 30 minutes from 10:00 | 16 / 16 | **4.5** / 6.3 | 9 / 13 |
| 30 minutes from 12:30 | 16 / 16 | **4.0** / 4.7 | 8 / 9 |
| 30 minutes from 15:25 | 16 / 16 | **4.0** / 5.6 | 8 / 11 |
| 2 hours from 10:00 | 16 / 16 | **6.1** / 9.3 | 12 / 19 |
| Night, sold at 10:00 or later *(too low)* | 16 / 18 | **7.2** / 12 | 14 / 24 |
| Night, sold at the open, where that side pays 4 | 16 / 18 | **10** / 15 | 20 / 30 |
| 1 session, close to close | 16 / 23 | **8.7** / 17 | 17 / 34 |

*Too low* = it uses the swing of a night up to the open only. For IWM at 1.5 add about 1 bp, up to 2 where the need is 4.0 to 4.5.

**What it wouldn't open:**
- Holds of several days and ideas with a dozen cases a year: there noise decides, not cost.
- The ranking of funds every 15 minutes: it gains 0.9 and would still pay 2.0.
- Any finished study. **The overlay before Fed statements stays closed,** also at SPY's real cost: it would only just reach its old line of 2, as the best of three tries.

**Rules that would hold with a yes**
1. New ideas only, each approved by the owner by name, in `configs/costs/approved_lower.yaml`. Not through `data/costs/calibrated.yaml`: that would change every run at once.
2. Never for a trade before 10:00; there the 4 stay. **The code can't enforce that yet,** because a cost by symbol holds for the whole day. Until it can, only an idea that never trades before 10:00 may be approved.
3. An idea that trades in falls or on nervous days first needs its own measurement of exactly those moments.
4. One look at the holdout for each idea, whatever its cost. Doubled costs stay part of every test.

**Fault with a repair merged on 2026-12-26 (PR #130), running since 2026-12-29 (b142bb8): the holdout key contains the costs.** The key that gives each candidate one look (`candidate_key` in `walkforward/research/evaluator.py`) also covers its own and the system's costs, so the same idea with another cost would have got a second look. It was never used: on 2026-12-26 the registry held no look at all, and none of its 382 runs reached into the holdout. The key stays; a second check by family of strategies now stands behind it ([SPEC](SPEC.md) §9.4). So an approved lower cost buys no second look.

### What the champion's costs really are (2026-12-25)
The other documents point here. Checked in the code; no new backtest.

- **Charged: a flat 4 bps a side** (`half_spread_bps` in `configs/system.yaml`), 8 at "2x costs". It applies to the champion's backtest and most of its variants, its replay every evening, and its demotion reference, and the run made for the switch that was [decided against on 2026-12-28](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments). Exceptions name a cost table, such as `champion_close` and the clean 09:45 study.
- **Measured just after the open: about 9 to 11 bps a side.**

| Cost of the spread a side, top 100 | Mean |
|---|---|
| 09:31, sample of the cost map | 8.7 bps |
| 09:31, 1,135 fill moments of an earlier backtest of the champion's signal | 8.9 bps (median 6.0) |
| One second after the auction, against its price: the 1,200 orders that the row above comes from ([entry](research_journal/2026-12-22-opening-auction-cost.md)) | 10.6 bps (9.3 to 12.0) |

- **Up to about 15 with the order's own price effect,** 4.2 bps for a $10,000 order. That part is a formula, never measured; for $100 it is 0.4. An order that really fills in the opening auction would cost about 5.5, of which 4.2 is again the formula. The paper champion sends day orders, and whether a real broker gets them into the auction isn't known.
- **So "2x costs" (8 bps) is about the real spread for the champion, not a stress.** The reference run made for the switch has a Sharpe of 0.69 at 4 bps and 0.52 at 8, against SPY's 0.89. The published 0.59 would be about 0.4 at 9 bps: an estimate by arithmetic, not a run. At the 9.7 bps of [three mornings on paper](#paper-fills-against-the-quote-of-their-moment-2026-12-28-and-29) it would be about 0.39, and 0.34 to 0.47 for 11 to 7.4 bps; for a single account about 0.34 instead of 0.51 (range 0.30 to 0.41). Arithmetic on the stored trades, not a run; which costs bound the range is a judgement (added 2027-01-01). Traded at other times: [ways compared](#cheaper-ways-of-trading-the-champion-2027-01-01). The measured reference stays 0.59 at 4 bps.
- **What isn't known** (2027-01-01):
  - *Three mornings are few.* Alone they don't prove a cost above 4 bps; the larger sample in the table does, for the quoted spread.
  - *What a real account would pay was never measured.* Paper fills at the quote, so the 9.7 is the cost of crossing the spread at that moment. A real order may pay less (price improvement, opening auction) or more (its own effect on the price).
  - *The Sharpe itself* has an error of about 0.35 from some eight years of returns, more than the cost question moves it.
- **No verdict changes.** The champion is already below SPY, and a higher cost only makes it worse.
- **Demotion is a little too strict, not too kind.** The champion is judged by its paper account, which pays about the full spread, against a reference that paid 4.
- **No alert will show this.** The monthly comparison of paper fills with the cost model leaves out orders decided on one day and filled on the next, so all of the champion's.

**Known limit, to be decided after 2027-01-28** and before the first challenger with a research pass starts its clock: the promotion gate would compare a challenger charged 4 bps with an account that pays the full spread. For a challenger that trades large stocks at the open as often as the champion, that is roughly 5 to 8% a year in its favour (5 bps on 100 to 155 times the account a year, arithmetic; *corrected 2027-01-01:* the 15 reference runs trade about 96 times the account a year, just below that range). For one that trades core funds it is the reverse: 4 charged, about 0.6 real at midday. No challenger is affected today: none has a research pass, so none is judged. The table by time of day is no way out: it isn't allowed for daily bars, which the champion trades on.

**Nobody may raise `half_spread_bps` in `configs/system.yaml` to repair this.** Stored runs are measured by today's system costs, so every run made at 4 would become `NOT ALLOWED`, both demotion references included, and the champion would lose its floor (the 15% drawdown limit stays). Checked on 2026-12-25 with 9 bps: all 275 stored runs with a run config are allowed now, none would be.
- **Proposed, not built** (protected code, needs its own review): a multiplier for the open per dollar-volume tier ([parked](roadmap.md#next), delegated decision, 2027-01-01) and a column for the close in the daily table, a volatility column for the top 100 that at first may only raise costs, a row of their own for core funds after a larger sample ([measured since](#what-funds-really-cost-2026-12-26), a human decision), and no flat 4 bps for single stocks outside the top 100 or near the open.

### Paper fills against the quote of their moment (2026-12-28 and 29)
**Measured on three mornings for the champion (the last two added 2027-01-01) and two for the municipal funds: a diagnostic, it decides nothing.** The table has the first two days: each paper fill of Mon 2026-12-28, and the municipal funds' three of Tue 2026-12-29, was compared with the best bid and offer of all US exchanges (SIP) at the broker's fill time. In bps, plus = worse for the account; averages over orders, parts of an order weighted by shares; the error takes the orders as independent.

| | Fills / orders | Against the side to be paid (ask for purchases, bid for sales) | Against the middle | Quoted half-spread |
|---|---|---|---|---|
| Champion, 09:30 to 09:38, 7 sales and 2 purchases | 14 / 9 | **0.01** (error 0.81) | 7.99 (error 2.04) | 7.97 |
| Municipal funds, 09:30 to 09:39, purchases | 34 / 25 | **-2.59** (error 1.37) | 21.63 (error 3.70) | 24.22 |
| Municipal funds, 2026-12-29, 09:32, purchases | 3 / 3 | **32.82** (error 22.50) | 66.16 (error 23.90) | 33.34 |

- **Three mornings of the champion (2026-12-28, 30 and 31), 20 orders:** quoted half-spread 9.7 bps (error 2.7 with orders taken as independent), 9.3 weighted by dollars. One purchase on 2026-12-31 with a half-spread of 54.6 carries 28% of the average; without it 7.4. Against the side to be paid: 1.7 (error 4.4 by morning), no sign of a fault. Three mornings don't prove a cost above 4 bps by themselves; they agree with the 8.9 to 10.6 of the larger sample. [What this means for the champion's Sharpe](#what-the-champions-costs-really-are-2026-12-25).
- **What it tests:** the project's orders and the paper simulator. About 0 against the side is what a simulator that fills at the quote gives. It doesn't show what a real broker charges, nor the cost of waiting between the open and the fill.
- **Old quotes** (first morning): 24 of the 34 municipal fills met a quote older than 5 seconds, 1 of the champion's 14. In the municipal funds 29 fills were exactly at the ask and 5 better.
- **Average prices:** some fills consist of several executions, and only the last one's time is known, so earlier parts are compared with a slightly wrong quote. That probably explains all 5 better municipal fills, checked by hand against the quotes since 09:30. Three of them (NAD, IQI, NMZ; 11.7 to 31.0 bps better) looked like single prices, because the average fell on a full cent. No SIP trade or quote near the time of the fill explains NAD's $9.64, for example, but three shares at $9.63, the ask from 09:30:17 to 09:31:51, and one at $9.67, the ask at the fill, average exactly that. The single executions weren't looked up. So the -2.59 is no sign of purchases below the ask.
- **The municipal funds' 24.2 bps beside the 7.7 and 26.6 published for that trade:** all three are half-spreads a side. The 7.7 was measured one to three minutes before the close, over ten New Years, purchase and sale sessions; 26.6 is the average of purchase and sale at which the study's t falls to 2.0 ([audit](research_journal/2026-12-28-audit-month-end-and-municipal.md#results-municipal-funds)). Bought at the next open, as on paper, that limit is about 29.0 ([recomputed 2026-12-30](research_journal/checks/2026-12-30-recomputation-main-results.md#municipal-funds-at-new-year); this page said 22.6 before).
  - The purchases of 2026-12-28 cost about three times the figure near the close. Their 24.2 is below 29.0.
  - That is one side of one year. The cost of the sale on 2027-01-11 isn't known yet, and Yahoo's opens, on which the 29.0 rests, weren't checked against quotes. So whether the study would pass at the open's real costs isn't shown.
- **The municipal funds' second morning (2026-12-29), three orders for 10 shares, $65.82:** all filled in full. Three orders are too few for a conclusion.

  | Fund | Shares | Price paid | Bid / ask at the fill | Against the ask | Against the middle | Dollars against the middle |
  |---|---|---|---|---|---|---|
  | MHF | 3 | $5.9333 | $5.90 / $5.92 | 22.6 bps | 39.5 bps | $0.07 |
  | EVN | 3 | $8.90 | $8.82 / $8.90 | 0.0 bps | 45.2 bps | $0.12 |
  | DSM | 4 | $5.33 | $5.25 / $5.29 | 75.9 bps | 113.9 bps | $0.24 |

  All three quotes were older than 5 seconds. The two prices above the ask are probably averages of several executions again, but that is an inference: MHF's price isn't a full cent, and two shares of DSM at $5.37 and two at $5.29, noted as asks of that morning, would average exactly $5.33. Other combinations would too. The single executions weren't looked up, and the earlier asks aren't stored with the results.
- **The municipal funds' whole purchase:** 28 orders, 37 fills, 117 shares, $947.68. It cost $2.26 against the middle, 23.9 bps of the value at the middle, beside the 20 bps a side assumed in the study and the sleeve's settings ($1.89). Against the ask it was $0.05 better. Averaged over orders instead of dollars: 26.4 bps against the middle, 1.2 against the ask, half-spread 25.2. 11 of the 118 shares ordered first stayed unfilled on 2026-12-28; 10 were ordered again and bought. Recomputed by a second agent from the stored fills and quotes, with the same result; the quotes weren't fetched again for that.
- **Not counted:** the champion's 13 fills up to 2026-12-22. For them the order book holds the time of the project's own check, not that of the fill.
- **How many are needed:** a fault of 2 bps would show within about 480 orders of the champion at the scatter of three mornings (10 at that of the first; corrected 2027-01-01) and 73 of the municipal funds at their first morning's (80% chance; with the second morning's three orders 431), if orders are independent. Prices that are averages of several executions cause most of the champion's scatter. Orders of one morning may move together, so at least three mornings are needed before a deviation is looked into.

### Would the same signals earn more if they were traded better? (2026-12-26)
**No new study.** Reading, arithmetic and stored quotes only: no backtest, no new return, nothing registered. *(e)* = estimate.

- **Even with free trading the champion would only about equal SPY for its risk.** With all charges taken off a stored run its Sharpe is 0.89 against SPY's 0.85, a difference that means nothing (t 0.14). It falls by 53% where SPY falls by 34%, but it also swings almost twice as much; at SPY's swing the falls are about equal ([entry](research_journal/2026-12-22-opening-auction-cost.md)). For the reference run of 2026-12-24 the estimate is 0.86 against 0.89.
- **The one change worth money is known:** trade near the close instead of just after the open. The price is the same there, only the spread is smaller. That makes the champion less bad, not a winner.
- **The champion stays as it is.** Moving it would break the comparison with its reference run, for a strategy that isn't better than SPY either way.

**What each charge would mean for the champion, beside SPY** (May 2018 to June 2026)

| Trading | Charge a side | Sharpe | Gain a year | Deepest fall | **At SPY's swing:** gain a year | deepest fall |
|---|---|---|---|---|---|---|
| As today, day orders after the open, small orders | 11 bps | 0.41 | 9% | 61% | 8% | 38% |
| The same, orders of $10,000 | 14.8 bps | 0.25 | 3% | 64% | 4% | 40% |
| Near the close, small orders to $10,000 | 2 to 5 bps | 0.67 to 0.82 | 19 to 25% | 46 to 49% | 13 to 16% | 27 to 29% |
| Free, at the open / at the close | 0 | 0.89 / 0.91 | 29% | 53 / 44% | 18% | 32 / 25% |
| SPY | | 0.85 | 15% | 34% | 15% | 34% |

*Recalculated by the audit of 2026-12-26 from the stored fills and daily results of two runs of 2026-12-22 (`eebcf655` open, `3378f404` close), each with its own charge taken off and the one shown put on. No new run, picks and order sizes unchanged, falls at daily closes.* It gives back the known restated figures (0.89, 0.65, 0.63, 0.25), and doubling the charge gives the stored Sharpe at doubled costs.
- *At SPY's swing:* about 53% of the money in the champion and the rest in Treasury bills. This is the fair comparison; the champion borrows nothing, its stocks simply swing almost twice as much as SPY (36% a year against 19%).
- *Which champion:* the version bought in three daily parts. The champion's own rules, in the run of 2026-12-24, give 0.39 at 11 bps (8% a year, fall 55%) for 2016 to 2026 and 0.46 from May 2018 on. The older average over 15 start dates (0.59 at 4 bps) would be about 0.3 at 11 bps *(e)*; *recalculated 2027-01-01* from its stored trades: 0.34. So the 0.41 in the table isn't the reference's figure. The outdated 0.43 is another thing: 4 bps, before many closing prices were corrected; that it looks like 0.41 is chance.
- *Same basis on both sides:* same days, a list of stocks that includes those that later disappeared, dividends counted. But the two runs were made before closing prices and doubled dividends were corrected; correcting the closing prices moved the Sharpe by about 0.01.
- *If Alpaca improves the price:* at the published average (52% of the half-spread paid) today's trading would cost about 5.7 bps instead of 11: Sharpe about 0.65, 18% a year. Not measured at Alpaca.

The higher yearly gains come with almost twice SPY's swings. These years also flatter the champion: it was chosen on them, among many variants. The uncertainty of the price alone is worth 5.5 points a year either way.

**Which trading choices were already looked at?** Checked against the entries and the stored configs, not against the registry.

| Choice | State | What came out |
|---|---|---|
| Buy and sell at the next close | **Tested** ([entry](research_journal/2026-12-22-champion-at-the-close.md)) | Price the same: -0.2 bps a day (t -0.18) if both times are charged alike. Sharpe 0.48, SPY 0.85 |
| The same near 15:57, tested once more | **Dropped** ([why](ideas_by_topic.md#regime-gates-gated_strategy-journal-2026-12-18-regime-filters)) | The result was largely known before |
| Buy at 09:45 | **Tested** twice ([first](research_journal/2026-12-19-delayed-reversal-entry.md), [at measured costs](research_journal/2026-12-23-entry-0945-measured-costs.md)) | +1.4 bps a day (t 2.0), but +0.5 (t 0.8) if both times are charged alike |
| Buy in the opening auction | **Measured** ([entry](research_journal/2026-12-22-opening-auction-cost.md)) | About 5.5 bps a side for $10,000 orders, most of it from a formula; day orders up to about 15. Probably not open to a commission-free account |
| Patient limit orders | **Tested on the 30-minute model;** for the champion only [measured on stored orders](#cheaper-ways-of-trading-the-champion-2027-01-01) (2027-01-01: no saving shown) ([entry](research_journal/2026-12-22-passive-orders.md)) | Only 13 to 40% of the half-spread was kept; the missed orders ran away by 51 bps |
| Three overlapping books, one renewed each day | **Tested** ([entry](research_journal/2026-12-20-staggered-reversal.md)) | 0.45 against 0.67: it trades more, not less |
| Hold 1, 3 or 5 sessions | **Tested** in the champion's own search ([config](../configs/strategies/xs_reversal.yaml)) | In other strategies longer holds lost the gain as fast as they saved costs ([desk study](research_journal/2026-12-22-execution-rescue.md)) |
| Trade one session later | Only a check beside a run ([entry](research_journal/2026-12-24-demotion-reference.md)) | 0.74 against 0.69; no finding |
| Sell first, buy with the money | **Tested, failed** ([entry](research_journal/2026-12-19-sells-first-rebalance.md)) | For the paper account [decided against on 2026-12-28](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments); it would have been a repair, not a gain |
| Fewer, larger trades | **Dropped** by reasoning ([desk study](research_journal/2026-12-22-execution-rescue.md)) | No fixed fee to save |
| Weakest funds in the auction, or for the first half hour only | **Tested, failed** ([auction](research_journal/2026-12-22-losers-in-the-auction.md), [half hour](research_journal/2026-12-22-first-half-hour.md)) | The charge takes the gain; the half hour had too little |
| Buy at the *same* day's close, deciding at about 15:45 | **Never asked** for this signal | +0.4 to +1.5 bps a day after halving *(e)*, 3.1 needed: 37 years at the very best |
| Keep a loser until it has recovered | **Not tested.** Named as an open variant on 2026-12-20 and not run ([entry](research_journal/2026-12-20-staggered-reversal.md)); a rule like it was tried with [strong nights](research_journal/2026-12-21-overnight-persistence.md) | Saves 0.7 to 3.6 bps a day at today's charge, gives up 0.4 to 3.1 *(e)* ([how often a stock stays among the worst](#cheaper-ways-of-trading-the-champion-2027-01-01)); near the close it saves only 0.2 to 0.8. It would also break the limit of five sessions |
| Five stocks instead of ten | **Never asked;** more names were weighed ([30 instead of 10](ideas_entry_check.md#less-noise-instead-of-more-gain-2026-12-26)) | Saves nothing; 4 to 6 bps a day needed *(e)* |
| Trade at midday | **Never asked** for this signal; [09:45 to 10:30](#cheaper-ways-of-trading-the-champion-2027-01-01) compared on 2027-01-01 | Saves less than the close; no difference in price was found at 09:45 or at the close |
| Sell the strong nights at 10:31 instead of at the open | **Never asked** | The round trip falls from 10.3 to 5.3 bps, but the picks earn only 4.8 more than the average stock (6.7 more than SPY's night) |

**What moving to the close would save** *(e)*, for the version bought in three daily parts ([for the reference runs about 3.1](#cheaper-ways-of-trading-the-champion-2027-01-01)): 3.9 to 5.6 bps of the account a day if the whole quoted spread is paid (10 to 14 points a year, the most possible), 2.0 to 2.4 if Alpaca improves the price by as much as is published on average (5 to 6 points), 0.5 at the best published figure (about 1 point). Quoted half-spreads of large stocks, 2021 to 2026: 6.4 bps at 09:35, 2.8 at 13:01, 1.6 at 15:57. The champion's own picks just after the open: 8.9 to 10.6.

**Why comparing two versions day by day doesn't help:** the price part has been measured, and there was none. The cost part can't be settled that way, because a backtest only gives back the charge that was put in. It takes quotes and real fills; paper fills are made from quotes.

**Rule for planning, without a new test:** a strategy in large stocks that passes one day is planned near the close from the start, unless its gain lies in the morning. *Note, the rule is unchanged:* that the price there is as good as at the open is known for the champion only ([the volatility switch](#do-the-measured-costs-change-a-verdict-2027-01-01), added 2027-01-01).

**The other strategies have little to save.** The breakout probe loses before costs matter, the municipal funds would gain about $1 a year on $1,000, and the weakest funds earn their gain in the morning or over the session, not at the close.

- *To reopen the same day's close:* a source that measures, after 2010, the first night after a loss over *several days* in the largest stocks, at 19 bps or more beyond the night three sessions later. Half of that is 3.1 bps a day, just what could be shown.
- *Sources, read in part:* [Lou, Polk and Skouras](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf) (nights after a weak *month*, both sides, 1993 to 2013); [De Groot, Huij and Zhou](https://efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2011-Braga/papers/0259_update.pdf) (keeping losers longer, 100 largest US stocks, 1990 to 2009). Neither uses the project's three-day signal.

### Cheaper ways of trading the champion (2027-01-01)

**The cheapest way is to buy and sell near the next session's close. It doesn't reach SPY, so this champion isn't moved.** This is arithmetic on stored trades, quotes and bars up to 2026-06-18, **not a run**: no backtest, nothing registered, no trial added. A second reader recalculated the close with a program of its own; no person has reviewed it.

- **Sharpe about 0.67 instead of 0.39** *(d)*, SPY 0.85 on the same days. The range is 0.66 to 0.69; 0.67 counts only the smaller spread, 0.69 also the price difference. For orders of $10,000, the size of the paper account's, about 0.61 to 0.63, because a formula, not a measurement, puts the cost at about 3.5 bps a side; by the same formula today's trading would be at about 0.24.
- **No lookahead:** the signal comes from one session's close, today's fill is at the next open, the compared fill at the close of that *same next* session.
- **Nearly the whole gain is the smaller spread.** The price itself is the same at both times, as the [test of 2026-12-22](research_journal/2026-12-22-champion-at-the-close.md) had already found (-0.2 bps a day, t -0.18).
- **Decided on 2027-01-01 (a delegated decision; no person has reviewed it): no move and no study.** [Reasons](#what-was-decided-and-what-a-later-move-would-need).

*(m)* = measured, *(d)* = derived, *(j)* = judged. Costs in bps of the order's value a side. The rows are for the 15 start days held side by side; a single account has about 0.34 today and 0.58 to 0.60 near the close *(d)*. Each bp a side is worth 0.035 of Sharpe (96 times the account traded a year, yearly swing 27.6%). *Waiting* = how the price moved from the open to that moment in the stored trades, purchases and sales together, plus = gain; in brackets its error.

| Way | Cost a side | Waiting, in Sharpe | **Sharpe after costs** *(d)* | State |
|---|---|---|---|---|
| As today, from 09:31 on | 9.7 *(m)* | | **0.39** | [Three paper mornings](#paper-fills-against-the-quote-of-their-moment-2026-12-28-and-29); at the larger sample's 9.1 it would be 0.41 |
| Opening auction, $10,000 orders | 5.5, of which 4.2 by formula | 0 | **0.54** | A small part measured |
| Opening auction, $100 to $1,000 orders | about 1.7 to 2.6 *(d)* | 0 | **0.64 to 0.67** | Formula; only if the orders get into the auction |
| 09:45, both sides | 5.0 *(d)* | 0.00 (0.06) | **0.55** | Purchases alone [tested twice](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26); both sides new |
| 10:00, both sides | 5.2 *(d)* | -0.04 (0.07) | **0.51** | New |
| 10:30, both sides | 4.0 *(d)* | -0.09 (0.08) | **0.50** | New |
| **Close, both sides** | **1.6** *(m)* | +0.02 (0.09); in the tested pair -0.02 (0.10) | **0.66 to 0.69;** $10,000 orders 0.61 to 0.63 | Tested before, in a version bought in three daily parts |
| Limit at the middle of the quote for 10 minutes, then cross | no saving shown | | **not above 0.39** | New |
| Leave out stocks with a half-spread above 15 bps | about 7.1 | unknown | **at most 0.48** | New |
| Keep a stock while it is among the 30 worst | 9.7, 22% less trading | unknown | **at most 0.47** | New |
| Half the turnover | 9.7, half the trading | unknown | **at most 0.56** | New |

"At most" assumes that the picks earn as much as before. The Sharpe itself has an error of about 0.35 from some eight years of returns, more than most of these differences.

**The close, checked day by day** *(d)*
- **One day carries the whole price part.** Close against open gains +0.23 bps of the account a day (error 1.04). 2025-04-09 alone brings 531 bps, more than the sum of 465. Without it the price part is about zero, so it should be read as zero.
- **By halves,** today / close / SPY: 0.01 / 0.21 / 0.64 and 0.78 / 1.18 / 1.12.
- **The 1.6 was measured on the picks** *(m)*: quotes around 15:57 on 132 random full days since 2016, 2,638 purchases and sales (95% range 1.5 to 1.8). It is the quoted half-spread, not the closing auction. Calmest fifth 0.9, most volatile fifth 3.0; dearest day 6.7 (2020-03-18).
- **Still flattering:** the signal itself was chosen on these years, among 30 to 40 variants.
- **Other figures on this page** belong to other versions: the 0.67 to 0.82 [near the close](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26) and the saving of 3.9 to 5.6 bps a day are for the version in three daily parts, which trades about 160 times the account a year, not 96. For the reference runs the saving is about 3.1 bps a day, 8 points a year, if the full spread is paid. The 0.48 of the test is at the cost table's higher charge.

**Waiting in the morning** *(m)*: loss of the account in bps a day against the open, plus = loss, error in brackets. 15 stored reference runs, IEX minute prices since 2020-07-27, 1,482 sessions.

| 09:31 | 09:45 | 10:00 | 10:30 | Close |
|---|---|---|---|---|
| -0.62 (0.24) | +0.04 (0.64) | +0.46 (0.73) | +1.04 (0.89) | -0.51 (1.33) |

- From 09:45 on nothing differs from zero, so the losers' recovery isn't visible in the first hour, and 10:00 or 10:30 is no better than 09:45.
- The costs between 09:45 and 10:30 are those of the average large stock plus 4% *(d)*. They weren't measured on the picks.

**Limit at the middle** *(m, rough)*: 839 stored orders. 87% would fill, the missed 13% ran away by 105 bps. Together that is 5.0 bps dearer than crossing at once (95% range 1.8 to 8.4), but all 839 drifted against the orders in those minutes, probably by chance. So no saving is shown; that it is worse isn't proven.

**Leaving out wide spreads** *(m)*: a limit of 15 bps, read one second after the auction, leaves out 22% of the orders and lowers the half-spread of the rest to 6.5. It changes the picks, and it pays only if a stock left out earns less than about 24 bps more a trade than its replacement *(d)*. Nobody has measured that. It works for purchases only. Near the close there is nothing to filter: 0.2% of the quotes are above 15 bps.

**Trading less** *(m)*: at the next rebalance a held stock is again among the 10 worst in 14% of cases, the 20 worst in 25%, the 30 worst in 33%, the 60 worst in 56%. Halving the turnover would mean keeping stocks down to about rank 60 of about 97, which is no longer a reversal rule. A stock kept once is held six sessions; the account allows five. Skipping small adjustments saves almost nothing (3.5% of the turnover).

**No new study.** Leaving out wide spreads, keeping to rank 30 and trading at another time would each take about 30 trials, and none could show its own effect: a backtest only gives back the cost that was put in.

#### What was decided, and what a later move would need

- **Until 2027-02-10 the order settings stay as they are.** Another order type, price limit or sending time before then would make the [written condition for `buy_after_sells`](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments) count as missed.
- **Afterwards no move either, for this champion.** *For* a move: about 8 points a year that depend on no forecast. *Against* it, and decisive: it still doesn't reach SPY, and it needs new protected code, a new reference and a decision about a loss limit. *(j)*
- **What would reopen it:** a strategy in large stocks that passes. It is [planned near the close from the start](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26).

A later move would need:
1. **Orders near the close.** Today all go out at 09:20. The time must follow the calendar's close (13:00 on half days), and the STOP file and halts must be checked again just before sending.
2. **Another answer for the purchases.** `buy_after_sells` counts minutes after the open, so it doesn't work there; without it purchases are refused while the sales are open. Counting unsold sales as sold (`net_pending_sells`) loosens a limit and needs a human decision.
3. **A new demotion reference:** at least one trial. Today's comes from a run that buys at the open. At 4 bps charged against 1.6 paid, the new floor would be slightly too kind. The 15% limit stays.
4. **A check of the trading, not of the return,** with rules fixed here: at least 30 orders on at least five closes; passed if the mean quoted half-spread is at most 4 bps, at least 95% of the orders fill and at least 90% of the account is invested after the close.

**What stored data can't show**
- Whether a limit order fills (the queue, other exchanges), and whether orders reach an auction. On paper 8 of 10 opening orders expired on 2026-12-17, six of them inside their limits.
- What a real broker charges. If it improves prices, every saving shrinks: at 52% of the spread paid the close saves about 4.2 bps a side instead of 8.1.
- Whether $10,000 orders move the price.

### Do the measured costs change a verdict? (2027-01-01)

**No. No verdict changes, and no new study is worth it** *(j)*. Most tests in large stocks charged 4 bps a side. Measured are 9.7 just after the open ([three paper mornings](#paper-fills-against-the-quote-of-their-moment-2026-12-28-and-29)) and 1.6 near the next close ([the champion's picks](#cheaper-ways-of-trading-the-champion-2027-01-01)). This is arithmetic on stored runs up to 2026-06-22: **no new run, nothing registered, no trial added.** Checked and corrected by a second reader; no person has reviewed it. *(m)* = measured, *(d)* = derived, *(j)* = judged; *(p)* = published here before.

- **Cost didn't decide the refusals of stock runs against SPY** *(d)*. 153 stored runs at single costs were recalculated. At SPY's swing the best is ahead by t 0.65 with free trading and 0.32 at 1.6 bps. The 75 runs made at doubled costs chose other settings; their best has 0.85 and 0.71. At least 2 was asked, 2.83 in a main test.
- **Luck alone gives more** *(d)*. The best of 80 *independent* useless ideas has a t of 2.4 on average. These runs are variants of few ideas: simulated with their measured correlation, the best useless one has 1.7 on average, and above 3.0 in one case of 20.
- **In the other direction the error is real:** ideas that trade large stocks at the open were charged too little. All were already behind SPY or failed, except the half-size volatility switch, which was level with it.

**The ten nearest cases.** *A day* = bps of the account a day beyond SPY held at the same swing; *a trade* = bps a trade; errors in brackets. *Now* = 9.7 a side at the open, 1.6 near the close. All figures are *(d)*, from stored fills and daily results, unless marked; the gains a trade before costs behind them are *(p)*.

| Study | Round trip: charged / now | Net gain now | Sharpe: as charged / now / SPY | Needed against SPY | Verdict |
|---|---|---|---|---|---|
| 1. Champion's signal at the close | 8 / 3.2; 7 for $10,000 orders | 17.8 or 14 a trade beyond the average stock (7.9) | 0.59 / 0.67 or 0.61 / 0.85 | 26 a trade before costs *(p)* | Unchanged |
| 2. Champion in cash while SPY is volatile, 15 start days | 8 / 3.2 | -0.4 a day (3.0) | 0.69 / 0.80, **0.50 with real closing prices** / 0.85 | 8.4 a day | Unchanged |
| 3. The same at half size, old stock list, one start day | 8 / 19.4 at the open, 3.2 at the close | -2.0 or +0.9 a day (3.5) | 0.86 / **0.68** at the open, 0.94 at the close, **0.75 with real closing prices** / 0.86; a second stored run has 0.86, 1.08 and 0.93 | 10 a day | Lead, no support from costs |
| 4. Strong nights, bought at the close, sold at the open | 8 / 11.3 | -0.8 a trade (3.3) | 0.32 / -0.01 / 0.86 | 17 a trade *(p)* | Unchanged, failed more clearly |
| 5. Weak nights, bought at the open, sold at the close | 8 / 11.3 | -7.4 a trade (3.8) | -0.37 / -0.65 / 0.86 | Not reached at any cost: Sharpe 0.32 free | Unchanged |
| 6. After good results, large stocks, 3 sessions | 8 / 19.4 or 3.2 | -1.4 or -0.9 a day (0.95) | 0.44 / 0.29 or 0.50 / 0.85 | 2.7 a day | Unchanged |
| 7. Before an expected dividend, close to close | 12 / 3.2 | +3.6 a trade, t about 0.7 | Not stored | t 2 in its own rule | Unchanged |
| 8. The day's ten worst, last half hour | 5.8 / 3.2 to 6 | -1.6 a day or lower (0.95) | -1.5 / about -0.6 at best / 0.89 | 12 a trade *(p)* | Unchanged |
| 9. Opening gaps beyond the market's | 8 / about 7 | about 17.5 a trade (12), t 1.5 | 0.53 (published 0.56) / about 0.58 / 0.78 | t 2; 2.7 a day | Unchanged, a lead |
| 10. Other losers: beyond the market's fall; mixed with sector funds; without those after results | 8; 8; 18 / 3.2 | -1.2 (3.6); +0.5 (1.8); -1.2 (2.6) a day | 0.69; 0.82; 0.40 / 0.76; 0.91; 0.80 / 0.86; 0.86; 0.89 | 10; 5.1; 7.3 a day | Unchanged |

- **Near the close these are best cases:** unless marked, they take the price there to be the same as at the open. That is shown for the champion only. For the switch it doesn't appear to hold (next table); for the others it is untested.
- **Rows 1 to 3 are one signal,** not three chances.
- **Row 2 would have failed its rule at any cost:** a gain of 0.15 in Sharpe was asked, at 12 of 15 start days, and above zero without any one year. At 1.6 bps it has 0.11, 10 of 15, and -0.02 without 2021; free 0.13, 10 of 15 and zero.
- **Row 4:** the sale has to be at the open, so the close helps one side only. Its 11.3 is 9.7 + 1.6; the 10.3 [further down](#does-trading-near-the-close-bring-a-closed-idea-back-2026-12-26) uses the larger sample's 8.7 for the open.
- **Row 6** also failed against random purchases in the same stocks, and those pay the same costs.
- **Row 9:** the 9.7 doesn't apply, because the first purchase is at 09:46 and nearly all sales are at 15:51 *(m)*. The 4 charged is about right there.

#### The half-size volatility switch

**Cheaper trading doesn't support this lead** (`volrank80_half`). SPY has 0.86; all figures *(d)* except the 0.86 at 4 bps *(p)*.

The first two points are for the run with settings chosen at single costs.

- **At the open:** 0.86 at 4 bps a side, 0.68 at 9.7, so 0.18 below SPY (error 0.35). It is level with SPY only up to about 4.1 bps.
- **Near the close at 1.6 bps:** 0.94 if the price were the same as at the open, 0.08 above SPY (error 0.35), so not shown to be better. With the real closing prices 0.75, 0.11 below (error 0.33).
- **Why 0.68 and also 0.86 at 9.7 bps at the open:** two stored runs of the same rule exist, one that chose its settings at single costs (0.68) and one that chose others at doubled costs (0.86), and which of them is nearer the truth can't be said. So the 0.68 is one draw, not a measured loss of the lead.
- **It gets [no place as a shadow](roadmap.md#next)** (delegated decision, 2027-01-01). Costs give no reason for one *(j)*: one start day, the old stock list, and the full switch failed on the corrected list.

Each stored fill moved from the open to the close of the same session *(d)*; plus = the close is better:

| | Price part, bps a day (error) | First / second half | Sharpe at 1.6 bps: same price / real closing price | SPY |
|---|---|---|---|---|
| Champion, 15 start days (check) | +0.2 (1.0) | -0.3 / +0.8 | 0.67 / 0.69 | 0.85 |
| Full switch, 15 start days | -2.7 (1.5) | -3.5 / -1.9 | 0.80 / **0.50** | 0.85 |
| Half size, settings chosen at single costs | -2.4 (1.7) | -2.6 / -2.3 | 0.94 / **0.75** | 0.86 |
| Half size, settings chosen at doubled costs | -2.1 (1.6) | -1.7 / -2.6 | 1.08 / **0.93** | 0.86 |

The worse price isn't proven (t 1.8, 1.4 and 1.3, and the three rows share most of their trades). But it is more than twice the saving, about 1 bp of the account a day, so an equal price can't be assumed for the switch.

#### Other figures, and what wasn't checked

- **Other published Sharpes at 9.7 instead of 4 bps a side** *(d)*: champion 0.39 instead of 0.59, with the full switch 0.42 instead of 0.69, with sales counted first 0.45 instead of 0.69, losers beyond the market's fall 0.52 instead of 0.69, mixed with sector funds 0.59 instead of 0.82 (too low, these funds cost less), losers bought and winners sold short -0.25 instead of 0.20. The published figures stay, as figures at 4 bps.
- **Studies made by scripts** *(d)*: 156 daily series of funds, coins and market timing, compared with SPY at the same swing since 2008. Here cost did matter for some: a Nasdaq fund's breakout on top of SPY goes from t -4.5 as charged to 2.6 free, with a three-times fund from 0.6 to 2.5, and the municipal bond trend since 2016 from 1.4 to 2.4. Each has a second reason for its refusal, or for staying a lead, that cost doesn't touch. The best of 156 independent useless series would have 2.7 on average. Only the month-end switch is above that (3.2 free, 2.9 as charged); it hardly trades, and it failed its rule on 1980 to 2002.
- **Not affected:** models within the day, funds (they cost less than 4), options, smaller companies. Insider purchases were charged their own quotes.

**Not checked, or uncertain**
- The 9.7 comes from three mornings of the champion alone (error 2.7). Using it for other strategies is a judgement.
- The 1.6 is the quoted half-spread for small orders on the champion's picks. At about 3.5, a formula's figure for $10,000 orders, and with the same price as at the open, row 2 would have 0.71, row 3 0.88 and the sector mix 0.84.
- The picks are those chosen at 4 bps; other costs might have chosen others. Most early runs use the old stock list, which flatters them slightly.
- Script studies and models without stored fills were only read, apart from the 156 series. SPY before 2008 isn't in their comparison. The spread of the three-times fund was never measured.
- 47 stored runs of funds and of trades within the day weren't in the 153. None beats SPY by more than t 0.94 even free, buying SPY itself aside.

### Does trading near the close bring a closed idea back? (2026-12-26)
**No.** Near the close funds and large stocks are cheapest to trade, so the finished ideas were held against the [entry check](ideas_entry_check.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) again, once at today's 4 bps a side and once at the [measured quotes](#what-funds-really-cost-2026-12-26), which are **not** approved. Reading and arithmetic only: no backtest, no new return, nothing registered. Eight more ideas, one of them refused before, failed too: [own ideas](own_ideas_short_trades.md#cheap-trades-near-the-close-2026-12-26).

*Share* = half the gain divided by the need; 1.0 would pass. *Whole* = the same without halving, at the measured cost. Gain and round trip in bps a trade, gain before costs. *(d)* = t derived here from published figures, *(e)* = estimate.

| Had an effect before costs, and costs took it | Gain | t before costs | Round trip near the close | Share: 4 bps / near the close | Whole |
|---|---|---|---|---|---|
| Yesterday's 3 weakest of 16 funds, 1 session ([entry](research_journal/2026-12-22-yesterdays-losers.md)) | 5.2 | 3.3 | 2.0 *(e)* | 0.21 / **0.40** | 0.8 |
| Yesterday's 4 weakest of 19 country funds (same entry) | 1.9 | 2.8 | 2.0 *(e)* | 0.09 / 0.24 | 0.5 |
| Gold only at night ([entry](research_journal/2026-12-22-ten-odd-ideas.md)), since 2016 | 2.4 | 2.7 *(d)* | 1.0 | 0.07 to 0.11 / **0.34** | 0.7 |
| Stocks with strong nights ([entry](research_journal/2026-12-21-overnight-persistence.md)); sold at the open, so the close helps one side only | 6.7 beyond SPY's night | 3.0 *(d)*; 2.2 beyond the average stock | 10.3 | 0.20 / 0.20 | 0.4 |
| 30-minute model ([entry](research_journal/2026-12-22-passive-orders.md)) | 8.1 | 1.7 | 4.3 | 0.17 / 0.23 | 0.5 |
| 15-minute model ([entry](research_journal/2026-12-17-cost-edge.md)) | 3.7 | 3.4 *(e)* | 4.2 | 0.12 / 0.22 | 0.4 |

- *The column "4 bps" has two exceptions:* strong nights and the 30-minute model stand there at their measured round trips (10.3 and 9.8 bps), as in the entry check. At 8 bps they would have 0.24 and 0.19.
- *Gold, 0.07 to 0.11:* the higher figure takes off what gold itself earns at night, as far as that can matter; how much it was isn't calculated.
- **Once trading is cheap, luck is the obstacle.** Half the funds' gain (2.6) pays one round trip, but not two; and the noise alone asks for 4.5.
- **The funds' gain was measured from open to open and has faded:** 3.2 bps (t 1.3) since June 2022, a share of 0.18. The night right after the fall would be new and has never been measured here.
- **Gold is the clearest case of "only the costs".** It was charged 4 bps a round trip, about 10% a year; real quotes would take about 2.5%. That leaves about 3.5% a year since 2016 and 2.4% over both periods beyond holding gold, on years already used and with a t below 2 *(d)*.

**Closed for another reason than costs** (the largest shares):

| Idea | Share near the close | Whole | Why a lower cost doesn't reopen it |
|---|---|---|---|
| Municipal bond trend ([entry](research_journal/2026-12-22-flow-follow-ups.md)) | about 0.6 since 2016, against holding the fund | 1.2 | +0.3% a year before 2016; a place for idle cash, not a rival to SPY |
| Large losers, 3 sessions (the champion's signal) | 0.4 | 0.8; 1.04 with the lower of the project's two error estimates | With free trading only level with SPY for its risk ([figures](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26)) |
| Night before the Fed's statement; US month end; bitcoin fund at night | 0.3 each | 0.6 to 0.7 | Best of three tries, 8 cases a year; failed on 1980 to 2002; below SPY for its risk |

Without halving, none of the six in the first table reaches 1.0, but the first two here do or could.

- *Already refused at the close:* QQQ and country funds [after a weak close](known_rules_again.md#the-nearest-ones).
- *Can't move to the close, because the gain lies in the morning or the day:* [insider purchases](research_journal/2026-12-22-insider-real-costs.md) (31.7 bps on the day of the event, against 28.3 of cost), last night's losers (3.9 bps against about 10 of cost, share 0.1), opening gaps, stocks in play.
- *Smaller companies* (sharp falls without a filing, lagging small companies) aren't covered by the new cost figures. Both had a t below 1.5.
- *Options:* their own spreads are the cost, not the share's.
- **Limits:** quotes for tiny orders, without delay or price effect. The errors belong to the old trading times. The industry funds' spreads near the close are estimated. Ideas without any gain before costs weren't calculated one by one.

*To reopen* (buying only, after 2015, before costs): the [search map](search_map.md#look-again-when), table C.
