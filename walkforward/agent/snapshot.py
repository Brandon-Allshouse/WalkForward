"""The research agent's data: everything in `data/` cut at the research cutoff (SPEC §9.4).

The agent's container mounts only `data/research/` of the data, so its data has no holdout (the last
`evaluator.research_cutoff_months`) or anything forward. This module materializes that folder
from the main data folder, nightly. Three rules hold for every file it writes:

1. No row is dated after the cutoff.
2. Which rows and files exist follows from the rows up to the cutoff too, not from what is in the main
   folder today. A symbol is *known* if it was a member of the top-100 universe or of a broad band by the
   cutoff, or is a fund (the core ETFs and the ETFs with SIP minute bars). Nothing is kept for others.
3. Nothing of the reserve (`data/reserve.py`): half of the companies ranked 101 to 1,500 is set aside for
   main tests. A reserved company appears only while it is open, from its first month in the large band or the
   top 100 until two years after its last; its bars, actions, filings and purchases from other days are left
   out, warm-up included, and so are its rows in `mid` and `small`. Feature rows also wait until their longest
   window no longer reaches back before the opening. Coverage in the manifest stays whole, as for a stock that
   wasn't listed yet: it says what was asked for, not what came.

    bars/sip/1Day/                 known symbols, sessions <= cutoff
    bars/<other feeds, frames>/    funds, and top-100 members since the feed's minute bars begin (they are
                                   fetched for current members too, so an old member's files would tell
                                   that it came back after the cutoff)
    manifest.sqlite                partitions (hashes of the copies) and coverage of what is kept
    actions/actions.parquet        known symbols, ex_date <= cutoff; other companies' tickers in `detail` are
                                   cut out (spin-offs, name changes)
    universe/universe.parquet      decision and effective date <= cutoff
    universe/us_broad/<band>       the same
    universe/us_broad/endings      lives that ended more than `gap_sessions` before the cutoff: a later one
                                   may only be halted, and its cause may rest on later filings
    universe/us_broad/inherited_actions, action_fixes      known symbols, ex_date <= cutoff
    earnings*/tickers              known symbols, valid from <= cutoff; an end that was not certain by the
                                   cutoff, today's company name and how and when the row was found are blanked
    earnings*/filings              companies in `tickers`, available and tradable <= cutoff; when we fetched
                                   them (`first_seen_at`) is blanked
    insiders/purchases             made and known <= cutoff, all issuers, tickers as filed
    reference/sp500_changes        date <= cutoff, without the reasons (edited later) and closed companies
    features/<set>-<hash>/         stores built through the cutoff at most, rows of known symbols; a label
                                   that ends after the cutoff is blanked

Left out: the listings `reference/alpaca_assets` and `symbol_directory`. They are today's: a member missing
from them disappeared after the cutoff.

Later names: the vendor files a company's bars under its latest ticker, so a member renamed after the cutoff
stands in the tables under a name nobody knew. Its rows go back to the ticker of their day, from the
universe's `renames` and the name changes in the corporate actions (one filed under the later ticker only
counts if no archived directory shows that ticker by the cutoff); rows that cannot be are dropped and
counted (`SnapshotReport.unmapped`).

What the source has already lost cannot be restored here: a company whose ticker another one took over after
the cutoff has no bars under it, so it is missing. Band membership was also decided with listings seen
later (security type, share classes).

Incremental: a minute-bar month wholly before the cutoff is copied once (and again only if its
hash changes); the cutoff's own month and the daily files are rewritten truncated. A feature store
is copied again only when it is rebuilt or the choice of symbols changes. The first run with the reserve also
removes every feature store the agent built or began before it: it was made from data that is now closed.
Later runs remove unfinished stores and loose files in `features` that nobody wrote to since the last
snapshot; newer ones may be in use and are counted (`SnapshotReport.unfinished`). Data files in
folders that this module doesn't manage are only counted (`SnapshotReport.unmanaged`): a person looks at them.
Whatever the current rules leave out is removed from the folders
this module writes, files of earlier snapshots included; so is a feature store the agent built itself that
holds other symbols or later rows. `context/` (the weekly digest) is left alone: other jobs write it.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import time
from collections.abc import Callable, Collection
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from walkforward.config import ReserveConfig, SystemConfig
from walkforward.data.bars import NY
from walkforward.data.broad_universe import MembershipConfig, load_broad_config, traded
from walkforward.data.calendar import MarketCalendar
from walkforward.data.lost_files import LostFilesError, explain, lost_for_good
from walkforward.data.manifest import Manifest, Partition, file_sha256
from walkforward.data.reserve import (
    CLOSED_LISTS,
    Assignment,
    OpenHalf,
    Window,
    cik_links,
    inside,
    load_assignment,
)
from walkforward.data.sources.listings import read_directories
from walkforward.research.splits import research_cutoff

LABEL_PREFIX = "label_"
LABEL_END_PREFIX = "label_end_"
LABEL_TB_PREFIX = "label_tb_"
BANDS = ("large", "mid", "small")
UNIVERSE = "universe/universe.parquet"
BROAD = "universe/us_broad"
MEMBER_DATES = ("decision_date", "effective_date")
FILING_DATES = ("filing_date", "available_at", "tradable_session")
PURCHASES = "insiders/purchases.parquet"
PURCHASE_DATES = ("event_date", "knowledge_date")
RANKED_ON = "sip/1Day"  # the bars that universes are built from: cached for every candidate
FUND_MINUTES = "sip/1Min"
MANAGED = ("bars", "actions", "universe", "reference", "earnings", "earnings_broad", "insiders")
PANEL_BATCH = 200_000  # rows of a feature panel held in memory at a time
STORE_MANIFEST = "manifest.json"
MARKER = "SNAPSHOT.json"
NEED_RESERVE = (*CLOSED_LISTS, PURCHASES)  # tables that hold reserved companies
DATA_FILES = {
    ".parquet",
    ".csv",
    ".feather",
    ".arrow",
    ".pkl",
    ".pickle",
    ".npy",
    ".npz",
    ".db",
    ".sqlite",
    ".h5",
}


@dataclass
class SnapshotReport:
    cutoff: date
    copied: int = 0  # partitions copied whole
    truncated: int = 0  # partitions rewritten cut at the cutoff
    unchanged: int = 0  # already current
    skipped: int = 0  # wholly after the cutoff
    tables: int = 0
    feature_sets: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)  # feature stores built past the cutoff
    renamed: int = 0  # member rows moved from a later ticker to the one of their day
    unmapped: int = 0  # member rows under a later ticker with no earlier one to go to: dropped
    removed: int = 0  # files of earlier snapshots that are now left out
    reserved: dict[str, int] = field(default_factory=dict)  # table or dataset -> rows or files closed
    reserved_symbols: int = 0  # tickers of reserved companies that are nowhere in the snapshot
    unassigned: int = 0  # members the reserve table doesn't have: treated as reserved
    unmanaged: int = 0  # data files in folders this module doesn't manage
    unfinished: int = 0  # new files or stores without a manifest in `features`, and links: left alone
    seconds: float = 0.0

    def line(self) -> str:
        return (
            f"research snapshot through {self.cutoff}: {self.copied} partitions copied, "
            f"{self.truncated} truncated, {self.unchanged} unchanged, {self.skipped} after the cutoff; "
            f"{self.tables} tables; feature sets rewritten: {', '.join(self.feature_sets) or 'none'}"
            + (f"; left out (built past the cutoff): {', '.join(self.left_out)}" if self.left_out else "")
            + f"; {self.renamed} member rows moved off later tickers, {self.unmapped} dropped; "
            f"{self.removed} old files removed" + self._reserve_line() + f" ({self.seconds:.0f} s)"
        )

    def _reserve_line(self) -> str:
        if not self.reserved:
            return ""
        parts = ", ".join(f"{name} {n}" for name, n in sorted(self.reserved.items()))
        line = f"; reserve: {self.reserved_symbols} tickers left out; rows or files closed: {parts}"
        if self.unassigned:
            line += (
                f"; {self.unassigned} members without a half: run `python -m walkforward.data.reserve extend`"
            )
        if self.unmanaged:
            line += f"; {self.unmanaged} data files in other folders were not checked"
        if self.unfinished:
            line += f"; {self.unfinished} unfinished stores, loose files or links in features/ were left"
        return line


def _sessions(timestamps: pd.DatetimeIndex) -> pd.Index:
    return pd.Index(timestamps.tz_convert(NY).date, dtype=object)


def _days(values: pd.Series) -> pd.Series:
    """Dates or times as UTC days (missing ones as NaT, which no comparison lets through)."""
    return pd.to_datetime(values, utc=True).dt.tz_localize(None).dt.normalize()


def _cut(table: pd.DataFrame, columns: tuple[str, ...], cutoff: date) -> pd.DataFrame:
    """The rows whose dates are all known and not later. Times count by their UTC date, so an evening filing
    on the cutoff day is left out."""
    keep = pd.Series(True, index=table.index)
    for col in columns:
        keep &= _days(table[col]) <= pd.Timestamp(cutoff)
    return table[keep.to_numpy()]


def _first_instant_after(cutoff: date) -> pd.Timestamp:
    """Midnight New York time after the cutoff day: nothing at or after it may be seen."""
    return pd.Timestamp(cutoff + timedelta(days=1), tz=NY)


def _marked_reserve(dest: Path) -> dict[str, str] | None:
    """What the last complete snapshot in a folder says about the reserve it left out: None if it says
    nothing, empty if it can't be read."""
    path = dest / MARKER
    if not path.exists():
        return None
    try:
        out = json.loads(path.read_text(encoding="utf-8")).get("reserve")
        if out is None:
            return None
        datetime.fromisoformat(out["since"])
        return {k: str(out[k]) for k in ("founding_sha256", "since")}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


