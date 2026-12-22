"""Seven rules on flows and slow prices, two periods (journal 2026-12-22-seven-flow-ideas). Offline.

python <this script> check    # timing on made-up prices
python <this script> [run id] # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location("ten", Path(__file__).with_name("2026-12-22-ten-odd-ideas.py"))
assert _spec is not None
assert _spec.loader is not None
ten = importlib.util.module_from_spec(_spec)
sys.modules["ten"] = ten
_spec.loader.exec_module(ten)

COST = {"SPY": 1e-4, "TLT": 2e-4, "GLD": 2e-4, "EFA": 2e-4, "HYG": 2e-4, "MUB": 3e-4, "SVXY": 5e-4}
LEFT, TREND, MIN_T = 4, 10, 2.0
Rule = tuple[pd.DataFrame, pd.DataFrame]


def shared(*symbols: str) -> dict[str, pd.DataFrame]:
    funds = {s: ten.asset(s) for s in symbols}
    days = sorted(set.intersection(*[set(a.index) for a in funds.values()]))
    return {s: a.loc[days] for s, a in funds.items()}


def month_left(days: pd.DatetimeIndex) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Month, sessions left in it, and sessions gone (0 = first). The last month is cut short: 99 left."""
    month = pd.Series(days.to_period("M"), days)
    left = month.groupby(month).cumcount(ascending=False)
    left[month == month.iloc[-1]] = 99
    return month, left, month.groupby(month).cumcount()


