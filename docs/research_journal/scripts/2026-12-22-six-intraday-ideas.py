"""Six intraday rules, two periods (journal 2026-12-22-six-intraday-ideas). Offline.

python <this script> check    # timing on made-up prices
python <this script> [run id] # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "more", Path(__file__).with_name("2026-12-22-breakout-follow-up.py")
)
assert _spec is not None
assert _spec.loader is not None
more = importlib.util.module_from_spec(_spec)
sys.modules["more"] = more
_spec.loader.exec_module(more)

rule = more.rule
SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
MIN_T, SPLIT, LEFT = 2.0, "2021", 4
GAP, CRASH = -0.01, -0.015
AUCTION, TEN, LATE_MORNING, NOON = 215, 30, 120, 150  # minutes after 9:30: 13:05, 10:00, 11:30, 12:00
COST = {
    "auction": 2e-4,
    "month_end_spy": 1e-4,
    "month_end_tlt": 2e-4,
    "panic": 1e-4,
    "sector": 2e-4,
    "crash": 5e-4,
}
Grid = dict[str, np.ndarray]


def held(g: Grid, minute: np.ndarray | int) -> np.ndarray:
    """Return from the open of `minute` to the session's last close, by day (NaN if the day is over)."""
    at = np.broadcast_to(np.asarray(minute), (len(g["open"]),))
    end = rule.ends(g)
    ok = at < end
    bought = g["open"][np.arange(len(at)), np.where(ok, at, 0)]
    return np.where(ok, more.last(g) / bought - 1, np.nan)


def since(g: Grid, minute: int, base: np.ndarray) -> np.ndarray:
    """Return from `base` to the last closed minute before `minute`."""
    out: np.ndarray = g["close"][:, minute - 1] / base - 1
    return out


def frame(gross: np.ndarray, on: np.ndarray, cost: float | np.ndarray, usual: np.ndarray) -> pd.DataFrame:
    on = on & np.isfinite(gross)
    gross = np.where(on, gross, 0.0)
    paid = 2 * cost * on
    return pd.DataFrame(
        {"gross": gross, "1x": gross - paid, "2x": gross - 2 * paid, "on": on, "usual": usual}
    )


def auction_days(days: pd.DatetimeIndex) -> np.ndarray:
    rows = json.loads(Path("data/odd_ideas/auctions.json").read_text(encoding="utf-8"))["data"]
    dates = {r["auction_date"] for r in rows if r["original_security_term"] in ("10-Year", "30-Year")}
    return np.asarray(days.strftime("%Y-%m-%d").isin(dates))


