"""Shadows, the paper-vs-backtest comparison and the feature parity check (SPEC §3.5, §8.1, §8.2).

**Shadows** run a strategy on forward data through the simulated broker without placing orders.
Because the simulated broker is deterministic and causal, replaying the forward period through
the backtester each evening gives exactly what a bar-by-bar shadow would have produced, with the
same code as research (`research.runner.run_backtest`), on the feed the strategy would trade.

**Shadow comparison** replays a paper sleeve the same way (same start, same starting equity) and
compares it with what the paper account actually did: equity per session and each session's
fills (price difference in bps for fills that match by session, symbol and side). The gap is the
reality check on the cost model and the fill data for calibrating it (milestone 6).

**Parity**: the signals the runner computed live (saved per decision) are recomputed from the
historical cache once the day's bars are final; any difference beyond tolerance is reported
(and blocks promotion of affected models, milestone 6).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import RunConfig, SleeveConfig, SystemConfig
from walkforward.data.bars import Feed
from walkforward.data.service import DataContext
from walkforward.engine.backtest import BacktestResult
from walkforward.live.oms import FillRecord
from walkforward.research.runner import load_inputs, resolve, run_backtest, strategy_env
from walkforward.strategies.registry import build_strategy

NY = "America/New_York"


def replay(
    ctx: DataContext,
    system: SystemConfig,
    run: RunConfig,
    feed: Feed,
    start: date,
    end: date,
    *,
    starting_cash: float | None = None,
    sleeve: SleeveConfig | None = None,
) -> BacktestResult:
    """The strategy over `[start, end]` on `feed`, from the cache (offline), with research's runner.
    `sleeve`: the paper sleeve it is compared with, whose holding exception (if any) then applies."""
    run.trading_portfolio(system.portfolio)  # refuses research-only holds: a shadow can be promoted
    portfolio = dict(run.portfolio)
    if starting_cash is not None:
        portfolio["starting_cash"] = starting_cash
    r = run.model_copy(update={"start": start, "end": end, "feed": feed, "portfolio": portfolio})
    resolved = resolve(r, system, today=end, include_holdout=True)
    if sleeve is not None and sleeve.holding_exception is not None:
        portfolio_config = r.sleeve_portfolio(system.portfolio, sleeve)
        resolved = resolved.model_copy(update={"portfolio": portfolio_config})
    return run_backtest(resolved, load_inputs(ctx, resolved))


def daily_equity(result: BacktestResult) -> pd.Series:
    """Equity at each session's last bar, indexed by session date."""
    eq = result.equity["equity"]
    if eq.empty:
        return pd.Series(dtype=float)
    sessions = pd.DatetimeIndex(eq.index).tz_convert(NY).date
    return eq.groupby(sessions).last()


@dataclass
class ShadowSummary:
    name: str
    sessions: int
    equity: float
    day_pnl: float | None
    total_return: float
    fills: int

    def line(self) -> str:
        day = f"day {self.day_pnl:+,.0f}, " if self.day_pnl is not None else ""
        return (
            f"{self.name} (shadow): equity {self.equity:,.0f}, {day}total {self.total_return:+.2%} "
            f"over {self.sessions} sessions, {self.fills} fills"
        )


def summarize(name: str, result: BacktestResult) -> ShadowSummary:
    eq = daily_equity(result)
    day = float(eq.iloc[-1] - eq.iloc[-2]) if len(eq) > 1 else None
    return ShadowSummary(name, len(eq), result.final_equity, day, result.total_return, len(result.fills))


def save_result(folder: Path, result: BacktestResult) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    daily_equity(result).rename("equity").rename_axis("session").to_frame().to_csv(folder / "equity.csv")
    result.fills.to_csv(folder / "fills.csv")


# ---------------------------------------------------------------- paper vs simulated
@dataclass
class Tracking:
    """Paper account vs its simulated replay."""

    sessions: pd.DataFrame  # session, paper_equity, sim_equity, gap
    fills: pd.DataFrame  # session, symbol, side, paper_qty, sim_qty, paper_price, sim_price, diff_bps
    unmatched_paper: int = 0
    unmatched_sim: int = 0

    @property
    def mean_fill_diff_bps(self) -> float | None:
        if self.fills.empty:
            return None
        w = (self.fills["paper_qty"] * self.fills["paper_price"]).to_numpy()  # dollars
        return float(np.average(self.fills["diff_bps"].to_numpy(), weights=w)) if w.sum() > 0 else None

    def line(self) -> str:
        if self.sessions.empty:
            return "tracking: nothing to compare yet"
        last = self.sessions.iloc[-1]
        text = (
            f"tracking: paper {last['paper_equity']:,.0f} vs simulated {last['sim_equity']:,.0f} "
            f"(gap {last['gap']:+,.0f})"
        )
        diff = self.mean_fill_diff_bps
        if diff is not None:
            text += f", paper fills {diff:+.1f} bps vs simulated"
        if self.unmatched_paper or self.unmatched_sim:
            text += f", unmatched fills: {self.unmatched_paper} paper / {self.unmatched_sim} simulated"
        return text


