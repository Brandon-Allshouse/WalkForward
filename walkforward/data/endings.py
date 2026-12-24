"""What holders got when a ticker stopped trading (SPEC §3.6): one row per finished life of a member.

The engine closes a position when its ticker's life is over (`Backtest(endings=...)`) at the last close
less `loss`. This is bookkeeping after the fact: strategies never see it. The cause, first match wins:

- `known_loss`: listed in the config (`known_losses`), with its own loss: stocks halted at a price nobody
  could sell at (SIVB at $106), and mergers paid in shares worth far less than the last close (SPRT). Or none:
  a ticker change, or a deal worth the last close, that neither bars nor actions show (YHOO, now AABA);
  Rows of companies that are reserved on their last session (SPEC §9.4) are in a second file of the same form
  beside the reserve list, which neither git nor the agent has (`load_known_losses`);
- `worthless`: a worthless removal near the end; everything is lost;
- `deal`: a merger near the end; the last close is about what holders were paid;
- `rename`: a name change near the end to a ticker that goes on trading; out at the last close. A change to a
  ticker without bars (over the counter, after a bankruptcy) is `unexplained`;
- `calm`: hardly any movement over the last sessions, as when a deal's price is fixed (Alpaca lists almost
  no mergers before 2020); the last close;
- `deal_filed` / `bankruptcy`: the company's own 8-Ks show a completed deal (the last close) or a bankruptcy
  (everything is lost): `filed_endings`, a checked-in list with the filing that shows it;
- `unexplained`: everything else loses `unexplained_loss`, which is meant to err against the strategy.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Annotated, cast

import pandas as pd
import yaml
from pydantic import Field, ValidationError

from walkforward.config import StrictModel, load_config
from walkforward.data.bars import session_dates

ENDING_COLUMNS = ("symbol", "last_session", "cause", "loss")
RESERVED_LOSSES = "known_losses.yaml"  # beside the reserve list
FILED = {"deal": ("deal_filed", 0.0), "bankruptcy": ("bankruptcy", 1.0)}  # outcome in the list -> cause, loss


class KnownLoss(StrictModel):
    last_session: date
    loss: float = Field(ge=0, le=1)
    note: str = Field(min_length=1)


class KnownLosses(StrictModel):
    """The second file, `known_losses.yaml` beside the reserve list."""

    known_losses: dict[Annotated[str, Field(pattern=r"^[A-Z][A-Z.]*$")], KnownLoss]


class KnownLossesError(ValueError):
    """The reserve's known losses are missing or wrong. The text never names a company.

    Raised `from None`: the traceback of the original error would quote the row."""


class EndingsConfig(StrictModel):
    """How a finished life is settled."""

    action_window_days: int = Field(default=15, ge=0)  # an action this near the last session explains it
    calm_sessions: int = Field(default=20, ge=2)
    calm_volatility: float = Field(default=0.01, ge=0)  # standard deviation of daily returns below this
    unexplained_loss: float = Field(default=0.30, ge=0, le=1)
    known_losses: dict[str, KnownLoss] = Field(default_factory=dict)
    filed_endings: Path | None = None  # CSV: symbol, last_session, outcome, filed, accession


def read_known_losses(path: Path) -> dict[str, KnownLoss]:
    try:
        rows = load_config(path, KnownLosses).known_losses
        # YAML itself keeps the last of two equal keys
        tree = cast(yaml.MappingNode, yaml.compose(path.read_text(encoding="utf-8")))
        if len(rows) < sum(len(table.value) for _, table in tree.value):
            raise KnownLossesError(f"{path}: a ticker has two rows")
        return rows
    except KnownLossesError:
        raise
    except FileNotFoundError:
        raise KnownLossesError(f"{path} is missing") from None
    except ValidationError as exc:
        what = "; ".join(sorted({str(e["msg"]) for e in exc.errors()}))  # not the place: it holds the ticker
        raise KnownLossesError(f"{path}: {what}") from None
    except (OSError, ValueError, yaml.YAMLError) as exc:  # a YAML error would quote the line
        raise KnownLossesError(f"{path} can't be read ({type(exc).__name__})") from None


def load_known_losses(config: EndingsConfig, reserve_table: Path) -> dict[str, KnownLoss]:
    """The config's known losses, with those kept beside `reserve_table`, if it is there. Then a missing or
    damaged file is an error: its companies would silently lose `unexplained_loss`."""
    beside = reserve_table.with_name(RESERVED_LOSSES)
    if not (beside.exists() or reserve_table.exists()):
        return config.known_losses
    reserved = read_known_losses(beside)
    if both := len(reserved.keys() & config.known_losses.keys()):
        raise KnownLossesError(f"{both} tickers are in both the config's known_losses and {beside}")
    return config.known_losses | reserved


def load_filed(path: Path | None) -> dict[tuple[str, date], str]:
    """Outcome (`deal` or `bankruptcy`) of the endings that a filing explains."""
    if path is None:
        return {}
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    unknown = set(table["outcome"]) - set(FILED)
    if unknown:
        raise ValueError(f"{path}: unknown outcomes {sorted(unknown)}")
    days = [date.fromisoformat(d) for d in table["last_session"]]
    return dict(zip(zip(table["symbol"], days, strict=True), table["outcome"], strict=True))


def settle(
    symbol: str,
    last_session: date,
    daily: pd.DataFrame,
    actions: pd.DataFrame,
    config: EndingsConfig,
    *,
    goes_on: bool,
    filed: str | None = None,
) -> tuple[str, float]:
    """`(cause, loss)` of one finished life, from its traded daily bars and the symbol's actions.

    `goes_on`: the ticker it was renamed to (if any) has bars after `last_session`. `filed`: the outcome its
    filings show (`load_filed`), used only where nothing else explains the ending.
    """
    unexplained = FILED[filed] if filed is not None else ("unexplained", config.unexplained_loss)
    known = config.known_losses.get(symbol)
    if known is not None and known.last_session == last_session:
        return "known_loss", known.loss
    near = [
        str(detail).split()[0]
        for day, detail in zip(actions["ex_date"], actions["detail"], strict=True)
        if abs((day - last_session).days) <= config.action_window_days and str(detail).strip()
    ]
    if any(d.startswith("worthless") for d in near):
        return "worthless", 1.0
    if any("merger" in d for d in near):
        return "deal", 0.0
    if any(d.startswith("name_change") for d in near):
        return ("rename", 0.0) if goes_on else unexplained
    days = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
    close = pd.Series(daily["close"].to_numpy(dtype=float), index=days)
    moves = close[close.index <= last_session].pct_change().dropna().tail(config.calm_sessions)
    volatility = float(moves.std()) if len(moves) == config.calm_sessions else math.nan
    if volatility < config.calm_volatility:
        return "calm", 0.0
    return unexplained


def endings_table(rows: Mapping[tuple[str, date], tuple[str, float]]) -> pd.DataFrame:
    """`ENDING_COLUMNS`, by symbol and date."""
    return pd.DataFrame(
        [(symbol, day, cause, loss) for (symbol, day), (cause, loss) in sorted(rows.items())],
        columns=list(ENDING_COLUMNS),
    )
