"""Broad point-in-time stock universe below the top 100 (SPEC §3.6): mid and small caps, dead names included.

The top-100 universe starts from Alpaca's asset list, which omits most delisted companies. That hardly
matters among the 100 most traded stocks and would ruin anything below them. Here the candidates come
from a sweep of every possible ticker, so what a dead ticker *was* has to be worked out from evidence:

- **Real bars** (`traded`): when a dead ticker is used again later, Alpaca fills the years between with
  zero-volume bars at the last price (SHLD: 0.3659 a day from October 2018 to its reuse). They are dropped
  first: a day without volume is a day without trading.
- **Lives** (`lives`): one ticker's bars are split wherever trading stopped for more than
  `max_gap_sessions`. A ticker reused by another company is a new life with its own 60-session history.
- **Type** (`Listings`): each life is typed by the last listing seen for the ticker while it lived
  (Alpaca files a company's whole history under its final ticker, so the last listing is the one that
  matches the bars). Only names and flags are used, never prices, volume or how the security ended.
- **SPAC months**: a shell company is not an operating business yet. Months in which the ticker was listed
  as a shell are excluded, months after its merger are not.
- **Renames**: Alpaca often serves the same bars under the old and the new ticker. Rows with the same
  close and dollar volume on a decision date are one company; the longest-lived ticker is kept, because
  the old ticker's bars stop at the rename and would look like a delisting. (The average dollar volume
  is compared to 8 digits: a rolling mean's last bits depend on where the series starts.)
- **Share classes** (GOOG/GOOGL, BRK.A/BRK.B): one per company and month, the most traded. Two classes are
  one bet, and a strategy that picks names would hold it twice. Classes need the same company name *and*
  related tickers ("Independent Bank Corp" is two companies). Tracking stocks keep their own names.

Membership itself uses the top-100 universe's `symbol_stats`: decided on the session before each month's
first session, from bars up to that day.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.config import StrictModel, load_config
from walkforward.data.bars import session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.data.endings import EndingsConfig
from walkforward.data.sources.base import ActionKind
from walkforward.data.symbols import FUND_PATTERN
from walkforward.data.universe import rebalance_dates, symbol_stats

DEFAULT_BROAD_CONFIG = Path("configs/universe/us_broad.yaml")
MEMBER_COLUMNS = (
    "effective_date",
    "decision_date",
    "rank",
    "symbol",
    "dollar_volume",
    "close",
    "band",
    "security_type",
    "life_start",
)


# ---------------------------------------------------------------- config
class SweepConfig(StrictModel):
    """Which tickers are asked for, and how the yearly answers are screened before daily bars are fetched."""

    start: date = date(2016, 1, 1)
    end: date
    symbols_per_request: int = Field(default=1200, ge=1, le=2000)
    max_letters: int = Field(default=4, ge=1, le=4)
    # Screen: a year's shares x price must reach this share of `dollar_volume_days` x that year's lowest
    # cutoff. Half: the window can straddle New Year. The price is the highest year-end close of the
    # year and its neighbours, at least `price_floor` (a stock that collapsed ends its year near zero).
    window_share: float = Field(default=0.5, gt=0, le=1)
    price_floor: float = Field(default=10.0, gt=0)


class MembershipConfig(StrictModel):
    """Same decision rule as the top-100 universe, deeper."""

    dollar_volume_days: int = Field(default=20, ge=1)
    min_price: float = Field(default=5.0, ge=0)
    min_history_sessions: int = Field(default=60, ge=1)
    max_gap_sessions: int = Field(default=20, ge=1)
    include_unresolved: bool = True
    one_class_per_company: bool = True


class Band(StrictModel):
    """Ranks `first`..`last` by dollar volume (inclusive)."""

    first: int = Field(ge=1)
    last: int = Field(ge=1)

    @model_validator(mode="after")
    def _ordered(self) -> Band:
        if self.last < self.first:
            raise ValueError("band: last is before first")
        return self


class QualityLimits(StrictModel):
    """What the data-quality report flags."""

    returns_end: date  # nothing about prices after this date is reported (the holdout)
    jump: float = Field(default=0.5, gt=0)  # close-to-close move with no split that is listed
    split_match: float = Field(default=0.12, gt=0)  # overnight ratio this near a round one: a split?
    # `unlisted_events`: a break in price without the trading that news brings
    event_move: float = Field(
        default=0.2, gt=0
    )  # opens at least this far below the last close, or above 1/(1-x)
    event_held: float = Field(default=0.15, gt=0)  # the next week stays this near the new level (log)
    event_range: float = Field(default=0.15, gt=0)  # the day's high over its low, less one
    event_volume: float = Field(default=4.0, gt=0)  # the day's shares, times the next 20 sessions' median
    event_sessions: int = Field(default=3, ge=0)  # an action this near explains it


class BroadConfig(StrictModel):
    """`configs/universe/us_broad.yaml`."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    rate_limit_per_minute: int = Field(default=100, ge=1, le=100)  # the live services share the key
    max_fetch_gb: float = Field(default=5.0, gt=0)
    directory_start: date = date(2015, 6, 1)
    directory_requests_per_second: float = Field(default=0.3, gt=0, le=1)
    sweep: SweepConfig
    membership: MembershipConfig = MembershipConfig()
    bands: dict[str, Band] = Field(min_length=1)
    quality: QualityLimits
    # First session of a ticker's own history, where the vendor files another company's before it
    own_history_from: dict[str, date] = Field(default_factory=dict)
    endings: EndingsConfig = EndingsConfig()

    @property
    def max_rank(self) -> int:
        return max(b.last for b in self.bands.values())


