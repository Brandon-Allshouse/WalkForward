"""Does a strategy config fit a paper sleeve? One check for the runner, the promotion gates and a change of
champion (SPEC §8.3), so that no champion is saved that the sleeve then refuses to run."""

from __future__ import annotations

from pathlib import Path

from walkforward.config import PortfolioConfig, RunConfig, SleeveConfig, SystemConfig, load_run_config
from walkforward.live.fractions import check_order_type, in_fractions


def check_fit(sleeve: SleeveConfig, run: RunConfig, system: SystemConfig) -> PortfolioConfig:
    """The portfolio limits `run` trades with in `sleeve`; a ValueError says why it can't."""
    portfolio = run.sleeve_portfolio(system.portfolio, sleeve)  # refuses research-only holds
    if in_fractions(run, portfolio):
        check_order_type(sleeve.name, sleeve.order_type)
    if sleeve.buy_after_sells is not None and run.timeframe.is_intraday:
        raise ValueError(f"{sleeve.name}: buy_after_sells is for daily sleeves only")
    return portfolio


def misfit(sleeve: SleeveConfig, config: Path, system: SystemConfig, *, retry: bool = False) -> str | None:
    """Why the strategy config file can't run in the sleeve (also if it can't be read); None if it can.
    `retry`: the caller tries again later, so a file that is there but can't be read now is an error."""
    try:
        check_fit(sleeve, load_run_config(config), system)
    except Exception as exc:
        if retry and isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
            raise
        return f"{type(exc).__name__}: {exc}"
    return None
