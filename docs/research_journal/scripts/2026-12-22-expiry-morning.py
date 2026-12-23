"""SPY over the night before the monthly option settlement (journal 2026-12-22-expiry-morning).

python <this script> check           # made-up data: dates, returns, costs, verdicts
python <this script> count           # from the main checkout, offline: events and power, no event's return
python <this script> study [run id]  # from the main checkout, offline: registered once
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
first = ten.first

FUNDS = {"SPY": "SPY", "QQQ": "etf/QQQ", "IWM": "etf/IWM"}
START, PUBLISHED = "2003-01-01", "2021-12-31"  # the paper's sample; after it the data are fresh
COST = 1e-4  # a side at 1x
MIN_T, CONTROL_T, POWER = 2.5, 2.0, 0.84


def settlements(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Each month's third Friday, or the session before it when that Friday is a holiday."""
    fridays = pd.date_range(days[0].replace(day=1), days[-1], freq="WOM-3FRI")
    at = days.searchsorted(fridays, side="right") - 1
    return pd.DatetimeIndex(days[at[at >= 1]]).unique()


def table(a: pd.DataFrame) -> pd.DataFrame:
    """One row a session: the night into it, whether it is the settlement's, and what the rule earns."""
    on = a.index.isin(settlements(pd.DatetimeIndex(a.index)))
    out = pd.DataFrame({"night": a["night"], "on": on, "friday": a.index.day_of_week == 4})
    out["gross"] = out["night"].where(on, 0.0)
    for k, times in (("1x", 1), ("2x", 2)):
        out[k] = out["gross"] - 2 * times * COST * on
    return out


def difference(x: pd.DataFrame, others: pd.Series) -> tuple[float, float]:
    """Mean settlement night less the mean of the `others`, in bps, and Welch's t."""
    a, b = x.loc[x["on"], "night"], x.loc[others & ~x["on"], "night"]
    gap = float(a.mean() - b.mean())
    return 1e4 * gap, gap / float(np.sqrt(a.var() / len(a) + b.var() / len(b)))


def row(x: pd.DataFrame, total: pd.Series) -> dict[str, float]:
    e = x[x["on"]]
    every, fridays = difference(x, x["on"] | True), difference(x, x["friday"])
    return {
        "nights": len(e), "gross_bps": float(1e4 * e["night"].mean()), "net_bps": float(1e4 * e["1x"].mean()),
        "net2_bps": float(1e4 * e["2x"].mean()), "net_t": first.mean_t(e["1x"]),
        "median_bps": float(1e4 * e["night"].median()), "won": float((e["1x"] > 0).mean()),
        "beyond_nights_bps": every[0], "beyond_nights_t": every[1],
        "beyond_fridays_bps": fridays[0], "beyond_fridays_t": fridays[1],
        "worst_pct": float(100 * e["1x"].min()), "year_pct": float(252e2 * x["1x"].mean()),
        "sharpe": float(first.sharpe_ratio(x["1x"], 252)),
        "asset_sharpe": float(first.sharpe_ratio(total.reindex(x.index), 252)),
    }  # fmt: skip


def evaluate(assets: dict[str, pd.DataFrame]) -> tuple[dict, dict[str, bool], dict[str, pd.DataFrame]]:  # type: ignore[type-arg]
    series = {s: table(a[a.index >= START]) for s, a in assets.items()}
    rows = {}
    for s, x in series.items():
        half = x.index <= PUBLISHED
        for part, mask in (("whole", half | ~half), ("published", half), ("fresh", ~half)):
            rows[f"{s} {part}"] = row(x[mask], assets[s]["total"])
    w, fresh = rows["SPY whole"], rows["SPY fresh"]
    checks = {
        "net_t": w["net_t"] >= MIN_T,
        "net_2x": w["net2_bps"] > 0,
        "beyond_other_nights": w["beyond_nights_t"] >= CONTROL_T,
        "beyond_other_fridays": w["beyond_fridays_t"] >= CONTROL_T,
        "fresh_years": fresh["net_bps"] > 0 and fresh["beyond_nights_bps"] > 0,
        "other_funds": all(
            rows[f"{s} {p}"]["net_bps"] > 0 for s in ("QQQ", "IWM") for p in ("whole", "fresh")
        ),
    }
    return rows, {k: bool(v) for k, v in checks.items()}, series


