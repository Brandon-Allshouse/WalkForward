# 2026-12-21: the champion on a cleaned top-100 universe

**Note of 2026-12-23: the 0.43 below is outdated.** The same rules on data corrected since then, with a longer warm-up, give a 15-start book of about **0.59** (deepest fall -44%), still below SPY's 0.85. Cause and table: `2026-12-22-volatility-gate-clean-list`, "Why the champion alone came out at 0.59". The finding that the choice of parameters is mostly noise stands, and is confirmed by it.

**Why.** Building the broad universe showed faults in the existing top-100 one: 33 duplicate symbol-months from renamed
tickers (DD/DWDP, DD/DOW and others), 30 dividends and splits filed under an old ticker and never applied (one a
DuPont split), both share classes of Alphabet and Berkshire, and dead tickers held at their last price forever.

**Plan (written before running).** The champion's exact rules, sweep and walk-forward on `us_broad:large`, at 1x and 2x of
today's flat costs, against the same run on the existing universe over the same dates (stored runs, not repeated if
they exist with the same end). Two runs. This is a correction to a measurement, not a candidate: whatever comes
out, the parameters stay and nothing is promoted. If the Sharpe moves by more than 0.10 either way, the champion's
reference numbers are restated and the cause is looked for. Smaller moves are within the rebalance-phase noise already
documented (journal 2026-12-21-phase-averaged-champion).

**Limits.** The bands also differ in the price floor ($5 against the old rule; the strategy's own $10 filter makes this
nearly irrelevant) and in who takes the freed places, so a difference is not one cause.

**Added after the first pair of runs** (one phase, 10 warm-up sessions: 0.57 at 1x with a -68% drawdown, against the
stored 0.67 and -55%): the years differ in both directions (2021 +34% against -8%, 2026 +46% against +82%) and the two runs
hold different names on different days, which is what a change of rebalance phase or chosen parameters looks like. A
single pair can't tell that from an effect of the data (phases alone span 0.27-0.88). So the comparison is made
as the reference was: the other 14 warm-ups (11-24) at 1x, and the phase-averaged book against the stored book's 0.68,
with a paired test on the daily difference of the two books. The 0.10 rule applies to the books.

## Results

**The signal is the same on both lists** (`scripts/2026-12-21-champion-clean-universe.py`: the 10 biggest losers of
every session 2018-04..2026-06, held from the next open, no phase and no parameter choice, before costs): the picks overlap
96-97%, and the mean return per hold differs by at most 1.5 bps in any of the nine lookback / hold cells.

| lookback, hold | old list: picks / all names (bps) | clean list: picks / all names (bps) |
|---|---|---|
| 1, 3 | 30.1 / 20.3 | 30.4 / 20.4 |
| 3, 3 | 44.0 / 20.3 | 43.1 / 20.4 |
| 5, 3 | 40.4 / 20.3 | 38.9 / 20.4 |
| 3, 5 | 62.8 / 33.2 | 62.9 / 33.4 |

**Limit of this table, found 2026-12-22:** a name that stopped trading during its hold has no return here and drops out of the
mean, which flatters the clean list (Luckin Coffee: about -88% including the settlement loss). So it shows only that
names present on both lists give the same signal, not that the cleaned data costs nothing.

**The 15 start dates at 1x costs** (out of sample 2018-05-02 to 2026-06-18, 2,044 sessions; `wf phases`):

| | old list | clean list | SPY |
|---|---|---|---|
| phase-averaged book: Sharpe | 0.68 | **0.43** | 0.86 |
| CAGR | +16.0% | +8.5% | +15.5% |
| max drawdown | -34.2% | -53.9% | -33.7% |
| mean single phase: Sharpe | 0.59 | 0.37 | |

The daily difference of the two books is -2.6 bps (t -2.22), and 13 of 15 phases are lower. That is more than the 0.10 set in
advance, so **the champion's reference is restated: 0.43 at 1x on the cleaned list.** At 2x only the first phase was run (0.47,
drawdown -72%, against 0.57 for the same phase at 1x).

| warm-up | run | clean | old |
|---|---|---|---|
| 10 | 20261222-043755-760e64ef | 0.57 | 0.67 |
| 11 | 20261222-044309-4eded5e8 | 0.19 | 0.61 |
| 12 | 20261222-044538-9d9ff5b1 | 0.37 | 0.47 |
| 13 | 20261222-044807-ece85e65 | 0.40 | 0.29 |
| 14 | 20261222-045056-bf6e3421 | 0.53 | 0.88 |
| 15 | 20261222-045347-fd663663 | 0.50 | 0.52 |
| 16 | 20261222-045625-a1b94ce3 | 0.63 | 0.49 |
| 17 | 20261222-045858-6fe7cf92 | 0.24 | 0.77 |
| 18 | 20261222-050130-5dc1a4c5 | 0.19 | 0.27 |
| 19 | 20261222-050413-5a6b0454 | 0.39 | 0.78 |
| 20 | 20261222-050645-bd9e887d | 0.22 | 0.61 |
| 21 | 20261222-050919-0a899b71 | 0.34 | 0.71 |
| 22 | 20261222-051150-b90c16e9 | 0.37 | 0.54 |
| 23 | 20261222-051423-41142303 | 0.35 | 0.44 |
| 24 | 20261222-051658-65dfd5d9 | 0.32 | 0.82 |

**Cause: the choice of parameters, not the signal.** Each half-year the walk-forward picks one of nine lookback / hold pairs by its
Sharpe over the past 24 months. Of the 255 choices (17 windows x 15 phases) the two lists agree on 139, and in those the clean
list loses 2.7 points in total (sum of daily returns, averaged over phases). In the 116 where they disagree it loses 51.3, of which
20.5 in the window from 2022-05 and 17.3 in the one from 2020-11. Names that only the clean list has (Luckin Coffee, Nikola,
ViacomCBS, ContextLogic) cost about 7 points over the first nine phases, most of them in windows that also chose differently.

**What follows.**
- A few names more or less flip half of the choices, so the selection step is mostly noise. The old 0.68 came partly from choices
  that happened to work; 0.43 may come partly from choices that happened not to. Neither is a precise estimate. Both are well
  below SPY.
- Fixed parameters, held in staggered thirds, have no such luck in them. Journal 2026-12-22-champion-at-the-close runs exactly that
  on this list. An average over all nine pairs would need its own pre-registration.
- These runs used the endings table from before 2026-12-22: Raytheon's merger cost 30% it should not have (3 of 54,863 trades in
  the first nine phases), Support.com's cost too little (7 trades, 41% booked, about 58% true for the last step). Together
  that is around a point or two of the 15-phase book, against the champion. Not rerun: it would add 2,300 trials for that.
  *Corrected 2026-12-23:* that was too low. It counted only the direct loss, not that corrected data also change which lookback and hold are chosen. The corrected endings and 779 corrected closing prices together moved the windows after the first three by about +28 points of summed daily returns,
  22.6 of them in the window from May 2022. How much is due to the endings alone wasn't separated.
