"""Tests for the rate limiter and retry helper (fake clock, no real sleeping)."""

from __future__ import annotations

import pytest

from walkforward.data.ratelimit import IntervalLimiter, RateLimiter, RetryableError, with_retries


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def test_limiter_allows_burst_then_waits_for_window() -> None:
    clock = FakeClock()
    lim = RateLimiter(3, clock=clock.now, sleep=clock.sleep)
    for _ in range(3):
        lim.acquire()
    assert clock.sleeps == []
    clock.t = 10.0
    lim.acquire()  # 4th call must wait until the first leaves the 60 s window
    assert clock.sleeps == [50.0]
    assert clock.t == 60.0


def test_limiter_never_exceeds_rate() -> None:
    clock = FakeClock()
    lim = RateLimiter(5, clock=clock.now, sleep=clock.sleep)
    stamps = []
    for _ in range(23):
        lim.acquire()
        stamps.append(clock.t)
    for i, t in enumerate(stamps):
        assert sum(1 for s in stamps[: i + 1] if t - s < 60) <= 5


def test_limiter_rejects_zero() -> None:
    with pytest.raises(ValueError, match=">= 1"):
        RateLimiter(0)


def test_with_retries_backoff_then_success() -> None:
    clock = FakeClock()
    attempts: list[RetryableError | str] = [RetryableError("x"), RetryableError("y"), "ok"]

    def fn() -> str:
        result = attempts.pop(0)
        if isinstance(result, RetryableError):
            raise result
        return result

    assert with_retries(fn, retries=3, base_delay=1.0, sleep=clock.sleep) == "ok"
    assert clock.sleeps == [1.0, 2.0]


def test_with_retries_honours_retry_after_and_cap() -> None:
    clock = FakeClock()
    calls = {"n": 0}

    def fn() -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RetryableError("rate limited", retry_after=500)
        return "ok"

    assert with_retries(fn, retries=1, max_delay=30, sleep=clock.sleep) == "ok"
    assert clock.sleeps == [30]


def test_with_retries_gives_up() -> None:
    clock = FakeClock()

    def fn() -> str:
        raise RetryableError("down")

    with pytest.raises(RetryableError, match="down"):
        with_retries(fn, retries=2, sleep=clock.sleep)
    assert len(clock.sleeps) == 2


def test_non_retryable_errors_propagate_immediately() -> None:
    def fn() -> str:
        raise KeyError("bad")

    with pytest.raises(KeyError):
        with_retries(fn, retries=5, sleep=lambda _s: None)


def test_interval_limiter_spaces_calls_evenly() -> None:
    t = [0.0]
    slept: list[float] = []

    def sleep(d: float) -> None:
        slept.append(d)
        t[0] += d

    lim = IntervalLimiter(5, clock=lambda: t[0], sleep=sleep)
    lim.acquire()  # first call: no wait
    lim.acquire()  # 0.2 s later
    t[0] += 0.5  # idle longer than the interval: no wait
    lim.acquire()
    t[0] += 0.05
    lim.acquire()  # 0.15 s left
    assert slept == pytest.approx([0.2, 0.15])
    assert lim.interval == pytest.approx(0.2)


def test_interval_limiter_rejects_non_positive_rate() -> None:
    with pytest.raises(ValueError, match="per_second"):
        IntervalLimiter(0)
