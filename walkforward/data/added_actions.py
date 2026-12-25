"""Corporate actions the vendor doesn't list, kept by hand with a source each (`configs/added_actions.yaml`).

SLGN's 2:1 split of 2017 or FOXA's new company of 2019 are missing from Alpaca's list, so their price
jumps looked like news. The rows join the vendor's when actions are read (`ActionStore.read`) and are never
written into the cache. If the vendor later lists the same event, its row wins. An added row is dated by its
ex-date like any other, so point-in-time reads treat it the same way.

`configs/dividend_corrections.yaml` corrects wrong dividends: it says what was paid on an ex-date, and the
vendor's dividends of the day are ignored (XLF 2016-09-19: Alpaca lists the 0.139 XLRE shares paid for each
share as $0.139 in cash). These become rows with the detail `INSTEAD`, one for each payment, or one of $0 if
nothing was paid. They have a file of their own because code frozen on 2026-12-25 reads the added actions
beside the reserve list in January 2028: **that file's form must not change before 2028-01-10.**

**The reserve (SPEC §9.4).** The repo is public and the research agent works in a clone of it. So the
rows of reserved companies stay out of `configs/`: each table has a second file of the same form beside the
reserve list (`data/reserve/`), which git ignores and the agent's container never mounts. Where the
reserve list is, the second files must be too: research stops without it, the services go on and warn
(`load_what_is_there`). Where it isn't (the agent, CI, a worktree), the first file is all there is.

A research run records the added rows it used, and `wf reproduce` replays exactly those (`from_records`). A
run from before this table recorded none, so it is reproduced without any.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal, TypeVar

import numpy as np
import pandas as pd
import yaml
from pydantic import Field, ValidationError, model_validator

from walkforward.config import StrictModel, load_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.base import ACTION_COLUMNS, ActionKind, empty_actions

log = logging.getLogger(__name__)

ADDED_ACTIONS = Path("configs/added_actions.yaml")
CORRECTIONS = Path("configs/dividend_corrections.yaml")
RECORD_COLUMNS = ("symbol", "ex_date", "kind", "ratio", "amount")
ADDED_BROKEN = "added corporate actions incomplete"  # the services' warning; research stops instead
SAME_EVENT_SESSIONS = 3  # the vendor's row of the same kind this near is the same event ...
SAME_DIVIDEND = 0.1  # ... for a dividend only if its cash differs by no more than this share

INSTEAD = "instead"  # `detail` of such a row, and its mark in a run's record

T = TypeVar("T", bound=StrictModel)
_Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class AddedAction(StrictModel):
    """One event. A spin-off is only flagged, like the vendor's: its value needs the other company's price."""

    symbol: str = Field(pattern=r"^[A-Z][A-Z.]*$")
    ex_date: date
    kind: Literal["split", "dividend", "spinoff"]
    ratio: _Positive | None = None  # split: new shares for each old one
    cash: _Positive | None = None  # dividend: dollars for each old share
    evidence: Literal["proven", "likely"]
    source: str = Field(pattern=r"^https://")
    note: str = Field(min_length=1)
    active: bool = True
    reason: str | None = None  # why an inactive row isn't used

    @model_validator(mode="after")
    def _complete(self) -> AddedAction:
        if (self.ratio is not None) != (self.kind == "split") or self.ratio == 1:
            raise ValueError("a split, and only a split, needs a ratio other than 1")
        if (self.cash is not None) != (self.kind == "dividend"):
            raise ValueError("a dividend, and only a dividend, needs its cash amount")
        if self.active == (self.reason is not None):
            raise ValueError("a row is either active or has a reason why not")
        return self


class AddedActions(StrictModel):
    actions: list[AddedAction]

    @model_validator(mode="after")
    def _once(self) -> AddedActions:
        keys = [(a.symbol, a.ex_date, a.kind) for a in self.actions]
        if len(set(keys)) < len(keys):
            raise ValueError("added actions: one row a symbol, ex-date and kind")
        return self


class DividendCorrection(StrictModel):
    """All that was paid in cash on one ex-date."""

    symbol: str = Field(pattern=r"^[A-Z][A-Z.]*$")
    ex_date: date
    paid: list[_Positive]  # dollars for each old share, one for each payment; empty: nothing
    evidence: Literal["proven", "likely"]
    source: str = Field(pattern=r"^https://")
    note: str = Field(min_length=1)


class DividendCorrections(StrictModel):
    corrections: list[DividendCorrection]

    @model_validator(mode="after")
    def _once(self) -> DividendCorrections:
        keys = [(c.symbol, c.ex_date) for c in self.corrections]
        if len(set(keys)) < len(keys):
            raise ValueError("dividend corrections: one row a symbol and ex-date")
        return self


class AddedActionsError(ValueError):
    """A table of added actions is missing or wrong. The text gives places in the file, never a company.

    Raised `from None`: the traceback of the original error would quote the row."""


def _wrong(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in exc.errors())


def read_rows(path: Path = ADDED_ACTIONS) -> list[AddedAction]:
    return _read(path, AddedActions).actions


def read_corrections(path: Path = CORRECTIONS) -> list[DividendCorrection]:
    return _read(path, DividendCorrections).corrections


def _read(path: Path, table: type[T]) -> T:
    try:
        return load_config(path, table)
    except FileNotFoundError:
        raise AddedActionsError(f"{path} is missing") from None
    except ValidationError as exc:
        raise AddedActionsError(f"{path}: {_wrong(exc)}") from None
    except (OSError, ValueError, yaml.YAMLError) as exc:  # a YAML error would quote the line
        raise AddedActionsError(f"{path} can't be read ({type(exc).__name__})") from None


def load_added_actions(
    calendar: MarketCalendar, path: Path = ADDED_ACTIONS, *, reserve_table: Path | None = None
) -> pd.DataFrame:
    """The active rows, in the action store's columns; with those kept beside `reserve_table`, if it is there.
    A missing file is an error: silently reading unadjusted prices would go unnoticed."""
    rows = read_rows(path)
    if reserve_table is not None:
        beside = reserve_table.with_name(path.name)
        if _expected(beside, reserve_table):
            try:
                rows = AddedActions(actions=[*rows, *read_rows(beside)]).actions
            except ValidationError as exc:
                raise AddedActionsError(f"{path} and {beside}: {_wrong(exc)}") from None
    active = [a for a in rows if a.active]
    for a in active:
        try:
            for n in (-SAME_EVENT_SESSIONS, SAME_EVENT_SESSIONS):  # `not_listed` looks that far
                calendar.offset_sessions(a.ex_date, n)
            known = calendar.is_session(a.ex_date)
        except ValueError:
            known = False
        if not known:
            raise AddedActionsError(f"{path}: row {rows.index(a) + 1} has no session on its ex-date")
    return from_records([(a.symbol, a.ex_date, a.kind, a.ratio or 1.0, a.cash or 0.0) for a in active])


def _expected(beside: Path, reserve_table: Path) -> bool:
    """The second file belongs beside the reserve list (README)."""
    return beside.exists() or reserve_table.exists()


def load_corrections(
    calendar: MarketCalendar, path: Path = CORRECTIONS, *, reserve_table: Path | None = None
) -> pd.DataFrame:
    """The corrected dividends as `INSTEAD` rows, from both files as in `load_added_actions`."""
    rows = read_corrections(path)
    if reserve_table is not None:
        beside = reserve_table.with_name(path.name)
        if _expected(beside, reserve_table):
            try:
                rows = DividendCorrections(corrections=[*rows, *read_corrections(beside)]).corrections
            except ValidationError as exc:
                raise AddedActionsError(f"{path} and {beside}: {_wrong(exc)}") from None
    for n, c in enumerate(rows, 1):
        try:
            known = calendar.is_session(c.ex_date)
        except ValueError:
            known = False
        if not known:
            raise AddedActionsError(f"{path}: row {n} has no session on its ex-date")
    dividend = ActionKind.DIVIDEND.value
    return from_records(
        [(c.symbol, c.ex_date, dividend, 1.0, cash, INSTEAD) for c in rows for cash in c.paid or [0.0]]
    )


def load_tables(calendar: MarketCalendar, reserve_table: Path) -> pd.DataFrame:
    """Everything kept by hand: the added actions and the corrected dividends."""
    added = load_added_actions(calendar, reserve_table=reserve_table)
    corrected = load_corrections(calendar, reserve_table=reserve_table)
    if (twice := _in_both(added, corrected)).any():
        raise AddedActionsError(_BOTH.format(twice.sum()))
    return _together([added, corrected])


_BOTH = "{} added dividend(s) on a day that dividend_corrections.yaml has too: every payment belongs there"


def _in_both(added: pd.DataFrame, corrected: pd.DataFrame) -> np.ndarray:
    """Added dividends of a day whose payments the corrections list in full: they would be paid twice."""
    return paid_on(added, set(zip(corrected["symbol"], corrected["ex_date"], strict=True)))


def _together(tables: Iterable[pd.DataFrame]) -> pd.DataFrame:
    rows = [t for t in tables if len(t)]
    return pd.concat(rows, ignore_index=True) if rows else empty_actions()


def load_what_is_there(calendar: MarketCalendar, reserve_table: Path) -> tuple[pd.DataFrame, str | None]:
    """For the services, which must run whatever these files look like: of each table the rows of both files,
    else only the public ones, else none; and what is wrong."""
    tables, problems = [], []
    for load, none in ((load_added_actions, "No added row"), (load_corrections, "No dividend correction")):
        try:
            tables.append(load(calendar, reserve_table=reserve_table))
            continue
        except Exception as exc:  # no exit may ever depend on this
            problem = str(exc) if isinstance(exc, AddedActionsError) else type(exc).__name__
        try:
            tables.append(load(calendar))
            left = "Only the public rows are used"
        except Exception:
            left = f"{none} is used"
        log.warning("%s: %s. %s", ADDED_BROKEN, problem, left)
        problems.append(f"{problem}. {left}")
    if len(tables) == 2 and (twice := _in_both(*tables)).any():
        problem = f"{_BOTH.format(twice.sum())}. Only the corrections are used for it"
        log.warning("%s: %s", ADDED_BROKEN, problem)
        problems.append(problem)
        tables[0] = tables[0][~twice]
    return _together(tables), "; ".join(problems) or None


def from_records(records: Iterable[Sequence[object]]) -> pd.DataFrame:
    """Rows as a run recorded them (`to_records`), in the action store's columns."""
    rows: list[tuple[object, ...]] = []
    ids: Counter[str] = Counter()
    for symbol, day, kind, ratio, amount, *more in records:  # `more`: whether it is an `instead`
        ex = day if isinstance(day, date) else date.fromisoformat(str(day))
        what = ActionKind(str(kind)).value
        cells = (symbol, ex, what, float(str(ratio)), float(str(amount)))
        name = f"added-{symbol}-{ex}-{what}"
        ids[name] += 1
        name += f"-{ids[name]}" if ids[name] > 1 else ""
        rows.append((name, *cells, INSTEAD if any(more) else "added"))
    return pd.DataFrame(rows, columns=list(ACTION_COLUMNS)) if rows else empty_actions()


