# 2026-12-22: one account that switches between published calendar effects

**Question.** Calendar effects work only a few days a month, and each one alone failed against SPY. Does one account that moves from one to the next do better than holding the index, per unit of risk?

**Status: run 2026-12-22, falsified;** results at the end.

## Pre-registration (written 2026-12-22, before any return of the combination was computed)

### How hindsight is kept out

The best leads (month-end rebalancing, municipal funds) were chosen because they looked good on our data. Combining them on the same data would prove nothing. So:

1. **Membership by a rule, not by our results.** In: every effect tested here that (a) says when to own the *stock index*, (b) uses only dates known in advance, (c) lasts at most five sessions, and (d) has a dated academic paper
   that found it. It takes part from the 1 January after publication. All of them failed here, in the version tested.
2. **Weights from the past only.** Each year an effect counts fully or not at all. It starts in. Once a market has five years of its own past, it is left out for a year if its sessions there earned, net of its own costs, no more a session than the other
   sessions did, over all data before that year (from 1984). No other scheme was tried.
3. **The verdict comes from abroad:** Germany, UK, Japan, Canada and Australia, from 1989. None of these five effects was computed on them here. Closest: in four of them the month's *winner* of stocks and bonds
   was held in the first four sessions of a month (2026-12-22-flow-follow-ups, t 0.61), which overlaps with the turn of the month. The UK was never used.

| Effect | Owned for the returns of | Paper | Takes part from |
|---|---|---|---|
| Turn of the month | the last session and the first three | Lakonishok and Smidt 1988 (Ariel 1987) | 1989 |
| Before holidays | the session before a weekday closure | Lakonishok and Smidt 1988 (Ariel 1990) | 1989 |
| New moon | sessions within three days of it | Yuan, Zheng and Zhu 2006, their 7-day window | 2007 |
| Option week | the week of the monthly expiry (third Friday; Japan the second) | Stivers and Sun 2013 | 2014 |
| Fed statement, US only | the statement's session | Lucca and Moench 2015 | 2016 |

**Changed from the version tested here:** the moon (half a month there, too long for the limit) and the Fed session (sold at 13:55 there, at the close here, because there are only daily prices).

**Left out:** month-end rebalancing (published 2025), payback and bonds at month end (all three hold bonds, and their returns in four of these countries are known); Tuesday (no dated paper known to me); bond auctions (no dates abroad, bonds);
municipal funds (nine sessions); everything triggered by prices. **So this does not test our best lead.** With it, no unseen data would be left.

### What is independent evidence, and what isn't

- **Independent of our own search:** the test abroad, but for the overlap just named.
- **Not independent of the literature:** the turn of the month was reported in 31 of 35 countries in 2008 (McConnell and Xu; their US data end in 2005, the end of the foreign data was not checked), holidays and the moon abroad as well. The second half abroad
  (from 2007-09-25) comes after most of that, so it has its own bar.
- **Five countries are not five tests.** They share most dates and move together. Only their average is judged.
- **The US is not fresh:** turn of the month, holidays and Fed days were seen here from 2016, option week and moon from 1993. It shows whether the rule could be used, not whether the effect is real.

### The rules

Own the index while at least one participating effect wants it, otherwise not. All trades at closes. Dates come from each exchange's regular holiday rules; unplanned closures are not known in advance and are held through.

1. **Main.** SPY from 1993-02, otherwise cash that earns nothing. The same rule abroad, each country in its own index, equal slices, gives the evidence.
2. **Parked.** The same, with SHY (Treasuries of 1 to 3 years) instead of cash, from 2002-07. SHY and not the municipal funds, because their trend was found here.
3. **AGGRESSIVE.** UPRO (three times SPY, its fees and financing are in its price) on the same days, otherwise cash, from 2009-06; a $1,000 account, no borrowing.

**Holding limit.** Each effect owns the index for at most five sessions. When one ends as the next begins, the sale and the purchase would meet at the same close and are netted; the position continues on a new decision with its own end date. That happens:
15 to 40% of the stretches last longer than five sessions, the longest 14. The live system counts sessions per position and would sell, so trading this needs the owner's exemption.

**Costs a side:** foreign indexes 2 bps, SPY 1, SHY 1, UPRO 2; 2x doubles them. Turnover is netted between effects; SHY pays its own.

**Measures.** US returns are after subtracting T-bills, the rule's and SPY's alike, so idle cash costs the main rule the bill rate. Abroad there are no bill rates and, except for the DAX, no dividends. Both roughly cancel in a comparison of price returns, and a steady
dividend hardly moves the intercept, which decides there.

### Pass rules

Three rules, so the bar for t is 2.39 (5%, two-sided, divided by three).

- **Evidence (abroad, average of five):** intercept against holding the five indexes with Newey-West t >= 2.39, above zero at 2x, above zero in both halves, t >= 1.65 in the second half, and above zero in at least four of five countries.
- **Each US rule** passes only if the evidence passes *and* its Sharpe beats SPY's with paired t >= 2.39 (at equal volatility), its intercept against SPY has t >= 2.39 and is above zero at 2x, and its Sharpe is above SPY's at 2x and in both halves.
  For the parked rule the intercept is also against SHY, so that a bond premium doesn't count as timing.
