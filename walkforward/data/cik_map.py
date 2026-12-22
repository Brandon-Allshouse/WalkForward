"""Ticker -> CIK for tickers EDGAR has forgotten: dated candidates, each confirmed by independent evidence.

Input is a plain list of listings (`load_listing`: ticker, first bar date, last bar date). EDGAR's own
lookups know only today's tickers, so candidates come from three free routes:

- `snapshot`: SEC's ticker file as archived over the years (`sources.sec_archive`);
- `fulltext`: the company whose own filings say "(NYSE: XYZ)" / "(NASDAQ: XYZ)" during the listing
  (EDGAR full-text search), accepted only if it dominates the matches;
- `name`: EDGAR's company search for the security's name in an exchange directory of the time.

A wrong CIK is worse than a missing one, so no route is trusted alone. A candidate is accepted when

1. its filing life fits: periodic reports or 8-Ks from the listing's start (or from where it took over the
   ticker) to its end, within `MapConfig` tolerances; and
2. at least `min_families` independent kinds of evidence agree. SEC's ticker lists (archived or current)
   count as one kind; the others are full text, the name, file names carrying the ticker (`plcm-8k_...htm`)
   and, for a delisted ticker, a Form 25 close to the last bar.

A ticker held by several companies gets several dated mappings. Two cases look alike and are told apart by
the successor's 8-K12B (the notice of a successor issuer): a holding-company reorganisation (`reorg`) and
plain reuse of a dead ticker (`reuse`). Bars carry a company's history under its older tickers when nobody
else held the newer one, so a company's mapping extends back as far as its own filings do.

Everything is decided from cached evidence, so a decision can be re-run offline and audited.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from pydantic import Field

from walkforward.config import StrictModel
from walkforward.data.sources.sec import SearchEntity, page_dates

DELISTING_FORMS = frozenset({"25", "25-NSE", "25/A", "25-NSE/A"})
SUCCESSOR_FORMS = frozenset({"8-K12B", "8-K12G3", "8-K12B/A", "8-K12G3/A"})
# Reports only an operating registrant files (not ownership forms, which outlive the company).
OPERATING_FORMS = frozenset(
    {"10-K", "10-K405", "10-KT", "10-Q", "10-QT", "8-K", "8-K12B", "8-K12G3", "20-F", "40-F", "6-K"}
)
DOMESTIC_FORMS = frozenset({"10-K", "10-Q", "8-K"})
FOREIGN_FORMS = frozenset({"20-F", "40-F", "6-K"})
FAMILIES: tuple[str, ...] = ("sec_list", "fulltext", "name", "docs", "form25")
IDENTITY_FAMILIES = frozenset({"sec_list", "name", "docs"})


class MapConfig(StrictModel):
    """How much evidence a mapping needs (`configs/earnings_broad.yaml`, `mapping`)."""

    min_families: int = Field(default=2, ge=1)
    start_gap_days: int = Field(default=150, ge=0)  # first report may come this long after the first bar
    end_gap_days: int = Field(default=200, ge=0)  # last report may come this long before the last bar
    form25_before_days: int = Field(default=30, ge=0)
    form25_after_days: int = Field(default=45, ge=0)
    recent_years: int = Field(default=3, ge=1)  # full text and file names: the listing's last N years
    fulltext_forms: str = "8-K,6-K,10-K"
    fulltext_min_count: int = Field(default=3, ge=1)
    fulltext_min_share: float = Field(default=0.5, gt=0, le=1)
    docs_min_count: int = Field(default=2, ge=1)
    succession_days: int = Field(default=200, ge=0)  # an 8-K12B this close to the change marks a reorg
    # Whose bars a reused ticker shows (`CikMapper._bar_owner`).
    archive_static_until: date = date(2019, 5, 31)  # the archived ticker file barely changed before this
    archive_static_days: int = Field(default=650, ge=0)  # so a change can be this much older than it shows
    archive_lag_days: int = Field(default=75, ge=0)  # the same, for later files
    twin_min_days: int = Field(default=20, ge=1)  # common days on which two tickers' closes must match
    twin_min_share: float = Field(default=0.95, gt=0, le=1)
    break_gap_days: int = Field(default=10, ge=1)  # a longer hole in the bars is a break
    break_min_volume: int = Field(default=1000, ge=0)  # bars below this are carried-forward prices
    break_price_ratio: float = Field(default=1.6, gt=1)  # as is an overnight move this large
    alive_within_days: int = Field(default=30, ge=0)  # a last bar this close to `today` is a live ticker


@dataclass(frozen=True)
class Listing:
    """One stretch of bars under a ticker. `uncertain_days`: how far the true dates may lie inside it."""

    ticker: str
    first: date
    last: date
    uncertain_days: int = 0


@dataclass(frozen=True)
class Rename:
    """`kept`'s bars from `start` to `end` traded as `dropped`, the security's earlier ticker."""

    dropped: str
    kept: str
    start: date
    end: date


def load_renames(path: Path) -> list[Rename]:
    """Read (dropped, kept, start, end), as the broad universe's `renames.parquet` has them."""
    df = (
        pd.read_parquet(path)
        if path.suffix == ".parquet"
        else pd.read_csv(path, dtype=str, keep_default_na=False)
    )
    missing = {"dropped", "kept", "start", "end"} - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)} (need dropped, kept, start, end)")
    return [
        Rename(str(d).strip().upper(), str(k).strip().upper(), _day(a), _day(b))
        for d, k, a, b in zip(df["dropped"], df["kept"], df["start"], df["end"], strict=True)
    ]


