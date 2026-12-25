"""Tests for walkforward.config."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pydantic
import pytest
import yaml
from pydantic import ValidationError

from walkforward.config import (
    AgentAutonomy,
    BackupConfig,
    PromotionConfig,
    RunConfig,
    SleeveConfig,
    StudyBudgetConfig,
    SystemConfig,
    config_hash,
    load_run_config,
    load_system_config,
    load_yaml,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _minimal() -> dict[str, Any]:
    return {
        "universe": {"core": ["SPY", "QQQ"]},
        "agent": {
            "weekly": {"model": "sonnet", "max_turns": 60, "max_budget_usd": 3.0},
            "triage": {"model": "haiku", "max_turns": 15, "max_budget_usd": 0.5},
        },
    }


def _write(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "system.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_repo_system_config_matches_spec_defaults() -> None:
    cfg = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    assert cfg.universe.core[0] == "SPY"
    assert len(cfg.universe.core) == 15
    assert cfg.live_data.websocket_symbol_cap == 30
    assert (cfg.live_data.record_bars, cfg.live_data.record_quotes) == (False, False)
    assert cfg.portfolio.starting_cash == 100_000
    assert cfg.portfolio.max_position_fraction == 0.10
    assert cfg.portfolio.max_gross_exposure == 1.0
    assert cfg.portfolio.shorting_enabled is False
    assert cfg.agent.monthly_budget_usd == 150.0
    assert cfg.agent.weekly.max_budget_usd == 8.0
    assert cfg.agent.weekly.model == "opus"
    assert cfg.agent.days == "sun,mon,wed,thu"
    assert cfg.agent.hour == 20
    assert cfg.agent.triage.max_turns == 15
    assert (
        cfg.agent.autonomy is AgentAutonomy.PROPOSE
    )  # the first ~4 supervised weeks (§17 M7), then auto_shadow
    assert cfg.evaluator.max_evaluations_per_month == 4


def test_minimal_config_uses_defaults(tmp_path: Path) -> None:
    cfg = load_system_config(_write(tmp_path, _minimal()))
    assert cfg.portfolio.max_holding_days == 5
    assert cfg.universe.top_stocks == 100


def test_unknown_key_rejected(tmp_path: Path) -> None:
    data = _minimal()
    data["universe"]["typo_key"] = 1
    with pytest.raises(ValidationError, match="typo_key"):
        load_system_config(_write(tmp_path, data))


def test_duplicate_core_symbols_rejected() -> None:
    data = _minimal()
    data["universe"]["core"] = ["SPY", "SPY"]
    with pytest.raises(ValidationError, match="duplicate"):
        SystemConfig.model_validate(data)


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("portfolio", "max_gross_exposure", 1.5),  # no leverage
        ("portfolio", "max_holding_days", 6),  # never longer than 5 days
        ("portfolio", "max_position_fraction", 0),
        ("live_data", "websocket_symbol_cap", 0),
        ("cost_calibration", "sip_calls_per_minute", 201),
        ("cost_calibration", "sip_spreads_dir", "data/costs/spreads"),  # the IEX summaries' folder
    ],
)
def test_limits_enforced(section: str, key: str, value: float) -> None:
    data = _minimal()
    data[section] = {key: value}
    with pytest.raises(ValidationError):
        SystemConfig.model_validate(data)


def test_run_cap_above_monthly_budget_rejected() -> None:
    data = _minimal()
    data["agent"]["monthly_budget_usd"] = 2.0
    with pytest.raises(ValidationError, match="monthly budget"):
        SystemConfig.model_validate(data)


def test_agent_weekday_single_or_list() -> None:
    data = _minimal()
    assert SystemConfig.model_validate(data).agent.days == "sun"
    data["agent"]["weekday"] = ["wed", "sun"]
    assert SystemConfig.model_validate(data).agent.days == "wed,sun"
    for bad in ([], ["sun", "sun"], ["funday"]):
        data["agent"]["weekday"] = bad
        with pytest.raises(ValidationError):
            SystemConfig.model_validate(data)


def test_config_is_frozen(tmp_path: Path) -> None:
    cfg = load_system_config(_write(tmp_path, _minimal()))
    with pytest.raises(ValidationError):
        cfg.universe.top_stocks = 5  # type: ignore[misc]


def test_load_yaml_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.yaml"
    path.write_text("")
    assert load_yaml(path) == {}


def test_load_yaml_non_mapping(tmp_path: Path) -> None:
    path = _write(tmp_path, [1, 2])
    with pytest.raises(ValueError, match="mapping"):
        load_yaml(path)


def test_config_hash_stable_and_sensitive() -> None:
    a = SystemConfig.model_validate(_minimal())
    b = SystemConfig.model_validate(_minimal())
    assert config_hash(a) == config_hash(b)
    assert len(config_hash(a)) == 64
    changed = _minimal()
    changed["universe"]["top_stocks"] = 50
    assert config_hash(SystemConfig.model_validate(changed)) != config_hash(a)


def test_data_config_defaults_and_budget() -> None:
    cfg = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    assert cfg.data.history_start["sip"].isoformat() == "2016-01-01"
    assert cfg.data.history_start["iex"].isoformat() == "2018-11-01"
    assert cfg.data.sip_delay_minutes >= 15
    assert cfg.data.rate_limit_per_minute <= 200
    assert cfg.data.budget_bytes("sip/1Min") == 20 * 1024**3
    assert cfg.data.budget_bytes("unknown/1Min") == int(cfg.data.default_budget_gb * 1024**3)


@pytest.mark.parametrize(
    "data",
    [
        {"budgets_gb": {"sip/1Min": 0}},
        {"sip_delay_minutes": 5},  # free plan needs >= 15
        {"rate_limit_per_minute": 500},  # above Alpaca's 200/min
    ],
)
def test_data_config_rejects_bad_values(data: dict[str, Any]) -> None:
    cfg = _minimal()
    cfg["data"] = data
    with pytest.raises(ValidationError):
        SystemConfig.model_validate(cfg)


def test_paper_config_validates_sleeves() -> None:
    from datetime import date, time

    from walkforward.config import LiveOrderType, PaperConfig, SleeveConfig

    sleeve = {
        "name": "a",
        "strategy_config": "configs/strategies/xs_reversal.yaml",
        "feed": "sip",
        "start": date(2026, 12, 17),
        "order_type": "limit_on_open",
    }
    cfg = PaperConfig.model_validate({"sleeves": [sleeve], "decision_time": "16:25"})
    assert cfg.decision_time == time(16, 25)
    assert cfg.sleeves[0].order_type is LiveOrderType.LIMIT_ON_OPEN
    assert cfg.sleeves[0].risk.max_gross_exposure == 1.0
    assert cfg.poll_second == 8
    for second in (5, 31):  # 5: the newest bar would not count as complete yet and wait for the next poll
        with pytest.raises(ValueError, match="poll_second"):
            PaperConfig.model_validate({"poll_second": second})
    assert cfg.split_check_seconds == 10
    with pytest.raises(ValueError, match="split_check_seconds"):
        PaperConfig.model_validate({"split_check_seconds": 61})
    assert (cfg.late_price_low, cfg.late_price_high) == (0.75, 1.33)
    for band in ({"late_price_low": 1.0}, {"late_price_low": 0.0}, {"late_price_high": 1.0}):
        with pytest.raises(ValueError, match="late_price"):
            PaperConfig.model_validate(band)
    assert (cfg.warn_clock_drift_seconds, cfg.max_clock_drift_seconds) == (3.0, 5.0)
    for warn in (5.0, 6.0, 0.0):  # it must come before the halt
        with pytest.raises(ValueError, match="warn_clock_drift_seconds"):
            PaperConfig.model_validate({"warn_clock_drift_seconds": warn})
    with pytest.raises(ValueError, match="clock_check_times"):
        PaperConfig.model_validate({"clock_check_times": []})
    shadow = {"name": "a", "strategy_config": "x.yaml", "feed": "iex", "start": date(2026, 12, 17)}
    with pytest.raises(ValueError, match="unique"):
        PaperConfig.model_validate({"sleeves": [sleeve], "shadows": [shadow]})
    with pytest.raises(ValueError, match="own paper account"):
        PaperConfig.model_validate({"sleeves": [sleeve, {**sleeve, "name": "b"}]})
    # A disabled sleeve may share keys (it only runs as a shadow).
    PaperConfig.model_validate({"sleeves": [sleeve, {**sleeve, "name": "b", "enabled": False}]})
    with pytest.raises(ValueError, match="less than or equal"):
        SleeveConfig.model_validate({**sleeve, "risk": {"max_gross_exposure": 1.5}})


def test_system_yaml_has_paper_sleeves() -> None:
    cfg = load_system_config()
    assert {s.name for s in cfg.paper.sleeves} >= {"xs_reversal_long", "orb_probe"}
    paths = [s.strategy_config for s in cfg.paper.sleeves] + [s.strategy_config for s in cfg.paper.shadows]
    for path in paths:
        assert path.exists(), path


def test_run_config_leaves_unset_events_out_of_its_hash() -> None:
    """Configs from before opening-event research keep their hashes (strategy versions pin them)."""
    base = {"name": "x", "strategy": "buy_hold", "start": "2020-01-02"}
    plain = RunConfig.model_validate(base)
    assert "events" not in plain.model_dump()
    assert RunConfig.model_validate(plain.model_dump()) == plain
    with_events = RunConfig.model_validate({**base, "events": {"minutes": 15, "min_abs_gap": 0.02}})
    assert with_events.model_dump()["events"]["minutes"] == 15
    assert config_hash(plain) != config_hash(with_events)


def test_event_filter_leaves_a_raw_gap_basis_out_of_its_hash() -> None:
    """Event configs from before relative gaps (gap_go, gap_reversal) keep their hashes."""
    base = {"name": "x", "strategy": "opening_gap", "start": "2020-01-02"}
    old = RunConfig.model_validate({**base, "events": {"minutes": 15, "min_abs_gap": 0.02}})
    assert "gap_basis" not in old.model_dump()["events"]
    assert RunConfig.model_validate(old.model_dump()) == old
    rel = RunConfig.model_validate(
        {**base, "events": {"minutes": 15, "min_abs_gap": 0.02, "gap_basis": "sector"}}
    )
    assert rel.model_dump()["events"]["gap_basis"] == "sector"
    assert config_hash(rel) != config_hash(old)


def test_strategy_versions_unchanged() -> None:
    """Live sleeves and approvals pin these: config changes must not move them."""
    from walkforward.config import load_run_config
    from walkforward.live.driver import strategy_version

    folder = Path(__file__).resolve().parents[1] / "configs" / "strategies"
    pinned = {
        "xs_reversal.yaml": "xs_reversal_long@ec08b5c455c0",
        "orb.yaml": "orb_core@72176c9a3d75",
        "live_model_15m.yaml": "live_model_15m@463623331305",
        "gap_go.yaml": "gap_go@28e6fac878b3",
        "gap_reversal.yaml": "gap_reversal@93576a752d48",
    }
    for file, version in pinned.items():
        assert strategy_version(load_run_config(folder / file)) == version


def test_net_pending_sells_is_opt_in_and_out_of_default_dumps() -> None:
    """Off (the default) it is left out of dumps, so resolved configs and versions keep their hashes."""
    from walkforward.config import PortfolioConfig, RiskLimits

    assert "net_pending_sells" not in PortfolioConfig().model_dump()
    assert "net_pending_sells" not in RiskLimits().model_dump()
    on = PortfolioConfig(net_pending_sells=True)
    assert on.model_dump()["net_pending_sells"] is True
    assert PortfolioConfig.model_validate(on.model_dump()) == on
    assert RiskLimits(net_pending_sells=True).model_dump()["net_pending_sells"] is True
    run = RunConfig.model_validate(
        {
            "name": "x",
            "strategy": "xs_reversal",
            "start": "2020-01-02",
            "portfolio": {"net_pending_sells": True},
        }
    )
    assert run.resolved_portfolio(PortfolioConfig()).net_pending_sells
    with pytest.raises(ValueError, match="long-only"):
        RunConfig.model_validate(
            {
                "name": "x",
                "strategy": "xs_reversal",
                "start": "2020-01-02",
                "portfolio": {"net_pending_sells": True, "shorting_enabled": True},
            }
        )


def test_gross_counts_pending_is_opt_in_and_changes_no_hash() -> None:
    from walkforward.config import PortfolioConfig

    # the dump of before the option, so that resolved configs keep their hashes
    assert PortfolioConfig().model_dump() == {
        "starting_cash": 100_000.0,
        "max_position_fraction": 0.10,
        "max_gross_exposure": 1.0,
        "shorting_enabled": False,
        "fractional_shares": False,
        "max_holding_days": 5,
        "intraday_flatten_minutes_before_close": 5,
        "min_rebalance_fraction": 0.0,
    }
    assert (
        config_hash(PortfolioConfig()) == "12711e7d66d0fbe1b0ac85499ef5b82b5778cce70c2e6bc205728acd5aea2e00"
    )
    on = PortfolioConfig(gross_counts_pending=True)
    assert on.model_dump()["gross_counts_pending"] is True
    assert PortfolioConfig.model_validate(on.model_dump()) == on
    assert "gross_counts_pending" not in PortfolioConfig(net_pending_sells=True).model_dump()
    with pytest.raises(ValueError, match="either"):
        PortfolioConfig(gross_counts_pending=True, net_pending_sells=True)


def test_buy_after_sells_is_opt_in_and_changes_no_hash() -> None:
    from walkforward.config import BuyAfterSells, SleeveConfig

    base = {"name": "x", "strategy_config": "x.yaml", "feed": "sip", "start": "2026-12-17"}
    off = SleeveConfig.model_validate({**base, "order_type": "marketable_limit"})
    assert "buy_after_sells" not in off.model_dump()
    assert "buy_after_sells" not in off.model_dump_json()
    on = SleeveConfig.model_validate({**base, "order_type": "marketable_limit", "buy_after_sells": {}})
    assert on.buy_after_sells == BuyAfterSells(first_minute=1, last_minute=10)
    assert SleeveConfig.model_validate(on.model_dump()) == on
    assert "holding_exception" not in on.model_dump()
    with pytest.raises(ValueError, match="marketable_limit"):
        SleeveConfig.model_validate({**base, "order_type": "limit_on_open", "buy_after_sells": {}})
    with pytest.raises(ValueError, match="net_pending_sells"):
        SleeveConfig.model_validate(
            {
                **base,
                "order_type": "marketable_limit",
                "buy_after_sells": {},
                "risk": {"net_pending_sells": True},
            }
        )
    with pytest.raises(ValueError, match="first_minute"):
        BuyAfterSells(first_minute=5, last_minute=4)


def test_no_sleeve_buys_after_its_sells_yet() -> None:
    from walkforward.config import load_system_config

    assert all(s.buy_after_sells is None for s in load_system_config().paper.sleeves)


def test_fair_promotion_options_are_opt_in_and_change_no_hash() -> None:
    from walkforward.config import PaperConfig, PromotionConfig, SleeveConfig

    off = PromotionConfig().model_dump()
    assert not {"same_purchase_rule", "demotion_runs"} & set(off)
    on = PromotionConfig(same_purchase_rule=True, demotion_runs={"xs": "r-1"})
    assert PromotionConfig.model_validate(on.model_dump()) == on
    assert on.model_dump()["demotion_runs"] == {"xs": "r-1"}
    configured = load_system_config().paper.promotion
    assert (configured.same_purchase_rule, configured.demotion_runs) == (False, {})
    with pytest.raises(ValueError, match="same_purchase_rule needs the champion's sleeve"):
        PaperConfig(promotion=on)

    base = {"name": "x", "strategy_config": "x.yaml", "feed": "sip", "start": "2026-12-17"}
    base["order_type"] = "marketable_limit"
    rules: list[dict[str, Any]] = [{}, {"risk": {"net_pending_sells": True}}, {"buy_after_sells": {}}]
    assert [SleeveConfig.model_validate({**base, **r}).purchase_rule for r in rules] == [
        "sales_still_count", "net_pending_sells", "buy_after_sells"
    ]  # fmt: skip


def _tiers(**changes: object) -> dict[str, Any]:
    return {
        "price_floors": [10, 0],
        "tiers": [
            {"min_dollar_volume": 1e6, "half_spread_bps": [5, 9], "impact_bps": 10},
            {"min_dollar_volume": 0, "half_spread_bps": [20, 40], "impact_bps": 30},
        ],
        "lookback_sessions": 20,
        "open_spread_multiplier": 1.5,
        "open_impact_multiplier": 2.0,
        **changes,
    }


def costed(costs: dict[str, object], **kw: object) -> RunConfig:
    fields = {
        "name": "x",
        "strategy": "rsi2",
        "start": "2020-01-02",
        "symbols": "SPY,TLT",
        "costs": costs,
        **kw,
    }
    return RunConfig.model_validate(fields)


TABLE = "configs/costs/us_stocks.yaml"
INTRADAY = "configs/costs/us_stocks_intraday.yaml"


@pytest.mark.parametrize(
    ("costs", "symbols", "said"),
    [
        ({"half_spread_bps": 3.9}, "core", "half_spread_bps 3.9 below 4"),
        ({"half_spread_bps": 0.0}, "core", "half_spread_bps 0 below 4"),
        ({"multiplier": 0.5}, "core", "multiplier 0.5 below 1"),
        ({"participation_penalty_bps": 0}, "core", "participation_penalty_bps 0 below 5"),
        ({"participation_threshold": 1.0}, "core", "participation_threshold 1 above 0.01"),
        ({"borrow_fee_annual": 0}, "core", "borrow_fee_annual 0 below 0.005"),
        ({"half_spread_by_symbol": {"SPY": 1.0}}, "core", "SPY 1 below 4"),
        ({"half_spread_by_symbol": {"SPY": float("nan")}}, "core", "SPY nan below 4"),
        ({"tiers_file": "configs/mine.yaml"}, "core", "cost table configs/mine.yaml isn't in configs/costs"),
        ({"tiers_file": "configs/costs/../mine.yaml"}, "core", "isn't in configs/costs"),
        ({"tiers_file": TABLE, "half_spread_by_symbol": {"SPY": 9.0}}, "core", "own costs by symbol beside"),
        ({}, "us_broad:mid", "us_broad:mid without a cost table"),
        ({"half_spread_bps": 9.0}, "us_broad:small+core", "us_broad:small without a cost table"),
        ({}, "US_BROAD:mid", "us_broad:mid without a cost table"),
        ({}, "us_broad:Mid+Core", "us_broad:mid without a cost table"),
        ({}, "  us_broad:small ", "us_broad:small without a cost table"),
        (
            {},
            "us_broad:members",
            "us_broad:members without a cost table",
        ),  # all 1,500, a file like the others
        ({"tiers_file": INTRADAY}, "core", "the table by time of day on daily bars"),
    ],
)
def test_costs_below_the_rules_are_found(costs: dict[str, object], symbols: str, said: str) -> None:
    from walkforward.config import CostConfig, low_costs

    assert said in low_costs(costed(costs, symbols=symbols), CostConfig()).what


def test_equal_and_higher_costs_are_fine() -> None:
    from walkforward.config import CostConfig, low_costs

    base = CostConfig()
    fine: list[dict[str, object]] = [
        {}, {"multiplier": 2.0}, {"half_spread_bps": 20.0}, {"half_spread_bps": 4.0, "multiplier": 1.0},
        {"half_spread_by_symbol": {"SPY": 4.0}}, {"tiers_file": TABLE}, {"participation_threshold": 0.005},
    ]  # fmt: skip
    for costs in fine:
        assert low_costs(costed(costs), base).what == ""
    assert low_costs(costed({"tiers_file": TABLE}, symbols="us_broad:mid"), base).what == ""
    assert low_costs(costed({}, symbols="US_broad:large+core"), base).what == ""
    assert low_costs(costed({"tiers_file": INTRADAY}, timeframe="1Min"), base).what == ""


@pytest.mark.parametrize(
    ("table", "bars", "said"),
    [
        (TABLE, {}, ""),
        (INTRADAY, {}, "on daily bars"),
        (INTRADAY, {"timeframe": "1Min"}, ""),
        (TABLE, {"timeframe": "1Min"}, "needs a table by time of day"),
        # auction, close and minute bars, all with their time: either table prices the two auctions
        (INTRADAY, {"intraday_entry": {"minutes": 30}}, ""),
        (TABLE, {"intraday_entry": {"minutes": 2}}, ""),
        (TABLE, {"intraday_entry": {"minutes": 30}}, "needs a table by time of day"),
    ],
)
def test_a_cost_table_must_fit_the_bars(table: str, bars: dict[str, object], said: str) -> None:
    """The table by time of day is cheaper at the open than the daily one, the daily one just after it."""
    from walkforward.config import CostConfig, low_costs, stored_low_costs

    run = costed({"tiers_file": table}, **bars)
    stored = {"run": run.model_dump(mode="json")}
    stored["costs"] = run.resolved_costs(CostConfig()).model_dump(mode="json")
    for found in (low_costs(run, CostConfig()), stored_low_costs(stored, CostConfig())):
        assert (said in found.what) if said else not found.what


def test_the_system_costs_are_the_floor_for_stored_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from walkforward.config import CostConfig, stored_low_costs, system_costs

    assert system_costs() == load_system_config(REPO_ROOT / "configs" / "system.yaml").costs
    monkeypatch.chdir(tmp_path)
    assert system_costs() == CostConfig()  # no system config here
    own = {"run": {"name": "x", "costs": {"half_spread_by_symbol": {"SPY": 1.0}}}}
    assert "SPY 1 below 4" in stored_low_costs(own).what
    (tmp_path / "configs").mkdir()
    table = {"source": "sip_quotes", "approved_by": "a person", "half_spread_by_symbol": {"SPY": 1.0}}
    (tmp_path / "table.yaml").write_text(yaml.safe_dump(table), encoding="utf-8")
    text = yaml.safe_dump({**_minimal(), "costs": {"calibration_file": "table.yaml"}})
    (tmp_path / "configs" / "system.yaml").write_text(text, encoding="utf-8")
    monkeypatch.delenv("WF_AUTHOR", raising=False)
    assert stored_low_costs(own).what == ""  # approved, and only repeated
    (tmp_path / "table.yaml").write_text(
        yaml.safe_dump({**table, "half_spread_by_symbol": 3}), encoding="utf-8"
    )
    assert "SPY 1 below 4" in stored_low_costs(own).what  # a broken table approves nothing


def test_raising_the_systems_costs_marks_older_runs() -> None:
    from walkforward.config import CostConfig, stored_low_costs

    run = costed({})  # names no cost of its own: it was charged the system's 4 bps of that day
    stored = {"run": run.model_dump(mode="json"), "costs": CostConfig().model_dump(mode="json")}
    assert stored_low_costs(stored, CostConfig()).what == ""
    low = stored_low_costs(stored, CostConfig(half_spread_bps=5.0))
    assert low.what == "half_spread_bps 4 below 5"
    assert not low.allowed
    # a later change of the approved table by symbol marks nothing
    assert stored_low_costs(stored, CostConfig(half_spread_by_symbol={"SPY": 9.0})).what == ""


@pytest.mark.parametrize("cost", [0.0, -1.0, float("nan")])
def test_a_resolved_symbol_cost_must_be_above_zero(cost: float) -> None:
    from walkforward.config import CostConfig, stored_low_costs

    resolved = CostConfig(half_spread_by_symbol={"SPY": cost}).model_dump()
    assert f"SPY {cost:g} is no cost" in stored_low_costs({"run": {"name": "x"}, "costs": resolved}).what


def test_an_approved_cost_by_symbol_is_the_new_floor() -> None:
    from walkforward.config import CostConfig, low_costs

    base = CostConfig(half_spread_by_symbol={"SPY": 1.0, "XRT": 7.0})
    assert low_costs(costed({}), base).what == ""  # inherited
    assert low_costs(costed({"half_spread_by_symbol": {"SPY": 1.0, "XRT": 7.0}}), base).what == ""
    assert (
        "SPY 0.5 below 1" in low_costs(costed({"half_spread_by_symbol": {"SPY": 0.5, "XRT": 7}}), base).what
    )
    assert "XRT 4 below 7" in low_costs(costed({"half_spread_by_symbol": {}}), base).what  # table emptied


def test_every_config_in_the_repository_charges_enough_or_is_approved() -> None:
    from walkforward.config import CostConfig, load_run_config, low_costs

    approved = set()
    for path in sorted((REPO_ROOT / "configs" / "strategies").rglob("*.yaml")):
        low = low_costs(load_run_config(path), CostConfig())
        assert low.allowed, f"{path}: {low.what}"
        if low.what:
            approved.add(path.stem)
            assert low.approved
    listed = [e["name"] for e in load_yaml(REPO_ROOT / "configs/costs/approved_lower.yaml")["approved"]]
    assert sorted(approved) == sorted(listed) == ["month_end_switch"]  # no leftovers


def test_an_approval_covers_exactly_one_config() -> None:
    from walkforward.config import CostConfig, load_run_config, low_costs

    run = load_run_config(REPO_ROOT / "configs/strategies/month_end_switch.yaml")
    other = run.model_copy(update={"seed": run.seed + 1})
    assert low_costs(run, CostConfig()).allowed
    assert not low_costs(other, CostConfig()).allowed


def test_without_the_approval_file_nothing_is_approved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from walkforward.config import CostConfig, load_run_config, low_costs

    run = load_run_config(REPO_ROOT / "configs/strategies/month_end_switch.yaml")
    monkeypatch.chdir(tmp_path)
    low = low_costs(run, CostConfig())
    assert (low.approved, low.allowed) == ("", False)


def test_costs_of_a_stored_run() -> None:
    from walkforward.config import CostConfig, load_run_config, stored_low_costs

    def stored(run: RunConfig, **costs: object) -> dict[str, object]:
        resolved = run.resolved_costs(CostConfig()).model_dump(mode="json") | costs
        return {"run": run.model_dump(mode="json"), "costs": resolved}

    assert stored_low_costs(stored(costed({}))).what == ""
    assert stored_low_costs({"label": "a model"}).what == ""  # a model's or a script's: no strategy config
    assert "multiplier 0.5" in stored_low_costs(stored(costed({"multiplier": 0.5}))).what
    # the resolved costs were changed, not the run config's
    assert "half_spread_bps 1 below 4" in stored_low_costs(stored(costed({}), half_spread_bps=1.0)).what
    assert stored_low_costs({"run": {"name": "x"}}).what == ""  # nothing overridden
    assert stored_low_costs(["odd"]).what == ""  # one odd row must not break the leaderboard
    odd = stored_low_costs({"run": {"name": "x", "costs": {"multiplier": 0}}})
    assert (odd.approved, odd.allowed) == ("", False)  # no whole config, so no approval
    assert "can't be read" in stored_low_costs({**stored(costed({})), "costs": {"multiplier": "free"}}).what
    approved = load_run_config(REPO_ROOT / "configs/strategies/month_end_switch.yaml")
    assert stored_low_costs(stored(approved)).allowed


def test_tiered_costs_are_opt_in_and_out_of_default_dumps(tmp_path: Path) -> None:
    from walkforward.config import CostConfig

    base = CostConfig()
    assert not {"tiers_file", "tiered"} & set(base.model_dump())  # old resolved configs keep their hashes
    path = tmp_path / "tiers.yaml"
    path.write_text(yaml.safe_dump(_tiers()), encoding="utf-8")
    run = RunConfig.model_validate(
        {"name": "x", "strategy": "rsi2", "start": "2020-01-02", "costs": {"tiers_file": str(path)}}
    )
    resolved = run.resolved_costs(base)
    assert resolved.tiered is not None
    assert resolved.tiered.tiers[1].half_spread_bps == [20, 40]
    stored = CostConfig.model_validate(resolved.model_dump(mode="json"))
    assert stored == resolved
    path.unlink()  # a stored config carries the table, so it no longer needs the file
    assert RunConfig.model_validate({**run.model_dump(), "costs": {}}).resolved_costs(stored) == stored


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"price_floors": [10, 5]}, "end at 0"),
        ({"price_floors": [0, 0]}, "fall strictly"),
        ({"price_floors": [0]}, "one half_spread_bps per price floor"),
        ({"tiers": [{"min_dollar_volume": 5, "half_spread_bps": [1, 2], "impact_bps": 1}]}, "end at 0"),
        ({"open_spread_multiplier": 0.5}, "greater than or equal to 1"),
    ],
)
def test_bad_cost_tables_are_rejected(changes: dict[str, Any], message: str) -> None:
    from walkforward.config import TieredCosts

    with pytest.raises(ValidationError, match=message):
        TieredCosts.model_validate(_tiers(**changes))


def test_only_a_research_run_may_hold_longer_than_five_days() -> None:
    base = {"name": "x", "strategy": "buy_hold", "start": "2020-01-02"}
    system = SystemConfig.model_validate(_minimal())
    longer = RunConfig.model_validate({**base, "portfolio": {"max_holding_days": 7}})
    assert longer.resolved_portfolio(system.portfolio).max_holding_days == 7
    with pytest.raises(ValueError, match="research only"):
        longer.trading_portfolio(system.portfolio)
    plain = RunConfig.model_validate(base)
    assert plain.trading_portfolio(system.portfolio) == plain.resolved_portfolio(system.portfolio)
    assert plain.trading_portfolio(system.portfolio).max_holding_days == 5
    with pytest.raises(ValidationError):
        RunConfig.model_validate({**base, "portfolio": {"max_holding_days": 8}})


def test_a_long_hold_is_asked_for_by_itself_and_never_traded() -> None:
    from walkforward.config import LONG_HOLDS, RESEARCH_MAX_HOLDING_DAYS, LongHoldLimits, load_config

    base = {"name": "x", "strategy": "buy_hold", "start": "2020-01-02"}
    system = SystemConfig.model_validate(_minimal())
    run = RunConfig.model_validate({**base, "long_hold": {"max_holding_days": 60}})
    assert RunConfig.model_validate(run.model_dump(mode="json")) == run
    assert run.resolved_portfolio(system.portfolio).max_holding_days == 5  # never in the shared limits
    with pytest.raises(ValueError, match="trading can't take a long_hold"):
        run.trading_portfolio(system.portfolio)
    muni = run.model_copy(update={"name": "muni_new_year", "strategy": "muni_new_year"})
    with pytest.raises(ValueError, match="trading can't take a long_hold"):  # no way in by the exception
        muni.sleeve_portfolio(system.portfolio, SleeveConfig.model_validate(_exception_sleeve()))
    entry = {"minutes": 30}
    for wrong, message in (
        ({"long_hold": {"max_holding_days": 7}}, "greater than 7"),
        ({"portfolio": {"max_holding_days": 60}}, r"at most 7: .* with long_hold: \{max_holding_days: 60\}"),
        ({"portfolio": {"max_holding_days": 7}, **run.model_dump(include={"long_hold"})}, "limit once"),
        ({"timeframe": "1Min", **run.model_dump(include={"long_hold"})}, "daily bars"),
        ({"events": {"minutes": 5}, **run.model_dump(include={"long_hold"})}, "daily bars"),
        ({"intraday_entry": entry, **run.model_dump(include={"long_hold"})}, "daily bars"),
    ):
        with pytest.raises(ValidationError, match=message):
            RunConfig.model_validate({**base, **wrong})
    limits = load_config(REPO_ROOT / LONG_HOLDS, LongHoldLimits)
    assert limits.max_holding_days > RESEARCH_MAX_HOLDING_DAYS
    for section in ({"portfolio": {"max_holding_days": 60}}, {"long_hold": {"max_holding_days": 60}}):
        with pytest.raises(ValidationError):
            SystemConfig.model_validate({**_minimal(), **section})


RUN_CONFIGS = sorted((REPO_ROOT / "configs" / "strategies").rglob("*.yaml"))


def test_no_config_in_the_repo_changes_by_the_long_hold() -> None:
    """The option is left out of every stored config that doesn't use it, so each hash is what it was
    before the option existed: the hash of the same fields without it."""
    system = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    assert len(RUN_CONFIGS) > 100
    for path in RUN_CONFIGS:
        run = load_run_config(path)
        assert run.long_hold is None, path
        dump = run.model_dump(mode="json")
        assert "long_hold" not in dump, path
        fields = {k: getattr(run, k) for k in RunConfig.model_fields if k != "long_hold"}
        types: dict[str, Any] = dict.fromkeys(fields, (Any, ...))
        before = pydantic.create_model("Before", **types)(**fields)
        plain = before.model_dump(mode="json")
        for unset in ("events", "intraday_entry"):
            if plain[unset] is None:
                del plain[unset]
        text = json.dumps(plain, sort_keys=True, separators=(",", ":"))
        assert config_hash(run) == hashlib.sha256(text.encode()).hexdigest(), path
        assert run.resolved_portfolio(system.portfolio).max_holding_days <= 7, path


def test_every_config_paper_uses_may_be_traded() -> None:
    """A long hold in a sleeve or shadow is found by CI, not in the evening after a deployment."""
    system = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    for sleeve in system.paper.sleeves:
        load_run_config(REPO_ROOT / sleeve.strategy_config).sleeve_portfolio(system.portfolio, sleeve)
    for shadow in system.paper.shadows:
        load_run_config(REPO_ROOT / shadow.strategy_config).trading_portfolio(system.portfolio)


def _exception_sleeve(**changes: object) -> dict[str, Any]:
    return {
        "name": "muni_new_year",
        "strategy_config": "configs/strategies/muni_new_year.yaml",
        "feed": "sip",
        "start": "2026-12-23",
        "keys": "ALPACA_WEEK",
        "order_type": "marketable_limit",
        "holding_exception": {"max_holding_days": 9, "approved": "2026-12-22"},
        **changes,
    }


def test_the_holding_exception_is_for_one_paper_sleeve() -> None:
    from walkforward.config import PaperConfig, ShadowConfig, SleeveConfig, load_run_config

    system = SystemConfig.model_validate(_minimal())
    sleeve = SleeveConfig.model_validate(_exception_sleeve())
    run = load_run_config(REPO_ROOT / "configs" / "strategies" / "muni_new_year.yaml")
    assert run.sleeve_portfolio(system.portfolio, sleeve).max_holding_days == 9
    # Every other way to the same strategy keeps the limit: live, shadows, a sleeve without the exception.
    assert run.trading_portfolio(system.portfolio).max_holding_days == 5
    plain = SleeveConfig.model_validate(_exception_sleeve(holding_exception=None))
    assert run.sleeve_portfolio(system.portfolio, plain).max_holding_days == 5
    assert "holding_exception" not in plain.model_dump()
    # Another sleeve, another account (live keys too), more sessions, a shadow, the champion.
    for changes in ({"name": "other"}, {"keys": "ALPACA"}, {"keys": "ALPACA_LIVE"}):
        with pytest.raises(ValidationError, match="only the paper sleeve"):
            SleeveConfig.model_validate(_exception_sleeve(**changes))
    for days in (5, 10):
        with pytest.raises(ValidationError, match="max_holding_days"):
            SleeveConfig.model_validate(
                _exception_sleeve(holding_exception={"max_holding_days": days, "approved": "2026-12-22"})
            )
    with pytest.raises(ValidationError, match="holding_exception"):
        ShadowConfig.model_validate({k: v for k, v in _exception_sleeve().items() if k != "keys"})
    with pytest.raises(ValidationError, match="champion sleeve"):
        PaperConfig.model_validate(
            {"sleeves": [_exception_sleeve()], "promotion": {"champion_sleeve": "muni_new_year"}}
        )
    # Another strategy behind the sleeve's name, and a run config that asks for the days itself.
    other = RunConfig.model_validate({"name": "x", "strategy": "buy_hold", "start": "2020-01-02"})
    for wrong in (other, other.model_copy(update={"name": "muni_new_year"})):
        with pytest.raises(ValueError, match="is for muni_new_year"):
            wrong.sleeve_portfolio(system.portfolio, sleeve)
    with pytest.raises(ValidationError):
        RunConfig.model_validate({**run.model_dump(), "portfolio": {"max_holding_days": 9}})


def test_only_the_municipal_sleeve_has_the_exception_in_the_repo() -> None:
    cfg = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    assert [s.name for s in cfg.paper.sleeves if s.holding_exception is not None] == ["muni_new_year"]
    assert cfg.portfolio.max_holding_days == 5
    risk = cfg.paper.sleeves[-1].risk
    assert (risk.max_order_value, risk.max_daily_loss, risk.max_gross_exposure) == (60, 0.03, 0.97)


def test_study_budget() -> None:
    """The approved constants (docs/multiple_testing_proposal.md): 200 points of 0.05% each are 10%."""
    budget = load_system_config(REPO_ROOT / "configs" / "system.yaml").study_budget
    assert budget == StudyBudgetConfig()
    assert (budget.points_per_year, budget.point_probability, budget.prices) == (200, 0.0005, (1, 3, 10))
    assert budget.points_per_year * budget.point_probability == pytest.approx(0.10)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"points_per_year": 201}, "may not exceed 10%"),
        ({"point_probability": 0.001}, "may not exceed 10%"),
        ({"prices": [0, 3]}, "prices must lie"),
        ({"points_per_year": 5}, "prices must lie"),
        ({"prices": []}, "at least 1 item"),
        ({"min_events": 1}, "greater than or equal to 2"),
        ({"error_factor": 0.9}, "greater than or equal to 1"),
        ({"rare_loss_sessions": 0}, "greater than or equal to 1"),
        ({"max_autocorrelation": 1}, "less than 1"),
        ({"bonds": ""}, "at least 1 character"),
        ({"bill_max_age_days": 0}, "greater than or equal to 1"),
        ({"free_points": 1}, "Extra inputs"),
    ],
)
def test_study_budget_refuses(change: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        StudyBudgetConfig.model_validate(change)


def test_a_challenger_needs_at_least_the_old_eight_weeks() -> None:
    with pytest.raises(ValueError, match="greater than or equal to 40"):
        PromotionConfig(look_sessions=39)


def test_backup_paths_stay_inside_the_repo() -> None:
    assert BackupConfig(daily=["data/live"], required=["data/live"]).keep_daily == 7
    for bad in ("../secrets", "/etc", "C:/Users", "data\\live", "."):
        with pytest.raises(ValidationError, match="inside the repo"):
            BackupConfig(weekly=[bad])
    with pytest.raises(ValidationError, match=r"must also be in backup\.daily"):
        BackupConfig(required=["data/live"])


def test_the_backup_in_the_shipped_files() -> None:
    """Off unless .env says so; only the retrainer and the command line get the folder, and never .env itself."""
    root = Path(__file__).resolve().parents[1]
    compose = root / "docker-compose.yml"
    if not compose.exists():  # inside the image
        pytest.skip("no docker-compose.yml")
    services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    folder = "${BACKUP_DIR:-backup-off}:/backup"
    has = {name for name, s in services.items() if folder in s.get("volumes", [])}
    assert has == {"cli", "retrainer"}
    everywhere = {
        name for name, s in services.items() if "./experiments:/app/experiments" in s.get("volumes", [])
    }
    assert everywhere == {"cli", "collector", "retrainer", "runner", "runner-live"}
    assert not any(
        v.startswith((".:", "./:", "./.env")) for s in services.values() for v in s.get("volumes", [])
    )
    template = (root / ".env.example").read_text(encoding="utf-8")
    for key in ("BACKUP_DIR", "BACKUP_PASSWORD"):
        assert f"\n# {key}=\n" in template
        assert f"\n{key}" not in template
