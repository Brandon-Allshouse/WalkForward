"""The month-end trade at opens only (journal 2026-12-22-month-end-tradable). Offline.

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
COST = {"SPY": 1e-4, "TLT": 2e-4, "UPRO": 2e-4, "TMF": 5e-4}
LEFT, MIN_T = flow.LEFT, 2.0


def owned(spy: pd.DataFrame, tlt: pd.DataFrame) -> dict[str, tuple[pd.Series, pd.Series]]:
    """Nights and days in which the month's loser is owned, for SPY and TLT."""
    rank, left, gone = flow.ranked({"SPY": spy, "TLT": tlt})
    out = {}
    for s in ("SPY", "TLT"):
        worst = rank[s] == 1
        last = (worst & (left == 0)).shift(1, fill_value=False)
        out[s] = ((worst & (left <= LEFT - 2)) | (last & (gone == 0)), worst & (left <= LEFT - 1))
    return out


def total(parts: list[pd.DataFrame]) -> pd.DataFrame:
    """Both parts on the same money, one after the other: gross returns compound, costs add up."""
    a, b = parts
    out = a + b
    both = a["gross"] * b["gross"]
    return out.assign(**{k: out[k] + both for k in ("gross", "1x", "2x")})


def loser(funds: dict[str, pd.DataFrame], own: dict[str, tuple[pd.Series, pd.Series]]) -> pd.DataFrame:
    """`funds`: what to buy when SPY or TLT is the loser, by name; the first stands for SPY."""
    return total(
        [ten.earn(a, *own[k], COST[s]) for k, (s, a) in zip(("SPY", "TLT"), funds.items(), strict=True)]
    )


def core(spy: pd.DataFrame, tlt: pd.DataFrame, own: dict[str, tuple[pd.Series, pd.Series]]) -> pd.DataFrame:
    night, day = own["TLT"]
    return total([ten.earn(spy, ~night, ~day, COST["SPY"]), ten.earn(tlt, night, day, COST["TLT"])])


def study() -> None:
    funds = flow.shared("SPY", "TLT")
    spy, tlt = funds["SPY"], funds["TLT"]
    own = owned(spy, tlt)
    triple = flow.shared("UPRO", "TMF")
    days = triple["UPRO"].index
    assert days.isin(spy.index).all()
    own_3x = {k: (n.reindex(days), d.reindex(days)) for k, (n, d) in own.items()}
    runs = {
        "loser_only": loser(funds, own),
        "spy_otherwise": core(spy, tlt, own),
        "three_times": loser(triple, own_3x),
    }
    hold = pd.DataFrame({"spy": spy["total"], "tlt": tlt["total"]})
    rows, checks = {}, {}
    for name, r in runs.items():
        assert not r[["gross", "1x"]].isna().any().any(), name
        h = hold.loc[r.index]
        early = r.index < ten.SPLIT
        for part, mask in (("all", early | ~early), ("early", early), ("late", ~early)):
            row = ten.judge(r[mask], h[mask])
            c = ten.first.compare(r["1x"][mask], h["spy"][mask])
            row |= {"sharpe_2x": float(ten.first.sharpe_ratio(r["2x"][mask], 252)), "paired_t": c["paired_t"],
                    "vol_pct": float(100 * np.sqrt(252) * r["1x"][mask].std()),
                    "worst_day_pct": float(100 * r["1x"][mask].min()),
                    "drawdown": float(ten.first.max_drawdown((1 + r["1x"][mask]).cumprod()))}  # fmt: skip
            rows[f"{name} {part}"] = row
        a = rows[f"{name} all"]
        if name == "spy_otherwise":
            checks[name] = (
                a["sharpe"] > a["hold_sharpe"]
                and a["paired_t"] >= MIN_T
                and a["sharpe_2x"] > a["hold_sharpe"]
            )
        else:
            halves = all(rows[f"{name} {p}"]["extra_pct"] > 0 for p in ("early", "late"))
            checks[name] = (
                a["t"] >= MIN_T and a["extra_2x_pct"] > 0 and halves and a["sharpe"] > a["hold_sharpe"]
            )
    config = {"journal": "2026-12-22-month-end-tradable", "cost": COST, "left": LEFT, "min_t": MIN_T}
    tables = {k: d.rename(index=str).rename_axis("session") for k, d in runs.items()}
    others = {f"tradable_{k}": d["1x"] for k, d in runs.items() if k != "loser_only"}
    run = sys.argv[1] if len(sys.argv) > 1 else ""
    main, table = runs["loser_only"], tables["loser_only"]
    label, kind = "tradable_loser_only", "etf:month_end_tradable"
    ten.first.register(label, kind, config, {"rows": rows}, checks, main, others, tables, table, run_id=run)
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-01", "2020-03-20")

    def fund(night: float, day: float) -> pd.DataFrame:
        a = pd.DataFrame({"night": night, "day": day}, index=days)
        return a.assign(total=(1 + night) * (1 + day) - 1)

    spy, tlt = fund(0.004, 0.006), fund(-0.004, -0.006)
    own = owned(spy, tlt)
    r = loser({"SPY": spy, "TLT": tlt}, own)["gross"]  # TLT: open of January 28 to the open of February 3
    assert np.isclose(r["2020-01-27"], 0)
    assert np.isclose(r["2020-01-28"], -0.006)
    assert np.allclose(r["2020-01-29":"2020-01-31"], tlt["total"].iloc[0])
    assert np.isclose(r["2020-02-03"], -0.004)
    assert np.isclose(r["2020-02-04"], 0)
    c = core(spy, tlt, own)["gross"]
    assert np.isclose(c["2020-01-28"], 1.004 * 0.994 - 1)
    assert np.isclose(c["2020-02-03"], 0.996 * 1.006 - 1)
    assert np.isclose(c["2020-02-04"], spy["total"].iloc[0])
    own = owned(tlt, spy)  # stocks lose: nothing to switch
    assert np.allclose(core(tlt, spy, own)["gross"], tlt["total"])
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