def segments(listing: Listing, renames: Iterable[Rename], min_days: int) -> list[Listing]:
    """The listing cut at its renames, oldest first, each part under the ticker it traded as at the time."""
    out: list[Listing] = []
    own = listing.first  # first day not covered yet
    mine = [r for r in renames if r.kept == listing.ticker and r.end >= listing.first]
    for r in sorted(mine, key=lambda r: r.start):
        a, b = max(r.start, own), min(r.end, listing.last)
        if b < a:
            continue
        if (a - own).days > min_days:
            out.append(Listing(listing.ticker, own, a - timedelta(days=1)))
        out.append(Listing(r.dropped, a, b))
        own = b + timedelta(days=1)
    if (listing.last - own).days > min_days or not out:
        out.append(replace(listing, first=own))
    return out


def load_listing(path: Path) -> list[Listing]:
    """Read (ticker, first, last[, uncertain_days]) from CSV or parquet; other columns are ignored."""
    df = (
        pd.read_parquet(path)
        if path.suffix == ".parquet"
        else pd.read_csv(path, dtype=str, keep_default_na=False)
    )
    missing = {"ticker", "first", "last"} - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)} (need ticker, first, last)")
    slack = df["uncertain_days"] if "uncertain_days" in df.columns else [0] * len(df)
    out = [
        Listing(str(t).strip().upper(), _day(a), _day(b), int(float(u or 0)))
        for t, a, b, u in zip(df["ticker"], df["first"], df["last"], slack, strict=True)
    ]
    out.sort(key=lambda x: (x.ticker, x.first))
    for prev, cur in zip([None, *out], out, strict=False):
        if cur.last < cur.first:
            raise ValueError(f"{cur.ticker}: last {cur.last} is before first {cur.first}")
        if prev is not None and prev.ticker == cur.ticker and cur.first <= prev.last:
            raise ValueError(f"{cur.ticker}: overlapping listings ({prev.last} and {cur.first})")
    return out


def _day(value: Any) -> date:
    day: date = pd.Timestamp(value).date()
    return day


_DAY = timedelta(days=1)


# ---------------------------------------------------------------- names
_SECURITY_TAIL = re.compile(
    r"\s+-\s.*$|\s*\(.*$|,?\s+\b(?:class [a-z]\b|series [a-z]\b|new\b|common|ordinary|american deposit[ao]ry"
    r"|deposit[ao]ry|shares? of|subordinate|voting|registered|capital stock|com\b).*$",
    re.IGNORECASE,
)
_STATE_TAIL = re.compile(r"\s*[/\\][a-z .]+[/\\]?\s*$", re.IGNORECASE)
_LEGAL_WORDS = frozenset(
    re.split(
        r"\s+",
        "inc incorporated corp corporation co company companies ltd limited plc llc lp nv sa ag se bv pte "
        "the and of de holding holdings",
    )
)
_LOOSE_WORDS = _LEGAL_WORDS | {"group", "trust", "international", "intl"}


