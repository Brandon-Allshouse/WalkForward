"""Typed, validated configuration loaded from YAML (SPEC §10).

Every tunable number lives in a YAML file under `configs/` and is validated
here; code never hard-codes them. Unknown keys are errors, so a typo in a
config file fails loudly instead of silently using a default.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, time
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StrictStr,
    ValidationError,
    model_serializer,
    model_validator,
)

from walkforward.data.bars import Feed, Timeframe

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
    # What the collector records during the session. Off: no polling and no websocket for that kind; the
    # evening download of the day's minute bars and the market snapshot run either way.
    record_bars: bool = True
    record_quotes: bool = True


# Longest hold in trading days (§4): what is traded, and what a research run may test.
TRADING_MAX_HOLDING_DAYS = 5
RESEARCH_MAX_HOLDING_DAYS = 7

# The one exception to TRADING_MAX_HOLDING_DAYS (owner's decision, 2026-12-22): the municipal New Year trade,
# once a year, on this paper account only (`HoldingException`). Four sessions of December and five of January.
HOLDING_EXCEPTION_NAME = "muni_new_year"  # the sleeve, its run config and its strategy
HOLDING_EXCEPTION_KEYS = "ALPACA_WEEK"
HOLDING_EXCEPTION_DAYS = 9

# How long a research run with a `long_hold` may hold. Protected; read only when a run asks for one.
LONG_HOLDS = Path("configs/long_holds.yaml")


class PortfolioConfig(StrictModel):
    """Portfolio limits shared by every mode (§4)."""

    starting_cash: float = Field(default=100_000.0, gt=0)
    max_position_fraction: float = Field(default=0.10, gt=0, le=1)
    max_gross_exposure: float = Field(default=1.0, gt=0, le=1)
    shorting_enabled: bool = False
    fractional_shares: bool = False
    # up to RESEARCH_MAX_HOLDING_DAYS in a run config; system.yaml, paper and live: TRADING_MAX_HOLDING_DAYS.
    # More is never valid here: a research run asks for it with `RunConfig.long_hold`
    max_holding_days: int = Field(default=5, ge=1, le=RESEARCH_MAX_HOLDING_DAYS)
    intraday_flatten_minutes_before_close: int = Field(default=5, ge=1)
    # Target weights: skip resizing a held position (same side) by less than this fraction of equity.
    min_rebalance_fraction: float = Field(default=0.0, ge=0, le=0.1)
    # Sells-first rebalance (opt-in): a buy's gross-exposure room counts the sells sent with it (and
    # pending ones) as already done; at the fill, buys only get the room the sells that actually filled
    # freed. Off: the room is the current portfolio's, before that rebalance's sells (the original rule).
    net_pending_sells: bool = False
    # Purchases checked as on paper (opt-in, `live/risk.py`): one after the other in the decision's order,
    # each on top of the working and already accepted ones; shares being sold still count, and an order that
    # doesn't fit is refused whole. Off: each purchase alone against today's portfolio, cut to what fits.
    # Not modelled: paper's limits in dollars and orders per minute, its buying power, a sleeve's own position
    # and gross limits (11% and 1x for the champion), and the account's value at 09:20 (here everything is
    # valued at the last close). At the fill a purchase is still cut to the cash left; paper may borrow.
    gross_counts_pending: bool = False

    @model_serializer(mode="wrap")
    def _drop_options_that_are_off(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave the two options out when off, so resolved configs from before them keep their hashes."""
        data: dict[str, Any] = handler(self)
        for option in ("net_pending_sells", "gross_counts_pending"):
            if not data.get(option):
                data.pop(option, None)
        return data

    @model_validator(mode="after")
    def _check_net_pending_sells(self) -> PortfolioConfig:
        if self.net_pending_sells and self.gross_counts_pending:
            raise ValueError("either net_pending_sells or gross_counts_pending: they count sells differently")
        if self.net_pending_sells and self.shorting_enabled:
            raise ValueError("net_pending_sells is long-only: it needs shorting_enabled false")
        return self


class CostTier(StrictModel):
    """Costs of stocks trading at least `min_dollar_volume` a day (up to the next tier)."""

    min_dollar_volume: float = Field(ge=0)
    half_spread_bps: list[Annotated[float, Field(ge=0)]] = Field(min_length=1)  # one per price floor
    impact_bps: float = Field(ge=0)  # per side, for an order of 1% of the daily dollar volume


class TimeOfDayCosts(StrictModel):
    """Half-spreads of one part of the session: from `after_open` minutes after its open, or from
    `before_close` minutes before its close (exactly one is set), until the next bucket starts."""

    after_open: int | None = Field(default=None, ge=0)
    before_close: int | None = Field(default=None, ge=1)
    half_spread_bps: list[list[Annotated[float, Field(ge=0)]]]  # one row per tier, one value per price floor

    @model_validator(mode="after")
    def _one_start(self) -> TimeOfDayCosts:
        if (self.after_open is None) == (self.before_close is None):
            raise ValueError("a time-of-day bucket needs exactly one of after_open and before_close")
        return self