def _store_manifest(store: Path) -> dict[str, object] | None:
    """The manifest of a store in the agent's folder; None if it is missing, damaged or incomplete."""
    try:
        out = json.loads((store / STORE_MANIFEST).read_text(encoding="utf-8"))
        date.fromisoformat(out["end"])
        if out.get("built_at"):
            datetime.fromisoformat(out["built_at"])
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None
    return dict(out)


def reserve_left_out(dest: Path, config: ReserveConfig) -> tuple[bool, str]:
    """Was the snapshot in `dest` completed without the reserve that `config` names? If not, also why. The
    marker is written last, so a first run that stopped halfway counts as not done."""
    marked = _marked_reserve(dest)
    if config.founding_sha256 is None:
        return False, "the config names no reserve (reserve.founding_sha256)"
    if not (dest / MARKER).exists():
        return False, f"no complete snapshot in {dest}: {MARKER} is missing"
    if marked is None:
        return False, f"the last complete snapshot in {dest} was made without the reserve rule"
    if not marked:
        return False, f"{dest / MARKER} can't be read"
    if marked["founding_sha256"] != config.founding_sha256:
        return False, f"the last complete snapshot in {dest} left out another reserve than the configured one"
    return True, ""


def _moment(value: object) -> pd.Timestamp:
    """A time as UTC (one without a zone counts as UTC); a missing one is before all others."""
    if not value:
        return pd.Timestamp(0, tz=UTC)
    time_ = pd.Timestamp(str(value))
    return time_.tz_localize(UTC) if time_.tzinfo is None else time_.tz_convert(UTC)


def _file_times(path: Path) -> list[float]:
    """When each file of a folder (or the file itself) was last written; links are not followed."""
    if not path.is_dir():
        return [path.lstat().st_mtime]
    return [(Path(folder) / f).lstat().st_mtime for folder, _, files in os.walk(path) for f in files]


def _delete(path: Path) -> int:
    """Remove a file or a folder, not what links in it point to. Returns the number of files."""
    files = len(_file_times(path))
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return files


def _write(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp)
    tmp.replace(path)


def _copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(dest)


def _label_end_column(label: str, columns: pd.Index) -> str:
    """The column holding when `label` resolves: `label_end_<h>` for `label_<h>`; a triple-barrier
    label `label_tb_<h>` resolves within the same horizon `<h>`."""
    horizon = label.removeprefix(LABEL_TB_PREFIX) if label.startswith(LABEL_TB_PREFIX) else None
    for name in (LABEL_END_PREFIX + label.removeprefix(LABEL_PREFIX), LABEL_END_PREFIX + (horizon or "")):
        if name in columns:
            return name
    raise ValueError(f"label {label} has no end column: cannot tell whether it looks past the cutoff")