- Halves are cut at the middle session of each sample. Also reported: deepest fall, worst day, trades, and what became of $1,000.

**Verdicts.** Evidence and a US rule pass: candidate for a forward test on paper. Only the evidence: calendar effects are real but don't beat SPY, no trading. Evidence fails: this class as a switching account is closed, whatever the US shows.

**Trials logged:** nine (average, five countries, three US rules).

### Counted beforehand (before any effect is switched off, so upper limits)

| | Active sessions a year | Purchases a year |
|---|---|---|
| Abroad, since 1989 | 87 to 93 | 19 to 22 |
| US, since 1993 | 95 | 22 |
| US, since 2007 | 125 | 26 |
| US, since 2014 (all effects) | 142 of 252 | 28 |

So about 56 orders a year in SPY now, twice that when parked. It still waits in cash 44% of the time. Dates match the prices: 10 to 57 planned sessions a country are missing since 1984 (Germany the most, old holidays the rules don't know).

**What it can detect.** The standard error of the extra return abroad is about 1.0% a year (1.6% in the second half), estimated from the indexes' volatility and the time invested. So the bar needs about +2.4% a year overall and +2.7% in the second half.
In the US the paired test needs a Sharpe about 0.35 above SPY's.

**Expected.** Evidence about one in five: the turn of the month abroad may carry it, but published effects shrink. A US rule about 3%, because the paired test is weak even for a true effect. The aggressive rule can't have a better Sharpe than the main one except through its shorter,
later sample.

**Weaknesses.** Foreign indexes can't be bought at their close from a US account; the verdict there is about the effect, not a trade. Option week abroad copies a US finding about 100 large stocks. The moon has no convincing mechanism; it is in because the membership rule says so.
The new moon is computed from the average lunar month, up to about 14 hours off. The yearly in-or-out decision is noisy. The papers of 1988 used US data; publication dates are the journals' years. The class was drawn up today, knowing how it had done here.

**Data that would help, not downloaded:** foreign T-bill rates and dividends, bond auction dates abroad, Fed statement dates before 2016, fund prices of the five countries at their own close.

**Commands** (from the main checkout): `uv run --no-sync python .claude/worktrees/sameday/docs/research_journal/scripts/2026-12-22-combined-effects.py check`, then `count`, then `study`; `study <run id>` completes an interrupted run.

## Results (2026-12-22, 17:30 ET): falsified; the effects were real abroad and have faded

| Abroad, average of five | Extra a year, 1x (t) | 2x | Sharpe, held | Deepest fall, held |
|---|---|---|---|---|
| 1989 to 2026-06 | **+3.4% (3.29)** | +2.6% | 0.77, 0.51 | -29%, -51% |
| first half | +4.9% (4.04) | +4.3% | 1.18, 0.60 | -15%, -49% |
| second half, from 2007-09 | +2.1% (**1.27**; needed 1.65) | +1.2% | 0.53, 0.45 | -29%, -51% |

Extra t by country: Germany 3.04, UK 3.33, Japan 1.59, Canada 3.24, Australia 0.97; all five positive. Every condition holds but the second half's t.

| US | Extra a year (t) | Sharpe, SPY | Paired t | By half, extra t | Deepest fall, SPY |
|---|---|---|---|---|---|
| Main, from 1993 | +1.1% (0.75) | 0.40, 0.52 | -0.71 | 0.5 / 0.0 | -32%, -60% |
| Parked in SHY, from 2002 | +1.9% (1.01) | 0.54, 0.57 | -0.20 | 2.2 / -1.1 | -30%, -56% |
| AGGRESSIVE, UPRO, from 2009 | +0.7% (0.12) | 0.58, 0.83 | -1.29 | 1.7 / -1.1 | -59%, -34% |

- **Published calendar effects existed in countries where we had not looked**, at small cost and with a smaller fall than holding the index. Most of it lies before 2007.
- **In the US nothing is left** in the second half (+0.03% a year).
- AGGRESSIVE: $1,000 became $13,227 since 2009. SPY held all the time gave $10,977 with a fall of 34% instead of 59%, UPRO held all the time $126,118. Worst day -35%.
  (The script prints the SPY figure as `spy_same_days`: the same period, not only the active days.)

**Decision,** as registered: this class as a switching account is closed. The month-end trade, not part of this test, is unaffected.

Run: 20261222-223004-5327f623. Nine trials.

## Clarification (after an independent audit, 2026-12-22, evening)

"+3.4% a year abroad" is the return beyond the account's market exposure (beta about 0.3). **The account earned less than the index in total:** 5.5% against 6.7% a year on average. All five countries are positive, but Japan (t 1.59) and Australia (t 0.97) are not significant.
