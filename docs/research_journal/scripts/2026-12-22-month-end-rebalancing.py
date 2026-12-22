"""The month's laggard of stocks and bonds, held into its end (journal 2026-12-22-month-end-rebalancing).

python <this script> check    # on made-up data
python <this script>          # from the main checkout, offline: registered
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


ten = load("ten", "2026-12-22-ten-odd-ideas.py")
YIELDS = ten.ROOT / "DGS10.csv"
OLD, OLDER = ("1980-01-01", "2002-07-29"), ("1962-02-01", "1979-12-31")
OLD_COST, LEFT, MIN_T, MIN_T_OLD = 2e-4, 4, 2.0, 1.65
YEARS, HALF = 10, 2


def on_days(y: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """The yield on each stock session; a bond holiday keeps the last one, so no stock return is lost."""
    return y.reindex(y.index.union(days)).ffill(limit=5).reindex(days)


def bond(y: pd.Series) -> pd.Series:
    """Daily return of a 10-year par bond from its yield (percent): interest, duration, convexity."""
    last, now = y.shift(1) / 100, y / 100
    periods = np.arange(1, HALF * YEARS + 1)
    rate = last.to_numpy()[:, None] / HALF
    flows = np.where(periods == periods[-1], 1.0, 0.0) + rate
    value = flows / (1 + rate) ** periods
    duration = (value * periods / HALF).sum(axis=1) / (1 + rate[:, 0])
    convexity = (value * periods * (periods + 1)).sum(axis=1) / HALF**2 / (1 + rate[:, 0]) ** 2
    change = (now - last).to_numpy()
    days = pd.Series(y.index, y.index).diff().dt.days
    return last * days / 365 - duration * change + convexity * change**2 / 2


def laggard(r: pd.DataFrame, left_at: int, shift: int = 0) -> tuple[pd.DataFrame, pd.Series]:
    """Month-to-date loser (1 = stocks) at `left_at` + `shift` sessions left; and that count."""
    month = pd.Series(r.index.to_period("M"), r.index)
    left = month.groupby(month).cumcount(ascending=False) - shift
    left[month == month.iloc[-1]] = 99  # the last month may be cut short
    so_far = (1 + r).groupby(month).cumprod()
    choice = (so_far["stocks"] < so_far["bonds"]).astype(float).where(left == left_at).groupby(month).ffill()
    return choice, left


def old_sample(r: pd.DataFrame) -> pd.DataFrame:
    """Close to close: decided at `LEFT` sessions left, bought one close later."""
    choice, left = laggard(r, LEFT)
    own = pd.DataFrame({"stocks": choice == 1, "bonds": choice == 0}, dtype=float)
    own = own.mul(((left >= 0) & (left <= LEFT - 2)).astype(float), axis=0)
    gross = (own * r).sum(axis=1)
    trades = (own - own.shift(1, fill_value=0)).abs().sum(axis=1)
    return pd.DataFrame({"gross": gross, "1x": gross - OLD_COST * trades, "2x": gross - 2 * OLD_COST * trades,
                         "in": own.sum(axis=1), "trades": trades})  # fmt: skip


def new_sample(spy: pd.DataFrame, tlt: pd.DataFrame, left_at: int = LEFT, shift: int = 0) -> pd.DataFrame:
    """As in the screen: bought at the open after the decision, sold at the window's last close."""
    choice, left = laggard(pd.DataFrame({"stocks": spy["total"], "bonds": tlt["total"]}), left_at, shift)
    out = 0
    for a, who, name in ((spy, 1, "SPY"), (tlt, 0, "TLT")):
        mine = (choice == who) & (left >= 0)
        out = out + ten.earn(a, mine & (left <= left_at - 2), mine & (left <= left_at - 1), ten.COST[name])
    return out


def on_top(spy: pd.DataFrame, tlt: pd.DataFrame) -> pd.DataFrame:
    """SPY always, but TLT in the window when SPY is the month's winner."""
    choice, left = laggard(pd.DataFrame({"stocks": spy["total"], "bonds": tlt["total"]}), LEFT)
    away = (choice == 0) & (left >= 0)
    night, day = away & (left <= LEFT - 2), away & (left <= LEFT - 1)
    a = ten.earn(spy, ~night, ~day, ten.COST["SPY"])
    b = ten.earn(tlt, night, day, ten.COST["TLT"])
    out: pd.DataFrame = a + b
    both = a["gross"] * b["gross"]  # a switch day holds one fund overnight and the other from the open
    return out.assign(**{k: out[k] + both for k in ("gross", "1x", "2x")})


