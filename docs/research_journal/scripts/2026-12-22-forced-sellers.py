"""Municipal funds at New Year and threshold rebalancing (journal 2026-12-22-forced-sellers). Offline.

python <this script> check    # timing on made-up prices
python <this script> [run id] # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "flow", Path(__file__).with_name("2026-12-22-seven-flow-ideas.py")
)
assert _spec is not None
assert _spec.loader is not None
flow = importlib.util.module_from_spec(_spec)
sys.modules["flow"] = flow
_spec.loader.exec_module(flow)

ten = flow.ten
FUNDS = [
    "NEA", "NVG", "NZF", "NAD", "NUV", "NMZ", "VKQ", "VMO", "VGM", "IIM", "IQI", "MYI", "MQY", "MHD", "MUA",
    "EIM", "EVN", "PML", "LEO", "DSM", "MFM", "NUW", "MMU", "SBI", "MHF",
]  # fmt: skip
SIDE, BEFORE, AFTER, WORTH = 20e-4, 4, 5, 80e-4
BANDS, STOCKS, SPREAD, FAR = np.arange(26) / 1000, 0.6, 250, 1.0
COST = {"SPY": 1e-4, "TLT": 2e-4}
MIN_T, HALF, PAPER_END = 2.0, 2016, "2023-03-17"


def turns(days: pd.DatetimeIndex) -> pd.Series:
    """For each session earned around a month's end: the new month's first day; NaT elsewhere."""
    month, left, gone = flow.month_left(days)
    new = month.dt.to_timestamp()
    out = pd.Series(pd.NaT, days, dtype="datetime64[ns]")
    out[gone < AFTER] = new[gone < AFTER]
    before = left < BEFORE
    out[before] = (month[before] + 1).dt.to_timestamp()
    out[month == month.iloc[0]] = out[month == month.iloc[0]].where(before)
    return out


def windows(basket: pd.Series, bench: pd.Series) -> pd.DataFrame:
    """One row a month turn: compounded returns of basket and benchmark, only complete windows."""
    turn = turns(pd.DatetimeIndex(basket.index))
    both = pd.DataFrame({"basket": 1 + basket, "bench": 1 + bench}).groupby(turn)
    out = both.prod()[both.size() == BEFORE + AFTER] - 1
    out["excess"] = out["basket"] - out["bench"]
    return out


def deviation(stocks: np.ndarray, bonds: np.ndarray) -> np.ndarray:
    """Average deviation of the stock weight over the bands, at each close, before any reset."""
    weight, out = np.full(len(BANDS), STOCKS), np.empty(len(stocks))
    for i, (s, b) in enumerate(zip(stocks, bonds, strict=True)):
        weight = weight * (1 + s) / (weight * (1 + s) + (1 - weight) * (1 + b))
        off = weight - STOCKS
        out[i] = off.mean()
        weight = np.where(np.abs(off) > BANDS, STOCKS, weight)
    return out


def switched(funds: dict[str, pd.DataFrame], away: pd.Series) -> pd.DataFrame:
    """SPY, but TLT from the open after a close where `away` is true to the open after it isn't."""
    day = away.shift(1, fill_value=False)
    night = away.shift(2, fill_value=False)
    a = ten.earn(funds["SPY"], ~night, ~day, COST["SPY"])
    b = ten.earn(funds["TLT"], night, day, COST["TLT"])
    both = a["gross"] * b["gross"]
    out: pd.DataFrame = a + b
    return out.assign(**{k: out[k] + both for k in ("gross", "1x", "2x")})


def welch(x: pd.Series, y: pd.Series) -> float:
    return float((x.mean() - y.mean()) / np.sqrt(x.var() / len(x) + y.var() / len(y)))


