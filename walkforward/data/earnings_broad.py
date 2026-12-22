"""Earnings filings for the mid/small-cap universe, delisted companies included (`wf earnings broad`).

A second store beside `data/earnings/` (which the nightly job owns and this module never writes), built from
a plain list of listings in three resumable steps:

1. `update_snapshots`: SEC's ticker file as archived monthly, for dated ticker -> CIK candidates;
2. `map_listings`: decide the company behind each listing (`cik_map`), every piece of evidence cached, so a
   re-run asks only for what is new and a decision can be repeated offline;
3. `fetch_broad`: Item 2.02 filings of the mapped companies through the same `fetch_earnings` as the
   large-cap store (same acceptance times, `tradable_session` and columns).

Layout under `store_dir`: `filings.parquet`, `tickers.parquet`, `manifest.json` (a normal `EarningsStore`),
`mapping.parquet` (ticker, CIK, window, evidence), `decisions.parquet` (one row per listing, with the reason
for every gap), `evidence/` (cached answers) and `shards/` (the fetch works on groups of companies, because
the store rewrites its whole file per company).
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from pydantic import Field

from walkforward.config import StrictModel, load_config
from walkforward.data.cik_map import (
    CikMapper,
    Decision,
    Listing,
    MapConfig,
    Profile,
    Rename,
    make_profile,
)
from walkforward.data.earnings import (
    CikOverride,
    EarningsConfig,
    EarningsFetchReport,
    EarningsStore,
    SessionMapper,
    fetch_earnings,
)
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec import (
    ET,
    PAGE_FIELDS,
    SearchEntity,
    SecEdgarSource,
    SecHttp,
    cik10,
)
from walkforward.data.sources.sec_archive import TickerArchive, parse_snapshot, snapshot_runs

DEFAULT_BROAD_CONFIG = Path("configs/earnings_broad.yaml")
MAPPING_FILE = "mapping.parquet"
DECISIONS_FILE = "decisions.parquet"
MAPPING_COLUMNS: tuple[str, ...] = (
    "ticker",
    "cik",
    "name",
    "valid_from",
    "valid_to",
    "kind",
    "routes",
    "families",
)


class CikFixes(StrictModel):
    """`configs/earnings_cik_fixes.yaml`: hand-checked windows for tickers whose company changed CIK."""

    cik_overrides: list[CikOverride] = Field(default_factory=list)


class BroadConfig(StrictModel):
    """`configs/earnings_broad.yaml`."""

    earnings_config: Path = Path("configs/earnings.yaml")  # User-Agent, rate, retries, verified overrides
    cik_fixes: Path = Path("configs/earnings_cik_fixes.yaml")
    store_dir: Path = Path("data/earnings_broad")
    bars_dir: Path = Path("data/bars/sip/1Day")  # read only
    archive_requests_per_second: float = Field(default=0.5, gt=0, le=2)
    archive_timeout_seconds: float = Field(default=120.0, gt=0)
    evidence_max_age_days: float = Field(default=7.0, ge=0)  # company indexes older than this are re-read
    shards: int = Field(default=64, ge=1)
    mapping: MapConfig = Field(default_factory=MapConfig)


def load_broad_config(path: Path = DEFAULT_BROAD_CONFIG) -> BroadConfig:
    return load_config(path, BroadConfig)


def manual_overrides(config: BroadConfig, base: EarningsConfig) -> list[CikOverride]:
    """The verified overrides of the large-cap store, with `cik_fixes` replacing whole tickers."""
    fixes = load_config(config.cik_fixes, CikFixes).cik_overrides if config.cik_fixes.exists() else []
    fixed = {o.ticker for o in fixes}
    return [*(o for o in base.cik_overrides if o.ticker not in fixed), *fixes]


def open_archive(
    config: BroadConfig, base: EarningsConfig, *, transport: httpx.BaseTransport | None = None
) -> TickerArchive:
    """The web archive client: generic User-Agent, never the contact e-mail."""
    return TickerArchive(
        SecHttp(
            base.user_agent,
            limiter=IntervalLimiter(config.archive_requests_per_second),
            retries=base.max_retries,
            timeout=config.archive_timeout_seconds,
            transport=transport,
        )
    )


# ---------------------------------------------------------------- evidence cache
class NotCachedError(LookupError):
    """Offline, and the evidence was never fetched."""


class EvidenceCache:
    """`cik_map.Evidence` over EDGAR with every answer kept on disk; `source=None` is offline."""

    def __init__(
        self,
        root: Path,
        source: SecEdgarSource | None,
        *,
        names: pd.DataFrame | None = None,
        bars_dir: Path | None = None,
        max_age: timedelta | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        fulltext_forms: str = MapConfig().fulltext_forms,
    ) -> None:
        self.root = root
        self.source = source
        self.bars_dir = bars_dir
        self.max_age = max_age
        self.now = now
        self.fulltext_forms = fulltext_forms
        self._runs: dict[str, list[tuple[str, date, date]]] | None = None
        self._tickers: dict[str, list[str]] = {}
        self._answers: dict[str, dict[str, Any]] = {}
        self._profiles: dict[tuple[str, bool], Profile | None] = {}
        self._names: dict[str, list[tuple[date, str]]] = {}
        if names is not None:
            for t, d, n in zip(names["ticker"], names["date"], names["name"], strict=True):
                self._names.setdefault(str(t).upper(), []).append((pd.Timestamp(d).date(), str(n)))
            for rows in self._names.values():
                rows.sort()

    # archived ticker files ---------------------------------------------------
    @property
    def snapshot_dir(self) -> Path:
        return self.root / "snapshots"

    def update_snapshots(self, archive: TickerArchive, progress: Callable[[str], None]) -> int:
        """Fetch the archived monthly copies not on disk yet; a copy that fails is retried next run."""
        new = 0
        for stamp in archive.stamps():
            path = self.snapshot_dir / f"{stamp}.json.gz"
            if path.exists():
                continue
            try:
                frame = archive.snapshot(stamp)
            except (SourceError, ValueError) as exc:
                progress(f"archived ticker file {stamp}: {exc}")
                continue
            rows = {
                str(i): {"ticker": t, "cik_str": c, "title": n}
                for i, (t, c, n) in enumerate(frame.itertuples(index=False))
            }
            _write_gz(path, rows)
            new += 1
            progress(f"archived ticker file {stamp}: {len(frame):,} tickers")
        self._runs = None
        self._tickers = {}
        return new

    def runs(self, ticker: str) -> list[tuple[str, date, date]]:
        if self._runs is None:
            files = sorted(self.snapshot_dir.glob("*.json.gz"))
            table = snapshot_runs(
                (datetime.strptime(p.name[:8], "%Y%m%d").date(), parse_snapshot(_read_gz(p))) for p in files
            )
            self._runs = {}
            columns = (list(table[c]) for c in ("ticker", "cik", "first_seen", "last_seen"))
            for ticker_, cik, first_seen, last_seen in zip(*columns, strict=True):
                self._runs.setdefault(ticker_, []).append((cik, first_seen, last_seen))
                self._tickers.setdefault(cik, []).append(ticker_)
        return self._runs.get(ticker, [])

    def tickers_of(self, cik: str) -> list[str]:
        self.runs("")  # reads the archived files once
        p = self.profile(cik)
        return sorted({*self._tickers.get(cik, []), *(p.tickers if p else ())})

    def bars(self, ticker: str) -> pd.DataFrame | None:
        folder = self.bars_dir / f"symbol={ticker}" if self.bars_dir else None
        files = sorted(folder.glob("*.parquet")) if folder else []
        if not files:
            return None
        df = pd.concat([pd.read_parquet(f, columns=["timestamp", "close", "volume"]) for f in files])
        if "timestamp" not in df.columns:
            df = df.reset_index()
        df["day"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert(ET).dt.date
        return df.sort_values("day").set_index("day")[["close", "volume"]]

    # searches ------------------------------------------------------------------
    def _answer(self, kind: str, key: str, ask: Callable[[SecEdgarSource], Any]) -> Any:
        """The cached answer to a search, or a new one appended to `<kind>.jsonl`."""
        path = self.root / f"{kind}.jsonl"
        if kind not in self._answers:
            lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
            rows = [r for r in map(_json_line, lines) if r is not None]
            self._answers[kind] = {r["key"]: r["value"] for r in rows}
        known = self._answers[kind]
        if key not in known:
            if self.source is None:
                raise NotCachedError(f"{kind} {key!r} is not cached: run online")
            known[key] = ask(self.source)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"key": key, "value": known[key]}) + "\n")
        return known[key]

    def full_text(self, ticker: str, start: date, end: date) -> list[SearchEntity]:
        query = f'"NYSE: {ticker}" OR "NASDAQ: {ticker}"'

        def ask(source: SecEdgarSource) -> list[list[Any]]:
            found = source.full_text(query, forms=self.fulltext_forms, start=start, end=end)
            return [[e.cik, e.name, e.count] for e in found]

        key = f"{ticker}|{start:%Y-%m}|{end:%Y-%m}"  # by month: a live ticker's last bar moves every day
        return [SearchEntity(c, n, k) for c, n, k in self._answer("fulltext", key, ask)]

    def companies_named(self, name: str) -> list[tuple[str, str]]:
        found = self._answer("companies", name, lambda s: [list(x) for x in s.search_companies(name)])
        return [(c, n) for c, n in found]

    def security_name(self, ticker: str, on: date) -> str | None:
        rows = self._names.get(ticker)
        if not rows:
            return None
        known = [n for d, n in rows if d <= on]
        return known[-1] if known else rows[0][1]

    def security_names(self, ticker: str) -> list[tuple[date, str]]:
        return self._names.get(ticker, [])

    # company indexes -------------------------------------------------------------
    def submissions(self, cik: str) -> dict[str, Any] | None:
        """The company's main index, trimmed to what we use; None if EDGAR has no such CIK."""

        def ask(source: SecEdgarSource) -> dict[str, Any]:
            main = source.submissions(cik)
            return {} if main is None else _trim(main)

        return self._index(f"CIK{cik10(cik)}.json", ask) or None

    def submissions_page(self, name: str) -> dict[str, Any] | None:
        def ask(source: SecEdgarSource) -> dict[str, Any]:
            page = source.submissions_page(name)
            return {} if page is None else _columns(page)

        return self._index(name, ask) or None

    def _index(self, name: str, ask: Callable[[SecEdgarSource], dict[str, Any]]) -> dict[str, Any]:
        path = self.root / "submissions" / f"{name}.gz"
        if path.exists():
            age = self.now() - datetime.fromtimestamp(path.stat().st_mtime, UTC)
            if self.source is None or self.max_age is None or age <= self.max_age:
                return _read_gz(path)
        if self.source is None:
            raise NotCachedError(f"{name} is not cached: run online")
        data = ask(self.source)
        _write_gz(path, data)
        return data

    def profile(self, cik: str, *, complete: bool = False) -> Profile | None:
        key = (cik, complete)
        if key not in self._profiles:
            main = self.submissions(cik)
            if main is None:
                self._profiles[key] = None
            else:
                pages = None
                if complete:
                    listed = [str(f["name"]) for f in main["filings"]["files"]]
                    pages = [p for p in (self.submissions_page(n) for n in listed) if p is not None]
                self._profiles[key] = make_profile(cik, main, pages)
        return self._profiles[key]


