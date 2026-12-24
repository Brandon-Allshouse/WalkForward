"""Shadows, the paper-vs-backtest comparison and the feature parity check (SPEC §3.5, §8.1, §8.2).

**Shadows** run a strategy on forward data through the simulated broker without placing orders.
Because the simulated broker is deterministic and causal, replaying the forward period through
the backtester each evening gives exactly what a bar-by-bar shadow would have produced, with the
same code as research (`research.runner.run_backtest`), on the feed the strategy would trade.

**Shadow comparison** replays a paper sleeve the same way (same start, same starting equity) and
compares it with what the paper account actually did: equity per session and each session's
fills (price difference in bps for fills that match by session, symbol and side). The gap is the
reality check on the cost model and the fill data for calibrating it (milestone 6). Paper lots decided
before the replay starts have no simulated twin: `split_early` takes them out and counts them apart.

**One venue's volume**: IEX minute bars carry about 2% of the market's volume. A replay on them sizes fills
and charges participation on the market's estimated volume (`add_market_volume`), or an order of $10,000
would look like a tenth of a bar and pay up to 49 bps.

**Parity**: the signals the runner computed live (saved per decision) are recomputed from the
historical cache once the day's bars are final. Every difference is counted; one that matters alerts: a
price, a signal (`check_parity`) or an entry order (`order_changes`). Late trades change a few bars slightly
every day, which is no fault.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import IntradayEntry, RunConfig, SleeveConfig, SystemConfig
from walkforward.data.bars import Feed, Timeframe, session_dates
from walkforward.data.service import DataContext
from walkforward.engine.backtest import BacktestResult
from walkforward.engine.dataview import MARKET_VOLUME
from walkforward.engine.orders import Side
from walkforward.events.opening import market_scale
from walkforward.live.oms import FillRecord, StoredOrder
from walkforward.research.runner import load_inputs, resolve, run_backtest, strategy_env
from walkforward.strategies.registry import build_strategy

log = logging.getLogger(__name__)

NY = "America/New_York"
QTY_EPS = 1e-9
VOLUME_NOTE = "market volume unknown"  # starts the message of a replay that had to use the venue's volume


# ---------------------------------------------------------------- the market's volume on one venue's bars
def one_venue(run: RunConfig, feed: Feed) -> bool:
    """Do the run's bars carry one venue's volume? (Event and intraday-entry runs scale theirs themselves.)"""
    return (
        feed is Feed.IEX and run.timeframe.is_intraday and run.events is None and run.intraday_entry is None
    )


def _scales(ctx: DataContext, symbol: str, feed: Feed, start: date, end: date) -> pd.Series:
    """`market_scale` by session for `[start, end]`, from the cache alone (NaN where unknown). A session's
    scale needs the daily volumes before it, never its own, so tonight's replay has one although today's daily
    bars may come later. A daily bar that isn't cached leaves the `scale_lookback` sessions after it without.
    """
    lookback = IntradayEntry(feed=feed).scale_lookback
    cache, calendar = ctx.cache, ctx.calendar
    first, last = calendar.offset_sessions(start, -(lookback + 1)), calendar.offset_sessions(end, -1)
    gaps: set[date] = set()
    volumes = []
    for f in (Feed.SIP, feed):
        for days in cache.missing([symbol], first, last, Timeframe.DAY1, f).values():
            gaps.update(days)
        bars = cache.read([symbol], first, last, Timeframe.DAY1, f)
        index = list(session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))
        volumes.append(pd.Series(bars["volume"].to_numpy(dtype=float), index=index, dtype=float))
    market, venue = (v[[d not in gaps for d in v.index]] for v in volumes)
    known = market_scale(market, venue, lookback)
    scales: dict[date, float] = {}
    for day in calendar.sessions(start, end):
        window = calendar.sessions(
            calendar.offset_sessions(day, -lookback), calendar.offset_sessions(day, -1)
        )
        if not gaps.isdisjoint(window):
            scales[day] = float("nan")
        elif day in known.index:
            scales[day] = float(known[day])
        else:  # no daily volume of its own, which isn't used: a stand-in gives the session its row
            own = pd.Series([1.0], index=[day])
            past_market, past_venue = (
                pd.concat([v[[d < day for d in v.index]], own]) for v in (market, venue)
            )
            scales[day] = float(market_scale(past_market, past_venue, lookback).iloc[-1])
    return pd.Series(scales, dtype=float)


def add_market_volume(
    ctx: DataContext, bars: pd.DataFrame, feed: Feed, start: date, end: date
) -> tuple[int, int]:
    """Add the `market_volume` column to one venue's minute bars, in place: the venue's volume times
    `market_scale` (SIP over venue daily volume, mean of the previous 20 sessions), as opening-event runs do.

    Only `[start, end]` gets it: nothing trades in the warm-up. Where the scale is unknown it stays NaN, and
    the engine falls back to the venue's own volume: too dear, never too cheap. Returns how many
    symbol-sessions of the range lack it, and how many there are."""
    sessions = np.asarray(session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))
    inside = (sessions >= start) & (sessions <= end)
    codes, names = pd.factorize(bars.index.get_level_values("symbol"))
    scale = np.full(len(bars), np.nan)
    missing = total = 0
    for i, symbol in enumerate(names):
        rows = np.flatnonzero((codes == i) & inside)
        if not len(rows):
            continue
        scale[rows] = _scales(ctx, str(symbol), feed, start, end).reindex(sessions[rows]).to_numpy(float)
        missing += len(set(sessions[rows][np.isnan(scale[rows])]))
        total += len(set(sessions[rows]))
    bars[MARKET_VOLUME] = bars["volume"].to_numpy(dtype=float) * scale
    return missing, total


def volume_note(result: BacktestResult) -> str:
    """What a summary line says when some of a replay's fills were priced on the venue's volume."""
    return "".join(f", {m}" for m in result.messages if m.startswith(VOLUME_NOTE))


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
    gross_counts_pending: bool = False,
    buys_like: SleeveConfig | None = None,
) -> BacktestResult:
    """The strategy over `[start, end]` on `feed`, from the cache (offline), with research's runner.
    `sleeve`: the paper sleeve it is compared with, whose holding exception (if any) then applies.
    `gross_counts_pending`: that portfolio option, unless the run has `net_pending_sells`. A sleeve with
    `buy_after_sells` gets `net_pending_sells` instead: its purchases wait for the sales.
    `buys_like`: for a challenger, the champion's sleeve, whose purchase rule replaces the run's own
    (`SleeveConfig.purchase_options`)."""
    run.trading_portfolio(system.portfolio)  # refuses research-only holds: a shadow can be promoted
    portfolio = dict(run.portfolio)
    if starting_cash is not None:
        portfolio["starting_cash"] = starting_cash
    if sleeve is not None and sleeve.buy_after_sells is not None:
        portfolio |= {"net_pending_sells": True, "gross_counts_pending": False}
    elif gross_counts_pending and not run.resolved_portfolio(system.portfolio).net_pending_sells:
        portfolio["gross_counts_pending"] = True
    if buys_like is not None:
        portfolio |= buys_like.purchase_options(run.timeframe)
    r = run.model_copy(update={"start": start, "end": end, "feed": feed, "portfolio": portfolio})
    resolved = resolve(r, system, today=end, include_holdout=True)
    if sleeve is not None and sleeve.holding_exception is not None:
        portfolio_config = r.sleeve_portfolio(system.portfolio, sleeve)
        resolved = resolved.model_copy(update={"portfolio": portfolio_config})
    inputs = load_inputs(ctx, resolved)
    if not one_venue(run, feed):
        return run_backtest(resolved, inputs)
    missing, total = add_market_volume(ctx, inputs.bars, feed, start, end)
    result = run_backtest(resolved, inputs)
    if missing:
        note = f"{VOLUME_NOTE} for {missing} of {total} symbol-sessions (their fills cost too much)"
        log.warning("%s: %s", run.name, note)
        result.messages.append(note)
    return result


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
    note: str = ""

    def line(self) -> str:
        day = f"day {self.day_pnl:+,.0f}, " if self.day_pnl is not None else ""
        return (
            f"{self.name} (shadow): equity {self.equity:,.0f}, {day}total {self.total_return:+.2%} "
            f"over {self.sessions} sessions, {self.fills} fills{self.note}"
        )


def summarize(name: str, result: BacktestResult) -> ShadowSummary:
    eq = daily_equity(result)
    day = float(eq.iloc[-1] - eq.iloc[-2]) if len(eq) > 1 else None
    return ShadowSummary(
        name, len(eq), result.final_equity, day, result.total_return, len(result.fills), volume_note(result)
    )


def save_result(folder: Path, result: BacktestResult) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    daily_equity(result).rename("equity").rename_axis("session").to_frame().to_csv(folder / "equity.csv")
    result.fills.to_csv(folder / "fills.csv")


# ---------------------------------------------------------------- paper vs simulated
@dataclass
class Tracking:
    """Paper account vs its simulated replay."""

    # session, paper_equity, sim_equity, gap, broker_equity, at_close (else paper_equity is the broker's)
    sessions: pd.DataFrame
    fills: pd.DataFrame  # session, symbol, side, paper_qty, sim_qty, paper_price, sim_price, diff_bps
    unmatched_paper: int = 0
    unmatched_sim: int = 0
    early_fills: int = 0  # fills of lots decided before the replay starts: in none of the above
    early_pnl: float = 0.0  # what those lots have realized; it stays in the paper equity, so in the gap
    note: str = ""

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
        valued = "at the broker's prices at the day's end"
        if last.get("at_close", False):
            valued = f"at the official close (broker at the day's end: {last['broker_equity']:,.0f})"
        text = (
            f"tracking: paper {last['paper_equity']:,.0f} {valued} vs simulated {last['sim_equity']:,.0f} "
            f"(gap {last['gap']:+,.0f})"
        )
        diff = self.mean_fill_diff_bps
        if diff is not None:
            text += f", paper fills {diff:+.1f} bps vs simulated"
        if self.unmatched_paper or self.unmatched_sim:
            text += f", unmatched fills: {self.unmatched_paper} paper / {self.unmatched_sim} simulated"
        if self.early_fills:
            text += f", left out: {self.early_fills} fills of lots decided before the start"
            if self.early_pnl:
                text += f" (realized {self.early_pnl:+,.0f}, part of the gap)"
        return text + self.note


@dataclass(frozen=True)
class EarlyLots:
    """Paper fills of lots decided before the replay's start (their purchases and the later sales)."""

    fills: int = 0
    realized: float = 0.0  # of the lots open at the start or later: the starting equity has the rest


