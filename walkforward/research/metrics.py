"""Performance metrics (SPEC §7.1), computed from a run's equity curve and fill log only.

Conventions (shown in every report):
- Returns are **daily**: equity at each session's last bar, versus the previous session (the
  first session versus starting cash). Sharpe, Sortino, volatility, CAGR, skew and kurtosis
  use them, annualized with `periods_per_year` (252). Risk-free rate 0.
- **Max drawdown** uses every bar of the equity curve (so intraday dips count); its
  **duration** is the longest run of sessions closing below an earlier session high.
- **Trades** are round trips rebuilt from fills, first in first out, one row per
  (entry order, exit order) pair. P&L is net: fill prices already include slippage, and
  commissions are deducted. Splits rescale open lots on their ex-date; dividends and borrow
  fees are account-level and reported separately, not per trade.
- **Turnover** is traded value (buys + sells) per year divided by average equity.
- **Exposure** is the average gross exposure / equity across bars; **time in market** the share
  of bars with any position.
- **Horizon** of a trade: intraday (exit in the entry session), overnight (next session) or
  swing (later).
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import date
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.orders import ExitReason

if TYPE_CHECKING:
    from walkforward.engine.backtest import BacktestResult

TRADE_COLUMNS = (
    "symbol",
    "side",
    "quantity",
    "entry_time",
    "exit_time",
    "entry_session",
    "exit_session",
    "entry_price",
    "exit_price",
    "pnl",
    "costs",
    "sessions_held",
    "hours_held",
    "horizon",
    "exit_reason",
    "entry_order",
    "exit_order",
)
HORIZONS = ("intraday", "overnight", "swing")
_EPS = 1e-9


@dataclass(frozen=True)
class Metrics:
    """The §7.1 metrics for one equity curve and its trades."""

    start: str
    end: str
    sessions: int
    starting_equity: float
    final_equity: float
    net_pnl: float
    total_return: float
    cagr: float
    volatility: float
    sharpe: float
    sortino: float
    max_drawdown: float
    max_drawdown_sessions: int
    calmar: float
    daily_sharpe: float  # not annualized (deflated Sharpe input)
    skew: float
    kurtosis: float  # not excess: a normal distribution has 3
    trades: int
    trades_per_day: float
    win_rate: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    avg_holding_hours: float
    avg_holding_sessions: float
    turnover: float
    exposure: float
    time_in_market: float
    total_costs: float
    dividends: float
    forced_exits: int
    open_positions: int
    pnl_intraday: float
    pnl_overnight: float
    pnl_swing: float

    def to_dict(self) -> dict[str, float | int | str | None]:
        """JSON-safe: non-finite numbers become None."""
        out: dict[str, float | int | str | None] = {}
        for k, v in asdict(self).items():
            out[k] = None if isinstance(v, float) and not math.isfinite(v) else v
        return out


# ---------------------------------------------------------------- returns
def session_equity(equity: pd.DataFrame | pd.Series) -> pd.Series:
    """Equity at each session's last bar, indexed by session date."""
    series = equity["equity"] if isinstance(equity, pd.DataFrame) else equity
    if series.empty:
        return pd.Series(dtype=float)
    days = pd.DatetimeIndex(series.index).tz_convert(NY).date
    out = series.groupby(days).last()
    out.index.name = "session"
    return out.astype(float)


def daily_returns(daily_equity: pd.Series, starting_equity: float) -> pd.Series:
    """Session returns; the first session is measured against `starting_equity`."""
    if daily_equity.empty:
        return pd.Series(dtype=float)
    prev = daily_equity.shift(1)
    prev.iloc[0] = starting_equity
    return (daily_equity / prev - 1).astype(float)


def annual_volatility(returns: pd.Series, periods: int = 252) -> float:
    return float(returns.std(ddof=1) * math.sqrt(periods)) if len(returns) > 1 else 0.0


def sharpe_ratio(returns: pd.Series, periods: int = 252) -> float:
    """Annualized mean / standard deviation of returns (0 if there is no variation)."""
    if len(returns) < 2:
        return 0.0
    sd = float(returns.std(ddof=1))
    return float(returns.mean() / sd * math.sqrt(periods)) if sd > _EPS else 0.0


def sortino_ratio(returns: pd.Series, periods: int = 252) -> float:
    """Annualized mean / downside deviation (root mean square of negative returns, zeros included)."""
    if len(returns) < 2:
        return 0.0
    downside = math.sqrt(float((returns.clip(upper=0) ** 2).mean()))
    if downside <= _EPS:
        return math.inf if returns.mean() > 0 else 0.0
    return float(returns.mean() / downside * math.sqrt(periods))


