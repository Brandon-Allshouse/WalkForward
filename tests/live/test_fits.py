"""Which strategy configs a paper sleeve can run."""

from __future__ import annotations

from pathlib import Path

import pytest

from walkforward.config import LiveOrderType, RunConfig, SleeveConfig, load_run_config, load_system_config
from walkforward.data.bars import Timeframe
from walkforward.live import fits
from walkforward.live.fits import check_fit, misfit

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def daily() -> RunConfig:
    return RunConfig.model_validate({"name": "d", "strategy": "buy_hold", "start": "2020-01-02"})


def sleeve(**kw: object) -> SleeveConfig:
    base = {"name": "x", "strategy_config": "x.yaml", "feed": "sip", "start": "2026-12-17"}
    return SleeveConfig.model_validate({**base, "order_type": "marketable_limit", **kw})


def test_what_does_not_fit(daily: RunConfig) -> None:
    system = load_system_config(REPO / "configs" / "system.yaml")
    waits = sleeve(buy_after_sells={})
    minutes = daily.model_copy(update={"timeframe": Timeframe.MIN1})
    assert check_fit(waits, daily, system) == system.portfolio
    check_fit(sleeve(), minutes, system)
    with pytest.raises(ValueError, match="x: buy_after_sells is for daily sleeves only"):
        check_fit(waits, minutes, system)
    fractions = daily.model_copy(update={"portfolio": {"fractional_shares": True}})
    check_fit(waits, fractions, system)
    with pytest.raises(ValueError, match="doesn't work with fractional shares"):
        check_fit(sleeve(order_type=LiveOrderType.LIMIT_ON_OPEN), fractions, system)
    with pytest.raises(ValueError, match="research only"):
        check_fit(waits, daily.model_copy(update={"portfolio": {"max_holding_days": 7}}), system)
    long = RunConfig.model_validate({**daily.model_dump(), "long_hold": {"max_holding_days": 60}})
    with pytest.raises(ValueError, match=r"trading can't take a long_hold \(60 sessions\): research only"):
        check_fit(waits, long, system)


def test_misfit_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    system = load_system_config(REPO / "configs" / "system.yaml")
    waits, strategies = sleeve(buy_after_sells={}), REPO / "configs" / "strategies"
    assert misfit(waits, strategies / "xs_reversal.yaml", system) is None
    assert "daily sleeves only" in str(misfit(waits, strategies / "month_end_switch.yaml", system))
    for retry in (False, True):
        assert "FileNotFoundError" in str(misfit(waits, tmp_path / "gone.yaml", system, retry=retry))

    def busy(path: Path) -> RunConfig:
        raise PermissionError("in use")

    monkeypatch.setattr(fits, "load_run_config", busy)
    assert "in use" in str(misfit(waits, tmp_path / "x.yaml", system))
    with pytest.raises(PermissionError):  # it may pass: asked for with `retry`
        misfit(waits, tmp_path / "x.yaml", system, retry=True)


def test_every_challenger_and_cash_fit_the_champions_sleeve_today() -> None:
    system = load_system_config(REPO / "configs" / "system.yaml")
    promotion = system.paper.promotion
    [champion] = [s for s in system.paper.sleeves if s.name == promotion.champion_sleeve]
    configs = [promotion.cash_config, *(s.strategy_config for s in system.paper.shadows)]
    assert [misfit(champion, REPO / c, system) for c in configs] == [None] * len(configs)
    assert load_run_config(REPO / promotion.cash_config).strategy == "cash"