def split_early(
    fills: Iterable[FillRecord], orders: Iterable[StoredOrder], start: date
) -> tuple[list[FillRecord], EarlyLots]:
    """The fills the replay can have, and the rest: fills of orders decided before `start`, and later fills
    that close what those opened (first in, first out; a fill that closes more is split)."""
    decided = {o.client_order_id: o.session for o in orders}
    lots: dict[str, list[tuple[float, float]]] = {}  # early lots still open: signed quantity, price
    kept: list[FillRecord] = []
    count, realized = 0, 0.0
    for f in fills:
        held = lots.setdefault(f.symbol, [])
        left, early = f.signed_quantity, False
        while held and held[0][0] * left < 0:  # closes an early lot
            qty, price = held[0]
            closed = min(abs(qty), abs(left)) * (1 if qty > 0 else -1)
            if _day(f.at) >= start:
                realized += closed * (f.price - price)
            left += closed
            early = True
            held[0] = (qty - closed, price)
            if abs(held[0][0]) <= QTY_EPS:
                held.pop(0)
        if abs(left) > QTY_EPS:
            if decided.get(f.client_order_id, start) < start:
                held.append((left, f.price))
                early = True
            else:
                kept.append(replace(f, quantity=abs(left)))
        count += early
    return kept, EarlyLots(count, realized)


