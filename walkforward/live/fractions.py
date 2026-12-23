"""Alpaca's rules for fractions of shares (docs.alpaca.markets/docs/fractional-trading, read 2026-12-23).

From $1, up to 9 decimals (more are cut off), and only orders for the day: no auction and no
good-till-cancelled orders. On order types the pages contradict each other: the guide lists market, limit,
stop and stop-limit orders, the reference (docs.alpaca.markets/reference/postorder) only market orders.
Whole shares are not affected by anything here.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

from walkforward.config import LiveOrderType, PortfolioConfig, RunConfig
from walkforward.live.brokers.base import LiveTif

MIN_DOLLARS = 1.0  # Alpaca's minimum for a fraction
STEP = Decimal("1e-9")
FLOAT_ERROR = STEP / 2  # nearer to a whole number than this: no holding is, as it has at most 9 decimals


def _whole(quantity: float) -> Decimal | None:
    """The whole number of shares that a quantity is but for a float error, or None."""
    exact = Decimal(repr(float(quantity)))
    near = exact.to_integral_value()
    return near if near and abs(exact - near) < FLOAT_ERROR else None


def quantity_text(quantity: float) -> str:
    """Shares as Alpaca reads them: at most 9 decimals, rounded down (never more than held), no exponent."""
    if (whole := _whole(quantity)) is not None:
        return f"{whole:f}"
    text = f"{Decimal(repr(float(quantity))).quantize(STEP, rounding=ROUND_DOWN):f}"
    return text.rstrip("0").rstrip(".")


def in_fractions(run: RunConfig, portfolio: PortfolioConfig) -> bool:
    """May this sleeve order fractions? By the portfolio's setting, or the strategy's own."""
    return portfolio.fractional_shares or bool(run.params.get("fractional"))


def check_order_type(sleeve: str, order_type: LiveOrderType) -> None:
    """For a sleeve that trades fractions: refuse at the start what Alpaca would refuse at every order."""
    if order_type is not LiveOrderType.MARKETABLE_LIMIT:
        raise ValueError(
            f"{sleeve}: order_type {order_type.value} doesn't work with fractional shares, Alpaca takes only "
            f"orders for the day for them. Set {LiveOrderType.MARKETABLE_LIMIT.value}, or whole shares"
        )


def under_minimum(quantity: float, value: float) -> bool:
    """A fraction worth less than Alpaca's minimum. A value of 0 is an unknown price, not a small one."""
    return bool(quantity) and _whole(quantity) is None and 0 < abs(value) < MIN_DOLLARS


def refusal(quantity: float, price: float, tif: LiveTif) -> str | None:
    """Why Alpaca would refuse an order for this many shares; None if it wouldn't."""
    if _whole(quantity) is not None:
        return None
    if tif is not LiveTif.DAY:
        return f"a fraction of a share can't be a {tif.value} order, only one for the day"
    if under_minimum(quantity, quantity * price):
        return f"worth ${quantity * price:.4f}, under Alpaca's minimum of ${MIN_DOLLARS:g}"
    return None
