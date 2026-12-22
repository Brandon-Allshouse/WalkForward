# Earnings filings for mid and small caps: mapping and coverage (2026-12-22)

`wf earnings broad map|fetch|status` extends the SEC 8-K Item 2.02 dataset from the 475 large-cap tickers to any
listing (ticker, first bar, last bar), delisted companies included. Data only: no returns or drift were computed.
The store is `data/earnings_broad/` (same format, acceptance times and `tradable_session` as `data/earnings/`,
which it never writes). Settings: `configs/earnings_broad.yaml`. A strategy reads it with
`earnings_config: configs/earnings_broad_store.yaml`.

## Coverage of the mid and small bands (run 2026-12-22)
Every ticker that was ever a member of the mid (rank 101-500) or small (501-1,500) band of `data/universe/us_broad`:
4,236 tickers with 4,263 lives, 1,425 of them delisted since. The store has 213,120 filings.

Measured month by month on the membership dates. **Company**: a validated company on that date. **6-K**: that company
is a foreign filer (6-K, 20-F or 40-F, no 10-Q or 10-K), which has no Item 2.02. **Filing**: of the months of
10-Q/10-K filers, those with an Item 2.02 filing in the 125 days before. "Live" includes 7 renamed tickers.

### Mid band
| Year | Months, live | Company | 6-K | Filing | Months, delisted | Company | 6-K | Filing |
|---|---|---|---|---|---|---|---|---|
| 2016 | 2,803 | 100.0% | 9% | 99.3% | 797 | 99.6% | 6% | 98.3% |
| 2017 | 3,816 | 100.0% | 9% | 99.2% | 984 | 99.4% | 4% | 97.5% |
| 2018 | 4,028 | 100.0% | 8% | 99.1% | 772 | 99.9% | 3% | 98.2% |
| 2019 | 4,137 | 100.0% | 8% | 99.2% | 663 | 99.5% | 3% | 98.4% |
| 2020 | 4,212 | 100.0% | 8% | 99.3% | 588 | 99.8% | 5% | 97.1% |
| 2021 | 4,313 | 100.0% | 9% | 98.7% | 487 | 97.9% | 7% | 95.5% |
| 2022 | 4,438 | 100.0% | 9% | 99.1% | 362 | 96.7% | 2% | 99.4% |
| 2023 | 4,518 | 100.0% | 8% | 99.2% | 282 | 98.2% | 1% | 98.9% |
| 2024 | 4,625 | 100.0% | 8% | 99.5% | 175 | 99.4% | 1% | 99.4% |
| 2025 | 4,669 | 100.0% | 7% | 99.3% | 131 | 98.5% | 6% | 99.2% |
| 2026 | 4,725 | 100.0% | 8% | 99.1% | 75 | 96.0% | 3% | 100.0% |
| **All** | 46,284 | 100.0% | 8% | 99.2% | 5,316 | 99.1% | 4% | 98.0% |

### Small band
| Year | Months, live | Company | 6-K | Filing | Months, delisted | Company | 6-K | Filing |
|---|---|---|---|---|---|---|---|---|
| 2016 | 5,786 | 100.0% | 14% | 98.4% | 3,214 | 99.5% | 8% | 97.6% |
| 2017 | 8,170 | 99.9% | 13% | 98.4% | 3,830 | 99.5% | 7% | 98.1% |
| 2018 | 8,444 | 99.8% | 13% | 98.3% | 3,556 | 99.2% | 7% | 97.7% |
| 2019 | 8,974 | 99.9% | 14% | 98.4% | 3,026 | 99.3% | 8% | 97.1% |
| 2020 | 9,337 | 99.9% | 14% | 98.1% | 2,663 | 99.4% | 7% | 96.7% |
| 2021 | 9,664 | 99.9% | 15% | 97.3% | 2,336 | 99.2% | 7% | 96.4% |
| 2022 | 10,096 | 99.9% | 14% | 98.7% | 1,904 | 98.8% | 6% | 96.5% |
| 2023 | 10,576 | 99.9% | 14% | 98.9% | 1,424 | 98.2% | 5% | 96.6% |
| 2024 | 10,912 | 99.9% | 14% | 98.6% | 1,088 | 98.3% | 5% | 96.3% |
| 2025 | 11,316 | 99.9% | 15% | 98.0% | 684 | 97.5% | 5% | 95.3% |
| 2026 | 11,797 | 99.9% | 14% | 98.7% | 203 | 94.6% | 2% | 89.4% |
| **All** | 105,072 | 99.9% | 14% | 98.4% | 23,928 | 99.1% | 7% | 97.1% |

