# 2026-12-22: short-term momentum in mid caps, held six sessions

**Question.** Everything tried so far on stocks holds at most five sessions, and the ones that rank on past returns
buy losers. Published work says last month's *winners* keep going when they trade heavily. Is that there in mid caps
over one week, after what they cost to trade?

## Pre-registration (written 2026-12-22 00:41, before any return, signal or backtest of this rule was looked at)

**Known when this was written.** The registry's results in the top 100: the biggest 3-session losers beat the
average name by about 22 bps over three sessions, a trailing overnight-return ranking persists only weakly, and
every long-only stock basket had a beta near 1.1. Two studies on the same mid caps are registered, but no result was
seen. As everyone does, we know how 2016-2026 went: a few very large companies led, and mid caps lagged SPY. The
papers are cited from memory, not re-read.

**Hypothesis.** Medhat and Schmeling ("Short-term Momentum", Review of Financial Studies, 2022): sorted on last
month's return and share turnover, high-turnover winners continue and low-turnover winners reverse, and the
continuation is strongest among the largest, most liquid stocks. Why it could persist: heavy trading marks news that
investors disagree on and underreact to, while a move on little volume is mostly liquidity pressure that reverts.

**Not a repeat.** Volume-conditioned reversal (journal 2026-12-21-volume-reversal) dropped heavy-volume *losers*
from a 3-session reversal. This buys winners, on a month's return.

**Strategy** `short_term_momentum`, fixed parameters, no sweep:
- eligible: member of `us_broad:mid` (ranks 101-500 by dollar volume), no corporate action in the last 2 sessions,
  raw close >= $10, 252 sessions of uninterrupted history;
- winners: the top fifth by 21-session return (adjusted closes, no skipped days, as in the paper);
- of these, the 5 with the highest turnover, measured as mean volume over the last 21 sessions divided by the mean
  over the last 252;
- bought at the next session's close, sold six closes later, 1/30 of equity each, not resized. A name in the book is
  not picked again before its sale. Dead tickers are settled with their loss.

**Departures from the paper, fixed now.** (1) The data has no shares outstanding, so turnover is relative to the
stock's own year. That keeps "trades unusually heavily now" and loses "always trades heavily". A failure is
therefore not a clean refutation of the paper. (2) Six sessions instead of a month: seven is the longest hold
allowed here, and the engine sells at that age in the opening auction, so six is the longest that ends at a close.
The signal pays its costs about 42 times a year instead of 12. (3) Long side only; the published numbers are
long-short.

**Start-date luck** is removed by the six overlapping tranches: a sixth of the book is new every session.

**Run.** Primary and only: `short_term_momentum_mid` at 1x, and `_2x` for rule 2. `configs/strategies/week_hold/`,
costs from `configs/costs/us_stocks.yaml` (built by the rules of journal 2026-12-21-small-cap-reversal). 2017-01-03
(the first session with a year of history) to 2026-06-18, tests of 6 months from 2018-05-03. The 16-month training
windows choose nothing.

**Pass (all required), out of sample:**
1. Sharpe at 1x above SPY's (total return) on the same sessions with paired t >= 2: daily difference, SPY scaled to
   the strategy's volatility;
2. Sharpe at 2x costs positive;
3. random controls: the runner's `random_entry` check passes at 1x (same names and holds, random dates), and the
   picks' mean gross return beats 95% of 1,000 random books that draw as many names from the same session's eligible
   ones and hold them the same six sessions;
4. gross return of the picks minus the average eligible name's over the same sessions: Newey-West (10 lags) t >= 2;
5. data: rules 1 and 2 still hold (a) without trades that touch a split-like unexplained move in the 35 days before
   the entry or during the hold (a missed reverse split looks like a winner), and (b) with unexplained endings
   losing 60% instead of 30%.

Rules 3 (second part) and 4: `scripts/2026-12-22-week-hold.py`, which does not use the strategy's code. A pass is a
candidate for forward testing, and only once the owner raises the five-session trading limit.