def name_key(name: str, *, strict: bool = False) -> str:
    """A company or security name reduced to its distinctive words (`strict` keeps Group, Trust, ...).

    "Vitamin Shoppe, Inc Common Stock", "VITAMIN SHOPPE, INC." and "Vitamin Shoppe Inc /DE/" agree.
    """
    text = re.sub(r"^d/?b/?a\s+", "", name.strip(), flags=re.IGNORECASE)  # "DBA Sempra Common Stock"
    text = _STATE_TAIL.sub("", _SECURITY_TAIL.sub("", text))
    text = re.sub(r"\.(?=\w\b)|(?<=\b\w)\.", "", text.lower())  # N.V. -> nv, U.S. -> us
    words = re.sub(r"[^a-z0-9]+", " ", text.replace("'", "").replace("&", " ")).split()
    drop = _LEGAL_WORDS if strict else _LOOSE_WORDS
    kept = [w for w in words if w not in drop]
    return " ".join(kept or words)


def same_name(a: str, b: str) -> bool:
    """True if two names share their distinctive words, or one continues the other (two words at least)."""
    x, y = name_key(a), name_key(b)
    if not x or not y:
        return False
    if x.replace(" ", "") == y.replace(" ", ""):
        return True
    short, long = sorted((x.split(), y.split()), key=len)
    return len(short) >= 2 and long[: len(short)] == short


# ---------------------------------------------------------------- company profile
@dataclass(frozen=True)
class Profile:
    """What a company's EDGAR filing index says about it, reduced to what validation needs."""

    cik: str
    name: str
    former_names: tuple[str, ...]
    tickers: tuple[str, ...]  # current ones, our spelling
    first_operating: date | None  # first and last report of an operating registrant
    last_operating: date | None
    delistings: tuple[date, ...]  # Form 25
    successions: tuple[date, ...]  # 8-K12B / 8-K12G3
    docs: tuple[tuple[date, str], ...]  # primary document file names
    foreign: bool  # files 20-F / 40-F / 6-K and no 10-K, 10-Q or 8-K
    complete: bool  # False while older index pages are unread: `first_operating` is then an estimate

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *self.former_names)


def make_profile(cik: str, main: dict[str, Any], pages: Sequence[dict[str, Any]] | None = None) -> Profile:
    """Profile from the main submissions JSON and, if read, its older pages."""
    filings = main.get("filings") or {}
    older = filings.get("files") or []
    parts = [filings.get("recent") or {}, *(pages or [])]
    rows = [
        (date.fromisoformat(d), str(f), str(doc))
        for part in parts
        for d, f, doc in zip(
            part.get("filingDate") or [],
            part.get("form") or [],
            part.get("primaryDocument") or [""] * len(part.get("form") or []),
            strict=True,
        )
        if d
    ]
    operating = [d for d, f, _ in rows if f in OPERATING_FORMS]
    complete = not older or pages is not None
    first = min(operating, default=None)
    if not complete:
        starts = [f["filingFrom"] for f in older if f.get("filingFrom")] + [page_dates(parts[0])[0]]
        first = min((date.fromisoformat(s) for s in starts if s), default=first)
    forms = {f for _, f, _ in rows}
    return Profile(
        cik=cik,
        name=str(main.get("name") or ""),
        former_names=tuple(str(n.get("name") or "") for n in main.get("formerNames") or []),
        tickers=tuple(str(t).upper().replace("-", ".") for t in main.get("tickers") or []),
        first_operating=first,
        last_operating=max(operating, default=None),
        delistings=tuple(sorted({d for d, f, _ in rows if f in DELISTING_FORMS})),
        successions=tuple(sorted({d for d, f, _ in rows if f in SUCCESSOR_FORMS})),
        docs=tuple((d, doc.lower()) for d, _, doc in rows if doc),
        foreign=bool(forms & FOREIGN_FORMS) and not forms & DOMESTIC_FORMS,
        complete=complete,
    )


# ---------------------------------------------------------------- evidence
class Evidence(Protocol):
    """Where the mapper gets its evidence (cached by `earnings_broad.EvidenceCache`)."""

    def runs(self, ticker: str) -> list[tuple[str, date, date]]:
        """(cik, first seen, last seen) in SEC's archived ticker files, oldest first."""

    def security_name(self, ticker: str, on: date) -> str | None:
        """The security's name in an exchange directory near `on`."""

    def security_names(self, ticker: str) -> list[tuple[date, str]]:
        """Every (date first listed, name) the exchange directories gave the ticker, oldest first."""

    def tickers_of(self, cik: str) -> list[str]:
        """Every ticker SEC's archived files or its index gave the company."""

    def bars(self, ticker: str) -> pd.DataFrame | None:
        """Raw daily `close` and `volume` indexed by date, or None if the ticker isn't cached."""

    def full_text(self, ticker: str, start: date, end: date) -> list[SearchEntity]:
        """Companies whose filings in the window name the ticker with its exchange."""

    def companies_named(self, name: str) -> list[tuple[str, str]]:
        """(CIK, name) from EDGAR's company search."""

    def profile(self, cik: str, *, complete: bool = False) -> Profile | None:
        """The company's profile; `complete` reads its older index pages too."""


