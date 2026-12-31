"""For all tests: errors that show up only after the last test still fail the run, and what nearly every test
needs (YAML texts, the exchange calendar) is worked out once per worker.

Pytest reports an exception in a thread, or in a destructor, with the next test it runs or when it ends. A
parallel worker (`pytest -n`) has already sent its results by then, so what follows its last test would be lost.

**Known remainder:** a worker that crashes while it shuts down, after its last test, stays unnoticed, and so does
an error in a daemon thread, in one that runs on for longer than the wait below, or in the destructor of an
object that lives as long as its module.
"""

from __future__ import annotations

import gc
import pickle
import threading
import time
from collections.abc import Iterator
from functools import cached_property
from typing import Any

import pandas as pd
import pytest
import yaml

WAIT_SECONDS = 5.0  # for all threads together; normally none is left


@pytest.fixture(scope="session", autouse=True)
def _late_errors_count() -> Iterator[None]:
    """Runs inside the last test's teardown, after which pytest looks for such errors once more."""
    before = set(threading.enumerate())  # the main thread and those of the parallel worker itself
    yield
    gc.collect()  # a destructor may start a thread, and an unused thread pool ends here
    end = time.monotonic() + WAIT_SECONDS
    for thread in threading.enumerate():
        if thread not in before and not thread.daemon and thread is not threading.current_thread():
            thread.join(max(0.0, end - time.monotonic()))
    gc.collect()


@pytest.fixture(scope="session", autouse=True)
def _yaml_texts_parsed_once() -> Iterator[None]:
    """Nearly every test loads the same configs, and PyYAML is slow. `yaml.safe_load` itself still reads each new
    text (so its errors stay the same); after that every caller gets its own new copy of the result."""
    parse, results = yaml.safe_load, {}

    def safe_load(stream: Any) -> Any:
        text = stream if isinstance(stream, str | bytes) else stream.read()
        if text not in results:
            if text is not stream:
                stream.seek(0)
            results[text] = pickle.dumps(parse(stream))
        return pickle.loads(results[text])

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(yaml, "safe_load", safe_load)
        yield


@pytest.fixture(scope="session", autouse=True)
def _exchange_schedule_built_once() -> Iterator[None]:
    """Working out the sessions of 2000 to 2040 takes about 0.1 s and always gives the same. Every `MarketCalendar`
    gets its own copy."""
    # not at the top: this file is read before a parallel worker starts to measure coverage
    from walkforward.data.calendar import MarketCalendar

    build = MarketCalendar.__dict__["_schedule"].func
    schedules: dict[str, pd.DataFrame] = {}

    def schedule(self: MarketCalendar) -> pd.DataFrame:
        if self.name not in schedules:
            schedules[self.name] = build(self)
        return schedules[self.name].copy()

    shared = cached_property(schedule)
    shared.__set_name__(MarketCalendar, "_schedule")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MarketCalendar, "_schedule", shared)
        yield
