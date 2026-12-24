# 2026-12-23: five ideas dropped after counting, and one already done

**Status: not run.** The research agent worked through its list and dropped these before any backtest. No trial was used and no new return was looked at. All figures come from finished studies, or are marked as assumptions.
Two ideas from the same session were tested, each in its own pull request: `explained-losers` and `entry-0945-measured-costs`.

"Needed" is the gain that shows with 80% power at t 2: 2.84 standard errors plus the round trip.

| Idea | Expected before costs | Round trip | Needed before costs | Decision |
|---|---|---|---|---|
| 1. Earnings gaps with a filing against gaps without one | about 0 to 10 bps | 13.2 (mid caps) | about 42 | dropped; one part tested |
| 2. Several insiders buying within ten sessions | 0 to 20 bps (a guess) | 18.2 | 66 to 101 | dropped |
| 3. Volatility gate on the corrected list | - | - | - | already run |
| 4. Dividend increases and first dividends from the ex-date | about 0 (a guess) | about 15 (assumed) | about 50 for increases, 165 for first dividends | dropped |
| 5. Cost column by volatility for the intraday models | 5.0 to 8.1 bps | 9.8 at real quotes | - | dropped; the question is answered |
| 6. The 15-minute model, last half hour only | 4 to 11 bps | 5.6 to 7.5 | about 16 to 18 | dropped |

## Why

**1. Earnings gaps, held 1 to 5 sessions.** Most of it has been run.
- Good results bought one day later, against the average stock over four sessions: top 100 +9.6 bps (t 0.52), mid caps -0.6 (t -0.06, 2,901 events; `2026-12-21-small-cap-earnings-drift`). For mid caps that is a standard error of 10 and an upper end of about +19, against 13.2 of costs. Small caps: +9.6 (t 1.42, 7,406 events), against 22.6 of costs.
- Gaps without a filing: a fall in mid and small caps earned +14.8 beyond its control (t 1.39; `2026-12-22-frequent-stock-rules`). A rise without news would have to be shorted, which is off.
- Buying near the open costs 29.9 bps a round trip in the study of such gaps, 13.3 in large companies alone (`2026-12-22-filing-gaps`).
- *Not covered so far:* whether the champion's own losers behave differently when they fell on results. That needs no extra trading, so it was tested: falsified (`explained-losers`).

**2. Insider clusters.** Two or more people buying on the same day, the tightest cluster there is, earned -14.2 bps before costs (833 events, t 0.27 by day), against +3.7 for all purchases (`2026-12-22-insider-purchases`).
- *Events:* the 833 come from all companies; this session's data hold half of the mid and small ones, so about 420. A window of ten sessions adds some. The number wasn't counted, because this session can't run scripts of its own; three times as many, 1,250, is a generous assumption.
- *Noise:* 6% a trade over five sessions (assumed), so a standard error of 29 bps with 420 events and 17 with 1,250. Needed: 101 or 66 bps before costs.
- Even four times that generous count would need about 42, twice the hopeful end of what I expect. A cluster is also known only after its second filing, later still, and single purchases failed because we arrive too late.

**3. The gate `volrank80` on `us_broad:large`.** Run on 2026-12-23 (`2026-12-22-volatility-gate-clean-list`): Sharpe 0.69 against 0.59, below its bar, and nothing is left without 2021.

**4. Dividends.** We store ex-dates, not declarations. The news comes out days to weeks before the ex-date, so a purchase on the ex-date is late by design. The backlog already puts the need after costs at 36 bps for increases and 150 for first dividends, with no published size for increases and a negative estimate for first dividends ("Dividend changes and flows of ordinary funds"). Nothing new speaks for it.

**5. At what predicted edge do the intraday models pay?** At none that we can show.
- *The column can't be built here:* it needs quotes, and this session's data hold none. What is known: the stocks the 30-minute model picks cost 9.8 bps a round trip at their own quotes, and the table charged 7.3 (`2026-12-22-passive-orders`), so about a third more than the table.
- *Predicted above the table's round trip:* 2,477 trades earned 8.1 bps before costs, so about -1.7 at real quotes. *Predicted above twice the round trip:* 133 trades earned 5.0, less, not more (`2026-12-22-intraday-costs`). A dearer column would only move trades from the first group into the second.
- *Higher still:* a bar of 16 bps left 105 trades in five years at +34.4 (`2026-12-17-cost-edge`). With 1.5% of noise a trade (assumed) that has a standard error of about 15 bps, was found by looking at a whole table of bars, and comes to about 20 trades a year.
- *To reopen:* quotes at the model's own trades for other model versions, or a model whose earnings before costs keep rising with its prediction.

**6. The 15-minute model from 15:30 on** (own idea: spreads are lowest then, and a 15-minute trade still fits). The table's 75th percentile makes 5.6 bps a round trip (3.0 at 15:31, 2.6 at 15:46), about 7.5 for the volatile stocks a model picks.
The model earned 3.7 and 4.5 bps before costs where costs of 2 and 3 bps were assumed (bars of 4 and 6), and 10.7 at 4 bps (a bar of 8), over all times of day. Two of about 25 decision times leave about 120 of the 1,454 trades at the highest bar: with 0.4% of noise (assumed) a standard error of 3.7, so 16 to 18 bps would be needed. At the two lower bars it earns less than the round trip.
