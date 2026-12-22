"""Index funds after a weak close (journal 2026-12-22-weak-close-etfs). Offline.

python <this script>          # from the main checkout: registered, one verdict
python <this script> check    # the rule on a hand-made path; no data
"""

import importlib.util
import json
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

FUNDS = ["SPY", "QQQ", "IWM"]
START, END, OLD_END = date(2016, 5, 2), date(2026, 6, 18), "2016-04-29"
BUY_BELOW, SELL_ABOVE, LONGEST = 0.2, 0.8, 5
BEFORE_CLOSE = pd.Timedelta(minutes=15)
COST, MIN_T = 1e-4, 2.0


def held(ibs: np.ndarray) -> np.ndarray:
    """1 where the fund is owned after that session's close."""
    out, since = np.zeros(len(ibs)), -1
    for i, x in enumerate(ibs):
        if since >= 0 and (x > SELL_ABOVE or i - since >= LONGEST):
            since = -1
        elif since < 0 and x < BUY_BELOW:
            since = i
        out[i] = since >= 0
    return out


def fund(ibs: pd.Series, close: pd.Series) -> pd.DataFrame:
    """Daily returns: gross, 1x, 2x, and holding the fund. The cost of a trade falls on its session."""
    own = held(ibs.to_numpy())
    hold = close.pct_change().fillna(0.0)
    gross = pd.Series(own, ibs.index).shift(1, fill_value=0.0) * hold
    trade = np.abs(np.diff(own, prepend=0.0))
    return pd.DataFrame({"gross": gross, "1x": gross - trade * COST, "2x": gross - 2 * trade * COST,
                         "hold": hold, "own": own, "trade": trade})  # fmt: skip


def recent() -> dict[str, pd.DataFrame]:
    ctx = service.open_data(load_system_config(), None, offline=True)
    days = ctx.calendar.sessions(START, END)
    limit = {d: pd.Timestamp(ctx.calendar.open_close(d)[1]) - BEFORE_CLOSE for d in days}
    opens = {d: pd.Timestamp(ctx.calendar.open_close(d)[0]) for d in days}
    out = {}
    for s in FUNDS:
        m = ctx.cache.get_bars([s], START, END, Timeframe.MIN1, feed=Feed.SIP, offline=True).reset_index()
        m["day"] = pd.DatetimeIndex(m["timestamp"]).tz_convert(NY).date
        m = m[(m["timestamp"] >= m["day"].map(opens)) & (m["timestamp"] < m["day"].map(limit))]
        g = m.sort_values("timestamp").groupby("day")
        low, high, last = g["low"].min(), g["high"].max(), g["close"].last()
        ibs = ((last - low) / (high - low)).reindex(days)
        d = ctx.cache.get_bars([s], START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True, adjusted=True,
                               actions=ctx.actions).reset_index()  # fmt: skip
        close = d.set_index(pd.DatetimeIndex(d["timestamp"]).tz_convert(NY).date)["close"].reindex(days)
        print(s, "sessions without signal or close:", int(ibs.isna().sum()), int(close.isna().sum()))
        out[s] = fund(ibs, close)
    return out


def older() -> dict[str, pd.DataFrame]:
    out = {}
    for s in FUNDS:
        d = json.loads(Path(f"data/options/yahoo_{s}.json").read_text(encoding="utf-8"))["chart"]["result"][0]
        q = pd.DataFrame(d["indicators"]["quote"][0], index=pd.to_datetime(d["timestamp"], unit="s").date)
        total = pd.Series(d["indicators"]["adjclose"][0]["adjclose"], q.index)
        keep = [str(t) <= OLD_END for t in q.index]
        ibs = (q["close"] - q["low"]) / (q["high"] - q["low"])
        out[s] = fund(ibs[keep], total[keep])
    return out


def together(funds: dict[str, pd.DataFrame]) -> pd.DataFrame:
    both: pd.DataFrame = sum(funds.values()) / len(funds)  # type: ignore[assignment]
    both.index = pd.DatetimeIndex(both.index)
    return both


