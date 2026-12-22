"""Stocks before expected earnings and dividend dates (journal 2026-12-22-expected-dates). Offline.

python <this script> check                 # dates on made-up data
python <this script> paths earnings large  # daily returns and controls, to a file; also `dividends`, `mid`
python <this script> study                 # from the main checkout: registered, large only
"""

import importlib.util
import sys
from bisect import bisect_left
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar

_spec = importlib.util.spec_from_file_location(
    "stage1", Path(__file__).with_name("2026-12-22-insider-purchases.py")
)
assert _spec is not None
assert _spec.loader is not None
stage1 = importlib.util.module_from_spec(_spec)
sys.modules["stage1"] = stage1
_spec.loader.exec_module(stage1)

ROOT = Path("data/expected_dates")
FILINGS = Path("data/earnings_broad")
YEAR, SAME_REPORT, SAME_DIVIDEND, STILL_PAYS = 364, 45, 60, 120
LEAD = {"earnings": 5, "dividends": 6}  # sessions between the purchase and the expected date
VERSIONS = {
    "earnings": ("earnings", 5),
    "earnings_early_exit": ("earnings", 4),
    "dividends": ("dividends", 5),
}
MIN_T = 2.0


def spaced(dates: list[date], gap: int) -> list[date]:
    """Drops a date fewer than `gap` days after the previous kept one."""
    kept: list[date] = []
    for d in sorted(set(dates)):
        if not kept or (d - kept[-1]).days >= gap:
            kept.append(d)
    return kept


def entries(kind: str, dates: list[date], sessions: list[date]) -> list[date]:
    """Purchase sessions: `LEAD` before last year's date plus 364 days, using dates before the purchase."""
    known, out = sorted(set(dates)), []
    for d in spaced(dates, SAME_REPORT if kind == "earnings" else SAME_DIVIDEND):
        i = bisect_left(sessions, d + timedelta(days=YEAR)) - LEAD[kind]
        if i < 0 or i + LEAD[kind] >= len(sessions):
            continue
        buy = sessions[i]
        ago = [(buy - k).days for k in known if k <= buy]
        reported = bool(ago) and min(ago) < SAME_REPORT
        paying = bool(ago) and min(ago) <= STILL_PAYS
        if (kind == "earnings" and not reported) or (kind == "dividends" and paying):
            out.append(buy)
    return out


def dated(kind: str) -> pd.DataFrame:
    """Symbol and date of every past report or ordinary dividend."""
    if kind == "dividends":
        a = pd.read_parquet("data/actions/actions.parquet")
        a = a[(a["kind"] == "dividend") & (a["detail"] == "cash_dividends")]
        return a[["symbol", "ex_date"]].set_axis(["symbol", "date"], axis=1)
    f = pd.read_parquet(FILINGS / "filings.parquet", columns=["cik", "tradable_session"]).dropna()
    f["date"] = pd.to_datetime(f["tradable_session"]).dt.date
    names = pd.read_parquet(FILINGS / "tickers.parquet")
    names = names.assign(cik=names["cik"].astype(str).str.zfill(10)).rename(columns={"ticker": "symbol"})
    f = f.assign(cik=f["cik"].astype(str).str.zfill(10)).merge(
        names[["cik", "symbol", "valid_from", "valid_to"]], on="cik"
    )
    day = f["date"].astype(str)
    since, until = f["valid_from"].astype("string"), f["valid_to"].astype("string")
    ok = (since.isna() | (since <= day)).to_numpy() & (until.isna() | (until >= day)).to_numpy()
    out: pd.DataFrame = f[ok][["symbol", "date"]]
    return out


def events(kind: str) -> pd.DataFrame:
    sessions = MarketCalendar().sessions(stage1.START, stage1.END)
    rows = [
        (buy, str(s))
        for s, g in dated(kind).groupby("symbol")
        for buy in entries(kind, g["date"].tolist(), sessions)
    ]
    out = pd.DataFrame(rows, columns=["session", "symbol"]).drop_duplicates()
    return out.sort_values(["session", "symbol"]).reset_index(drop=True)


def paths(kind: str, band: str) -> None:
    stage1.ROOT = ROOT / kind
    stage1.ROOT.mkdir(parents=True, exist_ok=True)
    stage1.purchases = lambda _calendar: events(kind)
    stage1.summed = lambda e, _last_close: e
    stage1.paths(band)


def study() -> None:
    days = MarketCalendar().sessions(stage1.START, stage1.END)
    rows, checks, nets, tables = {}, {}, {}, {}
    for name, (kind, hold) in VERSIONS.items():
        e = pd.read_parquet(ROOT / kind / "paths_large.parquet").sort_values(["session", "symbol"])
        e = stage1.fresh_only(e, days, hold)
        early = np.array([d.year <= 2020 for d in e["session"]])
        parts = {}
        for part, x, late in (
            ("all", e, 0),
            ("2016-2020", e[early], 0),
            ("2021-2026", e[~early], 0),
            ("a session later", e, 1),
        ):
            parts[part] = stage1.series(x, days, hold, late)
            rows[f"{name}: {part}"] = stage1.describe(parts[part], x, hold, late)
        r = rows[f"{name}: all"]
        checks[f"{name}_net_t"] = r["net_day_bps"] > 0 and r["net_t"] >= MIN_T
        checks[f"{name}_2x"] = r["net2_day_bps"] > 0
        checks[f"{name}_halves"] = all(rows[f"{name}: {p}"]["net_day_bps"] > 0 for p in list(parts)[1:3])
        checks[f"{name}_late"] = bool(parts["a session later"]["gross"].mean() > 0)
        nets[name] = parts["all"]
        tables[name] = e.drop(columns=[c for c in e if c[:3] in ("own", "con")])
    config = {"journal": "2026-12-22-expected-dates", "versions": VERSIONS, "lead": LEAD, "band": "large"}
    main = nets["earnings"]
    others = {f"expected_{k}": d["1x"] for k, d in nets.items() if k != "earnings"}
    run = sys.argv[2] if len(sys.argv) > 2 else ""
    stage1.first.register(
        "expected_earnings",
        "event_study:expected_dates",
        config,
        {"rows": rows},
        checks,
        main,
        others,
        tables,
        main,
        run_id=run,
    )
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    sessions = [d.date() for d in pd.bdate_range("2020-01-01", "2021-12-31")]
    first, second = date(2020, 2, 5), date(2020, 5, 6)
    assert entries("earnings", [first, date(2020, 2, 20), second], sessions) == [
        date(2021, 1, 27),  # five sessions before Wednesday 2021-02-03; the filing of February 20 is ignored
        date(2021, 4, 28),
    ]
    assert entries("earnings", [first, date(2021, 1, 20)], sessions) == [date(2021, 1, 27)][:0]  # filed early
    later = [first, date(2021, 1, 29)]  # filed after the purchase: not known, so still bought
    assert entries("earnings", later, sessions) == [date(2021, 1, 27)]
    assert entries("dividends", [first], sessions) == []  # stopped paying
    assert entries("dividends", [first, date(2020, 11, 5)], sessions)[0] == date(2021, 1, 26)
    print("ok")


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check()
    elif sys.argv[1] == "paths":
        paths(sys.argv[2], sys.argv[3])
    else:
        study()
