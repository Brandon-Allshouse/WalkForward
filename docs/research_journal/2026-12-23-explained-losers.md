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

## Results (2026-12-23): falsified (rules 1, 3 and 4)

SPY's Sharpe on the same sessions is 0.89.

| Run | Sharpe | Total return | Largest fall | Registry run |
|---|---|---|---|---|
| Control 1x | 0.38 | +105.4% | -53.5% | 20261224-010557-460a0a73 |
| **Without explained losers 1x** | 0.40 | +119.9% | -55.8% | 20261224-010653-aaf1f843 |
| Placebo 1x | 0.41 | +124.0% | -49.9% | 20261224-010745-1a5a3bea |
| Control 2x | -0.10 | -55.3% | -74.0% | 20261224-010841-46497c86 |
| Without explained losers 2x | -0.08 | -52.3% | -76.2% | 20261224-010932-bec6097b |

Daily differences in bps, Newey-West t in brackets:

| | All 2,548 sessions | Earlier half | Later half |
|---|---|---|---|
| **Filter less control, 1x** | **+0.29 (0.51)** | -0.25 (-0.39) | +0.82 (0.90) |
| Filter less control, 2x | +0.27 (0.48) | -0.16 (-0.25) | +0.70 (0.76) |
| Placebo less control, 1x | +0.30 (0.77) | +0.24 (0.42) | +0.36 (0.67) |
| Filter less placebo, 1x | -0.02 (-0.03) | -0.49 (-0.62) | +0.46 (0.47) |

- **Rule 1 fails** (t 0.51), **rule 3 fails** (the earlier half is negative), **rule 4 fails** (the placebo gained as much). Rule 2 holds, but +0.27 bps at 2x is noise.
- **How much it swapped:** 3,027 names passed over beside 25,000 picked by March 2026, 1.2 for every ten picks (1.5 assumed). The placebo passed over 0.5 for every ten.
- **What is ruled out:** the 95% range is about -0.8 to +1.4 bps a day. For a swapped name over three sessions that is about -20 to +35 bps (arithmetic: three days, 12% of the book). So an effect as large as the published one after its usual decay (34 bps) sits at the edge of the range; the 15 bps seen in mid and small caps are neither shown nor ruled out.
- All five runs fail against SPY at 1x and lose at 2x, with a beta of about 1.3.

**Decision.** Closed. The reversal at the close, the champion's staggered sister, gains nothing provable from a results filter, and no other window or kind of filing is tried. No holdout candidate.

**Afterwards.** One line of the strategy was rewritten for the type checker after the runs; `wf reproduce` of the 1x filter run gave identical fills and equity. The five runs are five trials (the registry counts 32,457). `wf phases` got the paired difference used above.

**Weaknesses known before the runs.** Foreign companies file on other forms and are never passed over. A press release can come days before its 8-K. Other news (guidance, downgrades, lawsuits) isn't seen. The top 100 and this signal have been studied for weeks, so this isn't clean evidence.

**Found afterwards (2026-12-23, audit).** The filings store was built for the older top-100 list (`configs/earnings.yaml`, 475 names), while the runs use `us_broad:large` (498 names over time). Counted directly, 114 of the band's 12,300 monthly slots (0.93%, 31 tickers) belong to tickers the store lacks; ROKU, X, VIAC, NKLA and EMC make up 81 of them. Their filings counted as "no filing", so they were never passed over. That is too little to change the verdict. A later study on this band needs a store that covers it.

**A loss that nobody had (found 2026-12-23).** All five runs booked a 30% loss on Yahoo and on Time Warner Cable, where holders lost nothing (a new ticker for the same share, and a takeover). It cost each run 1 to 3% of equity once, at most about 0.01 of Sharpe, and the placebo as much as the idea. No verdict changes, and the runs were not repeated ([broad universe](../broad_universe.md)).
