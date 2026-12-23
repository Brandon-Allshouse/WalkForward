"""Do SPAC shares reach their trust value before the right to redeem ends?
(journal 2026-12-23-spac-trust-value)

Run with the main checkout as the working directory (it holds `data/` and `experiments/`):

    python <this script> check      # made-up data with hand-computed answers; no files of ours, no network
    python <this script> collect    # SEC filings only, no price; resumable; stops at the clock time given
    python <this script> sample     # 20 random events with the sentences they were read from
    python <this script> coverage   # builds the event list and prints the table for the entry
    python <this script> quotes     # after the commit: quotes of the events; stores them, prints only counts
    python <this script> study      # once: gaps, trades, verdict; three trials and one run in the registry
    python <this script> register   # only if the registry was locked during `study`
    python <this script> report     # prints the stored result

Order: commit, collect, sample, coverage, put the table into the entry, commit, quotes, study.
No orders. The rules are the constants below, part of the pre-registration.
"""

import gzip
import hashlib
import html
import importlib.util
import json
import math
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

import httpx
import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import AlpacaHttp
from walkforward.data.sources.base import SourceError
from walkforward.research.registry import Registry, new_run_id
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

ENTRY = "2026-12-23-spac-trust-value"
OWN = Path("data/spac_trust")
BILLS = Path("data/reference/bill_rates.parquet")
START, END = date(2016, 2, 1), date(2026, 6, 22)  # last session on which an event is sold
AGENT = "research-client/0.1 (automated EDGAR client)"
SEC_PER_SECOND, SEC_THREADS, SEC_BYTES = 4, 3, 3_000_000  # the letter at the start holds what we need
QUOTES = "https://data.alpaca.markets/v2/stocks/quotes"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
SEARCH = "https://efts.sec.gov/LATEST/search-index"
QUERIES = {
    "vote": ('"trust account" "public shares" redeem "two business days"', "DEF 14A,DEFM14A,424B3"),
    "end1": ('"trust account" "public shares" "will redeem"', "8-K"),
    "end2": ('"trust account" "public shares" "redeem all"', "8-K"),
    "end3": ('"trust account" "public shares" "last day of trading"', "8-K"),
    "end4": ('"trust account" "public shares" "deemed cancelled"', "8-K"),
}
VALUE = (9.9, 15.0)  # dollars a share: other numbers aren't trust values
AHEAD = {"vote": 90, "end": 60}  # calendar days from the filing to the last day, at most
FALL = 0.99  # trust money a share doesn't shrink: a value further below an earlier one is misread
OLD_VALUE = 60  # calendar days: an older statement of the trust value isn't used
SAME_VOTE = 30  # calendar days: a second deadline that close to the first is the same vote, moved
KEEP = 0.79  # part of the bill rate that reaches the holders (21% corporate tax)
HOLD = 5  # sessions
MIN_GAP = 0.005  # buy at this distance below the known trust value or more
MAX_MEDIAN = 0.003  # the stop line for the sale
MAX_NEVER = 0.20  # share of events without any quote: above it the study is unusable
SANE = (0.5, 3.0)  # middle price over trust value: outside, the symbol belongs to something else
WORST = -0.10  # return of a trade that can't be sold, or the worst one seen if that is lower
MIN_T, MIN_TRADES = 2.5, 100
CALLS_PER_MINUTE = 50
MAIN = "spac_trust_value"

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
MARKET = re.compile(
    r"(?i)closing (?:sale |bid )?prices?|last (?:reported )?sales? price|market price|trading price"
    r"|\bclosed at\b|\bclosing (?:trad|quot)\w+"
)
DATE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})\s*,\s*(20\d\d)")


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- reading a filing
def plain(raw: str) -> str:
    """Text without tags. Every sentence with a market price is taken out, so none is ever stored."""
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", raw)))
    text = re.sub(r"\b([ap])\.\s?m\.", r"\1m", text)
    return without_prices(text)


def without_prices(text: str) -> str:
    kept, end = [], 0
    for m in MARKET.finditer(text):
        left = max(text.rfind(". ", end, m.start()) + 1, m.start() - 300, end)
        stop = text.find(". ", m.end(), m.end() + 300)
        kept += [text[end:left], " [price] "]
        end = max(end, stop if stop > 0 else min(m.end() + 300, len(text)))
    return "".join([*kept, text[end:]])


def day_of(m: re.Match[str]) -> date | None:
    try:
        return pd.Timestamp(f"{m[1]} {m[2]}, {m[3]}").date()
    except ValueError:
        return None


def value_date(words: str, filed: date) -> date | None:
    """The day a stated trust value belongs to: the one it names, else the filing's. None if it is a
    forecast for the meeting or the payout, which already holds the interest until then."""
    if re.search(r"(?i)at the time of|will be (?:approximately|redeemed)", words):
        return None
    named = [day_of(m) for m in DATE.finditer(words)]
    fine = [d for d in named if d and 0 <= (filed - d).days <= 200]
    return fine[-1] if fine else filed


def most_common(found: list[Any]) -> Any:
    """The value named most often; between equals, the one named first."""
    return Counter(found).most_common(1)[0][0] if found else None


def trust_value(text: str) -> tuple[float | None, str]:
    """Trust money per share as the company states it, and the words around it."""
    text = re.sub(r"(?i)\bper\s?-\s?share", "per-share", text)
    found: list[float] = []
    now: list[float] = []  # "in comparison to the current redemption amount of ..."
    now_words: dict[float, str] = {}
    words: dict[float, str] = {}
    for m in re.finditer(r"(?<![A-Z])\$\s?(\d{1,2}\.\d{1,4})(?![\d,])", text):
        value = float(m[1])
        before, after = text[max(0, m.start() - 260) : m.start()], text[m.end() : m.end() + 60]
        if not VALUE[0] <= value <= VALUE[1] or not re.search(
            r"(?i)per[- ](?:\w+ ){0,5}(?:share|unit)", before + after[:40]
        ):
            continue
        near = before[-90:]
        if re.search(r"(?i)current (?:redemption|conversion) (?:price|amount) of (?:approximately )?$", near):
            now.append(value)
            now_words.setdefault(value, text[max(0, m.start() - 60) : m.end() + 180])
        # what a later meeting or the end would pay after further payments, and what earlier holders were paid
        if re.search(
            r"(?i)subsequent liquidation|if [^.]{0,80}extension [^.]{0,40}(?:approved|completed)", before
        ):
            continue
        if re.search(
            r"(?i)redeemed (?:an aggregate of )?[\d,]{6,}|exercised their|were redeemed|was redeemed", before
        ):
            continue
        if re.search(r"(?i)less than|below|exercise price|at least|equals? or|exceed|purchase price", near):
            continue
        if re.search(
            r"(?i)approximately|estimated|anticipated|expected|would (?:have )?be|purposes", near
        ) and re.search(
            r"(?i)trust account|(?:redemption|conversion|liquidation) (?:price|amount)|per-share price",
            before,
        ):
            found.append(value)
            words.setdefault(value, text[max(0, m.start() - 260) : m.end() + 180])
    if now:
        best = most_common(now)
        return best, now_words[best]
    # $10.00 is also the price of every offering: it counts only where nothing else is named
    best = most_common([v for v in found if v != 10.0]) or most_common(found)
    return best, words.get(best, "")


