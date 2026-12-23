"""Live collector: our own record of IEX minute bars and quotes (SPEC §3.2, §3.5).

Free historical bars are what everyone has; recording live data ourselves, from day one, builds
what they don't have: top-of-book quote history (spreads, sizes) for the intraday models of
milestone 5, and a check on the historical feed.

- **Live universe**: the core ETFs plus this month's stock universe in rank order. The first
  `websocket_symbol_cap` (30 on the free plan) stream bars *and* quotes over the websocket; the rest
  get their bars by REST polling once a minute (one batched call). The cap is never exceeded.
- **Storage**: Parquet under `data/collected/<kind>/date=YYYY-MM-DD/symbol=SYM/part-HHMMSS.parquet`
  (kind = bars | quotes), flushed every few minutes so a crash loses little.
- **End of day**: the day's IEX minute bars are fetched into the historical cache, the recorded
  bars are checked against them (coverage per symbol; gaps alert), and a point-in-time daily
  snapshot of the cross-section is stored (breadth, dispersion, sector ETF returns) from SIP bars.

The websocket is behind a small interface (`LiveStream`) so tests use a fake stream.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from alpaca.data.enums import DataFeed
from alpaca.data.live import StockDataStream

from walkforward.config import SystemConfig
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.live_bars import LiveBars
from walkforward.data.service import DataContext, universe_path
from walkforward.data.universe import members_on

log = logging.getLogger(__name__)

NY = ZoneInfo("America/New_York")
SECTOR_ETFS = ("XLE", "XLF", "XLK", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB")
BAR_FIELDS = ("open", "high", "low", "close", "volume", "vwap", "trade_count")
QUOTE_FIELDS = ("bid_price", "bid_size", "ask_price", "ask_size")


class LiveStream(Protocol):
    """A market-data websocket: subscribe, then `run` blocks until `stop`."""

    def subscribe(
        self,
        symbols: Sequence[str],
        on_bar: Callable[[dict[str, Any]], None],
        on_quote: Callable[[dict[str, Any]], None],
    ) -> None: ...

    def run(self) -> None: ...

    def stop(self) -> None: ...


class AlpacaStream:
    """alpaca-py's `StockDataStream` (IEX feed) behind `LiveStream`."""

    def __init__(self, api_key: str, secret_key: str) -> None:
        self._stream = StockDataStream(api_key, secret_key, feed=DataFeed.IEX)

    def subscribe(
        self,
        symbols: Sequence[str],
        on_bar: Callable[[dict[str, Any]], None],
        on_quote: Callable[[dict[str, Any]], None],
    ) -> None:
        async def bar_handler(bar: Any) -> None:
            on_bar(
                {"symbol": bar.symbol, "timestamp": bar.timestamp, **{f: getattr(bar, f) for f in BAR_FIELDS}}
            )

        async def quote_handler(q: Any) -> None:
            on_quote(
                {"symbol": q.symbol, "timestamp": q.timestamp, **{f: getattr(q, f) for f in QUOTE_FIELDS}}
            )

        self._stream.subscribe_bars(bar_handler, *symbols)
        self._stream.subscribe_quotes(quote_handler, *symbols)

    def run(self) -> None:  # pragma: no cover - network
        self._stream.run()

    def stop(self) -> None:  # pragma: no cover - network
        self._stream.stop()


@dataclass(frozen=True)
class Plan:
    """Which symbols stream (bars + quotes) and which are polled (bars only)."""

    streamed: tuple[str, ...]
    polled: tuple[str, ...]


def plan_symbols(core: Sequence[str], universe_ranked: Sequence[str], cap: int) -> Plan:
    """Core ETFs first, then universe stocks by rank; the first `cap` stream, the rest are polled."""
    ordered = list(dict.fromkeys([*core, *universe_ranked]))
    return Plan(tuple(ordered[:cap]), tuple(ordered[cap:]))


@dataclass
class Integrity:
    session: date
    coverage: dict[str, float] = field(default_factory=dict)  # recorded bars / historical bars
    missing: list[str] = field(default_factory=list)  # symbols with nothing recorded
    quotes: int = 0  # stored rows, repeated timestamps included

    def gaps(self, min_coverage: float) -> list[str]:
        return sorted(s for s, c in self.coverage.items() if c < min_coverage)

    def line(self, min_coverage: float) -> str:
        if not self.coverage:
            return f"collector {self.session}: no historical bars to check against"
        mean = float(np.mean(list(self.coverage.values())))
        text = (
            f"collector {self.session}: {len(self.coverage)} symbols, mean coverage {mean:.1%}, "
            f"{self.quotes:,} quotes"
        )
        low = self.gaps(min_coverage)
        if low:
            text += f"; below {min_coverage:.0%}: {', '.join(low[:10])}" + (" ..." if len(low) > 10 else "")
        return text


