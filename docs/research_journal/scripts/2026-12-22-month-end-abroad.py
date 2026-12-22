"""Month-end rebalancing in four other countries (journal 2026-12-22-month-end-abroad). Offline.

python <this script>          # from the main checkout, data in data/odd_ideas/abroad: registered
"""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "month_end", Path(__file__).with_name("2026-12-22-month-end-rebalancing.py")
)
assert _spec is not None
assert _spec.loader is not None
base = importlib.util.module_from_spec(_spec)
sys.modules["month_end"] = base
_spec.loader.exec_module(base)
ten = base.ten

ROOT = ten.ROOT / "abroad"
STOCKS = {"DE": "GDAXI", "JP": "N225", "CA": "GSPTSE", "AU": "AXJO"}
START, MIN_T = "2002-07-30", 1.65


def stocks(name: str) -> pd.Series:
    """Daily returns by the exchange's own date."""
    d = json.loads((ROOT / f"i_{name}.json").read_text(encoding="utf-8"))["chart"]["result"][0]
    stamps = pd.to_datetime(d["timestamp"], unit="s", utc=True).tz_convert(d["meta"]["exchangeTimezoneName"])
    close = pd.Series(d["indicators"]["quote"][0]["close"], stamps.tz_localize(None).normalize()).dropna()
    return close[~close.index.duplicated(keep="last")].pct_change()


def yields(country: str) -> pd.Series:
    """10-year yield in percent."""
    column = {"JP": 10, "AU": 4}.get(country, 1)
    text = (ROOT / f"y_{country}.csv").read_text(encoding="utf-8-sig", errors="replace")
    rows = [[c.strip('"') for c in x.split(",")] for x in text.splitlines()]
    rows = [x for x in rows if len(x) > column and x[0][:1].isdigit()]
    form = {"JP": "%Y/%m/%d", "AU": "%d-%b-%Y"}.get(country, "%Y-%m-%d")
    y = pd.Series([x[column] for x in rows], pd.to_datetime([x[0] for x in rows], format=form))
    return pd.to_numeric(y, errors="coerce").dropna()


def country(name: str) -> pd.DataFrame:
    s, y = stocks(STOCKS[name]), yields(name)
    r = pd.DataFrame({"stocks": s, "bonds": base.bond(base.on_days(y, s.index))}).dropna()
    return r[(r.index >= START) & (r.index <= ten.END)]


def study() -> None:
    data = {k: country(k) for k in STOCKS}
    f = ten.table(ten.FRENCH, 4)
    y = pd.read_csv(base.YIELDS, index_col=0, parse_dates=True).iloc[:, 0].dropna()
    us = pd.DataFrame({"stocks": f[1] + f[4], "bonds": base.bond(base.on_days(y, f.index))}).dropna()
    us = us[(us.index >= START) & (us.index <= ten.END)]
    runs = {k: base.old_sample(r) for k, r in data.items()}
    rows = {k: ten.judge(runs[k], data[k]) for k in data}
    american = base.old_sample(us)
    rows["US, same convention"] = ten.judge(american, us)

    def average(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
        out: pd.DataFrame = pd.concat(frames.values()).groupby(level=0).mean().sort_index()
        return out

    pool, held = average(runs), average(data)
    rows["average"] = ten.judge(pool, held)
    beside = american["1x"].reindex(pool.index).fillna(0.0)
    rows["average, less the US rule"] = ten.judge(pool, held.assign(us=beside))
    p, q = rows["average"], rows["average, less the US rule"]
    checks = {
        "average": p["t"] >= MIN_T and p["extra_2x_pct"] > 0,
        "three_countries": sum(rows[k]["extra_pct"] > 0 for k in data) >= 3,
        "beyond_the_us": q["t"] >= MIN_T,
    }
    config = {"journal": "2026-12-22-month-end-abroad", "countries": STOCKS, "start": START}
    tables = {k: x.rename(index=str).rename_axis("session") for k, x in {**runs, "average": pool}.items()}
    together = float(np.corrcoef(pool["1x"], beside)[0, 1])
    ten.first.register("month_end_abroad", "etf:month_end", config, {"rows": rows, "with_us": together},
                       checks, pool, {f"month_end_{k}": runs[k]["1x"] for k in data}, tables,
                       tables["average"], run_id=sys.argv[1] if len(sys.argv) > 1 else "")  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks, "correlation with the US rule", round(together, 2))


if __name__ == "__main__":
    study()
