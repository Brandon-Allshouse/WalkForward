"""Alpaca's rules for fractions of shares."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from walkforward.config import LiveOrderType, load_run_config, load_system_config
from walkforward.live.brokers.base import LiveTif
from walkforward.live.fractions import check_order_type, in_fractions, quantity_text, refusal, under_minimum


@pytest.mark.parametrize(
    ("quantity", "text"),
    [
        (12.3456789, "12.3456789"),  # `:g` wrote 12.3457, more than is held
        (12.3456789019, "12.345678901"),  # down
        (0.00001, "0.00001"),  # `:g` wrote 1e-05
        (1.1, "1.1"),
        (0.5, "0.5"),
        (100.0, "100"),
        (1_234_567.0, "1234567"),  # `:g` wrote 1.23457e+06
        (9e-10, "0"),
        (4e-10, "0"),
        (99.99999999999999, "100"),  # float error: no holding has more than 9 decimals
        (100.00000000000001, "100"),
        (99.999999999, "99.999999999"),  # a holding like this exists: 100 would be more
    ],
)
def test_quantity_text(quantity: float, text: str) -> None:
    assert quantity_text(quantity) == text


@given(st.integers(min_value=1, max_value=999_999))
def test_whole_shares_are_written_as_before(quantity: int) -> None:
    assert quantity_text(quantity) == quantity_text(float(quantity)) == f"{float(quantity):g}"


@given(st.floats(min_value=1e-9, max_value=1e6))
def test_a_quantity_never_grows(quantity: float) -> None:
    text = quantity_text(quantity)
    assert "e" not in text
    assert quantity - 1.001e-9 <= float(text) <= quantity + 0.5e-9


@given(st.integers(min_value=1, max_value=10**14))
def test_never_more_than_a_holding_in_steps_of_a_billionth(billionths: int) -> None:
    assert Decimal(quantity_text(billionths / 1e9)) <= Decimal(billionths).scaleb(-9)


def test_minimum_only_for_fractions_and_known_prices() -> None:
    assert under_minimum(0.001, 0.2)
    assert under_minimum(-0.001, -0.2)
    assert not under_minimum(0.001, 1.0)
    assert not under_minimum(1.0, 0.2)  # a whole share of a cheap stock
    assert not under_minimum(0.5, 0.0)  # the price is missing
    assert not under_minimum(0.99999999999999, 0.2)  # sent as 1
    assert under_minimum(4e-10, 1e-7)


def test_refusal() -> None:
    assert refusal(5.0, 0.1, LiveTif.OPG) is None
    assert refusal(99.99999999999999, 0.001, LiveTif.GTC) is None  # sent as 100
    assert refusal(0.5, 10.0, LiveTif.DAY) is None
    assert "minimum" in (refusal(0.5, 1.0, LiveTif.DAY) or "")
    assert "gtc" in (refusal(0.5, 10.0, LiveTif.GTC) or "")


def test_order_type() -> None:
    check_order_type("a", LiveOrderType.MARKETABLE_LIMIT)
    with pytest.raises(ValueError, match=r"a: order_type limit_on_open doesn't work with fractional shares"):
        check_order_type("a", LiveOrderType.LIMIT_ON_OPEN)


def test_none_of_the_paper_sleeves_trades_fractions() -> None:
    """So the minimum, the leftovers and the order type rule change nothing for them."""
    system = load_system_config()
    assert not system.portfolio.fractional_shares
    assert system.paper.sleeves
    for sleeve in system.paper.sleeves:
        run = load_run_config(sleeve.strategy_config)
        assert not in_fractions(run, run.sleeve_portfolio(system.portfolio, sleeve)), sleeve.name
    run = load_run_config(Path("configs/strategies/weakest_funds.yaml"))
    assert in_fractions(run, run.trading_portfolio(system.portfolio))
