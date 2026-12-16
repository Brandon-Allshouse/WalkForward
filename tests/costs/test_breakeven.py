"""Re-pricing model predictions at other costs (hand-computed)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from walkforward.costs.breakeven import BPS, CostPoint, breakeven, reprice
from walkforward.models.registry import TradeRules

LABEL_COST = 8 * BPS  # the dataset's labels are net of 8 bps round trip
D1, D2 = date(2027, 1, 4), date(2027, 1, 5)


def frame() -> pd.DataFrame:
    """Predictions and labels net of 8 bps; gross: A +12 bps, B +5 bps on day 1; A +3 bps on day 2."""
    ts1 = pd.Timestamp("2027-01-04 15:00", tz="UTC")
    ts2 = pd.Timestamp("2027-01-05 15:00", tz="UTC")
    idx = pd.MultiIndex.from_tuples([(ts1, "A"), (ts1, "B"), (ts2, "A")], names=["timestamp", "symbol"])
    gross = pd.Series([12.0, 5.0, 3.0], index=idx) * BPS
    return pd.DataFrame(
        {
            "pred": gross - LABEL_COST,
            "label": gross - LABEL_COST,
            "label_end": ts1 + pd.Timedelta(minutes=15),
        },
        index=idx,
    )


RULES = TradeRules(edge_cost_multiple=2.0, max_positions=10, weight=0.1)


def test_reprice_flat_costs() -> None:
    # at 2 bps: trade if gross edge > 2 x 2 = 4 bps -> A (12) and B (5) on day 1; day 2's A (3) is too small
    p = reprice(frame(), RULES, LABEL_COST, 2 * BPS, [D1, D2], 252, "2 bps")
    assert p.trades == 2
    assert p.avg_trade_bps == pytest.approx(((12 - 2) + (5 - 2)) / 2)
    assert p.total_return == pytest.approx(0.1 * (10 + 3) * BPS)
    # at 8 bps (the labels' own cost): only A on day 1 (12 > 16? no) -> nothing
    assert reprice(frame(), RULES, LABEL_COST, LABEL_COST, [D1, D2], 252, "8 bps").trades == 0


def test_reprice_per_symbol_costs() -> None:
    # A costs 1 bp, B 10 bps (unknown symbols would keep the label cost)
    p = reprice(frame(), RULES, LABEL_COST, {"A": 1 * BPS, "B": 10 * BPS}, [D1, D2], 252, "calibrated")
    assert p.trades == 2  # A day 1 (12 > 2) and A day 2 (3 > 2); B (5 < 20) skipped
    assert p.avg_trade_bps == pytest.approx(((12 - 1) + (3 - 1)) / 2)


def test_breakeven_points_and_lines() -> None:
    points = breakeven(frame(), RULES, LABEL_COST, [1, 8], [D1, D2], 252, {"A": 1 * BPS})
    assert [p.label for p in points] == ["1 bps", "8 bps", "calibrated"]
    assert points[1].trades == 0
    assert points[1].avg_trade_bps == 0.0
    assert "trades" in points[0].line()
    assert len(breakeven(frame(), RULES, LABEL_COST, [2], [D1, D2], 252)) == 1
    assert isinstance(points[0], CostPoint)
