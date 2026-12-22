"""Buyback announcements away from earnings (journal 2026-12-22-buyback-announcements).

Run with the main checkout as the working directory:

    python <this script> hits                    # SEC full-text search: 8-K documents by phrase and year
    python <this script> tag                     # events from hits and stored filing times; no returns
    python <this script> paths mid|small|large   # each event's daily returns and control, to a file
    python <this script> study                   # registered: the verdict and the information rows

`paths` and the statistics are those of the insider study. The rules are the constants below.
"""

import gzip
import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd

from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar

_spec = importlib.util.spec_from_file_location(
    "stage1", Path(__file__).with_name("2026-12-22-insider-purchases.py")
)
assert _spec is not None
assert _spec.loader is not None
stage1 = importlib.util.module_from_spec(_spec)
sys.modules["stage1"] = stage1
_spec.loader.exec_module(stage1)

ROOT = Path("data/buybacks")
FILINGS = Path("data/earnings_broad")
BANDS = ["large", "mid", "small"]
PHRASES = [
    "new share repurchase program", "new stock repurchase program", "authorized the repurchase of up to",
    "increase in the share repurchase authorization", "new share repurchase authorization",
    "new stock repurchase authorization", "authorized a new share repurchase",
    "authorized a new stock repurchase",
]  # fmt: skip
NEWS = {"7.01", "8.01"}  # announcements ...
OTHER = {"1.01", "1.02", "2.01", "2.02", "2.03", "2.05", "2.06", "3.01", "4.02", "5.01", "5.02"}  # ... alone
EARNINGS_DAYS, REPEAT_DAYS = 8, 60
HOLD, MIN_T = 5, 2.0
SEARCH = "https://efts.sec.gov/LATEST/search-index"
CLIENT = "research-client/0.1 (automated EDGAR client)"
stage1.ROOT = ROOT


def ask(client: httpx.Client, params: dict[str, Any]) -> dict[str, Any]:
    for attempt in range(6):
        time.sleep(0.25)
        try:
            r = client.get(SEARCH, params=params)
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code == 200:
            found: dict[str, Any] = r.json()["hits"]
            return found
        if r is not None and r.status_code == 403:
            break
        time.sleep(2**attempt)
    raise SystemExit(f"no answer: {params}")


def hits() -> None:
    client = httpx.Client(headers={"User-Agent": CLIENT}, timeout=30)
    for year in range(2016, 2027):
        path = ROOT / f"hits-{year}.parquet"
        if path.exists():
            continue
        end = min(f"{year}-12-31", "2026-06-22")
        rows: list[dict[str, Any]] = []
        for phrase in PHRASES:
            query = {"q": f'"{phrase}"', "forms": "8-K", "dateRange": "custom", "startdt": f"{year}-01-01",
                     "enddt": end}  # fmt: skip
            seen, total = 0, 1
            while seen < total:
                page = ask(client, {**query, "from": seen})
                rows += [{"phrase": query["q"], "doc": x["_id"]} for x in page["hits"]]
                seen, total = seen + len(page["hits"]), page["total"]["value"]
                if not page["hits"]:
                    break
        pd.DataFrame(rows).to_parquet(path)
        print(year, len(rows), flush=True)


