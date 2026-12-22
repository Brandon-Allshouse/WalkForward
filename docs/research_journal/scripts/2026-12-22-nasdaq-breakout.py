"""Breakouts of QQQ from its usual intraday range (journal 2026-12-22-nasdaq-breakout). Offline.

python <this script> check    # the rule on a hand-made day
python <this script> [run id] # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe

_spec = importlib.util.spec_from_file_location(
    "first", Path(__file__).with_name("2026-12-22-options-study.py")
)
assert _spec is not None
assert _spec.loader is not None
first = importlib.util.module_from_spec(_spec)
sys.modules["first"] = first
_spec.loader.exec_module(first)

START, END, WARM = date(2016, 5, 2), date(2026, 6, 18), date(2016, 3, 15)
MINUTES, HISTORY, FIRST_CHECK, STEP = 390, 14, 30, 30
COST, COST_3X, MIN_T = 1e-4, 2e-4, 2.0


def grid(m: pd.DataFrame, days: list[date], length: dict[date, int]) -> dict[str, np.ndarray]:
    """Session by minute arrays; a minute without a trade keeps the last close. NaN after an early close."""
    out = {k: np.full((len(days), MINUTES), np.nan) for k in ("open", "close", "vwap")}
    groups = dict(iter(m.groupby("day")))
    for i, d in enumerate(days):
        g = groups[d].set_index("minute").reindex(range(length[d]))
        close = g["close"].ffill().bfill()
        volume = g["volume"].fillna(0.0)
        typical = ((g["high"] + g["low"] + g["close"]) / 3).fillna(close)
        n = length[d]
        out["close"][i, :n] = close
        out["open"][i, :n] = g["open"].fillna(close.shift(1)).fillna(close)
        out["vwap"][i, :n] = (typical * volume).cumsum() / volume.cumsum().where(volume.cumsum() > 0)
    return out


def positions(g: dict[str, np.ndarray], last_close: np.ndarray, length: np.ndarray) -> dict[str, np.ndarray]:
    """1 or 0 from the open of each minute; a decision after minute k-1 trades at minute k's open."""
    start = g["open"][:, :1]
    move = np.abs(g["close"] / start - 1)
    usual = pd.DataFrame(move).rolling(HISTORY, min_periods=HISTORY // 2).mean().shift(1).to_numpy()
    high = np.maximum(start[:, 0], last_close)[:, None] * (1 + usual)
    low = np.minimum(start[:, 0], last_close)[:, None] * (1 - usual)
    up = (g["close"] > high) & (g["close"] > g["vwap"])
    down = (g["close"] < low) & (g["close"] < g["vwap"])
    out = {k: np.zeros_like(move) for k in ("long", "short")}
    for k in range(FIRST_CHECK, MINUTES, STEP):
        alive = k < length
        out["long"][:, k : k + STEP] = (up[:, k - 1] & alive)[:, None]
        out["short"][:, k : k + STEP] = (down[:, k - 1] & alive)[:, None]
    for p in out.values():
        p[np.arange(MINUTES)[None, :] >= length[:, None]] = 0
    return out


def trade(p: np.ndarray, g: dict[str, np.ndarray], last_close: np.ndarray, leverage: float,
          cost: float) -> pd.DataFrame:  # fmt: skip
    """Daily returns, all the equity in each trade, bought and sold at a minute's open."""
    price = 1 + leverage * (g["open"] / last_close[:, None] - 1)
    end = 1 + leverage * (np.take_along_axis(g["close"], ends(g)[:, None], 1)[:, 0] / last_close - 1)
    following = np.column_stack([price[:, 1:], np.full(len(price), np.nan)])
    following = np.where(np.isnan(following), end[:, None], following)
    growth = np.where(p != 0, 1 + p * (following / np.where(np.isnan(price), 1.0, price) - 1), 1.0)
    gross = growth.prod(axis=1) - 1
    legs = np.abs(np.diff(np.column_stack([np.zeros(len(p)), p, np.zeros(len(p))]), axis=1)).sum(axis=1)
    return pd.DataFrame({"gross": gross, "1x": gross - cost * legs, "2x": gross - 2 * cost * legs,
                         "legs": legs, "in": np.abs(p).mean(axis=1)})  # fmt: skip


def ends(g: dict[str, np.ndarray]) -> np.ndarray:
    return np.asarray((~np.isnan(g["close"])).sum(axis=1) - 1)


def row(d: pd.DataFrame, day: pd.Series, spy: pd.Series) -> dict[str, float]:
    x = np.column_stack([np.ones(len(d)), day])
    one, two = first.compare(d["1x"], spy), first.compare(d["2x"], spy)
    runs = (d["1x"] < 0).astype(int)
    active = d[d["legs"] > 0]
    streak = runs[d["legs"] > 0].groupby((runs[d["legs"] > 0] == 0).cumsum()).sum().max()
    return {
        "sharpe": one["sharpe"], "sharpe_2x": two["sharpe"], "spy_sharpe": one["spy_sharpe"],
        "paired_t": one["paired_t"], "year_pct": 100 * one["mean_year"], "vol_pct": 100 * one["vol_year"],
        "days_traded": len(active) / len(d), "legs_day": float(active["legs"].mean()),
        "gross_bps_day": 1e4 * active["gross"].mean(), "net_bps_day": 1e4 * active["1x"].mean(),
        "won": float((active["1x"] > 0).mean()),
        "extra_pct": 252e2 * np.linalg.lstsq(x, d["1x"], rcond=None)[0][0],
        "extra_t": first.newey_west(d["1x"].to_numpy(), x)[0], "worst_day_pct": 100 * d["1x"].min(),
        "drawdown": first.max_drawdown((1 + d["1x"]).cumprod()), "losing_run": float(streak),
    }  # fmt: skip


def judge(d: pd.DataFrame, r: dict[str, float]) -> dict[str, bool]:
    early = d.index < "2021"
    return {
        "beats_spy": r["sharpe"] > r["spy_sharpe"] and r["paired_t"] >= MIN_T,
        "beats_spy_2x": r["sharpe_2x"] > r["spy_sharpe"],
        "both_halves": min(d["1x"][early].mean(), d["1x"][~early].mean()) > 0,
        "timing": r["extra_pct"] > 0 and r["extra_t"] >= MIN_T,
    }


def study() -> None:
    ctx = service.open_data(load_system_config(), None, offline=True)
    days = ctx.calendar.sessions(WARM, END)
    hours = {d: ctx.calendar.open_close(d) for d in days}
    opens = {d: pd.Timestamp(h[0]) for d, h in hours.items()}
    length = {
        d: int((pd.Timestamp(h[1]) - pd.Timestamp(h[0])) / pd.Timedelta(minutes=1)) for d, h in hours.items()
    }
    m = ctx.cache.get_bars(["QQQ"], WARM, END, Timeframe.MIN1, feed=Feed.SIP, offline=True).reset_index()
    m["day"] = pd.DatetimeIndex(m["timestamp"]).tz_convert(NY).date
    m["minute"] = (m["timestamp"] - m["day"].map(opens)) // pd.Timedelta(minutes=1)
    m = m[(m["minute"] >= 0) & (m["minute"] < m["day"].map(length))]
    g = grid(m, days, length)

    def daily(symbol: str) -> pd.DataFrame:
        b = ctx.cache.get_bars([symbol], WARM, END, Timeframe.DAY1, feed=Feed.SIP, offline=True,
                               adjusted=True, actions=ctx.actions).reset_index()  # fmt: skip
        return b.set_index(pd.DatetimeIndex(b["timestamp"]).tz_convert(NY).date).reindex(days)

    minutes = np.array([length[d] for d in days])
    before = np.concatenate([[np.nan], np.take_along_axis(g["close"], ends(g)[:, None], 1)[:-1, 0]])
    p = positions(g, before, minutes)
    use = np.array([d >= START for d in days])
    index = pd.DatetimeIndex([d for d in days if d >= START])
    spy = daily("SPY")["close"].pct_change()[use].set_axis(index)
    q = np.take_along_axis(g["close"], ends(g)[:, None], 1)[:, 0] / g["open"][:, 0] - 1
    day = pd.Series(q[use], index)
    runs = {
        "QQQ": trade(p["long"], g, before, 1.0, COST),
        "three_times": trade(p["long"], g, before, 3.0, COST_3X),
        "long_short": trade(p["long"] - p["short"], g, before, 1.0, COST),
    }  # fmt: skip
    runs = {k: d[use].set_axis(index) for k, d in runs.items()}
    rows = {k: row(d, day, spy) for k, d in runs.items()}
    run = sys.argv[1] if len(sys.argv) > 1 else ""
    config = {"journal": "2026-12-22-nasdaq-breakout", "history": HISTORY, "step": STEP, "cost": COST,
              "cost_3x": COST_3X}  # fmt: skip
    checks = {f"{k}_{c}": v for k in ("QQQ", "three_times") for c, v in judge(runs[k], rows[k]).items()}
    tables = {k: d.rename(index=str).rename_axis("session") for k, d in runs.items()}
    first.register("nasdaq_breakout", "intraday:noise_area", config, {"rows": rows}, checks, runs["QQQ"],
                   {f"nasdaq_breakout_{k}": d["1x"] for k, d in runs.items() if k != "QQQ"}, tables,
                   tables["QQQ"], run_id=run)  # fmt: skip
    print(pd.DataFrame(rows).round(2).to_string())
    print({k: bool(v) for k, v in checks.items()})
    by_year = pd.DataFrame({k: d["1x"].groupby(d.index.year).mean() * 252e2 for k, d in runs.items()})
    print(by_year.round(1).T.to_string())


def check() -> None:
    days = 20
    close = np.full((days, MINUTES), 100.0)
    close[:-1, 1:] = 101.0  # usual move: 1%
    close[-1, 25:] = 102.0
    close[-1, 95:] = 100.5
    opened = np.column_stack([np.full(days, 100.0), close[:, :-1]])
    g = {"open": opened, "close": close, "vwap": np.full_like(close, 100.6)}
    before, length = np.full(days, 100.0), np.full(days, MINUTES)
    p = positions(g, before, length)["long"]
    # above the line at 10:00 (minute 30); seen below it at the check after minute 119
    assert p[-1].nonzero()[0].tolist() == list(range(30, 120))
    d = trade(p, g, before, 1.0, COST).iloc[-1]
    assert np.isclose(d["gross"], 100.5 / 102 - 1)
    assert d["legs"] == 2
    assert np.isclose(d["1x"], d["gross"] - 2 * COST)
    d = trade(p, g, before, 3.0, COST_3X).iloc[-1]
    assert np.isclose(d["gross"], 1.015 / 1.06 - 1)
    close[-1, 95:] = 103.0  # stays above: sold at the close
    g["open"] = np.column_stack([np.full(days, 100.0), close[:, :-1]])
    p = positions(g, before, length)["long"]
    assert np.isclose(trade(p, g, before, 1.0, 0.0).iloc[-1]["gross"], 103 / 102 - 1)
    length[-1] = 210
    assert positions(g, before, length)["long"][-1].nonzero()[0].max() == 209
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
