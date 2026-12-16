"""Family M against hand-computed values (including a half-day)."""

from __future__ import annotations

from datetime import date

from tests.features.conftest import CAL, SESSIONS, at, frame
from walkforward.features import calendar as calf

F = frame()


def val(fn, k: int, m: int, f=F) -> float:  # type: ignore[no-untyped-def]
    return float(fn(f).iloc[at(f, k, m)])


def test_time_of_day() -> None:
    assert val(calf.minute_of_session, 3, 100) == 100
    assert val(calf.minutes_to_close, 3, 100) == 390 - 101
    assert val(calf.minutes_to_close, 3, 389) == 0


def test_day_of_week_and_month_turn() -> None:
    assert SESSIONS[0] == date(2027, 1, 4)
    assert val(calf.day_of_week, 0, 10) == 0  # Monday
    assert val(calf.day_of_week, 4, 10) == 4  # Friday
    flags = {d: val(calf.month_turn, k, 10) for k, d in enumerate(SESSIONS)}
    assert flags[date(2027, 1, 4)] == 1  # first sessions of January
    assert flags[date(2027, 1, 6)] == 1
    assert flags[date(2027, 1, 7)] == 0
    assert flags[date(2027, 1, 27)] == 0
    assert flags[date(2027, 1, 28)] == 1  # last two sessions of January
    assert flags[date(2027, 1, 29)] == 1


def test_half_day() -> None:
    half = date(2027, 11, 26)
    assert CAL.is_half_day(half)
    f = frame([date(2027, 11, 24), half])
    assert val(calf.half_day, 1, 0, f) == 1
    assert val(calf.half_day, 0, 0, f) == 0
    assert val(calf.minutes_to_close, 1, 0, f) == 209  # 13:00 close