def ranked(funds: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Month-to-date rank (1 = worst) at the decision, kept to the month's end; sessions left and gone."""
    totals = pd.DataFrame({s: a["total"] for s, a in funds.items()})
    month, left, gone = month_left(totals.index)
    rank = (1 + totals).groupby(month).cumprod().rank(axis=1, method="first")
    return rank.where(left == LEFT).groupby(month).ffill(), left, gone


def add(funds: dict[str, pd.DataFrame], night: dict[str, pd.Series], day: dict[str, pd.Series]) -> Rule:
    parts = [ten.earn(a, night[s], day[s], COST[s]) for s, a in funds.items()]
    out: pd.DataFrame = parts[0]
    for p in parts[1:]:
        out = out + p
    return out, pd.DataFrame({s: a["total"] for s, a in funds.items()})


def laggard(funds: dict[str, pd.DataFrame]) -> Rule:
    rank, left, _ = ranked(funds)
    worst = {s: (rank[s] == 1) & (left >= 0) for s in funds}
    return add(funds, {s: w & (left <= LEFT - 2) for s, w in worst.items()},
               {s: w & (left <= LEFT - 1) for s, w in worst.items()})  # fmt: skip


def payback(funds: dict[str, pd.DataFrame]) -> Rule:
    rank, left, gone = ranked(funds)
    winner = (rank == len(funds)).where(left == 0).ffill().shift(1).fillna(False).astype(bool)
    own = {s: winner[s] & (gone < LEFT) for s in funds}
    return add(funds, own, own)


def month_end(funds: dict[str, pd.DataFrame]) -> Rule:
    _, left, _ = month_left(next(iter(funds.values())).index)
    own = dict.fromkeys(funds, left < LEFT)
    return add(funds, own, own)


def while_true(funds: dict[str, pd.DataFrame], state: pd.Series) -> Rule:
    s = state.astype(float)
    day, night = s.shift(1, fill_value=0.0), s.shift(2, fill_value=0.0)
    return add(funds, dict.fromkeys(funds, night), dict.fromkeys(funds, day))


def above(a: pd.DataFrame) -> pd.Series:
    level = (1 + a["total"]).cumprod()
    return level > level.rolling(TREND).mean()


def rules() -> dict[str, Rule]:
    pair, junk, municipal, fear = shared("SPY", "TLT"), shared("HYG"), shared("MUB"), shared("SVXY")
    days = fear["SVXY"].index
    calm = ten.index("vix").reindex(days) < ten.index("vix3m").reindex(days)
    short_fear, _ = while_true(fear, calm)
    return {
        "payback": payback(pair), "bond_month_end": month_end({"TLT": ten.asset("TLT")}),
        "laggard_of_four": laggard(shared("SPY", "EFA", "TLT", "GLD")),
        "home_or_abroad": laggard(shared("SPY", "EFA")), "junk_trend": while_true(junk, above(junk["HYG"])),
        "municipal_trend": while_true(municipal, above(municipal["MUB"])),
        "selling_fear": (short_fear, ten.asset("SPY")[["total"]].reindex(days)),
    }  # fmt: skip


def study() -> None:
    rows, checks, tables = {}, {}, {}
    for name, (r, hold) in rules().items():
        assert not r[["gross", "1x"]].isna().any().any(), name
        assert not hold.isna().any().any(), name
        early = r.index < ten.SPLIT
        for part, mask in (("early", early), ("late", ~early)):
            row = ten.judge(r[mask], hold[mask])
            row["worst_day_pct"] = 100 * r["1x"][mask].min()
            row["drawdown"] = ten.first.max_drawdown((1 + r["1x"][mask]).cumprod())
            rows[f"{name} {part}"] = row
            tables[f"{name}_{part}"] = r[mask].rename(index=str).rename_axis("session")
        pair = [rows[f"{name} {p}"] for p in ("early", "late")]
        checks[name] = all(p["t"] >= MIN_T and p["extra_2x_pct"] > 0 for p in pair)
    config = {"journal": "2026-12-22-seven-flow-ideas", "cost": COST, "left": LEFT, "trend": TREND}
    label, *rest = tables
    main = tables[label].set_index(pd.DatetimeIndex(tables[label].index))
    others = {f"flow_{k}": tables[k].set_index(pd.DatetimeIndex(tables[k].index))["1x"] for k in rest}
    ten.first.register(
        f"flow_{label}",
        "screen:seven_flow_ideas",
        config,
        {"rows": rows},
        checks,
        main,
        others,
        tables,
        tables[label],
        run_id=sys.argv[1] if len(sys.argv) > 1 else "",
    )
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-01", "2020-03-20")

    def fund(night: float, day: float) -> pd.DataFrame:
        a = pd.DataFrame({"night": night, "day": day}, index=days)
        return a.assign(total=(1 + night) * (1 + day) - 1)

    funds = {"SPY": fund(0.004, 0.006), "TLT": fund(-0.004, -0.006)}
    r, _ = laggard(funds)  # TLT, from the open of January 28 to the close of the 31st
    assert r.index[r["in"] > 0][:4].strftime("%m-%d").tolist() == ["01-28", "01-29", "01-30", "01-31"]
    assert np.isclose(r["gross"].loc["2020-01-28"], -0.006)
    assert np.isclose(r["gross"].loc["2020-01-31"], funds["TLT"]["total"].iloc[0])
    r, _ = payback(funds)  # SPY, the first four sessions of February and of March
    assert r.index[r["in"] > 0].strftime("%m-%d").tolist() == [
        "02-03", "02-04", "02-05", "02-06", "03-02", "03-03", "03-04", "03-05",
    ]  # fmt: skip
    assert np.allclose(r["gross"][r["in"] > 0], funds["SPY"]["total"].iloc[0])
    r, _ = month_end({"TLT": funds["TLT"]})
    assert r["in"].gt(0).sum() == 8
    state = pd.Series(False, days)
    state.iloc[5:7] = True  # seen at closes 5 and 6: owned from the open of 6 to the open of 8
    r, _ = while_true({"SPY": funds["SPY"]}, state)
    assert np.allclose(r["gross"].iloc[5:10], [0, 0.006, funds["SPY"]["total"].iloc[0], 0.004, 0])
    assert r["trades"].sum() == 2
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