def drawdown(equity: pd.Series) -> pd.Series:
    """Fractional distance below the running peak (0 at new highs, negative below)."""
    if equity.empty:
        return equity.astype(float)
    return (equity / equity.cummax() - 1).astype(float)


def max_drawdown(equity: pd.Series) -> float:
    """Worst drawdown (a negative fraction, 0 if equity never fell)."""
    return float(drawdown(equity).min()) if len(equity) else 0.0


def max_drawdown_duration(daily_equity: pd.Series) -> int:
    """Longest run of consecutive sessions closing below an earlier session high."""
    longest = run = 0
    for underwater in (daily_equity < daily_equity.cummax() - _EPS).to_numpy():
        run = run + 1 if underwater else 0
        longest = max(longest, run)
    return longest


def cagr(start_value: float, end_value: float, sessions: int, periods: int = 252) -> float:
    """Compound annual growth rate over `sessions` trading sessions."""
    if sessions <= 0 or start_value <= 0:
        return 0.0
    if end_value <= 0:
        return -1.0
    return float((end_value / start_value) ** (periods / sessions) - 1)


def moments(returns: pd.Series) -> tuple[float, float]:
    """Skewness and (non-excess) kurtosis, population estimates (0 and 3 if undefined)."""
    x = returns.to_numpy(dtype=float)
    if len(x) < 2:
        return 0.0, 3.0
    d = x - x.mean()
    m2 = float(np.mean(d**2))
    if m2 <= _EPS**2:
        return 0.0, 3.0
    return float(np.mean(d**3) / m2**1.5), float(np.mean(d**4) / m2**2)


def monthly_returns(daily_equity: pd.Series, starting_equity: float) -> pd.DataFrame:
    """Compounded return per calendar month: rows = year, columns = month 1..12."""
    r = daily_returns(daily_equity, starting_equity)
    if r.empty:
        return pd.DataFrame(columns=range(1, 13), dtype=float)
    idx = pd.DatetimeIndex(pd.to_datetime(list(r.index)))
    by = (1 + r).groupby([idx.year, idx.month]).prod() - 1
    table = by.unstack()
    table.index.name, table.columns.name = "year", "month"
    return table.reindex(columns=range(1, 13))


# ---------------------------------------------------------------- trades
@dataclass
class _Lot:
    quantity: float  # signed
    price: float
    time: pd.Timestamp
    session: date
    cost_ps: float  # slippage + commission per share
    commission_ps: float
    order_id: int


def _session_counter(sessions: list[date], calendar: MarketCalendar | None) -> dict[date, int]:
    if not sessions:
        return {}
    lo, hi = min(sessions), max(sessions)
    days = (calendar or MarketCalendar()).sessions(lo, hi)
    index = {d: i for i, d in enumerate(days)}
    for d in sessions:  # a session the calendar doesn't know (synthetic data): business-day count
        if d not in index:
            index[d] = int(np.busday_count(lo, d))
    return index


def _apply_splits(
    queue: deque[_Lot], splits: list[tuple[date, float]], done: int, session: date, *, settled: bool
) -> int:
    """Rescale open lots for splits with ex-date on or before `session`; returns splits applied so far.
    `settled`: an ended ticker, whose old shares the engine settles before that day's split."""
    while done < len(splits) and (splits[done][0] < session if settled else splits[done][0] <= session):
        ratio = splits[done][1]
        for lot in queue:
            lot.quantity *= ratio
            lot.price /= ratio
            lot.cost_ps /= ratio
            lot.commission_ps /= ratio
        done += 1
    return done


def _profit_factor(wins: pd.Series, losses: pd.Series) -> float:
    loss_sum = float(-losses.sum())
    if loss_sum > _EPS:
        return float(wins.sum()) / loss_sum
    return math.inf if len(wins) else math.nan


