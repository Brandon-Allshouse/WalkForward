"""Building the broad universe: ticker sweep, listing evidence, additive fetch, membership, quality report.

Each step writes under `data/universe/<name>/` and resumes where it stopped:

1. `sweep`: yearly bars of every 1-4 letter ticker (`sweep.jsonl`, one line per request).
2. `listings`: archived symbol directories (`directories/`).
3. `fetch`: daily bars and corporate actions of the tickers that ever traded enough, into the shared cache.
4. `build`: `members.parquet` (every rank), one `<band>.parquet` per band, `lives.parquet`, `renames.parquet`,
   `inherited_actions.parquet` (splits and dividends that Alpaca files under members' earlier tickers).
5. `report`: data quality, from the cache only.

`data/universe/universe.parquet` and `data/reference/` belong to the live services: only read here.
"""

from __future__ import annotations

import itertools
import json
import string
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe, session_dates
from walkforward.data.broad_universe import (
    RENAME_COLUMNS,
    BroadConfig,
    BroadResult,
    Listings,
    SecurityType,
    band_members,
    build_members,
    screen_sweep,
    security_type,
    traded,
    unexplained_jumps,
    unlisted_events,
)
from walkforward.data.cache import BYTES_PER_ROW
from walkforward.data.corporate_actions import FIX_COLUMNS, InheritedActionStore, with_fixes
from walkforward.data.endings import endings_table, load_filed, load_known_losses, settle
from walkforward.data.service import DataContext
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.data.sources.base import ActionKind
from walkforward.data.sources.listings import listing_spells, read_directories
from walkforward.data.symbols import LISTED_EXCHANGES, SYMBOL_PATTERN, select_candidates
from walkforward.data.universe import rebalance_dates, symbol_stats

Progress = Callable[[str], None]
Bars = dict[str, list[tuple[str, float, float]]]
SWEEP_TIMEFRAME = "12Month"
ROWS_PER_CALL = 10_000
MIN_CHECKED_RATIO = 1.2
RENAME_LAG = timedelta(days=5)  # HRG's split on the day it became SPB is filed under HRG


def quiet(_message: str) -> None:
    """Default progress sink."""


@dataclass(frozen=True)
class BroadPaths:
    folder: Path

    @property
    def sweep(self) -> Path:
        return self.folder / "sweep.jsonl"

    @property
    def sweep_meta(self) -> Path:
        return self.folder / "sweep.meta.json"

    @property
    def directories(self) -> Path:
        return self.folder / "directories"

    def table(self, name: str) -> Path:
        return self.folder / f"{name}.parquet"


def paths(ctx: DataContext, config: BroadConfig) -> BroadPaths:
    return BroadPaths(ctx.root / "universe" / config.name)


# ---------------------------------------------------------------- 1. sweep
def sweep_chunks(config: BroadConfig) -> list[list[str]]:
    """Every ticker of 1..max_letters letters, in requests of `symbols_per_request`."""
    s = config.sweep
    tickers = [
        "".join(t)
        for k in range(1, s.max_letters + 1)
        for t in itertools.product(string.ascii_uppercase, repeat=k)
    ]
    return [tickers[i : i + s.symbols_per_request] for i in range(0, len(tickers), s.symbols_per_request)]


def _sweep_settings(config: BroadConfig) -> dict[str, object]:
    s = config.sweep
    return {
        "start": s.start.isoformat(),
        "end": s.end.isoformat(),
        "symbols_per_request": s.symbols_per_request,
        "max_letters": s.max_letters,
    }


def read_sweep(path: Path) -> tuple[set[int], Bars]:
    """Finished chunks and their yearly bars. A line cut off by a crash is ignored."""
    done: set[int] = set()
    bars: Bars = {}
    if not path.exists():
        return done, bars
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            done.add(int(record["i"]))
            for symbol, rows in record["bars"].items():
                bars[symbol] = [(str(y), float(c), float(v)) for y, c, v in rows]
    return done, bars


