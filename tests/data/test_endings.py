"""How a finished ticker is settled: the cause rules, in order, on hand-made bars."""

from __future__ import annotations

import traceback
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml
from pydantic import ValidationError

from tests.data.conftest import daily_bars
from tests.data.mock_api import REPO_ROOT
from walkforward.data.broad_universe import load_broad_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.endings import (
    EndingsConfig,
    KnownLoss,
    KnownLossesError,
    endings_table,
    load_filed,
    load_known_losses,
    read_known_losses,
    settle,
)
from walkforward.data.sources.base import ACTION_COLUMNS, empty_actions

DAYS = MarketCalendar().sessions(date(2016, 1, 4), date(2016, 3, 31))[:30]
LAST = DAYS[-1]
EXAMPLE = Path("configs/universe/known_losses.example.yaml")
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
    assert set(load_broad_config().endings.known_losses) >= {"SIVB", "FRC", "SPRT", "LK"}


def test_a_known_ending_may_cost_nothing() -> None:
    """Yahoo became Altaba (AABA), and so on: holders kept a share or were paid the last close, but nothing in
    the bars or actions shows it. Without these rows each would cost 30%."""
    known = load_broad_config().endings.known_losses
    free = {s: k.last_session for s, k in known.items() if k.loss == 0}
    assert free == {
        "AABA": date(2019, 10, 2), "ABY": date(2017, 11, 13), "BSTI": date(2019, 2, 15),
        "BXLT": date(2016, 6, 2), "CLNS": date(2018, 6, 22), "CMN": date(2016, 12, 2),
        "COOL": date(2018, 9, 17), "CYBR": date(2026, 2, 10), "DDR": date(2018, 10, 11),
        "ESV": date(2019, 7, 30), "FCAM": date(2016, 12, 14), "FRAC": date(2019, 10, 30),
        "GG": date(2019, 4, 17), "GOV": date(2018, 12, 31), "HOL": date(2021, 6, 30),
        "HPT": date(2019, 9, 24), "HWAY": date(2017, 1, 10), "IIVI": date(2022, 9, 7),
        "LION": date(2019, 6, 28), "LN": date(2020, 12, 24), "MFS": date(2017, 3, 3),
        "MRKT": date(2016, 7, 12), "NCS": date(2019, 5, 23), "ORBK": date(2019, 2, 19),
        "QIHU": date(2016, 7, 15), "QUNR": date(2017, 2, 28), "RIC": date(2017, 11, 22),
        "SCOR": date(2017, 2, 7), "SGY": date(2018, 5, 9), "SNPR": date(2021, 8, 26),
        "SSS": date(2016, 8, 12), "SVMK": date(2021, 6, 14), "SWFT": date(2017, 9, 8),
        "SYRG": date(2017, 3, 3), "TCB": date(2017, 5, 5), "TEGP": date(2018, 6, 29),
        "TWC": date(2016, 5, 17), "VALE.P": date(2017, 11, 24), "VECT": date(2023, 7, 7),
        "VNTV": date(2018, 1, 12), "YHOO": date(2017, 6, 16),
    }  # fmt: skip
    assert known["TTM"].loss == 0.2  # Tata's ADS: $20.09 paid in the end, last close 25.14
    config = EndingsConfig(known_losses=known)
    for symbol, last in free.items():
        assert settle(symbol, last, WILD, empty_actions(), config, goes_on=False) == ("known_loss", 0.0)
    with pytest.raises(ValueError, match="greater than or equal to 0"):
        KnownLoss(last_session=LAST, loss=-0.1, note="a gain")


def losses(path: Path, **rows: float) -> Path:
    listed = {s: {"last_session": LAST, "loss": loss, "note": "made up"} for s, loss in rows.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"known_losses": listed}), encoding="utf-8")
    return path


def test_the_reserves_known_losses_join_only_where_they_are(tmp_path: Path) -> None:
    """The agent and CI have neither the reserve list nor its rows: only the public ones are used."""
    table = tmp_path / "reserve" / "assignment.parquet"
    assert load_known_losses(CFG, table) == CFG.known_losses
    losses(table.with_name("known_losses.yaml"), SHUT=0)
    assert set(load_known_losses(CFG, table)) == {"BANK", "SHUT"}  # there, even if the list isn't
    table.write_bytes(b"")
    assert load_known_losses(CFG, table)["SHUT"] == KnownLoss(last_session=LAST, loss=0, note="made up")
    assert set(CFG.known_losses) == {"BANK"}
    losses(table.with_name("known_losses.yaml"), SHUT=0, BANK=0.5)
    with pytest.raises(KnownLossesError, match="1 tickers are in both") as stopped:
        load_known_losses(CFG, table)
    assert "BANK" not in str(stopped.value)


@pytest.mark.parametrize(
    "text",
    [
        None, "", "known_losses: [SHUT: {", "\udcff",
        "known_losses: {SHUT: {last_session: 2024-01-02, loss: 2, note: x}}",
        "known_losses: {SHUT: {loss: 0, note: x}}",
        "known_losses:\n" + "  SHUT: {last_session: 2024-01-02, loss: 0, note: x}\n" * 2,
        "known_losses: {SHUT 2: {last_session: 2024-01-02, loss: 0, note: x}}",
    ],
)  # fmt: skip
def test_a_missing_or_broken_second_file_is_an_error_without_a_name(tmp_path: Path, text: str | None) -> None:
    """Going on without it would silently cost its companies 30%."""
    table = tmp_path / "assignment.parquet"
    table.write_bytes(b"")
    if text is not None:
        table.with_name("known_losses.yaml").write_bytes(text.encode("utf-8", "surrogateescape"))
    with pytest.raises(KnownLossesError, match=r"known_losses\.yaml") as stopped:
        load_known_losses(CFG, table)
    assert "SHUT" not in "".join(traceback.format_exception(stopped.value))


def test_the_example_of_the_second_file_is_valid() -> None:
    assert set(read_known_losses(EXAMPLE)) == {"XMPLA", "XMPLB"}
