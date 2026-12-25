"""Everything falls together: signals, days and fills by hand from made-up closes."""

from __future__ import annotations

from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes
from tests.strategies.conftest import assert_causal
from walkforward.config import PortfolioConfig, load_yaml
from walkforward.data.bars import Timeframe, session_dates
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.calendar_window import REPO_ROOT
from walkforward.strategies.joint_fall import FALL, JointFall, JointFallParams, scaled_day_return

NY = "America/New_York"
FUNDS = ("SPY", "TLT", "GLD")
DAYS = CAL.sessions(date(2024, 1, 2), date(2024, 1, 11))  # eight sessions
# -1% and +1% in turn, up on the last day: the last three daily returns have a deviation of about 1.15%.
CALM = [100.0, 99.0, 99.99, 98.9901, 99.980001]
FULL = PortfolioConfig(max_position_fraction=0.34)


def make(trigger: Literal["joint", "mixed"] = "joint") -> JointFall:
    p = JointFallParams(trigger=trigger, vol_sessions=3, weight=0.33, fill_minutes_before_close=15)
    return JointFall(p, StrategyEnv(calendar=CAL, bar=Timeframe.MIN15.length))


def frame(**after: list[float]) -> pd.DataFrame:
    """Quarter-hour bars, one price a session: CALM, then each fund's own closes."""
    parts = [
        minutes(s, d, px, Timeframe.MIN15) for s in FUNDS for d, px in zip(DAYS, CALM + after[s], strict=True)
    ]
    return pd.concat(parts).sort_index()


def run(bars: pd.DataFrame, trigger: Literal["joint", "mixed"] = "joint") -> BacktestResult:
    return Backtest(make(trigger), bars, calendar=CAL, portfolio=FULL).run()


def fills(result: BacktestResult) -> list[tuple[str, str, str]]:
    return [
        (f.timestamp.tz_convert(NY).strftime("%m-%d %H:%M"), f.side.value, f.symbol)
        for f in result.portfolio.fills
    ]


def trades(entry: str, exit_: str) -> list[tuple[str, str, str]]:
    return [(entry, "buy", s) for s in sorted(FUNDS)] + [(exit_, "sell", s) for s in sorted(FUNDS)]


def ordered(result: BacktestResult) -> list[tuple[str, str, str]]:
    return sorted(fills(result))


FELL = {s: [97.0, 97.0, 97.0] for s in FUNDS}  # all three fall 3% on Jan 9, then stand still
TLT_ROSE = FELL | {"TLT": [101.0, 101.0, 101.0]}


def test_scaled_return_by_hand() -> None:
    got = scaled_day_return(frame(**FELL), 3)
    day = np.asarray(session_dates(pd.DatetimeIndex(got.index.get_level_values("timestamp"))))
    spy = got.index.get_level_values("symbol") == "SPY"
    # returns before Jan 9: -1%, +1%, -1%, +1%; the last three: mean 1/3 %, deviation sqrt(4/3) %
    want = (97.0 / 99.980001 - 1) / (0.01 * np.sqrt(4 / 3))
    assert got[spy & (day == date(2024, 1, 9))].to_numpy() == pytest.approx(want)
    # Jan 5 is the fourth session: only two returns lie before it
    assert got[day <= date(2024, 1, 5)].isna().all()


def test_a_dividend_is_not_a_fall() -> None:
    bars = frame(**FELL)
    day = np.asarray(session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))
    # the whole fall is a payout going ex on Jan 9
    bars[ADJ_FACTOR] = np.where(day < date(2024, 1, 9), 97.0 / 99.980001, 1.0)
    got = scaled_day_return(bars, 3)
    assert got[day == date(2024, 1, 9)].to_numpy() == pytest.approx(0.0, abs=1e-9)


def test_signal_is_causal() -> None:
    assert_causal(make, frame(**FELL), [0, 26, 51, 100, 130, 131, 155, 156, -1])


def test_signal_is_causal_within_the_day() -> None:
    """With one price a session, "now" and "today's last close" are the same; here every bar has its own."""
    bars = frame(**FELL)
    prices = ["open", "high", "low", "close", "vwap"]
    step = 1 + 0.001 * np.sin(np.arange(len(bars)))
    bars[prices] = bars[prices].mul(step, axis=0)
    assert_causal(make, bars, [0, 26, 51, 100, 130, 137, 154, 155, 156, 170, -1])


def test_buys_all_near_the_close_and_sells_near_the_next() -> None:
    result = run(frame(**FELL))
    assert ordered(result) == trades("01-09 15:45", "01-10 15:45")
    assert result.rejections == []


