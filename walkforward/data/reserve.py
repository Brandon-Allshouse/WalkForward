"""The reserve: half of the mid and small caps, set aside so that new ideas can be proven on them (SPEC §9.4).

**Rule.** A company is *reserved* if SHA-256 of a fixed published text and its company number falls in the
lower `reserve.share` of the range. Its months in the bands `mid` and `small` (ranks 101 to 1,500 by dollar
volume) are then closed to exploration, in all years. The large band, the top-100 universe and funds stay
open.

**Company.** Tickers and SEC company numbers (CIK) that belong together count as one company: a company that
changed its number or ticker, two share classes, two tickers with the same bars. A ticker that two companies
used one after the other joins them too, because their bars are in one file. The company's key is its
smallest CIK; without a CIK (banks that report to the FDIC, a few funds) it is `ticker:` and its first
ticker in the alphabet.

**Never redrawn.** The draw is stored in `data/reserve/assignment.parquet`, written once by `freeze` and
only added to by `extend`, both run by a person; no service writes it. A new number or ticker of a known
company inherits its half, also when a later link joins companies of different halves (then the new one
counts as reserved, and the old ones keep their halves). Each batch of rows has a hash that covers the batch
before it, and `reserve.founding_sha256` in `configs/system.yaml` fixes the first. `load` refuses a table
that was changed.

**A reserved company that becomes large** (the hard case). It opens on the first day of its first month in
the large band or the top 100, and not earlier: warm-up bars from before would be returns of closed months,
and would tell who becomes large later. It stays open while it was large within the last `keep_open_months`,
so that a company near rank 100 keeps an unbroken history. After that it is closed for good, even if it
becomes large again: the prices on both sides of a gap would give the return over it. All of this follows
from past lists only, so what is missing says nothing about the future. A reserved company's rows in `mid`
and `small` are left out even while it is open: what is left there is a fair half of the band. Those few
months belong to neither half.

**Promised samples.** Two studies written before the reserve keep their full declared samples: the second
sample of insider purchases (`2026-12-22-insider-same-day`) and the filing gaps (`2026-12-22-filing-gaps`);
both were closed on 2026-12-23 without a run.

**What it can't do.** Earlier studies saw both halves: reversal, momentum, breakouts, earnings drift,
insider purchases, buybacks, sharp moves with and without a filing and lagging small caps can't be proven
here, and their reports show full-sample results. The halves share the same years and the same market: the
reserve protects nothing market-wide (calendar, timing, volatility, sectors, funds, options). The main
folder holds everything: scripts there keep to the rule only by using `OpenHalf`, and band runs of `wf
backtest` on the host don't.

    python -m walkforward.data.reserve freeze     draw the halves once
    python -m walkforward.data.reserve extend     add new companies and numbers (after a rebuilt universe)
    python -m walkforward.data.reserve check      verify the table and the files beside it
                                                  (`added_actions.yaml`, `dividend_corrections.yaml`,
                                                  `known_losses.yaml`), count, and look
                                                  for reserved companies in the public tables
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from walkforward.config import ReserveConfig, load_system_config
from walkforward.data.added_actions import (
    ADDED_ACTIONS,
    CORRECTIONS,
    AddedActionsError,
    load_tables,
    read_corrections,
    read_rows,
)
from walkforward.data.broad_universe import DEFAULT_BROAD_CONFIG, load_broad_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.endings import RESERVED_LOSSES, KnownLoss, KnownLossesError, load_known_losses

TICKER, CIK = "ticker", "cik"
Name = tuple[str, str]  # (TICKER or CIK, value)
COLUMNS = ["kind", "value", "company", "reserved", "batch"]
UNIVERSE = "universe/universe.parquet"
BROAD = "universe/us_broad"
LISTS = (UNIVERSE, f"{BROAD}/large.parquet", f"{BROAD}/mid.parquet", f"{BROAD}/small.parquet")
OPEN_LISTS = LISTS[:2]
CLOSED_LISTS = LISTS[2:]
CIK_TABLES = (
    "earnings_broad/mapping.parquet",
    "earnings_broad/tickers.parquet",
    "earnings/tickers.parquet",
)
SAME_BARS = (f"{BROAD}/renames.parquet", f"{BROAD}/classes.parquet")  # columns `dropped` and `kept`
ACTIONS = "actions/actions.parquet"  # name changes: both tickers share the action's id
METADATA = b"walkforward_reserve"


class ReserveError(RuntimeError):
    """The reserve table is missing, was changed, or can't be written."""