class CachedSource(SecEdgarSource):
    """The EDGAR source, answering company indexes from the evidence cache while they are fresh."""

    def __init__(self, source: SecEdgarSource, cache: EvidenceCache) -> None:
        super().__init__(source.http, bulk_tickers=False)
        self.cache = cache

    def submissions(self, cik: str) -> dict[str, Any] | None:
        return self.cache.submissions(cik)

    def submissions_page(self, name: str) -> dict[str, Any] | None:
        return self.cache.submissions_page(name)


def _columns(page: dict[str, Any]) -> dict[str, Any]:
    return {k: page.get(k) or [] for k in (*PAGE_FIELDS, "primaryDocument")}


def _trim(main: dict[str, Any]) -> dict[str, Any]:
    filings = main.get("filings") or {}
    return {
        **{k: main.get(k) for k in ("cik", "name", "tickers", "formerNames", "sic", "sicDescription")},
        "filings": {"recent": _columns(filings.get("recent") or {}), "files": filings.get("files") or []},
    }


def _json_line(line: str) -> dict[str, Any] | None:
    """A cache line; None for one cut short by a crash (it is asked for again)."""
    try:
        row: dict[str, Any] = json.loads(line)
    except json.JSONDecodeError:
        return None
    return row


def _read_gz(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(gzip.decompress(path.read_bytes()))
    return data


def _write_gz(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode("utf-8"), mtime=0))
    tmp.replace(path)


