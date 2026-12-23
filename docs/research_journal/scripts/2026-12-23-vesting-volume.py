"""Is there extra volume on staff-share vesting days that could be predicted?

The rule was written first: 2026-12-23-vesting-rule.md, next to this file. The result: docs/ideas_backlog.md
("Vesting, volume check").

VOLUME ONLY. This script never loads, computes or prints a price or a return: bar files are read with the
columns `timestamp` and `volume` alone. It opens no database (manifest, registry, orders) and writes no file.

    python <this script>     # working directory: the main checkout; offline, one process, under a minute

Needs data/insiders/raw (2026-12-22-insider-data.py), the us_broad lists and the daily SIP bars.
"""

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from walkforward.config import load_system_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.reserve import BROAD, OpenHalf

DATA = Path("data")
START, END = date(2016, 5, 2), date(2026, 6, 18)
K, KEEP_APART, CAP, MIN_NORMAL, MIN_CONTROLS, MIN_EVENTS = 3, 5, 5.0, 15, 20, 200
CLOSED, REOPENED = 5.0, 20.0  # % of a normal day
NORMAL = [*range(-12, -2), *range(4, 14)]
FIRST, LAST = -12, 13
CIK, TICKER = "cik", "ticker"


def forms(code: str) -> pd.DataFrame:
    cols = ["event_date", "knowledge_date", "issuer_cik", "insider_cik", "amendment_status", "is_derivative"]
    parts = [
        pq.read_table(f, filters=[("transaction_code", "=", code)], columns=cols).to_pandas()
        for f in sorted((DATA / "insiders/raw").glob("*.parquet"))
    ]
    d = pd.concat(parts, ignore_index=True)
    d = d[d["amendment_status"] == "original"]
    if code != "M":  # an M row is the conversion of the unit itself, often in the derivative table
        d = d[~d["is_derivative"].fillna(False).astype(bool)]
    d = d[d["event_date"].notna()]
    days = d["event_date"]
    kept: pd.DataFrame = d[(days >= date(2014, 1, 1)) & (days <= END)][cols[:4]]
    return kept


def by_day(d: pd.DataFrame, name: str) -> pd.DataFrame:
    g = d.groupby(["issuer_cik", "event_date"])
    return g.agg(**{name: ("insider_cik", "nunique"), f"{name}_known": ("knowledge_date", "max")})


def vesting_days() -> pd.DataFrame:
    f, m, s = by_day(forms("F"), "f"), by_day(forms("M"), "m"), forms("S")
    near = pd.concat(
        [s.assign(event_date=[x - timedelta(days=k) for x in s["event_date"]]) for k in range(5)]
    )
    out = f.join(m, how="outer").join(by_day(near, "s"), how="left").reset_index()
    out[["f", "m", "s"]] = out[["f", "m", "s"]].fillna(0)
    return out


def a_year_later(d: date) -> date:
    return date(d.year + 1, 3, 1) if (d.month, d.day) == (2, 29) else d.replace(year=d.year + 1)