TOKEN = re.compile(r"(?<![A-Za-z0-9.])([A-Z]{2,5})(?:[.\\/ -]?(U|UN|WS|W|WT|R|RT))?(?![A-Za-z0-9])")


def cover_symbol(text: str) -> str | None:
    """The share in the table of listed securities on the first page of a report (since 2019)."""
    table = re.search(r"Trading [Ss]ymbol", text)
    if not table:
        return None
    part = re.split(r"Indicate|Check whether|Item \d", text[table.end() : table.end() + 2000])[0]
    exchange = r"(?:The |the )?(?:N[Yy]|N[Aa][Ss]|New York|Cboe|OTC)"
    end = 0
    for m in re.finditer(rf"(?<![A-Za-z.])([A-Z]{{2,5}})((?:[./ -]?[A-Z]{{1,3}})?) (?={exchange})", part):
        what = re.sub(r"(?i)stock (?:market|exchange)", "", part[end : m.start()])
        first = re.search(r"(?i)\b(units?|warrants?|rights?|shares?|stock)\b", what)
        end = m.end()
        if first and first[1].lower().startswith(("share", "stock")) and not m[2]:
            return m[1]
    return None


def share_symbol(text: str) -> str | None:
    """The SPAC's share: from the first page, or the symbol that also exists with the ending of a unit.
    "OTC" if it left the exchange.

    A target or the merged company has no units, so its symbol isn't taken by mistake.
    """
    cover = cover_symbol(text)
    if cover:
        return cover
    seen = Counter(m[0] for m in TOKEN.finditer(text))
    found: Counter[str] = Counter()
    for unit, n in seen.items():
        m = re.fullmatch(r"([A-Z]{3,4})(?:U|[./ -]UN?)", unit)
        if not m or n + seen[m[1]] < 2 or not seen[m[1]]:
            continue
        others = [
            m[1] + mark + end for mark in ("", ".", "/", "-", " ") for end in ("W", "WS", "R", "RT", "WT")
        ]
        if any(o in seen for o in others):
            found[m[1]] = n + seen[m[1]]
    if found:
        return found.most_common(1)[0][0]
    own = re.search(r"\b[Oo]ur [^.]{0,80}(?:shares|stock)[^.]{0,80}under the symbol “([A-Z]{2,5})[”,.]", text)
    if own:
        return own[1]
    foreign = {t[:3] for t in seen if re.fullmatch(r"[A-Z]{3}[UW]F", t)}
    return "OTC" if any(f + "UF" in seen and f + "WF" in seen for f in foreign) else None


def read_vote(text: str, filed: date, back: Callable[[date, int], date]) -> dict[str, Any]:
    """The end of the redemption right in a proxy statement, never a date from the merger contract.

    `stated`: a date said to be the end for delivering or redeeming shares; `meeting`: the meeting's date.
    The end counts if both agree within a session, if the filing says two business days before a known
    meeting without naming the date, or if it is named together with "business days".
    """
    stated: list[date] = []
    meeting: list[date] = []
    words: dict[date, str] = {}
    for m in DATE.finditer(text):
        d = day_of(m)
        if d is None or not 0 < (d - filed).days <= AHEAD["vote"]:
            continue
        before, after = text[max(0, m.start() - 260) : m.start()], text[m.end() : m.end() + 90]
        near = before[-130:] + "|" + after
        ask = re.search(r"(?i)redeem|redemption|tender|deliver|convert", before)
        if (
            ask
            and re.search(r"5:00|business days (?:prior|before)", near)
            and not re.search(
                r"(?i)reserve|attend|request|proxy card|record date|outside date|terminat|warrant holders",
                near,
            )
        ):
            stated.append(d)
            words.setdefault(d, text[max(0, m.start() - 260) : m.end() + 90])
        if re.search(r"(?i)(?:to|will) be held|meeting (?:is |of [^.]{0,80})?(?:on|at)\b", before[-170:]):
            meeting.append(d)
    end, meet = most_common(stated), most_common(meeting)
    rule = re.search(
        r"(?i)(?:tender|deliver|redeem|redemption|convert)[^.]{0,300}"
        r"two (?:\(2\) )?business days (?:prior to|before)",
        text,
    )
    derived = back(meet, 2) if meet else None
    how = "none"
    if end and meet and derived and end >= meet:  # the right never ends on the day of the vote or later
        end, how = (derived, "derived") if rule else (None, "unclear")
    elif end and derived and abs((derived - end).days) > 4:
        end, how = None, "unclear"
    elif end and derived:
        how = "both"
    elif end:
        how = "stated"
    elif derived and rule and derived > filed:
        end, how = derived, "derived"
    return {"end": end, "meeting": meet, "how": how, "words": words.get(end, "") or (rule[0] if rule else "")}


def read_notice(text: str, filed: date, back: Callable[[date, int], date]) -> dict[str, Any]:
    """The last trading session of a SPAC that pays out its trust without a merger."""
    out: dict[str, Any] = {"end": None, "meeting": None, "how": "none", "words": ""}
    if not re.search(r"(?i)redeem|redemption", text) or not re.search(
        r"(?i)dissol|liquidat|wind(?:ing)? up", text
    ):
        return out
    last: list[date] = []
    paid: list[date] = []
    words: dict[date, str] = {}
    for m in DATE.finditer(text):
        d = day_of(m)
        if d is None or not 0 <= (d - filed).days <= AHEAD["end"]:
            continue
        before = text[max(0, m.start() - 230) : m.start()]
        near = before[-130:]
        here = None
        if re.search(r"(?i)last day of trading|last trading day|last day on which", near):
            here = d
        elif re.search(r"(?i)cease trading|suspend|delist|no longer trade", near):
            here = back(d, 1) if re.search(r"(?i)open|prior to|before|suspend|beginning", near[-90:]) else d
        elif re.search(r"(?i)cancell?ed|redemption date|redeem", before) and re.search(
            r"(?i)\bon\b|as of|by|about|effective", near[-60:]
        ):
            paid.append(d)
            words.setdefault(back(d, 1), text[max(0, m.start() - 230) : m.end() + 40])
        if here:
            last.append(here)
            words.setdefault(here, text[max(0, m.start() - 230) : m.end() + 40])
    if last:
        end, how = most_common(last), "trading"
    elif paid:
        end, how = back(most_common(paid), 1), "payment"
    else:
        return out
    return {**out, "end": end, "how": how, "words": words.get(end, "")}


# ---------------------------------------------------------------- SEC
class OutOfTimeError(Exception):
    pass