- **No survivorship gap to speak of**: 98.6% of live and 97.2% of delisted domestic months have a recent filing. The
  small band's delisted share dips to 95% in 2025 and 89% in 2026, on few months.
- **Domestic filers:** 2,290 of 2,385 live lives and 1,213 of 1,268 delisted ones have a filing while members.
- **6-K filers:** 450 live and 146 delisted lives, 14% of the small band's live months and 7% of its delisted ones.
  A study on this dataset leaves them out.
- **Never in the data:** banks that report to the FDIC, not the SEC: FRC, SBNY, OZK from 2017-07, CADE from
  2021-11, BXS from 2017-11, OPB, PFBC. DXYZ is a closed-end fund.
- **Companies that don't use Item 2.02** (results under 7.01 or 8.01, or only the 10-Q): HIW, URBN (mostly), TRNO, UHAL
  (mostly), DISH, ALE, ECHO, UEC, FSS, UUUU, PETS, CPRX and a few smaller ones.
- About 110 lives lack a company in one month only: the ticker had stopped trading days before the membership date.

The mapper alone settled 4,219 of 4,263 lives, 35 partly and 9 not. Of those 44, 23 got hand-checked windows
(21 in `configs/earnings_cik_fixes.yaml`, JCI and MTCH in `configs/earnings.yaml`).
The rest are the FDIC banks, DXYZ, and companies whose missing time is mostly
before a blank-check merger, outside their membership. The ten doubtful names of the first run: ASH, KNX, MAA, HOS, GCI
and CECO needed windows; WPP and PKY were settled by the mapper; FI and KCAC are members only as FISV and WBX.

## How a ticker is mapped
A company is accepted only if two independent kinds of evidence agree, one of them about identity (a SEC ticker
list, its name or its file names), and its reports span the listing. Rejected and doubtful cases stay missing.

| Evidence | Delisted: found | Delisted: right | Live: found | Live: right |
|---|---|---|---|---|
| SEC's ticker file, 97 monthly copies from the web archive (2017-08 on) | 99% | 98.9% | 100% | 100.0% |
| The same file today | 0% | 1 of 4 | 95% | 100% |
| EDGAR full-text search for "NYSE: XYZ" / "NASDAQ: XYZ" | 85% | 97.3% | 88% | 98.8% |
| Company name against the exchange directory's | 92% | 99.8% | 93% | 99.9% |
| File names starting with the ticker | 80% | 99.3% | 87% | 99.5% |
| Form 25 (delisting) near the last bar | 76% | 99.3% | n/a | n/a |

Measured on a first, provisional list (3,899 tickers, 1,133 delisted). "Right" compares a route with mappings accepted without its help. That is agreement between sources, not hand
checking; the last three choose only among companies the first routes proposed. Against the 60 or so delisted
tickers mapped by hand earlier, the archived file gives 57 of 60, full text 47 of 50, names 55 of 55. XBRL data is no
help: SEC's frames and company facts carry no trading symbol.

Two more checks:
- On the provisional list, of the 424 tickers in the large-cap store that needed no fix, 418 have exactly the same filings here. The other
  six (BRK.A, BRK.B, CMCSA, DISCA, DISCK, GOOGL) aren't in the sweep.
- Every dated directory name is compared with the mapped company's names. On the provisional list it found one wrong
  mapping, LLL, credited to JX Luxventure while it was L3 Technologies; there is now a general rule (below). On the
  members (2,775 names) it finds none: the 7 mismatches are spellings and one fund's name.

