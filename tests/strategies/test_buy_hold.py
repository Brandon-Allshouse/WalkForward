"""Tests for the buy & hold benchmark."""

from __future__ import annotations

from datetime import date

import pandas as pd

from tests.engine.conftest import daily, sessions
from walkforward.engine.backtest import Backtest
from walkforward.strategies.buy_hold import BuyAndHold


def test_fully_invested_and_dividends_reinvested() -> None:
    days = sessions(date(2024, 1, 2), 6)
    bars = daily("SPY", days, [100.0] * 6)
    actions = pd.DataFrame(
        [
            {
                "id": "1",
                "symbol": "SPY",
                "ex_date": days[3],
                "kind": "dividend",
                "ratio": 1.0,
                "amount": 2.0,
                "detail": "",
            }
        ]
    )
    r = Backtest(BuyAndHold("SPY"), bars, actions=actions).run()
    first, *rest = r.portfolio.fills
    assert first.quantity == 999
    assert r.portfolio.dividends == 1998.0
    # $60.04 left after 999 x $100.04, plus the $1,998 dividend = $2,058.04: 20 more shares at $100.04.
    assert sum(f.quantity for f in rest) == 20
    assert BuyAndHold().symbol == "SPY"
    assert BuyAndHold.benchmark
