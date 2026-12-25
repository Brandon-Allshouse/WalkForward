# 2026-12-24: stocks, Treasuries and gold all fall on one day

**Question.** On some days stocks, long Treasuries and gold all fall clearly. Then there is no refuge, and somebody is probably raising cash by selling whatever they have. Does the whole basket come back in the next session?

An original idea without a source, explored once (entry check, rule 3). It can be a lead at most, never a pass.

## Pre-registration (committed before any run)

**Who pays, and why that much.** Funds that hold all three with borrowed money must cut everything when all of it falls, and investors who need cash sell what they can. They are in a hurry and sell towards the close. Whoever buys then is paid for taking all three at once, on a day when the usual hedge has failed.
**Against it.** The usual reason for such a day is higher interest rates. That is information, and it needn't come back. Buying SPY after three kinds of fear stopped paying after 2016 (`2026-12-22-ten-odd-ideas`, rules 2 to 4). "The blow nothing softened" (a *month* in which stocks and Treasuries fell; `own_ideas.md`) was judged under 1%, without a test.

**Is it new?** It isn't in our notes: rule 4 of the ten odd ideas is the opposite case (SPY falls, TLT *rises*). Published work was not searched, because this session had no web search. So "without a source" means that we know of none.

**Count and calculate** (guesses, no return looked at)
- *Class:* new, core funds from close to close.
- *Count without returns first:* not possible here. This session can't run scripts of its own, and `wf` has no command that counts signals without showing the result. So the number of cases is an estimate until the first run shows it: about 3 to 4% of 2,547 sessions, 80 to 100 days.
- *Round trip:* 8 bps charged (the default of 4 a side); real quotes of these funds near the close are about 1 to 2.
- *Error:* the equal basket moves perhaps 75 bps on the day after such a day, so about 8 bps with 90 cases.
- **Needed: about 31 bps a trade before costs** (2.83 errors plus 8), about 25 at real quotes.
- **Expected: 5 to 10 bps** (a judgement), halved 2.5 to 5. Far below: the likely outcome is a failure. The run is made to measure gain, error and cost of an original idea, as the rule allows.

**The rule, fixed.** Three minutes before the close (12:57 on half-days), compare SPY, TLT and GLD with their last closes of the session before, dividends included. If each is down by at least 0.5 of its own standard deviation (its last 60 daily returns, today not included), hold a third of the account in each until three minutes before the next close. If that day is a signal too, keep them. Otherwise cash. The half and the 60 are plain round numbers; no other values are tried.

**Runs:** three `wf backtest`s, 2016-05-02 to 2026-06-18, `configs/strategies/joint_fall/`.

| Run | Days | Costs |
|---|---|---|
| `joint_fall` | all three fell | 1x |
| `joint_fall_2x` | the same | 2x |
| `joint_fall_mixed` | SPY fell as much, but not all three did | 1x |

**A lead only if all hold; otherwise falsified**
1. Half of the measured gain a trade before costs is at or above "needed", worked out with the measured error and 8 bps of costs.
2. The account earns money at 2x costs.
3. The gain a trade before costs is larger than on the mixed days. If it isn't, falling together means nothing.

With fewer than 40 cases there is no verdict, only the count. No other threshold, holding time, fund or weight is tried afterwards.

**Order:** rules, code and configs were committed in 1005e14, before the first run.

**Data seen before:** SPY, TLT and GLD over these years were used by many studies here, and everybody remembers 2020 and 2022. This isn't clean evidence.

## Results (2026-12-24): falsified (all three conditions fail)

SPY's Sharpe on the same 2,548 sessions is 0.89. A trade is the whole basket, bought and sold once.

| Run | Trades | Sharpe | Total return | Largest fall | Before costs, a trade | After costs, a trade | Registry run |
|---|---|---|---|---|---|---|---|
| **All three fell, 1x** | 67 | -0.27 | -4.3% | -9.7% | **+1.4 bps** | -6.6 bps | 20261225-010424-1184bc7a |
| The same, 2x | 67 | -0.60 | -9.3% | -13.8% | +1.2 bps | about -15 bps | 20261225-010535-2d9927f1 |
| SPY fell, but not all three, 1x | 385 | -0.12 | -7.0% | -20.7% | +6.1 bps | -2.0 bps | 20261225-010642-4b5584d5 |

*How the figures a trade were worked out* (by hand, from each run's `summary.json`): profit plus costs, divided by the money bought. The money comes from the costs, at 4 bps a side. The real charge was about 4.1, because of the surcharge for volume; worked out from the fills the first and third rows are +1.4 / -6.8 and +6.3 / -2.0. The error is the account's daily swing over all sessions, divided by the number of trades. That treats days as independent.

- **Gain +1.4 bps, error 7.6, t 0.18.** With this error 29.5 bps were needed (2.83 errors plus 8), or 23.5 at a real round trip of 2.
- **Condition 1 fails:** half of the gain is 0.7 bps. The 95% range of the gain itself is about -14 to +16, so even its upper end is far below the need.
- **Condition 2 fails:** the account loses 9.3% at 2x costs. Without any costs it would have made about 0.9% in ten years.
- **Condition 3 fails:** the mixed days earned more, not less: +6.1 bps a trade (error 4.0, t 1.5) over 1.30 sessions on average, against 1.04. That is 4.7 bps a session against 1.3. The difference isn't significant either way (error about 8.6 a trade).
- **The planning figures held:** 70 signal days (80 to 100 guessed), an error of 7.6 bps (8 guessed). Only the count came in lower.
- Both rules fail every check that could be judged at 1x, random entries included. Fills one bar later change nothing (-0.22 instead of -0.27).

**What it means.** No sign that somebody pays for taking stocks, Treasuries and gold at once. A payment of up to about 16 bps can't be ruled out: 67 trades are too few for that. Such days look like news about interest rates, not like forced sales; that is a reading, not a measurement.

**Decision.** Closed, no variants, no holdout candidate. Three trials (the session's copy of the registry counts 32,482).

**For later ideas in core funds.** The entry check's table lists them with a round trip of 1.2 bps, but `wf` charges the default 8, and a run config may not charge less unless a person approves exactly that config (SPEC §3.3). So through `wf` a rule on these funds needs more than 8 bps a trade even without any noise, and at doubled costs 16 less the market's own rise. Whoever plans one should first ask the owner for a measured cost row for core funds (proposed in the backlog, "Cost map").

**Limits.** One feed, fills at the open of a minute bar. No search for published work. The count of cases came only with the first run.
