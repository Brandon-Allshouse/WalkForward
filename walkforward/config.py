"""Typed, validated configuration loaded from YAML (SPEC §10).

Every tunable number lives in a YAML file under `configs/` and is validated
here; code never hard-codes them. Unknown keys are errors, so a typo in a
config file fails loudly instead of silently using a default.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_SYSTEM_CONFIG = Path("configs/system.yaml")


class StrictModel(BaseModel):
    """Base for all config models: immutable, unknown keys rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class UniverseConfig(StrictModel):
    """Trading universe (§3.6)."""

    core: list[str] = Field(min_length=1)
    top_stocks: int = Field(default=100, ge=0)
    dollar_volume_days: int = Field(default=20, ge=1)
    min_price: float = Field(default=10.0, ge=0)
    min_trading_days_since_ipo: int = Field(default=60, ge=0)
    corporate_action_exclusion_days: int = Field(default=2, ge=0)

    @model_validator(mode="after")
    def _unique_core(self) -> UniverseConfig:
        if len(set(self.core)) != len(self.core):
            raise ValueError("universe.core has duplicate symbols")
        return self


class LiveDataConfig(StrictModel):
    """Free-plan live data limits (§3.5)."""

    websocket_symbol_cap: int = Field(default=30, ge=1)
    live_feed: str = "iex"
    historical_feed: str = "sip"


class PortfolioConfig(StrictModel):
    """Portfolio limits shared by every mode (§4)."""

    starting_cash: float = Field(default=100_000.0, gt=0)
    max_position_fraction: float = Field(default=0.10, gt=0, le=1)
    max_gross_exposure: float = Field(default=1.0, gt=0, le=1)
    shorting_enabled: bool = False
    fractional_shares: bool = False
    max_holding_days: int = Field(default=5, ge=1, le=5)
    intraday_flatten_minutes_before_close: int = Field(default=5, ge=1)


class CostConfig(StrictModel):
    """Default cost model (§3.3) until enough paper fills exist to calibrate one (milestone 6)."""

    half_spread_bps: float = Field(default=4.0, ge=0)  # per side; spec: 3-5 bps for liquid ETFs/large caps
    participation_threshold: float = Field(default=0.01, ge=0, le=1)  # penalty starts above 1% of bar volume
    participation_penalty_bps: float = Field(default=5.0, ge=0)  # extra bps per percentage point above it
    commission_per_share: float = Field(default=0.0, ge=0)
    borrow_fee_annual: float = Field(default=0.005, ge=0)  # on short market value, accrued per session
    multiplier: float = Field(default=1.0, ge=0)  # cost stress: 1x, 1.5x, 2x


class ExecutionConfig(StrictModel):
    """Simulated execution (§4)."""

    participation_rate: float = Field(default=0.10, gt=0, le=1)  # max fill as a fraction of bar volume


class AgentAutonomy(StrEnum):
    """How far the research agent's PRs may go without a human (§9.4)."""

    OFF = "off"
    PROPOSE = "propose"
    AUTO_SHADOW = "auto_shadow"


class AgentAuth(StrEnum):
    """How the headless agent authenticates (§9.3)."""

    SUBSCRIPTION = "subscription"
    API = "api"


class AgentRunLimits(StrictModel):
    """Caps for one kind of agent run."""

    model: str
    max_turns: int = Field(ge=1)
    max_budget_usd: float = Field(gt=0)


class AgentConfig(StrictModel):
    """Research-agent cadence and cost control (§9.5)."""

    autonomy: AgentAutonomy = AgentAutonomy.AUTO_SHADOW
    auth: AgentAuth = AgentAuth.SUBSCRIPTION
    scheduled_runs_per_week: int = Field(default=1, ge=0)
    weekly: AgentRunLimits
    triage: AgentRunLimits
    monthly_budget_usd: float = Field(default=15.0, ge=0)
    max_event_runs_per_month: int = Field(default=2, ge=0)
    max_trials_per_session: int = Field(default=50, ge=1)
    unproductive_weeks_before_alert: int = Field(default=3, ge=1)

    @model_validator(mode="after")
    def _runs_fit_budget(self) -> AgentConfig:
        for name, run in (("weekly", self.weekly), ("triage", self.triage)):
            if run.max_budget_usd > self.monthly_budget_usd:
                raise ValueError(f"agent.{name}.max_budget_usd exceeds the monthly budget")
        return self


class EvaluatorConfig(StrictModel):
    """Holdout evaluator budget and research cutoff (§9.4)."""

    max_evaluations_per_month: int = Field(default=4, ge=0)
    research_cutoff_months: int = Field(default=6, ge=1)


class QualityThresholds(StrictModel):
    """Data-quality report thresholds (§3.4). A move beyond these with no corporate action is an error."""

    max_abs_daily_return: float = Field(default=0.25, gt=0)
    max_abs_bar_return: float = Field(default=0.08, gt=0)
    allowlist: Path = Path("configs/data_quality_allowlist.yaml")


class DataConfig(StrictModel):
    """Historical data, cache and fetch limits (§3)."""

    root: Path = Path("data")
    # Earliest date each feed has history (probed 2026-12: SIP from 2016, IEX from 2018-11-01).
    history_start: dict[str, date] = Field(
        default_factory=lambda: {"sip": date(2016, 1, 1), "iex": date(2018, 11, 1)}
    )
    sip_delay_minutes: int = Field(default=16, ge=15)
    rate_limit_per_minute: int = Field(default=190, ge=1, le=200)
    max_retries: int = Field(default=5, ge=0)
    symbols_per_request: int = Field(default=100, ge=1)
    request_timeout_seconds: float = Field(default=60.0, gt=0)
    # Disk caps per dataset ("<feed>/<timeframe>", "actions"), in GB; others use default_budget_gb.
    budgets_gb: dict[str, float] = Field(default_factory=dict)
    default_budget_gb: float = Field(default=20.0, gt=0)
    quality: QualityThresholds = QualityThresholds()

    @model_validator(mode="after")
    def _budgets_positive(self) -> DataConfig:
        bad = [k for k, v in self.budgets_gb.items() if v <= 0]
        if bad:
            raise ValueError(f"data.budgets_gb must be positive: {bad}")
        return self

    def budget_bytes(self, dataset: str) -> int:
        """Disk cap for a dataset, in bytes."""
        return int(self.budgets_gb.get(dataset, self.default_budget_gb) * 1024**3)


class SystemConfig(StrictModel):
    """Top-level `configs/system.yaml`."""

    universe: UniverseConfig
    live_data: LiveDataConfig = LiveDataConfig()
    portfolio: PortfolioConfig = PortfolioConfig()
    costs: CostConfig = CostConfig()
    execution: ExecutionConfig = ExecutionConfig()
    agent: AgentConfig
    evaluator: EvaluatorConfig = EvaluatorConfig()
    data: DataConfig = DataConfig()


M = TypeVar("M", bound=BaseModel)


def load_yaml(path: Path) -> dict[str, Any]:
    """Read a YAML file whose top level must be a mapping."""
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top level must be a mapping, got {type(data).__name__}")
    return data


def load_config(path: Path, model: type[M]) -> M:
    """Load and validate a YAML file against `model`."""
    return model.model_validate(load_yaml(path))


def load_system_config(path: Path = DEFAULT_SYSTEM_CONFIG) -> SystemConfig:
    """Load `configs/system.yaml` (or another path)."""
    return load_config(path, SystemConfig)


def config_hash(config: BaseModel) -> str:
    """Stable SHA-256 of a config's contents, for run IDs (§10)."""
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