# ---------------------------------------------------------------- mapping
@dataclass
class MapReport:
    listings: int = 0
    mapped: int = 0
    partial: int = 0
    unresolved: int = 0
    failed: list[str] = field(default_factory=list)  # evidence unavailable this run: asked again next time


def load_names(path: Path) -> pd.DataFrame:
    """Security names from exchange directories: ticker, date, name (CSV or parquet)."""
    df = (
        pd.read_parquet(path)
        if path.suffix == ".parquet"
        else pd.read_csv(path, dtype=str, keep_default_na=False)
    )
    missing = {"ticker", "date", "name"} - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)} (need ticker, date, name)")
    return df[df["name"].astype(str).str.strip() != ""]


def map_listings(
    root: Path,
    listings: Sequence[Listing],
    evidence: EvidenceCache,
    config: MapConfig,
    *,
    today: date,
    renames: Sequence[Rename] = (),
    progress: Callable[[str], None] = lambda _: None,
    progress_every: int = 100,
) -> tuple[list[Decision], MapReport]:
    """Decide every listing and write `mapping.parquet` and `decisions.parquet`.

    A ticker can have several listings (lives): each one's companies start after the listing before it.
    """
    earlier: dict[str, list[Rename]] = {}
    for r in renames:
        earlier.setdefault(r.kept, []).append(r)
    before = {b: a.last for a, b in pairwise(listings) if a.ticker == b.ticker}
    mapper = CikMapper(evidence, config, today=today)
    report = MapReport(listings=len(listings))
    decisions: list[Decision] = []
    for i, listing in enumerate(listings, 1):
        try:
            decision = mapper.decide_renamed(listing, earlier.get(listing.ticker, ()))
            decisions.append(_after(decision, before[listing]) if listing in before else decision)
        except (SourceError, NotCachedError) as exc:
            report.failed.append(listing.ticker)
            progress(f"{listing.ticker}: {exc}")
        if i % progress_every == 0:
            progress(f"mapped {i:,} of {len(listings):,} listings")
    counts = pd.Series([d.status for d in decisions], dtype=object).value_counts()
    report.mapped, report.partial, report.unresolved = (
        int(counts.get(k, 0)) for k in ("mapped", "partial", "unresolved")
    )
    root.mkdir(parents=True, exist_ok=True)
    mapping_frame(decisions).to_parquet(root / MAPPING_FILE, index=False)
    decisions_frame(decisions).to_parquet(root / DECISIONS_FILE, index=False)
    return decisions, report