@dataclass(frozen=True)
class Candidate:
    """A company that may have held the ticker in a window, with the evidence for and against."""

    cik: str
    name: str
    routes: tuple[str, ...]  # what proposed it
    families: tuple[str, ...]  # what confirms it
    current: bool = False  # EDGAR lists the ticker for it today, and the listing is live
    problem: str = ""  # why it can't be the company; empty if its filing life fits

    @property
    def routes_text(self) -> str:
        return "+".join(self.routes)


@dataclass(frozen=True)
class Mapping:
    """`ticker` belonged to `cik` from `valid_from` to `valid_to` (None: unbounded)."""

    ticker: str
    cik: str
    name: str
    valid_from: date | None
    valid_to: date | None
    kind: str  # single, reorg (successor issuer), reuse (unrelated companies)
    routes: str
    families: str


@dataclass(frozen=True)
class Decision:
    """The outcome for one listing."""

    listing: Listing
    alive: bool
    status: str  # mapped, partial (the start or the end of the listing has no company), unresolved
    reason: str
    mappings: tuple[Mapping, ...] = ()
    candidates: tuple[Candidate, ...] = field(default=(), repr=False)


class CikMapper:
    """Decides the company (or companies) behind each listing from `Evidence`."""

    def __init__(self, evidence: Evidence, config: MapConfig, *, today: date) -> None:
        self.evidence = evidence
        self.config = config
        self.today = today

    def alive(self, listing: Listing) -> bool:
        return (self.today - listing.last).days <= self.config.alive_within_days

    def decide(self, listing: Listing) -> Decision:
        """The companies behind the listing, oldest first."""
        alive = self.alive(listing)
        mappings, reason, seen = self._holders(listing, listing, alive=alive)
        status = "unresolved" if not mappings else "partial" if reason else "mapped"
        return Decision(listing, alive, status, reason, tuple(reversed(mappings)), tuple(seen))

    def decide_renamed(self, listing: Listing, renames: Sequence[Rename]) -> Decision:
        """`decide`, mapping each stretch of the bars by the ticker it traded under at the time.

        TDAY's bars until 2025 are GCI's, and GCI passed from one Gannett to another in 2019: TDAY's own
        evidence shows neither. If the earlier ticker leads nowhere, the company after it counts only when
        SEC's files or the directories tie it to that ticker.
        """
        parts = segments(listing, renames, self.config.break_gap_days)
        if len(parts) == 1 and parts[0].ticker == listing.ticker:
            return self.decide(listing)
        mappings: list[Mapping] = []  # newest first
        reasons: list[str] = []
        seen: list[Candidate] = []
        until: date | None = None  # the day before the next stretch
        for part in reversed(parts):
            d = self.decide(part)
            seen += d.candidates
            found = list(reversed(d.mappings))
            if not found and mappings and self._traded_as(mappings[-1].cik, part):
                found = [replace(mappings[-1], valid_from=None, valid_to=None)]
            elif d.reason:
                reasons.append(f"as {part.ticker}: {d.reason}")
            if found and until is not None and found[0].valid_to in (None, part.last):
                found[0] = replace(found[0], valid_to=until)
            if found and part is not parts[0] and found[-1].valid_from is None:
                found[-1] = replace(found[-1], valid_from=part.first)
            for m in found:
                last = mappings[-1] if mappings else None
                if last and last.cik == m.cik and m.valid_to and last.valid_from == m.valid_to + _DAY:
                    mappings[-1] = replace(last, valid_from=m.valid_from)
                else:
                    mappings.append(replace(m, ticker=listing.ticker))
            until = part.first - _DAY
        status = "unresolved" if not mappings else "partial" if reasons else "mapped"
        return Decision(
            listing,
            self.alive(listing),
            status,
            "; ".join(reasons),
            tuple(reversed(mappings)),
            tuple(seen),
        )

    def _traded_as(self, cik: str, part: Listing) -> bool:
        """Do SEC's ticker files or the exchange directories tie the company to an earlier ticker?"""
        if part.ticker in self.evidence.tickers_of(cik):
            return True
        shown = self.evidence.security_name(part.ticker, part.last)
        return shown is not None and any(same_name(n, shown) for n in self._profile(cik).names)

    def _holders(
        self,
        listing: Listing,
        window: Listing,
        *,
        alive: bool,
        exclude: frozenset[str] = frozenset(),
        successor: Profile | None = None,
    ) -> tuple[list[Mapping], str, list[Candidate]]:
        """The companies in `window`, newest first, and what is missing ("" if nothing).

        Finds the company at the window's end, then repeats for the time before it. `successor` is the
        company that took over after the window by an 8-K12B.
        """
        best, reason, seen = self._best(window, alive=alive, exclude=exclude)
        if best is None and successor is not None:
            best = self._namesake(successor, seen, window)
        if best is None:
            found = self._earlier_holder(window, exclude)
            if found is None:
                return [], reason, seen
            # Before a known company, a hole can be time without bars; at the listing's end it can't.
            hole = "" if exclude else f"no company after {found[1]}: {reason}"
            window = replace(window, last=found[1], uncertain_days=self.config.form25_after_days)
            rest, why, more = self._before(listing, window, found[0], exclude)
            return rest, "; ".join(x for x in (why, hole) if x), [*seen, *more]
        rest, why, more = self._before(listing, window, best, exclude)
        if alive and rest:  # a live ticker's company has no end date
            rest[0] = replace(rest[0], valid_to=None)
        return rest, why, [*seen, *more]

    def _before(
        self, listing: Listing, window: Listing, holder: Candidate, exclude: frozenset[str]
    ) -> tuple[list[Mapping], str, list[Candidate]]:
        """`holder`'s mapping up to the window's end, then the companies before it."""
        mine = Mapping(
            ticker=listing.ticker,
            cik=holder.cik,
            name=holder.name,
            valid_from=None,
            valid_to=window.last,
            kind="single",
            routes=holder.routes_text,
            families="+".join(holder.families),
        )
        exclude = exclude | {holder.cik}
        full_start = listing.first + timedelta(days=self.config.start_gap_days + listing.uncertain_days)
        began = self._profile(holder.cik).first_operating or window.last
        earlier = self._earlier_holder(window, exclude)
        if earlier is None and began > full_start:  # maybe only an estimate from unread index pages
            began = self._profile(holder.cik, complete=True).first_operating or window.last
        if earlier is None and began <= full_start:
            other = self._other_name(window, holder)
            if other is None:
                return [mine], "", []
            name, start = other
            return [replace(mine, valid_from=start)], f"no company before {start}: bars of {name!r}", []
        ended = earlier[1] if earlier is not None else None
        cut = began if ended is None or began > ended else ended + timedelta(days=1)
        change = self._succession(holder, cut, window)
        cut = change or cut
        until = ended if ended is not None and change is None else cut - timedelta(days=1)
        if earlier is not None and change is None and began <= until:
            owner = self._bar_owner(listing.ticker, holder, earlier)
            took = self._took_ticker(earlier[0], holder, cut, listing)
            if owner is None and began > full_start:
                # A spin-off or new parent that reported before it traded: older bars can't be its own.
                owner = began - timedelta(days=1), took
            if owner is None:  # two long-standing companies: the bars before the change can be either's
                cut = took
                why = (
                    f"no company before {cut}: bars may be {earlier[0].cik} {earlier[0].name} or {holder.cik}"
                )
                return [replace(mine, valid_from=cut)], why, []
            if isinstance(owner, str):  # its own history under an older ticker
                return self._before(listing, window, holder, exclude | {earlier[0].cik})
            until, cut = owner
        slack = self.config.form25_after_days if until == ended else 0
        rest, reason, seen = self._holders(
            listing,
            replace(window, last=until, uncertain_days=slack),
            alive=False,
            exclude=exclude,
            successor=self._profile(holder.cik) if change else None,
        )
        if not rest:
            kind = "reorg" if change else "single"
            return [replace(mine, valid_from=cut, kind=kind)], f"no company before {cut}: {reason}", seen
        kind = "reorg" if change or same_name(rest[0].name, holder.name) else "reuse"
        rest[0] = replace(rest[0], kind=kind if rest[0].kind == "single" else rest[0].kind)
        return [replace(mine, valid_from=cut, kind=kind), *rest], reason, seen

    def _bar_owner(
        self, ticker: str, after: Candidate, earlier: tuple[Candidate, date, bool]
    ) -> str | tuple[date, date] | None:
        """Whose bars the ticker shows before it changed hands, when both companies were filing then.

        Bar vendors differ per ticker: a company that takes over a used ticker may bring its own history
        (AXON shows AAXN's bars, not Axovant's) or follow the earlier company's (BBBY). Returns `after`'s CIK
        if its older ticker has the same closes; the earlier company's last bar and the new one's first if
        the bars break off around the change; None if they don't say.
        """
        cfg = self.config
        bars = self.evidence.bars(ticker)
        if bars is None:
            return None
        _, ended, dated = earlier
        year = bars[(bars.index > ended - timedelta(days=365)) & (bars.index <= ended)]
        for other in self.evidence.tickers_of(after.cik):
            twin = self.evidence.bars(other) if other != ticker else None
            if twin is None:
                continue
            common = year.join(twin["close"].rename("twin"), how="inner")
            same = (common["close"] - common["twin"]).abs() < 1e-6
            if len(common) >= cfg.twin_min_days and same.mean() >= cfg.twin_min_share:
                return after.cik
        lag = cfg.form25_after_days
        if not dated:
            lag = cfg.archive_static_days if ended <= cfg.archive_static_until else cfg.archive_lag_days
        near = bars[
            (bars.index >= ended - timedelta(days=lag))
            & (bars.index <= ended + timedelta(days=cfg.form25_after_days))
        ]
        return bar_break(near, bars, cfg)

    def _other_name(self, window: Listing, holder: Candidate) -> tuple[str, date] | None:
        """A company the directories named before `holder`, if the bars break between the two names.

        LLL was L3 Technologies until 2019 and KBS Fashion from 2020; no other evidence led to L3. Without
        a break the name is a fund's that had the ticker while the bars show `holder`'s own history (META),
        or just a different spelling.
        """
        bars = self.evidence.bars(window.ticker)
        if bars is None:
            return None
        names = self._profile(holder.cik).names
        firsts = {name_key(n).split(" ")[0] for n in names}  # "Polished" is Polished.com misspelled
        found, other = None, None
        for day, name in [*self.evidence.security_names(window.ticker), (window.last, None)]:
            known = (
                name is None
                or name_key(name).split(" ")[0] in firsts
                or any(same_name(n, name) for n in names)
            )
            if other is not None and known:
                near = bars[(bars.index >= other[0]) & (bars.index <= day)]
                broken = bar_break(near, bars, self.config)
                if broken and broken[1] <= window.last:
                    found = other[1], broken[1]
                other = None
            elif other is None and name is not None and not known and window.first <= day <= window.last:
                other = day, name
        return found

    def _took_ticker(self, before: Candidate, after: Candidate, fallback: date, listing: Listing) -> date:
        """When the exchange directories first gave the ticker the new company's name."""
        old, new = self._profile(before.cik).names, self._profile(after.cik).names
        for day, name in self.evidence.security_names(listing.ticker):
            is_new = any(same_name(n, name) for n in new) and not any(same_name(n, name) for n in old)
            if is_new and listing.first < day <= listing.last:
                return day
        return fallback

    # the company at the end of a window ------------------------------------
    def _best(
        self, window: Listing, *, alive: bool, exclude: frozenset[str] = frozenset()
    ) -> tuple[Candidate | None, str, list[Candidate]]:
        proposed: dict[str, list[str]] = {}

        def propose(cik: str, route: str) -> None:
            if cik not in exclude and route not in proposed.setdefault(cik, []):
                proposed[cik].append(route)

        for cik, _, _ in self.evidence.runs(window.ticker):
            propose(cik, "snapshot")
        dominant = self._dominant(window)
        if dominant is not None:
            propose(dominant, "fulltext")
        name = self.evidence.security_name(window.ticker, window.last)
        checked = [self._check(c, r, window, name, dominant, alive) for c, r in proposed.items()]
        if name and not any(self._accepted(c) for c in checked):
            for cik, found in self.evidence.companies_named(name_key(name)):
                if same_name(found, name):
                    propose(cik, "name")
            checked = [self._check(c, r, window, name, dominant, alive) for c, r in proposed.items()]
        good = [c for c in checked if self._accepted(c)]
        if not good:
            return None, self._why_not(checked, name), checked
        held = [c for c in checked if c.current and not c.problem]
        if held and not any(c.current for c in good):  # the live holder, but nothing else confirms it
            return None, self._why_not(held, name), checked
        since = {cik: first for cik, first, _ in self.evidence.runs(window.ticker) if first <= window.last}
        rank = {c.cik: (c.current, len(c.families), since.get(c.cik, date.min)) for c in good}
        good.sort(key=lambda c: rank[c.cik], reverse=True)
        if len(good) > 1 and rank[good[0].cik] == rank[good[1].cik]:
            return None, f"ambiguous: {good[0].cik} and {good[1].cik} fit equally", checked
        return good[0], "", checked

    def _accepted(self, c: Candidate) -> bool:
        """Enough evidence, and some of it about who the company is.

        Full text and a Form 25 alone also fit a merger partner: its press releases name the other
        company's ticker, and both can be delisted on the same day.
        """
        enough = len(c.families) >= self.config.min_families
        return not c.problem and enough and bool(IDENTITY_FAMILIES & set(c.families))

    def _recent(self, window: Listing) -> date:
        """The start of the window's last years: a company that lost the ticker earlier shouldn't score."""
        return max(window.first, window.last - timedelta(days=365 * self.config.recent_years))

    def _dominant(self, window: Listing) -> str | None:
        """The company whose filings carry the ticker most often, if it clearly leads."""
        found = self.evidence.full_text(window.ticker, self._recent(window), window.last)
        total = sum(e.count for e in found)
        if not found or found[0].count < self.config.fulltext_min_count:
            return None
        return found[0].cik if found[0].count / total >= self.config.fulltext_min_share else None

    def _check(
        self,
        cik: str,
        routes: Sequence[str],
        window: Listing,
        name: str | None,
        dominant: str | None,
        alive: bool,
    ) -> Candidate:
        p = self.evidence.profile(cik)
        if p is None:
            return Candidate(cik, "", tuple(routes), (), problem="not on EDGAR")
        cfg = self.config
        families = []
        current = alive and window.ticker in p.tickers
        if "snapshot" in routes or current:
            families.append("sec_list")
        if dominant == cik:
            families.append("fulltext")
        if name and any(same_name(n, name) for n in p.names):
            families.append("name")
        if docs_with_ticker(p, window.ticker, self._recent(window), window.last) >= cfg.docs_min_count:
            families.append("docs")
        earliest = window.last - timedelta(days=cfg.form25_before_days + window.uncertain_days)
        latest = window.last + timedelta(days=cfg.form25_after_days)
        if not alive and any(earliest <= d <= latest for d in p.delistings):
            families.append("form25")
        problem = ""
        slack = timedelta(days=cfg.end_gap_days + window.uncertain_days)
        if p.first_operating is None or p.last_operating is None:
            problem = "files no operating reports"
        elif p.last_operating < window.last - slack:
            problem = f"last report {p.last_operating}, bars to {window.last}"
        elif p.first_operating > window.last:
            problem = f"first report {p.first_operating}, bars end {window.last}"
        return Candidate(cik, p.name, tuple(routes), tuple(families), current, problem)

    @staticmethod
    def _why_not(checked: Iterable[Candidate], name: str | None) -> str:
        fits = [c for c in checked if not c.problem]
        if fits:
            top = max(fits, key=lambda c: (c.current, len(c.families)))
            return f"unconfirmed: {top.cik} {top.name} ({'+'.join(top.families) or 'no evidence'})"
        wrong = [c for c in checked if c.problem]
        if wrong:
            return f"filing life does not fit: {wrong[0].cik} {wrong[0].name}: {wrong[0].problem}"
        return "no candidate" if name else "no candidate, no security name"

    # other holders of the same ticker ---------------------------------------
    def _earlier_holder(
        self, listing: Listing, exclude: frozenset[str]
    ) -> tuple[Candidate, date, bool] | None:
        """Another company confirmed under the ticker during the listing, when it stopped, and if a
        Form 25 says so.

        SEC's archived file can carry a stale ticker, so the earlier company needs evidence dated inside
        its own stretch: file names or full text with the ticker, or a Form 25 at its end.
        """
        for cik, first_seen, last_seen in reversed(self.evidence.runs(listing.ticker)):
            if cik in exclude or first_seen >= listing.last or last_seen <= listing.first:
                continue
            p = self.evidence.profile(cik)
            if p is None or p.last_operating is None:
                continue
            gone = [
                d
                for d in p.delistings
                if listing.first < d < listing.last and not self._still_used(p, listing.ticker, d, last_seen)
            ]
            end = min([*gone[-1:], last_seen, p.last_operating, listing.last])
            if end <= listing.first:
                continue
            window = Listing(listing.ticker, listing.first, end, self.config.form25_after_days)
            name = self.evidence.security_name(listing.ticker, end)
            c = self._check(cik, ["snapshot"], window, name, self._dominant(window), alive=False)
            if self._accepted(c) and {"docs", "fulltext", "form25"} & set(c.families):
                return c, end, end in gone
        return None

    def _still_used(self, p: Profile, ticker: str, delisted: date, last_seen: date) -> bool:
        """A Form 25 can be for a bond or a move to another exchange: then filings keep the ticker."""
        after = delisted + timedelta(days=self.config.form25_after_days)
        return docs_with_ticker(p, ticker, after, last_seen) >= self.config.docs_min_count

    def _succession(self, successor: Candidate, near: date, listing: Listing) -> date | None:
        """The successor's 8-K12B closest to `near`, inside the listing and `succession_days` of it."""
        full = self._profile(successor.cik, complete=True)
        reach = self.config.succession_days
        inside = [
            d for d in full.successions if listing.first < d <= listing.last and abs((d - near).days) <= reach
        ]
        return min(inside, key=lambda d: abs((d - near).days), default=None)

    def _namesake(self, successor: Profile, seen: list[Candidate], window: Listing) -> Candidate | None:
        """After an 8-K12B, a company with one of the successor's names that filed until then."""
        checked = {c.cik for c in seen} | {successor.cik}
        for name in dict.fromkeys(successor.names):
            for cik, found in self.evidence.companies_named(name_key(name)):
                # The name is all there is here: Carolina Trust Bank is not Carolina Bank.
                same = name_key(found, strict=True) == name_key(name, strict=True)
                if cik not in checked and same:
                    checked.add(cik)
                    seen.append(self._check(cik, ["name"], window, name, None, False))
        fits = [c for c in seen if not c.problem and "name" in c.families]
        return fits[0] if len(fits) == 1 else None

    def _profile(self, cik: str, *, complete: bool = False) -> Profile:
        p = self.evidence.profile(cik, complete=complete)
        if p is None:  # only asked for candidates that were just checked
            raise LookupError(f"no profile for CIK {cik}")
        return p