def _group_fills(rows: Iterable[tuple[date, str, str, float, float]]) -> pd.DataFrame:
    df = pd.DataFrame(list(rows), columns=["session", "symbol", "side", "qty", "notional"])
    if df.empty:  # keep the (session, symbol, side) index so the outer join still works
        index = pd.MultiIndex.from_arrays([[], [], []], names=["session", "symbol", "side"])
        return pd.DataFrame({"qty": pd.Series(dtype=float), "price": pd.Series(dtype=float)}, index=index)
    g = df.groupby(["session", "symbol", "side"]).sum()
    g["price"] = g["notional"] / g["qty"]
    return g[["qty", "price"]]


def compare(
    sim: BacktestResult, paper_fills: Sequence[FillRecord], paper_equity: dict[date, float]
) -> Tracking:
    """Match the paper account against the simulated replay, per session."""
    sim_eq = daily_equity(sim)
    rows = [
        {"session": d, "paper_equity": e, "sim_equity": float(sim_eq[d]), "gap": e - float(sim_eq[d])}
        for d, e in sorted(paper_equity.items())
        if d in sim_eq.index
    ]
    sessions = pd.DataFrame(rows, columns=["session", "paper_equity", "sim_equity", "gap"])
    paper = _group_fills(
        (pd.Timestamp(f.at).tz_convert(NY).date(), f.symbol, f.side.value, f.quantity, f.quantity * f.price)
        for f in paper_fills
    )
    sf = sim.fills
    simulated = _group_fills(
        (pd.Timestamp(ts).tz_convert(NY).date(), str(sym), str(side), float(q), float(q) * float(p))
        for ts, sym, side, q, p in zip(
            sf.index, sf["symbol"], sf["side"], sf["quantity"], sf["price"], strict=True
        )
    )
    joined = paper.add_suffix("_paper").join(simulated.add_suffix("_sim"), how="outer")
    both = joined.dropna()
    sign = np.where(both.index.get_level_values("side") == "buy", 1.0, -1.0)
    fills = pd.DataFrame(
        {
            "paper_qty": both["qty_paper"],
            "sim_qty": both["qty_sim"],
            "paper_price": both["price_paper"],
            "sim_price": both["price_sim"],
            "diff_bps": sign * (both["price_paper"] / both["price_sim"] - 1) * 1e4,
        }
    ).reset_index()
    return Tracking(
        sessions,
        fills,
        unmatched_paper=int(joined["qty_sim"].isna().sum()),
        unmatched_sim=int(joined["qty_paper"].isna().sum()),
    )


# ---------------------------------------------------------------- parity
@dataclass
class Parity:
    compared: int = 0
    mismatches: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.mismatches

    def line(self) -> str:
        if self.ok:
            return f"parity: {self.compared} live values match the historical pipeline"
        head = "; ".join(self.mismatches[:5])
        more = f" (+{len(self.mismatches) - 5} more)" if len(self.mismatches) > 5 else ""
        return f"parity: {len(self.mismatches)} of {self.compared} values differ: {head}{more}"


def _close(a: float, b: float, tol: float) -> bool:
    if np.isnan(a) and np.isnan(b):
        return True
    return bool(abs(a - b) <= tol * max(1.0, abs(b)))


def check_parity(live: pd.DataFrame, historical: pd.DataFrame, tolerance: float) -> Parity:
    """Compare live snapshots (rows: timestamp, symbol, fields) with the historical frame at the same bars.

    `historical` is indexed `[timestamp, symbol]` with the same fields (bars + features). A bar the
    live runner saw that history doesn't have, or the reverse at a decision time, is a mismatch.
    """
    out = Parity()
    if live.empty:
        return out
    hist = historical.sort_index()
    fields = [c for c in live.columns if c not in ("timestamp", "symbol") and c in hist.columns]
    for ts, group in live.groupby("timestamp"):
        stamp = pd.Timestamp(str(ts))
        try:
            at = hist.xs(stamp, level="timestamp")
        except KeyError:
            out.mismatches.append(f"{stamp}: no historical bars")
            continue
        missing = sorted(set(at.index) - set(group["symbol"]))
        if missing:
            out.mismatches.append(f"{stamp}: live missed {', '.join(missing)}")
        for _, row in group.iterrows():
            symbol = row["symbol"]
            if symbol not in at.index:
                out.mismatches.append(f"{stamp} {symbol}: not in history")
                continue
            for f in fields:
                out.compared += 1
                a, b = float(row[f]), float(at.loc[symbol, f])
                if not _close(a, b, tolerance):
                    out.mismatches.append(f"{stamp} {symbol} {f}: live {a:.6g} vs historical {b:.6g}")
    return out


def historical_features(
    ctx: DataContext, system: SystemConfig, run: RunConfig, feed: Feed, start: date, end: date
) -> pd.DataFrame:
    """Bars + strategy features over `[start, end]` from the cache: what research would have computed."""
    r = run.model_copy(update={"start": start, "end": end, "feed": feed, "warmup_sessions": 0})
    resolved = resolve(r, system, today=end, include_holdout=True)
    inputs = load_inputs(ctx, resolved)
    strategy = build_strategy(r.strategy, r.params, strategy_env(resolved, inputs))
    features = strategy.prepare(inputs.bars)
    return inputs.bars if features is None else inputs.bars.join(features)
