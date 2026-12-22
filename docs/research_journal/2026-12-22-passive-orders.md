# 2026-12-22: can the lean intraday model's trades be bought with orders that wait?

Written 2026-12-22 03:12 ET, before any quote or trade around these signals was requested. **Run 2026-12-22: falsified** (results at the end).

**Question.** The lean 30-minute model's 2,477 trades (run 20261222-075334-efe487a6, journal 2026-12-22-intraday-costs) earned 8.1 bps gross
against 7.3 charged: market orders at IEX bar prices. Does a buy limit resting at the bid keep part of the 8.1, when fills are judged on the
real SIP quotes and trades?

## Known already

- These trades' returns at bar prices: gross 8.1 bps, net 0.9, Sharpe 0.08 (0.80 for SPY), 2025 loses. They beat 97.4% of random stocks at
  the same time and all random times. The trades were picked by a rule, not by their results, but the question exists because the gross was positive.
- Median half-spreads of large caps at midday are about 2 bps a side, 75th percentile 4-5 (sample of 7,320 windows).
- Looked at while planning: the trades' times, symbols, sessions and charged costs, no return and no price. The 2,477 trades fall on 459 sessions, 1 to 10 a
  day, often volatile names (COIN 99, CRWV 96, OKLO 82, UPST 69). Every position ends 30 minutes after its entry.

## Hypothesis

Resting at the bid saves the entry's half-spread, and the signal lasts longer than the wait, so what is saved exceeds what is lost to the two
sides of adverse selection: fills that come because the price is falling through the order, and winners that never come back to it.

## Rules, fixed now

T is the end of the decision bar, when the earlier study bought. All times are the exchange's.

1. **Delay.** The limit is set from the last usable SIP quote standing at T+5 s. The order counts as live from T+6 s. A usable quote has a bid
   above 0 and an ask not below it, and is at most 5 minutes old.
2. **Entry (primary, `passive_bid_skip`).** Buy limit at that bid. It never moves. It is cancelled at T+5 min 6 s. Not filled: no trade, 0.
3. **Fill rule.** Filled at the limit price only when a *regular trade prints strictly below the limit*: on an exchange (not venue D, the off-exchange
   reports, which can be late), a round lot, with no sale condition other than regular, automatic execution or intermarket sweep. Displayed
   bids at the limit must be used up before an exchange can trade below it, so our order would have been reached. A print at the
   limit is not a fill.
4. **Exit.** Market order: sold at the bid of the last usable quote at T+30 min 5 s, whenever the entry was filled. One cent of fees (1 bp of $100).
5. **Money.** $1,000 cash account, settled cash only. Each of the 2,477 signals reserves its 10% for the whole session, filled or not, so at most ten a day;
   an unfilled order's cash is not used again. Returns are fractions of the session's starting equity, as before.
6. **Missing data.** A signal without a usable quote earns 0 in every variant and is counted.

**Secondary (`passive_bid_cross`, one change).** Not filled by T+5 min 6 s: bought at the ask standing at T+5 min 7 s. Every signal is traded. It
shows what the skipped signals were worth.

**Baseline (`market_at_quotes`).** The same signals bought at the ask at T+5 s and sold at the bid at T+30 min 5 s, same fee. This is the earlier study's
stage B, with a delay of 5 s instead of 1 s.

A midpoint limit was considered and dropped: with a one-cent spread it isn't a legal price, and a third variant is one more trial.

## What is reported

- Per signal, unfilled as 0: mean bps for all three, with a standard error clustered by day and a bootstrap over days. The difference
  passive minus baseline on the same signals.
- Fill rate. The baseline's result split into filled and missed signals, which is the size of the adverse selection.
- Gross at quote midpoints (T+5 s to T+30 min 5 s) against the IEX label: did bar prices flatter the 8.1?
- Information only: the same with an optimistic fill rule (any print at or below the limit is a fill). If that fails too, the strict rule isn't the reason.

## Pass rules

