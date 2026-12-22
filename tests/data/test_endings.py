"""How a finished ticker is settled: the cause rules, in order, on hand-made bars."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from tests.data.conftest import daily_bars
from tests.data.mock_api import REPO_ROOT
from walkforward.data.broad_universe import load_broad_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.endings import EndingsConfig, KnownLoss, endings_table, load_filed, settle
from walkforward.data.sources.base import ACTION_COLUMNS, empty_actions

DAYS = MarketCalendar().sessions(date(2016, 1, 4), date(2016, 3, 31))[:30]
LAST = DAYS[-1]
CFG = EndingsConfig(known_losses={"BANK": KnownLoss(last_session=LAST, loss=0.9, note="halted")})
CALM = daily_bars("X", dict.fromkeys(DAYS, 20.0))
WILD = daily_bars("X", {d: 20.0 + 2 * (i % 2) for i, d in enumerate(DAYS)})


def action(day: date, detail: str) -> pd.DataFrame:
    return pd.DataFrame([("1", "X", day, "other", 1.0, 0.0, detail)], columns=list(ACTION_COLUMNS))


@pytest.mark.parametrize(
    ("symbol", "bars", "actions", "expected"),
    [
        ("BANK", CALM, action(LAST, "cash_mergers"), ("known_loss", 0.9)),
        ("X", CALM, action(LAST, "worthless_removals"), ("worthless", 1.0)),
        ("X", WILD, action(LAST, "stock_and_cash_mergers"), ("deal", 0.0)),
        ("X", WILD, action(LAST, "name_changes"), ("rename", 0.0)),
        ("X", CALM, empty_actions(), ("calm", 0.0)),
        ("X", WILD, empty_actions(), ("unexplained", 0.3)),
        ("X", WILD, action(DAYS[0], "cash_mergers"), ("unexplained", 0.3)),  # too long before the end
        ("X", WILD, action(LAST, ""), ("unexplained", 0.3)),
        ("X", CALM.iloc[-10:], empty_actions(), ("unexplained", 0.3)),  # too few sessions to call it calm
    ],
)
def test_first_matching_cause_wins(
    symbol: str, bars: pd.DataFrame, actions: pd.DataFrame, expected: tuple[str, float]
) -> None:
    assert settle(symbol, LAST, bars, actions, CFG, goes_on=True) == expected


def test_a_known_failure_is_one_life_only() -> None:
    """A later company with the same ticker isn't the bank that failed."""
    assert settle("BANK", DAYS[-2], CALM, empty_actions(), CFG, goes_on=False)[0] == "calm"


def test_a_rename_to_a_ticker_that_does_not_trade_on_is_a_loss() -> None:
    """NKLA became NKLAQ over the counter: not a harmless rename."""
    assert settle("X", LAST, CALM, action(LAST, "name_changes"), CFG, goes_on=False) == ("unexplained", 0.3)


def test_filings_explain_only_what_nothing_else_does() -> None:
    def cause(
        bars: pd.DataFrame, actions: pd.DataFrame, filed: str, goes_on: bool = True
    ) -> tuple[str, float]:
        return settle("X", LAST, bars, actions, CFG, goes_on=goes_on, filed=filed)

    assert cause(WILD, empty_actions(), "deal") == ("deal_filed", 0.0)
    assert cause(WILD, empty_actions(), "bankruptcy") == ("bankruptcy", 1.0)
    assert cause(CALM, empty_actions(), "bankruptcy") == ("calm", 0.0)
    assert cause(CALM, action(LAST, "name_changes"), "bankruptcy", goes_on=False) == ("bankruptcy", 1.0)


def test_filed_endings_are_read_and_checked(tmp_path: Path) -> None:
    path = tmp_path / "filed.csv"
    path.write_text("symbol,last_session,outcome,filed,accession\nNA,2020-01-03,deal,2020-01-06,1\n")
    assert load_filed(path) == {("NA", date(2020, 1, 3)): "deal"}
    assert load_filed(None) == {}
    path.write_text("symbol,last_session,outcome,filed,accession\nA,2020-01-03,sold,2020-01-06,1\n")
    with pytest.raises(ValueError, match="sold"):
        load_filed(path)


def test_the_checked_in_list_knows_two_clear_cases() -> None:
    config = load_broad_config().endings
    assert config.filed_endings is not None
    filed = load_filed(REPO_ROOT / config.filed_endings)
    assert filed["AET", date(2018, 11, 28)] == "deal"
    assert filed["CHK", date(2020, 6, 26)] == "bankruptcy"
    assert ("LK", date(2020, 4, 6)) not in filed  # a halted fraud, not a deal


def test_table_is_sorted_and_config_is_checked() -> None:
    table = endings_table({("B", LAST): ("calm", 0.0), ("A", LAST): ("known_loss", 1.0)})
    assert table.to_dict("records") == [
        {"symbol": "A", "last_session": LAST, "cause": "known_loss", "loss": 1.0},
        {"symbol": "B", "last_session": LAST, "cause": "calm", "loss": 0.0},
    ]
    with pytest.raises(ValidationError):
        KnownLoss(last_session=LAST, loss=1.5, note="x")
    assert set(load_broad_config().endings.known_losses) >= {"SIVB", "SBNY", "FRC", "SPRT", "LK"}
