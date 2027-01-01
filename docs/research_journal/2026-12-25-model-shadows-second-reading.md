# 2026-12-25: do the two models still rank stocks? One calculation, on 2028-01-10

**Waiting until 2028, not run.** The second attempt, after the [first](2026-12-23-model-shadows-reading.md) was broken by our own repair. No nightly shadow this time: both frozen models are run **once**, in January 2028, by a frozen commit, over 252 sessions that hadn't begun when this was written.

**Question.** Does each model, exactly as it was in December 2026, still rank stocks better than chance on days that come after this entry?

| Model | Version, fixed | Predicts | Research figure |
|---|---|---|---|
| 15 minutes | `ridge_15m_lean-20261221-010552-15cc7844` | 15 minutes | +0.0192 (t 15.5) |
| 30 minutes | `ridge_30m_lean-20261221-012334-2b7b429c` | 30 minutes | +0.0118 (t 7.6) |

## What a reader must know first

- **It is a second attempt by our own decision.** The first rule table says "decayed: stop" and offers no new entry. Both shadows are stopped, as it says; this reading is something we add.
- **Why the first one ended:** our code had not stored some dividends. Repairing them changes the models' inputs, and by the first entry's rule a repair of our own error breaks the reading. No tolerance was added to it afterwards.
- **Figures were visible.** The runner showed both models' ranking figures every evening from 2026-12-17 to 2026-12-24. Whoever decided on a second attempt could have looked. That nobody did rests on our word.
- **The bar stays at t 2.0.** The first attempt never yields a figure, so it can't pass by luck, and only later days count here. Even someone who starts again *because* the first day looked bad passes by luck in about 2.3% of cases, as with one attempt.
- **The price: no third attempt.** Broken by choice again means closed for good.
- The account `model_sleeve` trades with the 15-minute version. Its trades and profit stay visible all year. That is no ranking figure, and it changes nothing here.
- The versions are the same ones, chosen in research. Nothing before the start counts.
- *No evidence is lost without the nightly job.* It wrote prediction and result together, after the results were known, so its file proves no more than a frozen commit does.

## Which sessions count

- **252 sessions of the exchange calendar, 2026-12-29 to 2027-12-29.** One is a half-day (2027-11-26). No extension, no early stop.
- **One look: 2028-01-10,** or the first weekday after it on which it can run. A late look uses the same sessions. If it hasn't run by 2028-03-31: closed, no figure.
- **If the start slips.** Three things must be done first. Only dates decide, never a figure:
  1. this entry is on `main`, and
  2. the missing dividends are repaired in the stored data, both before the open of the session before the start (for 2026-12-29: before Monday 2026-12-28, 09:30 ET);
  3. the runner works without the two shadows before the open of the start itself. Otherwise its evening job would show a ranking figure of a counted day.

  If one is late, the start moves to the first session for which all three hold. It is still 252 sessions, so the end moves by as many; the look stays. The new start is written here and in the script (with its new checksum) before that session opens. The last possible start is 2027-01-08 (it ends on 2028-01-07). After that there is no reading: closed, no figure, no third entry. Once a start session has opened with all three conditions met, the start can't move any more. A ranking figure of a counted day after that is "broken by choice", not a late start.

## The rules

