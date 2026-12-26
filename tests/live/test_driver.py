"""Strategy driver: same decisions as the backtest, state persistence, order translation."""

from __future__ import annotations

import pickle
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from tests.live.conftest import CAL, daily_frame
from walkforward.config import LiveOrderType, PortfolioConfig, RunConfig, SleeveConfig
from walkforward.data.bars import Feed
from walkforward.engine.backtest import Backtest
from walkforward.engine.orders import ExitReason, Order, OrderType, Side, TimeInForce
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderState
from walkforward.live.driver import AccountView, StrategyDriver, round_price, strategy_version, to_intent
from walkforward.live.oms import StoredOrder
from walkforward.strategies.base import Context, Strategy, StrategyEnv
from walkforward.strategies.buy_hold import BuyAndHold, BuyAndHoldParams
from walkforward.strategies.registry import build_strategy

DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))
FLAT = AccountView(10_000, 10_000, {}, [])


def stored(symbol: str, kind: LiveOrderKind, reason: str = "strategy") -> StoredOrder:
    return StoredOrder(
        f"wf-{symbol}", "s", "v", DAYS[0], datetime(2027, 1, 4, tzinfo=UTC), symbol, Side.SELL, 5, kind,
        LiveTif.DAY, 9.0 if kind is LiveOrderKind.LIMIT else None, 8.0 if kind is LiveOrderKind.STOP else None,
        10.0, reason, OrderState.ACCEPTED, "b", 0.0, None, "",
    )  # fmt: skip


class Recorder(Strategy):
    """Remembers what it saw; cancels every order; sends one limit order."""

    name = "recorder"
    horizon = "swing"

    def __init__(self) -> None:
        self.seen: list[tuple[pd.Timestamp, int, dict[str, float]]] = []
        self.count = 0

    def on_bar(self, ctx: Context, data) -> list[Order]:  # type: ignore[no-untyped-def]
        self.count += 1
        self.seen.append((ctx.timestamp, len(ctx.open_orders), dict(ctx.positions)))
        ctx.cancel_all()
        ctx.cancel(999)  # unknown ids are ignored
        return [Order("A", Side.BUY, 1, OrderType.LIMIT, limit_price=9.5)]


def test_version_is_name_and_hash() -> None:
    run = RunConfig.model_validate({"name": "x", "strategy": "buy_hold", "start": date(2020, 1, 1)})
    v = strategy_version(run)
    assert v.startswith("x@")
    assert len(v) == 14
    assert v != strategy_version(run.model_copy(update={"params": {"weight": 0.5}}))


def test_targets_match_the_backtest_sizing() -> None:
    bars = daily_frame({"A": [10.0, 10.0, 11.0, 12.0, 12.0]}, DAYS)
    pcfg = PortfolioConfig(max_position_fraction=1.0, starting_cash=10_000)
    strategy = BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.5), StrategyEnv(symbols=("A",)))
    driver = StrategyDriver(strategy, CAL, pcfg)
    steps = list(driver.steps(bars, None, lambda: FLAT))
    assert len(steps) == 5
    first = steps[0]
    assert [(o.symbol, o.side, o.quantity) for o in first.orders] == [("A", Side.BUY, 500)]
    assert first.prices == {"A": 10.0}
    assert list(first.snapshot.columns[:2]) == ["timestamp", "open"]
    # The backtest's first order has the same size (shared sizing code).
    bt = Backtest(
        BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.5)), bars, calendar=CAL, portfolio=pcfg
    ).run()
    assert bt.orders[0].quantity == 500
    # Steps after a timestamp only; targets cancel working strategy orders but not forced exits.
    acct = AccountView(
        10_000,
        10_000,
        {"A": 500},
        [stored("A", LiveOrderKind.LIMIT), stored("B", LiveOrderKind.LIMIT, "forced_intraday_close")],
    )
    later = list(driver.steps(bars, steps[-2].timestamp, lambda: acct))
    assert len(later) == 1
    assert later[0].cancels == ["wf-A"]


