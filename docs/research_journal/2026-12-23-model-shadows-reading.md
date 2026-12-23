# 2026-12-23: do the two model shadows still rank stocks? One reading, on 2028-01-10

**Waiting until 2028, not run.** The ranking quality of both shadows has been shown every evening since they started (2026-12-17 and 2026-12-18). Anyone could later pick a flattering moment. This entry fixes one reading for each model. No live figure was looked up to write it.

**Question.** Does each model, exactly as it runs today, still rank stocks better than chance on days that come after this entry?

| Shadow | Version, fixed | Predicts | Research figure |
|---|---|---|---|
| `ridge_15m_lean_shadow` | `ridge_15m_lean-20261221-010552-15cc7844` | 15 minutes | +0.0192 (t 15.5) |
| `ridge_30m_lean_shadow` | `ridge_30m_lean-20261221-012334-2b7b429c` | 30 minutes | +0.0118 (t 7.6) |

The research figures cover 1,228 sessions, 1,227 with a value ([scaled-exit-label](2026-12-20-scaled-exit-label.md), [cost-edge](2026-12-17-cost-edge.md)).

## Which sessions count

- **Start:** 2026-12-24, the second session that opens after this entry's commit. Nothing earlier counts, though the file holds it.
- **Length:** 252 sessions of the exchange calendar, expected to end on 2027-12-27. A missed session uses up its place. No extension, no early stop.
- **One look: 2028-01-10,** or the first weekday after it on which it can run. The nightly job rewrites the last six sessions; by then all rows are final. A late look uses the same sessions.

## The figure

1. *Rows:* `data/live/models/<shadow>/predictions.parquet`, columns `pred` and `label`. A row without either is dropped, never filled in.
2. *Stocks:* every row the job wrote: the month's 100 stocks plus the 15 core funds, about 115 a bar, as in research.
3. *Bars:* every 15 minutes from 09:45 ET, as long as the 15 or 30 minutes end by the close: 25 bars a day for the first model, 24 for the second. On half-days 13 and 12.
4. *Calculation, in exactly this order,* which the reading script must follow:
   1. Keep the 252 sessions. Drop rows that lack `pred` or `label`.
   2. Drop bars with fewer than 90 ranked names. (`daily_ic` alone would keep every bar with 3 or more.)
   3. Drop invalid sessions whole, and list them with counts. **A session is valid** if at least 90% of the bars it should have (25, 24, 13 or 12) are left.
   4. `daily_ic` in `walkforward/models/train.py` on what remains: the rank correlation (Spearman) of prediction and result across stocks at each bar, then the mean of the day's bars.
   5. **The figure is the plain mean of these daily values.** A half-day counts like any other day.
5. *Code:* `daily_ic` and `information_coefficient` (in `walkforward/research/walk_forward.py`, which it calls) as in commit 39be4ef. The script checks both files against that commit. If they have changed since, it uses the old ones.

The label subtracts the same cost from every stock, so this is a ranking **before costs**.

| Event | Rule |
|---|---|
| Missed evening | The job refills up to five earlier sessions by itself; those count. Nothing older is filled in by hand |
| Retraining | The monthly retrainer may make new versions. They don't enter this reading. A new version needs its own shadow name and entry |
| Code or data change | Before deploying, it must give the same predictions and labels on five recent sessions. Its date and commit are added here. If they differ, the reading is broken by choice |
| **Broken by choice:** code, price feed or version changed, shadow removed, job left off | Counts as **decayed**, before any other rule here, so that nobody can escape a bad result. A repair of our own error is also a choice |
| **Broken from outside:** an outage, a feed withdrawn, a change by the data vendor | Counts as **unusable**, but only if cause and date are written here when it happens. A cause first named at the look counts as a choice |

## The test

- One value a day, so all bars and stocks of a day are one cluster. The overlap of the 30-minute results stays inside the day.
- Two standard errors of the mean: the simple one, and Newey-West with 5 lags for links between days. **The larger one counts.**
- **Bar: t of at least 2.0, one-sided, for each model.** That is a 2.3% chance of luck each, at most about 4.6% for the two together.