def to_records(added: pd.DataFrame) -> list[list[object]]:
    """The rows as plain values, for a run's record."""
    rows = added[[*RECORD_COLUMNS, "detail"]].itertuples(index=False, name=None)
    return [
        [str(s), d.isoformat(), str(k), float(r), float(a), *([INSTEAD] if detail == INSTEAD else [])]
        for s, d, k, r, a, detail in rows
    ]


def not_listed(added: pd.DataFrame, listed: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
    """`added` without the events that `listed` has too: same symbol and kind within three sessions.

    A dividend must also pay about the same cash: an ordinary one beside a merger's cash is another event. A
    split's ratio isn't compared: two rows of one split would apply it twice. An `instead` always stays."""
    if added.empty or listed.empty:
        return added
    near = listed[listed["symbol"].isin(set(added["symbol"]))]
    theirs: dict[tuple[str, str], list[tuple[date, float]]] = {}
    for symbol, kind, day, size in _events(near):
        theirs.setdefault((symbol, kind), []).append((day, size))
    keep = []
    for (symbol, kind, day, size), detail in zip(_events(added), added["detail"], strict=True):
        events = theirs.get((symbol, kind), []) if detail != INSTEAD else []
        if events:
            first = calendar.offset_sessions(day, -SAME_EVENT_SESSIONS)
            last = calendar.offset_sessions(day, SAME_EVENT_SESSIONS)
            events = [e for e in events if first <= e[0] <= last]
        if kind == ActionKind.DIVIDEND.value:
            events = [e for e in events if abs(e[1] / size - 1) <= SAME_DIVIDEND]
        if events:
            _warn(symbol, kind, day, size, *events[0])
        keep.append(not events)
    return added[keep]


def paid_on(actions: pd.DataFrame, days: set[tuple[str, date]]) -> np.ndarray:
    """Which rows are dividends of one of these symbols and ex-dates."""
    pairs = zip(actions["symbol"], actions["ex_date"], strict=True)
    there = np.fromiter((p in days for p in pairs), bool, len(actions))
    return there & (actions["kind"] == ActionKind.DIVIDEND.value).to_numpy()


def _events(actions: pd.DataFrame) -> Iterator[tuple[str, str, date, float]]:
    """Symbol, kind, ex-date, and a dividend's cash or else the ratio."""
    columns = (actions[c] for c in ("symbol", "kind", "ex_date", "ratio", "amount"))
    for symbol, kind, day, ratio, amount in zip(*columns, strict=True):
        yield symbol, kind, day, float(amount if kind == ActionKind.DIVIDEND.value else ratio)


@cache
def _warn(symbol: str, kind: str, ours: date, size: float, theirs: date, listed: float) -> None:
    """Once a process: the store is read thousands of times."""
    log.warning(
        "%s %s %s: the vendor lists it (%s; ratio or cash %g there, %g here), the added row is ignored",
        symbol, kind, ours, theirs, listed, size,
    )  # fmt: skip


def with_added(actions: pd.DataFrame, added: pd.DataFrame) -> pd.DataFrame:
    """`actions` plus `added`, in the store's order: on one day a dividend comes before a split, so its amount
    is for each old share. An `instead` first removes the dividends of its day."""
    if added.empty:
        return actions
    instead = added[added["detail"] == INSTEAD]
    if len(instead):
        days = set(zip(instead["symbol"], instead["ex_date"], strict=True))
        actions = actions[~paid_on(actions, days)].reset_index(drop=True)
        added = added[(added["detail"] != INSTEAD) | (added["amount"] > 0)].reset_index(drop=True)
        if added.empty:
            return actions
    both = pd.concat([actions, added[list(ACTION_COLUMNS)]], ignore_index=True) if len(actions) else added
    return both.sort_values(["symbol", "ex_date", "kind"], kind="stable").reset_index(drop=True)