### Renamed tickers
`renames.parquet` says which stretches of a ticker's bars traded under an earlier ticker. With `--renames` each stretch
is mapped by the ticker of its time: TDAY's bars until 2025 are GCI's, COR's until 2023 are ABC's. If the earlier ticker
leads nowhere, the company after it counts only when SEC's files or the directories tie it to that ticker. A later life of
a reused ticker starts after the life before it.

### Reused tickers: whose bars are they?
Alpaca shows a renamed company's older history under its new ticker, so the earlier holder of the ticker is
sometimes not in the bars at all: AXON's bars are AAXN's, not Axovant's; COHR's are II-VI's. The mapper therefore
compares the bars with the new company's older ticker, and looks for a break (a hole, dead volume, a jump of 1.6x).
If two long-standing companies are possible and the bars don't say, the time before the change is left out (B,
ECHO, FI, GCI, KNX, CECO and others). It is also left out when a directory named another company and the bars
break after it.

## Large-cap tickers with the wrong or only one company (XOM and similar)
EDGAR's search returns today's holder of a ticker. Exxon Mobil Corp (CIK 34088) became a subsidiary of ExxonMobil
Holdings Corp (CIK 2115436) on 2026-07-01 (8-K12B), so the store has only the two filings since. The same check over
the whole large-cap store found the cases below. The fixes are in `configs/earnings.yaml`, which both
stores read; `data/earnings` itself changes at the next `wf earnings fetch` after the merge. Filing counts:

| Ticker | Why | Filings now | With the fix | Since 2016: now | With the fix |
|---|---|---|---|---|---|
| XOM | New holding company 2026 | 2 | 136 | 2 | 49 |
| MRVL | Moved to Delaware 2021 | 26 | 106 | 26 | 51 |
| APO | New parent 2022 | 30 | 73 | 30 | 54 |
| APC | Anadarko; the store has ARKO Petroleum | 6 | 71 | 6 | 21 |
| SE | Spectra Energy; the store has Sea (6-K) | 0 | 42 | 0 | 5 |
| JCI | Tyco's filings before the 2016 merger | 102 | 111 (57 out, 66 in) | 48 | 49 |
| MTCH | IAC's filings before 2020-07 | 93 | 46 (66 out, 19 in) | 45 | 46 |
| AVGO | Avago before 2016-02 | 45 | 72 | 45 | 45 |
| LB | LandBridge from 2024 | 132 | 143 | 44 | 55 |
| XL | XL Fleet 2020-2022 | 64 | 74 | 11 | 21 |
| FERG | Jersey company before 2024-08 | 10 | 17 | 10 | 17 |
| BBBY | Overstock's successor from 2025-08 | 82 | 88 | 31 | 37 |

SBET and MBLY get windows but no new filings. B, ECHO, AXON and COHR look reused but are right in the store.

## Running it again
1. `wf earnings broad map --listing data/earnings_broad/member_listing.csv --names data/earnings_broad/names.csv
   --renames data/universe/us_broad/renames.parquet`. The listing has one row per life (`ticker,first,last`, from
   `lives.parquet`); the names (`ticker,date,name`) come from the exchange directories. Those two files were made by a
   one-off script: a rebuilt universe needs them made again. Cached answers are reused.
2. `wf earnings broad fetch`, then `wf earnings broad status`. Both resume.
3. Read the `partial` and `unresolved` rows of `decisions.parquet`; add hand-checked windows to the fixes file.
4. Merging into `data/earnings` is a separate step, not built. The broad store has no ticker that was only ever a
   large cap (AAPL, XOM): those stay in `data/earnings`.

## Known doubts
- The date a reused ticker changed hands can be a few months late where the directories are sparse (one or two a year):
  filings in between are missing, not misassigned.
- For HOS, CECO, KNX, ETP and GCI the hand-checked windows rest on price levels and filing dates.
- `decisions.parquet` shows the automatic result; the hand-checked windows replace it at `fetch`.