def load_broad_config(path: Path = DEFAULT_BROAD_CONFIG) -> BroadConfig:
    return load_config(path, BroadConfig)


# ---------------------------------------------------------------- security types
class SecurityType(StrEnum):
    COMMON = "common"  # common shares, ADRs, REITs, partnership units
    SPAC = "spac"  # a blank-check shell before its merger
    FUND = "fund"  # ETFs, ETNs, closed-end funds
    OTHER = "other"  # warrants, rights, units, preferreds, notes, test issues
    UNRESOLVED = "unresolved"  # no listing found


_PARTNERSHIP = re.compile(r"\bcommon units?\b|limited partner|\bL\.?P\.?\b", re.IGNORECASE)
_NOT_COMMON = re.compile(
    r"\b(warrants?|rights?|preferred|preference|pfd|notes?|debentures?|subordinated|bonds?"
    r"|ex-distribution)\b|%|(?<!american )(?<!global )\bdepositary shares?\b",
    re.IGNORECASE,
)
_UNITS = re.compile(r"\bunits?\b", re.IGNORECASE)
_NOTES_OF_A_BANK = re.compile(
    r"\b(ETNs?|iPath|VelocityShares|PowerShares|ELEMENTS|MicroSectors|Daily (?:Bull|Bear)|Index[- ]Linked)\b",
    re.IGNORECASE,
)
# Trusts that hold securities or metal; property trusts (REITs) don't match.
_BOND_TRUST = re.compile(
    r"\b(?:muni\w*|bond|term|gold|silver|platinum|palladium|bitcoin|ether|ethereum|equity dividend"
    r"|enhanced \w+(?: \w+)?|energy and resources|science and technology|health sciences)\b.*\btrust\b",
    re.IGNORECASE,
)
# "Preferred Bank - Common Stock", or an ADR on a Brazilian company's (ordinary, liquid) preferred shares
_STOCK_AFTER_ALL = re.compile(
    r"\bcommon (?:stock|shares?)\s*$|^(?!.*%).*\bamerican depositary\b", re.IGNORECASE
)
_NEVER_STOCK = re.compile(r"\b(warrants?|rights?|pfd|ex-distribution)\b|%", re.IGNORECASE)
_SHELL = re.compile(
    r"acquisition|\bblank check\b|\bmerger (?:corp|sub)|\bhedosophia\b|\btontine\b|\btpg pace\b"
    r"|\bgores (?:holdings|guggenheim|metropoulos|technology)\b|\blandcadia\b"
    r"|\bcapital (?:investment )?(?:corp|corporation|holdings)\.? [IVX]+\b",
    re.IGNORECASE,
)


def security_type(name: str, etf: bool = False, test_issue: bool = False) -> SecurityType:
    """What a listing is, from its name and flags alone."""
    if test_issue:
        return SecurityType.OTHER
    if etf or any(p.search(name) for p in (FUND_PATTERN, _NOTES_OF_A_BANK, _BOND_TRUST)):
        return SecurityType.FUND
    if not name.strip():
        return SecurityType.UNRESOLVED
    special = _NOT_COMMON.search(name) or (_UNITS.search(name) and not _PARTNERSHIP.search(name))
    if special and (_NEVER_STOCK.search(name) or not _STOCK_AFTER_ALL.search(name)):
        return SecurityType.OTHER
    if _SHELL.search(name):
        return SecurityType.SPAC
    return SecurityType.COMMON


