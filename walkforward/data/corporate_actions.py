"""Local store of corporate actions: fetches what is not yet covered, and the newest days again (SPEC §3.4).

All symbols share one small Parquet file (`<root>/actions/actions.parquet`).
Coverage is tracked in the manifest under the dataset name `actions`, in
calendar days (ex-dates), and never extends past today: Alpaca lists actions
ahead, but they can still change, and nothing may use them before their ex-date.

Entries also come late or change. So the ex-dates of the last `settle_days` are
asked for again, at most every `recheck_hours`. Rows are added, or replaced by
the same id or by their successor under a new one (`_superseded`), never just
removed: an entry that is missing in an answer can be a fault of the answer. If
the successor was already stored, the old one goes once it is missing in two
answers in a row that list the successor (`_missing_twice`), with an alert; the
file `MISSING` remembers the first of the two. This is said only once, perhaps
by a process that sends no alerts: `UNTOLD` keeps it for one that does.
Coverage doesn't show the repeats: an offline read is never refused for days
that were asked for once. `changes.jsonl` beside the file keeps what arrived,
changed or was gone afterwards and when, because a later replay sees it and the
live run did not.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from copy import copy
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd

from walkforward.data.added_actions import INSTEAD, not_listed, paid_on, with_added
from walkforward.data.calendar import MarketCalendar
from walkforward.data.lost_files import refuse_lost
from walkforward.data.manifest import (
    ACTIONS,
    Manifest,
    Partition,
    file_sha256,
    gaps,
    merge_intervals,
    stored_path,
)
from walkforward.data.ratelimit import RetryableError
from walkforward.data.sources.base import (
    ACTION_COLUMNS,
    STOCK_DIVIDEND,
    ActionKind,
    ActionSource,
    SourceError,
    empty_actions,
)

log = logging.getLogger(__name__)

DATASET = ACTIONS
KEY = ["id", "symbol", "kind"]
Key = tuple[str, str, str]
Keys = set[Key]
REPEAT_FAILED = "corporate actions not asked again"  # the runner's warning
NO_ANSWER = (RetryableError, SourceError, OSError, ValueError)  # not a fault in our own code (KeyError ...)
Ranges = list[tuple[date, date]]
MISLISTED = "dividend counted once or not at all"  # the runner's warning
WITHDRAWN = "corporate action replaced"  # the runner's warning
MOVED = "dividend listed on another day"  # the runner's warning
MISSING = "missing.json"  # beside the actions: key -> [missing since, already said]
UNTOLD = "untold.jsonl"  # beside the actions: [title, body] of alerts by processes that can't send any
FORGET = timedelta(days=7)  # an older first answer no longer makes "two in a row"
# The versions of `mislisted`. A run records the newest, and `wf reproduce` repeats it with the one it
# recorded: a change of the rule needs a new version here, and the older ones must give what they gave.
MISLISTED_RULES = ("2026-12-25", "2026-12-26")
MISLISTED_RULE = MISLISTED_RULES[-1]
SAME_AMOUNT = 1e-4  # a smaller share, or $0.000001, between two amounts of a day and label is only a rounding
SAME_PAYMENT = 5e-3  # how near two amounts must be to the split's ratio to be one payment
RATIO_AS_CASH = 1e-4  # a cash amount this near the ratio of the day's stock dividend is that ratio


class CacheMissError(LookupError):
    """Offline read asked for data that has not been fetched."""


# Alpaca reports unit conversions and acquisition exchange ratios as `unit_splits`. They don't split the
# symbol's shares (PANW 2026-02-11: ratio 2.2005 with no price change), so they're kept as `other`
# (flagged, never price-adjusted). Older cached rows mapped them to `split`: corrected on read.
NON_PRICE_SPLITS = ("unit_splits",)
FIX_COLUMNS = ("id", "symbol", "ex_date", "kind", "fix")  # fix: drop | flag


def normalize_actions(df: pd.DataFrame) -> pd.DataFrame:
    """Corrected on read, whatever the cache recorded: `unit_splits` rows as `other`, stock dividends with
    their real ratio (they were stored one too high), and a split filed twice counted once."""
    if df.empty or "detail" not in df.columns:
        return df
    split = df["kind"] == ActionKind.SPLIT.value
    wrong = split & df["detail"].isin(NON_PRICE_SPLITS)
    doubled = split & (df["detail"] == "stock_dividends")
    if wrong.any() or doubled.any():
        df = df.copy()
        df.loc[wrong, "kind"] = ActionKind.OTHER.value
        high = doubled & (df["ratio"] >= 2)
        df.loc[high, "ratio"] = (df.loc[high, "ratio"] - 1).round(9)
        df.loc[doubled, "detail"] = STOCK_DIVIDEND
        split = split & ~wrong
    again = split & df.assign(ratio=df["ratio"].round(6))[split].duplicated(
        ["symbol", "ex_date", "ratio"]
    ).reindex(df.index, fill_value=False)
    return df[~again].reset_index(drop=True) if again.any() else df


def mislisted(actions: pd.DataFrame, rule: str = MISLISTED_RULE) -> np.ndarray:
    """Which dividends of the vendor's list weren't paid (`normalize_actions` comes first):

    - the same dividend again (symbol, ex-date, label, and the amount but for a rounding): Alpaca lists some
      under two or three ids. Two real payments that look the same are in `configs/dividend_corrections.yaml`;
    - the ratio of a stock dividend as dollars: 5% in shares also stands there as $1.05 in cash;
    - the payment for each new share, if the one for each old share is listed too: on the day of a reverse
      split 1:4, $0.15 also stood there as $0.60. The engine pays dividends for old shares. (Not in the
      `rule` of 2026-12-25.)"""
    if rule not in MISLISTED_RULES:
        raise ValueError(
            f"no rule {rule!r} for wrong dividends in this version of the code: {MISLISTED_RULES}"
        )
    cash = (actions["kind"] == ActionKind.DIVIDEND.value).to_numpy()
    rows = actions[cash]
    wrong = _again(rows)
    shares = actions[(actions["kind"] == ActionKind.SPLIT.value) & (actions["detail"] == STOCK_DIVIDEND)]
    if len(shares):
        ratios = dict(
            zip(zip(shares["symbol"], shares["ex_date"], strict=True), shares["ratio"], strict=True)
        )
        paid = zip(rows["symbol"], rows["ex_date"], rows["amount"], strict=True)
        as_cash = (abs(float(a) - ratios.get((s, d), np.inf)) < RATIO_AS_CASH for s, d, a in paid)
        wrong = wrong | np.fromiter(as_cash, bool, len(rows))
    left = ~wrong  # only these: a stock dividend's ratio as dollars is no payment for old shares
    if rule != "2026-12-25":
        wrong[left] = _per_new_share(rows[left], actions)
    out = np.zeros(len(actions), dtype=bool)
    out[cash] = wrong
    return out


def _again(dividends: pd.DataFrame) -> np.ndarray:
    """Which of these repeat another one of the same symbol, ex-date and label."""
    same = ["symbol", "ex_date", "detail"]
    out = np.zeros(len(dividends), dtype=bool)
    at = np.flatnonzero(dividends.duplicated(same, keep=False))  # few: this runs at every read
    several = dividends.iloc[at]
    kept: dict[tuple[object, ...], float] = {}
    cells = zip(*(several[c] for c in same), several["amount"], at, strict=True)
    for *day, amount, i in sorted(cells, key=lambda c: c[-2]):  # stable: of equal ones the first stays
        last = kept.get(tuple(day))
        if last is not None and amount - last < max(SAME_AMOUNT * last, 1e-6):
            out[i] = True
        else:
            kept[tuple(day)] = amount
    return out


def _per_new_share(dividends: pd.DataFrame, actions: pd.DataFrame) -> np.ndarray:
    """Which of these are another one of the same symbol, ex-date and label, over the day's split ratio."""
    out = np.zeros(len(dividends), dtype=bool)
    at = np.flatnonzero(dividends.duplicated(["symbol", "ex_date", "detail"], keep=False))
    if not len(at):
        return out
    several = dividends.iloc[at]
    split = actions[(actions["kind"] == ActionKind.SPLIT.value) & actions["symbol"].isin(several["symbol"])]
    ratios = split.groupby(["symbol", "ex_date"])["ratio"].prod()
    amounts = [float(a) for a in several["amount"]]
    listed: dict[tuple[object, ...], list[float]] = {}
    days = list(zip(several["symbol"], several["ex_date"], several["detail"], strict=True))
    for day, amount in zip(days, amounts, strict=True):
        listed.setdefault(day, []).append(amount)
    for i, day, amount in zip(at, days, amounts, strict=True):
        ratio = float(ratios.get(day[:2], 1.0))
        if abs(ratio - 1) > SAME_PAYMENT:
            out[i] = any(old > 0 and abs(amount * ratio / old - 1) < SAME_PAYMENT for old in listed[day])
    return out


