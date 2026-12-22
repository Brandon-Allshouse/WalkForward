"""Where the first day's rise of an insider purchase happens (journal 2026-12-22-insider-purchases).

    python <this script> [log]    # after `paths`; `log` records the one new trial

Only events whose every filing arrived between the previous close and 09:15 ET: the opening
price already knew them. Exploratory, after the verdict.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.registry import Registry, TrialRecord

RUN = "20261222-161232-72dc85a3"
_spec = importlib.util.spec_from_file_location(
    "stage1", Path(__file__).with_name("2026-12-22-insider-purchases.py")
)
assert _spec is not None
assert _spec.loader is not None
stage1 = importlib.util.module_from_spec(_spec)
sys.modules["stage1"] = stage1
_spec.loader.exec_module(stage1)


def main() -> None:
    ctx = service.open_data(load_system_config(), None, offline=True)
    p = stage1.purchases(ctx.calendar)
    p["et"] = pd.DatetimeIndex(p["knowledge_date"]).tz_convert(NY)
    opens = {d: pd.Timestamp(ctx.calendar.open_close(d)[0]) for d in p["session"].unique()}
    before = {d: ctx.calendar.offset_sessions(d, -1) for d in opens}
    closed = {d: pd.Timestamp(ctx.calendar.open_close(before[d])[1]) for d in opens}
    early = (p["et"] <= p["session"].map(opens) - pd.Timedelta(minutes=15)) & (
        p["et"] >= p["session"].map(closed)
    )
    quiet = early.groupby([p["session"], p["symbol"]]).all().rename("quiet")
    e = pd.concat([pd.read_parquet(stage1.ROOT / f"paths_{b}.parquet") for b in stage1.BANDS])
    e = e[e["fresh"]].join(quiet, on=["session", "symbol"])
    e = e[e["quiet"].fillna(False).astype(bool)]
    symbols = sorted({*e["symbol"], "SPY"})
    parts = []
    for i in range(0, len(symbols), 300):
        b = ctx.cache.get_bars(symbols[i : i + 300], stage1.START, stage1.END, Timeframe.DAY1, feed=Feed.SIP,
                               offline=True)[["open", "close"]].reset_index()  # fmt: skip
        b["session"] = pd.DatetimeIndex(b["timestamp"]).tz_convert(NY).date
        parts.append(b)
    b = pd.concat(parts)
    b["day"] = b["close"] / b["open"] - 1
    spy = b[b["symbol"] == "SPY"].set_index("session")["day"]
    e = e.merge(b[["session", "symbol", "open", "day"]], on=["session", "symbol"])
    e["day_excess"] = (e["day"] - e["session"].map(spy)) * 1e4
    e["gap"] = ((1 + e["day0"]) / (1 + e["day"]) - 1) * 1e4
    cost = 1e4 * e["half_spread"]
    print(f"{len(e)} events; at the open {e['gap'].mean():.1f} bps, "
          f"open to close less SPY {e['day_excess'].mean():.1f}, "
          f"median {e['day_excess'].median():.1f}")  # fmt: skip
    print(
        f"spread at the open x4.5 and at the close: {(5.5 * cost).mean():.1f} bps; "
        f"x1 both: {(2 * cost).mean():.1f}"
    )
    print(e.groupby([d.year for d in e["session"]])[["gap", "day_excess"]].mean().round(0).T.to_string())
    r = (e["day_excess"] - 5.5 * cost).groupby(e["session"]).mean() / 1e4
    gross = e.groupby("session")["day_excess"].mean() / 1e4
    print(f"by day: gross t {stage1.first.mean_t(gross):.2f}, net t {stage1.first.mean_t(r):.2f}")
    if sys.argv[-1] == "log":
        Registry(load_system_config().research.registry).record_trial(
            TrialRecord(
                run_id=RUN, kind="backtest", name="insider_open_to_close",
                strategy="event_study:insider_purchases",
                author="human", params={"entry": "open", "exit": "close"},
                start=str(r.index[0]), end=str(r.index[-1]), sharpe=sharpe_ratio(r, 252),
                daily_sharpe=sharpe_ratio(r, 1),
                total_return=float(np.prod(1 + r.to_numpy()) - 1), sessions=len(r),
            )
        )  # fmt: skip


if __name__ == "__main__":
    main()