def is_drawn(company: str, config: ReserveConfig) -> bool:
    """The draw: is SHA-256 of `text|company` in the lower `share` of its range?"""
    number = int(hashlib.sha256(f"{config.text}|{company}".encode()).hexdigest(), 16)
    return number < int(config.share * 2**256)


# ---------------------------------------------------------------- companies
def _groups(names: Iterable[Name], links: Iterable[tuple[Name, Name]]) -> list[set[Name]]:
    """Names joined by links, directly or through others."""
    parent: dict[Name, Name] = {}

    def root(name: Name) -> Name:
        parent.setdefault(name, name)
        while parent[name] != name:
            parent[name] = parent[parent[name]]
            name = parent[name]
        return name

    for name in names:
        root(name)
    for a, b in links:
        first, second = sorted((root(a), root(b)))
        parent[second] = first
    out: dict[Name, set[Name]] = defaultdict(set)
    for name in list(parent):
        out[root(name)].add(name)
    return [out[key] for key in sorted(out)]


def _table(root: Path, rel: str) -> pd.DataFrame | None:
    path = root / rel
    return pd.read_parquet(path) if path.exists() else None


def cik_links(root: Path) -> list[tuple[str, str]]:
    """`(ticker, cik)` pairs from the filings' ticker tables."""
    tables = [t for t in (_table(root, rel) for rel in CIK_TABLES) if t is not None]
    pairs = {(str(s), str(c)) for t in tables for s, c in zip(t["ticker"], t["cik"], strict=True)}
    return sorted(pairs)


def name_changes(root: Path) -> list[tuple[str, str]]:
    """The tickers of each filed name change that shows both."""
    table = _table(root, ACTIONS)
    if table is None:
        return []
    changes = table[table["detail"].astype(str).str.startswith("name_change")]
    pairs = {tuple(sorted({str(s) for s in both})) for _, both in changes.groupby("id")["symbol"]}
    return sorted((p[0], p[1]) for p in pairs if len(p) == 2)


def companies(root: Path) -> list[set[Name]]:
    """Every company that was ever on a list, as the set of its tickers and numbers."""
    lists = [t for t in (_table(root, rel) for rel in LISTS) if t is not None]
    if len(lists) < len(LISTS):
        raise ReserveError(f"no membership tables in {root}: the reserve needs {', '.join(LISTS)}")
    members: set[Name] = {(TICKER, str(s)) for t in lists for s in t["symbol"].unique()}
    links: list[tuple[Name, Name]] = [((TICKER, s), (CIK, c)) for s, c in cik_links(root)]
    for rel in SAME_BARS:
        table = _table(root, rel)
        if table is not None:
            pairs = zip(table["dropped"], table["kept"], strict=True)
            links += [((TICKER, str(a)), (TICKER, str(b))) for a, b in pairs]
    links += [((TICKER, a), (TICKER, b)) for a, b in name_changes(root)]
    return [g for g in _groups(members, links) if g & members]


def company_key(names: Iterable[Name]) -> str:
    """The smallest CIK, else `ticker:` and the first ticker."""
    names = sorted(names)  # "cik" sorts before "ticker"
    kind, value = names[0]
    return value if kind == CIK else f"{TICKER}:{value}"


# ---------------------------------------------------------------- the stored table
def _digest(rows: pd.DataFrame, previous: str) -> str:
    lines = sorted(
        f"{kind}|{value}|{company}|{int(reserved)}"
        for kind, value, company, reserved in rows[COLUMNS[:4]].itertuples(index=False)
    )
    return hashlib.sha256("\n".join([previous, *lines]).encode()).hexdigest()


