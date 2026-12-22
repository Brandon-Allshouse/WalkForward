# 2026-12-21: overnight persistence (strong overnight stocks, held only overnight)

**Starting point.** `docs/ideas_backlog.md`, "Time of day": the other leg of the tug of war (Lou, Polk and Skouras, "A tug
of war: overnight versus intraday expected returns", Journal of Financial Economics 2019). Stocks with the strongest
trailing overnight returns keep earning overnight.

**This is not a fresh hypothesis.** The tug-of-war study's check (journal 2026-12-21-tug-of-war, same names, same
sessions, same 21-session signal) already showed, out of sample (2018-05-02..2026-06-18): overnight rank IC about 0.02 with
Newey-West t about 4.2; the 10 strongest names +10.5 bps the next night gross (t 3.18), the 10 weakest +3.7; the 10
strongest -0.2 bps from open to close. The evidence is contaminated: this study cannot confirm the signal, only ask
whether it can be traded. A pass is at most a forward-shadow candidate.

**Expected outcome: failure.** A round trip costs 8 bps at 1x and 16 at 2x. +10.5 bps gross leaves about 2.5 at 1x and
about -5.5 at 2x, so the primary variant is expected to fail rule 2 (and probably rule 1).

## Pre-registration (written before any new real-data statistic or run of this study)

**Strategy** `overnight_persistence` (`walkforward/strategies/overnight_persistence.py`), fixed parameters, no sweep, on
the `intraday_entry` harness (each daily SIP bar as an auction point at the official open and a close point at the
official close; the only minute bars are SPY's clock bar):
- **Signal**, on session t's *auction* point: the sum of the last 21 log overnight returns (adjusted open over the
  previous adjusted close), the last being the night that ended at t's own open. It is the tug-of-war signal, known
  from the morning of t.
- **Decision at t's open, entry at t's close.** The ranking and the share counts use t's open and earlier. The order
  is sent on the auction point and the engine fills it at the names' next bar, the close point: a market-on-close order
  sent about 6.5 hours before the closing auction. The closing price is used only as the fill, never to decide or size.