def _day(stamp: Any) -> date:
    day: date = pd.Timestamp(stamp).tz_convert(NY).date()
    return day


def _held_before(fills: Iterable[tuple[date, str, float]], session: date, through: bool) -> set[str]:
    """Symbols with an open position from fills before `session`; with `through`, from the session's too."""
    held: dict[str, float] = {}
    for day, symbol, signed in fills:
        if day < session or (through and day == session):
            held[symbol] = held.get(symbol, 0.0) + signed
    return {s for s, q in held.items() if abs(q) > QTY_EPS}


@dataclass(frozen=True)
class OrderChanges:
    changed: list[str]
    skipped: int = 0  # the replay's purchases on bars the sleeve did not decide on: nothing to compare


def order_changes(
    sim: BacktestResult,
    orders: Iterable[StoredOrder],
    fills: Iterable[FillRecord],
    session: date,
    decided: Collection[pd.Timestamp],
    *,
    intraday: bool,
) -> OrderChanges:
    """Purchases that only the paper sleeve or only its replay decided on `session`: on final bars the
    decision would have been another one.

    `decided`: the session's bars the sleeve decided on in time. A halt or an outage leaves some out; what the
    replay bought on those is no other decision, so it is only counted.

    Refused orders count as decided, on both sides. A symbol that either side already held is skipped (its
    order depends on the position, not only on the signal), and so are sales. A daily sleeve decides after the
    session's fills, an intraday one before them."""
    f = sim.fills
    sim_rows = (
        (_day(ts), str(s), float(q) * Side(str(side)).sign)
        for ts, s, side, q in zip(f.index, f["symbol"], f["side"], f["quantity"], strict=True)
    )
    skip = _held_before(sim_rows, session, not intraday)
    paper_rows = ((_day(p.at), p.symbol, p.signed_quantity) for p in fills)
    skip |= _held_before(paper_rows, session, not intraday)
    live = {o.symbol for o in orders if o.session == session and o.side is Side.BUY}
    bought = [
        (o.symbol, o.submitted_at)
        for o in sim.orders
        if o.side is Side.BUY and o.submitted_at is not None and _day(o.submitted_at) == session
    ]
    simulated = {s for s, _ in bought}
    seen = {s for s, at in bought if at in decided}
    refused = {r.symbol for r in sim.rejections if _day(r.timestamp) == session}
    only_live = sorted(live - simulated - refused - skip)
    only_sim = sorted(seen - live - skip)
    changed = [f"buy {s}: only live" for s in only_live] + [f"buy {s}: only on final bars" for s in only_sim]
    return OrderChanges(changed, len(simulated - seen - live - skip))