@dataclass(frozen=True)
class Assignment:
    """The drawn halves: one row for each ticker and number."""

    table: pd.DataFrame
    batches: tuple[dict[str, object], ...]  # each `{added, rows, sha256}`
    config: ReserveConfig

    @property
    def founding_sha256(self) -> str:
        return str(self.batches[0]["sha256"])

    @property
    def sha256(self) -> str:
        return str(self.batches[-1]["sha256"])

    def names(self) -> dict[Name, tuple[str, bool]]:
        rows = self.table[COLUMNS[:4]].itertuples(index=False)
        return {(str(k), str(v)): (str(c), bool(r)) for k, v, c, r in rows}

    def verify(self) -> None:
        previous = f"{self.config.text}|{self.config.share}"
        counts = self.table["batch"].value_counts().to_dict()
        if counts != {i: b["rows"] for i, b in enumerate(self.batches)}:
            raise ReserveError("the reserve table was changed: its batches don't have their recorded sizes")
        for i, batch in enumerate(self.batches):
            previous = _digest(self.table[self.table["batch"] == i], previous)
            if previous != batch["sha256"]:
                raise ReserveError(f"the reserve table was changed: batch {i} doesn't match its hash")
        expected = self.config.founding_sha256
        if expected is not None and self.founding_sha256 != expected:
            raise ReserveError("the reserve table is not the one that configs/system.yaml names")

    def save(self, path: Path) -> None:
        self.verify()
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"text": self.config.text, "share": self.config.share, "batches": list(self.batches)}
        table = pa.Table.from_pandas(self.table, preserve_index=False)
        table = table.replace_schema_metadata(
            {**(table.schema.metadata or {}), METADATA: json.dumps(meta).encode()}
        )
        tmp = path.with_suffix(".tmp")
        pq.write_table(table, tmp)
        tmp.replace(path)


def load_assignment(root: Path, config: ReserveConfig) -> Assignment:
    """The stored table, checked against its hashes and the config."""
    path = root / config.table
    if not path.exists():
        raise ReserveError(
            f"no reserve table at {path}: a person draws it once with "
            "`python -m walkforward.data.reserve freeze`"
        )
    stored = pq.read_table(path)
    meta = json.loads((stored.schema.metadata or {}).get(METADATA, b"{}"))
    if (meta.get("text"), meta.get("share")) != (config.text, config.share):
        raise ReserveError(f"{path} was drawn with another rule than the one in configs/system.yaml")
    out = Assignment(stored.to_pandas(), tuple(meta["batches"]), config)
    out.verify()
    return out


def _with_batch(
    old: Assignment | None, rows: list[tuple[str, str, str, bool]], added: date, config: ReserveConfig
) -> Assignment:
    number = len(old.batches) if old else 0
    new = pd.DataFrame(sorted(rows), columns=COLUMNS[:4]).assign(batch=number)
    previous = old.sha256 if old else f"{config.text}|{config.share}"
    batch: dict[str, object] = {
        "added": added.isoformat(),
        "rows": len(new),
        "sha256": _digest(new, previous),
    }
    table = pd.concat([old.table, new], ignore_index=True) if old else new
    return Assignment(table, (*(old.batches if old else ()), batch), config)


def draw(groups: Iterable[set[Name]], added: date, config: ReserveConfig) -> Assignment:
    """The first table."""
    rows = []
    for group in groups:
        key = company_key(group)
        rows += [(kind, value, key, is_drawn(key, config)) for kind, value in group]
    return _with_batch(None, rows, added, config)


def extended(old: Assignment, groups: Iterable[set[Name]], added: date) -> Assignment:
    """`old` with the names it doesn't have yet; nothing in it changes."""
    known = old.names()
    rows = []
    for group in groups:
        new = group - known.keys()
        if not new:
            continue
        halves = {known[name] for name in group & known.keys()}
        if halves:  # inherits; of two halves the closed one
            key, reserved = min(halves, key=lambda half: (not half[1], half[0]))
        else:
            key = company_key(group)
            reserved = is_drawn(key, old.config)
        rows += [(kind, value, key, reserved) for kind, value in new]
    return _with_batch(old, rows, added, old.config) if rows else old


# ---------------------------------------------------------------- what is open when
@dataclass(frozen=True)
class Window:
    """The days on which a company is open, both included."""

    start: date
    end: date

    def holds(self, day: date) -> bool:
        return self.start <= day <= self.end

    def holds_month(self, month: str) -> bool:
        """Is any day of a month (`2020-07`) in it?"""
        return self.start.isoformat()[:7] <= month <= self.end.isoformat()[:7]


ALWAYS = Window(date.min, date.max)
NEVER = Window(date.max, date.min)


def open_window(large: Iterable[date], months: Sequence[date], keep_open_months: int) -> Window:
    """When a reserved company is open: from its first large month until `keep_open_months` months after the
    last one, where a gap longer than that ends it for good. `months`: the first days of all list months,
    sorted. Days before the first list belong to its month: no list existed that they could give away."""
    place = {month: i for i, month in enumerate(months)}
    at = sorted({place[month] for month in large})
    if not at:
        return NEVER
    last = at[0]
    for i in at[1:]:
        if i > last + keep_open_months:
            break
        last = i
    after = last + keep_open_months + 1
    start = date.min if at[0] == 0 else months[at[0]]
    return Window(start, months[after] - timedelta(days=1) if after < len(months) else date.max)