def _timestamps(frame: pd.DataFrame) -> pd.DatetimeIndex:
    """The rows' times: the `timestamp` level of a panel, or a per-symbol file's own time index
    (named in the daily stores, unnamed in the intraday ones)."""
    if isinstance(frame.index, pd.MultiIndex) or frame.index.name == "timestamp":
        return pd.DatetimeIndex(frame.index.get_level_values("timestamp"))
    if isinstance(frame.index, pd.DatetimeIndex):
        return frame.index
    raise ValueError("a feature frame needs a time index")


def cut_features(frame: pd.DataFrame, cutoff: date) -> pd.DataFrame:
    """Rows on or before the cutoff; labels that resolve after it blanked (they would leak it)."""
    ts = _timestamps(frame)
    return blank_labels(frame[(_sessions(ts) <= cutoff)].copy(), _first_instant_after(cutoff))


def blank_labels(out: pd.DataFrame, limit: pd.Timestamp | pd.DatetimeIndex) -> pd.DataFrame:
    """`out` without the labels that resolve at `limit` or later (one time, or one for each row)."""
    labels = [c for c in out.columns if c.startswith(LABEL_PREFIX) and not c.startswith(LABEL_END_PREFIX)]
    for label in labels:
        end = pd.to_datetime(out[_label_end_column(label, out.columns)], utc=True)
        late = (end >= limit).to_numpy()
        out.loc[late, label] = float("nan")
    for end_col in [c for c in out.columns if c.startswith(LABEL_END_PREFIX)]:
        end = pd.to_datetime(out[end_col], utc=True)
        out.loc[(end >= limit).to_numpy(), end_col] = pd.NaT
    return out


@dataclass(frozen=True)
class Span:
    """A ticker that carried a company over `[start, end]`."""

    symbol: str
    start: date
    end: date


