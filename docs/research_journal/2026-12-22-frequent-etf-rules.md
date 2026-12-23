# 2026-12-22: eight rules that trade liquid funds every day or week

**Question.** Costs kill frequent trading of single stocks (5-12 bps a round trip). Large exchange-traded funds cost less. Do simple rankings across countries, sectors, industries, bonds and commodities pay there?

## Pre-registration (written 2026-12-22 16:01:39 ET, before any of these rules was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 6 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Screen.** 2006-07-03 to 2015-12-31 and 2016-01-01 to 2026-06-18, separately: intercept against the equal-weight average of the funds a rule can choose from *and* SPY, t >= 2 at 1x in both (Newey-West, 10 lags), above zero at 2x in both.
One version each. Daily opens and closes with distributions (Yahoo). Signals from closes, trades at the *next open*; "five sessions" means five equal parts, one renewed each day. Always invested unless stated.

| | Funds | Hold | For |
|---|---|---|---|
| 1. Country losers | 19 countries: the 4 worst over 5 sessions | 5 sessions | reversal |
| 2. Country winners | the 4 best over 60 sessions | 5 | trend |
| 3. Yesterday's losers | 9 sectors, 7 industries: the 3 worst today | 1 | reversal |
| 4. Industry losers | the same 16: the 3 worst over 5 | 5 | reversal |
| 5. Cross-asset trend | all 53: the 5 best over 20 sessions, divided by their volatility | 5 | trend |
| 6. Credit follows stocks | HYG on the session after SPY rose, else cash | 1 | slow prices |
| 7. **AGGRESSIVE** one fund | SMH, XBI, KRE, XOP, GDX, USO, UNG: the best over 5 sessions, alone | 1 | trend |
| 8. Asia overshoots | 8 Asian funds, bought at the *close* when SPY fell at least 1% from open to close, sold at the next open | 1 night | published: funds overreact to the US while home markets are shut |

**Rule 8 sees and trades the same close.** It can't pass here, only become a lead for a test with minute bars.

**Costs a side, assumed:** sectors, USO, bonds, HYG and other big funds 2 bps, industries 3, countries 5. 2x doubles them.

**Known when written.** Similar rankings on stocks failed; trend in HYG and MUB was tested today (2026-12-22-seven-flow-ideas). The list holds funds that exist today and are liquid today; funds don't fail like stocks, but popular ones were chosen by success.

**Trials logged:** 16. **Expected.** None passes; the trends come closest before 2016.

## Results (2026-12-22): none of eight passes

Extra = intercept a year against the funds' average and SPY.

| Rule | Before costs, to 2015 / since | After costs (t), to 2015 | After costs (t), since 2016 | Fund trades a year, in units of the account |
|---|---|---|---|---|
| 1. Country losers | +5.5% / -0.4% | +1.6% (0.78) | -4.2% (-2.53) | 77 |
| 2. Country winners | -0.5% / +2.8% | -1.9% (-0.78) | +1.6% (0.68) | 25 |
| 3. Yesterday's losers | **+7.2% / +13.0%** | -2.8% (-0.57) | +2.9% (0.74) | 392 |
| 4. Industry losers | +2.0% / -0.5% | -0.0% (-0.00) | -2.4% (-0.72) | 77 |
| 5. Cross-asset trend | +1.6% / +4.2% | +0.1% (0.02) | +2.7% (0.80) | 51 |
| 6. Credit follows stocks | +4.8% / -1.1% | +2.3% (1.05) | -3.7% (-3.25) | 128 |
| 7. One wild fund | -18.7% / -3.9% | -24.6% (-2.63) | -9.8% (-0.87) | 219 |
| 8. Asia overshoots | +2.6% / +0.6% | -0.2% (-0.09) | -1.5% (-1.04) | 49 |

- **Only rule 3 earns something in both periods before costs.** At about 390 trades a year its result is decided by the cost, and 2 to 3 bps a side were assumed, not measured. Followed up on unseen years and funds: 2026-12-22-yesterdays-losers.
- **The aggressive rule is a disaster:** -97% and -89% at the deepest.

Run: 20261222-210145-8b90974b. 16 trials; the registry counts 27,233.