class Collector:
    def __init__(
        self,
        system: SystemConfig,
        ctx: DataContext,
        *,
        live: LiveBars | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        root: Path | None = None,
        min_coverage: float = 0.95,
    ) -> None:
        self.system = system
        self.ctx = ctx
        self.calendar: MarketCalendar = ctx.calendar
        self.live = live
        self.now = now
        self.root = root or system.data.root / "collected"
        self.min_coverage = min_coverage
        self._lock = threading.Lock()
        self._bars: list[dict[str, Any]] = []
        self._quotes: list[dict[str, Any]] = []
        self._last_polled: dict[str, pd.Timestamp] = {}
        self.plan = Plan((), ())

    # ---------------------------------------------------------------- symbols
    def make_plan(self, session: date) -> Plan:
        path = universe_path(self.ctx)
        ranked = members_on(pd.read_parquet(path), session) if path.exists() else []
        cap = self.system.live_data.websocket_symbol_cap
        self.plan = plan_symbols(self.system.universe.core, ranked, cap)
        return self.plan

    # ---------------------------------------------------------------- recording
    def on_bar(self, bar: dict[str, Any]) -> None:
        with self._lock:
            self._bars.append({**bar, "source": "stream"})

    def on_quote(self, quote: dict[str, Any]) -> None:
        with self._lock:
            self._quotes.append(quote)

    def poll(self) -> int:
        """Fetch new complete bars for the polled symbols; returns how many were recorded.

        Per symbol only bars later than its last recorded one count. So asking from the earliest of
        those last bars finds the same bars as asking for the whole session, however late one arrives.
        With no bar of today yet for some symbol (first poll, restart) that is the whole session.
        """
        if self.live is None or not self.plan.polled:
            return 0
        now = self.now()
        session = now.astimezone(NY).date()
        lasts = [self._last_polled.get(s) for s in self.plan.polled]
        known = [t for t in lasts if t is not None]
        since = min(known) if len(known) == len(lasts) else None
        bars = self.live.session_bars(list(self.plan.polled), session, now, since=since)
        rows = []
        stamps = pd.DatetimeIndex(bars.index.get_level_values("timestamp"))
        symbols = bars.index.get_level_values("symbol").astype(str)
        for k, (stamp, symbol) in enumerate(zip(stamps, symbols, strict=True)):
            last = self._last_polled.get(symbol)
            if last is not None and stamp <= last:
                continue
            self._last_polled[symbol] = stamp
            values = {f: bars[f].iloc[k] for f in BAR_FIELDS}
            rows.append({"symbol": symbol, "timestamp": stamp, **values, "source": "poll"})
        with self._lock:
            self._bars.extend(rows)
        return len(rows)

    def flush(self) -> int:
        """Write buffered bars and quotes to Parquet; returns rows written."""
        with self._lock:
            bars, self._bars = self._bars, []
            quotes, self._quotes = self._quotes, []
        stamp = self.now().strftime("%H%M%S%f")
        written = 0
        for kind, rows in (("bars", bars), ("quotes", quotes)):
            if not rows:
                continue
            df = pd.DataFrame(rows)
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
            df["date"] = df["timestamp"].dt.tz_convert(NY).dt.date
            for (day, symbol), part in df.groupby(["date", "symbol"]):
                folder = self.root / kind / f"date={day}" / f"symbol={symbol}"
                folder.mkdir(parents=True, exist_ok=True)
                part.drop(columns=["date"]).to_parquet(folder / f"part-{stamp}.parquet", index=False)
                written += len(part)
        return written

    def read(self, kind: str, session: date, symbol: str | None = None) -> pd.DataFrame:
        base = self.root / kind / f"date={session}"
        files = sorted(base.glob(f"symbol={symbol or '*'}/*.parquet"))
        if not files:
            return pd.DataFrame()
        df = pd.concat([pd.read_parquet(f).assign(symbol=f.parent.name.split("=", 1)[1]) for f in files])
        return df.drop_duplicates(subset=["symbol", "timestamp"], keep="first").sort_values(
            ["symbol", "timestamp"]
        )

    def recorded_quotes(self, session: date) -> int:
        """Quotes stored for `session`, from the Parquet footers (the data itself is not read).

        Counts every stored row: quotes of one symbol with the same timestamp all count, while
        `read` keeps the first of them.
        """
        files = (self.root / "quotes" / f"date={session}").glob("symbol=*/*.parquet")
        return sum(pq.read_metadata(f).num_rows for f in files)

    # ---------------------------------------------------------------- end of day
    def integrity(self, session: date) -> Integrity:
        """Fetch the session's historical IEX bars and compare what we recorded against them."""
        symbols = list(self.plan.streamed + self.plan.polled) or list(self.system.universe.core)
        hist = self.ctx.cache.get_bars(symbols, session, session, Timeframe.MIN1, feed=Feed.IEX)
        recorded = self.read("bars", session)
        out = Integrity(session, quotes=self.recorded_quotes(session))
        counts = recorded.groupby("symbol").size() if not recorded.empty else pd.Series(dtype=int)
        expected = hist.groupby(level="symbol").size() if not hist.empty else pd.Series(dtype=int)
        for symbol in symbols:
            n_hist = int(expected.get(symbol, 0))
            n_rec = int(counts.get(symbol, 0))
            if n_rec == 0:
                out.missing.append(symbol)
            if n_hist:
                out.coverage[symbol] = min(n_rec / n_hist, 1.0)
        return out

    def snapshot(self, session: date) -> pd.DataFrame:
        """Point-in-time cross-sectional stats for `session` from SIP daily bars (stored once per day)."""
        path = universe_path(self.ctx)
        members = members_on(pd.read_parquet(path), session) if path.exists() else []
        symbols = list(dict.fromkeys([*self.system.universe.core, *members]))
        prev = self.calendar.previous_session(session)
        daily = self.ctx.cache.get_bars(symbols, prev, session, Timeframe.DAY1, feed=Feed.SIP)
        closes = daily["close"].unstack("symbol") if not daily.empty else pd.DataFrame()
        rets = (closes.iloc[-1] / closes.iloc[0] - 1).dropna() if len(closes) == 2 else pd.Series(dtype=float)
        stocks = rets.reindex([m for m in members if m in rets.index])
        row: dict[str, Any] = {
            "session": session,
            "stocks": len(stocks),
            "breadth": float((stocks > 0).mean()) if len(stocks) else np.nan,
            "dispersion": float(stocks.std()) if len(stocks) > 1 else np.nan,
            "median_return": float(stocks.median()) if len(stocks) else np.nan,
        }
        for etf in ("SPY", *SECTOR_ETFS):
            row[f"ret_{etf}"] = float(rets[etf]) if etf in rets.index else np.nan
        snap = pd.DataFrame([row])
        folder = self.root / "snapshots"
        folder.mkdir(parents=True, exist_ok=True)
        snap.to_parquet(folder / f"{session}.parquet", index=False)
        return snap