def _after(decision: Decision, last: date) -> Decision:
    """The decision without the time up to `last`, the last bar of the ticker's listing before."""
    start = last + timedelta(days=1)
    kept = [
        replace(m, valid_from=max(m.valid_from or start, start))
        for m in decision.mappings
        if m.valid_to is None or m.valid_to >= start
    ]
    return replace(decision, mappings=tuple(kept))


def mapping_frame(decisions: Iterable[Decision]) -> pd.DataFrame:
    rows = [asdict(m) for d in decisions for m in d.mappings]
    return pd.DataFrame(rows, columns=list(MAPPING_COLUMNS)).astype(object)


def decisions_frame(decisions: Iterable[Decision]) -> pd.DataFrame:
    rows = [
        {
            "ticker": d.listing.ticker,
            "first": d.listing.first,
            "last": d.listing.last,
            "uncertain_days": d.listing.uncertain_days,
            "alive": d.alive,
            "status": d.status,
            "reason": d.reason,
            "ciks": ",".join(m.cik for m in d.mappings),
            "candidates": json.dumps(
                [[c.cik, c.name, c.routes_text, "+".join(c.families), c.problem] for c in d.candidates]
            ),
        }
        for d in decisions
    ]
    cols = ["ticker", "first", "last", "uncertain_days", "alive", "status", "reason", "ciks", "candidates"]
    return pd.DataFrame(rows, columns=cols)


def to_overrides(
    mapping: pd.DataFrame, manual: Sequence[CikOverride], tickers: Iterable[str]
) -> list[CikOverride]:
    """The mappings to fetch: a hand-checked ticker keeps its manual entries, the rest are automatic."""
    wanted = set(tickers)
    by_hand = [o for o in manual if o.ticker in wanted]
    done = {o.ticker for o in by_hand}
    auto = [
        CikOverride(ticker=r.ticker, cik=r.cik, valid_from=r.valid_from, valid_to=r.valid_to, note=r.name)
        for r in mapping.itertuples(index=False)
        if r.ticker in wanted and r.ticker not in done
    ]
    return [*by_hand, *auto]


