"""Point-in-time earnings filings: SEC 8-K Item 2.02 per company, stamped with EDGAR acceptance time.

Layout (under `configs/earnings.yaml` `store_dir`, default `data/earnings/`, git-ignored):

- `filings.parquet`: one row per (cik, accession) of every 8-K / 8-K/A reporting results (Item 2.02;
  Item 12 for filings before 2004-08-23, its number until the 2004 renumbering);
- `tickers.parquet`: our tickers -> CIK, with optional validity windows (a ticker that changed hands, or a
  company that changed CIK, maps to different CIKs over time), and how each was resolved;
- `manifest.json`: per CIK, when it was fetched and which older submissions pages are already in; the
  tickers EDGAR couldn't resolve. A re-run (or a resumed, interrupted run) fetches only what's missing.

Point-in-time rules:

- `acceptance_at` (UTC) is when EDGAR accepted the filing: the moment it became public on EDGAR.
  `available_at` equals it, except for old date-only stamps (`acceptance_time_known` False), where it is
  the end of the filing date (ET). `read(as_of=t)` returns only filings with `available_at <= t`.
- `tradable_session` is the first regular NYSE session whose open is strictly after `available_at`: a
  filing at 16:05 ET trades the next session; at 08:00 ET on a session day, that same session; at 10:00
  ET, the next one (the open already happened). `timing` says where the filing fell: pre_open, intraday,
  post_close or non_session (weekend/holiday).
- Companies often release earnings by press release minutes or hours before the 8-K is accepted, so
  `available_at` can be later than the news. That errs late (safe for lookahead) but understates how early
  the information was out: study designs should treat the filing as an upper bound on the release time.
- `first_seen_at` is when *we* first fetched the row (history fetched in bulk says nothing about delay).
- The ticker map is as of the fetch (EDGAR knows current tickers only), fixed up by `cik_overrides`.

`EarningsStore` never touches the network; `fetch_earnings` is the only writer.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
from pydantic import Field, field_validator, model_validator

from walkforward.config import StrictModel, load_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.sec import (
    ET,
    SecEdgarSource,
    SecHttp,
    cik10,
    earnings_rows,
    page_dates,
    parse_acceptance,
    resolve_ciks,
)

log = logging.getLogger(__name__)

DEFAULT_EARNINGS_CONFIG = Path("configs/earnings.yaml")
FILINGS_FILE = "filings.parquet"
TICKERS_FILE = "tickers.parquet"
MANIFEST_FILE = "manifest.json"
MAX_REQUESTS_PER_SECOND = 10  # SEC's fair-access limit

FILING_COLUMNS: tuple[str, ...] = (
    "cik",
    "accession",
    "form",
    "filing_date",
    "report_date",
    "acceptance_at",
    "acceptance_time_known",
    "available_at",
    "items",
    "item_basis",
    "tradable_session",
    "timing",
    "first_seen_at",
)
TICKER_COLUMNS: tuple[str, ...] = ("ticker", "cik", "name", "valid_from", "valid_to", "source", "resolved_at")


class CikOverride(StrictModel):
    """A ticker -> CIK mapping EDGAR's lookups can't give (delisted, renamed, ticker reused).

    `valid_from`/`valid_to` (inclusive, on the filing's acceptance date in ET) bound when this CIK is the
    ticker's company; several entries for one ticker give its history.
    """

    ticker: str
    cik: str
    valid_from: date | None = None
    valid_to: date | None = None
    note: str = ""

    @field_validator("ticker")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("cik", mode="before")
    @classmethod
    def _cik(cls, v: object) -> str:
        return cik10(str(v))

    @model_validator(mode="after")
    def _window(self) -> CikOverride:
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError(
                f"{self.ticker}: valid_to {self.valid_to} is before valid_from {self.valid_from}"
            )
        return self


class EarningsConfig(StrictModel):
    """`configs/earnings.yaml`: where earnings filings are cached and how EDGAR is called."""

    store_dir: Path = Path("data/earnings")
    user_agent: str = "walkforward-research/0.1 (open-source trading research; automated EDGAR client)"
    contact_email: str | None = None  # appended to the User-Agent when set; enables company_tickers.json
    requests_per_second: float = Field(default=5.0, gt=0, le=MAX_REQUESTS_PER_SECOND)
    max_retries: int = Field(default=5, ge=0)
    request_timeout_seconds: float = Field(default=30.0, gt=0)
    refresh_after_hours: float = Field(default=20.0, ge=0)  # re-fetch a company's index after this long
    cik_overrides: list[CikOverride] = Field(default_factory=list)

    @field_validator("contact_email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        if "@" not in v or " " in v.strip():
            raise ValueError("contact_email must be an e-mail address")
        return v.strip()

    @property
    def full_user_agent(self) -> str:
        return f"{self.user_agent} {self.contact_email}" if self.contact_email else self.user_agent


def load_earnings_config(path: Path = DEFAULT_EARNINGS_CONFIG) -> EarningsConfig:
    return load_config(path, EarningsConfig)


def open_sec_source(
    config: EarningsConfig, *, transport: httpx.BaseTransport | None = None
) -> SecEdgarSource:
    """An EDGAR source at the configured rate (no keys: EDGAR is public)."""
    http = SecHttp(
        config.full_user_agent,
        limiter=IntervalLimiter(config.requests_per_second),
        retries=config.max_retries,
        timeout=config.request_timeout_seconds,
        transport=transport,
    )
    return SecEdgarSource(http, bulk_tickers=config.contact_email is not None)


# ---------------------------------------------------------------- time helpers
def utc(ts: datetime | pd.Timestamp | str) -> pd.Timestamp:
    """A timezone-aware timestamp in UTC; naive input is refused (it would be ambiguous)."""
    out = pd.Timestamp(ts)
    if out.tzinfo is None:
        raise ValueError(f"timestamp {ts!r} has no timezone: pass a UTC-aware time")
    return out.tz_convert("UTC")


class SessionMapper:
    """Maps availability times to the first regular session whose open is after them."""

    def __init__(self, calendar: MarketCalendar | None = None) -> None:
        self.calendar = calendar or MarketCalendar()

    @cached_property
    def _table(self) -> tuple[list[date], np.ndarray, np.ndarray]:
        sessions = self.calendar.sessions(date(2000, 1, 1), date(2040, 12, 31))
        bounds = [self.calendar.open_close(d) for d in sessions]
        opens = pd.DatetimeIndex([b[0] for b in bounds]).as_unit("ns").asi8
        closes = pd.DatetimeIndex([b[1] for b in bounds]).as_unit("ns").asi8
        return sessions, opens, closes

    def tradable_session(self, at: pd.Timestamp) -> date | None:
        """First session with open > `at` (None outside the calendar's 2000-2040 range)."""
        sessions, opens, _ = self._table
        i = int(np.searchsorted(opens, utc(at).as_unit("ns").value, side="right"))
        if i >= len(sessions) or utc(at) < pd.Timestamp("2000-01-01", tz=ET):
            return None
        return sessions[i]

    def timing(self, at: pd.Timestamp) -> str:
        """pre_open / intraday / post_close on a session day (ET date of `at`), else non_session."""
        local_day = utc(at).tz_convert(ET).date()
        if not self.calendar.is_session(local_day):
            return "non_session"
        open_, close = self.calendar.open_close(local_day)
        if utc(at) < open_:
            return "pre_open"
        if utc(at) < close:
            return "intraday"
        return "post_close"


def to_filings(rows: pd.DataFrame, cik: str, mapper: SessionMapper, seen_at: pd.Timestamp) -> pd.DataFrame:
    """Raw earnings rows of one company (`sources.sec.earnings_rows`) -> `FILING_COLUMNS`."""
    if rows.empty:
        return empty_filings()
    out: dict[str, list[Any]] = {c: [] for c in FILING_COLUMNS}
    for r in rows.itertuples(index=False):
        filed = date.fromisoformat(str(r.filing_date))
        accepted = parse_acceptance(str(r.acceptance)) if r.acceptance else None
        known = accepted is not None and accepted.tz_convert(ET).time() != time(0, 0)
        if accepted is None:
            accepted = pd.Timestamp(filed, tz=ET).tz_convert("UTC")
        # A date-only stamp is midnight ET: the filing came some time that day, so count it at day's end.
        available = (
            accepted
            if known
            else pd.Timestamp(datetime.combine(filed, time(23, 59, 59)), tz=ET).tz_convert("UTC")
        )
        out["cik"].append(cik10(cik))
        out["accession"].append(str(r.accession))
        out["form"].append(str(r.form))
        out["filing_date"].append(filed)
        out["report_date"].append(date.fromisoformat(str(r.report_date)) if r.report_date else None)
        out["acceptance_at"].append(accepted)
        out["acceptance_time_known"].append(known)
        out["available_at"].append(available)
        out["items"].append(str(r.items))
        out["item_basis"].append(str(r.item_basis))
        out["tradable_session"].append(mapper.tradable_session(available))
        out["timing"].append(mapper.timing(available))
        out["first_seen_at"].append(utc(seen_at))
    return _typed(pd.DataFrame(out, columns=list(FILING_COLUMNS)))


def empty_filings() -> pd.DataFrame:
    return _typed(pd.DataFrame({c: [] for c in FILING_COLUMNS}))


def _typed(df: pd.DataFrame) -> pd.DataFrame:
    for col in ("acceptance_at", "available_at", "first_seen_at"):
        df[col] = pd.to_datetime(df[col], utc=True).astype("datetime64[ns, UTC]")
    df["acceptance_time_known"] = df["acceptance_time_known"].astype(bool)
    for col in ("cik", "accession", "form", "items", "item_basis", "timing"):
        df[col] = df[col].astype(object)
    for col in ("filing_date", "report_date", "tradable_session"):
        df[col] = pd.Series([_as_date(v) for v in df[col]], index=df.index, dtype=object)
    return df


def _as_date(v: object) -> date | None:
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp | datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


# ---------------------------------------------------------------- store
class EarningsStore:
    """Reads and writes the earnings cache. Reading never fetches."""

    def __init__(self, root: Path) -> None:
        self.root = root

    # manifest -------------------------------------------------------------
    def manifest(self) -> dict[str, Any]:
        path = self.root / MANIFEST_FILE
        if not path.exists():
            return {"ciks": {}, "unresolved": {}}
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"ciks": dict(data.get("ciks", {})), "unresolved": dict(data.get("unresolved", {}))}

    def write_manifest(self, manifest: dict[str, Any]) -> None:
        payload = {
            "ciks": {k: manifest["ciks"][k] for k in sorted(manifest["ciks"])},
            "unresolved": dict(sorted(manifest["unresolved"].items())),
        }
        _atomic_write_text(self.root / MANIFEST_FILE, json.dumps(payload, indent=1))

    # ticker map -----------------------------------------------------------
    def tickers(self) -> pd.DataFrame:
        path = self.root / TICKERS_FILE
        if not path.exists():
            return pd.DataFrame({c: pd.Series([], dtype=object) for c in TICKER_COLUMNS})
        df = pd.read_parquet(path)
        for col in ("valid_from", "valid_to"):
            df[col] = pd.Series([_as_date(v) for v in df[col]], index=df.index, dtype=object)
        return df

    def write_tickers(self, df: pd.DataFrame) -> None:
        out = df[list(TICKER_COLUMNS)].sort_values(["ticker", "cik"]).reset_index(drop=True)
        _atomic_write_parquet(self.root / TICKERS_FILE, out)

    # filings --------------------------------------------------------------
    def filings(self) -> pd.DataFrame:
        path = self.root / FILINGS_FILE
        if not path.exists():
            return empty_filings()
        return _typed(pd.read_parquet(path))

    def write_filings(self, new: pd.DataFrame) -> int:
        """Merge `new` rows in, one per (cik, accession). Returns rows not stored before.

        A re-fetched filing takes the newest fields but keeps its earliest `first_seen_at`.
        """
        if new.empty:
            return 0
        old = self.filings()
        merged = pd.concat([old, new[list(FILING_COLUMNS)]], ignore_index=True) if not old.empty else new
        key = ["cik", "accession"]
        first_seen = merged.groupby(key)["first_seen_at"].min()
        merged = merged.drop_duplicates(subset=key, keep="last").copy()
        merged["first_seen_at"] = [
            first_seen[(c, a)] for c, a in zip(merged["cik"], merged["accession"], strict=True)
        ]
        merged = _typed(merged.sort_values(["cik", "acceptance_at", "accession"]).reset_index(drop=True))
        _atomic_write_parquet(self.root / FILINGS_FILE, merged[list(FILING_COLUMNS)])
        return int(len(merged) - len(old))

    def read(
        self,
        as_of: datetime | pd.Timestamp,
        *,
        tickers: Sequence[str] | None = None,
        start: datetime | pd.Timestamp | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """Filings known at `as_of` (`available_at <= as_of`, and `>= start`), one row per ticker.

        Each filing is joined to the tickers that map to its CIK on its acceptance date (ET), so a company
        with two share classes (GOOG, GOOGL) appears once per ticker. `strict` also requires
        `first_seen_at <= as_of` (only filings we had actually fetched by then).
        """
        cutoff = utc(as_of)
        df = self.filings()
        mask = df["available_at"] <= cutoff
        if start is not None:
            mask &= df["available_at"] >= utc(start)
        if strict:
            mask &= df["first_seen_at"] <= cutoff
        df = df[mask]
        tmap = self.tickers()
        if tickers is not None:
            tmap = tmap[tmap["ticker"].isin({t.upper() for t in tickers})]
        joined = df.merge(tmap[["ticker", "cik", "valid_from", "valid_to"]], on="cik", how="inner")
        day = [a.tz_convert(ET).date() for a in joined["acceptance_at"]]
        ok = [
            (lo is None or d >= lo) and (hi is None or d <= hi)
            for d, lo, hi in zip(day, joined["valid_from"], joined["valid_to"], strict=True)
        ]
        out = joined[pd.Series(ok, index=joined.index, dtype=bool)].drop(columns=["valid_from", "valid_to"])
        cols = ["ticker", *FILING_COLUMNS]
        return out[cols].sort_values(["available_at", "ticker", "accession"]).reset_index(drop=True)


def _atomic_write_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- fetch
@dataclass
class EarningsFetchReport:
    tickers: int = 0
    resolved: int = 0  # tickers with a CIK (overrides included)
    unresolved: list[str] = field(default_factory=list)
    ciks: int = 0  # companies whose index was fetched this run
    skipped_ciks: int = 0  # fetched recently enough
    missing_ciks: list[str] = field(default_factory=list)  # CIKs EDGAR returned 404 for
    pages: int = 0  # older submissions pages fetched
    calls: int = 0
    filings: int = 0  # earnings rows seen this run
    new_filings: int = 0


def update_ticker_map(
    store: EarningsStore,
    source: SecEdgarSource,
    tickers: Sequence[str],
    overrides: Sequence[CikOverride],
    *,
    now: pd.Timestamp,
    refresh: bool = False,
    progress: Callable[[str], None] = lambda _: None,
) -> tuple[pd.DataFrame, list[str]]:
    """Resolve `tickers` to CIKs (overrides win; cached lookups reused unless `refresh`).

    Returns the full map and the tickers still unresolved.
    """
    wanted = sorted({t.upper() for t in tickers})
    by_override: dict[str, list[CikOverride]] = {}
    for o in overrides:
        by_override.setdefault(o.ticker, []).append(o)
    cached = store.tickers()
    # Overrides replace whatever was looked up; stored overrides no longer in the config are dropped.
    keep = cached[(cached["source"] != "override") & ~cached["ticker"].isin(set(by_override))]
    if refresh:
        keep = keep[~keep["ticker"].isin(set(wanted))]
    known = set(keep["ticker"])
    lookup = [t for t in wanted if t not in by_override and t not in known]
    found = resolve_ciks(source, lookup, progress) if lookup else {}
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows: list[dict[str, Any]] = [
        {
            "ticker": t,
            "cik": o.cik,
            "name": o.note,
            "valid_from": o.valid_from,
            "valid_to": o.valid_to,
            "source": "override",
            "resolved_at": stamp,
        }
        for t, os_ in by_override.items()
        for o in os_
    ]
    rows += [
        {
            "ticker": t,
            "cik": c,
            "name": n,
            "valid_from": None,
            "valid_to": None,
            "source": how,
            "resolved_at": stamp,
        }
        for t, (c, n, how) in found.items()
    ]
    fresh = pd.DataFrame(rows, columns=list(TICKER_COLUMNS))
    keep = keep[~keep["ticker"].isin(set(fresh["ticker"]))]
    full = pd.concat([keep, fresh], ignore_index=True) if not keep.empty else fresh
    store.write_tickers(full)
    mapped = set(full["ticker"])
    unresolved = [t for t in wanted if t not in mapped]
    manifest = store.manifest()
    manifest["unresolved"] = {
        **{t: v for t, v in manifest["unresolved"].items() if t not in mapped},
        **dict.fromkeys(unresolved, stamp),
    }
    store.write_manifest(manifest)
    return full, unresolved


def _page_key(entry: dict[str, Any]) -> str:
    return f"{entry.get('name')}|{entry.get('filingFrom')}|{entry.get('filingTo')}|{entry.get('filingCount')}"


def _fetch_company(
    store: EarningsStore,
    source: SecEdgarSource,
    cik: str,
    main: dict[str, Any],
    *,
    refresh: bool,
    mapper: SessionMapper,
    seen_at: Callable[[], pd.Timestamp],
    report: EarningsFetchReport,
) -> str:
    """Read one company's pages, store its earnings rows and mark it. Returns a progress line."""
    entry = store.manifest()["ciks"].get(cik, {})
    filings = main.get("filings") or {}
    recent = filings.get("recent") or {}
    frames = [earnings_rows(recent)]
    first, last = page_dates(recent)
    done_pages = set() if refresh else set(entry.get("pages", []))
    pages_done: list[str] = []
    for f in filings.get("files") or []:
        key = _page_key(f)
        if f.get("filingFrom"):
            first = min(first or f["filingFrom"], f["filingFrom"])
        if key not in done_pages:
            page = source.submissions_page(str(f["name"]))
            report.pages += 1
            if page is None:  # listed but not served: try again next run
                continue
            frames.append(earnings_rows(page))
        pages_done.append(key)
    seen = seen_at()
    df = to_filings(pd.concat(frames, ignore_index=True), cik, mapper, seen)
    new = store.write_filings(df)
    report.ciks += 1
    report.filings += len(df)
    report.new_filings += new
    manifest = store.manifest()
    manifest["ciks"][cik] = {
        "name": str(main.get("name") or ""),
        "tickers": list(main.get("tickers") or []),
        "fetched_at": seen.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pages": pages_done,
        "first_filing": first,
        "last_filing": last,
    }
    store.write_manifest(manifest)
    return f"CIK {cik} {main.get('name', '')}: {len(df)} earnings filings ({new} new)"


def fetch_earnings(
    store: EarningsStore,
    source: SecEdgarSource,
    tickers: Sequence[str],
    *,
    overrides: Sequence[CikOverride] = (),
    refresh_after: timedelta = timedelta(hours=20),
    refresh: bool = False,
    mapper: SessionMapper | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    progress: Callable[[str], None] = lambda _: None,
) -> EarningsFetchReport:
    """Fetch Item 2.02 filings for the companies behind `tickers` into `store`.

    Company by company: the main index is re-read if older than `refresh_after` (or `refresh`); older
    pages are read once (again only if EDGAR changes them). Each company is written and marked as it
    lands, so an interrupted run resumes where it stopped.
    """
    if not tickers:
        raise ValueError("no tickers given")
    report = EarningsFetchReport()
    calls0 = source.calls
    sessions = mapper or SessionMapper()
    tmap, unresolved = update_ticker_map(
        store, source, tickers, overrides, now=utc(now()), refresh=refresh, progress=progress
    )
    wanted = {t.upper() for t in tickers}
    report.tickers = len(wanted)
    report.unresolved = unresolved
    report.resolved = len(wanted) - len(unresolved)
    for cik in sorted(set(tmap[tmap["ticker"].isin(wanted)]["cik"])):
        last = store.manifest()["ciks"].get(cik, {}).get("fetched_at")
        if not refresh and last and utc(now()) - pd.Timestamp(last) < refresh_after:
            report.skipped_ciks += 1
            continue
        main = source.submissions(cik)
        if main is None:
            report.missing_ciks.append(cik)
            progress(f"CIK {cik}: not on EDGAR (404)")
            continue
        line = _fetch_company(
            store,
            source,
            cik,
            main,
            refresh=refresh,
            mapper=sessions,
            seen_at=lambda: utc(now()),
            report=report,
        )
        progress(line)
    report.calls = source.calls - calls0
    return report


# ---------------------------------------------------------------- coverage
def yearly_coverage(store: EarningsStore) -> pd.DataFrame:
    """Per acceptance year (ET): filings, companies, 8-K/A share, share with a known acceptance time."""
    df = store.filings()
    cols = ["year", "filings", "companies", "amendments", "time_known"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    df = df.assign(year=[a.tz_convert(ET).year for a in df["acceptance_at"]])
    g = df.groupby("year")
    out = pd.DataFrame(
        {
            "filings": g.size(),
            "companies": g["cik"].nunique(),
            "amendments": g["form"].apply(lambda s: int((s == "8-K/A").sum())),
            "time_known": g["acceptance_time_known"].sum().astype(int),
        }
    ).reset_index()
    return out[cols]


def ticker_coverage(store: EarningsStore, tickers: Sequence[str] | None = None) -> pd.DataFrame:
    """Per ticker (default: every mapped or unresolved ticker): filings, first and last acceptance.

    Tickers without filings (unresolved, or a company that files none, e.g. a foreign issuer filing
    6-K) get a 0 row, so gaps are visible.
    """
    tmap = store.tickers()
    manifest = store.manifest()
    names = (
        sorted(set(tmap["ticker"]) | set(manifest["unresolved"]))
        if tickers is None
        else sorted({t.upper() for t in tickers})
    )
    far = pd.Timestamp("2100-01-01", tz="UTC")
    rows = store.read(far, tickers=names) if names else pd.DataFrame(columns=["ticker"])
    out = []
    for t in names:
        g = rows[rows["ticker"] == t]
        ciks = ",".join(sorted(set(tmap[tmap["ticker"] == t]["cik"])))
        out.append(
            {
                "ticker": t,
                "cik": ciks,
                "filings": len(g),
                "first": g["acceptance_at"].min() if len(g) else pd.NaT,
                "last": g["acceptance_at"].max() if len(g) else pd.NaT,
            }
        )
    df = pd.DataFrame(out, columns=["ticker", "cik", "filings", "first", "last"])
    return df.sort_values(["filings", "ticker"], ascending=[False, True]).reset_index(drop=True)
