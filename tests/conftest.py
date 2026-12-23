"""For all tests: errors that show up only after the last test still fail the run.

Pytest reports an exception in a thread, or in a destructor, with the next test it runs or when it ends. A
parallel worker (`pytest -n`) has already sent its results by then, so what follows its last test would be lost.

**Known remainder:** a worker that crashes while it shuts down, after its last test, stays unnoticed, and so does
an error in a daemon thread, in one that runs on for longer than the wait below, or in the destructor of an
object that lives as long as its module.
"""

from __future__ import annotations

import gc
import threading
import time
from collections.abc import Iterator

import pytest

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
