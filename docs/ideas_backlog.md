# Ideas backlog

Every idea, for humans and the research agent (SPEC §10): untested, tested (~~struck through~~) and dropped without a test. **No idea here is ready for a main test.** What comes next is in the [roadmap](roadmap.md); the results of finished studies are in the [README](../README.md#everything-tested) and the [journal](journal.md).

## Contents

| Question | Section |
|---|---|
| **Is a new idea worth a test?** Start here | [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) · [map for brief trades](#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) · [how big an edge must be](#how-big-must-an-edge-be-idea-search-2026-12-22) · [how strict the check is](#how-strict-is-this-check-2026-12-25) · [which part of a published gain counts](#which-part-of-a-published-gain-we-keep-2026-12-25) · [near misses](#why-near-misses-arent-followed-on-new-days-2026-12-26) · [holds for months](#what-a-test-of-holds-for-months-would-find-2026-12-25) |
| What does trading cost? | [costs and execution](#costs-and-execution-the-open-question-for-short-term-models) · [cost map](#cost-map-what-we-charge-against-real-quotes-2026-12-24) · [funds](#what-funds-really-cost-2026-12-26) · [the champion](#what-the-champions-costs-really-are-2026-12-25) · [better trading](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26) · [near the close](#does-trading-near-the-close-bring-a-closed-idea-back-2026-12-26) |
| Ideas by topic, open and tested | [labels and models](#labels-and-models) · [features](#features-later-families-each-with-ablation) · [portfolio](#portfolio) · [events](#events-opening-scan-wf-events-scan-journal-2026-12-18-opening-gaps) · [filings and options](#filings-and-options) · [calendar, flows, funds](#calendar-flows-and-funds) · [time of day](#time-of-day) · [regime gates](#regime-gates-gated_strategy-journal-2026-12-18-regime-filters) |
| What is to be built or repaired? | [data and engineering](#data-and-engineering-open-audit-and-efficiency-review-of-2026-12-22) · [before the first real $1,000](#before-the-first-real-1000-review-of-2026-12-23) · [nine areas, with the demotion rule](#nine-areas-reviewed-what-deserves-work-and-what-doesnt-2026-12-27) · [twelve areas](#twelve-areas-looked-at-again-2026-12-28) |
| Which idea deserves a main test? | [January 2027](#which-known-effect-deserves-a-main-test-in-january-2027-2026-12-23) · [first quarter of 2027](#which-idea-deserves-a-main-test-in-the-first-quarter-of-2027-2026-12-27) |
| Searches: what was looked for, and why nothing passed | [options](#options-what-is-left-to-try-search-of-2026-12-23) · [capped loss](#strategies-with-a-capped-loss-could-one-beat-spy-clearly-2026-12-26) · [per trading style](#one-search-per-trading-style-2026-12-24) · [small account](#a-small-account-holds-of-3-days-to-3-months-2026-12-25) · [brief trades in funds](#brief-trades-in-very-liquid-funds-2026-12-25) · [184 original ideas](#original-ideas-from-days-to-years-2026-12-25) · [new kinds of data](#new-kinds-of-data-that-few-small-traders-use-2026-12-25) |
| What was dropped without a test? | [dropped by reading or counting](#looked-at-and-dropped-without-a-test-2026-12-22) · [old open items](#old-open-items-put-through-the-entry-check-2026-12-27) |

More ideas: [original ideas](own_ideas.md), [well-known approaches](known_approaches.md), [published rules](known_rules_again.md), [the map of all searches](search_map.md).

**After a study:** write it up in `docs/research_journal/<date>-<slug>.md` (hypothesis, what was tried, result, decision), also when it failed, add a line to `docs/journal.md` and a row to the README's tables, and strike the idea through here with the result and the entry's name.

## Entry check for new ideas: what could be shown (2026-12-24)
**Do this first, before any rules are written.** For a brief trade in liquid funds or large stocks start with the [map](#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate). Arithmetic on our published figures; no return was computed and no trial logged. It can stop an idea, never support one. Checked by a skeptic and two reviewers, then corrected.

**Needed** = the average gain a trade, before costs, for about an even chance in a main test bought with 10 points, the easiest of three strictness levels (SPEC §7.2). It is the larger of two figures:
- **Noise:** 2.83 standard errors plus one round trip.
- **Doubled costs:** two round trips, because the account itself must also earn money at 2x costs. The market's own rise counts there, so where the gain is measured beyond SPY or similar securities, what the market earns during the trade is taken off.

**Corrected on 2026-12-25, for every idea: need is always measured against what the account would hold instead** (SPY, or bills for a trade that is in the market only briefly), with the group's own lag added. *Held beside SPY, not in its place:* also write down gain, error and lag at the same exposure to SPY, and how much more or less than SPY the money would earn. This is information; the need stays against SPY. For up to 7 sessions a main test against `cash` measures this too, as one of its three tests; it is meant for strategies without market exposure (SPEC §7.2). For longer holds `wf backtest` refuses a main test (the gap for study scripts is no way around that, SPEC §4), and such a test would find little anyway ([figures](#what-a-test-of-holds-for-months-would-find-2026-12-25)). A comparison with similar securities may show *whether* an effect exists; it can't earn a main test alone. *Why:* an idea in closed-end funds passed this check against similar funds and would still have been expected to trail SPY ([below](#a-small-account-holds-of-3-days-to-3-months-2026-12-25)). **The main test also asks for more than always holding the same securities.** So a rule needs both: beyond its own securities, and beyond SPY or bills. That is why a rule that merely picks a strong market doesn't get through against bills.

*Earlier ideas checked against this on 2026-12-25,* by reading and arithmetic: about 95 tested rows, the 14 classes below and about 60 ideas judged by calculation; the long lists of quick rejections only by keyword. **One verdict changed,** the closed-end funds held for months, from "passes" to refused. None changed from refused to passed. That doesn't mean that all of them have a small t: a few are above 2.83 on years already looked at (for example the US month end sold at the close, calendar effects abroad, the municipal bond trend, and our own rule for Treasuries at month end, whose two periods together give about 3.1: [why it stays closed](#brief-trades-in-very-liquid-funds-2026-12-25)). They stay closed or unproven because they fail on other years or markets, not because of the yardstick. Two needs in the table went up, two ideas stay closed for another reason (Nasdaq breakouts, and the US month end traded at the open), and some conditions to reopen are stricter.

In bps a trade, options in $ a contract. *Half* = half of the best gain on record, divided by the need.

| Class | Round trip | Error (years of data) | Market meanwhile | **Needed** | Best on record | Half |
|---|---|---|---|---|---|---|
| Large stocks, 3 sessions, at 15:57 | 3.4 | 7.9 (8) | 15 *e* | **26** | 21 | 0.4 |
| Bitcoin fund, night | 4.0 *a* | 7.3 (4.7) | in the gain | **25** | 14.5 | 0.3 |
| Mid and small stocks, event day, 09:31 to close | 28.3 | 4.6 *e* (10) | 2.3 | **54** | 29.4 | 0.3 |
| 16 sector and industry funds, 1 session, at the open | 5.0 | 1.6 (10) | 5 *e* | **9.5** | 5.2 | 0.3 |
| Core funds, 15 minutes | 1.2 | 0.3 *e* (4.9) | in the gain | **2.4** | 0.9 | 0.2 |
| Large stocks, 15 minutes | 5.6 *t*, often more | 1.1 *e* (4.9) | in the gain | **11** or more | 3.7 | 0.2 |
| Large stocks, 30 minutes | 9.8 | 4.8 (4.9) | in the gain | **23** | 8.1 | 0.2 |
| Closed-end funds that fell behind similar funds, weekly | 17.7 | 5.1 *e* (9.7) | 25 *e* | about **47** *l* | none (20 assumed) | 0.2 |
| Mid and small stocks, 5 sessions after an event | 6.7 *t* | 11 (10) | 25 *e* | about **49** *l* | 14.8 | 0.2 |
| Large stocks, over night | 10.3 | 2.2 (8) | 5.7 | **17** | 6.7 | 0.2 |
| Nine core sector funds, 1 session, at the open | 2.6 | 1.0 (10) | 5 *e* | **5.5** | 1.3 | 0.1 |
| Large stocks, 15:30 to the close | 5.8 *t* | 0.95 (10) | about 0 | **12** | 1.8 | 0.1 |
| Index options, weekend spread | $6.39 | $1.18 (18) | in the gain | **$13** | $3.06 | 0.1 |
| Index options, hedged skew | $11.97 | $0.62 (18) | in the gain | **$24** | $1.20 | 0.03 |

- ***a*** = assumed. ***e*** = estimated, at least in part; for the market roughly 5 bps a session. ***t*** = charged from our cost table, not measured on these trades. ***l*** = with the group's lag behind SPY, a stand-in taken from averages of whole groups: 15 bps a week for closed-end funds, 11.5 in five sessions for mid and small companies. The other costs are measured quotes. *Error* = standard error of the average gain, mostly the published gain divided by its t.
- *Why half:* the records are the best of many tries, and published gains lose about half to 58% after the source's years and publication. A high t of the source hardly protects against that ([evidence](#which-part-of-a-published-gain-we-keep-2026-12-25)).
- *Raised on 2026-12-25 by the corrected rule:* closed-end funds from 26 to about 47, five sessions after an event from 37 to about 49 (about 58 at 15 bps of cost). Both had been measured against similar securities. For small and mid companies only the lag was added; the error is still the one against similar stocks, so 49, 58, 550 and 480 are lower limits. No verdict changes. Older needs of 35 to 47 bps further down for such trades are too low for the same reason.
- **No class reaches its need,** and none would with the whole record either, except large stocks over 3 sessions if the lower error of 5.9 holds (21 against 20).

**The rule** (our choice, not part of the main test)
1. **Find the class;** for a brief trade the map below gives the need. A new class needs its round trip (quotes of the stocks it would pick, not of the average stock) and its error: **the swing of the average of all trades opened on the same day**, divided by the square root of the number of such days (for trades that overlap, the number of separate holding periods). First guesses for the swing are in the next section.
2. **Name a source for the gain:** from after 2015, buying only, before costs. (New text for ideas judged from 2026-12-26 on; [why](#which-part-of-a-published-gain-we-keep-2026-12-25).)
   - **Keep half,** reviewed or not, whatever its t. A recent source isn't an exception: gains fade after its own years.
   - **Keep three quarters** only if the same rule had been published before the first day the source measured. *Same* = signal, side, kind of security, time of buying and holding time. Only the newer figure counts, never the old one, and only from days after the first publication. Name both papers with their dates. A back-test by someone who sells the product isn't a repeat. If in doubt, half.
   - **Write down how many of our years the source didn't use.** On shared years a main test isn't a second proof: it can't notice that a gain has ended since.
3. **First set the noise to zero.** The need is then the larger of two figures: one round trip plus the group's lag, or two round trips (less what the market earns during the trade, if the gain is measured beyond it). **If the kept gain is below that, less noise can't help:** no hedge and no larger number of names saves the idea, unless it also raises the gain or lowers the cost ([tried on 27 entries](#less-noise-instead-of-more-gain-2026-12-26)). *Round trip* = all costs of one trade, so also those of a hedge, interest and borrow fees. For figures by the year take a year's costs. If the source has already taken costs off, add them back first.
   **Below "needed":** no main test, and no backtest of a known effect or of another variant of a tested idea.
   - *An idea of our own without a source* may be explored once: one rule fixed beforehand, few trials, to measure its gain, error and cost. Write down first the gain it would need, why someone would pay that much, and which measurement without returns comes first. ([38 ranked on 2026-12-26: none is worth it now](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26).)
   - This stops an idea in this form, never its category. Write one line here with the reason and what would reopen it.
   - *Write why it is refused* (from 2026-12-26 on; older refusals aren't relabelled). Go down this list and take the first that fits. *Gain* = beyond what the account would hold instead, with the group's lag taken off:
     1. **Closed for another reason:** it or a close relative failed here, the source finds the opposite sign, we can't buy it, or we may not use the data. Name the reason. The labels below never replace it.
     2. **No figure:** no source gives an average gain that can be turned into buying only, before costs. A guess of ours is not a figure. An old figure (before 2016) is one, but write "old" next to it.
     3. **Too small:** the part we keep doesn't cover one round trip, or not the doubled costs (second point of *Needed* above). No amount of data would get it through. Say which of the two.
     4. **Can't be shown:** the part we keep covers both of these, but not 2.83 errors plus one round trip. Write down how many years would give it an even chance: (2.83 × yearly swing / (the part we keep of the yearly gain, less costs)) squared. This is no verdict on the idea: value and momentum would end here too, if we could trade them ([how strict is this check?](#how-strict-is-this-check-2026-12-25)).
   - **No label keeps an idea alive.** All four mean refused: no test, no shadow, no waiting list ([why not follow them on new days?](#why-near-misses-arent-followed-on-new-days-2026-12-26)). Only its condition to reopen counts.
   - *Several that can't be shown* aren't tested one by one. A fixed book of several independent ones may be checked as one idea: unrelated gains add up faster than their swings. But it takes many: if each truly earns 0.3 of its swing a year after costs, an even chance in the first of the main test's three parts takes about 9 unrelated ones, 52 if they move together by 0.1, and at 0.4 no number is enough. The third part takes 18 if the names are held half the time anyway. (Arithmetic; all three parts together take somewhat more.) Today at most three ideas fit the conditions that follow, and for two of them we lack data, so no such book is worth a test now ([search](#one-book-of-several-small-gains-2026-12-25)). Related rankings of the same stocks don't do this ([tried](own_ideas.md#can-several-weak-signals-together-pay-for-one-trade)). *So that it doesn't become a back door:* every member is labelled "can't be shown" and has a figure of its own from after 2015, halved (always, also if it repeats a published rule); none is closed for another reason. The members, their weights and the reason why they are unrelated are written down before the book's need is calculated. Nobody swaps a member afterwards, and a refused book isn't tried again with others. The book must pass all three parts of the main test like any other, and hold for at most 7 sessions to be tested at all.
4. *Stricter:* for an 80% chance add 0.9 errors to both figures. With 3 points use 3.26 errors instead of 2.83, with 1 point 3.62.

*Example:* a source says 30 bps in five sessions after an event in small stocks. Halved that is 15; the class needs about 49: no test.

**Limits**
- Main tests judge the account by day, not by trade. With overlapping trades, few events or idle money the real need is higher.
- Quoted spreads are what tiny orders pay, without market impact. Fees come on top: about 0.2 bps a sale, and 2 to 4 cents a day from rounding (as we read the broker's fee page, in part).
- Less noise (a hedge, more names) helps only where noise sets the need. Doubled costs set it for the 15-minute trades, the event day, the last half hour and options. A hedge also takes away the market's help, and a short side adds a second round trip; the account can't sell short.
- **Paper trading can't prove such a gain.** No gain measured here would reach t 3 as money in two years, even without costs. Rankings can: the two 15-minute ones would reach about t 4 to 7 in one year if they held up. So paper is for faults, real costs and whether a ranking survives.

**Where the figures come from** (entries in `research_journal/`)
- *Large stocks, 3 sessions:* 21 beyond the average stock at t 2.66 (`2026-12-21-small-cap-reversal`), so the error is 7.9; cost under "Regime gates" below, which also names 5.9 as the upper estimate for a retest. The average large stock didn't lag SPY in these years (7.1 against 6.4 bps a day, old list), so no lag is added; the error against SPY would be somewhat larger.
- *Bitcoin:* `2026-12-22-bitcoin-etf-nights`. *Closed-end funds:* cost under "Calendar, flows and funds"; the error comes from random baskets of funds, since 2026-12-25 beyond SPY (notes outside the repo).
- *Event day:* insider purchases, `2026-12-22-insider-real-costs`: 31.7 bps, less SPY's 2.3 in the same minutes. *Five sessions:* sharp falls without a filing, beyond similar stocks, t 1.39 (`2026-12-22-frequent-stock-rules`, with the cost it charged).
- *Funds for one session:* `2026-12-22-yesterdays-losers`, +13.0% (t 3.26) and +3.4% a year (t 1.34) beyond the funds' average and SPY, divided by 252 days. The 2.6 are our average of the nine quoted spreads there.
- *Large stocks, 15 minutes:* gain from `2026-12-17-cost-edge` (all day, priced at 2 bps; higher bars earned more a trade on few trades). The 5.6 hold from 15:30 on, about 7.5 for the volatile stocks a model picks (`2026-12-23-dropped-ideas`). At midday the table charges the most traded stocks 6 to 12 between $10 and $400 a share, 18 above.
- *30 minutes:* `2026-12-22-passive-orders`. *Core funds:* `2026-12-21-etf-intraday`, best tenth only.
- *Night:* `2026-12-21-overnight-persistence`, 10.5 less the 3.8 of SPY's own night (corrected 2026-12-25; before, 4.8 beyond the average stock); the cost is the average half-spread at 15:57 plus the one at 09:31 ("Cost map" below). *Last half hour:* `2026-12-22-last-half-hour`, gain above the average stock, error of the account.
- *Options:* `2026-12-22-options-third-batch`, `2026-12-22-options-second-batch` (after its correction for interest).

### Brief trades in liquid funds and large stocks: the first gate
For a trade that is in the market only briefly, look here first (map of 2026-12-25). It shows the **needed** gain a trade in bps, before costs, with **150 trades a year (in brackets: 50)**. Count the days on which you buy: several funds or stocks of a group bought on the same day are one case, because they move together.

| Held | SPY, QQQ, IWM | Nine sector funds | Six industry funds | Bond funds | Gold, silver, oil, miners | 18 country funds | Ten top stocks at once | One top stock |
|---|---|---|---|---|---|---|---|---|
| 30 min from 10:00 | 3.3 (5.1) | 4.2 (6.1) | 6.7 (9.7) | 4.0 (4.8) | 6.2 (8.8) | - | - | - |
| 30 min from 12:30 | 2.4 (3.5) | 3.2 (4.2) | 5.2 (6.6) | 4.0 (4.0) | 5.0 (5.7) | - | - | - |
| 30 min from 15:25 | 2.8 (4.4) | 3.7 (5.3) | 5.2 (7.1) | 4.0 (4.0) | 5.0 (5.6) | - | - | - |
| 2 hours from 10:00 | 4.9 (8.1) | 5.8 (9.1) | 9.3 (14) | 4.5 (6.5) | 8.5 (13) | - | - | - |
| 2 hours from 13:55 | 4.2 (6.9) | 4.9 (7.6) | 7.4 (11) | 4.1 (5.8) | 7.1 (10) | - | - | - |
| Night | 6.0 (11) | 7.5 (12) | 13 (20) | 6.0 (8.3) | 14 (22) | 20 (24) | 21 (23) | 22 (31) |
| Open to close | 7.1 (13) | 8.9 (15) | 16 (25) | 6.0 (8.1) | 14 (21) | 20 (20) | 21 (25) | 25 (36) |
| 1 session | 7.5 (16) | 9.3 (17) | 15 (27) | 5.5 (8.9) | 17 (28) | 15 (22) | 12 (21) | 21 (35) |
| 3 sessions | 13 (27) | 16 (29) | 26 (45) | 8.4 (14) | 34 (50) | 23 (36) | 21 (36) | 34 (60) |
| 5 sessions | 17 (35) | 21 (37) | 35 (59) | 11 (18) | 49 (68) | 31 (46) | 28 (46) | 46 (75) |

**How to use it:** a source must show **about twice** the figure, because we halve it (a third more than the figure if it repeats a rule published before). In SPY, QQQ or IWM with 150 trades a year that is about 5 to 10 bps for a trade within the day (up to two hours), 12 over night and 15 for one session. Below that: no test, by the rule above. Reaching it only means that the idea may be looked at further. If the signal comes on days after large moves, add about a quarter to the need first.

- **More cases help more than a shorter trade:** from 50 to 150 a year most needs fall by 30 to 50%, until doubled costs take over. With 12 a year one session needs 17 (bond funds) to 66 (one stock).
- **The gain must be beyond what is usual.** What a fund earns in that window anyway doesn't count.
- **Measured:** the swings. On random days since 2016 (to 2026-06-18, about 10.4 years) one random member of the group was held (25 draws a cell), and only the error was computed, never a gain. One constant exposure to SPY and long bonds is taken off, as the main test does; for a brief trade that helps little, since most of the exposure on the days in the market stays. The larger of this error and the one against always holding the group counts. *Needed* is 2.83 errors plus a round trip, or two round trips if that is more; the 2.83 already contain the safety margin of 1.10.
- **These are lower limits:** real signals pick wilder days than chance does. Measured on Europe funds, a night after a move of 0.7% or more in SPY swings about a quarter more (126 instead of 99 bps).
- **Round trips, from our measured quotes** (rounded, partly combined; the second figure if one side is at the open): SPY group 0.8; sectors 1.6 and 2.1; industries 2.6 and 5.5; stocks 3.2 and 10.3. **Assumed:** bonds 2 and 3, commodities 2.5 and 4, countries 6 and 10. Five funds of these groups are measured since, next point. *Measured again on 2026-12-26* on [60 days since 2016](#what-funds-really-cost-2026-12-26), average round trip from 10:00 on and at 09:31: SPY 0.4 and 0.4, QQQ 0.6 and 0.7, IWM 0.8 and 1.0 (group 0.6 and 0.7, so the 0.8 is on the safe side); sectors 1.7 and 2.8, or 2.2 with one side at the open; TLT 0.9 and 1.1, GLD 0.8 and 1.1, so the assumed figures for these two were too high.
- **Five funds are cheaper than their columns** (measured on the evening of 2026-12-25: full spread, 40 random days from January 2024 to June 2026). Median round trip at 15:55, in bps: EFA 1.2, VGK 1.4, EWJ 1.4, IEF 1.05, LQD 0.9; at 09:31 1.2, 1.8, 1.6, 1.05 and 0.9. That is one cent, the smallest step, on nearly every day at the close. Early in the day VGK is unsteady: median 5.3 on nine days of 2026. Used here: 1.3 for the country funds and 1.0 for the bond funds, with the open 1.6 and 1.0. Wild days are hardly in it. *Corrected on 2026-12-26 by the [longer sample](#what-funds-really-cost-2026-12-26) with 25 nervous days:* average round trip at 15:55 and at 09:31 is EFA 1.5 and 1.5, VGK 1.8 and 2.5, EWJ 2.2 and 3.0, IEF 1.0 and 1.2, LQD 0.9 and 2.2. These are averages, the figures before medians, and both EWJ and LQD are pulled up by few days: EWJ by 2016, when a share cost about $11, and both by the morning of 2020-03-23 (13 to 14 bps a side). *Since 2024* the averages at 15:55 are EFA 1.2, VGK 1.4, EWJ 1.4, as measured before. So the 1.3 for the country funds fits today and is too low over all years; their needs below rise by about 0.2 to 0.9 bps, with a side at the open by up to about 1.0 (LQD there by about 0.6). No verdict changes. **For these five, 150 a year (50) need:**

  | Held | EFA, VGK, EWJ | IEF, LQD |
  |---|---|---|
  | Night | 7.7 (13) | 3.2 (5.1) |
  | Open to close | 5.8 (9.6) | 3.1 (5.1) |
  | 1 session | 7.7 (15) | 3.7 (6.5) |
  | 3 sessions | 15 (26) | 6.3 (11) |
  | 5 sessions | 22 (34) | 8.7 (14) |

  Noise decides here now, not cost. The other funds of both groups weren't measured, so their columns stay.
- **Narrower than their column:** bond funds up to two hours are TLT only, commodities up to two hours GLD and GDX only. Stocks are the part of the 50 most traded that isn't reserved, about 25 a day. A dash: no minute prices stored.
- *Against the table of classes above:* those rows rest on tested rules, most of which trade every day or many names at once, so their needs can be lower than here.

What was looked at with this map, and why nothing is tested: [brief trades in very liquid funds](#brief-trades-in-very-liquid-funds-2026-12-25).

### How strict is this check? (2026-12-25)
Asked after a night in which none of 184 ideas passed: is the check too strict? Made-up data, our published noise figures and published t-values; no return of ours was looked at. **Its numbers stay, except the part kept of a repeated rule (point 2 above, changed the same night). But it is made to keep weak proofs out, not to find every good idea.**

**How often it finds a true gain.** For ideas with a published source of ten years, halved. *True gain* = what the idea earns beyond SPY today, a year, after costs. *Swing* = how much that difference moves in a year. *Assumed:* 10.45 years of our own data, costs of 0.5% a year, and only sources with a t above 1.96 get published. *Faded* = the source measured the gain in better times, 1.76 times today's (from the 26% and 58% below). *Not faded* = the source is as recent as our rule asks, and the gain is the same today.

| Swing | True gain | The check lets it through, faded | The check lets it through, not faded | A main test alone would find it, **at most** |
|---|---|---|---|---|
| 5% | 2% | 0% | 0% | 6% |
| 5% | 4% | 12% | 0.1% | 40% |
| 5% | 6% | 86% | 2% | 85% |
| 5% | 10% | 100% | 68% | 100% |
| 10% | 2% | 0% | 0% | 2% |
| 10% | 4% | 0.1% | 0% | 6% |
| 10% | 6% | 1.3% | 0% | 19% |
| 10% | 10% | 50% | 0.6% | 66% |
| 15% | 2% | 0% | 0% | 1% |
| 15% | 4% | 0% | 0% | 3% |
| 15% | 6% | 0.1% | 0% | 6% |
| 15% | 10% | 3% | 0% | 25% |

- **What a source must show:** a gain of about 1.75 times its yearly swing, plus costs. In ten years that is a t of about 5.9 at a swing of 10%. Hence the fourth column: if the gain never fades, halving is too strict. From outside we can't tell such a source from one about to fade, so half stays. Only a rule measured again after its publication keeps three quarters: a true 10% at a swing of 10% then gets through in 31% of cases instead of 0.6%, and a t of about 3.9 is enough.
- **The last column is an upper limit** for a main test against SPY. One simple test was simulated; the real one asks three questions, and the worst answer counts (SPEC §7.2). For holds of more than seven sessions `wf backtest` refuses a main test; only a study script without a strategy config can run one, and its pass can't lead to a promotion (SPEC §4; [what it would find](#what-a-test-of-holds-for-months-would-find-2026-12-25)).
- **One after the other** they find at most the smaller of the two figures. If source and test use different years, it is their product (50% and 66% give 33%). If they use the same years, nearly everything that gets through the check also passes, by luck too.
- **What that zero means:** nothing large and well documented was on the list. Where the difference to SPY swings by 10% a year or more, it says almost nothing about gains of 2 to 5% a year: ten good ideas of 4% would still have given zero in about 99% of cases. At a swing of 5% it depends on the source: ten good ideas of 4% would have given zero in about 27% of cases if their gains had faded, in about 99% if not. And many of the 184 have no published figure at all, only our guess. **What was missing was mostly evidence.**
- **For small gains, most of it lies in ten years of data:** without the check, a main test would still find the 4% at a swing of 10% in 6% of cases at most. For large gains the check itself is the stricter part (10% a year at a swing of 10%: 0.6 to 50% against 66%).
- **Worthless ideas hardly get through,** with one exception: effects that were once very strong and are gone. One that earned twice its swing a year and earns nothing today gets through in 56 to 82% of cases (sources of 10 and 25 years). The main test then has to stop it, which works only on years the source didn't use.

**Known effects would have failed too:**

| Effect, in the paper of its day | t | Share of the need (1.0 passes) |
|---|---|---|
| Stocks against bills, 1963 to 1991 | 1.76 | 0.19 |
| Value, 1963 to 1991 | 2.91 | 0.31 |
| Momentum, 1965 to 1989 | 3.07 | 0.35 |
| Trend in 58 futures, 1985 to 2009 | 7.99 | 0.91 |

Costs are left out, which flatters all four, and **the last three also sell short, which our account can't.** So "refused" can't mean "bad". An effect as strong as value or momentum in those papers needs about 21 to 27 years for an even chance in a test, stocks against bills about 74. We hold SPY because of a century of data and a reason why it should pay, not because of a test of ours. Proof in ten years is what we ask of something that is to *replace* it. *Sources, tables read:* [value and the market](https://people.hec.edu/rosu/wp-content/uploads/sites/43/2023/09/Fama-French-Common-risk-factors-1993.pdf), [trend](https://fairmodel.econ.yale.edu/ec439/jpde.pdf); momentum from Jegadeesh and Titman, 1993 (scan).

**Which refused ideas would pass under looser rules** (shares rounded):

| Looser rule | Of the 184 | Refused earlier |
|---|---|---|
| No halving | The quiet book (1.1); volatility funds near the close (1.3 to 1.5, but its own paper calls the profit competed away) | European funds after their home close (1.2 to 1.6; before their days were counted, 1.9); closed-end funds behind their group (1.7) *g*; ~~Treasuries at month end (1.25)~~ (corrected 2026-12-26: 0.95, so not even this way) *z*; the book of our weak rankings (1.1); large stocks after three weak sessions, if the lower error holds (1.05); index funds buying new listings on day five (1.3 to 1.5) *n*; limited-loss straddles on IWM, at the upper end of a guess (0.8 to 1.4) |
| Keep three quarters for every source, not only for repeats | Volatility funds, just (about 1.0) | European funds, only at the higher count of days (0.9 to 1.2; before, 1.4); closed-end funds behind their group (1.3) *g*; new listings on day five, just (1.0 to 1.1) *n*; the book of our weak rankings, if the lower error holds (1.0); the straddles on IWM, only at the very top of the guess (0.6 to 1.05) |
| A 10% chance in the test is enough | The quiet book, just at the line | European funds; ~~Treasuries at month end~~ (corrected 2026-12-26: about 6%, not 13%) *z*; closed-end funds behind their group *g*; new listings on day five *n*; the book of our weak rankings, if the lower error holds. Not volatility funds: half their gain is less than two round trips |
| Sources from before 2016 count, halved | None | None. European funds would need about 52 days a year; counted are 21 to 33 |

*g* = only if that group had kept up with SPY. It trailed far behind; with that lag it passes nowhere here.
*n* = only if the whole published gain were ours. It is measured against other new listings, not SPY, and includes a night before we could buy. The need is the one with smaller positions in wild listings.
*z* = the published 25 bps belong to a note that moves more than IEF; about 19 are left for IEF ([correction](#brief-trades-in-very-liquid-funds-2026-12-25)).

**Why we don't loosen it:**
- These are the ideas we already called "nearest". A line moved now would be moved for them. The one change made, three quarters for a repeat, lets none of them through ([below](#which-part-of-a-published-gain-we-keep-2026-12-25)).
- Half is about right for a first source. Published gains were 26% lower outside the source's own years and 58% lower after publication ([McLean and Pontiff](https://www.gwern.net/doc/economics/2016-mclean.pdf)), and short sources are mostly noise: in a cautious made-up world 26 to 57% of a ten-year figure was real even in its own years.
- A recent source and our test often use the same years. A lucky source then confirms itself: 9% of worthless published ideas would reach t 2.83 on the same years, 0.2% on fresh ones.
- Every main test uses up its years, for related ideas too.

**Limits of this simulation**
- *Something held beside SPY that moves little with it* is judged more harshly here than by a main test against `cash`. Example: 0.3 of SPY's moves, own swing 5%, 4% a year beyond that exposure. Against SPY a test finds it in 0.1% of cases, at the same exposure in 40%. We accept that, because such an idea alone would earn less than SPY.
- The made-up world is simple: normal swings, one steady gain, each idea alone. Real gains come and go, which makes everything harder to show.
- The 26% and 58% are averages of 97 published effects that buy and sell short; for buying only there is no such figure. How many ideas are real at all is assumed; nobody knows.
- The table holds for ideas with a published figure. An idea of our own without one can't pass the check; it may only be explored once (point 2 of "The rule" asks for a source).
- Earlier refusals were searched by keyword, not all read again, so one more could belong in the last table.
- The scripts are outside the repo.

### Which part of a published gain we keep (2026-12-25)
Half, or three quarters for a rule that was measured again after its publication (point 2 of "The rule"). This replaces the old exception, which kept the whole gain if it was "measured on days nobody chose from". **The exception keeps less now** (three quarters instead of all), and its condition can be checked: two named papers and their dates. No waiting or running study used the old one. Reading and made-up data; no return of ours was looked at.

**What the sources measured**

| Source | What is left |
|---|---|
| [97 effects](https://www.gwern.net/doc/economics/2016-mclean.pdf) | 26% less after the source's years, 58% less after publication. Larger gains lose more |
| [Published against data-mined effects](https://arxiv.org/pdf/2212.10317) | About half after the source's years, reviewed or not |
| [72 effects](https://arxiv.org/pdf/2105.01380) | The Sharpe falls by about half after publication; the t says little about how much |
| [Effects in many countries](https://research-api.cbs.dk/ws/portalfiles/portal/95651880/theis_ingerslev_jensen_et_al_is_there_a_replication_crisis_in_finance_publishersversion.pdf) | 47% less after the source's years (0.49 to 0.26% a month) |
| [Luck in published effects](https://www.federalreserve.gov/econres/feds/files/2018033pap.pdf) | Luck alone explains about 12% of a gain; most of the fall comes from elsewhere |

**How far to trust this**
- All of it is for effects that buy *and* sell short, mostly from before 2015, and before costs. We found no such figure for buying only, for trades of days or hours, or for sources after 2015 alone.
- **Three quarters is derived, not measured.** It leans on the 26% lost after the source's years but before publication, and on an estimate of luck. We found no study of what a repeated rule loses afterwards, and a repeat can still fade. If most ideas are worthless, three quarters is too kind.
- The 31% and 0.6% are for the check alone, one swing (10% a year) and a gain that never fades. With one simple test on fresh years behind it, it is 20% and 0.4%.
- *The price:* a dead effect that was once strong gets in more easily if it was repeated. One that earned its yearly swing: 26% instead of 0.4%; one and a half times: 80% instead of 13%. The main test must then stop it, and can do so only on years the source didn't use. A source from after 2015 mostly shares its years with our data, so this will be the usual case, not the rare one.
- *Only a summary read, not used for the shares:* [banks' back-tested products](https://www.cxoadvisory.com/big-ideas/live-performance-of-alternative-beta-products/), whose Sharpe fell from 1.20 to 0.31 once they were live.

**No idea known to us passes because of the change** (searched by keyword, not every entry read again). *Share* = with three quarters, if they were allowed them:

| Near idea | Share | Why it doesn't count as a repeat |
|---|---|---|
| Closed-end funds behind their group | 1.3, only if the group had kept up with SPY | The nearest case. Buying cheap funds is an old published idea, but the UK source uses another signal, and the group trailed SPY |
| European funds after their home close | 0.9 to 1.2 | The source ends in 2004; no repeat of this rule found. The nearest one uses another signal and shows only 5 to 8 bps a case after 2013 ([details](#brief-trades-in-very-liquid-funds-2026-12-25)) |
| Volatility funds near the close | about 1.0 | First source (2010 to 2017) |
| New listings on day five | 1.0 to 1.1 | First source, and only a summary was read |
| Treasuries at month end | 0.71 (corrected 2026-12-26; before, 0.94) | An earlier rule, but our own years are used up and other countries don't confirm it |
| Straddles on IWM | up to 1.05 | No published figure of their own |
| The book of our weak rankings | up to 1.0 | No published figure of its own |
| The quiet book | 0.8 | A back-test by the index's seller |

**The temptation:** to call a similar older paper "the same rule". That is why both papers must be named, and why doubt means half. *Searched the same night:* over 90 known rules, 24 of them repeats by their dates, 17 by our rule (7 come from sellers of such strategies); none passes ([list](known_rules_again.md)). The nearest is QQQ after a weak close (share 0.8, picked afterwards, and our own test failed). Another broad search for repeats isn't planned.

### Why near misses aren't followed on new days (2026-12-26)
**Decision: "no shadow, no waiting list" stays.** Nobody has seen new days, so they are the cleanest proof. But they come slowly: with the swings of recent years none of our near misses would give a clear answer (an 80% chance of seeing a true gain) within two years, even if its whole published gain is true.

**Formula only, no return of ours was looked at.** *Months* = until a true gain shows with a chance of 50 / 80%, if one idea is followed alone (one-sided 5%, a far easier bar than a main test).

| Near miss | If the whole published gain is true | If half is true |
|---|---|---|
| Last half hour, single stocks: buy losers, sell winners | 12 / 27 | 48 / 110 |
| European funds after their home close, 40 cases a year | 12 / 28 | 48 / 111 |
| The same with the 21 to 33 cases we counted | 16 to 27 / 36 to 62 | 63 to 109 / 144 to 249 |
| Volatility funds near the close | 17 / 38 | 206 / 471 (at today's estimate, less than half) |
| Treasuries (IEF), last three days of the month (corrected 2026-12-26; before, 24 / 56 and 97 / 223) | 42 / 96 | 169 / 385 |
| New listings, day 2 to 5 | 22 / 51 | 90 / 205 |
| QQQ after a weak close (the best of three US funds, picked afterwards) | 32 / 74 | 128 / 292 |

- **Mostly lower limits.** The swings come from our own error tables or are worked back from published t-values; the one for volatility funds is a guess. The formula assumes normal swings, a steady gain and no costs.
- *One exception:* the first row uses the swing of 2023 to 2026 (about 29 bps a day). In 2016 to 2019 it was about 13. If days were that calm again, 5 months would do for the whole gain and 21 for half of it (80%). It would still be below its costs.
- **Several at once take longer,** because each needs a higher bar: with six, 45 instead of 27 months for the first row at 80%. In made-up results for six ideas at least one passed within a year in 8 to 9% of cases if one in five earns half its claim, and in 5% if none earns anything. A pass would tell us almost nothing.
- **Many cases a day don't help either.** The first row earns 3.05 bps before 3.2 of costs, and part of it comes from selling short. A yes couldn't be traded.
- **A no is worth little:** these ideas are refused already.
- **Waiting costs little.** Past prices and quotes of stocks and funds can normally be fetched later ([limits](research_journal/2026-12-27-forward-rules.md)). Of what can't be, we already keep each evening the part that has a question waiting: Alpaca's asset flags (the count of March 2027 in [the search map](search_map.md#look-again-when)).
- **Five years don't change this** (2026-12-27, same formula). If half of the gain is true, the first two rows show it in 57% of cases, European funds with the cases we counted in 34 to 48%; at the main test's bar 16% and 5 to 11%. Looking in between makes it worse: a useless rule read every month reaches the easy bar at some point in about 29% of cases instead of 5%.

**The planned forward test stays the only one:** [one calculation with two frozen models](research_journal/2026-12-25-model-shadows-second-reading.md) on 2028-01-10. The 15-minute model ranks about 100 stocks 25 times a day, so a year is enough: it passes in about 81% of cases if half its strength is left. That is about ranking before costs, not about money. The running shadows only collect evidence; their results are visible every evening.

**When an exception could be made** (stricter since 2026-12-27). Both must hold for the part we keep of the published gain:
1. before costs, it covers two round trips, and
2. in a year, **after all our real costs**, what is left of it is at least **2.2 times** its yearly swing. *Real costs* = what our tests charge or what we measured, whichever is higher, borrowing included. This gives about 84% within three years (756 sessions) at the noise bar of a main test for 10 points (the first of its three parts); 80% takes 2.12.

*Before 2026-12-27:* 1.8 times, before costs. Many small bets on large stocks met that in their kindest case (2.0), though after costs they have at most 1.36. The rule only got stricter: whatever passes now would have passed before. [Reasons, and what else must hold](research_journal/2026-12-27-forward-rules.md).

None comes near. Of the near misses above that cover two round trips the best has about 0.8, before costs (European funds at 40 cases a year; 0.55 to 0.7 at the cases we counted). With enough past data an idea that meets the exception would pass the noise part of the entry check anyway: about 1.7 unused years are enough ((2.83 / 2.2)², costs already off). So the exception matters only where the past is shorter or used up. It would allow one reading with rules fixed beforehand, no order and no promotion.

**To be solved before any exception:** our research cutoff moves along, six months behind today. From July 2027 ordinary studies see the days of January 2027. "Nobody looks before the reading" would then need a ban on related studies until the reading is done.

### Less noise instead of more gain (2026-12-26)
**Question:** does a near miss pass if the same gain comes with less noise? **No.** Of 27 entries held up to 20 sessions (European funds count twice, with an old and a newer figure), the part we keep doesn't cover two round trips in 14. That includes all entries held within the day. No cut in noise saves these, with three reservations:
- *28 country funds and the Bitcoin fund* rest on assumed costs (6 and 4 bps). At the 1.3 bps measured for three large country funds the first would cover two round trips easily. It would still be refused: our country rules showed nothing.
- *European funds with the newer figure* (2.5 against 2.6) miss only because the usual daily rise isn't counted. Their noise is far too large anyway.
- *Mid and small companies after an event* cover one round trip. They fail because their group lags behind SPY.

For the other 13 the noise can't be cut enough, or the gain goes with it. Two reach their need only on the kindest assumptions, and both are refused for another reason (European funds and QQQ, below). Published figures, formula and our stored noise figures only; no return of ours was computed. The measures were written down before the sums.

| Measure | Noise falls by | Price, and what happens to the gain |
|---|---|---|
| Sell SPY short against the trade | European funds: 6 to 27% in the source, about 39% at the kindest | A second round trip of 0.8 bps (SPY alone about 0.4, measured since); from $2,000, whole shares; switched off here. The gain mostly survives in European funds, not in trades of SPY or QQQ |
| Buy an inverse fund instead | The same | About 2.3 bps, any account size, but about half the money sits in it |
| Take the sector out too | 11% more (large stocks) | A second round trip of about 1.6 bps; gain unknown |
| Puts on the index | The same or less | One contract covers tens of thousands of dollars: not possible up to $10,000 |
| 30 names instead of 10 | 39% | About a third of the gain goes too |
| Shorter window (Treasuries, last day instead of three) | 42% | 44% of the gain goes too |
| Smaller positions when it is wild | 10 to 30% | Unknown |
| Leave out wild days | 20 to 25% (European funds) | There the wild day *is* the signal |
| Pairs of nearly equal funds | Most of it | Two round trips, and hardly any gain to protect |

- **It doesn't help rules that are always invested:** the main test already takes a constant share of SPY and long bonds off.
- **The nearest: European funds after their home close, with SPY sold short.** In the [source](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2005-Milan/papers/237-simon_paper.pdf) (table 6 read, 1998 to 2004) the gain survives the hedge: 34 instead of 37 bps on average, half is 17. With 33 cases a year the share of the need rises from 0.77 to 0.84 with the source's own cut in noise (about 21%), and to 1.06 with the kindest (39%). With 21 cases it is 0.66 to 0.83.
- **1.06 is above 1, and it is still refused,** by the first reason on [our list](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), "closed for another reason": a close relative failed here (our Asian version earned about 1.2 bps), and selling short is switched off. Two more doubts:
  1. The figure ends in 2004. A near relative earned only 5 to 8 bps after 2013, about 3 of them the usual daily rise.
  2. The 1.06 rests on a correlation of 0.79 between European funds and SPY that we know only from a search extract, without how it was measured.
- **QQQ after a weak close, with SPY sold short:** 1.24 if its whole gain survived the hedge, but about 0.6 is likelier: SPY rises after weak closes too, so about half of the gain goes. Refused for the same reason: our own test of the rule failed (`2026-12-22-weak-close-etfs`).
- *To reopen European funds:* selling short allowed, and a figure from after 2015 for the *hedged* purchase of about 32 to 40 bps with 33 cases a year, 41 to 52 with 21. Without a hedge it stays 48 and 62.
- *Kind to the ideas:* the noise cuts come mostly from random picks, are treated as independent, and the best measure was chosen for each idea afterwards.

### What a test of holds for months would find (2026-12-25)
**Made-up data only:** 150 shares in ten industries, 30 held, a sixth of the book renewed every month and held 126 sessions, about ten years. 1,000 samples a cell, judged by the three parts of today's main test at 10 points. *Gain* = what the account truly earns a year beyond SPY, after costs. *Swing* = how much that difference moves in a year.

| Swing beside SPY | Gain of 2% | 4% | 6% | 10% |
|---|---|---|---|---|
| 5% (about 100 large companies, industries balanced) | 3% | 35% | 81% | 100% |
| 10% | 1% | 3% | 13% | 61% |
| 15% | 0% | 1% | 3% | 20% |

- **The sum before any such idea:** needed gain = about 0.9 times the yearly swing beside SPY, over ten years, after costs. Compare it with the part we keep of a published gain.
- **Nothing we know passes it.** The best published figure in our documents that reaches to the present is 2.3% a year at a swing of 8.6%: about 1 to 2%.
- **Shorter holds don't help:** 21 or 63 sessions give 3 to 4%, 14 to 16% and 61 to 62% for 4, 6 and 10% at a swing of 10%. More years do: 24 instead of ten give 13 and 47% for 4 and 6% (500 samples), but our prices of single stocks start in 2016.
- **The test itself is honest** as long as the shares are listed for most of the ten years: worthless rules passed in at most 0.6% of cases, where 0.5% was paid for. With listings of one to four years, all of a kind that beats SPY by 6% a year, it was 1.0% (1,300 samples, a separate check).
- **Few entry days make it harder:** with entries only twice a year a true 10% at a swing of 10% is found in 49% of cases instead of about 60, and the real test then can't pass at all, because it asks for at least 30 entry days.
- *Too kind:* the gain is the same every year. Real ones come and go. The invented shares are our judgement.
- **So the wider build waits** for an idea that passes the sum ([roadmap](roadmap.md#builds-that-would-open-new-tests)). Holds for months stay open as a category. The scripts are outside the repo.

## How big must an edge be? (idea search, 2026-12-22)
**Use the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) above first:** it has mostly measured costs and the rule on doubled costs, which this older table leaves out. This one still helps for shapes of trades that are missing there.

**Planning figures, not measurements:** mostly assumed volatilities, independent bets, 10.5 years of data and a one-sided t of 3.26, what a main test bought with 3 points needs (3.62 with 1 point, 2.83 with 10; `docs/progress_archive.md`, "Main tests").
The table holds for a main test against `cash` (SPEC §7.2), and the edge must be beyond what the trade's exposure to SPY earns. Judged against SPY, a rule that is often out of the market needs far more: the first and the sixth row then pass under 1% of the time.
*Assumed, in the table's order (volatility of one bet, basket where several; round trip):* 1.0%, 2 bps; 0.54%, 7; 0.95%, 7; 1.1%, 2; 2.0%, 14; 2.0%, 4; 6%, 14.

| Shape of the trade | Edge needed per trade, before costs (round trip included) |
|---|---|
| One core fund, every day | 8 bps |
| 20 large caps, every day | 10 bps |
| 5 large caps, every day | 13 bps |
| One fund, 3 one-day events a month | 20 bps |
| 5 mid caps, weekly | 42 bps |
| One fund trade a month, five sessions | 62 bps (43 with data from 2003) |
| 100 single-stock events a year, five sessions | 74 bps |

- An edge of this size passes half the time; for 80% it takes about a quarter more *after* costs. With half the needed edge after costs, it takes four times the history.
- **For holds of days, noise sets the bar, not cost.** Prefer trades with little noise, such as an instrument against its own published value.
- The search found no idea that clears the bar. The nearest miss, closed-end funds after a sudden widening of the discount, was dropped the same day: too expensive to trade ("Calendar, flows and funds"). The rejected ones are under ["Looked at and dropped without a test"](#looked-at-and-dropped-without-a-test-2026-12-22).
- **For a main test** (calculated 2026-12-22, no returns looked at): no present lead has more than a few percent chance of passing within five years, and a fixed combination of them is at best twice as good. So set part of the history aside *before* looking at a new idea.
  Pay 10 points as long as points aren't scarce, never just to use them up (roadmap, "Next", 9).

**Which data are still unseen?** (2026-12-22, from reading and counts only)
- *Practically used up:* large caps, funds, options on SPY, QQQ and IWM.
- *Untouched, for these kinds of rules,* in mid and small caps (ranks 101 to 1500, 2016-04 to 2026-06, dead names included): insider **sales**, routine 10-K and 10-Q filings and notices of late filing, 13G filings, overnight against day, rankings by volatility or liquidity.
  The last two are no longer unseen on the open half of the companies since 2026-12-23: a model used them as inputs, though no result by single input was made (journal 2026-12-23-ml-small-caps). On the reserved half they still are. Insider purchases, results and past returns were inputs too, but had been studied before.
  A screening found no idea worth using it for, so **it stays closed** ("Mid and small caps, screening", [below](#looked-at-and-dropped-without-a-test-2026-12-22)).
- *Older US prices with the dead companies:* no free source found. Tiingo's list lacks Lehman and Bear Stearns; B3 (Brazil) forbids automated collection.
- *The company reserve* (decided by the owner on 2026-12-22, in force since 2026-12-23): half of the companies ranked 101 to 1500 are kept for main tests, by a fixed hash of their SEC company number (SPEC §9.4; `docs/progress_archive.md`, "The company reserve").
  It costs power (a true Sharpe of 1.0 passes 64% of the time on all companies, 29 to 50% on half) and protects nothing market-wide.
- **Longer histories for short-horizon rules** (2026-12-23; reading and arithmetic, no returns looked at): no study, nothing bought. A main test can't start before 2002-07-31, so 60 years of data only help to explore; the real gain is 24 years instead of 10.5 (a true Sharpe of 0.5 passes 35% instead of 11% of the time at 10 points, 0.7 passes 72% instead of 29%; approximation).
  - *Ideas (chance, a judgement):* index reversal over 1 to 5 days (1 to 3%; published Sharpe 0.67 before costs to 2016, Baltussen, van Bekkum and Da; nothing in our close relative since). SPY in even weeks after Fed meetings (under 1%; +11.5 bps a day in 1994-2016, -12.0 in 2017-2021 according to the Federal Reserve working paper FEDS 2026-023, table 5; the later audit couldn't confirm these two figures). Treasuries after a rising month (2 to 4%; about $10 to $15 a year on $1,000, holds a month). Industry momentum: about zero since 2000.
  - *For slower rules* (index timing, stock and bond mixes, industries, calm stocks), looked at on 2026-12-25: no help either, by arithmetic ([why](known_approaches.md#would-a-much-longer-history-help)).
  - *Terms, as we read them (extracts, not whole contracts):* French allows use "as academics would, to produce summary statistics, charts, and figures"; trading models aren't mentioned, so ask before any new download. Federal Reserve data are public domain, but the ready-made H.15 download packages end 2027-03-31 (XML files stay). AQR restricts copying. Yahoo forbids automated collection and building a database. global-q, Pinnacle, Stooq and Tiingo: unclear.
  - *Paid, with dead tickers:* Norgate Platinum, from 1990, $346.50 for six months; allows own trading models, but content must be deleted at the end and AI through a personal account is forbidden. EODHD, $199 a year; private storage allowed, start of the dead tickers unknown.
  - *To reopen:* published evidence from after 2010, after costs, of a Sharpe of at least 0.5 beyond stock and bond exposure, holds of at most 7 days, long only, in cheap funds or large stocks.
- **Paid data, all gaps looked at again** (2026-12-24): buy nothing now. No source found lets one of our named ideas be shown within two years at a gain we have reason to expect. Prices and terms as a tool quoted the pages, not whole contracts; read them in full before buying.
  - [Sharadar](https://www.sharadar.com/pricing): daily prices with dead companies, $299 a year for the full history of prices ($499 with fundamentals and investor data), from about 1998 (search summary). Personal use only; the downloaded data may be kept after a paid year. A hosted AI service may see only short extracts. First choice if a named rule ever needs older years.
  - [ThetaData](https://www.thetadata.net/pricing): past option quotes, from $80 a month (10 years); the $40 plan (6 years) lists no quotes. All data must be deleted within 30 days of the end, so results couldn't be reproduced later.
  - [Massive](https://massive.com/docs/rest/stocks/corporate-actions/dividends) (formerly Polygon): has the day on which a dividend was announced, which we don't store. No time of day, and nothing says it is stored as first published. Also to be deleted within 30 days.
  - Share lending: reporting of share loans starts on [2028-09-28](https://www.finra.org/filing-reporting/slate), public data from 2029-03-29 (search summary). Nothing to wait for.

## Costs and execution (the open question for short-term models)
- ~~Guard for main tests against `cash`~~: deployed 2026-12-23, 00:22 ET. Bill interest and exposure to long Treasury bonds no longer count as gain (SPEC §7.2). The premiums of short bonds, credit and any other fund that is just held: closed by a third test, beating always holding the same positions (built 2026-12-23). Left to the audit: rules whose look-back plus holding time is more than a year, or that wait for a price; trades within a day, and the positions that study scripts hand in. Timing a single fund that is held half the time or more can hardly pass now, so such ideas are at best leads.
- ~~Rescue a finished study by trading it more cheaply~~ (passive orders, auctions, fewer trades, longer holds): closed 2026-12-22 by a desk study (journal 2026-12-22-execution-rescue). Measured price improvement of our own small live orders, clearly
  better than 44% of the spread, could perhaps reopen the 15-minute model (insider purchases were closed at real quotes on 2026-12-23). The 30-minute model and the strong nights fail even with free trading, and the weakest funds have faded since 2022. For new ideas: ask for an edge before costs of at least three times the round trip before running.
- **Forward evidence** (2026-12-23; reading and arithmetic; [with figures since 2026-12-26](#why-near-misses-arent-followed-on-new-days-2026-12-26)): no extra paper sleeve and no nightly recorder. Filing times and SIP quotes of past days can be fetched later, so a rule committed today and run once later gives the same evidence. No present lead can be shown to earn money after costs within 24 months; the insider rise before costs could have been, but that look is closed unread, because the rise doesn't pay (journal 2026-12-23-insider-forward). The two model shadows have one fixed reading (2026-12-23-model-shadows-reading).
  - *Paper fills* teach operations (rejections, halts, late jobs), not prices: Alpaca simulates them from the quote.
- **Patient orders for closed leads, asked again** (2026-12-23; reading and arithmetic, no returns, no new quotes): still no. At the main test's bar (t 3.26) insider purchases from open to close could pay about 12 bps a round trip (about 10 by the "go" rule of `insider-real-costs`), against 15 to 25 expected; waiting at the bid kept only 13 to 40% of the entry's half-spread in our one measurement (+1.8 bps, SE 2.0).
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
  at 6-8 bps costs, less at 2-4.) Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).
- Ensemble the 15- and 30-minute predictions (agree-to-trade, or averaged): the 15-minute model is
  better calibrated up to ~12 bps predicted and breaks above it; the 30-minute one is monotone in the
  tail but realizes only ~30-45% of its prediction (journal 2026-12-17-cost-edge).
  ~~Averaged (one model on a half-15m / half-30m scaled-exit label)~~: falsified 2026-12-20 (journal
  2026-12-20-scaled-exit-label): Sharpe 0.08 / 0.02 at 1x / 2x vs the 30-minute model's 0.34 / 0.24, 18
  trades; averaging shrinks the tail. ~~Agree-to-trade~~: not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~Cap or drop the extreme tail of predictions (predicted gross > 12 bps, or < -8 bps)~~: those rows
  reverse (15-minute model: realized -8 / +12 bps). Must be chosen inside the training windows. Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).

## Cost map: what we charge against real quotes (2026-12-24)
A measurement without returns, on the stored quote samples up to the research cutoff; rules written down before any spread was compared. An auditor recomputed the figures. The script's hash was taken after the run, not before. It is not a finished study and has no journal entry.

| Half-spread a side, average | Real | Charged by the daily table |
|---|---|---|
| Top 100 at 09:31 | 8.7 bps | 27 bps |
| Top 100 at 15:57 | 1.6 bps | 6 bps |

- **The daily table is a deliberate reserve,** not a mistake: it takes the 75th percentile and rounds up. Most of this was known from `2026-12-21-small-cap-costs` and `2026-12-22-opening-auction-cost`.
- **The flat 4 bps are too low for smaller stocks** (the real average at midday was 8.5 bps a side at $10M a day and more, on about 160 stock-days, and far more below that) and too high for core funds (about 0.6, but only six days; [measured again on 60 days](#what-funds-really-cost-2026-12-26): 0.65 from 10:00 on, 1.0 at 09:31, average of the 15). No config on mid or small stocks uses them. They are also too low for the top 100 at the open: 8.7 at 09:31, 8.9 at the champion's fill moments of an earlier backtest. The champion, its replay, its reference and most of its variants use them ([below](#what-the-champions-costs-really-are-2026-12-25)).
- **New:** in the top 100 volatility matters. Calm stocks cost about a third of what the intraday table charges, volatile ones all of it. In smaller stocks this failed its check.
- **Missing:** market impact. Quotes only show what a tiny order pays, and nothing about auction fills.
- **No verdict changes.** Ten finished studies charged clearly too much at their main fills. The closest, the overlay before Fed statements (`2026-12-21-calendar-effects`), would nominally reach t 2.04 against 2. That is the best of three, and 1.88 at 1 bp a side, so it stays closed.
- **Not a reason to rerun anything:** no finished study is run again at lower costs, and no config may charge less than the tables or defaults because of this map. New studies use the costs in force. For run configs the code now enforces this (built 2026-12-24, running from version c2de7bd on; SPEC §3.3, with the exceptions and with what it can't check, such as costs that a study script calculates itself).

### What funds really cost (2026-12-26)
**Nothing is decided. Today's 4 bps a side stay for every fund until the owner answers the [question](roadmap.md#needs-a-human-decision).** No idea is waiting for it.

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
- **On the crash mornings the 15 core funds cost 9 to 11 bps a side at 09:31,** more than twice the 4 we charge. Quotes show what a tiny order pays, not delay.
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

**Fault with a repair merged on 2026-12-26 (PR #130), not deployed: the holdout key contains the costs.** The key that gives each candidate one look (`candidate_key` in `walkforward/research/evaluator.py`) also covers its own and the system's costs, so the same idea with another cost would have got a second look. Nobody used that: on 2026-12-26 the registry held no look at all, and none of its 382 runs reached into the holdout. The key stays; a second check by family of strategies now stands behind it ([SPEC](SPEC.md) §9.4). So with it an approved lower cost buys no second look. Until it is installed a person must refuse one.

### What the champion's costs really are (2026-12-25)
The other documents point here. Checked in the code; no new backtest.

- **Charged: a flat 4 bps a side** (`half_spread_bps` in `configs/system.yaml`), 8 at "2x costs". It applies to the champion's backtest and most of its variants, its replay every evening, and its demotion reference, today's and the one that would come with the switch (2027-01-16, open). Exceptions name a cost table, such as `champion_close` and the clean 09:45 study.
- **Measured just after the open: about 9 to 11 bps a side.**

| Cost of the spread a side, top 100 | Mean |
|---|---|
| 09:31, sample of the cost map | 8.7 bps |
| 09:31, 1,135 fill moments of an earlier backtest of the champion's signal | 8.9 bps (median 6.0) |
| One second after the auction, against its price: the 1,200 orders that the row above comes from ([entry](research_journal/2026-12-22-opening-auction-cost.md)) | 10.6 bps (9.3 to 12.0) |

- **Up to about 15 with our own price effect,** 4.2 bps for a $10,000 order. That part is a formula, never measured; for $100 it is 0.4. An order that really fills in the opening auction would cost about 5.5, of which 4.2 is again the formula. The paper champion sends day orders, and whether a real broker gets them into the auction isn't known.
- **So "2x costs" (8 bps) is about the real spread for the champion, not a stress.** The run chosen as the next demotion reference has a Sharpe of 0.69 at 4 bps and 0.52 at 8, against SPY's 0.89. The published 0.59 would be about 0.4 at 9 bps: an estimate by arithmetic, not a run.
- **No verdict changes.** The champion is already below SPY, and a higher cost only makes it worse.
- **Demotion is a little too strict, not too kind.** The champion is judged by its paper account, which pays about the full spread, against a reference that paid 4.
- **No alert will show this.** The monthly comparison of paper fills with the cost model leaves out orders decided on one day and filled on the next, so all of the champion's.

**Known limit, to be decided after 2027-01-28** and before the first challenger with a research pass starts its clock: the promotion gate would compare a challenger charged 4 bps with an account that pays the full spread. For a challenger that trades large stocks at the open as often as the champion, that is roughly 5 to 8% a year in its favour (5 bps on 100 to 155 times the account a year, arithmetic). For one that trades core funds it is the reverse: 4 charged, about 0.6 real at midday. No challenger is affected today: none has a research pass, so none is judged. The table by time of day is no way out: it isn't allowed for daily bars, which the champion trades on.

**Nobody may raise `half_spread_bps` in `configs/system.yaml` to repair this.** Stored runs are measured by today's system costs, so every run made at 4 would become `NOT ALLOWED`, both demotion references included, and the champion would lose its floor (the 15% drawdown limit stays). Checked on 2026-12-25 with 9 bps: all 275 stored runs with a run config are allowed now, none would be.
- **Proposed, not built** (protected code, needs its own review): a multiplier for the open per dollar-volume tier and a column for the close in the daily table, a volatility column for the top 100 that at first may only raise costs, a row of their own for core funds after a larger sample ([measured since](#what-funds-really-cost-2026-12-26), for the owner to decide), and no flat 4 bps for single stocks outside the top 100 or near the open.

### Would the same signals earn more if they were traded better? (2026-12-26)
**No new study.** Reading, arithmetic and stored quotes only: no backtest, no new return, nothing registered. *(e)* = estimate.

- **Even with free trading the champion would only about equal SPY for its risk.** With all charges taken off a stored run its Sharpe is 0.89 against SPY's 0.85, a difference that means nothing (t 0.14). It falls by 53% where SPY falls by 34%, but it also swings almost twice as much; at SPY's swing the falls are about equal ([entry](research_journal/2026-12-22-opening-auction-cost.md)). For the reference run of 2026-12-24 we estimate 0.86 against 0.89.
- **The one change worth money is known:** trade near the close instead of just after the open. The price is the same there, only the spread is smaller. That makes the champion less bad, not a winner.
- **The champion stays as it is.** Moving it would break the comparison with its new reference run, for a strategy that isn't better than SPY either way.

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
- *Which champion:* the version bought in three daily parts. The champion's own rules, in the run of 2026-12-24, give 0.39 at 11 bps (8% a year, fall 55%) for 2016 to 2026 and 0.46 from May 2018 on. The older average over 15 start dates (0.59 at 4 bps) would be about 0.3 at 11 bps *(e)*. The outdated 0.43 is another thing: 4 bps, before many closing prices were corrected; that it looks like 0.41 is chance.
- *Same basis on both sides:* same days, a list of stocks that includes those that later disappeared, dividends counted. But the two runs were made before closing prices and doubled dividends were corrected; correcting the closing prices moved the Sharpe by about 0.01.
- *If our broker improves the price:* at the published average (52% of the half-spread paid) today's trading would cost about 5.7 bps instead of 11: Sharpe about 0.65, 18% a year. Not measured at our broker.

The higher yearly gains come with almost twice SPY's swings. These years also flatter the champion: it was chosen on them, among many variants. The uncertainty of the price alone is worth 5.5 points a year either way.

**Which trading choices were already looked at?** Checked against the entries and the stored configs, not against the registry.

| Choice | State | What came out |
|---|---|---|
| Buy and sell at the next close | **Tested** ([entry](research_journal/2026-12-22-champion-at-the-close.md)) | Price the same: -0.2 bps a day (t -0.18) if both times are charged alike. Sharpe 0.48, SPY 0.85 |
| The same near 15:57, tested once more | **Dropped** ([why](#regime-gates-gated_strategy-journal-2026-12-18-regime-filters)) | The result was largely known before |
| Buy at 09:45 | **Tested** twice ([first](research_journal/2026-12-19-delayed-reversal-entry.md), [at measured costs](research_journal/2026-12-23-entry-0945-measured-costs.md)) | +1.4 bps a day (t 2.0), but +0.5 (t 0.8) if both times are charged alike |
| Buy in the opening auction | **Measured** ([entry](research_journal/2026-12-22-opening-auction-cost.md)) | About 5.5 bps a side for $10,000 orders, most of it from a formula; day orders up to about 15. Probably not open to a commission-free account |
| Patient limit orders | **Tested on the 30-minute model,** not on the champion ([entry](research_journal/2026-12-22-passive-orders.md)) | Only 13 to 40% of the half-spread was kept; the missed orders ran away by 51 bps |
| Three overlapping books, one renewed each day | **Tested** ([entry](research_journal/2026-12-20-staggered-reversal.md)) | 0.45 against 0.67: it trades more, not less |
| Hold 1, 3 or 5 sessions | **Tested** in the champion's own search ([config](../configs/strategies/xs_reversal.yaml)) | In other strategies longer holds lost the gain as fast as they saved costs ([desk study](research_journal/2026-12-22-execution-rescue.md)) |
| Trade one session later | Only a check beside a run ([entry](research_journal/2026-12-24-demotion-reference.md)) | 0.74 against 0.69; no finding |
| Sell first, buy with the money | **Tested, failed** ([entry](research_journal/2026-12-19-sells-first-rebalance.md)) | Possible on 2027-01-16, open again: a repair of the paper account, not a gain |
| Fewer, larger trades | **Dropped** by reasoning ([desk study](research_journal/2026-12-22-execution-rescue.md)) | No fixed fee to save |
| Weakest funds in the auction, or for the first half hour only | **Tested, failed** ([auction](research_journal/2026-12-22-losers-in-the-auction.md), [half hour](research_journal/2026-12-22-first-half-hour.md)) | The charge takes the gain; the half hour had too little |
| Buy at the *same* day's close, deciding at about 15:45 | **Never asked** for this signal | +0.4 to +1.5 bps a day after halving *(e)*, 3.1 needed: 37 years at the very best |
| Keep a loser until it has recovered | **Not tested.** Named as an open variant on 2026-12-20 and not run ([entry](research_journal/2026-12-20-staggered-reversal.md)); a rule like it was tried with [strong nights](research_journal/2026-12-21-overnight-persistence.md) | Saves 0.7 to 3.6 bps a day at today's charge, gives up 0.4 to 3.1 *(e)*; near the close it saves only 0.2 to 0.8. It would also break the limit of five sessions |
| Five stocks instead of ten | **Never asked;** more names were weighed ([30 instead of 10](#less-noise-instead-of-more-gain-2026-12-26)) | Saves nothing; 4 to 6 bps a day needed *(e)* |
| Trade at midday | **Never asked** for this signal | Saves less than the close; no difference in price was found at 09:45 or at the close |
| Sell the strong nights at 10:31 instead of at the open | **Never asked** | The round trip falls from 10.3 to 5.3 bps, but the picks earn only 4.8 more than the average stock (6.7 more than SPY's night) |

**What moving to the close would save** *(e)*: 3.9 to 5.6 bps of the account a day if we pay the whole quoted spread (10 to 14 points a year, the most possible), 2.0 to 2.4 if our broker improves the price by as much as is published on average (5 to 6 points), 0.5 at the best published figure (about 1 point). Quoted half-spreads of large stocks, 2021 to 2026: 6.4 bps at 09:35, 2.8 at 13:01, 1.6 at 15:57. The champion's own picks just after the open: 8.9 to 10.6.

**Why comparing two versions day by day doesn't help:** the price part has been measured, and there was none. The cost part can't be settled that way, because a backtest only gives back the charge we put in. It takes quotes and real fills; paper fills are made from quotes.

**Rule for planning, without a new test:** a strategy in large stocks that passes one day is planned near the close from the start, unless its gain lies in the morning.

**The other strategies have little to save.** The breakout probe loses before costs matter, the municipal funds would gain about $1 a year on $1,000, and the weakest funds earn their gain in the morning or over the session, not at the close.

- *To reopen the same day's close:* a source that measures, after 2010, the first night after a loss over *several days* in the largest stocks, at 19 bps or more beyond the night three sessions later. Half of that is 3.1 bps a day, just what could be shown.
- *Sources, read in part:* [Lou, Polk and Skouras](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf) (nights after a weak *month*, both sides, 1993 to 2013); [De Groot, Huij and Zhou](https://efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2011-Braga/papers/0259_update.pdf) (keeping losers longer, 100 largest US stocks, 1990 to 2009). Neither uses our three-day signal.

### Does trading near the close bring a closed idea back? (2026-12-26)
**No.** Near the close funds and large stocks are cheapest to trade, so the finished ideas were held against the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) again, once at today's 4 bps a side and once at the [measured quotes](#what-funds-really-cost-2026-12-26), which the owner has **not** approved. Reading and arithmetic only: no backtest, no new return, nothing registered. Eight more ideas, one of them refused before, failed too: [own ideas](own_ideas.md#cheap-trades-near-the-close-2026-12-26).

*Share* = half the gain divided by the need; 1.0 would pass. *Whole* = the same without halving, at the measured cost. Gain and round trip in bps a trade, gain before costs. *(d)* = t derived by us from published figures, *(e)* = estimate.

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
| Large losers, 3 sessions (the champion's signal) | 0.4 | 0.8; 1.04 with the lower of our two error estimates | With free trading only level with SPY for its risk ([figures](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26)) |
| Night before the Fed's statement; US month end; bitcoin fund at night | 0.3 each | 0.6 to 0.7 | Best of three tries, 8 cases a year; failed on 1980 to 2002; below SPY for its risk |

Without halving, none of the six in the first table reaches 1.0, but the first two here do or could.

- *Already refused at the close:* QQQ and country funds [after a weak close](known_rules_again.md#the-nearest-ones).
- *Can't move to the close, because the gain lies in the morning or the day:* [insider purchases](research_journal/2026-12-22-insider-real-costs.md) (31.7 bps on the day of the event, against 28.3 of cost), last night's losers (3.9 bps against about 10 of cost, share 0.1), opening gaps, stocks in play.
- *Smaller companies* (sharp falls without a filing, lagging small companies) aren't covered by the new cost figures. Both had a t below 1.5.
- *Options:* their own spreads are the cost, not the share's.
- **Limits:** quotes for tiny orders, without delay or price effect. The errors belong to the old trading times. The industry funds' spreads near the close are estimated. Ideas without any gain before costs weren't calculated one by one.

*To reopen* (buying only, after 2015, before costs): the [search map](search_map.md#look-again-when), table C.

## Labels and models
- ~~Meta-labeling: a classifier that decides whether to take the primary model's trade.~~ Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~Hurst trade-state filter ("Petri Dish", external unreviewed write-up)~~: tested 2026-12-18 as a post-hoc
  diagnostic (journal 2026-12-18-regime-filters): on ORB's 17,518 qualifying trades the ABOVE_UP state is not
  better than the rest (t 0.9, still losing); the reversal's trades are too short to qualify (N < 12).
- ~~Triple-barrier classifiers on event bars (gaps, opening-range breaks, volume shocks), where the move
  can exceed the cost.~~ Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~30-minute horizon~~: tested 2026-12-17 (journal 2026-12-17-cost-edge): IC +0.0118 (t 7.6), Sharpe 0.34
  at 8 bps vs the 15-minute model's 0.10; below SPY. Ran forward as `ridge_30m_lean_shadow` until 2026-12; read once in January 2028 (`2026-12-25-model-shadows-second-reading`).
- ~~Hold-to-close ranking (lean or all families, label `close`)~~: falsified 2026-12-20 (journal
  2026-12-20-close-horizon): IC ~0, Sharpe -0.41 / -0.77 at 1x; the 15-minute ranking is gone by the close.
- ~~A ranking model on 31 weak daily signals in mid and small caps~~: falsified 2026-12-23 (journal 2026-12-23-ml-small-caps): gain over the average eligible stock +0.13 bps a day after costs (t 0.04), before costs not clearly better than shuffled labels (four of ten did better).
  Closed on these companies: no other inputs, settings, label, number of names or holding time, and the reserve isn't used for it.
- ~~LightGBM on the daily labels~~: falsified 2026-12-17 (journal 2026-12-17-lgbm-daily): out-of-sample IC
  negative for 3 and 5 days; its Sharpe is market beta.

## Features (later families, each with ablation)
- J: cross-asset and macro (rates, dollar, VIX, sector ETF spreads). Note: a market-wide value (e.g.
  TLT's 60-minute return) is the same for every stock at a timestamp, so a linear cross-sectional
  ranker cannot use it; J needs per-stock interactions (rolling beta to TLT/sector x its move, the
  stock's sector ETF's relative return) or a non-linear model. Core ETFs (TLT, GLD, sectors) are cached.
  ~~Sector-relative returns (stock minus its sector ETF, 15m / 60m / session)~~: tested 2026-12-20
  (journal 2026-12-20-sector-relative): +0.0009 IC at 15m (t 2.4, KEEP by paired IC) and +0.0008 at 30m
  (t 1.8, DROP: Sharpe 0.29 -> 0.04); no trading gain at 8 bps. Open: point-in-time sectors, XLC/XLRE,
  rolling betas to TLT/sector x their move.
- G: microstructure from quotes (spread, quote imbalance). Alpaca's history has full-market quotes of past days, so nothing has to be recorded first.
- K/L: events (earnings, filings, news), positioning. **News dataset exists (2026-12-20)**: `wf news fetch`
  -> `data/news/`, read with `NewsStore.read(as_of=t)` (only `created_at <= t`; never `updated_at`). It enables
  news-count / unusual-news-volume features, "gap with news vs without" splits of the opening scan, earnings
  and results-headline drift studies, and an earnings-date proxy from "Reports Qn results" headlines. Caveats:
  history only from 2026-04-29 (about 7 weeks before the research cutoff; the rest is holdout or forward),
  source fiscal.ai, one (sometimes wrong) symbol tag per article, timestamps are half-hourly batch times
  25 min to ~3 h after the underlying release (safe against lookahead, too late for minute-level reactions;
  use the next session's open as the first tradable point), tags and text as of the fetch, about 1-2% repeated
  headlines (recurring notices, a few same-story duplicates under two ids). Re-run `wf news fetch` regularly so
  `first_seen_at` measures real availability; the retrainer does it nightly (21:30 ET, weekdays).

## Portfolio
- ~~Market-neutral 15-minute model~~: tested 2026-12-17 (ridge_15m_lean_ls, ridge_30m_lean_ls).
  Shorts earn as much as longs at a 2 bps bar (+3.6 vs +3.4 bps gross) but the high-conviction
  shorts lose (-2.2 bps gross at the 4 bps bar): long-short helps only if costs are ~2 bps.
- ~~Combine horizons: a 15m signal and a 5-day reversal signal in one book~~: dropped 2026-12-24 without a run, like every book of our weak rankings. Even an unreachable ceiling, halved, is 0.55 of the need ([why](own_ideas.md#can-several-weak-signals-together-pay-for-one-trade)). *To reopen:* one ranking that lasts for days and passes alone.
- ~~The weak leads (vol-gated reversal, market-relative gaps, 30m model, index overnight) at equal-risk weights~~: falsified
  2026-12-21 (journal 2026-12-21-weak-lead-portfolio): Sharpe 0.16 vs SPY 0.76; 0.84 without overnight, paired t 0.18.
  The sleeves are weakly correlated, so revisit if one gains a real edge after costs.
- ~~The reversal as a complement to SPY (50/50 blend, beta-hedged overlay, sector sleeve)~~: falsified
  2026-12-21 (journal 2026-12-21-reversal-overlay): beta 1.1, no blend's Sharpe above SPY's at 1x or 2x.
  A diversifier for SPY needs a return stream with low beta, which a long-only stock reversal isn't.

## Events (opening scan: `wf events scan`; journal 2026-12-18-opening-gaps)
- ~~Gap-and-go~~ (falsified 2026-12-18: +9.6 bps a trade after costs, Sharpe 0.39 < SPY, loses to random
  entries on the same days) and ~~gap reversal~~ (loses before costs: gap-downs continue).
- Gaps with a known cause: earnings dates (past ones exist since 2026-12-20: `data/earnings/`, SEC 8-K filings;
  dates known in advance would need a calendar source) and news, versus unexplained gaps (news moves tend to continue, moves without news to revert). News now exists (`data/news/`, from 2026-04-29 only; see family K/L): too
  little before the research cutoff for a backtest yet, but enough to tag forward gaps by "had news".
  ~~Earnings-morning gap-ups, two concentrated positions~~: falsified 2026-12-22 (journal 2026-12-22-intraday-aggressive), no
  better than random entries on the same mornings. Gaps with a non-earnings 8-K and gaps without a filing: closed on costs on 2026-12-23, not run ("Filings and options" below).
- ~~Gap-ups relative to the market and the stock's sector ETF~~ (tested 2026-12-18, journal
  2026-12-18-relative-gaps): sector-relative falsified (Sharpe 0.35 < raw 0.39); market-relative and
  beta-adjusted +15-16 bps a trade, Sharpe ~0.55 < SPY, fail random entries (t ~1.35): a weak lead at best.
  Open: a point-in-time sector source (and XLC/XLRE bars) would remove the static map's bias; residual gaps
  as a *feature* (per-stock, for the ranking models' family J) rather than a standalone rule.
- ~~Entries other than the range breakout, each against random entries: VWAP pullback, first-hour
  momentum, time of day.~~ Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).
- Aggressive track (user's direction 2026-12-18): the same events with `select_by: total_return`,
  concentrated sizing, and a drawdown / worst-day limit reported alongside; its own ~$1,000 paper
  account if anything passes.
  First try 2026-12-18 (gap_go_aggr, gap_go_rel_sector_aggr; 50% x 2): +19% vs SPY +78%, max DD -35 to
  -41%, worst day -6 to -9%, negative at 2x costs: concentration amplifies gapped-through stops and
  participation costs without adding edge.

## Filings and options
- ~~Insider purchases (Form 4) held five sessions~~: falsified 2026-12-22 (journal 2026-12-22-insider-purchases). ~~From the
  next open to the close~~: closed 2026-12-23. At real quotes 31.7 bps before costs, 28.3 of costs, 1.1 more than SPY after them, 17.1 needed (journal 2026-12-22-insider-real-costs). The second sample stays unmeasured, the look at later days is closed unread.
- ~~Buyback announcements away from earnings~~: falsified 2026-12-22 (journal 2026-12-22-buyback-announcements): nothing follows the announcement day.
- ~~Sharp falls without a filing, rises on filings, lagging small caps, filings by noon, leveraged-fund buying at the close~~: falsified 2026-12-22 (journal 2026-12-22-frequent-stock-rules). The first and third are weak hints.
- ~~Index option strategies~~: falsified 2026-12-22 (journals 2026-12-22-options, 2026-12-22-options-strategies): no premium
  even before costs since 2014. Four rules held to expiry failed too
  (journal 2026-12-22-options-to-expiry). A third batch of five failed as well (journal
  2026-12-22-options-third-batch); its weekend put spreads were followed up to expiry and failed (journal 2026-12-22-weekend-spread-to-expiry). The second batch of five, run last, failed too (journal
  2026-12-22-options-second-batch); its hedged skew is a weak lead before costs (+$1.20 a trade, t 1.93, without interest on the short sale, against $11.97 of costs), and
  holding it to expiry failed (journal 2026-12-22-hedged-skew-longer). Options stay open as a category. New tests need new data: quotes at or after the open, or quotes of single-stock options (roadmap). All ideas in one table: "Options: what is left to try?" below. ~~Dealer gamma as a signal for SPY's last half hour~~: closed 2026-12-23, +0.8 bps before 2 of costs (journal 2026-12-23-dealer-gamma).
- ~~Overnight gaps with a non-earnings 8-K against gaps without any filing~~: closed on costs 2026-12-23, not run (journal 2026-12-22-filing-gaps). A round trip at real quotes costs 29.9 bps on average, 15 were allowed. No return was computed.
  - *To reopen:* a round trip of about 15 bps or less, or a published gain above about 60 bps for a trade like this one.
  - *Large companies alone* cost 13.3 bps, under the line. Choosing them now is choosing after the fact: it needs a new entry with its own sample, and there are only about 25 such events a year.
- ~~One market moves first, a related one follows late (gold to miners, big funds to small, bitcoin to an inverse Nasdaq fund, a crypto stock)~~: falsified 2026-12-22 (journal 2026-12-22-lead-lag). Three of four lost even before costs; bitcoin to the inverse fund had a small, not significant gain that costs took.

## Calendar, flows and funds
- ~~SPY over the night before the monthly option settlement (QQQ and IWM as replication)~~: falsified 2026-12-22 (journal 2026-12-22-expiry-morning). The published effect is there until 2021 and not since.
- ~~Month-end rebalancing (the month's loser of stocks and bonds)~~: tested 2026-12-22. Passes in four other countries together, but not since 2016 (t 0.64), and fails in the older US; its shadow is
  deployed since 2026-12-22, 20:49 ET (roadmap, "Running").
- ~~Stocks, Treasuries and gold bought together after a day on which all three fell~~ (our own idea): falsified 2026-12-24 (journal 2026-12-24-joint-fall). +1.4 bps a trade before costs (error 7.6, 67 trades in ten years), 29.5 needed. The upper end of the 95% range, 16, is also below that. No other threshold or holding time is tried: that was fixed before the run. *To reopen:* a source with data from after 2015 that names who has to sell all three, and a gain which, halved, reaches the need. Only this form is closed, not trades in core funds.
  *For later ideas in core funds:* `wf` charges them the default 8 bps a round trip, not the 1.2 in the entry check's table ([measured by fund](#what-funds-really-cost-2026-12-26)). A lower cost needs the owner's approval (SPEC §3.3). Without it, a rule in `wf` must earn more than 8 bps a trade before costs just to break even, and about 16 at doubled costs.
- ~~Municipal closed-end funds at New Year; threshold rebalancing~~: tested 2026-12-22 (journal 2026-12-22-forced-sellers). The first passes, though not significantly net of the funds' leverage, and is
  approved for paper to collect data; its sleeve is deployed (roadmap, "Running"); the second fails.
- ~~Eight daily and weekly rankings of liquid funds~~: tested 2026-12-22 (journal 2026-12-22-frequent-etf-rules), none passes. A lead before costs: yesterday's
  weakest sector and industry funds, open to open, mostly in older years. After costs they fail, at measured spreads and in the opening auction (journals 2026-12-22-yesterdays-losers,
  2026-12-22-losers-in-the-auction), and for the first half hour only even before costs (journal 2026-12-22-first-half-hour).
  A shadow without orders is deployed since 2026-12-22, 20:49 ET (`weakest_funds_shadow`).
  Trading it in the opening auction may not be open to a commission-free live account.
  *The loser alone, traded only at the open (reason corrected 2026-12-25):* closed because its gain beyond its market exposure is too small (t 2.17 after its exposure to SPY and long bonds is taken off, as the main test does; 2.83 needed; since 2016 0.64. Against bills alone, with that exposure left in, it is about 3.4), not because its Sharpe is below SPY's: it holds four nights a month.
- ~~Ten unusual timing ideas, seven flow ideas and their follow-ups, six intraday ideas on funds, index funds after a weak close, weekly market timing, a bitcoin
  ETF at night, Nasdaq breakouts, stocks before expected earnings and dividend dates~~: tested 2026-12-22, none beats SPY (roadmap, "What failed"). The
  municipal bond trend remains as a place for idle cash.
- ~~One account switching between published calendar effects~~: falsified 2026-12-22 (journal 2026-12-22-combined-effects). Less than the index in total; beyond its market exposure a gain abroad that faded since 2007, nothing in the US.
- ~~A weekly mix of stocks, Treasuries, property and gold (equal, inverse volatility, trend, trend with 3x funds)~~: falsified 2026-12-22 (journal 2026-12-22-diversified-core). Lower risk, but no better per unit of risk than SPY plus cash since 2016.
  The test was too weak to settle it. The same question on yearly data of 16 countries since 1870 was counted on 2026-12-22 and stopped, no return looked at: it could detect a Sharpe gain of 0.05 to 0.14,
  but nothing we do depends on the answer (0.05 is about $5 a year on $1,000, and holding is limited to 5 sessions). It is also unclear whether the database's non-commercial licence covers this project.
- ~~Short trends in bitcoin and ether, held through US funds (four weeks, one week, 20-day average; **aggressive**)~~: falsified 2026-12-22 (journal 2026-12-22-crypto-trend). The four-week rule came closest (t 2.17, 2.39 needed) and is undecided rather
  than disproved. These years can't test it again; only days after 2026-06-18 could, which would take years.
- ~~Dividend pay date (reinvested dividends buy the stock that day)~~: published +31 bps, 1996-2009. No pay dates are stored, though Alpaca's list carries a day that is the pay date for dividends (SPEC §3.4). Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27); the odds of about 12% given here before are withdrawn.
- ~~Market-wide dividend days (many companies pay on one day, and part of it is reinvested in the market)~~: dropped 2026-12-22 without a test. Published (AER 2023) +4.8 bps on the top 50 days, against about 16 needed.
- ~~Small-cap losers at the turn of the year (**aggressive**)~~: sold for tax in December, bought back in January. The data is here, but only ten events. Not run, [counted 2026-12-27](#old-open-items-put-through-the-entry-check-2026-12-27).
- ~~Small cash mergers~~ (buy the target below the offer price): not run, closed 2026-12-23 by reading, filing counts and today's quotes; no past return or price looked at. Chance to pass a main test about 2 to 5% (a judgement).
  - *Published gain:* [Giglio and Shue](https://conference.nber.org/conf_papers/f64464/f64464.pdf) (read in part), 1970 to 2010, before trading costs: 0.71% a month in the smaller half of cash targets, -0.01% in the larger half. Since 2002 the gap to the offer price has shrunk by more than 4 points (Jetley and Ji, 2010, abstract only). I found no figure for small targets after 2010. A plausible rest is 0 to 0.2% a month (a judgement).
  - *Market risk:* a beta of 0.50 in months when the market falls by 4% or more, 1963 to 1998 ([Mitchell and Pulvino](https://static1.squarespace.com/static/5e6033a4ea02d801f37e15bb/t/5f5a954f34549d73fe9e8048/1599771985733/mitchell+pulvino+characteristics+of+risk+and+return+JF.pdf)). So it isn't free of a view on the market.
  - *Five sessions is too short.* The published gain is about 16 bps a week in small targets. After the shareholders' vote little is left: on 2026-12-23 Varonis (approved the day before) offered 2 bps to the asking price, Mistras (approved in November) 15. Treasury bills pay about 8 in five sessions. PTC, also approved, still offers 4.3%, but waits for its closing until 2027.
  - *Costs aren't the problem:* 2 to 13 bps between bid and ask in ten live deals, mostly larger ones. A deal that closes pays out in cash, without a sale.
  - *Enough deals:* about 110 merger proxies that mention cash and 45 tender offers a year (2017 to 2025, counted by text search, so an upper limit).
  - *A break is rare but dear.* Of friendly deals 4.3% failed in 1994 to 2022 ([Lee and Yerramilli](https://www.bauer.uh.edu/yerramilli/Merger_Deal_Tightness.pdf)), of all cash deals 22% in 1970 to 2010. With the usual premium of 31%, the target can lose up to about 24%, as much as 12 to 24 deals earn at 1 to 2% each.
  - *What a test could see:* ten years held for months show 0.6 to 0.9% a month in small targets (t 2.5; assumes the portfolio's return varies by about 2.5 to 3.9% a month), several times the plausible gain.
  - *With $1,000:* at most about $24 a year. One break in a $100 position costs up to $24. Holding for months also breaks the five-session limit.
  - *To reopen:* a published gain for small targets after 2010, net of costs, of at least 0.6% a month, and a higher limit on holding (met for research since 2026-12-24, not for trading). Looked at again that day: cash mergers in general have a chance of about 6% ([own ideas](own_ideas.md#known-end-values-against-treasury-bills)).
- **SPACs below trust value** (2026-12-23; filings and quotes only, no past return looked at): **not stopped by the letter of its rule, but stopped (19 of 20) if the trusts grow as they did in the third quarter; not recommended for live money.** A SPAC holds its investors' cash in Treasury bills until a merger, and pays it back if none comes by a deadline.
  Whoever buys below that value earns a little more than bills. Rule fixed before the first quote: stop unless at least 20 names pay 2% a year more than bills, bought at the ask and held to the deadline, with a spread of at most 1%.
  - *Measured:* 247 SPACs quoted on 2026-12-22 (last quote before 15:55 ET), trust values from the newest 10-Q or 10-K. In 165 the two ways to read the trust value agree and the limits on spread and days are met. The condition that both readings agree was added after the data were seen; without it 96 / 33 names would count, many with misread values. Median discount at the ask about 1.6%.
  - *Names at 2% or more:* the first number is redemption at the deadline, the second a sale at the trust value less one quoted spread.
    - Trust grows at the newest bill rate (4.34%): 67 / 21.
    - At the average rate since October (4.13%): 52 / 14.
    - The trusts also stay 0.17 points a year behind bills, as measured in the third quarter: 19 / 9.
    - Two deadlines read by script were wrong (the merger contract's last date) and are corrected here. Most filings let the trust keep up to $100,000 for closing costs; with that taken off, 49, 32 and 13 names are left (redeemed). 42 of the 67 lie between 2 and 2.25%, so small errors decide.
  - *Two ways out.* If the SPAC gives up at its deadline, all public shares are paid out without an election, so probably without Alpaca's $100 fee (not confirmed). Before a merger or an extension, only holders who ask for redemption in time get the money, and that is a voluntary action at $100. Otherwise we would have to sell, and by selling the count depends on the assumption. A sale keeps about 89% of the extra yield (median), if the price reaches the trust value by then. That is unmeasured:
    the names with 60 to 120 days left (ten, after the correction) still stood about 0.6% below it (figure from before the correction).
  - *Money:* about $20 a year on $1,000. Quoted size is enough: at least $1,000 at the ask in every passing name. Positions last months, against the five-session limit.
  - *Weak points:* values and deadlines were read by script, and eight were checked by eye. Taxes and withdrawals from the trust aren't included. An early merger vote would raise the yield. Many deadlines can move without our consent: some extend by three to six months once a merger contract is signed, others by a shareholder vote. Whoever misses the redemption date before a merger holds shares of the new company, which can fall far below the trust value.
    Creditors' claims can reduce the trust. Some trusts also pay working capital from their interest (one up to $600,000 in all, another up to $500,000 a year). After large redemptions few shares remain and trading dries up (at one, 22.3 million shares redeemed in November). An exchange can delist a SPAC. The payout can come days or weeks after the deadline.
  - *Next check: none.* A study of the last sessions before the redemption right ends was written (`2026-12-23-spac-trust-value`) and dropped on 2026-12-24 before the test: 8 of 100 trust values were read too high (5 allowed), and without the interest we add the gain needed is about twice the one expected. No past quote was fetched, so the question stays unanswered. *To reopen:* a source from after 2015 with at least 0.3% before costs in the last five sessions at bid and ask, or at least 100 trades a year with enough size, or a cheap way to redeem ([decision](research_journal/2026-12-23-spac-trust-value.md#decision-of-2026-12-24-dropped-before-the-test)).
- ~~Closed-end funds after a sudden widening of the discount, without municipal funds~~: dropped 2026-12-22 without a return test, because they cost too much. Published (Hughen, Mathew, Ragan 2005): about 96 bps over five sessions beyond the net asset value, 24 funds, data to 2003.
  *Measured* on 115 event days, 2016-2026: 34.0 bps a round trip (standard error 2.2, median 28); the limit fixed beforehand was 20. Ordinary days cost 32.6, so these funds are simply expensive near the open. Selling at the next open: 51.0.
  Quoted spreads; events found by comparing similar funds, not by net asset values. Read after the fact: buying at the following close cost 17.7, funds above $5M a day 18.5 (19 events). Either would need a new registration and is at best a coin-flip test.
  - *Looked at again 2026-12-23, bought at the next close instead:* withdrawn before any return was looked at, for lack of power. Error about 16 bps, so the gain would have to be about 73 bps before costs, the full published size; 21 to 31 are expected (a judgement). Cost about 21 bps, measured on only 14 cases. Chance of a lead about 5%. *To reopen (raised 2026-12-25):* published evidence from after 2015 of at least about 175 bps before costs over five sessions beyond similar funds, or 145 beyond SPY (twice a need of roughly 88 and 73, estimated). A cheaper round trip alone doesn't open it.
  - *A weekly version, 2026-12-24: not run.* Always hold the ten funds furthest behind similar funds, five sessions each. The script was written and tried on made-up data only; no return was computed. Refused because the effect is the same published one and neither condition above is met. Hoped for: 14 to 20 bps a trade before costs (a judgement). Needed: about 47 at the 17.7 bps measured above (corrected 2026-12-25; before, 26, and 33 at the cost table's prices). *To reopen:* the same kind of evidence, at least 95 bps beyond similar funds or 65 beyond SPY. Compared with it and not prepared either (judgements): the same funds before monthly payouts, sister funds after a payout cut, core funds from the 15:50 imbalance, sector funds over lunch, the raw-price illusion after payouts, large stocks at 15:57, index options with a capped loss.
- Closed-end funds after a liquidation announcement (low priority): probably under 30 events a year. Bond funds counted on 2026-12-24: about 48 cash payouts on 40 days since 2016 ([own ideas](own_ideas.md#known-end-values-against-treasury-bills)).

## Time of day
- ~~The day's losers in the last half hour~~ (top 100): falsified 2026-12-23 (journal 2026-12-22-last-half-hour). +1.6 bps before costs, 5.8 of costs. Below its gate of 5 bps, so no other times, sizes or filters.
- ~~SPY/QQQ last half hour on big-move days~~ and ~~stock intraday reversal of trailing overnight returns~~: both
  falsified 2026-12-21 (journals 2026-12-21-big-move-close, 2026-12-21-tug-of-war).
- ~~Overnight persistence: hold the names with the strongest trailing 21-session overnight return only overnight~~:
  falsified 2026-12-21 (journal 2026-12-21-overnight-persistence): +4.8 bps a night over the average eligible name
  (t 2.17), below one 8 bps round trip; Sharpe 0.32 / -0.47 at 1x / 2x, and keeping the names through the day loses the
  selection. Revisit only at a measured round trip under ~4 bps or on mid and small caps.

## Regime gates (`gated_<strategy>`; journal 2026-12-18-regime-filters)
- ~~Fixed risk-on gates on the champion and ORB~~ (tested 2026-12-18, 16 gated walk-forwards at 1x and 2x):
  7 of 8 gates fail on the reversal (6 lower its Sharpe at normal costs, 7 at 2x); none rescues ORB. Only SPY's volatility rank (< 80th percentile of
  its trailing year) passed the pre-registered rules (Sharpe 0.88 vs 0.67, max DD -32% vs -55%), but its
  gain sits in 2018-2021, it trails the ungated strategy in each of 2022-2026, and a paired bootstrap gives
  only ~77% confidence: a lead, not an edge.
- A forward shadow of `xs_reversal_long_volrank80` (no orders), to see whether the gate's drawdown cut holds
  out of sample: deployed since 2026-12-22, 20:49 ET (`reversal_volrank80_shadow`). Its re-test on the corrected list failed on 2026-12-23 (+0.09 in Sharpe, 0.15 needed; journal
  2026-12-22-volatility-gate-clean-list): the first to go when a place is needed, and no other thresholds.
- ~~The opposite direction (trade more in stress), exposure scaling, gate selection per window~~ (tested
  2026-12-19, journal 2026-12-19-vol-scaled-reversal): trading more in high volatility fails (the long-only
  champion is mostly beta in stress); target-vol scaling fails; half gross in the top fifth of volatility
  (`volrank80_half`) is a weak lead (Sharpe 0.86 / 0.90, max DD -44%); in-sample gate selection beats the
  champion only at 1x. `volrank80` gets the shadow (above); `volrank80_half` could have one of the two places that are free since 2026-12-25; not decided.
- Rebalance-phase noise: the reversal's result depends on which session its 1-5-session rebalance cycle
  starts (warm-up 10 vs 300: Sharpe 0.67 vs 0.58). ~~Staggered sub-portfolios~~: falsified 2026-12-20
  (journal 2026-12-20-staggered-reversal): Sharpe 0.45, the daily re-picks churn. ~~Averaging the champion's
  results over several start dates~~: done 2026-12-21 (journal 2026-12-21-phase-averaged-champion, `wf phases`):
  Sharpe 0.68 / 0.52 at 1x / 2x; 0.43 at 1x on the corrected top-100 list (journal
  2026-12-21-champion-clean-universe); outdated since 2026-12-23, about 0.59 on prices corrected since (journal 2026-12-22-volatility-gate-clean-list).
- ~~A market-neutral reversal at volatility peaks (the literature's actual claim)~~: not run, closed 2026-12-23 by reading and arithmetic, no new return looked at. Estimated chance to clear t 2.5 after costs: 2 to 5%, at best 12% (arithmetic on the assumptions below).
  - *The long half was seen on the same days* (journal 2026-12-19-vol-scaled-reversal): with SPY's volatility in its top fifth, the losers net of the market made -2.7 bps a day after costs (95% range about -20 to +14, worked out from the table there). Always on, hedged with index funds: Sharpe 0.20. Unseen is only the short half, the winners sold short.
  - *Too few cases.* 21% of 2,043 sessions is about 430, at most 86 separate five-session holds, fewer in truth because volatile days come in clusters. For $1 long and $1 short, with a spread of 2.8 to 5.6% a hold, a gain of about 77 to 152 bps after costs reaches t 2.5 half the time; for 80% it takes about 102 to 204.
  - *What can be expected:* [Drechsler, Moreira, Savov](https://pages.stern.nyu.edu/~asavov/alexisavov/Alexi_Savov_files/DMS_Liquidity_and_Volatility.pdf) (read in part) find 20 bps per five days in the largest stocks, 2001 to 2020, and 9 bps more per point of VIX squared. That is perhaps 45 to 65 bps in such weeks (a judgement), and about 3 to 40 after spreads (16 to 32) and a high borrow fee (10, at 5% a year).
  - *It is no cover against a falling market.* In the same paper the trade loses about 20 bps when VIX squared rises by a point, and volatility risk explains its whole gain in large stocks.
  - *Not tradable here:* shorting is off and needs $2,000 of equity. There is no past borrow data, so a backtest could reject but not prove; squeezes, forced buy-ins and Rule 201 come on top.
  - *To reopen:* daily data back to 2001 with dead tickers, or a source of borrow fees and at least 80 bps a hold before costs in a sample we haven't used.

- ~~One retest of the large-stock reversal, traded at 15:57~~: withdrawn 2026-12-24, before any 15:57 price was fetched for it. Nothing was registered or run.
  - *Why:* its result was largely known. The old estimate (+21 bps in three sessions, error 7.9) less 3.5 bps of cost is already a t of 2.2, on about 80% of the same days, and the bar was 1.5.
    Given that result, a rule without any merit would have passed in 24 to 41% of cases, not in 3% as on fresh data, and a true gain of 6 bps in 56 to 72% (audit). Twelve journal entries and 30 to 40 variants of this reversal came before. A fair bar would have been a t of 2.6 to 2.8.
  - *What stays:* near 15:57 the picks' quoted round trip is 3.3 bps, against 18 in the cost table: 3.4 since 2021 and 5.4 in 2020 at the study's own timing (1,320 picks on 132 random days since 2016). Price impact and slippage beyond the quote are not in it.
  - *To reopen:* only new days can judge it. At a true gain of 7 bps a trade that takes about 30 to 40 years for a t of 1.5 (80% chance, error 5.0 to 5.9).

## Data and engineering, open (audit and efficiency review of 2026-12-22)

### Still open

- **Special dividends before 2020:** those of US companies aren't marked as special in our corporate actions (Costco's of 2017-05-08 is stored as an ordinary one).
- **Histories that start after a bankruptcy** (HTZ, GTX, NE, SDRL, RAD, UPL): look for more, and for a source of the missing years (`docs/broad_universe.md`, bias 4).
- **The research agent's snapshot:** the leak of later listings is fixed (deployed; first full run on 2026-12-22 checked, nothing after the cutoff found). Still open: reused tickers whose earlier company the vendor overwrote (SUPN, PARA, ECHO), files in the agent's clone of the repo that
  tell of later events, and band membership decided with later listings (`docs/progress_archive.md`, "Accuracy audit").
- **Main tests against `cash`, before 2027-01-01:** the guard removes exposure to SPY, TLT and bills but not credit risk. Calculated: a fund that pays 1% a year above bills would pass at 10 points about 70 to 80% of the time just by being held. Until that is fixed, a main test of a strategy in bond funds must also beat holding the same funds all the time.
- **Main tests:** models and walk-forward runs can't be main tests yet, so neither can lead to a promotion. The error budget aims at about 10% a year, but an audit measured more with day-to-day correlation and with rare large losses; fixed after two audits. A rare large loss that nobody declared still breaks it, and the code can't detect that (`docs/progress_archive.md`, "Main tests").
- **Snapshot, small:** labels blanked at one cutoff stay blank in a copied feature store after the cutoff has passed them, until the store is
  rebuilt; a snapshot taken while `wf earnings` rebuilds has no filings until the next night.
- **Broad universe, at the next planned rebuild, under a new table name** (`docs/broad_universe.md`, biases 4 and 6): add the common stocks left out by mistake (about 430 member-months, nearly all in `small`: BNS, AMX, BF.B and others), decide once how business
  development companies are treated, add a quality warning "listed long before its first bar", and try one bars request with Alpaca's `asof` parameter for TEVA, whose history before 2026-09-14 is gone. Not earlier: new members push others out near the band edges,
  and old runs would no longer reproduce.
- **Databases opened from Windows:** `wf costs report|calibrate`, `wf review daily`, a dashboard started on Windows, `wf agent snapshot` on the host and `experiments/registry.db` (but for `wf evaluate`, refused there while the services run, since PR #130 of 2026-12-26) still have the lock problem
  (`walkforward/data/container.py`). Until that is fixed, run them in Docker, and run no study on the host while a service writes the registry.
- **Speed:** ~~merge the collector's many small files, faster spread summary~~ (not needed once live recording is off); compute features shared by several jobs only once at the end of the day; `rel_dvol_tod`; the parity check's loop; the nightly snapshot (22 minutes).
- **Yahoo's data:** its terms, as we read them, forbid automated collection and building a database, so the `yfinance` source and package were removed on 2026-12-23. Old study scripts stay as they were run.
  - `docs/research_journal/scripts/2026-12-22-options-data.py history` and `2026-12-22-daily-close-fixes.py build` therefore can't be repeated.
  - Part of the stored files was deleted on 2026-12-23: three `data/options/yahoo_*.json`, the column `SPY_TR` of `data/options/history.parquet`, and `yahoo` and `yahoo_bps` of `data/official_closes_flagged.parquet`. The corrected closing prices stay.
  - So the closed option studies, `2026-12-22-weak-close-etfs.py` and the daily-close confirmation can't be run again from stored files. Their results stay as written.
  - **Still stored:** 108 price files from Yahoo in `data/odd_ideas` (with `abroad`, `etf` and `muni_cef`). Several studies of 2026-12-22 rest on them, among them `forced-sellers` and `month-end-abroad`, the two passes. Without them these can't be recomputed. They stay until the `muni_new_year` trade has ended in January 2027 and are deleted then (decided 2026-12-23).
- **Alpaca's call limit** is counted per process, so several processes together can exceed it.
- **The model sleeve decides twice.** **CI** runs the whole test suite three times: with Python 3.11, with 3.12 and in the Docker image. Since PR #51 they run side by side.

### Built or deployed, with what is left over

- ~~A fraction of a share left by a split (engine)~~: fixed 2026-12-24, running from version c2de7bd on (`docs/progress.md`, "Fractions of a share after a split are paid out"). The fraction is now paid in cash.
  12 of 271 stored runs had the error, all of studies that failed or of the old top-100 list. The champion's current reference (about 0.59) doesn't rest on them; some quoted study results do: short-term momentum in mid caps (0.05), the reversal in mid caps and beside its sector, the staggered reversal at 2x and the old phase averages at 2x. The effect on their returns was not measured (estimated 0.02 to 0.05 of Sharpe).
  Five entries have a note; the runs aren't repeated, because that would add trials for ideas already failed. `wf reproduce` names this reason if the fills first differ there (built 2026-12-25, in the containers from version d64d2cb on; `docs/progress.md`, "Small follow-ups").
- **Late orders after a missed evening:** solved 2026-12-23 with PR #54, running from version 791ee63 on (`docs/progress.md`, "Late orders get the newest close"). Left: if a morning and the evening after it are both missed, an exit goes out at its old limit and may not fill after a fall of more than the sleeve's offset (3% for the champion, 1% for the municipal funds). The exit at the holding limit then closes the position. Splits that no close shows yet, and small ones such as 5:4, are now caught by the check at 09:20, if Alpaca lists them in time and answers: purchases are stopped, and so are sales after a reverse split. A sale after a 5:4 goes out with a warning and can leave a rest.
- **A command that enters a split in the order book:** built 2026-12-23, running from version 791ee63 on (`wf paper correct`; `docs/progress.md`, "Correcting a sleeve's order book"). Left: mergers, spin-offs and units exchanged for other securities.
- **Missing price adjustments:** built 2026-12-23 with PR #57, running from version 791ee63 on (`docs/progress.md`, "Corporate actions that Alpaca doesn't list"): a table kept by hand, SPY's dividend of 2018-06-15 in it, and AQB's own history. Left:
  - *Still to do:* rebuild the lists of the broad universe (`build`, then `endings` and `report`), because AQB and XON change only then; then read `wf universe broad missing`. On 2026-12-24 only `endings` was rebuilt.
  - *ITUB 2021-10-04* (its stake in XP) is in the table but inactive: the source gives the ex-date in Brazil, not in New York.
  - *Spin-offs are only flagged:* the price still falls by the value of the new company, for the added ones as for Alpaca's own. That needs the first prices of the new companies.
  - *The same for wrong closes* (sketch): `configs/daily_close_fixes.csv` has 392 of 779 rows for reserved companies. They could move beside the reserve list in the same way: `load_close_fixes` joins a second file, `reserve check` counts what is left in the public one. Two costs: 62 of those rows lie on days the agent may see, and it would read the wrong closes there; and the names stay in the public git history.
  - *Not looked for:* breaks under 20% (so no missing ordinary dividends), on busy days, or outside a ticker's months as a member.
- **The research agent's own folder** (`experiments/agent/`) is deployed since 2026-12-22, 22:26 ET. Limits that stay: if the agent deletes its registry, that is
  noticed, but not how many trials since the last merge were lost; the launcher's alerts reach Discord but not the daily review.
- ~~Recording: keep dated asset flags, stop recording live bars and quotes~~: deployed 2026-12-23, 01:16 ET (`docs/progress_archive.md`, "The night of 2026-12-23"). Left over:
  - `data/options/history.parquet` and `data/odd_ideas/` (`vix.csv`, `vix3m.csv`, `DGS10.csv`) still hold data from FRED and Cboe; their terms, as we read them, don't allow that. The script that downloaded the first no longer runs, because it needs the removed `yfinance` package.
  - ~~`fredapi` and `FRED_API_KEY` are unused~~: removed 2026-12-23. A `FRED_API_KEY` left in `.env` is ignored.
  - One year of fresh data decides little: even a true Sharpe of 2.0 passes only about 20% of the time.

## Before the first real $1,000 (review of 2026-12-23)

The gaps with file, line and example: [`live_readiness.md`](live_readiness.md). The order is a judgement.

- **Done, running from version 791ee63 on:** a halt keeps protective stops and still closes intraday positions; the daily loss limit is checked all day, also for daily sleeves; and `flatten`, the loss limit and shares held over a night ask about splits on their first day. Fractions of shares go out with 9 decimals, rounded down; orders under $1 are skipped, and tiny leftovers don't block a sleeve; order types that fractions don't allow are refused; Alpaca's own words are shown when it refuses an order, and a blocked account buys nothing.
- **First, small:** invest about 95% of the account.
- **Then, medium:** exits that didn't fill get a new price the same day. A command enters splits and sales by hand. The split check of `flatten`, the loss limit and shares held over a night (built 2026-12-23) also covers the days after a split's first, and new symbols. The approved amount of money, a weekly loss limit and a daily limit on orders are enforced. Fractions are used in backtest and paper alike.
- **Last, large:** a computer that is always on, an outside check that it is alive, and a stop button on the phone.
- **After that** the four weeks of rehearsal at the stage-1 capital (about $1,000) begin, with one sleeve and exactly the live settings. The gates of SPEC 12.3 stay: three months on paper, chaos tests, a written note.
- **Can wait:** booking dividends, the tax export.
- **For the owner:** the numbers for the live limits, among them one for the loss since the account's high.
- **Ask Alpaca:** may this account send auction orders? When does a split show in the account? Does the equity of the last close change with deposits?

## Which known effect deserves a main test in January 2027? (2026-12-23)
**On the assumptions below none is above 10%, and on the company reserve alone none is above about 4%.** The first checks could have changed that for rows 1 and 2; both said stop on 2026-12-23. **So no candidate is left for January** (reading and arithmetic; no returns looked at, no trials). Judged at 10 points, so t 2.83 is needed. In bps a trade, or a month where stated; *t* is the expected value after 1x costs.

| | Idea | Gain before costs / round trip (assumed) | t | Chance | What would change it |
|---|---|---|---|---|---|
| 1 | **Filing gaps, rule A,** all 2,832 events | 12 / 20 (measured: 29.9) | -1.0 (-2.2 at the measured cost) | **closed** | nothing at these costs: its cost-only check said stop on 2026-12-23 |
| 2 | **Insider purchases,** second sample, 1,692 events | 12 to 18 / 19 (measured on the seen events: 31.7 / 28.3) | -1.2 to -0.2 | **closed** | nothing: `insider-real-costs` said stop on 2026-12-23 |
| 3 | Sharp falls without news | 8 / 15 | -0.3 | 0.2% | a real news source; "no 8-K" is a weak stand-in |
| 4 | Index additions | 20 / 18 | 0.0 | 0.4%, almost all luck | nothing: about 100 events |
| 5 | Spin-offs | 0 / 25 | -0.3 | 0.2%, luck | nothing: about 80 events |
| 6 | Buyback announcements | 0 / 18 | -0.8 | under 0.1% | - |
| 7 | Earnings drift with filing times | 5 / 18 | -1.2 | under 0.1% | evidence after 2016 outside tiny companies |
| 8 | Low volatility, no lottery stocks, long only | 10 / 6 a month | -1.9 | about 0 | - |
| 9 | Same-month seasonality | 15 / 17 a month | -2.0 | about 0 | evidence after 2011; also needs holds of a month |
| 10 | Run-up before dividends | 7 / 17 | -3.0 | about 0 | - |
| 11 | Overnight against day | 3 / 13 a night | -18 | 0 | - |

- *Assumptions, most of them guesses:* published gains lose 58% after publication; each true gain is uncertain by 2 to 40 bps; noise 2.5% (insiders), 3.5% (gaps) and 6 to 8% (rows 3 to 6) a trade, and in rows 7 to 11 1.2 to 2.5% a day per stock, correlation 0.02, plus 3 to 8% a year against SPY.
  Rows 8 to 10 also lag SPY like the average mid and small cap (9.4 against 15.2% a year, measured on the open half; row 7 leaves this out and is flattered). With a gain of 20 instead of 12, row 1 had 9% at the assumed cost.
- *Always holding* (third test) hardly touches rows 1 and 2, which sell the same day. It hurts 8 and 10, and doesn't cover 9.
- *Not the reserve:* rows 1 and 2 keep their promised samples on both halves. Studies saw both halves for 3, 6 and 7 as well.
- **Plan for January:** no candidate is left. Insiders and filing gaps were both stopped by their checks on 2026-12-23. The points stay unspent, and nothing is tested just to use them.
- *Sources, read in part:* [McLean and Pontiff](https://econpapers.repec.org/RePEc:bla:jfinan:v:71:y:2016:i:1:p:5-32) (58%), [Keloharju, Linnainmaa, Nyberg](https://www.aqr.com/-/media/AQR/Documents/AQR-Insight-Award/2015/AllSeasons20141219pdf.pdf) (same month, long minus short: 0.73% a month in small stocks 1963-2011, but over 2003-2011 t only 1.75 for all kinds of stocks together), [Martineau](https://cfr.ivo-welch.org/published/papers/martineau2021rest.pdf) (earnings drift gone).
  *Only abstracts, blogs or search results seen:* [insiders](https://clsbluesky.law.columbia.edu/2026/09/22/when-are-insider-purchases-credible-signals-of-private-information/), [8-K reactions](https://academicnewsletter.sufe.edu.cn/info/410861) (good news is overbought, corrected up to the next earnings report), [reversal](https://alphaarchitect.com/2022/06/short-term-momentum/), [index changes](https://ideas.repec.org/a/bla/jfinan/v80y2025i2p657-698.html) (under 1% in the last decade), [dividends](https://alphaarchitect.com/2011/10/dividends-can-pay-without-paying), [lottery stocks](https://www.nber.org/papers/w14804), [overnight](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf), [spin-offs](https://aaltodoc.aalto.fi/items/2205e355-7665-4f76-94ff-034354473fd6).
  *Not found:* results after publication for US dividend months, for the same month after 2011, and for insider purchases by company size.

## Which idea deserves a main test in the first quarter of 2027? (2026-12-27)
**Decision: no main test is planned for the first quarter of 2027. The question is opened again if a clearly better idea appears.** Reading and arithmetic only, checked by a second reader: no return computed, nothing registered, no trial, no points spent; the count stays at 32,482. Points aren't scarce (200 a year, 10 for the easiest test); data nobody here has used are.

**Why none:** ten unused years show a gain only if it is about 0.9 times its yearly swing (an even chance in the first of the main test's three parts, [less with all three](#safeguards-and-new-data)). No idea whose data are still unused comes near that, and those that look strong were picked on the years a test would use. Fourteen designs with many small bets were searched the same day, with the same answer ([figures](own_ideas.md#designs-with-many-small-bets-do-they-give-a-test-enough-power-2026-12-27)).

| The three nearest | Chance to pass if half the published gain is real | Why not | Look again when |
|---|---|---|---|
| **Large new listings before index funds buy,** open of day 2 to close of day 5 ([details](#looked-at-and-dropped-without-a-test-2026-12-22)) | at most about 9% with equal positions; 16 to 20% with smaller positions in wild listings and the kindest assumptions. Overall 1 to 2%, a judgement | See below | The paper's gain for these listings *alone*, open of day 2 to close of day 5, before costs, is at least 765 bps (1,030 if wild listings gain more) |
| **European funds after their home close,** held one session ([details](#brief-trades-in-very-liquid-funds-2026-12-25)) | 12 to 25% in the first of the main test's three parts. Overall about 1%, a judgement | The source ends in 2004, and the Asian relative earned about 1.2 bps here | A source from after 2015 shows 48 bps a case with 33 cases a year, 62 with 21 |
| **Month-end switch between SPY and Treasuries** ([entry](research_journal/2026-12-22-month-end-abroad.md)) | On new days an even chance takes about 28 years if the whole gain is real, about 114 if half is | All years are used, in the US and in four countries; since 2016 little is left abroad (+0.6% a year, t 0.64) | Only new years count. Its shadow collects them |

- **New listings, why not yet:**
  - The [paper](https://academic.oup.com/raps/article/16/2/163/8416725) (abstract read) compares with *other* new listings, not with cash or SPY, and from the close of day 1, a night before we could buy. Number of cases and t aren't known to us.
  - A fund house says that its sample is 2017 to 2023 and relatively small ([article](https://avantisinvestors.com/avantis-insights/russell-index-reconstitution-impact)). So a test on those years is no second proof. Since 2024 we count 43 listings; on those alone the chance is about 1%.
  - Since 26 May 2026 the Russell indexes also add the largest new listings after day 5 ([notice](https://www.lseg.com/en/media-centre/press-releases/ftse-russell/2026/ftse-russell-introduces-ipo-fast-entry-enhancements-for-russell-us-indexes)). Past data can't say what that changes.
  - *Next step, without a price:* read the full paper. Below the condition it stays closed. At or above it, first measure spreads on days 2 and 5. Even then it is about an even chance.
- **A fixed book of weak ideas:** no, as [before](#one-book-of-several-small-gains-2026-12-25). It takes at least nine unrelated ideas with figures of their own; three fit the rules, and nearly all their gain is the new listings.
- **Everything else:** holds above seven sessions can't have a main test that leads to a promotion; the two frozen models are read once, on 2028-01-10; within the day and in options costs exceed the half we count in every class of the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24).
- *Not checked:* the paper's tables. New sources were looked for only for these three ideas; the list ["Look again when..."](search_map.md#look-again-when) is gone through once a month anyway.

## Nine areas reviewed: what deserves work, and what doesn't (2026-12-27)
Nine areas of possible work were reviewed. **Nothing was built, and no rule or limit has changed.** Reading, calculations and simulations on made-up returns: no backtest, nothing registered, the count stays at 32,482. AI agents wrote it and others checked and corrected it. **No person has reviewed it.**

**In short:** no new strategy came out of it, and there is no urgent build. The largest known gap between paper and backtest is how much gets bought, not the price. Ten years of data are too few to show small gains or smaller falls. The order in each table is a judgement by urgency, cost and fairness of the test, **not by size of benefit**.

### Execution, costs and reliability

| # | Opportunity | Evidence | When, first step | Stop when |
|---|---|---|---|---|
| 1 | **The switch that lets purchases wait for the sales** | About 95% invested instead of about 55%, counted on a backtest's holdings, not measured in the account. Gains and losses both grow; a better return for the risk isn't shown | **Open again,** [decided by 2027-01-14](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments). The review ranked it first, before its last finding ([below](#the-demotion-rule-removes-healthy-strategies-too)) was weighed | The published rule: under 70% invested, or more than 2 in 10 purchases not made |
| 2 | **One failed request to the broker must not switch off other protection** | Shown in simulation only; how often it happens is unknown | Installed after 02-10 at the earliest, so that both looks at the switch, if it comes, measure one version | Nothing, before real money. For paper alone it can wait |
| 3 | **Compare each of the champion's fills with the quote of that second,** not with the opening price | A fault of 2 bps would show in about 11 mornings instead of about 270 (from 12 fills, so rough). It finds faults of ours and of the simulator, not what a real broker charges | Any time: a separate script that only reads, on a copy | Half-spread within 2 bps of the measured 9 to 11 after 60 orders: then only monthly |
| 4 | **An alarm from outside** when the computer is silent | Today every alert comes from the same computer. It reports, it repairs nothing | With a version after 02-10; first a test signal for a week | More than one false alarm a week |
| 5 | **Ask Alpaca: does a live order sent before the open join the auction, or pay the quote?** | About 5.5 or up to 15 bps a side for $10,000 orders; at most about 10% of the account a year for the champion's own rules, fully invested. Alpaca's staff point to the dear case ([2024](https://forum.alpaca.markets/t/frustration-with-the-execution-of-pre-market-orders/13787), [2026](https://forum.alpaca.markets/t/considering-alpaca-elite-have-questions/18680), extracts), so probably no gain, only certainty | The question any time; about ten small real orders only once live trading is approved | A clear answer, and ten fills that agree |
| 6 | **A second line "at 9 bps"** beside the charged 4 | A challenger that trades large stocks at the open as often as the champion would have a head start of about 5 to 8% a year over the champion's account | After 01-28, before a challenger's clock starts ([known limit](#what-the-champions-costs-really-are-2026-12-25)) | No challenger that trades at the open |
| 7 | **A way to send orders near the close** for daily strategies | Half-spread 1.6 bps at 15:57 against 8.7 at 09:31 (measured) | When a strategy that needs it has passed | No strategy passes |
| 8 | **Alpaca's own execution reports** | Would show the share of the spread really paid. Saves perhaps $7 to $75 a year on $1,000 to $10,000 | August's from 2027-03-01, all three months from 05-01 | Over 80% of the spread is paid |
| 9 | **A computer that is always on** | Removes the largest risk with real money: nothing sells while it is off | Before real money, not for paper | None; SPEC 12.6 asks for it |

**Building costs in from the start** mostly exists: the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), the cost tables, and planning large-stock strategies near the close.

### Combining strategies, smaller falls, long holds

| # | Opportunity | Evidence | When, first step | Stop when |
|---|---|---|---|---|
| 1 | **A yardstick for "smaller falls":** beside each result, SPY with Treasury bills at the same swing, and its worst fall | Shows whether a rule offers more than owning less SPY. It lowers no fall by itself | It is decided which loss in dollars is bearable ([table](known_approaches.md#how-much-spy-a-table)) | Only the largest gain counts |
| 2 | **The demotion rule's false alarms** | Next section | It is decided which rate of false alarms is acceptable | The strict rule is preferred |
| 3 | **Write down how to combine before there is anything to combine** | Prevents a later search for flattering weights | One paragraph: only strategies that passed alone, weighted equally or by their swings, set once a year, never by recent results | - |
| 4 | **Long holds: keep the [list of repairs](roadmap.md#builds-that-would-open-new-tests), build nothing** | We can explore holds up to 126 sessions, not prove or trade them. In stocks they weren't tested, so they haven't failed | An idea whose kept gain is at least about 0.9 times its yearly swing | The sum fails, as for every idea so far |

- **Combining needs proven strategies, and we have none.** To reach SPY's Sharpe of 0.85 it takes 3 unrelated strategies of 0.5, or 9 of 0.3; at a correlation of 0.1 it takes 4 and 37.
- **"Similar return, much smaller fall" can't be shown with ten years.** In made-up markets the deepest fall reveals a real benefit in 12% of cases, the Sharpe in 23%; less if wild times pay more. A new test wouldn't cure that. Owning less SPY lowers the fall without any proof.

#### The demotion rule removes healthy strategies too
The champion is judged every evening from session 10 on: out if it is below the 5th percentile of its backtest, or 15% below its high. The project's own code was run on made-up strategies that behave **exactly** like their backtest:

| Yearly swing | Falls more than 15% within a year | Below the 5% floor on at least one evening | **Removed by either within a year** |
|---|---|---|---|
| 7% | 3% | 27% | **27%** |
| 12% | 17% | 26% | **32%** |
| 17% (like SPY) | 35% | 26% | **43%** |
| 25 to 26.5% (like the champion as it buys today, about half invested) | 65 to 71% | 21 to 28% | **67 to 73%** |
| 35% (like the champion, fully invested) | 82% | 25 to 28% | **82%** |

- **So the champion would probably be demoted within a year even if nothing is wrong with it, with the switch or without:** about 70% as it buys today, 82 to 84% fully invested, whichever reference is used. The switch adds roughly 10 to 15 points. The 15% limit does nearly all of that, the floor hardly matters.
- **How sure:** the level depends on the made-up world, the order doesn't. These years have calm and wild spells. With plain, even days the 15% limit alone strikes in 79 to 86% of years as it buys today, and in 94 to 96% fully invested. Partly known before: of one-year stretches drawn from an earlier run with the new purchase rule, [91%](research_journal/2026-12-24-demotion-reference.md#pre-registration-written-before-the-run) fall more than 15%. The swing for today is that of the old reference run (26.5%) or an estimate (25%), not measured in the account.
- **The 5% holds for one evening, not for a year of evenings.**
- **The 15% limit stays.** It is also a protection, and strictness is a fair choice. Any loosening would need the owner's explicit yes.

**Would a gentler rule do better? (2026-12-28)** Simulated on made-up returns only, no backtest; a second agent rebuilt it with a script of its own. **No limit was changed.** Share removed within a year (252 sessions); ranges cover four runs:

| Yearly swing | Rule | Healthy (Sharpe 0.48) | Edge gone (0) | Losing (-1) | Broken (-3) |
|---|---|---|---|---|---|
| 26.5% (the champion as it buys today) | Today: 5% floor and 15% fall | 72 to 73% | 82 to 83% | 97 to 98% | 100% |
| 26.5% | Floor for the whole year, 25% fall | 33 to 34% | 44 to 46% | 78 to 79% | 100% |
| 26.5% | Floor for the whole year, fall limit from the own backtest (about 40%) | 11 to 13% | 15 to 18% | 34 to 39% | 90 to 95% |
| 12% | Today | 31 to 33% | 42 to 43% | 74 to 75% | 100% |
| 12% | Floor for the whole year, 25% fall | 7 to 10% | 12 to 13% | 30 to 33% | 92 to 93% |
| 12% | Floor for the whole year, fall limit from the own backtest (about 20%) | 10 to 14% | 16 to 18% | 36 to 40% | 90 to 93% |

*Floor for the whole year* and *own fall limit* are each set so that 5% of years drawn from the backtest break them.

- **None of the rules tried reliably tells "healthy" from "edge gone" within a year:** the shares removed differ by 4 to 13 points. With daily returns alone and an even swing, no rule can get beyond 19 points; with 5% of the healthy ones removed it catches at most 12%. If each day's true swing were known exactly, the ceiling in this made-up world would be about 32 points. To be wrong in 5% and right in 80% of cases takes about 27 years with an even swing.
- **The gentler rules tried miss more losing strategies,** and those they remove have fallen further. At a swing of 26.5% the worst 1 in 20 healthy ones were down 27 to 28% (25% limit) or 38 to 39% (own limit) when removed or at the end of the year, against 19% today.
- **A smaller swing has the same effect as a looser limit.** A swing of 12% instead of 26.5% removes fewer healthy ones (about 32 instead of 72%) with the limits in the file unchanged, but also fewer losing ones (75 instead of 98%). At 26.5% a limit of 33% does the same (30% healthy, 70 to 71% losing). A smaller swing also earns less in proportion.
- **Other made-up worlds,** healthy ones removed at a swing of 26.5%, then 12%: today 71 to 87% and 31 to 38%; whole-year floor with 25% 32 to 39% and 6 to 11%; with the own limit 10 to 15% and 9 to 15%. The order of the rules at 26.5% stays the same.
- *Limits:* the healthy strategy has the same true Sharpe as its backtest; no costs, and no gap between paper and backtest. The rows with an own limit move most, because each run had only 24 made-up backtests (120 in the second agent's).

### Safeguards and new data

| # | Opportunity | Evidence | When, first step | Stop when |
|---|---|---|---|---|
| 1 | **Let the year on paper compare with the strategy's own benchmark,** in a corrected form. **A proposal, not a decision** | Next section | Before the first main test that names a strategy config is registered. No idea is ready, so waiting costs nothing | Dead gains pass in more than 12%, whatever benchmark is declared, or really strong rules gain fewer than 10 points |
| 2 | **Older prices** ([Sharadar](https://www.sharadar.com/pricing), $299) | 13 more unused years: in the first part of the main test alone, a true extra Sharpe of 1.0 would pass in 79 instead of 63 to 66% of cases | Only with a written, frozen rule of our own that expects at least 0.8 after costs | No such rule: never buy |
| 3 | **Did the champion's falling stocks have news?** | Tested once with company filings instead of news: [no better than a placebo](research_journal/2026-12-23-explained-losers.md). A second study was [closed on costs](research_journal/2026-12-22-filing-gaps.md), not run. At best a lead; chance 2 to 4%, a judgement | Free, a count without returns: how many of the picks had news that our filings miss, up to the research cutoff. One more column since 2026-12-28: new news, only repeats of old news, or none ([why](own_ideas.md#five-small-ideas-tax-losses-old-news-month-end-2026-12-28)) | Under 2 or over 8 of 10 had news, or half of the tags or times are wrong |

**The research test stays as it is.** *Extra Sharpe* = yearly gain over the benchmark / yearly swing of that gain. Checked with the project's own functions on made-up returns, ten unused years, rules that follow SPY / rules unrelated to it:

| True extra Sharpe | 0 (useless) | 0.5 | 1.0 |
|---|---|---|---|
| Passes the main test and the robustness checks | 0.04 / 0.06% | 3.8 / 3.8% | 36 / 37% |
| Passes everything, the year on paper included | about 0.003 / 0.001% | 0.4 / 0.1% | 6 / 2% |

The figures for useless rules rest on two or three passes in almost 5,000 tries each, so only their size is known.

- **The main cause is short history:** even one plain test at 5% finds a true 0.5 in fewer than half of the cases. An earlier simulation with other assumptions [says the same](search_map.md#how-often-would-a-real-gain-pass-simulated-2026-12-26).
- **"About 0.9 times the swing for an even chance"** in our other notes covers the first of the main test's three parts. With all three, costs and the robustness checks, 1.0 isn't enough for a rule that trades every week, as assumed here. For [holds of months](#what-a-test-of-holds-for-months-would-find-2026-12-25) it still fits: there a true 1.0 passed all three parts in 61%.

#### Proposal, not decided: what the year on paper compares with
Today a challenger must beat the champion, which is itself no proven winner. So the bar depends on what the champion happens to do. Chance to pass this one step, in % (made-up returns):

| Rule | Follows SPY, tested against SPY: 1.0 / 0.5 / gain died | Unrelated, against cash | Follows SPY, but declares cash |
|---|---|---|---|
| Today, champion about half invested, as now | 27 / 20 / 12 | 11 / 7 / 4 | 27 / 20 / 12 |
| Today, champion by its published test (Sharpe 0.59, swing 24%) | 25 / 16 / 10 | 9 / 6 / 3 | 26 / 16 / 10 |
| Today, champion almost fully invested | 9 / 6 / 4 | 5 / 4 / 2 | 9 / 6 / 4 |
| Today, champion in cash | 49 / 40 / 31 | 47 / 31 / 15 | 50 / 40 / 32 |
| First version: beat the own benchmark (**has two holes**) | 43 / 24 / 10 | 44 / 25 / 10 | 49 / 39 / 29 |
| **Corrected form** | 38 / 22 / 9 | 40 / 23 / 10 | 27 / 14 / 6 |

- **Corrected form:** better than its own benchmark with 90% certainty, also after its share of SPY is taken out, and inside its backtest's range on both sides. **Only while the champion hasn't passed a main test itself.**
- **The two holes:** a rule that moves with SPY could declare cash and pass on SPY's rise alone; and a worse strategy could replace a proven champion.
- **The price:** for quiet rules dead gains pass more often (10 instead of 3 to 4%), and a quiet strategy could replace a champion that earned more dollars that year.
- **Before it is final:** it must also take out the share in long bonds and what always holding the same would earn. That wasn't simulated. It is a protected change with its own reviews, and the owner decides. The finished studies stay closed either way.

### Judged not worth it, so that nobody repeats it

| Idea | Why not |
|---|---|
| Rescuing failed strategies by cheaper trading; patient limit orders; moving the champion to 09:45 or the close | [Looked at before](#would-the-same-signals-earn-more-if-they-were-traded-better-2026-12-26). Limit orders kept only 13 to 40% of the half-spread, and the missed orders ran away by 51 bps |
| A better model of our own price effect; splitting orders | Too small to matter at $1,000 to $10,000 |
| Learning real costs from paper profit or from more paper fills | They are simulated |
| Paid real-time data ($99 a month), the paid order plan ($30,000 deposit) | Too dear at this size |
| An optimiser, a risk or correlation model across strategies | Nothing to combine. In a published comparison none of 14 methods consistently beat equal weights ([abstract](https://econpapers.repec.org/RePEc:oup:rfinst:v:22:y:2009:i:5:p:1915-1953)) |
| Moving money to recent winners | Helps only if most strategies are useless; among good ones it mostly hurts (made-up data). With four useless ones, the best of 24 such rules looks 0.35 of Sharpe better by luck alone |
| Volatility targeting, trend or asset mixes once more on the same funds | Those years are used, and the test is too weak |
| The main test, walk-forward or models for long holds | Not before an idea passes the sum |
| Lower thresholds; a false discovery rate; testing families first; pooling all evidence; one test for holdout and paper year | Each finds more winners mainly by letting more luck or faded gains through |
| "Better than cash with half of SPY's fall" as a pass | 45% SPY and the rest in bills, without any skill, would pass in 38% of cases |
| Several looks at new days | Two early looks save about 0.3 years on average; without a correction they double the luck |
| Taking out robustness checks that overlap | Harmless, but gains nothing |
| News read by a language model as a signal | Fading fast: Sharpe (bought and sold short) 6.54 at the end of 2021, 1.22 in 2024, nothing left at 20 bps a round trip ([paper](https://arxiv.org/pdf/2304.07619v6)) |
| Dated news now ([Benzinga through Massive](https://massive.com/partners/benzinga), $99 a month; [Tiingo at QuantConnect](https://www.quantconnect.com/data/tiingo-news-feed), listed as free) | Only after the free count above, and if a source after 2015 also shows a gain |
| Buying estimates, option quotes, short interest or fund flows | No figure after costs for somebody who only buys, too small, or old |
| More work on earnings drift, filing text or attention | Drift is [gone](https://cfr.ivo-welch.org/published/papers/martineau2021rest.pdf), since 2016 in tiny companies too; the others don't cover their costs |

### Twelve areas looked at again (2026-12-28)
Exploration only: nothing was built and no limit changed. Most of the twelve are covered above. Only the simulation of the [demotion rules](#the-demotion-rule-removes-healthy-strategies-too) was checked by a second agent, the rest by nobody. What is new:

| Area | Verdict |
|---|---|
| Planned against actual holdings | Risk limits exist. A search of `walkforward/monitoring` and `walkforward/live` (not a full read) found no daily line that compares the share meant to be invested with the share really invested. Planned after 2027-02-10 |
| How long strategies survive | Can't be studied yet: there are no proven strategies |
| Demotion judged for the whole portfolio | Needs several proven strategies; there are none |
| Order size by market depth | Little effect at $1,000 to $10,000 |
| Ranking the research agent's ideas by what a test could teach and what it costs | Not started |

**Limits of the review of 2026-12-27:** simple made-up worlds with steady gains; ten *unused* years, which we don't have for relatives of what we tried. Some papers, prices and forum pages were read only as abstracts or extracts. How often requests fail was not counted.

## Options: what is left to try? (search of 2026-12-23)
Reading, small queries and arithmetic, no return computed. "Chance" is our guess that the idea reaches t 2.5 after costs. The category stays open; these are single ideas.

**Tested and closed**

| Idea | Why it failed |
|---|---|
| Weekly put selling, put spreads over five sessions | -$2.7 a trade before costs without the market's part, against $10.28 of costs |
| Seven 30- to 45-day rules | A premium until 2013, none since |
| Four rules held to expiry | No premium before costs (t -0.20 to 0.25 for three of them); iron fly -$3.60 before $10.54 of costs |
| Stormy put spreads, Fed straddles, trend call spreads, crash insurance | Only SPY's own rise, or less than the spread |
| Hedged skew | Five sessions: +$6.93 before $11.97 of costs, only +$1.20 (t 1.93) without interest on the short sale. To expiry: -$0.66 before $12.47 |
| Dear against cheap options, calls after a fall or after fear | Nothing before costs, or only SPY's rise |
| Weekend put spreads | +$3.06 before $6.39 of costs, +$0.68 when held to expiry |
| Calendars and diagonals | Shelved: $13 to $40 of costs a trade |

**Weighed now**

| Idea | Chance | Main obstacle |
|---|---|---|
| ~~Dealer gamma and the last half hour of SPY~~ | was 2%, **closed 2026-12-23** | +0.80 bps before 2 of costs (t 0.80), purchases alone negative. The published size is ruled out (`2026-12-23-dealer-gamma`). Sorting single stocks this way is published at Sharpe 1.76 at a quarter of the quoted spread (2012-2019, read in part), but needs shorting and open interest per stock |
| Volatility gap between calls and puts, or skew, to pick stocks | 1% (2% in the search of 2026-12-24) | About two thirds of the published gain is the fee for borrowing the stock; the bought side has nearly gone since 2015 ("One search per trading style" below) |
| Implied less realised volatility to time SPY | 0.4% | Too few independent periods |
| Call against put volume to time SPY | 0.4% | Same |
| Put spreads of 1 to 7 days, weekly calendars, same-day iron flies | under 0.1% each | Costs. Calendars aren't allowed on index options, same-day trades need quotes within the day |
| Straddles before earnings, iron flies over them | about 0; iron flies looked at again 2026-12-24: 5% as a lead, **closed, not run** | +3.34% published before costs, against about 5% of the premium in costs. That figure is for *buying*, from 3 days before to the announcement date ([Gao, Xing, Zhang 2018](https://ideas.repec.org/a/cup/jfinqa/v53y2018i06p2587-2617_00.html), abstract). Selling over the report is published at 8% (7 to 18% by group) before costs, but at quoted prices neither side earns on average ("One search per trading style" below) |
| Pinning at strikes, early exercise around dividends, fall in volatility traded with shares | about 0 | Too small or already gone. Early exercise was looked at again on 2026-12-24 with newer studies, and dropped again: [`own_ideas.md`](own_ideas.md), "The dropped ideas" |

**What remains open in options:** nothing that is ready to test. The nearest, iron flies over earnings, was closed on 2026-12-24 without a run ("One search per trading style" below); no other idea found so far has a chance above 3%, the eight of 2026-12-25 ("Looked at and dropped without a test" below) and the 19 of 2026-12-26 (next section) included. Things that could change that:
- quotes of single-stock options, for trades around earnings (paid; the DoltHub source below only for a rough check);
- quotes within the day, for same-day trades. Alpaca serves no past ones (checked 2026-12-24, below), so they would have to be bought.

**DoltHub [`post-no-preference/options`](https://www.dolthub.com/repositories/post-no-preference/options): rough checks only, never proof** (checked 2026-12-23, 12 stocks fixed beforehand plus 3 small ones, 22 dates). CC BY-SA 4.0; origin not stated.
- *Good:* prices are consistent (about 0.8% of call/put pairs break parity by more than 0.2% of the stock price), close to our other SPY source, and quoted around the close (SPY about 16:15). Delisted companies stay in up to their last days, but less often than survivors.
- *Thin:* usually 3 expiries (about 2, 4 and 8 weeks), strikes within about 30% of the price, no volume or open interest. Mon/Wed/Fri until about September 2024, then daily; 2019 is weekly.
- *Traps:*
  1. Exchange holidays carry a copy of the day before, and 2019 rows are dated on the weekend after.
  2. Only 12-66% of contracts reappear on the next date (six pairs of dates), so most trades have no exit price.
  3. SIVB's quotes stop on 2023-03-08, before the collapse: short-option losses would be missing.
  4. Implied volatility -1 means "not computed".
  5. A timed-out query can return part of the rows: check the status.
  6. Coverage is patchy (GPRO never appears).
- *Spreads* at the money, 7 to 45 days, median in % of the mid price: SPY about 0.8, large companies 4.3, mid 8.4, small 12, without March 2020 (0.9, 4.5, 8.9 and 14 with it).
- *Use for:* spread and premium levels, implied volatility levels, "can this pay its costs?".
- *Not for:* backtests, short options, exits, expiry week, fills.
- *A $1,000 account:* of the large and mid companies checked, one contract is only affordable on cheap stocks: WEN about $85, BAC about $105 over all dates and $156 to $187 in December 2026. That is 8 to 19% of the account.
- *Terms:* small requests only, no bulk copying.

**What our broker allows** (Alpaca's pages on [index options](https://docs.alpaca.markets/us/docs/index-options) and [options trading](https://docs.alpaca.markets/us/docs/options-trading-overview), read as summaries)
- Spreads need level 3. The paper account has it; a live account must apply. No uncovered short options.
- Index options (SPX, SPXW, XSP, VIX, DJX) are listed: settled in cash, exercised only at expiry. Allowed are puts sold against cash (level 1), calls and puts bought (level 2), and spreads with a limited loss and one expiry (level 3), so no calendars.
- Options on shares and funds: on expiry day no new orders in expiring contracts from 15:30 on, and the broker may close positions. This limit doesn't hold for index options: expiring SPXW and XSP trade until 16:00.
- *Unconfirmed:* whether our account can switch index options on, and whether an account under $2,000 may trade spreads.
- *Settled 2026-12-24:* Alpaca serves no past option quotes (`/v1beta1/options/quotes` answers 404, although its [data page](https://docs.alpaca.markets/us/docs/historical-option-data) lists quotes from February 2024). Recording our own was weighed and dropped: the free `indicative` feed is, in Alpaca's words, "not actual OPRA quotes", so it can't show what a trade costs. A new reason would be paid OPRA quotes.

## Strategies with a capped loss: could one beat SPY clearly? (2026-12-26)
Question: can options, or a small stake beside bills, earn much more than SPY for the same deepest fall? Reading, arithmetic and made-up markets. No return was computed from our data, no trial logged. *e* = estimate. **None of 19 ideas passes (5 published, 14 our own), so no test is planned. These are single ideas; the category stays open.**

**A capped loss is a shape, not an edge.** It changes how results are spread, not their average. Ask first for the gain as a share of the stake. Made-up even bets beside bills at 3.5%, 50 a year for ten years:

| Stake, share of the account | Gain per bet after costs, share of the stake | Typical gain a year | Deepest fall, average / bad case | Bets to show it (even chance) |
|---|---|---|---|---|
| 2% | 0 | 2.5% | 35 / 50% | never |
| 2% | 5% | 7.6% | 28 / 39% | 3,200 (64 years) |
| **2%** | **10%** | **13.3%** | **23 / 31%** | **800 (16 years)** |
| 2% | 20% | 25.2% | 17 / 22% | 200 (4 years) |
| 5% | 0 | -2.7% | 73 / 90% | never |
| 5% | 10% | 24.9% | 52 / 68% | 800 |
| 10% | 5% | 4.6% | 89 / 98% | 3,200 |

- SPY in made-up markets: 9.4%, fall 39 / 64% (bad case = one decade in ten). So a clear lead with a smaller fall takes about **10% of the stake after costs, on 50 independent trades a year**. No option rule tested here came near that.
- *These are even bets. A bought option wins less often and more at a time.* At a 2% stake and a gain of 10%, bought calls held to expiry typically make 11.7% a year with falls of 38 / 52%, and need about 1,700 trades to show it; straddles need about 460 (normal moves).
- The cap holds per trade, not for the account: with 5% stakes and no edge it falls by about three quarters.
- *Small accounts:* 2% of $1,000 is $20. A $1-wide spread costs about $50 and loses 4 to 8% of that to spread and fees (*e*).

**Who is paid?** Until about 2012 the sellers. Since then the profit per unit of risk of traded S&P 500 options, beyond the market's own, has been about zero (+0.09 a year for the buyer, -0.6 before; [Dew-Becker and Giglio 2025](https://www.chicagofed.org/-/media/publications/working-papers/2025/wp2025-17.pdf?sc_lang=en), read in part, before costs; options bought monthly and held one month, up to 2022). There a buyer pays about a fair price plus the spread: a small loss. **For one-year options this isn't measured.** Long lives carried less extra price than short ones, but still some: clear up to six months, weak from six to twelve ([New York Fed, 1996 to 2023](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr736.pdf), read in part). In single stocks buyers still lost: the average one-month straddle about 5% a month before costs ([Heston and others](https://www.acem.sjtu.edu.cn/sffs/2021w/pdfs/3.pdf), 1996 to June 2019, tables read).

**How little Alpaca's option history can show.** It starts in February 2024, about 2.4 years up to the research cutoff, and has trades but no past quotes. Smallest gain with an even chance of showing, as a share of the premium (normal moves, held to expiry, before costs; real tails make it worse):

| Trade on | Cases *e* | Straddle | Call |
|---|---|---|---|
| Every session | 590 | 9% | 17% |
| Every week | 123 | 19% | 37% |
| Days with Fed, jobs or price data | 75 | 25% | 48% |
| Every month | 28 | 40% | 78% |
| Fed days | 19 | 49% | 95% |
| Every quarter | 9 | 71% | 138% |
| Early closes | 6 | 87% | 169% |

Our own end-of-day quotes reach further back (SPY and IWM 2008 to 2025, QQQ from 2011), but 26 rules have already used those years, so a new result would count for less.

**All 19 ideas.** *Share* = kept gain (half the published one) / need, as in the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24). A to E are published, O1 to O14 our own.

| | Idea | Why not | What would reopen it |
|---|---|---|---|
| A | One-year calls on SPY, the rest in bills (as K7) | Share 0.08. The nearest miss, see below | An account of about $40,000 **and** the wish to own it as a form of SPY, not as a proven gain. First measure whether the calls are at most one volatility point too dear |
| B | Buy a one-night QQQ straddle every night | Share 0.35 to 0.43, on about $30 a contract (extracts, own conversion). The sources disagree: large in 2022 and 2024, nothing in 2023, about nothing on the S&P. The mirror image in our own test earned $3.60 before $10.54 of costs. Fits from about $25,000 (*e*) | A full table by year, 2022 to 2026, after costs, with at least $70 to $86 a contract, **and** the same sign on the S&P |
| C | Buy a one-night SPY call before Fed, jobs, price and growth data | Share 0.46 on 22% of the premium ([summary](https://www.cxoadvisory.com/equity-options/economic-data-risk-premium-in-short-term-options), extract, middle prices, 2012 to 2023); about 0.1 or less with a [second source](https://www.aeaweb.org/conference/2026/program/paper/Nny5ieGN) (table read): from 2010 to 2024 the index rose no more on Fed, jobs and price days than on others | A split by kind of data after 2015 that shows the index itself rising |
| D | Buy the stock straddles that did best in the last year | Even the best fifth lost 1.55% a month before costs (Heston and others) | A published gain for the bought side after costs |
| E | Stock straddles by yesterday's same half hour | 73 bps a day, 64 of them from the bought side, at middle prices ([Da and others](https://academicweb.nd.edu/~zda/IntraOption.pdf), read in part); a round trip costs about 4.3% (our own median spread for large companies, 7 to 45 days to expiry) | Same as D |
| O1 | One-year calls bought in twelve monthly parts | Twelve contracts, about $47,000 of premium; only less luck with the date | Same as A, with a far larger account |
| O2 | Stake only the interest on one-year calls | 5.0 to 5.4% a year with a fall of about 6%; a quarter in SPY makes 5.3% with 9% (made-up markets). Safe, far below SPY | A wish for safety instead of gain |
| O3 | One-year call paid for by a sold put spread | 9.8% at a fair price, 9.4% with two volatility points: SPY again (made-up markets) | A published gain after costs |
| O4 | One-year calls on a cheap fund, so that one contract fits | Size alone doesn't close it: one IWM contract ($1,767, about $22,600 of shares) fits from about $11,000 to $12,000. But IWM isn't SPY, it swings more, the spread is 3.5%, and the gain can't be shown either. Other funds: thin trading, not measured | Same as A, for that fund |
| O5 | Trend in five markets through three-month options | Trend through straddles trailed plain trend from 2005 to March 2020 (S&P 500 only, read as a summary); 28 months of data | A published gain over plain trend after costs |
| O6 | Straddle on the morning of an early close | 6 cases; needs 87% of the premium | A published figure over many more years |
| O7 | Butterfly at the known strike of a very large quarterly hedge | 4 a year; only commentary, no figure | A published figure after costs |
| O8 | One-year puts on a 3x fund *and* on its inverse | The daily resetting is already in the option's price | A published gain after costs |
| O9 | QQQ straddle bought, SPY's sold with wings | Six legs a night. The nearest test here, IWM against SPY for up to ten sessions, paid $79 of costs a trade and lost $1.63 before them; the one-night form isn't tested | Same as B |
| O10 | Straddle on an energy fund before the weekly oil stocks | No figure; everybody knows the date | A published figure after costs |
| O11 | Straddle on TLT before price data | 12 a year; 28 cases need about 40% | A published figure over many more years |
| O12 | $1-wide call spreads instead of QQQ for the breakout rule | A few dollars a contract (*e*) against $4 to $7 of costs | A much larger gain of the rule itself |
| O13 | Calls instead of a stop order in the champion | Option spreads of 4 to 12% in its stocks | Much smaller spreads |
| O14 | Call bought right after daily income funds have sold theirs | No figure for the buyer; the weekly version was dropped for the spread | A published figure for the buyer after costs |

The reasons for O1 and O4 to O14 are judgement. **Evidence against the idea itself exists only for C, D and E.** A and B can't be shown; O2 and O3 rest on the made-up markets; O1, O12 and O13 fail on size or cost; for O4 to O11 and O14 there is mostly no evidence either way. Chance to pass a main test (*e*): A about 0, B 2%, C 1%, all others under 1%.

**The nearest miss: one-year calls and bills.** Made-up markets, 6,000 decades, sized so that the average deepest fall is SPY's 39%. *Assumed:* bills 3.5%, shares 6.4 points more, volatility that changes, is 14.5% in the middle and rises when prices fall, large single-day moves, values once a month, 1% cost a purchase, no tax:

| | Fair price | One volatility point too dear | Two points |
|---|---|---|---|
| SPY | 9.4% | | |
| **One-year calls at the money** | **10.7%** | 9.8% | 8.9% |
| One-year calls 20% in the money | 9.7% | 9.5% | 9.4% |
| One-year call spread 100/120 (as L9) | 9.9% | 9.5% | 9.2% |
| Three-month calls | 10.0% | 8.1% | 6.5% |
| One-month calls | 8.6% | 5.8% | 3.5% |

- **The lead hangs on one assumption: that falls make the market swing more** (audit, same method). Without that link the calls make 7.7% against SPY's 8.5%, with constant volatility 8.0% against 8.9%. With volatility that changes about a quarter less, closer to the US market since 1950, it is 10.4% against 9.6%. With shares only 3 points above bills, 5.4% against 5.8%.
- *Too small to show:* an even chance takes about 320 years at a fair price, 800 with one point (from the average yearly lead of 2.0 points; from the typical 1.3 it would be about 740). Part of the lead is only more market (1.2 times SPY on average).
- *Too large to buy:* SPY's one-year call near the money cost $3,948 in 2025 (median), so one contract, about $64,000 of shares, needed an account of about $32,000 to $35,000. At SPY's price of June 2026 ($747) it is about $37,000 to $40,000 (*e*).
- *Price today unknown:* two points turn the lead into a loss. The one published test we read is paid for by an exchange and a broker, leaves out costs and still finds a median of 7.57% a year against 7.75% for the index (two- to five-year calls, read in part).
- **Correction for K7 and L9:** both stay closed, but "options are dear" is not shown for one-year calls, and neither is "fair": one-month index options have been about fair since 2012, one-year calls weren't measured. The reasons that hold: the gain can't be shown, and one contract is too large.

**What would change the whole answer:** at least 10% of the stake after costs, on at least 50 trades a year, measured on the bought side. Paid quotes within the day would allow a test, but don't create such a gain.

## One search per trading style (2026-12-24)
Four desk studies: reading and arithmetic, no return computed from our data, no trial logged. They are not finished studies and don't count as such.
- **Every chance is a judgement,** and so are expected gains and noise unless marked *measured* or *published*. "Chance" means t 2.5 after costs, or the idea's own written rule where it has one.
- "(extract)": seen only as a search result or page summary. "The usual loss": 58% less after publication.
- No category is closed. For dropped ideas without a condition in the reports, "Reopen" was worked out from the reason when this list was written.

**Our own ideas** (later the same night) have a page of their own: [`own_ideas.md`](own_ideas.md), with the best ones, all rejected ones and the reason for each. None was backtested. A skeptic cut all six chances it reviewed, and all six are dropped, the last one (preferred shares behind their siblings) for probably too few cases. A second round dropped nine of the ten left; none is ready for a test. Holds of months and the calm core on long history were searched too: 2% at best. Twelve well-known approaches: [`known_approaches.md`](known_approaches.md).

**Open, no result yet**

| Idea | Style | Chance | State |
|---|---|---|---|
| **Own less only in a storm:** once a month, if the market's volatility is in the top fifth of all earlier months, cut the holding to long-run / current volatility, the rest in bills; no borrowing | calm core | 30% as a rule that lowers losses, under 2% as a winner | Published for ten countries, 1982-2019: largest fall 6.6 points smaller on average ([paper](https://static1.squarespace.com/static/531afe04e4b0b17f973f5962/t/5f55fc89f7214e5c42a46baf/1599470734276/Bongaerts%2C+Kang+%26+van+Dijk+-+Conditional+volatility+targeting+2020+FAJ.pdf), read in part; it also borrows in calm months). Draft written, not registered. **Not on the stored Yahoo files** (decision of 2026-12-23 on their terms); waits for the French library's permission. Would hold for months, so it needs an exception to the five-session limit. **Later on 2026-12-24:** **not run.** Chance of smaller falls 15 to 20%, by the skeptic about 12%; in made-up decades its worst fall was between 3 points smaller and 2 points larger than that of a fixed 90% SPY, which needs no proof. What would reopen it: [`known_approaches.md`](known_approaches.md), draft A |

**Ranked, but closed or not testable**

| Idea | Style | Chance | What closed it | Reopen |
|---|---|---|---|---|
| Breakouts of the chip fund SMH from its usual daily range, the rule of `2026-12-22-nasdaq-breakout` unchanged; aggressive version through 3x funds | aggressive | about 5% (2 to 9%) | **Not run: our tests couldn't show it.** About 2 bps a day expected after costs, about 11 needed. The rule is known, and QQQ, which moves with SMH, had been seen. The spread measurement was stopped early on 2026-12-24 and not evaluated: 88 quote windows are stored, five single rows were seen while checking, no average and no return. Original ideas come first | Evidence of at least 11 bps a day after costs on SMH |
| The strongest of five factor funds, weekly | 5 to 7 days | 1% | About 1.6 bps a week after the usual loss ([32 bps a month](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2018/03/Juhani.pdf) published, extract) against 2 to 4 for each switch; ten years show 9 | A long-only result after 2016 of at least 9 bps a week after costs |
| Municipal bond trend, once more | 5 to 7 days | under 1% to be proven | Its years are used up; at half the gain new data need about 40 years | Nothing; it stays a place for idle cash |
| Stock funds follow Treasuries after a bond auction, 13:30 to 14:00 | intraday | 3% | [Published by a trading firm](https://www.vortexcapitalgroup.com/insights/the-1pm-echo-treasury-auctions-are-the-last-living-signal-on-the-half-hour-clock) (extract): 2.7 bps before costs, 1.1 after the usual loss, against 1.3 to 2 of cost; about 5.3 needed. Nearly closed: only 2016-2020 is outside its sample | An independent result of at least 5 bps a trade before costs |
| Inverse bond fund in the three hours before a 30-year auction | intraday | 2% | A futures test lost 5.2 bps a time since 2020 (extract); see "Trades that someone must make at a known time" [below](#looked-at-and-dropped-without-a-test-2026-12-22) | A published gain of at least 10 bps before costs on auctions after 2020 |
| Timing SPY every 15 minutes from many groups' lagged returns | intraday | 1 to 2% | An [outside rebuild](https://github.com/ChuaoD/intraday-market-return-forecasting) (extract, to 2020) breaks even at 1.1 bps a side | A result after 2020 that breaks even at 2 bps a side or more, purchases only |
| Against the Fed statement's move, at the press conference | intraday | 1 to 2% | 49 cases, about 43 bps needed, 8 expected; the chair it belonged to left in 2026 | The same sign over at least 16 conferences of the new chair |
| Korea fund against yesterday's big move in US chips | aggressive | 2%, not before 2028 | Mechanism only since May 2026; about 15 bps expected before 4 to 6 of cost, 44 to 63 needed ([paper](https://arxiv.org/pdf/2608.03703), read in part) | Two years of data. For good: Korea caps the funds, or US hours are shown to carry none of the return |
| Against the 24-hour move before a Fed statement | aggressive | 1% | Published 17.9 bps a meeting to January 2020 (extract); about 7 since (t about 0.5, from a public table); 29 needed | A published result after 2020 of at least 25 bps without the best meeting |
| Shorting small stocks that jump 30% or more | aggressive | under 1% | 220 bps after costs needed; no past borrowing data; shorting is off and impossible at $1,000 | Free count from about March 2027: how many of them Alpaca had marked easy to borrow the evening before (asset flags saved nightly since 2026-12-23). Under 10%: closed for good |
| SPY with a fifth in a trend-following futures fund | calm core | 1% | A gain of 0.05 in Sharpe takes about 220 years to show. It would be a decision to hold something, not a tested strategy | Nothing we can measure |
| AAA loan funds instead of bills for idle cash | calm core | 1% | About 1.4 points a year more, but a similar index fell 8.33% in four weeks of 2020 (extract), together with stocks | Evidence that such falls no longer come with stocks' |
| Iron flies over earnings with a limited loss, large companies, only the half where the options price in the most | options, one night | 5% as a lead, about 2% to hold up | **Not run.** *Against it:* at quoted prices selling straddles lost on average in the S&P 500, 2010-2021; only the half with the higher premium gained, 0.39% ([paper](https://afajof.org/management/viewp.php?n=55300), unit unclear). Selling with a limited loss lost on average in [another test](https://optionalpha.com/we-stopped-trading-earnings-after-we-saw-this-new-research-188320.html) (extract). Buyers lost only about 2% over the last twelve quarters and gained about 45% in four weeks of 2026 ([ORATS](https://orats.com/blog/earnings-straddles-strong-season-2026), extract). *Measured,* 60 announcements, trades counted only, no prices kept: all four legs traded at entry and exit in 41 (last 30 minutes, then first hour); within five minutes, as the first draft asked, in 17; the first draft's filter could be computed in only 10. Expired contracts are listed and served. *Power:* a changed draft would only show a gain of about 8% of the straddle's price after costs; 2 to 3% are expected | Published selling with a limited loss, after real costs, of at least 8% of the straddle's price; or real past quotes bought for another reason |
| Index calls sold over the monthly roll, Thursday to Monday | options | 3% | $0 to $5 a contract expected before about $5 of costs; $12 after costs needed. Published for single stocks only ([paper](https://fmai.memberclicks.net/assets/docs/Derivatives2025/GarciaAres.pdf), read in large parts). Not run; the quotes are stored | A published result for index options after 2014 |
| Single-stock calls sold over the monthly roll | options | 1 to 2% | Gain about 3.3% of the option's price, costs about 4.3% | A measured gain before costs above 4.3% |
| Stocks whose calls are dear against their puts, bought as stocks | options data, weeks | 2% | The bought side earned +11 bps a month in 2015-2022 (t 0.7), [published series](https://huggingface.co/datasets/OpenSourceAP/CrossSection), averaged by us; five sister signals were negative | A long-only result after 2015 clearly above that, and a free history |

**Looked at and dropped**

| Idea | Why | Reopen |
|---|---|---|
| Country funds, weekly rotation | [15 funds](https://www.mdpi.com/2227-7072/14/12/345) (extract): costs take about 30% of final wealth; failed here (`frequent-etf-rules`) | Long-only gain after costs, after 2016 |
| Reversal against industry peers | Perhaps 6 bps a week on the long side ([paper](https://www.sciencedirect.com/science/article/pii/S0165176526003095), extract); `residual-reversal` failed | Long side alone published well above our costs |
| Sector funds ranked by macro surprises | Not significant after costs, monthly, needs Bloomberg forecasts ([paper](https://www.mdpi.com/2227-7390/14/19/3508), extract) | A significant long-only result on free forecasts |
| Bond funds below their asset value | The gap closes the next day, mostly because the stated value catches up ([paper](https://www.sciencedirect.com/science/article/pii/S1544612325026340), extract) | See "Quiet bond funds" [below](#looked-at-and-dropped-without-a-test-2026-12-22) |
| Treasuries after auctions, held for days | Tested here: t 0.44 since 2016; the pressure has about halved since 2015 (extract) | Stronger pressure in auctions after 2020 |
| Commodity carry, momentum, basis | Falls of 29 to 58% in the decade before Covid ([paper](https://onlinelibrary.wiley.com/doi/full/10.1002/fut.22507), extract); needs futures curves | A result in funds we can buy |
| Low-volatility stock fund (USMV) | Sharpe 0.91 against SPY's 0.96 since 2011 (extract) | Ahead of SPY with some bills |
| 200-day trend on SPY as a fund (PTLC) | 10.2% a year over ten years against 12.2% for the index (apparently without dividends; extract); passed here only as "lowers risk" | A fund of this kind ahead of SPY with some bills |
| Stocks, bonds, property and gold mixed | Tested (`diversified-core`), no new reason | A published gain in Sharpe over SPY after 2016, after costs |
| Nasdaq breakouts, once more | *Reason corrected 2026-12-25:* "not better than SPY" was the wrong test for a trade within the day. Beyond QQQ's own day the t is 2.53, and 3.04 at three times, at an assumed cost and counted roughly (2.83 needed). The three-times version makes the same trades; its t is higher only because its assumed cost is lower for the same exposure. At QQQ's cost it would be below 2.83 too. **Still closed:** the same rule lost on two other funds (t -2.73), it is one of about 250 rules (about 3.5 needed after that correction), and our years are used up. Outside tests since May 2024: Nasdaq +4.0 bps a position, S&P about 0 (extract) | A market we haven't looked at, with at least the gain our tests can show |
| First half hour predicts the last, also on news days | -2.3 bps a day after 2 of cost, four funds, 2014-2026 (extract); failed here | Gain after 2014 above costs |
| Last half hour in bonds and currencies | Not feasible after costs, [thesis to 2024](https://aaltodoc.aalto.fi/items/1011f043-edd1-4cb2-9694-b1216d77561f) (extract) | A published gain after costs in bond or currency funds after 2014 |
| The day's losers late in the day, large stocks and beyond | About 3 bps, long and short together ([test after 2019](https://arxiv.org/pdf/2611.09286), abstract); closed here | More than one round trip, long side alone |
| Pairs of stocks within the day | All nine versions lose after costs, 2020-2026 (extract); needs shorting | A long-only version |
| Stocks against their sector fund, within the day | Lost before costs in a [test registered beforehand](https://github.com/NakulPillai2407/sector-residual-reversion) (extract) | A gain before costs |
| Last night's losers bought at the open | Our version earned 3.9 bps against 8 of cost (`tug-of-war`); weaker in liquid stocks (extract) | A round trip under 4 bps at the open |
| Opening gaps in SPY | No link to the rest of the day, 1993-2025 (extract) | A link shown on new data |
| Currencies around the daily fixings | About 2 bps a day, costs take it ([paper](https://www.aeaweb.org/conference/2020/preliminary/paper/2dedYfDH), read in part) | Gain above the cost of a currency fund |
| Commodity funds by session | Nothing robust after 1 to 2 bps, [nine funds, 2007-2025](https://www.mdpi.com/2813-2432/5/4/26) (extract) | A published gain above the cost of a commodity fund |
| Resting limit orders that earn the spread | SPY's cent is 0.15 bps. Elsewhere our filled orders moved +0.8 bps, the missed ones +50.7 (`passive-orders`) | Only small real orders could show it |
| Order flow in funds | A tiny link at ten seconds, seven months of data (extract) | A link over minutes |
| Drift after 10:00 data, CPI or jobs reports | More movement, [no direction](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6631518) (extract) | A published direction |
| Big companies' results moving their sector | Found only overnight or over days (extract); peers dropped here | An effect within the day |
| Asian shares' US listings against their home price | No test of a reversal found | One such test |
| Bitcoin funds around the 16:00 fixing | Flows follow the price, they don't lead it (extract) | Flows shown to lead |
| News read by a language model, within the day | The gain sits in small companies and bad news (extract); our news starts in April 2026 | Long side in large companies, and years of news |
| Large open collections of day-trading rules | [950 rules](https://github.com/Essa-Shakeel/daytrade-1000) (extract) and [14 families](https://arxiv.org/pdf/2605.04004) (abstract): none passes | A rule in them that passes after costs on later years |
| Forced selling at the close, sold at the next open | Too small after costs; in 2023-2026 the day's losers did 13.7 bps worse than its winners from 15:30 to the next open ([paper](https://arxiv.org/pdf/2611.09286), read in part), but that comes from a few giants: 1.4 without the five largest | A gain after costs since 2023 |
| Opening-range breakouts in TQQQ or Nasdaq futures | [Fixed beforehand, failed](https://www.quantconnect.com/forum/discussion/21814/opening-range-breakout-on-nasdaq-100-futures-pre-registered-replicated-with-real-orders-failed-out-of-sample) on 2015 to 2019: Sharpe -0.18 | A pass on years nobody used |
| Days with the VIX above 40 | 246 sessions since 1990, nearly all in a few crises (extract) | Nothing; too few crises |
| Selling both sides of a leveraged pair short | Takes weeks, needs shorting | Shorting allowed, and a gain after borrowing fees |
| Ordinary gaps up, both directions | Tested here three times; a private test agrees | A published gain after costs on years we haven't used |
| Small stocks after hyped product news, short | No better than shorting any small stock in the news; holds for weeks ([paper](https://arxiv.org/pdf/2608.14014), read in part) | Shorting allowed, and a gain of its own |
| Close momentum in a 3x property fund | One book, one year (2011 to 2012) | A repeat on later years |
| Chip fund by moving averages with 3x and a stop | About ten trades, no costs, held for months (private test) | A test with costs and enough trades |
| Index put, call and condor selling; Cboe's strategy indexes | No premium for about 15 years ([paper](https://ideas.repec.org/p/fip/fedhwp/101806.html), abstract), same here; PUT Sharpe 0.49 against 0.60 since 2007 (extract) | A premium after 2014 |
| Collars, bought puts | Holding less SPY did better here | Same protection at a lower cost |
| Night against day in options | Two crossings a day cost more than the premium | A spread well below the premium |
| Buying straddles before earnings | About 2 to 3% before costs, less than the spread | Real quotes that show a smaller spread |
| Selling volatility on gold, oil, bonds | A premium is reported, nothing after costs found, no quotes here (extract) | A result after costs |
| Stocks in option expiry week | Published to 2010 only; SPY's own option week lost since 2016 here | A result after 2010 |
| JPMorgan's quarterly collar | Four dates a year, press reports only | Nothing; too few dates |
| Implied volatility to pick country or sector funds | No result after costs found, about 30 funds | One such result |

*Same idea listed elsewhere, new evidence added there:* same-day index options, box spreads, trading halts, closing-auction imbalances, SVXY and other volatility funds, dealer gamma. Leveraged-fund flow in the last half hour, early exercise, pinning and calendars: closed before, nothing new found.

*For the options:* 26 option rules tested so far, none passed (count by the report). Nothing found fits a $1,000 account. *Paid data, prices of 2026-12-24, nothing bought:* [ThetaData](https://thetadata.net/pricing) $80 a month, quotes since 2016; [ORATS](https://orats.com/near-eod-data) $599 once (an extract showed $399; check), one quote a day since 2007.

## A small account, holds of 3 days to 3 months (2026-12-25)
Desk study: reading, counting documents and one measurement of noise on our own prices, never of a gain; no backtest, nothing registered. **No idea is worth a pre-registered test.** Eight mechanisms were looked at closely. *Needed* = 2.83 errors plus one round trip. Needs, costs, swings and numbers of cases are estimates unless marked.

- **Closed-end funds with a wide discount, held for months** (buy the 20 cheapest against what they own; the weekly version is under "Calendar, flows and funds"). *For it:* little trading, about 0.4% of cost a year (a published turnover of 2.1 times a year at the 17.7 bps we measured near the close on 115 other days). *Needed against the average fund:* 2.4% a year; the noise behind it is measured, about 2.2% a year over 9.9 years. If cheap funds move together, 3.5 to 4.9%.

  | Gain beyond the average fund, before costs, % a year | Published | Halved |
  |---|---|---|
  | US, 1998 to 2011, without the first month (beyond market factors) | 3.0 to 3.4 | **1.5 to 1.7, too little** |
  | US, 1998 to 2011, first month counted | about 7.5 | 3.7 |
  | UK, January 2016 to May 2026, first month counted | 8.4 to 9.6 | 4.2 to 4.8 |

  - *Why the first month doesn't count (our judgement):* a price that is low by chance on the signal day looks like a wide discount and "recovers" at once, but we could hardly buy at that price. How much of the first month is such an illusion we don't know. If all of it were real, the halved gains would reach the 2.4%, though not all of the range up to 4.9%.
  - *Also against it, whatever the first month is worth:* we found no source for the funds' daily asset values whose terms allow our use, so this test can't be run. And at half the published gain it would still have trailed SPY: a fund of closed-end funds earned 7.3% a year in the ten years to April 2026, the S&P 500 15.3% (extract). With the whole halved US gain after costs that is about $1,060 a year on $10,000 against $1,530. A crash could still cost 40% or more (estimate).
  - *Sources:* US: Patro, Piccotti and Wu, version of 2014, tables read; 377 funds, about 25 in the cheapest fifth; the yearly figures are our conversion. We found nothing for the US after 2011. UK: a public project of one author, not peer-reviewed, read in part; prices **without dividends**; the leads are our arithmetic from its monthly returns.
  - *Left out:* the project's table that skips the first month. It runs to July 2026, past our research cutoff, and can't be cut. We had seen it when we judged that the first month doesn't count, so that judgement isn't independent of it. The verdict also stands on the other figures here, but without the table nothing we have shows the slow part of the gain after 2011.
  - *To reopen, all three:* (1) asset values from a source that allows our use; (2) a US result from after 2015 that skips the first days and, when halved, reaches the need against SPY; (3) a reason to want it beside SPY, as it can't replace it.
- **Closed-end funds furthest behind similar funds over three months, held for months: not run.** This version needs prices only, so it could run on our data. **By the search rule it would have passed:** published in the UK 14.8% a year beyond the average fund (January 2016 to May 2026, first month counted, the same project), halved 7.4%, needed 2.4 to 4.9%.
  - *Why not:* that need is against the average closed-end fund. Against SPY at equal exposure, which the main test asks for, it is about 8.5% before costs even if the group kept up with SPY, and about 16% with the lag of a fund of closed-end funds (7.33% against 15.26% a year). The noise behind the 8.5% is measured on random baskets (8.3% a year).
  - *Said openly:* the main test's bar was fixed before, but **this sum was made only after we had seen the 14.8%.** The fault was in the search rule, which is now corrected for every idea ([entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24)).
  - No return was computed; the effect itself is neither confirmed nor refuted. The UK signal is also not quite ours: it is a discount that widened against the fund's own asset value, not a price that fell behind similar funds.
  - *To reopen:* a US source from after 2015, without the first days after the signal, whose buying side beats the S&P 500 at equal risk by at least 8.5% a year before costs when halved; or a permitted, cheap way to hedge the group.
- **Seven other mechanisms,** cases for 2016 to June 2026:

  | Idea | Who must trade | Cases | Needed a case | Published, buying only | Why not |
  |---|---|---|---|---|---|
  | Good results in the smallest companies, 60 days | Slow private holders; too small for funds | about 900 | 4.1% | 1.35% (our conversion from a regression over good and bad results together; 2016 to 2019; Martineau, tables read), halved 0.7% | Less than the cost of about 1.5%. The paper sees drift since 2011 only on days 2 to 5 |
  | Company decides to liquidate, held to the payout | Funds that can't hold a company winding up | perhaps 80 | 5.5% | Only the days around the news (extract) | No figure for the time after it |
  | Company bids for its own shares, bought after the offer ends | Traders who came only for the offer | perhaps 90 | 5.8% | Nothing found after 2003 (extracts) | Too few cases, no recent figure |
  | Second share sale of a half-converted bank, bought after day one | Depositors who sell at once | perhaps 45 | 5.2% | Old samples only, negative later (extract) | Too few cases |
  | Foreign company ends its US share programme | US holders who can't hold the home share | perhaps 60 | 5.2% | No study found | No figure, too few cases |
  | Rights offering of an ordinary company, bought after it ends | Holders who sold to avoid paying | about 60 | 8.8% | No rebound measured | No figure, too few cases |
  | Company announces a "strategic review", held six months | Hopeful buyers, who overpay | about 400 | 7.6% | -9.7% (by the authors' summary against companies of similar size and book value) in the six months after the first three days (extract) | **Buying trailed similar shares** in the one study found |

  The numbers of cases are guesses; those of the five middle rows start from counted SEC documents, the first and the last from no count. *To reopen one:* a published gain from after 2015, buying only and with dates that were public then, that reaches the need when halved.
- *Already on our lists, nothing better found:* fund tenders, liquidations and rights offerings, listed notes around calls, odd lots, cash mergers near their end. Spin-offs sold by index funds fall further at first, and the gain comes only over a year (extract). For shares after a bankruptcy the reason has changed ([own ideas](own_ideas.md#holding-for-three-weeks-to-twelve-months)).
- *Learned:* being small gets us into places that funds avoid, but they are rare, dear to trade, or pay in a way we can't tell from a chance low price.

## Brief trades in very liquid funds (2026-12-25)
Desk study: reading, arithmetic and the [map of needed gains](#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate); no gain of ours was computed, nothing registered. **No idea is worth a pre-registered test.** Judged against bills, a brief trade needs far less than against SPY (a 30-minute trade in SPY, QQQ or IWM, 150 times a year: about 3 bps instead of roughly 20, an estimate). But the effects with a known forced trader seem to be worth only about 1 to 3 bps there (estimate).

In bps a case before costs. *Halved* = half the published gain, partly converted by us, so rough. *To reopen* = the figure a source must show, buying only and from after 2015: twice the need.

| Idea | Cases a year | Needed | Halved | Why not | To reopen |
|---|---|---|---|---|---|
| **European funds after 11:30, when their home exchanges close:** bought at the US close when they fell with the US, sold a session later | 21 to 33 counted (45 assumed before) | 31 to 24 | 18.7 | Below its need: share 0.60 to 0.78. The source ends in 2004, a near relative shrank to 5 to 8 after 2013, and the Asian version earned about 1.2 a case here since 2016 (`frequent-etf-rules`, rule 8). Our chance for a pass: about 1%, a judgement (if half the old gain were still there, 12 to 25% in the first of the main test's three parts) | About 48 with 33 cases a year, 62 with 21 (32 and 42 only for an exact repeat of the older rule) |
| **Treasuries on the month's last three days:** index funds must lengthen | 12 | 20 (IEF) | 9.5 (corrected 2026-12-26; before, 12.5) | Tested here, see below | 40 in IEF, and years or markets we haven't used |
| Treasuries in the hours after an auction | about 24 | 8 (TLT) | 3.5 | Tested here: -4.3 and +2.1, neither significant (`six-intraday-ideas`) | 16 in TLT, for the hours *after* the auction alone |
| SPY for two sessions after a weak last half hour, when hedgers' selling should come back | 50 / 150 | 22 / 10 | 5.5 / 2.5 | Too small; nothing separate for after 2015 | 44 / 20 |
| **Own idea:** funds that leveraged funds had to sell at the close, held over night | 150 | 7.5 (sectors), 13 (industries) | about 0.5 | One usual step (standard deviation) more forced trading moves a stock by about 3, and about a third of these funds' part comes back by 10:00 | 15 (sectors) or 26 (industries), after days with large forced selling |
| SPY over night after heavy selling at the close | 50 to 150 | 6 to 11 | about 0 | The best hour, 2:00 to 3:00, earned 3.7% a year from 1998 to 2020 and about zero from 2021 to 2025 | 12 to 22, from after 2021 |
| Sector funds that open lower, bought after the open, sold at the close | 100 / 150 | 11 / 9 | none usable | The paper buys at the same opening price that gives the signal, and loses to holding in all ten funds at 2 bps a trade; relatives failed here | 21 / 18, bought after the signal is known |
| **Own idea:** Treasuries around 16:00, when bond indexes take their prices (since 2021) | 150 or more | 4 | no source | Whether funds buy or sell that day isn't public, so there is no rule, and [no first look](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26) either | A sign known beforehand, and 8 |
| Country funds with a weak close, held one session | 150 or more | 15 | none given; since found: 8.3 (three quarters of 11.0 beyond a normal day, about 49 cases a year, where 22 are needed) | First only a Sharpe for buying and selling short together; the newer figure is from an [unreviewed website](known_rules_again.md#the-nearest-ones). Both at the close that gives the signal; our country rules showed nothing | 30, at a price after the signal |

- **European funds, the nearest one.** *For it:* US-listed German, UK and French funds gained 28, 53 and 41 bps in the session after closing more than 50 bps below their estimated home value (235, 104 and 147 trades, July 1998 to May 2004). The correction comes at the US open, which most of our country rules missed because they bought there. *Against it:* home values were estimated from noon currency rates and last trades, which flatters, and European index futures now trade until the US close, so the missing home price exists when we would buy. **Since the count of the same night the sum refuses it too** (searched again on 2026-12-25; no return of a Europe fund computed):
  - *Days counted:* SPY fell 0.7% or more from the open to 15:55 on 33 days a year, from 11:30 to 15:55 on 21 (January 2016 to June 2026; half of the latter in 2018, 2020 and 2022). They stand in for falls shared with Europe, and are if anything too many, since the fund must have fallen too. The need rises from 20 (45 days assumed) to 24 and 31, at the 1.3 bps measured for EFA and VGK on ordinary days; halved gain divided by need is **0.78 and 0.60**. It would cross 1.0 only from about 52 days on.
  - *After 2015:* no study of this rule was found in about 17 searches. The nearest one buys after a weak close, whether or not the US fell too: Germany 6.9, France 8.4, UK 5.0 and EFA 8.1 bps to the next close (December 2013 to November 2026, about 580 to 620 cases each, before costs, the usual daily rise of about 3 included; it runs past our research cutoff, so only averages over all its years were read; [web article](https://quantstr.at/quant-strategies/mean-reversion/), not reviewed). Before 2013 the same rule showed 27 to 35 ([original](https://www.naaim.org/wp-content/uploads/2014/04/00V_Alexander_Pagonidis_The-IBS-Effect-Mean-Reversion-in-Equity-ETFs-1.pdf)). A larger gain on shared falls alone could hide in it, but on few days.
  - *Another relative:* a Japan fund's gap to its home value had already shown up in the futures by the US close; its author calls it not tradeable ([private project](https://github.com/hyardim/etf-arb), January 2018 to September 2026).
  - *Past our cutoff:* these two sources run beyond the last day our research may see. Only their averages over all years were read, no yearly figures.
- **Treasuries at month end, our own rule:** TLT over the last four sessions earned +2.8% a year to 2015 (t 1.95) and +3.6% since (t 2.49) after costs, beyond holding TLT (`seven-flow-ideas`). Each period needed t 2. **Both together give about t 3.1, above 2.83** (our arithmetic). It stays closed: all these years are used, it is one of about 250 rules, which asks for about 3.5, and other data don't confirm it (four other countries together +0.4% a year, t 1.2: up in Canada and Australia, t about 2.5 each, down in Japan, t -2.7; US 1980 to 2002 +0.6%, t 0.9). New days alone would take well over ten years at 12 cases a year. The published +25 bps a month (1990 to 2018) is now read in the [paper](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf), table 1. Trading around 16:00 on the last day has grown from 11.6% to 20.4% of the day between 2021 and 2025, but that source gives no price effect.
  - ***Corrected on 2026-12-26:* the 25 bps don't belong to IEF.** The paper calculates them for a ten-year note *without coupons*, from a smoothed yield curve and after the cost of borrowing. It swings about 98 bps in these three days (from its Sharpe of 0.88), IEF about 75. **For IEF about 19 are left, half is 9.5** (our conversion); before, we had used 25 and 12.5. The share of the need falls from 0.62 to 0.47. The verdict stays.
  - *Checks:* the paper's futures with a duration of about 6 years gained 17 bps, which gives about 20 for IEF. For 2015 to 2018 alone it shows 27 for the note without coupons (error 10), so about 20 for IEF: half of that is still only half of the need.
- **Closed before, no new argument found:** option dealers' hedging in the last half hour, the night before settlement, futures rolls, stock index changes, currency hedging at month end, days with economic data, fund creations.
- **Learned:** a forced trade in very liquid funds seems to be worth 1 to 5 bps where there are many cases and 10 to 40 where there are 12 to 40 a year (estimate from these sources). Neither reaches the map.
- *Sources* (read in part unless marked): Europe [Simon and Sternberg](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2005-Milan/papers/237-simon_paper.pdf), [Levy and Lieberman](https://econ.biu.ac.il/sites/econ/files/shared/riedp_1-13.pdf); month end [Hartley and Schwarz](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf) (tables read since 2026-12-26; before, only a [summary](https://www.cxoadvisory.com/bonds/term-premium-end-of-month-effect/)); [volumes at 16:00](https://libertystreeteconomics.newyorkfed.org/2026/09/treasury-trading-at-the-close/); [auctions](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr1188.pdf); [last half hour](https://www3.nd.edu/~zda/intramom.pdf); [leveraged funds](https://www.alexandria.unisg.ch/server/api/core/bitstreams/5a99db31-0d37-4f86-9502-8cb0f3bff4fe/content); [SPY at night](https://libertystreeteconomics.newyorkfed.org/?p=43261); [sector funds](https://www.mdpi.com/2227-9091/14/4/84/htm); [country funds](https://arxiv.org/html/2306.12434v1) (preprint).

## Original ideas, from days to years (2026-12-25)
Desk studies of one evening: reading, counting, arithmetic, measured swings and spreads. **None of 184 entries passes, so none gets a test.** That means: no published gain, halved, reaches its need under our entry rules. It doesn't mean that none works. No study was run, no average gain of ours was computed, and the registry is unchanged. A second reader checked the reports; the figures here are the corrected ones.

**How many tries that really is:** 184 entries in four searches (86 for days and months, 36 long-term, 36 within the day, 26 in five cheap funds), not 184 separate ideas. Many are relatives. The legal limit on large funds appears four times (D21, W4, K9, H16), double oil and gas funds three times (D8, H2, V1), broken takeovers three times (D3, W1, W21), and funds with a fixed volatility (D2, H9), volatility funds (D6, V2) and municipal against Treasury bonds (W11, W22) twice each. 66 repeat or closely follow ideas closed before (*S*; borderline cases are our judgement). The nine [brief trades](#brief-trades-in-very-liquid-funds-2026-12-25) aren't in the count. With 184 tries one or two would look good at t 2.5 by luck alone: one more reason not to run just the nearest ones.

*Need* and *share* as in the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24): need = 2.83 errors plus a round trip, at least two round trips; share = expected gain divided by need, 1.0 or more would pass. *Expected* = half the published gain, or our guess where marked *(e)*. Before costs, bps a case or % a year. Chances are judgements.

### The nearest ones
| Idea | Need | Expected | Share | Why not | To reopen (buying only, before costs) |
|---|---|---|---|---|---|
| **V2 Volatility funds must trade near the close:** every day, hold such a fund for the last 30 to 60 minutes if volatility is up, its inverse if it is down | 13 to 15 | 9.5; about 4 *(e)* today | 0.6 to 0.7; about 0.3 *(e)* today | The figure ends in 2017 and the paper itself finds the profit competed away; two round trips alone are 11 to 12 | 27 bps a day after 2018, in funds we can hold |
| **L3 The quiet book:** about 280 large companies near index weight, a little more of the profitable, cheap and strong ones | 1.09% | 0.60% after costs | 0.55 | A back-test by the index's seller, and its years are used up; the fall is SPY's | A live record after 2015, as close to the S&P 500, of 2.2% a year |
| **H8 Settlement morning:** an inverse S&P fund from 09:35 to noon on the third Friday | 15 | 7 | 0.5 | The push of the night before, which should come back, is gone since 2022 (`expiry-morning`) | A fall of 30 bps from the open to noon, after 2021 |
| **K1 The reserve insures storms:** a fund of catastrophe bonds beside SPY instead of bills | 3.23% | 1.25% | 0.39 | It earns less than SPY; a premium for always holding one fund is no timing; the listed fund is too young | Funds a small account can buy, 6.5% a year above bills after fees over ten years, and a rule for when to hold them |
| **W4 Stocks that funds must trim at their legal limit** | 2.3% (all); 11 to 11.8% (wilder half) | 0.8%; 4.0 to 4.9% | 0.36 to 0.41 | One short period (2019 to 2024) led by a few very large companies | 4.6% or 22% a year, in years or markets the paper didn't use |
| **D1 Notes tied to one stock:** the bank must own it by a published date | 8 | 2 to 5 *(e)* | 0.25 to 0.6 *(e)* | Too small for the largest stocks; we may not read the dates in bulk | 20 bps on pricing dates after 2015, or a permitted list of dates |
| **W46 Funds that sit on large gains or losses** | 3.9% (large); 13 to 16% (smaller) | 1.7%; 2.2% | up to 0.45 (large); 0.1 to 0.2 | In large companies the paper finds no reliable effect | Twice the need, after 2015 |
| **V3 The hour in which bitcoin funds fix their price** | 16 | 3 to 8 *(e)* | 0.2 to 0.5 *(e)* | No measured price effect found; 2.4 years of data | 32 bps in that hour after days of inflow |
| **C11 The corporate bond fund lags** Treasuries and stocks: buy LQD late, sell at the next open | 3.6 | 0.6 to 1.2 *(e)* | 0.2 to 0.3 *(e)* | 31% of the gap would have to come back, we expect 5 to 10%; the relatives failed | 7 to 10 bps a night after 2015 |

At doubled costs the shares of the first four are about 0.4 to 0.5, 0.53, 0.41 and 0.36, and that of C11 0.13 to 0.26. Each has a chance of 1 to 3% at most to be shown.

- **V2** *(read)*: first two volatility futures, last 45 minutes, in the day's direction, December 2010 to 2017: about 21 bps by our conversion, 19 in the funds we can buy, halved 9.5 ([paper](https://research-api.cbs.dk/ws/portalfiles/portal/64811551/s_ren_bundgaard_br_gger_03_2021.pdf)). After February 2018 the large funds cut their leverage.
- **L3** *(table read)*: +1.24% a year at a distance (swing of the difference) of 1.25% from its parent list, May 2004 to May 2026, a back-test by the seller, before costs ([paper](https://web.stoxx.com/hubfs/Whitepapers/2026%20whitepapers/Real-world%20diversification%20in%20multifactor%20indices.pdf)). That list isn't SPY, so our need is a lower limit. Unhalved it would pass. Our raw idea was another book, of 100 shares; this version comes from the reading. Company accounts in other forms were closed on 2026-12-23.
- **H8** *(read)*: futures rise 14 bps into the settlement and give it back by noon, 2003 to 2021 ([paper](https://www.aeaweb.org/conference/2025/program/paper/N7rsBN2N)). No table gives the morning's fall itself, and we could buy only at 09:35. Quarterly dates alone: 13 of 27.
- **K1** *(read in part)*: the average fund earned 3.9% a year after fees, January 2006 to May 2023 ([report](https://publishedresearch.cambridgeassociates.com/wp-content/uploads/2023/10/2023-10-Shelter-from-the-Storms-Diversification-and-Opportunity-for-Pensions-in-Insurance-Linked-Securities.pdf)); bills paid 1.2%. Over those 17.4 years the share would be 0.50. It could improve a mix of SPY and bills, but one record storm could cost such a fund 25% or more *(e)*.
- **W4** *(read)*: +1.68% a year for all such stocks (t 1.88), +7.91% for the wilder half (t 1.82), beyond four factors; with holdings as late as they are published +1.65% (t 1.71) and +9.74% (t 2.12) ([paper](https://bfi.uchicago.edu/wp-content/uploads/2026/03/BFI_WP_2026-51.pdf)). The authors call that strategy seemingly exploitable and cheap to trade, and the evidence short. "Large technology stocks did well" would look the same.
- **D1** *(abstract and extracts)*: gains only on dates on which the bank profits from a higher close ([paper](https://ideas.repec.org/a/eee/jfinec/v137y2020i1p108-128.html)); size, costs and years not seen, so the 2 to 5 bps are our guess. A search summary gives 9 bps, not significant, for the last 23 issues of one product.
- **W46** *(read)*: 0.36% a month, 0.29% weighted by size, 1980 to 2018, beyond four factors, before costs ([paper](https://www.pbcsf.tsinghua.edu.cn/__local/1/F1/95/EE831A4231515AB0E2A98DBEA79_68D1C346_8AA47.pdf?e=.pdf)); stronger in small firms. The funds' selling itself, not the gain, was measured as weaker since 2002.
- **V3** *(extract)*: the share of bitcoin trading in that hour rose from 4.5 to 6.7% ([Kaiko](https://research.kaiko.com/insights/btc-etfs-impact-on-spot-market-structure), 2024). That is volume, not a gain; the 3 to 8 bps are our guess.
- **C11:** our own idea, no source for a gain; the 0.6 to 1.2 bps are our guess. Against it: the fund is usually ahead of its bonds, not behind ([MSCI](https://www.msci.com/research-and-insights/blog-post/bond-etfs-and-underlying-price-uncertainty)), so a gap is mostly news.

### All ideas by type
The rows not named above stay closed until a source from after 2015, buying only and before costs, shows twice the need. **"No source" and "no figure" don't mean "open for a first look":** [none deserves one now](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26).

**2 to 10 sessions** (D1 to D25)

| No. | Idea | Need (bps a case) | Why refused |
|---|---|---|---|
| D1 | Banks that hedge notes tied to one stock buy it before the pricing date | 8 | Nearest of its kind, above |
| D2 | Funds with a fixed volatility buy back once a wild day leaves their window | 36 to 52 | 11 cases a year, all in stormy weeks; no source for the price effect |
| D3 | Other takeover targets after a large deal breaks | 52 to 70 | Spreads of pending deals were "virtually unchanged" in the one study found (extract) |
| D4 | Unit trusts buy a published list of stocks | about 49 | No source; purchases are spread over many stocks and weeks |
| D5 | Notes on a stock fall through their barrier | about 36 or more | As small as D1, and rarer |
| D6 | Calm volatility fund after fear | 94 to 120 | 13.5 cases a year; a paper finds that it doesn't pay after costs (abstract) |
| D7 | Income funds over the payout day | about 33 | 16 even if a fifth of a payout of 0.8% were left |
| D8 | Oil and gas funds after wild days | 97 and 118 | Far too wild |
| D9 | Suppliers follow a large customer | about 49 | No longer significant after publication (abstract) |
| D10 | Three-day losers about to pay a dividend | 60 to 85 | Two weak signals of ours, halved and added: 14 |
| D11 | Losers sold together with their whole sector *(S)* | 21 to 36 | Beyond the sector our reversal got no better |
| D12 | Spread doubles while the price stands still | 36 or more | No source; costs double exactly when we would buy |
| D13 | Weeks before the earnings season | 139 | Four dates a year |
| D14 | Country fund over a national election | 71 to 100 | At most 27 expected, from the best window of one paper, not significant |
| D15 | China fund after days at the price limit | 66 | About 12 cases (estimate) |
| D16 | Small companies after the quarter's end | 56 | Four dates a year |
| D17 | Listed lenders over the payout day | about 100 | Four dates a year, at most about 40 to gain |
| D18 | Foreign results published during our night *(S)* | about 49 | The drift after results failed here |
| D19 | After the monthly option expiry *(S)* | 71 | Our test around option expiry failed; 8 cases a year |
| D20 | Court and agency decisions | far above 100 | Single stocks jump 5 to 50%; the price is a fair guess |
| D21 | Stocks that funds trimmed before the quarter's end *(same as W4)* | 35 to 59 | Winners tend to be pushed up at that close and fall the next day (extract): wrong sign |
| D22 | Treasuries at month end if stocks won *(S)* | 60 | Years used up; about 15 at half our old figure |
| D23 | Investment-grade bonds that fell behind Treasuries | 20 | About 5 expected (estimate); no source after 2015 |
| D24 | Europe's dividend weeks | 228 | One date a year |
| D25 | Special cut of the largest weights in the Nasdaq-100 | - | A few cases in all |

**Weeks to months** (W1 to W25)

| No. | Idea | Need (a year unless marked) | Why refused |
|---|---|---|---|
| W1 | Takeover targets after a broken deal, held for months | 106 to 146 bps | As D3 |
| W2 | A theme whose funds are closing | about 10% | Funds tend to close after good returns (extract), so nobody gave up |
| W3 | Suppliers after a strong customer | about 10% plus lag | As D9 |
| W4 | Stocks that funds must trim at their legal limit | 2.3% (all), 11 to 11.8% (wilder half) | Nearest of its kind, above |
| W5 | Shares after a bankruptcy *(S)* | - | Nothing from 2010 to 2019 |
| W6 | Buyback announced after insiders bought | about 15% | About 1.5% expected (estimate); 11 cases a year in our files |
| W7 | Same calendar month as in earlier years *(S)* | - | Closed before |
| W8 | Large government contracts | 9.2% | No figure in the source (abstract) |
| W9 | Struck off by a large state fund | - | A few US companies a year; the fall comes back within weeks, later they trail (extracts) |
| W10 | Pensions move into long bonds *(S)* | 3.6% | No figure |
| W11 | Municipal bonds when cheap against Treasuries | 1.9% | 0.3 to 0.5% expected (estimate): at most a place for idle cash |
| W12 | Inflation-protected or ordinary Treasuries | 1.6% | The known premium is from 1999 to 2009 |
| W13 | Property companies newly listed | - | A few cases a year |
| W14 | Large companies whose balance sheet shrinks | 3.9% | Nothing left since about 2004 (extract) |
| W15 | A mass lawsuit is settled | - | A few cases a year |
| W16 | Strong sectors that issue few shares | 7.1% | About 0.4% expected; sector strength failed here |
| W17 | Spread narrows over a year | 9.2% | It follows a rising price; nobody is forced |
| W18 | Shares given in exchange for debt | - | A few cases, thinly traded |
| W19 | Companies just large enough for funds | about 10% plus lag | No source; everybody sees the size |
| W20 | A company's own staff plan sells | - | A few cases a year |
| W21 | New takeover targets after a crisis of merger funds | 146 to 390 bps | Under one crisis a year; 50 to 100 expected, from old figures |
| W22 | Municipal bonds, cheap and rising *(S)* | 1.9% | W11 joined to our municipal trend, whose years are used up |
| W23 | Holdings of a closing hedge fund | about 10% | A neighbouring study finds nothing after hidden sales (extract) |
| W24 | Stocks sold after fund mergers | about 10% | No source, small sizes |
| W25 | Junk bonds or Treasuries, the laggard | 2.2% | No source; mostly stock-market risk |

**Limits that large investors can't escape** (D26 to D40 over days, in bps a case; W26 to W46 over months, a year unless marked)

| No. | Idea | Need (see above) | Why refused |
|---|---|---|---|
| D26 | Before a vote's record date, when funds call back lent shares | 37 to 46 | Prices fall before that date, by about 15 in six days; many more shares stay on offer than are lent |
| D27 | Losers that trade $1 to 5 million a day *(S)* | above 54 | The small-company reversal failed; no data that thin here |
| D28 | After private buyers of new shares may resell | 54 to 77 | The one published hint is negative (extract) |
| D29 | Allowance for selling new shares is used up | 54 to 77 | No figure; the companies come back a year later |
| D30 | Dealers before long weekends *(S)* | about 100 | About 8 dates a year, no source |
| D31 | Share price climbs back over $5 | above 100 | About 45 cases on 36 days; no study |
| D32 | A dividend is paid again *(S)* | above 100 | Too few cases |
| D33 | Heavily shorted dividend payers before the dividend *(S)* | 37 to 54 | The squeeze doesn't show in prices |
| D34 | Share price climbs back over $1 *(S)* | - | Companies too small |
| D35 | Insiders' quarterly limit on sales | 54 to 77 | Every insider has another window, so no common date |
| D36 | Crowded stocks after the quarter's end *(S)* | about 40 | Four dates, nothing found |
| D37 | Raised to investment grade, days | above 65 | No reliable gain after upgrades (extracts) |
| D38 | A fund closes to new money | - | Nothing to buy |
| D39 | A fund is pushed over 10% of a company | - | Known only weeks later |
| D40 | Legal seat moves to the US *(S)* | - | A few cases a year |
| W26 | Buybacks that must run for months *(S)* | 3.9% (large), 13 to 16% | 0.3% expected weighted by size, 1.2% with equal weights |
| W27 | Company newly meets the index's profit rule *(S)* | 13 to 16% | No source for the date; the effect of index additions has shrunk (extract) |
| W28 | Too large for the funds of small companies *(S)* | about 13% | 1.7% expected; the gain fell from 48 to 28 bps a month after 2007 |
| W29 | Sound tiny companies *(S)* | 16% or more | A premium only in the very smallest (extract), where costs are highest |
| W30 | Good results in tiny companies *(S)* | 4.1% a case | 0.7% left, costs about 1.5% |
| W31 | Large listed partnerships that pension and mutual funds avoid for their tax form | far above 11% | One industry; five of them fell 73% in 2020 (extract) |
| W32 | Partnership becomes a company *(S)* | - | A few in all |
| W33 | Raised to investment grade, months | 13 to 16% | As D37 |
| W34 | Cut to junk, bought a month later *(S)* | 13 to 16% | Such shares go on falling for up to a year (extract) |
| W35 | Banks at the $10 billion limit | - | A few a year |
| W36 | Insurers sell after a downgrade *(S)* | - | Bonds we can't trade |
| W37 | A large holder leaves *(S)* | 13 to 16% | 74 cases in ten years |
| W38 | Small companies after months of fund outflows *(S)* | 9.9% plus lag | Gain too small, counted before |
| W39 | Tobacco, weapons, gambling, which many may not hold | 9 to 11% | The gain turned negative after 2007 (not significant) |
| W40 | Several share classes allowed back into the index *(S)* | - | One date |
| W41 | One year after a listing *(S)* | 16% or more | New listings are poor holdings on average |
| W42 | Listed here, in no index fund | about 13% | Under 1.7% expected (estimate) |
| W43 | Very high share price before a split *(S)* | about 11% | Only 12 mid-size names ever passed $1,000; fractions of shares removed the limit |
| W44 | Insurers buy long company bonds after yields rise *(S)* | 2.4% | Spreads narrow while yields rise, not afterwards |
| W45 | Closed-end funds lack large buyers *(S)* | about 16% | Refused the same day |
| W46 | Funds that sit on large gains or losses | 3.9% (large), 13 to 16% | Nearest of its kind, above |

**3 to 12 months** (L1 to L18)

| No. | Idea | Need (a year unless marked) | Why refused |
|---|---|---|---|
| L1 | Holders of a jumped stock sell once a year is over, for the lower tax | 12 to 16% | About 4% expected (estimate), no figure found; 1,663 cases counted, 665 of them in 2021 alone. The best candidate for a first look, still [not worth one](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26) |
| L2 | First year of profit, so the S&P 500 may add the company | 11 to 14% | About 1% expected (estimate) |
| L3 | The quiet book: large companies near index weight, a little more of the good ones *(S)* | 1.09% | Nearest of its kind, above |
| L4 | Utilities while a request for higher rates is open | 12.8% | Nearly every utility always has one open; about 1% hoped for (estimate) |
| L5 | Drug makers until just before the approval decision | about 24% | No measured gain; the authority may decide early |
| L6 | Leveraged bond funds after the first cut of short rates | about 14% a case | Four cycles since 2001 (estimate) |
| L7 | Insurers after a year of record storms | about 19% a case | About five cases since 2002 (estimate) |
| L8 | Sell a one-year put spread on the index after a panic *(S)* | about 38% of the stake | 3 to 5% expected (estimate); about nine panics since 2002 |
| L9 | One-year call spreads while options are cheap | - | [Corrected 2026-12-26](#strategies-with-a-capped-loss-could-one-beat-spy-clearly-2026-12-26): the gain can't be shown, and one contract is too large. Before: "Buyers of options pay a premium even in calm times" |
| L10 | Junk bonds after investors fled for a quarter | about 5% a case | About eight cases (estimate), mostly stock-market risk |
| L11 | Freshly downgraded bonds after a record wave *(S)* | - | Three or four waves |
| L12 | The parent company after a spin-off | 11% | 1.5% expected; the published lead isn't significant |
| L13 | A suspended dividend comes back | - | The drift vanishes when large companies count more (extract) |
| L14 | The three sectors where most companies improved their profit | 7.0% | About 1.1% expected, from a seller's model (extract) |
| L15 | Suppliers of industries that raise their spending plans | 12 to 16% | No plain list of plans with past dates |
| L16 | After a founder's last sale *(S)* | - | About 30 cases a year (estimate) |
| L17 | Long bonds when pension funds are covered and swap | - | One or two episodes; everybody reads the figures |
| L18 | Listed property and credit after private funds limit withdrawals | - | Two or three waves, all recent and known to us |

**Core, for years** (K1 to K18)

| No. | Idea | Need (a year) | Why refused |
|---|---|---|---|
| K1 | The reserve insures storms: a fund of catastrophe bonds instead of bills | 3.23% | Nearest of its kind, above |
| K2 | A reserve of four refused risks (storms, takeovers, trend futures, loans) | 2.0% (17.4 years) | 0.75% expected (estimate); parts of it fall with stocks, four fees |
| K3 | S&P shares held singly, losses set against wages | - | Tax arithmetic, not a strategy; small, and nearly gone after five years |
| K4 | A fund that sidesteps SPY's dividends | - | Its fee takes about what the tax saves |
| K5 | Box spreads or their fund instead of bills *(S)* | - | Earns about as much as bills; the tax gain is only postponed |
| K6 | The government's inflation savings bond | - | Real, but a savings decision: not at our broker, locked for a year |
| K7 | Stocks through one-year calls, the rest in bills | - | [Corrected 2026-12-26](#strategies-with-a-capped-loss-could-one-beat-spy-clearly-2026-12-26): the gain can't be shown, and one contract needs an account of about $37,000 to $40,000 (estimate). Whether one-year calls are dear isn't known. Before: "The smaller fall is paid for by dear options" |
| K8 | SPY with a yearly put spread, paid for by sold options | - | 5.9 to 6.3% a year in made-up decades; SPY and bills with the same fall 6.8% |
| K9 | More of the giants that funds must hold below index weight *(same as W4)* | about 5% | A bet on about ten shares; no source for a gain from the limit itself |
| K10 | Leave stocks only when jobs and prices both weaken *(S)* | 2.0% (71 years), 5.2% (10.5) | 0.35% expected; about ten recessions carry it |
| K11 | Reset the mix only at new highs | - | Same gain as SPY and bills of the same fall (simulated) |
| K12 | Reserve in yen or francs | - | They pay far less than bills |
| K13 | Equal weights only while the ten largest are over a third | - | Two such periods in a century |
| K14 | Leave when an inverted curve turns steep again | - | About eight cases since the 1960s, all known to us |
| K15 | Five weak signs, each moves the SPY share by a tenth *(S)* | - | A lead of 0.4 in Sharpe needed even with 30 years, about 0.1 plausible (estimate) |
| K16 | Lend shares for a fee | - | SPY earns practically nothing |
| K17 | Split between taxed and tax-free accounts | - | Nothing to test |
| K18 | Short inflation-linked bonds instead of bills | 1.7% | About zero expected (estimate) |

**Within the day** (H1 to H18)

| No. | Idea | Need (bps a case) | Why refused |
|---|---|---|---|
| H1 | Bystanders: sector funds dragged down by one other sector, noon to 15:55 | 15 | 2 to 4 expected (estimate), no source: such pressure takes days to go |
| H2 | Oil producers after oil's settlement at 14:30, after a fall of 2% | 15 | 1 to 3 expected (estimate): the double oil funds' trades are too small |
| H3 | Producers follow the weekly oil report | 18 | The first reaction in oil reverts quickly (extract) |
| H4 | European investors close US trades at 11:30; SPY's morning move partly reverses *(S)* | 3 to 8 | No source for SPY; nobody has to trade at that time, and buying funds far below the day's average price earned nothing here ([why no first look](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26)) |
| H5 | SPY falls but the volatility fund doesn't rise | 5 to 8 | No source; the two prices are tied within seconds |
| H6 | Junk-bond fund rises against SPY; buy SPY *(S)* | - | Four "one follows the other" rules failed here |
| H7 | Good growth news at 10:00: stocks up, bonds down; SPY to noon | 16 | 1 to 2 expected (estimate); 103 days since 2016 |
| H8 | Settlement morning: inverse S&P fund on the third Friday, to noon *(S)* | 15 | Nearest of its kind, above |
| H9 | Funds with a volatility target sell the day after a jump | - | No size in any source; the day they finish isn't public |
| H10 | Mixed funds sell stocks the day after a strong rise *(S)* | - | Our rule for it failed (`forced-sellers`) |
| H11 | Fed minutes: buy SPY after a fall that bonds don't share *(S)* | - | About 3 fitting dates a year (estimate) |
| H12 | The move after 15:50, when closing imbalances are published *(S)* | - | No free feed; two tests of the last half hour failed |
| H13 | Half days: buy SPY after a fall by 11:00 | - | About 3 days a year |
| H14 | Days with very many quarterly reports *(S)* | - | Filings by noon lost in our test |
| H15 | Yesterday's weakest sectors when our 15-minute model likes them *(S)* | - | The model adds about 1 bp; the sectors alone failed |
| H16 | Funds at their limit sell the largest stocks near the quarter's end *(same as W4)* | - | 4 dates a year; the sales are spread over days |
| H17 | Bond fund at 12:30 before long auctions, if the morning fell *(S)* | - | Tested in two forms; about 10 cases a year (estimate) |
| H18 | Gold miners after hurried closing of gold futures *(S)* | 7 to 13 | No source |

**Very aggressive, within the day** (V1 to V18)

| No. | Idea | Need (bps a case) | Why refused |
|---|---|---|---|
| V1 | Double gas fund after the settlement at 14:30, after a fall of 4% | 50 | At best 20 expected (estimate); 25 cases a year |
| V2 | Volatility funds must buy near the close after a rise and sell after a fall *(S)* | 13 to 15 | Nearest of its kind, above |
| V3 | The hour in which bitcoin funds fix their price, after days of inflow *(S)* | 16 | 3 to 8 expected (estimate), no source; 2.4 years of data |
| V4 | A share the day after its convertible bond is priced | 42 | 6 on 2000 to 2008, a loss after |
| V5 | Short sellers squeezed on strong mornings | - | Purchases forced by losses are followed by low returns (extract) |
| V6 | SPY straddle by day, sold before the night | 1.6% of its price | 0.15%, less than a round trip (0.8%) |
| V7 | Gas fund follows the weekly storage report until noon *(S)* | - | On normal days the price adjusts quickly |
| V8 | Corn and soybean funds after the monthly crop report | - | 12 dates a year, thin funds, no source |
| V9 | Bitcoin fund on Monday after a weekend fall | above 40 | About 25 cases a year for 2.4 years |
| V10 | Triple chip fund in the last hour of days with 4% moves *(S)* | - | Tested relatives failed |
| V11 | New Monday and Wednesday options on single large stocks *(S)* | - | Under a year of data |
| V12 | Call spread on a wild fund after a fall of 5% | - | Costs more than the rebound |
| V13 | Drug approval during the session; similar companies' fund | - | A handful a year; the fund reacts at once |
| V14 | Biotech fund after a morning with extreme selling *(S)* | - | No way to see a forced holder |
| V15 | Gas or oil fund reaches a futures limit | - | Two or three times in twenty years (estimate) |
| V16 | The lonely fall, only when small private orders are missing *(S)* | 15 | 0 expected; the parent idea is dropped |
| V17 | Call spread at 14:55 when small option sellers must buy back | - | No past quotes within the day; costs above the gains |
| V18 | Small company sells new shares during the session | - | New holders keep selling; widest spreads |

**Five cheap funds** (C1 to C26: EFA, VGK, EWJ, IEF, LQD; hours to three sessions)

| No. | Idea | Need (bps a case) | Why refused |
|---|---|---|---|
| C1 | US chips jump, Tokyo's suppliers follow; EWJ over night *(S)* | 11.7 | Even the ceiling is 11, just below; 1 to 3 expected (estimate) |
| C2 | US industries move, VGK follows only SPY; night *(S)* | 9.1 | 0 to 1.5 expected (estimate); evidence points to too strong a reaction, not too weak |
| C3 | Yen falls in US hours, exporters rise next morning; EWJ *(S)* | about 12 | Futures on Japan's index trade all night; no source |
| C4 | The same with the euro and VGK *(S)* | about 13 | As C3 |
| C5 | EWJ below what futures and the yen say *(S)* | about 13 | Professionals watch exactly this; we have no futures prices |
| C6 | Sellers in Europe's closing auction; VGK from noon | - | The correction was gone in 2018 (read) |
| C7 | After London's currency fixing at 11:00; VGK, 11:35 to 15:55 *(S)* | about 4 | Half is 1.3 for the euro on 1999 to 2019, 0.4 for all currencies on 2014 to 2019 (read): less than cost |
| C8 | Europe strong while Tokyo is closed; EWJ open to close | 7.4 | The opening price already has it; no source |
| C9 | EFA opens too low; open to close *(S)* | 9.1 | Sector funds with a low opening gave no usable figure |
| C10 | EFA lags VGK and EWJ; night | 8 to 11 | The whole gap is 5.6 to 8.3 |
| C11 | LQD lags Treasuries and stocks; night | 3.6 | Nearest of its kind, above |
| C12 | New bond issues are digested; LQD Wednesday to Friday | about 9 | No history of issue volume here |
| C13 | Asia buys the dip in Treasuries; IEF night | 4.4 | Price changes abroad are unbiased (abstract) |
| C14 | Fright in SPY's last hour; IEF night | 4.5 | No source for a link from stocks |
| C15 | German bonds rally, IEF lags | - | Both trade nonstop; no figure |
| C16 | IEF in the night before the Fed's last quiet day *(S)* | about 12 | Half is 3.6 (read), and a night covers only part of the published window; 8 cases a year |
| C17 | A good opening for bonds after data goes on; IEF | 3.8 | No source |
| C18 | Weekly largest news on rates; IEF *(S)* | about 6 | Half is 1.7 |
| C19 | Weekend cover after a falling week; IEF | 8.2 | 20 cases a year |
| C20 | End of the week's note auctions; IEF, two sessions *(S)* | above 11 | About 30 dates a year at most |
| C21 | LQD below its official value | - | The value comes in the evening, too late |
| C22 | SPY up after 11:30 and dollar down; EFA night *(S)* | 11.3 | These funds follow SPY too strongly |
| C23 | Tokyo fades after lunch; EWJ open to close | 7 to 9 | EWJ opens hours later and knows it |
| C24 | SPY up, LQD down; one session *(S)* | 6.0 | Our junk-bond rule failed; no source. Held three sessions it needs more |
| C25 | C1, C3, C5 and C22 vote | - | Four ideas without a gain don't make one |
| C26 | LQD only after calm days | 3.6 | No reason why calm nights should pay more |

**Sources of the rows with a published figure** (read at least in part unless marked): D14 [elections](https://mpra.ub.uni-muenchen.de/302/1/MPRA_paper_302.pdf); D26 [votes](https://www.law.nyu.edu/sites/default/files/Price%20of%20Vote%20October%202021.pdf), [lent shares](https://www.unsw.edu.au/business/sites/default/files/seminars-conferences/seminar-pedro-saffi.pdf); W6 [insiders and buybacks](https://corpgov.law.harvard.edu/2016/05/04/what-do-insiders-know/) (summary); W26 [buybacks](https://www.business.kaist.ac.kr/faculty/inmoo/Articles/RepurchasesHaveChanged_June2019_final.pdf); W28, W42 [index demand](https://www.aeaweb.org/conference/2021/preliminary/paper/T4TdR8bh); W39 [shunned companies](https://dmurav.com/replications/releases/v2026-09-06/reports/paper-b5c2a9c165f9.pdf); L12 [parents](https://business.purdue.edu/faculty/mcconnell/publications/The%20Stock%20Price...2013%20jpm.2015.42.1.143.pdf); L14 [sector model](https://cdn.ihsmarkit.com/www/pdf/Sector_Rotation_model_for_US_markets.pdf) (extract); K3 [tax losses](https://www.aqr.com/-/media/AQR/Documents/Journal-Articles/AQR-The-Tax-Benefits-of-Direct-Indexing.pdf?sc_lang=en); K10 [jobs and prices](https://www.cxoadvisory.com/economic-indicators/combining-market-unemployment-and-interest-rate-trends/) (extract); V4 [convertible bonds](https://www.gla.ac.uk/media/media_199412_en.pdf); V6 [options by day](https://www3.nd.edu/~zda/IntraOption.pdf); C6 [closing auctions](https://arxiv.org/pdf/2003.10353v1); C7 [currency fixings](https://www.wu.ac.at/fileadmin/wu/d/ri/isk/VSFX_2022/Paper/Session_III_1a_Krohn__foreign_Exchange_Fixings_Returns_Around_The_Clock_0712.pdf); C16 [before the Fed](https://en.saif.sjtu.edu.cn/junpan/FOMC_new.pdf); C18 [news days](https://faculty.wharton.upenn.edu/wp-content/uploads/2012/04/Draft20111128p_edited.pdf).

### What the evening taught us
- **Few cases kill calendar and "wild day" ideas:** with 4 to 15 a year they need 35 to 140 bps.
- **A limit on large funds must bind many at once,** with nobody ready to take the other side. Most limits bite in small companies, which cost and swing more and trailed SPY: together 13 to 16% a year needed. The best kind binds in the largest companies (W4).
- **Forced trades with a formula and a clock are real,** but the fund we could buy costs as much as the pressure is worth.
- **Over months the distance from SPY decides.** Only ideas within about 1.25% of SPY can be shown with a gain below 1% a year, and there the money is small.
- **Quick check for "it lags, so it will catch up":** which part of the gap must come back to reach the need? Above a third: stop (our judgement). It takes no returns. For LQD (C11) it is 31%, for VGK and EWJ against SPY 32 and 40%. More cases don't help: with 127 instead of 74 a year LQD's need falls from 5.0 to 3.7, but the average gap from 18.2 to 12.7 bps, so the part stays at 28 to 29%.
- **Inverse index funds are cheap:** 1.8 to 2.3 bps a round trip for each unit of index (20 days, 2024 to 2026). Falling markets could be traded for an hour or two without selling short; no idea yet has the gain.

### Which idea without a figure deserves a first look? (2026-12-26)
Point 3 of [the rule](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) lets us explore an idea of our own without a source once. **None of 38 candidates is worth that now.** So "no figure" or "no source" in the tables here doesn't mean "still open for a look". The ranking rule was written before it was used; signal days were counted for a few ideas, and no return was computed. A first look can give a lead at most, never a pass, and it uses up its years for a main test.

**Five gates, in this order; the first that stops an idea counts**

| Gate | Stops | Examples |
|---|---|---|
| 1. We hold the data | 18 | Bond fund LQD that lags (C11), the hour of the bitcoin funds' price (V3), trial records (N4), IWM straddles within the day |
| 2. Neither the idea nor a close relative was looked at with our data | 2 | SPY after a morning fall (H4), tax sales when staff stock vests |
| 3. Somebody must trade at a known time, and that fixes our side | 5 | Bystander sectors (H1), Treasuries at 16:00, companies just large enough for funds (W19) |
| 4. At least 300 cases on 250 dates since 2016 | 7 | Oil producers after the settlement (H2), gold miners (H18), share price back over $5 (D31) |
| 5. The plausible gain covers two round trips | 5 | The lonely fall, the hour of the earnings call, shorts locked out after a 10% fall |
| **Then the share:** plausible gain (upper end) divided by the smallest gain a look shows in 80% of cases at t 2; at least 0.5 | 1 | The tax birthday (L1) |

**The plausible gains are guesses,** mostly the ones already in this backlog. Where there was none, a tenth of the move that sets off the trade was taken. The first four gates don't depend on them. "We hold the data" is the weakest gate: fund prices could be fetched for free. So these ideas were checked further, and nearly all fail later too: nobody has to trade (C3, C8, C9, C14, H5), too few cases (V1, V8, W25), too small a share (C11, D23) or a failed relative (C17, C24). **The bitcoin funds' hour (V3) is the exception, right on the line:** at the top of its guess (3 to 8 bps) the share is 0.5 and the gain just covers two round trips at an assumed cost. What is missing there is a history of daily inflows, not prices; without it there is no signal.

**The two best**
- **The tax birthday (L1):** holders of a share that jumped may wait a year for the lower tax and then sell; we would buy afterwards. It has a real reason, a date for each share, prices we hold, and no tested relative. But the guessed 4% a year is only 0.25 to 0.33 of the 12 to 16% a look could show. If the 4% were true, a look would reach t 2 in about 10 to 15% of cases; a worthless idea does in 2.3%. If 3 in 100 such ideas are real (a guess), about 6 of 7 "leads" would be false. Also, 40% of the cases come from 2021, and half of the companies are reserved. *To reopen:* a published gain of at least 7% a year for buying after the anniversary, or evidence that the effect sits on a few days and is at least half as large as what those days could show.
- **SPY after a morning fall, once Europe closes (H4):** 543 days, share about 0.8 with a guessed 7 bps, a generous guess. **No first look, for three reasons:**
  1. *Nobody has to trade at 11:30* (gate 3). That Europeans caused the morning's fall and stop then is our assumption; US shares can be traded from Europe until the US close. Other ideas in this list fail for the same reason.
  2. *Close relatives were looked at* (gate 2). The nearest is `vwap_reversion`: buy 15 funds, SPY among them, when they are far below the day's average price, and sell when they are back, from 2016 on. It earned about nothing before costs ([baselines](results.md#baseline-strategies)). Rule 6 in [six-intraday-ideas](research_journal/2026-12-22-six-intraday-ideas.md) is a more distant one: SPY at least 1.5% down at noon, held at three times to the close, lost in both periods (t -2.03 and -1.30, 103 days). Such days are 88 of the 543, and they have the largest falls.
  3. *The count rests on the kindest limit.* 543 days need a fall of only 0.3% from the open to 11:25, and the limits were tried after the gates were written. At 0.5% there are 298 days, below the 300 of gate 4. The 7 bps are a tenth of the average fall (68 bps); what we have learned about forced trades with many cases is 1 to 5.

  *What stays a judgement:* no test here bought SPY at just this hour. At the 8 bps a round trip that `wf` charges for core funds, 7 bps would lose anyway; at SPY's measured cost (about 0.4; the 0.8 used before is the group's with IWM and QQQ) they wouldn't. *To reopen for a first look:* evidence, without returns, that European investors sell US shares in the morning and stop when Europe closes, and the owner's decision on the cost of core funds. *For a main test:* a source from after 2015, buying only, with about 16 to 18 bps a case before costs (twice the need).

**What would make a first look worthwhile**
1. Somebody who must trade by the clock in SPY, QQQ or IWM on at least 50 days a year, and a reason for 4 to 5 bps or more. There a look can show 7 to 9 bps, the smallest gains we can see.
2. Part of the years left unseen for a main test. A look at only half of them raises the smallest visible gain by about 40%.
3. The cost that `wf` charges for core funds (8 bps a round trip; SPY's measured cost is about 0.4, corrected from 0.8 on 2026-12-26: [figures](#what-funds-really-cost-2026-12-26)) is an open point for the owner; nothing is decided here. Until then no gain of 4 to 8 bps in SPY can show a profit in a run.

*Limits:* the lists were searched for the marked words, so an idea worded differently may be missing. What counts as a close relative, and who "has to" trade, is a judgement.

### One book of several small gains (2026-12-25)
Can refused ideas pass together? Desk study: made-up returns, and swings of random picks from our prices; no gain of ours computed, nothing registered. The order of the ideas was fixed before the sums, by quality of source. **No book is worth a main test.** *Chance* = all three parts of the main test pass, at normal costs; *weighted* = more money in the ideas with more gain for their swing.

| Book, holds of up to 7 sessions | Every idea earns half its published gain | Half of them are worthless | Why not |
|---|---|---|---|
| **Three that fit our rules:** new listings before index funds buy, the night before the Fed's last quiet day, days with many dividend payments | 8% (weighted 10%) | 4% | Nearly all of it is new listings, which alone have 9%. For the other two we store no data |
| **Six:** also Treasuries at month end, days with big rate news, SPY after a weak last half hour | 9 to 13% (weighted 26%) | 3% (weighted 7%) | Calculated with 12.5 bps for month end, corrected since to 9.5, so the chances are lower. Month end is used up, the rate news source ends in 2009, and relatives of the last one failed here |
| **Five:** the three, Treasuries at month end and European funds after their home close | 37 to 45% (weighted 64%) | 11% (weighted 16%) | It rests on European funds: their source ends in 2004, and the Asian version earned almost nothing here. Calculated with 45 cases a year; counted since are 21 to 33, and month end has 9.5 bps instead of 12.5, so the true chances are lower |

- **Held for months:** three to eight ideas would reach 1 to 3% in a main test, which today only a study script could run. All shift money among the same large companies, so they move together, and without borrowing the book earns the average of their gains, not the sum.
- *Ranges:* the lower figure lets the copy that "always holds the same" earn its share of the gain too, as in the real third test. The scripts are outside the repo.
- *To reopen:* a source from after 2015 for European funds, buying only, that shows about 48 bps a case with 33 cases a year or 62 with 21 (in a book every gain is halved, also that of a repeat), or at least nine unrelated ideas that fit the rules. Then with a chance above 50% if all are real and above 20% if half are.
- **Our own near misses instead of published ideas (2026-12-26): also no.** None of the six may be a member: each lacks a published figure from after 2015 or is closed for another reason ([sums](own_ideas.md#can-several-small-gains-together-beat-spy)).
- *A reading aid, not a new rule (the owner decides whether it becomes one):* before any return, measure on random picks how the members move together, days of market stress included. If they move together by 0.05 overall, an even chance in the first part of the main test takes 15 members that each earn 0.3 of their swing, not 9; above about 0.12 no number is enough. Members that are rarely in the market on the same days suffer less from stress.

## New kinds of data that few small traders use (2026-12-25)
A search of one night for data we don't have yet: reading and arithmetic, no study, nothing computed from our prices, nothing registered. **None of 56 sources passes.** None has all four: a large published gain, on the buying side, in data after 2015, with free dated history that we may use. (54 were written down before any search, two came later: X1 and X2. The best five are X1, S36, X2, S1 and S15, here N1 to N5.)

- **Learned:** sources with many cases and a clean history (patents, government orders, visas) carry small gains. Those that could carry large ones (prediction markets, shares traded at weekends, lending fees) have a short history or none, or help only with selling short.
- **No return study from this list now.** One first check without returns is allowed, for the drug trial records (N4).

**Marks:** *(k)* = general knowledge, **not checked**; *(s)* = from a search summary only; *(r)* = read at the source. Check every *(k)* and *(s)* before relying on it. Reasons without a mark are our judgement. Numbers of cases and hours are estimates. "No study found" means that a few searches found none. *Need* and *halved* as in the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), before costs.

### The best five
| | Idea | Hold | Published | Halved | Need | Why refused | To reopen (buying only, before costs) |
|---|---|---|---|---|---|---|---|
| **N1** | **Skilled-worker visas:** each January, of the 500 largest US companies, buy the fifth with the most approved applications for their size, compared within the industry | 12 months | 2.3% a year | 1.1% | about 2.5% a year with ten years of data | Too small; showing 1.1% would take nearly 50 years | 5% a year beyond the industry, after 2015 |
| **N2** | **Patents that got little news:** each month, among companies with new patents and at least some news, buy the 30% with the least news per patent | 1 month, repeated | 4.3% a year | 2.2% | about 7% a year | Too small, and all data are from before 2015 | 14% a year beyond the industry, after 2015 |
| **N3** | **Government orders above the usual level:** buy the fifth whose new orders of three months rose most against a year before, for their size | 1 month, repeated | 4 to 6% a year, for a relative | 2 to 3% | 9.2% a year, taken from W8 | Too small. A relative of W8 (large government contracts), closed the same evening; the source measured another signal, companies that name the government as a main customer | As for W8: twice the need, about 18% a year, after 2015 |
| **N4** | **Silent good news in drug trial records** (our own): end date at least 90 days earlier, planned patients up by 25% or more, or enrolment complete ahead of plan, without a press release; buy at the next open | 5 sessions | none found | none | about 106 bps a trade, on a guessed swing | No figure to halve; good changes may be paperwork | The first check below; then a source with twice the need |
| **N5** | **Jumps in tomorrow's Texas power price** (our own): when the average for tomorrow's 16 peak hours is above three times its median of 30 days, buy the listed power producers there at 14:45 ET | to the next close | none found | none | about 47 bps a trade, on a guessed swing | No figure to halve; a handful of shares; the weather forecast says the same days earlier; a plant that fails in a cold spell loses money | At least 15 separate spells a year (counted without returns), and a source with twice the need |

**N4, the one allowed first check (no returns).** *First* a person reads the current [terms page](https://clinicaltrials.gov/about-site/terms-conditions) in a browser; no download before that. Then match the sponsors to listed companies (second and third phase, one listed sponsor) and count the usable changes a year, and the days between each change and the company's own press release. **Close it if fewer than about 150 a year remain, or if the press release came first in more than half.** About 3 hours. Passing it is no permission for a study: the need stays. Nor for a first look at returns: ranked on 2026-12-26, N4 already fails because we don't hold the data ([gates](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26)).

**What the needs rest on** (recomputed while writing):
- *N1:* +2.28% a year, t 2.87, October 2008 to December 2020 give a yearly swing of 2.8% against the industry. The source's top fifth holds about 200 companies, ours would hold 100, so the true need is probably higher. Without the largest companies the paper finds over 3% beyond the usual factors, instead of 1.8 to 2.3%, so among the 500 largest the gain may be smaller.
- *N2:* +0.36% a month, t 2.70, 2000 to 2014 give a swing of 6.2% a year, so 5.5% after ten years, plus 1 to 2% for monthly trading (assumed).
- *N3:* 35 to 50 bps a month times 12. The need is W8's, not computed for this rule.
- *N4:* assumes a swing of 12% over five sessions, 200 cases a year, ten years, 30 bps of cost. **At the 150 cases of the first check it is about 118 bps.**
- *N5:* assumes a swing of 2.5%, 40 days a year, nine years, 10 bps of cost. The days come in a few spells. **If each of 15 spells a year counts once, it is about 71 bps.**

**Terms of use and sources:**
- *N1:* terms read: the immigration service lets its information be [distributed or copied](https://www.uscis.gov/website-policies) and says nothing about automated access. The Labor Department's files are not cleared (its page refused our request). [Paper](https://jfqa.org/wp-content/uploads/2026/05/26679_Undervaluing_Skilled_Immigrants.pdf), table read: top fifth weighted by size, held 12 months, beyond its industry, no trading costs mentioned. It ranks at the end of September, before the figures are public; it reports that a gap of three months leaves its regressions intact.
- *N2:* terms read: most material of the [patent office](https://www.uspto.gov/terms-use-uspto-websites) is in the public domain; bulk files only, no mass access through the search pages. Whether the new portal needs an account isn't checked. [Paper](https://topcat.aeaweb.org/conference/2020/preliminary/paper/AfbKdS7N), table read: weighted by size, beyond its industry, before costs. It ranks only companies with at least one news item, so it says nothing about patents that nobody wrote about.
- *N3:* **not fully cleared.** The [data description](https://www.usaspending.gov/data/about-the-data-download.pdf) (searched, not read in full) names no licence or limit that we found; the [catalogue](https://catalog.data.gov/dataset/usaspending-gov-federal-award-subaward-and-account-data) says that no licence was given *(s)*. Defence orders come 90 days late *(r)*, and records are corrected later. [Paper](https://topcat.aeaweb.org/conference/2020/preliminary/paper/hSEN75b4), read in part: 1979 to 2014. Its portfolios only buy (companies without government sales get no weight), the gain is what is left beyond market, size and similar factors, and trading costs aren't mentioned.
- *N4:* **current terms not read:** the page shows no text to our tools. The [version of 2009](https://webarchive.library.unt.edu/eot2008/20090130185838mp_/http:/clinicaltrials.gov/ct2/info/terms), read in part, gives the data to everybody free of charge and asks for attribution. No study of these changes was found, in a few searches. Dated versions of the records go back many years *(k)*; the way to fetch them isn't documented *(s)*.
- *N5:* terms read: the [grid operator](https://www.ercot.com/help/terms) lets public contents be used and passed on unchanged, and raw data be used in analyses. Its interface has [terms of its own](https://www.ercot.com/help/terms/data-portal), read in part; the yearly files don't need it. That the prices are out by 14:30 ET *(s)*, and that the files go back to about 2010 *(k)*, isn't checked. No study was found.

### Not reopened: low short interest through a paid reseller
Buying shares that few people have sold short has the largest buying-side figure met that night: about 1% a month beyond four usual factors (market, size, value, momentum), so not the plain gain of a buyer. **It stays closed.** The evidence ends in 2005 (1988 to 2005) and was seen only in a [summary](https://alphaarchitect.com/the-good-news-in-short-interest/), which doesn't say how the shares were weighted. The terms are unclear: we don't use FINRA's own files because of its terms ([below](#looked-at-and-dropped-without-a-test-2026-12-22)), and whether these still apply to a reseller's copy is open. The reseller's own terms allow personal research and investing, but forbid training a learning model with the data and ask for deletion within 30 days of cancelling; its files begin on 2017-12-29.

### The other 51 sources, one line each
S and X numbers are those of the search. A reason applies to this use, not to the kind of data for ever.

| | Source | Why not |
|---|---|---|
| | **Government and agencies** | |
| S2 | Medical device clearances, weekly *(k)* | Only student theses with short windows found *(s)* |
| S3 | Drug shortages and inspection findings | 20 to 50 cases a year; pages are overwritten *(k)*, so no dated copies |
| S35 | State notices of mass layoffs | Bad news, so the selling side; the day a notice became visible isn't known *(k)* |
| S38 | Federal Register, documents shown at 08:45 before publication *(k)* | 20 to 40 that matter a year; relative of the closed agency decisions |
| S39 | Anti-dumping decisions | About +3% in an old extract *(s)*, but only 10 to 20 a year in tiny industries |
| S40 | Treasury's daily cash, cash parked at the central bank | One market, watched by many; no figure for a gain found |
| S41 | Central bank's loans of single Treasury notes | No way to a fund we can buy |
| S42 | Medicare enrolment and drug prices | About 12 dates a year; analysts read them |
| S43 | Car complaints and recalls | Few makers, bad news only; records are edited later *(k)* |
| S46 | Hurricane, fire and earthquake feeds | 5 to 15 cases a year, and everybody watches |
| S47 | Sewage and flu data | Begins in 2020 and is revised *(k)*; a tiny group of makers |
| S48 | Monthly gambling revenue of the states | One industry, a handful of shares; begins in 2018 *(k)* |
| S52 | Radio licence tests, trademark filings | Few surprises, nothing measurable |
| | **Exchanges, clearing, lending** | |
| S4 | Public tape of credit insurance on single companies | Shares lead credit, not the reverse *(s)*; terms not found |
| S5 | A broker's public list of lending fees | No history, only today's list *(s)*; a high fee means a low return, so the selling side only |
| S6 | Exchange lists of shares with failed deliveries | Nasdaq's site forbids copying and storing *(r)*; the gain of 1 to 4% is from one month of 2005, 138 cases *(s)* |
| S7 | Options volume by kind of customer | Terms page refused our request; not usable until read |
| S8 | British and European registers of short positions | No profitable signal in the UK in a study of 2024, and the names there end on 2026-07-13 *(s)* |
| S50 | Holdings that active funds publish each evening | No dated history *(k)*; relative of the closed fund flows |
| S51 | Japan: weekly buying by kind of investor | 52 dates a year for one fund |
| | **Prediction markets and crypto** | |
| S11 | A US prediction market on company results | Its page for results opened on 2026-08-04 *(r)*, so nothing before our cutoff; look again in 2028. Agreement not readable. *Corrected 2026-12-26:* it isn't only a source of data. Its contracts on all kinds of events can now be bought through Alpaca; refused because of the fee of at least 2 cents a side ([sum](search_map.md#event-contracts-at-alpaca)) |
| S12 | A second prediction market | Too short for results; one study saw forecasts improve very little *(s)*; terms not found |
| S13 | Shares as crypto tokens at weekends | Months of history; direction right in 53 to 54% of cases, "always up" in 55% *(s)*; closed to US users *(k)* |
| S14 | Crypto funding rates and forced sales | Relative of the failed rules in which bitcoin leads |
| | **Weather, energy, shipping, travel** | |
| S16 | Electricity demand by the hour | The weather says it earlier; revised *(k)*; page refused our request |
| S17 | Gas ordered into export terminals | About 20 cases a year; paid services are faster |
| S18 | European gas stocks | Relative of the closed gas report; revised *(k)* |
| S19 | Status of nuclear reactors | Few surprises, a tiny part of the owners' profit |
| S20 | Airport passenger counts | One industry, few independent weeks |
| S22 | Ports and containers | No test found; good data costs money |
| S23 | Ship positions | The past costs more than $30 *(k)* |
| S24 | Freight rates | Needs a licence *(k)* |
| S53 | Flights of business jets | Seven takeovers in the one source *(s)* |
| | **Consumers, web, prices, jobs, courts** | |
| S21 | Seated restaurant guests | Begins in 2020 *(k)*, one industry |
| S25 | Egg and meat prices | Two or three shares |
| S26 | Weekly housing data | One industry, and builders react to interest rates first; terms not read |
| S27 | Prices of memory chips and graphics cards | Needs a licence; the past is paid *(k)* |
| S28 | Sales ranks of a large online shop | No study of ranks found, only of ratings *(s)*; about $20 a month *(k)*; terms not readable |
| S29 | App charts | The past costs more than $30 *(k)* |
| S30 | Player counts of computer games | The licence is for apps shown to users *(r)*; few makers |
| S31 | Box office and streaming charts | A small part of the companies' profit; site refused our request |
| S32 | Downloads of software packages | Robots distort the counts; for code activity 0.08% on the day, not significant *(s)* |
| S33 | Search interest by product | Terms bar automated access against the site's robot rules *(r)*, and past values change with each request *(k)*. [+27 bps](https://www3.nd.edu/~zda/Google_Earnings.pdf) in the three days around results for one usual step more searches, t 2.64, 2004 to 2008: a slope, not a buying rule *(r)* |
| S34 | Job ads | Company data is paid; 9% a year, but buying and selling short together *(s)*; the free sector index was revised in 2024 *(r)* |
| S37 | Patent disputes and court files | Decisions are closed as jumps, new suits are bad news; terms page refused our request |
| S44 | Lists of stolen data | Partly criminal sites, which we don't use; bad news only |
| S45 | Trades of members of Congress | Up to 45 days late *(k)*, and widely copied |
| S49 | Posts of the US president | Too fast for us |
| S54 | Used car prices | 24 dates a year, a few shares; needs a licence *(k)* |
| | **Asian trade data** | |
| S9 | Monthly sales of every company in Taiwan | Works for Taiwanese shares *(s)*; no study for US shares; 12 dates a year |
| S10 | Korean exports of the first 10 and 20 days | 24 to 36 dates a year, preliminary figures *(k)* |

## Looked at and dropped without a test (2026-12-22)
These are single ideas, not categories: don't scout the same one again without a new reason. Where no reason is given, none was written down.
- ~~Opening-range breakouts in stocks in play (Zarattini, Barbon, Aziz 2024)~~: closed 2026-12-23 without a run (journal 2026-12-23-stocks-in-play): published edge 7.9 bps a trade (derived), quoted round trip 11.3 to 15.7 bps.
- **Low share of short sales in daily volume (FINRA files):** FINRA's terms of use forbid bulk downloads, building a database and models that predict trades. Looked at again 2026-12-24: the terms still say so (our reading, no legal advice), and the long side would be worth about 16 bps before shrinking, only above $100M a day.
- **Text of company filings** (desk study 2026-12-24, no returns looked at, several sources read only as search extracts; needed: about 49 to 58 bps over five sessions before costs (corrected 2026-12-25; before, 36 to 47), purchases only, evidence from after 2015; costs about 15 bps from the table):
  - *Unchanged 10-K/10-Q text:* 2 to 3 bps after shrinking. The long side fades quickly, the short side runs for six months.
  - *Unchanged risk factors:* about 9 bps after shrinking (22 before, if half the spread is on the long side). *To reopen:* a study on years after 2015 that shows the long side separately, in mid and small caps, with at least 100 to 115 bps in five sessions beyond similar stocks, or 75 to 95 beyond SPY (raised 2026-12-25; before, 50).
  - *Wording of 8-Ks:* no link to later returns in the sources found.
  - *Going concern, late filings, SEC comment letters:* the known drift is bad news, so at most a reason not to buy. No US evidence from after 2015 found.
- **First 13D filings, five sessions:** probably too few events (roughly 80 a year), and most of the rise comes before the filing.
- **Closing-auction dislocations:** too small. Looked at again 2026-12-24: [about 9 bps into the close](https://www.dimensional.com/us-en/insights/measuring-the-costs-of-index-reconstitution-a-global-perspective) for stocks added to an index (extract), a few dates a year, no free imbalance feed. **Trading halts:** obscure stocks. In large stocks 83 to 87% of pauses reverse ([SEC staff](https://www.sec.gov/files/marketstructure/research/luld-white-paper.pdf), extract), but they are rare and cluster in two or three crashes. **Short interest:** 0.1-0.2% a quarter.
- **Analyst upgrades:** the drift is gone, and there is no free history. **S&P additions:** mostly gone since 2010. **Splits.**
- **Index changes and company events:** S&P and Russell deletions, spin-offs, reverse splits, lock-up expiries, secondary offerings (with a reason in [`own_ideas.md`](own_ideas.md), "Decided: dropped after a second look"). (Small cash mergers: closed 2026-12-23, see "Calendar, flows and funds".)
- **Funds and flows:** leveraged-fund flows, commodity rolls, CFTC positions, bitcoin fund flows, volatility funds.
- **Odd-lot tenders** (holders of under 100 shares are bought out in full): Alpaca charges $100 per voluntary election (fee schedule revised 2026-12-11). In 20 completed offers from March 2023
  to December 2026 (so partly after the research cutoff) the mean gain was +2.7%, about -0.1% without one outlier; after the fee one of the 20 made money.
- **Closed-end fund tenders:** the same fee; published gain about 0.5%, not significant.
- **Trades somebody is forced to make** (desk studies of 2026-12-24 and 25: reading and arithmetic, for the last one also the size of price swings, never their direction; no returns of ours looked at; needed and halved gain as in the entry check, in bps a trade before costs; errors and costs are estimates unless a line says otherwise):
  - *Stocks that funds must sell because their investors leave,* bought afterwards and held for six months: needed about 550 in thinly traded stocks and 480 without tiny ones (corrected 2026-12-25; before, 258 and 194), halved gain about 146 and 55. The gain is our conversion to buying only, from a [preprint](https://arxiv.org/abs/2605.30672) without peer review (read in part; data 2003 to 2024, nothing separate for after 2015 in that part). Another [paper](https://www.ceibs.edu/files/2021-02/001-huang-sheng_jan-2020.pdf) (extract) says part of the fall is information. We don't store fund flows.
    *To reopen:* a reviewed result from after 2015, buying only and with dates that were public then, of at least 1,100 bps in six months in thinly traded stocks, or 970 without tiny ones, beyond similar stocks; measured beyond SPY, 520 or 390 are enough (raised 2026-12-25).
  - *Called warrants of former SPACs* (holders exercise and sell the shares): in a [paper](https://efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2024-Lisbon/papers/finne-haga-spacs-and-their-warrants-20240115.pdf) on 66 cases the price falls 9.0% beyond the market until the deadline and another 7.5% in the 20 sessions after it, so buying loses, and we can't sell short. Needed about 1,245, halved gain 448, and that only for a short seller. *To reopen:* evidence of a rebound after the deadline that reaches the need when halved, buying only.
  - *End of the quiet period* (banks' analysts may start coverage some weeks after a listing), five sessions: no source for a gain today, and the day that matters now is **not measured**. Two student theses took day 40 after the listing, the older rule, and found -12 bps ([2012 to 2015](https://thesis.eur.nl/pub/45325/Kempen-F.R.M.-450773-.pdf), 538 listings, t -0.2) and -5 bps ([2012 to 2018](https://thesis.eur.nl/pub/67737/561959.pdf), 225 listings), both beyond the market, from two days before to two days after. The banks' analysts now wait 25 days by habit; the [rule](https://www.finra.org/rules-guidance/rulebooks/finra-rules/2241) asks every bank in the offering for at least 10, and for none at "emerging growth companies", which most new listings are. Looked for again on 2026-12-25: no study found that measures day 25 after 2015. From two days before to two days after day 25, listings of 1996 to 2000 gained 3.1% beyond the market (1,611 listings) and those from January 2001 to mid-July 2002 1.4%, not significant (94); both read in a [follow-up paper](https://site.warrington.ufl.edu/ritter/files/2016/01/The-IPO-Quiet-Period-Revisited-2004-02.pdf). Needed about 120 to 145 with all 677 listings we counted, and 140 to 165 with the 412 that aren't reserved. *To reopen:* a study of day 25 with data from after 2015 and a gain that reaches the need when halved.
  - *Index funds buying large new listings on their fifth trading day,* bought at the open of day 2 and sold at the close of day 5 (idea of 2026-12-25). Since 2017 the CRSP indexes, which Vanguard's total-market fund follows, add them at that close. A [paper of 2026](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4929872) finds over 5 percentage points more than for other new listings, with much of it gone again within three weeks (only the summary and articles about it were read; the 5.16 points used here are from a trade article and run from the close of day 1, a night before we could buy; number of cases, t and the gain of buying alone not seen).
    **Not worth a test: the swings are too large.** Halved, the gain is about 258 bps, and only if all of it were ours. One such trade swings by about 23% (20% without two listings that hardly traded and may not qualify). With equal positions about 460 to 580 would be needed (530 to 700 for the 219 listings since 2019); the range depends on whether every trade or every week counts the same. For those 219, smaller positions in listings with a wide range on day 1 bring the need down to about 355 to 385; that range is a fairly good guide to the later swings (rank correlation 0.70). Only perfect knowledge of each risk, which nobody has, would bring it to about 250 to 300. By our estimate a main test with the day-1 rule would pass in about 16 to 20 of 100 cases if the whole 258 were ours and all listings gained the same. It would be fewer if calm listings gain less, or because the first night is lost. So it would probably miss the effect; that doesn't show the effect is absent.
    *How measured:* from daily ranges and the size of overnight gaps, never their direction, on 261 listings that aren't reserved today (April 2017 to June 2026; 88 of them could still be drawn as reserved). Which listings qualify is partly estimated from volume, and the 30 bps for a round trip are an estimate. Lone price spikes in three of the five wildest cases couldn't be checked against a second source.
    *To reopen:* the paper's gain for these listings alone, from the open of day 2 to the close of day 5 and before costs, is at least about 765 bps if calm and wild listings gain the same, or 1,030 if the gain grows with the risk, because smaller positions in wild listings then also cut the gain. Half of it would just reach the need with positions sized by day 1, for about an even chance.
- **Options and very aggressive intraday for a small account** (desk study 2026-12-25: reading and arithmetic, no returns or prices of ours looked at; *share of the need* = halved published gain divided by the need of the entry check; the published gains were converted by us to one contract and to the side we could trade; these conversions, all costs and all swings are estimates). None reaches its need, so none is proposed for a test:

  | Idea | Share of the need | Why not | To reopen |
  |---|---|---|---|
  | Same-day straddles with a limited loss (iron flies) on the small-cap fund IWM, only when a model calls them mispriced (our extension of a [paper](https://fmai.memberclicks.net/assets/docs/Derivatives2025/Almeida.pdf) on the S&P, read in part) | 0.4 to 0.7 | The paper trades a single call hedged with the index, on the S&P. Its authors say the gain faded once these options were listed daily (May 2022); nothing shows that it lives on in IWM. A trade risks about $160 | Real round trip of the four legs of $5 or less, and a gain from after 2022 of at least about $26 a trade before halving. Needs paid quotes ($80 a month): not bought |
  | One-month calls on low-priced stocks, sold against 100 shares and held to expiry ([paper](https://finance-conference.wpcarey.asu.edu/sites/default/files/imported/21-11-20-04-07-04_Cheap_Options_Are_Expensive%20(1).pdf), 1996 to 2017, read in part; it hedges with fewer shares) | 0.26 | 0.68% a week at the middle price, 0.35% with half the spread paid; carried on to the full spread, almost nothing is left (our estimate) | Fills at a quarter of the spread, and 0.8% a week at the middle price after 2017 |
  | One-month call spreads on the VIX, sold ([paper](https://doi.org/10.1017/S0022109018001436), abstract only; the gain is second-hand) | 0.22 | About 125 separate months, mostly the same risk as owning stocks | At least $110 a spread after 2015, net of the stock market's part |
  | Limited-loss straddles sold after a jump in one stock's volatility ([thesis](https://researchportal.hkust.edu.hk/en/studentTheses/overreaction-to-volatility-shock-and-option-returns/), abstract only) | 0.13 | The published gain is for buying and selling together | The sold side alone above 20% of the premium after 2015 |
  | The day's losers among the smallest fifth of stocks, last half hour ([paper](https://www3.nd.edu/~zda/EOD.pdf), 1993 to 2024, without stocks under $5 and the very smallest; read in part) | 0.08 | 13 bps a day before costs, all of it from buying the losers; we estimate a round trip at 40 bps. In the 100 most traded stocks it failed here (2026-12-22-last-half-hour) | A measured round trip of about 3 bps or less in these stocks |
  | Same-day S&P straddles (XSP) with a limited loss, sold every noon (same paper as the first row) | 0.05 | Measured for a hedged call, not a straddle: sold every day it earned almost nothing before costs, even at the best hour, and lost after them. Sold straddles did gain before costs; we found no figure after costs | At least $98 a contract before halving; even with almost no costs about $40, because of the swings |
  | XSP options sold because they are dearer than the ten times larger SPX (same paper as the second row) | 0.04 | A clean hedge needs SPX options, far too large for us | At least $170 a contract before halving, or an affordable hedge that removes most of the swings |
  | Quoting one XSP contract on both sides, inside its wide spread | no figure | Can't be tested on past data, and paper fills prove nothing here | A real options account that has real-time quotes anyway: 100 trips with one contract, stop at -$300, at least +$4 a trip after all fees |

  *Learned:* being small opens doors, but in these ideas it wasn't enough. By our estimates a round trip costs about $10 to $25 a contract, and the halved gains are about $3 to $15. Where the gain covers the cost (the first and third rows), it is still too small against the swings or the safety margin.
- **Reverse-split round-ups:** $2 to $3 each, and Alpaca states no round-up policy.
- **Calendar and diagonal option spreads:** shelved after counting costs, not run (journal 2026-12-22-options-term-structure). Mean costs of $13 to $40 a trade (SPY) exceed any plausible edge; an earlier calendar
  (P5 in journal 2026-12-22-options-strategies) had already failed. A new reason would be whole calendars that really trade at about a third of the quoted cost.
- **Raised guidance between earnings reports** (SEC full-text search on 8-K filings, 2016-2026): too few events. 177 usable ones in 10.5 years, about 17 a year against about 200 needed, because raises are nearly always filed with the results.
  Even the widest net gives about 100 a year, and only if every hit were a real raise. No return was looked at.
- **8-K item types without the filing's text:** counted only, without looking at returns (mid and small caps at $50M a day or more, 2016-05 to 2026-06, away from earnings). The frequent items
  (5.02, 7.01, 8.01, 1.01; roughly 900 to 1,400 a year each) mix good and bad news, so they give no direction. Those with a clearer direction are too rare: restatements 2 a year, auditor changes 10,
  terminated agreements without new debt 40. Round trips cost 13 to 15 bps.
- **Run-up before expected ex-dividend dates, mid and small caps:** about 2,560 events a year, but plausible 5 to 9 bps before costs against 15 to 19 needed at closing costs (80% power). Large caps are already falsified
  (journal 2026-12-22-expected-dates, rule B). No return was looked at.
- **Information transfer to peers at earnings:** counted only, no return of the idea looked at. Buying the peers that fell most on others'
  reports, before their own: about 204 trades a year, 5.7 bps a round trip, plausible 8 to 19 bps after costs against 60 to 70 needed (80%
  power). Laggards after a strong early reporter: about 8 against 35 to 41, and laggards kept lagging in two earlier studies.
- **Trades that someone must make at a known time, in cheap funds** (14 ideas; no return looked at): none has a plausible edge above both its
  cost and what our data can detect. Closest, too weak to test rather than disproved: an inverse bond fund in the hours *before* 10-, 20- and
  30-year Treasury auctions (36 a year, plausible 7 bps before an assumed cost of 3, 7.8 needed). A measured TBT spread well below 3 bps or
  TLT minute prices from before 2016 would reopen it. The others: London currency and gold fixings, bond futures settlement, nights before and days
  of macro releases, payday money, Treasury settlement and coupon dates, month-end bond index pricing and currency hedging, VIX settlement,
  quarter-end window dressing, country funds while their home market is closed.
  *Looked at again 2026-12-24, 30-year auctions only:* still closed, about 2%. The [New York Fed](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr1188.pdf) (read in part) finds 14.3 bps around the auction in 2015-2024, about 9.8 of them before it (our split). For the fund that is about 8, or 3.3 after the usual loss, against 1.5 of cost; about 15 needed with 12 a year. An independent futures test loses 5.2 bps a time since 2020 (extract). *To reopen, now:* a published gain of at least 10 bps before costs on auctions after 2020; a tight TBT spread alone no longer does.
- **Eight more flows with a known date** (2026-12-23; reading and arithmetic, no price data opened): **no new candidate for January.** Fixed before the search: a chance under 10% to pass a main test at 10 points closes an idea.
  All eight are below it. The chances are judgements: published size, less 58% where it comes from a paper or a broker, spread over the holding time, less cost. Noise and costs are assumed, not measured. "Visible" is the gain after costs that passes half the time, with data since 2016.
  With ten yearly events t must reach about 3.6, not 2.83. Most sources were seen only as abstracts or search summaries.

  | Flow | New? | Found | Events a year | Noise / cost (bps) | Visible (bps) | Chance |
  |---|---|---|---|---|---|---|
  | Taxable closed-end funds at New Year | sibling of the municipal pass | discounts narrow about 2 points in January (a manager's remark, about 2015) | 1 | 200 / 20 | 226 | about 4%; 8% at a noise of 150 |
  | Losers sold before stock funds' tax year ends on 31 October | sibling of the January losers | +2.7% in November since 1990 (broker, market not taken off) | 1 | 200 / 30 | 226 | about 1% |
  | Shares sold for tax when staff stock vests, bought just after | yes | no measured effect | many, in clusters | - / 5 to 30 | 15 | 1 to 3% |
  | Closed-end funds after a rights offering expires | yes | premium turns into a discount during the offer (120 offers, 1988-1998); no rebound measured | about 11 | 300 / 30 | 79 | under 4% |
  | Companies buying back again after the earnings blackout | sibling of buyback announcements | no significant difference | 4 clusters | - / 5 | 15 | under 1% |
  | Bonds cut to junk, through a fallen-angel fund after month end | yes | -9% in five weeks, later recovered (2011 study); other studies find no price pressure | 12 | 50 / 5 | 13 | under 5% |
  | Countries moved between MSCI's indexes | sibling of index changes | +23% from announcement to the date, then -12% (17 cases, 2000-2015) | about 1 | 300 / 20 | 339 | about 1% |
  | Municipal bonds in May to July, when much debt is repaid | sibling of the municipal trend and coupon dates | +0.83, +0.43 and +0.82% a month over ten years (broker, interest included) | 12 to 13 weeks | 50 / 2.5 | 12 | under 1%; 13% without the 58% |

  - *Taxable closed-end funds:* the 4% assumes that the 2 points come evenly over January, so about 85 bps after costs in the days held, without the 58% because it is a manager's remark. From about 124 bps the chance would be above 10%. *To reopen:* a published measurement of the first January days that shows at least that much after costs.
  - *Municipal bonds in summer:* above an ordinary month (0.25% assumed) about 10 bps a week, 4 after the usual loss, 2 after costs. The 13% isn't a fair figure: the three months were picked as good ones from the same ten years we would test on, and movements of all bonds are still in them.
  - *Vesting is the only one with a new mechanism.* Assumed: stock pay of 1.5% of a company's value a year, 40% withheld, four dates. That is 0.15% of the company sold per date, or about 15 bps of pressure if 1% sold moves the price by 1%. Half of it coming back is 7 bps, against 5 of cost in large companies
    and about 30 in small ones; companies that withhold the shares themselves sell nothing. If staff sell as much again of their own accord, 10 bps are left in large companies (17%), but nothing we found supports that. *To reopen:* a published rebound of at least 20 bps in large companies.
    The volume on vesting dates was checked too, see the next point.
  - *Vesting, volume check* (2026-12-23; the rule was written about a minute before the first output, by file times only: rule and script were not committed before the run, as the roadmap asks; volumes only, no price or return; `docs/research_journal/scripts/`, `2026-12-23-vesting-rule.md` and `2026-12-23-vesting-volume.py`):
    **stays closed.** Predicted day: the date on which at least three insiders had shares vest a year earlier; large and mid companies, 2016 to June 2026; extra volume over that day and the next,
    against the company's normal day and comparison stocks. Needed to reopen: 20% of a normal day; under 5% closes.
    - Company kept shares for the tax (code F): **+1.2%** (standard error 1.0) on 4,442 days in 470 companies. 66% of the predictions fully came true (three insiders again), and the real days show no more (+1.4%).
    - Shares sold on the market instead (codes M and S, no F): **+6.8%** (2.4) on 753 days in 159 companies; +11.5% to 2020, +2.6% since 2021. Between the lines, so "not shown". Placebo, 30 sessions later: -2.6% (F) and -2.1% (M and S); measured against that the extras are about 3.8 and 8.9%, which changes no verdict. On the real days it was +27.6%, but only 32% of the predictions came true in this sense, and insiders also choose such days themselves.
    - Limit: insiders' dates stand in for the staff's. Staff who vest on other days aren't seen. Only a published rebound can still reopen it.
  - *The rest* fail on the number of events or on the lack of any measured gain. More reading won't change the first.
  - Sources: [2-point January rebound](https://www.investmentnews.com/equities/closed-end-funds-trading-at-steepest-discounts-in-eight-years-as-investors-sell-ahead-of-rate-increase/64953), [November](https://www.itiger.com/news/2578961713), [vesting](https://www.nber.org/papers/w20476.pdf) (about CEOs' news, not price pressure),
    [rights offerings](https://ideas.repec.org/a/cup/jfinqa/v37y2002i02p177-200_00.html), [blackouts](https://alphaarchitect.com/buyback-blackout-periods-do-not-negatively-impact-market-performance/), [fallen angels](https://www.morningstar.com/funds/what-fallen-angels-have-offer) and
    [the opposite finding](https://pure.psu.edu/en/publications/forced-selling-of-fallen-angels/), [MSCI](https://www.nber.org/papers/w23557), [summer months](https://www.advisorperspectives.com/commentaries/2026/06/25/summer-seasonal-municipal-bonds-reliable-tailwind).
- **Eight option ideas** (2026-12-22): month-end switch through call spreads, settlement night through calls, selling calls over the monthly rollover, $1-wide put spreads held to expiry, deep calls instead of shares,
  calls on the weakest sector funds, box spreads, same-day condors. None has a plausible edge above its cost that our data could show. No return was looked at.
  *Looked at again 2026-12-24:* calls over the monthly rollover 3% ("One search per trading style" above). Box spreads yield 10 to 30 bps above Treasuries ([New York Fed](https://libertystreeteconomics.newyorkfed.org/2023/10/options-for-calculating-risk-free-rates), extract), but one contract ties up too much. Same-day S&P options are dear, but not mispriced after costs, 2020-2024 ([HKUST](https://bm.hkust.edu.hk/bizinsight/2026/04/are-0dte-options-mispriced), extract); more on them in "Options and very aggressive intraday for a small account" above.
- **Rejected in the idea search of 2026-12-22** (nothing was tested):
  - Buying ahead of index funds' rebalancing: about 33 bps after decay against 50 needed after costs; few dates, and it needs past holdings.
  - Funds against similar funds: 1 to 2 bps a day, in foreign, illiquid funds.
  - Dividend payment days: +5 bps against 16 needed.
  - Single-stock leveraged funds' trading at the close: no effect in US stocks.
  - Weekly reversal of lottery-like stocks: needs shorting and trade-level data.
  - Retail order imbalance: about 3% a year.
  - Preferred shares around the rebalance of the PFF fund and on ex-dividend days: no measured effect found, and no data. Preferred shares against their own siblings are a different idea, dropped on 2026-12-24: [`own_ideas.md`](own_ideas.md).
- **Mid and small caps, screening of the untouched data** (2026-12-22; counts, published evidence and arithmetic, no returns): **no idea is worth it.** In brackets, in bps after costs per trade of five sessions: what is needed for a 50% chance
  at 10 points on all companies / half the published size.
  - Insider sales followed by a purchase (22 / negative): prices keep falling, no rebound found. Officers and directors sold on 123,726 days in the two bands.
  - Regular insider sellers who stop (24 / -11): an effect over months, not days.
  - Routine 10-K and 10-Q filings (33 / -6): the signal needs the text.
  - Notices of late filing (138 / negative) and late reports (126 / negative): about 24 events a year, usable only to avoid names.
  - First 13G filings (41 / at most +13): the deadline change of 2024 also splits the sample.
  - Overnight against day (4.7 a night / -8 to -15): it needs a round trip every day.
  - Ranking by volatility or liquidity (22 / about 3).
  - Expected results dates (41 / -7 to +21), the closest: its large-cap study lost before costs, and its own rules allowed mid caps only after a pass.
  - Purchases by 10% owners (54 events a year) and cancelled sales plans (311 in total): too few.
  - *Lessons:* most well-documented effects here are bad news, which a long-only account can't use. And for a long-only basket more events help only up to a point: its own movement against SPY asks for about 15 bps after costs (32 before) per five sessions, even with unlimited events.
  - *To reopen (raised 2026-12-25):* published evidence from after 2015, long only, before costs, over five sessions: at least 100 to 115 bps beyond similar stocks, or 75 to 95 beyond SPY.
- **Shorting on bad news** (small stocks that jump 30% or more: "One search per trading style" above)**:** rejected 2026-12-22 by reading and arithmetic, no returns looked at. Estimated chance to pass a main test: 1%, at most 3% (a judgement).
  - *Not available at $1,000:* Alpaca asks for $2,000 of equity to short, and whole shares only. Puts on single stocks cost about 50 to 250 bps of the position a round trip (model prices with quoted spreads, not measured).
    A short's loss has no limit, and SEC Rule 201 restricts shorting after a fall of 10%.
  - *More money doesn't fix it.* Bps after costs per trade of five sessions, at half the published size, against what 10 points need: insider sales -9 to -1 against 22 to 27; late notices +1 against 138 (24 events a year);
    bad earnings surprises about -18 against 38 to 48 (no measurable fall on days 2 to 5 since 2011 outside tiny companies).
  - *Main source:* [Muravyev, Pearson, Pollet](https://conference.nber.org/conf_papers/f184100/f184100.pdf) (read in part). Over 162 known effects the short side earns about nothing once stocks with borrow fees above 1% a year are left out. (Corrected 2026-12-25: here stood "about 0.2 bps a month", but that is the return of the shares, t 0.04, not of the short seller.)
    Table, July 2006 to December 2020, the tenth of stocks to sell short, a month, against similar stocks, before trading costs: all stocks -24 bps, -1 after borrow fees (t -0.10), 0 without the dear ones. So the gain sits where borrowing is dear, and the fee takes it.
  - *Looked at again 2026-12-25* (reading only): **shorting stays off.** The [known rules looked up again](known_rules_again.md) don't meet the condition below: stocks that many have sold short fell by 16 bps a month weighted by size (t -2.2) and 40 equally weighted (t -4.6), 2003 to 2024, fees not taken off. That is 4 to 9 bps a week.
  - *Fees at Alpaca* (page read 2026-12-25): [no locate or borrow fee](https://docs.alpaca.markets/docs/margin-and-short-selling) on more than 5,000 shares that are easy to borrow. Others must be reserved first, through the interface, for a fee that isn't refunded, plus a daily one, both by the 100 shares. Our cost model goes on charging 0.5% a year, which is stricter for the easy ones and too little for the dear ones. It changes nothing: in shares that are cheap to borrow, the source finds no gain.
  - *Not checked:* shares called back by the lender, dividends owed on a short, fees of single companies, and our own account's terms. The main source ends in 2020; no later one was found that splits by borrow fee.
  - *No past borrow data here,* so a backtest could only reject the idea, never prove it.
  - *Tried before, none passed after costs:* shorts in the minute models, in intraday momentum (journal 2026-12-21-intraday-momentum) and in the tug of war (journal 2026-12-21-tug-of-war).
  - *To reopen:* a study on data after 2015, in stocks that are cheap to borrow, the short side alone over five sessions, with at least 80 to 90 bps before costs for insider sales or 135 for the worst tenth of results.
- **Quiet bond funds and near-identical pairs** (2026-12-23; costs and volatility measured, no rule's return computed): no study. The 10-day trend on eight unused credit funds needs about 3.1% a year after costs against bills, with stock and long-bond exposure taken off (2.2% without spring 2020) against a plausible 0 to 1.5% (a judgement), and those funds correlate 0.90 with the four already tested.
  Switching to the cheaper of two similar funds is quiet (0.7% a year) but worth at most about $5 a year on $1,000. The pairs' 1- and 5-day spreads were seen, so 2016-2026 is not blind for them (GOOG/GOOGL included). Distribution nights: +1.6 bps published against 8 to 11 needed before costs.
  - *To reopen:* a permitted source of daily net asset values with publication times, or evidence after 2015 of about 8% a year before costs, beyond bills and after exposure to stocks and long bonds (twice the need of about 3.9; about 5.2% is enough only if it repeats a rule published before). It must also beat always holding the same funds.
- **Trading outside regular hours** (2026-12-23; spreads measured, no returns looked at): no study. Alpaca allows limit orders, also fractional ones, from 04:00 to 20:00 and overnight, but spreads are wide: half-spread a side, mean, for the top 100 stocks 58 bps at 07:00, 26 at 09:15, 24 at 18:00; 17 fifteen minutes after results filed in the evening. (49 to 61 random moments each, unusable quotes left out, so rather too low.) Core funds stay cheap (0.6 to 4 bps on average; TLT and GLD up to 8).
  Closest: buying insider purchases five minutes after an evening filing. Its limit was set before measuring (mean half-spread of 50 bps); measured 84 (standard error 7.5) in the 65 of 100 events with a usable quote; the other 35 had none or a spread above 5%, so it is closed. Overnight drift in SPY has been about zero since 2021 by published work. Overnight trading has too short a history to prove anything (Alpaca's data starts in September 2024).
  - *To reopen:* a mean evening half-spread below 50 bps for these stocks, or published evidence after 2016 at real after-hours quotes. *Useful:* a sale of a core fund at 16:05 costs only 0.2 to 0.8 bps (median), without an auction order.
- **Spot crypto at Alpaca and short crypto timing** (2026-12-23, no returns of a new signal looked at): no study; chance at most 1 to 3% each (a judgement). A round trip costs about 60 bps in bitcoin and ether and 70 to 115 in most other coins (a $1,000 order, books of one night), 50 of it fees.
  Weekly picks of four coins need about 130 to 150 bps before costs against a plausible 25 to 63 (a judgement), and the best published trend factor largely fell apart in a re-examination of 2026. Bitcoin's 21:00-23:00 UTC effect through IBIT costs 7 bps after hours against a plausible 4 to 5 (a judgement).
  - *To reopen:* taker fees of 10 bps or less, evidence on data after mid-2022 that the long side alone beats an equal-weighted basket by at least 130 bps a week before costs, or an hour effect of at least 15 bps a day in IBIT.
- **Attention and news data** (2026-12-23, no returns looked at): Wikipedia views, GDELT news tone, SEC access logs, Form 144, Pentagon contracts, overnight news read by a language model. None is worth a study. The best, worldwide news tone for SPY or cash, has a 1 to 3% chance (a judgement). Most of the published effect is on the short side.
  Seen while reading: an unreviewed [public test](https://github.com/IoakeimKyrgiafinis/wikiattention) of Wikipedia views on S&P 500/400/600 up to November 2026 (long side 0 to 2.5 bps a week against costs of 9 to 14), so a later study must call those years seen.
  - *To reopen:* a study on data after 2015 whose long side alone beats the market by at least 32 bps before costs over five sessions, or for news tone a drift of about 30 bps per shock.
- **Volatility curve, variance premium, SVXY by the curve, credit spreads, to time SPY for one to five days** (2026-12-23, no returns looked at): about a 1% chance each (a judgement). Our own rules on the VIX curve had already failed (journal 2026-12-22-ten-odd-ideas, rules 2 and 3; 2026-12-22-seven-flow-ideas, rule 7).
  Cboe's and FRED's terms, as we read them, forbid storing their data and using it here; eleven older study scripts did use such files.
  - *Volatility funds, looked at again 2026-12-24:* eleven published SVXY rules have a median Sharpe of 0.16 against 0.65 for the S&P 500 and a median largest fall of 51% ([page](https://paperswithbacktest.com/strategies/vix-term-structure), extract); chance under 1%. For trades near the close no result after 2018 was found.
  - *To reopen:* a licensed source, and a weekly R² of at least 2.4% out of sample after 2018, or 70 bps a trade beyond SPY.
- **Company accounts: quality, value and profitability, buying only** (2026-12-23, by reading): **closed.** Rule fixed beforehand: closed if no large fund of this kind is ahead of SPY by 2% a year since 2013. None is.
  - Yearly return with dividends, [2013-07-18 to 2026-12-22](https://totalrealreturns.com/n/SPY,QUAL,VLUE,SPHQ,VTV,VIG,VUG): SPY 13.4%, SPHQ 13.5%, QUAL 13.1%, VLUE 12.1%, VIG 11.9%, VTV 11.5%. The same page shows VUG, a growth fund and so not of this kind, at 15.3%.
  - [From 2013-08-15](https://totalrealreturns.com/n/SPY,PRF,RPV,DGRW,FNDX,MOAT,SCHD,IWD,DLN): SPY 13.6%; MOAT, FNDX, DGRW, SCHD, PRF, DLN, IWD and RPV 13.0% down to 10.1%.
  - Younger funds, [from 2017-11-09](https://totalrealreturns.com/n/SPY,COWZ,JQUA,FQAL,SPGP): SPY 13.8%; JQUA 14.4%, SPGP 12.9%, COWZ and FQAL 12.8%.
  - *Source:* a public return calculator. The fund companies' pages didn't show their return tables to our reader, so these numbers weren't checked against them. Funds that closed are missing, which flatters the group.
  - *Also against it:* the average known effect [after publication and costs](https://jacobslevycenter.wharton.upenn.edu/wp-content/uploads/2019/09/Accounting-for-the-Anomaly-Zoo.pdf) is about -3 bps a month, long and short together.
  - *To reopen:* a published rule that only buys and beats SPY by 2% a year after its publication.
- **Weather forecasts and natural gas** (2026-12-23, by reading): **closed.** [The paper](https://doi.org/10.1016/j.najef.2025.102494) (1990 to 2019) buys the nearest gas future and sells the next one for five days when a cold spell is forecast. Rule fixed beforehand: closed if the return overlaps the forecast's release, or if the effect is below about 25 bps a day.
  - *Timing:* no overlap by the authors' account; about 19.5 hours lie between forecast and trade. But the forecasts were computed afterwards with a weather model of 2012, so for the years before it they are better than what traders had.
  - *Size:* their best table gives +2,425% over 2,326 trading days, about 14 bps a day before any costs (our arithmetic). It is a spread between two futures, which our account can't trade.
  - *To reopen:* a result on forecasts as they were really published, after 2019, of at least 25 bps a day in a gas fund we can buy.
- **Dividend changes and flows of ordinary funds:** no study (2026-12-22, no returns looked at). Estimated chance to pass 1 to 2% (a judgement). In brackets, bps after costs per five sessions: half the published size / needed.
  - Special dividends (-3 / 135): 17 a year found, an undercount. One working paper of 2026 has +1.2% over days 2 to 20, mostly in illiquid stocks.
  - Increases (no size found / 36). Initiations (-11 / 150). Rebounds after cuts and omissions (about -17 / 115 to 137).
  - Outflows of sector funds (-4 / 14) and of broad funds, without leveraged ones (-4 / 7).
  - *Data:* we store no declaration dates, and fund flows have no reliable publication time.
  - *To reopen:* before costs over five sessions, at least 300 bps for special dividends in stocks above $25M a day, or 105 for increases. For flows: a permitted source with publication times, and a long side that beats the market by 25 to 35 bps.
- **Dropped after counting, not run** (2026-12-23, journal 2026-12-23-dropped-ideas): earnings gaps with and without a filing, several insiders buying within ten sessions, dividend increases from the ex-date, a cost column by volatility for the intraday models, and the 15-minute model in the last half hour. What would be needed for each is in the entry.
- **Eight old open items and three new ideas counted, not run** (2026-12-27): [last section](#old-open-items-put-through-the-entry-check-2026-12-27).
- **Search for new ideas** (2026-12-23; reading, arithmetic, 209 quotes for spreads and one noise check): **no candidate.** No average gain or direction of any idea was looked at in this search, and no trial was logged. Three ideas were new here and had a published source.
  Chances are judgements; "after the usual loss" means less 58% after publication. That they are new rests on a word search through our notes.
  - ~~Speculative funds (IWM, XBI, XRT) on Fridays, 09:45 to 15:58~~: **closed on its noise.** [Birru 2018](http://www.aeaweb.org/conference/2017/preliminary/paper/fNkhhEd6) (conference version, read in part; data to 2013): risky and small shares do better on Fridays than on Mondays, all of it within the day. Our guess for funds: 6 bps before costs, 3.6 after (0.1 after the usual loss).
    Rule fixed before the check: closed if a trade varies by more than 33 bps net of SPY's part. *Measured:* 67 bps on 469 Fridays (69 on all weekdays), about 2017 to 2026-06-23, as the first 250 sessions only set the share of SPY. The gain would have to be about 10 bps before costs for t 2.5.
    Script: `docs/research_journal/scripts/2026-12-23-friday-noise.py`; it takes the average out and never shows it. Rule and script weren't committed before the run, so the order rests on our word. We had expected a noise of 45 to 60, so the limit of 33 was likely to close it. The limit was worked out for 529 Fridays; for the 469 used it would be 31.
    - *To reopen:* a published test on data after 2013, in shares or funds above $50M a day, of at least 13 bps a Friday beyond the market (80% chance of t 2.5).
  - **Natural gas falls around its Thursday storage report,** bought as KOLD (minus two times gas) from 09:35 to 11:00: **not checked, about 2%.** [Prokopczuk, Wese Simen, Wichmann 2021](https://econpapers.repec.org/RePEc:sae:enejou:v:42:y:2021:i:2:p:91-112): abstract only; that prices *fall*, by about 12% a year, and that the effect has shrunk stand only in search summaries.
    About 26 bps a trade after costs, 5 after the usual loss. *Measured:* a round trip of 11 bps since 2021 but 45 to 50 before, so only about 225 report days can be used.
    - *Next check, only if the full paper confirms the sign:* the noise of the trade, never its average. Closed above 156 bps. We expect 250 or more. KOLD's minute bars aren't stored, and nothing was downloaded for this.
  - ~~Oil's last half hour follows the 10:30 inventory report~~ (USO, Wednesdays): **closed without looking at returns.** [Wen and others 2023](https://econpapers.repec.org/RePEc:sae:enejou:v:44:y:2023:i:5:p:149-172) find it, an [earlier paper](https://econpapers.repec.org/RePEc:eee:ecmode:v:95:y:2021:i:c:p:374-384) finds that only the first half hour predicts (both abstract only).
    About 20 purchases a year, about 113 since 2021, when USO became cheap to trade: 8 to 12 bps after costs would be needed for t 2.83 at an assumed noise of 30 to 45, against a guessed 2.9. No published size could be read.
    - *To reopen:* at least 10 bps a purchase before costs, on data after 2019.
  - **Dropped by reading,** closed without looking at returns (except the Fed row, which we had tested before):

    | Idea | Why |
    |---|---|
    | ~~Shares repeat their return in the same half hour of the next day~~ | [Published](https://arxiv.org/pdf/1005.3535) (read in part, 2001 to 2005): a little over 8 bps, winners less losers, in the last half hour. Bought alone about half of that, against 5.8 of costs |
    | ~~The day after the last half hour's rebound~~ | [Published](https://academicweb.nd.edu/~zda/EOD.pdf) (read in part): 3.6 to 5.8 bps, long and short together. Mostly losers pushed up, so it means selling short |
    | ~~Price errors in the closing auction, given back overnight~~ | [Published](https://ideas.repec.org/a/eee/finmar/v66y2023ics1386418123000502.html) (search summary only): small on average, above 63 bps in about 1% of cases over all stocks. In the largest fifth of stocks 2.66 bps on average and above 13.4 in 1% of cases, 2010-2018 ([paper, tables 4 and 7](https://www.aeaweb.org/conference/2021/preliminary/paper/H9T4hef7)). Was dropped above already |
    | ~~The day before Fed decisions~~ | Tested here on 2026-12-21, with returns, and failed (`2026-12-21-calendar-effects`; +13.8 bps a trade after costs, 64 trades). [Published](https://ideas.repec.org/a/eee/finlet/v40y2021ics1544612320315956.html): essentially gone after 2015 (search summary only) |
    | ~~Biotech shares before a dated drug decision~~ | No study of the rise before the date found. No free list of the dates as known at the time, and failed companies would be missing |
    | ~~The cheaper of two share classes~~ | Only [old evidence](https://ideas.repec.org/a/eee/jfinec/v98y2010i3p524-549.html) (abstract only), held for [213 days on average](https://alphaarchitect.com/dual-class-shares-a-first-class-strategy/) (search summary only). Near-identical pairs were closed above |
    | ~~Gas after the report, from Thursday's close~~ | [A public test](https://www.thetrading.tools/gas-storage) of about 620 reports since 2015: the surprise gives no direction |
    | ~~Buying before an ex-dividend day~~ | No US evidence after 2015 found. Its near relative, the run-up before the day, was closed above |
  - *Lesson:* weekly events give 20 to 50 trades a year. Then only gains of about 10 bps in quiet funds, or of 50 and more in wild ones, can be seen at all.

## Old open items put through the entry check (2026-12-27)
The research agent's evening. **None passes, so nothing was run:** no trial, no return computed. Eight items here still read as "open" although they are older than the [entry check](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24) (not all such items: the features, for example, weren't gone through); three ideas are new. The figures are from finished studies, from the tables above or from the published source named there, in bps a trade before costs. *(e)* = guess. The labels are those of point 3 of the rule. **Checked and corrected the same night by a second agent, and again on 2026-12-28 by a third; reviewed by no person.** Only these single ideas are closed, no category.

| Item | Best on record, halved | Needed | Refused because | To reopen (buying only, before costs) |
|---|---|---|---|---|
| Trade only when the 15- and 30-minute models agree | 5.4 (half of 10.7, the best believable bar of the 15-minute model); 4.1 for the 30-minute model (8.1) | 11 or more; 23 | **Closed relative:** averaging the two models failed (`2026-12-20-scaled-exit-label`). Also too small: half doesn't pay one round trip (5.6 to 7.5; 9.8). Even the whole 10.7 is less than two | A 15-minute model that earns 22 on at least 1,000 trades after its training years |
| Leave out the models' most extreme predictions | 3.4 (half of 6.7, predictions of 8 to 12) | 11 or more | **Too small,** as above. It also takes away the few trades meant to pay for the costs | As above |
| Sell when the model's signal flips | No figure | 23 | **Closed relative:** holding longer didn't help. 30 minutes earn less than they cost, 60 lost 5.1 after costs | A holding time at which the ranking earns two round trips |
| Meta-labeling (a second model picks the first one's trades) | No figure | That of the first rule's class | **Closed relatives:** three filters failed, the model on fund breakouts, the Hurst state, and the model on the champion's losers | A first rule that earns at least one round trip on its own |
| Triple-barrier classifiers on gaps and breakouts | 12.2 (half of 24.5, gaps beyond the market; t 1.35 after costs) | about 42 at the 8.2 charged, 47 at 13.3 | **Closed relative:** the gap rules failed, no better than random purchases on the same days (`2026-12-18-relative-gaps`). Also too small: a round trip near the open costs 13.3 in large companies (measured on gaps with a company filing) | 95 on large-company gaps |
| Other entries on gap days (pullback, first hour, time of day) | The same 12.2 | The same | The same. The gain found was the gap day's drift, not the entry | The same |
| Dividend pay date | 15.5 (half of 31, 1996 to 2009, old) | at least 12 to 21 (ten top stocks, one session) | **No label fits exactly.** The figure is old: halved it lies inside the range, but the rule asks for a source from after 2015. Also, **no pay dates** are stored | 24 to 42 after 2015, and pay dates as known at the time (not checked whether Alpaca's list is enough) |
| Small-company losers at the turn of the year (aggressive) | No figure | about 250 *(e)* | **No figure,** and one date a year: at t 3.6, ten dates and a swing of 200 *(e)*, plus 22.6 of costs. Half of the companies are reserved | About 500 after 2015 |
| **New:** SPY for five sessions after unusually many companies' insiders bought | No figure from after 2015 is known; 5 to 10 *(e)* | 28 with 150 cases a year, 51 with 50 | **No figure.** Known from older work, but over months (from memory, not read). Insiders buy after falls, and the rules tested here that bought SPY after fear stopped paying in 2016 | 57 or 102 in five sessions, after 2015 |
| **New:** a sector fund after insiders of its companies bought | No figure; 5 to 10 *(e)* | 32 or 52 | **No figure.** There is also no dated list of sectors here, and nobody has to sell | 65 or 105, and dated sectors |
| **New:** companies that report clearly earlier than a year before | No figure for the days after the report | about 49 | **Closed relative:** the drift after reports failed here (`2026-12-21-earnings-drift`). A purchase would also come too late: without a calendar of announced dates, only the report itself shows that it is early | 98 after the report, or a source of announced dates as known at the time |

- **How the needs were worked out.** *Models:* the class table. *Gaps:* 16.3 after costs at t 1.35 is an error of 12.1; 2.83 of these plus 8.2 of costs, or plus the 13.3 measured near the open. *New Year:* 3.6 instead of 2.83, because ten dates are so few. *SPY and sectors:* the [map](#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate) at five sessions, noise a quarter larger because the signal follows falls, and the 8 bps that `wf` charges. At SPY's measured cost (about 0.4) SPY would need 21 and 43: same verdict.
- **The [exception for near misses](#why-near-misses-arent-followed-on-new-days-2026-12-26) applies to none.** It asks that the kept part covers two round trips and, after costs, is at least 2.2 times its yearly swing. The models and the gaps fail the first point. The pay date, by its old figure, reaches about 0.6 to 1.2 times (15.5 less 3.2 of costs, with the errors behind 21 and 12 over 10.4 years). The others have no figure.
- **The list of the evening sessions, checked again:** nothing to run.
  - *Volatility gate* and *cost by volatility:* answered on 2026-12-23 (journals 2026-12-22-volatility-gate-clean-list and 2026-12-23-dropped-ideas).
  - *Earnings gaps, insider clusters, dividend increases:* dropped on 2026-12-23 and not reopened without a source from after 2015. **None was found this time, because none could be looked for:** this session had no web search. So this is no finding that there is none.
  - *Lead for whoever can search:* academic studies of insiders who buy together report about 2% in the following month, on data mostly from before 2015. From memory, not read, so not a source. Spread evenly that is about 48 in five sessions, halved 24. **Needed are about 78 to 113:** the [count of 2026-12-23](research_journal/2026-12-23-dropped-ideas.md) (66 to 101 beyond similar stocks, for 1,250 or 420 cases, noise assumed) plus the 11.5 by which such companies trail SPY. So a source must show about 155 to 225 *(e)*. *Against it:* two or more insiders buying on the same day, the nearest case measured here, earned -14.2 before costs (833 cases, not significant).
- **No first look at an original idea either.** Of the three new ones, the first fails gate 3 of [the five](#which-idea-without-a-figure-deserves-a-first-look-2026-12-26) (nobody must trade at a known time). The second and third already fail gate 1, the data: no dated list of sectors, no calendar of announced dates.