# ---------------------------------------------------------------- fetch
def fetch_broad(
    root: Path,
    source: SecEdgarSource,
    overrides: Sequence[CikOverride],
    *,
    shards: int,
    refresh_after: timedelta,
    mapper: SessionMapper | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    progress: Callable[[str], None] = lambda _: None,
) -> EarningsFetchReport:
    """Fetch the mapped companies' Item 2.02 filings shard by shard, then rebuild the store from them.

    Each shard is an `EarningsStore` of the companies whose CIK falls in it, so an interrupted run
    resumes, and the per-company rewrite stays small.
    """
    total = EarningsFetchReport()
    sessions = mapper or SessionMapper()
    groups: dict[int, list[CikOverride]] = {}
    for o in overrides:
        groups.setdefault(int(o.cik) % shards, []).append(o)
    for i in sorted(groups):
        r = fetch_earnings(
            EarningsStore(root / "shards" / f"{i:03d}"),
            source,
            sorted({o.ticker for o in groups[i]}),
            overrides=groups[i],
            refresh_after=refresh_after,
            mapper=sessions,
            now=now,
        )
        total.ciks += r.ciks
        total.skipped_ciks += r.skipped_ciks
        total.missing_ciks += r.missing_ciks
        total.pages += r.pages
        total.calls += r.calls
        total.filings += r.filings
        total.new_filings += r.new_filings
        progress(f"shard {i + 1} of {shards}: {r.ciks} companies fetched, {r.filings:,} filings")
    total.tickers = total.resolved = len({o.ticker for o in overrides})
    consolidate(root, [root / "shards" / f"{i:03d}" for i in sorted(groups)])
    return total


def consolidate(root: Path, shard_dirs: Sequence[Path]) -> None:
    """Rebuild `root`'s filings, tickers and manifest from its shards (only companies still mapped)."""
    parts = [EarningsStore(p) for p in shard_dirs]
    out = EarningsStore(root)
    manifest: dict[str, Any] = {"ciks": {}, "unresolved": {}}
    tickers = [p.tickers() for p in parts]
    filings = [p.filings() for p in parts]
    for p in parts:
        manifest["ciks"].update(p.manifest()["ciks"])
    tmap = pd.concat(tickers, ignore_index=True) if tickers else out.tickers().iloc[:0]
    keep = set(tmap["cik"])
    frames = [f[f["cik"].isin(keep)] for f in filings if not f.empty]
    (root / "filings.parquet").unlink(missing_ok=True)
    if frames:
        out.write_filings(pd.concat(frames, ignore_index=True))
    out.write_tickers(tmap)
    manifest["ciks"] = {c: v for c, v in manifest["ciks"].items() if c in keep}
    out.write_manifest(manifest)


# ---------------------------------------------------------------- coverage
def coverage_by_end(decisions: pd.DataFrame, covered: set[str]) -> pd.DataFrame:
    """Listings by the year their bars end (`alive` for live tickers): mapped, partial, with filings."""
    if decisions.empty:
        return pd.DataFrame(columns=["ended", "listings", "mapped", "partial", "unresolved", "with_filings"])
    df = decisions.assign(
        ended=[
            "alive" if a else str(d.year) for a, d in zip(decisions["alive"], decisions["last"], strict=True)
        ],
        with_filings=decisions["ticker"].isin(covered),
    )
    g = df.groupby("ended")
    out = pd.DataFrame({"listings": g.size()})
    for status in ("mapped", "partial", "unresolved"):
        out[status] = df["status"].eq(status).groupby(df["ended"]).sum().astype(int)
    out["with_filings"] = g["with_filings"].sum().astype(int)
    return out.reset_index()


def coverage_by_year(decisions: pd.DataFrame, filings: pd.DataFrame, today: date) -> pd.DataFrame:
    """Share of listings with an Item 2.02 filing in each calendar year they traded for all of.

    Split into tickers still trading and tickers since delisted: a gap between the two shares is
    survivorship bias in the dataset. `filings` is `EarningsStore.read` output (one row per ticker).
    """
    seen = {
        (t, a.tz_convert(ET).year) for t, a in zip(filings["ticker"], filings["acceptance_at"], strict=True)
    }
    rows: dict[tuple[int, bool], list[int]] = {}
    cols = ("ticker", "first", "last", "uncertain_days", "alive")
    for ticker, first, last, slack, alive in zip(*(list(decisions[c]) for c in cols), strict=True):
        begin = first + timedelta(days=int(slack))
        for year in range(first.year, last.year + 1):
            if begin <= date(year, 1, 31) and last >= date(year, 12, 1) and year < today.year:
                cell = rows.setdefault((year, bool(alive)), [0, 0])
                cell[0] += 1
                cell[1] += (ticker, year) in seen
    out = []
    for year in sorted({y for y, _ in rows}):
        a, b = rows.get((year, True), [0, 0]), rows.get((year, False), [0, 0])
        out.append((year, a[0], a[1], b[0], b[1]))
    return pd.DataFrame(
        out, columns=["year", "alive", "alive_with_filings", "delisted", "delisted_with_filings"]
    )