def round_trips(
    fills: pd.DataFrame, actions: pd.DataFrame | None = None, calendar: MarketCalendar | None = None
) -> pd.DataFrame:
    """Round-trip trades from a fills frame (`Portfolio.fills_frame()`), first in first out."""
    if fills.empty:
        return pd.DataFrame(columns=list(TRADE_COLUMNS))
    splits: dict[str, list[tuple[date, float]]] = defaultdict(list)
    if actions is not None and not actions.empty:
        sp = actions[(actions["kind"] == "split") & (actions["ratio"] > 0)]
        for sym, ex, ratio in zip(sp["symbol"], sp["ex_date"], sp["ratio"], strict=True):
            splits[str(sym)].append((pd.Timestamp(ex).date(), float(ratio)))
        for v in splits.values():
            v.sort()
    applied: dict[str, int] = defaultdict(int)
    lots: dict[str, deque[_Lot]] = defaultdict(deque)
    pieces: list[dict[str, object]] = []
    times = pd.DatetimeIndex(fills.index)
    sessions = list(times.tz_convert(NY).date)
    order = np.argsort(times.asi8, kind="stable")
    cols = {c: fills[c].to_numpy() for c in fills.columns}
    for i in order:
        symbol = str(cols["symbol"][i])
        session = sessions[i]
        queue = lots[symbol]
        settled = str(cols["reason"][i]) == ExitReason.DELISTED.value
        applied[symbol] = _apply_splits(
            queue, splits.get(symbol, []), applied[symbol], session, settled=settled
        )
        qty = float(cols["quantity"][i])
        signed = qty if cols["side"][i] == "buy" else -qty
        price = float(cols["price"][i])
        commission_ps = float(cols["commission"][i]) / qty
        cost_ps = (float(cols["slippage_cost"][i]) + float(cols["commission"][i])) / qty
        order_id = int(cols["order_id"][i])
        while abs(signed) > _EPS and queue and queue[0].quantity * signed < 0:
            lot = queue[0]
            closed = min(abs(signed), abs(lot.quantity))
            direction = 1.0 if lot.quantity > 0 else -1.0
            pieces.append(
                {
                    "symbol": symbol,
                    "side": "long" if direction > 0 else "short",
                    "quantity": closed,
                    "entry_time": lot.time,
                    "exit_time": times[int(i)],
                    "entry_session": lot.session.toordinal(),  # numbers: grouping dates is slow
                    "exit_session": session.toordinal(),
                    "entry_value": closed * lot.price,
                    "exit_value": closed * price,
                    "pnl": direction * closed * (price - lot.price)
                    - closed * (lot.commission_ps + commission_ps),
                    "costs": closed * (lot.cost_ps + cost_ps),
                    "exit_reason": str(cols["reason"][i]),
                    "entry_order": lot.order_id,
                    "exit_order": order_id,
                }
            )
            lot.quantity -= direction * closed
            signed += direction * closed
            if abs(lot.quantity) <= _EPS:
                queue.popleft()
        if abs(signed) > _EPS:
            queue.append(_Lot(signed, price, times[int(i)], session, cost_ps, commission_ps, order_id))
    if not pieces:
        return pd.DataFrame(columns=list(TRADE_COLUMNS))
    raw = pd.DataFrame(pieces)
    keys = ["symbol", "side", "entry_order", "exit_order"]
    grouped = raw.groupby(keys, sort=False).agg(
        quantity=("quantity", "sum"),
        entry_time=("entry_time", "min"),
        exit_time=("exit_time", "max"),
        entry_session=("entry_session", "min"),
        exit_session=("exit_session", "max"),
        entry_value=("entry_value", "sum"),
        exit_value=("exit_value", "sum"),
        pnl=("pnl", "sum"),
        costs=("costs", "sum"),
        exit_reason=("exit_reason", "last"),
    )
    t = grouped.reset_index()
    for c in ("entry_session", "exit_session"):
        t[c] = pd.Series([date.fromordinal(d) for d in t[c].tolist()], index=t.index, dtype=object)
    t["entry_price"] = t["entry_value"] / t["quantity"]
    t["exit_price"] = t["exit_value"] / t["quantity"]
    counter = _session_counter(list(t["entry_session"]) + list(t["exit_session"]), calendar)
    t["sessions_held"] = [
        counter[b] - counter[a] for a, b in zip(t["entry_session"], t["exit_session"], strict=True)
    ]
    t["hours_held"] = (t["exit_time"] - t["entry_time"]).dt.total_seconds() / 3600
    t["horizon"] = np.select(
        [t["sessions_held"] == 0, t["sessions_held"] == 1], ["intraday", "overnight"], default="swing"
    )
    return t.sort_values(["exit_time", "symbol"], kind="stable").reset_index(drop=True)[list(TRADE_COLUMNS)]