class OpenHalf:
    """What may be explored. `lists`: the membership tables that exist, by their names in `LISTS`.

    A ticker nobody has assigned yet counts as reserved until a person runs `extend`; a number that no table
    knows is drawn by the rule, without being stored.
    """

    def __init__(
        self,
        assignment: Assignment,
        lists: Mapping[str, pd.DataFrame],
        links: Iterable[tuple[str, str]] = (),
    ) -> None:
        self.assignment = assignment
        self._names = assignment.names()
        later: dict[Name, tuple[str, bool]] = {}  # numbers newer than the table: by their ticker
        for ticker, cik in links:
            name, half = (CIK, cik), self._names.get((TICKER, ticker))
            if half is not None and name not in self._names and (half[1] or name not in later):
                later[name] = half
        self._names |= later
        self.months = sorted({day for table in lists.values() for day in table["effective_date"]})
        large: dict[str, set[date]] = defaultdict(set)
        for rel in OPEN_LISTS:
            if rel in lists:
                for symbol, day in lists[rel][["symbol", "effective_date"]].itertuples(index=False):
                    large[self.company(symbol)[0]].add(day)
        keep = assignment.config.keep_open_months
        self._windows = {company: open_window(days, self.months, keep) for company, days in large.items()}

    @classmethod
    def load(cls, root: Path | None = None, config: ReserveConfig | None = None) -> OpenHalf:
        """From the main data folder; `ReserveError` if the table is missing or was changed."""
        if root is None or config is None:
            system = load_system_config()
            root, config = root or system.data.root, config or system.reserve
        assignment = load_assignment(root, config)
        tables = {rel: _table(root, rel) for rel in LISTS}
        return cls(assignment, {rel: t for rel, t in tables.items() if t is not None}, cik_links(root))

    @property
    def assigned(self) -> set[str]:
        """The tickers that have a half."""
        return {value for kind, value in self._names if kind == TICKER}

    def company(self, symbol: str) -> tuple[str, bool]:
        """`(company, reserved)` of a ticker."""
        return self._names.get((TICKER, symbol), (f"{TICKER}:{symbol}", True))

    def window(self, symbol: str) -> Window:
        return self._window(*self.company(symbol))

    def window_of_cik(self, cik: str) -> Window:
        half = self._names.get((CIK, cik)) or (cik, is_drawn(cik, self.assignment.config))
        return self._window(*half)

    def _window(self, company: str, reserved: bool) -> Window:
        return self._windows.get(company, NEVER) if reserved else ALWAYS

    def members(self, rel: str, table: pd.DataFrame) -> pd.DataFrame:
        """A membership table without what is closed: in `mid` and `small` every reserved company, in the
        large lists the months after a reserved company was closed for good."""
        if rel in CLOSED_LISTS:
            return table[~table["symbol"].map(lambda s: self.company(s)[1]).astype(bool).to_numpy()]
        return self.rows(table, "effective_date")

    def rows(self, table: pd.DataFrame, *days: str, symbol: str = "symbol") -> pd.DataFrame:
        """The rows of an event table whose company is open on all the `days` columns. `symbol`: the column
        with the ticker, or with the CIK if its name contains "cik"."""
        find = self.window_of_cik if CIK in symbol else self.window
        windows = {name: find(str(name)) for name in table[symbol].unique()}
        return table[inside(table[symbol], [table[c] for c in days], windows)]

    def counts(self) -> dict[str, int]:
        companies = set(self._names.values())
        return {
            "companies": len(companies),
            "reserved": sum(reserved for _, reserved in companies),
            "names": len(self._names),
        }


def _ordinals(values: pd.Series) -> np.ndarray:
    """Days as numbers (times by their UTC day); a missing one lies outside every window."""
    days = pd.to_datetime(values, utc=True).dt.tz_localize(None).dt.normalize()
    out = (days - pd.Timestamp("1970-01-01")).dt.days.to_numpy(dtype=float, na_value=np.nan)
    return out + date(1970, 1, 1).toordinal()