def main() -> None:  # noqa: PLR0912, PLR0915
    system = load_system_config()
    cal = MarketCalendar()
    half = OpenHalf.load(DATA, system.reserve)
    names = half.assignment.names()
    days = cal.sessions(date(2016, 1, 4), END)
    at = {d: i for i, d in enumerate(days)}
    arr = np.array(days)

    def session(d: date) -> int:
        return int(np.searchsorted(arr, d))

    # --- who is in the lists
    lists = []
    for band in ("large", "mid"):
        rel = f"{BROAD}/{band}.parquet"
        t = pd.read_parquet(DATA / rel, columns=["effective_date", "symbol"])
        lists.append(half.members(rel, t).assign(band=band))
    member = pd.concat(lists, ignore_index=True)
    member = member[(member["effective_date"] <= END)]
    member["company"] = [half.company(s)[0] for s in member["symbol"]]
    months = sorted(member["effective_date"].unique())
    symbols = sorted(member["symbol"].unique())
    col = {s: j for j, s in enumerate(symbols)}

    # --- volume, nothing else
    vol = np.full((len(days), len(symbols)), np.nan)
    for s in symbols:
        path = DATA / "bars/sip/1Day" / f"symbol={s}" / "all.parquet"
        if not path.exists():
            continue
        b = pq.ParquetFile(path).read(columns=["timestamp", "volume"]).to_pandas().reset_index()
        when = pd.DatetimeIndex(b["timestamp"]).tz_convert("America/New_York").date
        for d, v in zip(when, b["volume"], strict=True):
            if d in at and v > 0:
                vol[at[d], col[s]] = v
    rows = np.arange(len(days))
    normal = np.full_like(vol, np.nan)
    for i in rows[-FIRST : len(days) - LAST]:
        w = vol[[i + k for k in NORMAL]]
        ok = np.isfinite(w).sum(axis=0) >= MIN_NORMAL
        normal[i, ok] = np.nanmedian(w[:, ok], axis=0)
    extra = np.full_like(vol, np.nan)
    extra[:-1] = np.minimum(vol[:-1] / normal[:-1], CAP) + np.minimum(vol[1:] / normal[:-1], CAP) - 2

    # --- splits and earnings
    a = pd.read_parquet(DATA / "actions/actions.parquet", columns=["symbol", "ex_date", "kind"])
    b = pd.read_parquet(DATA / BROAD / "inherited_actions.parquet", columns=["symbol", "ex_date", "kind"])
    a = pd.concat([a, b])
    for s, d in a[~a["kind"].str.contains("dividend")][["symbol", "ex_date"]].itertuples(index=False):
        if s in col and d <= END:
            i = session(d)
            extra[max(0, i - LAST) : i - FIRST + 1, col[s]] = np.nan
    e = pd.read_parquet(DATA / "earnings_broad/filings.parquet", columns=["cik", "items", "filing_date"])
    e = e[e["items"].astype(str).str.split(",").map(lambda x: "2.02" in [y.strip() for y in x])]
    of_company: dict[str, list[int]] = {}
    for s in symbols:
        of_company.setdefault(half.company(s)[0], []).append(col[s])

    def key(cik: object) -> str:
        return names.get((CIK, str(cik)), (str(cik), True))[0]

    e = e[(e["filing_date"] >= date(2016, 1, 1)) & (e["filing_date"] <= END)]
    n_reports = 0
    for cik, d in e[["cik", "filing_date"]].itertuples(index=False):
        i = session(d)
        for j in of_company.get(key(cik), []):
            extra[max(0, i - 2) : i + 3, j] = np.nan
            n_reports += 1
    with_volume = int(np.isfinite(vol).any(axis=0).sum())
    print("symbols", len(symbols), "with volume", with_volume, "reports used", n_reports)

    # --- events
    v = vesting_days()
    v["company"] = [key(c) for c in v["issuer_cik"]]
    v = v[v["company"].isin(of_company)].copy()
    v["next"] = [a_year_later(d) for d in v["event_date"]]
    set_f = v["f"] >= K
    set_s = (v["m"] >= K) & (v["s"] >= K) & (v["f"] == 0)
    any_kind = (v["f"] >= 1) | ((v["m"] >= 1) & (v["s"] >= 1))

    near = np.zeros(vol.shape, bool)  # comparison stocks must be far from any anniversary of a vesting day
    for c, d in v[any_kind][["company", "next"]].itertuples(index=False):
        if days[0] <= d <= END:
            i = session(d)
            for j in of_company[c]:
                near[max(0, i - 5) : i + 6, j] = True

    listed = member[["company", "effective_date", "symbol", "band"]]
    place = {(c, m): (s, b) for c, m, s, b in listed.itertuples(index=False)}
    groups = member.groupby(["band", "effective_date"])
    in_band = {k: np.array([col[s] for s in g["symbol"]]) for k, g in groups}
    real = {k: v[v[k] > 0].groupby("company")["event_date"].apply(set).to_dict() for k in ("f", "s")}
    real3 = {"f": v[set_f].groupby("company")["event_date"].apply(set).to_dict(),
             "s": v[set_s].groupby("company")["event_date"].apply(set).to_dict()}  # fmt: skip

    def measure(
        events: pd.DataFrame, when: str, shift: int = 0, known: list[str] | None = None
    ) -> pd.DataFrame:
        out: list[tuple[object, ...]] = []
        last: dict[str, int] = {}
        for r in events.sort_values(when).itertuples(index=False):
            company, d = str(r.company), getattr(r, when)
            if not START <= d <= END:
                continue
            i = session(d) + shift
            if i + LAST >= len(days) or (company in last and i - last[company] < KEEP_APART):
                continue
            day = days[i]
            if known and any(getattr(r, k) >= pd.Timestamp(days[i + FIRST], tz="UTC") for k in known):
                continue
            month = months[int(np.searchsorted(np.array(months), day, side="right")) - 1]
            found = place.get((company, month))
            if found is None:
                continue
            s, band = found
            window = half.window(s)
            if not (window.holds(days[i + FIRST]) and window.holds(days[i + LAST])):
                continue
            last[company] = i
            others = in_band[band, month]
            others = others[~near[i, others]]
            c = extra[i, others]
            c = c[np.isfinite(c)]
            own = extra[i, col[s]]
            if not np.isfinite(own) or len(c) < MIN_CONTROLS:
                continue
            out.append((day, company, band, d, own, c.mean(), len(c)))
        return pd.DataFrame(out, columns=["day", "company", "band", "date", "own", "control", "n_control"])

    def line(name: str, m: pd.DataFrame) -> tuple[float, float]:
        x = (m["own"] - m["control"]) * 100
        if len(m) < 2:
            print(f"{name:46s} n {len(m)}")
            return np.nan, np.nan
        month = pd.Series([d.strftime("%Y-%m") for d in m["day"]], index=m.index)
        g = (x - x.mean()).groupby(month).sum()
        se = float(np.sqrt((g**2).sum() * len(g) / max(1, len(g) - 1)) / len(m))
        print(f"{name:46s} n {len(m):5d} companies {m['company'].nunique():4d} months {len(g):3d} "
              f"own {100 * m['own'].mean():6.1f} control {100 * m['control'].mean():6.1f} "
              f"EXTRA {x.mean():6.1f}% of a normal day, se {se:4.1f}, "
              f"95% {x.mean() - 1.96 * se:6.1f} to {x.mean() + 1.96 * se:6.1f}, "
              f"median {x.median():6.1f}")  # fmt: skip
        return float(x.mean()), se

    for name, chosen, known, code in (
        ("F", set_f, ["f_known"], "f"),
        ("M+S", set_s, ["m_known", "s_known"], "s"),
    ):
        past = v[chosen]
        p = measure(past, "next", known=known)
        mean, se = line(f"{name}: predicted days", p)
        early = np.array([d < date(2021, 1, 1) for d in p["day"]], bool)
        a1, _ = line("   to 2020", p[early])
        a2, _ = line("   since 2021", p[~early])
        for band in ("large", "mid"):
            line(f"   {band}", p[p["band"] == band])
        for label, table in (("one or more insiders", real[code]), ("the set's full rule", real3[code])):
            pairs = zip(p["company"], p["date"], strict=True)
            hit = np.mean([any(abs((x - d).days) <= 1 for x in table.get(c, ())) for c, d in pairs])
            print(f"   came true, {label}: {100 * hit:.0f}%")
        line("   placebo, 30 sessions later", measure(past, "next", shift=30, known=known))
        line("   actual days, known only afterwards", measure(past, "event_date"))
        if len(p) < MIN_EVENTS:
            verdict = "no verdict, too few"
        elif mean < CLOSED:
            verdict = "under 5%"
        elif mean >= REOPENED and min(mean - 1.96 * se, a1, a2) >= CLOSED:
            verdict = "reopened"
        else:
            verdict = "between"
        print("   VERDICT", verdict)


if __name__ == "__main__":
    main()
