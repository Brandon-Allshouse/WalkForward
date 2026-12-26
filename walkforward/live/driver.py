"""Run a strategy on live bars with the backtest's own code path (SPEC §2.8, §8.2).

The live runner doesn't reimplement strategies. For each new bar it builds the same frame the
backtest builds (raw bars + `prepare` features, which are causal and truncation-tested, so
recomputing them on the bars so far gives the values the backtest would have had), moves a
`DataView` to that bar, fills a `Context` from the real account, and calls `on_bar`. Target
weights become orders through the shared sizing code (`engine/sizing.py`).

Strategy state (e.g. the reversal strategy's last rebalance date) is saved after every step,
so a restarted runner continues where it stopped.
"""

from __future__ import annotations

import hashlib
import logging
import math
import pickle
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from walkforward.config import LiveOrderType, PortfolioConfig, RunConfig, SleeveConfig, config_hash
from walkforward.data.bars import BAR_COLUMNS
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.clock import Clock
from walkforward.engine.dataview import BarStore, DataView
from walkforward.engine.orders import ExitReason, Order, OrderType, Side, TimeInForce
from walkforward.engine.sizing import SizingIssue, clip_targets, rebalance_orders
from walkforward.live.brokers.base import LiveOrderKind, LiveTif
from walkforward.live.oms import OrderIntent, StoredOrder
from walkforward.live.state_owner import Owner, marked, read_mark, set_aside
from walkforward.strategies.base import Context, Strategy

log = logging.getLogger(__name__)

STATE_SKIP = frozenset({"p", "env"})  # parameters and environment are rebuilt from config, not saved


def strategy_version(run: RunConfig) -> str:
    """Name plus a hash of the whole strategy config: what an approval or a paper record pins."""
    return f"{run.name}@{config_hash(run)[:12]}"


@dataclass(frozen=True)
class AccountView:
    cash: float
    equity: float
    positions: dict[str, float]
    open_orders: list[StoredOrder]


@dataclass
class Step:
    """One bar's decision, as orders (sizing already applied) and cancel requests."""

    timestamp: pd.Timestamp
    session: date
    orders: list[Order]
    cancels: list[str]  # client order ids
    prices: dict[str, float]  # last close per symbol at this bar
    snapshot: pd.DataFrame  # every symbol's bar and features at this bar (for the parity check)
    issues: list[SizingIssue] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)


def _engine_order(o: StoredOrder, order_id: int) -> Order:
    kind = {LiveOrderKind.LIMIT: OrderType.LIMIT, LiveOrderKind.STOP: OrderType.STOP}.get(
        o.kind, OrderType.MARKET
    )
    reason = ExitReason(o.reason) if o.reason in ExitReason._value2member_map_ else ExitReason.STRATEGY
    order = Order(
        o.symbol,
        o.side,
        max(o.remaining, 1e-9),
        kind,
        o.limit_price,
        o.stop_price,
        reason=reason,
        id=order_id,
    )
    order.filled = 0.0
    return order


DECIDED = "_decided"  # key of the decision time in the state file, next to the strategy's own variables


def restore(strategy: Strategy, saved: dict[str, Any]) -> None:
    """Give `strategy` back what it remembered. What comes from its settings stays as just built: the file
    holds that too (older versions expect it), but as it was before an edit of the config."""
    for name, value in saved.items():
        if name in STATE_SKIP or name in strategy.rebuilt:
            continue
        own = vars(strategy).get(name)
        if isinstance(own, Strategy):  # a wrapped strategy, with settings and an environment of its own
            if type(value) is type(own):
                restore(own, vars(value))
        else:
            vars(strategy)[name] = value