class TieredCosts(StrictModel):
    """Per-side costs by liquidity and price (§3.3), for universes wider than the most liquid stocks.

    A fill's tier comes from the stock's mean daily dollar volume over the `lookback_sessions` sessions
    before the fill's, its column from the fill's raw reference price. No defaults: every number is a
    measurement or a judgement that belongs in the table's file.
    """

    price_floors: list[Annotated[float, Field(ge=0)]] = Field(min_length=1)  # descending, the last 0
    tiers: list[CostTier] = Field(min_length=1)  # descending `min_dollar_volume`, the last 0
    lookback_sessions: int = Field(ge=1)
    open_spread_multiplier: float = Field(ge=1)  # fills at the session's opening price
    open_impact_multiplier: float = Field(ge=1)
    # Opt-in: half-spreads by time of day instead of the tiers' own and `open_spread_multiplier`
    time_of_day: list[TimeOfDayCosts] | None = Field(default=None, min_length=1)

    @model_serializer(mode="wrap")
    def _drop_unset_time_of_day(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave `time_of_day` out when unset, so runs on a table without it keep their hashes."""
        data: dict[str, Any] = handler(self)
        if data.get("time_of_day") is None:
            data.pop("time_of_day", None)
        return data

    @model_validator(mode="after")
    def _check_time_of_day(self) -> TieredCosts:
        if self.time_of_day is None:
            return self
        opens = [b.after_open for b in self.time_of_day if b.after_open is not None]
        closes = [b.before_close for b in self.time_of_day if b.before_close is not None]
        in_order = [b.after_open for b in self.time_of_day[: len(opens)]] == opens
        if not opens or opens[0] != 0 or not in_order:
            raise ValueError("time_of_day must start with after_open: 0, before_close buckets last")
        if any(a >= b for a, b in itertools.pairwise(opens)) or any(
            a <= b for a, b in itertools.pairwise(closes)
        ):
            raise ValueError("time_of_day buckets must be in time order")
        shape = [len(self.price_floors)] * len(self.tiers)
        if any([len(row) for row in b.half_spread_bps] != shape for b in self.time_of_day):
            raise ValueError("each time_of_day bucket needs one row per tier and one value per price floor")
        return self

    @model_validator(mode="after")
    def _check(self) -> TieredCosts:
        volumes = [t.min_dollar_volume for t in self.tiers]
        for name, floors in (("price_floors", self.price_floors), ("min_dollar_volume", volumes)):
            if floors[-1] != 0 or any(a <= b for a, b in itertools.pairwise(floors)):
                raise ValueError(f"{name} must fall strictly and end at 0")
        if any(len(t.half_spread_bps) != len(self.price_floors) for t in self.tiers):
            raise ValueError("each tier needs one half_spread_bps per price floor")
        return self


class CostConfig(StrictModel):
    """Default cost model (§3.3). Paper fills never change it: the broker simulates them."""

    half_spread_bps: float = Field(default=4.0, ge=0)  # per side; spec: 3-5 bps for liquid ETFs/large caps
    participation_threshold: float = Field(default=0.01, ge=0, le=1)  # penalty starts above 1% of bar volume
    participation_penalty_bps: float = Field(default=5.0, ge=0)  # extra bps per percentage point above it
    commission_per_share: float = Field(default=0.0, ge=0)
    borrow_fee_annual: float = Field(default=0.005, ge=0)  # on short market value, accrued per session
    multiplier: float = Field(default=1.0, ge=0)  # cost stress: 1x, 1.5x, 2x
    # per-side cost by symbol (bps); overrides half_spread_bps. Filled from `calibration_file` when the system
    # config is loaded (see `_cost_table`), so resolved run configs record it.
    half_spread_by_symbol: dict[str, float] = Field(default_factory=dict)
    calibration_file: Path | None = None
    # Opt-in costs by liquidity and price instead of the flat half-spread (`half_spread_by_symbol` still
    # wins). A run config names the table's file; `resolved_costs` reads it into `tiered`.
    tiers_file: Path | None = None
    tiered: TieredCosts | None = None

    @model_serializer(mode="wrap")
    def _drop_unset_tiers(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave the tier fields out when unset, so configs from before them keep their hashes."""
        data: dict[str, Any] = handler(self)
        for key in ("tiers_file", "tiered"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    def half_spread_for(self, symbol: str) -> float:
        return self.half_spread_by_symbol.get(symbol, self.half_spread_bps)


class CostCalibrationConfig(StrictModel):
    """Comparing the cost model with our own quotes and paper fills (§3.3)."""

    min_fills: int = Field(default=200, ge=1)  # compare only with at least this many marketable fills
    prior_fills: float = Field(default=20.0, gt=0)  # shrink each symbol's mean toward the pooled one
    lookback_days: int = Field(default=90, ge=1)  # fills compared
    bucket_minutes: int = Field(default=30, ge=1)  # time-of-day buckets for spread profiles
    max_half_spread_bps: float = Field(default=50.0, gt=0)  # quotes wider than this are broken/thin: ignored
    spreads_dir: Path = Path("data/costs/spreads")  # from recorded IEX quotes (history; not in the report)
    reports_dir: Path = Path("reports/costs")
    # The nightly sample of full-market (SIP) quotes, which the report uses (`costs/nbbo.py`)
    sip_spreads_dir: Path = Path("data/costs/spreads_sip")
    sip_moments_per_bucket: int = Field(default=4, ge=1)  # one request each, for all symbols
    sip_moment_seconds: int = Field(default=1, ge=1, le=60)  # length of a moment
    sip_calls_per_minute: int = Field(default=60, ge=1, le=200)  # Alpaca's 200 are shared with live services
    sip_catch_up_days: int = Field(default=4, ge=0)  # also sample missing sessions of the last N days

    @model_validator(mode="after")
    def _check_spread_folders(self) -> CostCalibrationConfig:
        if self.sip_spreads_dir == self.spreads_dir:
            raise ValueError("sip_spreads_dir must differ from spreads_dir: feeds are never mixed")
        return self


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
    # the only data the agent container mounts: data/ cut at the research cutoff (§9.4), refreshed
    # nightly by the retrainer service at this hour (paper.timezone)
    research_dir: Path = Path("data/research")
    snapshot_hour: int = Field(default=2, ge=0, le=23)
    # what the agent may run without asking (`--permission-mode dontAsk` refuses everything else);
    # deny rules for protected paths and secrets live in its settings file (agent/settings.json)
    allowed_tools: list[str] = Field(
        default_factory=lambda: [
            "Read",
            "Edit",
            "Write",
            "Glob",
            "Grep",
            "Bash(wf *)",
            "Bash(uv run wf *)",
            "Bash(pytest *)",
            "Bash(uv run pytest *)",
            "Bash(ruff *)",
            "Bash(uv run ruff *)",
            "Bash(mypy *)",
            "Bash(uv run mypy *)",
            "Bash(git *)",
            "Bash(gh pr create *)",
        ]
    )
    timeout_minutes: int = Field(default=120, ge=1)  # killed after this; its cost counted at the cap
    # `wf agent run --scheduled`: the research runs, after Saturday's digest (paper.timezone); one day
    # or a list of days (e.g. [wed, sun]), each at `hour`
    weekday: (
        Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        | list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]]
    ) = "sun"
    hour: int = Field(default=8, ge=0, le=23)
    runs_log_dir: Path = Path("logs/agent")  # each run's raw JSON output

    @model_validator(mode="after")
    def _runs_fit_budget(self) -> AgentConfig:
        for name, run in (("weekly", self.weekly), ("triage", self.triage)):
            if run.max_budget_usd > self.monthly_budget_usd:
                raise ValueError(f"agent.{name}.max_budget_usd exceeds the monthly budget")
        days = self.weekday if isinstance(self.weekday, list) else [self.weekday]
        if not days or len(set(days)) != len(days):
            raise ValueError("agent.weekday: give at least one day, each once")
        return self

    @property
    def days(self) -> str:
        """The scheduled days as a cron day-of-week field, e.g. `wed,sun`."""
        return self.weekday if isinstance(self.weekday, str) else ",".join(self.weekday)


class EvaluatorConfig(StrictModel):
    """Holdout evaluator budget and research cutoff (§9.4)."""

    max_evaluations_per_month: int = Field(default=4, ge=0)
    research_cutoff_months: int = Field(default=6, ge=1)
    # pass rules on the holdout (costs on): an absolute Sharpe floor, no collapse against the
    # research-period Sharpe, still profitable at 2x costs, and enough trades to mean anything
    min_sharpe: float = 0.5
    min_research_sharpe_fraction: float = Field(default=0.5, ge=0)
    min_trades: int = Field(default=10, ge=0)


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
    # Files in the manifest but gone (`data/lost_files.py`): looks again before it counts, and the pause.
    lost_files_looks: int = Field(default=5, ge=0)
    lost_files_look_seconds: float = Field(default=2.0, ge=0)
    # Corporate actions (`sources/alpaca.py`, `corporate_actions.py`; measured 2026-12-25): Alpaca filters by
    # the day it processes an action, so requests reach from `back` days before the ex-dates to `ahead` after.
    actions_ahead_days: int = Field(default=1100, ge=0)
    actions_back_days: int = Field(default=10, ge=0)
    # The newest ex-dates are asked for again at most this often: entries come late or change.
    actions_settle_days: int = Field(default=30, ge=0)  # calendar days; 0: never again
    actions_recheck_hours: float = Field(default=4.0, gt=0)
    actions_retry_minutes: float = Field(default=30.0, ge=0)  # no repeat for so long after a failed one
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


MAX_YEARLY_FALSE_PASS = 0.10  # the owner's decision of 2026-12-22 (docs/multiple_testing_proposal.md)