def share_changes(actions: pd.DataFrame) -> pd.DataFrame:
    """The actions after which an order's number of shares or its symbol is wrong: splits, reverse splits,
    stock dividends and new symbols. Not a ratio of 1, nor a name change that keeps the symbol."""
    if actions.empty:
        return actions
    split = (actions["kind"] == ActionKind.SPLIT.value) & ((actions["ratio"] - 1).abs() > 1e-9)
    renamed = [_new_symbol(str(d)) for d in actions["detail"]]
    return actions[split | pd.Series(renamed, index=actions.index)].reset_index(drop=True)


def _new_symbol(detail: str) -> bool:
    """`name_changes OLD -> NEW`; without the symbols (stored before 2026-12-23) it may be a new one."""
    kind, _, symbols = detail.partition(" ")
    old, _, new = symbols.partition(" -> ")
    return kind.startswith("name_change") and (not symbols or old != new)


def with_inherited(actions: pd.DataFrame, inherited: pd.DataFrame) -> pd.DataFrame:
    """`actions` plus those of `inherited` for the same symbols, in the store's order."""
    if inherited.empty:
        return actions
    both = pd.concat([actions, inherited[list(ACTION_COLUMNS)]], ignore_index=True)
    return both.sort_values(["symbol", "ex_date", "kind"], kind="stable").reset_index(drop=True)