def study() -> None:
    f = ten.table(ten.FRENCH, 4)
    y = pd.read_csv(YIELDS, index_col=0, parse_dates=True).iloc[:, 0].dropna()
    r = pd.DataFrame({"stocks": f[1] + f[4], "bonds": bond(on_days(y, f.index))}).dropna()
    old = {k: r[(r.index >= a) & (r.index <= b)] for k, (a, b) in (("old", OLD), ("older", OLDER))}
    spy, tlt = ten.asset("SPY"), ten.asset("TLT")
    both = spy.index.intersection(tlt.index)
    spy, tlt = spy.loc[both], tlt.loc[both]
    hold = pd.DataFrame({"spy": spy["total"], "tlt": tlt["total"]})
    series = {"old": old_sample(old["old"]), "older": old_sample(old["older"]), "on_top": on_top(spy, tlt)}
    rows = {k: ten.judge(series[k], old[k]) for k in old}
    for n in (3, 5, 6):
        series[f"left_{n}"] = new_sample(spy, tlt, n)
        rows[f"left_{n}"] = ten.judge(series[f"left_{n}"], hold)
    rows["screen"] = ten.judge(new_sample(spy, tlt), hold)
    placebo = {s: ten.judge(new_sample(spy, tlt, LEFT, s), hold) for s in range(4, 13)}
    top = series["on_top"]
    early = top.index < ten.SPLIT
    beat = {
        k: ten.first.compare(top[c][m], spy["total"][m])
        for k, c, m in (("1x", "1x", early | ~early), ("2x", "2x", early | ~early),
                        ("early", "1x", early), ("late", "1x", ~early))
    }  # fmt: skip
    checks = {
        "A_older_years": rows["old"]["extra_2x_pct"] > 0 and rows["old"]["t"] >= MIN_T_OLD,
        "B_paired_t": beat["1x"]["paired_t"] >= MIN_T,
        "B_2x_and_both_parts": all(
            beat[k]["sharpe"] > beat[k]["spy_sharpe"] for k in ("2x", "early", "late")
        ),
    }
    metrics = {"rows": rows, "on_top": beat, "placebo": {str(s): p for s, p in placebo.items()},
               "drawdown": {k: float(ten.first.max_drawdown((1 + x).cumprod()))
                            for k, x in (("on_top", top["1x"]), ("spy", spy["total"]))}}  # fmt: skip
    config = {"journal": "2026-12-22-month-end-rebalancing", "old": OLD, "older": OLDER, "left": LEFT,
              "cost": ten.COST, "old_cost": OLD_COST}  # fmt: skip
    tables = {k: x.rename(index=str).rename_axis("session") for k, x in series.items()}
    others = {f"month_end_{k}": x["1x"] for k, x in series.items() if k != "old"}
    run = sys.argv[1] if len(sys.argv) > 1 else ""
    ten.first.register("month_end_old", "etf:month_end", config, metrics, checks, series["old"], others,
                       tables, tables["old"], run_id=run)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(pd.DataFrame(beat).T.round(3).to_string())
    print(pd.DataFrame(placebo).T[["extra_pct", "t"]].round(2).T.to_string())
    print(checks, metrics["drawdown"])


def check() -> None:
    y = pd.Series([5.0, 5.0, 5.1], pd.to_datetime(["2000-01-03", "2000-01-04", "2000-01-05"]))
    b = bond(y)
    assert np.isclose(b.iloc[1], 0.05 / 365)
    price = sum((0.025 + (n == 20)) / (1 + 0.051 / 2) ** n for n in range(1, 21))
    assert np.isclose(b.iloc[2], 0.05 / 365 + price - 1, atol=1e-5)
    days = pd.bdate_range("2000-01-03", "2000-03-31")
    r = pd.DataFrame({"stocks": 0.01, "bonds": -0.01}, index=days)
    x = old_sample(r)
    owned = x.index[x["in"] > 0]
    assert owned[:3].strftime("%m-%d").tolist() == ["01-27", "01-28", "01-31"]
    assert len(owned) == 6
    assert np.allclose(x.loc["2000-01-27", ["gross", "1x"]], [-0.01, -0.01 - OLD_COST])
    prices = pd.DataFrame({"night": 0.004, "day": 0.006}, index=days)
    prices["total"] = 1.004 * 1.006 - 1
    flat = 0 * prices
    top = on_top(prices, flat)  # SPY is the winner: out of it from the open with three sessions left
    assert np.isclose(top["gross"].loc["2000-01-26"], 0.004)
    assert np.allclose(top["gross"].loc["2000-01-27":"2000-01-31"], 0)
    assert np.isclose(top["gross"].loc["2000-02-01"], prices["total"].iloc[0])
    screen = ten.month_end(prices, flat)[0]
    assert np.allclose(new_sample(prices, flat)[["1x", "2x"]], screen[["1x", "2x"]])
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