class ResearchConfig(StrictModel):
    """Evaluation, robustness thresholds and the experiment registry (§7, §10)."""

    registry: Path = Path("experiments/registry.db")
    runs_dir: Path = Path("experiments/runs")  # per-run artifacts: config, daily equity, fills, trades
    reports_dir: Path = Path("reports/runs")
    benchmark: str = "SPY"
    periods_per_year: int = Field(default=252, ge=1)  # annualization (daily returns)
    cost_stress_multiplier: float = Field(default=2.0, ge=1)
    bootstrap_samples: int = Field(default=1000, ge=10)
    bootstrap_block_days: int = Field(default=5, ge=1)
    confidence: float = Field(default=0.90, gt=0, lt=1)  # two-sided interval for bootstrap CIs
    random_entry_samples: int = Field(default=500, ge=10)
    random_entry_percentile: float = Field(default=95.0, gt=0, lt=100)
    delay_bars: int = Field(default=1, ge=1)
    # Delay test: a delayed Sharpe below this fraction of the original counts as a collapse.
    delay_min_retention: float = Field(default=0.25, ge=0, le=1)
    top_days: int = Field(default=5, ge=1)
    top_days_max_share: float = Field(default=0.5, gt=0)  # flag: top days' share of total profit above this
    min_positive_month_share: float = Field(default=0.5, ge=0, le=1)
    plateau_min_ratio: float = Field(default=0.5, ge=0, le=1)  # neighbours' Sharpe / best Sharpe
    # No longer read: the deflated Sharpe is information only (SPEC §7.2). Kept so that stored run configs
    # still load for `wf reproduce` and configs keep their hashes.
    min_deflated_sharpe: float = Field(default=0.95, gt=0, lt=1)
    # A run notes a holding without a trade in the market for more sessions than this (halted or delisted).
    # It changes no result, so it isn't part of a run's config hash.
    stale_after_sessions: int = Field(default=10, ge=1)


class StudyBudgetConfig(StrictModel):
    """The yearly error budget for main tests (§7.2). Fixed for a calendar year: the registry refuses a
    registration whose settings differ from those of the year's first one. Not part of a run's resolved
    config, so it changes no run's hash."""

    start: date = date(2027, 1, 1)  # no main test before this day (UTC)
    points_per_year: int = Field(default=200, ge=1)
    point_probability: float = Field(default=0.0005, gt=0, lt=1)  # false-pass chance one point buys
    prices: tuple[int, ...] = Field(default=(1, 3, 10), min_length=1)  # what a main test may cost
    min_sessions: int = Field(default=252, ge=30)  # smaller samples can't pass
    min_events: int = Field(default=30, ge=2)  # separate trades or event dates
    full_events: int = Field(default=100, ge=2)  # with fewer, t is judged with the number of events
    lags: int = Field(default=5, ge=1)  # sessions of dependence the standard error allows for
    error_factor: float = Field(default=1.10, ge=1)  # the standard error is multiplied by this
    rare_loss_sessions: int = Field(
        default=2, ge=1
    )  # added with the declared largest loss, if gains are capped
    # Above this autocorrelation at any of the lags, returns aren't marked to market daily: no pass
    max_autocorrelation: float = Field(default=0.40, gt=0, lt=1)
    market: str = Field(default="SPY", min_length=1)  # exposure to it never counts as gain
    bonds: str = Field(default="TLT", min_length=1)  # nor exposure to these long Treasury bonds
    bonds_start: date = date(2002, 7, 31)  # its first daily return in our prices: no main test before
    # A strategy must also beat always holding its average positions (`research/holding.py`).
    # If the difference varies less than this share of its own returns, it is just holding: no gain
    min_active_share: float = Field(default=0.05, gt=0, lt=1)
    # That average leaves out this many sessions after the day compared: a rise that made the rule buy isn't
    # held against it. Not enough for rules whose look-back plus holding time is more than a year, or that
    # wait for a price: too strict on winners, too kind on losers
    holding_gap_sessions: int = Field(default=252, ge=0)
    # 3-month T-bill yields for main tests against cash: percent on a discount basis, by date, from the US
    # Treasury (`data/sources/treasury.py`; the nightly refresh keeps the file current)
    bill_yields: str = Field(default="data/reference/bill_rates.parquet", min_length=1)
    bill_column: str = Field(default="bill_13w", min_length=1)
    bill_max_age_days: int = Field(default=7, ge=1)  # an older yield is a gap in the file: refused
    edge_days: int = Field(default=10, ge=0)  # the sample may start or end this far inside its declared dates
    required_bars: tuple[str, ...] = ("cost_stress",)  # every study must hold these: profitable at 2x costs

    @model_validator(mode="after")
    def _within_the_approved_budget(self) -> StudyBudgetConfig:
        if self.points_per_year * self.point_probability > MAX_YEARLY_FALSE_PASS * (1 + 1e-9):
            raise ValueError(f"the yearly budget may not exceed {MAX_YEARLY_FALSE_PASS:.0%}")
        if min(self.prices) < 1 or max(self.prices) > self.points_per_year:
            raise ValueError("prices must lie between 1 and points_per_year")
        return self


class ReserveConfig(StrictModel):
    """The half of the mid and small caps set aside for main tests (§9.4, `data/reserve.py`). Not part of a
    run's resolved config, so it changes no run's hash. Never change text or share: that would redraw."""

    text: str = Field(
        default="walkforward reserve 2026-12-22", min_length=1
    )  # hashed with the company number
    share: float = Field(default=0.5, gt=0, lt=1)
    table: Path = Path("reserve/assignment.parquet")  # under `data.root`
    founding_sha256: str | None = None  # hash of the first draw; a table with another one is refused
    # a reserved company stays open this many months after it was last in the large band or the top 100
    keep_open_months: int = Field(default=24, ge=1)
    # sessions after its opening from which feature rows no longer hold prices from before (longest windows:
    # 200 sessions in the daily set, 20 in the intraday one)
    daily_feature_sessions: int = Field(default=210, ge=1)
    intraday_feature_sessions: int = Field(default=30, ge=1)