def pnl_by_hour(trades: pd.DataFrame) -> pd.Series:
    """Net trade P&L by the New York hour of entry."""
    if trades.empty:
        return pd.Series(dtype=float)
    hours = pd.DatetimeIndex(trades["entry_time"]).tz_convert(NY).hour
    return trades["pnl"].groupby(hours).sum().rename_axis("hour").astype(float)


# ---------------------------------------------------------------- all metrics
def compute_metrics(
    equity: pd.DataFrame,
    trades: pd.DataFrame,
    *,
    starting_equity: float,
    total_costs: float = 0.0,
    dividends: float = 0.0,
    traded_value: float = 0.0,
    forced_exits: int = 0,
    open_positions: int = 0,
    periods: int = 252,
) -> Metrics:
    """Every §7.1 metric from a bar-level equity frame (`equity`, `gross` columns) and trades."""
    daily = session_equity(equity)
    returns = daily_returns(daily, starting_equity)
    n = len(daily)
    final = float(daily.iloc[-1]) if n else starting_equity
    mdd = max_drawdown(equity["equity"]) if len(equity) else 0.0
    growth = cagr(starting_equity, final, n, periods)
    skew, kurt = moments(returns)
    pnl = trades["pnl"].astype(float) if len(trades) else pd.Series(dtype=float)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    profit_factor = _profit_factor(wins, losses)
    if len(equity) and "gross" in equity:
        eq = equity["equity"].to_numpy(dtype=float)
        gross = equity["gross"].to_numpy(dtype=float)
        exposure = float(np.mean(np.divide(gross, eq, out=np.zeros_like(gross), where=eq > 0)))
        in_market = float(np.mean(gross > _EPS))
    else:
        exposure = in_market = 0.0
    years = n / periods if n else 0.0
    avg_equity = float(daily.mean()) if n else starting_equity
    by_horizon = trades.groupby("horizon")["pnl"].sum() if len(trades) else pd.Series(dtype=float)
    return Metrics(
        start=str(daily.index[0]) if n else "",
        end=str(daily.index[-1]) if n else "",
        sessions=n,
        starting_equity=starting_equity,
        final_equity=final,
        net_pnl=final - starting_equity,
        total_return=final / starting_equity - 1,
        cagr=growth,
        volatility=annual_volatility(returns, periods),
        sharpe=sharpe_ratio(returns, periods),
        sortino=sortino_ratio(returns, periods),
        max_drawdown=mdd,
        max_drawdown_sessions=max_drawdown_duration(daily),
        calmar=growth / abs(mdd) if mdd < -_EPS else math.nan,
        daily_sharpe=sharpe_ratio(returns, 1),
        skew=skew,
        kurtosis=kurt,
        trades=len(trades),
        trades_per_day=len(trades) / n if n else 0.0,
        win_rate=len(wins) / len(pnl) if len(pnl) else math.nan,
        avg_win=float(wins.mean()) if len(wins) else math.nan,
        avg_loss=float(losses.mean()) if len(losses) else math.nan,
        profit_factor=profit_factor,
        avg_holding_hours=float(trades["hours_held"].mean()) if len(trades) else math.nan,
        avg_holding_sessions=float(trades["sessions_held"].mean()) if len(trades) else math.nan,
        turnover=traded_value / avg_equity / years if years and avg_equity > 0 else 0.0,
        exposure=exposure,
        time_in_market=in_market,
        total_costs=total_costs,
        dividends=dividends,
        forced_exits=forced_exits,
        open_positions=open_positions,
        pnl_intraday=float(by_horizon.get("intraday", 0.0)),
        pnl_overnight=float(by_horizon.get("overnight", 0.0)),
        pnl_swing=float(by_horizon.get("swing", 0.0)),
    )


def metrics_for(
    result: BacktestResult,
    actions: pd.DataFrame | None = None,
    calendar: MarketCalendar | None = None,
    periods: int = 252,
) -> tuple[Metrics, pd.DataFrame]:
    """Metrics and the trade list of one backtest."""
    trades = round_trips(result.fills, actions, calendar)
    fills = result.fills
    traded = float((fills["quantity"] * fills["price"]).sum()) if len(fills) else 0.0
    m = compute_metrics(
        result.equity,
        trades,
        starting_equity=result.portfolio.starting_cash,
        total_costs=result.portfolio.costs_paid,
        dividends=result.portfolio.dividends,
        traded_value=traded,
        forced_exits=len(result.forced_exits),
        open_positions=len(result.portfolio.positions),
        periods=periods,
    )
    return m, trades
