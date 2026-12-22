"""Three flow ideas on unused data (journal 2026-12-22-flow-follow-ups). Offline.

python <this script> check    # timing on made-up returns
python <this script> [run id] # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


abroad = load("abroad", "2026-12-22-month-end-abroad.py")
base, ten = abroad.base, abroad.ten
MUNICIPAL, THIN = ["TFI", "HYD", "SUB", "VTEB"], ["BKLN", "PCY", "EMB", "PFF"]
COST, FUND_COST, LEFT, TREND = 2e-4, 3e-4, 4, 10
MIN_T, MIN_T_ONE = 2.0, 1.65


def close_to_close(own: pd.DataFrame, r: pd.DataFrame, cost: float) -> pd.DataFrame:
    """`own`: 1 where the asset's return of that session is earned."""
    own = own.astype(float)
    trades = (own - own.shift(1, fill_value=0.0)).abs().sum(axis=1)
    gross = (own * r).sum(axis=1)
    return pd.DataFrame({"gross": gross, "1x": gross - cost * trades, "2x": gross - 2 * cost * trades,
                         "in": own.sum(axis=1), "trades": trades})  # fmt: skip


def payback(r: pd.DataFrame) -> pd.DataFrame:
    choice, left = base.laggard(r, LEFT)
    month = pd.Series(r.index.to_period("M"), r.index)
    gone = month.groupby(month).cumcount()
    lost = choice.where(left == 0).ffill().shift(1)
    own = pd.DataFrame({"stocks": (lost == 0) & (gone < LEFT), "bonds": (lost == 1) & (gone < LEFT)})
    return close_to_close(own, r, COST)


def bonds(r: pd.DataFrame) -> pd.DataFrame:
    _, left = base.laggard(r, LEFT)
    return close_to_close(pd.DataFrame({"stocks": 0.0 * left, "bonds": left < LEFT}), r, COST)


def trend(total: pd.Series) -> pd.DataFrame:
    level = (1 + total).cumprod()
    own = (level > level.rolling(TREND).mean()).astype(float).shift(2, fill_value=0.0)
    return close_to_close(own.to_frame("fund"), total.to_frame("fund"), FUND_COST)


def average(frames: list[pd.DataFrame]) -> pd.DataFrame:
    out: pd.DataFrame = pd.concat(frames).groupby(level=0).mean().sort_index()
    return out


def group(symbols: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    totals = [ten.asset(s)["total"] for s in symbols]
    return average([trend(t) for t in totals]), average([t.to_frame("fund") for t in totals])


def study() -> None:
    data = {k: abroad.country(k) for k in abroad.STOCKS}
    f = ten.table(ten.FRENCH, 4)
    y = pd.read_csv(base.YIELDS, index_col=0, parse_dates=True).iloc[:, 0].dropna()
    old = pd.DataFrame({"stocks": f[1] + f[4], "bonds": base.bond(base.on_days(y, f.index))}).dropna()
    old = old[(old.index >= base.OLD[0]) & (old.index <= base.OLD[1])]
    held = average(list(data.values()))
    rows, runs, checks = {}, {}, {}
    for name, rule in (("payback", payback), ("bonds", bonds)):
        each = {k: rule(r) for k, r in data.items()}
        for k, r in data.items():
            rows[f"{name} {k}"] = ten.judge(each[k], r if name == "payback" else r[["bonds"]])
        runs[f"{name}_abroad"], runs[f"{name}_us_old"] = average(list(each.values())), rule(old)
        rows[f"{name} average"] = p = ten.judge(runs[f"{name}_abroad"], held)
        rows[f"{name} US 1980-2002"] = ten.judge(runs[f"{name}_us_old"], old)
        checks[name] = (p["t"] >= MIN_T_ONE and p["extra_2x_pct"] > 0
                        and sum(rows[f"{name} {k}"]["extra_pct"] > 0 for k in data) >= 3)  # fmt: skip
    local, own = group(MUNICIPAL)
    for part, mask in (("early", local.index < ten.SPLIT), ("late", local.index >= ten.SPLIT)):
        runs[f"municipal_{part}"] = local[mask]
        rows[f"municipal {part}"] = ten.judge(local[mask], own[mask])
    pair = [rows[f"municipal {p}"] for p in ("early", "late")]
    checks["municipal"] = all(p["t"] >= MIN_T and p["extra_2x_pct"] > 0 for p in pair)
    runs["thin_funds"], own = group(THIN)
    rows["thin funds"] = ten.judge(runs["thin_funds"], own)
    config = {"journal": "2026-12-22-flow-follow-ups", "municipal": MUNICIPAL, "thin": THIN, "left": LEFT,
              "trend": TREND, "cost": [COST, FUND_COST]}  # fmt: skip
    tables = {k: d.rename(index=str).rename_axis("session") for k, d in runs.items()}
    others = {f"follow_{k}": d["1x"] for k, d in runs.items() if k != "payback_abroad"}
    run = sys.argv[1] if len(sys.argv) > 1 else ""
    ten.first.register(
        "follow_payback_abroad",
        "etf:flow_follow_ups",
        config,
        {"rows": rows},
        checks,
        runs["payback_abroad"],
        others,
        tables,
        tables["payback_abroad"],
        run_id=run,
    )
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-01", "2020-03-20")
    r = pd.DataFrame({"stocks": 0.01, "bonds": -0.01}, index=days)
    x = payback(r)
    assert x.index[x["in"] > 0].strftime("%m-%d").tolist() == [
        "02-03", "02-04", "02-05", "02-06", "03-02", "03-03", "03-04", "03-05",
    ]  # fmt: skip
    assert np.allclose(x["gross"][x["in"] > 0], 0.01)
    x = bonds(r)
    assert x.index[x["in"] > 0][:4].strftime("%m-%d").tolist() == ["01-28", "01-29", "01-30", "01-31"]
    assert np.allclose(x["gross"][x["in"] > 0], -0.01)
    move = pd.Series([0.0] * 10 + [0.01] + [0.0] * 3 + [-0.05] + [0.0] * 5)
    x = trend(move)  # above from close 10 to close 13, earned from session 12 to session 15
    assert x["in"].to_numpy().nonzero()[0].tolist() == [12, 13, 14, 15]
    assert np.isclose(x["gross"].sum(), -0.05)
    assert np.isclose((x["gross"] - x["1x"]).sum(), 2 * FUND_COST)
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