_CLASS = re.compile(
    r"\b(?:class|series|cl) [a-z]\b|\b(?:american )?depositary (?:shares?|receipts?)\b|\bwhen[- ]issued\b",
    re.IGNORECASE,
)
_GENERIC = frozenset(
    [
        "the",
        "new",
        "common",
        "capital",
        "stock",
        "stocks",
        "ordinary",
        "share",
        "shares",
        "voting",
        "nonvoting",
        "non",
        "subordinate",
        "inc",
        "incorporated",
        "corp",
        "corporation",
        "co",
        "company",
        "ltd",
        "limited",
        "plc",
        "llc",
        "each",
        "representing",
    ]
)


def company_key(name: str) -> str:
    """A listing's company, share class left out ("Alphabet Inc. - Class C Capital Stock" -> "alphabet")."""
    words = re.findall(r"[a-z0-9]+", _CLASS.sub(" ", name).lower())
    return " ".join(w for w in words if w not in _GENERIC)


def same_family(a: str, b: str) -> bool:
    """Could two tickers be share classes of one company: GOOG/GOOGL, BRK.A/BRK.B, LBTYA/LBTYK?"""
    x, y = a.split(".", maxsplit=1)[0], b.split(".", maxsplit=1)[0]
    short, long = sorted((x, y), key=len)
    if long.startswith(short):
        return len(long) - len(short) <= 1
    return len(x) == len(y) >= 4 and x[:-1] == y[:-1]


def unit_issuer(symbol: str, name: str) -> tuple[str, str] | None:
    """`(common ticker, company)` if a listing is a unit of shares and warrants (XYZU or XYZ.U)."""
    root = symbol.removesuffix("U").removesuffix(".")
    if root == symbol or not _UNITS.search(name) or _PARTNERSHIP.search(name):
        return None
    return root, company_key(re.split(r"\s-\s|\bunits?\b", name, maxsplit=1, flags=re.IGNORECASE)[0])


@dataclass(frozen=True)
class Listing:
    """A ticker's name over the dated directory copies that showed it."""

    first_seen: date
    last_seen: date
    name: str
    type: SecurityType


class Listings:
    """Dated listing evidence per ticker."""

    # The first copies are from 2015 and other-exchange copies are months apart, so a listing seen a
    # little outside a life still describes it.
    BEFORE = timedelta(days=30)
    BEFORE_DATA = timedelta(days=400)  # for lives already running when the bars begin
    AFTER = timedelta(days=10)
    UNITS_AFTER = timedelta(days=120)  # units stop trading at the merger; copies can be months apart

    def __init__(
        self, spells: pd.DataFrame, data_start: date, undated: Mapping[str, str] | None = None
    ) -> None:
        """`spells`: `symbol, name, etf, test_issue, first_seen, last_seen` (`listings.listing_spells`).

        `undated`: names with no date (Alpaca's inactive assets). They describe whatever used the ticker
        last, so they only type a ticker's last life, and only when no dated listing does.
        """
        self._data_start = data_start
        self._undated = dict(undated or {})
        self._by_symbol: dict[str, list[Listing]] = {}
        self._units: dict[str, list[tuple[date, date, str]]] = {}
        cols = (spells[c] for c in ("symbol", "name", "etf", "test_issue", "first_seen", "last_seen"))
        for symbol, name, etf, test, first, last in zip(*cols, strict=True):
            kind = security_type(str(name), bool(etf), bool(test))
            if unit := unit_issuer(str(symbol), str(name)):
                self._units.setdefault(unit[0], []).append((first, last, unit[1]))
            self._by_symbol.setdefault(str(symbol), []).append(Listing(first, last, str(name), kind))
        for items in self._by_symbol.values():
            items.sort(key=lambda x: (x.first_seen, x.last_seen))

    def of(self, symbol: str) -> list[Listing]:
        return self._by_symbol.get(symbol, [])

    def during(self, symbol: str, start: date, end: date) -> list[Listing]:
        """Listings that can describe a life `[start, end]`, oldest first."""
        near_start = (start - self._data_start).days <= 7
        since = start - (self.BEFORE_DATA if near_start else self.BEFORE)
        until = end + self.AFTER
        return [x for x in self.of(symbol) if x.last_seen >= since and x.first_seen <= until]

    def life_listing(self, symbol: str, start: date, end: date, last: bool = False) -> Listing | None:
        """The last named listing of a life: the one under whose ticker Alpaca files the bars.

        `last`: this is the ticker's last life, so an undated name may type it.
        """
        named = [x for x in self.during(symbol, start, end) if x.type is not SecurityType.UNRESOLVED]
        if named:
            return max(named, key=lambda x: (x.last_seen, x.first_seen))
        name = self._undated.get(symbol, "") if last else ""
        kind = security_type(name)
        return Listing(start, end, name, kind) if kind is not SecurityType.UNRESOLVED else None

    def shell_on(self, symbol: str, day: date, start: date, end: date) -> bool:
        """Was the ticker listed as a shell on `day`? By the latest listing seen by then; before the first
        copy that shows the ticker, by that first copy (what it was, a few weeks late).

        Shells whose names don't say so ("Reinvent Technology Partners") are caught by their listed units.
        """
        seen = self.during(symbol, start, end)
        known = [x for x in seen if x.first_seen <= day] or seen[:1]
        if not known:
            return False
        company = company_key(re.split(r"\s-\s", known[-1].name, maxsplit=1)[0])
        return known[-1].type is SecurityType.SPAC or any(
            company == issuer and first - self.BEFORE <= day <= last + self.UNITS_AFTER
            for first, last, issuer in self._units.get(symbol, [])
        )

    def never_common(self, symbol: str) -> bool:
        """Every listing ever seen for the ticker is a fund or another non-stock."""
        types = {x.type for x in self.of(symbol)}
        return bool(types) and types <= {SecurityType.FUND, SecurityType.OTHER}