def load() -> dict[str, pd.DataFrame]:
    return {s: ten.asset(p) for s, p in FUNDS.items()}


def count() -> None:
    """Dates and the spread of the OTHER nights only."""
    for s, a in load().items():
        x = table(a[a.index >= START])
        rest = x.loc[~x["on"], "night"]
        for part, mask in (("whole", x.index >= START), ("fresh", x.index > PUBLISHED)):
            n = int(x.loc[mask, "on"].sum())
            other = rest[rest.index > PUBLISHED] if part == "fresh" else rest
            error = 1e4 * float(other.std()) / np.sqrt(n)
            print(f"{s} {part}: {n} nights, {len(other)} others, spread {1e4 * other.std():.0f} bps; "
                  f"t {MIN_T} at {MIN_T * error:.1f}, 80% power {(MIN_T + POWER) * error:.1f}")  # fmt: skip
        on = x.index[x["on"]]
        print(f"   {on[0].date()} to {on[-1].date()}; not a Friday: {int((on.day_of_week != 4).sum())}")


def study() -> None:
    assets = load()
    rows, checks, series = evaluate(assets)
    config = {"journal": "2026-12-22-expiry-morning", "funds": FUNDS, "start": START, "published": PUBLISHED,
              "cost": COST, "min_t": MIN_T, "control_t": CONTROL_T, "end": ten.END}  # fmt: skip
    others = {f"expiry_morning_{s}": x["1x"] for s, x in series.items() if s != "SPY"}
    frames = {s: x.rename(index=str).rename_axis("session") for s, x in series.items()}
    run_id = sys.argv[2] if len(sys.argv) > 2 else ""
    first.register("expiry_morning_SPY", "etf:expiry_morning", config, {"rows": rows}, checks, series["SPY"],
                   others, frames, frames["SPY"], run_id=run_id)  # fmt: skip
    print(pd.DataFrame(rows).round(2).to_string())
    print("passes" if all(checks.values()) else "falsified", checks)


def check() -> None:
    days = pd.bdate_range("2003-01-01", "2025-12-31").drop(pd.Timestamp("2008-03-21"))  # Good Friday
    s = settlements(days)
    assert pd.Timestamp("2024-03-15") in s
    assert pd.Timestamp("2008-03-20") in s  # the Thursday before the holiday
    assert pd.Timestamp("2024-03-22") not in s
    assert len(s) == 23 * 12
    assert len(settlements(pd.bdate_range("2024-03-01", "2024-03-14"))) == 0  # the Friday is still to come
    rng = np.random.default_rng(3)

    def made(extra: float) -> dict[str, pd.DataFrame]:
        out = {}
        for f in FUNDS:
            a = pd.DataFrame({"night": rng.normal(0, 0.005, len(days)), "day": 0.0}, days)
            a.loc[s, "night"] += extra
            out[f] = a.assign(total=a["night"])
        return out

    a = made(0.0)["SPY"]
    x = table(a)
    d = pd.Timestamp("2024-03-15")
    assert np.isclose(x.loc[d, "1x"], a.loc[d, "night"] - 2e-4)
    assert np.isclose(x.loc[d, "2x"], a.loc[d, "night"] - 4e-4)
    assert x.loc["2024-03-14", "1x"] == 0
    assert np.isclose(difference(x, x["on"] | True)[0],
                      1e4 * (a.loc[s, "night"].mean() - a.drop(s)["night"].mean()))  # fmt: skip
    assert all(evaluate(made(0.004))[1].values())
    assert not all(evaluate(made(0.0))[1].values())
    print("ok")


if __name__ == "__main__":
    commands = {"check": check, "count": count, "study": study}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
