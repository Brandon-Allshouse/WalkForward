"""Read-only checks against the real Alpaca paper account(s). Skipped by default.

Run with `uv run pytest -m integration --no-cov tests/integration/test_paper_account.py`.
Nothing here places, changes or cancels an order.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from walkforward.config import load_system_config
from walkforward.data.bars import Feed
from walkforward.data.calendar import MarketCalendar
from walkforward.data.live_bars import LiveBars
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import AlpacaBarSource, AlpacaHttp
from walkforward.live.brokers.alpaca_paper import AlpacaPaperBroker
from walkforward.secrets import load_secrets

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]


def sleeves_with_keys() -> list[tuple[str, tuple[str, str]]]:
    secrets = load_secrets(REPO_ROOT / ".env")
    system = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    out = []
    for s in system.paper.sleeves:
        keys = secrets.alpaca_keys(s.keys)
        if keys is not None:
            out.append((s.name, keys))
    return out


@pytest.mark.parametrize(
    ("name", "keys"), sleeves_with_keys() or [pytest.param("none", ("", ""), marks=pytest.mark.skip)]
)
def test_paper_account_readable(name: str, keys: tuple[str, str]) -> None:
    broker = AlpacaPaperBroker(*keys)
    try:
        account = broker.account()
        assert account.equity > 0, name
        drift = (datetime.now(UTC) - broker.clock().timestamp).total_seconds()
        assert abs(drift) < 5, f"host clock is {drift:+.1f} s off the broker's"
        broker.positions()
        broker.open_orders()
        assert broker.asset("SPY").tradable
        assert broker.get_order("wf-does-not-exist") is None
    finally:
        broker.close()


def test_today_iex_bars_poll() -> None:
    secrets = load_secrets(REPO_ROOT / ".env")
    keys = secrets.alpaca_keys("ALPACA")
    if keys is None:
        pytest.skip("Alpaca keys not configured")
    http = AlpacaHttp(*keys, limiter=RateLimiter(100))
    try:
        cal = MarketCalendar()
        now = datetime.now(UTC)
        live = LiveBars(AlpacaBarSource(http, Feed.IEX), cal)
        day = cal.previous_session(now.date()) if not cal.is_session(now.date()) else now.date()
        bars = live.session_bars(["SPY", "QQQ"], day, now)
        if cal.is_session(now.date()) and now > cal.open_close(now.date())[0].to_pydatetime():
            assert not bars.empty
    finally:
        http.close()