# ---------------------------------------------------------------- lives, jumps
def traded(bars: pd.DataFrame) -> pd.DataFrame:
    """Bars with volume: Alpaca's filler bars between two uses of a ticker have none."""
    return bars[bars["volume"] > 0]


def lives(days: Sequence[date], calendar: MarketCalendar, max_gap_sessions: int) -> list[tuple[date, date]]:
    """Split a ticker's sorted session dates where it didn't trade for more than `max_gap_sessions`."""
    if not days:
        return []
    out: list[tuple[date, date]] = []
    start = prev = days[0]
    for d in days[1:]:
        # calendar days bound sessions from above: only long breaks need the calendar
        if (d - prev).days > max_gap_sessions and len(calendar.sessions(prev, d)) - 2 > max_gap_sessions:
            out.append((start, prev))
            start = d
        prev = d
    out.append((start, prev))
    return out


@dataclass(frozen=True)
class Jump:
    symbol: str
    day: date
    ratio: float  # split-adjusted close / previous close
    split_like: bool  # near a round split ratio: a split may be missing


_SPLIT_RATIOS = np.array(
    [*range(2, 11), 12, 15, 20, 25, 30, 35, 40, 50, 60, 75, 80, 100, 150, 200], dtype=float
)


def unexplained_jumps(
    symbol: str, daily: pd.DataFrame, actions: pd.DataFrame, limits: QualityLimits, max_gap_sessions: int
) -> list[Jump]:
    """Large close-to-close moves with no corporate action that day, up to `limits.returns_end`.

    `split_like` compares the *overnight* ratio (open / previous close) with round split ratios: a real
    crash opens anywhere, a missing split opens at the ratio. Gaps longer than `max_gap_sessions` calendar
    weeks are a new life, not a jump.
    """
    daily = traded(daily)
    if daily.empty:
        return []
    days = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
    keep = np.array([d <= limits.returns_end for d in days])
    days = days[keep]
    close, open_ = daily["close"].to_numpy()[keep], daily["open"].to_numpy()[keep]
    explained = set(actions.loc[actions["kind"] != ActionKind.DIVIDEND.value, "ex_date"])
    out = []
    for i in range(1, len(days)):
        if not (close[i - 1] > 0 and close[i] > 0) or (days[i] - days[i - 1]).days > 7 * max_gap_sessions / 5:
            continue
        ratio = close[i] / close[i - 1]
        if (1 / (1 + limits.jump) < ratio < 1 + limits.jump) or days[i] in explained:
            continue
        over = max(open_[i] / close[i - 1], close[i - 1] / open_[i]) if open_[i] > 0 else 1.0
        near = np.abs(over / _SPLIT_RATIOS - 1).min() <= limits.split_match and over > 1.5
        out.append(Jump(symbol, days[i], float(ratio), bool(near)))
    return out