def sweep(http: AlpacaHttp, where: BroadPaths, config: BroadConfig, progress: Progress = quiet) -> int:
    """Fetch the chunks not on disk yet. Returns how many were fetched."""
    where.folder.mkdir(parents=True, exist_ok=True)
    settings = _sweep_settings(config)
    if where.sweep_meta.exists():
        if json.loads(where.sweep_meta.read_text(encoding="utf-8")) != settings:
            raise ValueError(f"{where.sweep} was made with other sweep settings: move it away to start over")
    elif where.sweep.exists():
        raise ValueError(f"{where.sweep} has no {where.sweep_meta.name}: its settings are unknown")
    else:
        where.sweep_meta.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    done, _ = read_sweep(where.sweep)
    chunks = sweep_chunks(config)
    todo = [i for i in range(len(chunks)) if i not in done]
    params = {
        "timeframe": SWEEP_TIMEFRAME,
        "start": f"{config.sweep.start}T00:00:00Z",
        "end": f"{config.sweep.end}T00:00:00Z",
        "limit": ROWS_PER_CALL,
        "feed": Feed.SIP.value,
        "adjustment": "raw",
    }
    with where.sweep.open("a", encoding="utf-8", newline="\n") as out:
        if where.sweep.stat().st_size:
            out.write("\n")  # ends a line cut off by a crash; blank lines are skipped on reading
        for i in todo:
            bars: dict[str, list[list[object]]] = {}
            for page in http.pages(f"{DATA_URL}/v2/stocks/bars", {**params, "symbols": ",".join(chunks[i])}):
                for symbol, rows in (page.get("bars") or {}).items():
                    bars.setdefault(symbol, []).extend([r["t"][:10], r["c"], r["v"]] for r in rows)
            out.write(json.dumps({"i": i, "bars": bars}) + "\n")
            out.flush()
            progress(f"sweep {i + 1}/{len(chunks)}: {len(bars)} tickers with bars")
    return len(todo)


def complete_sweep(where: BroadPaths, config: BroadConfig) -> Bars:
    done, bars = read_sweep(where.sweep)
    missing = len(sweep_chunks(config)) - len(done)
    if missing:
        raise ValueError(f"the ticker sweep lacks {missing} chunk(s): run `wf universe broad sweep`")
    return bars


# ---------------------------------------------------------------- 2. listing evidence
def _reference(ctx: DataContext, name: str) -> tuple[pd.DataFrame, date]:
    """A cached reference table and the day it was fetched (never refreshed here)."""
    folder = ctx.root / "reference"
    meta = json.loads((folder / f"{name}.meta.json").read_text(encoding="utf-8"))
    return pd.read_parquet(folder / f"{name}.parquet"), datetime.fromisoformat(meta["fetched_at"]).date()


def load_spells(ctx: DataContext, where: BroadPaths) -> tuple[pd.DataFrame, dict[str, str]]:
    """Dated listings (archived and current directories, assets, S&P 500 removals) and undated names."""
    spells = listing_spells(read_directories(where.directories))
    directory, seen = _reference(ctx, "symbol_directory")
    today = directory.assign(first_seen=seen, last_seen=seen)
    assets, day = _reference(ctx, "alpaca_assets")
    listed = assets[assets["exchange"].isin(LISTED_EXCHANGES) & ~assets["symbol"].isin(directory["symbol"])]
    active = listed[listed["status"] == "active"]
    active = active.assign(etf=False, test_issue=False, first_seen=day, last_seen=day)
    changes, _ = _reference(ctx, "sp500_changes")
    removed = changes[changes["removed"] != ""]
    index = pd.DataFrame(
        {
            "symbol": removed["removed"].str.strip().str.upper(),
            "name": "S&P 500 member",
            "etf": False,
            "test_issue": False,
            "first_seen": pd.to_datetime(removed["date"]).dt.date,
            "last_seen": pd.to_datetime(removed["date"]).dt.date,
        }
    )
    # an index removal only fills a hole: a dated name says more
    index = index[~index["symbol"].isin(set(spells["symbol"]))]
    cols = list(spells.columns)
    dated = pd.concat([spells, today[cols], active[cols], index[cols]], ignore_index=True)
    inactive = listed[listed["status"] != "active"]
    return dated, dict(zip(inactive["symbol"], inactive["name"], strict=True))


