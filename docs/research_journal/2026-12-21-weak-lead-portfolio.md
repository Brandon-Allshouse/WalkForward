# 2026-12-21: a portfolio of the weak leads at equal-risk weights

**Starting point.** Last row of the roadmap's "Next: cheap tests": the vol-gated reversal, market-relative gaps, the
30-minute model and the overnight strategy, combined at fixed equal-risk weights. Each alone is below SPY; several
weak but uncorrelated edges could add up to a better Sharpe than any of them.

## Pre-registration (written before any combined, correlation or common-window statistic was computed)

**What was already known when this was written.** Each component's own journal numbers (below); the coverage, costs
and session dates of the stored runs; and that the 30-minute model traded on only 23 of its 1,228 sessions (none
between 2022-11 and 2025-04). No return of two components had been put side by side.

**Kind of result.** An analysis of stored walk-forward daily returns, not an engine run: there is no strategy here that
trades the four together. A pass is a lead, not a tradable result.

**Components** (the roadmap's list; the run is the one each journal reports, not the best-looking variant):

| sleeve | config | 1x run | 2x run | journal Sharpe 1x / 2x |
|---|---|---|---|---|
| reversal | `xs_reversal_long_volrank80_half` | 20261219-001523-1922d663 | 20261219-002431-f8d83256 | 0.86 / 0.90 |
| gaps | `gap_go_rel_market` | 20261218-182312-103a2839 | new `wf run`, `portfolio/gap_go_rel_market_2x.yaml` | 0.56 / 0.25 (2x from trades) |
| model | `ridge_30m_lean` | model run 20261218-023009-fd0478b1, column 1.0 | same run, column 2.0 | 0.34 / 0.24 |
| overnight | `overnight_index` | 20261215-181518-e9548e43 | new `wf run`, `portfolio/overnight_2x.yaml` | -0.56 / not run |

- Verified in the stored configs: half-spread 4 bps a side at 1x, multiplier 2.0 in the reversal's 2x run; the model's
  8 bps round trip at 1x, 16 at 2x on the same trades. Ends: reversal and gaps 2026-06-18, model 2026-06-16, overnight
  2026-06-15; all inside the research cutoff.
- The reversal is the `volrank80_half` form because that is what its journal named the best forward candidate and it
  never switches off. That choice was made on these same years.
- The overnight sleeve is the index-ETF strategy, **not** the untested overnight-persistence idea in the backlog. Its
  net Sharpe is negative; it is on the roadmap's list for its gross edge, so it stays in the primary.
- The two new runs are the 1x configs with `costs.multiplier: 2.0` and `end` pinned to the 1x run's end. Like the
  reversal's 2x run they choose parameters again at the higher cost.

**Sessions.** Common sessions are 2021-08-24 (first test session of the gaps) to 2026-06-15 (last of the overnight
run), on the reversal run's session list. The first 60 only feed the first volatility estimate; **everything reported
is on the sessions after them**, components and SPY included. SPY is the reversal run's benchmark column at the same
cost level (buy and hold, official daily closes). A session where a sleeve has no trade counts as a 0 return (it is in
cash); so does one missing from a sleeve's run. One is known: 2025-03-10 in the gaps run, whose IEX clock has no bars;
that strategy is flat every night, so nothing is hidden.

**Weights (primary).** Each sleeve is a fully funded sub-account; its idle cash stays idle and earns nothing.
- Set at the open of the first reported session and of the first session of each later month, from returns up to the
  session before: `s_i` = standard deviation of sleeve i's daily returns over the last 252 common sessions (at least 60).
- **Floor:** `s_i` is raised to the median of the four `s_i`. A sleeve that is nearly always in cash (the model) has a
  volatility near or at zero, and plain inverse volatility would give it almost all the capital. With the floor it gets
  no more than a typical sleeve. The price: it then contributes less risk than the others, so "equal risk" holds only
  for the sleeves at or above the median.
- `w_i` proportional to `1 / s_i`, summing to 1. Between resets the weights drift with the sleeves' returns.
- **No leverage:** every sleeve's gross is at most 1, the weights sum to 1, so the book's gross is at most 1 and
  usually far lower. The book is not scaled up to SPY's volatility; the paired test does that arithmetically.
- **Rebalancing cost:** at each reset, `sum |new weight - drifted weight|` x 4 bps (8 at 2x). It is overstated: only the
  reversal holds positions through the day and night, the others re-enter from cash.

The 2x book computes its weights from the 2x returns.

**Secondary (one).** The same rules without the overnight sleeve (three sleeves, median of three). Its negative net
Sharpe was known beforehand, so this is picked with hindsight; it asks whether the idea fails only because of
that sleeve. **It cannot rescue the primary.** No other weights, floors, windows or component sets are tried.

**Statistics.** For each sleeve, the book and SPY: Sharpe (252, zero risk-free rate), CAGR, max drawdown, volatility,
beta and correlation to SPY; the sleeves' correlation matrix; mean weights.
- **Primary test (vol-matched):** `r_book - k r_SPY`, `k = sd(r_book) / sd(r_SPY)`; its mean is positive exactly when
  the book's Sharpe is above SPY's. Mean bps a day, naive t, P(mean <= 0) from a 10-day circular block bootstrap
  (4,000 samples, seed 0), as in 2026-12-21-reversal-overlay.
- Also the raw difference `r_book - r_SPY`, same statistics.
- **Is it only lower market exposure?** The intercept of the book on SPY (Newey-West t, 5 lags). Lower exposure alone
  can cut the drawdown but leaves the Sharpe and this intercept unchanged. If the drawdown improves while the primary
  test fails, the benefit is lower exposure and will be called that.
- **Does combining help?** The book's Sharpe against its best single sleeve's (a diagnostic; the best is known only
  afterwards).

**Falsification.** Falsified if **either**:
1. at 1x, the book's Sharpe is not above SPY's on the same sessions, or the primary paired t is below 2;
2. at 2x, the book's Sharpe is not above SPY's.

**Selection bias, stated now.** The leads were chosen because they looked good on these same sessions, out of about 40
studies. A pass is therefore biased upward and is at most a forward-shadow candidate. A failure is the stronger
finding, because the bias works against it.

**Trial count.** The two 2x walk-forwards go into the registry through `wf run` and count as usual. The two books are
not registered (the registry holds engine and model runs); they are two more looks at the data and are disclosed here.
If the primary passes, its deflated Sharpe is reported with the registry's count plus 2.

**Expectation.** It fails. The reversal is mostly market beta, the model hardly trades, and the overnight sleeve loses
after costs.

## Results

**New runs (2x costs, `wf run`).** Gaps 20261222-023900-bcf7124b: Sharpe 0.28, 694 trades (the 2x figure derived from
trades in its journal was 0.25). Overnight 20261222-022630-56f9486d: Sharpe -2.11, 8,420 trades, -60.7%. Over its own full
period every stored run reproduces its journal's Sharpe (reversal 0.86 / 0.90, gaps 0.56, model 0.34 / 0.24, overnight -0.56).

Reported sessions 2021-11-17..2026-06-15 (1,147). "Vol-matched" is the primary test; the intercept is on SPY.

| 1x costs | Sharpe | CAGR | max DD | vol | beta | corr | vol-matched bps/day (t, P) | raw bps/day (t, P) | intercept bps/day (t) |
|---|---|---|---|---|---|---|---|---|---|
| SPY | 0.76 | +12.5% | -24.4% | 17.6% | 1.00 | 1.00 | | | |
| reversal | 0.79 | +19.6% | -30.6% | 27.2% | 0.98 | 0.63 | +0.38 (0.09, 0.48) | +3.27 (0.83, 0.21) | +3.40 (0.87) |
| gaps | 0.47 | +1.9% | -6.0% | 4.2% | 0.04 | 0.17 | -0.48 (-0.47, 0.68) | -4.49 (-1.39, 0.94) | +0.57 (0.73) |
| model | 0.35 | +0.6% | -2.7% | 1.8% | 0.01 | 0.08 | -0.28 (-0.64, 0.75) | -5.04 (-1.55, 0.96) | +0.20 (0.61) |
| overnight | -1.02 | -4.6% | -22.2% | 4.5% | 0.14 | 0.55 | -3.18 (-4.00, 1.00) | -7.10 (-2.46, 1.00) | -2.57 (-4.14) |
| **book, primary** | **0.16** | +0.4% | -6.5% | 2.9% | 0.11 | 0.67 | **-0.69 (-1.57, 0.95)** | -5.10 (-1.74, 0.98) | -0.40 (-1.07) |
| book without overnight (secondary) | 0.84 | +2.6% | -4.7% | 3.2% | 0.09 | 0.51 | +0.10 (0.18, 0.43) | -4.22 (-1.40, 0.94) | +0.57 (1.15) |

| 2x costs | Sharpe | CAGR | max DD | vol | beta | corr | vol-matched bps/day (t, P) | raw bps/day (t, P) | intercept bps/day (t) |
|---|---|---|---|---|---|---|---|---|---|
| SPY | 0.76 | +12.5% | -24.5% | 17.6% | 1.00 | 1.00 | | | |
| reversal | 0.77 | +18.8% | -31.8% | 27.3% | 0.98 | 0.63 | +0.12 (0.03, 0.50) | +3.03 (0.77, 0.23) | +3.12 (0.78) |
| gaps | 0.19 | +0.7% | -6.6% | 4.2% | 0.04 | 0.17 | -0.94 (-0.94, 0.83) | -4.96 (-1.54, 0.96) | +0.10 (0.13) |
| model | 0.25 | +0.4% | -3.0% | 1.7% | 0.01 | 0.07 | -0.35 (-0.80, 0.80) | -5.11 (-1.56, 0.96) | +0.13 (0.41) |
| overnight | -2.76 | -11.8% | -44.4% | 4.5% | 0.14 | 0.55 | -6.29 (-7.91, 1.00) | -10.21 (-3.53, 1.00) | -5.69 (-9.18) |
| **book, primary** | **-0.85** | -2.5% | -14.4% | 2.9% | 0.11 | 0.67 | **-1.83 (-4.22, 1.00)** | -6.24 (-2.12, 0.99) | -1.54 (-4.13) |
| book without overnight (secondary) | 0.60 | +1.9% | -5.4% | 3.1% | 0.09 | 0.51 | -0.19 (-0.33, 0.63) | -4.53 (-1.50, 0.95) | +0.27 (0.55) |

Correlations of daily returns at 1x (2x is within 0.02):

| | reversal | gaps | model | overnight | SPY |
|---|---|---|---|---|---|
| reversal | 1.00 | 0.17 | 0.04 | 0.36 | 0.63 |
| gaps | 0.17 | 1.00 | 0.08 | 0.03 | 0.17 |
| model | 0.04 | 0.08 | 1.00 | -0.04 | 0.08 |
| overnight | 0.36 | 0.03 | -0.04 | 1.00 | 0.55 |

Mean weights at 1x (reversal / gaps / model / overnight): 5 / 32 / 33 / 31%; without overnight 7 / 46 / 46%. 56 resets;
moving capital between sleeves cost 0.08% of the book in total (0.17% at 2x).

**Checks.** A second implementation written before the results were seen (raw equity files, monthly compounding
instead of a daily loop) gives the same Sharpes and paired t for SPY and both books at both costs. Rewriting all returns
after session 600 leaves the book's earlier returns unchanged (no lookahead in the weights). The model's daily returns
equal its trade list, and its 2x column is the same trades less 8 bps.

## Verdict

**Falsified by both rules.** At 1x the book's Sharpe is 0.16 against SPY's 0.76 (paired t -1.57); at 2x it is -0.85.

- **The premise is half right.** The sleeves are only weakly correlated (-0.04 to 0.36), so combining does diversify. But
  diversification can't fix a sleeve that loses money: the overnight sleeve gets 31% of the capital and loses 2.6 bps a
  day beyond its market exposure (t -4.1), all of it costs.
- **The secondary fails the same bar.** Without the overnight sleeve the Sharpe is 0.84, a little above SPY's and above the
  best single sleeve's (0.79), but the paired t is 0.18, and at 2x it drops to 0.60. That is with a sleeve removed in
  hindsight and leads picked on these same years.
- **The small drawdown is low exposure, not skill.** Beta is 0.11 and volatility 2.9%, a sixth of SPY's; the intercept on
  SPY is negative for the primary and not significant for the secondary (t 1.15). The primary returns 0.4% a year, the
  secondary 2.6%, against SPY's 12.5%, and this account can't lever them up.

**Caveats.**
- 1,147 sessions is short: at this length only a Sharpe gap of roughly 1 would reach t 2. The secondary is "no evidence", not
  proof of no edge.
- The reversal is one rebalance phase, and phase alone moves its Sharpe by several tenths (journal
  2026-12-21-phase-averaged-champion). It is only 5-7% of the capital here.
- The model sleeve holds a third of the capital but traded on 23 of its 1,228 sessions; its Sharpe rests on a few days.
- The zero risk-free rate hurts a mostly-cash book against SPY. *Exploratory, not pre-registered:* assuming idle cash earned
  3.5% a year (an assumed round number, not data), the 1x vol-matched difference would rise by about 0.2 bps a day, to
  roughly -0.5 for the primary and +0.3 (t about 0.6) for the secondary. The verdict does not change.
- The registry's `git_commit` for the two new runs is the main checkout's; the configs were uncommitted in a worktree.

## Decisions

- No candidate, no shadow. Do not add the index-ETF overnight strategy to anything at 4 bps a side.
- The low correlations are worth remembering: a book like this becomes interesting once some sleeve has a real edge after
  costs. Three sleeves near zero do not make one.
  Added 2026-12-31: month end, New Year and opening gaps in one account were refused by arithmetic, without a run
  ([figures](../own_ideas_long_holds.md#can-several-small-gains-together-beat-spy)).
- Registry: 22,979 rows in `trials` (22,711 before; gaps 200, overnight 68), 22,960 of them counted. The two books are two
  further looks that the registry does not hold.