def month_end(days: pd.DatetimeIndex, spy: np.ndarray, tlt: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """On the month's last session: is the month's loser SPY, is it TLT? From daily total returns."""
    month = pd.Series(days.to_period("M"), days)
    left = month.groupby(month).cumcount(ascending=False)
    left[month == month.iloc[-1]] = 99
    so_far = pd.DataFrame({"spy": spy, "tlt": tlt}, index=days).add(1).groupby(month).cumprod()
    first = month == month.iloc[0]
    behind = (so_far["spy"] < so_far["tlt"]).astype(float).where(left == LEFT).groupby(month).ffill()
    last = (left == 0) & ~first
    return (last & (behind == 1)).to_numpy(), (last & (behind == 0)).to_numpy()


def study() -> None:
    market = more.Market()
    days = pd.DatetimeIndex(market.days)
    g = {s: market.grid(s) for s in ("SPY", "TLT", *SECTORS)}
    before = more.previous(g["SPY"])
    spy, tlt = (
        np.concatenate([np.zeros((~market.use).sum()), market.total(s).to_numpy()]) for s in ("SPY", "TLT")
    )
    runs = {}
    x = held(g["TLT"], AUCTION)
    runs["1 bond auctions"] = frame(x, auction_days(days), COST["auction"], x)
    behind, ahead = month_end(days, spy, tlt)
    hour = market.length - 60
    x, y = held(g["SPY"], hour), held(g["TLT"], hour)
    cost = np.where(behind, COST["month_end_spy"], COST["month_end_tlt"])
    runs["2 month-end pressure"] = frame(np.where(behind, x, y), behind | ahead, cost, (x + y) / 2)
    x = held(g["SPY"], TEN)
    runs["3 panic opening"] = frame(x, g["SPY"]["open"][:, 0] / before - 1 <= GAP, COST["panic"], x)
    for name, minute, best in (("4 lagging sector", LATE_MORNING, False), ("5 leading sector", TEN, True)):
        moves = np.array(
            [since(g[s], minute, more.previous(g[s]) if best else g[s]["open"][:, 0]) for s in SECTORS]
        )
        later = np.array([held(g[s], minute) for s in SECTORS])
        known = np.isfinite(moves).all(axis=0) & np.isfinite(later).all(axis=0)
        filled = np.nan_to_num(moves)
        pick = filled.argmax(axis=0) if best else filled.argmin(axis=0)
        chosen = later[pick, np.arange(len(days))]
        runs[name] = frame(chosen, known, COST["sector"], later.mean(axis=0))
    x = 3 * held(g["SPY"], NOON)
    runs["6 midday crash"] = frame(x, since(g["SPY"], NOON, before) <= CRASH, COST["crash"], x)
    judged(runs, market.use, days)


def judged(runs: dict[str, pd.DataFrame], use: np.ndarray, days: pd.DatetimeIndex) -> None:
    rows, checks, nets, tables = {}, {}, {}, {}
    for name, whole in runs.items():
        d = whole[use].set_axis(days[use])
        assert not d[["gross", "1x", "2x"]].isna().any().any(), name
        early = d.index < SPLIT
        for part, mask in (("early", early), ("late", ~early)):
            p = d[mask]
            on = p[p["on"]]
            rows[f"{name} {part}"] = {
                "days": len(on), "gross_bps": 1e4 * on["gross"].mean(), "net_bps": 1e4 * on["1x"].mean(),
                "t": rule.first.mean_t(on["1x"]), "net2_bps": 1e4 * on["2x"].mean(),
                "won": (on["1x"] > 0).mean(),
                "usual_bps": 1e4 * p["usual"].mean(), "year_pct": 252e2 * p["1x"].mean(),
                "worst_day_pct": 100 * p["1x"].min(),
                "drawdown": rule.first.max_drawdown((1 + p["1x"]).cumprod()),
            }  # fmt: skip
            nets[f"six_{name}_{part}"] = p["1x"]
            tables[f"{name} {part}".replace(" ", "_")] = p.rename(index=str).rename_axis("session")
        on = d[d["on"]]
        extra = rule.first.mean_t(on["1x"] - d["usual"].mean())
        rows[f"{name} late"]["extra_t_all"] = extra
        pair = [rows[f"{name} {p}"] for p in ("early", "late")]
        checks[name] = bool(all(p["t"] >= MIN_T and p["net2_bps"] > 0 for p in pair) and extra >= MIN_T)
    label = next(iter(nets))
    nets.pop(label)
    table = next(iter(tables.values()))
    main = table.set_index(pd.DatetimeIndex(table.index))
    config = {"journal": "2026-12-22-six-intraday-ideas", "cost": COST, "gap": GAP, "crash": CRASH}
    run, kind = sys.argv[1] if len(sys.argv) > 1 else "", "screen:six_intraday_ideas"
    rule.first.register(label, kind, config, {"rows": rows}, checks, main, nets, tables, table, run_id=run)
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    n = rule.MINUTES
    g = {"open": np.full((2, n), 100.0), "close": np.full((2, n), 100.0)}
    g["open"][0, 31:], g["close"][0, 30:] = 102.0, 102.0  # jumps in minute 30: owned if bought at its open
    assert np.allclose(held(g, 30), [0.02, 0])
    assert np.allclose(held(g, 31), [0, 0])
    assert np.allclose(since(g, 30, np.array([100.0, 100.0])), 0)  # the jump isn't known at its own open
    assert np.allclose(since(g, 31, np.array([100.0, 100.0])), [0.02, 0])
    f = frame(np.array([0.02, 0.01]), np.array([True, False]), 1e-4, np.zeros(2))
    assert np.allclose(f["1x"], [0.0198, 0])
    assert np.allclose(f["2x"], [0.0196, 0])
    days = pd.bdate_range("2020-01-01", "2020-04-10")
    behind, ahead = month_end(days, np.full(len(days), 0.01), np.full(len(days), -0.01))
    assert days[ahead].strftime("%m-%d").tolist() == ["02-28", "03-31"]
    assert not behind.any()
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
