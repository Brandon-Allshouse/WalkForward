"""Fills from the sleeves' order databases, with hand-computed slippage."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from walkforward.costs.fills import COLUMNS, load_fills, sleeve_databases
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.live.oms import OrderIntent, OrderManager

T0 = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)  # 10:00 ET: minute 30 of the session
DAY = date(2027, 1, 4)


def manager(state: Path, sleeve: str, broker: SimLiveBroker, at: datetime = T0) -> OrderManager:
    return OrderManager(
        state / sleeve / "oms.sqlite", broker, sleeve=sleeve, strategy_version="v", now=lambda: at
    )


def intent(symbol: str, side: Side, kind: LiveOrderKind, decision: float, **kw) -> OrderIntent:  # type: ignore[no-untyped-def]
    tif, decided = kw.pop("tif", LiveTif.DAY), kw.pop("decided", T0)
    return OrderIntent(DAY, decided, symbol, side, 10, kind, tif, decision, **kw)


def test_slippage_signs_references_and_kinds(tmp_path: Path) -> None:
    broker = SimLiveBroker()
    m = manager(tmp_path, "probe", broker)
    buy = m.submit(intent("SPY", Side.BUY, LiveOrderKind.LIMIT, 100.0, limit_price=100.5))
    sell = m.submit(intent("QQQ", Side.SELL, LiveOrderKind.LIMIT, 200.0, limit_price=199.0))
    stop = m.submit(intent("IWM", Side.SELL, LiveOrderKind.STOP, 51.0, stop_price=50.0))
    auction = m.submit(intent("XLF", Side.BUY, LiveOrderKind.LIMIT, 40.0, limit_price=41.0, tif=LiveTif.OPG))
    broker.fill(buy.client_order_id, 10, 100.05)  # paid 5 bps over the decision price
    broker.fill(sell.client_order_id, 10, 200.10)  # sold 5 bps above it: -5 (a gain)
    broker.fill(stop.client_order_id, 10, 49.9)  # gapped 20 bps through the stop
    broker.fill(auction.client_order_id, 10, 40.0)
    m.sync()
    other = manager(tmp_path, "xs", SimLiveBroker())
    assert set(sleeve_databases(tmp_path)) == {"probe", "xs"}

    f = load_fills(tmp_path).set_index("symbol")
    assert list(load_fills(tmp_path).columns) == COLUMNS
    assert f.loc["SPY", "slippage_bps"] == pytest.approx(5.0)
    assert f.loc["QQQ", "slippage_bps"] == pytest.approx(-5.0)
    assert f.loc["IWM", "reference"] == 50.0
    assert f.loc["IWM", "slippage_bps"] == pytest.approx(20.0)
    assert f.loc["SPY", "notional"] == pytest.approx(1000.5)
    assert f.loc["SPY", "minute_of_session"] == 30
    assert f["marketable"].to_dict() == {"SPY": True, "QQQ": True, "IWM": False, "XLF": False}
    assert (f["sleeve"] == "probe").all()
    assert other.fills() == []


def test_no_databases_or_fills(tmp_path: Path) -> None:
    assert load_fills(tmp_path).empty
    manager(tmp_path, "empty", SimLiveBroker())
    assert list(load_fills(tmp_path).columns) == COLUMNS


def test_since_filters(tmp_path: Path) -> None:
    broker = SimLiveBroker()
    m = manager(tmp_path, "probe", broker)
    o = m.submit(intent("SPY", Side.BUY, LiveOrderKind.LIMIT, 100.0, limit_price=101.0))
    broker.fill(o.client_order_id, 10, 100.0)
    m.sync()
    assert len(load_fills(tmp_path, since=datetime(2027, 1, 1, tzinfo=UTC))) == 1
    assert load_fills(tmp_path, since=datetime(2027, 2, 1, tzinfo=UTC)).empty


def test_an_overnight_move_is_not_a_trading_cost(tmp_path: Path) -> None:
    """Decided at the close at 100, bought at the next open at 101: the market moved, nobody charged 100 bps."""
    broker, opened = SimLiveBroker(), datetime(2027, 1, 5, 14, 30, tzinfo=UTC)
    m = manager(tmp_path, "xs", broker, opened)
    o = m.submit(intent("SPY", Side.BUY, LiveOrderKind.LIMIT, 100.0, limit_price=103.0))
    broker.now = opened
    broker.fill(o.client_order_id, 10, 101.0)
    m.sync()
    [fill] = load_fills(tmp_path).to_dict("records")
    assert fill["slippage_bps"] == pytest.approx(100.0)
    assert fill["overnight"]
    assert not fill["marketable"]
