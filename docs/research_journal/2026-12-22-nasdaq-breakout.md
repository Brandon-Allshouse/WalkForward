# 2026-12-22: riding breakouts of the Nasdaq during the day (aggressive experiment)

**Question.** When QQQ leaves its usual range for that time of day, does it keep going until the close, by enough to beat SPY? And with three times the exposure, as TQQQ would give?

## Pre-registration (written 2026-12-22 15:31:12 ET, before any return of this rule was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 33 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Known when written.** Zarattini, Aziz and Barbon (2024) report a net Sharpe of 1.33 for SPY, 2007 to early 2024, long and short with up to 4x exposure; I know of no independent replication. Here, momentum of the first half hour and on
big-move days failed (2026-12-21-intraday-momentum, 2026-12-21-big-move-close). QQQ's path is known.

**Rule (theirs, long only).** For each minute of the day, *usual move* = the average over the last 14 sessions of |price / that day's open - 1|. Upper line = the higher of today's open and yesterday's close, times (1 + usual move).
At 10:00, 10:30, ... 15:30: own QQQ if its price is above both the upper line and the day's volume-weighted average price, else own nothing. Trade at the open of the following minute. Out at the close, always.

**Data.** QQQ minute bars (SIP), 2016-05-02 to 2026-06-18. **Costs:** 1 bp a side for QQQ, 2x: 2.

**Versions.** *Primary:* QQQ. *Aggressive:* a three-times fund, modelled as three times QQQ's move since yesterday's close, 2 bps a side (not measured), no fee as it is never held overnight.
*Information:* long and short (this account can't short).

**Passes, primary and aggressive judged alone, if all hold:** (1) Sharpe above SPY's with paired t >= 2; (2) above it at 2x; (3) mean net return above zero in 2016-2020 and 2021-2026; (4) intercept against QQQ's own open-to-close return above
zero with Newey-West t >= 2, so that it is timing and not only being in the market.

**Trials logged:** three. **Reported for the aggressive one:** worst day, deepest fall, longest losing run. **Expected.** Both fail (1).

## Results (2026-12-22): falsified against SPY (rules 1 and 2), but the timing is real in this sample (rule 4)

| | QQQ | Three times | *Long and short* |
|---|---|---|---|
| Sharpe 1x / 2x (SPY 0.89) | 0.78 / 0.38 | 0.91 / 0.63 | 0.95 / 0.45 |
| Paired t against SPY | -0.30 | 0.04 | 0.13 |
| Mean a year, volatility | 4.4%, 5.7% | 14.9%, 16.4% | 8.2%, 8.6% |
| Days traded, net a traded day | 32%, 5.5 bps | 32%, 18.5 bps | 59%, 5.5 bps |
| **Beyond QQQ's own day (t)** | +3.4% (2.53) | +11.9% (3.04) | +8.5% (3.72) |
| Worst day, deepest fall, losing run | -3.9%, -5%, 10 | -10.9%, -14%, 9 | -6.2%, -11%, 11 |

Days won: 46%. Losing years: 2016, 2020 and 2026 (QQQ), 2016 and 2026 (three times). Since the paper's sample ended (2024 on) +3.8%, +5.3% and -1.6% a year.

- As a replacement for SPY it fails: too much time in cash, and costs matter (0.78 to 0.38 at 2x).
- As something to *add*, it is the strongest intraday result here so far: flat every night, small falls. The follow-up is 2026-12-22-breakout-follow-up.
- The three-times fund is a model with an assumed cost.

Run: 20261222-203145-c90abb71. Three trials; the registry counts 27,170.

**Added 2026-12-25: the comparison, not the verdict.** Rules 1 and 2 ask for more than SPY. For a trade that is over by the close, bills and the fund's own day are the fairer comparison ([corrected rule](../ideas_backlog.md#entry-check-for-new-ideas-what-could-be-shown-2026-12-24)). By that measure the table's t of 3.04 at three times lies above the 2.83 of a main test, and the 2.53 of QQQ below. This is a rough reading, not a pass: the three-times fund's cost is assumed, the t isn't calculated exactly as a main test does, and nothing was run again. The idea stays closed because the same rule lost on two other funds (t -2.73, [follow-up](2026-12-22-breakout-follow-up.md)), because it is one of about 250 rules (about 3.5 would be needed after that correction), and because its years are used up. New days would take about nine years even at the full gain. The three-times version makes the same trades; its t is higher only because its assumed cost is lower for the same exposure. At QQQ's cost it would be below 2.83 too.