class Sec:
    """GET from EDGAR with a generic name, at most four requests a second over all threads."""

    def __init__(self, until: pd.Timestamp) -> None:
        self.client = httpx.Client(headers={"User-Agent": AGENT}, timeout=60, follow_redirects=True)
        self.limiter, self.lock, self.until = IntervalLimiter(SEC_PER_SECOND), threading.Lock(), until

    def wait(self) -> None:
        if pd.Timestamp.now(tz=NY) >= self.until:
            raise OutOfTimeError
        with self.lock:
            self.limiter.acquire()

    def search(self, ask: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(8):
            self.wait()
            try:
                r = self.client.get(SEARCH, params=ask)
                if r.status_code == 200 and "hits" in r.json():
                    found: dict[str, Any] = r.json()["hits"]
                    return found
            except (httpx.TransportError, ValueError):
                pass
            time.sleep(1 + attempt)
        raise SystemExit("the search at the SEC doesn't answer")

    def document(self, cik: int, name: str) -> str | None:
        number, file = name.split(":")
        url = f"{ARCHIVE}/{cik}/{number.replace('-', '')}/{file}"
        for attempt in range(5):
            self.wait()
            try:
                with self.client.stream("GET", url) as r:
                    if r.status_code == 404:
                        return None
                    if r.status_code == 200:
                        got = b""
                        for part in r.iter_bytes():
                            got += part
                            if len(got) >= SEC_BYTES:
                                break
                        return got.decode("utf-8", errors="replace")
            except httpx.TransportError:
                pass
            time.sleep(2 + 3 * attempt)
        return None


def rows_of(kind: str, found: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for x in found["hits"]:
        s = x["_source"]
        if kind != "vote" and not re.fullmatch(r"8-K(?:/A)?|EX-99.*", s.get("file_type") or ""):
            continue  # contracts and charters
        out.append(
            {
                "kind": kind[:4].rstrip("1234"),
                "id": x["_id"],
                "cik": int(s["ciks"][0]),
                "form": s["form"],
                "filed": s["file_date"],
                "name": re.sub(r"\s*\(.*", "", s["display_names"][0]),
            }
        )  # today's symbols are cut off
    return out


def list_filings(sec: Sec, folder: Path) -> pd.DataFrame:
    """Every filing whose words fit, quarter by quarter. No company list and no industry code is used."""
    path = folder / "filings.parquet"
    if path.exists():
        return pd.read_parquet(path)
    rows: list[dict[str, Any]] = []
    for kind, (words, forms) in QUERIES.items():
        before = len(rows)
        for q in pd.period_range("2016-01", "2026-06", freq="Q"):
            seen = 0
            while True:
                ask = {
                    "q": words,
                    "forms": forms,
                    "startdt": str(q.start_time.date()),
                    "enddt": str(q.end_time.date()),
                }
                found = sec.search({**ask, **({"from": seen} if seen else {})})
                rows += rows_of(kind, found)
                seen += len(found["hits"])
                if not found["hits"] or seen >= found["total"]["value"]:
                    break
        print(kind, len(rows) - before, "filings", flush=True)
    x = pd.DataFrame(rows).drop_duplicates("id").sort_values(["filed", "id"]).reset_index(drop=True)
    x.to_parquet(path)
    return x


def stored_text(sec: Sec, folder: Path, cik: int, name: str) -> str | None:
    """A filing's text without market prices, kept so that a corrected reading rule needs no new request."""
    path = folder / "text" / (name.replace(":", "_") + ".gz")
    if path.exists():
        return without_prices(gzip.decompress(path.read_bytes()).decode("utf-8"))
    raw = sec.document(cik, name)
    if raw is None:
        return None
    text = plain(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    part.write_bytes(gzip.compress(text.encode("utf-8"), 5))
    part.replace(path)
    return text


def read_one(kind: str, filed: date, text: str | None, back: Callable[[date, int], date]) -> dict[str, Any]:
    if text is None:
        return {"how": "no document"}
    out = (read_vote if kind == "vote" else read_notice)(text, filed, back)
    value, value_words = trust_value(text)
    return {
        **out,
        "value": value,
        "value_words": value_words,
        "since": value_date(value_words, filed),
        "symbol": share_symbol(text),
    }


def sessions_back(calendar: MarketCalendar) -> Callable[[date, int], date]:
    days = calendar.sessions(date(2015, 12, 1), date(2026, 12, 22))
    index = pd.DatetimeIndex([pd.Timestamp(d) for d in days])

    def back(d: date, n: int) -> date:
        """The n-th session before `d`; for n = 0 the last session up to `d`."""
        at = index.searchsorted(pd.Timestamp(d), side="left" if n else "right")
        return days[int(at) - max(n, 1)]

    return back


def collect(until: str) -> None:
    OWN.mkdir(parents=True, exist_ok=True)
    now = pd.Timestamp.now(tz=NY)
    sec = Sec(pd.Timestamp(f"{now.date()} {until}", tz=NY))
    back = sessions_back(MarketCalendar())
    path, version = OWN / "read.jsonl", parser_hash()
    try:
        filings = list_filings(sec, OWN)
        done = set()
        if path.exists():
            old = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            if any(r["parser"] != version for r in old):
                raise SystemExit(
                    "read.jsonl was written by another version of the reading rules: move it away"
                )
            done = {r["id"] for r in old}
        todo = [r for r in filings.to_dict("records") if r["id"] not in done]
        print(len(done), "read,", len(todo), "to read", flush=True)

        def one(r: dict[str, Any]) -> dict[str, Any] | None:
            try:
                text = stored_text(sec, OWN, r["cik"], r["id"])
            except OutOfTimeError:
                return None
            return {**r, **read_one(r["kind"], date.fromisoformat(r["filed"]), text, back), "parser": version}

        with path.open("a", encoding="utf-8") as f, ThreadPoolExecutor(SEC_THREADS) as pool:
            for n, r in enumerate(pool.map(one, todo), 1):
                if r is not None:
                    f.write(json.dumps(r, default=str) + "\n")
                if n % 200 == 0:
                    f.flush()
                    print(f"{pd.Timestamp.now(tz=NY):%H:%M:%S} {n} of {len(todo)}", flush=True)
        fill_symbols(sec)
    except OutOfTimeError:
        print("stopped by the clock; run collect again to go on")


def fill_symbols(sec: Sec) -> None:
    """Symbols that a proxy statement leaves out: from the company's own newest earlier 8-K, 10-Q or 10-K."""
    path = OWN / "symbols.json"
    known: dict[str, str | None] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    e = events(read_filings(OWN), sessions_back(MarketCalendar()))
    for r in e[e["symbol"].isna()].to_dict("records"):
        key = f"{r['cik']}:{r['end']}"
        if key in known:
            continue
        ask = {
            "q": '"trust account"',
            "ciks": f"{r['cik']:010d}",
            "forms": "8-K,10-Q,10-K",
            "startdt": str(r["filed"] - pd.Timedelta(days=400)),
            "enddt": str(r["filed"]),
        }
        hits = sorted(sec.search(ask)["hits"], key=lambda h: h["_source"]["file_date"], reverse=True)
        found = None
        yearly = [h for h in hits if h["_source"].get("file_type") == "10-K"][:1]
        others = [h for h in hits if h["_source"].get("file_type") in {"8-K", "10-Q"}][:2]
        # first pages list the symbols since the middle of 2019; before, only the yearly report names them
        for h in others + yearly if r["filed"] >= date(2019, 7, 1) else yearly:
            text = stored_text(sec, OWN, r["cik"], h["_id"])
            found = share_symbol(text) if text else None
            if found:
                break
        known[key] = found
        path.write_text(json.dumps(known), encoding="utf-8")


def parser_hash() -> str:
    """SHA-256 of the functions that read filings: another reading rule never mixes with old rows."""
    source = Path(__file__).read_text(encoding="utf-8").replace("\r\n", "\n")
    part = source[
        source.index("# ---------------------------------------------------------------- reading a") :
    ]
    part = part[: part.index("# ---------------------------------------------------------------- SEC\n")]
    constants = repr((VALUE, AHEAD, MONTHS, MARKET.pattern, DATE.pattern))
    return hashlib.sha256((part + constants).encode()).hexdigest()


# ---------------------------------------------------------------- events
def read_filings(folder: Path) -> pd.DataFrame:
    path = folder / "read.jsonl"
    if not path.exists():
        raise SystemExit("run collect first")
    x = pd.DataFrame([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()])
    for c in ("filed", "end", "meeting", "since"):
        x[c] = [date.fromisoformat(d) if isinstance(d, str) else None for d in x[c]]
    return x.sort_values(["filed", "id"]).reset_index(drop=True)


def settlement(d: date) -> int:
    """Sessions from a trade to its delivery in US shares."""
    return 3 if d < date(2017, 9, 5) else 2 if d < date(2024, 5, 28) else 1


def last_covered(end: date, back: Callable[[date, int], date]) -> date:
    """Last session on which a buyer still receives the shares by the end of the right."""
    delivered = back(end, 0)
    for n in (1, 2, 3):
        d = back(delivered, n)
        if settlement(d) <= n:
            return d
    raise AssertionError


def events(x: pd.DataFrame, back: Callable[[date, int], date]) -> pd.DataFrame:
    """One row an event: a company's vote, or its notice that it pays out. Known at `filed`, the first filing.

    A deadline that moves by up to 30 days is the same vote; the first date stays, since it was the known one.
    """
    rows: list[dict[str, Any]] = []
    good = x[x["end"].notna()]
    for (_, kind), group in good.groupby(["cik", "kind"], sort=True):
        ends: list[date] = []
        for r in group.to_dict("records"):
            if any(abs((r["end"] - e).days) <= SAME_VOTE for e in ends):
                continue
            ends.append(r["end"])
            sell = last_covered(r["end"], back) if kind == "vote" else back(r["end"], 0)
            if sell <= r["filed"]:
                continue
            first = back(r["filed"], 0)
            n = 0
            while back(sell, n + 1) > first:  # sessions strictly between the filing and the sale
                n += 1
                if n == HOLD:
                    break
            rows.append(
                {
                    **{k: r[k] for k in ("cik", "name", "kind", "end", "how", "filed", "id", "words")},
                    "sell": sell,
                    "buy": back(sell, n) if n else None,
                }
            )
    e = pd.DataFrame(rows)
    # a vote and a payout of the same company at the same time are one event: the earlier filing counts
    e = e.sort_values(["cik", "filed", "id"]).reset_index(drop=True)
    drop: list[bool] = []
    seen: list[tuple[int, date]] = []
    for cik, sell in zip(e["cik"], e["sell"], strict=True):
        drop.append(any(cik == c and abs((sell - d).days) <= SAME_VOTE for c, d in seen))
        seen.append((cik, sell))
    e = e[~np.array(drop, dtype=bool)]
    e = e[(e["sell"] >= START) & (e["sell"] <= END)]
    values = [known_value(x, c, b or s) for c, b, s in zip(e["cik"], e["buy"], e["sell"], strict=True)]
    e["value"], e["since"], e["value_words"] = ([v[k] for v in values] for k in range(3))
    symbols = []
    for c, s in zip(e["cik"], e["sell"], strict=True):
        mine = x[(x["cik"] == c) & x["symbol"].notna()]
        mine = mine[np.array([f < s for f in mine["filed"]], dtype=bool)]
        symbols.append(None if mine.empty else mine["symbol"].iloc[-1])
    e["symbol"] = symbols
    return e.sort_values(["sell", "cik"]).reset_index(drop=True)


def known_value(x: pd.DataFrame, cik: int, day: date) -> tuple[float | None, date | None, str]:
    """The newest trust value a share that the company had filed on an earlier day, at most 60 days old."""
    mine = x[(x["cik"] == cik) & x["value"].notna()]
    mine = mine[np.array([f < day for f in mine["filed"]], dtype=bool)]
    mine = mine[mine["value"] >= FALL * mine["value"].cummax()]
    mine = mine[np.array([(day - f).days <= OLD_VALUE for f in mine["filed"]], dtype=bool)]
    if mine.empty:
        return None, None, ""
    r = mine.iloc[-1]
    return float(r["value"]), r["since"], str(r["value_words"])


def one_per_symbol(e: pd.DataFrame) -> pd.DataFrame:
    """The merged company can file the same vote under its own number: the first filing counts."""
    e = e.sort_values(["filed", "id"])
    drop: list[bool] = []
    seen: list[tuple[str, date]] = []
    for symbol, sell in zip(e["symbol"], e["sell"], strict=True):
        twin = isinstance(symbol, str) and symbol != "OTC"
        drop.append(twin and any(symbol == s and abs((sell - d).days) <= SAME_VOTE for s, d in seen))
        seen.append((symbol, sell))
    return e[~np.array(drop, dtype=bool)].sort_values(["sell", "cik"]).reset_index(drop=True)


def event_list(folder: Path) -> pd.DataFrame:
    e = events(read_filings(folder), sessions_back(MarketCalendar()))
    path = folder / "symbols.json"
    if path.exists():
        extra = json.loads(path.read_text(encoding="utf-8"))
        keys = [f"{c}:{d}" for c, d in zip(e["cik"], e["end"], strict=True)]
        e["symbol"] = [
            s if isinstance(s, str) else extra.get(k) for s, k in zip(e["symbol"], keys, strict=True)
        ]
    return one_per_symbol(e)


def usable(e: pd.DataFrame) -> pd.DataFrame:
    return e[e["value"].notna() & e["symbol"].notna() & (e["symbol"] != "OTC")]


def coverage(e: pd.DataFrame, x: pd.DataFrame) -> list[str]:
    """Counts only: the lines of the entry's coverage table."""
    votes = x[x["kind"] == "vote"]
    lines = [
        f"Filings read: {len(votes):,} proxy statements and prospectuses, "
        f"{len(x) - len(votes):,} notices (8-K). "
        f"In {int((votes['how'] == 'unclear').sum()):,} proxy statements the two dates disagree; "
        f"in {int((votes['how'] == 'none').sum()):,} no end of the right was found.",
        "",
        "| Year of the sale | Votes | Payouts | With value and symbol | Of these, time to buy |",
        "|---|---|---|---|---|",
    ]
    year = pd.Series([d.year for d in e["sell"]], index=e.index)
    for y in [*sorted(set(year)), None]:
        part = e if y is None else e[year == y]
        good = usable(part)
        lines.append(
            f"| {y or 'All'} | {int((part['kind'] == 'vote').sum()):,} | "
            f"{int((part['kind'] == 'end').sum()):,} | {len(good):,} | {int(good['buy'].notna().sum()):,} |"
        )
    return lines


def sample(folder: Path, seed: int = 20261223) -> None:
    e = usable(event_list(folder)).sample(20, random_state=seed)
    for r in e.to_dict("records"):
        number, file = r["id"].split(":")
        print(f"\n{r['name']} | {r['kind']} {r['how']} | filed {r['filed']} | right ends {r['end']}")
        print(f"  sell {r['sell']} | {r['symbol']} | {r['value']} since {r['since']}")
        print(f"  {ARCHIVE}/{r['cik']}/{number.replace('-', '')}/{file}")
        print(f"  END: {r['words'][:350]}\n  VALUE: {r['value_words']}")


# ---------------------------------------------------------------- quotes
def moments(calendar: MarketCalendar, day: date) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Open of the session, and ten minutes before its close."""
    opens, closes = calendar.open_close(day)
    return opens, closes - pd.Timedelta(minutes=10)


def wanted(e: pd.DataFrame, back: Callable[[date, int], date]) -> pd.DataFrame:
    """Quotes to fetch: the sale, two sessions earlier, and the purchase."""
    rows = []
    for i, r in usable(e).iterrows():
        days = {"sell": r["sell"], "two_before": back(r["sell"], 2)}
        if r["buy"] is not None:
            days["buy"] = r["buy"]
        rows += [{"event": i, "what": w, "day": d, "symbol": r["symbol"]} for w, d in days.items()]
    return pd.DataFrame(rows)


def fetch_quotes(e: pd.DataFrame) -> None:
    """The last valid quote up to ten minutes before the close. Prints counts, never a price."""
    keys, calendar = load_secrets(), MarketCalendar()
    http = AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60),  # type: ignore[arg-type]
        retries=6,
        timeout=60,
    )
    path = OWN / "quotes.jsonl"
    done = set()
    if path.exists():
        done = {
            (r["symbol"], r["day"]) for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())
        }
    todo = wanted(e, sessions_back(calendar)).drop_duplicates(["symbol", "day"])
    todo = todo[[(s, str(d)) not in done for s, d in zip(todo["symbol"], todo["day"], strict=True)]]
    print(len(done), "stored,", len(todo), "to fetch", flush=True)
    with path.open("a", encoding="utf-8") as f:
        for n, r in enumerate(todo.to_dict("records"), 1):
            start, stop = moments(calendar, r["day"])
            ask = {
                "symbols": r["symbol"],
                "start": start.isoformat(),
                "end": stop.isoformat(),
                "feed": "sip",
                "sort": "desc",
                "limit": 100,
                "asof": str(r["day"]),
            }
            try:
                got = (http.get(QUOTES, ask).get("quotes") or {}).get(r["symbol"]) or []
            except SourceError as error:
                if "invalid symbol" not in str(error).lower():
                    raise
                got = []
            q = next((q for q in got if 0 < q["bp"] <= q["ap"]), None)
            row = {
                "symbol": r["symbol"],
                "day": str(r["day"]),
                "bid": q["bp"] if q else None,
                "ask": q["ap"] if q else None,
            }
            f.write(json.dumps(row) + "\n")
            f.flush()
            if n % 100 == 0:
                print(f"{pd.Timestamp.now(tz=NY):%H:%M:%S} {n} of {len(todo)}", flush=True)


# ---------------------------------------------------------------- study
def grown(value: float, since: date | None, day: date, rate: float) -> float:
    """Trust value on `day`: the stated one plus bill interest less tax since the day it belongs to."""
    if since is None:
        return value
    return value * (1 + KEEP * rate * max((day - since).days, 0) / 365)


def tables(
    e: pd.DataFrame, q: pd.DataFrame, bills: pd.Series, back: Callable[[date, int], date]
) -> pd.DataFrame:
    """By event: trust value, gaps (positive: the price is below the trust value) and the trade."""
    q = q.dropna(subset=["bid", "ask"])
    quote = {(r["symbol"], r["day"]): (r["bid"], r["ask"]) for r in q.to_dict("records")}
    rows = []
    for r in usable(e).to_dict("records"):

        def at(day: date | None, r: dict[Any, Any] = r) -> tuple[float, float, float]:
            """Trust value known on `day`, bid and ask; no quote if it can't be this share's."""
            if day is None:
                return math.nan, math.nan, math.nan
            rate = float(bills[bills.index < str(day)].iloc[-1]) / 100
            v = grown(r["value"], r["since"] or None, day, rate)
            bid, ask = quote.get((r["symbol"], str(day)), (None, None))
            if bid is None or ask is None or not SANE[0] <= (bid + ask) / 2 / v <= SANE[1]:
                return v, math.nan, math.nan
            return v, float(bid), float(ask)

        (v, bid, ask), (v0, bid0, ask0) = at(r["sell"]), at(r["buy"])
        v2, bid2, _ = at(back(r["sell"], 2))
        rate = float(bills[bills.index < str(r["sell"])].iloc[-1]) / 100
        days = (r["sell"] - r["buy"]).days if r["buy"] else 0
        extra = (ask0 - bid0) / 2 + (ask - bid) / 2
        rows.append(
            {
                "cik": r["cik"],
                "name": r["name"],
                "kind": r["kind"],
                "sell": str(r["sell"]),
                "gap": v / bid - 1,
                "gap_two_before": v2 / bid2 - 1,
                "gap_buy": v0 / ask0 - 1,
                "never": all(math.isnan(b) for b in (bid, bid0, bid2)),
                "spread": ask / bid - 1,
                "1x": bid / ask0 - 1 - rate * days / 365,
                "2x": (bid - extra) / ask0 - 1 - rate * days / 365,
            }
        )
    t = pd.DataFrame(rows)
    t["bought"] = t["gap_buy"] >= MIN_GAP
    worst = min(WORST, float(t.loc[t["bought"], "1x"].min()) if t["bought"].any() else WORST)
    stuck = t["bought"] & t["1x"].isna()
    t["stuck"] = stuck
    t.loc[stuck, ["1x", "2x"]] = worst
    return t


def median_gap(gap: pd.Series) -> float:
    """Median in which a share that couldn't be sold counts as the largest gap there is."""
    return float(gap.fillna(np.inf).median()) if len(gap) else math.nan


def month_t(r: pd.Series, month: pd.Series) -> float:
    """t of the mean, with all trades of one month counted as one group."""
    n, groups = len(r), (r - r.mean()).groupby(month).sum()
    k = len(groups)
    if k < 2:
        return 0.0
    return float(r.mean() / math.sqrt((groups**2).sum() * k / (k - 1) / n**2))


def describe(d: pd.DataFrame) -> dict[str, float]:
    d = d.sort_values(["sell", "cik"])
    n, one = len(d), d["1x"]
    if n < 4:
        return {"trades": n}
    best = one.sort_values().iloc[: n - math.ceil(0.05 * n)]
    return {
        "trades": n,
        "months": d["sell"].str[:7].nunique(),
        "stuck": int(d["stuck"].sum()),
        "net_pct": 100 * one.mean(),
        "net_t": month_t(one, d["sell"].str[:7]),
        "net2_pct": 100 * d["2x"].mean(),
        "median_pct": 100 * one.median(),
        "without_best_pct": 100 * best.mean(),
        "first_half_pct": 100 * one.iloc[: n // 2].mean(),
        "second_half_pct": 100 * one.iloc[n // 2 :].mean(),
        "worst_pct": 100 * one.min(),
        "noise_pct": 100 * one.std(),
    }


def experiment(t: pd.DataFrame) -> tuple[dict[str, dict[str, float]], pd.DataFrame, dict[str, Any]]:
    bought = t[t["bought"]]
    parts = {
        "all": bought,
        "votes": bought[bought["kind"] == "vote"],
        "payouts": bought[bought["kind"] == "end"],
    }
    rows = {name: describe(d) for name, d in parts.items()}
    days = sorted(set(t["sell"]))
    daily = pd.DataFrame(index=days)
    daily["1x"] = bought.groupby("sell")["1x"].mean().reindex(days, fill_value=0.0)
    daily["2x"] = bought.groupby("sell")["2x"].mean().reindex(days, fill_value=0.0)
    for name in ("votes", "payouts"):
        daily[name] = parts[name].groupby("sell")["1x"].mean().reindex(days, fill_value=0.0)
    quoted = t["gap"].dropna()
    extra: dict[str, Any] = {
        "events": len(t),
        "never_quoted_share": float(t["never"].mean()),
        "no_bid_at_sale": int(t["gap"].isna().sum()),
        "median_gap_pct": 100 * median_gap(t["gap"]),
        "median_gap_quoted_only_pct": 100 * float(quoted.median()),
        "median_gap_votes_pct": 100 * median_gap(t.loc[t["kind"] == "vote", "gap"]),
        "median_gap_payouts_pct": 100 * median_gap(t.loc[t["kind"] == "end", "gap"]),
        "median_gap_two_before_pct": 100 * median_gap(t["gap_two_before"]),
        "median_gap_at_purchase_pct": 100 * float(t["gap_buy"].median()),
        "share_sold_within_stop_line": float((t["gap"] <= MAX_MEDIAN).mean()),
        "median_spread_pct": 100 * float(t["spread"].median()),
        "median_gap_by_year_pct": {y: 100 * median_gap(g["gap"]) for y, g in t.groupby(t["sell"].str[:4])},
        "bought_by_year": {str(y): int(n) for y, n in bought.groupby(bought["sell"].str[:4]).size().items()},
    }
    return rows, daily, extra


def judge(rows: dict[str, dict[str, float]], extra: dict[str, Any]) -> dict[str, bool]:
    r = {
        **dict.fromkeys(("net_t", "net2_pct", "without_best_pct", "first_half_pct", "second_half_pct"), -1.0),
        **rows["all"],
    }
    checks = {
        "usable": extra["never_quoted_share"] <= MAX_NEVER,
        "median_sale_within_0.3%": extra["median_gap_pct"] <= 100 * MAX_MEDIAN,
        "at_least_100_trades": r["trades"] >= MIN_TRADES,
        "net_t_at_least_2.5": r["net_t"] >= MIN_T,
        "cost_stress": r["net2_pct"] > 0,
        "both_halves": r["first_half_pct"] > 0 and r["second_half_pct"] > 0,
        "without_best_5%": r["without_best_pct"] > 0,
    }
    return {name: bool(good) for name, good in checks.items()}


def verdict(checks: dict[str, bool]) -> str:
    if not checks["usable"]:
        return "UNUSABLE: TOO MANY EVENTS WITHOUT ANY QUOTE"
    if not checks["median_sale_within_0.3%"]:
        return "CLOSED: THE GAP STAYS OPEN"
    return "LEAD" if all(checks.values()) else "THE GAP CLOSES, NO SHORT TRADE"


# ---------------------------------------------------------------- the one run
def script_hash() -> str:
    return hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def committed() -> str:
    """The commit that holds the entry and this script unchanged; stops without one."""
    here = Path(__file__).resolve()

    def git(*ask: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *ask], cwd=here.parent, capture_output=True, text=True, check=False)

    for f in (here, here.parents[1] / f"{ENTRY}.md"):
        for ask in (["ls-files", "--error-unmatch"], ["diff", "--quiet", "HEAD", "--"]):
            if git(*ask, str(f)).returncode:
                raise SystemExit("commit the entry and this script first")
    return git("rev-parse", "HEAD").stdout.strip()


def ready(e: pd.DataFrame, x: pd.DataFrame, entry: str) -> None:
    """Stops unless this version read the filings and the entry holds their coverage table."""
    if set(x["parser"]) != {parser_hash()}:
        raise SystemExit("the filings were read by another version of this script")
    written = {line.strip() for line in entry.splitlines()}
    if not all(line in written for line in coverage(e, x)):
        raise SystemExit("the entry doesn't hold the coverage table: add it and commit")


def checked_events() -> tuple[str, pd.DataFrame]:
    commit = committed()
    if (OWN / "ran.txt").exists():
        raise SystemExit("this study has already run: see `report`")
    if research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    e, x = event_list(OWN), read_filings(OWN)
    ready(e, x, Path(__file__).resolve().parents[1].joinpath(f"{ENTRY}.md").read_text(encoding="utf-8"))
    return commit, e


def read_quotes(e: pd.DataFrame, back: Callable[[date, int], date]) -> pd.DataFrame:
    path = OWN / "quotes.jsonl"
    if not path.exists():
        raise SystemExit("run quotes first")
    q = pd.DataFrame([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()])
    have = set(zip(q["symbol"], q["day"], strict=True))
    w = wanted(e, back)
    if not all((s, str(d)) in have for s, d in zip(w["symbol"], w["day"], strict=True)):
        raise SystemExit("quotes are incomplete: run quotes again")
    return q


def study() -> None:
    commit, e = checked_events()
    back = sessions_back(MarketCalendar())
    t = tables(e, read_quotes(e, back), pd.read_parquet(BILLS)["bill_13w"].rename(index=str), back)
    gamma = load("dealer_gamma", "2026-12-23-dealer-gamma.py")
    gamma.start_once(OWN, commit)  # a technical fault up to here doesn't use up the run
    t.to_parquet(OWN / "table.parquet")
    save(OWN, commit, *experiment(t))
    try:
        finish(OWN)
    finally:
        report(OWN)


def save(
    folder: Path, commit: str, rows: dict[str, dict[str, float]], daily: pd.DataFrame, extra: dict[str, Any]
) -> None:
    config = {
        "journal": ENTRY,
        "start": str(START),
        "end": str(END),
        "hold": HOLD,
        "min_gap": MIN_GAP,
        "max_median": MAX_MEDIAN,
        "keep": KEEP,
        "old_value": OLD_VALUE,
        "min_t": MIN_T,
        "min_trades": MIN_TRADES,
        "worst": WORST,
        "script": script_hash(),
    }
    checks = judge(rows, extra)
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()
    daily.to_parquet(folder / "daily.parquet")
    content = {
        "run_id": new_run_id(digest),
        "registered": False,
        "commit": commit,
        "config": config,
        "verdict": verdict(checks),
        "rows": rows,
        "checks": checks,
        "extra": extra,
    }
    (folder / "result.json").write_text(json.dumps(content, indent=1, default=float), encoding="utf-8")


def finish(folder: Path, made_up_registry: Path | None = None) -> None:
    """Three trials and one run in the registry, from the stored result; what is there already is skipped."""
    path = folder / "result.json"
    r = json.loads(path.read_text(encoding="utf-8"))
    daily = pd.read_parquet(folder / "daily.parquet")
    system: Any = load_system_config()
    options: Any = load("options_study", "2026-12-22-options-study.py")
    if made_up_registry is not None:
        paths = {"registry": made_up_registry / "registry.db", "runs_dir": made_up_registry / "runs"}
        system = system.model_copy(update={"research": system.research.model_copy(update=paths)})
    options.load_system_config = lambda: system
    options.git_commit = lambda: r["commit"]
    runs = Registry(system.research.registry).runs()
    if runs.empty or r["run_id"] not in set(runs["run_id"]):
        options.register(
            MAIN,
            "spac:trust_value",
            r["config"],
            {"rows": r["rows"], **r["extra"]},
            r["checks"],
            daily[["1x", "2x"]],
            {f"{MAIN}_votes": daily["votes"], f"{MAIN}_payouts": daily["payouts"]},
            {},
            daily,
            r["run_id"],
        )
    path.write_text(json.dumps({**r, "registered": True}, indent=1), encoding="utf-8")


def report(folder: Path) -> None:
    path = folder / "result.json"
    if not path.exists():
        raise SystemExit("no result yet")
    r = json.loads(path.read_text(encoding="utf-8"))
    print(pd.DataFrame(r["rows"]).T.round(3).to_string())
    print(json.dumps(r["extra"], indent=1))
    for name, good in r["checks"].items():
        print(f"{'holds' if good else 'FAILS':6} {name}")
    print(f"run {r['run_id']}: {r['verdict']}")
    if not r["registered"]:
        print("NOT IN THE REGISTRY YET: run `register` before anything is written about this result")


# ---------------------------------------------------------------- check
VOTE = (
    "The Company will hold a special meeting. The special meeting will be held on March 22, 2023 at 10:00"
    " a.m. You must tender your shares to the transfer agent prior to 5:00 p.m., Eastern Time, on March "
    "20, 2023 (two business days prior to the special meeting). If the merger does not close by April 30,"
    " 2023 (the outside date), the merger agreement may be terminated and we must redeem the shares. "
    "Based on the amount in the trust account as of March 1, 2023, the redemption price would be "
    "approximately $10.25 per public share. The closing price of the shares on March 1, 2023 was $9.99. "
    "We must keep not less than $10.10 per share in the trust account. Units were sold at $10.00 per "
    "unit. Our units, shares and warrants trade under the symbols “ABCDU”, “ABCD” and “ABCDW”; those of "
    "the new company will trade as “NEWW” and “NEWWW”. (Nasdaq: ABCD)"
)
NOTICE = (
    "The Company will redeem all public shares, dissolve and liquidate, effective as of December 20, "
    "2022, at a per-share redemption price of approximately $10.07 held in the trust account. The Company"
    " anticipates that the public shares will cease trading as of the close of business on December 19, "
    "2022."
)


def check_reading() -> None:
    back, filed = sessions_back(MarketCalendar()), date(2023, 3, 2)
    text = plain(VOTE)
    assert "9.99" not in text  # a market price is never kept
    assert "10.25" in text
    r = read_one("vote", filed, text, back)
    assert (r["end"], r["how"], r["value"]) == (date(2023, 3, 20), "both", 10.25)
    assert r["since"] == date(2023, 3, 1)
    assert r["symbol"] == "ABCD"  # not the new company's
    # only the meeting is named: two business days before it; the contract's date is never taken
    bare = text.replace("prior to 5:00 pm, Eastern Time, on March 20, 2023 (two", "at least (two").replace(
        "least (two", "least two"
    )
    r = read_vote(bare, filed, back)
    assert (r["end"], r["how"]) == (date(2023, 3, 20), "derived")
    r = read_vote(text.replace("March 20, 2023", "April 14, 2023"), filed, back)
    assert (r["end"], r["how"]) == (date(2023, 3, 20), "derived")  # on or after the vote can't be
    r = read_vote(text.replace("March 20, 2023", "March 9, 2023"), filed, back)
    assert (r["end"], r["how"]) == (None, "unclear")
    r = read_one("end", date(2022, 12, 7), plain(NOTICE), back)
    assert (r["end"], r["how"], r["value"]) == (date(2022, 12, 19), "trading", 10.07)
    r = read_notice(NOTICE.partition(" The Company anticipates")[0], date(2022, 12, 7), back)
    assert (r["end"], r["how"]) == (date(2022, 12, 19), "payment")  # the session before the payout
    assert trust_value("from the trust account approximately $10.00 per share")[0] == 10.0
    later = (
        "from the trust account, the redemption price per share at the meeting for the merger or the "
        "subsequent liquidation will be approximately $10.20 per share, "
    )
    assert trust_value(later)[0] is None
    now = later + "in comparison to the current redemption price of approximately $10.00 per share"
    assert trust_value(now)[0] == 10
    assert trust_value("trust account; estimated redemption price of S$13.60 per share")[0] is None
    paid = "redeemed 1,098,178 shares at a redemption price of approximately $10.15 per share"
    assert trust_value(paid)[0] is None
    assert value_date("will be approximately $10.25 at the time of the meeting", filed) is None
    assert share_symbol("under “TLGUF”, “TLGYF” and “TLGWF”") == "OTC"
    assert share_symbol("NYSE: XYZ") is None
    cover = (
        "Trading Symbol(s) Name of each exchange Units, each of one share and one warrant GIG.GU The Nasdaq "
        "Stock Market LLC Common stock, par value $0.0001 per share GIG The Nasdaq Stock Market "
        "LLC Warrants, for "
        "one share GIG.GW The Nasdaq Stock Market LLC Indicate by check mark. NYSE: OTHR"
    )
    assert share_symbol(cover) == "GIG"


def made_up_filings() -> pd.DataFrame:
    d = date
    rows = [
        # a vote, the same vote moved by a week, and a later statement of the value
        (1, "vote", d(2023, 3, 2), d(2023, 3, 20), 10.20, d(2023, 3, 1), "ABCD"),
        (1, "vote", d(2023, 3, 9), d(2023, 3, 27), 10.25, d(2023, 3, 8), "ABCD"),
        (1, "vote", d(2023, 3, 15), None, 10.90, d(2023, 3, 15), "ABCD"),
        # a payout announced two sessions before its last trading session
        (2, "end", d(2022, 12, 15), d(2022, 12, 19), 10.07, None, "EFGH"),
        # announced on the last trading session: nothing can be sold on it
        (3, "end", d(2022, 12, 19), d(2022, 12, 19), 10.07, None, "IJKL"),
        # the merged company files the same vote under its own number
        (4, "vote", d(2023, 3, 3), d(2023, 3, 20), 10.20, d(2023, 3, 1), "ABCD"),
        (5, "vote", d(2023, 5, 1), d(2023, 5, 22), None, None, "MNOP"),
    ]
    x = pd.DataFrame(rows, columns=["cik", "kind", "filed", "end", "value", "since", "symbol"])
    return x.assign(
        name="x", id=[f"{i}" for i in range(len(x))], how="both", words="", value_words="", meeting=None
    )


def check_events() -> None:
    back = sessions_back(MarketCalendar())
    assert back(date(2023, 3, 20), 0) == date(2023, 3, 20)
    assert back(date(2023, 3, 19), 0) == back(date(2023, 3, 20), 1) == date(2023, 3, 17)
    # delivery took three sessions, then two, then one
    assert last_covered(date(2017, 6, 15), back) == date(2017, 6, 12)
    assert last_covered(date(2023, 3, 20), back) == date(2023, 3, 16)
    assert last_covered(date(2023, 3, 19), back) == date(2023, 3, 15)  # a Sunday: delivered by Friday
    assert last_covered(date(2024, 6, 13), back) == date(2024, 6, 12)
    x = made_up_filings()
    e = one_per_symbol(events(x, back)).set_index("cik")
    assert sorted(e.index) == [1, 2, 5]
    assert list(e.loc[1, ["end", "sell", "buy"]]) == [
        date(2023, 3, 20),
        date(2023, 3, 16),
        date(2023, 3, 9),
    ]
    # on March 9 only the filing of March 2 was known, not the ones of March 9 and 15
    assert e.loc[1, "value"] == 10.20
    assert list(e.loc[2, ["sell", "buy"]]) == [date(2022, 12, 19), date(2022, 12, 16)]
    assert len(usable(e)) == 2
    fallen = pd.concat([x.head(1).assign(value=10.60, end=None, filed=date(2023, 2, 1)), x])
    assert known_value(fallen, 1, date(2023, 3, 9))[0] == 10.60  # 10.20 after 10.60 is misread
    # truncation: filings from the day of the purchase on change nothing about the event
    early = np.array([f < date(2023, 3, 9) for f in x["filed"]])
    later = x[(x["cik"] != 1).to_numpy() | early]
    cut = one_per_symbol(events(later, back)).set_index("cik")
    assert list(cut.loc[1, ["end", "sell", "buy", "value"]]) == list(
        e.loc[1, ["end", "sell", "buy", "value"]]
    )


def check_trades() -> None:
    back = sessions_back(MarketCalendar())
    e = one_per_symbol(events(made_up_filings(), back))
    bills = pd.Series([4.0, 5.0], index=["2022-01-03", "2023-03-16"])
    q = pd.DataFrame(
        [
            ("ABCD", "2023-03-09", 10.10, 10.12),
            ("ABCD", "2023-03-14", 10.15, 10.17),
            ("ABCD", "2023-03-16", 10.18, 10.20),
            ("EFGH", "2022-12-16", 9.99, 10.00),
            ("EFGH", "2022-12-15", 9.99, 10.00),
            ("EFGH", "2022-12-19", None, None),
        ],
        columns=["symbol", "day", "bid", "ask"],
    )
    t = tables(e, q, bills, back).set_index("cik")
    # by hand: 10.20 x (1 + 0.79 x 4% x 15 / 365) = 10.213246; the rate of March 16 comes too late
    assert np.isclose(t.loc[1, "gap"], 10.213246 / 10.18 - 1, atol=1e-7)
    assert np.isclose(t.loc[1, "gap_buy"], 10.20 * (1 + 0.79 * 0.04 * 8 / 365) / 10.12 - 1)
    assert t.loc[1, "bought"]
    assert np.isclose(t.loc[1, "1x"], 10.18 / 10.12 - 1 - 0.04 * 7 / 365)
    assert np.isclose(t.loc[1, "2x"], 10.16 / 10.12 - 1 - 0.04 * 7 / 365)
    # bought, then nobody bids: the worst case, not dropped
    assert t.loc[2, "stuck"]
    assert t.loc[2, "1x"] == t.loc[2, "2x"] == WORST
    assert not t.loc[2, "never"]
    assert np.isinf(median_gap(pd.Series([0.001, np.nan, np.nan])))
    assert median_gap(pd.Series([0.001, 0.002, np.nan])) == 0.002
    # a price that can't belong to this share counts as missing
    odd = q.assign(bid=q["bid"] * 10, ask=q["ask"] * 10)
    assert tables(e, odd, bills, back)["never"].all()

    r, m = pd.Series([1.0, 2.0, -1.0, 4.0]), pd.Series(["a", "a", "b", "c"])
    # mean 1.5; groups -0.5+0.5=0, -2.5, 2.5; variance 12.5 x 3/2 / 16
    assert np.isclose(month_t(r, m), 1.5 / math.sqrt(12.5 * 1.5 / 16))


def made_up_table(gap: float, gain: float) -> pd.DataFrame:
    rng, n = np.random.default_rng(1), 600
    days = [str(d.date()) for d in pd.bdate_range("2021-01-04", periods=n)]
    one = gain + rng.normal(0, 0.005, n)
    t = pd.DataFrame(
        {
            "cik": range(n),
            "name": "x",
            "kind": np.where(np.arange(n) % 3 == 0, "end", "vote"),
            "sell": days,
            "gap": gap + rng.normal(0, 0.001, n),
            "gap_two_before": gap,
            "gap_buy": 0.006,
            "never": False,
            "spread": 0.002,
            "1x": one,
            "2x": one - 0.002,
            "bought": np.arange(n) % 2 == 0,
            "stuck": False,
        }
    )
    return t


def check_verdicts() -> None:
    def said(t: pd.DataFrame) -> str:
        rows, _, extra = experiment(t)
        return verdict(judge(rows, extra))

    good = made_up_table(0.001, 0.004)
    assert said(good) == "LEAD"
    assert said(made_up_table(0.004, 0.004)) == "CLOSED: THE GAP STAYS OPEN"
    assert said(made_up_table(0.001, 0.0)) == "THE GAP CLOSES, NO SHORT TRADE"
    assert said(good.assign(never=np.arange(600) % 4 == 0)).startswith("UNUSABLE")
    assert said(good.assign(bought=np.arange(600) < 99)) == "THE GAP CLOSES, NO SHORT TRADE"
    assert said(good.assign(bought=False)) == "THE GAP CLOSES, NO SHORT TRADE"
    few = good.copy()
    few["1x"] = np.where(np.arange(600) % 100 == 0, 0.5, -0.0001)  # a few jumps carry everything
    assert said(few) == "THE GAP CLOSES, NO SHORT TRADE"

    rows, daily, extra = experiment(good)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        save(folder, "abc", rows, daily, extra)
        for _ in range(2):  # a repeated registration adds nothing
            finish(folder, folder)
            registry = Registry(folder / "registry.db")
            assert len(registry.trials()) == 3
            assert registry.runs()["name"].tolist() == [MAIN]
        assert json.loads((folder / "result.json").read_text(encoding="utf-8"))["registered"]


def refusal(action: Callable[[], object]) -> str:
    try:
        action()
    except SystemExit as stop:
        return str(stop)
    return ""


def check_order() -> None:
    back = sessions_back(MarketCalendar())
    x = made_up_filings().assign(parser=parser_hash())
    e = one_per_symbol(events(x, back))
    lines = coverage(e, x)
    assert lines[4:] == [
        "| 2022 | 0 | 1 | 1 | 1 |",
        "| 2023 | 2 | 0 | 1 | 1 |",
        "| All | 2 | 1 | 2 | 2 |",
    ]
    entry = "text\n" + "\n".join(lines)
    assert not refusal(lambda: ready(e, x, entry))
    assert "coverage table" in refusal(lambda: ready(e, x, entry.replace("| 2022 | 0 | 1 | 1 | 1 |", "")))
    assert "another version" in refusal(lambda: ready(e, x.assign(parser="old"), entry))
    with (
        tempfile.TemporaryDirectory() as name,
        patch.dict(globals(), {"OWN": Path(name), "committed": lambda: "abc"}),
    ):
        assert refusal(study) == "run collect first"
        assert refusal(lambda: read_quotes(e, back)) == "run quotes first"
        (Path(name) / "quotes.jsonl").write_text(
            '{"symbol": "ABCD", "day": "2023-03-09", "bid": 1, "ask": 1}\n'
        )
        assert "incomplete" in refusal(lambda: read_quotes(e, back))
        (Path(name) / "ran.txt").write_text("started")
        assert "already run" in refusal(study)


def check() -> None:
    check_reading()
    check_events()
    check_trades()
    check_verdicts()
    check_order()


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check()
        print("ok")
    elif command == "collect":
        collect(sys.argv[2] if len(sys.argv) > 2 else "08:30")
    elif command == "sample":
        sample(OWN)
    elif command == "coverage":
        e, x = event_list(OWN), read_filings(OWN)
        print("This table goes into the entry, word for word:\n\n" + "\n".join(coverage(e, x)))
    elif command in ("quotes", "study") and date.today() < date(2027, 1, 1):
        raise SystemExit("on hold until 2027-01-01 (entry, HOLD)")
    elif command == "quotes":
        fetch_quotes(checked_events()[1])
    elif command == "study":
        study()
    elif command == "register":
        finish(OWN)
        report(OWN)
    elif command == "report":
        report(OWN)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