def row(d: pd.DataFrame, spy: pd.Series) -> dict[str, float]:
    x = np.column_stack([np.ones(len(d)), d["hold"]])
    beta = np.linalg.lstsq(x, d["1x"].to_numpy(), rcond=None)[0]
    one, two = first.compare(d["1x"], spy), first.compare(d["2x"], spy)
    inside = d["own"].shift(1, fill_value=0.0)
    return {
        "sharpe": one["sharpe"], "sharpe_2x": two["sharpe"], "spy_sharpe": one["spy_sharpe"],
        "paired_t": one["paired_t"], "mean_year_pct": 100 * one["mean_year"],
        "time_in": float(inside.mean()), "trades_year": float(126 * d["trade"].mean()),
        "bps_held_day": float(1e4 * d["gross"].sum() / inside.sum()),
        "bps_any_day": float(1e4 * d["hold"].mean()),
        "alpha_year_pct": float(252e2 * beta[0]),
        "alpha_t": float(first.newey_west(d["1x"].to_numpy(), x)[0]),
        "beta": float(beta[1]), "drawdown": float(first.max_drawdown((1 + d["1x"]).cumprod())),
    }  # fmt: skip


def study() -> None:
    new, old = recent(), older()
    d, before = together(new), together(old)

    def dated(x: pd.Series) -> pd.Series:
        return x.set_axis(pd.DatetimeIndex(x.index))

    spy, spy_before = dated(new["SPY"]["hold"]), dated(old["SPY"]["hold"])
    rows = {"primary": row(d, spy)}
    others = {}
    for s in FUNDS:
        one = together({s: new[s]})
        rows[s], others[f"weak_close_{s}"] = row(one, spy), one["1x"]
    rows["2007-2016"], others["weak_close_2007_2016"] = row(before, spy_before), before["1x"]
    halves = {"2016-2020": d[d.index < "2021"]["1x"], "2021-2026": d[d.index >= "2021"]["1x"]}
    p = rows["primary"]
    checks = {
        "sharpe_paired_t": p["sharpe"] > p["spy_sharpe"] and p["paired_t"] >= MIN_T,
        "sharpe_2x": p["sharpe_2x"] > p["spy_sharpe"],
        "both_halves": all(h.mean() > 0 for h in halves.values()),
        "alpha": p["alpha_year_pct"] > 0 and p["alpha_t"] >= MIN_T,
    }
    print(pd.DataFrame(rows).T.round(3).to_string())
    print(checks, {k: round(252e2 * h.mean(), 2) for k, h in halves.items()}, "% a year")
    config = {"journal": "2026-12-22-weak-close-etfs", "funds": FUNDS, "buy_below": BUY_BELOW,
              "sell_above": SELL_ABOVE, "longest": LONGEST, "cost": COST}  # fmt: skip
    run = first.register("weak_close_etfs", "etf:weak_close", config, {"rows": rows}, checks, d, others,
                         {f"fund_{s}": x.rename(index=str) for s, x in new.items()}, d)  # fmt: skip
    print(run)


def check() -> None:
    ibs = np.array([0.5, 0.1, 0.1, 0.9, 0.1, 0.5, 0.5, 0.5, 0.1, 0.1, 0.5])
    assert held(ibs).tolist() == [0, 1, 1, 0, 1, 1, 1, 1, 1, 0, 0]
    close = pd.Series([100.0, 100, 110, 121, 133.1, 133.1, 133.1, 133.1, 133.1, 146.41, 146.41])
    f = fund(pd.Series(ibs), close)
    assert np.allclose(f["gross"], [0, 0, 0.1, 0.1, 0, 0, 0, 0, 0, 0.1, 0])
    assert np.allclose(f["gross"] - f["1x"], COST * np.array([0, 1, 0, 1, 1, 0, 0, 0, 0, 1, 0]))
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