class RiskLimits(StrictModel):
    """Pre-trade risk limits for one paper sleeve (§12.2). The risk module vetoes any order beyond them."""

    max_position_fraction: float = Field(default=0.10, gt=0, le=1)  # of account equity, after the order
    max_order_value: float = Field(default=15_000.0, gt=0)  # dollars per order
    max_orders_per_minute: int = Field(default=30, ge=1)
    max_gross_exposure: float = Field(default=1.0, gt=0, le=1)  # 1x: no leverage, even on a margin account
    price_collar: float = Field(default=0.03, gt=0, lt=1)  # limit price at most 3% from the last trade
    max_daily_loss: float = Field(default=0.03, gt=0, lt=1)  # fraction of start-of-day equity: flatten, halt
    # Opt-in: the gross check counts working sells sent for the same session (e.g. the rebalance's exits,
    # sent before its buys) as filled. Off: every held share counts until its sell fills.
    net_pending_sells: bool = False

    @model_serializer(mode="wrap")
    def _drop_default_net_pending_sells(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave `net_pending_sells` out when off, so sleeve configs from before it keep their hashes."""
        data: dict[str, Any] = handler(self)
        if not data.get("net_pending_sells"):
            data.pop("net_pending_sells", None)
        return data


class LiveOrderType(StrEnum):
    """How a sleeve's orders reach the market (§12.2: marketable limits rather than market orders)."""

    LIMIT_ON_OPEN = "limit_on_open"  # opening auction (TIF opg), like the backtest's next-open fill
    MARKETABLE_LIMIT = "marketable_limit"  # limit a little through the last price, TIF day


class HoldingException(StrictModel):
    """A paper sleeve's leave to hold longer than TRADING_MAX_HOLDING_DAYS. `SleeveConfig` accepts it for the
    municipal New Year sleeve only; run configs, shadows, the champion and live trading have no such field."""

    max_holding_days: int = Field(gt=TRADING_MAX_HOLDING_DAYS, le=HOLDING_EXCEPTION_DAYS)
    approved: date  # when the owner approved it


class BuyAfterSells(StrictModel):
    """Purchases that at `paper.submit_time` don't fit beside the shares still held wait for the sales. Once a
    minute after the open each goes through every risk check again; `paper.fill_check_time` cancels the rest.
    """

    first_minute: int = Field(default=1, ge=1, le=60)  # minutes after the open; the calendar gives the open
    last_minute: int = Field(default=10, ge=1, le=60)  # nothing new is sent after this minute

    @model_validator(mode="after")
    def _in_order(self) -> BuyAfterSells:
        if self.first_minute > self.last_minute:
            raise ValueError("first_minute must not be after last_minute")
        return self


class SleeveConfig(StrictModel):
    """One strategy trading one Alpaca paper account (§8.1). Each sleeve has its own keys and OMS."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")
    strategy_config: Path  # a configs/strategies/*.yaml file
    feed: Feed  # the feed its live decisions use (and its shadow replay)
    start: date  # first session of forward tracking
    keys: str = "ALPACA"  # env prefix of its paper keys: <keys>_API_KEY / <keys>_SECRET_KEY
    order_type: LiveOrderType
    limit_offset_bps: float = Field(default=10.0, ge=0)  # marketable limit: this far through the last price
    enabled: bool = True  # off: tracked as a shadow only
    risk: RiskLimits = RiskLimits()
    # intraday: step the strategy every N minutes of the session (its decision grid), not every minute;
    # reconciliation, the loss check and the end-of-day flatten still run every cycle
    poll_minutes: int = Field(default=1, ge=1)
    holding_exception: HoldingException | None = None
    # Daily sleeves, opt-in. The replay this sleeve is compared with then counts sales first
    # (`PortfolioConfig.net_pending_sells`). No risk limit changes.
    buy_after_sells: BuyAfterSells | None = None

    @property
    def purchase_rule(self) -> str:
        """How its account treats purchases that need the room of shares being sold."""
        if self.buy_after_sells is not None:
            return "buy_after_sells"
        return "net_pending_sells" if self.risk.net_pending_sells else "sales_still_count"

    def purchase_options(self, timeframe: Timeframe) -> dict[str, bool]:
        """`purchase_rule` as `PortfolioConfig` options for a replay. An account that counts shares being
        sold gets `gross_counts_pending`. So does a strategy on minute bars under `buy_after_sells`, which
        only daily sleeves can use."""
        rule = self.purchase_rule
        net = rule == "net_pending_sells" or (rule == "buy_after_sells" and not timeframe.is_intraday)
        return {"net_pending_sells": net, "gross_counts_pending": not net}

    @model_serializer(mode="wrap")
    def _drop_unset_options(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave the two options out when unset, so configs without them keep their hashes."""
        data: dict[str, Any] = handler(self)
        for option in ("holding_exception", "buy_after_sells"):
            if data.get(option) is None:
                data.pop(option, None)
        return data

    @model_validator(mode="after")
    def _waits_with_day_limits(self) -> SleeveConfig:
        if self.buy_after_sells is not None and self.order_type is not LiveOrderType.MARKETABLE_LIMIT:
            raise ValueError(f"{self.name}: buy_after_sells sends after the open: it needs marketable_limit")
        if self.buy_after_sells is not None and self.risk.net_pending_sells:
            raise ValueError(
                f"{self.name}: either buy_after_sells or risk.net_pending_sells: with sales counted before "
                "they fill, nothing waits for them"
            )
        return self

    @model_validator(mode="after")
    def _one_exception(self) -> SleeveConfig:
        allowed = (HOLDING_EXCEPTION_NAME, HOLDING_EXCEPTION_KEYS)
        if self.holding_exception is not None and (self.name, self.keys) != allowed:
            raise ValueError(
                f"{self.name} ({self.keys}): only the paper sleeve {allowed[0]} on {allowed[1]} may have a "
                "holding_exception"
            )
        return self


class ShadowConfig(StrictModel):
    """A strategy run on forward data through the simulated broker, without orders (§8.1)."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")
    strategy_config: Path
    feed: Feed
    start: date


class ModelShadowConfig(StrictModel):
    """A registered model version run on forward data (§8.1): nightly features and predictions with
    the training code, scored once outcomes are known (forward IC and the label-based trade simulation
    at 1x/1.5x/2x costs, as in research)."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")
    # a folder in experiments/models/ (the registry's model version), or `latest:<model config name>` to
    # follow the retrainer's newest version of that config
    model_version: str
    start: date  # first forward session
    lookback_sessions: int = Field(default=25, ge=1)  # history each night's features need (20-day features)


class ReviewConfig(StrictModel):
    """The deterministic daily review (§9.1): fixed anomaly rules, no LLM."""

    run_at: time = time(17, 30)  # ET, after the runner's (16:30) and collector's (16:40) end-of-day jobs
    reports_dir: Path = Path("reports/review")
    slippage_mean_bps: float = Field(default=10.0, gt=0)  # a sleeve's mean marketable slippage above this
    slippage_fill_bps: float = Field(default=50.0, gt=0)  # any single fill this far from its decision price
    pnl_low_percentile: float = Field(default=0.01, ge=0, lt=0.5)  # a day outside its backtest's band
    pnl_high_percentile: float = Field(default=0.99, gt=0.5, le=1)
    drift_mean_shift: float = Field(default=0.5, gt=0)  # |mean - training mean| / training std of predictions
    drift_std_ratio_low: float = Field(default=0.5, gt=0)  # prediction spread vs training spread
    drift_std_ratio_high: float = Field(default=2.0, gt=1)
    ic_window: int = Field(default=20, ge=2)  # forward IC over the last N sessions...
    ic_min_sessions: int = Field(default=10, ge=2)  # ...once there are at least this many...
    ic_tstat: float = -2.0  # ...flagged when its t-statistic is below this
    tracking_gap: float = Field(default=0.01, gt=0)  # |paper - simulated| equity as a fraction
    retrainer_silent_minutes: float = Field(default=15.0, gt=0)  # no heartbeat of the retrainer for longer
    digest_path: Path = Path("data/research/context/weekly_digest.md")  # what the agent reads first
    digest_weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = "sat"
    digest_hour: int = Field(default=6, ge=0, le=23)


class RetrainerJobMinutes(StrictModel):
    """How long each of the retrainer's long jobs may beat (the merge takes seconds and doesn't)."""

    retrain: float = Field(default=720, gt=0)
    snapshot: float = Field(default=120, gt=0)
    data_refresh: float = Field(default=120, gt=0)


class RetrainConfig(StrictModel):
    """The deterministic retrainer (§17 milestone 6): same configs and seeds, newer data, new versions."""

    configs: list[Path] = Field(default_factory=list)  # model configs to retrain on schedule
    weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = "sat"  # first such day of the month
    hour: int = Field(default=6, ge=0, le=23)  # local time (paper.timezone)
    # The heartbeat of a job stops after this long, even if it still reports progress: far above what it
    # takes. Only shown (Docker, dashboard, daily review); nothing stops a job. The backup has its own limit
    job_minutes: RetrainerJobMinutes = Field(default_factory=RetrainerJobMinutes)


