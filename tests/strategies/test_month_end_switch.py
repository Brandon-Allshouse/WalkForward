"""Month-end switch: dates by hand from the NYSE calendar, returns by hand from made-up closes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes
from tests.strategies.conftest import assert_causal
from walkforward.config import PortfolioConfig, load_yaml
from walkforward.data.bars import Timeframe, session_dates
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.engine.orders import ExitReason
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.calendar_window import REPO_ROOT
from walkforward.strategies.month_end_switch import (
    MONTH_RETURN,
    MonthEndSwitch,
    MonthEndSwitchParams,
    month_sessions,
    month_to_date,
    switch_window,
)

NY = "America/New_York"
# Quarter-hour bars keep the tests fast; the exit then fills at the open of the last quarter hour.
P = MonthEndSwitchParams(weight=1.0, fill_minutes_before_close=15)
FULL = PortfolioConfig(max_position_fraction=1.0, net_pending_sells=True)
JAN = (date(2023, 12, 29), date(2024, 2, 2))
Price = Callable[[date], float]


def make() -> MonthEndSwitch:
    return MonthEndSwitch(P, StrategyEnv(calendar=CAL, bar=Timeframe.MIN15.length))


def ny(t: pd.Timestamp) -> str:
    return t.tz_convert(NY).strftime("%Y-%m-%d %H:%M")


def day_of(bars: pd.DataFrame) -> np.ndarray:
    return np.asarray(session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))


def flat(_: date) -> float:
    return 100.0


def bars(span: tuple[date, date], spy: Price, tlt: Price) -> pd.DataFrame:
    """Quarter-hour bars with one price per session and fund."""
    days = CAL.sessions(*span)
    parts = [minutes(s, d, f(d), Timeframe.MIN15) for s, f in (("SPY", spy), ("TLT", tlt)) for d in days]
    return pd.concat(parts).sort_index()


def spy_up(d: date) -> float:
    return 100.0 if d < date(2024, 1, 2) else 101.0


def run(frame: pd.DataFrame, portfolio: PortfolioConfig = FULL) -> BacktestResult:
    return Backtest(make(), frame, calendar=CAL, portfolio=portfolio).run()


def fills(result: BacktestResult) -> list[tuple[str, str, str]]:
    """The strategy's own fills (without the holding limit's sales and the purchases that follow them)."""
    out, forced = [], None
    for f in result.portfolio.fills:
        if f.reason is not ExitReason.STRATEGY:
            forced = f.symbol
        elif forced == f.symbol:
            forced = None
        else:
            out.append((ny(f.timestamp), f.side.value, f.symbol))
    return out


IN_JANUARY = [
    ("2024-01-26 09:30", "sell", "SPY"),
    ("2024-01-26 09:30", "buy", "TLT"),
    ("2024-01-31 15:45", "sell", "TLT"),
    ("2024-01-31 15:45", "buy", "SPY"),
]


# ---------------------------------------------------------------- dates
def test_windows_by_hand() -> None:
    # Jan 2024 ends Fri 26, Mon 29, Tue 30, Wed 31: the close of Thu 25 leaves four sessions.
    w = switch_window(CAL, date(2024, 1, 9), P)
    assert (w.decision, ny(w.entry), ny(w.exit)) == (
        date(2024, 1, 25), "2024-01-26 09:30", "2024-01-31 15:45",
    )  # fmt: skip
    # Nov 2024 ends Mon 25, Tue 26, Wed 27, Fri 29 (closes at 13:00; Thanksgiving is the 28th).
    w = switch_window(CAL, date(2024, 11, 29), P)
    assert (w.decision, ny(w.entry), ny(w.exit)) == (
        date(2024, 11, 22), "2024-11-25 09:30", "2024-11-29 12:45",
    )  # fmt: skip
    # Dec 2026: the deciding session is a half-day itself, Thu 24. The month has its own year's end.
    w = switch_window(CAL, date(2026, 12, 1), MonthEndSwitchParams())
    assert (w.decision, ny(w.entry), ny(w.exit)) == (
        date(2026, 12, 24), "2026-12-28 09:30", "2026-12-31 15:59",
    )  # fmt: skip
    assert month_sessions(CAL, date(2024, 2, 29))[-1] == date(2024, 2, 29)


# ---------------------------------------------------------------- signal
def test_month_to_date_by_hand_with_a_dividend() -> None:
    # SPY closed December at 100; a $2 dividend goes ex on Jan 3, so earlier closes count as 98%.
    frame = bars((date(2023, 12, 28), date(2024, 1, 4)), spy_up, flat)
    day, spy = day_of(frame), frame.index.get_level_values("symbol") == "SPY"
    frame[ADJ_FACTOR] = np.where(spy & (day < date(2024, 1, 3)), 0.98, 1.0)
    got = month_to_date(frame, CAL)
    assert got[spy & (day == date(2024, 1, 2))].to_numpy() == pytest.approx(0.01)
    assert got[spy & (day == date(2024, 1, 3))].to_numpy() == pytest.approx(101 / 98 - 1)
    assert got[~spy & (day == date(2024, 1, 3))].to_numpy() == pytest.approx(0.0)
    assert got[day == date(2023, 12, 29)].isna().all()  # November's last close is not loaded


def test_signal_is_causal() -> None:
    frame = bars(JAN, lambda d: 100.0 + d.day / 7, lambda d: 90.0 + d.day % 5)
    assert_causal(make, frame, [0, 25, 26, 27, 200, 480, 500, -1])


# ---------------------------------------------------------------- trades
def test_switches_when_spy_won_the_month() -> None:
    result = run(bars(JAN, spy_up, flat))
    assert fills(result) == [("2023-12-29 09:45", "buy", "SPY"), *IN_JANUARY]
    first = result.portfolio.fills[0]
    assert first.quantity == 999  # 100% of $100k at 100.04 (4 bps of costs)
    assert result.rejections == []


def test_equity_of_the_switch_by_hand() -> None:
    """TLT rises 10% inside the window and SPY falls 50%: only TLT's return is earned."""

    def spy(d: date) -> float:
        return spy_up(d) if d < date(2024, 1, 29) else 50.5

    result = run(bars(JAN, spy, lambda d: 100.0 if d < date(2024, 1, 30) else 110.0))
    equity = result.equity["equity"]
    day = session_dates(pd.DatetimeIndex(equity.index))
    before, after = equity[day == date(2024, 1, 25)].iloc[-1], equity[day == date(2024, 2, 1)].iloc[-1]
    assert after / before == pytest.approx(1.10, abs=0.005)  # less four trades' costs