class StrategyDriver:
    def __init__(
        self,
        strategy: Strategy,
        calendar: MarketCalendar,
        portfolio: PortfolioConfig,
        state_path: Path | None = None,
        params: dict[str, Any] | None = None,
        owner: Owner | None = None,
    ) -> None:
        self.strategy = strategy
        self.calendar = calendar
        self.pcfg = portfolio
        self.state_path = state_path
        self.params = params or {}
        self.owner = owner  # None: the state file is neither marked nor checked
        self.not_loaded = ""  # what to tell once another strategy's state file was set aside
        self._others: Owner | None = None  # the other strategy whose file lies at `state_path`
        self.decided: pd.Timestamp | None = None  # the newest bar whose decision the saved state includes
        self.load_state()

    # ---------------------------------------------------------------- state
    def state(self) -> dict[str, Any]:
        return {k: v for k, v in vars(self.strategy).items() if k not in STATE_SKIP}

    def load_state(self) -> None:
        if self.state_path is None or not self.state_path.exists():
            return
        content = self.state_path.read_bytes()
        theirs = None if self.owner is None else read_mark(content)
        if self.owner is not None and theirs is not None and theirs.version != self.owner.version:
            if not theirs.same_strategy(self.owner):
                # The decision itself stands: its orders are stored, and nobody decides on that bar again.
                self.decided = pd.Timestamp(theirs.decided) if theirs.decided else None
                # The file stays until the new variables are saved: a crash before that loses nothing.
                self._others = theirs
                log.warning("%s doesn't load the variables of %s", self.owner.version, theirs.version)
                return
            log.info("%s goes on with the saved variables of %s", self.owner.version, theirs.version)
        saved: dict[str, Any] = pickle.loads(content)  # our own state file; it ends before the mark
        at = saved.pop(DECIDED, None)  # files from before 2026-12-23 don't have it
        self.decided = None if at is None else pd.Timestamp(at)
        restore(self.strategy, saved)

    def save_state(self, decided: pd.Timestamp) -> None:
        """Save the strategy's state after its decision on the bar `decided`, both in one write."""
        self.decided = decided
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        content = pickle.dumps({**self.state(), DECIDED: decided.isoformat()})
        if self.owner is not None:
            content = marked(content, replace(self.owner, decided=decided.isoformat()))
        tmp.write_bytes(content)
        if self.owner is not None and self._others is not None:
            self.not_loaded = set_aside(self.state_path, self._others, self.owner)
            self._others = None
        tmp.replace(self.state_path)

    # ---------------------------------------------------------------- stepping
    def frame(self, bars: pd.DataFrame) -> pd.DataFrame:
        features = self.strategy.prepare(bars)
        base = bars[list(BAR_COLUMNS)]
        return base if features is None else base.join(features)

    def steps(
        self,
        bars: pd.DataFrame,
        after: pd.Timestamp | None,
        account: Callable[[], AccountView],
        *,
        hide_own: bool = False,
    ) -> Iterator[Step]:
        """Decide on every bar after `after`, in order. `account` is read before each bar.

        The caller saves the state of each step (`save_state`). A daily sleeve does it once the step's
        orders are stored: a state that says "rebalanced today" while orders are missing would leave a partial
        basket. An intraday sleeve does it before it sends them: after an error between two orders the state
        must know what was bought and when, or the repeated bar sells it again.

        `hide_own` (daily sleeves): when an interrupted decision is repeated, the strategy doesn't see the
        orders its first try stored. One that skips a stock with a working order would order nothing now, and
        the runner cancels what the repeat no longer orders."""
        if bars.empty:
            return
        frame = self.frame(bars)
        store = BarStore(frame)
        view = DataView(store)
        for tick in Clock(store.timestamps):
            if after is not None and tick.timestamp <= after:
                continue
            view._advance(tick.timestamp)
            acct = account()
            working = [o for o in acct.open_orders if not (hide_own and o.decision_time == tick.timestamp)]
            ids = {i + 1: o.client_order_id for i, o in enumerate(working)}
            ctx = Context(
                self.calendar,
                self.params,
                timestamp=tick.timestamp,
                session=tick.session,
                cash=acct.cash,
                equity=acct.equity,
                positions={s: q for s, q in acct.positions.items() if q},
                open_orders=[_engine_order(o, i) for i, o in zip(ids, working, strict=True)],
            )
            decision = self.strategy.on_bar(ctx, view)
            prices = {s: b.close for s in store.symbols if (b := view.latest(s)) is not None}
            orders: list[Order] = []
            issues: list[SizingIssue] = []
            if isinstance(decision, dict):
                weights, issues = clip_targets(decision, self.pcfg, benchmark=self.strategy.benchmark)
                orders, more = rebalance_orders(weights, ctx.positions, acct.equity, prices.get, self.pcfg)
                issues += more
                # Targets replace every working strategy order (as in the backtest).
                cancels = [o.client_order_id for o in working if o.reason == ExitReason.STRATEGY.value]
            else:
                orders = list(decision or [])
                cancels = [ids[i] for i in ctx.cancel_requests if i in ids]
            cs = view.cross_section()
            snapshot = pd.DataFrame(cs.values, index=pd.Index(cs.symbols, name="symbol"))
            snapshot.insert(0, "timestamp", tick.timestamp)
            yield Step(
                tick.timestamp, tick.session, orders, cancels, prices, snapshot, issues, list(ctx.messages)
            )


def round_price(price: float, side: Side) -> float:
    """Round to the broker's tick in the order's favour of filling (buys up, sells down)."""
    step = 0.01 if price >= 1 else 0.0001
    n = price / step
    n = math.ceil(n - 1e-9) if side is Side.BUY else math.floor(n + 1e-9)
    return round(n * step, 4)


def market_limit(price: float, side: Side, sleeve: SleeveConfig) -> float:
    """The marketable limit for a market order: the sleeve's offset through the last price."""
    return round_price(price * (1 + side.sign * sleeve.limit_offset_bps * 1e-4), side)


def to_intent(
    order: Order, sleeve: SleeveConfig, session: date, decision_time: datetime, price: float
) -> OrderIntent:
    """An engine order as a live order for this sleeve (§12.2: marketable limits, explicit TIF)."""
    if order.type is OrderType.MARKET:
        limit = market_limit(price, order.side, sleeve)
        tif = LiveTif.OPG if sleeve.order_type is LiveOrderType.LIMIT_ON_OPEN else LiveTif.DAY
        return OrderIntent(
            session, decision_time, order.symbol, order.side, order.quantity, LiveOrderKind.LIMIT, tif, price,
            limit_price=limit, reason=order.reason.value,
        )  # fmt: skip
    tif = LiveTif.GTC if order.tif is TimeInForce.GTC else LiveTif.DAY
    if order.type is OrderType.LIMIT:
        return OrderIntent(
            session, decision_time, order.symbol, order.side, order.quantity, LiveOrderKind.LIMIT, tif, price,
            limit_price=order.limit_price, reason=order.reason.value,
        )  # fmt: skip
    return OrderIntent(
        session, decision_time, order.symbol, order.side, order.quantity, LiveOrderKind.STOP, tif, price,
        stop_price=order.stop_price, reason=order.reason.value,
    )  # fmt: skip


def decision_key(sleeve: str, timestamp: pd.Timestamp) -> str:
    """Short id of one decision (for file names and logs)."""
    return hashlib.sha256(f"{sleeve}|{timestamp.isoformat()}".encode()).hexdigest()[:12]