# Filing agents' own file prefixes ("tm2012345d1_8k.htm", "dp12345_8k.htm"): not the company's ticker.
_AGENT_PREFIXES = frozenset(
    {"form", "exh", "edgar", "main", "body", "doc", "file", "primary", "brhc", "mainbody"}
)


def bar_break(near: pd.DataFrame, bars: pd.DataFrame, config: MapConfig) -> tuple[date, date] | None:
    """(last bar before, first bar after) the first break in `near`: a gap, dead volume or a price jump."""
    live = bars[bars["volume"] >= config.break_min_volume]
    days = list(live.index)
    closes = list(live["close"])
    for i in range(1, len(days)):
        if not (len(near) and near.index[0] <= days[i - 1] <= near.index[-1]):
            continue
        ratio = closes[i] / closes[i - 1] if closes[i - 1] > 0 else float("inf")
        jump = max(ratio, 1 / ratio if ratio > 0 else float("inf")) >= config.break_price_ratio
        if jump or (days[i] - days[i - 1]).days > config.break_gap_days:
            return days[i - 1], days[i]
    return None


def docs_with_ticker(p: Profile, ticker: str, start: date, end: date) -> int:
    """Primary documents filed in the window whose file name starts with the ticker (`aapl-20240928.htm`).

    One- and two-letter tickers collide with filing agents' prefixes ("d612181d8k.htm", "ea1234.htm"), so
    they need the full `<ticker>-<date>` or `<ticker>-8k` form.
    """
    stem = re.sub(r"[^a-z0-9]", "", ticker.lower())
    if stem in _AGENT_PREFIXES:
        return 0
    tail = r"(?![a-z])" if len(stem) > 2 else r"[-_](?:20\d{6}|8k|10k|10q)"
    pattern = re.compile(re.escape(stem) + tail)
    return sum(1 for d, doc in p.docs if start <= d <= end and pattern.match(doc))


def agreement(
    decisions: Iterable[Decision], proposals: Callable[[Decision], str | None], route_family: str
) -> tuple[int, int, int]:
    """(proposed, judged, right) for one route against mappings confirmed without it.

    A decision judges the route only if `route_family` isn't needed: its accepted company still has two
    other families of evidence.
    """
    proposed = judged = right = 0
    for d in decisions:
        cik = proposals(d)
        if cik is None:
            continue
        proposed += 1
        if not d.mappings:
            continue
        last = d.mappings[-1]
        if len(set(last.families.split("+")) - {route_family}) >= 2:
            judged += 1
            right += cik == last.cik
    return proposed, judged, right