class CollectorService:
    """Runs the collector on the market-hours schedule (stream thread, polling, flushes, end of day)."""

    def __init__(
        self,
        collector: Collector,
        stream_factory: Callable[[], LiveStream],
        alert: Callable[[str, str], object],
    ) -> None:
        self.collector = collector
        self.stream_factory = stream_factory
        self.alert = alert
        self.stream: LiveStream | None = None
        self.thread: threading.Thread | None = None

    def today(self) -> date:
        return self.collector.now().astimezone(NY).date()

    def in_session(self) -> bool:
        now = self.collector.now()
        day = now.astimezone(NY).date()
        if not self.collector.calendar.is_session(day):
            return False
        open_, close = self.collector.calendar.open_close(day)
        return bool(open_ - pd.Timedelta(minutes=5) <= pd.Timestamp(now) <= close + pd.Timedelta(minutes=5))

    def start_stream(self) -> bool:
        """Subscribe the streamed symbols and run the websocket in a background thread."""
        if self.thread is not None and self.thread.is_alive():
            return False
        if not self.in_session():
            return False
        plan = self.collector.make_plan(self.today())
        cap = self.collector.system.live_data.websocket_symbol_cap
        if len(plan.streamed) > cap:  # never: plan_symbols slices to the cap
            raise RuntimeError(f"refusing to stream {len(plan.streamed)} symbols (cap {cap})")
        self.stream = self.stream_factory()
        self.stream.subscribe(plan.streamed, self.collector.on_bar, self.collector.on_quote)

        def run() -> None:
            assert self.stream is not None
            try:
                self.stream.run()
            except Exception as exc:  # the scheduler restarts it at the next check
                self.alert("collector stream stopped", f"{type(exc).__name__}: {exc}")

        self.thread = threading.Thread(target=run, name="collector-stream", daemon=True)
        self.thread.start()
        return True

    def stop_stream(self) -> None:
        if self.stream is not None:
            self.stream.stop()
        if self.thread is not None:
            self.thread.join(timeout=10)
        self.stream, self.thread = None, None
        self.collector.flush()

    def minute(self) -> None:
        """Every minute in the session: keep the stream up, poll the rest, flush."""
        if not self.in_session():
            if self.thread is not None:
                self.stop_stream()
            return
        if self.thread is None or not self.thread.is_alive():
            self.start_stream()
        self.collector.poll()
        self.collector.flush()

    def end_of_day(self, session: date | None = None) -> str:
        session = session or self.today()
        if not self.collector.calendar.is_session(session):
            return ""
        started = time.perf_counter()
        self.collector.flush()
        report = self.collector.integrity(session)
        line = report.line(self.collector.min_coverage)
        self.collector.snapshot(session)
        if report.gaps(self.collector.min_coverage) or report.missing:
            self.alert("collector gaps", line)
        log.info("end of day %s (%.0f s): %s", session, time.perf_counter() - started, line)
        return line