def _group_fills(rows: Iterable[tuple[date, str, str, float, float]]) -> pd.DataFrame:
    df = pd.DataFrame(list(rows), columns=["session", "symbol", "side", "qty", "notional"])
    if df.empty:  # keep the (session, symbol, side) index so the outer join still works
        index = pd.MultiIndex.from_arrays([[], [], []], names=["session", "symbol", "side"])
        return pd.DataFrame({"qty": pd.Series(dtype=float), "price": pd.Series(dtype=float)}, index=index)
    g = df.groupby(["session", "symbol", "side"]).sum()
    g["price"] = g["notional"] / g["qty"]
    return g[["qty", "price"]]


def compare(
    sim: BacktestResult,
    paper_fills: Sequence[FillRecord],
    broker_equity: dict[date, float],
    early: EarlyLots | None = None,
    at_close: Mapping[date, float] | None = None,
) -> Tracking:
    """Match the paper account against the simulated replay, per session. `early`: what `split_early` left
    out of `paper_fills`. The account is valued `at_close` where that is known, as the replay is; else by the
    broker, whose figure at 16:30 uses after-hours prices."""
    early = early or EarlyLots()
    sim_eq = daily_equity(sim)
    known, rows = at_close or {}, []
    for d, by_broker in sorted(broker_equity.items()):
        if d in sim_eq.index:
            e, simulated_e = known.get(d, by_broker), float(sim_eq[d])
            rows.append((d, e, simulated_e, e - simulated_e, by_broker, d in known))
    columns = ["session", "paper_equity", "sim_equity", "gap", "broker_equity", "at_close"]
    sessions = pd.DataFrame(rows, columns=columns)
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
        early_fills=early.fills,
        early_pnl=early.realized,
        note=volume_note(sim),
    )


# ---------------------------------------------------------------- parity
PRICE_FIELDS = frozenset({"open", "high", "low", "close", "vwap"})
VOLUME_FIELDS = frozenset({"volume", "trade_count"})  # late trades always change them: counted, no alert


@dataclass
class Parity:
    compared: int = 0
    mismatches: list[str] = field(default_factory=list)  # every difference
    alerts: list[str] = field(default_factory=list)  # those that matter: a price, a signal, a missing bar
    largest_price_bps: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.mismatches

    def differ(self, what: str) -> None:
        """A difference of any size matters (a bar that only one side has)."""
        self.mismatches.append(what)
        self.alerts.append(what)

    def line(self) -> str:
        if self.ok:
            return f"parity: {self.compared} live values match the historical pipeline"
        text = f"parity: {len(self.mismatches)} of {self.compared} values differ"
        if self.largest_price_bps:
            text += f" (prices by at most {self.largest_price_bps:.1f} bps)"
        if not self.alerts:
            return f"{text}, none enough to matter"
        head = "; ".join(self.alerts[:5])
        more = f" (+{len(self.alerts) - 5} more)" if len(self.alerts) > 5 else ""
        return f"{text}, {len(self.alerts)} that matter: {head}{more}"


