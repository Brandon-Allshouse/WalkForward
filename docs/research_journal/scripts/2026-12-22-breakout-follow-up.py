"""The intraday breakout on other funds and on top of SPY (journal 2026-12-22-breakout-follow-up). Offline.

python <this script> [run id]    # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe

_spec = importlib.util.spec_from_file_location(
    "rule", Path(__file__).with_name("2026-12-22-nasdaq-breakout.py")
)
assert _spec is not None
assert _spec.loader is not None
rule = importlib.util.module_from_spec(_spec)
sys.modules["rule"] = rule
_spec.loader.exec_module(rule)

MIN_T_NEW, SPLIT = 1.65, "2021"


class Market:
    """Minute grids by fund on the same sessions."""

    def __init__(self) -> None:
        self.ctx = service.open_data(load_system_config(), None, offline=True)
        self.days = self.ctx.calendar.sessions(rule.WARM, rule.END)
        hours = [self.ctx.calendar.open_close(d) for d in self.days]
        self.opens = {d: pd.Timestamp(h[0]) for d, h in zip(self.days, hours, strict=True)}
        self.length = np.array(
            [(pd.Timestamp(b) - pd.Timestamp(a)) // pd.Timedelta(minutes=1) for a, b in hours]
        )
        self.use = np.array([d >= rule.START for d in self.days])
        self.index = pd.DatetimeIndex(np.array(self.days)[self.use])

    def grid(self, symbol: str) -> dict[str, np.ndarray]:
        m = self.ctx.cache.get_bars(
            [symbol], rule.WARM, rule.END, Timeframe.MIN1, feed=Feed.SIP, offline=True
        )
        m = m.reset_index()
        m["day"] = pd.DatetimeIndex(m["timestamp"]).tz_convert(NY).date
        m["minute"] = (m["timestamp"] - m["day"].map(self.opens)) // pd.Timedelta(minutes=1)
        length = dict(zip(self.days, self.length.tolist(), strict=True))
        m = m[(m["minute"] >= 0) & (m["minute"] < m["day"].map(length))]
        out: dict[str, np.ndarray] = rule.grid(m, self.days, length)
        return out

    def total(self, symbol: str) -> pd.Series:
        b = self.ctx.cache.get_bars(
            [symbol],
            rule.WARM,
            rule.END,
            Timeframe.DAY1,
            feed=Feed.SIP,
            offline=True,
            adjusted=True,
            actions=self.ctx.actions,
        ).reset_index()
        close = b.set_index(pd.DatetimeIndex(b["timestamp"]).tz_convert(NY).date)["close"].reindex(self.days)
        return close.pct_change()[self.use].set_axis(self.index)


def last(g: dict[str, np.ndarray]) -> np.ndarray:
    out: np.ndarray = np.take_along_axis(g["close"], rule.ends(g)[:, None], 1)[:, 0]
    return out


def previous(g: dict[str, np.ndarray]) -> np.ndarray:
    return np.concatenate([[np.nan], last(g)[:-1]])


def swapped(p: np.ndarray, spy: dict[str, np.ndarray], other: dict[str, np.ndarray], spy_total: np.ndarray,
            leverage: float, costs: float) -> pd.DataFrame:  # fmt: skip
    """SPY's day, with its return in the owned minutes replaced by the other fund's."""
    away = rule.trade(p, spy, previous(spy), 1.0, 0.0)["gross"].to_numpy()
    inside = rule.trade(p, other, previous(other), leverage, costs)
    gross = (1 + spy_total) / (1 + away) * (1 + inside["gross"].to_numpy()) - 1
    legs = inside["legs"].to_numpy()
    return pd.DataFrame({"gross": gross, "1x": gross - costs * legs, "2x": gross - 2 * costs * legs,
                         "legs": legs, "in": inside["in"]})  # fmt: skip


def study() -> None:
    market = Market()
    spy_total = market.total("SPY")
    runs: dict[str, pd.DataFrame] = {}
    own: dict[str, pd.Series] = {}

    def dated(d: pd.DataFrame) -> pd.DataFrame:
        return d[market.use].set_axis(market.index)

    grids: dict[str, dict[str, np.ndarray]] = {}
    for s in ("IWM", "DIA", "SPY"):
        g = market.grid(s)
        before = previous(g)
        p = rule.positions(g, before, market.length)["long"]
        runs[s] = dated(rule.trade(p, g, before, 1.0, rule.COST))
        own[s] = pd.Series((last(g) / g["open"][:, 0] - 1)[market.use], market.index)
        if s == "SPY":
            grids[s] = g
    runs["average"], own["average"] = (runs["IWM"] + runs["DIA"]) / 2, (own["IWM"] + own["DIA"]) / 2
    q = market.grid("QQQ")
    on = rule.positions(q, previous(q), market.length)["long"]
    whole = np.concatenate([np.full((~market.use).sum(), np.nan), spy_total.to_numpy()])
    runs["swap_three_times"] = dated(swapped(on, grids["SPY"], q, whole, 3.0, rule.COST + rule.COST_3X))
    runs["swap_QQQ"] = dated(swapped(on, grids["SPY"], q, whole, 1.0, 2 * rule.COST))
    for k in ("swap_three_times", "swap_QQQ"):
        own[k] = own["SPY"]
    rows = {k: rule.row(d, own[k], spy_total) for k, d in runs.items()}
    both, swap = runs["average"], runs["swap_three_times"]
    x = np.column_stack([np.ones(len(both)), own["average"]])
    twice = 252e2 * float(np.linalg.lstsq(x, both["2x"], rcond=None)[0][0])
    parts = {}
    for name, mask in (("early", swap.index < SPLIT), ("late", swap.index >= SPLIT)):
        c = rule.first.compare(swap["1x"][mask], spy_total[mask])
        parts[name] = (c["sharpe"], c["spy_sharpe"], c["paired_t"])
    s = rows["swap_three_times"]
    checks = {
        "A_other_funds": rows["average"]["extra_t"] >= MIN_T_NEW and twice > 0,
        "B_beats_spy": s["sharpe"] > s["spy_sharpe"] and s["paired_t"] >= rule.MIN_T,
        "B_2x": s["sharpe_2x"] > s["spy_sharpe"],
        "B_both_halves": all(a > b for a, b, _ in parts.values()),
    }
    metrics: dict[str, Any] = {"rows": rows, "average_extra_2x_pct": twice, "swap_parts": parts,
               "spy_drawdown": rule.first.max_drawdown((1 + spy_total).cumprod()),
               "spy_year_pct": 252e2 * spy_total.mean()}  # fmt: skip
    config = {"journal": "2026-12-22-breakout-follow-up", "min_t": MIN_T_NEW, "split": SPLIT}
    tables = {k: d.rename(index=str).rename_axis("session") for k, d in runs.items()}
    rule.first.register("breakout_other_funds", "intraday:noise_area", config, metrics, checks, both,
                        {f"breakout_{k}": d["1x"] for k, d in runs.items() if k != "average"}, tables,
                        tables["average"], run_id=sys.argv[1] if len(sys.argv) > 1 else "")  # fmt: skip
    print(pd.DataFrame(rows).round(2).to_string())
    print({k: bool(v) for k, v in checks.items()}, {k: v for k, v in metrics.items() if k != "rows"})


def check() -> None:
    n = rule.MINUTES
    flat = {"open": np.full((2, n), 100.0), "close": np.full((2, n), 100.0)}
    up = {k: v.copy() for k, v in flat.items()}
    up["open"][1, 61:], up["close"][1, 60:] = 102.0, 102.0  # the other fund jumps in minute 60
    fall = {k: v.copy() for k, v in flat.items()}
    fall["open"][1, 61:], fall["close"][1, 60:] = 99.0, 99.0  # SPY falls in the same minute
    p = np.zeros((2, n))
    p[1, 60:90] = 1
    d = swapped(p, fall, up, np.array([np.nan, -0.01]), 3.0, 3e-4).iloc[1]
    assert np.isclose(d["gross"], 0.06)
    assert np.isclose(d["1x"], 0.06 - 6e-4)
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