class PromotionConfig(StrictModel):
    """Champion/challenger gates on forward data (§8.3). Paper only."""

    champion_sleeve: str = "xs_reversal_long"  # the sleeve whose strategy is the champion
    state_file: Path = Path("data/live/champion.yaml")
    cash_config: Path = Path("configs/strategies/cash.yaml")  # after a demotion with no previous champion
    # A challenger is judged once, on exactly its first `look_sessions` sessions after its research pass;
    # at least 40, the eight weeks a swing strategy needed before (2026-12-22)
    look_sessions: int = Field(default=252, ge=40)
    min_overlap: float = Field(default=0.95, gt=0, le=1)  # share of them the champion's account must have
    min_trades: int = Field(default=100, ge=0)
    confidence: float = Field(default=0.90, gt=0, lt=1)  # bootstrap confidence of beating the champion
    range_low: float = Field(default=0.05, ge=0, lt=1)  # forward Sharpe must sit inside the backtest's
    range_high: float = Field(default=0.95, gt=0, le=1)  # bootstrap range for the same number of sessions
    demote_percentile: float = Field(default=0.05, ge=0, lt=1)  # champion's forward return below this: demote
    max_drawdown: float = Field(default=0.15, gt=0, lt=1)  # champion's forward drawdown beyond this: demote
    min_sessions_demotion: int = Field(default=10, ge=1)  # judge the champion only after this many sessions
    bootstrap_samples: int = Field(default=2000, ge=100)
    block_days: int = Field(default=5, ge=1)
    seed: int = 7
    # Opt-in: the strategy shadows' replays check purchases by the rule of the champion's paper sleeve
    # (`SleeveConfig.purchase_rule`). The rule is then part of a challenger's clock: a change restarts it.
    same_purchase_rule: bool = False
    # Opt-in: strategy config name -> run ID of the backtest its demotion is judged against; else the newest
    # human backtest of that name
    demotion_runs: dict[str, str] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def _drop_options_that_are_off(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave the two options out when off, so configs from before them keep their hashes."""
        data: dict[str, Any] = handler(self)
        for option in ("same_purchase_rule", "demotion_runs"):
            if not data.get(option):
                data.pop(option, None)
        return data


class PaperConfig(StrictModel):
    """Paper trading: sleeves, shadows, schedule and guards (§8, §12.2)."""

    state_dir: Path = Path("data/live")  # OMS databases, strategy state, decisions, shadow results
    logs_dir: Path = Path("logs")
    timezone: str = "America/New_York"
    decision_time: time = time(16, 20)  # daily sleeves decide after the close, once SIP bars are final
    # A daily decision whose data can't be read (a busy database file, a lost connection) is tried again.
    # The one job worker waits meanwhile. If Alpaca can't be reached at all, its own retries come on top: two
    # daily sleeves took 7 min in a rehearsal, longer than the 180 s health check (unhealthy, not restarted).
    decision_attempts: int = Field(default=4, ge=1, le=5)
    decision_retry_seconds: float = Field(default=30.0, gt=0, le=30)
    warmup_time: time = time(9, 0)  # intraday sleeves load their warm-up history before the open
    submit_time: time = time(9, 20)  # daily sleeves send their orders for the open (Alpaca opg cutoff 09:28)
    # Before the orders go out, Alpaca is asked for splits and new symbols of their stocks. Longest wait per
    # sleeve, and never past 09:27, the job's latest start. Without an answer the orders go out unchecked.
    split_check_seconds: float = Field(default=10.0, gt=0, le=60)
    # An exit stopped for that goes out this many sessions after the ex-date, unless the price shows a reverse
    # split the broker hasn't entered, or there is no close since it.
    split_stop_sessions: int = Field(default=3, ge=1, le=5)
    fill_check_time: time = time(9, 45)
    # Daily sleeves: an order a missed morning left unsent gets a new limit only if the new close is within
    # these multiples of the old one. Beyond them it may be a split (2:1 gives 0.5, 1:10 gives 10), and the
    # order's number of shares would be wrong. Not a risk limit: those apply to every order as before.
    late_price_low: float = Field(default=0.75, gt=0, lt=1)
    late_price_high: float = Field(default=1.33, gt=1)
    eod_time: time = time(16, 30)  # reconciliation, shadow comparison, daily summary
    # The replay a paper sleeve is compared with checks its purchases as the risk check does
    # (`PortfolioConfig.gross_counts_pending`), unless its run config has `net_pending_sells`.
    replay_gross_counts_pending: bool = False
    reconcile_minutes: int = Field(default=15, ge=1)
    # Intraday loop: poll at this second of every minute. The bar that has just ended counts as complete 5 s
    # after its end (`LiveBars`): any earlier, and it would wait for the next poll.
    poll_second: int = Field(default=8, ge=6, le=30)
    stale_bar_seconds: int = Field(default=180, ge=30)  # intraday: newest bar older than this blocks trading
    # intraday: wait this long for the broker to confirm a cancel before sending a new order in that
    # symbol (shares held by an open stop make an exit sell fail); unconfirmed -> retried next bar
    cancel_confirm_seconds: float = Field(default=5.0, ge=0)
    max_clock_drift_seconds: float = Field(default=5.0, gt=0)
    # only a warning, once a day per kind of check, so that a person can set the clock before a sleeve halts
    # at the limit above
    warn_clock_drift_seconds: float = Field(default=3.0, gt=0)
    clock_check_times: list[time] = Field(default_factory=lambda: [time(7, 30), time(19, 0)], min_length=1)
    # reconciliation: regulatory fees on sales (SEC ~0.28 bps + FINRA TAF) the ledger does not model;
    # the broker's cash may be this much of all sales below ours without a warning
    sell_fee_bps: float = Field(default=0.5, ge=0)
    # expected capacity limits (e.g. ORB's 10th position fills the gross cap): logged and counted in
    # the daily summary instead of an alert per refused order
    quiet_veto_rules: list[str] = Field(default_factory=lambda: ["gross"])
    # watchdog: a job still running after this long gets every thread's stack written to
    # <logs_dir>/stalls.log and a critical alert (the intraday loop normally takes well under a minute;
    # the end-of-day job several minutes)
    stall_seconds: dict[str, float] = Field(default_factory=lambda: {"intraday": 180.0, "heartbeat": 120.0})
    default_stall_seconds: float = Field(default=3600.0, gt=0)
    # fallback dump (faulthandler, no GIL needed) this long after the limit if the Python watchdog could
    # not run; it reads frames unlocked, so it may only fire when nothing else can run Python
    stall_fallback_seconds: float = Field(default=30.0, gt=0)
    parity_tolerance: float = Field(default=1e-9, ge=0)  # relative, live vs historical: counted beyond this
    # ... and alerted when a price differs by more than `parity_alert_bps`, or a signal also by more than
    # `parity_alert_sd` of its own standard deviation during the session
    parity_alert_bps: float = Field(default=5.0, ge=0)
    parity_alert_sd: float = Field(default=0.25, ge=0)
    sleeves: list[SleeveConfig] = Field(default_factory=list)
    shadows: list[ShadowConfig] = Field(default_factory=list)
    model_shadows: list[ModelShadowConfig] = Field(default_factory=list)
    max_challengers: int = Field(default=3, ge=0)  # shadows + model shadows (§8.1)
    promotion: PromotionConfig = PromotionConfig()

    @model_validator(mode="after")
    def _clock_warning_comes_first(self) -> PaperConfig:
        if self.warn_clock_drift_seconds >= self.max_clock_drift_seconds:
            raise ValueError(
                f"warn_clock_drift_seconds ({self.warn_clock_drift_seconds:g}) must be below "
                f"max_clock_drift_seconds ({self.max_clock_drift_seconds:g})"
            )
        return self

    @model_validator(mode="after")
    def _unique(self) -> PaperConfig:
        names = [s.name for s in self.sleeves] + [s.name for s in self.shadows]
        names += [m.name for m in self.model_shadows]
        challengers = len(self.shadows) + len(self.model_shadows)
        if challengers > self.max_challengers:
            raise ValueError(
                f"{challengers} challengers (shadows + model shadows); at most {self.max_challengers}"
            )
        if len(names) != len(set(names)):
            raise ValueError(f"paper sleeve/shadow names must be unique: {names}")
        keys = [s.keys for s in self.sleeves if s.enabled]
        if len(keys) != len(set(keys)):
            raise ValueError("each enabled sleeve needs its own paper account (keys prefix)")
        champion = self.promotion.champion_sleeve
        if any(s.holding_exception is not None and s.name == champion for s in self.sleeves):
            raise ValueError(f"{champion}: the champion sleeve can't have a holding_exception")
        if self.promotion.same_purchase_rule and champion not in [s.name for s in self.sleeves]:
            raise ValueError(f"same_purchase_rule needs the champion's sleeve: {champion} isn't configured")
        return self


class EventsConfig(StrictModel):
    """Event-driven intraday research: the opening scan (`wf events scan`, `walkforward/events/`)."""

    minutes: int = Field(
        default=15, ge=1, le=120
    )  # the opening window: a row is known this long after the open
    lookback: int = Field(default=20, ge=2)  # earlier sessions averaged for the relative-volume base
    feed: Feed = Feed.IEX  # the minute bars stocks trade on live (train the way you trade)
    start: date = date(2020, 7, 27)  # first session scanned (IEX minute history begins 2020-07-27)
    # a split session whose share-basis-adjusted gap is still beyond this is flagged (a misrecorded split)
    split_gap_guard: float = Field(default=0.25, gt=0)
    store_dir: Path = Path("data/features/events")


class BackupConfig(StrictModel):
    """Encrypted backups (`wf backup`, §12.6). Off until BACKUP_DIR and BACKUP_PASSWORD are set in `.env`."""

    mount: str = "/backup"  # where docker-compose.yml mounts BACKUP_DIR
    notes_mount: str = "/backup-notes"  # ... and the optional BACKUP_NOTES_DIR (read-only)
    state_file: str = "data/backup/state.json"  # the last good backup and its row counts
    run_at: time = time(18, 15)  # local (paper.timezone), on weekdays and once on the weekend
    weekend_day: Literal["sat", "sun"] = "sun"  # this one also holds the weekly set
    start_within_minutes: int = Field(default=180, ge=1)
    time_limit_minutes: float = Field(default=90.0, gt=0)  # then it is stopped: one worker, other jobs wait
    check_time: time = time(20, 30)  # the runner looks at the newest good backup's age, every day
    max_age_hours: float = Field(default=26.0, gt=24)
    daily: list[str] = Field(default_factory=list)  # files and folders, relative to the repo
    weekly: list[str] = Field(default_factory=list)  # also in the weekly one, with the models in use
    required: list[str] = Field(default_factory=list)  # no backup counts as good without these
    keep_daily: int = Field(default=7, ge=1)  # days, weeks and months of which the newest is kept
    keep_weekly: int = Field(default=4, ge=1)
    keep_monthly: int = Field(default=12, ge=1)
    min_free_gb: float = Field(default=5.0, ge=0)  # must stay free in the backup folder
    database_timeout_seconds: float = Field(default=120.0, gt=0)
    min_password_length: int = Field(default=16, ge=12)

    @model_validator(mode="after")
    def _plain_paths(self) -> BackupConfig:
        for path in [*self.daily, *self.weekly, *self.required]:
            if any(part in ("", ".", "..") for part in path.split("/")) or "\\" in path or ":" in path:
                raise ValueError(f"backup: {path!r} must be a path inside the repo, with forward slashes")
        if missing := sorted(set(self.required) - set(self.daily)):
            raise ValueError(f"backup.required must also be in backup.daily: {missing}")
        return self


class SystemConfig(StrictModel):
    """Top-level `configs/system.yaml`."""

    universe: UniverseConfig
    live_data: LiveDataConfig = LiveDataConfig()
    portfolio: PortfolioConfig = PortfolioConfig()
    costs: CostConfig = CostConfig()
    cost_calibration: CostCalibrationConfig = CostCalibrationConfig()
    retrain: RetrainConfig = RetrainConfig()
    review: ReviewConfig = ReviewConfig()
    execution: ExecutionConfig = ExecutionConfig()
    agent: AgentConfig
    evaluator: EvaluatorConfig = EvaluatorConfig()
    data: DataConfig = DataConfig()
    research: ResearchConfig = ResearchConfig()
    study_budget: StudyBudgetConfig = StudyBudgetConfig()
    reserve: ReserveConfig = ReserveConfig()
    events: EventsConfig = EventsConfig()
    paper: PaperConfig = PaperConfig()
    backup: BackupConfig = BackupConfig()

    @model_validator(mode="after")
    def _trading_holding_limit(self) -> SystemConfig:
        if self.portfolio.max_holding_days > TRADING_MAX_HOLDING_DAYS:
            raise ValueError(
                f"portfolio.max_holding_days is at most {TRADING_MAX_HOLDING_DAYS} here: "
                "only a research run config may set more"
            )
        return self


class WalkForwardConfig(StrictModel):
    """Rolling windows for `wf run`: choose parameters on `train_months`, trade the next `test_months`."""

    train_months: int = Field(default=24, ge=1)
    test_months: int = Field(default=6, ge=1)
    select_by: Literal["sharpe", "total_return"] = "sharpe"


# The gap an opening-event rule selects on (`walkforward/events/relative.py`): raw, or net of SPY's gap
# (market), of the sector ETF's (sector), or of beta x the sector ETF's (sector_beta).
GapBasis = Literal["raw", "market", "sector", "sector_beta"]


class EventFilter(StrictModel):
    """Opening-event runs (`walkforward/events/`): load only the opening scan's candidate sessions.

    A candidate is a scan row (known `minutes` after the open, before any entry) with |gap_k| and rvol at
    least these bounds, unflagged, and a universe member that session (`members_only`). The bounds must
    be no stricter than every swept parameter set's own entry rules, or the filter would hide trades (the
    runner checks this). Every session is still simulated (a clock symbol keeps flat days in the returns)."""

    minutes: int = Field(ge=1, le=120)
    min_abs_gap: float = Field(default=0.0, ge=0)
    min_rvol: float = Field(default=0.0, ge=0)
    members_only: bool = True
    clock_symbol: str = "SPY"  # loaded every session, so daily equity covers days without events
    # which gap `min_abs_gap` applies to: the raw gap, or the gap net of the market's / sector ETF's
    # (`walkforward/events/relative.py`); must match the strategy's own `gap_basis`
    gap_basis: GapBasis = "raw"
    # opt-in: only sessions that are the first to trade after an earnings filing (8-K Item 2.02 accepted
    # before the open), from the store this earnings config names; known before the session starts
    earnings_config: Path | None = None

    @model_serializer(mode="wrap")
    def _drop_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave `gap_basis` out when raw and `earnings_config` when unset, so event configs from before
        them keep their hashes."""
        data: dict[str, Any] = handler(self)
        if data.get("gap_basis") == "raw":
            data.pop("gap_basis", None)
        if data.get("earnings_config") is None:
            data.pop("earnings_config", None)
        return data


