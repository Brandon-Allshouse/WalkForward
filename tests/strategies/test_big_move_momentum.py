"""Big-move-day momentum: the day's move in trailing sigmas, traded from 15:30 into the close."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.big_move_momentum import (
    BigMoveMomentum,
    BigMoveMomentumParams,
    scaled_move,
    session_moves,
)
from walkforward.strategies.intraday_momentum import SIGNAL

NY = "America/New_York"
D = sessions(date(2024, 1, 2), 5)
P = {"vol_sessions": 2, "threshold": 1.0}
# closes 100, 101 (+1%), 99.99 (-1%): sigma for D[3] = std(+1%, -1%) = sqrt(2)% = 1.41421%
SIGMA = 0.01 * np.sqrt(2)


def bars(last_day: float, symbol: str = "SPY", days: list[date] = D) -> pd.DataFrame:
    """Three flat days, then a day opening at 99.99 that is at `last_day` from the 15:00 bar on."""
    flat = [minutes(symbol, d, p) for d, p in zip(days, (100.0, 101.0, 99.99), strict=False)]
    return pd.concat([*flat, minutes(symbol, days[3], lambda i: 99.99 if i < 330 else last_day)])


def run(data: pd.DataFrame, *, short: bool = False, **params: object) -> list[tuple[str, str, str]]:
    p = BigMoveMomentumParams.model_validate({**P, "allow_short": short, **params})
    s = BigMoveMomentum(p, StrategyEnv(calendar=CAL, shorting_enabled=short))
    pcfg = PortfolioConfig(shorting_enabled=short, intraday_flatten_minutes_before_close=1)
    fills = Backtest(s, data, portfolio=pcfg).run().portfolio.fills
    return [(f.timestamp.tz_convert(NY).strftime("%m-%d %H:%M"), f.side.value, f.reason.value) for f in fills]


def test_move_and_sigma_by_hand() -> None:
    b = bars(103.0)
    m = session_moves(b, CAL, 30, 2)
    assert m["sigma"].isna().tolist() == [True, True, True, False]
    assert m.loc[("SPY", D[3]), "sigma"] == pytest.approx(SIGMA)
    assert m.loc[("SPY", D[3]), "move"] == pytest.approx(103 / 99.99 - 1)
    s = scaled_move(b, CAL, 30, 2).to_numpy()[-390:]
    assert np.isnan(s[:359]).all()  # bars ending before 15:30
    assert s[359:] == pytest.approx((103 / 99.99 - 1) / SIGMA)
    # prices after 15:30 don't change the move
    late = b.copy()
    late["close"] = np.where(np.arange(len(late)) >= len(late) - 30, 50.0, late["close"])
    assert scaled_move(late, CAL, 30, 2).iloc[-1] == pytest.approx((103 / 99.99 - 1) / SIGMA)
    # adjusted: factor 0.99 on the earlier days scales the previous close, not the past returns
    adj = b.copy()
    day = pd.DatetimeIndex(b.index.get_level_values("timestamp")).tz_convert(NY).date
    adj[ADJ_FACTOR] = np.where(day == D[3], 1.0, 0.99)
    a = session_moves(adj, CAL, 30, 2)
    assert a.loc[("SPY", D[3]), "move"] == pytest.approx(103 / (99.99 * 0.99) - 1)
    assert a.loc[("SPY", D[3]), "sigma"] == pytest.approx(SIGMA)


def test_signal_is_causal_under_truncation() -> None:
    b = pd.concat([bars(103.0), bars(97.0, "QQQ")]).sort_index()
    full = scaled_move(b, CAL, 30, 2)
    day = 390 * 2
    for cut in (day * 2 + 400, day * 3 + 100, day * 3 + 717, day * 3 + 719, day * 3 + 721, day * 4 - 1):
        pd.testing.assert_series_equal(scaled_move(b.iloc[:cut], CAL, 30, 2), full.iloc[:cut])


def test_trades_only_big_moves_in_their_direction() -> None:
    day = D[3].strftime("%m-%d")
    out = "forced_intraday_close"
    assert run(bars(103.0)) == [(f"{day} 15:30", "buy", "strategy"), (f"{day} 15:59", "sell", out)]
    assert run(bars(101.0)) == []  # +1.0% < 1.41%: inside a sigma
    assert run(bars(101.0), threshold=0.5) != []
    assert run(bars(97.0)) == []  # down, long only
    down = [(f"{day} 15:30", "sell", "strategy"), (f"{day} 15:59", "buy", out)]
    assert run(bars(97.0), short=True) == down
    assert run(bars(99.0), short=True) == []


def test_half_day_measures_to_1230() -> None:
    days = [*sessions(date(2024, 6, 28), 3), date(2024, 7, 3)]  # July 3 closes at 13:00
    b = pd.concat(
        [
            *(minutes("SPY", d, p) for d, p in zip(days, (100.0, 101.0, 99.99), strict=False)),
            minutes("SPY", days[3], lambda i: 103.0 if i < 180 else 60.0),
        ]
    )
    m = session_moves(b, CAL, 30, 2)
    assert m.loc[("SPY", days[3]), "move"] == pytest.approx(103 / 99.99 - 1)
    assert [f[0] for f in run(b)] == ["07-03 12:30", "07-03 12:59"]


def test_flat_history_and_daily_bars() -> None:
    flat = pd.concat([minutes("SPY", d, 100.0) for d in D[:3]] + [minutes("SPY", D[3], 105.0)])
    assert scaled_move(flat, CAL, 30, 2).isna().all()  # sigma 0: no signal, not infinity
    s = BigMoveMomentum(BigMoveMomentumParams(), StrategyEnv())
    with pytest.raises(ValueError, match="intraday"):
        s.prepare(daily("SPY", D, [1.0] * 5))
    out = BigMoveMomentum(BigMoveMomentumParams(vol_sessions=2)).prepare(bars(103.0))
    assert list(out.columns) == [SIGNAL]