**Expected outcome: failure is more likely than not.** Eight years are few. With a correlation to SPY of 0.6 to 0.8
the paired test reaches t = 2 only at a Sharpe about 0.45 to 0.65 above SPY's, and has an 80% chance to do so only
if the true gap is 0.6 to 0.9: a true Sharpe near 1.5 or more, since SPY's was 0.86. Rule 4 is sharper: at 12% a
year of tracking error it needs 8% a year over the average name (12% for an 80% chance), about 28 bps a hold. The
long side of the published effect was perhaps that large before costs and before publication. The cost table charges
12 bps a round trip on names trading $100M a day or more and 18 from $50M, before impact: 5-8% a year. So a miss
means "not shown", not "shown to be absent"; the estimate and its interval are reported either way.

**Reported as information:** maximum drawdown and SPY's, beta, result by year, exposure, cost a trade, share of
profit from the best 10 trades and from `delisted` exits, share of picks with an earnings filing in the formation
month, and the correlation with `range_breakout_mid`.

**Known impurities.** Takeover targets jump on heavy volume and then stand still at the deal price; they qualify and
are not filtered out. Each half-year window starts from cash and is invested from its first close.

**With $1,000:** 30 names at about $33 each. Not possible in whole shares; it needs fractional orders sent shortly
before the close, because brokers often don't take fractions in the closing auction (to be checked before any
trading).

**Not done:** no other windows, fractions, holds or bands. A different version is a new study.

## Results (2026-12-22)

**Falsified.** Rules 1 to 4 fail. The picks did worse than the average mid cap they were chosen from, before any cost.

| | Sharpe 1x / 2x | Total return 1x / 2x | Max drawdown 1x | Paired t 1x | `random_entry` | Trades | Gross / cost, bps a trade |
|---|---|---|---|---|---|---|---|
| strategy | 0.05 / -0.14 | -17.8% / -45.7% | -58.7% | -2.84 | FAIL | 9,694 | 3.7 / 13.0 |
| SPY | 0.86 | +221.0% | -33.7% | | | | |

- **Rule 3:** the picks earned 17.1 bps a hold gross; random books from the same eligible names had a median of 31.0 and a 95th
  percentile of 40.2. The picks beat 0.7% of them.
- **Rule 4:** -14.2 bps a hold against the average eligible name, Newey-West t -1.13 (95% interval about -39 to +10; full
  period -13.7, t -1.25; 10,170 picks out of sample). The point estimate has the wrong sign, and the interval excludes the
  28 bps that would have been visible.
- **Rule 5** changes nothing: Sharpe 0.04 without the 80 trades that touch a split-like move, 0.04 with unexplained endings losing 60%
  (two positions).
- **Information.** Beta 0.96, correlation with SPY 0.67, 93% invested on average. By year from 2018, %: -19.1 / 3.2 / 8.7 / 8.7 / -27.3 /
  30.3 / -3.4 / -10.2 / 1.4 (2018 from May, 2026 to June); better than SPY only in 2023. Lost 25,842 in all; the best
  10 trades made 41,455, and the 15 `delisted` exits lost 4,139. 44% of the picks had an earnings filing in the
  32 days before. Correlation of daily returns with `range_breakout_mid`: 0.54.
- **Reading.** Heavily traded recent winners in mid caps did not continue over the next six sessions in 2018-2026. That isn't
  a refutation of the paper (turnover relative to the stock's own year, a week instead of a month, long side only). The
  negative excess is not significant and was not predicted, so it is no case for trading the opposite.
  Runs: 20261222-063506-b9bb5588, 20261222-073558-cc91a542 (2x).
  *Added 2026-12-23:* both booked a 30% loss on one stock that only changed its ticker after a spin-off: 1 to 3% of equity once, at most about 0.01 of Sharpe. The verdict stays.
  *Added 2026-12-24:* a known engine error touches both runs: after a stock dividend a fraction of a share was never sold, so one stock couldn't be bought again for the last 54 sessions of a test window. The effect on returns was not measured. The verdict stays, as far as can be judged; the runs aren't repeated, because that would add trials for a failed idea.
