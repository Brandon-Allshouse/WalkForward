"""Ten unusual timing rules, two periods (journal 2026-12-22-ten-odd-ideas). Offline, data in data/odd_ideas.

python <this script> check    # timing on made-up prices
python <this script>          # from the main checkout: registered
"""

import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "first", Path(__file__).with_name("2026-12-22-options-study.py")
)
assert _spec is not None
assert _spec.loader is not None
first = importlib.util.module_from_spec(_spec)
sys.modules["first"] = first
_spec.loader.exec_module(first)

ROOT = Path("data/odd_ideas")
FRENCH = Path("data/french/F-F_Research_Data_Factors_daily_CSV.zip")
END, SPLIT = "2026-06-18", "2016-01-01"
COST = {"SPY": 1e-4, "TLT": 2e-4, "GLD": 2e-4, "industry": 4e-4}
HOLD, MIN_T = 5, 2.0
NEW_MOON, MONTH = pd.Timestamp("2000-01-06 18:14"), 29.530588853
FRIDAY = 4


def asset(symbol: str) -> pd.DataFrame:
    """`night` (last close to open, with dividends), `day` (open to close) and `total` returns."""
    d = json.loads((ROOT / f"{symbol}.json").read_text(encoding="utf-8"))["chart"]["result"][0]
    q = pd.DataFrame(d["indicators"]["quote"][0], index=pd.to_datetime(d["timestamp"], unit="s").normalize())
    total = pd.Series(d["indicators"]["adjclose"][0]["adjclose"], q.index).pct_change()
    day = q["close"] / q["open"] - 1
    out = pd.DataFrame({"night": (1 + total) / (1 + day) - 1, "day": day, "total": total,
                        "close": q["close"]})  # fmt: skip
    return out[out.index <= END].iloc[1:].dropna()


def index(name: str) -> pd.Series:
    d = pd.read_csv(ROOT / f"{name}.csv")
    return d.set_index(pd.to_datetime(d["DATE"], format="%m/%d/%Y"))["CLOSE"]


def earn(a: pd.DataFrame, night: pd.Series, day: pd.Series, cost: float) -> pd.DataFrame:
    """Returns of owning the asset in the given nights (into that session) and days (0 or 1)."""
    night, day = night.astype(float), day.astype(float)
    gross = (1 + night * a["night"]) * (1 + day * a["day"]) - 1
    trades = (day - night).abs() + (night.shift(-1, fill_value=0.0) - day).abs()
    return pd.DataFrame({"gross": gross, "1x": gross - cost * trades, "2x": gross - 2 * cost * trades,
                         "in": (night + day) / 2, "trades": trades})  # fmt: skip


def after(signal: pd.Series, sessions: int = HOLD) -> tuple[pd.Series, pd.Series]:
    """Nights and days owned: from the open after a signal to the close `sessions` sessions on."""
    s = signal.astype(float)
    day = s.shift(1, fill_value=0.0).rolling(sessions, min_periods=1).max()
    night = s.shift(2, fill_value=0.0).rolling(sessions - 1, min_periods=1).max() if sessions > 1 else 0.0 * s
    return night, day