- **Eligible** (the champion's filters): universe members at t without a corporate action in the last 2 sessions
  (t included), raw price >= $10 (here t's open, the last price known). No trade unless 20 names are eligible.
- **Exit**: sent on t's close point, filled at t+1's opening auction. No position during the day.
- **Primary** (`overnight_persistence/overnight_top10.yaml`): the 10 strongest, 10% of equity each, long only.
- **Secondary, one variant** (`overnight_persistence/overnight_top10_hold.yaml`): the same signal, times and size, but
  positions are kept through the day while they rank well: buy the top 10, keep a held name while it is eligible and in
  the top 20, refill to 10 from the top of the ranking; sales and purchases both at the close (`net_pending_sells: true`, so
  purchases may use that close's sale proceeds). The engine's 5-session holding limit stays: it sells at the open,
  and the name may be bought again at that day's close if it is in the top 10. Reason, fixed in advance: a 21-session sum
  changes slowly, the primary pays a full round trip every night for mostly the same names, and the intraday return
  given up or suffered was about zero for these names (-0.2 bps out of sample, -1.7 over the full window). The keep
  rank of 20 is twice the number held, a round number, not tuned. It carries the market all day, so it is a different
  risk; it cannot rescue the primary.

**Earnings nights: kept.** The signal's evidence includes them, and we have no point-in-time calendar of *scheduled*
reports: the 8-K dataset records filings after the fact, so skipping those nights would use the future. 10 names at 10%
is the only protection. Reported as information: trades held into an earnings reaction (`tradable_session` = the exit
session) against the others.

**Corporate actions.** A name is skipped for 2 sessions from an ex-date, as in the champion. An ex-date on the *next*
session is not filtered (the data has no announcement dates). A dividend that night is credited by the engine and is in the
adjusted returns. On a split morning the engine adjusts the shares and cancels the exit order; the strategy then sells
at that day's close (one day of unplanned exposure). Spin-offs are not price-adjusted: a held one shows as a loss. All
such trades are counted in the results.

**Runs (4 `wf run`s, one at a time)**: each variant at 1x and 2x costs. `start: 2016-05-02`, `end: 2026-06-18` (pinned,
inside the research cutoff), `warmup_sessions: 25`, seed 7, walk-forward 24 / 6 months without a sweep: out of sample
2018-05-02..2026-06-18, 17 test windows. Every window starts and ends on its own: the night after a window's last
session is not traded.

**Falsification (each variant separately).** All four are required for a pass:
1. walk-forward Sharpe at 1x above SPY's (buy and hold, the runner's benchmark) on the same sessions, with paired
   t >= 2 (daily difference to SPY scaled to the strategy's volatility, as in the earlier studies);
2. walk-forward Sharpe at 2x costs positive;
3. the runner's `random_entry` check passes at 1x;
4. the gross excess over the average eligible name has Newey-West (5 lags) t >= 2 out of sample. Primary: the 10
   strongest names' mean close-to-open return minus that of all eligible names, per night. Secondary: the mean
   close-to-close return of the names held minus that of all eligible names, per session (it holds both legs).
   Computed by the independent script, not from the engine.

Rule 4 is close to what was already seen, so passing it is no news. Rule 3 is lenient for the primary: the runner's
random entries hold one bar of the harness's two a day, so about half of them are open-to-close holds, and beating
those partly measures the market's overnight premium. It stays as a rule, and a stricter null is reported next to it.

**Also reported, information only (no verdict).**
- SPY held only overnight on the same sessions (close to next open), gross and at 8 bps a round trip; Sharpe and the
  paired test against it.
- The stricter random null: the same names and sizes on random *nights* (primary).
- Results by calendar year; trades, net and gross bps, hit rate, CAGR, max drawdown, beta; earnings nights and others.

**Independent check** (`docs/research_journal/scripts/2026-12-21-overnight-persistence.py`; read-only, no trials): the
signal, picks and gross returns recomputed from the daily bars with its own code; the engine's picks compared with
the script's; every fill's reference price compared with the official open or close.

**Known caveats, stated now.**
- The top-100 universe wrongly misses about 0.7% of symbol-months (mostly ROKU and X). Not fixed here.
- The fills are the official open and close at 4 bps a side. A real auction order pays no spread but has impact, and the
  names with the strongest overnight returns may cost more than the average at the open.
- The same sessions were used by about 40 earlier studies; the deflated Sharpe counts the registry's trials.
- About 100 large caps, where the published effect should be weakest.

## Results (4 walk-forward runs, 136 trials; nothing rerun)

Out of sample 2018-05-02..2026-06-18, 2,044 sessions, 17 test windows. SPY on the same sessions: Sharpe 0.86 (0.85 at
2x). Deflated Sharpe 0.00 for every run. Bps per trade are weighted by notional. Paired: volatility-matched daily
difference to SPY.

| variant | costs | run id | trades | net bps / trade | gross bps / trade | Sharpe | CAGR | max DD | beta | paired vs SPY bps/day (t) | random entry: P&L vs p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| primary: nights only | 1x | 20261222-025305-115e94df | 20,121 | +2.0 | +10.0 | 0.32 | +4.9% | -62.3% | 0.54 | -5.3 (t -1.41) | $41.0k vs $95.6k: FAIL |
| primary: nights only | 2x | 20261222-025414-e36cf3c7 | 20,121 | -7.2 | +8.8 | -0.47 | -13.8% | -83.6% | 0.54 | -13.1 (t -3.48) | -$73.6k vs -$29.1k: FAIL |
| secondary: kept to rank 20 | 1x | 20261222-025525-0d7e30a4 | 6,789 | +29.4 | +37.4 | 0.61 | +15.9% | -46.0% | 1.09 | -3.3 (t -0.81) | $208k vs $553k: FAIL |
| secondary: kept to rank 20 | 2x | 20261222-025629-480fdac2 | 6,824 | +20.1 | +36.1 | 0.47 | +10.9% | -47.8% | 1.09 | -5.1 (t -1.22) | $117k vs $424k: FAIL |

A secondary trade lasts 1 to 5 sessions, so its bps are not comparable with the primary's one night.

**Gross edge** (`... edge`, own code; mean bps, Newey-West t, 5 lags):

| | 2016-05..2026-06 (2,547 sessions) | out of sample (2,043) |
|---|---|---|
| 10 strongest, next night | +10.4 (3.85) | +10.5 (3.19) |
| all eligible, next night | +5.9 (3.44) | +5.7 (2.73) |
| SPY, next night | +4.0 (2.73) | +3.8 (2.12) |
| **rule 4, primary: 10 strongest minus all eligible** | +4.5 (2.48) | **+4.8 (2.17)** |
| overnight rank IC | +0.021 (4.65) | +0.021 (4.14) |
| kept book, close to close | +7.8 (1.99) | +9.1 (1.91) |
| all eligible, close to close | +6.9 (2.74) | +7.1 (2.32) |
| **rule 4, secondary: kept book minus all eligible** | +0.9 (0.37) | **+2.0 (0.65)** |

**More than half of the 10 names' overnight return is what any eligible stock earned** (5.7 of 10.5 bps). The part due to the
selection, 4.8 bps, is below one 8 bps round trip.

**Against SPY held only overnight** (information): SPY's nights earn 3.8 bps gross, Sharpe 0.77 before costs and -0.85 after
8 bps a round trip. The primary after its costs trails SPY's nights before costs (-4.5 bps a day, t -1.5) and beats
them after the same 8 bps (+11.6, t 3.9); the second comparison only says that both should not be traded nightly at 8 bps.
On the stricter random null (the same names on random nights) the primary is at the 42nd percentile: *which* nights
the signal picks a name adds nothing measurable to holding that name on any night.

**By year** (information; 1x; 2018 from May, 2026 to June):

| | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| primary, return | -9.9% | -6.6% | +42.0% | +23.9% | -33.4% | -15.0% | +16.7% | +7.4% | +40.7% |
| secondary, return | -9.1% | +18.4% | +27.5% | +19.0% | -19.5% | +48.8% | +20.3% | -22.4% | +81.3% |
| SPY, return | -3.6% | +31.1% | +18.5% | +28.5% | -18.1% | +26.1% | +24.8% | +17.7% | +10.0% |
| 10 strongest minus all, bps a night gross | -1.4 | -0.8 | +12.1 | +3.2 | +1.0 | +0.4 | +6.0 | +5.7 | +26.8 |

**Earnings nights** (primary): 262 of 20,121 trades, -43 bps gross each against +10.7 for the others. Skipping them would
have added about 0.7 bps a trade, too little to change a verdict. The same split isn't meaningful for the secondary (its
exits after a report are the names that fell out of the ranking).

**Exploratory (after seeing the results; no verdict).** Rule 4's pass rests on few nights: without the single best night
(2020-06-04, airlines, +1,282 bps) the excess is +4.2 (t 1.97), without the best 5 +2.8 (t 1.18), and outside 2020 and
2026 +2.2 (t 1.03). Dropping the 5 best *and* the 5 worst leaves +4.5 (t 2.23), so the mean is not one outlier, but nor
is it steady: in 4 of the 9 years it is at or below 1 bp.

**Checks that this is not a bug** (`... verify`).
- All 103,902 fills are at the official open or close, 4 bps (8 at 2x) worse to rounding. The primary buys only at the
  close and sells at the open, except 10 split mornings (AAPL and TSLA 2020-08-31, NVDA 2024-06-10, ...) sold at that day's
  close as pre-registered.
- The engine's primary buys match the script's 10 names on 1,894 of 2,043 sessions. On 142 of the other 149 the difference is
  BRK.A: one share costs more than the 10% slot, so that slot stays in cash. 5 are the alphabetically last name dropped
  when the basket rose during the day and the cash ran out (e.g. 2021-02-24, GME), 2 a tie between DINO and HFC.
- The secondary's buys are inside the script's book on 1,892 of 1,918 sessions. The rest start with the same BRK.A
  and DINO/HFC cases and carry over, since the book depends on what is held; they were not traced one by one.
- On the same 20,121 trades the script gives +10.4 bps and the engine's trade P&L +10.1 (unweighted). The gap is dividends,
  which the engine books as cash (in the equity and the Sharpe) and not in a trade's P&L.
- The largest moves are real (GME 2021-02-24 +85% and 2021-02-01 -37%, KODK 2020-08-07, LCID 2021-02-22).

## Verdict

| rule | primary | secondary |
|---|---|---|
| 1. Sharpe above SPY at 1x, paired t >= 2 | **fail** (0.32 vs 0.86, t -1.41) | **fail** (0.61 vs 0.86, t -0.81) |
| 2. Sharpe positive at 2x | **fail** (-0.47) | pass (0.47) |
| 3. random entry beaten at 1x | **fail** | **fail** |
| 4. excess over the average eligible name, t >= 2 | pass (+4.8 bps, t 2.17) | **fail** (+2.0 bps, t 0.65) |

**Both variants falsified.** The overnight persistence exists on these sessions (already seen before this study), but it is
worth about 5 bps a night over the average stock and costs 8 to trade. Holding the names to save the costs keeps
the market's return (beta 1.09), and the selection's part disappears in the day's noise.

**Caveats.**
- The pre-registered ones hold: contaminated evidence, large caps only, 0.7% of symbol-months missing from the universe.
- `random_entry` prices random holds without dividends and draws each trade's day independently, although 10 trades share a
  night; the first is worth about 0.4 bps a trade, the second makes the check harsh. Neither changes a verdict.
- DINO and HFC are the same company (a 2022 ticker change) and are both in the universe in July 2018. Not fixed here.
- The registry's `git_commit` for these runs is the main checkout's HEAD; the code ran from the uncommitted worktree.

## Decisions

- No candidate, no shadow. `overnight_persistence` stays (small, tested) for the planned mid and small-cap universe.
- Not worth another variant on this universe: the gross excess is under one round trip. It would matter only at a measured
  cost below about 4 bps a round trip, or as a tie-breaker in a strategy that buys at the close anyway. Either needs its own
  pre-registration, on new data.
- Reporting note for studies that resize positions: weight a trade's bps by notional. The engine splits a position
  into small lots when it trims a winner, and the unweighted mean showed +139 bps gross a trade for the secondary.