def test_order_lists_cancels_and_state(tmp_path: Path) -> None:
    bars = daily_frame({"A": [10.0, 10.0, 10.0]}, DAYS[:3])
    path = tmp_path / "state.pkl"
    acct = AccountView(
        10_000, 10_000, {"A": 3, "Z": 0}, [stored("A", LiveOrderKind.STOP), stored("B", LiveOrderKind.LIMIT)]
    )
    rec = Recorder()
    driver = StrategyDriver(rec, CAL, PortfolioConfig(), path)
    steps = list(driver.steps(bars, None, lambda: acct))
    assert not path.exists()  # the runner saves it, once the step's orders are stored
    driver.save_state(steps[-1].timestamp)
    assert rec.seen[0][1] == 2
    assert rec.seen[0][2] == {"A": 3}  # zero positions are dropped
    assert steps[0].cancels == ["wf-A", "wf-B"]
    assert steps[0].orders[0].limit_price == 9.5
    assert path.exists()
    # A new driver restores the saved state into a fresh strategy.
    fresh = Recorder()
    assert StrategyDriver(fresh, CAL, PortfolioConfig(), path).decided == steps[-1].timestamp
    assert fresh.count == 3
    assert set(vars(fresh)) == {"seen", "count"}  # the time is the driver's, not the strategy's
    path.write_bytes(pickle.dumps({"count": 7}))  # a file from before the time was kept
    assert StrategyDriver(fresh, CAL, PortfolioConfig(), path).decided is None
    assert fresh.count == 7
    assert (
        list(StrategyDriver(Recorder(), CAL, PortfolioConfig()).steps(bars.iloc[:0], None, lambda: acct))
        == []
    )


def sleeve(order_type: LiveOrderType) -> SleeveConfig:
    return SleeveConfig(
        name="s", strategy_config=Path("x.yaml"), feed=Feed.SIP, start=DAYS[0], order_type=order_type,
        limit_offset_bps=100,
    )  # fmt: skip


def test_to_intent_translation() -> None:
    at = datetime(2027, 1, 4, 21, tzinfo=UTC)
    loo = to_intent(Order("A", Side.BUY, 10), sleeve(LiveOrderType.LIMIT_ON_OPEN), DAYS[0], at, 50.0)
    assert (loo.kind, loo.tif, loo.limit_price, loo.decision_price) == (
        LiveOrderKind.LIMIT,
        LiveTif.OPG,
        50.5,
        50.0,
    )
    sell = to_intent(Order("A", Side.SELL, 10), sleeve(LiveOrderType.MARKETABLE_LIMIT), DAYS[0], at, 50.0)
    assert (sell.tif, sell.limit_price) == (LiveTif.DAY, 49.5)
    lim = to_intent(
        Order("A", Side.BUY, 1, OrderType.LIMIT, limit_price=49.0),
        sleeve(LiveOrderType.MARKETABLE_LIMIT),
        DAYS[0],
        at,
        50.0,
    )
    assert (lim.kind, lim.limit_price) == (LiveOrderKind.LIMIT, 49.0)
    stop = to_intent(
        Order("A", Side.SELL, 1, OrderType.STOP, stop_price=45.0, tif=TimeInForce.GTC, reason=ExitReason.FORCED_HOLDING_LIMIT),
        sleeve(LiveOrderType.MARKETABLE_LIMIT), DAYS[0], at, 50.0,
    )  # fmt: skip
    assert (stop.kind, stop.tif, stop.stop_price, stop.reason) == (
        LiveOrderKind.STOP,
        LiveTif.GTC,
        45.0,
        "forced_holding_limit",
    )


@pytest.mark.parametrize(
    ("price", "side", "expected"),
    [
        (10.001, Side.BUY, 10.01),
        (10.009, Side.SELL, 10.0),
        (10.0, Side.BUY, 10.0),
        (0.12345, Side.BUY, 0.1235),
    ],
)
def test_round_price(price: float, side: Side, expected: float) -> None:
    assert round_price(price, side) == pytest.approx(expected)


GATE = {"signal": "trend", "window": 2, "threshold": -1.0}  # always on