@pytest.mark.parametrize(
    ("first", "entry", "exit_"),
    [
        (date(2024, 11, 21), "11-29 12:57", "12-02 15:57"),  # the fall is on the half day after Thanksgiving
        (date(2024, 11, 20), "11-27 15:57", "11-29 12:57"),  # the sale is
    ],
)
def test_minute_bars_trade_three_minutes_before_the_close_also_on_a_half_day(
    first: date, entry: str, exit_: str
) -> None:
    """As in the committed config: the bar that ends at 15:57 (13:00 close: 12:57) decides, the next fills."""
    days = CAL.sessions(first, date(2024, 12, 3))[:8]
    closes = CALM + FELL["SPY"]
    bars = pd.concat(
        [minutes(s, d, px, Timeframe.MIN1) for s in FUNDS for d, px in zip(days, closes, strict=True)]
    ).sort_index()
    p = JointFallParams(vol_sessions=3, weight=0.33, fill_minutes_before_close=3)
    strategy = JointFall(p, StrategyEnv(calendar=CAL, bar=Timeframe.MIN1.length))
    assert ordered(Backtest(strategy, bars, calendar=CAL, portfolio=FULL).run()) == trades(entry, exit_)


def test_a_second_joint_fall_keeps_the_funds() -> None:
    twice = {s: [97.0, 94.0, 94.0] for s in FUNDS}
    assert ordered(run(frame(**twice))) == trades("01-09 15:45", "01-11 15:45")


def test_mixed_days_are_the_complement() -> None:
    assert fills(run(frame(**TLT_ROSE))) == []
    assert ordered(run(frame(**TLT_ROSE), "mixed")) == trades("01-09 15:45", "01-10 15:45")
    assert fills(run(frame(**FELL), "mixed")) == []
    # the first fund has to fall
    assert fills(run(frame(**(FELL | {"SPY": [101.0, 101.0, 101.0]})), "mixed")) == []


def test_waits_for_a_bar_of_every_fund() -> None:
    bars = frame(**FELL)
    ts, symbol = bars.index.get_level_values("timestamp"), bars.index.get_level_values("symbol")
    gap = (ts == pd.Timestamp("2024-01-10 15:30", tz=NY)) & (symbol == "GLD")
    # Jan 10: decided one bar later, on the session's last bar, so the sale fills at the next open
    assert ordered(run(bars[~gap])) == trades("01-09 15:45", "01-11 09:30")


def test_truncation_never_changes_earlier_fills() -> None:
    bars = frame(**FELL)
    day = np.asarray(session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))
    ref = [(f.timestamp, f.symbol, f.side, f.quantity) for f in run(bars).portfolio.fills]
    for cut in DAYS[4:]:
        part = run(bars[day <= cut]).portfolio.fills
        end = CAL.open_close(cut)[1]
        assert [(f.timestamp, f.symbol, f.side, f.quantity) for f in part] == [r for r in ref if r[0] < end]


def test_unknown_values_and_limits() -> None:
    s = make()
    assert s.signal([-0.5, -0.5, -0.5])
    assert not s.signal([-0.5, -0.5, -0.49])
    assert not s.signal([-2.0, float("nan"), -2.0])
    assert not make("mixed").signal([-2.0, float("nan"), 1.0])
    assert s.required_symbols() == list(FUNDS)
    with pytest.raises(ValueError, match="two different"):
        JointFallParams(symbols=("SPY", "SPY"))
    with pytest.raises(ValueError, match="intraday"):
        JointFall(JointFallParams()).prepare(daily("SPY", DAYS[:3], [1.0, 1.0, 1.0]))
    assert list(make().prepare(frame(**FELL).iloc[:0]).columns) == [FALL]


def test_the_committed_configs() -> None:
    folder = REPO_ROOT / "configs/strategies/joint_fall"
    raw = {n: load_yaml(folder / f"{n}.yaml") for n in ("joint_fall", "joint_fall_2x", "joint_fall_mixed")}
    params = {n: JointFallParams.model_validate(r["params"]) for n, r in raw.items()}
    assert params["joint_fall"] == params["joint_fall_2x"]
    assert params["joint_fall_mixed"] == params["joint_fall"].model_copy(update={"trigger": "mixed"})
    assert raw["joint_fall_2x"]["costs"] == {"multiplier": 2.0}
    assert all("costs" not in raw[n] for n in ("joint_fall", "joint_fall_mixed"))  # the defaults
