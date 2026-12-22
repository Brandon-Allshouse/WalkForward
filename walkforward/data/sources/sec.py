"""SEC EDGAR: company filing indexes (8-K Item 2.02 earnings filings) and ticker -> CIK lookup (§3.1).

Endpoints (all public, no key):

- `data.sec.gov/submissions/CIK##########.json`: a company's filing index. `filings.recent` holds the
  latest filings (at least a year, up to 1,000) as parallel arrays; `filings.files` lists older pages
  (`CIK##########-submissions-NNN.json`), each with the same arrays at the top level.
- `www.sec.gov/files/company_tickers.json`: every current ticker with its CIK. `www.sec.gov` refuses
  automated clients whose User-Agent has no contact e-mail (HTTP 403, probed 2026-12-20), so it is
  only used when `contact_email` is configured.
- `efts.sec.gov/LATEST/search-index?keysTyped=...`: EDGAR's company search box. Its hits carry the
  CIK and current tickers ("BERKSHIRE HATHAWAY INC (BRK-A, BRK-B)"); it answers a generic User-Agent,
  so it is the per-ticker fallback. Neither lookup knows delisted tickers: those come from
  `cik_overrides` in `configs/earnings.yaml`.

Fair access: SEC allows at most 10 requests per second per client and asks for a descriptive
User-Agent. `SecHttp` spaces requests evenly at the configured rate (default 5/s), retries 429/5xx
with backoff and turns 403 into a `SourceError` that says what to fix.

Timestamps: `acceptanceDateTime` in the submissions JSON is real UTC ("Z"): Apple's 16:30 ET
releases appear as 20:30Z in summer and 21:30Z in winter. EDGAR's other formats (the filing header's
`ACCEPTANCE-DATETIME` 20241031163025, or an ISO time without offset) are Eastern time and are
converted with DST rules (`parse_acceptance`). Filings before ~2001 carry a date only (midnight ET):
`acceptance_time_known` is False for them and availability is taken as the end of the filing date.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from walkforward.data.ratelimit import IntervalLimiter, RetryableError, with_retries
from walkforward.data.sources.base import SourceError

log = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")
SUBMISSIONS_URL = "https://data.sec.gov/submissions"
COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"

EARNINGS_FORMS = frozenset({"8-K", "8-K/A"})
ITEM_RESULTS = "2.02"  # "Results of Operations and Financial Condition" (from 2004-08-23)
LEGACY_ITEM_RESULTS = "12"  # the same disclosure under the pre-2004 numbering (from 2003-03-28)
ITEM_2_02_START = date(2004, 8, 23)  # SEC Release 33-8400: 8-K items renumbered, Item 12 -> 2.02

# Raw columns kept from a submissions page (parallel arrays in the JSON).
PAGE_FIELDS: dict[str, str] = {
    "accessionNumber": "accession",
    "form": "form",
    "filingDate": "filing_date",
    "reportDate": "report_date",
    "acceptanceDateTime": "acceptance",
    "items": "items",
}

_COMPACT_ET = re.compile(r"^\d{14}$")


def cik10(cik: int | str) -> str:
    """A CIK as EDGAR's 10-digit, zero-padded string."""
    value = int(str(cik).strip())
    if value <= 0:
        raise ValueError(f"invalid CIK {cik!r}")
    return f"{value:010d}"


def sec_ticker(ticker: str) -> str:
    """Our ticker in SEC's spelling: share classes use a dash (BRK.B -> BRK-B)."""
    return ticker.strip().upper().replace(".", "-").replace("/", "-")


def parse_acceptance(value: str) -> pd.Timestamp:
    """An EDGAR acceptance time as UTC.

    ISO with "Z" or an offset is taken as given. A 14-digit `YYYYMMDDHHMMSS` or an ISO time without an
    offset is Eastern time: converted with DST, an ambiguous fall-back hour taken as the later (standard
    time) reading and a nonexistent spring-forward time shifted forward, so a filing is never dated
    earlier than it can have been.
    """
    text = str(value).strip()
    if not text:
        raise ValueError("empty acceptance time")
    if _COMPACT_ET.match(text):
        naive = pd.Timestamp(
            int(text[:4]), int(text[4:6]), int(text[6:8]), int(text[8:10]), int(text[10:12]), int(text[12:14])
        )
    else:
        ts = pd.Timestamp(text)
        if ts.tzinfo is not None:
            return ts.tz_convert("UTC")
        naive = ts
    local = naive.tz_localize(ET, ambiguous=False, nonexistent="shift_forward")
    return local.tz_convert("UTC")


def is_earnings_filing(form: str, items: str, filing_date: date) -> str | None:
    """The item that makes this an earnings filing ("2.02", or "12" before 2004-08-23), else None."""
    if form not in EARNINGS_FORMS:
        return None
    parts = {p.strip() for p in str(items or "").split(",") if p.strip()}
    if ITEM_RESULTS in parts:
        return ITEM_RESULTS
    if LEGACY_ITEM_RESULTS in parts and filing_date < ITEM_2_02_START:
        return LEGACY_ITEM_RESULTS
    return None


