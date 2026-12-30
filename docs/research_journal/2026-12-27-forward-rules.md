# 2026-12-27: which rules should be fixed now and followed on new days? None

**Status: not run.** Reading and arithmetic only: no return computed, nothing registered, no points spent; the trial count stays at 32,482. An AI agent wrote it and a second one recalculated it. **No person has reviewed it.**

**Question.** Days that nobody has seen are the cleanest proof. Should we fix some rules now and judge them on the sessions from 2027-01-04 on?

**Decision: no.** No rule is fixed and no shadow is added. The one planned forward test stays [the calculation with two frozen models on 2028-01-10](2026-12-25-model-shadows-second-reading.md). It passes in about 81% of cases (15 minutes) and 30% (30 minutes) if half of their research strength is left. That measures whether they still rank stocks, before costs. It says nothing about earning money.

## Why none

*Ratio* = yearly gain / yearly swing, with half of the published gain kept. *Sessions* = until a real gain of that size shows with a chance of 80%; a year has about 252.

| Rule | Ratio | Easy bar (t 1.65) | Main test, 10 points (t 2.83) |
|---|---|---|---|
| [Many small bets on large US stocks](../own_ideas_short_trades.md#designs-with-many-small-bets-do-they-give-a-test-enough-power-2026-12-27), bought and sold short, *after* costs | 0.6 to 1.36 | 840 to 4,300 | 1,840 to 9,400 |
| Insider purchases, same day | 1.3 | 920 | no use: half the gain is below its cost |
| Last half hour, single stocks | 0.8 | 2,300 | no use: below its cost |
| European funds after their home close | 0.55 to 0.8 | 2,300 to 5,200 | 5,000 to 11,400 |
| New listings, day 2 to 5 | 0.6 | 4,300 | 9,400 |
| Municipal bond trend, its best years only | 0.6 | 4,400 | 9,600 |
| QQQ after a weak close | 0.5 | 6,100 | 13,400 |
| Treasuries at month end | 0.4 | 8,100 | 17,700 |
| Volatility funds near the close (swing guessed) | 0.4 | 9,900 | 21,600 |
| Nasdaq breakouts | 0.4 | 10,200 | 22,300 |

Before costs unless it says *after*, so most are too kind. They also assume a steady gain and normal swings, and count only the first of the main test's three parts. The month-end switch, opening gaps and municipal funds at New Year need far longer still.

- **Three years aren't enough for any of them.** The first row comes nearest: 27 to 76% at the easy bar, 4 to 32% at the main test's.
- **And there is nothing to fix there.** The source describes a trained model with many choices, not a rule. Trained models can't have a main test yet, and it needs short sales, which stay off.
- **Two running shadows won't tell either.** After three years the month-end switch passes the easy bar in about 12% of cases if half of its gain is real. Yesterday's weakest funds pass in under 5%, as half of their gain doesn't cover its costs. A useless rule passes in 5%.

**Waiting costs little.** What makes a day fresh is that nobody has used it, not that a program ran on it. Past prices, stock and fund quotes, auction prices and filing times can normally be fetched later. Three limits:
- *Lost if not recorded:* Alpaca's asset flags, when a news item first appeared, and corporate actions that arrive late. All three are recorded already.
- *Old option quotes* aren't kept by our source. No option idea is near enough to need them.
- *Prices can change or vanish:* vendors correct them, and Alpaca drops the earlier history when a company exchanges its security under the same ticker ([details](../broad_universe.md)).

## The exception is stricter now

The [exception for near misses](../ideas_backlog.md#why-near-misses-arent-followed-on-new-days-2026-12-26) asked for a yearly gain of 1.8 times its swing *before* costs. In its kindest case the first row of the table meets that (2.0), but after costs it has at most 1.36.

**New: at least 2.2 times, after all our real costs.** An 80% chance within 756 sessions at the main test's bar (again only its first part) takes (2.83 + 0.84) / √3 = 2.12; 2.1 gives 79%, 2.2 gives 84%. The gain must still cover two round trips. Costs only lower a gain, so whatever passes now would have passed before: the rule only gets stricter. No known idea passes.

## When a rule may be fixed later

All of this must hold:
1. **It meets the stricter exception.**
2. **It is code with a checksum, not a description,** and its commit is on `main` before the first counted session.
3. **It is allowed to have a main test** (SPEC §7.2).
4. **Nobody has looked:** no study, shadow or page has shown a related result on the counted days, and none will until the look. Related studies stay off those days.

Then:
- **756 sessions and one look,** on the first weekday after the research cutoff has passed the last session. A person registers it, for 10 points.
- **Pass:** the registry's verdict, all three parts, with a profit at 2x costs. As before, no order and no promotion follow from this reading.
- **Otherwise closed:** no extension, no second attempt.
- **Stopped without a figure** only if prices are withdrawn, the rule is changed or a related result was seen. Never because of its results.
- Until the look, prices are fetched twice a year and only counts are shown.

**What would change this:** an independent study with a ratio of at least about 4.4 after costs like ours, on years after 2021, with vanished companies and trades after the signal.

## Limits

- "Half is real" is our house rule, not a measurement.
- The ratios come from published or summary figures, mostly the best of many tries.
- Not every older study was read again from start to end.
