"""Tests for stock-universe candidate selection."""

from __future__ import annotations

import pandas as pd
import pytest

from walkforward.data.symbols import exclusion_reason, select_candidates


@pytest.mark.parametrize(
    ("symbol", "name", "exchange", "reason"),
    [
        ("AAPL", "Apple Inc. Common Stock", "NASDAQ", None),
        ("BRK.B", "Berkshire Hathaway Inc. New Common Stock", "NYSE", None),
        ("TSM", "Taiwan Semiconductor American Depositary Shares", "NYSE", None),
        ("XYZ", "Some Co", "OTC", "not exchange-listed"),
        ("ABCDEF", "Too Long", "NASDAQ", "symbol format"),
        ("BAC.PRL", "Bank of America Preferred", "NYSE", "symbol format"),
        ("SPY", "Anything", "ARCA", "etf or fund"),
        ("IVV", "iShares Core S&P 500 ETF", "ARCA", "etf or fund"),
        ("PIMX", "PIMCO Income Fund", "NYSE", "etf or fund"),
        ("SPACW", "Acme Acquisition Corp Warrants", "NASDAQ", "not common stock"),
        ("SPACU", "Acme Acquisition Corp Units", "NASDAQ", "not common stock"),
        ("NOTE", "Acme 5.25% Notes due 2030", "NYSE", "not common stock"),
        ("NTRS", "Northern Trust Corporation", "NASDAQ", None),  # "Trust" alone is not a fund
    ],
)
def test_exclusion_reason(symbol: str, name: str, exchange: str, reason: str | None) -> None:
    assert exclusion_reason(symbol, name, exchange, etf_symbols={"SPY"}) == reason


def test_select_candidates() -> None:
    assets = pd.DataFrame(
        [
            ("AAPL", "Apple Inc", "NASDAQ"),
            ("SPY", "SPDR S&P 500 ETF Trust", "ARCA"),
            ("OTCX", "Pink Sheet Co", "OTC"),
            ("TEST", "Test Corp", "NASDAQ"),
            ("CELG", "Celgene Corp", "NASDAQ"),
        ],
        columns=["symbol", "name", "exchange"],
    )
    directory = pd.DataFrame(
        [("SPY", "SPDR", True, False), ("TEST", "Test", False, True)],
        columns=["symbol", "name", "etf", "test_issue"],
    )
    candidates, excluded = select_candidates(assets, directory, [" twtr ", "AAPL", "SPY", "", "BAD-1"])
    assert candidates == ["AAPL", "CELG", "TWTR"]
    assert excluded == {
        "SPY": "etf or fund",
        "OTCX": "not exchange-listed",
        "TEST": "test issue",
        "BAD-1": "symbol format",
    }