def test_a_tie_switches_and_a_loser_does_not() -> None:
    assert fills(run(bars(JAN, flat, flat)))[1:] == IN_JANUARY
    assert fills(run(bars(JAN, flat, spy_up)))[1:] == []


def test_only_returns_up_to_the_deciding_close_count() -> None:
    def late(d: date) -> float:
        return 100.0 if d < date(2024, 1, 26) else 120.0

    # SPY is ahead at the close of the 25th; TLT's jump on the 26th comes too late to matter.
    assert fills(run(bars(JAN, spy_up, late)))[1:] == IN_JANUARY


def test_each_month_starts_from_the_previous_months_last_close() -> None:
    # SPY wins January and gives a little back in February: a loser then, though still ahead of December.
    def spy(d: date) -> float:
        return spy_up(d) if d < date(2024, 2, 1) else 100.5

    got = fills(run(bars((date(2023, 12, 29), date(2024, 3, 1)), spy, flat)))
    assert got[1:] == IN_JANUARY


def test_half_day_at_the_months_end() -> None:
    got = fills(run(bars((date(2024, 10, 31), date(2024, 12, 2)), flat, flat)))
    assert got[1:] == [
        ("2024-11-25 09:30", "sell", "SPY"),
        ("2024-11-25 09:30", "buy", "TLT"),
        ("2024-11-29 12:45", "sell", "TLT"),
        ("2024-11-29 12:45", "buy", "SPY"),
    ]


# ---------------------------------------------------------------- starts and gaps
def test_start_in_the_middle_of_a_month() -> None:
    # No December close: nothing to compare in January, so it stays in SPY; February is compared.
    frame = bars((date(2024, 1, 10), date(2024, 2, 27)), flat, flat)
    assert [f[0] for f in fills(run(frame)) if f[2] == "TLT"] == ["2024-02-26 09:30"]


def test_start_inside_the_window_catches_up() -> None:
    frame = bars(JAN, spy_up, flat)
    s = make()
    window = switch_window(CAL, date(2024, 1, 26), P)
    late = Backtest(s, frame, calendar=CAL, portfolio=FULL)
    inner = s.on_bar
    # nothing ran before the 29th at 11:00
    s.on_bar = lambda ctx, data: (  # type: ignore[method-assign]
        inner(ctx, data) if ctx.timestamp >= window.entry + pd.Timedelta(days=3, hours=1.5) else None
    )
    assert fills(late.run()) == [("2024-01-29 11:15", "buy", "TLT"), *IN_JANUARY[2:]]