class ResearchSnapshot:
    """Materialize `dest` (data/research) from `src` (data) as of `cutoff`.

    `core`: the core ETFs. `gap_sessions`: a ticker without trades for longer has ended (the broad
    universe's `max_gap_sessions`). `reserve`: the drawn halves; None leaves rule 3 out (tests only).
    """

    def __init__(
        self,
        src: Path,
        dest: Path,
        cutoff: date,
        *,
        core: Collection[str] = (),
        gap_sessions: int = MembershipConfig().max_gap_sessions,
        reserve: Assignment | None = None,
        progress: Callable[[], object] = lambda: None,
    ) -> None:
        if dest.resolve() == src.resolve():
            raise ValueError("the research snapshot must not be written over the main data folder")
        self.progress = progress  # called after each file: a night takes over ten minutes
        self.src = src
        self.dest = dest
        self.cutoff = cutoff
        self.funds = set(core)
        self.gap_sessions = gap_sessions
        self.top: set[str] = set()  # ever in the top-100 universe
        self.minute_members: dict[str, date] = {}  # its members -> the last month they were in it
        self.broad: set[str] = set()  # ever in a band
        self.later: dict[str, list[Span]] = {}  # later ticker -> the company's earlier ones
        self.moved: dict[str, tuple[str, date]] = {}  # earlier ticker in use -> (later one, last day)
        self.written: set[Path] = set()
        self.reserve = reserve
        self.half: OpenHalf | None = None
        self._first = False  # is this the folder's first run with this reserve? (set by `_since`)
        self._shifted: dict[tuple[date, int], date] = {}

    @property
    def known(self) -> set[str]:
        return self.top | self.broad | self.funds

    def run(self) -> SnapshotReport:
        started = time.perf_counter()
        self._check_folders()
        report = SnapshotReport(self.cutoff)
        self.dest.mkdir(parents=True, exist_ok=True)
        self._funds()
        self._members(report)
        self._tables(report)
        self._bars(report)
        self._sweep(report)  # before the stores: what the agent builds from here on is made from clean data
        self._features(report)
        marker: dict[str, object] = {"cutoff": self.cutoff.isoformat()}
        if self.reserve is not None:
            marker["reserve"] = {"founding_sha256": self.reserve.founding_sha256, "since": self._since}
        whole = self.dest / f"{MARKER}.tmp"
        whole.write_text(json.dumps(marker, indent=2), encoding="utf-8")
        whole.replace(self.dest / MARKER)
        report.seconds = time.perf_counter() - started
        return report

    def _check_folders(self) -> None:
        """This module deletes what it did not write: never by a missing source, never through a link."""
        if not (self.src / "manifest.sqlite").exists():
            raise FileNotFoundError(f"no manifest in {self.src}: the snapshot stays as it is")
        if (self.dest / UNIVERSE).exists() and not (self.src / UNIVERSE).exists():
            raise FileNotFoundError(f"no {UNIVERSE} in {self.src}: the snapshot stays as it is")
        for name in (*MANAGED, "features"):
            if (self.dest / name).resolve() != self.dest.resolve() / name:
                raise ValueError(f"{self.dest / name} is a link: the snapshot would change files elsewhere")

    # ---------------------------------------------------------------- the reserve
    @cached_property
    def _since(self) -> str:
        """When the reserve was first left out of this folder (now, if it never was)."""
        old = _marked_reserve(self.dest)
        if self.reserve is not None and old and old["founding_sha256"] == self.reserve.founding_sha256:
            return old["since"]
        self._first = True
        return datetime.now(UTC).isoformat()

    def _close(self, name: str, before: int, after: int, report: SnapshotReport) -> None:
        if self.half is not None:
            report.reserved[name] = report.reserved.get(name, 0) + before - after

    def _window(self, symbol: str) -> Window | None:
        """The days on which a symbol of the snapshot may be seen; None without limits."""
        if self.half is None or symbol in self.funds:
            return None
        later = self.moved.get(symbol)  # its bars are those of the company's later ticker
        return self.half.window(later[0] if later else symbol)

    def _open(self, table: pd.DataFrame, name: str, day: str, report: SnapshotReport) -> pd.DataFrame:
        """The rows of a table with a `symbol` column that are not closed on `day`."""
        if self.half is None:
            return table
        windows = {s: w for s in table["symbol"].unique() if (w := self._window(str(s))) is not None}
        free = ~table["symbol"].isin(windows).to_numpy()
        out: pd.DataFrame = table[free | inside(table["symbol"], [table[day]], windows)]
        self._close(name, len(table), len(out), report)
        return out

    # ---------------------------------------------------------------- files
    def _read(self, rel: str) -> pd.DataFrame | None:
        path = self.src / rel
        return pd.read_parquet(path) if path.exists() else None

    def _put(self, table: pd.DataFrame, rel: str | Path) -> Path:
        path = self.dest / rel
        _write(table, path)
        self.written.add(path)
        return path

    def _put_table(self, table: pd.DataFrame, rel: str, report: SnapshotReport) -> None:
        self._put(table, rel)
        report.tables += 1

    def _sweep(self, report: SnapshotReport) -> None:
        """Remove what this run did not write from the folders it manages (a stale file keeps the leak)."""
        for name in MANAGED:
            for folder, _, files in os.walk(self.dest / name, topdown=False):
                for file in files:
                    path = Path(folder) / file
                    if path not in self.written:
                        path.unlink()
                        report.removed += 1
                if not any(Path(folder).iterdir()):
                    Path(folder).rmdir()
        if self.reserve is not None:
            for path in self.dest.iterdir():
                if path.name not in (*MANAGED, "features", "manifest.sqlite"):
                    found = [path] if path.is_file() else list(path.rglob("*"))
                    report.unmanaged += sum(f.suffix.lower() in DATA_FILES for f in found)

    # ---------------------------------------------------------------- who was known
    def _funds(self) -> None:
        """The core ETFs, and the ETFs whose SIP minute bars were fetched for research."""
        directory = self._read("reference/symbol_directory.parquet")
        if directory is not None:
            etfs = set(directory.loc[directory["etf"], "symbol"])
            fetched = {p.symbol for p in Manifest(self.src / "manifest.sqlite").partitions(FUND_MINUTES)}
            self.funds |= etfs & fetched

    def _members(self, report: SnapshotReport) -> None:
        """The membership tables, under the tickers of their day, and the symbols known from them."""
        tables = {}
        for rel in (UNIVERSE, *(f"{BROAD}/{band}.parquet" for band in BANDS)):
            table = self._read(rel)
            if table is not None:
                tables[rel] = _cut(table, MEMBER_DATES, self.cutoff)
        if self.reserve is not None:
            self.half = OpenHalf(self.reserve, tables, cik_links(self.src))
            everyone = {str(s) for t in tables.values() for s in t["symbol"]}
            report.unassigned = len(everyone - self.half.assigned)
            for rel, table in tables.items():
                tables[rel] = self.half.members(rel, table)
                self._close(Path(rel).stem, len(table), len(tables[rel]), report)
            report.reserved_symbols = len(everyone - {str(s) for t in tables.values() for s in t["symbol"]})
        self._find_later_names({s for t in tables.values() for s in t["symbol"]})
        for rel, rows in tables.items():
            table = self._as_named_then(rows, report)
            self._put_table(table, rel, report)
            if rel == UNIVERSE:
                self.top = set(table["symbol"])
                last = table.groupby("symbol")["effective_date"].max()
                self.minute_members = {str(s): d for s, d in last.items()}
            else:
                self.broad |= set(table["symbol"])

    def _find_later_names(self, members: set[str]) -> None:
        """Members' tickers adopted after the cutoff, with the tickers their companies had before."""
        pairs: dict[tuple[str, str], date | None] = {}  # (old, new) -> the change's date, if filed
        renames = self._read(f"{BROAD}/renames.parquet")
        spans: dict[str, list[Span]] = {}
        if renames is not None:
            for old, new, start, end in renames[["dropped", "kept", "start", "end"]].itertuples(index=False):
                spans.setdefault(new, []).append(Span(old, start, end))
                if end > self.cutoff:
                    pairs[old, new] = pairs[new, old] = None  # on a tie the build keeps either name
        nameless: set[str] = set()  # later tickers whose change does not say what they replaced
        actions = self._read("actions/actions.parquet")
        if actions is not None:
            late = actions[
                actions["detail"].astype(str).str.startswith("name_change")
                & (_days(actions["ex_date"]) > pd.Timestamp(self.cutoff))
            ]
            for _, both in late.groupby("id"):  # both tickers of a change share its ID
                names = sorted(set(both["symbol"]))
                day = both["ex_date"].iloc[0]
                if len(names) == 2:
                    pairs[names[0], names[1]] = pairs[names[1], names[0]] = day
                elif names[0] in members and self._unlisted(names[0]):
                    before = self._as_filed(names[0])
                    nameless.add(names[0])
                    if before is not None:
                        pairs[before, names[0]] = day
        for (old, new), day in sorted(pairs.items(), key=lambda kv: kv[0]):
            if new not in members or not self._took_over(old, new, day):
                continue
            earlier = self.later.setdefault(new, list(spans.get(new, [])))
            if old not in {s.symbol for s in earlier}:
                own = self._traded_days(old)
                known = own[own <= self.cutoff]
                earlier.append(Span(old, known[0] if len(known) else date.min, date.max))
        for new in nameless:
            self.later.setdefault(new, [])  # no earlier ticker found: its rows are dropped

    @cached_property
    def _listed(self) -> set[str]:
        """Every ticker in the archived symbol directories up to the cutoff."""
        copies = read_directories(self.src / BROAD / "directories")
        return {str(s) for day, copy in copies if day <= self.cutoff for s in copy["symbol"]}

    def _unlisted(self, symbol: str) -> bool:
        """Is there no trace of the ticker by the cutoff? (Most changes with one ticker keep it: a new
        CUSIP or a new country of incorporation.)"""
        return bool(self._listed) and symbol not in self._listed

    def _as_filed(self, symbol: str) -> str | None:
        """The ticker the company's insiders last filed under by the cutoff."""
        tickers, purchases = self._read("earnings_broad/tickers.parquet"), self._read(PURCHASES)
        if tickers is None or purchases is None:
            return None
        ciks = set(tickers.loc[tickers["ticker"] == symbol, "cik"])
        filed = _cut(purchases[purchases["issuer_cik"].isin(ciks)], PURCHASE_DATES, self.cutoff)
        filed = filed[filed["ticker"].notna() & (filed["ticker"] != symbol)]
        return None if filed.empty else str(filed.sort_values("knowledge_date")["ticker"].iloc[-1])

    def _daily(self, symbol: str) -> pd.DataFrame:
        path = self.src / "bars" / RANKED_ON / f"symbol={symbol}" / "all.parquet"
        if not path.exists():
            return pd.DataFrame({"close": [], "volume": []}, index=pd.Index([], dtype=object))
        bars = traded(pd.read_parquet(path))[["close", "volume"]]
        return bars.set_axis(_sessions(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))

    def _traded_days(self, symbol: str) -> pd.Index:
        return self._daily(symbol).index

    def _took_over(self, old: str, new: str, day: date | None) -> bool:
        """Did `new` replace `old` after the cutoff? Both carried the same bars at the cutoff, and `old`
        stopped first. (ADEA and XPER shared bars until a spin-off, long before: no.) If the vendor dropped
        the old ticker's bars, a change filed on `day` while `new` was trading is enough."""
        a, b = self._daily(old), self._daily(new)
        if b.empty:
            return True  # nothing to compare: the table's word
        before = a[a.index <= self.cutoff]
        if before.empty:
            return day is not None and bool(b.index[0] <= self.cutoff and b.index[-1] >= day)
        now = b[b.index <= self.cutoff].tail(1)
        return bool(a.index[-1] < b.index[-1] and before.tail(1).equals(now))

    def _as_named_then(self, table: pd.DataFrame, report: SnapshotReport) -> pd.DataFrame:
        """Member rows with later tickers replaced by the one in use on the decision date."""
        late = table["symbol"].isin(set(self.later))
        if not late.any():
            return table
        table = table.copy()
        drop = []
        rows = table.loc[late, ["symbol", "decision_date"]].itertuples(name=None)
        for index, new, day in rows:
            # each ticker's bars reach back over the earlier ones: the first to stop was in use
            then = [s for s in self.later[new] if s.start <= day <= s.end]
            if not then:
                drop.append(index)
                continue
            span = min(then, key=lambda s: s.end)
            table.at[index, "symbol"] = span.symbol
            if "life_start" in table and span.start > date.min:
                table.at[index, "life_start"] = span.start
            self.moved[span.symbol] = (new, span.end)
        report.renamed += int(late.sum()) - len(drop)
        report.unmapped += len(drop)
        return table.drop(index=drop)

    # ---------------------------------------------------------------- bars
    def _wanted(self, dataset: str, src: Manifest) -> set[str]:
        """The symbols a dataset may hold."""
        if dataset in (RANKED_ON, "actions"):
            return self.known
        feed = dataset.split("/", maxsplit=1)[0]
        months = [
            p.period for d in src.datasets() if d.startswith(f"{feed}/") for p in src.partitions(d)
            if p.period != "all"
        ]  # fmt: skip
        first = date.fromisoformat(f"{min(months)}-01") if months else date.min
        return self.funds | {s for s, last in self.minute_members.items() if last >= first}

    def _bars(self, report: SnapshotReport) -> None:
        src_manifest = Manifest(self.src / "manifest.sqlite")
        dest_manifest = Manifest(self.dest / "manifest.sqlite")
        kept: set[tuple[str, str, str]] = set()
        coverage: list[tuple[str, str, str, str]] = []
        for dataset in src_manifest.datasets():
            have = {(p.symbol, p.period): p.sha256 for p in dest_manifest.partitions(dataset)}
            parts: dict[str, list[Partition]] = {}
            for part in src_manifest.partitions(dataset):
                parts.setdefault(part.symbol, []).append(part)
            wanted = self._wanted(dataset, src_manifest)
            for symbol in sorted(wanted):
                source, until = self._source(dataset, symbol, parts)
                window = self._window(symbol)
                since = date.min if window is None else window.start
                until = until if window is None else min(until, window.end)
                for part in parts.get(source, []):
                    self.progress()
                    seen = part.period == "all" or part.period > self.cutoff.isoformat()[:7]
                    if window and not (seen or window.holds_month(part.period)):
                        self._close(f"{dataset} files", 1, 0, report)
                        continue
                    done = self._partition(dataset, symbol, part, (since, until), have, report)
                    if done is not None:
                        kept.add((dataset, symbol, part.period))
                        if done != have.get((symbol, part.period)):
                            path = self.dest / self._rel(dataset, symbol, part.period)
                            rows = pq.read_metadata(path).num_rows
                            dest_manifest.record_partition(
                                Partition(dataset, symbol, part.period, done, rows, path.stat().st_size)
                            )
                for start, end in src_manifest.coverage(dataset, source):
                    if start <= min(self.cutoff, date.max if window is None else window.end):
                        # after a closing it runs on to the cutoff: its own end could tell of a delisting
                        gone = window is not None and window.end <= min(end, self.cutoff)
                        last = self.cutoff if gone else min(end, self.cutoff)
                        coverage.append((dataset, symbol, start.isoformat(), last.isoformat()))
            report.skipped += sum(len(p) for s, p in parts.items() if s not in wanted)
        self._rewrite_manifest(kept, coverage)

    @staticmethod
    def _rel(dataset: str, symbol: str, period: str) -> Path:
        return Path("bars") / dataset / f"symbol={symbol}" / f"{period}.parquet"

    def _source(self, dataset: str, symbol: str, parts: dict[str, list[Partition]]) -> tuple[str, date]:
        """Whose files hold a symbol's bars, and until when: its own, else those of the later ticker."""
        if symbol not in self.moved:
            return symbol, self.cutoff
        month = f"{self.cutoff:%Y-%m}"
        if dataset == RANKED_ON:
            days = self._traded_days(symbol)
            own = bool(len(days)) and days[0] <= self.cutoff
        else:
            own = any(p.period == "all" or p.period <= month for p in parts.get(symbol, []))
        later, end = self.moved[symbol]
        return (symbol, self.cutoff) if own else (later, min(end, self.cutoff))

    def _partition(
        self,
        dataset: str,
        symbol: str,
        part: Partition,
        days: tuple[date, date],
        have: dict[tuple[str, str], str],
        report: SnapshotReport,
    ) -> str | None:
        """Bring one file up to date with the sessions in `days`; its hash, or None if nothing may be seen."""
        since, until = days
        src = self.src / self._rel(dataset, part.symbol, part.period)
        rel = self._rel(dataset, symbol, part.period)
        dest = self.dest / rel
        month = f"{until:%Y-%m}"
        if not src.exists():
            return None
        if part.period != "all" and part.period > month:
            report.skipped += 1
            return None
        inner = since.isoformat()[:7] < part.period < month
        if part.period != "all" and inner and part.symbol == symbol:
            self.written.add(dest)
            if have.get((symbol, part.period)) == part.sha256 and dest.exists():
                report.unchanged += 1
            else:
                _copy(src, dest)
                report.copied += 1
            return part.sha256
        # the first or last month, a daily file spanning all years, or bars filed under a later ticker
        bars = pd.read_parquet(src)
        sessions = _sessions(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        keep = sessions <= until
        if part.period == "all" and keep.any():
            # the vendor fills the time between two uses of a ticker with empty bars: they tell of the next
            real = np.flatnonzero(keep & (bars["volume"] > 0).to_numpy())
            keep &= np.arange(len(bars)) <= (real[-1] if len(real) else -1)
        keep &= sessions >= since
        window = self._window(symbol)
        if window is not None:
            closed = (sessions <= self.cutoff) & ~((sessions >= window.start) & (sessions <= window.end))
            self._close(f"{dataset} rows", int(closed.sum()), 0, report)
        if not keep.any():
            return None
        bars = bars[keep]
        if part.symbol != symbol:
            bars = bars.rename(index={part.symbol: symbol}, level="symbol")
        self._put(bars, rel)
        report.truncated += 1
        return file_sha256(dest)

    def _rewrite_manifest(
        self, kept: set[tuple[str, str, str]], coverage: list[tuple[str, str, str, str]]
    ) -> None:
        """Only the kept partitions, and the source's coverage clipped at the cutoff."""
        with closing(sqlite3.connect(self.dest / "manifest.sqlite")) as con:
            with con:
                listed = set(con.execute("SELECT dataset, symbol, period FROM partitions"))
                con.executemany(
                    "DELETE FROM partitions WHERE dataset=? AND symbol=? AND period=?", sorted(listed - kept)
                )
                con.execute("DELETE FROM coverage")
                con.executemany("INSERT INTO coverage VALUES (?,?,?,?)", coverage)
            con.execute("VACUUM")  # deleted rows stay readable in the file until it is rebuilt

    # ---------------------------------------------------------------- tables
    def _tables(self, report: SnapshotReport) -> None:
        for rel, known in (
            ("actions/actions.parquet", self.known),
            (f"{BROAD}/inherited_actions.parquet", self.broad),
            (f"{BROAD}/action_fixes.parquet", self.broad),
        ):
            table = self._read(rel)
            if table is not None:
                table = _cut(table, ("ex_date",), self.cutoff)
                if "detail" in table:  # a spin-off's row names the new company, which may be closed
                    detail = table["detail"].astype(str).str.replace(r" new=\S*", "", regex=True)
                    # ... and a name change both tickers, also if only one side has a row here
                    table["detail"] = detail.str.replace(r"^(name_change\S*) .*", r"\1", regex=True)
                table = self._open(table[table["symbol"].isin(known)], Path(rel).stem, "ex_date", report)
                self._put_table(table, rel, report)
        self._endings(report)
        for store, known in (("earnings", self.top), ("earnings_broad", self.broad)):
            self._earnings(store, known, report)
        purchases = self._read(PURCHASES)
        if purchases is not None:
            purchases = _cut(purchases, PURCHASE_DATES, self.cutoff)
            if self.half is not None:  # all issuers: also those that were never on a list follow the rule
                kept = self.half.rows(purchases, *PURCHASE_DATES, symbol="issuer_cik")
                kept = kept[self._open_tickers(kept)]
                self._close("purchases", len(purchases), len(kept), report)
                purchases = kept
            self._put_table(purchases, PURCHASES, report)
        changes = self._read("reference/sp500_changes.parquet")
        if changes is not None:
            changes = _cut(changes, ("date",), self.cutoff).assign(reason="")
            if self.half is not None:  # a company is named only while it is open
                before = int((changes[["added", "removed"]] != "").to_numpy().sum())
                for column in ("added", "removed"):
                    seen = [self._sees(s, d) for s, d in zip(changes[column], changes["date"], strict=True)]
                    changes[column] = changes[column].where(pd.Series(seen, index=changes.index), "")
                named = changes[["added", "removed"]] != ""
                self._close("sp500_changes names", before, int(named.to_numpy().sum()), report)
                changes = changes[named.any(axis=1)]
            self._put_table(changes, "reference/sp500_changes.parquet", report)

    @cached_property
    def _settled(self) -> date:
        """A ticker that last traded before this day was over on the cutoff; a later one may be halted."""
        calendar = MarketCalendar()
        last = calendar.previous_session(self.cutoff + timedelta(days=1))
        return calendar.offset_sessions(last, -self.gap_sessions)

    def _endings(self, report: SnapshotReport) -> None:
        """The lives that were over on the cutoff, as the build would have judged it then."""
        rel = f"{BROAD}/endings.parquet"
        table = self._read(rel)
        if table is None:
            return
        limit = self._settled
        over = _days(table["last_session"]) < pd.Timestamp(limit)
        table = self._open(
            table[over & table["symbol"].isin(self.top | self.broad)], "endings", "last_session", report
        )
        # a member put back under a ticker its company gave up before the cutoff needs that ticker's end
        there = set(zip(table["symbol"], table["last_session"], strict=True))
        rows = [
            {"symbol": s, "last_session": end, "cause": "rename", "loss": 0.0}
            for s, (_, end) in sorted(self.moved.items())
            if s in self.broad and end < limit and (s, end) not in there and self._sees(s, end)
        ]
        if rows:
            table = pd.concat([table, pd.DataFrame(rows)], ignore_index=True)
            table = table.sort_values(["symbol", "last_session"], ignore_index=True)
        self._put_table(table, rel, report)

    def _earnings(self, store: str, known: set[str], report: SnapshotReport) -> None:
        """The companies of the known tickers, and those companies' filings."""
        tickers = self._read(f"{store}/tickers.parquet")
        if tickers is None:
            return
        extra = []
        for symbol, (later, end) in sorted(self.moved.items()):
            if symbol in known and symbol not in set(tickers["ticker"]):
                rows = tickers[tickers["ticker"] == later].assign(ticker=symbol)
                if end <= self.cutoff:
                    rows["valid_to"] = end
                extra.append(rows)
        tickers = pd.concat([tickers, *extra], ignore_index=True) if extra else tickers
        starts, ends = (_days(tickers[c]) for c in ("valid_from", "valid_to"))
        cutoff = pd.Timestamp(self.cutoff)
        began = starts.isna() | (starts <= cutoff)
        # a recent end is known only if another company has the ticker since
        since = starts[began].groupby(tickers["ticker"]).max().reindex(tickers["ticker"]).to_numpy()
        ended = (ends < pd.Timestamp(self._settled)) | ((ends <= cutoff) & (ends < since))
        tickers["valid_to"] = tickers["valid_to"].where(ended, None)
        tickers = tickers[began & tickers["ticker"].isin(known)].assign(name="", source="", resolved_at="")
        tickers = self._open_mappings(tickers)
        self._put_table(
            tickers.sort_values(["ticker", "cik"], ignore_index=True), f"{store}/tickers.parquet", report
        )
        filings = self._read(f"{store}/filings.parquet")
        if filings is not None:
            filings = _cut(filings, FILING_DATES, self.cutoff)
            filings = self._open_filings(
                filings[filings["cik"].isin(set(tickers["cik"]))], tickers, store, report
            )
            filings["first_seen_at"] = pd.Series(pd.NaT, index=filings.index, dtype="datetime64[ns, UTC]")
            self._put_table(filings, f"{store}/filings.parquet", report)

    def _open_tickers(self, purchases: pd.DataFrame) -> np.ndarray:
        """Purchases whose ticker isn't that of a company closed on one of their days: it may have filed under
        a second number that no table links to it. Tickers without a half say nothing: the number decides."""
        assert self.half is not None
        tickers = purchases["ticker"].astype(str).str.strip().str.upper()
        windows = {s: w for s in tickers.unique() if s in self.half.assigned and (w := self._window(s))}
        free = ~tickers.isin(windows).to_numpy()
        keep: np.ndarray = free | inside(tickers, [purchases[c] for c in PURCHASE_DATES], windows)
        return keep

    def _sees(self, symbol: str, day: date) -> bool:
        window = self._window(symbol)
        return window is None or window.holds(day)

    def _open_mappings(self, tickers: pd.DataFrame) -> pd.DataFrame:
        """Ticker-to-company rows that apply while the ticker's company is open, without dates from other
        days: an end after the closing would tell what became of it."""
        if self.half is None:
            return tickers
        windows = [self._window(s) or Window(date.min, date.max) for s in tickers["ticker"]]
        first = pd.Series([w.start.toordinal() for w in windows], index=tickers.index)
        last = pd.Series([w.end.toordinal() for w in windows], index=tickers.index)
        starts, ends = (
            tickers[c].map(lambda d: None if pd.isna(d) else d.toordinal()).astype(float)
            for c in ("valid_from", "valid_to")
        )
        out = tickers.assign(
            valid_from=tickers["valid_from"].where(starts >= first, None),
            valid_to=tickers["valid_to"].where(ends <= last, None),
        )
        return out[~((starts > last) | (ends < first))]

    def _open_filings(
        self, filings: pd.DataFrame, tickers: pd.DataFrame, store: str, report: SnapshotReport
    ) -> pd.DataFrame:
        """Filings on days when their company is open (of several tickers, when all are)."""
        if self.half is None:
            return filings.copy()
        windows: dict[str, Window] = {}
        for ticker, cik in tickers[["ticker", "cik"]].itertuples(index=False):
            window, other = self._window(ticker), windows.get(cik)
            if window is not None:
                windows[cik] = (
                    Window(max(window.start, other.start), min(window.end, other.end)) if other else window
                )
        keep = inside(filings["cik"], [filings[c] for c in FILING_DATES], windows)
        self._close(f"{store} filings", len(filings), int(keep.sum()), report)
        return filings[keep].copy()

    # ---------------------------------------------------------------- feature stores
    def _features(self, report: SnapshotReport) -> None:
        root = self.src / "features"
        stores = sorted(p for p in root.iterdir() if (p / STORE_MANIFEST).exists()) if root.exists() else []
        for store in stores:
            manifest = json.loads((store / STORE_MANIFEST).read_text(encoding="utf-8"))
            dest = self.dest / "features" / store.name
            if date.fromisoformat(str(manifest["end"])) > self.cutoff:
                # its prices were adjusted as of its end: a split after the cutoff rescales earlier
                # rows, so even cut rows would hint at it. The agent rebuilds it from cut bars.
                report.left_out.append(store.name)
                continue
            starts = self._store_starts(store, manifest)
            if self._store_current(manifest, dest, starts):
                continue
            self._cut_store(store, dest, manifest, starts, report)
            report.feature_sets.append(store.name)
        self._stale_stores({s.name for s in stores} - set(report.left_out), report)

    def _stale_stores(self, copied: set[str], report: SnapshotReport) -> None:
        """Remove copies whose source is gone or left out, and stores the agent built from data that a
        snapshot no longer holds. The agent's other stores stay. A store's age is that of its oldest file: a
        build that is taken up again keeps its old symbol files under a new manifest."""
        root = self.dest / "features"
        for store in sorted(root.iterdir()) if root.exists() else []:
            if store.name in copied:
                continue
            if store.resolve() != root.resolve() / store.name:
                report.unfinished += 1  # never through a link
                continue
            if self.reserve is not None and self._from_before(store):
                report.removed += _delete(store)
                continue
            manifest = _store_manifest(store)
            if manifest is None:
                self._unfinished(store, report)
                continue
            ours = "snapshot_cutoff" in manifest
            late = date.fromisoformat(str(manifest["end"])) > self.cutoff
            early = self.reserve is not None and _moment(manifest.get("built_at")) < _moment(self._since)
            if ours or late or early or not self._store_symbols(store) <= self.known:
                report.removed += _delete(store)

    def _from_before(self, path: Path) -> bool:
        """Is any file of a store (or a loose file) older than the reserve in this folder?"""
        since = _moment(self._since).timestamp()
        return bool(times := _file_times(path)) and (self._first or min(times) < since)

    def _unfinished(self, path: Path, report: SnapshotReport) -> None:
        """A store without a manifest, or a loose file: given up if nothing was written since the last
        snapshot, else perhaps still being built."""
        times = _file_times(path)
        if self.reserve is None or not times:
            return
        if max(times) < (self.dest / MARKER).stat().st_mtime:
            report.removed += _delete(path)
        else:
            report.unfinished += 1

    @staticmethod
    def _store_symbols(store: Path) -> set[str]:
        return {p.stem for p in (store / "symbols").glob("*.parquet")}

    def _store_starts(self, store: Path, manifest: dict[str, object]) -> dict[str, Window]:
        """The symbols a copy of a store may hold, and the days of their rows: a reserved company's begin once
        the longest feature window no longer reaches back before its opening."""
        out = {}
        for symbol in sorted(self._store_symbols(store) & self.known):
            window = self._window(symbol)
            if window is None or window.start == date.min:
                start = date.min
            elif window.start > self.cutoff:
                continue
            else:
                config = self._config
                daily = manifest.get("kind") != "intraday"
                wait = config.daily_feature_sessions if daily else config.intraday_feature_sessions
                start = self._later(window.start, wait)
            end = date.max if window is None else window.end
            if start <= min(end, date.fromisoformat(str(manifest["end"]))):
                out[symbol] = Window(start, end)
        return out

    @property
    def _config(self) -> ReserveConfig:
        return self.reserve.config if self.reserve is not None else ReserveConfig()

    def _later(self, day: date, sessions: int) -> date:
        """The session `sessions` after `day` (cached: a few hundred companies, a few dozen opening days)."""
        if (day, sessions) not in self._shifted:
            self._shifted[day, sessions] = MarketCalendar().offset_sessions(day, sessions)
        return self._shifted[day, sessions]

    @staticmethod
    def _choice(starts: dict[str, Window]) -> str:
        text = json.dumps([(s, w.start.isoformat(), w.end.isoformat()) for s, w in sorted(starts.items())])
        return hashlib.sha256(text.encode()).hexdigest()

    def _store_current(self, manifest: dict[str, object], dest: Path, starts: dict[str, Window]) -> bool:
        """Copied already, from this build (a store ending by the cutoff never changes after) and with this
        choice of symbols and days."""
        done = _store_manifest(dest)
        return done is not None and bool(
            done.get("source_built_at") == manifest.get("built_at")
            and done.get("choice") == self._choice(starts)
            and self._store_symbols(dest) == set(starts)
        )

    def _cut_rows(self, frame: pd.DataFrame, names: pd.Index, starts: dict[str, Window]) -> pd.DataFrame:
        """Rows of the chosen symbols on their open days, by the cutoff, without labels that end after the
        cutoff or after their company was closed again."""
        chosen = names.isin(list(starts))
        frame, names = frame[chosen], names[chosen]
        ends = {s: min(w.end, self.cutoff) for s, w in starts.items()}
        days = pd.Series(_sessions(_timestamps(frame)))
        windows = {s: Window(w.start, ends[s]) for s, w in starts.items()}
        keep = inside(pd.Series(names), [days], windows)
        limits = pd.Series(names[keep]).map({s: _first_instant_after(end) for s, end in ends.items()})
        return blank_labels(frame[keep].copy(), pd.DatetimeIndex(limits, tz=NY))

    def _cut_panel(self, src: Path, dest: Path, starts: dict[str, Window]) -> int:
        """Cut a panel a batch at a time (millions of rows: whole, it takes over 5 GB). Returns its rows."""
        rows = 0
        with pq.ParquetFile(src) as panel, pq.ParquetWriter(dest, panel.schema_arrow) as out:
            for batch in panel.iter_batches(batch_size=PANEL_BATCH):
                frame = batch.to_pandas()
                frame = self._cut_rows(frame, frame.index.get_level_values("symbol"), starts)
                out.write_table(pa.Table.from_pandas(frame, schema=panel.schema_arrow))
                rows += len(frame)
                self.progress()
        return rows

    def _cut_store(
        self,
        store: Path,
        dest: Path,
        manifest: dict[str, object],
        starts: dict[str, Window],
        report: SnapshotReport,
    ) -> None:
        if dest.exists():
            shutil.rmtree(dest)
        (dest / "symbols").mkdir(parents=True)
        for symbol in starts:
            frame = pd.read_parquet(store / "symbols" / f"{symbol}.parquet")
            frame = self._cut_rows(frame, pd.Index([symbol] * len(frame)), starts)
            _write(frame, dest / "symbols" / f"{symbol}.parquet")
            self.progress()
        rows = self._cut_panel(store / "panel.parquet", dest / "panel.parquet", starts)
        if self.half is not None:
            whole = pq.read_metadata(store / "panel.parquet").num_rows
            self._close(f"features {store.name}", whole, rows, report)
        end = min(date.fromisoformat(str(manifest["end"])), self.cutoff)
        data_hash = hashlib.sha256(f"{manifest.get('data_hash')}|{self.cutoff}".encode()).hexdigest()
        out = {
            **manifest,
            "end": end.isoformat(),
            "rows": rows,
            "symbols": len(starts),
            "choice": self._choice(starts),
            "data_hash": data_hash,
            "source_built_at": manifest.get("built_at"),
            "snapshot_cutoff": self.cutoff.isoformat(),
        }
        (dest / STORE_MANIFEST).write_text(json.dumps(out, indent=2), encoding="utf-8")


def snapshot_now(
    system: SystemConfig, today: date, progress: Callable[[], object] = lambda: None
) -> SnapshotReport:
    """Refresh `agent.research_dir` from `data.root`, cut at today's research cutoff, without the reserve.
    If the reserve's table is missing or was changed, it stops before it touches anything."""
    cutoff = research_cutoff(today, system.evaluator.research_cutoff_months)
    root = system.data.root
    if (root / "manifest.sqlite").exists():  # with lost prices, the good copy would be emptied
        d = system.data
        manifest = Manifest(root / "manifest.sqlite")
        if lost := lost_for_good(root, manifest, d.lost_files_looks, d.lost_files_look_seconds):
            raise LostFilesError(f"the snapshot stays as it is: {explain(lost)}")
    needed = any((root / rel).exists() for rel in (*NEED_RESERVE, system.reserve.table))
    needed = needed or _marked_reserve(system.agent.research_dir) is not None
    reserve = load_assignment(root, system.reserve) if needed else None
    return ResearchSnapshot(
        root,
        system.agent.research_dir,
        cutoff,
        core=system.universe.core,
        gap_sessions=load_broad_config().membership.max_gap_sessions,
        reserve=reserve,
        progress=progress,
    ).run()