def load_listings(ctx: DataContext, where: BroadPaths, config: BroadConfig) -> Listings:
    dated, undated = load_spells(ctx, where)
    return Listings(dated, config.sweep.start, undated)


# ---------------------------------------------------------------- 3. what to fetch
def cached_candidates(ctx: DataContext) -> list[str]:
    """The top-100 universe's candidates, from the cached reference tables."""
    assets, _ = _reference(ctx, "alpaca_assets")
    directory, _ = _reference(ctx, "symbol_directory")
    changes, _ = _reference(ctx, "sp500_changes")
    first = ctx.cache.history_start.get(Feed.SIP, date(2016, 1, 1))
    gone = changes.loc[
        (changes["removed"] != "") & (pd.to_datetime(changes["date"]).dt.date >= first), "removed"
    ]
    return select_candidates(assets, directory, gone)[0]


def _daily(ctx: DataContext, symbol: str, start: date, end: date, config: BroadConfig) -> pd.DataFrame:
    """Stored daily bars, without another company's history before a ticker's own (`own_history_from`)."""
    start = max(start, config.own_history_from.get(symbol, start))
    return ctx.cache.read([symbol], start, end, Timeframe.DAY1, Feed.SIP)


def yearly_cutoffs(ctx: DataContext, symbols: Sequence[str], config: BroadConfig) -> dict[int, float]:
    """Per year, the lowest monthly dollar volume of the last member (`max_rank`) among cached symbols."""
    m, start = config.membership, config.sweep.start
    decisions = [
        ctx.calendar.previous_session(d)
        for d in rebalance_dates(ctx.calendar, start, config.sweep.end)
        if d > start
    ]
    sessions = ctx.calendar.sessions(start, decisions[-1])
    volumes = []
    for symbol in symbols:
        daily = _daily(ctx, symbol, start, config.sweep.end, config)
        if daily.empty:
            continue
        st = symbol_stats(daily, sessions, decisions, m.dollar_volume_days)
        ok = (st["close"] >= m.min_price) & (st["history"] >= m.min_history_sessions)
        volumes.append(st["dollar_volume"].where(ok, 0.0).to_numpy(dtype="float32"))
    if not volumes:
        raise ValueError("no cached daily bars to measure the dollar-volume cutoffs on")
    ranked = -np.sort(-np.vstack(volumes), axis=0)
    last = ranked[min(config.max_rank, len(ranked)) - 1]
    out: dict[int, float] = {}
    for day, value in zip(decisions, last, strict=True):
        if value > 0:
            out[day.year] = min(out.get(day.year, float("inf")), float(value))
    return out


@dataclass(frozen=True)
class FetchPlan:
    candidates: list[str]  # every ticker the build reads
    to_fetch: list[str]  # those with daily bars or actions missing
    sessions: int
    calls: int
    gigabytes: float

    def line(self) -> str:
        return (
            f"{len(self.candidates):,} candidates, {len(self.to_fetch):,} to fetch: at most "
            f"~{self.calls:,} API calls and {self.gigabytes:.2f} GB of daily bars"
        )


