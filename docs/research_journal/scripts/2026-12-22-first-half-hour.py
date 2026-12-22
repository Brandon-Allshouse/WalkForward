"""Yesterday's weakest funds from the opening auction to 10:00 (journal 2026-12-22-first-half-hour). Offline.

python <this script> check    # made-up prices
python <this script> study [run id]   # from the main checkout: registered
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe

_spec = importlib.util.spec_from_file_location(
    "auction", Path(__file__).with_name("2026-12-22-losers-in-the-auction.py")
)
assert _spec is not None
assert _spec.loader is not None
auction = importlib.util.module_from_spec(_spec)
sys.modules["auction"] = auction
_spec.loader.exec_module(auction)

ten, frequent, FUNDS = auction.ten, auction.frequent, auction.FUNDS
ORDER, TIMES, MIN_T = 1000.0 / 3, 3.0, 2.0
SELL = "10:00"


def ten_oclock(symbol: str, days: pd.DatetimeIndex) -> pd.Series:
    """Raw open of the first minute bar from 10:00 to 10:04."""
    ctx = service.open_data(load_system_config(), None, offline=True)
    first, last = days[0].date(), days[-1].date()
    m = ctx.cache.get_bars([symbol], first, last, Timeframe.MIN1, feed=Feed.SIP, offline=True).reset_index()
    ctx.close()
    at = pd.DatetimeIndex(m["timestamp"]).tz_convert(NY)
    minute = at.hour * 60 + at.minute
    m = m.assign(day=at.tz_localize(None).normalize())[(minute >= 600) & (minute < 605)]
    return m.groupby("day")["open"].first().reindex(days)


def trade(
    target: pd.DataFrame, half: pd.DataFrame, buy: pd.DataFrame, sell: pd.Series, times: float
) -> pd.DataFrame:
    """`target`: weights chosen at each close, owned from the next auction to 10:00."""
    w = target.shift(1).fillna(0.0).where(half.notna(), 0.0)
    gross = times * (w * half.fillna(0.0)).sum(axis=1)
    paid = times * (w * buy.add(sell, axis=1)).fillna(0.0).sum(axis=1)
    out = pd.DataFrame({"gross": gross, "1x": gross - paid, "2x": gross - 2 * paid, "in": w.sum(axis=1)})
    return out.assign(trades=2 * times * out["in"], usual=times * half.mean(axis=1))


def describe(r: pd.DataFrame, spy: pd.Series) -> dict[str, float]:
    c = ten.first.compare(r["1x"], spy)
    lost = (r["1x"] < 0).astype(int)
    return {
        "days": len(r), "gross_bps": 1e4 * r["gross"].mean(), "gross_t": ten.first.mean_t(r["gross"]),
        "usual_bps": 1e4 * r["usual"].mean(), "beyond_t": ten.first.mean_t(r["gross"] - r["usual"]),
        "cost_bps": 1e4 * (r["gross"] - r["1x"]).mean(), "net_bps": 1e4 * r["1x"].mean(),
        "net_t": ten.first.mean_t(r["1x"]), "net2_bps": 1e4 * r["2x"].mean(),
        "year_pct": 252e2 * r["1x"].mean(),
        "vol_pct": 100 * np.sqrt(252) * r["1x"].std(), "sharpe": c["sharpe"], "spy_sharpe": c["spy_sharpe"],
        "paired_t": c["paired_t"], "won": (r["1x"] > 0).mean(), "worst_day_pct": 100 * r["1x"].min(),
        "drawdown": ten.first.max_drawdown((1 + r["1x"]).cumprod()),
        "losing_run": float(lost.groupby((lost == 0).cumsum()).sum().max()),
    }  # fmt: skip


def study(ident: str) -> None:
    spy = ten.asset("SPY")
    days = pd.DatetimeIndex(spy.index[spy.index >= "2018-05-01"])
    official = auction.collect.official("o", auction.FILE)
    spreads = pd.concat([pd.read_parquet(f) for f in sorted(auction.SPREADS.glob("*.parquet"))])
    sell = (spreads.groupby("symbol")["half_bps"].mean() / 1e4)[FUNDS]
    total, half, price, dollars = {}, {}, {}, {}
    for s in FUNDS:
        o = official.loc[s]
        o.index = pd.to_datetime(o.index)
        total[s] = ten.asset(f"etf/{s}")["total"].reindex(days)
        price[s], dollars[s] = o["price"].reindex(days), (o["price"] * o["size"]).reindex(days)
        half[s] = ten_oclock(s, days) / price[s] - 1
    moves = pd.DataFrame(half)
    assert moves.isna().mean().max() < 0.02, moves.isna().mean()
    assert moves.abs().max().max() < 0.25, moves.abs().max()
    paid = {k: auction.charges(pd.DataFrame(price), pd.DataFrame(dollars), order, sell.to_dict())
            for k, order in (("three", ORDER), ("one", 3 * ORDER * TIMES))}  # fmt: skip
    score = pd.DataFrame(total)
    runs = {
        "primary": trade(frequent.pick(score, 3, best=False), moves, paid["three"], sell, 1.0),
        "aggressive": trade(frequent.pick(score, 1, best=False), moves, paid["one"], sell, TIMES),
    }
    rows, checks = {}, {}
    for name, whole in runs.items():
        r = whole[auction.START :]
        runs[name] = r
        first = r.index < auction.HALF
        for part, mask in (("all", first | ~first), ("first half", first), ("second half", ~first)):
            rows[f"{name} {part}"] = describe(r[mask], spy["total"].loc[r.index][mask])
        a = rows[f"{name} all"]
        checks |= {
            f"{name}_net_t": a["net_t"] >= MIN_T, f"{name}_2x": a["net2_bps"] > 0,
            f"{name}_beyond": a["beyond_t"] >= MIN_T,
            f"{name}_halves": min(rows[f"{name} {k} half"]["net_bps"] for k in ("first", "second")) > 0,
        }  # fmt: skip
    main = runs["primary"]
    tables = {k: v.rename(index=str).rename_axis("session") for k, v in runs.items()}
    config = {"journal": "2026-12-22-first-half-hour", "sell": SELL, "order": ORDER, "times": TIMES}
    others = {"first_half_hour_aggressive": runs["aggressive"]["1x"]}
    label, kind = "first_half_hour", "intraday:yesterdays_losers"
    ten.first.register(label, kind, config, {"rows": rows}, checks, main, others, tables, main, run_id=ident)
    print("missing half hours", round(float(moves.isna().mean().mean()), 4))
    print(pd.DataFrame(rows).T.round(2).T.to_string())
    print({k: bool(v) for k, v in checks.items()})


def check() -> None:
    days = pd.bdate_range("2020-01-01", periods=4)
    target = pd.DataFrame({"A": [1.0, 0, 0, 0], "B": [0.0, 1, 1, 0]}, days)
    half = pd.DataFrame({"A": [0.05, 0.01, 0.07, 0.02], "B": [0.03, 0.04, -0.02, np.nan]}, days)
    buy, sell = pd.DataFrame(1e-4, days, ["A", "B"]), pd.Series({"A": 2e-4, "B": 3e-4})
    r = trade(target, half, buy, sell, 1.0)
    assert np.allclose(r["gross"], [0, 0.01, -0.02, 0])  # chosen at a close, traded the morning after
    assert np.allclose(r["gross"] - r["1x"], [0, 3e-4, 4e-4, 0])  # nothing traded without a price
    assert np.allclose(r["gross"] - r["2x"], [0, 6e-4, 8e-4, 0])
    r = trade(target, half, buy, sell, 3.0)
    assert np.isclose(r["1x"].iloc[1], 3 * (0.01 - 3e-4))
    assert np.isclose(r["usual"].iloc[0], 3 * 0.04)
    print("ok")


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check()
    else:
        study(sys.argv[2] if len(sys.argv) > 2 else "")