def _close(a: float, b: float, tol: float) -> bool:
    if np.isnan(a) and np.isnan(b):
        return True
    return bool(abs(a - b) <= tol * max(1.0, abs(b)))


def _signal_spread(hist: pd.DataFrame, signals: list[str]) -> dict[str, float]:
    """Each signal's standard deviation around its symbol's mean, over the bars checked; 0 with one bar a
    symbol. For a signal that moves during the session (a prediction), the yardstick
    of what a small change is."""
    rows = hist[signals].astype(float)
    around = rows - rows.groupby(level="symbol").transform("mean")
    return {str(s): float(v) if np.isfinite(v) else 0.0 for s, v in around.std(ddof=0).items()}


def check_parity(
    live: pd.DataFrame,
    historical: pd.DataFrame,
    tolerance: float,
    *,
    alert_bps: float = 0.0,
    alert_sd: float = 0.0,
) -> Parity:
    """Compare live snapshots (rows: timestamp, symbol, fields) with the historical frame at the same bars.

    `historical` is indexed `[timestamp, symbol]` with the same fields (bars + features). A bar the
    live runner saw that history doesn't have, or the reverse at a decision time, is a mismatch.

    Every difference beyond `tolerance` is counted. It alerts when a price differs by more than `alert_bps`,
    or a signal (any other field) by more than `alert_bps` of its value and by more than `alert_sd` of its own
    spread during the session. A flag that flips is far beyond both; a value on one side only always alerts.
    """
    out = Parity()
    if live.empty:
        return out
    checked = pd.DatetimeIndex(pd.to_datetime(live["timestamp"].unique(), utc=True))
    hist = historical[historical.index.get_level_values("timestamp").isin(checked)].sort_index()
    fields = [c for c in live.columns if c not in ("timestamp", "symbol") and c in hist.columns]
    signals = [f for f in fields if f not in PRICE_FIELDS | VOLUME_FIELDS]
    spread = _signal_spread(hist, signals)
    for ts, group in live.groupby("timestamp"):
        stamp = pd.Timestamp(str(ts))
        try:
            at = hist.xs(stamp, level="timestamp")
        except KeyError:
            out.differ(f"{stamp}: no historical bars")
            continue
        missing = sorted(set(at.index) - set(group["symbol"]))
        if missing:
            out.differ(f"{stamp}: live missed {', '.join(missing)}")
        for _, row in group.iterrows():
            symbol = row["symbol"]
            if symbol not in at.index:
                out.differ(f"{stamp} {symbol}: not in history")
                continue
            for f in fields:
                out.compared += 1
                a, b = float(row[f]), float(at.loc[symbol, f])
                if _close(a, b, tolerance):
                    continue
                what = f"{stamp} {symbol} {f}: live {a:.6g} vs historical {b:.6g}"
                out.mismatches.append(what)
                if np.isnan(a) or np.isnan(b):
                    out.alerts.append(what)
                    continue
                if f in VOLUME_FIELDS:
                    continue
                bps = abs(a - b) / abs(b) * 1e4 if b else float("inf")
                if f in PRICE_FIELDS:
                    out.largest_price_bps = max(out.largest_price_bps, bps)
                if bps > alert_bps and (f in PRICE_FIELDS or abs(a - b) > alert_sd * spread[f]):
                    out.alerts.append(what)
    return out


def historical_features(
    ctx: DataContext, system: SystemConfig, run: RunConfig, feed: Feed, start: date, end: date
) -> pd.DataFrame:
    """Bars + strategy features over `[start, end]` from the cache: what research would have computed."""
    r = run.model_copy(update={"start": start, "end": end, "feed": feed, "warmup_sessions": 0})
    resolved = resolve(r, system, today=end, include_holdout=True)
    inputs = load_inputs(ctx, resolved, endings=False)
    strategy = build_strategy(r.strategy, r.params, strategy_env(resolved, inputs))
    features = strategy.prepare(inputs.bars)
    return inputs.bars if features is None else inputs.bars.join(features)
