# 2026-12-21: post-earnings drift in mid and small caps, traded at the close

**Question.** In the top 100, buying after a strong earnings day earned +38 bps a trade net but no more than random holds
of the same stocks (journal 2026-12-21-earnings-drift). The drift is documented to survive mainly in smaller, less
followed companies. Is it there, after what those stocks cost to trade?

## Pre-registration (written before any return, signal or backtest was looked at on these stocks)

**Known when this was written:** the top-100 study, the interim quote measurements (large caps' opening spread is
several times the later one), and the *counts* of earnings filings. No return statistic on `us_broad:mid` or `small`.

**Expected outcome: failure is more likely than not.** The surprise is measured by the price reaction, not against
analysts' estimates; the first day after the reaction is given up; and published drift has shrunk.

**Strategy** `earnings_drift_moc`: the events, signal and sizing of the top-100 study, untouched. First 8-K with Item 2.02
per ticker and quarter, intraday filings excluded; reaction session `T` close to close, net of SPY, at least +3%; member
of the band on `T`; raw close >= $10; 10% of equity a name, at most 10 names, largest reaction first; long only. Two
things differ, both for costs: orders fill at the **close** of `T+1`, and the hold is **4** sessions, close to close (5
would end in the engine's forced sale at the open). No sweep.

| Run | Band |
|---|---|
| **`earnings_drift_mid_close` (primary)** | mid: ranks 101-500 |
| `earnings_drift_small_close` | small: ranks 501-1500 |

Each at 1x and 2x costs (4 `wf run`s, `configs/strategies/small_cap_earnings/`), 2016-05-02 to 2026-06-18, walk-forward
24 / 6 months, so out of sample from 2018-05-02. Costs: `configs/costs/us_stocks.yaml` by the rules of journal
2026-12-21-small-cap-reversal, not changed after the first run of either study.

**Data gate, checked before the first run:** at least 90% of the delisted members of a band have a mapped company, and in
2018-2025 the share of delisted members with a filing is within 10 points of the live members'. A band that misses it is not
run until it does. Otherwise the test would again be on survivors.

**Pass, per run (all required):**
1. walk-forward Sharpe at 1x above SPY's on the same sessions with paired t >= 2 (daily difference, SPY scaled to the
   strategy's volatility); t >= 2.5 for the small band, the second of two tries;
2. walk-forward Sharpe at 2x costs positive;
3. the runner's `random_entry` check passes at 1x (same names, sizes and holding times at random dates);
4. gross return of the picks from the close of `T+1` over 4 sessions, minus the average eligible band member's over the
   same sessions: positive with t >= 2, errors clustered by session;
5. data robustness: rules 1 and 2 still hold with every trade that touches a split-like unexplained move removed, and
   with unexplained endings losing 60% instead of 30%.

The small band cannot rescue the primary. A pass is a candidate for forward paper testing, never for real money.

**Reported as information:** trades and net bps a trade, exposure, beta, result by year, share of profit from the best
10 trades, results by filing time (before the open or after the close), average cost a trade.

**Not done:** no other thresholds, holds, slots or price floors, no short side. A different version is a new study.

**Added 2026-12-21 23:59, still before any mid or small number:** the rule 4 script
(`scripts/2026-12-21-small-cap-earnings-drift.py excess`) was tried on `us_broad:large`, whose drift was already studied, with
the corrected filings. Out of sample 744 events at +3% or more earned 9.6 bps over four sessions more than the average
eligible name (t 0.52), before costs: nothing there, as in the earlier study. Nothing above was changed after it.

**Clarified 2026-12-22 00:22, before any mid or small number:** rule 4 is judged on the out-of-sample sessions, and its "picks"
are all eligible events at +3% or more, not only the up to 10 the book has room for. A sale is now of the position as it is
at the order, so a split between decision and sale is sold whole.

**Data gate, checked 2026-12-22 00:01 (counts only): met by both bands.** Delisted members with a mapped company: mid 422 of
423, small 1,205 of 1,207. Member-years 2018-2025 with an Item 2.02 filing, delisted against live: mid 88.4% / 88.7%, small
85.2% / 84.2%. The rest are mostly foreign companies that report on 6-K.

## Results (2026-12-22)

**Falsified in both bands.** The primary fails rules 1 to 4. SPY's Sharpe on the same sessions is 0.85.

| Run | Sharpe 1x / 2x | Total return 1x / 2x | Max drawdown 1x | Paired t 1x | `random_entry` | Trades | Gross / cost / net, bps a trade |
|---|---|---|---|---|---|---|---|
| **mid (primary)** | 0.16 / -0.05 | +10.6% / -13.1% | -30.1% | -2.00 | FAIL | 1,804 | 19.4 / 13.2 / 6.2 |
| small | -0.02 / -0.43 | -13.4% / -50.7% | -49.7% | -2.60 | FAIL | 2,452 | 17.4 / 22.6 / -5.2 |

- **Rule 4:** out of sample the events at +3% or more did no better than the average eligible name over four sessions: mid -0.6 bps
  (t -0.06, 2,901 events), small +9.6 bps (t 1.42, 7,406 events). The small band's number is the only one leaning the right way. It is under half
  of its round trip and not significant.
- **Rule 5** changes nothing (one position ended with its ticker, two trades touch a split-like move).
- Beta 0.38 and 0.49, about a third and a half invested. The best 10 trades (38,432) are more than the whole profit of the primary (13,750).
  Its profit is from 2018 and 2020-2021; every year from 2022 lost.
- **Reading.** With the filings of dead companies included and measured costs, nothing is left to trade one day after the reaction,
  held four sessions. Not tested, and each a new study if ever: analysts' estimates as the surprise, or longer holds.
  Runs: 20261222-054742-58d7684b, -055057-9eaeb145 (2x), -060623-0f2a7584, -061231-6ec3c1db (2x).
