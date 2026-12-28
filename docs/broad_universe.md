# Broad universe (`us_broad`): how it is built and how good the data is

Built 2026-12-21. Research data only: no signal was looked at to build it. Code: `walkforward/data/broad_universe.py`
(rules), `broad.py` (pipeline), `endings.py`, `broad_cli.py`; config `configs/universe/us_broad.yaml`.

## Use

While the services run, `sweep`, `listings` and `fetch` go through Docker: `docker compose run --rm cli universe broad fetch` ([manual](manual.md#2-check-that-everything-works)).

```bash
wf universe broad sweep      # yearly bars of every 1-4 letter ticker (397 calls; resumes)
wf universe broad listings   # archived NASDAQ Trader symbol directories (names, ETF flags)
wf universe broad fetch      # daily bars and actions of the screened tickers (--plan only estimates)
wf universe broad build      # membership, offline
wf universe broad endings    # what holders got when each ticker stopped trading, offline
wf universe broad report     # quality.md and jumps.parquet, offline
wf universe broad missing    # members' price breaks that no action explains, offline; read it after each rebuild
```

Because of the company reserve (SPEC §9.4) a person runs `python -m walkforward.data.reserve extend` after each rebuild ([manual](manual.md#the-research-agent), "The company reserve").

A run config selects a band with `symbols: us_broad:mid` (also `large`, `small`; `us_broad:mid+core` adds
the core ETFs). The band name is part of the
existing `symbols` string, so no config field was added and existing hashes can't change (golden hashes in
`tests/research/test_cli.py`). `wf evaluate` accepts a band since a change built 2026-12-26, *not deployed*; before it stops with an error and
uses no look. The research agent's nightly snapshot gets the band files, cut at the research cutoff, since 2026-12-22 (deployed; first full run on 2026-12-22 checked, nothing after the cutoff found).

## Rules

- **Membership:** decided on the session before each month's first session, by 20-day average dollar volume;
  close >= $5, 60 sessions of history. `large` 1-100, `mid` 101-500, `small` 501-1500. The filters are about
  whether a name can be traded.
- **Dead tickers:** Alpaca's asset list omits many, so every 1-4 letter ticker was asked for. 5-letter tickers
  and share classes come from the archived directories and asset lists only.
- **Type:** from the last listing during a ticker's life. Funds, notes, warrants, units, rights, preferreds and
  shell companies are out; a shell becomes eligible after its merger. Unknown types stay in.
- **Lives:** zero-volume bars are dropped (Alpaca repeats a dead ticker's last price until the ticker is
  reused), and a gap of more than 20 sessions starts a new life with new history.
- **Renames:** two tickers with the same bars count once, under the one that lasts longest.
- **Actions of renamed companies:** Alpaca files bars under the latest ticker but actions under the ticker of the
  day (BALL's 2:1 split of 2017 is under BLL). `build` writes them to `inherited_actions.parquet` (401 splits,
  2,980 dividends) and band runs read them. A split is taken only if the bars show it.
- **Corrected actions** (`action_fixes.parquet`; band runs, and since a change built 2026-12-26, not deployed, runs on the top 100 and on fixed lists too): 427 rows filed under a kept ticker by the company
  that used it before are dropped (COR's dividends to 2021 were CoreSite's, its bars AmerisourceBergen's), and 39
  "splits" the bars contradict are only flagged (mostly spin-offs filed as reverse splits, NVS 2019-04-09).
- **Added actions** (`configs/added_actions.yaml`, every run, top 100 too): events that Alpaca doesn't list, each
  with a source that was read (splits, mergers, cash payments, and spin-offs, which are only flagged). Rows of
  reserved companies are kept beside the reserve list, not in the repo (SPEC §9.4).
- **Another company's history:** AQB's bars until 2017-01-06 are Intrexon's (XON). `own_history_from` in the config cuts
  them off, so AQB starts on 2017-01-19 and XON is a member under its own ticker. It applies from the next `build` on.
- **Share classes:** one per company and month, the most traded. The top-100 universe keeps both (GOOG/GOOGL).

## Quality

| band | members a month | distinct tickers | symbol-months of tickers that later stopped trading |
|---|---|---|---|
| large | 100 | 498 | 3.8% |
| mid | 400 | 1,746 | 10.2% |
| small | 1,000 | 3,997 | 18.3% |

129 months (April 2016 to December 2026).

Series ending per year, against SEC Form 25-NSE filings (delistings of any security). The columns count different
things: the project's include old tickers of renamed companies, the SEC's include notes, preferreds and funds.

| year | stock series ending | of these ever members | Form 25-NSE | naming "common stock" |
|---|---|---|---|---|
| 2016 | 371 | 94 | 807 | 534 |
| 2017 | 400 | 122 | 761 | 429 |
| 2018 | 399 | 126 | 829 | 405 |
| 2019 | 411 | 126 | 829 | 468 |
| 2020 | 330 | 113 | 902 | 376 |
| 2021 | 404 | 119 | 1,025 | 424 |
| 2022 | 432 | 139 | 994 | 612 |
| 2023 | 506 | 165 | 1,154 | 688 |
| 2024 | 494 | 139 | 852 | 492 |
| 2025 | 535 | 154 | 898 | 481 |
| 2026 | 413 | 125 | 966 | 463 |

- **Coverage checks:** of 230 S&P 500 removals since February 2016, 8 have no bars at the removal date (FBHS, MBC,
  STI, TFCF, TFCFA, Q, TE, SNDK). Of common stocks in archived directories, the share without a yearly bar for
  that year falls from 2.8% (2016) to 0.3% (2026).
- **Unknown type:** 39 symbol-months, 8 tickers (SICP 27, MFS 4, BATS 3, IIVI, MPSX, PCPL, RICE, SNPR 1 each).
- **Unexplained moves over 50%** (to 2026-06-18): 5,662 among tickers ever members, 680 of them while a member.
  Most sampled ones look like news on heavy volume. 112 of the 680 open at a round split ratio; a few are splits
  or mergers Alpaca doesn't list. Most of these are in the added actions since 2026-12-23. The counts are from before that.
  Nothing was removed; all are in `jumps.parquet`.

## Biases, by how much they could flatter a backtest

1. **How a dead ticker is settled is an estimate.** The engine closes the position on the session after the last one,
   at the last close less a loss (`endings.parquet`, rules in `walkforward/data/endings.py`):

   | cause | lives | loss |
   |---|---|---|
   | merger near the end | 672 | 0 |
   | hardly moved over the last 20 sessions | 308 | 0 |
   | name change to a ticker that trades on | 46 | 0 |
   | completed deal by the company's own 8-Ks | 138 | 0 |
   | bankruptcy by its own 8-Ks | 112 | 100% |
   | unexplained, or renamed to a ticker without bars | 198 | 30% |
   | known, listed with its reason: SIVB, FRC and two reserved | 4 | 100% |
   | the same: SPRT, LK, TTM and two reserved | 5 | 20% to 77% |
   | the same, nothing lost: a new ticker, or a payment worth the last close (one is reserved) | 42 | 0 |

   This is the stored table since its rebuild on 2026-12-24: 1,525 lives (as expected), 51 of them with an entry of their own
   (the last three rows; 51 expected). Before, it had 1,521, with 241 unexplained and 42 renames, and none of the cases without a loss.

   Alpaca lists almost no mergers before 2020, so 491 lives were "unexplained" at first and most of the 145 that ended
   while a member were plainly stock-for-stock deals (Aetna, Rockwell Collins). Since 2026-12-22 the company's 8-Ks
   around the last session decide where they can (`configs/universe/us_broad_filed_endings.csv`, one filing named per
   row; rule in `docs/research_journal/scripts/2026-12-22-filed-endings.py`).

   **Second pass, 2026-12-23.** An audit found that many of the 241 left were ticker changes or deals. The rule was fixed
   before looking at values: what a holder of one share received, at the first close after the last session, against the
   last close; under 5% counts as nothing lost, a pure ticker change always does; every change needs a source; the rest
   keeps 30%. 43 of the 241 were changed (42 to 0, TTM to 20%). Not searched: rows that closed under $3, and 119 rows
   that were not checkable in the copy used. Looked at and left at 30%: 28, because no price was found (LNW, now only
   in Sydney, and shares that went over the counter), on purpose (YNDX), or because they are other companies' and
   shells' lives far from any membership. So the 30% left is still too harsh for some.
   In the other direction, 20 of the lives booked at 0 were drawn at random, and all 22 of the 601 checkable ones with a
   wild last week were looked at. Nothing to change, but most were judged from known deal terms without looking up a
   source for each. Two were bought out with an extra right to later payments (FLXN, MTSR) and closed about 7% above the
   cash; what that right was worth is unknown.
   Of 95 stored band runs 11 booked a 30% loss, seven of them wrongly, with 0.01 of Sharpe or less. Among the studies
   that read this table directly no verdict can change through these rows (from stored files and upper limits, not run
   again).

   Renamed, the same share (loss 0): ABY, BSTI, CLNS, CMN, COOL, DDR, ESV, FRAC, GOV, HOL, HPT, HWAY, IIVI, MFS, MRKT,
   NCS, SNPR, SSS, SVMK, SYRG, TCB, TEGP, VNTV.

   Deals, conversions and one move over the counter (loss 0):

   | ticker | last session | what holders got, against the last close |
   |---|---|---|
   | CYBR | 2026-02-10 | Bought: cash and shares worth 408.74; last 408.85 |
   | FCAM | 2016-12-14 | Converted into shares worth 72.53; last 70.68 |
   | GG | 2019-04-17 | Bought: cash and shares worth 10.86; last 11.19 |
   | LION | 2019-06-28 | Bought: shares worth 31.35; last 30.97 |
   | LN | 2020-12-24 | Bought out: about 51.9 a share; last 51.98 |
   | ORBK | 2019-02-19 | Bought: cash and shares worth 65.93; last 65.77 |
   | QIHU | 2016-07-15 | Bought out: $77.00 an ADS, last 76.92 |
   | QUNR | 2017-02-28 | Bought out: $30.39 an ADS, last 30.41 |
   | RIC | 2017-11-22 | Bought: shares worth 9.21; last 9.60 |
   | SCOR | 2017-02-07 | Over the counter from 2017-02-08, first close 22.98; last 22.86 |
   | SGY | 2018-05-09 | Merged: one share of the new company, trades from 2018-05-10 |
   | SWFT | 2017-09-08 | Merged: shares worth 29.30; last 29.49 |
   | VALE.P | 2017-11-24 | Converted into shares worth 10.19; last 10.24 |
   | VECT | 2023-07-07 | Bought out: $17.00 a share, last 16.85 |

   TTM keeps a loss of 20%: $20.09 paid on 2023-09-27 after 43.68% Indian tax ($35.96 before it), last 25.14. The loss
   is that tax; it could be reclaimed in part or not at all, so it is kept.

   The source of every row is kept outside the repo, because successors and buyers can be companies of the reserve
   (SPEC §9.4).

   Four more ended while a large company and are listed with their arithmetic (a fifth is reserved):

   | ticker | last session, close | what holders got | source |
   |---|---|---|---|
   | TWC | 2016-05-17, 209.56 | $100 and new Charter shares worth 0.5409 old ones at 203.36: 210.00 | [Charter](https://corporate.charter.com/newsroom/charter-communications-time-warner-cable-and-bright-house-networks-complete-transactions) |
   | BXLT | 2016-06-02, 46.02 | $18 and 0.1482 Shire ADS at 190.04: 46.16 | [Shire's 8-K](https://www.sec.gov/Archives/edgar/data/0000936402/000110465916125387/a16-12719_2ex99d1.htm) |
   | YHOO | 2017-06-16, 52.58 | the same share, as AABA; opened at 54.00 on 2017-06-19 | [Altaba's 8-K](https://www.sec.gov/Archives/edgar/data/0001011006/000119312517206955/d389206d8k.htm) |
   | AABA | 2019-10-02, 19.63 | $22.74 in twelve payments from November 2020 to 2026 (17.02 by the end of 2021). Discounted at 5, 7 or 10% a year 20.6, 19.9 or 18.9. Not sellable in between | [Altaba](https://www.altaba.com/) |

   Still 30%, on purpose: YNDX (filed under NBIS; halted 2022-02-28 at 18.94, first close 20.00 on 2024-10-21) and
   SMCI (left Nasdaq on 2018-08-22, back in 2020). Neither was in the top-100 list then. By the rule above YNDX would lose nothing; it keeps 30% because holders could not sell for more than two years. SMCI went over the counter; what a holder could get there was not looked up. A fixed list that holds SMCI
   over August 2018, or YNDX/NBIS over February 2022, now books that 30%; before, it kept the shares through the gap.
   **The table was rebuilt on 2026-12-24, before any new run** (`docker compose run --rm cli universe broad endings`). With the one before, runs outside
   a band would have booked 30% on the companies without a loss, and that would have stayed in the registry. After any change to `known_losses`, rebuild it first. An entry in `known_losses` counts
   only if its `last_session` is exactly the life's last session; the rebuild warns about entries that match none.
   **Two files** (built 2026-12-23): `known_losses` in `configs/universe/us_broad.yaml` is public. A company that is
   reserved on its last session (SPEC §9.4) goes into `data/reserve/known_losses.yaml`, never into git
   (`configs/universe/known_losses.example.yaml` shows the form). The rebuild reads both. It stops if the second is
   missing or damaged where the reserve list is, or if a ticker is in both.
   `python -m walkforward.data.reserve check` checks that every row is in the right file.
   The table also serves the top-100 list, which still names four companies by a ticker that the bands drop as an earlier one:
   CCE ([CCEP](https://www.miaxglobal.com/alerts/2018/11/06/miax-options-and-miax-pearl-corporate-action-alert-coca-cola-european-partners)),
   DPS ([KDP](https://www.sec.gov/Archives/edgar/data/0001418135/000110465918044357/a18-16509_3ex99d1.htm); the $103.75 paid the next day is still in its last close, 123.66),
   DWDP ([DD](https://www.investors.dupont.com/news-and-media/press-release-details/2019/DowDuPont-Stockholders-Approve-Reverse-Stock-Split-Board-of-Directors-Determines-Reverse-Stock-Split-Ratio/default.aspx)) and one more, reserved.
   `wf universe broad endings` adds them as renames, loss 0, or with the ending of the later ticker if it stopped the same day.
   Of the 59 tickers of that list that had ended by May 2026, the other 55 were in the table.
   Report how much of a study's result comes from `delisted` exits.
2. **Missing splits.** A missing 2:1 split is a false -50% day, which a reversal strategy buys.
3. **Costs.** The default 4 bps a side is an assumption for far more liquid names, so band runs should use a cost table
   (`costs: {tiers_file: ...}`, SPEC §3.3): `configs/costs/us_stocks.yaml`, or `us_stocks_intraday.yaml` for
   intraday trades. The last `small` name trades at least $13M (2016) to $38M (2026) a day.
4. **Missing dead names**, not only in 2016-2018 (above), and companies whose history Alpaca lost (old SanDisk, old
   DuPont, whose 2016-17 bars are old Dow's). For some companies the stored history starts only after a bankruptcy or
   restructuring, so the fall before it is missing: HTZ (from 2021-11-09), GTX (2021-05-03), NE (2021-06-09), SDRL
   (2022-10-14), RAD (2019-04-22), UPL (2017-04-13), SPN (2019-12-26, never a member). An audit found them among about
   100 hand-picked names on 2026-12-22, so this is not a rate. It flatters strategies that buy falling mid and small caps.
   **The same after an exchange of the security:** when a company replaces its security under the same ticker, Alpaca drops the earlier history. Teva (TEVA) swapped its depositary shares for ordinary shares on 2026-09-14, so its
   daily bars start that day (65 so far) and the 60-session rule keeps it out of every band. Also TRP (bars from 2019-05-09), MT and NGG (2017-05-22), FCFS (2016-08-31) and CRC (2016-06-01).
   **Keep the cached bars:** downloading them again later can lose history in the same way.
5. **Types from a later listing.** A company that changed business is typed by its last name in that life.
6. **Common stocks left out by mistake** (found 2026-12-22, not fixed): about 430 member-months, nearly all in `small` (0.34% of its member-months, 0.36% of its turnover); under 0.02% in `mid` and `large`.
   - Names read wrongly: BNS (123 months; the directory calls it "Pfd 3 Ordinary Shares") and AMX (106; "representing the right to receive" is read as a subscription right).
   - A dotted ticker of four characters: BF.B (123).
   - Companies whose tangible equity units look like a shell company's units: CHNG (29), BTSG (14), NOVT (7), VSEC (5), SGYP (3).
   - SPCE (7 months in 2019-20, one of them in `large`), OAK (10) and a few others.
   - *To be decided once:* business development companies are treated unevenly. ARCC, PSEC and GBDC are out; FSK, OBDC and MAIN are in.

   The fix waits for the next planned rebuild, under a new table name: added members push others out near the edges of a band, so old runs would no longer reproduce.

**The older top-100 list** (`universe.parquet`) lacks 104 of its 12,300 slots with effective dates from 2016-04 to 2026-06 (0.85%) that belong to tickers missing from its candidates, above all ROKU (50 months, 2018-2024), X, VIAC, NKLA and EMC. `us_broad:large` has them.

**Effect on finished studies:** by judgement, not by running them again, no verdict is at risk from the faults in point 6, the exchanged securities or the older list.

## Minute bars (not fetched)

IEX minute bars, from the average month of already cached names at the same rank (few below rank 500, chosen for
being top-100 members at another time, so rough). Full history means August 2020 on for every ticker ever in the
band since then.

| band | member months only | full history of every member | API calls for full history |
|---|---|---|---|
| mid | about 5 GB | about 16 GB | about 54,000 (9 hours at 100 a minute) |
| small | about 9 GB | about 28 GB | about 105,000 (18 hours) |
