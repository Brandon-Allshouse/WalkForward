"""Portfolio accounting: cash, positions, realized P&L, costs, fills and the equity curve (SPEC §4).

Invariant at every mark: `equity == cash + sum(quantity * last_price)`.
Fill prices already include slippage; commissions are deducted from cash.
Prices are raw: splits change the share count and cost basis, dividends pay
(longs) or charge (shorts) cash on the ex-date, so P&L is what a real account
would show.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from walkforward.engine.orders import Fill

QTY_EPSILON = 1e-9


@dataclass
class Position:
    """An open position. `quantity` is signed (+ long, - short)."""

    symbol: str
    quantity: float
    avg_price: float
    opened_at: pd.Timestamp
    opened_session: date


@dataclass
class EquityPoint:
    timestamp: pd.Timestamp
    equity: float
    cash: float
    long_value: float
    short_value: float

    @property
    def gross(self) -> float:
        return self.long_value + abs(self.short_value)


@dataclass
class Portfolio:
    """Event-driven account state."""

    cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    last_price: dict[str, float] = field(default_factory=dict)
    fills: list[Fill] = field(default_factory=list)
    equity_curve: list[EquityPoint] = field(default_factory=list)
    realized_pnl: float = 0.0
    costs_paid: float = 0.0  # slippage + commission + borrow fees
    dividends: float = 0.0  # net dividend cash received (negative if short through ex-dates)
    starting_cash: float = 0.0

    def __post_init__(self) -> None:
        if not self.starting_cash:
            self.starting_cash = self.cash

    # ---------------------------------------------------------------- queries
    def quantity(self, symbol: str) -> float:
        pos = self.positions.get(symbol)
        return pos.quantity if pos else 0.0

    def market_value(self, symbol: str) -> float:
        return self.quantity(symbol) * self.last_price.get(symbol, 0.0)

    def long_value(self) -> float:
        return sum(p.quantity * self.last_price[p.symbol] for p in self.positions.values() if p.quantity > 0)

    def short_value(self) -> float:
        return sum(p.quantity * self.last_price[p.symbol] for p in self.positions.values() if p.quantity < 0)

    def equity(self) -> float:
        return self.cash + self.long_value() + self.short_value()

    def gross_exposure(self) -> float:
        return self.long_value() + abs(self.short_value())

    # ---------------------------------------------------------------- events
    def apply_fill(self, fill: Fill, session: date) -> None:
        """Book a fill: cash, position (average cost, open time), realized P&L and costs."""
        qty = fill.signed_quantity
        self.cash -= qty * fill.price + fill.commission
        self.costs_paid += fill.total_cost
        self.last_price.setdefault(fill.symbol, fill.reference_price)
        self.fills.append(fill)
        pos = self.positions.get(fill.symbol)
        if pos is None:
            self.positions[fill.symbol] = Position(fill.symbol, qty, fill.price, fill.timestamp, session)
            return
        old = pos.quantity
        new = old + qty
        if old * qty > 0:  # adding to the position
            pos.avg_price = (pos.avg_price * abs(old) + fill.price * abs(qty)) / abs(new)
            pos.quantity = new
            return
        closed = min(abs(qty), abs(old))
        self.realized_pnl += closed * (fill.price - pos.avg_price) * (1 if old > 0 else -1)
        if abs(new) <= QTY_EPSILON:
            del self.positions[fill.symbol]
        elif old * new < 0:  # flipped through zero: a new position at the fill price
            self.positions[fill.symbol] = Position(fill.symbol, new, fill.price, fill.timestamp, session)
        else:
            pos.quantity = new

    def apply_split(self, symbol: str, ratio: float) -> None:
        """`ratio` new shares per old share: quantity x ratio, cost basis and last price / ratio."""
        if not ratio > 0:
            raise ValueError(f"split ratio must be positive, got {ratio}")
        pos = self.positions.get(symbol)
        if pos is not None:
            pos.quantity *= ratio
            pos.avg_price /= ratio
        if symbol in self.last_price:
            self.last_price[symbol] /= ratio

    def apply_dividend(self, symbol: str, amount: float) -> float:
        """Cash dividend per share on the ex-date: longs receive, shorts pay. Returns the cash moved."""
        cash = self.quantity(symbol) * amount
        self.cash += cash
        self.dividends += cash
        return cash

    def charge(self, amount: float) -> None:
        """A cost not tied to a fill (borrow fee)."""
        if amount < 0:
            raise ValueError("charges must be non-negative")
        self.cash -= amount
        self.costs_paid += amount

    def mark(self, timestamp: pd.Timestamp, prices: dict[str, float]) -> EquityPoint:
        """Update last prices and record an equity point."""
        self.last_price.update(prices)
        long, short = self.long_value(), self.short_value()
        point = EquityPoint(timestamp, self.cash + long + short, self.cash, long, short)
        self.equity_curve.append(point)
        return point

    # ---------------------------------------------------------------- outputs
    def equity_frame(self) -> pd.DataFrame:
        if not self.equity_curve:
            return pd.DataFrame(columns=["equity", "cash", "long_value", "short_value", "gross"])
        return pd.DataFrame(
            {
                "equity": [p.equity for p in self.equity_curve],
                "cash": [p.cash for p in self.equity_curve],
                "long_value": [p.long_value for p in self.equity_curve],
                "short_value": [p.short_value for p in self.equity_curve],
                "gross": [p.gross for p in self.equity_curve],
            },
            index=pd.DatetimeIndex([p.timestamp for p in self.equity_curve], name="timestamp"),
        )

    def fills_frame(self) -> pd.DataFrame:
        cols = [
            "order_id",
            "symbol",
            "side",
            "quantity",
            "price",
            "reference_price",
            "commission",
            "slippage_cost",
            "reason",
        ]
        rows = [
            {
                "timestamp": f.timestamp,
                "order_id": f.order_id,
                "symbol": f.symbol,
                "side": f.side.value,
                "quantity": f.quantity,
                "price": f.price,
                "reference_price": f.reference_price,
                "commission": f.commission,
                "slippage_cost": f.slippage_cost,
                "reason": f.reason.value,
            }
            for f in self.fills
        ]
        if not rows:
            return pd.DataFrame(columns=cols)
        return pd.DataFrame(rows).set_index("timestamp")