class IntradayEntry(StrictModel):
    """Daily-signal runs that enter intraday (`research/intraday_entry.py`): the daily bars become an auction
    bar at each open and a close bar at each close, and minute bars of `feed` from open + 1 minute to
    open + `minutes` are loaded only for the names the strategy could pick at the previous close (every
    swept parameter set), plus `clock_symbol` every session. Minute volume is scaled to the market's with
    SIP over `feed` daily volume averaged over the previous `scale_lookback` sessions."""

    minutes: int = Field(default=30, ge=2, le=390)
    feed: Feed = Feed.IEX
    clock_symbol: str = "SPY"
    scale_lookback: int = Field(default=20, ge=1)


class LongHold(StrictModel):
    """A research run's request to hold longer than RESEARCH_MAX_HOLDING_DAYS (§4). Never traded."""

    max_holding_days: int = Field(gt=RESEARCH_MAX_HOLDING_DAYS)  # at most what LONG_HOLDS allows


class LongHoldLimits(StrictModel):
    """`configs/long_holds.yaml`."""

    max_holding_days: int = Field(gt=RESEARCH_MAX_HOLDING_DAYS)
    note_below_blocks: int = Field(ge=2)  # fewer bootstrap blocks than this get a note
    min_rounds: int = Field(ge=2)  # with one round, resampling blocks as long as the hold changes nothing


