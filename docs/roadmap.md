# Research roadmap

**In short (2027-01-01):** nothing is proven to beat SPY after costs, two small effects passed a test but aren't proven, and no idea is ready for a main test. What runs is under [Running](#running-paper-and-forward-data-no-real-money), open decisions under [Needs a human decision](#needs-a-human-decision). Sharpe, t, bps and other words are explained in the [README](../README.md#words-used-here).

What came closest, what waits, what runs and what failed, one line each. The results are in [`journal.md`](journal.md), the full
list of ideas (untested, tested, and dropped without a test) in [`ideas_backlog.md`](ideas_backlog.md). A name such as
`2026-12-22-options` is a file in [`research_journal/`](research_journal/).

Every idea runs under the same rules (SPEC §2): hypothesis and falsification rule written before any real-data run, 1x and 2x
costs, no holdout, every run in the registry, a journal entry even when it fails.

**Not provable so far:** for 22 studies of 2026-12-22, both passes below included, git can't show that the rules came before the results. How studies are counted, and which rules were in git first: [last section](#how-studies-are-counted-and-which-rules-were-in-git-first).

## What works: nothing proven, what came closest

Nothing is proven to beat SPY after costs and deflation. About 200 trials were run in the afternoon of 2026-12-22 alone, both passes below among them;
with so many, a few results at a t of about 2 are expected by luck. What comes closest:

| Idea | What was found | What is missing |
|---|---|---|
| **Month-end rebalancing** (hold the month's loser of stocks and bonds in its last sessions) | Passed on data not used to find it: Germany, Japan, Canada and Australia together since 2002, t 2.97, and 2.15 beyond the US rule (since 2016 -0.2% a year beyond it, t -0.26). **Recent years don't confirm it:** since 2016 +0.6% a year (t 0.64), without Canada -0.2% (t -0.15), Canada alone +2.7% (t 2.58) (`2026-12-22-month-end-abroad`). In the US it failed on 1980-2002 (t 1.00); on top of SPY since 2002 it scores 0.86 vs 0.66 (paired t 2.62, not blind), but the gain since 2016 is not significant (t 1.77; `2026-12-22-month-end-rebalancing`, rebuilt by a second program) | Evidence that it still pays. A shadow without orders runs since 2026-12-22; paper orders would also need changes in protected live files. It must be sold at the last close (at the next open nothing is left since 2016); an ordinary order in the last two minutes got within 0.1 bps of it on average at 122 month ends (`2026-12-22-month-end-tradable`). See "Next" |
| **Municipal closed-end funds at New Year** (sold for tax in December, back in January) | Passed its written test: +152 bps net beyond MUB over nine sessions, 19 years, t 2.19; without 2009 +91 (t 2.57), without 2008 and 2009 +69 (t 2.35), since 2020 about +56 (t 1.43). The funds are leveraged; net of that exposure the gain is not significant (t 1.58 to 1.90, without 2009 1.20 to 1.68) (`2026-12-22-forced-sellers`) | Proof: it goes to paper to collect data. Spreads are fine near the close (7.7 bps a side, not the 20 assumed). At the open, where the paper trade buys and sells, they are close to the limit: 24.2 bps measured for the purchases of 2026-12-28, 33.3 for the three of 2026-12-29, the whole purchase 23.9; the pass is lost at about 29.0 ([what that shows](ideas_costs.md#paper-fills-against-the-quote-of-their-moment-2026-12-28-and-29)). That its rule was written before any return was seen can't be proven (above). Only funds that still exist were tested; one trade a year, so it doesn't count as a main strategy. See "Running" |
| **Less market exposure in volatile or falling markets** | Volatility and the 200-day trend roughly halve SPY's worst fall (2000 to 2025) for 2.1 and 0.6 points less return a year. A way to size a position, not an edge (`2026-12-22-weekly-market-timing`) | A Sharpe significantly above the market's (paired t at most 1.96) |

Weak leads, none significant enough to trade:
- **Yesterday's weakest sector funds, held one session:** the rebound shows before costs on unseen years and funds (t 2.95, 2.78, 0.79), but mostly in older years: country funds t 2.83 to 2017 and
  0.72 since May 2018, nine sectors t 1.50 since 2016 (an auditor's recomputation, script not in the repo). Industry funds have t 2.13 since 2016, but were part of the original finding. It breaks even at only
  0.3 to 2.9 bps a side (`2026-12-22-yesterdays-losers`). At measured spreads (mean 2.5 bps a side) the original rule fails: +10.2% a year before costs (t 3.25), -0.5% after.
  At real opening-auction prices since 2018: +13.8% before costs (t 3.07), +4.7% (t 1.06) after an estimated charge at $1,000, and weaker since June 2022
  (`2026-12-22-losers-in-the-auction`): falsified as registered. Held only until 10:00 it fails even before costs (`2026-12-22-first-half-hour`), so most of the gain lies later in the day or overnight.
  The open-to-open effect stays a lead before costs. A commission-free live account may not be allowed to use the auction at all ("Needs a human decision").
- **Hedged skew in SPY options** (sell the 0.25-delta put, buy the 0.25-delta call, shares against the delta, five sessions), weak and before costs only: +$6.93 a trade (t 3.74) with interest on
  the short sale, but +$1.20 (t 1.93; since 2020 t 0.76) without it, as in most small accounts, against $11.97 of costs (`2026-12-22-options-second-batch`): falsified as registered.
  Holding it to expiry is ruled out: nothing before costs even with the interest (`2026-12-22-hedged-skew-longer`).
- **Municipal bond trend:** t 3.85 since 2016 on four funds, nothing before. Without 2020 and 2022 only +0.9% a year (t 1.43) is left since 2016 ([recomputation](research_journal/checks/2026-12-30-recomputation-main-results.md#leads)). In total about 3.7% a year since 2016, all years included: a place for idle cash next to a strategy that waits in cash.
- **Half the champion's size while SPY is volatile** (`volrank80_half`): Sharpe 0.86 vs 0.67, on the old top-100 list at one start date (`2026-12-19-vol-scaled-reversal`). The full gate, `volrank80`, failed its re-test on the cleaned list on 2026-12-23 ("What failed"), so expect little here.
  *By arithmetic, not a run (2027-01-01):* the 0.86 is at 4 bps a side, SPY also 0.86. At the 9.7 quoted just after the open it would be 0.68, or 0.86 with the settings chosen at doubled costs; near the close at 1.6, with real closing prices, 0.75 or 0.93. The error of the difference from SPY is about 0.34, so costs don't support the lead ([figures](ideas_costs.md#the-half-size-volatility-switch)).
- **Market-relative gap-ups:** +16.3 bps a trade, Sharpe 0.56 vs SPY 0.78, no better than random entries.
- **The 15- and 30-minute models** rank stocks better than chance (15 minutes: IC t 15.5), by about as much as trading costs. That t uses prices carried forward; scored between real trades, the same 15-minute predictions keep about 54% of the IC, and a model trained on those prices 39% ([audit](research_journal/2026-12-31-audit-15-minute-ranking.md)). The 30- and 60-minute models weren't checked.

## Best idea per trading style (search of 2026-12-24)

Four searches by reading and arithmetic, no return from the project's data looked at. They are not studies and not in the count above. Chances are judgements. All ideas with reasons: [`ideas_searches.md`](ideas_searches.md#one-search-per-trading-style-2026-12-24), "One search per trading style".

| Style | Best idea | Chance | State |
|---|---|---|---|
| 5 to 7 days | **None.** Closest: each week the strongest of five factor funds | about 1% | Closed by arithmetic: costs take the gain |
| Normal intraday | **None at 5%.** Closest: stock funds follow Treasuries after a bond auction | about 3% | Not run: about 1 bp expected, costs are higher |
| Very aggressive intraday | **None that could be proven.** Closest: breakouts of the chip fund SMH, through 3x funds | about 5% | Not run: the project's tests couldn't show it (about 2 bps a day expected, about 11 needed). Reopens with evidence of at least 11 bps a day after costs on SMH |
| Options | **None that could be proven.** Closest: sell the volatility over large companies' earnings, with a limited loss | 5% as a lead, about 2% to hold up | Not run: the project's data would only show a gain of about 8% of the straddle's price after costs, 2 to 3% are expected |
| Calm core | Own less of the market only after very volatile months | 15 to 20% to lower losses (30% in the first search, about 12% by the skeptic), under 1% to beat SPY | Not run: in made-up decades its worst fall was between 3 points smaller and 2 points larger than that of a fixed 90% SPY, which needs no proof ([known approaches](known_approaches.md), draft A) |

No category is closed by this. Nearly all of these are known effects, and known effects tend to fade.

**The project's own original strategies come first** (since 2026-12-24). They are documented openly like everything else, and tested for honesty and efficient code. The first searches are in [`own_ideas.md`](own_ideas.md), 184 more entries of 2026-12-25 over every horizon in the [backlog](ideas_original.md#original-ideas-from-days-to-years-2026-12-25); no winner so far. Since 2026-12-24 research may also hold for longer than a week, in addition to all shorter horizons: up to 126 sessions, as an exploration only. Trading keeps five sessions. For single stocks held for months there is no search now (a judgement; ideas stay welcome, [why](known_approaches.md#holding-for-months-how-it-would-be-tested-and-what-can-be-shown)).

## Waiting (pre-registered or written, not run)

| Study | Note |
|---|---|
| Do the project's 15- and 30-minute models still rank stocks? (`2026-12-25-model-shadows-second-reading`) | One calculation on 2028-01-10 with frozen code, over the 252 sessions from 2026-12-29, ranking before costs only. No claim about money, no promotion. Afterwards a separate script, still to be written, gives one figure between real trades, [for information only](research_journal/2026-12-25-model-shadows-second-reading.md#added-on-2026-12-31-what-alive-doesnt-say). The second attempt: a repair of missing dividends broke the first (`2026-12-23-model-shadows-reading`). No nightly job and no comparison before deployments any more; what to keep until then: [runbook](runbook.md#the-model-reading-in-january-2028-what-to-keep) |

**Original ideas** ([`own_ideas.md`](own_ideas.md); by reading, arithmetic and a few measurements of spreads and price moves; none backtested, not in the count of studies): none is ready for a test.
- *The six best,* checked by a skeptic: all dropped. The last one, preferred shares that fall behind their siblings, passed two checks of its trading costs (mean 21 bps at its signals, line 25) but probably has too few cases (about 318 of 800, range 121 to 816), for about $80 a year on $10,000. That was a judgement, since 800 is just inside the range.
- *A second round* dropped nine of the ten trading ideas left; the tenth waits for a quiet rule that has passed. An aggressive options idea, the wild earnings season, stopped at its first check of how far prices move.
- *Chances:* holds of three weeks to twelve months 1 to 2% at best, the calm core on long history about 2%. A search among new rules and products found nothing ready for a test.
- *Twelve well-known approaches* were checked too ([known approaches](known_approaches.md)): good for losing less, unlikely to beat SPY.

**Fixed dates**

| Day (New York time) | What |
|---|---|
| Fri 2027-01-08, 16:20, to Mon 01-11, 09:50 | No deployment |
| Mon 2027-01-11, at the open | The municipal funds, bought on 2026-12-28 and 2026-12-29, are sold |
| Tue 2027-01-12, from 22:01 (spare day Sat 01-16) | Planned: a version with repairs only |
| After Thu 2027-01-28, and before the first challenger with a research pass starts its clock | A person decides what a challenger that trades at the open pays in its replay ([known limit](ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)) |
| Wed 2027-02-10, after 19:00 | One reading, from the nightly copy: did the champion's sales fill early enough on the mornings from 01-06 on? Only then is `buy_after_sells` alone, with today's demotion reference, a candidate for the February version. Else it stays off for this champion ([condition of 2026-12-29](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)) |
| A version after Wed 2027-02-10, no date yet | Planned, built on a branch, not merged: a daily line with the planned against the actual share invested, and repairs so that one failed request to Alpaca doesn't switch off other protection ([areas](ideas_engineering.md#execution-costs-and-reliability)). Also planned: a promotion asks for a passed holdout, not only for the research pass ([why](ideas_engineering.md#five-options-for-finding-more-small-gains-2026-12-31)). *Order (delegated decision, 2027-01-01):* the failed request and the daily line first, then the holdout check, then the removal of the four shadows ("Running") |

**No longer planned (decided on 2026-12-28):** the switch `buy_after_sells`, with `same_purchase_rule` and the new demotion reference, on 2027-01-16, and the two looks at it in February. Its condition, written down on 2026-12-26, was missed: 7 of 8 sales complete by 09:35 were needed on 2026-12-28, and 2 were. All three settings stay off, and today's demotion reference stays ([outcome and table](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)).

## Running (paper and forward data, no real money)

- **Champion** `xs_reversal_long` (buys the biggest losers of three sessions, holds them three): kept as a reference, not as a candidate. Phase-averaged Sharpe about **0.59** at 1x on the corrected
  top-100 list and corrected prices, SPY 0.85 (`2026-12-22-volatility-gate-clean-list`, 2026-12-23). That is 15 start days held side by side; a single account corresponds to their mean of 0.51 (range 0.20 to 0.86). Assumes 4 bps a side; the measured spread at 09:31 is about 9. At the 9.7 bps quoted on three paper mornings the 0.59 would be about 0.39, range 0.34 to 0.47 by judgement; a real account's costs haven't been measured ([what that means](ideas_costs.md#what-the-champions-costs-really-are-2026-12-25)). Traded at the next session's close it would be about 0.67, by arithmetic on stored trades, still below SPY: no move for this champion, and its order settings stay as they are to 2027-02-10 ([ways compared](ideas_costs.md#cheaper-ways-of-trading-the-champion-2027-01-01)). The earlier 0.43 was measured before 779 closing prices and several endings were corrected; the original list gave 0.68. The 0.59 carries some of a fault in the backtest's purchase rule (a full book swings between full and empty), its effect on the return not measured; paper swings too; a change is built, off ([progress](progress.md), "A full book swings between full and empty"). An earlier run without any costs only equalled SPY (0.89 vs 0.85).
- **`orb_probe`** measures real fills, on ETFs: all 81 marketable ones up to 2026-12-22. Since the session of 2026-12-24 its orders go out at a fixed second (version 8c8be8d); compare fills before and after separately, and by delay, as the earlier sessions weren't alike ([progress](progress_archive.md#a-fixed-second-for-the-intraday-polls-2026-12-23-merged-with-pr-50-running-since-deployments), "A fixed second for the intraday polls"). **`model_sleeve`** made its first trade on 2026-12-28 (about -$39), far too little to measure stock
  costs. From 2026-12-17 to 22 it made none: its strongest predicted edge was 3.4 bps before costs, and an entry needs more than 4.
- **`muni_new_year`** (the municipal fund trade above, $1,000 account, once a year, paper only): bought on 2026-12-28 and 2026-12-29, sells at the open of Mon 2027-01-11. It is the one exception to the limit of five sessions. **How it is measured, fixed on 2026-12-28 before the sale:** the funds' return less MUB's, from the open of 2026-12-28 to the open of 2027-01-11, same price source, dividends included on both sides; each fund's quoted spread at purchase and sale is recorded. One year neither confirms nor refutes the effect, and no decision follows from the result alone ([details](research_journal/2026-12-28-audit-month-end-and-municipal.md#how-the-paper-trade-is-measured-fixed-on-2026-12-28-before-the-sale-on-2027-01-11)).
- **Four shadows without orders:** `overnight_shadow`, `reversal_volrank80_shadow`, `month_end_switch_shadow` and `weakest_funds_shadow`. The last three are leads, not winners, and can't be promoted: that takes a research pass ("Next", 9), which no current shadow has. **They are removed in the version after 2027-02-10** (delegated decision, 2027-01-01): they replay stored prices, so their days can be calculated later, and no date hangs on them. Their configs stay. `model_sleeve` stays too: it fetches the minute bars for the reading of 2028-01-10.
- **Research agent:** four evenings a week, new ideas each as a pull request.
- **Collecting:** news, earnings filings, asset flags, Treasury bill rates and a sample of real spreads every night.

Dates, figures and known gaps of each: [progress, "Paper sleeves and shadows"](progress.md#paper-sleeves-and-shadows).

## Next

1. ~~Month-end trade on paper, January 2027~~: struck (delegated decision, 2027-01-01). With half of the effect kept it would be 0.5 points a year behind SPY (derived), a proof would take about 67 years, and it needs changes in protected live files. The study's verdict stays.
   **The shadow is no longer read as a test of the effect** (since 2026-12-28); it runs unchanged until it is removed ("Running"). It sells SPY every five sessions, which by an estimate costs about 0.8 of the roughly 1.2 points a year the switch would have been ahead since May 2016, and even without that a proof would take decades ([audit](research_journal/2026-12-28-audit-month-end-and-municipal.md)).
2. **Strategies that trade often, in stocks, funds and options** (since 2026-12-22). They stand or fall with costs, so start where trading is cheapest. The closest so far is
   the rebound of yesterday's weakest funds (leads above), which its costs still take; its shadow is built ("Running"). In options
   nothing is close: the hedged skew (leads above) is weak even before costs.
3. **January's points for main tests: no candidate is left.** Both checks said stop on 2026-12-23, insiders and filing gaps (29.9 bps a round trip, 15 allowed; `2026-12-22-filing-gaps`). The points stay unspent: nothing is tested just to use them.
   **Nor is one planned for the first quarter of 2027** (decided 2026-12-27); opened again if a clearly better idea appears ([the three nearest](ideas_searches.md#which-idea-deserves-a-main-test-in-the-first-quarter-of-2027-2026-12-27)).
   **No rule is fixed now to be judged on new days either** (decided 2026-12-27; [why, and what must hold for a later one](research_journal/2026-12-27-forward-rules.md)).
   A new idea needs an entry of its own, with its chance at measured costs and a sample nobody has looked at. On the costs and gains assumed there, no known effect has more than a 10% chance ([`ideas_searches.md`](ideas_searches.md#which-known-effect-deserves-a-main-test-in-january-2027-2026-12-23), "Which known effect deserves a main test").
   Under "Waiting" is only `model-shadows-second-reading`, with its fixed day in January 2028.
4. **Costs of volatile large caps.** The intraday table prices a random large cap (7.3 bps a round trip); the stocks the 30-minute model picked cost 9.8.
   The next intraday study needs real quotes at its own trades. **The volatility column for this table is parked** (delegated decision, 2027-01-01): it was [dropped on 2026-12-23](research_journal/2026-12-23-dropped-ideas.md). The column proposed for the daily table is [another one](ideas_costs.md#what-the-champions-costs-really-are-2026-12-25).
5. **An opening multiplier per tier** in the cost table (1.0 for $100M a day and up, only for auction orders; `2026-12-22-opening-auction-cost`). Today's
   4.5 is too harsh for auctions. **Parked** (delegated decision, 2027-01-01): strategies are studied at the close.
6. **Champion variants: none gets a new place.** `volrank80` failed its re-test on 2026-12-23, and its shadow is removed with the others ("Running"). `volrank80_half` gets none (delegated decision, 2027-01-01): costs don't support its lead ([figures](ideas_costs.md#the-half-size-volatility-switch)).
7. **Decide what the model account does instead.** Its model finds nothing worth its costs, so nothing measures stock costs. Don't simply lower the bar: the signal is weaker than its costs.
8. **Build the sanity checks of retrained weights** (SPEC §9.1, §12.4) before any model trades real money. Until then the approved weights stay.
9. **The new rule against lucky results** is in use (SPEC §7.2 and §8.3, [proposal](multiple_testing_proposal.md); deployed 2026-12-22, 22:26 ET). A study names one main test and pays for it from a yearly error budget before it runs, possible from 2027-01-01.
   - *Promotion:* only a strategy with such a pass can be promoted, after one look at its first 252 sessions since the pass.
   - *Strictness:* the budget aims at about 10% a year; an audit measured up to 24% with strong day-to-day correlation. Fixed after two audits, with a stricter test (t of about 3.62, 3.26 or 2.83 for 1, 3 or 10 points). It can't detect a rare large loss that nobody declared.
   - *Next:* main tests for models and walk-forward runs. *Open design point:* a pass from a study script can't lead to a promotion, only one from `wf backtest --study`.
   - *What to spend points on* (a calculation of 2026-12-22, no returns looked at): no present lead deserves a main test in 2027. The filing gaps, then on hold, are closed too since 2026-12-23. With estimates shrunk for luck, none has more than a few percent chance of passing within five years.
     One fixed combination of the leads is at best twice as good and still useless in that time: an 80% chance takes 54 to 92 years. Three effects beside SPY, calculated on 2026-12-31: [75 to 104 years, if all of the gain is real](own_ideas_long_holds.md#can-several-small-gains-together-beat-spy). The municipal New Year trade has 19 dates and needs 30, so no verdict before 2037.
   - *For new ideas:* set part of the data aside *before* looking at it. For mid and small caps that is decided: half of the companies are kept for main tests (the company reserve, SPEC §9.4; in force since 2026-12-23). Always pay 10 points as long as points aren't scarce, and never spend them just to use them up.
10. **SPACs below their trust value: dropped on 2026-12-24,** before the test and without a price, so not refuted. The check of its trust values failed, and the gain needed is about twice the one expected ([decision](research_journal/2026-12-23-spac-trust-value.md#decision-of-2026-12-24-dropped-before-the-test)); since 2027-01-01 no longer on the monthly list. The older check of holding to the deadline is in [`ideas_by_topic.md`](ideas_by_topic.md#calendar-flows-and-funds), "SPACs below trust value".
11. **The one look at the holdout: repair running since 2026-12-29 (b142bb8)** (PR #130; protected code, found, built and merged 2026-12-26, decided in away mode; no person has reviewed it). The key contains the costs, so an idea with another cost or a parameter changed by 0.1% would have got a second look. With the repair every strategy of a family that had a look is refused, unless the owner signs a line for that run ([SPEC](SPEC.md) §9.4, [details](progress.md#one-look-at-the-holdout-per-family-2026-12-26-merged-with-pr-130-running-since-deployments)).
    - **For a person:** read the change. It is stricter than before, never looser.
    - **Order:** it had to run before the next lower cost is approved, a cost table for funds is used or `wf evaluate` is called; that is done. The promotion clock's key (13) comes separately, and before the first research pass: the holdout must ignore costs, the clock must notice them.
12. **Two gaps in the approved cost table** (`data/costs/calibrated.yaml`; it doesn't exist today; protected code, found 2026-12-26). It accepts single stocks without a flag. And a run that asks for a higher flat cost (`half_spread_bps`) still pays the table's lower one for every symbol in it, without a warning. Close both before the table is ever used.
13. **The promotion clock doesn't notice a change of the system's costs** (`shadow_track` in `live/champion.py`, protected, found 2026-12-26). Its key contains the strategy config, so also costs set there, but not the system's. So a changed cost would recount a challenger's past without restarting its clock. No clock runs today: change it only while none runs, and never in the key's first part, because that part gives each strategy config its one look.

### Decided or closed, nothing open

- **Options on single stocks around earnings** (a short iron fly over the report, top 100): closed on 2026-12-24, not run ([backlog](ideas_searches.md#one-search-per-trading-style-2026-12-24)).
  - *It comes back only if* a published result shows at least 8% of the straddle's price after real costs, or if past quotes are bought for another reason.
  - *Older reckoning:* it needs paid quotes (Alpha Vantage, about $50 for one month, daily bid and ask from 2008; not verified for delisted tickers). The free quotes on DoltHub may be used for a rough check only, never for a pass. By the project's notes Alpaca's option history has no quotes (tried on 2026-12-24: 404).
  - *Expected to fail or be marginal:* published returns after the spread are about zero for buyers and sellers. About 3,400 events since 2016 can only detect an edge of about 3% of the straddle's price. One contract at 2% risk needs roughly $35,000.
- **Shorting stays off** (decided on 2026-12-23). Market-neutral versions (pairs, for example) need it. The reversal at volatility peaks was closed on 2026-12-23 without a run: too few cases, and it loses when volatility jumps. Alpaca asks for at least $2,000 of equity and whole shares, so it can't start with $1,000; from $2,000 it would be possible, but it stays off. Near twins (one fund bought, its twin sold short) aren't worth building it for ([own ideas](own_ideas_short_trades.md#does-short-selling-open-up-near-twins)). Shorting on bad news was rejected on 2026-12-22 (see the [backlog](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22)).
- **Remaining Yahoo files: delete in January 2027** (decided on 2026-12-23). 108 files in `data/odd_ideas` stay until the `muni_new_year` trade has ended, because both passed studies rest on them; then they are deleted. Nothing new is downloaded from Yahoo ([backlog](ideas_engineering.md#still-open), "Yahoo's data").

### What the tests can show (audited 2026-12-24)

What a t of 2 or 2.83 finds and misses, and the chance of each direction: [check of 2027-01-01](search_map.md#how-much-can-be-found-and-where-2027-01-01).

- **What the project's data can show.** Ten years of prices can prove an extra return only if it is large for its risk: a Sharpe of about 1.0 or more (t 2.5, 80% chance of seeing it), more after many trials. Twenty years lower that to about 0.75. Smaller gains can be real, but the tests could not tell them from luck.
- **Paper trading finds faults and shows the quoted spread that would be paid.** Real slippage shows only with real money. It does not prove a strategy: even with a true Sharpe of 1.0 it would take about 11 years. A strategy may go to paper on weaker evidence, if that is said.
- **Wider books are easier to judge.** With 10 large stocks changed weekly a test can see a gain of about 17 bps a trade after costs, with 50 about 9 (random books; real picks are wilder). So new stock ideas are tested on 30 to 50 names, sized by volatility and measured against the market and sectors. This makes a gain easier to see, not more likely.
- **A retest on data already seen** must state its chance to pass *given the old result*, for a useless rule too, not as if the data were fresh. Rules are closed, categories never.
  For a study's own bars, `research/placebo.py` estimates how often a useless rule holds them (2026-12-24). It doesn't take the old result into account.
  Example: the reversal at 15:57, withdrawn on 2026-12-24 ([backlog](ideas_by_topic.md#regime-gates-gated_strategy-journal-2026-12-18-regime-filters), "Regime gates").

### Why it is hard, and what follows for new ideas

- **Large caps and ETFs are the most efficient corner of the market.** Mid and small caps should be easier, and a $1,000 account has no capacity limit, but
  nothing tried there so far passed (reversal, earnings drift, momentum, breakouts, insider purchases, buybacks, sharp moves with and without a filing, lagging small caps, a model on 31 weak signals).
  A screening of their untouched data found no idea worth testing, so that part stays closed ([`ideas_dropped.md`](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22), "Mid and small caps, screening").
- **Most tests reshuffle the same prices and volumes.** New edges need new information (news, earnings, events) or someone who must trade at a known time.
- **A strategy alone against SPY in a strong bull market is a hard test.** Weak uncorrelated leads combined, or an overlay on SPY, are fairer.
- **Costs.** Older backtests charge an assumed 8 bps a round trip, newer ones a measured table. Large caps: 11.7 bps at 09:31, 5.0 at 09:50, 2.0-2.9 from midday
  (quoted medians); core ETFs 1.0-1.7. Measured on 60 days since 2016: on average 1.3 from 10:00 on and 2.1 at 09:31, SPY 0.4 ([by fund](ideas_costs.md#what-funds-really-cost-2026-12-26)).

## Builds that would open new tests

| Item | State | First test |
|---|---|---|
| Mid and small-cap universe with delisted names | Built (`us_broad:mid`, `us_broad:small`; [`broad_universe.md`](broad_universe.md)), costs measured, vanishing tickers settled by the engine. Minute bars not fetched | Done, all falsified |
| Earnings filings (SEC 8-K) | Built for the top 100 (`data/earnings/`: Item 2.02 from 2004-08, Item 12 from 2003-07) and for mid and small caps ([`earnings_coverage.md`](earnings_coverage.md): 98.6% of live and 97.2% of delisted domestic member months have a recent filing). Refreshed nightly; 12 wrong mappings (XOM and 11 more) fixed | Drift: falsified. Explained against unexplained gaps: closed on costs, not run |
| News | Built (`wf news fetch`), but its history starts 2026-04-29, about 7 weeks before the research cutoff | News counts, once a year has accumulated (readable from late October 2027) |
| Point-in-time sectors, XLC and XLRE bars | Needs a dated source of sectors and two more ETF histories | The sector-relative studies again, without today's map |
| A main test for holds of weeks to months | **Decided 2026-12-25: not built now.** It would find almost nothing that is known here ([table](ideas_entry_check.md#what-a-test-of-holds-for-months-would-find-2026-12-25)). *Condition:* the small version (about 60 lines of code, protected files, own review) is built once an idea with evidence from outside passes this sum: the part counted of its gain, after costs, is at least about 0.9 times its yearly swing beside SPY (ten years of data). Until then `wf backtest` refuses a main test for holds of more than 7 sessions ([SPEC](SPEC.md) §4); a study script without a strategy config isn't refused, but its pass can't lead to a promotion | None; no idea passes the sum |
| Quote features (family G) | Need months of quotes. Full-market quotes of past days can be downloaded, so nothing has to be recorded first; not built | Spread and imbalance in the 15-minute ranker. Quote sizes alone aren't worth a test ([sum](own_ideas_short_trades.md#quote-sizes-off-exchange-trades-and-average-price-prints-2026-12-31)) |

## Needs a human decision

| Question | When |
|---|---|
| How many false alarms may the demotion rule give? | Open |
| How much of the money goes into SPY? | Open. The largest loss to plan with is set: 30% (2026-12-27); a person confirms it before real money |
| May new ideas in SPY, QQQ and IWM be tested at a lower cost? | Open since 2026-12-26; no idea waits for it |
| Interest, fees and tax: seven proposals | Two questions to Alpaca and one to a tax professional before going live; the tax export before the first live dollar |
| What does a challenger that trades at the open pay in its replay? (last row under "Fixed dates") | After Thu 2027-01-28, before the first such challenger starts its clock |
| What must a challenger beat in its year on paper? | The rule stays as it is (decided 2026-12-31); looked at again before the first main test that names a strategy config |
| May a live account send auction orders? (ask Alpaca) | Before any live step that needs them |
| How is the computer kept always on? | Before real money |
| Which outside service raises the alarm when the computer is silent? | Open; not built, no date ([row 4](ideas_engineering.md#execution-costs-and-reliability)) |
| May the French data library be used to develop trading models? (ask it) | Nothing new is downloaded until there is an answer |

**Open after the [check of 2027-01-01](search_map.md#how-much-can-be-found-and-where-2027-01-01): a person decides, nothing is changed.** Beside the table: the type of account, and interest on idle cash; whether broad idea searches stop; fewer evenings for the research agent; the place of strategies that trade often ("Next", 2); whether `orb_probe` goes on; an exception from the five-session limit for a rule that only lowers risk.

Known gaps beside these: no backup outside this computer (a known risk), the gross limit counts held shares at the last close (to be repaired before real money), real stock costs, and a second measure against overfitting. Each point in full is in the next section.

## Open decisions and gaps in detail

- **How much SPY?** The planning figure for the largest bearable loss is 30% of the money put in, $3,000 of $10,000 (a delegated decision of 2026-12-27; a person confirms it before real money). Open is the share of SPY, read from [the table](known_approaches.md#how-much-spy-a-table) by its bold column: 50% SPY stands at 31%, 40% at 25%. This is a calculation to help divide the money; it changes no trading limit.
- **Interest, fees and tax: proposals, nothing changed** (2026-12-26, [figures](live_readiness.md#what-is-certain-interest-fees-and-tax-2026-12-26)). In the proposed order; none is decided:
  1. Before going live a person asks Alpaca the two questions there (does the interest programme cover an account that trades daily, does unsettled money earn interest), and a tax professional whether a normal or a retirement account fits.
  2. A line "after tax" in every report, the rule at 12, 22 and 32% beside SPY held to the end (protected files).
  3. "extra needed for tax" as information in the entry check and the rules for going live: about 1 to 1.5 points a year over SPY for rules that sell within a year, more at high rates. Tests stay before tax, because the rate is personal.
  4. Build the tax export before the first live dollar, with wash sales over all accounts (`live/tax.py`, protected).
  5. The dress rehearsal charges fees with the daily cent at live size (cost model, protected).
  6. Interest on idle cash as a second line in reports, at bills less 0.4 points, never in the main result (protected).
  7. No bill fund inside the champion; perhaps for a sleeve that waits for months.
- **May new ideas in the largest funds be tested at a lower cost?** (open since 2026-12-26; nothing changes until a person answers) The project's tests charge 40 cents for every $1,000 of a fund bought or sold. In SPY, QQQ and IWM it really costs 2 to 3 cents on a normal day. The question: 10 cents for SPY and QQQ and 15 for IWM, still about three to six times what was measured here on normal days?
  - *With a yes:* new ideas only, each approved by name; only trades from 10:00 on; an own measurement first for ideas that buy in falls or on nervous days; one look at the holdout for each idea; still profitable at twice the cost. Stocks, the running paper strategies and finished results stay as they are. The code can't enforce the limit of 10:00 yet, so whoever approves an idea must check it.
  - *What speaks against it:* more weak ideas get into a test, and some will look good by luck. Twice the new cost is 20 to 30 cents, less than the 40 charged today. In the first minutes of the worse of two crash mornings in 2020 the real cost was 11 cents in SPY, 31 in QQQ and 40 in IWM, and on that day IWM was still above 15 cents at noon.
  - *With a no:* nothing is lost today, no idea is waiting for it. *Recommendation, not a decision:* yes. [Figures, limits and a fault repaired since 2026-12-29](ideas_costs.md#what-funds-really-cost-2026-12-26)
- **May a live account send auction orders? Ask Alpaca, before any live step that needs them.** Alpaca's [plan page](https://alpaca.markets/elite) (read 2026-12-22) lists orders for the opening and closing auction, and IOC orders, as "Not included" in the
  commission-free plan. They are included in Smart Router: at least $30,000 net deposit and a commission, for example $0.0040 a share. The [order documentation](https://docs.alpaca.markets/docs/orders-at-alpaca) says "Yes*", contact the sales team, and "No" for
  fractional shares. Not confirmed with Alpaca. The paper account accepts such orders, so success on paper doesn't show that a live account may send them.
- **From the [review of nine areas](ideas_engineering.md#nine-areas-reviewed-what-deserves-work-and-what-doesnt-2026-12-27): proposals, nothing changed** (2026-12-27, reviewed by no person).
  1. *How many false alarms may the demotion rule give?* On made-up returns it removes a healthy strategy that swings like SPY within a year in about 43% of cases, one that swings like today's half-invested champion in about 70%, like a fully invested one in about 82%. The 15% limit stays; any loosening needs an explicit yes from the owner.
  2. *What must a challenger beat in its year on paper? Decided 2026-12-31: the rule stays as it is.* Proposed, in a corrected form: its own benchmark, with any share of SPY taken out, instead of the champion, as long as the champion hasn't passed a main test itself. To be looked at again before the first main test that names a strategy config is registered: with a simulation by the project's own functions, a bar of t 1.35, one year, not two ([figures](ideas_engineering.md#five-options-for-finding-more-small-gains-2026-12-31)).
- **Real stock costs.** The free plan serves historical SIP quotes, so spreads are measured; real-time SIP needs a paid plan. Paper fills are simulated:
  only real orders measure price improvement, auction fills and impact.
- **Overfitting metrics.** Probability of backtest overfitting (combinatorially purged CV) next to the deflated Sharpe; the research metrics are protected.
- **Backups (a known risk until set up, not an open question).** No backup exists outside this computer: every copy of the trial registry, the paper order books and the notes is on one disk. The nightly "research snapshot" isn't a backup. The encrypted daily one is built (SPEC §12.6) and was tried once on a copy of the real data, outside Docker (2026-12-27), but it is off until a synced folder and a password are chosen ([runbook](runbook.md), five steps). Then: one restore test, repeated every few months. Not in the backup: `data/collected/`.
- **Before real money: the gross limit counts held shares at the last close (known gap, found 2026-12-26, no person has reviewed it).** If together they rise about 10% before the open, one purchase too many can go out. That puts more than the account's value into stocks mainly if the morning's sales then don't fill. In a simulation with made-up prices the shares rose 12% and fell back below the sales' limits: 1.08x was invested at $10,000 and $100,000. With the sales filled it stayed far below 1x. At $1,000 the simulated buying power stopped the extra purchase; Alpaca's real one wasn't tried. On paper no money is at risk. Planned: count held shares at the higher of the last close and the current price. In the simulation, with the switch `buy_after_sells` on, that dropped about 1 purchase in 130, more after a restart in the morning. It was to come after the second look at that switch (Wed 2027-02-10). The switch was decided against on 2026-12-28, so that reason is gone.
- **Computer always on (known gap).** Paper trading runs only while the computer it runs on is on. While it is off nothing new is decided or sent. Orders already at Alpaca keep working, but only until that day's close, among them the stops of `orb_probe`; the other sleeves have no stop there. A missed session is alerted once the computer is back (from version 8c8be8d on; what runs: `progress.md`, "Deployments"). Decided on 2026-12-23: this is handled later, together with the cloud backups. It should be solved before real money.
- **Ask the French data library** whether its terms allow use in developing trading models. They name academic use and don't mention trading; until there is an answer, nothing new is downloaded. Global Factor Data may be used for research; whether its terms cover steering real money would have to be asked before a rule needs it. None does now ([own ideas](own_ideas_long_holds.md#the-calm-core-on-long-history), "The calm core on long history").

**Aggressive track** (same rules, its own $1,000 paper account if anything passes): open is news-catalyst gappers in small caps, with a drawdown and worst-day
limit reported alongside. Tried and failed: concentrated gap-ups, earnings mornings, QQQ momentum and breakouts at three times, selling fear, midday crashes, short trends in bitcoin and ether.

## What failed

**No category is closed.** A failure rules out the version tested, not its type, options included. Decided (2026-12-22): testing goes on everywhere until
something wins. New versions need a new idea and their own written rule, and every try counts as a trial.

**Every failed study with its result against SPY is in the [README](../README.md#everything-tested).** Here is only what those tables don't say: comparisons with the plain version, gains before costs, reasons. Numbers are Sharpe at 1x costs unless noted; SPY is 0.76 to 0.90 depending on the years.

**The reversal (champion) and its variants**
- Regime gates: 7 of 8 fail (6 lower it at normal costs, 7 at 2x), one weak lead that failed its re-test (`2026-12-18-regime-filters`).
- Bought at 09:45 instead of the open: 0.99 vs 0.54 at the open, but t 1.70 and mostly more money invested (`2026-12-19-delayed-reversal-entry`). *Measured again* on the corrected list at measured costs: 0.86 vs SPY's 1.14 on the same years (`2026-12-23-entry-0945-measured-costs`).
- Without losers that had just reported results: 0.40 vs 0.38 with them; a placebo gained as much (`2026-12-23-explained-losers`).
- Sells before buys: 0.55 vs 0.67 for the plain one (`2026-12-19-sells-first-rebalance`).
- Scaled by volatility: trading more in stress fails (`2026-12-19-vol-scaled-reversal`). Staggered: too much turnover (`2026-12-20-staggered-reversal`).
- Net of the market or the sector: no better than the plain one, t 0.16 (`2026-12-21-residual-reversal`).
- Without losers on heavy volume: 0.36 and 0.46 vs 0.65 for the plain one (`2026-12-21-volume-reversal`).
- Next to SPY: a market bet with beta 1.1, not a diversifier (`2026-12-21-reversal-overlay`).
- In mid and small caps: no signal even without costs (`2026-12-21-small-cap-reversal`).
- At the open, at measured costs: -0.30 (at the close 0.48; `2026-12-22-champion-at-the-close`).
- In cash while SPY is volatile, on the corrected list: Sharpe 0.69 vs 0.59 without (both at 4 bps a side), +0.09 averaged over 15 start dates (0.15 needed), nothing left without 2021 (`2026-12-22-volatility-gate-clean-list`).

**Models**
- 30-minute label, long-short, overlay on breakouts: keeps more at 8 bps (0.34 vs 0.10), below SPY (`2026-12-17-cost-edge`).
- Held to the close: the ranking is gone by then (`2026-12-20-close-horizon`).
- Sector-relative features: a tiny gain in ranking, none in trading (`2026-12-20-sector-relative`).
- On ETFs: under 1 bp before costs (`2026-12-21-etf-intraday`).
- 30-minute model at measured costs: earns 8.1 bps, pays 7.3 (`2026-12-22-intraday-costs`). With orders that wait at the bid: the missed orders are the winners (`2026-12-22-passive-orders`).
- 31 weak daily signals combined, mid and small caps: 4.2% a year vs 9.4% for all eligible stocks; not clearly better than models on shuffled labels (`2026-12-23-ml-small-caps`).

**Within the day and overnight**
- Opening gaps, both directions: no better than random entries (`2026-12-18-opening-gaps`). Earnings-morning gap-ups (aggressive): the same (`2026-12-22-intraday-aggressive`).
- First half hour predicts the last, only on big-move days: nothing before costs either (`2026-12-21-big-move-close`); only when option dealers are short, in the day's direction: +0.8 bps before 2 of costs, the published size is ruled out (`2026-12-23-dealer-gamma`).
- Weak nights bought for the day: +3.9 bps before 8 of costs (`2026-12-21-tug-of-war`); strong nights held overnight: +4.8 beyond the average stock (`2026-12-21-overnight-persistence`).
- Nasdaq breakouts, also at three times: closed because they lose on IWM and DIA (`2026-12-22-breakout-follow-up`) and their years are used up, not because they are only level with SPY (`2026-12-22-nasdaq-breakout`, note of 2026-12-25).
- Yesterday's weakest funds for the first half hour: +2.2 bps a day before 5.0 of costs; aggressive (the weakest at three times): lost practically everything (`2026-12-22-first-half-hour`).
- *Shelved, not run:* opening-range breakouts in "stocks in play": the quoted round trip is 11.3 to 15.7 bps, the published edge 7.9 before costs (`2026-12-23-stocks-in-play`).
- The day's ten worst large stocks from 15:30 to the close: +1.6 bps before 5.8 of costs; aggressive (the two worst): +0.7 (`2026-12-22-last-half-hour`).
- One market moves first, a related one follows late: gold, chips or bonds to related funds, giants to smaller companies and a lagging crypto stock (aggressive) lost even before costs; bitcoin falls to an inverse Nasdaq fund earned +2.2 bps a trade before 5.1 of costs, not significant (`2026-12-22-lead-lag`).

**Events and stocks over days**
- After earnings, top 100: 0.37 with 12 tickers' filings corrected (0.38 before), falsified both times (`2026-12-21-earnings-drift`).
- Five stock rules that trade often: sharp falls without a filing (+14.8 bps a trade beyond the control before costs, t 1.39) and lagging small caps (+17.8, t 1.06) are weak hints, not leads; rises on filings, filings by noon and the leveraged-fund close (aggressive) earn nothing (`2026-12-22-frequent-stock-rules`).
- Buyback announcements over five sessions: net t -0.85; the rise is on the announcement day itself (`2026-12-22-buyback-announcements`).
- Insider purchases over five sessions: the rise is over by the first close (`2026-12-22-insider-purchases`). From 09:31 to the close at real quotes: 31.7 bps before 28.3 of costs; closed (`2026-12-22-insider-real-costs`).

**Calendar, flows and market timing**
- Turn of the month, before holidays, before Fed statements: 0.32 to 0.55 vs 0.84 (`2026-12-21-calendar-effects`).
- One account switching between published calendar effects: in five other countries beyond its market exposure +3.4% (t 3.29), faded since 2007 (t 1.27; Japan and Australia not significant), nothing left in the US; at three times it fell 59%. Finished as an idea; month-end rebalancing was not part of it (`2026-12-22-combined-effects`).
- Bitcoin and ether held only while they trend up, three rules (aggressive): the four-week rule came closest (t 2.17, 2.39 needed; right sign in both periods and both coins), but fell deeper than a constant mix of equal exposure (-70% vs -61%). Undecided rather than disproved; not tracked (`2026-12-22-crypto-trend`).
- A weekly mix of stocks, Treasuries, property and gold, four rules (one aggressive, with 3x funds): paired t at most 0.80 over the whole period. The test was too weak to prove the opposite (`2026-12-22-diversified-core`).
- SPY over the night before the monthly option settlement: QQQ and IWM fail too; +14.6 bps in 2003-2021, as published. Whole period Sharpe 0.55 vs 0.68 (`2026-12-22-expiry-morning`).
- SPY, TLT and GLD bought together after a day on which all three fell: t 0.18 (`2026-12-24-joint-fall`).
- Index funds after a weak close: only market exposure (`2026-12-22-weak-close-etfs`).

**Options and combinations**
- Selling short-dated options: the market's direction, no premium (`2026-12-22-options`).
- Seven index option strategies, 2008-2025: no premium even before costs since 2014 (`2026-12-22-options-strategies`).
- Four rules held to expiry over one to five sessions: almost no premium even before costs; the put spread wins 82% of its trades and still loses (`2026-12-22-options-to-expiry`).
- Second batch: stormy put spreads and trend call spreads (aggressive) earn no more than SPY's exposure explains, straddles before Fed statements lose the spread (`2026-12-22-options-second-batch`).
- Third batch: options dear or cheap against a forecast or another fund earn nothing before costs; call spreads after a fall and calls after fear (aggressive) only what SPY's rise explains; weekend put spreads +$3.06 a trade before $6.39 of costs (`2026-12-22-options-third-batch`).
- Weekend put spreads held to expiry, to pay the spread once: nothing before costs, t 0.01; a single put +$3.37 after costs, t 0.28. Finished with end-of-day fills (`2026-12-22-weekend-spread-to-expiry`).
- The hedged skew held to expiry: nothing before costs, t -0.11; the gain is only in the first five sessions (`2026-12-22-hedged-skew-longer`).
- *Shelved, not run:* calendar and diagonal spreads, on SPY; an earlier calendar (P5 in `2026-12-22-options-strategies`) had already failed (`2026-12-22-options-term-structure`).

**Measured, not tests**
- Can cheaper trading rescue an effect that costs destroyed? No; no new test proposed (`2026-12-22-execution-rescue`).
- The champion's demotion floor when sales are counted first is in use only with `buy_after_sells`; the run itself was no better than random entries (`2026-12-24-demotion-reference`).

Looked at and dropped without a test: see [`ideas_dropped.md`](ideas_dropped.md). Among them, on 2026-12-22, closed-end funds after a sudden widening of the discount (measured round trip 34.0 bps, limit 20), dividend changes and flows of ordinary funds.

## How studies are counted, and which rules were in git first

**Count (2026-12-31): 81 finished studies**, 71 of them ideas put to a test and 10 measurements or corrections (marked "Measured" in the README).

- *One study* is one file in `docs/research_journal/`, however many rules it holds. It is finished once its results are written, so it is no longer under "Waiting" in the journal.
- *Not counted:*
  - three shelved on their costs before any run: `2026-12-22-options-term-structure`, `2026-12-23-stocks-in-play`, `2026-12-22-filing-gaps`
  - two that another study closed before any run: `2026-12-22-insider-same-day`, `2026-12-23-insider-forward`
  - one entry on five ideas dropped after counting: `2026-12-23-dropped-ideas`
  - one dropped after a failed check of its data: `2026-12-23-spac-trust-value`
  - one broken by a repair of the project's own code: `2026-12-23-model-shadows-reading`
  - one decision by arithmetic to follow no rule on new days: `2026-12-27-forward-rules`
  - the 11 feature-family ablations
  - checks that only recompute finished results; they stand in `docs/research_journal/checks/`

**Rules before results.** For 22 studies of 2026-12-22, both passes included, the first trial was logged 3 to 107 seconds after the time stated for the written rules, and no entry was in git before its results. That the rules came first rests on the project's word. Since then the entry and its script are committed before the study runs:

| Study | Commit with its rules |
|---|---|
| `2026-12-25-model-shadows-second-reading` | before its first counted day (waiting) |
| `2026-12-23-model-shadows-reading` | 39be4ef, c866a58 and 41882a8 (broken by the project's own repair) |
| `2026-12-23-spac-trust-value` | ea32bd8 (dropped without a run) |
| `2026-12-22-expiry-morning` | 43114ff |
| `2026-12-23-ml-small-caps` | 1689f20 |
| `2026-12-23-dealer-gamma` | a94f17c |
| `2026-12-22-insider-real-costs` and `2026-12-22-volatility-gate-clean-list` | b9b195e |
| `2026-12-22-last-half-hour` | 70a1014, dated amendment in b9b195e |
| `2026-12-23-explained-losers` | f568c07 |
| `2026-12-23-entry-0945-measured-costs` | bc5c144, its follow-up in 047ac46 |
| `2026-12-24-demotion-reference` | bdf7dc0 |
| `2026-12-24-joint-fall` | 1005e14 |
