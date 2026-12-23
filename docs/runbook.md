# Runbook: backups, a lost disk, and alerts

For the owner. Everything here is paper trading: no real money is at stake. All times are New York time.

Type the commands in **PowerShell**, in the project folder (`cd C:\Repos\WalkForward`). Docker Desktop must be running.

- [Set up the backup](#set-up-the-backup)
- [Restore after a lost disk](#restore-after-a-lost-disk)
- [What to do at a critical alert](#what-to-do-at-a-critical-alert)

## Set up the backup

Once, about 15 minutes. Do it when the market is closed: on a weekday after 17:45, or on the weekend. Until step 2 is done, backups are off.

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

3. **Make the first backup.** It should take minutes (not measured yet with the real data) and ends with `read back ok`:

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

**Optional, two more lines in `.env`** (then repeat the restart in step 2): `BACKUP_RULES_FILE=./CLAUDE.md` for the project's rules file and `BACKUP_NOTES_DIR=C:/Users/<you>/.claude/projects/<project>/memory` for Claude Code's notes. Both are only read. Set `BACKUP_RULES_FILE` only while `CLAUDE.md` exists: otherwise Docker may create a folder of that name. Without them the backup says `not included: CLAUDE.md, notes`.

**Never in a backup:** `.env` and any other key file. **Also not in it:** market prices (they can be downloaded again), `data/collected/`, `reports/`, the one-off study data under `data/`, models that paper trading doesn't use, and everything that is on GitHub.

**To switch it off:** remove the lines from `.env` and repeat the restart in step 2.

## Restore after a lost disk

Take your time, and don't start the services early. The order matters: an old order book can send old orders.

1. **Prepare the computer.** Install Docker Desktop, Git and the cloud program. Wait until the backup folder is there again, and choose "Always keep on this device" for the newest backup. Get the project: `git clone https://github.com/Brandon-Allshouse/WalkForward.git C:\Repos\WalkForward`.
2. **Create `.env`** from `.env.example`. Make new keys on Alpaca's website, one pair for each paper account. Add `BACKUP_DIR` and `BACKUP_PASSWORD` as above, but not `BACKUP_RULES_FILE`: that one only after step 5, when `CLAUDE.md` is back. **Start no service yet.**
3. **Unpack the newest backup** into a new, empty folder. If it says "damaged", use an older one: put its file name in place of `latest`. The larger data is only in the files that end in `-full`.

   ```
   docker compose --profile tools build cli
   docker compose run --rm -v "C:/WalkForwardRestore:/restore" cli backup restore latest --to /restore
   ```

   **Keep what it prints:** the orders that were open at the time of the backup.
4. **Make sure that all services are off:** `docker compose --profile services --profile agent down`.
5. **Move everything** from `C:\WalkForwardRestore` into `C:\Repos\WalkForward`. If there are old folders of the same name, rename them first; never mix files of two dates. For the larger data, unpack the newest `-full` backup into another folder and copy only what is missing.
   If you do keep files of another date: is a sleeve's `oms.sqlite` older than its `strategy_state.pkl`? Then rename the `.pkl` file to `strategy_state.old`.
6. **Leave the file `data\live\STOP` alone.** The restore puts it there: while it exists, nothing is sent.
7. **Compare the open orders from step 3 with Alpaca's website**, account by account:

   | Marked | What it is | At Alpaca | What happens |
   |---|---|---|---|
   | `new` | Decided at 16:20, waiting for the next open. A backup from 18:15 normally holds some | Filled | The sleeve halts with "reconciliation mismatch". Normal after a restore: the order book is older than the account |
   | `new` | | Unknown, it was never sent | The runner cancels it at the first 09:20 or 16:20 of a trading day while the STOP file is there. After a resume before that, it is sent at the next 09:20, **even days late** |
   | `submitted` | Sent, the answer never came | Unknown | Sent on an earlier day, the usual case after a restore: the runner closes it in our book, never sends it again and alerts (`order never reached the broker`). Sent today: the sleeve halts (`held_order`), and **after step 9 it is sent again**, if the market hasn't closed yet |
   | any other | Was working at Alpaca | Filled or cancelled | The runner takes over what Alpaca says |

   **Is an open order from an earlier session than the last trading day, or marked `submitted` and unknown to Alpaca? Ask Claude before any `resume`.**
8. **Start the runner:** `docker compose --profile services up -d --build runner`. Compare positions and cash of each account with Alpaca's website. `resume` can't repair a "reconciliation mismatch"; ask Claude.
9. **Only when every account matches:** first remove the STOP file for all: `docker compose run --rm cli paper resume --all`. Sleeves that aren't halted trade again from now on; to keep one still, run `docker compose run --rm cli paper halt --sleeve <name>` before that. Then clear each halted sleeve: `docker compose run --rm cli paper resume <sleeve>`. In this order: while the STOP file is there, a sleeve can halt again at its next check.
10. **Start the rest:** `docker compose --profile services up -d --build`. Then make a new backup (`docker compose run --rm cli backup run`). It reports once that `state.json` is missing and that it compared with the newest backup; that is right after a restore.
11. Download the market prices again (README, "Download history"), and delete `C:\WalkForwardRestore`.

## What to do at a critical alert

**If in doubt, stop everything first.** This sends no new orders and cancels the open ones; positions stay:

```
docker compose run --rm cli paper halt
```

This works only while the runner is running. **If the runner is down, cancel the orders on Alpaca's website.** To start again: `docker compose run --rm cli paper resume --all`, then `paper resume <sleeve>` for each sleeve that it lists as halted.

Closing positions: `docker compose run --rm cli paper flatten <sleeve>`. If it says `the fate of the order in <symbol> is unclear`, or `<symbol>: ... shares have no working exit`, that symbol is not closed: see `not everything could be closed` below. If that doesn't work, use Alpaca's website: open the paper account, cancel all orders, then close all positions. The sleeve will then halt with a mismatch, which is expected. `paper halt` before `flatten` is fine: the runner leaves the exits working. A `paper halt` given more than 30 seconds after `flatten` cancels them.

| The alert says | What it means | What to do |
|---|---|---|
| Any alert with `(late, first tried at ... UTC)` under its title | It didn't get through then, and the runner sent it again (from version 8c8be8d on) | Check first whether it is still true, and mind the times in it. The time in brackets is UTC, not New York |
| `<sleeve> halted`: reconciliation mismatch | Our order book and Alpaca disagree | Compare with Alpaca's website and ask Claude. Resume only when you know why |
| `<sleeve> halted`: daily loss limit | The day's loss was too large; the sleeve has sent orders to close everything. While a `STOP` file is there, the limit isn't checked: the kill switch keeps positions | Check on Alpaca's website that it is flat. Read the daily review. Resume the next day at the earliest |
| `<sleeve> halted`: host clock is off | The computer's clock is wrong | Windows: Settings, Time, "Sync now". Restart Docker Desktop, then resume |
| `<sleeve> halted`: `held_order` | Alpaca doesn't know an order that we sent, and it is not sent again: the sleeve is stopped or halted, the session is over, the order is from an earlier day, or it would sell more than we hold | Look for it on Alpaca's website and ask Claude. Sent today: before the close it is sent again after `paper resume --all` and then `paper resume <sleeve>`, in this order. A good-till-cancelled order of an earlier day halts the sleeve again after every resume (no strategy sends these today) |
| `order never reached the broker` | An order got no answer and Alpaca still didn't know it on a later day. It is closed in our book and won't be sent again | Compare the position with Alpaca's website. If a sale is missing, the sleeve still holds the shares: ask Claude |
| `not everything could be closed` | `flatten`, the end-of-day close or the daily loss limit left something open, and the alert names it. **`the fate of the order in <symbol> is unclear`:** no answer came. The sleeve sends its own exits again by itself until the close, unless a STOP file is there. **`<symbol>: ... shares have no working exit`:** the order was refused, an older one isn't cancelled yet, or an order placed on the website already sells a part | Run `paper flatten <sleeve>` again after a minute: it sends what is missing, but never more than the position. Still named? Look on Alpaca's website. An open order of yours there: cancel it and run `flatten` again, or let it close the position. No order, but the position is there: first run `paper halt --sleeve <sleeve>`, so that the runner doesn't sell at the same moment, then close the position there. The old exit is then not sent again, also after a `resume`; the sleeve halts with a mismatch |
| `kill switch` | A STOP file is there. The alert names exits of `flatten` that keep working and those that were cancelled too | Nothing, if you did it. `paper resume --all` removes the one for all sleeves, `paper resume <sleeve>` the one of a sleeve |
| `broker error`, `broker unavailable at startup`, `cancel failed` | Alpaca or the internet is down | Look at Alpaca's status page. The sleeve tries again by itself. After `cancel failed`, cancel the orders on the website |
| `cost table broken` | (from version 8c8be8d on) An approved `data/costs/calibrated.yaml` has a mistake, which the alert names. The runner opens no positions, but exits, `paper halt` and `paper flatten` work. Entries that Alpaca has already accepted stay working. An entry that got no answer isn't sent again (a `held_order` warning, no halt). Sleeves that rotate sell without buying and drift into cash. No challenger is judged or promoted, but the champion can still be demoted. The retrainer trains nothing | Correct the file or move it out of `data/costs/`, then `docker compose restart runner retrainer`. If you need to close positions, do that first: it doesn't need the file. To cancel accepted entries: `paper halt`. It cancels every open order, protective stops too, and no exits are sent until `paper resume --all` |
| `no bars for <date>`, `no decision for <date>` | No orders were decided for the next open | The same day between 16:30 and 20:00: `docker compose run --rm cli paper decide`. Later: nothing. The next evening's job decides the missed day first, so its orders can go out one session late |
| `missed session: <dates>` | (from version 8c8be8d on) On those days a decision or an end of day never ran: the computer was off, asleep or busy, or the bars never came. Sent once per session, from 20:00 or when the computer is back | Decision: usually nothing, the alert names the evening that makes it up. If the alert gives a command for it, you can also run that yourself between 16:30 and 20:00. End of day: only if the alert gives the command, and only before the time in it (the next open, for example `before 2026-12-24 09:30 ET`). Later it would record that day's account under the old date: leave it missing |
| `orders not sent for <date>`, `paper job submit missed` | This morning's orders did not go out | Nothing today: don't send them by hand. This evening's decision gives them a new limit, and they go out tomorrow (*built 2026-12-23, not deployed yet:* until then they keep the old limit). If a stock has no price or may have split, its purchase is dropped and its sale is alerted: next row. Purchases still unsent after that are dropped, with a warning; the municipal funds' purchases are never sent late |
| `late exit not repriced` | *Built 2026-12-23, not deployed yet.* A late sale kept its old limit: the stock has no price this evening, or its close is far from the old one, perhaps after a split. Its number of shares may be wrong | Before 09:20: search the news for a split of the stock, and compare its shares on Alpaca's website with the order in the alert. **No split:** nothing. If the order is refused in the morning (`order vetoed (price_collar)`), the position stays; `paper flatten <sleeve>` closes it, and everything else the sleeve holds. **Split, or not clear:** `paper halt --sleeve <sleeve>` before 09:20 makes sure the order isn't sent. It also cancels every other unsent order of this sleeve, and they don't come back after `paper resume`. With "no price tonight" in the alert this matters most: the price collar doesn't refuse that order in the morning, even after a split. Only the split check at 09:20 can stop it, if Alpaca lists the split and answers. Don't use `flatten` until Alpaca shows the new number of shares, or it may sell too many. Then ask Claude: once Alpaca shows the new number the sleeve halts, and `paper resume` won't last, because our order book keeps the old one. No command enters a split yet; that is needed before real money |
| `order not sent: split or new symbol` | *Built 2026-12-23, not deployed yet.* Alpaca lists a split or a new symbol for this stock since the order's shares were counted. Only the orders in the alert were held back (cancelled, or unsent for today if that failed). "Could not be judged" there means that the check itself failed for this stock: ask Claude, the exit doesn't go out by itself while that lasts | **A purchase of a stock the sleeve doesn't hold:** nothing. **A stock it holds:** the position stays. Compare its shares and its symbol on Alpaca's website with the alert. *Both unchanged:* nothing; the sleeve decides the exit again when the holding limit is reached, and from the third session after the split's day it goes out. *Unchanged, but the price has jumped as after a reverse split, or there has been no price since:* Alpaca may be late. Don't use `flatten`, it could sell too many; the alert comes every morning until Alpaca has entered the split or a price shows that there was none. *Changed:* the sleeve halts, because our order book has the old number or symbol. Ask Claude: no command enters a split yet |
| `exit after a split` (warning) | *Built 2026-12-23, not deployed yet.* The stock was split into more shares. The sale went out with the old number | Look after 09:45. Not filled, or a rest is left: nothing, unless the sleeve halts (our order book has the old number): then ask Claude |
| `exit sent in spite of a split or new symbol` | *Built 2026-12-23, not deployed yet.* Three sessions after a reverse split or a new symbol Alpaca still shows our number and the symbol, and the price shows no split. So the sale was not stopped any more | Look at the position on Alpaca's website after the open. It must be gone, not negative. Negative: `paper halt --sleeve <sleeve>`, then ask Claude |
| `split check failed` | *Built 2026-12-23, not deployed yet.* Alpaca didn't say in time whether a stock has split. All orders went out unchecked; the alert names them | Look for a split of these stocks in the news. If one has split, cancel its order on Alpaca's website before 09:30, sales first: after a reverse split a sale can sell too many. A purchase of a new stock is only too small, or doesn't fill. A purchase of a stock already held can make the position up to twice as large as wanted, if Alpaca still showed the old number the evening before: cancel it too |
| `no fill check for <date>`, `paper job fill_check missed` | Unfilled orders were not cancelled and may still fill | Cancel open orders of the daily sleeves on Alpaca's website |
| `not flat after the close` | An intraday sleeve still holds shares, for example because the computer slept over the close. They have no stop until the next open | Nothing: the sleeve sells them itself from the next open on. (From version 8c8be8d on; what runs: `progress.md`, "Deployments". Before it: `paper flatten <sleeve>` once the market is open.) If it is halted or stopped, or the runner is down: `paper flatten <sleeve>` once the market is open |
| `positions held over a close` | (from version 8c8be8d on) The market is open again and the sleeve is selling them, with a new price every minute. Until they are gone it buys nothing | Nothing. If they are still there after ten minutes, see "A position can't be sold" below. If `<sleeve> halted`: daily loss limit comes as well (a large gap at the open can do that), the sleeve sent one exit and doesn't price it anew: run `paper flatten <sleeve>`, again if it doesn't fill |
| `paper job intraday missed` | The intraday sleeves skipped at least one poll | Nothing; the next one follows within a minute. If it repeats: `docker compose restart runner` |
| `paper job warm_up missed` | The history wasn't loaded before the open | Nothing: it loads at the first poll, which blocks the other jobs for some minutes |
| `paper job review missed` | The daily review is missing | `docker compose run --rm cli review daily --date <date>` |
| `paper job digest missed` | The research agent's weekly digest is missing | `docker compose run --rm cli review weekly` |
| `paper job backup_check missed` | The age of the backup wasn't checked | `docker compose run --rm cli backup list` |
| `Daily review <date>` | The review found something serious | Read the text of the alert and the report in `reports/review/`; ask Claude if it isn't clear |
| `no end of day for <date>` | The daily summary is missing | Before the next open: `docker compose run --rm cli paper eod --date <date>`. Later it would record that day's account under the old date: leave it missing |
| `paper job ... stalled` | A job hangs and blocks the others | `docker compose restart runner`, then look for new alerts |
| `paper job ... failed`, `startup failed`, `check for missed jobs failed` | A program error | Ask Claude with the text of the alert. During market hours: `paper halt` first if orders are involved |
| `Daily review <date>` with "the retrainer has shown no progress" | One of its jobs hangs, or it is down: no refresh, snapshot, merge or backup | `docker compose logs --tail 20 retrainer` names the last finished job. Then `docker compose --profile services restart retrainer`; a missed job runs at its next time (the merge at once). A retrainer stopped on purpose is reported at each daily review until it runs again |
| `no recent backup`, `backups are set up wrongly`, `retrainer job backup failed` or `missed` | No good backup was made lately | See the next section |

### A position can't be sold

An intraday sleeve holds a stock over a close and can't sell it, for example because its trading is halted (alerts `order vetoed (not_tradable)` and, critical, `not everything could be closed`). The sleeve tries again every minute and buys nothing until it is gone. The other sleeves go on as usual.

1. **Look at the stock on Alpaca's website.** Trading halted: wait. The sleeve sells it at its first poll after trading resumes. Nothing else is needed, even if that takes days.
2. **It trades, but the sleeve doesn't sell:** read the newest alerts of the sleeve, then `docker compose run --rm cli paper flatten <sleeve>`.
3. **Close it on Alpaca's website only if that fails too.** Run `docker compose run --rm cli paper halt --sleeve <sleeve>` first, wait until its open orders are cancelled, then sell. Our order book doesn't know that sale, so the sleeve halts with "reconciliation mismatch".
4. **After that, don't `resume`:** it would halt again at its next check, since no command enters a sale made on the website. Write down the time, shares and price, and ask Claude to correct the order book. Until then only this sleeve stands still.

### No recent backup, or a backup failed

No old backup is deleted while something is wrong, so there is no hurry of hours, but fix it within days. Try `docker compose run --rm cli backup run` and read what it says:

| It says | Do this |
|---|---|
| `the backup folder ... is not there` | Is the drive connected, and `BACKUP_DIR` in `.env` right? Then repeat the restart in "Set up the backup", step 2 |
| `too little space`, `No space left` | Make room on the drive |
| `BACKUP_PASSWORD ...` | Correct it in `.env`, then restart as in step 2 |
| `stayed locked or busy` | Try again in ten minutes. If it stays: `docker compose restart retrainer` |
| `rows are missing since the last good backup` | **Take this seriously:** data was lost, or an old file was put back. Ask Claude. Only if you did it on purpose: add `--accept-lower-counts` |
| `is damaged (SQLite's integrity check failed)` | Stop the service that uses it and ask Claude. The older backups are your safety net |
| `state.json is missing` or `damaged` | Once, right after a restore: normal. Otherwise somebody deleted it. The backup compared with the newest archive instead; nothing to do |
| `none of the ... backups in the folder can be read` | Was the password changed? Then move the old backups to another folder of the cloud and run it with `--accept-lower-counts`. Only in the cloud? Choose "Always keep on this device". Else ask Claude |
| `dated in the future` | Set the computer's clock right. Then move the backups with a future date to another folder; nothing old is deleted until then |
| `took longer than 90 minutes` | The cloud folder doesn't answer: restart the cloud program and Docker Desktop, then try again |
| `held none of the earlier backups` | The folder is new or was emptied. If you didn't do that, look at the cloud's recycle bin |
| nothing wrong, it works | The computer was off or asleep at 18:15, or the retrainer was down: `docker compose --profile services up -d retrainer` |

If the retrainer doesn't start at all, Docker can't find the backup folder's drive. Connect it, or switch backups off (above). The runner doesn't need the folder and keeps trading.