| Event | Rule |
|---|---|
| **What is fixed now** | Both model versions; commit and image; the reading script and its checksum; the 252 sessions from 2026-12-29 to 2027-12-29 (or as moved by the rule above); one run on 2028-01-10, or the first weekday after it on which it can run |
| **Data** | As stored on the day of the run, after a last request to the vendor. Each session is calculated as the evening job did it: only bars and actions up to that session, and the stock list of its month |
| **Late, corrected or withdrawn entries from the vendor** | Belong to the data, whatever they change. They come in only through the normal requests, for all stocks alike, and are listed in `data/actions/changes.jsonl`. **Not a break** |
| **Repair of our own error in stored data** | Allowed until 2027-12-31, if the reason, the rows and the date are committed here before the run, and the repair covers every stock the error touched. After that day none. An error found later isn't repaired: the reading runs on the data as they are, and the error is named beside the result. |
| **Test and repair of the frozen code** | Right before the reading the test must end with `STORED ROWS REPRODUCED: True`, and each session alone must differ by at most 1e-12 in predictions and results, with the same rows and end times. If it fails, nothing is read until the cause is found, written here and removed. The models' code is never changed. Only a crash of the reading script may be repaired, before it has printed a figure, with new checksums here and the same test. **The first figures printed are the result; there is no second run** |
| **Image or computer lost** | The image may be loaded from the saved file (`image-c2de7bd.tar`, SHA-256 `41647d154ff3fe5bcb7451b47ed93e4910a35d002a1abfb6e0987054a19f7805`). Only if that is lost too, it may be rebuilt from the same commit, Dockerfile and lock file, with the five library versions below; then only the image ID in the script changes, with its new checksum here. On another computer or with a rebuilt image, the test must show the same rows and end times, and predictions and results that differ by at most 1e-12, before any counted session is calculated; here this replaces the line `STORED ROWS REPRODUCED: True`. Date and differences are written here. If that can't be met, or the kept rows and actions for the test are lost: closed, no figure |
| **Broken by choice** | Another version, commit, feed or stock list; a repair outside these rules; **any ranking figure of these two versions on counted sessions calculated before the run.** Then: closed for good, no figure, no third entry |
| **Broken from outside** | Feed withdrawn, or bars missing at the vendor: unusable, no figure. Cause and date are written here when we notice it, and before the run |

