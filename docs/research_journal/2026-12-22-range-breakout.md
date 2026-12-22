# 2026-12-22: first close above a one-year range in mid caps, held six sessions

**Question.** Does a stock that closes above its past year's range for the first time beat the others over the next
week, after costs?

## Pre-registration (written 2026-12-22 00:41, before any return, signal or backtest of this rule was looked at)

**Known when this was written:** the same as in journal 2026-12-22-short-term-momentum, registered at the same time.
How often the event happens in these stocks was not counted either.

**Hypothesis.** Huddart, Lang and Yetman ("Volume and Price Patterns Around a Stock's 52-Week Highs and Lows",
Management Science, 2009, weekly data): when a price leaves its past trading range, volume jumps, more so the longer
ago the old extreme was, and the returns that follow are positive. George and Hwang (Journal of Finance, 2004)
explain it by anchoring: investors hesitate to pay more than the old high, so good news is priced in slowly. Papers
cited from memory, not re-read.

**Not a repeat.** The opening-range breakout (`orb`) trades a 15-minute range within the day, and gap-and-go an
opening gap. Neither uses the yearly high.

**Strategy** `range_breakout`, fixed parameters, no sweep:
- eligible: as in the short-term momentum study (`us_broad:mid`, no corporate action in 2 sessions, raw close >=
  $10, 252 sessions of uninterrupted history);
- event: the close is above the highest close of the 231 sessions that ended 21 sessions ago, and none of the 20
  closes since then was. So the range is a year old and today is the first close outside it;
- at most 5 a session; if there are more, those with the highest volume today over the mean of the 49 sessions
  before (Gervais, Kaniel and Mingelgrin, Journal of Finance, 2001);
- bought at the next session's close, sold six closes later, 1/30 of equity each, not resized, dead tickers settled.
  Fewer events leave cash.

**Departures from the papers, fixed now.** Closing prices adjusted for dividends too, so the old high is slightly
lower than the one on a screen. A quiet month instead of the paper's own definition of the past range. The first
session after the event is given up to fill at a close.

**Start-date luck:** a sixth of the slots opens every session.

**Run.** Primary and only: `range_breakout_mid` at 1x, and `_2x` for rule 2. Folder, costs and dates as in the
short-term momentum study.

**Pass (all required), out of sample:** rules 1 to 5 of journal 2026-12-22-short-term-momentum, with **t >= 2.5 in
rule 1**, because it is the second of two tries on the same stocks and horizon, and with 370 days before the entry
in rule 5a (a missed split anywhere in the year can make a false high). It cannot rescue the other study, nor the
other way round.

**Expected outcome: failure is more likely than not.** The published effect is small and partly from smaller stocks,
its data end before 2010, and the event is widely watched. In quiet or falling markets the book is mostly cash, so
the strategy's Sharpe rests on fewer days than the calendar suggests, and events cluster in rallies: the power is no
better than in the other study (the paired test needs a Sharpe about 0.55 to 0.8 above SPY's for t = 2.5, at a
correlation of 0.6 to 0.8). A miss means "not shown".

**Reported as information:** as in the other study, plus the number of events a session, average exposure, and the
return on invested capital.

**Known impurities.** Takeover bids are typical first closes above the range on record volume, and earn almost
nothing afterwards. Trades in both studies overlap; their correlation is reported and the two are not counted as
independent evidence.

**With $1,000:** as in the other study: $33 a name, so only with fractional orders.

**Not done:** no other range, quiet period, hold or band, no breakdowns below the range. A different version is a
new study.

## Results (2026-12-22)

**Falsified.** Rules 1 to 4 fail. Buying the first close above a year-old range did no better than buying any eligible mid cap.

| | Sharpe 1x / 2x | Total return 1x / 2x | Max drawdown 1x | Paired t 1x | `random_entry` | Trades | Gross / cost, bps a trade |
|---|---|---|---|---|---|---|---|
| strategy | -0.17 / -0.44 | -11.8% / -24.9% | -22.8% | -2.85 | FAIL | 3,741 | -0.2 / 12.7 |
| SPY | 0.86 | +221.0% | -33.7% | | | | |

- **Rule 3:** the picks earned 9.2 bps a hold gross, more than 19.6% of the random books (median 17.2, 95th percentile 31.9).
- **Rule 4:** -15.5 bps a hold against the average eligible name, Newey-West t -1.23 (95% interval about -40 to +9; full
  period -11.7, t -1.07; 3,944 picks out of sample).
- **Rule 5** changes nothing: Sharpe -0.21 without the 8 trades that touch a split-like move; no position had an unexplained ending.
- **Information.** Picks on 1,472 of 2,036 sessions, 1.9 a session on average, 36% invested, beta 0.18, correlation with SPY 0.47. Net return
  on the money invested: -12.9 bps a hold. By year from 2018, %: -7.0 / 1.1 / 6.2 / 5.5 / -13.5 / -4.6 / -1.0 / -1.5 / 4.0
  (2018 from May, 2026 to June). Lost 14,625 in all; the best 10 trades made 11,519, the 13 `delisted` exits 100.
  37% of the picks had an earnings filing in the 32 days before. Correlation with `short_term_momentum_mid`: 0.54, so
  the two failures are not independent evidence.
- **Reading.** Whatever the event was worth before 2010, it was not visible in liquid mid caps in 2018-2026, even without costs.
  Runs: 20261222-073925-532dd12a, 20261222-074325-29f42fe3 (2x).
