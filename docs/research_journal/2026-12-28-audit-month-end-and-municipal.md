# 2026-12-28: audit of the two passes, month-end rebalancing and municipal funds at New Year

**Question.** Both passes now collect forward data: the month-end switch as a shadow, the municipal funds with paper orders since today. Do the results hold when someone tries to break them, and does the forward test measure what was studied?

**In short.** No lookahead was found in either, and the published figures of the municipal trade fit together. But **the month-end shadow doesn't test the study's rule:** the five-session limit takes about 0.8 of the roughly 1.2 points a year by which the switch beat SPY since 2016. At normal costs the shadow's version is behind SPY (Sharpe 0.73 against 0.89). The municipal pass is lost at 26.6 bps a side, and at twice its assumed costs its t is 1.6.

## What is checked (written and committed before the two runs below, commit 0510ebd)

**Month-end** (`month-end-rebalancing`, `month-end-abroad`, `month-end-tradable`; `month_end_switch.py`):
1. *Does the shadow measure the study's rule?* The study held SPY without a break. The engine sells every position after five sessions, and the strategy buys SPY back a minute later. The only figure for this version, a Sharpe of 0.91 against SPY's 0.89, was never registered.
   Two registered runs, May 2016 to 2026-06-18, minute bars, alike except for the limit: five sessions and seven (the most a minute-bar run may ask for). Costs are the normal 4 bps a side, since the lower ones are approved for the original file only.
   *It breaks if* the forced sales cost at least half of what the switch earns over SPY: then the shadow could miss an effect that exists.
2. *Lookahead, dates, costs:* reading the strategy and the scripts, and the unit tests.

**Municipal funds** (`forced-sellers`; `muni_new_year.py`): the code is read, and the published figures are checked against each other: standard errors, January 2009, the cost at which the pass is lost.

**Limits of this audit.** The prices of both studies (`data/odd_ideas`) aren't in the agent's data, and the session couldn't run scripts of its own, only `wf` and pytest.

**Trials logged:** two, neither a candidate.

## Results: month-end

| May 2016 to 2026-06-18, 4 bps a side | Sharpe | A year | A year at 2x costs | Forced sales a year | Worst fall |
|---|---|---|---|---|---|
| Switch, limit 5 (as the shadow, but at 4 bps) | 0.73 | 12.0% | 7.0% | 41 | -36% |
| Switch, limit 7 | 0.79 | 13.2% | 9.1% | 28 | -35% |
| SPY, held | 0.89 | 15.4% | | 0 | -34% |

Runs: 20261229-010519-d13f5a62 (limit 5), 20261229-010519-fc0a91d4 (limit 7). Both fail `beats_benchmark` and `random_entry`. The registry counts 32,484 in the agent's copy.

**1. The shadow doesn't test the study's rule: broken by the criterion above.** Worked out from the two runs, in points a year of log return (SPY 14.3):

| | Limit 5 | No limit |
|---|---|---|
| Before costs (from the 1x and 2x results; 15.9 at limit 5, 16.0 at limit 7) | 15.9 | 16.0 |
| Costs at the shadow's approved rates (SPY 1, TLT 2 bps a side) | 1.3 | 0.5 |
| **Ahead of SPY** | **+0.3** | **+1.2** |

- *The price of a forced sale is its trading cost.* 13.4 fewer of them a year gave back 1.04 points: 7.8 bps each, where 8 were charged. The minute out of the market costs nothing measurable. So the drag scales with the spread: 41 round trips of 2 bps are 0.8 points a year, about 70% of the advantage.
- *Not measured:* the column "No limit" and the approved rates are arithmetic on the runs. They assume 83 TLT round trips, the number of months sold out of TLT in `month-end-tradable`. The direction doesn't depend on it.
- The result fits the unregistered 0.91 against 0.89. The strategy's docstring and the config name the forced sales, but the roadmap says the shadow is there "to see whether the effect still exists", without saying that most of it is taken away.
- A unit test now pins this cost down (`test_the_holding_limit_costs_two_trades_each_time`).