The primary passes only if all hold (the secondary is held to the same but can't pass the study alone):
1. Sharpe above SPY's on the same sessions.
2. Paired t at least 2.5 (daily, SPY scaled to the strategy's volatility).
3. Sharpe above 0 under the harsher assumption: the exit's half-spread and the fee both doubled.
4. At least 200 filled trades.
5. Mean gross above the 95th percentile of random stocks at the same times, *with the same order*. It needs as many calls again as the study, so it is
   collected only if 1-4 hold. Until then a pass on 1-4 is "undecided", not a pass.

The baseline is judged by 1-4 as well (its harsher case is the whole cost doubled).

## Expected outcome: falsified

In five minutes these stocks move by about 25-30 bps, so 70-85% of the orders should fill. If prices had no memory, a fill would be worth nothing by itself: the price
is just below the limit when it happens. That leaves the signal's drift minus the exit's half-spread (2-4 bps), the overshoot (1-2) and the fee
(1), and the missed signals are the ones that rose. I expect +0 to +3 bps a signal for the primary, a little better than the baseline (-1 to +2), and a Sharpe far under SPY's
0.80. To beat SPY with t 2.5 it would need about 10 bps net a signal. I also expect the midpoint gross to be below 8.1.

## Data and calls

Historical SIP quotes and trades. Per signal: the quote at T+5 s (1 call), trades from T+6 s until the first fill or T+5 min 6 s (first page 3,000 prints, later pages
10,000, about 1.4 calls), the quote at T+5 min 7 s only when unfilled (0.2-0.3), the exit quote (1). About **9,000 calls**, 2 h 35 min at 58 a minute, roughly
150-300 MB compressed; under 20 MB is kept (the quotes used, and the prints at or below the limit up to the fill).

All trades fit, so there is no planned subset. Sessions are collected in a random order (seed 20261222). **If it isn't complete by 06:20 ET, the
sessions finished by then are the sample**, with SPY and the Sharpe taken over a matching random share of the sessions without trades. No result
is computed before collection stops.

## Checks after collection, before any return was computed (05:33 ET)

All 2,477 signals were collected (7,878 calls). A check of the quotes, not of returns, found seven odd exits:
- **Six without a usable exit quote:** four on 2022-01-24 and one on 2022-03-08 at 11:00 (the quote history has a gap from 10:44, while trades go on), and CVNA on 2022-05-12
  (halted). By rule 6 they earn 0. The effect of pricing them from trades instead is reported as information.
- **AFRM, 2022-02-10, 15:00:** halted after a collapse; the standing quote is 56.70 bid, 300 asked. The bid is real (last trade 56.71) and rule 4 sells there. The midpoint of such
  a quote means nothing, so **one addition:** when an exit's half-spread is above 500 bps, the bid is used as the midpoint. Only this signal is
  affected, only in the midpoint and harsher figures; the net returns of the three variants follow the rules above unchanged. This order wasn't filled, so the
  primary misses a large loss that the other two take. The comparison is therefore also reported without this signal.

## Results (2026-12-22): falsified

All 2,477 signals, 459 sessions with trades out of 1,228. Net bps a signal, unfilled as 0; standard errors and 95% intervals treat a day as one draw.

| | Net bps a signal | SE | 95% interval | Harsher | Sharpe / harsher | Paired t to SPY | Total return | Max drawdown | Trades |
|---|---|---|---|---|---|---|---|---|---|
| **primary**, bid, skip | +0.1 | 4.0 | -7.6 to +7.9 | -4.2 | 0.01 / -0.48 | -1.32 | -0.3% | -9.8% | 2,107 |
| secondary, bid, then cross | -1.2 | 4.6 | -10.1 to +8.0 | -6.4 | -0.12 / -0.62 | -1.53 | -3.5% | -11.1% | 2,471 |
| baseline, market orders | -1.7 | 4.8 | -10.9 to +7.9 | -11.5 | -0.16 / -1.08 | -1.61 | -4.8% | -13.0% | 2,471 |
| information: a touch is a fill | +3.6 | 4.2 | -4.6 to +12.1 | -1.2 | 0.38 / -0.13 | -0.69 | +8.7% | | 2,308 |
| SPY | | | | | 0.80 | | | | |

- **Rules.** Each variant fails 1, 2 and 3 and holds only 4 (enough trades). The random-stock control was therefore not collected.
- **IEX prices did not flatter the result.** Between quote midpoints the signals moved +8.1 bps (SE 4.9), 0.3 bps (SE 0.5) more than the IEX labels of the same signals. My guess that it would be lower was wrong.
- **The cost table was too cheap for these stocks.** A market order's real round trip was 9.8 bps with the fee, against 7.3 charged. The half-spread at the entry was 3.5
  bps at the median and 4.6 on average. The table's 75th percentile describes a random large cap; the model picks volatile ones. So the earlier 0.9 bps net was about -1.7.
- **Adverse selection is the whole story.** 85% of the orders filled, half of them within 17 seconds. The filled signals moved +0.8 bps from midpoint to midpoint (SE 4.7), the
  364 missed ones +50.7 (SE 12.6). A market order would have earned +38.5 on the missed ones and -8.6 on the filled ones. 92% of the total gross came from
  signals whose price left without us.
- **Crossing afterwards doesn't rescue them:** buying the missed ones five minutes later earned -8.5 bps (SE 11.7).
- **Passive against market orders:** +1.8 bps a signal (SE 2.0) for the primary, +0.5 (SE 0.7) for the secondary: no reliable difference. Without the AFRM halt it is +0.6 (SE 1.6) for both.
- **No order type can save this model.** Filled at the midpoint both ways with no fee, which nobody gets, the signals have a Sharpe of 0.75, still below SPY's 0.80. The 8.1 bps are also only
  1.7 standard errors from zero once days are the unit.
- Net by year, primary: +6.6 / +2.0 / +14.4 / +9.8 / -11.6 / +7.5 (2021 to 2026); baseline +2.4 / +0.3 / +18.7 / +10.3 / -16.2 / +9.3. 2025 loses, as before.

### Checked by hand

Six signals drawn at random (three filled, three missed) were fetched again with ascending queries: IBM 2023-01-23, NKE 2022-11-30, CRWV 2025-09-29, ALAB 2025-12-10, BE 2026-04-02, AFRM 2022-02-10.
Quotes, the first qualifying print and the returns agree with the stored ones for the first five. ALAB shows the fill rule at work: 35 prints below the limit,
all off-exchange or odd lots, so no fill. AFRM's entry side and lack of a fill agree; its exit quote was read from the raw quotes separately (the halt above). Every stored quote lies
inside its stock's SIP high-low range of the day, and no counted fill printed at or above its limit.

### What could make this wrong

- *Too pessimistic:* the fill rule. An order first in the queue fills at a touch; that optimistic case is in the table and also fails. Real fills lie in between. The
  exit always pays the spread; a resting exit was not tested.
- *Too optimistic:* our order is assumed to rest on an exchange. A $100 order is usually a fraction of a share, which a broker may hold itself and fill by its own rules; to verify with the
  broker. Market orders fill at the quote in full. One second between quote and live order is quick.
- *Data:* six signals without an exit quote earn 0. Priced from the minute's trades instead, the primary is +0.3 and the baseline -1.5.
- *Noise:* the intervals are about 8-9 bps either way, so a true edge of a few bps can't be excluded, nor can a loss. But by the estimate above the primary needed about 10.
- *Contamination:* the signals were chosen for study because their gross return was positive.

**Reading.** The model's signal is a price already moving. Those who wait get the trades that stopped moving. Closing this line: no more order variants on these signals.
Runs: 20261222-103402-613bab99 (primary), 20261222-103402-6ff51ca3 (secondary), 20261222-103402-bf9ad2f6 (baseline); 60 counted trials.

## Commands

From the main checkout. Only `collect` uses the network.

```
S=docs/research_journal/scripts
python $S/2026-12-22-passive-orders-collect.py plan
python $S/2026-12-22-passive-orders-collect.py collect
python $S/2026-12-22-passive-orders-study.py count
python $S/2026-12-22-passive-orders-study.py run
```