def with_fixes(actions: pd.DataFrame, fixes: pd.DataFrame) -> pd.DataFrame:
    """`actions` after a universe's fixes (`FIX_COLUMNS`): `drop` rows removed, `flag` rows as `other`."""
    if actions.empty or fixes.empty:
        return actions
    keys = [(*k,) for k in zip(*(actions[c] for c in FIX_COLUMNS[:-1]), strict=True)]
    fix = dict(zip(zip(*(fixes[c] for c in FIX_COLUMNS[:-1]), strict=True), fixes["fix"], strict=True))
    what = pd.Series([fix.get(k) for k in keys], index=actions.index, dtype=object)
    out = actions[what != "drop"].copy()
    out.loc[what[out.index] == "flag", "kind"] = ActionKind.OTHER.value
    return out.reset_index(drop=True)


@dataclass(frozen=True)
class Changes:
    """How an answer differs from what is stored, as rows in `ACTION_COLUMNS`."""

    added: pd.DataFrame
    changed: pd.DataFrame  # as they are now; the same `KEY` was stored with other values
    gone: pd.DataFrame  # stored for the symbols and ex-dates asked for, but not in the answer


def _by_key(rows: pd.DataFrame) -> dict[tuple[str, str, str], tuple[object, ...]]:
    values = [(*v,) for v in rows[list(ACTION_COLUMNS)].itertuples(index=False)]
    return dict(zip(rows[KEY].itertuples(index=False, name=None), values, strict=True))


def _keyed(rows: pd.DataFrame, keys: Keys) -> pd.Series:
    return pd.Series([k in keys for k in rows[KEY].itertuples(index=False, name=None)], rows.index, bool)


def _within(rows: pd.DataFrame, symbols: Iterable[str], start: date, end: date) -> pd.DataFrame:
    return rows[rows["symbol"].isin(set(symbols)) & (rows["ex_date"] >= start) & (rows["ex_date"] <= end)]


def compare(stored: pd.DataFrame, answer: pd.DataFrame, asked: tuple[Iterable[str], date, date]) -> Changes:
    """`answer` against `stored`, where `asked` = (symbols, first ex-date, last ex-date) is all it covers."""
    before, now = _by_key(stored[stored["symbol"].isin(set(answer["symbol"]))]), _by_key(answer)
    twice = {*stored[stored.duplicated(KEY)][KEY].itertuples(index=False, name=None)}
    new = {k for k in now if k not in before}
    other = {k for k, row in now.items() if k in before and (before[k] != row or k in twice)}
    there = _within(stored, *asked)
    gone = ~_keyed(there, set(now))
    return Changes(answer[_keyed(answer, new)], answer[_keyed(answer, other)], there[gone])


