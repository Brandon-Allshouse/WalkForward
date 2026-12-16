"""Mode guards (SPEC §12.1, §13): paper never touches live; live needs both keys."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from walkforward.live.approval import ApprovalError
from walkforward.live.guards import (
    Mode,
    ModeGuardError,
    check_endpoint,
    check_live_start,
    check_paper_environment,
)

APPROVAL = """
strategy_version: v1
capital_cap: 500
expires: 2027-03-01
approved_by: human
approved_at: 2027-01-01T10:00:00
"""


def test_paper_endpoint_only() -> None:
    assert check_endpoint(Mode.PAPER, "https://paper-api.alpaca.markets")
    for url in ("https://api.alpaca.markets", "http://paper-api.alpaca.markets", "https://evil.example"):
        with pytest.raises(ModeGuardError):
            check_endpoint(Mode.PAPER, url)


def test_live_endpoint_only_and_no_broker_modes() -> None:
    assert check_endpoint(Mode.LIVE, "https://api.alpaca.markets/v2")
    with pytest.raises(ModeGuardError):
        check_endpoint(Mode.LIVE, "https://paper-api.alpaca.markets")
    for mode in (Mode.BACKTEST, Mode.SHADOW):
        with pytest.raises(ModeGuardError, match="never talks to a broker"):
            check_endpoint(mode, "https://paper-api.alpaca.markets")


def test_paper_environment_refuses_live_traces(tmp_path: Path) -> None:
    check_paper_environment({"ALPACA_API_KEY": "x", "LIVE_TRADING_ENABLED": " "}, tmp_path)
    with pytest.raises(ModeGuardError, match="LIVE_TRADING_ENABLED"):
        check_paper_environment({"LIVE_TRADING_ENABLED": "true"}, tmp_path)
    with pytest.raises(ModeGuardError, match="ALPACA_LIVE_API_KEY"):
        check_paper_environment({"ALPACA_LIVE_API_KEY": "k"}, tmp_path)
    (tmp_path / ".env.live").write_text("LIVE_TRADING_ENABLED=false\n")
    with pytest.raises(ModeGuardError, match="visible to the paper runner"):
        check_paper_environment({}, tmp_path)


def test_live_refuses_without_both_keys(tmp_path: Path) -> None:
    env_live = tmp_path / ".env.live"
    kwargs = {
        "strategy_version": "v1",
        "model_version": None,
        "today": date(2027, 2, 1),
        "env_live": env_live,
    }
    with pytest.raises(ModeGuardError, match="not found"):
        check_live_start(**kwargs)  # type: ignore[arg-type]
    env_live.write_text("LIVE_TRADING_ENABLED=false\n")
    with pytest.raises(ModeGuardError, match="not true"):
        check_live_start(**kwargs)  # type: ignore[arg-type]
    env_live.write_text("LIVE_TRADING_ENABLED=true\n")
    with pytest.raises(ApprovalError, match="no live approval"):
        check_live_start(**kwargs)  # type: ignore[arg-type]
    (tmp_path / "live_approval.yaml").write_text(APPROVAL)
    assert check_live_start(**kwargs).capital_cap == 500  # type: ignore[arg-type]


def test_live_refuses_expired_or_mismatched(tmp_path: Path) -> None:
    env_live = tmp_path / ".env.live"
    env_live.write_text("LIVE_TRADING_ENABLED=TRUE\n")
    approval = tmp_path / "custom.yaml"
    approval.write_text(APPROVAL)
    base = {"model_version": None, "env_live": env_live, "approval_path": approval}
    with pytest.raises(ApprovalError, match="expired"):
        check_live_start(strategy_version="v1", today=date(2027, 3, 2), **base)  # type: ignore[arg-type]
    with pytest.raises(ApprovalError, match="strategy"):
        check_live_start(strategy_version="v2", today=date(2027, 2, 1), **base)  # type: ignore[arg-type]