def fetch_plan(ctx: DataContext, where: BroadPaths, config: BroadConfig) -> FetchPlan:
    """Which tickers need daily bars. Upper bounds: as if each had traded on every session."""
    listings = load_listings(ctx, where, config)
    bars = complete_sweep(where, config)
    known = cached_candidates(ctx)
    screened = screen_sweep(bars, listings, yearly_cutoffs(ctx, known, config), config)
    # The sweep covers 1-4 letters. Longer tickers and share classes (BRK.B, DISCA) come from the lists.
    dated, _ = load_spells(ctx, where)
    longer = {
        s
        for s, name, etf, test in zip(
            dated["symbol"], dated["name"], dated["etf"], dated["test_issue"], strict=True
        )
        if len(s) > config.sweep.max_letters
        and SYMBOL_PATTERN.match(s)
        and security_type(str(name), bool(etf), bool(test)) in (SecurityType.COMMON, SecurityType.SPAC)
    }
    longer |= {s for s in known if len(s) > config.sweep.max_letters}
    candidates = sorted(set(screened) | longer)
    start, end = config.sweep.start, config.sweep.end
    missing = ctx.cache.missing(candidates, start, end, Timeframe.DAY1, Feed.SIP)
    todo = sorted(set(missing) | set(ctx.actions.missing(candidates, start, end)))
    rows = sum(len(d) for d in missing.values())
    batches = -(-len(todo) // ctx.cache.symbols_per_request)
    calls = -(-rows // ROWS_PER_CALL) + 3 * batches  # part-filled last pages, and the actions
    return FetchPlan(candidates, todo, rows, calls, rows * BYTES_PER_ROW / 1024**3)


def fetch(ctx: DataContext, plan: FetchPlan, config: BroadConfig, progress: Progress = quiet) -> int:
    """Fetch the plan into the shared cache, a batch at a time (resumable). Returns the API calls made."""
    if plan.gigabytes > config.max_fetch_gb:
        raise ValueError(f"{plan.line()}: over the {config.max_fetch_gb} GB limit")
    size = ctx.cache.symbols_per_request
    calls = 0
    for i in range(0, len(plan.to_fetch), size):
        batch = plan.to_fetch[i : i + size]
        done = service.fetch(ctx, batch, config.sweep.start, config.sweep.end, Timeframe.DAY1, Feed.SIP)
        calls += done.bars.calls + done.action_calls
        progress(f"fetched {min(i + size, len(plan.to_fetch)):,}/{len(plan.to_fetch):,} ({calls:,} calls)")
    return calls


# ---------------------------------------------------------------- 4. build
def _fits(daily: pd.DataFrame, ex_date: date, ratio: float) -> bool:
    """Does a split explain the bars at its ex-date better than no split?"""
    days = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
    after = int(np.searchsorted(np.array(days, dtype=object), ex_date))
    if after in (0, len(days)):
        return False
    move = float(daily["open"].iloc[after]) / float(daily["close"].iloc[after - 1])
    return bool(abs(np.log(move * ratio)) < abs(np.log(move)))


def _same_bars(ctx: DataContext, a: str, b: str, config: BroadConfig) -> set[date]:
    """Sessions on which two tickers carry the same bar: one company's history filed under both."""
    x, y = (
        traded(_daily(ctx, s, config.sweep.start, config.sweep.end, config)).droplevel("symbol")[
            ["close", "volume"]
        ]
        for s in (a, b)
    )
    both = x.join(y, how="inner", suffixes=("_a", "_b"))
    same = both[(both["close_a"] == both["close_b"]) & (both["volume_a"] == both["volume_b"])]
    return set(session_dates(pd.DatetimeIndex(same.index)))


def _filed(rows: pd.DataFrame, day: date, kind: str, amount: float) -> bool:
    """Is this dividend among `rows`, give or take a few days and a rounding of the amount?"""
    return any(
        k == kind and abs((d - day).days) <= RENAME_LAG.days and abs(x - amount) <= 0.01 * abs(x)
        for d, k, x in zip(rows["ex_date"], rows["kind"], rows["amount"], strict=True)
    )


def foreign_actions(
    ctx: DataContext, renames: pd.DataFrame, listings: Listings, config: BroadConfig
) -> pd.DataFrame:
    """Rows filed under a kept ticker by the company that used it before (`FIX_COLUMNS`, fix `drop`).

    COR's bars are AmerisourceBergen's (ABC) back to 2016, but until 2021 COR was CoreSite, whose dividends
    are filed under COR. A row is foreign if on its date the kept ticker carries the dropped one's bars and
    either both tickers were listed side by side during that life, or the company filed actions of that
    kind under its own ticker. Not foreign: a row both tickers have, or one next to the rename.
    """
    actions = ctx.actions.listed(set(renames["dropped"]) | set(renames["kept"]))
    by_symbol = dict(tuple(actions.groupby("symbol")))
    found = []
    for old, kept, start, end in renames[list(RENAME_COLUMNS)].itertuples(index=False, name=None):
        rows, own = (by_symbol.get(s, actions.iloc[:0]) for s in (kept, old))
        rows = rows[(rows["ex_date"] >= start) & (rows["ex_date"] < end - RENAME_LAG)]
        if rows.empty:
            continue
        own = own[(own["ex_date"] >= start) & (own["ex_date"] <= end)]
        same = _same_bars(ctx, old, kept, config)
        days = list(rows["ex_date"])
        listed = all(any(listings.during(s, d, d) for d in days) for s in (old, kept))
        for row in rows.itertuples(index=False):
            if row.ex_date not in same or _filed(own, row.ex_date, row.kind, row.amount):
                continue
            if listed or (own["kind"] == row.kind).any():
                found.append((row.id, row.symbol, row.ex_date, row.kind, "drop"))
    return pd.DataFrame(found, columns=list(FIX_COLUMNS)).drop_duplicates(ignore_index=True)


def misfiled_splits(ctx: DataContext, symbols: Collection[str], config: BroadConfig) -> pd.DataFrame:
    """Splits the bars contradict (`FIX_COLUMNS`, fix `flag`): spin-offs filed as reverse splits, such as
    NVS 2019-04-09 (Alcon), ratio 0.2 with the price down 11%. Applying them would invent a large loss or
    gain. Small ratios are left alone: a day's ordinary move could decide."""
    actions = ctx.actions.listed(symbols)
    big = np.abs(np.log(actions["ratio"].astype(float))) > np.log(MIN_CHECKED_RATIO)
    found = []
    for symbol, rows in actions[(actions["kind"] == ActionKind.SPLIT.value) & big].groupby("symbol"):
        daily = traded(_daily(ctx, str(symbol), config.sweep.start, config.sweep.end, config))
        days = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
        for row in rows.itertuples(index=False):
            inside = len(days) > 0 and days[0] < row.ex_date <= days[-1]
            if inside and not _fits(daily, row.ex_date, float(row.ratio)):
                found.append((row.id, row.symbol, row.ex_date, row.kind, "flag"))
    return pd.DataFrame(found, columns=list(FIX_COLUMNS))


def inherited_actions(
    ctx: DataContext, renames: pd.DataFrame, config: BroadConfig, fixes: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Corporate actions filed under a member's earlier tickers, under the ticker that has the bars.

    Only from the earlier ticker's own life and the days around the rename (RUBI was a new company's ticker
    after Rubicon became MGNI), only what isn't filed under the kept ticker too, and splits only if the
    bars show them.
    """
    actions = ctx.actions.listed(set(renames["dropped"]) | set(renames["kept"]))
    own = actions if fixes is None else with_fixes(actions, fixes[fixes["fix"] == "drop"])
    known = set(zip(own["symbol"], own["ex_date"], own["kind"], strict=True))
    moved = actions.merge(renames, left_on="symbol", right_on="dropped")
    last = [d + RENAME_LAG for d in moved["end"]]
    moved = moved[(moved["ex_date"] >= moved["start"]) & (moved["ex_date"] <= pd.Series(last, moved.index))]
    moved["symbol"] = moved["kept"]
    moved = moved.drop_duplicates(["symbol", "ex_date", "kind", "ratio", "amount"])
    keep = []
    for symbol, group in moved.groupby("symbol"):
        daily = None
        there = own[own["symbol"] == symbol]
        for index, day, kind, ratio, amount in zip(
            group.index, group["ex_date"], group["kind"], group["ratio"], group["amount"], strict=True
        ):
            if (symbol, day, kind) in known:
                continue
            if kind == ActionKind.DIVIDEND.value and _filed(there, day, kind, amount):
                continue  # filed under both tickers, a day or so apart
            if kind == ActionKind.SPLIT.value:
                if daily is None:
                    daily = traded(_daily(ctx, str(symbol), config.sweep.start, config.sweep.end, config))
                if not _fits(daily, day, float(ratio)):
                    continue
            keep.append(index)
    return moved.loc[sorted(keep), list(actions.columns)].reset_index(drop=True)


def build(ctx: DataContext, where: BroadPaths, config: BroadConfig, plan: FetchPlan) -> BroadResult:
    """Membership from cached bars only; writes the tables and one file per band."""
    if plan.to_fetch:
        raise ValueError(f"{len(plan.to_fetch):,} candidates are not cached: run `wf universe broad fetch`")
    start, end = config.sweep.start, config.sweep.end

    def per_symbol() -> Iterator[tuple[str, pd.DataFrame]]:
        for symbol in plan.candidates:
            yield symbol, _daily(ctx, symbol, start, end, config)

    listings = load_listings(ctx, where, config)
    result = build_members(
        per_symbol(),
        calendar=ctx.calendar,
        listings=listings,
        history_start=start,
        end=end,
        config=config,
    )
    members = set(result.members["symbol"])
    renames = result.renames[result.renames["kept"].isin(members)]
    fixes = [foreign_actions(ctx, renames, listings, config), misfiled_splits(ctx, members, config)]
    action_fixes = pd.concat([f for f in fixes if len(f)] or fixes[:1], ignore_index=True)
    action_fixes = action_fixes.drop_duplicates(list(FIX_COLUMNS[:-1]), ignore_index=True)  # drop wins
    tables = {
        "members": result.members,
        "lives": result.lives,
        "renames": result.renames,
        "classes": result.classes,
        "action_fixes": action_fixes,
        "inherited_actions": inherited_actions(ctx, result.renames, config, action_fixes),
        **{name: band_members(result.members, band) for name, band in config.bands.items()},
    }
    for name, table in tables.items():
        tmp = where.table(name).with_suffix(".tmp")
        table.to_parquet(tmp, index=False)
        tmp.replace(where.table(name))
    (where.folder / "excluded.json").write_text(json.dumps(result.excluded, indent=2), encoding="utf-8")
    return result


def endings(ctx: DataContext, where: BroadPaths, config: BroadConfig) -> pd.DataFrame:
    """How every finished life of a ticker ever a member ended, from cached data; writes the table.

    A life that stopped within `max_gap_sessions` of the build's end may only be halted: it isn't finished.
    The table also serves the top-100 list, which still names some companies by a ticker that is dropped here
    as an earlier one (CCE, now CCEP): each gets a `rename`, without a loss, or the ending of its later ticker
    if that one stopped the same day.
    """
    members, table = (pd.read_parquet(where.table(n)) for n in ("members", "lives"))
    inherited = pd.read_parquet(where.table("inherited_actions"))
    cutoff = ctx.calendar.offset_sessions(
        ctx.calendar.sessions(config.sweep.start, config.sweep.end)[-1], -config.membership.max_gap_sessions
    )
    ended = table[table["symbol"].isin(set(members["symbol"])) & (table["end"] < cutoff)]
    actions = InheritedActionStore(ctx.actions, inherited).read(set(ended["symbol"]))
    by_symbol = dict(tuple(actions.groupby("symbol")))
    everything = ctx.actions.listed()
    changes = everything[everything["detail"].astype(str).str.startswith("name_change")]
    partners = changes.groupby("id")["symbol"].apply(set).to_dict()  # both tickers of a change share its ID
    lasts = table.groupby("symbol")["end"].max().to_dict()
    filed = load_filed(config.endings.filed_endings)
    known = load_known_losses(config.endings, ctx.root / ctx.config.reserve.table)
    rules = config.endings.model_copy(update={"known_losses": known})
    rows = {}
    for symbol, start, end in zip(ended["symbol"], ended["start"], ended["end"], strict=True):
        daily = traded(_daily(ctx, symbol, start, end, config))
        mine = by_symbol.get(symbol, actions.iloc[:0])
        near = [abs((d - end).days) <= config.endings.action_window_days for d in mine["ex_date"]]
        others = {s for i in mine.loc[near, "id"] for s in partners.get(i, ())} - {symbol}
        goes_on = any(lasts.get(s, end) > end for s in others)
        shown = filed.get((symbol, end))
        rows[symbol, end] = settle(symbol, end, daily, mine, rules, goes_on=goes_on, filed=shown)
    top100 = ctx.root / "universe" / "universe.parquet"
    if top100.exists():
        renames = pd.read_parquet(where.table("renames"))
        renames = renames[renames["dropped"].isin(set(pd.read_parquet(top100, columns=["symbol"])["symbol"]))]
        for symbol, kept, end in zip(renames["dropped"], renames["kept"], renames["end"], strict=True):
            if end < cutoff:  # if the later ticker ended the same day, holders fared as its holders did
                rows.setdefault((str(symbol), end), rows.get((str(kept), end), ("rename", 0.0)))
    out = endings_table(rows)
    tmp = where.table("endings").with_suffix(".tmp")
    out.to_parquet(tmp, index=False)
    tmp.replace(where.table("endings"))  # the nightly replays may be reading it
    return out


# ---------------------------------------------------------------- 5. quality
def jumps_table(
    ctx: DataContext, symbols: Sequence[str], config: BroadConfig, inherited: pd.DataFrame
) -> pd.DataFrame:
    """Large moves with no corporate action, for symbols ever members, up to `quality.returns_end`."""
    limits, gap = config.quality, config.membership.max_gap_sessions
    actions = InheritedActionStore(ctx.actions, inherited).read(symbols)
    by_symbol = dict(tuple(actions.groupby("symbol")))
    found = []
    for symbol in symbols:
        daily = _daily(ctx, symbol, config.sweep.start, limits.returns_end, config)
        found.extend(unexplained_jumps(symbol, daily, by_symbol.get(symbol, actions.iloc[:0]), limits, gap))
    rows = [(j.symbol, j.day, j.ratio, j.split_like) for j in found]
    return pd.DataFrame(rows, columns=["symbol", "day", "ratio", "split_like"])


def missing_actions(
    ctx: DataContext, members: pd.DataFrame, config: BroadConfig, inherited: pd.DataFrame
) -> pd.DataFrame:
    """Price breaks that look like an event nobody lists (`unlisted_events`), only while the ticker was a
    member or in the month before or after, up to `quality.returns_end`. To be read after each rebuild: a real
    one gets a row in `configs/added_actions.yaml`."""
    months: dict[str, set[int]] = {}
    for symbol, day in zip(members["symbol"], members["effective_date"], strict=True):
        months.setdefault(symbol, set()).add(day.year * 12 + day.month)
    actions = InheritedActionStore(ctx.actions, inherited).read(months)
    by_symbol = dict(tuple(actions.groupby("symbol")))
    found = []
    for symbol in sorted(months):
        daily = _daily(ctx, symbol, config.sweep.start, config.quality.returns_end, config)
        events = unlisted_events(symbol, daily, by_symbol.get(symbol, actions.iloc[:0]), config.quality)
        mine = {m + k for m in months[symbol] for k in (-1, 0, 1)}
        found += [e for e in events if e.day.year * 12 + e.day.month in mine]
    return pd.DataFrame([vars(e) for e in found], columns=["symbol", "day", "opened", "held", "shares"])


def member_lives(members: pd.DataFrame, life_table: pd.DataFrame, last_day: date) -> pd.DataFrame:
    """Lives that were ever members: months of membership, and whether trading ended before `last_day`."""
    months = members.groupby(["symbol", "life_start"]).size().rename("months").reset_index()
    out = life_table.merge(months, left_on=["symbol", "start"], right_on=["symbol", "life_start"])
    out["ended"] = [(last_day - d).days > 30 for d in out["end"]]
    return out.drop(columns="life_start")


def quality_text(
    config: BroadConfig,
    members: pd.DataFrame,
    life_table: pd.DataFrame,
    renames: pd.DataFrame,
    classes: pd.DataFrame,
    excluded: dict[str, int],
    jumps: pd.DataFrame,
) -> str:
    """The data-quality report as Markdown: coverage, survivorship, types and jumps."""
    ever = member_lives(members, life_table, config.sweep.end)
    in_band = {n: band_members(members, b) for n, b in config.bands.items()}
    lines = [f"# {config.name}: data quality", "", "## Members", ""]
    lines += ["| band | months | members a month (min-max) | distinct tickers | share ended since |"]
    lines += ["|---|---|---|---|---|"]
    ended = set(ever.loc[ever["ended"], ["symbol", "start"]].itertuples(index=False, name=None))
    for name, table in in_band.items():
        sizes = table.groupby("effective_date").size()
        gone = [k in ended for k in zip(table["symbol"], table["life_start"], strict=True)]
        lines.append(
            f"| {name} | {len(sizes)} | {sizes.min()}-{sizes.max()} | {table['symbol'].nunique():,} "
            f"| {np.mean(gone):.1%} of symbol-months |"
        )
    lines += [
        "",
        "## Series ending per year",
        "",
        "| year | all lives | stocks | ever members |",
        "|---|---|---|---|",
    ]
    finished = life_table[[(config.sweep.end - d).days > 30 for d in life_table["end"]]]
    stocks = finished[finished["type"].isin([SecurityType.COMMON.value, SecurityType.UNRESOLVED.value])]
    gone_members = ever[ever["ended"]]
    for year in range(config.sweep.start.year, config.sweep.end.year + 1):
        counts = [sum(d.year == year for d in t["end"]) for t in (finished, stocks, gone_members)]
        lines.append(f"| {year} | " + " | ".join(f"{c:,}" for c in counts) + " |")
    unresolved = members[members["security_type"] == SecurityType.UNRESOLVED.value]
    lines += [
        "",
        "## Types and identities",
        "",
        f"- Unresolved: {len(unresolved):,} symbol-months ({len(unresolved) / max(len(members), 1):.2%}), "
        f"{unresolved['symbol'].nunique()} tickers.",
        f"- Liquid enough but excluded by type (symbol-months): {excluded or 'none'}.",
        f"- Renamed tickers dropped as twins: {renames['dropped'].nunique()}; second share classes dropped: "
        f"{len(classes):,} symbol-months of {classes['dropped'].nunique()} tickers.",
        f"- Tickers with more than one life among members: {int((ever.groupby('symbol').size() > 1).sum())}.",
        "",
        f"## Unexplained moves over {config.quality.jump:.0%} (to {config.quality.returns_end})",
        "",
        f"{len(jumps):,} in {jumps['symbol'].nunique():,} tickers ever members; "
        f"{int(jumps['split_like'].sum())} open at a round split ratio (a split may be missing).",
    ]
    return "\n".join(lines) + "\n"
