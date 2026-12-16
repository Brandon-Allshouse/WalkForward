"""Trading-mode guards and the two-key rule for live trading (SPEC §12.1).

Modes: backtest -> shadow -> paper -> live. The same strategy, risk and order code runs in all
of them; only the broker adapter differs. These checks make crossing from paper to live
impossible by accident:

- the paper path talks only to Alpaca's paper endpoint and refuses to start if it can see any
  sign of live trading (`.env.live`, `LIVE_TRADING_ENABLED`, live keys in its environment);
- the live path (milestone 10) refuses to start unless both keys exist: `LIVE_TRADING_ENABLED=true`
  in `.env.live`, and a valid, unexpired `live_approval.yaml` for exactly the version about to run.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

from walkforward.live.approval import Approval, check_approval, load_approval

ENV_LIVE_FILE = Path(".env.live")
PAPER_HOSTS = frozenset({"paper-api.alpaca.markets"})
LIVE_HOSTS = frozenset({"api.alpaca.markets"})
# Environment variables that only belong in the live runner's container.
LIVE_ONLY_VARS = ("LIVE_TRADING_ENABLED", "ALPACA_LIVE_API_KEY", "ALPACA_LIVE_SECRET_KEY")


class Mode(StrEnum):
    BACKTEST = "backtest"
    SHADOW = "shadow"
    PAPER = "paper"
    LIVE = "live"


class ModeGuardError(RuntimeError):
    """Refusing to run: the environment doesn't match the trading mode."""


def check_endpoint(mode: Mode, url: str) -> str:
    """The trading API base URL must belong to the mode: paper -> paper host, live -> live host."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https":
        raise ModeGuardError(f"{mode} trading needs an https endpoint, got {url!r}")
    allowed = {Mode.PAPER: PAPER_HOSTS, Mode.LIVE: LIVE_HOSTS}.get(mode)
    if allowed is None:
        raise ModeGuardError(f"{mode} mode never talks to a broker")
    if host not in allowed:
        raise ModeGuardError(f"{mode} trading refused endpoint {host!r} (allowed: {sorted(allowed)})")
    return url


def check_paper_environment(environ: Mapping[str, str], root: Path = Path()) -> None:
    """Refuse paper trading where live trading is configured (keys or flags it must never see)."""
    if (root / ENV_LIVE_FILE).exists():
        raise ModeGuardError(
            f"{root / ENV_LIVE_FILE} is visible to the paper runner: live files stay on the live host"
        )
    leaked = [v for v in LIVE_ONLY_VARS if environ.get(v, "").strip()]
    if leaked:
        raise ModeGuardError(f"live-only variables in the paper runner's environment: {', '.join(leaked)}")


def check_live_start(
    *,
    strategy_version: str,
    model_version: str | None,
    today: date,
    env_live: Path = ENV_LIVE_FILE,
    approval_path: Path | None = None,
) -> Approval:
    """Both keys of §12.1, or raise: `.env.live` with `LIVE_TRADING_ENABLED=true`, and a matching approval."""
    if not env_live.exists():
        raise ModeGuardError(f"live trading refused: {env_live} not found (key 1 of 2)")
    flag = (dotenv_values(env_live).get("LIVE_TRADING_ENABLED") or "").strip().lower()
    if flag != "true":
        raise ModeGuardError(
            f"live trading refused: LIVE_TRADING_ENABLED is not true in {env_live} (key 1 of 2)"
        )
    path = approval_path if approval_path is not None else env_live.parent / "live_approval.yaml"
    approval = load_approval(path)
    return check_approval(
        approval, strategy_version=strategy_version, model_version=model_version, today=today
    )
