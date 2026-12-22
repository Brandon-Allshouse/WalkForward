"""Paper fills with their slippage, read from every sleeve's order database (read-only).

Slippage is measured per fill against a reference price, in basis points, **positive = cost**:
- marketable orders (limit/market): the last price when the order was decided, so it includes the
  spread, the decision-to-fill delay and any move in between (implementation shortfall);
- stop orders: the stop price, so it is the gap past the trigger.
Only marketable fills calibrate the cost model; stops and opening-auction orders are reported apart. So are
`overnight` fills, decided on one day and filled on a later one (daily sleeves decide at the close and buy at
the next open): their difference is mostly the market's overnight move, not a cost.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

NY = "America/New_York"
COLUMNS = [
    "sleeve", "client_order_id", "symbol", "side", "quantity", "price", "reference", "kind", "tif",
    "reason", "decision_time", "at", "notional", "slippage_bps", "minute_of_session", "marketable",
    "overnight",
]  # fmt: skip

_QUERY = """
SELECT f.client_order_id, f.symbol, f.side, f.quantity, f.price, f.decision_price, f.at,
       o.kind, o.tif, o.reason, o.stop_price, o.decision_time
FROM fills f JOIN orders o ON o.client_order_id = f.client_order_id
"""


def sleeve_databases(state_dir: Path) -> dict[str, Path]:
    """`<state_dir>/<sleeve>/oms.sqlite` for every sleeve that has one."""
    return {p.parent.name: p for p in sorted(state_dir.glob("*/oms.sqlite"))}


def _read(sleeve: str, db: Path) -> pd.DataFrame:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        df = pd.read_sql_query(_QUERY, con)
    finally:
        con.close()
    df.insert(0, "sleeve", sleeve)
    return df


def load_fills(state_dir: Path, since: datetime | None = None) -> pd.DataFrame:
    """Every sleeve's fills with reference price and slippage (bps, + = cost), oldest first."""
    frames = [_read(name, db) for name, db in sleeve_databases(state_dir).items()]
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    df = pd.concat(frames, ignore_index=True)
    df["at"] = pd.to_datetime(df["at"], utc=True, format="ISO8601")
    df["decision_time"] = pd.to_datetime(df["decision_time"], utc=True, format="ISO8601")
    if since is not None:
        df = df[df["at"] >= pd.Timestamp(since)]
    is_stop = df["kind"].isin(["stop", "stop_limit"]) & df["stop_price"].notna()
    df["reference"] = df["decision_price"].where(~is_stop, df["stop_price"])
    sign = np.where(df["side"].astype(str) == "buy", 1.0, -1.0)
    df["slippage_bps"] = sign * (df["price"] / df["reference"] - 1) * 1e4
    df["notional"] = df["quantity"] * df["price"]
    local = df["at"].dt.tz_convert(NY)
    df["minute_of_session"] = (local.dt.hour * 60 + local.dt.minute) - (9 * 60 + 30)
    decided = df["decision_time"].dt.tz_convert(NY)
    df["overnight"] = (decided.dt.date != local.dt.date) & ~is_stop
    # Opening-auction orders (tif opg) and stops aren't the marketable intraday orders we model.
    df["marketable"] = df["kind"].isin(["limit", "market"]) & (df["tif"] != "opg") & ~df["overnight"]
    return df[COLUMNS].sort_values("at", kind="stable").reset_index(drop=True)