def month_end(spy: pd.DataFrame, tlt: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    both = spy.index.intersection(tlt.index)
    spy, tlt = spy.loc[both], tlt.loc[both]
    month = pd.Series(both.to_period("M"), both)
    left = month.groupby(month).cumcount(ascending=False)
    left[month == month.iloc[-1]] = 99  # the last month is cut short
    so_far = pd.DataFrame({k: (1 + a["total"]).groupby(month).cumprod() for k, a in (("s", spy), ("t", tlt))})
    choice = (so_far["s"] < so_far["t"]).astype(float).where(left == 4).groupby(month).ffill()
    parts = []
    for a, wanted, name in ((spy, choice == 1, "SPY"), (tlt, choice == 0, "TLT")):
        parts.append(earn(a, wanted & (left <= 2), wanted & (left <= 3), COST[name]))
    return parts[0] + parts[1], pd.DataFrame({"spy": spy["total"], "tlt": tlt["total"]})


def moon(days: pd.DatetimeIndex) -> pd.Series:
    """Is the session's close (21:00 UTC) in the half month around the new moon?"""
    age = ((days + pd.Timedelta(hours=21) - NEW_MOON) / pd.Timedelta(days=1)) % MONTH
    return pd.Series((age < MONTH / 4) | (age > 3 * MONTH / 4), days)


def table(path: Path, columns: int) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        text = z.read(z.namelist()[0]).decode("latin-1")
    lines = text.split("Equal Weighted")[0].splitlines()
    rows = [x.split(",") for x in lines if x[:8].isdigit() and x.count(",") == columns]
    d = pd.DataFrame(rows).set_index(0).astype(float) / 100
    d.index = pd.to_datetime(d.index.str.strip())
    return d[d.index <= END]


def industries() -> tuple[pd.DataFrame, pd.DataFrame]:
    r, f = table(ROOT / "12_Industry_Portfolios_daily_CSV.zip", 12), table(FRENCH, 4)
    assert (r > -0.9).all().all()
    market = (f[1] + f[4]).reindex(r.index)
    week = pd.Series(r.index.to_period("W-SAT"), r.index)
    last = week != week.shift(-1)
    best = (1 + r).groupby(week).prod().rank(axis=1, ascending=False, method="first") <= 3
    wanted = best.reindex(week[last].to_numpy()).set_axis(r.index[last]).astype(float) / 3
    owned = wanted.reindex(r.index).ffill().shift(1)
    trades = (owned - owned.shift(1)).abs().sum(axis=1)
    gross = (owned.shift(1) * r).sum(axis=1)
    d = pd.DataFrame({"gross": gross, "1x": gross - COST["industry"] * trades,
                      "2x": gross - 2 * COST["industry"] * trades, "in": 1.0, "trades": trades})  # fmt: skip
    return d.iloc[10:], pd.DataFrame({"market": market}).iloc[10:]


def rules() -> dict[str, tuple[pd.DataFrame, pd.DataFrame]]:
    spy, tlt, gld = asset("SPY"), asset("TLT"), asset("GLD")
    vix, vix3m = index("vix").reindex(spy.index), index("vix3m").reindex(spy.index)
    out = {"rebalancing": month_end(spy, tlt)}

    def add(name: str, a: pd.DataFrame, night: pd.Series, day: pd.Series, symbol: str) -> None:
        out[name] = (earn(a, night, day, COST[symbol]), a[["total"]])

    curve = spy[spy.index >= vix3m.first_valid_index()]
    add("fear_curve", curve, *after((vix > vix3m).reindex(curve.index)), "SPY")
    add("fear_spike", spy, *after(vix / vix.shift(1) >= 1.2), "SPY")
    both = spy[spy.index.isin(tlt.index)]
    calm = tlt["total"].reindex(both.index)
    add("flight", both, *after((both["total"] <= -0.01) & (calm >= 0.005)), "SPY")
    monday = pd.Series(spy.index.day_of_week == 0, spy.index) & (spy["total"] < 0)
    add("tuesday", spy, *after(monday, 1), "SPY")
    friday = spy.index.to_period("W-SUN").start_time + pd.Timedelta(days=FRIDAY)
    third = pd.Series((friday.day >= 15) & (friday.day <= 21), spy.index)
    add("option_week", spy, third, third, "SPY")
    a = pd.DataFrame(json.loads((ROOT / "auctions.json").read_text(encoding="utf-8"))["data"])
    long = a[a["original_security_term"].isin(["10-Year", "30-Year"])]
    sold = pd.Series(tlt.index.isin(pd.to_datetime(long["auction_date"])), tlt.index).astype(float)
    held = sold.shift(1, fill_value=0.0).rolling(HOLD, min_periods=1).max()
    add("bond_auctions", tlt, held, held, "TLT")
    dark = moon(spy.index).shift(1, fill_value=False)
    add("moon", spy, dark, dark, "SPY")
    always = pd.Series(1.0, gld.index)
    add("gold_night", gld, always, 0 * always, "GLD")
    out["industry_week"] = industries()
    return out


def judge(r: pd.DataFrame, hold: pd.DataFrame) -> dict[str, float]:
    x = np.column_stack([np.ones(len(r)), hold.to_numpy()])
    fit = {k: np.linalg.lstsq(x, r[k].to_numpy(), rcond=None)[0][0] for k in ("gross", "1x", "2x")}
    return {
        "from": r.index[0].year, "time_in": float(r["in"].mean()),
        "trades_year": float(252 * r["trades"].mean()),
        "year_pct": float(252e2 * r["1x"].mean()), "sharpe": float(first.sharpe_ratio(r["1x"], 252)),
        "hold_sharpe": float(first.sharpe_ratio(hold.iloc[:, 0], 252)),
        "gross_extra_pct": 252e2 * fit["gross"], "extra_pct": 252e2 * fit["1x"],
        "t": float(first.newey_west(r["1x"].to_numpy(), x)[0]), "extra_2x_pct": 252e2 * fit["2x"],
    }  # fmt: skip


def study() -> None:
    rows, checks, nets, tables = {}, {}, {}, {}
    for name, (r, hold) in rules().items():
        assert not r[["gross", "1x"]].isna().any().any(), name
        early = r.index < SPLIT
        for part, mask in (("early", early), ("late", ~early)):
            rows[f"{name} {part}"] = judge(r[mask], hold[mask])
            nets[f"odd_{name}_{part}"] = r["1x"][mask]
            tables[f"{name}_{part}"] = r[mask].rename(index=str).rename_axis("session")
        pair = [rows[f"{name} {p}"] for p in ("early", "late")]
        checks[name] = all(p["t"] >= MIN_T and p["extra_2x_pct"] > 0 for p in pair)
    config = {"journal": "2026-12-22-ten-odd-ideas", "split": SPLIT, "end": END, "cost": COST, "hold": HOLD,
              "min_t": MIN_T}  # fmt: skip
    label = next(iter(nets))
    nets.pop(label)
    first_table = tables[label.removeprefix("odd_")]
    run = sys.argv[1] if len(sys.argv) > 1 else ""  # completes a run whose trials are already logged
    first.register(label, "screen:ten_odd_ideas", config, {"rows": rows}, checks,
                   first_table.set_index(pd.DatetimeIndex(first_table.index)), nets, tables, first_table,
                   run_id=run)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-06", periods=12)
    a = pd.DataFrame({"night": 0.01, "day": 0.02}, index=days)
    a["total"] = 1.01 * 1.02 - 1
    signal = pd.Series([0, 1] + [0] * 10, days)
    r = earn(a, *after(signal), 1e-4)  # signal on session 1: open of 2 to close of 6
    assert np.allclose(r["gross"], [0, 0, 0.02, *[a["total"].iloc[0]] * 4, 0, 0, 0, 0, 0])
    assert r["trades"].tolist() == [0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0]
    r = earn(a, *after(signal, 1), 1e-4)
    assert np.allclose(r["gross"], [0, 0, 0.02] + [0] * 9)
    assert r["trades"].tolist() == [0, 0, 2] + [0] * 9
    long = pd.bdate_range("2020-01-01", "2020-04-15")
    up = pd.DataFrame({"night": 0.0, "day": 0.01, "total": 0.01}, index=long)
    r, _ = month_end(up, up * 0.5)  # TLT is the laggard
    owned = r.index[r["in"] > 0]
    assert owned[:4].strftime("%m-%d").tolist() == ["01-28", "01-29", "01-30", "01-31"]
    assert len(owned) == 12
    assert np.isclose(r["gross"].loc["2020-01-29"], 0.005)
    dark = moon(pd.DatetimeIndex(["2024-04-08", "2024-04-23", "2017-08-21", "2025-03-14"]))
    assert dark.tolist() == [True, False, True, False]  # two solar eclipses, two full moons
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