| Outcome | When | It means | Decision |
|---|---|---|---|
| **Alive before costs** | t 2.0 or more, mean at least half the research figure | The ranking outlived its discovery | Keep the version on file. A newer version may follow in a shadow, with a new entry |
| **Alive, but weak** | t 2.0 or more, mean below half | Something is left, much is gone | Stop this version. Go on only with a different way of retraining, in a new entry |
| **Decayed** | t below 2.0, or broken by choice (then no figure is quoted) | Not shown on later days | Stop the shadow and its monthly retraining |
| **Unusable** | fewer than 240 valid sessions or changed data, from a cause outside our control, written down in time | Says nothing, for or against | No figure is quoted. A new entry with later days, or stop |

Fewer than 240 valid sessions for any other reason is "decayed". Which of the two applies is decided from counts, dates and the written causes, before any correlation is computed. For the 30-minute model "alive, but weak" can hardly occur: half its research figure lies below the bar. The account `model_sleeve`, which uses the 15-minute version, is decided separately.

**What no outcome means.** No claim about money: `cost-edge` found an edge about as large as trading costs. No promotion, no research pass, no reason to lower a cost bar or to place orders. Part of the ranking may come from old prices: a stock without a new trade on IEX keeps its last one, and nobody could trade there.

## What it can show

The spread of the daily values follows from the published figures: mean / t x square root of 1,227. That is 0.043 for 15 minutes and 0.054 for 30.

| Model | Error over 252 days | Mean needed | Chance to reach t 2.0 at full strength | at three quarters | at half | at a quarter |
|---|---|---|---|---|---|---|
| 15 minutes | 0.0033 | 0.0067 | over 99% | 99% | 81% | 29% |
| 30 minutes | 0.0040 | 0.0081 | 83% | 58% | 30% | 10% |

- "Decayed" is a fairly strong statement for the 15-minute model: at half strength it would come out one time in five. For the 30-minute model it is weak: at half strength seven times in ten, at full strength one time in six.
- The errors are the Newey-West ones: in the research predictions they are 1.22 times (15 minutes) and 1.17 times (30 minutes) the simple error. With independent days the chances at full strength would be over 99% and 92%, at half 93% and 39%.
- *Age:* research refitted every three months. Both versions learned from 2025-04-27 to 2026-04-26 (last window in each model's stored `summary.json`) and stay frozen, so they are 8 months old at the start and 20 at the end. "Decayed" can't tell an old model from a dead idea.

**Expected.** The 15-minute model alive, below its research figure (it was the best of several variants). The 30-minute model open.

## How it counts

- **Registry:** two counted trials at the look, one a model, with the Sharpe left empty because this isn't a return. None now. No points: models can't be main tests.
- **Daily displays stay, for operations only:** the runner's evening line, the dashboard's "Forward IC", the weekly digest, and the review's warnings (drift, and the last 20 sessions clearly negative). They also include the sessions before this entry. A warning is a reason to check the data and the job, not to stop, retrain or praise a model. **None of them is evidence, and none may be quoted as a result.**

## Proof of origin, and work

- **The predictions file alone doesn't prove its origin.** A row holds only prediction, result and the result's end time.
- **From the deployment of the nightly log on, each evening adds a line** to `predictions.log.jsonl` beside the file: time, sessions written, rows, model version, a hash of the feature set, a hash of the code, and the file's checksum before and after. **Sessions before that have no such line,** except those the first evenings write again. For them the proof is git's history of `configs/system.yaml` and the deployment notes in [progress](../progress.md).
  - *A swapped version* no longer rewrites the earlier version's sessions, and sends one warning. A session without a line is taken to be the work of the version logged just before it, or of the log's first version. A file changed between two evenings also sends a warning.
  - *The git commit reads "unknown":* the image has no git. The code hash covers all of `features/`, `labels/` and `models/`, and `research/walk_forward.py`, so a commit can be checked against it. The feature hash alone would miss the labels and the helper functions. A changed hash sends no warning: compare the lines at each deployment. Price adjustment and the bars themselves are in neither hash.
  - *What it can't do:* the log is a plain file on the same disk. It shows accidents and forgotten changes, not a deliberate forgery.
- *Before the look:* a short script with checks on made-up data, reviewed and committed. It reads a copy of the two files.
- *Risk:* these files and their logs are the only record of what was predicted, so they are in the daily backup once it is switched on.
