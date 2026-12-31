# Runbook: backups, a lost disk, and alerts

Everything here is paper trading: no real money is at stake. All times are New York time.

Type the commands in **PowerShell**, in the project folder (`cd C:\Repos\WalkForward`). Docker Desktop must be running.

**On this computer only images that passed a rehearsal are installed. Use no command on this page with `--build`, and no `make ...-up`, `make build` or `make dashboard`:** they would start a version that nobody rehearsed, also when `main` holds no code that waits for its deployment. `stop`, `start` and `restart` are fine. If a step needs a build, stop before it, also after a lost disk: the version must be rehearsed first ([what that takes](#rehearse-a-new-version), [before you build](manual.md#before-you-build)). Built by mistake? [The right names back](#after-a-build-by-mistake-the-right-image-names-back). What runs: [deployments](progress.md#deployments-since-the-night-of-2026-12-23).

- [Find the cause first](#find-the-cause-first)
- [Set up the backup](#set-up-the-backup)
- [A database is damaged, the disk is fine](#a-database-is-damaged-the-disk-is-fine)
- [Restore after a lost disk](#restore-after-a-lost-disk)
- [The model reading in January 2028: what to keep](#the-model-reading-in-january-2028-what-to-keep)
- [Rehearse a new version](#rehearse-a-new-version)
- [Go back to the version before](#go-back-to-the-version-before)
- [After a build by mistake: the right image names back](#after-a-build-by-mistake-the-right-image-names-back)
- [Deploy the added corporate actions (once)](#deploy-the-added-corporate-actions-once)
- [Deploy the late corporate actions (once)](#deploy-the-late-corporate-actions-once)
- [Deploy the corrected dividends and the check for lost prices (once)](#deploy-the-corrected-dividends-and-the-check-for-lost-prices-once)
- [What to do at a critical alert](#what-to-do-at-a-critical-alert)
- [A run is refused: costs below the rules](#a-run-is-refused-costs-below-the-rules)

## Find the cause first

Steps on this page that say "find the cause first" end there. Until the cause is known, don't `resume`, restore, build, delete, trade by hand or go on to the next step. What is stopped stays stopped.

1. **Is the runner on, and could wrong orders go out?** Then halt first: `docker compose run --rm cli paper halt` ([what it stops and what not](#what-to-do-at-a-critical-alert)), also with a damaged database. After a build by mistake use `New-Item -ItemType File data\live\STOP` instead: it does the same without the new image ([the right names back](#after-a-build-by-mistake-the-right-image-names-back)). All other steps here only read.
2. **Read the logs:** `Get-Content logs\alerts.log -Tail 30 -Encoding utf8`, the same with `logs\paper.log`, and `docker compose logs --tail 200 <service>` (`runner`, `retrainer`, `collector`, `dashboard` or `agent`).
3. **Look at the account** on Alpaca's website, and at `docker compose run --rm cli paper status`. Leave out `paper status` if a database is damaged or after a build by mistake.
4. **Read the section or table row for that message** on this page, and [what was deployed last](progress.md#deployments-since-the-night-of-2026-12-23).
5. **Still unclear?** Change nothing more, and have somebody who knows the code look at it.

## Set up the backup

Once, about 15 minutes. Do it when the market is closed: on a weekday after 17:45, or on the weekend. Until step 2 is done, backups are off (as of 2026-12-27 they are), and no alert reminds you.

**The nightly "research snapshot" (about 02:00) is not a backup.** It is the research agent's shortened copy of the data, without order books, registry or anything after the cutoff.

1. **Choose the folder.** Create an empty folder that your cloud program copies to the internet, for example `C:\Users\<you>\OneDrive\WalkForwardBackup`. It needs an estimated 15 GB in the end (most of it fills up over a year). A free OneDrive account has only 5 GB.
2. **Set the password and switch it on.** Think of four or five random words with a number, joined by dashes. At least 16 characters; only letters, digits and dashes. **Write it on paper and keep it away from this computer: without it nobody can open a backup.** It also stands in `.env`, but that file is lost together with this computer, and it is in no backup.
   Open `.env` in the project folder with Notepad and add two lines. Write the folder with forward slashes:

   ```
   BACKUP_DIR=C:/Users/<you>/OneDrive/WalkForwardBackup
   BACKUP_PASSWORD=your-words-here
   ```

   Then restart the two services that need to know it:

   ```
   docker compose --profile services up -d --force-recreate retrainer runner
   ```

3. **Make the first backup.** It should take minutes (the same program outside Docker, on a copy of the real data on 2026-12-27: about 2 minutes, 0.8 GB) and ends with `read back ok`:

   ```
   docker compose run --rm cli backup run
   ```

   Then look into the folder: there is a file `walkforward-...-full.wfbackup`. Check on the cloud's website that it arrives there too.
4. **Test the password on your paper.** Type it when asked; the answer must be `ok`:

   ```
   docker compose run --rm cli backup verify latest --ask
   ```

5. **Test a restore.** This unpacks the backup into a separate folder. It never touches the running system:

   ```
   docker compose run --rm -v "C:/WalkForwardRestore:/restore" cli backup restore latest --to /restore
   ```

   It must say `all checked`. Look into `C:\WalkForwardRestore`, then delete that folder: it is not encrypted. Repeat steps 4 and 5 every few months.

**From then on** a backup runs by itself at 18:15 on weekdays and on Sunday. The computer must be on. Sunday's also holds the larger, slower data. It is stopped if it takes longer than 90 minutes. Kept are the last 7 days, 4 weeks and 12 months; older backups are deleted, other files in the folder are never touched. You get an alert if a backup fails, and at 20:30 if the newest good one is too old.
`docker compose run --rm cli backup list` shows what is there.

**Optional, two more lines in `.env`** (then repeat the restart in step 2): `BACKUP_RULES_FILE=./CLAUDE.md` for the project's rules file and `BACKUP_NOTES_DIR=C:/Users/<you>/.claude/projects/<project>/memory` for the working notes. Both are only read. Set `BACKUP_RULES_FILE` only while `CLAUDE.md` exists: otherwise Docker may create a folder of that name. Without them the backup says `not included: CLAUDE.md, notes`.

**Never in a backup:** `.env` and any other key file. **Also not in it:** market prices (they can be downloaded again), `data/collected/`, `reports/`, the one-off study data under `data/`, models that paper trading doesn't use, and everything that is on GitHub.

**To switch it off:** remove the lines from `.env` and repeat the restart in step 2.

## A database is damaged, the disk is fine

Signs: an error with `database disk image is malformed` or `file is not a database`, or `is damaged` from a backup. For `database is locked` or `disk I/O error` alone don't restore anything: [find the cause first](#find-the-cause-first). One damaged order book, registry or list of prices can keep the whole runner from starting: then all sleeves stand still.

**Do steps 1 to 3 first.** Steps 4 and 5 put an old copy back: do them only if somebody who knows SQLite can't save the damaged file, or nobody can be reached (step 2). You can stop after any step; nothing gets sent twice by that. But while everything is off, nobody sells: do step 3 before 15:30 (12:30 if the market closes at 13:00).

1. **Stop everything:** `docker compose --profile services --profile agent stop`. No study or other `wf` command may run in another window.
2. **Have somebody who knows SQLite look at the damaged file, if you can.** Often more can be saved from it than from an old copy. Delete nothing, don't open the file. You don't know which file it is? The log may show it ([find the cause first](#find-the-cause-first)). Until you know, don't do steps 4 and 5; the last point of step 3 still holds.
3. **On Alpaca's website:**
   - *An order book:* in **this sleeve's account** cancel all open orders. Which account that is: `keys` in `configs/system.yaml` names its lines in `.env` ([table](manual.md#1-configure-secrets)); not sure, then cancel nothing and [find the cause first](#find-the-cause-first); the next point still holds. If it is an intraday sleeve (`orb_probe`, `model_sleeve`), then also close all its positions: from now on nobody sells them, and its stops end at the close.
   - *Everything will still be off at 15:30?* Do both in the accounts of both intraday sleeves.
4. **Put the copy back.** In the first line write what is damaged: `data\live\<sleeve>` (the whole folder), `experiments\registry.db` or `data\manifest.sqlite`. Anything else, `experiments\agent\registry.db` for example: stop here, the block doesn't fit it. Paste it all into PowerShell and press Enter:

   ```
   & { $what = "data\live\<sleeve>"
     $ErrorActionPreference = "Stop"
     Set-Location C:\Repos\WalkForward
     if ($what -notmatch '^(data\\live\\\w+|experiments\\registry\.db|data\\manifest\.sqlite)$') { throw "wrong first line" }
     $up = docker ps -q --filter "name=walkforward"
     if ($LASTEXITCODE -ne 0) { throw "Docker isn't running: start it, then step 1" }
     if ($up) { throw "not everything is stopped: step 1" }
     $core = (Get-Item "$home\.walkforward-backups\outage\state\*\core", "$home\.walkforward-backups\nightly\copies\????????-??????\core" | Sort-Object { $_.Parent.Name })[-1].FullName
     $book = $what -like "data\live\*"
     if ($book -and -not (Test-Path "$core\$what\oms.sqlite")) { throw "no such sleeve in the copy" }
     $sums = @(Get-Content "$core\..\sha256.txt" | Where-Object { $_.Substring(66).Replace("/", "\") -like "$what*" })
     if (-not $sums) { throw "no checksums for the copy" }
     foreach ($s in $sums) { if ((Get-FileHash "$core\$($s.Substring(66))").Hash -ne $s.Substring(0, 64)) { throw "the copy is damaged" } }
     $old = "C:\WalkForwardDamaged\$(Get-Date -Format yyyyMMdd-HHmmss)"
     New-Item -ItemType Directory $old | Out-Null
     "", "-wal", "-shm", "-journal" | Where-Object { Test-Path "$what$_" } | ForEach-Object { Move-Item "$what$_" $old }
     Copy-Item -Recurse "$core\$what" $what
     if ($book) { New-Item -ItemType File "$what\STOP" | Out-Null }
     "DONE: $what is from $core, the damaged one is in $old" }
   ```

   It must end with `DONE`. **Red text instead? Start nothing: the text names the reason ([find the cause first](#find-the-cause-first)).** It takes the newest copy on this disk, made by hand or (since 2026-12-27) each night, if that night's copy was made, checks it, and moves the damaged files away. For an order book it also writes a `STOP` file for this one sleeve. If backups are on, a newer copy may be in a backup: compare the dates before step 5. Is the backup newer? Then start nothing yet: this page has no steps for taking one file out of a backup.
5. **Start.** After an order book or the manifest: `docker compose --profile services --profile agent start`. After the registry leave the agent off: `docker compose --profile services start`. Some minutes later `docker ps` must show `walkforward-runner-1` as `healthy`. If not: step 1 again, and [find the cause first](#find-the-cause-first).

**Here you can stop.** The other sleeves trade as usual. Only an intraday sleeve whose account you emptied, though its order book was fine, may halt with "reconciliation mismatch": don't `resume` it before its order book is corrected ("[Correct the order book](#correct-the-order-book)"). What is left:

- **Order book:** this sleeve sends nothing, neither purchases nor sales, not even at its loss limit. A critical alert "reconciliation mismatch" is expected if its shares differ from Alpaca's. **Don't `resume` and don't `flatten`,** also if an alert suggests it. Within days, enter what was traded since the copy ("[Correct the order book](#correct-the-order-book)"), and only then run `paper resume <sleeve>`, which removes the `STOP` file and the halt. An intraday sleeve is resumed after the close. Shares bought and sold again since the copy can't be entered: then only the cash differs, which halts nothing. The records of decisions since the copy are lost.
- **Registry:** lost is what was entered since the copy: runs, trials, looks at the locked data, registered main tests, promotions. The retrainer adds only the research agent's runs and trials again. **No study, evaluation or promotion until the counts have been compared** with the last ones written down ([progress](progress.md)): the counts must not be too low. If they are, this page has no step for it, so do none of the three.
- **Manifest** (the list of stored prices): nothing is lost. The list is older than the prices, so the days since are downloaded once more, by themselves or before the next study. This holds only while `data\bars` and `data\actions` are untouched. No copy at all? Then everything has to be downloaded again, for hours (not tried). Leave the services off, move `data\manifest.sqlite` and its `-wal` and `-shm` files to another folder, download as in step 8 of "[Restore after a lost disk](#restore-after-a-lost-disk)" without its first command, and only then start as in step 5.

Tried on 2026-12-27, outside Docker, with copies and a simulated broker, in 5b18c82, the version of that day, and in b142bb8: the block above; the start with the order books of 12-26 (it sent nothing, with and without the `STOP` file, once Alpaca had filled the orders); entering 18 and 25 trades and `resume`; an older list with newer prices (made-up prices). Not tried: the same in a container or with Alpaca itself.

## Restore after a lost disk

**This needs a backup file (`.wfbackup`) that is not on the lost disk. As of 2026-12-27 there is none:** backups are off, and all copies made by hand are on this one disk. If they were put on a USB stick, use `README-RESTORE.md` on the stick instead.

Take your time, and don't start the services early. The order matters: an old order book can still send orders that never reached Alpaca (never one twice: Alpaca refuses a used id). **Steps with `build` or `--build`: only with a rehearsed version** (top of this page).

1. **Prepare the computer.** Install Docker Desktop, Git and the cloud program. Wait until the backup folder is there again, and choose "Always keep on this device" for the newest backup. Get the project: `git clone https://github.com/Brandon-Allshouse/WalkForward.git C:\Repos\WalkForward`.
2. **Create `.env`** from `.env.example`. Make new keys on Alpaca's website, one pair for each paper account. Fill in the other lines you used too: Discord or Telegram (without them no alert reaches you) and the research agent's keys. Add `BACKUP_DIR` and `BACKUP_PASSWORD` as above, but not `BACKUP_RULES_FILE`: that one only after step 5, when `CLAUDE.md` is back. **Start no service yet.**
3. **Unpack the newest backup** into a new, empty folder. If it says "damaged", use an older one: put its file name in place of `latest`. The larger data is only in the files that end in `-full`.

   ```
   docker compose --profile tools build cli
   docker compose run --rm -v "C:/WalkForwardRestore:/restore" cli backup restore latest --to /restore
   ```

   **Keep what it prints:** the orders that were open at the time of the backup.
4. **Make sure that all services are off:** `docker compose --profile services --profile agent down`.
5. **Move everything** from `C:\WalkForwardRestore` into `C:\Repos\WalkForward`. If there are old folders of the same name, rename them first; never mix files of two dates. For the larger data, unpack the newest `-full` backup into another folder and copy only what is missing.
   If you do keep files of another date: is a sleeve's `oms.sqlite` older than its `strategy_state.pkl`? Then rename the `.pkl` file to `strategy_state.old`.
   Is there an old `data\bars` or `data\actions` that you keep, even in part? Then rename `data\manifest.sqlite` to `manifest.old`. It lists the prices that are stored; with a list of another date, missing days would stay missing, and the command in step 8 doesn't notice that. Nothing in it is irreplaceable: prices that are already there are downloaded once more.
6. **Leave the file `data\live\STOP` alone.** The restore puts it there: while it exists, nothing is sent.
7. **Compare the open orders from step 3 with Alpaca's website**, account by account:

   | Marked | What it is | At Alpaca | What happens |
   |---|---|---|---|
   | `new` | Decided at 16:20, waiting for the next open. A backup from 18:15 normally holds some | Filled | The sleeve halts with "reconciliation mismatch". Normal after a restore: the order book is older than the account |
   | `new` | | Unknown, it was never sent | The runner cancels it at the first 09:20 or 16:20 of a trading day while the STOP file is there. After a resume before that, it is sent at the next 09:20: a sale **even days late**, a purchase from before the last session normally not |
   | `submitted` | Sent, the answer never came | Unknown | Sent on an earlier day, the usual case after a restore: the runner closes it in the sleeve's book, never sends it again and alerts (`order never reached the broker`). Sent today: the sleeve halts (`held_order`), and **after step 10 it is sent again**, if the market hasn't closed yet. A daily sleeve's order for the day is sent again only until 09:45, through every check; after that it is given up without a halt |
   | any other | Was working at Alpaca | Filled or cancelled | The runner takes over what Alpaca says |

   **Is an open order from an earlier session than the last trading day, or marked `submitted` and unknown to Alpaca? [Find the cause first](#find-the-cause-first), before any `resume`.**
8. **Download the prices, before the runner starts.** They are in no backup. All services stay off meanwhile, so nobody looks after the open positions: only stops and sales that are already at Alpaca still work. If that worries you, sell on Alpaca's website and write down the time, shares and price before step 9: these sales must be entered ("[Correct the order book](#correct-the-order-book)").

   ```
   docker compose run --rm cli data forget-lost --write
   docker compose run --rm cli fetch --universe universe+core --timeframe 1Day
   docker compose run --rm cli fetch --universe universe+core --timeframe 1Min --feed iex
   docker compose run --rm cli data status
   ```

   The first removes from the restored list what isn't there any more, and names it. Without it every download stops with `lists stored files, but there are none`. (If you renamed the list in step 5, leave it out: it says `no data/manifest.sqlite`.)
   The daily prices take minutes, the minute bars hours ("How long it takes" below). If a download is interrupted, repeat it: it goes on where it stopped. The last command must show `sip/1Day`, `iex/1Min` and `actions`. What a sleeve needs beyond that, the runner fetches itself. (Perhaps the minute bars could also come after the start of the runner. Nobody has tried it, so keep this order.)
9. **Start the runner:** `docker compose --profile services up -d --build runner`. Compare positions and cash of each account with Alpaca's website. `resume` can't repair a "reconciliation mismatch": see "[Correct the order book](#correct-the-order-book)". If you start an older version than the one on GitHub, first read "Going back to an older version" under [the reading in January 2028](#the-model-reading-in-january-2028-what-to-keep): it holds here too.
10. **Only when every account matches:** first remove the STOP file for all: `docker compose run --rm cli paper resume --all`. Sleeves that aren't halted trade again from now on; to keep one still, run `docker compose run --rm cli paper halt --sleeve <name>` before that. Then clear each halted sleeve: `docker compose run --rm cli paper resume <sleeve>`. In this order: while the STOP file is there, a sleeve can halt again at its next check.
11. **Start the rest:** `docker compose --profile services up -d --build`. Then make a new backup (`docker compose run --rm cli backup run`). It reports once that `state.json` is missing and that it compared with the newest backup; that is right after a restore.
12. Delete `C:\WalkForwardRestore`: it is not encrypted. Prices that only research needs can come later, not on weekdays between 09:00 and 09:50 or 16:15 and 16:45:

   ```
   docker compose run --rm cli universe broad fetch
   docker compose run --rm cli fetch --universe universe+core --timeframe 1Day --feed iex
   docker compose run --rm cli fetch --universe SPY,QQQ,IWM,DIA,TLT,GLD,GDX,KRE,SMH,XBI,XHB,XLB,XLE,XLF,XLI,XLK,XLP,XLU,XLV,XLY,XOP,XRT --timeframe 1Min
   docker compose run --rm cli features build --set intraday_v1
   ```

   Other feature sets are built the same way when a study needs them.

**How long it takes** (calculated from the stored rows on 2026-12-25, not tried): all prices are 6.1 GB, about 19,000 requests. At the project's limit of 190 a minute that is at least 1 hour 40 minutes, of which the minute bars in step 8 are 75 minutes; expect several hours. (The first download of these minute bars, in December 2026, took about 2 hours.) Building the features and the research agent's copy of the data (made at night by the retrainer) comes on top and wasn't measured.

**What stays lost,** as it is in no backup and no `wf` command brings it back (sizes of 2026-12-25):

| What | Size | Can it be made again? |
|---|---|---|
| `data/collected` (live bars, quotes and daily snapshots) | 2.4 GB | No |
| One-off study data: `data/options` 3.2 GB, `spac_trust` 0.46 GB, `ml_small_caps` 0.44 GB, 18 smaller folders 0.35 GB | 4.5 GB | Mostly, with the scripts in `docs/research_journal/scripts`, in many hours. Not surely the same data; `guidance` and `earnings_fixed` have no script |
| Models that neither paper trading nor the reading in January 2028 uses (`experiments/models`) | up to 2.2 GB | By training again; not surely the same model |
| `data/costs` (samples of real spreads, one a day) | 0.1 MB | Not with a command; the quotes of past days can still be asked for |
| `reports` | 0.9 GB | In part, with `wf reproduce` |
| The folder `C:\Users\<you>\.walkforward-backups\shadow-reading-20261225` (rows, corporate actions and program image for the [reading in January 2028](#the-model-reading-in-january-2028-what-to-keep)) | 0.28 GB | No. Copy it to a second disk |
| `.env` | small | By hand, with new keys (step 2) |
| The working notes, unless `BACKUP_NOTES_DIR` is set, and branches that aren't on GitHub | small | No |

After a restore all corporate actions are fetched anew, also four dividends from before the research cutoff that were left out on purpose, and corrected entries. So a backtest that holds these stocks can differ a little, and `wf reproduce` then says that the data changed.

If you have only a daily backup and no `-full` one, run artifacts, the broad earnings store, insider data and all models are missing too. `model_sleeve` can't start without its model. This page has no step for that; don't train a new one in its place. `data/universe` (with the broad lists), `data/earnings`, `data/news` and `data/reference` (with the bill rates) are in every backup.

## The model reading in January 2028: what to keep

On 2028-01-10 two frozen models are run once ([entry](research_journal/2026-12-25-model-shadows-second-reading.md)). It is done by the entry's section "On the day". It takes up to about 5.5 hours, on a trading day from 10:00 to about 15:30, between the morning and the evening jobs. The comparison before every deployment is **no longer needed**, because no nightly job depends on the running version. Until then:

- **Don't put the two versions back into `paper.model_shadows`,** and don't calculate their ranking on days from 2026-12-29 on: a figure seen early ends the reading.
- **Don't delete these** (`<you>` is your Windows user name):
  - `experiments/models/ridge_15m_lean-20261221-010552-15cc7844` and `experiments/models/ridge_30m_lean-20261221-012334-2b7b429c`,
  - the folder `C:\Users\<you>\.walkforward-backups\shadow-reading-20261225`. It holds the rows and corporate actions for the entry's test (there called `KEPT`) and `image-c2de7bd.tar`, the program image as a file (about 280 MB). It is in no backup: copy it to a second disk when there is one.
- **Is the image gone from Docker?** `docker image prune -a` or a new computer does that. This brings it back, in PowerShell:

  ```
  docker load -i "$HOME\.walkforward-backups\shadow-reading-20261225\image-c2de7bd.tar"
  docker image inspect sha256:f98d5e2032f6f411d0c0e29b0ffae5f4b46bf7c9ab635949f4b17d796dd3a32d --format ok
  ```

  The second line must print `ok`.
- **Does somebody repair stored data** (bars, corporate actions, stock lists) because of an error of the project? Then write the reason, the rows and the date into the entry, "Repairs and breaks", before the reading. After 2027-12-31 no such repair is made at all until the reading is done: the error is named beside the result instead.
- **If `model_sleeve` is stopped or changed,** its bars must be fetched another way: see the entry, "What must be kept until the look".
- **Going back to an older version:** every image from before the shadows were stopped (before d64d2cb, so `rollback-c2de7bd` too) starts them again, and its first evening job on a counted day ends the reading for good. If you must go back, build that version with `paper.model_shadows: []`, outside the project folder, and [rehearse it](#rehearse-a-new-version). An older retrainer stops when `retrain.configs` is empty, so leave that list filled there.

## Rehearse a new version

Before a version is installed, it runs on copies beside the version that runs. This is a list of what a rehearsal must contain, not a script. The scripts used so far fit one version each and aren't in this repository.

**Why nothing is built in the project folder:** a build there gives the names `walkforward:prod` and `walkforward:agent` to the new image at once. The next `docker compose up` or `docker compose run` then uses it, rehearsed or not. The folder can also hold a newer `main` or changes that nobody committed.

- **One fixed commit,** in a checkout of its own outside the project folder. Its two images get names of their own (`new-<version>`, `agent-new-<version>`). `prod` and `agent` must have the same IDs before and after. The code and `configs/` in the image are compared with the commit.
- **Copies of the state:** order books, saved variables, registries, the list of stored prices, and the prices and corporate actions that the sleeves read. The databases come from a copy made while the services were stopped, or from a finished nightly copy. The files in use are never opened for it.
- **Containers with names and a compose project of their own,** without network, without `.env`, with made-up keys, and with only the copies mounted.
- **A made-up broker and made-up prices** for the sessions to come. A try to reach the network counts as a failure.
- **The old version as counter-check:** the same sessions with both. Orders, fills, positions, alerts and replays must be equal, or a change must explain the difference. Every repaired fault gets a case in which the old version still shows it.
- **Trouble, in both versions:** a halt and a `STOP` file before the open, with sales waiting; an order that Alpaca rejects or suspends. Outside these cases no sleeve may halt, and no critical alert or program error may come.
- **The model sleeve:** the new code computes the same features as at the model's training.
- **What the version changes beyond that:** the month's stock list, backups or stored data, if it touches them.
- **The way back:** the old version reads what the new one has written (order books, saved variables), and goes on trading after a session of the new one. In the compose project of the rehearsal: old version up, new one, old one again, each without a build. All services must run, without a restart.
- **The commands around it:** `paper status`, `python -m walkforward.data.reserve check`, every page of the dashboard.
- **The result:** every check passed, or no installation. It holds only for this commit, these two images and this old version. If anything but documents changes afterwards, it is repeated.

When: not while the market is open or an evening or night job runs. One on 2026-12-29 took 40 minutes; 30 GB of free disk were planned for it. Afterwards delete only what the rehearsal made, and keep the two images. **What a rehearsal can't show:** Alpaca itself, and the change of the real services.

## Go back to the version before

**Not tried by hand.** The steps follow the script that installed b142bb8 (its part for going back never ran with the real services) and a comparison of the code of both versions. Tried in the rehearsal, with copies and a made-up broker: old, new and old version started one after the other; 5b18c82 reads the order books and saved variables of b142bb8, and after one session of b142bb8 goes on with the same orders.

**Which version:** only the one directly before the running one. As of 2026-12-31 that is 5b18c82, before b142bb8. Versions, image IDs and the names for the way back are in [deployments](progress.md#deployments-since-the-night-of-2026-12-23). Anything before d64d2cb: not with these steps ([why](#the-model-reading-in-january-2028-what-to-keep)).

**When it is right:** five minutes after an installation a service is `unhealthy` or restarts again and again, a sleeve isn't `ready` although Alpaca and the internet work, or orders or positions differ from before without a reason. Later: only if the [cause](#find-the-cause-first) is known and lies in the new version.

**When it is allowed.** All of these must hold, and the script checks only a part of them (the weekday hours, held sales, image IDs, the clock):

- *Time:* on a weekend, or on a weekday begun after 21:50 and finished before 08:30. On a weekday without trading, 08:30 to 18:00 is fine too. On a trading day's evening the data refresh must be done: `data/costs/spreads_sip/<today>.parquet` exists.
- *Never while a job runs:* 01:50 to 02:30 every night, Saturday 05:50 to 06:10, minutes 45 to 53 of any hour, during the research agent's run (Sun, Mon, Wed and Thu from 19:45 until it has ended), and Sunday from 18:10 until the backup is done, if backups are on.
- *No sale is held back* (step 3). 5b18c82 doesn't know the mark. While the halt or `STOP` file lasts, it cancels these sales without an alert that names them, and the positions stay. If the halt has ended, it sends them, even days late; sending them on their morning was tried with a made-up broker only. So wait until they have gone out or are cancelled (from 09:27 of their morning).
- *No sleeve is `HALTED`, and there is no `STOP` file.* Going back ends neither, and 5b18c82 cancels all orders not sent yet in such a sleeve, sales too. There are no steps here for that case: leave the sleeve halted and [find the cause first](#find-the-cause-first).
- *No unexplained `order in trouble`:* 5b18c82 takes `stopped` for cancelled and `suspended` for rejected, although such an order can still trade. A status that it doesn't know is an error there.
- *No open order on Alpaca's website for an amount in dollars:* 5b18c82 can't read it, and the sleeve's checks fail.
- *No alert `the strategy opens nothing`:* 5b18c82 doesn't have that check. The model sleeve would buy again, without a message, on features that may be wrong.
- *Orders that wait for the next 09:20 may stay.* The older version sends them.
- *No installation, rehearsal, study or other `wf` command runs.*

**What 5b18c82 does with what b142bb8 has written** (from the code; only for these two versions):

| Stored | After going back |
|---|---|
| Order books | Same tables. New kinds of events and marks are ignored, but for held sales (above) |
| Saved variables (`strategy_state.pkl`) | Read. 5b18c82 also takes a sleeve's settings from this file, not only from its config. The configs of the sleeves are the same in both versions |
| Settings | Each image has its own `configs/`. `configs/system.yaml` is the same in both |
| `splits.jsonl`, entries of `paper correct` | Read; both know them |
| Corporate actions | Same file. 5b18c82 doesn't read `missing.json` and `untold.jsonl` beside it, so a warning still waiting there isn't sent. Without any message it counts dividends again that b142bb8 corrects |
| Registry | Same tables. But 5b18c82 allows more looks at the locked data: no `wf evaluate` with it |

The faults that b142bb8 repaired come back too: a false halt if an order fills during the comparison with Alpaca, sales lost by a halt before the open, one rejected order that blocks its sleeve, and `flatten` that leaves a position without stop and exit beside an order from the website.

**Steps,** in **Git Bash** (not PowerShell), in the project folder. Up to step 4 nothing is changed, so stopping there is safe. From step 5 on, go on to step 7 without a break. `<old version>` is the older commit, for example `5b18c82`.

1. **Compare the images.** This only reads:

   ```
   docker inspect -f '{{.Name}} {{.Image}} {{.State.Status}}' walkforward-{runner,collector,retrainer,dashboard,agent}-1
   docker images walkforward
   git diff --stat <old version> -- docker-compose.yml docker/agent-proxy
   ```

   - `rollback-<old version>` must have the `<old image ID>` and `agent-rollback-<old version>` the `<old agent image ID>`. Both are in [deployments](progress.md#deployments-since-the-night-of-2026-12-23), at the deployment of that older version (5b18c82: `77bd6bbaf12a` and `09759f5d8be8`). Another ID or no such name: stop.
   - `prod` must have the running version's ID, else step 3 uses a wrong image: first [the right names back](#after-a-build-by-mistake-the-right-image-names-back).
   - The last command must print nothing. Otherwise the older version would start with settings it wasn't tried with: stop.

2. **Keep the status:**

   ```
   docker compose run --rm -T cli paper status > ~/.walkforward-backups/status-before-back.txt
   cat ~/.walkforward-backups/status-before-back.txt
   ```

   A sleeve is `HALTED`, or a `STOP` file is named: stop, and [find the cause first](#find-the-cause-first). If the command itself fails because the new version is broken (`diff` in step 7 then has nothing to compare), note positions and open orders from Alpaca's website, and look for `HALTED` in `logs/alerts.log`.
3. **Count the sales held back.** This only reads:

   ```
   docker compose run --rm -T --entrypoint python cli -c 'import glob, sqlite3; q = "SELECT COUNT(*) FROM orders o JOIN kv ON kv.key = ? || o.client_order_id WHERE o.state = ?"; n = [sqlite3.connect("file:" + b + "?mode=ro", uri=True, timeout=30).execute(q, ("held_sale:", "new")).fetchone()[0] for b in glob.glob("data/live/*/oms.sqlite")]; print("books", len(n), "held back", sum(n))'
   ```

   It must print `books 4 held back 0` (4: one for each paper sleeve). Anything else, also an error: stop.
4. **Compare the clock.** The two times must be at most 3 seconds apart, else stop: a sleeve that starts with a clock more than 5 seconds off halts, and 5b18c82 then cancels its waiting orders, sales too ([the computer's clock](#the-computers-clock-is-off)).

   ```
   curl -sI https://paper-api.alpaca.markets/v2/clock | grep -i '^date' ; docker info --format '{{.SystemTime}}'
   ```

5. **Give the old images the names that the services use.** Nothing is started by this:

   ```
   docker tag walkforward:rollback-<old version> walkforward:prod
   docker tag walkforward:agent-rollback-<old version> walkforward:agent
   docker images walkforward
   ```

   `prod` and `agent` must now have the two old IDs. **If not, or if you stop here:** the new version still runs, but the next `up` or `run` would use the old one. So give the names back to the running version ([steps](#after-a-build-by-mistake-the-right-image-names-back)).
6. **Start the old version,** without a build:

   ```
   docker compose --profile services up -d --no-build --force-recreate retrainer runner collector dashboard
   docker compose --profile agent up -d --no-build agent
   ```

   Interrupted, or only some services changed? Repeat both lines, before 08:30: until then two versions may run side by side, or a service may be off.
7. **Did it work?** Two minutes later:

   ```
   docker inspect -f '{{.Name}} {{.Image}} {{.State.Status}} {{.RestartCount}}' walkforward-{runner,collector,retrainer,dashboard,agent}-1
   docker compose --profile services ps
   docker compose run --rm -T cli paper status | diff ~/.walkforward-backups/status-before-back.txt -
   tail -n 5 logs/alerts.log
   ```

   - All five are `running` with 0 restarts, the four services with the `<old image ID>`, the agent with the `<old agent image ID>`. Runner, collector and retrainer are `healthy` (`starting` is normal in the first two minutes).
   - `diff` shows only the line `heartbeat`. The newest alert is `paper runner started`, with `ready` for all four sleeves.
   - **When to stop:** a sleeve is `HALTED` or `NOT ready`, orders or positions differ, or a service is still `unhealthy` after five minutes. Don't `resume`. Stop the services (`docker compose --profile services --profile agent stop`) and [find the cause first](#find-the-cause-first). This costs nothing while the market is closed. But from the next open on nothing guards the positions while the services are off, not even the loss limit: only stops and sales already at Alpaca work.
8. **Afterwards:** make the new record for the next restart (`bash ~/.walkforward-backups/outage/before.sh record`; the last line must begin with `RECORDED`). Write date, reason and image IDs into [deployments](progress.md#deployments-since-the-night-of-2026-12-23). Keep all image names. The order books stay as they are; nothing is copied back. `main` still holds the newer code, so again build nothing. There are no steps here for going forward again: that is an installation, with its own rehearsal.

## After a build by mistake: the right image names back

**Not tried as a whole.** `docker tag` itself was used at every deployment since 2026-12-26. It only moves a name: it starts and stops nothing. So steps 1 to 4 are allowed at any time, also in market hours and with orders waiting, but not while an installation or a rehearsal runs. Steps 1 to 4 work in PowerShell and in Git Bash; step 5 needs **Git Bash**.

1. **Is the build still running?** Stop it with Ctrl+C. Until step 4 is done: no `docker compose up`, no `docker compose run`, no `make`. `stop`, `start` and `restart` keep the image of each container. Delete no images (`docker image prune -a` would also delete those for the way back).
2. **Look.** This only reads:

   ```
   docker inspect -f '{{.Name}} {{.Image}} {{.State.Status}}' walkforward-runner-1 walkforward-collector-1 walkforward-retrainer-1 walkforward-dashboard-1 walkforward-agent-1
   docker images walkforward
   ```

   The right IDs are in [deployments](progress.md#deployments-since-the-night-of-2026-12-23), at the deployment of the version marked **running** (b142bb8: `ae2088db8a74` for the four services, `a766471c68e9` for the agent). The first command shows them in full length, after `sha256:`; compare the first 12 characters. Note every container that has another ID or is missing, for step 5.
3. **Move the names back.** The rehearsed images also have the names `new-<running version>` and `agent-new-<running version>`. After going back to an older version these are `rollback-<version>` and `agent-rollback-<version>`. Do they have the right IDs? Then:

   ```
   docker tag walkforward:new-<running version> walkforward:prod
   docker tag walkforward:agent-new-<running version> walkforward:agent
   ```

   Is such a name missing? Look for the ID with `docker images -a`, which also lists images without a name. It is there? Then use the ID: `docker tag <image ID> walkforward:prod`, and the agent's for `walkforward:agent`. Not there either: stop, start nothing, and [find the cause first](#find-the-cause-first).
4. **Did it work?** `docker images walkforward` shows the right ID at `prod` and at `agent`. The image built by mistake then has no name (`docker images -a` shows it as `<untagged>` or `<none>`): leave it. The name `dev` (from `make build`, `make test` or `make lint`) belongs to a test image that no service uses.

   **Did all five containers have the right ID in step 2? Then this is the end:** the new image never ran.
5. **A container had another ID?** Then an image that nobody rehearsed runs there; that happens with `up --build` and with `make ...-up`. The names alone don't change it.
   - *Only the dashboard:* it only reads. `docker compose --profile services up -d --no-build --force-recreate dashboard`, at any time.
   - *The runner:* halt first if wrong orders could go out, and always before 09:20 of the next trading day if the comparison below isn't done: `touch data/live/STOP`. What it does and when it may go: "[What to do at a critical alert](#what-to-do-at-a-critical-alert)".
   - *Runner, collector, retrainer or agent:* compare the code. This only counts if the project folder hasn't changed since the build (no `git pull`, no edit):

     ```
     git status --short
     git diff --stat <running version> -- walkforward configs Dockerfile docker-compose.yml .dockerignore pyproject.toml uv.lock
     ```

     - *The first prints nothing, and the second nothing or only files known to change nothing for the services:* it was built from the same code, though perhaps on newer base packages. (On 2026-12-31 these were four files: two study configs, `docs_check.py`, and comments in `protected_paths.py`.) Wait for a time allowed in [Go back to the version before](#go-back-to-the-version-before); its other conditions don't apply, because the version stays the same. Do its steps 2 and 4. A `STOP` file from above or a held sale is no obstacle here. Then `docker compose --profile services up -d --no-build --force-recreate <service>` (for the agent `docker compose --profile agent up -d --no-build agent`), then its step 7 with the right IDs of step 2 here. End the `STOP` file only after that.
     - *Anything else is printed, or the folder has changed since:* there are no steps here. Leave the runner halted. Somebody who knows the code must see what the other version may have written, and whether the running version can read it.

## Deploy the added corporate actions (once)

**Done on 2026-12-24 with version 791ee63** (`docs/progress.md`, "Deployments"). The steps stay here for a computer that is set up again, and because steps 4 to 6 come back whenever the added corporate actions or the known losses change. **Steps with `build` or `--build`: only with a rehearsed version** (top of this page).

Keep this order: an older retrainer copies the actions that a new run used into the agent's registry, and they can name reserved companies. Don't start while an evening job runs, and be done with step 6 before the research agent's next run (Sun, Mon, Wed and Thu, 20:00).

1. First pull the merged version on this computer: the older `reserve check` doesn't look for these files and would pass without them. Then put the two files for reserved companies in place: `data/reserve/added_actions.yaml` and `data/reserve/known_losses.yaml`. They never go into git.
2. `uv run python -m walkforward.data.reserve check` must end without `error`.
3. Rebuild and restart the retrainer: `docker compose --profile services up -d --build --force-recreate retrainer`. This also builds the image that steps 4 to 6 use.
4. Rebuild the table of tickers that stopped trading, in the container and not with `uv run`: `docker compose run --rm cli universe broad endings`. A red warning about `known_losses`: stop and [find the cause first](#find-the-cause-first). `PermissionError`: a job is reading the file; repeat the command when none runs. With the old table a run books losses that nobody had, and they stay in the registry.
5. Renew the research agent's copy: `docker compose run --rm cli agent snapshot` (about 10 minutes). It is good only if it ends with `research snapshot through <date>` and `data/research/SNAPSHOT.json` has a new time.
6. The other services: `docker compose --profile services up -d --force-recreate runner collector dashboard`. Then the agent: **build first, replace second,** because replacing it during a run stops that run:

   ```
   uv run wf agent settings
   docker compose --profile agent build agent
   docker compose --profile agent up -d --no-build agent
   ```

   The last line only before 19:58 on an evening on which the agent runs, or after its run has ended.
7. Only now start the first new backtest, study or training.

**A failed step 4 or 5 does not stop the agent.** The older copy still passes the agent's check, so the agent would work with the old table and book false losses. If either isn't finished ten minutes before its run, stop it yourself: `docker compose --profile agent stop agent`. After a good step 5: `docker compose --profile agent up -d --build agent`. If that is after 20:00, tonight's run is skipped, without an alert.

## Deploy the late corporate actions (once)

**Done on 2026-12-25 with version d64d2cb** (`docs/progress.md`, "Deployments"): services from 14:01 to 14:06 ET, rows added at 14:03. Before it, dividends that are paid after the day of the request were lost ([progress](progress_archive.md#dividends-that-were-never-stored-2026-12-25-merged-with-pr-95-running-since-deployments), "Dividends that were never stored"). No order was sent and no position changed. The steps stay here as a record, and because of step 7.

**Together with the end of the two model shadows** (PR #97, [entry](research_journal/2026-12-23-model-shadows-reading.md)): the added dividends change what they calculate, so both changes were deployed at once. No comparison of the shadows was needed.

1. **Keep the old file first,** in Git Bash: the new version adds missing rows by itself as soon as one of its jobs asks. If `mkdir` says that the folder exists, stop: a copy is already there, and `cp` would overwrite it.

   ```
   mkdir ~/.walkforward-backups/late-actions && cp data/actions/actions.parquet ~/.walkforward-backups/late-actions/
   ```

2. **Deploy the new version** to all services: first `git pull` in the project folder, then in the order retrainer, runner, collector and dashboard, agent (commands: steps 3 and 6 of the section above, not its steps 4 and 5). Afterwards `docker compose --profile services ps` must show them running, and the newest alert `paper runner started` in `logs/alerts.log` must say `ready` for all four sleeves (`paper status` doesn't show that). An older one would go on losing dividends.
3. **The services can stay on:** in the closed market they normally ask for no actions, no row can be stored twice under the same id, and step 5 shows a lost one. **Count first; this writes nothing** (about 110 requests, under a minute): `docker compose run --rm cli data recheck-actions --start 2026-07-01`. On 2026-12-25 it was: `missing: 609` (595 dividends, 12 other, 1 split, 1 spin-off), `changed: 242` (241 of them name changes that were stored in a shorter form), `gone: 1`. It ends with `nothing written (--write adds the missing rows)`. More missing rows are normal for each further day. If a job of the new version ran before this, fewer rows are missing. Many more changed or gone ones aren't normal: stop and [find the cause first](#find-the-cause-first). `--write` doesn't recognise an entry that Alpaca listed again under a new id; on 2026-12-25 none of the missing rows was one (checked on a copy: no split of the same stock within 60 days, no dividend of the same day and amount).
4. **Add the missing rows:** the same command with `--write`. It prints the counts once more, still with `missing: 609` (what it found), and ends with `missing rows added`. It only adds rows; what is changed or gone is counted, not touched. It can be repeated: a second run says `missing: 0`. The start in July is after the research cutoff, so no backtest changes; `--write` refuses an earlier one.
5. **Check:** the count of step 3 once more. It must say `missing: 0`; if not, repeat step 4. `changed` and `gone` stay as in step 3; they are not touched.
6. **Write it down** in the [second reading's entry](research_journal/2026-12-25-model-shadows-second-reading.md), "Repairs and breaks": date and time, the reason, and how many rows were added. The repair (step 4) had to be done before Mon 2026-12-28, 09:30, or the reading's start would have moved by the entry's rule. The note must be committed to `main`.
7. **Going back,** only if something is wrong with the new rows. In Git Bash:

   ```
   docker compose --profile services --profile agent stop
   cp ~/.walkforward-backups/late-actions/actions.parquet data/actions/actions.parquet
   ```

   Then start the services again as in step 2. The new version adds the last 30 days again by itself; only the version from before leaves them out. **That older version (c2de7bd; images `rollback-c2de7bd` and `agent-rollback-c2de7bd`) also starts the two model shadows again,** and its first evening job on a counted day (from 2026-12-29) ends the reading of 2028 for good. So build it with `paper.model_shadows: []` and leave `retrain.configs` filled ([what to keep](#the-model-reading-in-january-2028-what-to-keep)), and deploy it before you start anything. Its number is in `docs/progress.md`, "Deployments". Going back undoes the repair: write that into the entry too, as in step 6. `data/actions/changes.jsonl` can stay: no program reads it.

## Deploy the corrected dividends and the check for lost prices (once)

**Done on 2026-12-26, 12:13 ET, with version 5b18c82** (what was checked: [progress](progress.md), "Deployments"). No order was sent and no position changed. **The steps stay here as a record.** Don't repeat them for a newer version: since 2026-12-29 b142bb8 runs, and the images named here are older. **Step 8 no longer fits either:** the version before is now 5b18c82, kept as `rollback-5b18c82` and `agent-rollback-5b18c82`. For going back from b142bb8 use "[Go back to the version before](#go-back-to-the-version-before)", not these steps, and not while a sale is held back (alert `sales held back`).

**What it brought** (PRs #98, #96, #104, #107 and #118; [progress](progress.md), "Dividends that Alpaca lists wrongly" and "Buying power counted open purchases twice"; [archive](progress_archive.md), "Prices after a restore", "Warning if the champion changed unnoticed" and "Saved variables of another strategy"). All five are in the same version, so it was one deployment. It was done before Mon 2026-12-28, 09:20 ET, so that the municipal sleeve should send all of its 25 purchases (25 of 25 with a simulated broker; Alpaca itself will show it on Monday). The version before, d64d2cb, would send only 13 of them if Alpaca counts open purchases as its page says. **Until it was done, no other pull request with code, configs or Docker files could be merged:** the first command of step 4 would have printed something, and the tried images would no longer have fitted.

**When to go back, if it was needed:** at the times in "[Go back to the version before](#go-back-to-the-version-before)". It takes 5 to 10 minutes with the checks; each service is away for a few seconds.

**After a restart of the computer:** first check what runs (`after.sh start` must end with `THE SERVICES ARE BACK`, without a line `STOP`), and make up for jobs it names as missed. It compares with the last record. So make a new one after going back too (last point of step 7): with an old record `after.sh start` would stop at the next restart.

**Until it was done, nothing could be built** (and nothing is built in the project folder today either, see the top of this page): no `--build`, no `docker compose build`, no `make build`, `runner-up`, `collect-up`, `retrain-up`, `dashboard` or `agent-up`. The project folder can stand on a newer `main` than the running version. Then a build replaces the image `prod`, and the next `up` starts it without the checks below. `docker compose --profile services --profile agent stop`, `start` and `restart` keep the running version. So does the `up` in "Set up the backup", as long as nothing was built.

1. **Put the private file in place before the pull. Done on this computer** on 2026-12-25, 14:18 ET. Without it the new version stops research and training, and the services use only the public rows and warn. The older version doesn't read it. On another computer it comes back with `data/reserve`, if the daily backup is on; it is off until the owner sets it up, and until then the only copies are on this computer. If it is missing here, in Git Bash, in the project folder:

   ```
   cp ~/.walkforward-backups/doubledividends/dividend_corrections.yaml data/reserve/
   ```

2. **Pull** (`git pull` in the project folder) and check: `uv run python -m walkforward.data.reserve check`. It must end without `error`. The older version doesn't look for this file and would pass without it.
3. **Keep the running images and the state,** in Git Bash, before step 4. First only look:

   ```
   docker images walkforward
   docker inspect -f '{{.Name}} {{.Image}}' $(docker compose --profile services --profile agent ps -q)
   ```

   Runner, collector, retrainer and dashboard must have the ID of `prod` and `new-d64d2cb` (`fba7b7cb7068…`), the agent that of `agent` (`3a705c88cead…`). The agent-proxy has an image of its own, which doesn't change. If another ID is wrong: stop. If a tag `rollback-d64d2cb` or `agent-rollback-d64d2cb` exists already, somebody has begun before: never run the two `docker tag` lines below again, because they could put the new version under the name of the old one. With `fba7b7cb7068` and `3a705c88cead` behind these two names the way back is there: leave out the two lines and go on with the third. With any other ID: stop.

   ```
   docker tag walkforward:prod walkforward:rollback-d64d2cb
   docker tag walkforward:agent walkforward:agent-rollback-d64d2cb
   docker compose run --rm -T cli paper status > ~/.walkforward-backups/status-before.txt
   cat ~/.walkforward-backups/status-before.txt
   ```

   Look at it: four sleeves, none `HALTED`, no `STOP`, 25 open orders of `muni_new_year` and 18 of `xs_reversal_long` (until Mon 2026-12-28, 09:20). Anything else: stop and find the cause first.

4. **Give the tried image the name `prod`, but start nothing yet.** On 2026-12-26, 02:31 to 02:45 ET, this version was tried with two images: `new-5b18c82` for the services and `agent-new-5b18c82` for the agent. They are on this computer. First check that nothing in them has changed since:

   ```
   git diff --stat 5b18c82 HEAD -- walkforward configs Dockerfile docker-compose.yml .dockerignore pyproject.toml uv.lock
   docker images walkforward
   ```

   (`README.md` and `LICENSE` are copied into the images too, but no service reads them, so a change there doesn't matter. The agent's instructions, the proxy's settings and the dashboard's theme aren't in the images: the containers read them from the project folder.)

   The first command must print nothing: then only documents have changed since. `new-5b18c82` must have the ID `77bd6bbaf12a`, `agent-new-5b18c82` the ID `09759f5d8be8`. Then:

   ```
   docker tag walkforward:new-5b18c82 walkforward:prod
   ```

   The services go on with the old version. The agent's image gets its name in step 6. If the first command prints something, or an ID is wrong: stop. The trial doesn't cover that version, and it must be repeated with new images. Don't use the images of the earlier trials: `new-6b4fd98` lacks PRs #104, #107 and #118, `new-7e0978c` and `agent-new-7e0978c` lack #118.
5. **Check for lost prices with the new version:** `docker compose run --rm cli data forget-lost`, without `--write`. It must say `nothing to forget` (so it did in all three trials on 2026-12-25 and 26). If it says anything else, or ends with an error: start nothing, go back with `docker tag walkforward:rollback-d64d2cb walkforward:prod`, and [find the cause first](#find-the-cause-first). Was a folder only moved? See [Stored prices are missing](#stored-prices-are-missing).
6. **Start the new version.** First the clock: these two times must be at most 3 seconds apart.

   ```
   curl -sI https://paper-api.alpaca.markets/v2/clock | grep -i '^date' ; docker exec walkforward-runner-1 date -u
   ```

   If they aren't, don't start: a runner that starts with a clock more than 5 seconds off halts its sleeves and cancels the 43 orders waiting for Monday, and `paper resume` doesn't bring them back. Stop the services (`docker compose --profile services --profile agent stop`), press "Sync now" in Windows (Time & language), restart Docker Desktop, compare again with `docker run --rm --entrypoint date walkforward:rollback-d64d2cb -u` instead of the second command, and only then go on:

   ```
   docker compose --profile services up -d --no-build --force-recreate retrainer
   docker compose --profile services up -d --no-build --force-recreate runner collector dashboard
   ```

   Then the agent, not during its run (Sun, Mon, Wed and Thu, 20:00). The first line adds the new protected files to its rules (three lines more in the trial):

   ```
   uv run wf agent settings
   docker tag walkforward:agent-new-5b18c82 walkforward:agent
   docker compose --profile agent up -d --no-build agent
   ```

   The last line only before 19:58 on an evening on which the agent runs, or after its run has ended.

7. **Compare before and after,** two minutes after the start, in Git Bash:

   ```
   docker images --no-trunc walkforward
   docker inspect -f '{{.Name}} {{.Image}} {{.State.Status}}' $(docker compose --profile services --profile agent ps -aq)
   docker compose --profile services ps
   docker compose run --rm -T cli paper status | diff ~/.walkforward-backups/status-before.txt -
   tail -n 5 logs/alerts.log
   ```

   - Runner, collector, retrainer and dashboard must have the ID of `walkforward:prod`, the agent that of `walkforward:agent`, and all must be `running`. The agent-proxy has an image of its own, which doesn't change. Another ID for one of the others: that service still has the old version; repeat its line of step 6.
   - Runner, collector and retrainer must be `healthy`. `starting` in the first two minutes is normal: look again.
   - **When to go back (step 8):** a service is `unhealthy` or restarts again and again after five minutes, a sleeve isn't `ready`, or `diff` shows other orders or positions. **If a sleeve is `HALTED`, don't resume it and don't go back yet:** its waiting orders are cancelled, in both versions. Stop the services (`docker compose --profile services --profile agent stop`) and [find the cause first](#find-the-cause-first): the order books come back from the copy of the last planned stop, as long as nothing was sent since.
   - `diff` may show only the line `heartbeat`. (`paper status` reads stored files and counts the open orders. It doesn't show whether the runner works.)
   - The newest alert is `paper runner started`, with `ready` for all four sleeves. No other new alert is expected. If `stored prices are missing` or `added corporate actions incomplete` comes: see its row or section below.
   - New is the file `data/live/champion_seen.json`. The first start writes it without an alert. `cat data/live/champion_seen.json` must show the same version of `xs_reversal_long` as the alert `paper runner started`. If the file is missing, trading goes on, only this check doesn't work: look in `logs/paper.log` for `the champion was not compared`, and [find the cause first](#find-the-cause-first).
   - Only after the next trading day's evening decision (16:20): `grep -c walkforward-state-of data/live/*/strategy_state.pkl` must show 1 for each sleeve that isn't halted. Until its first decision a sleeve's file doesn't say whose it is, and 0 is normal. No alert `saved state of another strategy not used` is expected.

   - After Mon 2026-12-28, 09:20: 25 purchases sent by `muni_new_year` (not every one fills at once), and no alert `order vetoed (buying_power)` from `muni_new_year`. Of the champion's 10 purchases the gross limit is expected to refuse about 8, as before: its sales haven't filled yet at 09:20. That gives no alert, only events `veto` in its order book. The event `sending` in each sleeve's order book shows Alpaca's buying power before every order. If purchases are missing, send nothing by hand: the strategy orders them again at the next two closes.
   - **The same day, as soon as the points for today are right** (don't wait for Monday), make a new record for the next restart. It only looks and writes a small folder; the last line must begin with `RECORDED`: `bash ~/.walkforward-backups/outage/before.sh record`. The copies of the order books stay in the folder of the last planned stop.

   Nothing else is rebuilt: not the table of tickers that stopped trading, not the agent's copy, and `recheck-actions` isn't needed.
8. **Going back,** from 5b18c82 to d64d2cb, and only to that: anything older starts the model shadows again. **Not while b142bb8 runs.** The times, the clock, the status and the commands are those of "[Go back to the version before](#go-back-to-the-version-before)", with `<old version>` d64d2cb and the IDs `fba7b7cb7068` for the services and `3a705c88cead` for the agent. After step 4 or 5 here only the first `docker tag` line was needed: no service had the new version yet. What was known about d64d2cb:

   - Keep the tags `rollback-d64d2cb` and `agent-rollback-d64d2cb`: a second try leaves out the two `docker tag` lines of step 3.
   - The project folder still stands on the newer version, so again no `up --build` afterwards.
   - `agent/settings.json` can stay: it only forbids the agent more files.
   - `data/live/champion_seen.json` can stay; d64d2cb doesn't read it. If the champion changes under d64d2cb, the next start of a newer version reports that once more.
   - The sleeves' `strategy_state.pkl` can stay; d64d2cb reads them. When it saves, the mark that names the strategy is gone until a newer version saves again.
   - The order books can stay. The new version writes a new kind of event, `sending`; in the trial d64d2cb's runner, `paper status`, daily review and dashboard read such a book without an error.
   - **Before Mon 2026-12-28, 09:20, going back has a price:** d64d2cb would probably send only 13 of the municipal sleeve's 25 purchases.
   - The private file can stay; d64d2cb doesn't read it. It counts the wrong dividends again as Alpaca lists them.
   - Prices and corporate actions that the new version fetched can stay: in the trial d64d2cb opened a copy that the new version had used.
   - After `forget-lost --write` (not part of this deployment) nothing needs to be undone: the list then no longer names what is gone, so the older version should fetch it again too. Not tried.
   - **Files are missing and not yet forgotten? Repair that first:** d64d2cb has no check for it and would decide on the few prices fetched since.

## What to do at a critical alert

**If in doubt, stop everything first.** Nothing new is sent and open purchases are cancelled. Positions stay, and so do stops and sales that are already at Alpaca:

```
docker compose run --rm cli paper halt
```

**Don't remove the STOP file too early.** This holds in every version from 5b18c82 on:

1. **Leave it there until 09:50 ET, and for at least 20 minutes.** Written after 16:20 or on a day without trading: until 09:50 on the next trading day. Sooner only if this morning's orders may go out after all.
2. **Did an alert say that Alpaca doesn't answer** (`cancel failed`, `broker error`, `paper job ... failed`)? Then perhaps nothing is cancelled yet, even if `kill switch` has come. Leave the file until 35 minutes after the last of these alerts: the same one is repeated only every 30 minutes. If that ends after the market's close (16:00 ET, on half days 13:00), leave it until 09:50 on the next trading day. Without internet no alert reaches you: look in `logs\alerts.log`.
3. **Then start again.** After `paper halt`: `docker compose run --rm cli paper resume --all`. After `paper halt --sleeve <sleeve>` leave `--all` alone: it would remove a file that somebody wrote for all sleeves. Look with `docker compose run --rm cli paper status`: if the sleeve is `HALTED` too, go to 4, else `docker compose run --rm cli paper resume <sleeve>`.
4. **Is a sleeve listed as `HALTED`, or still as `STOP`?** `paper resume <sleeve>` ends both. Don't run it before you know why; after a restore only once the order book is corrected. **With `held_order` in the reason, resume it on the next trading day at the earliest:** on the same day an intraday sleeve would send the order that got no answer after all.

**Removed too early?** Run `paper halt` again and start at 1. Why so long: a file that is gone again before 09:20 has stopped nothing, and a purchase that got no answer from Alpaca can go out after a stop of 10 minutes.

**What it costs:** the morning's orders that the stop cancels, sales too, don't come back; the strategy orders anew at a later decision. While the file is there, only stops and sales already at Alpaca protect you (table below). If it is still there at 16:20, or a sleeve is still halted then, the daily sleeves concerned decide nothing for the next morning. Resumed later that evening: `docker compose run --rm cli paper decide` between 16:30 and 20:00 ET makes it up.

**Two kinds of stop** (from version 791ee63 on; this holds for everything about halts on this page. **After a return to 8c8be8d it doesn't:** then both also cancel stops and other sales, and a halted sleeve doesn't check its loss limit and doesn't sell before the close):

| | You stop it: `paper halt` (a STOP file) | The sleeve halts itself: mismatch, loss limit, clock |
|---|---|---|
| Purchases | cancelled, none sent | cancelled, none sent |
| Stops and sales already at Alpaca | keep working, never for more shares than Alpaca shows | the same |
| New sales | none, also not at the loss limit or before the close. Only `paper flatten` sells | only to protect: at the daily loss limit, and for intraday sleeves before the close and, if shares were held over a night, from the open on. Not for a stock whose shares differ between the sleeve's book and Alpaca: a critical alert names it |

One exception for daily sleeves: at 09:45 their ordinary sales that haven't filled are cancelled as on every day, also during a halt. Exits of `flatten` and of the loss limit stay.

So after `paper halt` an intraday sleeve can hold shares overnight, without a stop, as its stops end at the close. To have nothing working at Alpaca at all: `paper halt`, then cancel the open orders on Alpaca's website.

`paper halt` works only while the runner is running. **If the runner is down, cancel the orders on Alpaca's website.** To start again: the steps above.

Closing positions: `docker compose run --rm cli paper flatten <sleeve>`. If it says `the fate of the order in <symbol> is unclear`, or `<symbol>: ... shares have no working exit`, that symbol is not closed: see `not everything could be closed` below. If it says `a split is listed`, it left that stock out on purpose: see `split listed for a held stock`; repeating `flatten` doesn't help while Alpaca shows the old number. It only knows splits that Alpaca lists today. Without an answer it says `splits could not be checked` and sells the number Alpaca shows: after a reverse split that can be too many. If closing doesn't work, use Alpaca's website: open the paper account, cancel all orders, then close all positions. The sleeve will then halt with a mismatch, which is expected. `paper halt` before or after `flatten` is fine: the runner leaves the exits working.

| The alert says | What it means | What to do |
|---|---|---|
| Any alert with `(late, first tried at ... UTC)` under its title | It didn't get through then, and the runner sent it again (from version 8c8be8d on) | Check first whether it is still true, and mind the times in it. The time in brackets is UTC, not New York |
| `<sleeve> halted`: reconciliation mismatch | Our order book and Alpaca disagree. Up to version 5b18c82 it can also be a false alarm: an order filled while the answers came in (seen on [2026-12-28](progress.md#the-first-session-with-5b18c82-2026-12-28)). From b142bb8 on it looks twice before it halts, which prevents the simple cases, not all | Compare with Alpaca's website. A split, a new symbol or a trade you made there yourself: see "Correct the order book" below. Anything else: [find the cause first](#find-the-cause-first). Resume only when you know why |
| `<sleeve> halted`: daily loss limit | The day's loss was too large; the sleeve has sent orders to close everything. Daily sleeves are checked every 15 minutes of the session, so this can come at any time of the day. A second look, a minute later (intraday: 5 seconds), must confirm it. Each exit goes out once, at a limit as far from the price as the sleeve's other orders (the champion 3%), and ends at the close. If something couldn't be sent, the sleeve tries again every minute until each position has an exit; those that already work get a new price after five minutes, or once the price is beyond their limit. If that isn't finished by the close, it goes on at the next open. `paper resume` ends it, and so does a STOP file | Check on Alpaca's website that it is flat. Read the daily review. Resume the next day at the earliest |
| `loss limit reached while halted` | (from version 791ee63 on) The sleeve had halted for another reason, and then lost too much. It has sent orders to close, except for a stock whose shares are in doubt | As for the daily loss limit. `not everything could be closed` names what is left |
| `loss limit reached under the kill switch` | (from version 791ee63 on) The loss is too large, but your STOP file holds everything back | Decide: `paper flatten <sleeve>` closes the positions. If you remove the STOP file while the loss is still too large, the sleeve closes them itself |
| `not fully protected` | (from version 791ee63 on) An intraday sleeve is stopped or halted, and its working stops and exits don't cover all shares of the stock named. Sent once a day for each stock | A sleeve that halted itself sells before the close, unless the shares are in doubt; under a STOP file nothing does. Not willing to wait? `paper flatten <sleeve>`, or set a stop on Alpaca's website (the sleeve's order book doesn't know that order: the sleeve halts, or stays halted, until it is gone) |
| `split listed for a held stock` | (from version 791ee63 on) A stock held over the night has its first day after a split. The sleeve noticed when its loss limit seemed reached, or when it was about to sell. (In paper it always shows the old number: see also "A split in a paper account".) While Alpaca shows the old number of shares, the stock gets no automatic exit, and the loss limit counts the new number. After a reverse split the alert also names the sleeve's orders that were cancelled because they were for too many shares, stops among them: the stock may have no stop now | Compare the shares on Alpaca's website. Better no `flatten` until they are right: after a split into more shares it leaves a rest, and a stock with a reverse split it leaves out and names. If you must be out, close the position on the website, with the number of shares it shows after the split. The sleeve will halt, as its order book has the old number. Then enter both, first the split with `--more-to-come`, then your sale ("Correct the order book" below) |
| `splits could not be checked` (warning) | (from version 791ee63 on) Alpaca didn't say in time whether a held stock has split today. The sleeve's exits went out all the same. Sent once a day | Look for a split of these stocks in the news. After a reverse split compare the shares on Alpaca's website: a sale may have been too large |
| `loss exit goes on` | (from version 791ee63 on) The daily loss limit tripped on an earlier day, and not every position got its exit then. The sleeve goes on selling | As for the daily loss limit. To stop it: `paper halt --sleeve <sleeve>`, or `paper resume <sleeve>` if it may trade again |
| `exit cancelled` | (from version 791ee63 on) A stopped or halted sleeve had a stop or sale for more shares than Alpaca shows (after a split, or a sale on the website), or than your open orders on the website leave. It was cancelled, so that it can't sell too much | Compare the shares on Alpaca's website; they may have no stop now. **An open order of yours there for the same stock?** Then only that order is left. Let it close the position, or cancel it and run `paper flatten <sleeve>` at once: our stop doesn't come back by itself. **No such order,** and you want to be out: close the position there. After any sale on the website enter what happened: "Correct the order book" below |
| `<sleeve> halted`: host clock is off | The computer's clock is wrong | "The computer's clock is off" below, steps 1 to 5 |
| `the computer's clock is off` (warning) | (from version c2de7bd on) The clock is more than 3 seconds off Alpaca's. Nothing has stopped yet, but beyond 5 seconds a sleeve halts at its next start check. Sent at most once a day for each kind of check: when a sleeve starts, at 07:30 and at 19:00 | Before 09:20: "The computer's clock is off" below |
| `<sleeve> halted`: `held_order` | Alpaca doesn't know an order that we sent, and it is not sent again: the sleeve is stopped or halted, the session is over, the order is from an earlier day, or it would sell more than we hold | Look for it on Alpaca's website and [find the cause first](#find-the-cause-first). Sent today: before the close it is sent again after `paper resume --all` and then `paper resume <sleeve>`, in this order. A good-till-cancelled order of an earlier day halts the sleeve again after every resume (no strategy sends these today) |
| `order never reached the broker` | An order got no answer and Alpaca still didn't know it on a later day. It is closed in our book and won't be sent again. Also an order without an answer that a check refused at the next try | Compare the position with Alpaca's website. If a sale is missing, the sleeve still holds the shares: [find the cause first](#find-the-cause-first). It doesn't come for an order that was already named in `sale without an answer not made`, `purchase without an answer not made` or `purchases not made` |
| `not everything could be closed` | `flatten`, the end-of-day close or the daily loss limit left something open, and the alert names it. **`the fate of the order in <symbol> is unclear`:** no answer came. The sleeve sends its own exits again by itself until the close, unless a STOP file is there. **`<symbol>: ... shares have no working exit`:** our book and Alpaca disagree about the shares (then nothing was sent: compare them on the website first; `flatten` sells what Alpaca shows), the order was refused, an older one isn't cancelled yet, an open order on the website for the same stock comes first (from version b142bb8 on: ours is then for the rest; if yours may sell everything, as one in dollars may, none of ours goes out and our stop stays at first; see `exit cancelled` for what ends it. Before that version our stop was cancelled and nothing sent), or a split is listed (then don't repeat `flatten`: see `split listed for a held stock`) | **The position may have no stop now:** `flatten` cancels it before it sends the exit, and that exit can be refused. The loss limit, the close at the end of the day and the sale of shares held over a night try again by themselves during market hours, unless a STOP file is there. After `paper flatten` by hand nothing does, so you must: run `paper flatten <sleeve>` again after a minute. It sends what is missing, but never more than the position. Still named? Look on Alpaca's website. An open order of yours there: cancel it and run `flatten` again at once, or let it close the position and then enter the sale ("Correct the order book" below). No order, but the position is there: first run `paper halt --sleeve <sleeve>`, so that the runner doesn't sell at the same moment, cancel any open order for it on the website, then close the position there. The old exit is then not sent again, also after a `resume`; the sleeve halts with a mismatch |
| `kill switch` | A STOP file is there. The alert names the stops and sales that keep working | Nothing, if you did it. Don't remove it too early (see the top of this section). `paper resume --all` removes the one for all sleeves, `paper resume <sleeve>` the one of a sleeve |
| `broker error`, `broker unavailable at startup`, `cancel failed` | Alpaca or the internet is down | Look at Alpaca's status page. The sleeve tries again by itself. After `cancel failed`, cancel the orders on the website |
| `<sleeve>: the strategy opens nothing` | (from version b142bb8 on) Today's code computes other features than the sleeve's model was trained on, or the check of that failed; the alert says which. The sleeve buys nothing, and its exits go on. Sent once a session | Nothing on Alpaca. Open positions are sold as usual, so nothing is urgent. This page has no steps for the repair: leave the sleeve as it is, and [find the cause first](#find-the-cause-first). If only the check failed ("the check failed" or "can't be read"), it is tried again at the next poll, and the sleeve may buy again without another message. The repair, by somebody who knows the code: the change of the features is undone, or the runner goes back to the image from before the deployment (none older than d64d2cb: those start the model shadows again; 5b18c82 and older don't have this check, so there the sleeve buys whatever the features are). A new model is only the last choice: it needs its own test first. Never write the files in `configs/features/checks/` anew to silence it |
| `stored prices are missing` | (from version 5b18c82 on) At its start the runner or the collector found none of the files of one kind of prices, or of the corporate actions, although `data/manifest.sqlite` lists them. Nothing was changed. Stops, the loss limit and `paper flatten` work, but no sleeve decides with these prices, so its planned sales aren't made either. If the files go while a service runs, this alert doesn't come. Instead a job fails with `LostFilesError` in the text (`paper job ... failed`, `collector end of day failed`, `retrainer job ... failed`) | "Stored prices are missing" below |
| `<sleeve>: the saved champion can't run in this sleeve` | (from version 791ee63 on) The strategy in `data/live/champion.yaml` doesn't fit the sleeve's options, or its config is missing. The sleeve is halted and keeps its positions, unless the daily loss limit sells them; the others run. If the alert says `NOT started`, nothing is watched there: use Alpaca's website | [Find the cause first](#find-the-cause-first): the alert names what doesn't fit. This page has no steps for correcting it, so the sleeve stays halted. If the champion trades within the day, its positions aren't closed before the close: `docker compose run --rm cli paper flatten <sleeve>` closes them. After the correction restart the runner, and only then `paper resume <sleeve>` |
| `champion changed` (warning) | The evening review has promoted a challenger or demoted the champion; the alert names both and the reason. The sleeve trades the new strategy from its next decision, and positions carry over until then | After a promotion nothing. After a demotion check the same evening whether the account's figure was right: "The champion was demoted" below. The history is in `data/live/journal.md` |
| `champion differs from the last start` | (from version 5b18c82 on) At its start the runner found another champion than at the start before, or another version of it, and no `champion changed` was finished for it. The alert says what differs (name, config or version), both champions, and which file sets it. Nothing was stopped, and orders go on. It comes once a change | **Only the version, at the first start after a deployment that touched the strategy's config or the form of all configs:** normal, nothing to do. **Somebody edited `data/live/champion.yaml` or `configs/` on purpose:** nothing, if the strategy is still the same. If it is another one, it starts without the old strategy's saved notes, and the alert `<sleeve>: saved state of another strategy not used` follows at its first decision. If that doesn't come, have somebody who knows the code look at the sleeve's `strategy_state.pkl`, and don't delete it: a file that an older version saved doesn't say whose it is. **Neither, or you aren't sure:** look in `data/live/journal.md` for a new line with `promoted` or `demoted` and these two names. *It is there:* the change follows the rules, but the runner stopped in the middle of it or couldn't record it. Check the registry's entry ("[A missing registry entry](#a-missing-registry-entry)"). The alert of the next row can follow at the next decision. *It isn't there:* `docker compose run --rm cli paper halt --sleeve xs_reversal_long` (the champion's sleeve) and [find the cause first](#find-the-cause-first). Its positions then stay, and the daily loss limit doesn't sell them while the halt lasts |
| `<sleeve>: saved state of another strategy not used` | (from version 5b18c82 on) At a decision the runner found variables saved by another strategy than the one the sleeve runs now: the runner stopped in the middle of a change of champion, or somebody wrote another strategy into `data/live/champion.yaml` or the sleeve's config. They were not loaded, and the file was renamed in the sleeve's folder; the alert gives its new name, or says that it couldn't be renamed and was replaced. It comes once. The new strategy starts afresh, as after a normal change of champion: when the alert comes, its first decision is already made, and its orders replace the old positions | **Somebody changed the strategy on purpose:** nothing. **`champion changed` came before, or `data/live/journal.md` has a new line with `promoted` or `demoted` and these two names:** the change follows the rules, but the runner stopped in the middle of it. Check the registry's entry ("[A missing registry entry](#a-missing-registry-entry)"); after a demotion it can be missing without another alert. **Neither, or you aren't sure:** `docker compose run --rm cli paper halt --sleeve <sleeve>` (the name in front of the alert) and [find the cause first](#find-the-cause-first). Do the halt at once if the sleeve trades within the day, otherwise before 09:20 on the next trading day, when the new strategy's orders go out. The positions then stay, and the daily loss limit doesn't sell them while the halt lasts. Don't rename the file back by hand while the runner runs |
| `demoted, but not in the registry: <old> -> <new>` | (from version 791ee63 on) The demotion holds: the sleeve has the new strategy now and trades it from its next decision, unless another alert says that it is halted. Only its entry in the research registry is missing, for example because another program had it locked. Until then the registry names the wrong champion | Nothing to do on Alpaca: "[A missing registry entry](#a-missing-registry-entry)" |
| `cost table broken` | (from version 8c8be8d on) An approved `data/costs/calibrated.yaml` has a mistake, which the alert names. The runner opens no positions, but exits, `paper halt` and `paper flatten` work. Entries that Alpaca has already accepted stay working. An entry that got no answer isn't sent again (a `held_order` warning, no halt). Sleeves that rotate sell without buying and drift into cash. No challenger is judged or promoted, but the champion can still be demoted. The retrainer trains nothing | Correct the file or move it out of `data/costs/`, then `docker compose restart runner retrainer`. If you need to close positions, do that first: it doesn't need the file. To cancel accepted entries: `paper halt`. Protective stops keep working, and no new exits are sent until `paper resume --all` |
| `Alpaca has blocked the account` | (from version 791ee63 on) Alpaca doesn't let this account trade. The sleeve buys nothing and still tries its exits, which Alpaca may refuse too. Sent once per block, and again after a restart | Look at Alpaca's website and your mail, and write to Alpaca's support. Buying starts again by itself when the block ends |
| `leftover under $1` | (from version 791ee63 on) A fraction of a share, too small for an order at Alpaca. Sleeves with whole shares can get one too, after a stock dividend for example | Nothing |
| `order not sent`: a fraction can't be a ... order | (from version 791ee63 on; only for a fraction of a share) The strategy asked for an order type that Alpaca doesn't take for fractions | The strategy has to be changed: it needs orders for the day |
| `no bars for <date>`, `no decision for <date>` | No orders were decided for the next open | The same day between 16:30 and 20:00: `docker compose run --rm cli paper decide`. Later: nothing. The next evening's job decides the missed day first, so its orders can go out one session late |
| `missed session: <dates>` | (from version 8c8be8d on) On those days a decision or an end of day never ran: the computer was off, asleep or busy, or the bars never came. Sent once per session, from 20:00 or when the computer is back | Decision: usually nothing, the alert names the evening that makes it up. If the alert gives a command for it, you can also run that yourself between 16:30 and 20:00. End of day: only if the alert gives the command, and only before the time in it (the next open, for example `before 2026-12-24 09:30 ET`). Later it would record that day's account under the old date: leave it missing |
| `orders not sent for <date>`, `paper job submit missed` | This morning's orders did not go out. Some of the sleeve's orders may have gone out: the alert gives the number that didn't. If Alpaca can't be reached at 09:20, the runner tries again every minute before 09:27, and this alert comes only after that. "Without an answer" in it: such an order may have arrived. After the open the runner looks for it and sends it, through every check, if Alpaca doesn't know it; what hasn't filled at 09:45 is cancelled, and what is still unknown then is not sent again. "None waiting" in it: the sleeve had no orders, but the loss check before the open did not run | Nothing today: don't send them by hand. This evening's decision gives them a new limit, and they go out tomorrow. If a stock has no price or may have split, its purchase is dropped and its sale is alerted: next row. Purchases still unsent after that are dropped, with a warning; the municipal funds' purchases are never sent late |
| `orders sent at a later try` (info) | (from version 791ee63 on) Alpaca could not be reached at first, or the runner was restarted. The checks and orders were made up before the open; the alert says how many orders went out. 0: none was waiting, or the checks refused them | Nothing |
| `(late, first tried at ...; perhaps a second copy)` in an alert | (from version 791ee63 on) The runner stopped while it was sending this alert again, so you may have it already | Treat it as one alert |
| `sales held back` | (from version b142bb8 on) A halt or a STOP file came between the evening's decision and 09:20. The unsent sales named wait; the unsent purchases are cancelled for good | Find out why it stopped. If all is well, `paper resume <sleeve>` (or `--all` for the STOP file of all sleeves) before 09:20 ET of the day in the alert: they go out then. Later they are cancelled. `paper correct` works meanwhile; it cancels the waiting sale of the stock you correct. A STOP file written after the evening's jobs is seen only at 09:20, without this alert: removed before that, sales and purchases go out as if nothing had been; still there, all are cancelled |
| `sales not made` | (from version b142bb8 on) These sales were cancelled because of a halt or a STOP file, so the positions stay | Nothing, if you can wait for the strategy or the holding limit. `paper flatten <sleeve>` closes every position of the sleeve now |
| `order in trouble` | (from version b142bb8 on) Alpaca rejected an order after accepting it, suspended it, or describes it in a way that doesn't fit our book. The alert says which, and how many shares traded. The other orders go on | Compare the order and the position on Alpaca's website. **Rejected:** a purchase is done with the shares it has; after a sale the rest of the position is still there. The strategy or the holding limit sells it later, `paper flatten <sleeve>` closes everything at once. **Suspended or unknown:** the check at 09:45 cancels it like any order still open; if that fails, cancel it on the website. **"Doesn't list it as open":** our book closes it after its day, with a second alert; look whether the position is as you want it. If it is a protective stop, the sleeve halts: use `paper flatten <sleeve>`, or cancel the old stop on the website and then set a new one there (while the old one is open, Alpaca may refuse a second sale of the same shares). **Rejected after a try without an answer:** as for "Rejected". **Doesn't fit our book:** [find the cause first](#find-the-cause-first) |
| `refused order was filled` | (from version 791ee63 on) An order got no answer, then a check refused it, for example because of a split, or its time ran out (at 09:45, with `buy_after_sells` after 09:40). But it had reached Alpaca and traded, in full or in part | A sale: the shares sold are gone from our book too, nothing to do; an unsold rest stays held. A purchase: the shares are in our book, and the strategy sells them as usual. After a split compare their number with Alpaca's website. If you don't want them: `paper flatten <sleeve>` closes **all** of the sleeve's positions; better leave this one to the strategy: selling it alone on the website halts the sleeve until the sale is entered ("[Correct the order book](#correct-the-order-book)") |
| `late exit not repriced` | (from version 791ee63 on) A late sale kept its old limit: the stock has no price this evening, or its close is far from the old one, perhaps after a split. Its number of shares may be wrong | Before 09:20: search the news for a split of the stock, and compare its shares on Alpaca's website with the order in the alert. **No split:** nothing. If the order is refused in the morning (`order vetoed (price_collar)`), the position stays; `paper flatten <sleeve>` closes it, and everything else the sleeve holds. **Split, or not clear:** `paper halt --sleeve <sleeve>` before 09:20 makes sure the order isn't sent. Leave the STOP file there until 09:50: the order is cancelled only at 09:20. Every other unsent order of this sleeve goes with it, and they don't come back after `paper resume`. With "no price tonight" in the alert this matters most: the price collar doesn't refuse that order in the morning, even after a split. Only the split check at 09:20 can stop it, if Alpaca lists the split and answers. Don't use `flatten` until Alpaca shows the new number of shares, or it may sell too many. Once Alpaca shows the new number the sleeve halts, and `paper resume` won't last until the split is entered: "Correct the order book" below |
| `order not sent: split or new symbol` | (from version 791ee63 on) Alpaca lists a split or a new symbol for this stock since the order's shares were counted. Only the orders in the alert were held back (cancelled, or unsent for today if that failed). "Could not be judged" there means that the check itself failed for this stock: [find the cause first](#find-the-cause-first), the exit doesn't go out by itself while that lasts | **A purchase of a stock the sleeve doesn't hold:** nothing. **A stock it holds:** the position stays. Compare its shares and its symbol on Alpaca's website with the alert. *Both unchanged:* nothing; the sleeve decides the exit again when the holding limit is reached, and from the third session after the split's day it goes out. *Unchanged, but the price has jumped as after a reverse split, or there has been no price since:* Alpaca may be late. Don't use `flatten`, it could sell too many; the alert comes every morning until Alpaca has entered the split or a price shows that there was none. *Changed:* the sleeve halts, because its order book has the old number or symbol. Enter the change: "Correct the order book" below |
| `exit after a split` (warning) | (from version 791ee63 on) The stock was split into more shares. The sale went out with the old number | Look after 09:45. Not filled, or a rest is left: nothing, unless the sleeve halts (its order book has the old number): then "Correct the order book" below |
| `exit sent in spite of a split or new symbol` | (from version 791ee63 on) Three sessions after a reverse split or a new symbol Alpaca still shows the sleeve's number and the symbol, and the price shows no split. So the sale was not stopped any more | Look at the position on Alpaca's website after the open. It must be gone, not negative. Negative: `paper halt --sleeve <sleeve>`, then [find the cause first](#find-the-cause-first) |
| `split not booked by Alpaca` | (from version 791ee63 on) A daily sleeve held a stock into its split, and Alpaca still shows the old number of shares at the new price. In paper that is normal: it never books splits. The account shows a false loss (after a reverse split a false gain), and the alert gives its size. It comes every evening until you confirm. Until then no challenger is judged, and the champion is demoted only if it fails with the amount and without | "A split in a paper account" below |
| `split check failed` | (from version 791ee63 on) Alpaca didn't say in time whether a stock has split. All orders went out unchecked; the alert names them | Look for a split of these stocks in the news. If one has split, cancel its order on Alpaca's website before 09:30, sales first: after a reverse split a sale can sell too many. A purchase of a new stock is only too small, or doesn't fill. A purchase of a stock already held can make the position up to twice as large as wanted, if Alpaca still showed the old number the evening before: cancel it too |
| `<n> purchases not made`, `... or not confirmed` (warning) | (from version 791ee63 on; off) Only for a sleeve with `buy_after_sells`: these purchases waited for the sales and did not get out by 09:40. The alert gives the reason of the last check, and the last problem if Alpaca could not be reached. They are cancelled and will not go out later. "No answer from Alpaca" ("not confirmed"): this one was sent and may have arrived. It is not sent again, and is cancelled if it turns up; if it has traded after all, `refused order was filled` comes, and that alert is the right one. "Arrived late": it turned up without a fill and was cancelled. | Nothing: the money stays in cash until the next rebalance. Buy nothing by hand. If it comes at every rebalance, [find the cause first](#find-the-cause-first) |
| `sale without an answer not made` | (from version 791ee63 on) A daily sleeve's sale got no answer, and at 09:45 or later Alpaca still did not know it. It is not sent again, so the stock stays held. If it turns up after all, it is cancelled. | Nothing. The strategy may sell the stock at its next decision, and otherwise the holding limit orders the sale on the evening in the alert, for the next open. Like every sale it needs its limit to be reached. Better leave it to the strategy: a sale on Alpaca's website halts the sleeve until it is entered ("[Correct the order book](#correct-the-order-book)"), and `paper flatten <sleeve>` closes **all** positions, this one too. The daily loss limit also still sells it |
| `order vetoed (buying_power)` (warning) | A purchase costs more, at its limit, than Alpaca lets the account spend, so it was cancelled. In versions without the change of 2026-12-26 ("Buying power counted open purchases twice" in [progress](progress.md); d64d2cb and 7e0978c lack it) it can also come without need: open purchases count twice, so a fully invested account under $2,000 can lose about half of a basket sent at once | Nothing at once: the strategy decides again in the evening. If it comes for many purchases of one morning, [find the cause first](#find-the-cause-first). In a version with the change, the event `sending` in the sleeve's order book shows Alpaca's figure before each order sent |
| `purchase without an answer not made` (warning) | (from version 791ee63 on) The same for a purchase | Nothing: the strategy may order it again at its next decision, this evening at the earliest |
| `no fill check for <date>`, `paper job fill_check missed` | Unfilled orders were not cancelled and may still fill | Cancel open orders of the daily sleeves on Alpaca's website |
| `not flat after the close` | An intraday sleeve still holds shares, for example because the computer slept over the close. They have no stop until the next open | Nothing: the sleeve sells them itself from the next open on (from version 8c8be8d on; what runs: `progress.md`, "Deployments". Before it: `paper flatten <sleeve>` once the market is open). It does so also if it has halted itself. Under a STOP file, or with the runner down, it doesn't: `paper flatten <sleeve>` once the market is open |
| `positions held over a close` | (from version 8c8be8d on) The market is open again and the sleeve is selling them, with a new price every minute. Until they are gone it buys nothing | Nothing. If they are still there after ten minutes, see "A position can't be sold" below. If `<sleeve> halted`: daily loss limit comes as well (a large gap at the open can do that), it goes on selling them the same way |
| `paper job intraday missed` | The intraday sleeves skipped at least one poll | Nothing; the next one follows within a minute. If it repeats: `docker compose restart runner` |
| `paper job warm_up missed` | The history wasn't loaded before the open | Nothing: it loads at the first poll, which blocks the other jobs for some minutes |
| `paper job review missed` | The daily review is missing | `docker compose run --rm cli review daily --date <date>` |
| `paper job digest missed` | The research agent's weekly digest is missing | `docker compose run --rm cli review weekly` |
| `paper job backup_check missed` | The age of the backup wasn't checked | `docker compose run --rm cli backup list` |
| `Daily review <date>` | The review found something serious | Read the text of the alert and the report in `reports/review/`; if it isn't clear, [find the cause first](#find-the-cause-first) |
| `no end of day for <date>` | The daily summary is missing or the job didn't finish, so the champion may not have been judged that evening | Before the next open: `docker compose run --rm cli paper eod --date <date>`. Later it would record that day's account under the old date: leave it missing. **Then read the summary it prints.** *It has a line with `DEMOTED` or `PROMOTED`:* the running service doesn't notice that and goes on trading the old strategy, without another alert. When the command has ended, `docker compose restart runner`, best before the next 09:20 and at the latest before 16:20. The message `paper runner started` must then name the new strategy behind `xs_reversal_long`, after a demotion `cash@...`. *It says `champion xs_reversal_long: ok`:* no restart. With fewer than 11 days in `data/live/xs_reversal_long/equity.jsonl` this means "not judged yet", not "judged and kept" |
| `paper job ... stalled` | A job hangs and blocks the others | `docker compose restart runner`, then look for new alerts |
| `paper job ... failed`, `startup failed`, `check for missed jobs failed` | A program error | During market hours: `paper halt` first if orders are involved. Then [find the cause first](#find-the-cause-first), starting with the text of the alert |
| `Daily review <date>` with "the retrainer has shown no progress" | One of its jobs hangs, or it is down: no refresh, snapshot, merge or backup | `docker compose logs --tail 20 retrainer` names the last finished job. Then `docker compose --profile services restart retrainer`; a missed job runs at its next time (the merge at once). A retrainer stopped on purpose is reported at each daily review until it runs again |
| `corporate actions not asked again` (warning, once a day) | (from version d64d2cb on) Alpaca didn't answer when asked again for the last 30 days. Trading goes on with the stored actions; a split or dividend entered late can be missing | Nothing for a day. If it comes on a second day: [find the cause first](#find-the-cause-first) |
| `dividend counted once or not at all` (warning) | (from version 5b18c82 on) Alpaca lists a new dividend twice, or a stock dividend's ratio as dollars, or (from version b142bb8 on) one payment both for each old and for each new share on the day of a split or stock dividend; the alert names it. Only one payment is counted, or none | Look at the company's announcement. If the count is right: nothing. If not, add the day with every payment and the source to `configs/dividend_corrections.yaml`; a reserved company's goes only into `data/reserve/dividend_corrections.yaml`, never into git. Then check, and rebuild or restart as in the row `added corporate actions incomplete` |
| `corporate action replaced` (warning) | (from version b142bb8 on) Alpaca listed a split or dividend twice, with another day or amount, and has now left out the first one in two answers in a row. The alert names both. Only the second counts now; `data/actions/changes.jsonl` keeps the first. It can be a mistake: two incomplete answers in a row are enough | Look at the company's announcement. If only the second is real: nothing. If both are real, change nothing in `data/actions`. A dividend: enter the day of the first with every payment, as in the row above. A split: this page has no step for entering it again. The first returns by itself if Alpaca lists it again within 30 days |
| `dividend listed on another day` (warning) | (from version b142bb8 on) A stored dividend is no longer listed, but one of the same amount is, on another day. Both still count, because a fund can pay the same amount again | Look at the announcement. If both were paid: nothing. If not, enter the wrong day with an empty `paid` list and the source in `configs/dividend_corrections.yaml` (a reserved company's only in `data/reserve/dividend_corrections.yaml`) and go on as in the row above for `dividend counted once` |
| `added corporate actions incomplete` (warning) | (from version 791ee63 on) `configs/added_actions.yaml` or `data/reserve/added_actions.yaml` is missing or has a mistake (from version 5b18c82 on also `dividend_corrections.yaml` in either folder); the alert says where. Trading and exits go on. Research stops, and no model is trained | Repair the file (those in `data/reserve` are in the daily backup, if it is on). Then `uv run python -m walkforward.data.reserve check`, and restart the service that sent it: `docker compose restart retrainer` (or `runner`, `collector`). If the mistake was in `configs/`, a restart isn't enough, as that folder is part of the image: stop there, it needs a build with a rehearsed version (top of this page). See the next row if a training was due |
| `retrainer job retrain failed`, with "added_actions" in the text | (from version 791ee63 on) The monthly training stopped because of such a file | Repair and restart as in the row above, then `docker compose run --rm cli retrain`. Without it the next training is on the first Saturday of the next month: after a stop in January, in February |
| `no recent backup`, `backups are set up wrongly`, `retrainer job backup failed` or `missed` | No good backup was made lately | See the next section |

### The champion was demoted

(checked in b142bb8, 2026-12-30, with a simulated broker) The alert `champion changed` says `demoted ...`, and the `Daily summary` has a line with `DEMOTED`. Without an earlier champion, `cash` takes over. Nothing is sold that evening. Orders decided before the demotion still go out at the next 09:20. `cash` decides at the next trading day's 16:20, and its sales go out at 09:20 on the trading day after that. Example: demoted on Thu 2026-12-31, decision on Mon 01-04, sales on Tue 01-05. A halted sleeve decides nothing: then `cash` sells only after a `paper resume`.

**Was the account's figure right?** Look the same evening: `equity` in the last line of `data/live/xs_reversal_long/equity.jsonl` against Alpaca's website and against `equity_at_close` in the same line (at most $43 apart up to 2026-12-29). Both use Alpaca's cash balance, so if that is false, they agree and are both false. Nothing checks a single figure for plausibility, so a false one demotes too. A false loss from a split has its own section: "A split in a paper account".

- **The figure was right: the demotion stands.** The steps below only correct a false figure. They are not a way around a true demotion.
- **Not sure:** change nothing, and [find the cause first](#find-the-cause-first), the same evening.
- **The figure was false:** whether the demotion is undone is a person's decision. **Two deadlines: step 1 before the next open, because it records the account as it is at that moment; the other steps before the 16:20 decision of the next trading day.** After 16:20 the sales of `cash` are stored and go out at 09:20, even if the old strategy is back. In this order:
  1. The same evening, once Alpaca shows the right figure and the runner's evening job is over (after the `Daily summary`; on a month's last session only after `stock universe refreshed` or `universe refresh failed`): `docker compose run --rm cli paper eod --date <session>`. It adds a second line, and the last line of a session counts. The command already runs with `cash`, so a warning `order parity mismatch` can come and means nothing here. Better not from 04:00 on the next trading day, when prices before the open count. On a month's last session do it before "The next month's stock list", or repeat that step afterwards.
  2. Check the new last line in `equity.jsonl`: the right session and the right figure. If not, stop here and [find the cause first](#find-the-cause-first).
  3. Does `data/live/journal.md` have an earlier line with `promoted` or `demoted`, or aren't you sure? Then stop here and [find the cause first](#find-the-cause-first). Otherwise `data/live/champion.yaml` didn't exist before the demotion (on 2026-12-30 it didn't): delete it.
  4. `docker compose restart runner`, best the same evening after the `Daily review` (17:30) or before the next 09:00, so that it interrupts no job. Without it nothing changes: the runner reads the file only at its start. The message `paper runner started` must name `xs_reversal_long@...` behind `xs_reversal_long`.
  5. Add a line about the undo to `data/live/journal.md` by hand.
- **Afterwards:** the whole record counts again. A false line that stays in the middle of the record no longer changes the total return once a right one follows. It demotes again only if it lies more than 15% below the highest line before it. A figure of 0 is worse: with it in the record no later loss is ever noticed, so it has to be replaced (step 1); after the next open it is a case for *Lower* below. The alert `champion differs from the last start` comes once and is expected. The registry keeps its entry `demote`. The strategy has forgotten its last rebalance and may pick new stocks at its next decision.
- **The false line can't be replaced any more** (the next session has opened): the 16:20 deadline stays. *Not more than 15% below the highest line before it* (a false $90,000 after $101,024, for example): if a person decides on the undo, steps 3 to 5 are enough, once Alpaca shows the right figure again. The whole record goes on counting, and no loss is forgiven. *Lower:* leave it to somebody who knows the code; there are no steps here. It takes a `champion.yaml` with `name`, `strategy_config`, `since` and `previous`, and a restart. The count of 10 results starts anew, and all earlier losses drop out of the check, so this too needs a person's decision. **`since` must not be the evening with the false figure:** the line of that date is the new starting point. After a false $80,000 a next right line of $100,000 would count as a gain of 25%, and a real loss of that size would go unseen. Take a later session with a right line.

### A missing registry entry

(from reading the code of b142bb8) The sleeve doesn't trade by this entry, but by `data/live/champion.yaml`. If it is missing, only the comparison with the champion in research reports and the promotion history are wrong. So nothing is urgent.

1. **Look:** dashboard, page "Champion & challengers", "Promotion history". The newest row must be the change in the last `promoted` or `demoted` line of `data/live/journal.md`: the same action and reason, about the same time.
2. **It is there:** nothing to do.
3. **It is missing:** no command adds it. Keep the text of the alert and the line of the journal, and don't write into `experiments/registry.db` by hand. Read the comparison with the champion in new reports as wrong until somebody who knows the code has added the entry.

### The champion is mostly in cash

Nothing is broken: this follows from how purchases are checked, and there is no alert for it. Shares being sold count until their sale has filled, so a full book leaves no room for new purchases, and the sleeve stays mostly in cash until its next rebalance. **Expected on Mon 2026-12-28:** probably only about 20% invested, more if old names are picked again. The next rebalance is traded on Thu 12-31. Nothing to do.

### The next month's stock list

The champion, its shadow with the volatility switch and the model sleeve choose from a list of 100 stocks that changes with each month's first session. The running version, b142bb8, doesn't build it in time, although `stock universe refreshed` sounds fine: without this step they decide with last month's list, for almost the whole month.

**When:** after the alert `stock universe refreshed` or `universe refresh failed` on the evening of the month's last session (the `Daily summary` comes earlier and isn't enough), and before 09:00 New York time of the new month's first session. Next: **before Mon 2027-01-04, 09:00.**

1. `docker compose run --rm cli universe build --end 2027-01-04` (always the new month's first session; without `--end` it doesn't help). The services keep running; nothing is restarted. It takes minutes and can be repeated.
2. Open `data/universe/universe.md`: its third line must say `to 2027-01-04`, and the next one `min 100, max 100`.
3. After that don't run `paper eod --date` for the old month: it would remove the new list again. If it happened, repeat step 1.

Too late? Build it anyway, and write down which sessions were decided with the old list. Tried on a copy with partly made-up prices, not in a container. A lasting repair is written, but not installed; no person has reviewed it.

### Stored prices are missing

Look at `data\bars` and `data\actions` first. Which case is it?

- **A folder was only moved or renamed:** rename it back in one step. No restart is needed. The first job that uses these prices then looks at every file once and can wait for it: about 51 seconds for the IEX minute bars, 20 for the SIP daily bars (measured in a container on 2026-12-25).
- **You have the files elsewhere and must copy them:** stop the services first (`docker compose --profile services stop`), and start them (`docker compose --profile services start`) only when the copy is complete. A start doesn't notice that a part is missing. While they are off, only stops and sales that are already at Alpaca work.
- **Only a part came back** (the error says `only a part of the files ... is back`), and the rest is gone: stop the services, rename `data\manifest.sqlite` to `manifest.old`, download as in step 8 of "Restore after a lost disk" without its first command, and start the services.
- **All files of a kind are gone:** `docker compose run --rm cli data forget-lost` shows which. The same with `--write` removes them from the list, after saving the old one as `data/manifest.before-forget-<time>.sqlite`. Then download as in step 8. No restart is needed.
- **They turned up after `--write`:** stop the services, rename `manifest.sqlite` to `manifest.old` and the saved list to `manifest.sqlite`, put the files back, start the services. What was fetched in between is fetched once more.

**Was the 16:20 decision missed?** Once the prices are there, the same day between 16:30 and 20:00: `docker compose run --rm cli paper decide`.

### A position can't be sold

An intraday sleeve holds a stock over a close and can't sell it, for example because its trading is halted (alerts `order vetoed (not_tradable)` and, critical, `not everything could be closed`). The sleeve tries again every minute and buys nothing until it is gone. The other sleeves go on as usual.

1. **Look at the stock on Alpaca's website.** Trading halted: wait. The sleeve sells it at its first poll after trading resumes. Nothing else is needed, even if that takes days.
2. **It trades, but the sleeve doesn't sell:** read the newest alerts of the sleeve, then `docker compose run --rm cli paper flatten <sleeve>`.
3. **Close it on Alpaca's website only if that fails too.** Run `docker compose run --rm cli paper halt --sleeve <sleeve>` first, cancel its open orders for this stock on the website, then sell. The sleeve's order book doesn't know that sale, so the sleeve halts with "reconciliation mismatch".
4. **After that, don't `resume` yet:** it would halt again at its next check. Write down the time, shares and price, and enter the sale (next section). Until then only this sleeve stands still.

### A held stock was delisted or taken over

Alpaca's paper accounts carry out no corporate actions ([staff, 2026-07-15](https://forum.alpaca.markets/t/corporate-actions-handeling/19325), naming splits and dividends), so the shares probably stay in the account and can't be sold. A user reports just that after a merger (same page, 2026-07-20, no answer). The sleeve's book and Alpaca then agree and nothing halts, but every sale is refused (`not_tradable`), and the position takes up room for purchases. **What to do:**

1. **Are the shares still on Alpaca's website?** If not, go on below this list.
2. **They are there: leave the position.** No command here removes it: `paper correct trade` refuses as long as Alpaca shows the shares, and `paper flatten` closes all the *other* positions of the sleeve. A daily sleeve goes on with its other stocks; an intraday sleeve buys nothing until the position is gone.
3. **Write down** the sleeve, the stock, the number of shares, the day and what holders got. There is no step here for getting the shares out of a paper account.

If Alpaca removes the shares (a live account should), the sleeve halts with "reconciliation mismatch". Then enter a sale at the price holders got ("Correct the order book", "You sold or bought on the website"). A price of 0 is refused, so a total loss needs a tiny price.

This comes from reading the code and those pages; it was not tried.

### A split in a paper account

(from version 791ee63 on) **Paper and live differ:**

| | Paper | Live |
|---|---|---|
| Dividend | Never paid. The evening summary names it (`ex-dividend`), for information only; one that is paid after its ex-date only from version d64d2cb on ("Deploy the late corporate actions") | Paid on the pay date, weeks after the ex-date |
| Split | Never booked: the old number of shares at the new price. The books agree, nothing halts, and `paper correct split` refuses | Booked on the payable day, by Alpaca's staff; for a split usually before the first day at the new price. Not seen here. The books then differ, the sleeve halts: "Correct the order book" |
| New symbol | Probably the old symbol stays and can't be sold: "[A held stock was delisted or taken over](#a-held-stock-was-delisted-or-taken-over)" | The books differ, the sleeve halts |

After the alert `split not booked by Alpaca`:

1. **Check the split in the news:** the day and the ratio. The amount is the missing shares times the official open of that day. "(estimated)" means that this open wasn't there yet, and the broker's price that evening, or the last price the sleeve traded at, stands in for it: wait an evening for the better figure. No later figure: work it out and add `--amount`.
2. **Confirm it:** run the command from the alert, look, and repeat it with `--write`. It also shows the share of the account. `--amount` may be at most 1.5 times the computed amount. A wrong one: enter it again, the last one counts. **If Alpaca books the split later,** the sleeve halts: enter it with `paper correct split`. The evening's alert (its title stays `split not booked by Alpaca`) then says "Alpaca has booked the split after all", also if you had confirmed an amount, and the hold is back: confirm `--amount 0`.
3. **The shares:** after a split into more shares, nothing: the strategy sells the old number, which is all there is.
4. **After a reverse split, in paper only:** the position looks many times too large, leaves no room for purchases, and its normal exit stays stopped without end. Run `docker compose run --rm cli paper flatten <sleeve>` in market hours, from the **next** session on (on the split's own day it leaves the stock out). It sells everything in that sleeve. In a live account never do this before Alpaca shows the new number: it could sell too much.

What this doesn't do: the account stays that much smaller, the comparison with the replay keeps the gap, and spin-offs and mergers aren't covered. Until you confirm, a champion that fails only without the amount stays, and no challenger can replace it, so don't leave it for weeks. If the stored list says nothing about the split, nothing is held back.

**If the evening's check itself fails** (`ex-dates failed`, or `ex-dates not known yet` in the summary), nobody is demoted or judged that evening; the next one decides. After three sessions in a row that ends, and the account's figures count as they are, with a possible false loss in them: so [find the cause first](#find-the-cause-first) on the first evening.

**Going back to a version before 791ee63:** it doesn't know `splits.jsonl` (5b18c82 and all others since 791ee63 do). The false loss counts again, also a confirmed one, and can demote the champion the same evening. So look first whether `data/live/<sleeve>/splits.jsonl` exists for the champion's sleeve and holds a split from the last year or since it became champion. The false loss could demote the champion, or help a challenger that is judged. If so, don't go back: there are no steps here for that case. The file stays and counts again with the newer version.

**`promotion failed` (critical, every evening):** nobody is promoted or demoted until it works again. One cause is a damaged `splits.jsonl` in the champion's sleeve: "[A damaged splits.jsonl](#a-damaged-splitsjsonl)". Don't delete it.

**Someone bought exactly the missing shares by hand:** the alert wrongly says that Alpaca booked the split. Enter that trade first; afterwards the amount waits for you again.

**Sources** (read through a summary, so check the wording before you quote it): the [documentation](https://docs.alpaca.markets/docs/paper-trading) says that paper doesn't simulate dividends. On splits, Alpaca's staff in the forum: [2024-06-10](https://forum.alpaca.markets/t/paper-account-nvda-stock-split-issue/14412) (support can sometimes book one by hand), [2026-03-14](https://forum.alpaca.markets/t/ped-reverse-split-not-handled-in-paper-accounts/18569), [2026-07-15](https://forum.alpaca.markets/t/corporate-actions-handeling/19325). That page's advice, a new account, doesn't suit here: the sleeve's order book would no longer match it.

**The project's own check, open:** up to 2026-12-24 no account had held a stock over an ex-date, so the missing entries proved nothing. The first case is MU: ex-date Mon 2026-12-28, 12 shares, $1.80, paid on 2027-01-13. They were held after the close on 2026-12-24 and, because their sale didn't fill, still on the morning of the ex-date. **On 2027-01-15** look in the champion's account under activities for a dividend. None is expected.

### A damaged splits.jsonl

(from reading the code of b142bb8, not tried) Trading, stops and the loss limit don't use this file, so there is no hurry of hours. But until it is repaired nobody is promoted or demoted, not even after a true loss. Each line is one entry, `{...}`; for the same `symbol` and `ex_date` the last line counts.

1. **Not between 16:00 and the `Daily summary`,** when the evening's job uses the file. Copy `data/live/<sleeve>/splits.jsonl` to another folder first.
2. **Open it in an editor and look for the line that is cut off or unreadable.** Can you read its `symbol` and `ex_date`, and does another, whole line have the same two? Then remove only the damaged line and save. **Otherwise change nothing** and [find the cause first](#find-the-cause-first): with the only line of a split gone, its false loss could count and demote the champion.
3. **Check and confirm again:** `docker compose run --rm cli paper correct equity <sleeve> <symbol> --ex-date <date> --reason "..."`. It reads the whole file and writes nothing. An error about the file: put the copy back, and [find the cause first](#find-the-cause-first). Is the amount right (`--amount`, if the damaged line shows another one)? Repeat it with `--write`.

### Correct the order book

(from version 791ee63 on) **For a split or a new symbol this is for live accounts:** paper books neither, so nothing differs there (see "A split in a paper account"). A sleeve halts with "reconciliation mismatch" when its order book and Alpaca show different numbers of shares. If you know why, enter it. This changes only the sleeve's book: it sends no order.

1. **Has the sleeve halted by itself** ("reconciliation mismatch")? `paper halt` alone isn't enough: the command then says `is not halted`. During market hours the runner compares the books about every 15 minutes, so wait for that alert. A STOP file doesn't prevent this halt, so leave it there; only the runner must be running. **Then look at Alpaca's website:** the shares, the symbol and, under activities, the date, the price or the cash paid. Is there still an open order in this account? Cancel it there, stops too. From then on the sleeve's other stocks have no stop either, until you `resume` and the strategy sets them again. So have the commands ready first, and don't leave it half done. If Alpaca doesn't answer after `resume`, the strategy waits, and the stops stay away until the check has passed.
2. **Two things happened to the same stock** (a split, then you sold on the website)? First check on the website that the split is booked there: with `--more-to-come` the command can't always notice that Alpaca is late. Then enter the split or the new symbol, with `--more-to-come`: it then accepts that Alpaca shows another number. Then enter the sale without it: after the last entry the shares must match. Each of the two is first shown, then written with `--write`.

   **Run the command that fits,** each with `docker compose run --rm cli` in front:

   | What happened | Command |
   |---|---|
   | Split, two new shares for one old | `paper correct split <sleeve> <symbol> 2:1 --ex-date 2026-12-23 --reason "..."` |
   | Reverse split, one new share for ten old | the same with `1:10`. If a fraction of a share was paid in cash, add `--cash-paid 190.00`; if Alpaca rounded it up to a whole share, `--rounded-up`; if the symbol changed on that day too, `--to <new symbol>` |
   | New symbol, same shares | `paper correct symbol <sleeve> <old> <new> --date 2026-12-23 --reason "..."` |
   | You sold or bought on the website | `paper correct trade <sleeve> sell 100 <symbol> --price 12.34 --at "2026-12-23 14:05" --reason "..."` (New York time; several trades of one stock as one, at their average price) |

3. **Read what it shows.** Nothing is written yet. The shares must equal Alpaca's, or it refuses. Look at the cash line too: a difference of more than a few dollars usually means a wrong price or amount.
4. **Repeat the command with `--write`.** The sleeve stays halted.
5. **Several stocks differ?** Enter each. Then `paper resume <sleeve>`; it checks everything again and halts if something is still wrong.

- **A mistake:** `paper correct list <sleeve>` shows the numbers, `paper correct undo <sleeve> <number> --reason "..." --write` takes one back. Then enter it again.
- **The cash for a fraction hasn't arrived:** use `--cash-paid 0`. When it arrives, a reconciliation warning about the cash may come. It stops nothing. The command can't enter the cash then, since it works only on a halted sleeve.
- **`the order book is in use: nothing written, try again`:** the runner was writing. Repeat the command.
- **It refuses with `the number from before the split`:** in paper Alpaca never books it: "A split in a paper account". Live, it is probably late. Wait until it shows the new number. Only if the website shows the split as booked, and your sale happened to leave just the old number: add `--sold-meanwhile`.
- **A split entered too early** (Alpaca was late and a part was already sold, which the command can't notice): `undo` it at once, and enter it again when Alpaca has booked it. Until then the loss limit, which also works during a halt, may take the difference for a loss and sell the sleeve's other stocks. After a `resume` the sleeve would only halt again.
- **`a split of ... on that day is already entered`:** each split goes in once. Was the first wrong? `undo` it.
- **`check --at`:** the sale is dated before the purchase. Usually a wrong day or hour.
- **The runner must already run this version** when you `resume`: one from before 791ee63 doesn't know the entries, sees the old number and halts again. The same after going back to such a version (which also counts false losses again: "A split in a paper account"). Nothing is lost or sent by that; the entries count again with the newer version.
- **After a new symbol** the strategy may not know the stock and then can't sell it. If it is still there the next evening: `paper flatten <sleeve>` during market hours, which closes everything in that sleeve.
- **It refuses because Alpaca doesn't list the split:** how soon Alpaca lists a split isn't known: try again the next day, then [find the cause first](#find-the-cause-first).
- **A takeover paid only in cash:** "[A held stock was delisted or taken over](#a-held-stock-was-delisted-or-taken-over)".
- **A spin-off, or an exchange into another security:** none of these commands fits. Leave the sleeve halted, and [find the cause first](#find-the-cause-first).

### The computer's clock is off

The computer's clock runs about 3 seconds a day fast, and Windows normally corrects it once a night, between about 01:15 and 02:30. If that fails once, it can be 5 seconds off by the next afternoon. A sleeve that is started, restarted or resumed then halts, and stays halted until you resume it. A sleeve that is already running isn't stopped by the clock.

1. **Look** (PowerShell; it changes nothing): `w32tm /stripchart /computer:time.windows.com /samples:3 /dataonly`. The number at the end of each line is the correction needed: `-02.31s` means that the clock is 2.31 seconds ahead.
2. **Correct it:** Windows Settings > Time & language > Date & time > **Sync now**.
3. **Look again:** it should be well under a second. If not, press "Sync now" again, and check that "Set time automatically" is on and the internet works.
4. **The warning comes again although step 1 shows under a second?** Then Docker's own clock is off. Restart Docker Desktop, outside of market hours and only after step 2: every sleeve checks the clock when it starts.
5. **A sleeve has already halted for it:** after steps 1 to 3, `docker compose run --rm cli paper resume <sleeve>`. It halts again for the clock? Then step 4, and resume once more.

The runner looks at 07:30 and 19:00 New York time every day, and whenever a sleeve starts. Each of the three can warn once a day. If Alpaca doesn't answer at 07:30 or 19:00, that check is skipped without an alert. After a start, a slow answer from Alpaca can cause a false alarm ("behind"): step 1 shows it. If the computer sleeps at 07:30, it looks when it wakes, until 09:00. A restart between about 23:00 and 02:30 can warn on a normal day too, just before Windows corrects the clock: look again in the morning.

### No recent backup, or a backup failed

No old backup is deleted while something is wrong, so there is no hurry of hours, but fix it within days. Try `docker compose run --rm cli backup run` and read what it says:

| It says | Do this |
|---|---|
| `the backup folder ... is not there` | Is the drive connected, and `BACKUP_DIR` in `.env` right? Then repeat the restart in "Set up the backup", step 2 |
| `too little space`, `No space left` | Make room on the drive |
| `BACKUP_PASSWORD ...` | Correct it in `.env`, then restart as in step 2 |
| `stayed locked or busy` | Try again in ten minutes. If it stays: `docker compose restart retrainer` |
| `rows are missing since the last good backup` | **Take this seriously:** data was lost, or an old file was put back. [Find the cause first](#find-the-cause-first). Only if you did it on purpose: add `--accept-lower-counts` |
| `is damaged (SQLite's integrity check failed)` | Stop the service that uses it, then "[A database is damaged](#a-database-is-damaged-the-disk-is-fine)". The older backups are your safety net |
| `state.json is missing` or `damaged` | Once, right after a restore: normal. Otherwise somebody deleted it. The backup compared with the newest archive instead; nothing to do |
| `none of the ... backups in the folder can be read` | Was the password changed? Then move the old backups to another folder of the cloud and run it with `--accept-lower-counts`. Only in the cloud? Choose "Always keep on this device". Else [find the cause first](#find-the-cause-first) |
| `dated in the future` | Set the computer's clock right. Then move the backups with a future date to another folder; nothing old is deleted until then |
| `took longer than 90 minutes` | The cloud folder doesn't answer: restart the cloud program and Docker Desktop, then try again |
| `held none of the earlier backups` | The folder is new or was emptied. If you didn't do that, look at the cloud's recycle bin |
| nothing wrong, it works | The computer was off or asleep at 18:15, or the retrainer was down: `docker compose --profile services up -d retrainer` |

If the retrainer doesn't start at all, Docker can't find the backup folder's drive. Connect it, or switch backups off (above). The runner doesn't need the folder and keeps trading.

## A run is refused: costs below the rules

*Built 2026-12-24, in the containers from version c2de7bd on.* `wf backtest`, `wf run` or `wf study register` stops with `costs below the rules: ...`. This isn't a fault and paper trading isn't affected: the run would have looked better than it could be in real trading. Nothing was run or counted as a trial.

| The message says | What to do |
|---|---|
| `... below ...`, for example `half_spread_bps 2 below 4` | Take the cost out of the run config. The normal one then counts |
| `... without a cost table` | Mid and small companies need a table: `costs: {tiers_file: configs/costs/us_stocks.yaml}`, for minute bars `us_stocks_intraday.yaml` |
| `the table by time of day on daily bars`, or `a run on minute bars needs a table by time of day` | Name the other table |
| Anything else | [Find the cause first](#find-the-cause-first) |

**An approved lower cost never gives an idea a second look at the holdout.** `wf evaluate` refuses it from version b142bb8 on ([SPEC](SPEC.md) §9.4).

If `wf evaluate` stops (from that version on), no look was used:

| It says | Do |
|---|---|
| `Earlier looks at other families; is one of them the same idea?` | Read the list. Only if none is the same idea, call it again with `--not-the-same-idea <run ID>` once for each run in the list, with its full ID. A missing, extra or shortened ID stops it again, and it says which |
| `run ... read other data than this version gives` | Data was corrected since the run, for example a dividend that belonged to another company, or the list of stocks changed for an earlier month. A run from before this version is also refused if a stock has joined the universe since. Repeat the run in research and look at its new result; if it still convinces you, evaluate the new run |
| `orders stocks before they join its list` | The strategy used later knowledge: it ordered a stock before the stock was on the list. Don't repeat the run as it is. The strategy must choose among the members of the day; its research result may be wrong too, so check it too (from version b142bb8 on) |
| `its idea already had one` | Leave it. Only you can allow another look, by a line in `configs/holdout_second_looks.yaml` for a really different idea, never for another cost. The steps are below the table |
| `was already evaluated`, `already had its look` or `holdout budget spent` | Leave it: no signed line helps. For the budget wait until next month |
| `the line for run ... doesn't count` | Commit the file, without changes left in it. In a container no line counts, because there is no git: see the steps below the table |
| `the ... service is using ...` | You called it outside the containers while the services run; Windows and the containers don't see each other's locks. Use `docker compose run --rm cli evaluate --candidate <run>`; it has the check by family from version b142bb8 on. Only if the look needs a signed line, follow the steps below the table. If it still says so 15 minutes after the stop, or with an age below 0, a clock was wrong: "[The computer's clock is off](#the-computers-clock-is-off)" |
| `another look was entered meanwhile` | Another call was faster. Call it again: it says whether this run may still have its look. A new look at another family stops it once more, because you haven't named it |

**A second look with your signed line** (only you decide this, never an agent, also not in away mode; not tried yet). **Only with b142bb8 or newer:** after going back to 5b18c82, `wf evaluate` in the containers knows only the key and the limit of four looks a month. At another cost or parameter step 1 then wouldn't refuse with `its idea already had one`, but could make the look and use it up.

1. Call `docker compose run --rm cli evaluate --candidate <run>`. It refuses with `its idea already had one` and lists the runs that count against it. Looks at other families may follow in the same list: they don't belong in the line.
2. Add a line under `allowed` in `configs/holdout_second_looks.yaml` (the file shows the form; take away the `[]`): `run_id`, `earlier` with **every** run that counts, `differs` and `signed`, all IDs in full. Commit it yourself.
3. On a day without trading and while no job runs: `docker compose --profile services --profile agent stop`. It also ends the dashboard and the agent; without the profiles it stops nothing and says nothing. Check with `docker ps` that none of them is left, and wait 15 minutes.
4. In the project folder: `uv run wf evaluate --candidate <run>`, with `--not-the-same-idea <run ID>` for each listed look at another family.
5. **Before you start the services again, check the clock** ([steps 1 to 3](#the-computers-clock-is-off)): a runner that starts more than 5 seconds off halts its sleeves. Then `docker compose --profile services --profile agent start`, and look whether all of them run.

**To allow an exception from the cost rules** (only you decide this, never an agent, and only with a measured reason such as real full-market spreads):

1. Get the config's hash, with its file name in place of `NAME`:

   ```
   uv run python -c "from pathlib import Path; from walkforward.config import config_hash, load_run_config; print(config_hash(load_run_config(Path('configs/strategies/NAME.yaml'))))"
   ```

2. Add an entry with `name`, `config_hash` and `reason` to `configs/costs/approved_lower.yaml`. Write the date and where the lower cost was measured into the reason.
3. Commit it yourself. The containers have their own copy of the file, so they know the entry only after the next rebuild.

The entry covers exactly this config: after any change to it, a new hash is needed. Its runs carry a note about the lower costs in the report, the summary and the leaderboard.

**To confirm an entry that an agent wrote:** write the date into its reason and leave the hash alone. **To withdraw one:** delete it. New runs of that config are then refused (unless you also take the lower cost out of it, which makes it a new config with the normal cost), and its stored runs rank last. A shadow of it goes on, because shadows aren't checked: decide about that separately.
