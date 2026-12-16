"""Cash: empty targets, so a sleeve trading it closes everything it holds."""

from __future__ import annotations

from types import SimpleNamespace

from walkforward.strategies.cash import Cash, CashParams


def test_targets_nothing() -> None:
    strategy = Cash(CashParams())
    assert strategy.name == "cash"
    assert strategy.on_bar(SimpleNamespace(positions={"AAPL": 10}), None) == {}  # type: ignore[arg-type]