def _read_missing(path: Path) -> dict[Key, tuple[datetime, bool]]:
    """Which stored rows were missing in the last answer while a successor was listed, and since when. A file
    that can't be read counts as none: then a row stays one answer longer."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        out: dict[Key, tuple[datetime, bool]] = {}
        for key, (since, said) in saved.items():
            i, symbol, kind = json.loads(key)
            out[i, symbol, kind] = (datetime.fromisoformat(since).astimezone(UTC), bool(said))
        return out
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        log.warning("%s can't be read, so it starts anew: %s", path.name, exc)
        return {}


def _superseded(changes: Changes) -> Keys:
    """Rows that are gone while the same answer newly brings their successor under another id; if kept, both
    would count. A split: the same ratio, on whatever day asked for; else the same kind and ex-date."""
    out: Keys = set()
    for g in changes.gone.to_dict("records"):
        for a in changes.added.to_dict("records"):
            moved = g["kind"] == ActionKind.SPLIT.value and abs(g["ratio"] - a["ratio"]) < 1e-9
            if (g["symbol"], g["kind"]) == (a["symbol"], a["kind"]) and (
                moved or g["ex_date"] == a["ex_date"]
            ):
                out.add((g["id"], g["symbol"], g["kind"]))
    return out


def _successors(gone: pd.DataFrame, answer: pd.DataFrame, days: int) -> tuple[dict[Key, str], dict[Key, str]]:
    """For rows that are gone while the answer lists another that can be their successor: what to say. First
    those that would count twice: a split with the same ratio at most `days` away, or another amount of a
    dividend with the same ex-date and label (a special one is no successor of a regular one, and the same
    amount counts once already). Then dividends with the same amount and label on another day: only to be
    said, since a fund can pay the same again."""
    twice: dict[Key, str] = {}
    moved: dict[Key, str] = {}
    listed = answer[answer["symbol"].isin(set(gone["symbol"]))].to_dict("records")
    for g in gone.to_dict("records"):
        key = (str(g["id"]), str(g["symbol"]), str(g["kind"]))
        for a in listed:
            if (g["symbol"], g["kind"]) != (a["symbol"], a["kind"]):
                continue
            apart = abs((g["ex_date"] - a["ex_date"]).days)
            if g["kind"] == ActionKind.SPLIT.value:
                if abs(g["ratio"] - a["ratio"]) < 1e-9 and apart <= days:
                    twice[key] = (
                        f"{g['symbol']} split of {g['ex_date']} ({g['ratio']:g}), "
                        f"instead {a['ex_date']} ({a['ratio']:g})"
                    )
            elif g["kind"] == ActionKind.DIVIDEND.value and g["detail"] == a["detail"]:
                same = abs(g["amount"] - a["amount"]) < max(SAME_AMOUNT * g["amount"], 1e-6)
                text = f"{g['symbol']} dividend of {g['ex_date']} ({g['amount']:g}), "
                if not apart and not same:
                    twice[key] = text + f"instead {a['ex_date']} ({a['amount']:g})"
                elif same and 0 < apart <= days:
                    moved[key] = text + f"listed {a['ex_date']} ({a['amount']:g})"
    return twice, {k: text for k, text in moved.items() if k not in twice}


class ActionStore:
    """Fetch-once store of corporate actions that asks again for the newest ex-dates."""

    def __init__(
        self,
        root: Path,
        manifest: Manifest,
        source: ActionSource | None = None,
        *,
        symbols_per_request: int = 100,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        added: pd.DataFrame | None = None,
        calendar: MarketCalendar | None = None,
        settle_days: int = 0,
        recheck_hours: float = 0.0,
        retry_minutes: float = 0.0,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`added`: events the vendor doesn't list (`added_actions`); they need the `calendar`.
        `settle_days`: how many calendar days back `ensure` asks again (0: never), after a failure not before
        `retry_minutes`."""
        if added is not None and len(added) and calendar is None:
            raise ValueError("added actions need the calendar")
        self.root = root
        self.path = stored_path(root, DATASET, "*", "all")
        self.manifest = manifest
        self.source = source
        self.symbols_per_request = symbols_per_request
        self._today = today
        self.added = added if added is not None else empty_actions()
        self.calendar = calendar
        # which wrong dividends are left out; None: they are read too (`wf reproduce` of older runs)
        self.mislisted_rule: str | None = MISLISTED_RULE
        self._loaded: tuple[tuple[int, int, int], pd.DataFrame] | None = None  # file stamp, its rows
        self.settle_days = settle_days
        self.recheck_hours = recheck_hours
        self.retry_minutes = retry_minutes
        self._now = now  # the wall clock: others can stand still while the computer sleeps
        self._asked: dict[str, tuple[datetime, date]] = {}  # the newest days: asked when, up to which ex-date
        self._failed: datetime | None = None  # the last repeat without an answer
        self._told: date | None = None  # the day of the last `alert`
        self._gone: Keys = set()  # missing in an answer and noted
        self._said: set[tuple[str, date]] = set()  # days of wrong dividends already said
        self.alert: Callable[[str, str], object] | None = None  # besides the log; only the runner has one
        self.progress: Callable[[], object] = lambda: None  # called after each request

    def missing(self, symbols: Iterable[str], start: date, end: date) -> dict[str, list[tuple[date, date]]]:
        """Uncovered calendar-day ranges per symbol (symbols with none are omitted)."""
        end = min(end, self._today())
        if end < start:
            return {}
        cov = self.manifest.coverage_many(DATASET, symbols)
        out = {s: gaps(start, end, iv) for s, iv in cov.items()}
        return {s: g for s, g in out.items() if g}

    def ensure(self, symbols: Sequence[str], start: date, end: date) -> int:
        """Fetch whatever is missing, and the newest ex-dates again if that is due. Returns the API calls."""
        end = min(end, self._today())
        todo = self.missing(symbols, start, end)
        if self.source is None:
            if todo:
                raise CacheMissError(
                    f"corporate actions missing for {len(todo)} symbol(s) and no source configured"
                )
            return 0
        never = dict(todo)
        again = (self._today() - timedelta(days=self.settle_days), end)
        if start <= end and again[0] <= end:
            for symbol in self._due(symbols, end):
                todo[symbol] = merge_intervals([*todo.get(symbol, []), again])
        if todo:  # before the requests, whose errors can be passed over; a new file would hide the loss
            refuse_lost(self.root, self.manifest, DATASET)
        calls_before, failed = self.source.calls, False
        for batch, s, e in self._batches(todo):
            needed = any(first <= e and last >= s for x in batch for first, last in never.get(x, []))
            if failed and not needed:
                continue
            began = self._now()
            try:
                answer = normalize_actions(self.source.fetch_actions(batch, s, e))
            except NO_ANSWER as exc:
                if needed:
                    raise
                failed = True
                self._not_repeated(exc)
                continue
            self._store(answer, (batch, s, e))
            self.manifest.add_coverage(DATASET, batch, s, e)
            if s <= again[0] and e == end:
                self._asked.update(dict.fromkeys(batch, (began, end)))
            self.progress()
        return self.source.calls - calls_before

    def _not_repeated(self, exc: Exception) -> None:
        """The days were fetched before, so what is stored is used. Said every day while it lasts."""
        body = f"{type(exc).__name__}: {exc}. Late splits and dividends can be missing until it works again"
        log.warning("%s: %s", REPEAT_FAILED, body)
        self._failed = self._now()
        today = self._failed.date()
        if self._told != today:
            self._told = today
            self._tell(REPEAT_FAILED, body)

    def recheck(self, start: date, *, write: bool) -> Changes:
        """Ask again for ex-dates from `start` on: every symbol, but only days once fetched. With `write`,
        rows that aren't there are added; none is changed or removed. Returns every difference."""
        if self.source is None:
            raise CacheMissError("asking again for corporate actions needs a source")
        cov = self.manifest.coverage_many(DATASET, self.manifest.symbols(DATASET))
        todo = {
            symbol: days
            for symbol, intervals in cov.items()
            if (days := [(max(s, start), e) for s, e in intervals if e >= start])
        }
        found = []
        for batch, s, e in self._batches(todo):
            fetched = normalize_actions(self.source.fetch_actions(batch, s, e))
            found.append(compare(self._own(), fetched, (batch, s, e)))
            self.progress()

        def together(parts: list[pd.DataFrame]) -> pd.DataFrame:
            rows = [p for p in parts if len(p)]
            return pd.concat(rows, ignore_index=True) if rows else empty_actions()

        out = Changes(
            together([c.added for c in found]),
            together([c.changed for c in found]),
            together([c.gone for c in found]),
        )
        if write:
            self._store(out.added, (list(todo), date.max, date.min), replace=False)
        return out

    def _due(self, symbols: Iterable[str], end: date) -> list[str]:
        """Those whose newest days weren't asked for lately, or not up to `end`."""
        if not self.settle_days:
            return []
        now, pause = self._now(), timedelta(hours=self.recheck_hours)
        if self._failed and self._failed <= now < self._failed + timedelta(minutes=self.retry_minutes):
            return []  # the 09:00 warm-up must not wait for Alpaca at every sleeve

        def lately(symbol: str) -> bool:
            when, up_to = self._asked.get(symbol, (None, date.min))
            # a time still to come: the clock was set back
            return when is not None and when <= now < when + pause and up_to >= end

        return [s for s in symbols if not lately(s)]

    def _batches(self, todo: dict[str, Ranges]) -> Iterable[tuple[list[str], date, date]]:
        """Requests for the days in `todo`: symbols with the same days together."""
        by_range: dict[tuple[tuple[date, date], ...], list[str]] = defaultdict(list)
        for symbol, days in sorted(todo.items()):
            by_range[tuple(days)].append(symbol)
        for ranges, group in by_range.items():
            for i in range(0, len(group), self.symbols_per_request):
                batch = sorted(group[i : i + self.symbols_per_request])
                yield from ((batch, s, e) for s, e in ranges)

    def read(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        """What prices are adjusted with and dividends are paid from: `listed` without the `mislisted` rows,
        plus the added actions; optionally for some symbols."""
        symbols = None if symbols is None else set(symbols)
        listed = self._paid(symbols)
        return with_added(listed, self._applied(listed, symbols))

    def added_in(self, symbols: Iterable[str]) -> pd.DataFrame:
        """The added actions that `read` joins for these symbols."""
        symbols = set(symbols)
        return self._applied(self._paid(symbols), symbols)

    def _paid(self, symbols: set[str] | None) -> pd.DataFrame:
        """`listed` without the `mislisted` rows. Added rows are compared with this: a wrong row that isn't
        read must not hide the right one."""
        listed = self.listed(symbols)
        rule = self.mislisted_rule
        if rule is not None and len(listed) and (wrong := mislisted(listed, rule)).any():
            listed = listed[~wrong].reset_index(drop=True)
        return listed

    def _applied(self, listed: pd.DataFrame, symbols: set[str] | None) -> pd.DataFrame:
        added = self.added if symbols is None else self.added[self.added["symbol"].isin(symbols)]
        return added if self.calendar is None else not_listed(added, listed, self.calendar)

    def replace_added(
        self, added: pd.DataFrame, calendar: MarketCalendar, *, rule: str | None = MISLISTED_RULE
    ) -> ActionStore:
        """The same store with other added actions (`wf reproduce`: those the run used). `rule`: the
        version of `mislisted` to leave rows out by; None reads them too."""
        out = copy(self)
        out.added, out.calendar, out.mislisted_rule = added, calendar, rule
        return out

    def listed(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        """The vendor's actions as stored, optionally for some symbols only (`normalize_actions` applied)."""
        if not self.path.exists():
            self.manifest.guard(DATASET)  # first: `refuse_lost` would block once more at each read
            refuse_lost(self.root, self.manifest, DATASET)
            return empty_actions()
        df = self._stored()
        if symbols is not None:
            df = df[df["symbol"].isin(set(symbols))]
        return normalize_actions(df.reset_index(drop=True))

    def _stored(self) -> pd.DataFrame:
        """The file's rows, kept in memory until the file changes (every write replaces the file, also one
        by another process). Callers must not change the frame."""
        stat = self.path.stat()  # before reading: a file replaced in between is read again next time
        stamp = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
        loaded = self._loaded
        if loaded is None or loaded[0] != stamp:
            df = pd.read_parquet(self.path)
            df["ex_date"] = [d if isinstance(d, date) else pd.Timestamp(d).date() for d in df["ex_date"]]
            loaded = self._loaded = (stamp, df)
        return loaded[1]

    def _own(self) -> pd.DataFrame:
        """The vendor's rows: never the added or inherited ones, as this is written to the cache."""
        return ActionStore.listed(self)

    def _store(
        self, answer: pd.DataFrame, asked: tuple[Sequence[str], date, date], *, replace: bool = True
    ) -> None:
        """Add the rows of `answer`; with `replace` also in place of those with the same `KEY`. The others
        stay as they are and in their order. Compared with the file as it is now: another process may have
        stored some of them since the request."""
        self._pass_on()
        old = self._own()
        changes = compare(old, answer, asked)
        rows = pd.concat([changes.added, changes.changed]) if replace else changes.added
        after = _superseded(changes) if replace else set()
        out, moved = self._missing_twice(old, answer, asked, after) if replace else ({}, {})
        after |= set(out)
        gone = changes.gone[~_keyed(changes.gone, self._gone | after)]
        cov = self.manifest.coverage_many(DATASET, asked[0])
        late = [
            any(s <= day <= e for s, e in cov.get(str(symbol), []))
            for symbol, day in zip(changes.added["symbol"], changes.added["ex_date"], strict=True)
        ]
        before = _keyed(old, {*_by_key(rows)} | after)
        if len(rows) or before.any():
            merged = pd.concat([old[~before], rows], ignore_index=True)
            self._write(merged.sort_values(["symbol", "ex_date", "kind"], kind="stable"))
        self._note(
            late=changes.added[pd.Series(late, changes.added.index, bool)],
            changed=changes.changed if replace else empty_actions(),
            before=old[before],
            replaced=old[_keyed(old, after)],
            gone=gone,
        )
        self._gone.update(_by_key(gone))
        if out:
            self._say(
                WITHDRAWN,
                f"{'; '.join(out.values())}. Alpaca listed both and has now left out the first twice in a "
                "row, so only the second counts. If both are real, the first returns when it is listed again",
            )
        if moved:
            self._say(
                MOVED,
                f"{'; '.join(moved.values())}. The first is no longer listed, but both still count: look at "
                "the company's announcement. A payment that didn't happen belongs in "
                "dividend_corrections.yaml, with an empty list",
            )
        self._say_mislisted(answer)

    def _tell(self, title: str, body: str) -> None:
        if self.alert is not None:
            self.alert(title, body)

    def _say(self, title: str, body: str) -> None:
        """For what no other process will notice again: without an `alert` it waits in a file."""
        log.warning("%s: %s", title, body)
        self._tell(title, body)
        if self.alert is None:
            try:
                with self.path.with_name(UNTOLD).open("a", encoding="utf-8") as out:
                    out.write(json.dumps([title, body]) + "\n")
            except OSError as exc:
                log.warning("%s not written: %s", UNTOLD, exc)

    def _pass_on(self) -> None:
        """Send what other processes left in `UNTOLD`. Renamed first, so that they can add to a new file, and
        deleted once sent: after a crash in between, it is sent again."""
        path = self.path.with_name(UNTOLD)
        taken = path.with_suffix(".sending")
        if self.alert is None or not (path.exists() or taken.exists()):
            return
        try:
            if not taken.exists():
                path.replace(taken)
            lines = taken.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            log.warning("%s can't be read: %s", UNTOLD, exc)
            return
        for line in lines:
            try:
                title, body = json.loads(line)
            except (ValueError, TypeError):  # half a line after a crash
                log.warning("%s: a line can't be read", UNTOLD)
                continue
            self.alert(str(title), str(body))
        try:
            taken.unlink()
        except OSError as exc:
            log.warning("%s not deleted: %s", taken.name, exc)

    def _missing_twice(
        self, old: pd.DataFrame, answer: pd.DataFrame, asked: tuple[Sequence[str], date, date], done: Keys
    ) -> tuple[dict[Key, str], dict[Key, str]]:
        """Of the `_successors`, those that were already missing in the answer before, so that one incomplete
        answer takes nothing out. The two are at least half of `recheck_hours` apart, because several services
        ask, perhaps within the same bad minute. Remembered in a file, as many processes ask only once."""
        there = _within(old, *asked)
        gone = there[~_keyed(there, set(_by_key(answer)) | done)]
        twice, moved = _successors(gone, answer, self.settle_days)
        path, now = self.path.with_name(MISSING), self._now()
        known = _read_missing(path)
        if not (known or twice or moved):
            return {}, {}
        # a row that was listed again, or is gone without a successor, starts anew; so does one not stored
        judged = set(there[KEY].itertuples(index=False, name=None))
        stored = set(old[old["symbol"].isin({k[1] for k in known})][KEY].itertuples(index=False, name=None))
        kept = {k: v for k, v in known.items() if k in stored and k not in judged}
        out: dict[Key, str] = {}
        say: dict[Key, str] = {}
        for key, text in {**twice, **moved}.items():
            since, said = known.get(key, (now, False))
            # the clock was set back; or nobody asked for long, or an older version did, which keeps no memory
            if since > now or (not said and now - since > FORGET):
                since = now
            if key in known and now - since >= timedelta(hours=self.recheck_hours / 2):
                if key in twice:
                    out[key] = text
                    continue
                if not said:
                    say[key] = text
                said = True
            kept[key] = (since, said)
        if kept != known:
            tmp = path.with_name(f"missing.{uuid4().hex}.tmp")
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                lines = {json.dumps(k): [t.isoformat(), said] for k, (t, said) in kept.items()}
                tmp.write_text(json.dumps(lines), encoding="utf-8")
                tmp.replace(path)
            except OSError as exc:  # it is noticed one answer later, or said twice
                log.warning("%s not written: %s", MISSING, exc)
                tmp.unlink(missing_ok=True)
        return out, say

    def _say_mislisted(self, answer: pd.DataFrame) -> None:
        """Rows of the last `settle_days` that `read` leaves out: a person must see whether two such payments
        are real. Once a process and day, also if another process stored them: only the runner passes it on.
        Older ones are only corrected: a first fetch brings many."""
        recent = answer[answer["ex_date"] >= self._today() - timedelta(days=self.settle_days)]
        if not self.settle_days or recent.empty:
            return
        known = self.added[self.added["detail"] == INSTEAD]
        done = self._said | set(zip(known["symbol"], known["ex_date"], strict=True))
        wrong = recent[mislisted(recent)]
        wrong = wrong[~paid_on(wrong, done)]
        if wrong.empty:
            return
        self._said.update(zip(wrong["symbol"], wrong["ex_date"], strict=True))
        cells = zip(wrong["symbol"], wrong["ex_date"], wrong["amount"], strict=True)
        body = "; ".join(f"{s} {d}: ${a:g}" for s, d, a in cells)
        body += ". If they were paid, they belong in dividend_corrections.yaml"
        log.warning("%s: %s", MISLISTED, body)
        self._tell(MISLISTED, body)

    def _write(self, rows: pd.DataFrame) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"actions.{uuid4().hex}.tmp")  # each writer its own, also across containers
        try:
            rows.reset_index(drop=True).to_parquet(tmp, index=False)
            tmp.replace(self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self._loaded = None
        self.manifest.record_partition(
            Partition(DATASET, "*", "all", file_sha256(self.path), len(rows), self.path.stat().st_size)
        )

    def _note(
        self,
        *,
        late: pd.DataFrame,
        changed: pd.DataFrame,
        before: pd.DataFrame,
        replaced: pd.DataFrame,
        gone: pd.DataFrame,
    ) -> None:
        """Rows for days that were already read: written down with the time, since a replay sees them now. A
        changed one with what was stored; `replaced`: removed for its successor, which is `late`; one that is
        gone stays stored and is noted once a process."""
        if not (len(late) or len(changed) or len(replaced) or len(gone)):
            return
        log.warning(
            "corporate actions for days already fetched: %d late, %d changed, %d replaced, %d gone "
            "(changes.jsonl)",
            len(late), len(changed), len(replaced), len(gone),
        )  # fmt: skip
        at = self._now().isoformat(timespec="seconds")
        lines = []
        for name, rows in (("late", late), ("changed", changed), ("replaced", replaced), ("gone", gone)):
            for row in rows[list(ACTION_COLUMNS)].to_dict("records"):
                line = {"at": at, "change": name, **row}
                if name == "changed":
                    same = before[_keyed(before, {(row["id"], row["symbol"], row["kind"])})]
                    line["before"] = same[list(ACTION_COLUMNS)].to_dict("records")
                lines.append(json.dumps(line, default=str) + "\n")
        try:
            with self.path.with_name("changes.jsonl").open("a", encoding="utf-8") as out:
                out.writelines(lines)
        except OSError as exc:  # the rows are stored: a missing note stops nothing
            log.warning("changes.jsonl not written: %s", exc)


class InheritedActionStore(ActionStore):
    """A store that also reads actions filed under a company's earlier tickers (`inherited`).

    Alpaca files bars under a company's latest ticker but leaves its actions under the ticker of the day:
    BALL's bars halve on 2017-05-17 while the split is filed under BLL. Only reading differs: fetching goes
    to the plain store, so inherited rows are never written into the shared cache. `fixes` first removes what
    another company filed under the ticker, and flags spin-offs filed as splits.
    """

    def __init__(self, base: ActionStore, inherited: pd.DataFrame, fixes: pd.DataFrame | None = None) -> None:
        super().__init__(
            base.path.parents[1],
            base.manifest,
            base.source,
            symbols_per_request=base.symbols_per_request,
            today=base._today,
            added=base.added,
            calendar=base.calendar,
            settle_days=base.settle_days,
            recheck_hours=base.recheck_hours,
            retry_minutes=base.retry_minutes,
            now=base._now,
        )
        self.mislisted_rule = base.mislisted_rule
        self.base = base
        self.inherited = inherited
        self.fixes = fixes if fixes is not None else pd.DataFrame(columns=list(FIX_COLUMNS))

    def ensure(self, symbols: Sequence[str], start: date, end: date) -> int:
        return self.base.ensure(symbols, start, end)

    def recheck(self, start: date, *, write: bool) -> Changes:
        return self.base.recheck(start, write=write)

    def replace_added(
        self, added: pd.DataFrame, calendar: MarketCalendar, *, rule: str | None = MISLISTED_RULE
    ) -> InheritedActionStore:
        base = self.base.replace_added(added, calendar, rule=rule)  # `bind_universe` starts from it again
        return InheritedActionStore(base, self.inherited, self.fixes)

    def listed(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        extra = self.inherited
        if symbols is not None:
            symbols = set(symbols)
            extra = extra[extra["symbol"].isin(symbols)]
        return with_inherited(with_fixes(super().listed(symbols), self.fixes), extra)
