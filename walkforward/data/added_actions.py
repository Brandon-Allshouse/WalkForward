"""Corporate actions the vendor doesn't list, kept by hand with a source each (`configs/added_actions.yaml`).

SLGN's 2:1 split of 2017 or FOXA's new company of 2019 are missing from Alpaca's list, so their price
jumps looked like news. The rows join the vendor's when actions are read (`ActionStore.read`) and are never
written into the cache. If the vendor later lists the same event, its row wins. An added row is dated by its
ex-date like any other, so point-in-time reads treat it the same way.

**The reserve (SPEC §9.4).** The repo is public and the research agent works in a clone of it. So the
rows of reserved companies stay out of `configs/`: they are in a second file of the same form beside the
reserve list (`data/reserve/`), which git ignores and the agent's container never mounts. Where the
reserve list is, the second file must be too: research stops without it, the services go on and warn
(`load_what_is_there`). Where it isn't (the agent, CI, a worktree), the first file is all there is.

A research run records the added rows it used, and `wf reproduce` replays exactly those (`from_records`). A
run from before this table recorded none, so it is reproduced without any.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, Sequence
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

import pandas as pd
import yaml
from pydantic import Field, ValidationError, model_validator

from walkforward.config import StrictModel, load_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.base import ACTION_COLUMNS, ActionKind, empty_actions

log = logging.getLogger(__name__)

ADDED_ACTIONS = Path("configs/added_actions.yaml")
RECORD_COLUMNS = ("symbol", "ex_date", "kind", "ratio", "amount")
ADDED_BROKEN = "added corporate actions incomplete"  # the services' warning; research stops instead
SAME_EVENT_SESSIONS = 3  # the vendor's row of the same kind this near is the same event ...
SAME_DIVIDEND = 0.1  # ... for a dividend only if its cash differs by no more than this share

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


class AddedActionsError(ValueError):
    """A table of added actions is missing or wrong. The text gives places in the file, never a company.

    Raised `from None`: the traceback of the original error would quote the row."""


def _wrong(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in exc.errors())


def read_rows(path: Path = ADDED_ACTIONS) -> list[AddedAction]:
    try:
        return load_config(path, AddedActions).actions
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
        if beside.exists() or reserve_table.exists():  # the second file belongs beside the list (README)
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


def load_what_is_there(calendar: MarketCalendar, reserve_table: Path) -> tuple[pd.DataFrame, str | None]:
    """For the services, which must run whatever these files look like: the rows of both, else only the public
    ones, else none; and what is wrong."""
    try:
        return load_added_actions(calendar, reserve_table=reserve_table), None
    except Exception as exc:  # no exit may ever depend on this
        problem = str(exc) if isinstance(exc, AddedActionsError) else type(exc).__name__
    try:
        rows, left = load_added_actions(calendar), "Only the public rows are used"
    except Exception:
        rows, left = empty_actions(), "No added row is used"
    log.warning("%s: %s. %s", ADDED_BROKEN, problem, left)
    return rows, f"{problem}. {left}"


def from_records(records: Iterable[Sequence[object]]) -> pd.DataFrame:
    """Rows as a run recorded them (`to_records`), in the action store's columns."""
    rows = []
    for symbol, day, kind, ratio, amount in records:
        ex = day if isinstance(day, date) else date.fromisoformat(str(day))
        what = ActionKind(str(kind)).value
        cells = (symbol, ex, what, float(str(ratio)), float(str(amount)))
        rows.append((f"added-{symbol}-{ex}-{what}", *cells, "added"))
    return pd.DataFrame(rows, columns=list(ACTION_COLUMNS)) if rows else empty_actions()


def to_records(added: pd.DataFrame) -> list[list[object]]:
    """The rows as plain values, for a run's record."""
    rows = added[list(RECORD_COLUMNS)].itertuples(index=False, name=None)
    return [[str(s), d.isoformat(), str(k), float(r), float(a)] for s, d, k, r, a in rows]


def not_listed(added: pd.DataFrame, listed: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
    """`added` without the events that `listed` has too: same symbol and kind within three sessions.

    A dividend must also pay about the same cash: an ordinary one beside a merger's cash is another event. A
    split's ratio isn't compared: two rows of one split would apply it twice."""
    if added.empty or listed.empty:
        return added
    near = listed[listed["symbol"].isin(set(added["symbol"]))]
    theirs: dict[tuple[str, str], list[tuple[date, float]]] = {}
    for symbol, kind, day, size in _events(near):
        theirs.setdefault((symbol, kind), []).append((day, size))
    keep = []
    for symbol, kind, day, size in _events(added):
        events = theirs.get((symbol, kind), [])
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
    is for each old share."""
    if added.empty:
        return actions
    both = pd.concat([actions, added[list(ACTION_COLUMNS)]], ignore_index=True) if len(actions) else added
    return both.sort_values(["symbol", "ex_date", "kind"], kind="stable").reset_index(drop=True)
