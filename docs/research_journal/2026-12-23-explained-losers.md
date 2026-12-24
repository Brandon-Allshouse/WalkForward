# 2026-12-23: the reversal without losers that fell on results

**Question.** The champion buys the ten worst of the 100 largest stocks. Some fell because the company had just reported, others for no reason in our filings. Only the second kind should come back. Does the reversal get better if it passes over the first?

This is the part of the session's task 1 ("gaps explained by a filing against gaps without one") that isn't answered yet. Buying after good results failed in all three bands (`2026-12-21-earnings-drift`, `2026-12-21-small-cap-earnings-drift`); gaps with a non-earnings 8-K were closed on costs (`2026-12-22-filing-gaps`).

## Pre-registration (committed before any run)

**Why it might work.** A fall without news is the price somebody pays to sell quickly, and it comes back; a fall on news is information. In mid and small caps, falls without an 8-K earned 14.8 bps beyond their control over five sessions (t 1.39) and falls with one -0.1 (`2026-12-22-frequent-stock-rules`). Nobody has split the champion's own losers.
**Against it.** Passing over losers on heavy volume, another stand-in for news, made the champion worse (`2026-12-21-volume-reversal`).

**Count and calculate.** No return was looked at for this. The figures are planning guesses, not measurements.
- *Costs:* the filter swaps names and hardly changes how much is traded, so it needn't pay for a round trip of its own.
- *How often:* a company reports four times a year, so a random three-session window holds a report 5% of the time; among the worst losers I assume 15%, about 1.5 of 10 names.
- *Noise:* 1.5 names swapped, 10% each, 2% a day of own movement: about 35 bps a day between the two books, so a standard error of 0.7 bps a day over 2,547 sessions. Seen with 80% power at t 2: 2.0 bps a day, or 40 bps for each name swapped and held three sessions.
- *Expected:* the published gap (falls without news come back by about 80 bps, falls on news don't) less 58% for publication gives about 1.7 bps a day; the gap in our mid and small caps gives 0.7. So the published size would be seen, the smaller one wouldn't. Chance to pass: about 15%.

**Runs.** `configs/strategies/explained_losers/`, five `wf backtest`s, fixed parameters, no sweep: 3-session return, 10 names, held 3 sessions, staggered (so no start date matters), ordered at the open and filled at the close, `us_broad:large`, 2016-05-02 to 2026-06-18, costs `configs/costs/us_stocks.yaml`.

| Run | Passes over | Costs |
|---|---|---|
| `losers_all`, `losers_all_2x` | nobody (control) | 1x, 2x |
| `losers_unexplained`, `losers_unexplained_2x` | losers whose company filed results (8-K, Item 2.02) after the close three sessions ago and by the deciding close | 1x, 2x |
| `losers_placebo` | losers that filed results in the same window 20 sessions earlier | 1x |

**The idea is falsified unless all hold** (`wf phases <variant> <control>`, daily difference, Newey-West t with 5 lags):
1. variant less control at 1x above zero with t >= 2;
2. above zero at 2x;
3. above zero at 1x in both halves of the sample;
4. more than the placebo less the control.

A pass makes a better reference, not a winner: for that the Sharpe would also have to beat SPY's at 1x and stay positive at 2x. No other window, number of names or kind of filing is tried afterwards.

**Weaknesses known now.** Foreign companies file on other forms and are never passed over. A press release can come days before its 8-K. Other news (guidance, downgrades, lawsuits) isn't seen. The top 100 and this signal have been studied for weeks, so this isn't clean evidence.