def tag() -> None:
    found = pd.concat([pd.read_parquet(f) for f in sorted(ROOT.glob("hits-*.parquet"))])
    accessions = set(found["doc"].str.split(":").str[0])
    tickers = pd.read_parquet(FILINGS / "tickers.parquet")
    ciks = {str(c).zfill(10) for c in tickers["cik"]}
    rows, results = [], []
    for f in sorted((FILINGS / "evidence/submissions").glob("CIK*.gz")):
        cik = re.findall(r"\d{10}", f.name)[0]
        if cik not in ciks:
            continue
        with gzip.open(f, "rt", encoding="utf-8") as stream:
            page = json.load(stream)
        r = page.get("filings", {}).get("recent", page)
        for a, form, at, items in zip(
            r["accessionNumber"], r["form"], r["acceptanceDateTime"], r["items"], strict=True
        ):
            if form.startswith("8-K") and "2.02" in items:
                results.append((cik, at))
            if form == "8-K" and a in accessions:
                rows.append((cik, a, at, items))
    e = pd.DataFrame(rows, columns=["cik", "accession", "at", "items"]).drop_duplicates("accession")
    e["at"] = pd.to_datetime(e["at"], utc=True)
    parts = e["items"].str.split(",").map(set)
    print(len(e), "filings of our companies with a phrase")
    e = e[parts.map(lambda s: bool(s & NEWS) and not s & OTHER)].sort_values("at")
    print(len(e), "are announcements alone")
    reports = pd.DataFrame(results, columns=["cik", "report"])
    reports["report"] = pd.to_datetime(reports["report"], utc=True)
    both = e[["cik", "accession", "at"]].merge(reports, on="cik")
    near = both[(both["at"] - both["report"]).abs() <= pd.Timedelta(days=EARNINGS_DAYS)]["accession"]
    e = e[~e["accession"].isin(near)]
    print(len(e), "with no results within", EARNINGS_DAYS, "days")
    gap = e.groupby("cik")["at"].diff()
    e = e[gap.isna() | (gap > pd.Timedelta(days=REPEAT_DAYS))]
    print(len(e), "not a repeat within", REPEAT_DAYS, "days")

    calendar = MarketCalendar()
    days = calendar.sessions(stage1.START, stage1.END)
    limits = pd.DatetimeIndex([pd.Timestamp(calendar.open_close(d)[1]) - stage1.BEFORE_CLOSE for d in days])
    place = limits.tz_convert("UTC").searchsorted(pd.DatetimeIndex(e["at"]))
    first = pd.Timestamp(calendar.open_close(calendar.offset_sessions(days[0], -1))[1])
    inside = (place < len(days)) & (e["at"] > first).to_numpy()
    e = e[inside].assign(session=[days[i] for i in place[inside]])
    names = tickers.assign(cik=tickers["cik"].astype(str).str.zfill(10)).rename(columns={"ticker": "symbol"})
    e = e.merge(names[["cik", "symbol", "valid_from", "valid_to"]], on="cik")
    day = e["at"].dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
    since, until = e["valid_from"].astype("string"), e["valid_to"].astype("string")
    e = e[(since.isna() | (since <= day)).to_numpy() & (until.isna() | (until >= day)).to_numpy()]
    e = e.sort_values(["session", "symbol"]).drop_duplicates(["session", "symbol"])
    e[["session", "symbol", "cik", "accession", "at", "items"]].to_parquet(ROOT / "events.parquet")
    print(
        len(e), "company-sessions with a ticker:", e.groupby([d.year for d in e["session"]]).size().to_dict()
    )


def study() -> None:
    days = MarketCalendar().sessions(stage1.START, stage1.END)
    e = pd.concat([pd.read_parquet(ROOT / f"paths_{b}.parquet") for b in BANDS], ignore_index=True)
    e = e.sort_values(["session", "symbol"]).drop_duplicates("accession")  # two share classes: one event
    kept = stage1.fresh_only(e, days, HOLD)
    halves = kept["session"].map(lambda d: d.year) <= 2020
    rows: dict[str, dict[str, float]] = {}
    nets: dict[str, pd.Series] = {}

    def add(name: str, x: pd.DataFrame, hold: int = HOLD, late: int = 0) -> pd.DataFrame:
        d: pd.DataFrame = stage1.series(x, days, hold, late)
        rows[name] = stage1.describe(d, x, hold, late)
        nets[name] = d["1x"]
        return d

    whole = add("primary", kept)
    add("2016-2020", kept[halves])
    add("2021-2026", kept[~halves])
    late = add("one session later", kept, late=1)
    for band in BANDS:
        add(band, kept[kept["band"] == band])
    for hold in (1, 10, 20):
        add(f"hold {hold}", stage1.fresh_only(e, days, hold), hold)
    checks = {
        "net_t": rows["primary"]["net_day_bps"] > 0 and rows["primary"]["net_t"] >= MIN_T,
        "net_2x": rows["primary"]["net2_day_bps"] > 0,
        "both_halves": all(rows[k]["net_day_bps"] > 0 for k in ("2016-2020", "2021-2026")),
        "late_entry_gross": bool(late["gross"].mean() > 0),
    }
    own = np.prod([1 + kept[f"own{n}"].fillna(0) for n in range(1, HOLD + 1)], axis=0) - 1
    metrics = {"rows": rows, "own_bps": float(1e4 * own.mean()),
               "entry_day_bps": float(1e4 * kept["day0"].mean())}  # fmt: skip
    others = {f"buyback_{k.replace(' ', '_')}": nets[k] for k in (*BANDS, "hold 1", "hold 10", "hold 20")}
    config = {"journal": "2026-12-22-buyback-announcements", "hold": HOLD, "phrases": PHRASES,
              "earnings_days": EARNINGS_DAYS, "repeat_days": REPEAT_DAYS, "min_price": stage1.MIN_PRICE,
              "bands": BANDS}  # fmt: skip
    table = kept.drop(columns=[c for c in kept if c[:3] in ("own", "con")])
    stage1.first.register("buyback_announcements", "event_study:buybacks", config, metrics, checks, whole,
                          others, {"events": table}, whole)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks, {k: v for k, v in metrics.items() if k != "rows"})


def main() -> None:
    command = sys.argv[1]
    if command == "hits":
        ROOT.mkdir(exist_ok=True)
        hits()
    elif command == "tag":
        tag()
    elif command == "paths":
        stage1.purchases = lambda _calendar: pd.read_parquet(ROOT / "events.parquet")
        stage1.summed = lambda events, _last_close: events
        stage1.paths(sys.argv[2])
    else:
        study()


if __name__ == "__main__":
    main()
