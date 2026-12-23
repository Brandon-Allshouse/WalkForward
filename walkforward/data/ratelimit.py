"""Client-side rate limiting and retries for data APIs (Alpaca: 200 calls/min on the free plan; SEC: 10/s)."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

WINDOW_SECONDS = 60.0


class RateLimiter:
    """Allow at most `per_minute` calls in any rolling 60-second window (blocks until allowed)."""

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if per_minute < 1:
            raise ValueError("per_minute must be >= 1")
        self.per_minute = per_minute
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()  # never held while waiting

    def acquire(self) -> None:
        """Block until one more call is allowed, then record it."""
        while True:
            with self._lock:
                now = self._clock()
                while self._calls and now - self._calls[0] >= WINDOW_SECONDS:
                    self._calls.popleft()
                if len(self._calls) < self.per_minute:
                    self._calls.append(now)
                    return
                wait = WINDOW_SECONDS - (now - self._calls[0])
            self._sleep(wait)

    def count(self) -> None:
        """Record a call that can't wait. For a few at most: they use the reserve below the true limit."""
        with self._lock:
            self._calls.append(self._clock())


class IntervalLimiter:
    """At most `per_second` calls per second, spaced evenly (SEC EDGAR's fair-access rule: no bursts)."""

    def __init__(
        self,
        per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if per_second <= 0:
            raise ValueError("per_second must be > 0")
        self.interval = 1.0 / per_second
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def acquire(self) -> None:
        """Block until `1 / per_second` seconds have passed since the previous call, then record it."""
        now = self._clock()
        if self._last is not None:
            wait = self._last + self.interval - now
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last = now


class RetryableError(Exception):
    """A failure worth retrying (rate limited, server error, timeout).

    `retry_after` is the server's requested wait in seconds, if it sent one.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def with_retries(
    fn: Callable[[], T],
    *,
    retries: int,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call `fn`, retrying on `RetryableError` with exponential backoff (honouring retry_after)."""
    attempt = 0
    while True:
        try:
            return fn()
        except RetryableError as exc:
            if attempt >= retries:
                raise
            delay = exc.retry_after if exc.retry_after is not None else base_delay * 2**attempt
            sleep(min(delay, max_delay))
            attempt += 1