**2. Even without the limit it would take decades.** Since 2016 the switch beat SPY's Sharpe with a paired t of 1.11 in 10.5 years. If exactly that advantage is real, an 80% chance of t 2 takes about 10.5 x (2.8 / 1.11)² = 67 years. No forward test of this switch, shadow or paper, can decide it.

**3. The sale must hit the last minute.** With every decision one minute later the Sharpe falls from 0.73 to 0.53: an order decided for the last minute then goes out for the next open. That this explains most of the fall is likely, not measured; it agrees with `month-end-tradable`. On paper, a late order at a month's end would miss the closing price too.

**What holds.** The decision uses only closes up to the deciding session, the trade follows at the next open or close (`month_end_switch.py:120-137`; in the studies `laggard`, `old_sample`, `on_top`). Session counts come from the calendar, the month's base is the previous month's last close, and a dividend in between is counted. The unit tests of both strategies pass, the truncation tests among them. The studies' statistics use 10 Newey-West lags, more than the holding time.

**The claim "passed"** stands as written, for 2002 to 2026 in four countries. The entry already says that nothing significant is left since 2016 outside Canada. Its prices can't be checked here.

## Results: municipal funds

Recomputed by hand from the entry's own table (19 years, +152 bps, t 2.19, 20 bps a side):

| | Net a trade | t |
|---|---|---|
| 7.7 bps a side (measured near the close) | +177 | 2.5 |
| 20, as studied | +152 | 2.19 (p 0.02 in one direction) |
| **26.6: the pass is lost** | +139 | 2.0 |
| 40, twice the assumed costs | +112 | **1.6** |

- **The figures fit together.** Without January 2009 the table gives +91 bps with t 2.55 (entry: 2.57). The comparison with the other month ends, which looks as if it hung on 2009, holds without it as well: about +85 bps before costs, t about 2.3 (needs 2; entry with 2009: 2.07).
- **The entry left out that at 2x costs the t is 1.6.** Its rule asked only for a mean above zero there, so the pass stands, but "passes at 2x" would say too much.
- **2009 is 43% of the sum** of all 19 years.
- **Since 2020:** +56 bps, t 1.43 on seven trades, p about 0.10. Beyond what these funds earned around other month ends, about +50 bps before costs, t about 1.2.
- **No lookahead:** dates come from the calendar alone (`2026-12-22-forced-sellers.py:34-52`), and there is nothing to choose. The survivor list stays the main weakness; it can't be tested here.

**The paper trade differs from the study in four ways.** Together they may matter as much as the gain since 2020:
1. *Bought at the next open, not at the close.* That cost 8 bps in the study. With it the pass is lost at 22.6 bps a side instead of 26.6, and the spread just after the open isn't measured. Today's purchases were about 66 bps above the last close (`progress.md`); how much of that is spread isn't known.
2. *Sold at the open after the study's last close.* The extra night was never measured.
3. *The basket.* The study's average resets 25 equal parts every day (line 85). Paper buys once, in whole shares, and bought about $882 of $1,000.
4. *The yardstick.* The study's gain is beyond MUB. The account's own return isn't comparable: MUB over the same sessions must be taken off, from the same prices (open to open).

## Neither study can be reproduced from the registry

`wf reproduce` fails for 20261222-205422-38b4db29 and 20261222-194754-45bb7022: study scripts store their own settings, not a run config. Running the scripts again needs `data/odd_ideas`, which is to be deleted after the municipal trade ends in January. After that only the stored daily and yearly tables of the runs are left. That is already decided and known ([details](../ideas_engineering.md#still-open)); it means that a check of the prices themselves is possible only until then.

## Decision

Measured; no verdict changes and there is no candidate. For a person to decide:
1. **The month-end shadow** should not be read as a test of the effect. The effect can be followed without it: once a month, TLT less SPY over the last four sessions of the months in which SPY led, from daily prices.
2. **The municipal trade:** write down before 2027-01-11 that it is measured against MUB from the open of 2026-12-28 to the open of 2027-01-11, and record each fund's quoted spread at purchase and sale. One year can't confirm or refute anything; the spread at the open is what it can teach.
3. **If the prices are to be checked again,** do it before `data/odd_ideas` is deleted: the missing figures are the extra night, a basket bought once, and the yearly net returns without the leverage.