@pytest.mark.parametrize("missing", [date(2023, 12, 29), date(2024, 1, 25)])
def test_no_comparison_without_a_needed_session(missing: date) -> None:
    frame = bars(JAN, spy_up, flat)
    gap = (day_of(frame) == missing) & (frame.index.get_level_values("symbol") == "TLT")
    assert [f for f in fills(run(frame[~gap])) if f[2] == "TLT"] == []


def test_missing_last_bar_and_missing_fund() -> None:
    frame = bars(JAN, spy_up, flat)
    ts, symbol = frame.index.get_level_values("timestamp"), frame.index.get_level_values("symbol")
    # TLT's last bar of the deciding session is missing: its previous one decides
    gap = (ts == pd.Timestamp("2024-01-25 15:45", tz=NY)) & (symbol == "TLT")
    assert fills(run(frame[~gap]))[1:] == IN_JANUARY
    # no TLT bars on the first session of the window: the order expires and is sent again on the next bar
    gap = (day_of(frame) == date(2024, 1, 26)) & (symbol == "TLT")
    got = fills(run(frame[~gap]))
    assert got[1:3] == [("2024-01-26 09:30", "sell", "SPY"), ("2024-01-29 09:45", "buy", "TLT")]
    assert {f[2] for f in fills(run(frame[symbol == "SPY"]))} == {"SPY"}


def test_truncation_never_changes_earlier_fills() -> None:
    full = bars(JAN, spy_up, flat)
    ref = [(f.timestamp, f.symbol, f.side, f.quantity) for f in run(full).portfolio.fills]
    for cut in CAL.sessions(date(2024, 1, 23), date(2024, 2, 1)):
        part = run(full[day_of(full) <= cut]).portfolio.fills
        end = CAL.open_close(cut)[1]
        assert [(f.timestamp, f.symbol, f.side, f.quantity) for f in part] == [r for r in ref if r[0] < end]


# ---------------------------------------------------------------- limits and settings
def test_holding_limit_is_kept_and_spy_bought_back() -> None:
    got = [(ny(f.timestamp), f.side.value, f.reason) for f in run(bars(JAN, flat, spy_up)).portfolio.fills]
    # bought Fri Dec 29; five sessions later is Mon Jan 8 (Jan 1 is a holiday)
    assert got[1:3] == [
        ("2024-01-08 09:30", "sell", ExitReason.FORCED_HOLDING_LIMIT),
        ("2024-01-08 09:45", "buy", ExitReason.STRATEGY),
    ]


@pytest.mark.parametrize(("limit", "forced"), [(5, 4), (7, 3)])
def test_the_holding_limit_costs_two_trades_each_time(limit: int, forced: int) -> None:
    """Journal 2026-12-28-audit-month-end-and-municipal: a drag that the study, which held SPY, didn't have."""
    # 23 sessions follow the purchase on Dec 29. Prices never move and TLT leads, so only costs are left:
    # 4 bps for the purchase, then 8 for each forced sale and the purchase after it.
    portfolio = FULL.model_copy(update={"max_holding_days": limit})
    result = run(bars(JAN, flat, spy_up), portfolio)
    sold = [f for f in result.portfolio.fills if f.reason is ExitReason.FORCED_HOLDING_LIMIT]
    assert len(sold) == forced
    assert 1e4 * (result.final_equity / 100_000 - 1) == pytest.approx(-(4 + 8 * forced), abs=0.2)


def test_without_netting_the_purchase_follows_a_bar_later() -> None:
    got = fills(run(bars(JAN, spy_up, flat), PortfolioConfig(max_position_fraction=1.0)))
    assert ("2024-01-26 09:30", "sell", "SPY") in got
    assert ("2024-01-26 09:45", "buy", "TLT") in got


def test_parameters_and_bars() -> None:
    with pytest.raises(ValueError, match="must differ"):
        MonthEndSwitchParams(stock_symbol="SPY", bond_symbol="SPY")
    assert make().required_symbols() == ["SPY", "TLT"]
    with pytest.raises(ValueError, match="intraday"):
        MonthEndSwitch(P).prepare(
            daily("SPY", CAL.sessions(date(2024, 1, 2), date(2024, 1, 4)), [1.0, 1.0, 1.0])
        )
    assert list(make().prepare(bars(JAN, flat, flat).iloc[:0]).columns) == [MONTH_RETURN]


def test_the_committed_config() -> None:
    raw = load_yaml(REPO_ROOT / "configs/strategies/month_end_switch.yaml")
    p = MonthEndSwitchParams.model_validate(raw["params"])
    assert (p.stock_symbol, p.bond_symbol, p.sessions_left, p.weight) == ("SPY", "TLT", 4, 1.0)