`data/actions/changes.jsonl` comes with the repair of the dividends (PR #95).

## The figure

The same as in the first entry, in exactly this order:

1. Take each counted session's rows for the month's 100 stocks plus the 15 core funds. Drop rows that lack prediction or result.
2. Drop bars with fewer than 90 ranked names.
3. Drop invalid sessions whole, and list them with counts. A session is valid if at least 90% of the bars it should have are left: of 25 (15 minutes) and 24 (30 minutes), on the half-day 13 and 12.
4. `daily_ic` of the frozen commit: the rank correlation (Spearman) of prediction and result across stocks at each bar, then the mean of the day's bars. This function and `information_coefficient`, which it calls, are unchanged since 39be4ef, the first entry's commit.
5. **The figure is the plain mean of these daily values,** for each model.

The label subtracts the same cost from every stock, so this is a ranking **before costs**.

**Test:** the larger of two standard errors counts, the simple one and Newey-West with 5 lags. **Bar: t of at least 2.0, one-sided, for each model** (2.3% chance of luck each, at most about 4.6% for the two together).

| Outcome | When | Decision |
|---|---|---|
| **Alive before costs** | t 2.0 or more, mean at least half the research figure | The ranking outlived its discovery. A newer version may follow, with its own entry |
| **Alive, but weak** | t 2.0 or more, mean below half | Something is left, much is gone. Go on only with a different way of retraining, in a new entry |
| **Decayed** | t below 2.0, or fewer than 240 valid sessions through our own fault (then no figure) | Not shown on later days. Both versions are closed |
| **Unusable** | fewer than 240 valid sessions, or changed data, from a cause outside our control that was written here in time | Says nothing, for or against. No figure |

If one model has fewer than 240 valid sessions, the script prints no figure for either. "No third entry" is about these two versions on these sessions; other models stay free.

**What no outcome means:** no claim about money (`cost-edge` found an edge about as large as trading costs), no promotion, no reason to lower a cost bar or to place orders.

**What it can show** is as calculated in the [first entry](2026-12-23-model-shadows-reading.md#what-it-can-show): the 15-minute model passes in about 81% of cases if half its research strength is left, the 30-minute model in 83% at full strength and 30% at half. So "decayed" says little about the 30-minute model.

**How it counts:** two counted trials in the registry at the look, one a model, with the Sharpe left empty because this isn't a return. None now, and none for the first attempt.

## What is frozen

- **Commit** `c2de7bdaab50802cca60507e003c9bd15045d45e` (code hash 576bf3add6e050ab…), the version deployed on 2026-12-25 from 08:35 to 14:02 ET. The rows of the test below were stored on 2026-12-24 at 16:32 ET by 8c8be8d (code hash 512e7d2faa1b42f9…), two deployments before it, and it repeats them.
- **Image** `sha256:f98d5e2032f6f411d0c0e29b0ffae5f4b46bf7c9ab635949f4b17d796dd3a32d`: numpy 2.5.5, pandas 3.1.2, scikit-learn 1.10.0, scipy 1.18.1, pyarrow 26.0.1.
- **Script:** [2026-12-25-shadow-reading.sh](scripts/2026-12-25-shadow-reading.sh) and its Python part. It runs only if these checksums stand here:

  ```
  e3d8a6a0cb3bc952907bb5b73f3446fcac12e9182740cec9785b858a5bfa9e00  2026-12-25-shadow-reading.sh
  08a5e7f1b5131d205bad57044e62412493782a8265927b96a505f147b91542ff  2026-12-25-shadow-reading.py
  ```

- **Only repairs in `data/` reach the reading.** Rows added later to `configs/added_actions.yaml` or `configs/daily_close_fixes.csv` don't, because the script takes `configs/` from the frozen commit, and neither do corrections that newer code makes while reading, such as the planned one of dividends that are stored twice (2026-12-25): a known and deliberate difference from later versions.
- **Unreadable added actions stop the script.** The services would go on without them.
- **No figure before the look.** Before 2028-01-10 the script calculates no counted session and no ranking figure, and its calculation refuses any row since 2026-12-17. That guards against accidents, not against somebody who changes the clock or the code.

## Tested on 2026-12-25

`... test KEPT` (the folder named below) calculates 2026-12-18 to 2026-12-24 again, with the corporate actions as they were that evening, and compares predictions, results and end times with the rows that the evening job of 2026-12-24 stored. Nothing else is read or printed.

- **The evening of 2026-12-24 as a whole: equal to the last bit,** both models (15,870 and 12,995 rows).
- **Each session calculated alone,** as the reading will do it: 2026-12-24 equal to the last bit. The four earlier ones were written anew by later evenings, together with more rows, and that changes last bits: their predictions differ by at most 2.2e-19, results and end times not at all.
- **Work:** 65 to 71 seconds a session for both models together, 72 to 77 while the computer also ran our test suite, once up to 79; 750 to 810 MB after five sessions. Memory grows with each session, so the script starts anew after ten (about 1.1 GB, estimated). **252 sessions: about 4.5 hours, up to about 5.5** (extrapolated). An interrupted run goes on where it was.
- *Not shown:* a whole year in one go, and whether the frozen code still reads `data/` as it will look in 2028. A later change of the storage format must keep the old one readable for it; the test above, repeated after such a change, shows it.

## What must be kept until the look

- **Both model folders** in `experiments/models/`. The weekly backup names them in `backup.weekly`, now that no shadow does.
- **The folder `KEPT`,** `~/.walkforward-backups/shadow-reading-20261225`, outside the project. It is on this computer only and in no backup. It holds:
  - the rows and corporate actions of 2026-12-24 for the test (the script knows their checksums);
  - the image (1.3 GB, 0.28 GB as a file), saved on 2026-12-25 as `image-c2de7bd.tar`, because `docker image prune -a` or a new computer would lose the one in Docker: 281,787,904 bytes, sha256 `41647d154ff3fe5bcb7451b47ed93e4910a35d002a1abfb6e0987054a19f7805`. `docker load` of it was tried on 2026-12-25 and gave the image `f98d5e20…`, but on this computer, where the image was still present, so not on an empty Docker ([runbook](../runbook.md#the-model-reading-in-january-2028-what-to-keep)).
- **The monthly stock lists** (`data/universe`, in the daily backup).
- **The bars.** The reading needs IEX minute and daily bars of each month's stocks and the core funds, with 25 sessions before each day. The account `model_sleeve` fetches exactly these before every open, for its own use. So nothing new is needed while it runs, and a test fails if it is removed, switched off or asks for less. In that case add a monthly `wf fetch` with the two lines below.
- **Going back to an older version:** every image from before the shadows were stopped starts them again, and its first evening job on a counted day ends the reading for good. If you must go back, build that version with `paper.model_shadows: []`. An older retrainer stops when `retrain.configs` is empty, so leave that list filled there.

## On the day

New York time. 2028-01-10 is a trading day, so between the morning jobs (last one 09:45) and the evening jobs (from 16:20) there is room for the reading. No bars are written then for the days it uses.

1. **From 07:00, done before 09:00: ask the vendor for whatever is missing.** First with the version running then, which also completes the corporate actions:

   ```
   docker compose run --rm cli fetch --universe universe+core --timeframe 1Min --feed iex --start 2026-11-20 --end 2027-12-29
   docker compose run --rm cli fetch --universe universe+core --timeframe 1Day --feed iex --start 2026-11-20 --end 2027-12-29
   ```

   Then the same with the frozen image, in PowerShell. Its calendar still expects a day on which the exchange closed unplanned, and the reading would stop because nobody ever asked for that day. In this order, because the frozen version still loses dividends that are paid later; after the first two lines it has none left to ask for. It writes to `data/`, so try these two on a copy of `data/` some weeks before the look, above all if the storage format has changed by then.

   ```
   docker run --rm --env-file .env -v "${PWD}/data:/app/data" --entrypoint wf walkforward:new-c2de7bd fetch --universe universe+core --timeframe 1Min --feed iex --start 2026-11-20 --end 2027-12-29
   docker run --rm --env-file .env -v "${PWD}/data:/app/data" --entrypoint wf walkforward:new-c2de7bd fetch --universe universe+core --timeframe 1Day --feed iex --start 2026-11-20 --end 2027-12-29
   ```

2. **At 09:50: repeat the test** (about 8 minutes), in Git Bash:

   ```
   bash docs/research_journal/scripts/2026-12-25-shadow-reading.sh test KEPT
   ```

3. **At 10:00, only if the test passes as the rules above ask: the reading,** done by about 15:30. `OUT` is a new folder outside the project with at least 5 GB free (the script checks both):

   ```
   bash docs/research_journal/scripts/2026-12-25-shadow-reading.sh read OUT
   ```

   If it isn't done by 16:15, stop it and go on the next trading day at 10:00 with the same `OUT`: finished sessions and the copied inputs stay. After stopping, check with `docker ps` that no container of the reading is left before the 16:20 job.
4. Write counts, figures and outcome here, whatever they are, and log the two trials.

## Repairs and breaks

Each one is added here with its date, cause and rows.

- **2026-12-25, 14:03 ET: the missing dividends are repaired** (condition 2 above). *Reason:* our code dropped corporate actions that Alpaca processes after the day we asked, mostly dividends that are paid later ([progress](../progress.md), "Dividends that were never stored"). *Rows:* 609 added, with ex-dates from 2026-07-02 to 2026-12-24: 595 dividends, 12 other, 1 split, 1 spin-off. Each one stands in `data/actions/changes.jsonl` (`late`). It covers every stored stock, for the days already fetched since 2026-07-01. Four more dividends, with ex-dates up to 2026-06-25, are left out on purpose, so that no backtest changes; the reading looks back only to 2026-11-20. Strictly, this is an exception to "every stock the error touched"; it can't change any input of the reading. No old row was changed or removed; a second count found none missing. Left as they were: 242 stored rows that Alpaca now lists differently (241 name changes in a shorter form and one dividend amount), and one split that Alpaca has moved from 12-04 to 12-17. The dividend and the split belong to stocks outside daily use. The rows for the test in `KEPT` are from before and stay as they are.
- **The runner without the two shadows has been running since 2026-12-25, 14:02 ET** (condition 3; version d64d2cb). The last evening they calculated was 2026-12-24.

Both were done before their limits, and this entry has been on `main` since the same day (condition 1). So the start stays **2026-12-29**.

## Added on 2026-12-31: what "alive" doesn't say

**Added on 2026-12-31, before any figure of a counted session; no rule above changes.** The figure uses prices carried forward through minutes without an IEX trade. In the research data about half of the 15-minute model's IC came from them (0.020, and 0.011 between real trades: [audit](2026-12-31-audit-15-minute-ranking.md)). "Alive before costs" and "Alive, but weak" therefore don't say that the ranking exists at prices somebody traded at. The 30-minute model wasn't checked.

*For information only:* after the fixed figures have been printed and written here, a separate script scores the same stored predictions of the 15-minute model once more, on the label `15m_traded` (`traded_labels`, in PR #183 and not yet in `main`), with the same sessions, mean and two errors. It is not part of the frozen script, is never run before it, and is no trial. Its result changes no outcome and no decision in the table, whichever way it comes out.