@dataclass(frozen=True)
class UnlistedEvent:
    symbol: str
    day: date
    opened: float  # open / previous close
    held: float  # median close of the next 5 sessions / of the 5 before
    shares: float  # median shares of the next 20 sessions / of the 20 before


def unlisted_events(
    symbol: str, daily: pd.DataFrame, actions: pd.DataFrame, limits: QualityLimits
) -> list[UnlistedEvent]:
    """Sessions that open far from the last close, stay there, and trade calmly: a split, merger or spin-off
    that no action explains, rather than news. A cash dividend of a tenth of the price explains it too; a
    new name or a merger doesn't: Alpaca lists only that for AZN 2026-02-02."""
    daily = traded(daily)
    daily = daily[(daily["open"] > 0) & (daily["close"] > 0)]
    days = np.array(session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp"))), dtype=object)
    open_, close, high, low, shares = (
        daily[c].to_numpy(dtype=float) for c in ("open", "close", "high", "low", "volume")
    )
    if len(days) < 2:
        return []
    opened = open_[1:] / close[:-1]
    far = np.flatnonzero(np.abs(np.log(opened)) > -np.log(1 - limits.event_move)) + 1
    known = [
        int(np.searchsorted(days, d))
        for d, kind, cash, detail in zip(
            actions["ex_date"], actions["kind"], actions["amount"], actions["detail"], strict=True
        )
        if _explains(kind, detail) or (kind == ActionKind.DIVIDEND.value and _large(cash, d, days, close))
    ]
    out = []
    for i in far:
        if any(abs(i - k) <= limits.event_sessions for k in known) or i + 1 >= len(days):
            continue
        move = float(opened[i - 1])
        held = float(np.median(close[i : i + 5]) / np.median(close[max(0, i - 5) : i]))
        usual = float(np.median(shares[i + 1 : i + 21]))
        if (
            abs(np.log(held / move)) <= limits.event_held
            and high[i] / low[i] - 1 <= limits.event_range
            and shares[i] <= limits.event_volume * usual
        ):
            before = float(np.median(shares[max(0, i - 20) : i]))
            out.append(UnlistedEvent(symbol, days[i], move, held, usual / before))
    return out


def _explains(kind: str, detail: str) -> bool:
    """Is it an action that itself moves the price? `other` also holds spin-offs filed as splits."""
    if kind == ActionKind.OTHER.value:
        return not detail.startswith(("name_change", "stock_merger", "cash_merger", "stock_and_cash_merger"))
    return kind != ActionKind.DIVIDEND.value


def _large(cash: float, ex_date: date, days: np.ndarray, close: np.ndarray) -> bool:
    """Is a dividend at least a tenth of the last close before its ex-date?"""
    i = int(np.searchsorted(days, ex_date))
    return bool(0 < i <= len(close) and cash >= 0.1 * close[i - 1])


# ---------------------------------------------------------------- membership
@dataclass
class BroadResult:
    """Members plus what was decided on the way (for the report)."""

    members: pd.DataFrame
    lives: pd.DataFrame  # symbol, start, end, type, listing: every life of every candidate
    renames: pd.DataFrame  # RENAME_COLUMNS: tickers that carried another member's bars
    classes: pd.DataFrame  # decision_date, dropped, kept: a company's less traded share classes
    excluded: dict[str, int] = field(default_factory=dict)  # symbol-months within max_rank by type


_Row = tuple[date, str, float, float, str, date, date, str]
RENAME_COLUMNS = ("dropped", "kept", "start", "end")  # start, end: the dropped ticker's life
_ROW_COLUMNS = (
    "decision_date",
    "symbol",
    "dollar_volume",
    "close",
    "security_type",
    "life_start",
    "life_end",
    "company",
)


@dataclass(frozen=True)
class _Life:
    symbol: str
    start: date
    end: date
    listing: Listing | None

    @property
    def type(self) -> SecurityType:
        return self.listing.type if self.listing else SecurityType.UNRESOLVED

    @property
    def name(self) -> str:
        return self.listing.name if self.listing else ""

    def type_on(self, day: date, listings: Listings) -> SecurityType:
        """The life's type, except that a shell is one only while it was listed as one."""
        if self.type in (SecurityType.FUND, SecurityType.OTHER):
            return self.type
        if listings.shell_on(self.symbol, day, self.start, self.end):
            return SecurityType.SPAC
        return SecurityType.COMMON if self.type is SecurityType.SPAC else self.type


def _life_rows(
    life: _Life,
    bars: pd.DataFrame,
    sessions: list[date],
    decisions: list[date],
    listings: Listings,
    m: MembershipConfig,
) -> list[_Row]:
    """The decision dates on which one life passes the price and history filters."""
    stats = symbol_stats(bars, sessions, decisions, m.dollar_volume_days)
    ok = stats[
        (stats["close"] >= m.min_price)
        & (stats["history"] >= m.min_history_sessions)
        & (stats["dollar_volume"] > 0)
    ]
    company = company_key(life.name)
    return [
        (
            day,
            life.symbol,
            float(volume),
            float(close),
            life.type_on(day, listings).value,
            life.start,
            life.end,
            company,
        )
        for day, volume, close in zip(ok.index, ok["dollar_volume"], ok["close"], strict=True)
    ]


def build_members(
    per_symbol: Iterable[tuple[str, pd.DataFrame]],
    *,
    calendar: MarketCalendar,
    listings: Listings,
    history_start: date,
    end: date,
    config: BroadConfig,
) -> BroadResult:
    """Monthly membership from `(symbol, raw daily bars)` pairs, one symbol at a time."""
    m = config.membership
    effective = [d for d in rebalance_dates(calendar, history_start, end) if d > history_start]
    empty = pd.DataFrame(columns=list(MEMBER_COLUMNS))
    if not effective:
        return BroadResult(empty, pd.DataFrame(), *_no_pairs())
    decisions = [calendar.previous_session(d) for d in effective]
    sessions = calendar.sessions(history_start, decisions[-1])
    eff = dict(zip(decisions, effective, strict=True))
    rows: list[_Row] = []
    life_rows: list[tuple[object, ...]] = []
    for symbol, every_bar in per_symbol:
        daily = traded(every_bar)
        if daily.empty:
            continue
        bars = daily.droplevel("symbol") if isinstance(daily.index, pd.MultiIndex) else daily
        days = session_dates(pd.DatetimeIndex(bars.index))
        spans = lives(list(days), calendar, m.max_gap_sessions)
        for start, stop in spans:
            listing = listings.life_listing(symbol, start, stop, last=stop == spans[-1][1])
            life = _Life(symbol, start, stop, listing)
            life_rows.append((symbol, start, stop, life.type.value, life.name))
            inside = [d for d in decisions if start <= d <= stop]
            if inside:
                part = bars[(days >= start) & (days <= stop)]
                rows.extend(_life_rows(life, part, sessions, inside, listings, m))
    life_table = pd.DataFrame(life_rows, columns=["symbol", "start", "end", "type", "listing"])
    if not rows:
        return BroadResult(empty, life_table, *_no_pairs())
    df, renames = _merge_renames(pd.DataFrame(rows, columns=list(_ROW_COLUMNS)))
    wanted = {SecurityType.COMMON.value}
    if m.include_unresolved:
        wanted.add(SecurityType.UNRESOLVED.value)
    stock = df["security_type"].isin(wanted)
    # what the type rules removed, counted only where it was liquid enough to have been a member
    cutoff = (
        df[stock]
        .sort_values("dollar_volume", ascending=False)
        .groupby("decision_date")["dollar_volume"]
        .apply(lambda s: s.iloc[min(config.max_rank, len(s)) - 1])
    )
    removed = df[~stock & (df["dollar_volume"] >= df["decision_date"].map(cutoff).fillna(0.0))]
    excluded = {str(k): int(v) for k, v in removed["security_type"].value_counts().items()}
    df = df[stock].sort_values(["decision_date", "dollar_volume", "symbol"], ascending=[True, False, True])
    classes = _no_pairs()[1]
    if m.one_class_per_company:
        df, classes = _one_class(df)
        df = df.copy()
    df["rank"] = df.groupby("decision_date").cumcount() + 1
    df = df[df["rank"] <= config.max_rank].copy()
    df["effective_date"] = [eff[d] for d in df["decision_date"]]
    df["band"] = ""
    # narrowest band wins the label; overlapping bands (e.g. mid + small together) are read by rank
    for name, band in sorted(config.bands.items(), key=lambda kv: kv[1].first - kv[1].last):
        df.loc[df["rank"].between(band.first, band.last), "band"] = name
    return BroadResult(
        df[list(MEMBER_COLUMNS)].reset_index(drop=True), life_table, renames, classes, excluded
    )


def _no_pairs() -> tuple[pd.DataFrame, pd.DataFrame]:
    return pd.DataFrame(columns=["dropped", "kept"]), pd.DataFrame(
        columns=["decision_date", "dropped", "kept"]
    )


def _one_class(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Keep each company's most traded share class per month (`rows` sorted by dollar volume, descending)."""
    keys = ["decision_date", "company"]
    named = rows[(rows["company"] != "") & rows.duplicated(keys, keep=False)]
    drop: list[object] = []
    pairs: list[tuple[object, str, str]] = []
    for (day, _), group in named.groupby(keys, sort=False):
        kept: list[str] = []
        for index, symbol in zip(group.index, group["symbol"], strict=True):
            first = next((k for k in kept if same_family(k, symbol)), None)
            if first is None:
                kept.append(symbol)
            else:
                drop.append(index)
                pairs.append((day, symbol, first))
    return rows.drop(index=drop), pd.DataFrame(pairs, columns=["decision_date", "dropped", "kept"])


def twin_keys(rows: pd.DataFrame) -> pd.DataFrame:
    """Columns that are equal exactly when two tickers carry the same bars on a decision date."""
    digits = [f"{v:.8g}" for v in rows["dollar_volume"]]
    return pd.DataFrame(
        {"day": rows["decision_date"], "dv": digits, "close": rows["close"]}, index=rows.index
    )


def _merge_renames(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row per company and month where the same bars are served under several tickers."""
    keys = twin_keys(rows)
    twin = keys.duplicated(keep=False)
    if not twin.any():
        return rows, pd.DataFrame(columns=list(RENAME_COLUMNS))
    kept, pairs = [], set()
    ordered = rows[twin].sort_values(["life_end", "symbol"], ascending=[False, True])
    by = [keys[c].reindex(ordered.index) for c in ("day", "dv", "close")]
    for _, group in ordered.groupby(by, sort=False):
        first = group.iloc[0].copy()
        types = list(group["security_type"])
        if SecurityType.SPAC.value in types:  # the old ticker was a shell: so were these bars
            first["security_type"] = SecurityType.SPAC.value
        elif types[0] == SecurityType.UNRESOLVED.value:
            first["security_type"] = next((t for t in types if t != types[0]), types[0])
        kept.append(first)
        old = group.iloc[1:]
        pairs |= {
            (s, first["symbol"], a, b)
            for s, a, b in zip(old["symbol"], old["life_start"], old["life_end"], strict=True)
        }
    out = pd.concat([rows[~twin], pd.DataFrame(kept)], ignore_index=True)
    return out, pd.DataFrame(sorted(pairs), columns=list(RENAME_COLUMNS))


def band_members(members: pd.DataFrame, band: Band) -> pd.DataFrame:
    """One band's rows, in the shape strategies read (`universe.members_on`)."""
    return members[members["rank"].between(band.first, band.last)].reset_index(drop=True)


# ---------------------------------------------------------------- screening the sweep
YearBars = Mapping[str, Sequence[tuple[str, float, float]]]  # symbol -> [(year start, close, shares)]


def screen_sweep(
    bars: YearBars, listings: Listings, cutoffs: Mapping[int, float], config: BroadConfig
) -> list[str]:
    """Tickers worth daily bars: traded enough in some year to have reached `max_rank`.

    `cutoffs`: per year, the lowest monthly dollar volume of the last member, measured on the names
    already cached. Adding candidates only raises it, so it is a safe lower bound.
    """
    floor = min(cutoffs.values(), default=0.0)
    share = config.sweep.window_share * config.membership.dollar_volume_days
    out = []
    for symbol, years in bars.items():
        if listings.never_common(symbol):
            continue
        close = {int(y[:4]): c for y, c, _ in years}
        for y, _, shares in years:
            year = int(y[:4])
            price = max([config.sweep.price_floor, *(close.get(k, 0.0) for k in (year - 1, year, year + 1))])
            if shares * price >= share * cutoffs.get(year, floor):
                out.append(symbol)
                break
    return sorted(out)