def gated(listed: list[str], n_long: int, hold: int = 1, window: int = 2) -> Any:
    universe = pd.DataFrame({"effective_date": [DAYS[0]] * len(listed), "symbol": listed})
    universe["rank"] = range(1, len(listed) + 1)
    return build_strategy(
        "gated_xs_reversal",
        {"lookback_sessions": 1, "n_long": n_long, "hold_sessions": hold, "gross": 0.4, "min_price": 1.0,
         "regime": {**GATE, "window": window}},
        StrategyEnv(calendar=CAL, universe=universe, exclusion_days=0),
    )  # fmt: skip


@pytest.mark.parametrize(
    ("listed", "n_long", "hold", "orders"),
    [
        # the last session's returns: B -20%, A -10%, C -5%; 40% of 10,000 in the worst `n_long`
        (["A", "B", "C"], 1, 1, {"B": 50}),  # nothing changed: 4,000 / 80
        (["A", "C"], 1, 1, {"A": 44}),  # B left the universe, config unchanged: 4,000 / 90
        (["A", "B", "C"], 2, 1, {"A": 22, "B": 25}),  # edited: 2,000 each
        (["A", "B", "C"], 2, 2, None),  # the last rebalance is remembered: one session ago, two to hold
    ],
)
def test_a_gated_strategy_goes_on_with_todays_settings(
    tmp_path: Path, listed: list[str], n_long: int, hold: int, orders: dict[str, int] | None
) -> None:
    path = tmp_path / "state.pkl"
    before = gated(["A", "B", "C"], 1)
    before.inner.last_rebalance = DAYS[2]
    before.sessions_on = 5
    StrategyDriver(before, CAL, PortfolioConfig(), path).save_state(pd.Timestamp("2027-01-06", tz="UTC"))

    after = gated(listed, n_long, hold, window=3)
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    driver = StrategyDriver(after, CAL, pcfg, path)
    assert after.inner.last_rebalance == DAYS[2]
    assert after.sessions_on == 5
    assert after.gate.window == 3
    assert after.inner.env is after.env
    flat = [100.0, 100.0, 100.0]
    bars = daily_frame(
        {"A": [*flat, 90.0], "B": [*flat, 80.0], "C": [*flat, 95.0], "SPY": [*flat, 100.0]}, DAYS[:4]
    )
    stamps = bars.index.get_level_values("timestamp").unique().sort_values()
    [step] = driver.steps(bars, stamps[-2], lambda: FLAT)
    assert {o.symbol: o.quantity for o in step.orders} == (orders or {})


@pytest.mark.parametrize(
    ("key", "old", "new", "settings", "remembered"),
    [
        ("month_end_switch", {}, {"sessions_left": 2}, "windows", ("choices", {DAYS[0]: True})),
        ("xs_reversal_residual", {"basis": "sector"}, {}, "sector_of", ("last_rebalance", DAYS[0])),
    ],
)
def test_what_an_edit_changes_is_not_restored(  # type: ignore[no-untyped-def]
    tmp_path: Path, key: str, old, new, settings: str, remembered
) -> None:
    path = tmp_path / "state.pkl"
    before, after = build_strategy(key, old), build_strategy(key, new)
    vars(before)[settings] = {"old": 1}
    vars(before)[remembered[0]] = remembered[1]
    StrategyDriver(before, CAL, PortfolioConfig(), path).save_state(pd.Timestamp("2027-01-04", tz="UTC"))
    StrategyDriver(after, CAL, PortfolioConfig(), path)
    assert vars(after)[settings] == {}
    assert vars(after)[remembered[0]] == remembered[1]


def test_an_inner_strategy_of_another_kind_is_not_restored(tmp_path: Path) -> None:
    path = tmp_path / "state.pkl"
    path.write_bytes(pickle.dumps({"inner": Recorder(), "sessions_on": 2}))
    after = gated(["A"], 1)
    StrategyDriver(after, CAL, PortfolioConfig(), path)
    assert after.sessions_on == 2
    assert after.inner.last_rebalance is None
    assert not hasattr(after.inner, "seen")
