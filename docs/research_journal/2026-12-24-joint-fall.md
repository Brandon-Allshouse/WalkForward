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

**Data seen before:** SPY, TLT and GLD over these years were used by many studies here, and everybody remembers 2020 and 2022. This isn't clean evidence.
