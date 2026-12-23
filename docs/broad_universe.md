# Broad universe (`us_broad`): how it is built and how good the data is

Built 2026-12-21. Research data only: no signal was looked at to build it. Code: `walkforward/data/broad_universe.py`
(rules), `broad.py` (pipeline), `endings.py`, `broad_cli.py`; config `configs/universe/us_broad.yaml`.

## Use

While the services run, `sweep`, `listings` and `fetch` go through Docker: `docker compose run --rm cli universe broad fetch` (README, "Check that everything works").

```bash
wf universe broad sweep      # yearly bars of every 1-4 letter ticker (397 calls; resumes)
wf universe broad listings   # archived NASDAQ Trader symbol directories (names, ETF flags)
wf universe broad fetch      # daily bars and actions of the screened tickers (--plan only estimates)
wf universe broad build      # membership, offline
wf universe broad endings    # what holders got when each ticker stopped trading, offline
wf universe broad report     # quality.md and jumps.parquet, offline
wf universe broad missing    # members' price breaks that no action explains, offline; read it after each rebuild
```

Because of the company reserve (SPEC §9.4) a person runs `python -m walkforward.data.reserve extend` after each rebuild (README, "The company reserve").

A run config selects a band with `symbols: us_broad:mid` (also `large`, `small`; `us_broad:mid+core` adds
the core ETFs). The band name is part of the
existing `symbols` string, so no config field was added and existing hashes can't change (golden hashes in
`tests/research/test_cli.py`). `wf evaluate` does not accept a band yet: it stops with an error and uses no
holdout budget. The research agent's nightly snapshot gets the band files, cut at the research cutoff, since 2026-12-22 (deployed; first full run on 2026-12-22 checked, nothing after the cutoff found).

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
- **Renames:** two tickers with the same bars count once, under the one that lasts longest (HFC is DINO).
- **Actions of renamed companies:** Alpaca files bars under the latest ticker but actions under the ticker of the
  day (BALL's 2:1 split of 2017 is under BLL). `build` writes them to `inherited_actions.parquet` (401 splits,
  2,980 dividends) and band runs read them. A split is taken only if the bars show it.
- **Corrected actions** (`action_fixes.parquet`, band runs only): 427 rows filed under a kept ticker by the company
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
things: ours include old tickers of renamed companies, the SEC's include notes, preferreds and funds.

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
   | name change to a ticker that trades on | 42 | 0 |
   | completed deal by the company's own 8-Ks | 138 | 0 |
   | bankruptcy by its own 8-Ks | 112 | 100% |
   | unexplained, or renamed to a ticker without bars | 241 | 30% |
   | known loss, listed with its reason: SIVB, SBNY, FRC, OZON | 4 | 100% |
   | the same: LFIN, SPRT, LK, RDBX | 4 | 77%, 58%, 43%, 26% |

   Alpaca lists almost no mergers before 2020, so 491 lives were "unexplained" at first and most of the 145 that ended
   while a member were plainly stock-for-stock deals (Aetna, Rockwell Collins). Since 2026-12-22 the company's 8-Ks
   around the last session decide where they can (`configs/universe/us_broad_filed_endings.csv`, one filing named per
   row; rule in `docs/research_journal/scripts/2026-12-22-filed-endings.py`). What is left loses 30%: mostly foreign
   companies, too harsh on average, on purpose.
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
