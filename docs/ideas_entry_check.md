# Ideas: is one worth a test?

The entry check for new ideas, and how it was made: how large a gain must be, how strict the check is, near misses, less noise, holds for months. All idea pages: [ideas backlog](ideas_backlog.md#contents).

## Entry check for new ideas: what could be shown (2026-12-24)
**Do this first, before any rules are written.** For a brief trade in liquid funds or large stocks start with the [map](#brief-trades-in-liquid-funds-and-large-stocks-the-first-gate). Arithmetic on the project's published figures; no return was computed and no trial logged. It can stop an idea, never support one. Checked by a skeptic and two reviewers, then corrected.

**Needed** = the average gain a trade, before costs, for about an even chance in a main test bought with 10 points, the easiest of three strictness levels (SPEC §7.2). It is the larger of two figures:
- **Noise:** 2.83 standard errors plus one round trip.
- **Doubled costs:** two round trips, because the account itself must also earn money at 2x costs. The market's own rise counts there, so where the gain is measured beyond SPY or similar securities, what the market earns during the trade is taken off.

**Corrected on 2026-12-25, for every idea: need is always measured against what the account would hold instead** (SPY, or bills for a trade that is in the market only briefly), with the group's own lag added. *Held beside SPY, not in its place:* also write down gain, error and lag at the same exposure to SPY, and how much more or less than SPY the money would earn. This is information; the need stays against SPY. For up to 7 sessions a main test against `cash` measures this too, as one of its three tests; it is meant for strategies without market exposure (SPEC §7.2). For longer holds `wf backtest` refuses a main test (the gap for study scripts is no way around that, SPEC §4), and such a test would find little anyway ([figures](#what-a-test-of-holds-for-months-would-find-2026-12-25)). A comparison with similar securities may show *whether* an effect exists; it can't earn a main test alone. *Why:* an idea in closed-end funds passed this check against similar funds and would still have been expected to trail SPY ([among the searches](ideas_searches.md#a-small-account-holds-of-3-days-to-3-months-2026-12-25)). **The main test also asks for more than always holding the same securities.** So a rule needs both: beyond its own securities, and beyond SPY or bills. That is why a rule that merely picks a strong market doesn't get through against bills.

*Earlier ideas checked against this on 2026-12-25,* by reading and arithmetic: about 95 tested rows, the 14 classes below and about 60 ideas judged by calculation; the long lists of quick rejections only by keyword. **One verdict changed,** the closed-end funds held for months, from "passes" to refused. None changed from refused to passed. That doesn't mean that all of them have a small t: a few are above 2.83 on years already looked at (for example the US month end sold at the close, calendar effects abroad, the municipal bond trend, and the project's own rule for Treasuries at month end, whose two periods together give about 3.1: [why it stays closed](ideas_searches.md#brief-trades-in-very-liquid-funds-2026-12-25)). They stay closed or unproven because they fail on other years or markets, not because of the yardstick. Two needs in the table went up, two ideas stay closed for another reason (Nasdaq breakouts, and the US month end traded at the open), and some conditions to reopen are stricter.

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

- ***a*** = assumed. ***e*** = estimated, at least in part; for the market roughly 5 bps a session. ***t*** = charged from the project's cost table, not measured on these trades. ***l*** = with the group's lag behind SPY, a stand-in taken from averages of whole groups: 15 bps a week for closed-end funds, 11.5 in five sessions for mid and small companies. The other costs are measured quotes. *Error* = standard error of the average gain, mostly the published gain divided by its t.
- *Why half:* the records are the best of many tries, and published gains lose about half to 58% after the source's years and publication. A high t of the source hardly protects against that ([evidence](#which-part-of-a-published-gain-counts-2026-12-25)).
- *Raised on 2026-12-25 by the corrected rule:* closed-end funds from 26 to about 47, five sessions after an event from 37 to about 49 (about 58 at 15 bps of cost). Both had been measured against similar securities. For small and mid companies only the lag was added; the error is still the one against similar stocks, so 49, 58, 550 and 480 are lower limits. No verdict changes. Older needs of 35 to 47 bps further down and on the other idea pages for such trades are too low for the same reason.
- **No class reaches its need,** and none would with the whole record either, except large stocks over 3 sessions if the lower error of 5.9 holds (21 against 20).

**The rule** (the project's choice, not part of the main test)
1. **Find the class;** for a brief trade the map below gives the need. A new class needs its round trip (quotes of the stocks it would pick, not of the average stock) and its error: **the swing of the average of all trades opened on the same day**, divided by the square root of the number of such days (for trades that overlap, the number of separate holding periods). First guesses for the swing are in the next section.
2. **Name a source for the gain:** from after 2015, buying only, before costs. (New text for ideas judged from 2026-12-26 on; [why](#which-part-of-a-published-gain-counts-2026-12-25).)
   - **Keep half,** reviewed or not, whatever its t. A recent source isn't an exception: gains fade after its own years.
   - **Keep three quarters** only if the same rule had been published before the first day the source measured. *Same* = signal, side, kind of security, time of buying and holding time. Only the newer figure counts, never the old one, and only from days after the first publication. Name both papers with their dates. A back-test by someone who sells the product isn't a repeat. If in doubt, half.
   - **Write down how many of the project's years the source didn't use.** On shared years a main test isn't a second proof: it can't notice that a gain has ended since.
3. **First set the noise to zero.** The need is then the larger of two figures: one round trip plus the group's lag, or two round trips (less what the market earns during the trade, if the gain is measured beyond it). **If the kept gain is below that, less noise can't help:** no hedge and no larger number of names saves the idea, unless it also raises the gain or lowers the cost ([tried on 27 entries](#less-noise-instead-of-more-gain-2026-12-26)). *Round trip* = all costs of one trade, so also those of a hedge, interest and borrow fees. For figures by the year take a year's costs. If the source has already taken costs off, add them back first.
   **Below "needed":** no main test, and no backtest of a known effect or of another variant of a tested idea.
   - *An own idea of the project without a source* may be explored once: one rule fixed beforehand, few trials, to measure its gain, error and cost. Write down first the gain it would need, why someone would pay that much, and which measurement without returns comes first. ([38 ranked on 2026-12-26: none is worth it now](ideas_original.md#which-idea-without-a-figure-deserves-a-first-look-2026-12-26).)
   - This stops an idea in this form, never its category. Write one line here with the reason and what would reopen it.
   - *Write why it is refused* (from 2026-12-26 on; older refusals aren't relabelled). Go down this list and take the first that fits. *Gain* = beyond what the account would hold instead, with the group's lag taken off:
     1. **Closed for another reason:** it or a close relative failed here, the source finds the opposite sign, it can't be bought here, or the data may not be used. Name the reason. The labels below never replace it.
     2. **No figure:** no source gives an average gain that can be turned into buying only, before costs. A guess of the project is not a figure. An old figure (before 2016) is one, but write "old" next to it.
     3. **Too small:** the part that is counted doesn't cover one round trip, or not the doubled costs (second point of *Needed* above). No amount of data would get it through. Say which of the two.
     4. **Can't be shown:** the part that is counted covers both of these, but not 2.83 errors plus one round trip. Write down how many years would give it an even chance: (2.83 × yearly swing / (the part counted of the yearly gain, less costs)) squared. This is no verdict on the idea: value and momentum would end here too, if they could be traded here ([how strict is this check?](#how-strict-is-this-check-2026-12-25)).
   - **No label keeps an idea alive.** All four mean refused: no test, no shadow, no waiting list ([why not follow them on new days?](#why-near-misses-arent-followed-on-new-days-2026-12-26)). Only its condition to reopen counts.
   - *Several that can't be shown* aren't tested one by one. A fixed book of several independent ones may be checked as one idea: unrelated gains add up faster than their swings. But it takes many: if each truly earns 0.3 of its swing a year after costs, an even chance in the first of the main test's three parts takes about 9 unrelated ones, 52 if they move together by 0.1, and at 0.4 no number is enough. The third part takes 18 if the names are held half the time anyway. (Arithmetic; all three parts together take somewhat more.) Today at most three ideas fit the conditions that follow, and for two of them the data are missing, so no such book is worth a test now ([search](ideas_original.md#one-book-of-several-small-gains-2026-12-25)). Related rankings of the same stocks don't do this ([tried](own_ideas_short_trades.md#can-several-weak-signals-together-pay-for-one-trade)). *So that it doesn't become a back door:* every member is labelled "can't be shown" and has a figure of its own from after 2015, halved (always, also if it repeats a published rule); none is closed for another reason. The members, their weights and the reason why they are unrelated are written down before the book's need is calculated. Nobody swaps a member afterwards, and a refused book isn't tried again with others. The book must pass all three parts of the main test like any other, and hold for at most 7 sessions to be tested at all.
4. *Stricter:* for an 80% chance add 0.9 errors to both figures. With 3 points use 3.26 errors instead of 2.83, with 1 point 3.62.

*Example:* a source says 30 bps in five sessions after an event in small stocks. Halved that is 15; the class needs about 49: no test.

**Limits**
- Main tests judge the account by day, not by trade. With overlapping trades, few events or idle money the real need is higher.
- Quoted spreads are what tiny orders pay, without market impact. Fees come on top: about 0.2 bps a sale, and 2 to 4 cents a day from rounding (the project's reading of the broker's fee page, in part).
- Less noise (a hedge, more names) helps only where noise sets the need. Doubled costs set it for the 15-minute trades, the event day, the last half hour and options. A hedge also takes away the market's help, and a short side adds a second round trip; the account can't sell short.
- **Paper trading can't prove such a gain.** No gain measured here would reach t 3 as money in two years, even without costs. Rankings can: the two 15-minute ones would reach about t 4 to 7 in one year if they held up, measured with prices carried forward; between real trades the one for stocks would reach about 3.4 ([audit](research_journal/2026-12-31-audit-15-minute-ranking.md)). So paper is for faults, real costs and whether a ranking survives.

**Where the figures come from** (entries in `research_journal/`)
- *Large stocks, 3 sessions:* 21 beyond the average stock at t 2.66 (`2026-12-21-small-cap-reversal`), so the error is 7.9; cost under ["Regime gates"](ideas_by_topic.md#regime-gates-gated_strategy-journal-2026-12-18-regime-filters), which also names 5.9 as the upper estimate for a retest. The average large stock didn't lag SPY in these years (7.1 against 6.4 bps a day, old list), so no lag is added; the error against SPY would be somewhat larger.
- *Bitcoin:* `2026-12-22-bitcoin-etf-nights`. *Closed-end funds:* cost under ["Calendar, flows and funds"](ideas_by_topic.md#calendar-flows-and-funds); the error comes from random baskets of funds, since 2026-12-25 beyond SPY (notes outside the repo).
- *Event day:* insider purchases, `2026-12-22-insider-real-costs`: 31.7 bps, less SPY's 2.3 in the same minutes. *Five sessions:* sharp falls without a filing, beyond similar stocks, t 1.39 (`2026-12-22-frequent-stock-rules`, with the cost it charged).
- *Funds for one session:* `2026-12-22-yesterdays-losers`, +13.0% (t 3.26) and +3.4% a year (t 1.34) beyond the funds' average and SPY, divided by 252 days. The 2.6 are the project's average of the nine quoted spreads there.
- *Large stocks, 15 minutes:* gain from `2026-12-17-cost-edge` (all day, priced at 2 bps; higher bars earned more a trade on few trades). The 5.6 hold from 15:30 on, about 7.5 for the volatile stocks a model picks (`2026-12-23-dropped-ideas`). At midday the table charges the most traded stocks 6 to 12 between $10 and $400 a share, 18 above.
- *30 minutes:* `2026-12-22-passive-orders`. *Core funds:* `2026-12-21-etf-intraday`, best tenth only.
- *Night:* `2026-12-21-overnight-persistence`, 10.5 less the 3.8 of SPY's own night (corrected 2026-12-25; before, 4.8 beyond the average stock); the cost is the average half-spread at 15:57 plus the one at 09:31 (["Cost map"](ideas_costs.md#cost-map-what-the-tests-charge-against-real-quotes-2026-12-24)). *Last half hour:* `2026-12-22-last-half-hour`, gain above the average stock, error of the account.
- *Options:* `2026-12-22-options-third-batch`, `2026-12-22-options-second-batch` (after its correction for interest).

### Brief trades in liquid funds and large stocks: the first gate
For a trade that is in the market only briefly, look here first (map of 2026-12-25). It shows the **needed** gain a trade in bps, before costs, with **150 trades a year (in brackets: 50)**. What counts is the number of days with a purchase: several funds or stocks of a group bought on the same day are one case, because they move together.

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

**How to use it:** a source must show **about twice** the figure, because it is halved (a third more than the figure if it repeats a rule published before). In SPY, QQQ or IWM with 150 trades a year that is about 5 to 10 bps for a trade within the day (up to two hours), 12 over night and 15 for one session. Below that: no test, by the rule above. Reaching it only means that the idea may be looked at further. If the signal comes on days after large moves, add about a quarter to the need first.

- **More cases help more than a shorter trade:** from 50 to 150 a year most needs fall by 30 to 50%, until doubled costs take over. With 12 a year one session needs 17 (bond funds) to 66 (one stock).
- **The gain must be beyond what is usual.** What a fund earns in that window anyway doesn't count.
- **Measured:** the swings. On random days since 2016 (to 2026-06-18, about 10.4 years) one random member of the group was held (25 draws a cell), and only the error was computed, never a gain. One constant exposure to SPY and long bonds is taken off, as the main test does; for a brief trade that helps little, since most of the exposure on the days in the market stays. The larger of this error and the one against always holding the group counts. *Needed* is 2.83 errors plus a round trip, or two round trips if that is more; the 2.83 already contain the safety margin of 1.10.
- **These are lower limits:** real signals pick wilder days than chance does. Measured on Europe funds, a night after a move of 0.7% or more in SPY swings about a quarter more (126 instead of 99 bps).
- **Round trips, from the project's measured quotes** (rounded, partly combined; the second figure if one side is at the open): SPY group 0.8; sectors 1.6 and 2.1; industries 2.6 and 5.5; stocks 3.2 and 10.3. **Assumed:** bonds 2 and 3, commodities 2.5 and 4, countries 6 and 10. Five funds of these groups are measured since, next point. *Measured again on 2026-12-26* on [60 days since 2016](ideas_costs.md#what-funds-really-cost-2026-12-26), average round trip from 10:00 on and at 09:31: SPY 0.4 and 0.4, QQQ 0.6 and 0.7, IWM 0.8 and 1.0 (group 0.6 and 0.7, so the 0.8 is on the safe side); sectors 1.7 and 2.8, or 2.2 with one side at the open; TLT 0.9 and 1.1, GLD 0.8 and 1.1, so the assumed figures for these two were too high.
- **Five funds are cheaper than their columns** (measured on the evening of 2026-12-25: full spread, 40 random days from January 2024 to June 2026). Median round trip at 15:55, in bps: EFA 1.2, VGK 1.4, EWJ 1.4, IEF 1.05, LQD 0.9; at 09:31 1.2, 1.8, 1.6, 1.05 and 0.9. That is one cent, the smallest step, on nearly every day at the close. Early in the day VGK is unsteady: median 5.3 on nine days of 2026. Used here: 1.3 for the country funds and 1.0 for the bond funds, with the open 1.6 and 1.0. Wild days are hardly in it. *Corrected on 2026-12-26 by the [longer sample](ideas_costs.md#what-funds-really-cost-2026-12-26) with 25 nervous days:* average round trip at 15:55 and at 09:31 is EFA 1.5 and 1.5, VGK 1.8 and 2.5, EWJ 2.2 and 3.0, IEF 1.0 and 1.2, LQD 0.9 and 2.2. These are averages, the figures before medians, and both EWJ and LQD are pulled up by few days: EWJ by 2016, when a share cost about $11, and both by the morning of 2020-03-23 (13 to 14 bps a side). *Since 2024* the averages at 15:55 are EFA 1.2, VGK 1.4, EWJ 1.4, as measured before. So the 1.3 for the country funds fits today and is too low over all years; their needs below rise by about 0.2 to 0.9 bps, with a side at the open by up to about 1.0 (LQD there by about 0.6). No verdict changes. **For these five, 150 a year (50) need:**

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

What was looked at with this map, and why nothing is tested: [brief trades in very liquid funds](ideas_searches.md#brief-trades-in-very-liquid-funds-2026-12-25).

### How strict is this check? (2026-12-25)
Asked after a night in which none of 184 ideas passed: is the check too strict? Made-up data, the project's published noise figures and published t-values; no return from the project's data was looked at. **Its numbers stay, except the part kept of a repeated rule (point 2 above, changed the same night). But it is made to keep weak proofs out, not to find every good idea.**

**How often it finds a true gain.** For ideas with a published source of ten years, halved. *True gain* = what the idea earns beyond SPY today, a year, after costs. *Swing* = how much that difference moves in a year. *Assumed:* 10.45 years of the project's own data, costs of 0.5% a year, and only sources with a t above 1.96 get published. *Faded* = the source measured the gain in better times, 1.76 times today's (from the 26% and 58% below). *Not faded* = the source is as recent as the project's rule asks, and the gain is the same today.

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

- **What a source must show:** a gain of about 1.75 times its yearly swing, plus costs. In ten years that is a t of about 5.9 at a swing of 10%. Hence the fourth column: if the gain never fades, halving is too strict. From outside such a source can't be told from one about to fade, so half stays. Only a rule measured again after its publication keeps three quarters: a true 10% at a swing of 10% then gets through in 31% of cases instead of 0.6%, and a t of about 3.9 is enough.
- **The last column is an upper limit** for a main test against SPY. One simple test was simulated; the real one asks three questions, and the worst answer counts (SPEC §7.2). For holds of more than seven sessions `wf backtest` refuses a main test; only a study script without a strategy config can run one, and its pass can't lead to a promotion (SPEC §4; [what it would find](#what-a-test-of-holds-for-months-would-find-2026-12-25)).
- **One after the other** they find at most the smaller of the two figures. If source and test use different years, it is their product (50% and 66% give 33%). If they use the same years, nearly everything that gets through the check also passes, by luck too.
- **What that zero means:** nothing large and well documented was on the list. Where the difference to SPY swings by 10% a year or more, it says almost nothing about gains of 2 to 5% a year: ten good ideas of 4% would still have given zero in about 99% of cases. At a swing of 5% it depends on the source: ten good ideas of 4% would have given zero in about 27% of cases if their gains had faded, in about 99% if not. And many of the 184 have no published figure at all, only the project's guess. **What was missing was mostly evidence.**
- **For small gains, most of it lies in ten years of data:** without the check, a main test would still find the 4% at a swing of 10% in 6% of cases at most. For large gains the check itself is the stricter part (10% a year at a swing of 10%: 0.6 to 50% against 66%).
- **Worthless ideas hardly get through,** with one exception: effects that were once very strong and are gone. One that earned twice its swing a year and earns nothing today gets through in 56 to 82% of cases (sources of 10 and 25 years). The main test then has to stop it, which works only on years the source didn't use.

**Known effects would have failed too:**

| Effect, in the paper of its day | t | Share of the need (1.0 passes) |
|---|---|---|
| Stocks against bills, 1963 to 1991 | 1.76 | 0.19 |
| Value, 1963 to 1991 | 2.91 | 0.31 |
| Momentum, 1965 to 1989 | 3.07 | 0.35 |
| Trend in 58 futures, 1985 to 2009 | 7.99 | 0.91 |

Costs are left out, which flatters all four, and **the last three also sell short, which the project's account can't.** So "refused" can't mean "bad". An effect as strong as value or momentum in those papers needs about 21 to 27 years for an even chance in a test, stocks against bills about 74. SPY is held because of a century of data and a reason why it should pay, not because of a test here. Proof in ten years is what is asked of something that is to *replace* it. *Sources, tables read:* [value and the market](https://people.hec.edu/rosu/wp-content/uploads/sites/43/2023/09/Fama-French-Common-risk-factors-1993.pdf), [trend](https://fairmodel.econ.yale.edu/ec439/jpde.pdf); momentum from Jegadeesh and Titman, 1993 (scan).

**Which refused ideas would pass under looser rules** (shares rounded):

| Looser rule | Of the 184 | Refused earlier |
|---|---|---|
| No halving | The quiet book (1.1); volatility funds near the close (1.3 to 1.5, but its own paper calls the profit competed away) | European funds after their home close (1.2 to 1.6; before their days were counted, 1.9); closed-end funds behind their group (1.7) *g*; ~~Treasuries at month end (1.25)~~ (corrected 2026-12-26: 0.95, so not even this way) *z*; the book of the project's weak rankings (1.1); large stocks after three weak sessions, if the lower error holds (1.05); index funds buying new listings on day five (1.3 to 1.5) *n*; limited-loss straddles on IWM, at the upper end of a guess (0.8 to 1.4) |
| Keep three quarters for every source, not only for repeats | Volatility funds, just (about 1.0) | European funds, only at the higher count of days (0.9 to 1.2; before, 1.4); closed-end funds behind their group (1.3) *g*; new listings on day five, just (1.0 to 1.1) *n*; the book of the project's weak rankings, if the lower error holds (1.0); the straddles on IWM, only at the very top of the guess (0.6 to 1.05) |
| A 10% chance in the test is enough | The quiet book, just at the line | European funds; ~~Treasuries at month end~~ (corrected 2026-12-26: about 6%, not 13%) *z*; closed-end funds behind their group *g*; new listings on day five *n*; the book of the project's weak rankings, if the lower error holds. Not volatility funds: half their gain is less than two round trips |
| Sources from before 2016 count, halved | None | None. European funds would need about 52 days a year; counted are 21 to 33 |

*g* = only if that group had kept up with SPY. It trailed far behind; with that lag it passes nowhere here.
*n* = only if the whole published gain could be earned. It is measured against other new listings, not SPY, and includes a night before a purchase is possible. The need is the one with smaller positions in wild listings.
*z* = the published 25 bps belong to a note that moves more than IEF; about 19 are left for IEF ([correction](ideas_searches.md#brief-trades-in-very-liquid-funds-2026-12-25)).

**Why it isn't loosened:**
- These are the ideas already called "nearest". A line moved now would be moved for them. The one change made, three quarters for a repeat, lets none of them through ([below](#which-part-of-a-published-gain-counts-2026-12-25)).
- Half is about right for a first source. Published gains were 26% lower outside the source's own years and 58% lower after publication ([McLean and Pontiff](https://www.gwern.net/doc/economics/2016-mclean.pdf)), and short sources are mostly noise: in a cautious made-up world 26 to 57% of a ten-year figure was real even in its own years.
- A recent source and the project's test often use the same years. A lucky source then confirms itself: 9% of worthless published ideas would reach t 2.83 on the same years, 0.2% on fresh ones.
- Every main test uses up its years, for related ideas too.

**Limits of this simulation**
- *Something held beside SPY that moves little with it* is judged more harshly here than by a main test against `cash`. Example: 0.3 of SPY's moves, own swing 5%, 4% a year beyond that exposure. Against SPY a test finds it in 0.1% of cases, at the same exposure in 40%. That is accepted, because such an idea alone would earn less than SPY.
- The made-up world is simple: normal swings, one steady gain, each idea alone. Real gains come and go, which makes everything harder to show.
- The 26% and 58% are averages of 97 published effects that buy and sell short; for buying only there is no such figure. How many ideas are real at all is assumed; nobody knows.
- The table holds for ideas with a published figure. An own idea of the project without one can't pass the check; it may only be explored once (point 2 of "The rule" asks for a source).
- Earlier refusals were searched by keyword, not all read again, so one more could belong in the last table.
- The scripts are outside the repo.

<a id="which-part-of-a-published-gain-we-keep-2026-12-25"></a>

### Which part of a published gain counts (2026-12-25)
Half, or three quarters for a rule that was measured again after its publication (point 2 of "The rule"). This replaces the old exception, which kept the whole gain if it was "measured on days nobody chose from". **The exception keeps less now** (three quarters instead of all), and its condition can be checked: two named papers and their dates. No waiting or running study used the old one. Reading and made-up data; no return from the project's data was looked at.

**What the sources measured**

| Source | What is left |
|---|---|
| [97 effects](https://www.gwern.net/doc/economics/2016-mclean.pdf) | 26% less after the source's years, 58% less after publication. Larger gains lose more |
| [Published against data-mined effects](https://arxiv.org/pdf/2212.10317) | About half after the source's years, reviewed or not |
| [72 effects](https://arxiv.org/pdf/2105.01380) | The Sharpe falls by about half after publication; the t says little about how much |
| [Effects in many countries](https://research-api.cbs.dk/ws/portalfiles/portal/95651880/theis_ingerslev_jensen_et_al_is_there_a_replication_crisis_in_finance_publishersversion.pdf) | 47% less after the source's years (0.49 to 0.26% a month) |
| [Luck in published effects](https://www.federalreserve.gov/econres/feds/files/2018033pap.pdf) | Luck alone explains about 12% of a gain; most of the fall comes from elsewhere |

**How far to trust this**
- All of it is for effects that buy *and* sell short, mostly from before 2015, and before costs. No such figure was found for buying only, for trades of days or hours, or for sources after 2015 alone.
- **Three quarters is derived, not measured.** It leans on the 26% lost after the source's years but before publication, and on an estimate of luck. No study was found of what a repeated rule loses afterwards, and a repeat can still fade. If most ideas are worthless, three quarters is too kind.
- The 31% and 0.6% are for the check alone, one swing (10% a year) and a gain that never fades. With one simple test on fresh years behind it, it is 20% and 0.4%.
- *The price:* a dead effect that was once strong gets in more easily if it was repeated. One that earned its yearly swing: 26% instead of 0.4%; one and a half times: 80% instead of 13%. The main test must then stop it, and can do so only on years the source didn't use. A source from after 2015 mostly shares its years with the project's data, so this will be the usual case, not the rare one.
- *Only a summary read, not used for the shares:* [banks' back-tested products](https://www.cxoadvisory.com/big-ideas/live-performance-of-alternative-beta-products/), whose Sharpe fell from 1.20 to 0.31 once they were live.

**No idea known here passes because of the change** (searched by keyword, not every entry read again). *Share* = with three quarters, if they were allowed them:

| Near idea | Share | Why it doesn't count as a repeat |
|---|---|---|
| Closed-end funds behind their group | 1.3, only if the group had kept up with SPY | The nearest case. Buying cheap funds is an old published idea, but the UK source uses another signal, and the group trailed SPY |
| European funds after their home close | 0.9 to 1.2 | The source ends in 2004; no repeat of this rule found. The nearest one uses another signal and shows only 5 to 8 bps a case after 2013 ([details](ideas_searches.md#brief-trades-in-very-liquid-funds-2026-12-25)) |
| Volatility funds near the close | about 1.0 | First source (2010 to 2017) |
| New listings on day five | 1.0 to 1.1 | First source, and only a summary was read |
| Treasuries at month end | 0.71 (corrected 2026-12-26; before, 0.94) | An earlier rule, but the project's own years are used up and other countries don't confirm it |
| Straddles on IWM | up to 1.05 | No published figure of their own |
| The book of the project's weak rankings | up to 1.0 | No published figure of its own |
| The quiet book | 0.8 | A back-test by the index's seller |

**The risk:** calling a similar older paper "the same rule". That is why both papers must be named, and why doubt means half. *Searched the same night:* over 90 known rules, 24 of them repeats by their dates, 17 by the project's rule (7 come from sellers of such strategies); none passes ([list](known_rules_again.md)). The nearest is QQQ after a weak close (share 0.8, picked afterwards, and the project's own test failed). Another broad search for repeats isn't planned.

### Why near misses aren't followed on new days (2026-12-26)
**Decision: "no shadow, no waiting list" stays.** Nobody has seen new days, so they are the cleanest proof. But they come slowly: with the swings of recent years none of the project's near misses would give a clear answer (an 80% chance of seeing a true gain) within two years, even if its whole published gain is true.

**Formula only, no return from the project's data was looked at.** *Months* = until a true gain shows with a chance of 50 / 80%, if one idea is followed alone (one-sided 5%, a far easier bar than a main test).

| Near miss | If the whole published gain is true | If half is true |
|---|---|---|
| Last half hour, single stocks: buy losers, sell winners | 12 / 27 | 48 / 110 |
| European funds after their home close, 40 cases a year | 12 / 28 | 48 / 111 |
| The same with the 21 to 33 cases counted here | 16 to 27 / 36 to 62 | 63 to 109 / 144 to 249 |
| Volatility funds near the close | 17 / 38 | 206 / 471 (at today's estimate, less than half) |
| Treasuries (IEF), last three days of the month (corrected 2026-12-26; before, 24 / 56 and 97 / 223) | 42 / 96 | 169 / 385 |
| New listings, day 2 to 5 | 22 / 51 | 90 / 205 |
| QQQ after a weak close (the best of three US funds, picked afterwards) | 32 / 74 | 128 / 292 |

- **Mostly lower limits.** The swings come from the project's own error tables or are worked back from published t-values; the one for volatility funds is a guess. The formula assumes normal swings, a steady gain and no costs.
- *One exception:* the first row uses the swing of 2023 to 2026 (about 29 bps a day). In 2016 to 2019 it was about 13. If days were that calm again, 5 months would do for the whole gain and 21 for half of it (80%). It would still be below its costs.
- **Several at once take longer,** because each needs a higher bar: with six, 45 instead of 27 months for the first row at 80%. In made-up results for six ideas at least one passed within a year in 8 to 9% of cases if one in five earns half its claim, and in 5% if none earns anything. A pass would say almost nothing.
- **Many cases a day don't help either.** The first row earns 3.05 bps before 3.2 of costs, and part of it comes from selling short. A yes couldn't be traded.
- **A no is worth little:** these ideas are refused already.
- **Waiting costs little.** Past prices and quotes of stocks and funds can normally be fetched later ([limits](research_journal/2026-12-27-forward-rules.md)). Of what can't be, the part that has a question waiting is already kept each evening: Alpaca's asset flags (three months of them by March 2027; the count waits for prices until late September, [search map](search_map.md#look-again-when)).
- **Five years don't change this** (2026-12-27, same formula). If half of the gain is true, the first two rows show it in 57% of cases, European funds with the cases counted here in 34 to 48%; at the main test's bar 16% and 5 to 11%. Looking in between makes it worse: a useless rule read every month reaches the easy bar at some point in about 29% of cases instead of 5%.

**The planned forward test stays the only one:** [one calculation with two frozen models](research_journal/2026-12-25-model-shadows-second-reading.md) on 2028-01-10. The 15-minute model ranks about 100 stocks 25 times a day, so a year is enough: it passes in about 81% of cases if half its strength is left. That is about ranking before costs, not about money. The running shadows only collect evidence; their results are visible every evening.

**When an exception could be made** (stricter since 2026-12-27). Both must hold for the part counted of the published gain:
1. before costs, it covers two round trips, and
2. in a year, **after all real costs**, what is left of it is at least **2.2 times** its yearly swing. *Real costs* = what the project's tests charge or what was measured here, whichever is higher, borrowing included. This gives about 84% within three years (756 sessions) at the noise bar of a main test for 10 points (the first of its three parts); 80% takes 2.12.

*Before 2026-12-27:* 1.8 times, before costs. Many small bets on large stocks met that in their kindest case (2.0), though after costs they have at most 1.36. The rule only got stricter: whatever passes now would have passed before. [Reasons, and what else must hold](research_journal/2026-12-27-forward-rules.md).

None comes near. Of the near misses above that cover two round trips the best has about 0.8, before costs (European funds at 40 cases a year; 0.55 to 0.7 at the cases counted here). With enough past data an idea that meets the exception would pass the noise part of the entry check anyway: about 1.7 unused years are enough ((2.83 / 2.2)², costs already off). So the exception matters only where the past is shorter or used up. It would allow one reading with rules fixed beforehand, no order and no promotion.

**To be solved before any exception:** the research cutoff moves along, six months behind today. From July 2027 ordinary studies see the days of January 2027. "Nobody looks before the reading" would then need a ban on related studies until the reading is done.

### Less noise instead of more gain (2026-12-26)
**Question:** does a near miss pass if the same gain comes with less noise? **No.** Of 27 entries held up to 20 sessions (European funds count twice, with an old and a newer figure), the part that is counted doesn't cover two round trips in 14. That includes all entries held within the day. No cut in noise saves these, with three reservations:
- *28 country funds and the Bitcoin fund* rest on assumed costs (6 and 4 bps). At the 1.3 bps measured for three large country funds the first would cover two round trips easily. It would still be refused: the project's country rules showed nothing.
- *European funds with the newer figure* (2.5 against 2.6) miss only because the usual daily rise isn't counted. Their noise is far too large anyway.
- *Mid and small companies after an event* cover one round trip. They fail because their group lags behind SPY.

For the other 13 the noise can't be cut enough, or the gain goes with it. Two reach their need only on the kindest assumptions, and both are refused for another reason (European funds and QQQ, below). Published figures, formula and the project's stored noise figures only; no return was computed on the project's data. The measures were written down before the sums.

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
- **1.06 is above 1, and it is still refused,** by the first reason on [the project's list](#entry-check-for-new-ideas-what-could-be-shown-2026-12-24), "closed for another reason": a close relative failed here (the project's Asian version earned about 1.2 bps), and selling short is switched off. Two more doubts:
  1. The figure ends in 2004. A near relative earned only 5 to 8 bps after 2013, about 3 of them the usual daily rise.
  2. The 1.06 rests on a correlation of 0.79 between European funds and SPY that is known here only from a search extract, without how it was measured.
- **QQQ after a weak close, with SPY sold short:** 1.24 if its whole gain survived the hedge, but about 0.6 is likelier: SPY rises after weak closes too, so about half of the gain goes. Refused for the same reason: the project's own test of the rule failed (`2026-12-22-weak-close-etfs`).
- *To reopen European funds:* selling short allowed, and a figure from after 2015 for the *hedged* purchase of about 32 to 40 bps with 33 cases a year, 41 to 52 with 21. Without a hedge it stays 48 and 62.
- *Kind to the ideas:* the noise cuts come mostly from random picks, are treated as independent, and the best measure was chosen for each idea afterwards.

### What a test of holds for months would find (2026-12-25)
**Made-up data only:** 150 shares in ten industries, 30 held, a sixth of the book renewed every month and held 126 sessions, about ten years. 1,000 samples a cell, judged by the three parts of today's main test at 10 points. *Gain* = what the account truly earns a year beyond SPY, after costs. *Swing* = how much that difference moves in a year.

| Swing beside SPY | Gain of 2% | 4% | 6% | 10% |
|---|---|---|---|---|
| 5% (about 100 large companies, industries balanced) | 3% | 35% | 81% | 100% |
| 10% | 1% | 3% | 13% | 61% |
| 15% | 0% | 1% | 3% | 20% |

- **The sum before any such idea:** needed gain = about 0.9 times the yearly swing beside SPY, over ten years, after costs. Compare it with the part counted of a published gain.
- **Nothing known here passes it.** The best published figure in the project's documents that reaches to the present is 2.3% a year at a swing of 8.6%: about 1 to 2%.
- **Shorter holds don't help:** 21 or 63 sessions give 3 to 4%, 14 to 16% and 61 to 62% for 4, 6 and 10% at a swing of 10%. More years do: 24 instead of ten give 13 and 47% for 4 and 6% (500 samples), but the project's prices of single stocks start in 2016.
- **The test itself is honest** as long as the shares are listed for most of the ten years: worthless rules passed in at most 0.6% of cases, where 0.5% was paid for. With listings of one to four years, all of a kind that beats SPY by 6% a year, it was 1.0% (1,300 samples, a separate check).
- **Few entry days make it harder:** with entries only twice a year a true 10% at a swing of 10% is found in 49% of cases instead of about 60, and the real test then can't pass at all, because it asks for at least 30 entry days.
- *Too kind:* the gain is the same every year. Real ones come and go. The invented shares are a judgement.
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
- The search found no idea that clears the bar. The nearest miss, closed-end funds after a sudden widening of the discount, was dropped the same day: too expensive to trade (["Calendar, flows and funds"](ideas_by_topic.md#calendar-flows-and-funds)). The rejected ones are under ["Looked at and dropped without a test"](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22).
- **For a main test** (calculated 2026-12-22, no returns looked at): no present lead has more than a few percent chance of passing within five years, and a fixed combination of them is at best twice as good. So set part of the history aside *before* looking at a new idea.
  Pay 10 points as long as points aren't scarce, never just to use them up (roadmap, "Next", 9).

**Which data are still unseen?** (2026-12-22, from reading and counts only)
- *Practically used up:* large caps, funds, options on SPY, QQQ and IWM.
- *Untouched, for these kinds of rules,* in mid and small caps (ranks 101 to 1500, 2016-04 to 2026-06, dead names included): insider **sales**, routine 10-K and 10-Q filings and notices of late filing, 13G filings, overnight against day, rankings by volatility or liquidity.
  The last two are no longer unseen on the open half of the companies since 2026-12-23: a model used them as inputs, though no result by single input was made (journal 2026-12-23-ml-small-caps). On the reserved half they still are. Insider purchases, results and past returns were inputs too, but had been studied before.
  A screening found no idea worth using it for, so **it stays closed** ("Mid and small caps, screening", [among the dropped ideas](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22)).
- *Older US prices with the dead companies:* no free source found. Tiingo's list lacks Lehman and Bear Stearns; B3 (Brazil) forbids automated collection.
- *The company reserve* (decided by a person on 2026-12-22, in force since 2026-12-23): half of the companies ranked 101 to 1500 are kept for main tests, by a fixed hash of their SEC company number (SPEC §9.4; `docs/progress_archive.md`, "The company reserve").
  It costs power (a true Sharpe of 1.0 passes 64% of the time on all companies, 29 to 50% on half) and protects nothing market-wide.
- **Longer histories for short-horizon rules** (2026-12-23; reading and arithmetic, no returns looked at): no study, nothing bought. A main test can't start before 2002-07-31, so 60 years of data only help to explore; the real gain is 24 years instead of 10.5 (a true Sharpe of 0.5 passes 35% instead of 11% of the time at 10 points, 0.7 passes 72% instead of 29%; approximation).
  - *Ideas (chance, a judgement):* index reversal over 1 to 5 days (1 to 3%; published Sharpe 0.67 before costs to 2016, Baltussen, van Bekkum and Da; nothing in the project's close relative since). SPY in even weeks after Fed meetings (under 1%; +11.5 bps a day in 1994-2016, -12.0 in 2017-2021 according to the Federal Reserve working paper FEDS 2026-023, table 5; the later audit couldn't confirm these two figures). Treasuries after a rising month (2 to 4%; about $10 to $15 a year on $1,000, holds a month). Industry momentum: about zero since 2000.
  - *For slower rules* (index timing, stock and bond mixes, industries, calm stocks), looked at on 2026-12-25: no help either, by arithmetic ([why](known_approaches.md#would-a-much-longer-history-help)).
  - *Terms, as read here (extracts, not whole contracts):* French allows use "as academics would, to produce summary statistics, charts, and figures"; trading models aren't mentioned, so ask before any new download. Federal Reserve data are public domain, but the ready-made H.15 download packages end 2027-03-31 (XML files stay). AQR restricts copying. Yahoo forbids automated collection and building a database. global-q, Pinnacle, Stooq and Tiingo: unclear.
  - *Paid, with dead tickers:* Norgate Platinum, from 1990, $346.50 for six months; allows own trading models, but content must be deleted at the end and AI through a personal account is forbidden. EODHD, $199 a year; private storage allowed, start of the dead tickers unknown.
  - *To reopen:* published evidence from after 2010, after costs, of a Sharpe of at least 0.5 beyond stock and bond exposure, holds of at most 7 days, long only, in cheap funds or large stocks.
- **Paid data, all gaps looked at again** (2026-12-24): buy nothing now. No source found lets one of the project's named ideas be shown within two years at a gain there is reason to expect. Prices and terms as a tool quoted the pages, not whole contracts; read them in full before buying.
  - [Sharadar](https://www.sharadar.com/pricing): daily prices with dead companies, $299 a year for the full history of prices ($499 with fundamentals and investor data), from about 1998 (search summary). Personal use only; the downloaded data may be kept after a paid year. A hosted AI service may see only short extracts. First choice if a named rule ever needs older years.
  - [ThetaData](https://www.thetadata.net/pricing): past option quotes, from $80 a month (10 years); the $40 plan (6 years) lists no quotes. All data must be deleted within 30 days of the end, so results couldn't be reproduced later.
  - [Massive](https://massive.com/docs/rest/stocks/corporate-actions/dividends) (formerly Polygon): has the day on which a dividend was announced, which the project doesn't store. No time of day, and nothing says it is stored as first published. Also to be deleted within 30 days.
  - Share lending: reporting of share loans starts on [2028-09-28](https://www.finra.org/filing-reporting/slate), public data from 2029-03-29 (search summary). Nothing to wait for.
