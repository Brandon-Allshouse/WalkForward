"""Candidate symbols for the stock universe (SPEC §3.6).

Candidates are listed US common stocks (and ADRs): Alpaca's active and inactive
assets on the main exchanges, plus tickers removed from the S&P 500 that Alpaca no
longer lists. Excluded: OTC, ETFs/ETNs/funds (NASDAQ Trader ETF flag or a fund-like
name), warrants, rights, units, preferreds and notes, and test issues.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

import pandas as pd

LISTED_EXCHANGES = frozenset({"NYSE", "NASDAQ", "ARCA", "AMEX", "BATS"})
SYMBOL_PATTERN = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")
FUND_PATTERN = re.compile(
    r"\b(ETF|ETN|ETP|iShares|SPDR|ProShares|Direxion|Vanguard|Invesco QQQ|Index Fund"
    r"|Exchange[- ]Traded|Fund)\b",
    re.IGNORECASE,
)
NON_COMMON_PATTERN = re.compile(
    r"\b(warrants?|rights?|units?|preferred|preference|notes? due|debentures?|subordinated)\b|%",
    re.IGNORECASE,
)


def exclusion_reason(symbol: str, name: str, exchange: str | None, etf_symbols: set[str]) -> str | None:
    """Why a listed asset is not a stock-universe candidate, or None if it is one."""
    if exchange is not None and exchange not in LISTED_EXCHANGES:
        return "not exchange-listed"
    if not SYMBOL_PATTERN.match(symbol):
        return "symbol format"
    if symbol in etf_symbols or FUND_PATTERN.search(name):
        return "etf or fund"
    if NON_COMMON_PATTERN.search(name):
        return "not common stock"
    return None


def select_candidates(
    assets: pd.DataFrame, directory: pd.DataFrame, sp500_removed: Iterable[str]
) -> tuple[list[str], dict[str, str]]:
    """Return `(candidates, excluded)` where `excluded` maps symbol to reason.

    `assets`: `symbol, name, exchange` (Alpaca, active and inactive).
    `directory`: `symbol, name, etf, test_issue` (NASDAQ Trader).
    """
    etf_symbols = set(directory.loc[directory["etf"], "symbol"])
    test_issues = set(directory.loc[directory["test_issue"], "symbol"])
    candidates: set[str] = set()
    excluded: dict[str, str] = {}
    for symbol, name, exchange in zip(assets["symbol"], assets["name"], assets["exchange"], strict=True):
        sym = str(symbol)
        reason = (
            "test issue"
            if sym in test_issues
            else exclusion_reason(sym, str(name), str(exchange), etf_symbols)
        )
        if reason is None:
            candidates.add(sym)
        else:
            excluded.setdefault(sym, reason)
    for raw in sp500_removed:
        sym = raw.strip().upper()
        if not sym or sym in candidates or sym in excluded:
            continue
        reason = exclusion_reason(sym, "", None, etf_symbols)
        if reason is None:
            candidates.add(sym)
        else:
            excluded[sym] = reason
    return sorted(candidates), excluded