def page_frame(page: dict[str, Any]) -> pd.DataFrame:
    """A submissions page's parallel arrays -> one row per filing (`PAGE_FIELDS` renamed)."""
    n = len(page.get("accessionNumber") or [])
    data: dict[str, list[Any]] = {}
    for key, col in PAGE_FIELDS.items():
        values = list(page.get(key) or [])
        if len(values) != n:
            if values:
                raise SourceError(f"malformed submissions page: {key} has {len(values)} values, not {n}")
            values = [""] * n
        data[col] = values
    return pd.DataFrame(data, columns=list(PAGE_FIELDS.values()))


def earnings_rows(page: dict[str, Any]) -> pd.DataFrame:
    """The 8-K / 8-K/A rows of a page that report results (Item 2.02, or Item 12 before 2004-08-23)."""
    df = page_frame(page)
    if df.empty:
        return df.assign(item_basis=pd.Series([], dtype=object))
    df = df[df["form"].isin(EARNINGS_FORMS)].copy()
    basis = [
        is_earnings_filing(f, i, date.fromisoformat(d))
        for f, i, d in zip(df["form"], df["items"], df["filing_date"], strict=True)
    ]
    df["item_basis"] = basis
    return df[df["item_basis"].notna()].reset_index(drop=True)


def page_dates(page: dict[str, Any]) -> tuple[str | None, str | None]:
    """First and last filing date (any form) on a page, as ISO strings."""
    dates = [d for d in (page.get("filingDate") or []) if d]
    return (min(dates), max(dates)) if dates else (None, None)


class SearchUnavailableError(SourceError):
    """EDGAR's company search kept failing for one query (transient: retried on the next run)."""


class SecHttp:
    """GET JSON from EDGAR: a descriptive User-Agent, evenly spaced requests, retries."""

    def __init__(
        self,
        user_agent: str,
        *,
        limiter: IntervalLimiter,
        retries: int = 5,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if not user_agent.strip():
            raise ValueError("SEC requires a descriptive User-Agent")
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )
        self._limiter = limiter
        self._retries = retries
        self._sleep = sleep
        self.calls = 0

    def close(self) -> None:
        self._client.close()

    def get_json(
        self, url: str, params: dict[str, Any] | None = None, *, require: str | None = None
    ) -> Any | None:
        """One GET, throttled and retried. Returns parsed JSON, or None for 404 (no such page).

        `require`: a key the JSON object must have; without it the answer counts as a transient failure
        (EDGAR's search sometimes answers HTTP 200 with a backend `errorType` body) and is retried.
        """

        def attempt() -> Any | None:
            self._limiter.acquire()
            self.calls += 1
            try:
                resp = self._client.get(url, params=params)
            except httpx.TransportError as exc:
                raise RetryableError(f"network error: {type(exc).__name__}") from exc
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("Retry-After")
                raise RetryableError(f"HTTP {resp.status_code}", float(retry_after) if retry_after else None)
            if resp.status_code == 404:
                return None
            if resp.status_code == 403:
                raise SourceError(
                    f"SEC refused {url} (HTTP 403): EDGAR blocks automated clients without a declared "
                    "User-Agent; set `contact_email` in configs/earnings.yaml to your own address"
                )
            if resp.status_code >= 400:
                raise SourceError(f"SEC HTTP {resp.status_code} for {url}: {resp.text[:200]}")
            data = resp.json()
            if require is not None and (not isinstance(data, dict) or require not in data):
                kind = data.get("errorType", "no " + require) if isinstance(data, dict) else "not an object"
                raise RetryableError(f"incomplete response from {url}: {kind}")
            return data

        kwargs: dict[str, Any] = {"retries": self._retries}
        if self._sleep is not None:
            kwargs["sleep"] = self._sleep
        return with_retries(attempt, **kwargs)


@dataclass(frozen=True)
class SearchEntity:
    """A company in a full-text search result, with the number of matching documents."""

    cik: str
    name: str
    count: int


def strip_tickers(name: str) -> str:
    """EDGAR's display name without its trailing "(TICKER, ...)" and "(CIK ...)" groups."""
    text = re.sub(r"\s*\(CIK \d+\)\s*$", "", name.strip())
    return re.sub(r"\s*\((?:[A-Z0-9.\-]+(?:,\s*)?)+\)\s*$", "", text).strip()