class RunConfig(StrictModel):
    """One strategy experiment: a file in `configs/strategies/` (§10)."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")
    description: str = ""
    strategy: str
    params: dict[str, Any] = Field(default_factory=dict)
    symbols: str = "core"  # core | universe | comma-separated list
    timeframe: Timeframe = Timeframe.DAY1
    feed: Feed = Feed.SIP
    start: date
    end: date | None = None  # None: the research cutoff (§9.4)
    seed: int = 0
    warmup_sessions: int = Field(default=0, ge=0)  # history loaded before start for indicators; no trading
    portfolio: dict[str, Any] = Field(default_factory=dict)  # overrides of system.yaml portfolio:
    costs: dict[str, Any] = Field(default_factory=dict)  # overrides of system.yaml costs:
    sweep: dict[str, list[Any]] = Field(default_factory=dict)  # parameter grid (sensitivity, walk-forward)
    walk_forward: WalkForwardConfig = WalkForwardConfig()
    events: EventFilter | None = None  # opening-event runs: only candidate sessions are loaded
    intraday_entry: IntradayEntry | None = None  # daily signal, intraday entries (minute bars at entries)
    long_hold: LongHold | None = None  # research only: holds of weeks to months

    @model_serializer(mode="wrap")
    def _drop_unset_events(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave `events`, `intraday_entry` and `long_hold` out when unset, so configs from before them keep
        their hashes (strategy versions, run IDs)."""
        data: dict[str, Any] = handler(self)
        for key in ("events", "intraday_entry", "long_hold"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    @model_validator(mode="after")
    def _check(self) -> RunConfig:
        if self.end is not None and self.end < self.start:
            raise ValueError("end is before start")
        empty = [k for k, v in self.sweep.items() if not v]
        if empty:
            raise ValueError(f"sweep values must be non-empty: {empty}")
        days = self.portfolio.get("max_holding_days")
        if isinstance(days, int) and days > RESEARCH_MAX_HOLDING_DAYS:
            raise ValueError(
                f"portfolio.max_holding_days is at most {RESEARCH_MAX_HOLDING_DAYS}: a research run asks for "
                f"more with long_hold: {{max_holding_days: {days}}}"
            )
        PortfolioConfig.model_validate(self.portfolio)  # unknown keys / bad values fail here
        CostConfig.model_validate(self.costs)
        daily_only = self.events is None and self.timeframe is Timeframe.DAY1
        if self.intraday_entry is not None and not daily_only:
            raise ValueError("intraday_entry runs use daily bars (timeframe 1Day) and no events block")
        if self.long_hold is not None:
            if "max_holding_days" in self.portfolio:
                raise ValueError("set the holding limit once: long_hold or portfolio.max_holding_days")
            if not daily_only or self.intraday_entry is not None:
                # event runs load single sessions only, so a hold would have no prices in between
                raise ValueError(
                    "long_hold is for daily bars (timeframe 1Day), without events or intraday_entry"
                )
        return self

    def refuse_long_hold(self, what: str, why: str) -> None:
        """For everything that can't handle a `long_hold` yet."""
        if self.long_hold is not None:
            days = self.long_hold.max_holding_days
            raise ValueError(f"{self.name}: {what} can't take a long_hold ({days} sessions): {why}")

    def resolved_portfolio(self, base: PortfolioConfig) -> PortfolioConfig:
        return PortfolioConfig.model_validate({**base.model_dump(), **self.portfolio})

    def trading_portfolio(self, base: PortfolioConfig) -> PortfolioConfig:
        """`resolved_portfolio` for paper sleeves, live and shadows: refuses a hold only research may test."""
        self.refuse_long_hold("trading", f"research only, trading holds at most {TRADING_MAX_HOLDING_DAYS}")
        portfolio = self.resolved_portfolio(base)
        if portfolio.max_holding_days > TRADING_MAX_HOLDING_DAYS:
            raise ValueError(
                f"{self.name}: max_holding_days {portfolio.max_holding_days} is research only "
                f"(trading holds at most {TRADING_MAX_HOLDING_DAYS} sessions)"
            )
        return portfolio

    def sleeve_portfolio(self, base: PortfolioConfig, sleeve: SleeveConfig) -> PortfolioConfig:
        """`trading_portfolio` for a paper sleeve, with its holding exception if it has one."""
        portfolio = self.trading_portfolio(base)
        exception = sleeve.holding_exception
        if exception is None:
            return portfolio
        if (sleeve.name, self.name, self.strategy) != (HOLDING_EXCEPTION_NAME,) * 3:
            raise ValueError(
                f"{sleeve.name}: its holding_exception is for {HOLDING_EXCEPTION_NAME}, "
                f"not for {self.name} ({self.strategy})"
            )
        # model_copy: PortfolioConfig itself refuses this many days, for every other user of it
        return portfolio.model_copy(update={"max_holding_days": exception.max_holding_days})

    def resolved_costs(self, base: CostConfig) -> CostConfig:
        costs = CostConfig.model_validate({**base.model_dump(), **self.costs})
        if costs.tiers_file is None or costs.tiered is not None:
            return costs
        table = load_config(costs.tiers_file, TieredCosts)
        return costs.model_copy(update={"tiered": table})


log = logging.getLogger(__name__)
M = TypeVar("M", bound=BaseModel)
AUTHOR_VARIABLE = "WF_AUTHOR"  # who runs this; the agent's image and its launcher set "agent"
AGENT_AUTHOR = "agent"
COST_SOURCES = ("sip_quotes", "live_fills")  # real prices: full-market quotes, or fills with real money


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


def load_run_config(path: Path) -> RunConfig:
    """Load a strategy run config (`configs/strategies/*.yaml`)."""
    return load_config(path, RunConfig)


# ---------------------------------------------------------------- costs below the rules (SPEC 3.3)
COST_TABLES = Path("configs/costs")  # protected: the only tables a run may name
APPROVED_LOWER = COST_TABLES / "approved_lower.yaml"
# A band of a universe with several (`us_broad:mid`, `us_broad:mid+core`), as `normal_symbols` writes it
BAND_SPEC = re.compile(r"^(?P<band>(?P<name>[a-z][a-z0-9_]*):(?P<key>[a-z][a-z0-9_]*))(?P<core>\+core)?$")
LIQUID_BAND = "large"  # every other band needs a table: the flat half-spread is only fair for the most liquid
AUCTION_MINUTES = 2  # an `intraday_entry` this short is there for the open and close points


class _ApprovedLower(StrictModel):
    name: str
    config_hash: str
    reason: str = Field(min_length=1)


class _ApprovedLowerFile(StrictModel):
    approved: list[_ApprovedLower]


@dataclass(frozen=True)
class LowCosts:
    """What a run charges less than the rules (`what`), and why a person allowed it (`approved`)."""

    what: str = ""
    approved: str = ""

    @property
    def allowed(self) -> bool:
        return not self.what or bool(self.approved)

    def refusal(self) -> str:
        return f"costs below the rules: {self.what}"


NO_LOW_COSTS = LowCosts()
LOW_COSTS_HINT = f"raise them, or have a person add this exact config to {APPROVED_LOWER.as_posix()}"


def normal_symbols(spec: str) -> str:
    """A run's `symbols` as they are compared everywhere: the data service and the cost rules must agree."""
    return spec.strip().lower()


def system_costs() -> CostConfig:
    """The system's costs with the approved table by symbol: the floor for every run. The code's defaults
    without a system config here."""
    return system_or_defaults()[0].costs if DEFAULT_SYSTEM_CONFIG.exists() else CostConfig()


@lru_cache(maxsize=32)
def _table_by_time(file: Path, changed: int) -> bool:
    """`changed`: the file's time stamp, so that an edited table is read again."""
    return load_config(file, TieredCosts).time_of_day is not None


def _wrong_table(run: Mapping[str, Any], file: Path, tiered: Mapping[str, Any] | None) -> str:
    """Why this table doesn't belong to the run's bars; empty if it does. `tiered`: its stored contents.

    A daily bar has no time and would pay the first bucket, which is cheaper than the daily table's opening
    price. Minute bars after the open would pay the daily table's plain spread, which is too low there."""
    if tiered is not None:
        by_time = tiered.get("time_of_day") is not None
    else:
        by_time = _table_by_time(file, file.stat().st_mtime_ns)
    entry = run.get("intraday_entry")
    minutes = Timeframe(run.get("timeframe") or Timeframe.DAY1).is_intraday or (
        entry is not None and entry["minutes"] > AUCTION_MINUTES
    )
    if by_time and not minutes and entry is None:
        return f"the table by time of day on daily bars ({file.as_posix()})"
    if minutes and not by_time:
        return f"a run on minute bars needs a table by time of day, not {file.as_posix()}"
    return ""


def _below(
    costs: Mapping[str, Any],
    run: Mapping[str, Any],
    base: CostConfig,
    tiered: Mapping[str, Any] | None = None,
) -> list[str]:
    """Where a run's `costs` charge less than `base`. A NaN counts as less."""
    own = CostConfig.model_validate({**base.model_dump(), **costs})
    out = []
    for name in (
        "half_spread_bps", "multiplier", "participation_penalty_bps", "commission_per_share",
        "borrow_fee_annual",
    ):  # fmt: skip
        if not getattr(own, name) >= getattr(base, name):
            out.append(f"{name} {getattr(own, name):g} below {getattr(base, name):g}")
    if own.participation_threshold > base.participation_threshold:
        out.append(
            f"participation_threshold {own.participation_threshold:g} above {base.participation_threshold:g}"
        )
    if "half_spread_by_symbol" in costs:
        for symbol in sorted({*base.half_spread_by_symbol, *own.half_spread_by_symbol}):
            if not own.half_spread_for(symbol) >= base.half_spread_for(symbol):
                out.append(f"{symbol} {own.half_spread_for(symbol):g} below {base.half_spread_for(symbol):g}")
        if own.tiers_file is not None and own.half_spread_by_symbol != base.half_spread_by_symbol:
            out.append("own costs by symbol beside a cost table, which they override")
    if own.tiers_file is not None and own.tiers_file.resolve().parent != COST_TABLES.resolve():
        out.append(f"cost table {own.tiers_file.as_posix()} isn't in {COST_TABLES.as_posix()}")
    elif own.tiers_file is not None and (wrong := _wrong_table(run, own.tiers_file, tiered)):
        out.append(wrong)
    if "tiered" in costs:
        out.append("a cost table written into the run config")
    band = BAND_SPEC.match(normal_symbols(str(run.get("symbols") or "")))
    if band and band["key"] != LIQUID_BAND and own.tiers_file is None:
        out.append(f"{band['band']} without a cost table")
    return out


def _approval(run: Callable[[], RunConfig]) -> str:
    """The reason a person gave for exactly this run config; empty if there is none."""
    if not APPROVED_LOWER.exists():
        return ""
    try:
        digest = config_hash(run())
    except ValidationError:
        return ""
    entries = load_config(APPROVED_LOWER, _ApprovedLowerFile).approved
    return next((e.reason for e in entries if e.config_hash == digest), "")


def low_costs(run: RunConfig, base: CostConfig) -> LowCosts:
    """Does a run config charge less than `base` (the system's costs) or name a table of its own?"""
    what = "; ".join(_below(run.costs, run.model_dump(mode="json"), base))
    return LowCosts(what, _approval(lambda: run)) if what else NO_LOW_COSTS


def stored_low_costs(config: Any, base: CostConfig | None = None, *, by_symbol: bool = False) -> LowCosts:
    """`low_costs` for a run's stored config, by `base` (default: `system_costs`; pass it for many runs). The
    resolved costs count too, so a run whose config looks right but was charged less is found. `by_symbol`:
    also the resolved costs by symbol, for a run about to be made; a stored one may be from before a change
    of the approved table. Runs without a strategy config (models, study scripts) store no cost that could
    be checked."""
    if not isinstance(config, dict) or not isinstance(run := config.get("run"), dict):
        return NO_LOW_COSTS
    base = system_costs() if base is None else base
    try:
        costs, resolved = dict(run.get("costs") or {}), dict(config.get("costs") or {})
        left_out = {"tiered"} if by_symbol else {"tiered", "half_spread_by_symbol"}
        paid = {k: v for k, v in resolved.items() if k not in left_out}
        table = resolved.get("tiered")
        found = [*_below(costs, run, base, table), *_below({**costs, **paid}, run, base, table)]
        for symbol, cost in dict(resolved.get("half_spread_by_symbol") or {}).items():
            if not float(cost) > 0:
                found.append(f"{symbol} {float(cost):g} is no cost")
        what = "; ".join(dict.fromkeys(found))
    except (ValidationError, TypeError, ValueError, KeyError, OSError):
        what = "the stored costs can't be read"
    return LowCosts(what, _approval(lambda: RunConfig.model_validate(run))) if what else NO_LOW_COSTS


_Bps = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


class CostTableError(ValueError):
    """The approved cost table can't be used: what a trade costs is unknown."""


class _CostTable(StrictModel):
    """An approved `calibration_file`. A mistake in it is an error: it would change what every run costs."""

    source: str
    approved_by: str
    half_spread_by_symbol: dict[StrictStr, _Bps] = Field(min_length=1)


def _why_ignored(data: Mapping[str, Any]) -> str | None:
    if data.get("source") in COST_SOURCES and str(data.get("approved_by") or "").strip():
        return None
    return f"it needs `source` ({' or '.join(COST_SOURCES)}) and `approved_by`"


def ignored_cost_table(costs: CostConfig) -> str | None:
    """Why the cost table that lies at `calibration_file` doesn't count; None if it does or there is none."""
    file = costs.calibration_file
    return None if file is None or not file.exists() else _why_ignored(load_yaml(file))


def _cost_table(file: Path) -> dict[str, float]:
    """Costs by symbol from `calibration_file`, which a person writes: only from real prices (`source`), and
    with the name of who decided it (`approved_by`). Any other file is ignored, also one that was fitted to
    paper fills: the broker simulates those, so they say nothing about what trading costs. The research
    agent's runs ignore every file: it can write to its own data folder, so it could approve one itself."""
    if os.environ.get(AUTHOR_VARIABLE) == AGENT_AUTHOR:
        log.warning("%s ignored, the default costs stay: the research agent uses no cost table", file)
        return {}
    try:
        data = load_yaml(file)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise CostTableError(f"{file}: {exc}") from exc
    if why := _why_ignored(data):
        log.warning("%s ignored, the default costs stay: %s", file, why)
        return {}
    try:
        return _CostTable.model_validate(data).half_spread_by_symbol
    except ValidationError as exc:
        wrong = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise CostTableError(f"{file}: {wrong}") from exc


def load_system_config(path: Path = DEFAULT_SYSTEM_CONFIG, *, cost_table: bool = True) -> SystemConfig:
    """Load `configs/system.yaml` (or another path), with the approved cost table if there is one."""
    system = load_config(path, SystemConfig)
    file = system.costs.calibration_file
    if not cost_table or file is None or not file.exists():
        return system
    table = _cost_table(file)
    costs = system.costs.model_copy(
        update={"half_spread_by_symbol": {**table, **system.costs.half_spread_by_symbol}}
    )
    return system.model_copy(update={"costs": CostConfig.model_validate(costs.model_dump())})


def system_or_defaults(
    load: Callable[[], SystemConfig] = load_system_config,
) -> tuple[SystemConfig, str | None]:
    """The config, and what is wrong with the cost table if it is broken: then the costs are the default ones.
    For commands that must always work, and for services that say so and open no positions."""
    try:
        return load(), None
    except CostTableError as exc:
        return load_system_config(cost_table=False), str(exc)


def config_hash(config: BaseModel) -> str:
    """Stable SHA-256 of a config's contents, for run IDs (§10)."""
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