def study() -> None:
    bench = ten.asset("MUB")["total"]
    totals = pd.DataFrame({s: ten.asset(f"muni_cef/{s}")["total"] for s in FUNDS}).reindex(bench.index)
    assert (totals.notna().sum(axis=1) >= 20).all()
    basket = totals.mean(axis=1)
    w = windows(basket, bench)
    year = w[w.index.month == 1].copy()
    year["1x"], year["2x"] = year["excess"] - 2 * SIDE, year["excess"] - 4 * SIDE
    other = w[w.index.month != 1]["excess"]
    early = year.index.year <= HALF
    n = len(year)
    a = {
        "years": n, "gross_bps": 1e4 * year["excess"].mean(), "net_bps": 1e4 * year["1x"].mean(),
        "t": year["1x"].mean() / (year["1x"].std() / np.sqrt(n)), "net2_bps": 1e4 * year["2x"].mean(),
        "median_net_bps": 1e4 * year["1x"].median(), "won": (year["1x"] > 0).mean(),
        "early_net_bps": 1e4 * year["1x"][early].mean(), "late_net_bps": 1e4 * year["1x"][~early].mean(),
        "other_months_gross_bps": 1e4 * other.mean(), "welch_t": welch(year["excess"], other),
        "basket_itself_bps": 1e4 * year["basket"].mean(), "worst_net_bps": 1e4 * year["1x"].min(),
    }  # fmt: skip
    checks = {"municipal_new_year": bool(
        a["net_bps"] >= 1e4 * WORTH and a["t"] >= MIN_T and a["net2_bps"] > 0 and a["median_net_bps"] > 0
        and min(a["early_net_bps"], a["late_net_bps"]) > 0 and a["welch_t"] >= MIN_T)}  # fmt: skip

    funds = flow.shared("SPY", "TLT")
    spy, tlt = funds["SPY"]["total"], funds["TLT"]["total"]
    raw = pd.Series(deviation(spy.to_numpy(), tlt.to_numpy()), spy.index)
    signal = raw / raw.rolling(SPREAD).std()
    r = switched(funds, signal > FAR)
    use = signal.notna()
    r, held = r[use], spy[use]
    late = r.index.year >= HALF
    rows = {}
    for name, mask in (
        ("all", late | ~late),
        ("early", ~late),
        ("late", late),
        ("unseen", r.index > PAPER_END),
    ):
        rows[name] = ten.first.compare(r["1x"][mask], held[mask])
    rows["2x"] = ten.first.compare(r["2x"], held)
    ahead = (spy - tlt).shift(-1)[use].dropna()
    x = np.column_stack([np.ones(len(ahead)), signal.loc[ahead.index]])
    slope = float(np.linalg.lstsq(x, ahead.to_numpy(), rcond=None)[0][1])
    info = {
        "slope_bps": 1e4 * slope,
        "corr": float(ahead.corr(signal.loc[ahead.index])),
        "switches_year": 252 * r["trades"].mean() / 2,
        "away": float((signal > FAR)[use].mean()),
    }
    checks["threshold"] = bool(
        rows["all"]["paired_t"] >= MIN_T
        and all(rows[k]["sharpe"] > rows[k]["spy_sharpe"] for k in ("all", "2x", "early", "late"))
    )
    owned = turns(pd.DatetimeIndex(basket.index))
    in_year = owned.dt.month.eq(1).to_numpy()
    day = pd.DataFrame({"gross": np.where(in_year, basket, 0.0)}, index=basket.index)
    edge = pd.Series(in_year, basket.index)
    legs = (edge & ~edge.shift(1, fill_value=False)).astype(int) + (edge & ~edge.shift(-1, fill_value=False))
    day["1x"], day["2x"] = day["gross"] - SIDE * legs, day["gross"] - 2 * SIDE * legs
    config = {
        "journal": "2026-12-22-forced-sellers",
        "funds": FUNDS,
        "side": SIDE,
        "far": FAR,
        "spread": SPREAD,
    }
    tables = {
        k: v.rename(index=str).rename_axis("session") for k, v in (("municipal", day), ("threshold", r))
    }
    tables["municipal_years"] = year.rename(index=str).rename_axis("year")
    metrics = {"municipal": a, "threshold": rows, "threshold_info": info}
    run, kind = sys.argv[1] if len(sys.argv) > 1 else "", "etf:forced_sellers"
    others = {"forced_threshold": r["1x"]}
    ten.first.register(
        "forced_municipal", kind, config, metrics, checks, day, others, tables, day, run_id=run
    )
    print({k: round(float(v), 2) for k, v in a.items()})
    print((1e4 * year).round(0).to_string())
    print(pd.DataFrame(rows).T.round(3).to_string())
    print({k: round(v, 3) for k, v in info.items()}, checks)


def check() -> None:
    days = pd.bdate_range("2019-12-02", "2020-02-28")
    t = turns(days)
    new_year = t[t == pd.Timestamp("2020-01-01")].index
    assert new_year.strftime("%m-%d").tolist() == [
        "12-26", "12-27", "12-30", "12-31", "01-01", "01-02", "01-03", "01-06", "01-07",
    ]  # fmt: skip
    assert t["2019-12-02":"2019-12-25"].isna().all()
    w = windows(pd.Series(0.01, days), pd.Series(0.0, days))
    assert w.index.strftime("%m").tolist() == ["01", "02"]
    assert np.allclose(w["excess"], 1.01**9 - 1)
    d = deviation(np.array([0.01, 0.0]), np.zeros(2))
    up = 0.6 * 1.01 / (0.6 * 1.01 + 0.4) - 0.6  # 0.24 points: bands of 0, 0.1 and 0.2 are reset
    assert np.allclose(d, [up, up * 23 / 26])
    fund = pd.DataFrame({"night": 0.0, "day": 0.0, "total": 0.0}, index=days)
    funds = {"SPY": fund, "TLT": fund.assign(night=0.01, day=0.02)}
    away = pd.Series(False, days)
    away.iloc[5] = True  # TLT from the open of 6 to the open of 7
    assert np.allclose(switched(funds, away)["gross"].iloc[5:9], [0, 0.02, 0.01, 0])
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