class SecEdgarSource:
    """Filing indexes and ticker lookups over `SecHttp`."""

    def __init__(self, http: SecHttp, *, bulk_tickers: bool) -> None:
        self.http = http
        self.bulk_tickers = bulk_tickers  # company_tickers.json needs a contact e-mail in the User-Agent

    @property
    def calls(self) -> int:
        return self.http.calls

    def submissions(self, cik: str) -> dict[str, Any] | None:
        """The company's main submissions JSON, or None if EDGAR has no such CIK."""
        result: dict[str, Any] | None = self.http.get_json(f"{SUBMISSIONS_URL}/CIK{cik10(cik)}.json")
        return result

    def submissions_page(self, name: str) -> dict[str, Any] | None:
        """An older submissions page by file name (from `filings.files`)."""
        if not re.fullmatch(r"CIK\d{10}-submissions-\d{3}\.json", name):
            raise SourceError(f"unexpected submissions page name {name!r}")
        result: dict[str, Any] | None = self.http.get_json(f"{SUBMISSIONS_URL}/{name}")
        return result

    def company_tickers(self) -> dict[str, tuple[str, str]]:
        """Every current ticker (SEC spelling) -> (CIK, company name), from company_tickers.json."""
        data = self.http.get_json(COMPANY_TICKERS_URL) or {}
        out: dict[str, tuple[str, str]] = {}
        for row in data.values():
            out.setdefault(sec_ticker(str(row["ticker"])), (cik10(row["cik_str"]), str(row.get("title", ""))))
        return out

    def search_ticker(self, ticker: str) -> tuple[str, str] | None:
        """(CIK, name) of the company currently listing exactly `ticker`, via EDGAR's company search."""
        want = sec_ticker(ticker)
        try:
            data = self.http.get_json(SEARCH_URL, {"keysTyped": want}, require="hits") or {}
        except RetryableError as exc:
            raise SearchUnavailableError(f"EDGAR company search failed for {want}: {exc}") from exc
        hits = (data.get("hits") or {}).get("hits") or []
        for hit in hits:
            src = hit.get("_source") or {}
            tickers = {sec_ticker(t) for t in str(src.get("tickers") or "").split(",") if t.strip()}
            if want in tickers:
                name = re.sub(r"\s*\([^)]*\)\s*$", "", str(src.get("entity") or "")).strip()
                return cik10(hit["_id"]), name
        return None

    def search_companies(self, text: str) -> list[tuple[str, str]]:
        """(CIK, name) of the companies EDGAR's search box suggests for `text` (delisted ones included)."""
        data = self._search({"keysTyped": text})
        return [
            (cik10(h["_id"]), strip_tickers(str((h.get("_source") or {}).get("entity") or "")))
            for h in (data.get("hits") or {}).get("hits") or []
        ]

    def full_text(self, query: str, *, forms: str, start: date, end: date) -> list[SearchEntity]:
        """Companies whose filings (documents and exhibits, 2001 on) match `query`, most matches first."""
        data = self._search(
            {
                "q": query,
                "forms": forms,
                "dateRange": "custom",
                "startdt": start.isoformat(),
                "enddt": end.isoformat(),
            }
        )
        buckets = ((data.get("aggregations") or {}).get("entity_filter") or {}).get("buckets") or []
        total: dict[str, SearchEntity] = {}
        for b in buckets:  # one company can appear under several spellings of its name
            key = str(b.get("key") or "")
            m = re.search(r"\(CIK (\d+)\)\s*$", key)
            if not m:
                continue
            cik = cik10(m[1])
            old = total.get(cik)
            count = int(b.get("doc_count") or 0) + (old.count if old else 0)
            total[cik] = SearchEntity(cik, old.name if old else strip_tickers(key), count)
        return sorted(total.values(), key=lambda e: (-e.count, e.cik))

    def _search(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.http.get_json(SEARCH_URL, params, require="hits") or {}
        except RetryableError as exc:
            raise SearchUnavailableError(f"EDGAR search failed for {params}: {exc}") from exc


def resolve_ciks(
    source: SecEdgarSource, tickers: Sequence[str], progress: Callable[[str], None] = lambda _: None
) -> dict[str, tuple[str, str, str]]:
    """Ticker -> (CIK, name, how) for the tickers EDGAR currently knows; unknown tickers are left out."""
    out: dict[str, tuple[str, str, str]] = {}
    todo = list(dict.fromkeys(t.upper() for t in tickers))
    if source.bulk_tickers and todo:
        try:
            bulk = source.company_tickers()
        except SourceError as exc:  # fall back to per-ticker search
            log.warning("company_tickers.json unavailable: %s", exc)
            bulk = {}
        for t in todo:
            hit = bulk.get(sec_ticker(t))
            if hit:
                out[t] = (hit[0], hit[1], "company_tickers")
    for t in todo:
        if t in out:
            continue
        try:
            found = source.search_ticker(t)
        except SearchUnavailableError as exc:  # transient: the ticker stays unresolved, looked up next run
            progress(f"{t}: {exc}")
            continue
        if found:
            out[t] = (found[0], found[1], "search")
        else:
            progress(f"{t}: not found on EDGAR (delisted or renamed? add it to cik_overrides)")
    return out