def inside(names: pd.Series, days: Sequence[pd.Series], windows: Mapping[str, Window]) -> np.ndarray:
    """Is each row's name open on all of its days?"""
    start = names.map({n: w.start.toordinal() for n, w in windows.items()}).to_numpy(dtype=float)
    end = names.map({n: w.end.toordinal() for n, w in windows.items()}).to_numpy(dtype=float)
    keep = start <= end
    for values in days:
        day = _ordinals(values)
        keep &= (start <= day) & (day <= end)
    return keep


# ---------------------------------------------------------------- the public table of added actions
def shown(assignment: Assignment, symbols: Iterable[str], funds: Iterable[str]) -> int:
    """How many of these tickers belong to the reserve: only the number, never which. One without a half
    counts too, except the core `funds`."""
    half = {value: closed for (kind, value), (_, closed) in assignment.names().items() if kind == TICKER}
    known_open = {symbol for symbol, closed in half.items() if not closed} | (set(funds) - half.keys())
    return len(set(symbols) - known_open)


def check_known_losses(half: OpenHalf, public: Path, table: Path, funds: Iterable[str]) -> None:
    """Every known loss belongs to the half its company is in on its last session: closed ones only beside the
    reserve list, open ones only in the config. Errors give the row's place in its file, never a ticker."""
    config = load_broad_config(public).endings
    ours, both = config.known_losses, load_known_losses(config, table)

    def places(rows: Mapping[str, KnownLoss], *, is_open: bool) -> list[int]:
        days = [(s in funds or half.window(s).holds(k.last_session)) for s, k in rows.items()]
        return [i for i, day in enumerate(days, 1) if day == is_open]

    beside = table.with_name(RESERVED_LOSSES)
    if wrong := places(ours, is_open=False):
        raise ReserveError(
            f"{len(wrong)} known_losses in {public.as_posix()} belong to the reserve (rows "
            f"{', '.join(map(str, wrong))}): move them to {beside} before any commit"
        )
    if wrong := places({s: k for s, k in both.items() if s not in ours}, is_open=True):
        raise ReserveError(
            f"{len(wrong)} known_losses beside the reserve list are of open companies (rows "
            f"{', '.join(map(str, wrong))}): they belong in {public.as_posix()}"
        )


# ---------------------------------------------------------------- command
def freeze(root: Path, config: ReserveConfig, today: date) -> Assignment:
    """Draw and store the first table. Refused if there is one, or if it isn't the one the config names."""
    path = root / config.table
    if path.exists():
        raise ReserveError(f"{path} exists: the halves are drawn once. Use `extend` for new companies")
    out = draw(companies(root), today, config)
    out.save(path)
    return out


def extend(root: Path, config: ReserveConfig, today: date) -> Assignment:
    old = load_assignment(root, config)
    out = extended(old, companies(root), today)
    if out is not old:
        out.save(root / config.table)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m walkforward.data.reserve")
    parser.add_argument("command", choices=["freeze", "extend", "check"])
    parser.add_argument("--root", type=Path, default=None, help="data folder (default: data.root)")
    args = parser.parse_args(argv)
    system = load_system_config()
    root = args.root or system.data.root
    today = pd.Timestamp.now(tz="UTC").date()
    try:
        if args.command == "freeze":
            freeze(root, system.reserve, today)
        elif args.command == "extend":
            extend(root, system.reserve, today)
        half = OpenHalf.load(root, system.reserve)
        if args.command != "freeze":
            public = {
                ADDED_ACTIONS: [row.symbol for row in read_rows()],
                CORRECTIONS: [row.symbol for row in read_corrections()],
            }
            for path, symbols in public.items():
                if named := shown(half.assignment, symbols, system.universe.core):
                    raise ReserveError(
                        f"{named} tickers in {path.as_posix()} belong to the reserve: move them to "
                        f"{(root / system.reserve.table).with_name(path.name)} before any commit"
                    )
        if args.command == "check":  # research stops without the second files
            table = root / system.reserve.table
            load_tables(MarketCalendar(), table)
            check_known_losses(half, DEFAULT_BROAD_CONFIG, table, system.universe.core)
    except (ReserveError, AddedActionsError, KnownLossesError) as error:
        print(f"error: {error}")
        return 2
    n, batches = half.counts(), half.assignment.batches
    print(
        f"{n['reserved']} of {n['companies']} companies reserved ({n['names']} tickers and numbers, "
        f"{len(batches)} batches, the last from {batches[-1]['added']})\n"
        f"founding_sha256: {half.assignment.founding_sha256}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
