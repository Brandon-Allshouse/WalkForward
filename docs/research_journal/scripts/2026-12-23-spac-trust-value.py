"""Do SPAC shares reach their trust value before the right to redeem ends?
(journal 2026-12-23-spac-trust-value)

Run with the main checkout as the working directory (it holds `data/` and `experiments/`):

    python <this script> check      # made-up data with hand-computed answers; no files of ours, no network
    python <this script> collect    # SEC filings only, no price; resumable; stops at the clock time given
    python <this script> sample     # 30 random events with the sentences they were read from
    python <this script> doubts     # refused and unusual trust values with their sentences, for the eye
    python <this script> coverage   # builds the event list and prints the table for the entry
                                    # and whether the line of the reading check is accepted
    python <this script> symbols    # SEC only: asks once more for the symbols that weren't found
    python <this script> redemption # reading check: 100 trust values against what was paid later, from stored
                                    # filings; a number skips that many events of the drawn order
    python <this script> later 5,14 # SEC only: reports for those of the 100 whose places aren't named here
    python <this script> quotes     # after the commit: quotes of the events; stores them, prints only counts;
                                    # resumable; stops at the clock time given and in quiet hours
    python <this script> study      # once: gaps, trades, verdict; three trials and one run in the registry
    python <this script> register   # only if the registry was locked during `study`
    python <this script> report     # prints the stored result

Order: commit, collect, sample, symbols, coverage, put the table into the entry, commit, redemption, later,
put the line into the entry, commit, quotes, study.
No orders. The rules are the constants below, part of the pre-registration.
"""

import contextlib
import gzip
import hashlib
import html
import importlib.util
import inspect
import io
import itertools
import json
import math
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn, cast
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
SEC_PAUSE = 5  # seconds before the second and last try
SEC_REFUSES = (b"Request Rate Threshold Exceeded", b"Undeclared Automated Tool")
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
FALL = 0.99  # trust money a share doesn't shrink: a value further below the last one is misread
AGREE = 0.995  # trust money over public shares, as a part of the stated value: below it the value is unsure
RISE = (0.02, 0.10)  # it grows by interest and payments: at most 2% at once and 10% a year
# Read by eye on 2026-12-23, before any price: number of the filing and reason
# Rises faster than the rule allows, but trust money / public shares in the same filing confirm it: few
# shares are left there, and payments for an extension are large for each of them.
READ = {
    "0001829126-22-018109": "48,043,262 / 4,600,000",
    "0001213900-25-065815": "2,759,408 / 224,413",
    "0001104659-23-057181": "5,773,022 / about 508,600 (612,456 less 103,800)",
    "0001104659-23-087807": "5,938,305 / about 494,000 (598,050 less 104,000)",
    "0001213900-22-073565": "53.2 million / 5,032,874",
    "0001213900-25-052159": "23,733,625 / 1,930,267",
    "0001193125-23-185354": "4,765,290 / 441,302",
    "0001477932-25-002648": "4,762,994 / 399,187",
    "0001213900-23-055536": "18,710,120 / 1,627,158",
    "0001683168-23-003377": "56,608,804 / 5,281,032",
    "0001104659-23-118701": "12,675,982 / 1,113,021",
    "0001104659-23-078776": "33.9 million / 3,050,335",
    "0001213900-23-036016": "10.7 million / 958,897",
    "0001213900-26-048141": "1.48 million / 107,987",
    "0001214659-24-001192": "2,207,546 / 188,875",
    "0001104659-23-109613": "8.13 million / 694,123",
    "0001213900-23-065871": "1,272,764 / 101,039",
    "0001140361-23-029868": "2,917,007 / 256,984",
    "0001213900-25-096176": "12,307,009 / 901,955",
    "0001104659-23-126223": "50,255,428 / 4,537,829",
    "0001213900-25-115777": "60.5 million / 5,750,000",
}
# Not the trust money of a share today, and no rule finds it
MISREAD = {
    "0001929980-26-000113": "$11.66, corrected by the company to $12.725 on 2026-04-06",
    "0001929980-26-000135": "names $11.66 as the number that was wrong",
}
# The filing says that this number is before taxes, or leaves them out, in a place the rules don't reach
UNSURE = {
    "0001193125-21-096067": "$10.00, less any owed but unpaid taxes",
    "0001193125-21-227412": "$10.00, less any owed but unpaid taxes",
    "0001213900-21-038586": "$10.00, less any owed but unpaid taxes",
    "0001193125-22-008307": "$10.00, less any owed but unpaid taxes",
    "0001104659-21-003464": "$10.00, assuming no more tax payments",
    "0001193125-21-155080": "$10.00, assuming no more tax payments",
    "0001193125-23-041144": "$10.21, minus taxes payable",
    "0001104659-23-074828": "$10.29, without interest and tax estimates",
    "0001140361-23-044760": "$10.58, without later withdrawals for taxes",
}
STATED = 200  # calendar days: a day further back in the text isn't the day of the number
OLD_VALUE = 60  # calendar days: an older statement of the trust value isn't used
SAME_VOTE = 30  # calendar days: a second deadline that close to the first is the same vote, moved
KEEP = 0.79  # part of the bill rate that reaches the holders (21% corporate tax)
HOLD = 5  # sessions
FIRST_DAY = date(2027, 1, 9)  # no quote and no run before
MIN_GAP = 0.005  # buy at this distance below the known trust value or more
MAX_MEDIAN = 0.003  # the stop line for the sale
CHECK_EVENTS, CHECK_SEED = 100, 20270106  # reading check: events and the draw of their order
MAX_TOO_HIGH = 5  # of these events: more, and the reader is corrected and the day postponed
# Events whose later price was read on 2026-12-24, before the last rule was made: they can't check it.
# The first ten characters of the SHA-256 of "company number:end of the right"
READ_BEFORE = {
    "001f31b84a",
    "01fd5cef2d",
    "034aa5ef64",
    "03507199af",
    "060318a2d3",
    "14295de5f3",
    "1a627bf94f",
    "1c6774d8d5",
    "1c75eb2b26",
    "1d17bdd9e3",
    "2560495714",
    "2f39f46d8f",
    "2f4a8e9955",
    "346e9ffbe6",
    "3663e3ebcb",
    "3c991d6ecb",
    "44ffd234ec",
    "45f46ac2c2",
    "4800d6c87e",
    "50673d4fdc",
    "5182748056",
    "530e56ca37",
    "566c9fb0dc",
    "571cdee920",
    "571d900b2f",
    "57ebab8273",
    "5fedf71d72",
    "6154666b38",
    "62f17517ff",
    "64bab84931",
    "664846c439",
    "6d2d8f770f",
    "6e19a37907",
    "703ed37328",
    "72577c8e6e",
    "73aa4ccaa5",
    "7579d74dfc",
    "7d0f5f173e",
    "83861f6c54",
    "869e5499c4",
    "8a8646ade3",
    "8dee78229d",
    "8eae5a0500",
    "956fbf1391",
    "98ff5edffa",
    "a40ed229dc",
    "a61e14658f",
    "b22c21b31a",
    "b7dd477732",
    "b87a0c042b",
    "bc4b63938f",
    "c200d286d8",
    "c286b6ea11",
    "c4eca14c89",
    "c8c80caccb",
    "cc3db2d126",
    "ceb59f73df",
    "d079069770",
    "d33d5df6ac",
    "d448b47f04",
    "d48d6737ab",
    "d552953496",
    "e192d051eb",
    "e8dcb80028",
    "f3d852a116",
    "f9adb0fd7d",
    "fb2c2e267e",
    "fdf2078bde",
}
LATER_FILED = 120  # days after the end of the right in which `later` looks for a report of the company
PAID_WITHIN, NEAR_END = 540, 45  # days from the sale to the filing, and from the end to the vote
REDEEMED = re.compile(
    r"(?i)exercised (?:their|the|its) (?:\w+ )?(?:right|option)|(?:elected|elect) to redeem"
    r"|(?:were|was) (?:redeemed|tendered)|properly (?:tendered|exercised|redeemed)"
    r"|tendered for redemption|redeemed "
)
GAP_CLOSES = "median_sale_within_0.3%"  # answers whether the gap closes; no part of a lead
NO_PROOF = (  # stands in the first line of a lead
    "No proof, only a reason to test the rule on new cases: the study in its first form is void, as its "
    "rules were changed on 2026-12-24, before any quote but after 49 trust values had been compared with "
    "what was paid later"
)
MUCH_ADDED = 0.005  # values that carry more interest of our own than this are left out in a second reading
MAX_REFUSED = 20  # requests refused in one run: more isn't about single shares, so the fetch stops
MAX_NEVER = 0.20  # share of events without any quote: above it the study is unusable
SANE = (0.5, 3.0)  # middle price over trust value: outside, the symbol belongs to something else
WORST = -0.10  # return of a trade that can't be sold, or the worst one seen if that is lower
MIN_T, MIN_TRADES = 2.5, 100
CALLS_PER_MINUTE = 50
OLD_QUOTE = 60  # minutes: older quotes count, but the result is also shown without them
ATTEMPTS, PAUSE = 20, 15  # seconds between two tries if another job holds the registry
MAIN = "spac_trust_value"

Back = Callable[[date, int], date]  # the n-th session before a day

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
MARKET = re.compile(
    r"(?i)closing (?:sale |bid )?prices?|last (?:reported )?sales? price|market price|trading price"
    r"|\bclosed at\b|\bclosing (?:trad|quot|sale|share|stock|per)\w*"
    r"|quoted (?:sales? |closing )?prices?|last quoted|bid prices?|\bhigh and low\b"
    r"|volume[- ]weighted|\bvwap\b"
    r"|last (?:reported )?(?:trade|sold)\b|\btrad(?:ed|ing) at (?:\$|a |prices? |or )"
    r"|\$\s?[\d.]+ per share on (?:the )?(?:nasdaq|nyse|new york)"
    r"|\bin the public market\b|\brange of \$"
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


def most_common(found: list[Any]) -> Any:
    """The value named most often; between equals, the one named first."""
    return Counter(found).most_common(1)[0][0] if found else None


SENTENCE = re.compile(r"(?<!Inc)(?<!Corp)(?<!Co)(?<!Ltd)(?<!No)(?<!Mr)\. (?=[A-Z“•●·(\[])")
# "before taxes", "without giving effect to interest that may be withdrawn for taxes", "less any owed taxes"
BEFORE_TAX = re.compile(
    r"(?i)(?<!income )(?<!loss )(?<!income \()(?<!loss \()"
    r"\b(before|prior to|without|not net|gross|excluding|exclusive|less"
    r"|not (?:\w+ )?(?:reflect|includ|deduct|account|take|adjust)\w*)\b([^.;)]{0,140}?)\btax(?!\w*-free)"
)


# "subject to adjustment for taxes payable", "which includes interest income available to us to pay taxes"
TAX_INSIDE = re.compile(
    r"(?i)subject to (?:adjustment|reduction|deduction|the [^.;]{0,40}right to withdraw)[^.;]{0,140}\btax"
    r"|which includes (?:up to )?(?:\$[\d.,]+)?[^.;]{0,60}interest [^.;]{0,80}to pay (?:[\w ]{0,30})tax"
)


# Remarks that stand further behind the number, often in the next sentence. "Such amount, less any owed but
# unpaid taxes" doesn't count if the filing goes on "There are currently no owed but unpaid income taxes"
TAX_BEHIND = re.compile(
    r"(?i)such amount, less any owed[^.;]{0,60}\btax(?!.{0,300}\bno owed but unpaid)"
    r"|before the payment of tax|in the future to pay tax|\bminus (?:any )?(?:\w+ )?taxes payable"
    r"|which amount includes(?![^.;]{0,160}\b(?:excludes|net of|less)\b)[^.;]{0,120}\btax"
    r"|prior to giving effect[^.;]{0,80}\btax|prior to the deduction[^.;]{0,140}\btax"
    r"|subject to (?:the|any) (?:release|interest)[^.;]{0,120}\btax"
    r"|(?:not|without) taking into account (?:the removal|any subsequent withdrawal)[^.;]{0,140}\btax"
    r"|without taking into account any interest, tax|before (?:taking into account )?\(i\)[^.;]{0,140}\btax"
    r"|expects to retain interest[^.;]{0,120}\btax"
)
# "assuming no additional tax payments are made out of the Trust Account, the price is ..."
TAX_AHEAD = re.compile(r"(?i)\bno (?:additional |further )?tax payments are made")
ANOTHER_VALUE = re.compile(r"\$\s?1\d\.\d\d(?!\d|\s?[mb]illion)")


def tax_behind(after: str) -> bool:
    """A remark within 300 characters, before the next value a share."""
    m = TAX_BEHIND.search(ANOTHER_VALUE.split(after)[0])
    return bool(m and m.start() < 300)


def is_before_tax(words: str) -> bool:
    """The number still holds money that will go to taxes."""
    if TAX_INSIDE.search(words):
        return True
    for m in BEFORE_TAX.finditer(words):
        lead, middle = m[1].lower(), m[2]
        if re.search(
            r"(?i)meeting|combination|consummation|excise|allocation|previously released|released earlier",
            middle,
        ):
            continue
        # "without interest and taxes", "excluding interest to be used for taxes": too low, not too high
        if "interest" not in middle.lower() or (
            lead not in ("excluding", "exclusive")
            and re.search(r"(?i)remov|withdraw|releas|used|available|deduct|to pay", middle)
        ):
            return True
    return False


def record_date(text: str, filed: date) -> date | None:
    """The day on which the holders entitled to vote are counted."""
    found = []
    for m in re.finditer(r"(?i)record date", text):
        near = [
            (min(abs(d.start() + at - m.start()), abs(d.end() + at - m.start())), day_of(d))
            for at in [max(0, m.start() - 130)]
            for d in DATE.finditer(text[at : m.end() + 100])
        ]
        near = [(n, d) for n, d in near if d and 0 <= (filed - d).days <= 100]
        if near:
            found.append(min(near)[1])
    return cast("date | None", most_common(found))


@dataclass(frozen=True)
class Mention:
    """One number that a filing states as the trust money of a share."""

    value: float
    since: date | None  # None: a forecast for the meeting or the payout, which already holds the interest
    dated: bool  # the words name the day
    current: bool  # "in comparison to the current redemption price of ..."
    weak: bool  # pro forma, or for a day after the vote
    before_tax: bool
    words: str
    at: int  # position in the text
    forecast: bool  # for the meeting, also if it repeats the trust money of a past day

    @property
    def meant(self) -> date:
        """The day the number is meant for: a forecast is for a later day than any other number."""
        return date.max if self.forecast or self.since is None else self.since


CURRENT = re.compile(r"(?i)current (?:redemption|conversion) (?:price|amount) of (?:approximately )?$")
# what a later meeting or the end would pay after further payments, and what earlier holders were paid
LATER = re.compile(r"(?i)subsequent liquidation|if [^.]{0,80}extension [^.]{0,40}(?:approved|completed)")
EARLIER = re.compile(
    r"(?i)redeemed (?:an aggregate of )?[\d,]{6,}|exercised their|were redeemed|was redeemed"
)
PAID = re.compile(
    r"(?i)elected to redeem (?:their [\w ]{0,30}shares for cash|an aggregate|[\d,]{5,})"
    r"|(?:holding|holders of|aggregate of) [\d,]{6,}[^.]{0,120}(?:elected|exercised|tendered|redeemed)"
    r"|(?:paid|released|removed|withdrawn) from the trust|the company paid"
    r"|represents the redemption of|redemptions? (?:of|by) [^.]{0,120}\bon " + DATE.pattern
)
# a risk named in every report: what holders would get if the SPAC had to give up, often the first deposit
RISK = re.compile(r"(?i)only receive|receive only|under the terms of our current|upon our dissolution")


# money that isn't in the trust yet: "assuming one three-month extension", "including the contributions"
TO_BE_PAID = re.compile(
    r"(?i)\b(assum\w+|includ\w+|giving effect|taking into account|accounting for|after|plus|reflect\w*"
    r"|together with|increased by)\b[^.;$]{0,120}?\b(?:extensions?|contributions?|deposits?)\b"
)
# "if the sponsor makes the monthly contributions, the price would be"
IF_PAID = re.compile(
    r"(?i)\b(?:if|assuming) [^.]{0,400}\b(?:makes?|made|deposits?|contributes?)\b[^.]{0,60}"
    r"\b(?:contributions?|deposits?|payments?)\b"
)
# interest still to come is in the number already
INTEREST_INSIDE = re.compile(
    r"(?i)(?:includ\w+|plus|assum\w+)[^.;$]{0,60}(?:accrued|anticipated|expected|estimated|future|additional)"
    r"[^.;$]{0,30}\binterest|assum\w+[^.;$]{0,20}interest accrues|amount expected to be in"
)
# the same in words that no remark in brackets needs: "which was $42.8 million and estimated interest income"
COMING = re.compile(
    r"(?i)\b(?:estimated|anticipated|expected|projected|forecast\w*|future|additional)\b[^.;$]{0,30}\binterest"
    r"|\bestimates for interest|\binterest\b[^.;$]{0,40}\bto be (?:earned|accrued)"
)
# "interest earned through the meeting", "through March 20, 2023", "through that date"
INTEREST_UNTIL = re.compile(
    r"(?i)\binterest\b[^.;$]{0,60}?\b(?:through|until|up to) (?:"
    r"(?P<that>that|such) (?:date|time|day)|(?:the|our) (?:(?:date|time|day) of (?:the |our )?)?(?:\w+ ){0,3}"
    r"(?:meeting|closing|redemption|consummation|combination|merger)|" + DATE.pattern + ")"
)
MEETING = re.compile(
    r"(?i)\b(?:the|our) (?:\w+ ){0,3}(?:meeting|closing|redemption|consummation|combination)\b"
)
# "without additional interest", "net of any additional interest"
LEFT_OUT = re.compile(
    r"(?i)\b(?:without|not|no|exclud\w+|exclusive|net of|before|prior to|less|remov\w+|deduct\w+)\b"
    r"[^.;$()]{0,60}$"
)
# "on or around March 10, 2023 at a redemption price of $", "$10.30 a share as of March 10, 2023"
DAY_AHEAD = re.compile(
    r"(?i)\b(?:as of|at|by|on(?: or (?:around|about))?) " + DATE.pattern + r"(?P<gap>[^.$]{0,80})$"
)
DAY_BEHIND = re.compile(r"(?i)^[^$.]{0,60}?\b(?:as of|at|by|on(?: or (?:around|about))?) " + DATE.pattern)
# "based on the approximate amount of $42.8 million held in the trust account as of March 31, 2019"
BASIS = re.compile(
    r"(?i)(?:as of|\bon|\bat)(?: the close of business on)?(?: the record date,?(?: which was)?)? "
    + DATE.pattern
)
BASIS_NOW = re.compile(r"(?i)based (?:up)?on the (?:current|amount currently)")


def holds_unpaid_money(left: str, right: str) -> bool:
    """The words of the number itself, before it or in its remark behind, name a payment still to come."""
    if IF_PAID.search(left):
        return True
    for words in (left.rsplit("$", maxsplit=1)[-1][-160:], right.split("$", maxsplit=1)[0]):
        for m in TO_BE_PAID.finditer(words):
            if not re.search(
                r"(?i)\b(?:without|before|not|excluding|prior to)\s+(?:\w+\s+)?$", words[: m.start()]
            ):
                return True
    return False


def holds_coming_interest(words: str, filed: date) -> bool:
    """Interest that wasn't earned yet on the day of the filing is in the number."""
    for m in [*COMING.finditer(words), *INTEREST_UNTIL.finditer(words)]:
        if LEFT_OUT.search(words[: m.start()]):
            continue
        if m.re is INTEREST_UNTIL:
            days = list(DATE.finditer(words[: m.end()]))
            named = m["that"] or DATE.search(m[0])
            last = day_of(days[-1]) if days else None
            # "that date" is the meeting's if the meeting is named after the last day
            meeting = m["that"] and days and MEETING.search(words, days[-1].end(), m.start())
            if named and last and last <= filed and not meeting:
                continue  # earned already
        return True
    return False


def for_a_later_day(left: str, right: str, filed: date) -> bool:
    """The number is tied to a day after the filing. A forecast for a meeting that names its day isn't meant
    here: it can repeat the trust money of a past day (`basis`)."""
    ahead, behind = DAY_AHEAD.search(left), DAY_BEHIND.search(right)
    forecast = FORECAST.search(left + "$" + right)
    if ahead and (not forecast or len(ahead["gap"]) <= 20):
        d = day_of(cast("re.Match[str]", DATE.search(ahead[0])))
        if d and d > filed:
            return True
    d = day_of(cast("re.Match[str]", DATE.search(behind[0]))) if behind and not forecast else None
    return bool(d and d > filed)


def basis(own: str, filed: date, record: date | None) -> date | None:
    """The past day of the trust money from which a forecast for the meeting is worked out. A forecast
    without one, or with the interest to come inside, has none and doesn't grow."""
    if INTEREST_INSIDE.search(own) or not re.search(r"(?i)trust", own):
        return None
    past = [d for d in map(day_of, BASIS.finditer(own)) if d and 0 <= (filed - d).days <= STATED]
    if record and re.search(r"(?i)\b(?:on|as of|at) (?:the |such )?record date", own):
        past.append(record)
    if BASIS_NOW.search(own):
        past.append(filed)
    return max(past, default=None)


FORECAST = re.compile(
    r"(?i)at the time of|will be (?:approximately|redeemed)|(?:expected|anticipated) to be approx"
)


def another_day(left: str, right: str, filed: date, last: date) -> bool:
    """The number is a forecast for a day after `last` (it holds money that isn't in the trust yet), or it
    is said to be old."""
    tied = re.search(rf"(?i)^[^$.]{{0,60}}?\b(?:on|by|as of|at|until|through) {DATE.pattern}", right)
    days = [day_of(m) for m in DATE.finditer(left[-90:] + (tied[0] if tied else ""))]
    if any(d and d > last for d in days):
        return True
    said = [day_of(m) for m in re.finditer(rf"(?i)\b(?:as of|at) {DATE.pattern}", left + "$" + right)]
    old = [d for d in (max((d for d in said if d), default=None), days[-1] if tied else None) if d]
    return any((filed - d).days > STATED for d in old)


def not_ours(left: str, right: str, wide: str, near: str) -> bool:
    """The words show another kind of number: a share's price, a deposit, a payment long made."""
    own = left + "$" + right
    if re.search(r"(?i)liquidation preference", own) or (
        re.search(r"(?i)conversion price", own) and not re.search(r"(?i)trust account|\bIPO\b", own)
    ):
        return True
    # what the offering paid in, without what it has earned
    if re.search(r"(?i)\binitially\b", near) or re.search(
        r"(?i)^[^.$]{0,60}?\bplus (?:any |the |a )?(?:pro rata )?(?:portion of )?interest", right
    ):
        return True
    if CURRENT.search(near):  # the rest of such a sentence speaks about other numbers
        return False
    if LATER.search(wide) or EARLIER.search(wide) or PAID.search(own):
        return True
    if re.search(r"(?i)less than|below|exercise price|at least|equals? or|exceed|purchase price", near):
        return True
    return not (
        re.search(r"(?i)approximately|estimated|anticipated|expected|would (?:have )?be|purposes", near)
        and re.search(
            r"(?i)trust account|(?:redemption|conversion|liquidation) (?:price|amount)|per-share price", wide
        )
    )


def mention(
    value: float, before: str, after: str, at: int, filed: date, meeting: date | None, record: date | None
) -> Mention | None:
    """Reads the words around a number; None if they show that it isn't today's trust money of a share."""
    wide, near = before[-260:], before[-90:]
    left, right = SENTENCE.split(before[-600:])[-1], SENTENCE.split(after[:300])[0]
    if (
        not re.search(r"(?i)per[- ](?:\w+ ){0,5}(?:share|unit)", wide + after[:40])
        or another_day(left, right, filed, meeting or filed)
        or not_ours(left, right, wide, near)
        or holds_unpaid_money(left, right)
    ):
        return None
    own, current = left + "$" + right, bool(CURRENT.search(near))
    since, dated = value_date(own, wide + "$" + after[:180], filed, record)
    if current:  # the same sentence often names a forecast for a later meeting as well
        since, dated = filed, True
    beside = right.split("$", maxsplit=1)[0]
    if holds_coming_interest(beside if current else own, filed) or for_a_later_day(left, right, filed):
        since = None
    if RISK.search(own) and (current or not dated):
        return None
    # what the trust would hold after payments still to come, or at a closing later than the vote
    later = re.search(
        r"(?i)^[^.$]{0,60}?\bat (?:the )?(?:time of )?(?:the )?(?:anticipated )?closing\b"
        r"|assum[^.]{0,40}contributions|through the extended date|contributions through",
        own if "contribution" in own.lower() else right,
    )
    # a remark belongs to the number next to it. "Trust money less taxes payable was $10.73" is after
    # taxes, "$10.73, less any owed taxes" before
    ahead, behind = re.sub(r"(?i)\bless\b", "", left.split("$")[-1]), right.split("$")[0]
    return Mention(
        value,
        since,
        dated,
        current,
        bool(later or re.search(r"(?i)pro forma", own)),
        bool(TAX_INSIDE.search(right))
        or tax_behind(after)
        or bool(TAX_AHEAD.search(ANOTHER_VALUE.split(before)[-1][-300:]))
        or is_before_tax(behind)
        or (is_before_tax(ahead) and not re.search(r"(?i)\b(?:after|net of)\b[^.;]{0,60}\btax", behind)),
        before[-260:] + f"${value:g}" + after[:180],
        at,
        not current and bool(FORECAST.search(own)),
    )


def value_date(own: str, wide: str, filed: date, record: date | None) -> tuple[date | None, bool]:
    """The day a stated trust value belongs to, and whether the words name it. The newest day in the
    number's own sentence counts, the record date and "current" included; then the words around it; else
    the day of the filing. None for a forecast for the meeting or the payout, unless it only repeats the
    trust money of a past day."""
    if re.search(r"(?i)at the time of", own):
        return basis(own, filed, record), True
    if re.search(r"(?i)will be (?:approximately|redeemed)|(?:expected|anticipated) to be approx", own):
        return basis(own, filed, record), False
    for words in (own, wide):
        fine = [d for d in (day_of(m) for m in DATE.finditer(words)) if d and 0 <= (filed - d).days <= STATED]
        if record and re.search(r"(?i)\b(?:on|as of|at) (?:the |such )?record date", words):
            fine.append(record)
        if re.search(r"(?i)\bcurrent (?:redemption|conversion|per)", words):
            fine.append(filed)
        if fine:
            return max(fine), True
    return filed, False


def trust_value(text: str, filed: date, meeting: date | None = None) -> Mention | None:
    """Trust money per share as the company states it, with its day and the words around it. `meeting` is
    the last day that a forecast may name."""
    record = record_date(text, filed)
    found = []
    for m in re.finditer(r"(?<![A-Z])\$\s?(\d{1,2}\.\d{1,4})(?![\d,]|\s?[mb]illion)", text):
        if VALUE[0] <= float(m[1]) <= VALUE[1]:
            found.append(
                mention(
                    float(m[1]),
                    text[max(0, m.start() - 600) : m.start()],
                    text[m.end() : m.end() + 700],
                    m.start(),
                    filed,
                    meeting,
                    record,
                )
            )
    return best_mention([m for m in found if m])


TWO_PRICES = 0.99  # two numbers for one day at most this far apart are two answers to the same question


def best_mention(found: list[Mention]) -> Mention | None:
    taxed = {m.value for m in found if m.before_tax and m.value != 10.0}
    # the same number without the remark elsewhere in the filing is still the number before taxes
    clean = [m for m in found if all(abs(m.value - v) > 0.006 for v in taxed)]
    if taxed:
        # a number after taxes is a little lower, and not from an older report
        day = max(m.meant for m in found if m.before_tax)
        clean = [
            m
            for m in clean
            if m.dated
            and 0.97 * max(taxed) <= m.value < max(taxed)
            and m.meant.toordinal() > day.toordinal() - 31
        ]
    pool = clean or [m for m in found if m.before_tax]
    pool = [m for m in pool if m.current] or [m for m in pool if not m.weak] or pool
    # $10.00 is also the price of every offering: it counts only where nothing else is named
    pool = [m for m in pool if m.value != 10.0] or pool
    if not pool:
        return None
    value = most_common([m.value for m in pool])
    # a number for a later day beats the one named most often
    newest = max((m.meant for m in pool if m.dated), default=None)
    own = [m.meant for m in pool if m.dated and m.value == value]
    if newest and own and newest > max(own):
        value = most_common([m.value for m in pool if m.dated and m.meant == newest])
    # two numbers for the same named day: the lower one counts, so that a discount isn't read into a price.
    # Further below stand other things: the first deposit, what was paid at an earlier vote. "10.2" beside
    # "10.26" is the same number cut short
    days = {m.since for m in pool if m.dated and m.value == value}
    close = [
        m.value
        for m in pool
        if m.dated
        and m.since in days
        and m.value >= TWO_PRICES * value
        and not f"{value:g}".startswith(f"{m.value:g}")
    ]
    value = min([value, *close])
    mine = [m for m in pool if m.value == value]
    return max(mine, key=lambda m: (m.dated, m.meant, m.since or date.max))


MONEY = re.compile(r"\$\s?(\d{1,3}(?:,\d{3}){2,3}(?:\.\d\d?)?|\d{1,4}(?:\.\d+)?\s(?:million|billion))")
SHARES = re.compile(r"(\d{1,3}(?:,\d{3}){1,3})\s(?:[\w\u2019'-]+ ){0,6}?(?:shares|stock)\b")


def trust_ratio(text: str, value: float, at: int) -> float | None:
    """Trust money named next to the value, divided by a number of public shares named in the filing: the
    ratio closest to the value. None if the filing names no pair within 8%."""
    money = []
    for m in MONEY.finditer(text, max(0, at - 450), at + 450):
        if re.search(r"(?i)trust", text[max(0, m.start() - 160) : m.end() + 100]):
            number, _, unit = m[1].replace(",", "").partition(" ")
            money.append(float(number) * {"million": 1e6, "billion": 1e9}.get(unit.strip(), 1))
    shares = {
        float(m[1].replace(",", ""))
        for m in SHARES.finditer(text)
        if re.search(
            r"(?i)public (?:shares|stock)|initial public|subject to possible|\bipo\b",
            text[max(0, m.start() - 60) : m.end() + 80],
        )
    }
    ratios = [m / n for m in money for n in shares if m > 1e6 and n > 1e5]
    best = min(ratios, key=lambda q: abs(q / value - 1), default=None)
    return best if best and abs(best / value - 1) <= 0.08 else None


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


def read_vote(text: str, filed: date, bank: Back) -> dict[str, Any]:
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
    derived = bank(meet, 2) if meet else None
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


def read_notice(text: str, filed: date, back: Back) -> dict[str, Any]:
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
    """GET from EDGAR with a generic name, one request at a time over all threads. A refusal (403, 429 or the
    page about too many requests) ends the program after that one request: asking on makes it last longer,
    and it must never look like "there is no such filing". Other faults are tried once more."""

    def __init__(self, until: pd.Timestamp, per_second: float = SEC_PER_SECOND) -> None:
        self.client = httpx.Client(headers={"User-Agent": AGENT}, timeout=60, follow_redirects=True)
        self.limiter, self.lock, self.until = IntervalLimiter(per_second), threading.Lock(), until
        self.stopped = ""

    def stop(self, why: str) -> NoReturn:
        self.stopped = why
        raise SystemExit(why)

    def get(self, url: str, ask: dict[str, Any] | None = None) -> tuple[int, bytes]:
        """Status and content, at most SEC_BYTES of it. The lock is held until the answer is there, so no
        other thread asks while one is being refused."""
        with self.lock:
            for pause in (SEC_PAUSE, 0):
                if self.stopped:
                    raise SystemExit(self.stopped)
                if pd.Timestamp.now(tz=NY) >= self.until:
                    raise OutOfTimeError
                self.limiter.acquire()
                try:
                    with self.client.stream("GET", url, params=ask) as r:
                        got = b""
                        for part in r.iter_bytes():
                            got += part
                            if len(got) >= SEC_BYTES:
                                break
                        if r.status_code in (403, 429) or any(words in got for words in SEC_REFUSES):
                            self.stop(f"the SEC refuses requests ({r.status_code}): try another day")
                        if r.status_code in (200, 404):
                            return r.status_code, got
                except httpx.TransportError:
                    pass
                time.sleep(pause)
            self.stop("the SEC doesn't answer: nothing is concluded from that; start again later")

    def search(self, ask: dict[str, Any]) -> dict[str, Any]:
        status, got = self.get(SEARCH, ask)
        try:
            answer = json.loads(got)
            found: dict[str, Any] = answer["hits"]
        except (ValueError, KeyError, TypeError):
            self.stop(f"the search at the SEC gave no list ({status})")
        if answer.get("timed_out") or (answer.get("_shards") or {}).get("failed"):
            self.stop("the list from the SEC's search is not whole: start again later")
        return found

    def document(self, cik: int, name: str) -> str | None:
        """None only if the SEC says that there is no such document."""
        filing, file = name.split(":")
        status, got = self.get(f"{ARCHIVE}/{cik}/{filing.replace('-', '')}/{file}")
        if status == 404:
            return None
        raw = got.decode("utf-8", errors="replace")
        # each filing was found by the words "trust account"; the pages of the SEC itself are small
        words = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]*>", " ", raw) if len(raw) < 200_000 else "trust"
        if "trust" not in words.lower() or re.search(r"(?i)<title>[^<]*\bSEC\.gov\b", raw[:20_000]):
            self.stop("the SEC sent a page that isn't a filing: not stored, start again later")
        return raw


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
        old = gzip.decompress(path.read_bytes()).decode("utf-8")
        text = without_prices(old)  # the list of words that give away a price has grown since
        if text == old:
            return text
    else:
        raw = sec.document(cik, name)
        if raw is None:
            return None
        text = plain(raw)
        path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    part.write_bytes(gzip.compress(text.encode("utf-8"), 5))
    part.replace(path)
    return text


def read_one(kind: str, filed: date, text: str | None, back: Back, bank: Back) -> dict[str, Any]:
    if text is None:
        return {"how": "no document"}
    out = read_vote(text, filed, bank) if kind == "vote" else read_notice(text, filed, back)
    # shares are paid out weeks after such a notice; a vote's forecast is for the meeting
    last = (out["meeting"] or out["end"]) if kind == "vote" else filed + timedelta(days=AHEAD["end"])
    text = re.sub(r"(?i)\bper\s?-\s?share", "per-share", text)
    stated = trust_value(text, filed, last)
    return {
        **out,
        "value": stated.value if stated else None,
        "value_words": stated.words if stated else "",
        # the price in a notice is for the day of the payout, so it doesn't grow unless it names a day
        "since": stated.since if stated and (kind == "vote" or stated.dated) else None,
        "before_tax": bool(stated and stated.before_tax),
        "ratio": trust_ratio(text, stated.value, stated.at) if stated else None,
        "symbol": share_symbol(text),
    }


def calendars() -> tuple[Back, Back]:
    """Sessions of the exchange, and those on which shares are delivered."""
    return sessions_back(MarketCalendar()), sessions_back(MarketCalendar(), bank=True)


def bank_holiday(d: date) -> bool:
    """Columbus Day and Veterans Day: the exchange is open, but banks are closed and no share is delivered.
    A Veterans Day on a Sunday is kept on Monday, one on a Saturday isn't kept."""
    columbus = d.month == 10 and d.weekday() == 0 and 8 <= d.day <= 14
    return columbus or (d.month == 11 and (d.day == 11 or (d.day == 12 and d.weekday() == 0)))


def sessions_back(calendar: MarketCalendar, *, bank: bool = False) -> Back:
    """Counts sessions backwards; with `bank` only those on which shares are delivered."""
    days = calendar.sessions(date(2015, 12, 1), date(2026, 12, 22))
    if bank:
        days = [d for d in days if not bank_holiday(d)]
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
    back, bank = calendars()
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
            return {
                **r,
                **read_one(r["kind"], date.fromisoformat(r["filed"]), text, back, bank),
                "parser": version,
            }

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


def fill_symbols(sec: Sec, *, again: bool = False) -> None:
    """Symbols that a proxy statement leaves out: from the company's own newest earlier 8-K, 10-Q or 10-K.
    With `again`, those that weren't found are asked for once more: until 2026-12-24 a document that the SEC
    refused looked like one without a symbol."""
    path, asked_path = OWN / "symbols.json", OWN / "symbols_asked.json"
    known: dict[str, str | None] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    asked = json.loads(asked_path.read_text(encoding="utf-8")) if asked_path.exists() else []
    before = sum(v is None for v in known.values())
    e = events(read_filings(OWN), *calendars())
    for r in e[e["symbol"].isna()].to_dict("records"):
        key = f"{r['cik']}:{r['end']}"
        if key in known and not (again and known[key] is None and key not in asked):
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
        write(path, json.dumps(known))
        if again:
            asked.append(key)
            write(asked_path, json.dumps(asked))
    if again:
        print(f"without a symbol: {before} before, {sum(v is None for v in known.values())} now")


def parser_hash() -> str:
    """SHA-256 of the functions that read filings: another reading rule never mixes with old rows."""
    source = Path(__file__).read_text(encoding="utf-8").replace("\r\n", "\n")
    part = source[
        source.index("# ---------------------------------------------------------------- reading a") :
    ]
    part = part[: part.index("# ---------------------------------------------------------------- SEC\n")]
    constants = repr((VALUE, AHEAD, STATED, MONTHS, MARKET.pattern, DATE.pattern))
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


def number(name: Any) -> str:
    """The SEC's number of a filing, without the name of its file; nothing if there is no filing."""
    return name.split(":")[0] if isinstance(name, str) else ""


def settlement(d: date) -> int:
    """Days of delivery from a trade to the one on which the shares arrive."""
    return 3 if d < date(2017, 9, 5) else 2 if d < date(2024, 5, 28) else 1


def last_covered(end: date, back: Back, bank: Back) -> date:
    """Last session on which a buyer still receives the shares by the end of the right."""
    for n in range(8):
        d = back(end, n)
        # the shares arrive on the k-th day of delivery after the trade; it must not come after the end
        if d < bank(bank(end, 0), settlement(d) - 1):
            return d
    raise AssertionError


def events(x: pd.DataFrame, back: Back, bank: Back) -> pd.DataFrame:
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
            sell = last_covered(r["end"], back, bank) if kind == "vote" else back(r["end"], 0)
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
    sound = accepted(x)
    decided = [b or s for b, s in zip(e["buy"], e["sell"], strict=True)]
    for prefix, days in (("", decided), ("sale_", list(e["sell"]))):
        known = [known_value(sound, c, d) for c, d in zip(e["cik"], days, strict=True)]
        for k in ("value", "since", "before_tax", "value_words", "ratio", "value_id"):
            e[prefix + k] = [v.get(k) for v in known]
    # trust money over public shares can be a few words away from the right pair, so a lower number only
    # makes the value unsure: no purchase on it, as with a value before taxes
    ratio = pd.to_numeric(e["ratio"]).fillna(math.inf)
    e["unsure"] = e["before_tax"].astype(bool) | (ratio < AGREE * pd.to_numeric(e["value"]))
    e["unsure"] |= e["value_id"].map(number).isin(UNSURE)
    e["tax_open"] = False  # needs the texts: see event_list
    symbols = []
    for c, d in zip(e["cik"], decided, strict=True):
        mine = x[(x["cik"] == c) & x["symbol"].notna()]
        mine = mine[np.array([f < d for f in mine["filed"]], dtype=bool)]
        symbols.append(None if mine.empty else mine["symbol"].iloc[-1])
    e["symbol"] = symbols
    return e.sort_values(["sell", "cik"]).reset_index(drop=True)


def fits(value: float, day: date, last: float, then: date) -> bool:
    """Trust money a share doesn't shrink, and interest with payments adds only so much a year. A number
    for an earlier day than the last one is compared the other way round."""
    if day < then:
        value, day, last, then = last, then, value, day
    return FALL * last <= value <= last * (1 + RISE[0] + RISE[1] * (day - then).days / 365)


def accepted(x: pd.DataFrame) -> pd.DataFrame:
    """All stated trust values, with a mark on those that fit the last accepted one of the same company.

    If a company's next value fits a refused one, the older ones were misread: from that filing on, the
    new level counts. Only older filings are used. Values read by eye are taken as read.
    """
    out = x[x["value"].notna()].sort_values(["filed", "id"])
    good: dict[Any, bool] = {}
    for _, mine in out.groupby("cik", sort=True):
        last: tuple[float, date] | None = None
        refused: tuple[float, date] | None = None
        doubted = date.min
        for i, r in mine.iterrows():
            now = (float(r["value"]), r["since"] or r["filed"])
            again = refused is not None and r["filed"] > doubted and fits(*now, *refused)
            good[i] = number(r["id"]) not in MISREAD and (
                number(r["id"]) in READ or last is None or again or fits(*now, *last)
            )
            if good[i]:
                last, refused = (now if last is None or again or now[1] >= last[1] else last), None
            elif number(r["id"]) not in MISREAD:
                refused, doubted = now, r["filed"]
    return out.assign(good=pd.Series(good, dtype=bool))


def known_value(stated: pd.DataFrame, cik: int, day: date) -> dict[str, Any]:
    """The newest trust value a share that the company filed on an earlier day, at most 60 days old. None if
    that one is refused: an older one isn't used against a newer doubt."""
    mine = stated[(stated["cik"] == cik) & ~stated["id"].map(number).isin(MISREAD)]
    mine = mine[np.array([0 < (day - f).days <= OLD_VALUE for f in mine["filed"]], dtype=bool)]
    if mine.empty or not mine["good"].iloc[-1]:
        return {"before_tax": False, "value_words": ""}
    good = mine[mine["good"]]
    r = good.iloc[
        int(np.argmax([(s or f).toordinal() for s, f in zip(good["since"], good["filed"], strict=True)]))
    ]
    return {
        **{k: r[k] for k in ("value", "since", "before_tax", "value_words", "ratio")},
        "value_id": r["id"],
    }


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


# "including interest not previously released to the Company to pay its taxes": will tax money still leave?
STILL_INSIDE = re.compile(
    r"(?i)not (?:previously|yet|previously or yet) (?:been )?(?:released|distributed|withdrawn)"
    r"[^.;]{0,120}\btax"
)
TAX_SETTLED = re.compile(
    r"(?i)(?:net of|less|after|deduct|excluding|excludes)[^.;$]{0,80}\btax|no owed but unpaid"
    r"|\btaxes? (?:owed|post)"
)


def tax_open(text: str, value: float) -> bool:
    """The words around the value name interest not yet released for taxes, and nowhere what is left after."""
    near = [
        text[max(0, m.start() - 300) : m.end() + 300]
        for m in re.finditer(r"\$\s?(\d{1,2}\.\d{1,4})(?![\d,])", text)
        if abs(float(m[1]) - value) < 0.0005
    ]
    return any(STILL_INSIDE.search(w) for w in near) and not any(TAX_SETTLED.search(w) for w in near)


def leave_out_open_taxes(e: pd.DataFrame, folder: Path) -> pd.DataFrame:
    """Values that may still hold tax money count like values before taxes: an event with such a value at the
    purchase isn't bought, and a newer one at the sale isn't used. Known at the purchase, each at its time."""

    def is_open(name: Any, value: Any) -> bool:
        if not isinstance(name, str):
            return False
        packed = (folder / "text" / (name.replace(":", "_") + ".gz")).read_bytes()
        return tax_open(gzip.decompress(packed).decode("utf-8"), float(value))

    def marks(ids: str, values: str) -> pd.Series:
        return pd.Series([is_open(n, v) for n, v in zip(e[ids], e[values], strict=True)], index=e.index)

    at_purchase, at_sale = marks("value_id", "value"), marks("sale_value_id", "sale_value")
    return e.assign(
        tax_open=at_purchase,
        unsure=e["unsure"].astype(bool) | at_purchase,
        sale_before_tax=e["sale_before_tax"].astype(bool) | at_sale,
    )


def event_list(folder: Path) -> pd.DataFrame:
    e = leave_out_open_taxes(events(read_filings(folder), *calendars()), folder)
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
        "| Year of the sale | Votes | Payouts | With value and symbol | Of these, time to buy "
        "| Of these, value sure |",
        "|---|---|---|---|---|---|",
    ]
    year = pd.Series([d.year for d in e["sell"]], index=e.index)
    for y in [*sorted(set(year)), None]:
        part = e if y is None else e[year == y]
        good = usable(part)
        timely = good[good["buy"].notna()]
        lines.append(
            f"| {y or 'All'} | {int((part['kind'] == 'vote').sum()):,} | "
            f"{int((part['kind'] == 'end').sum()):,} | {len(good):,} | {len(timely):,} | "
            f"{int((~timely['unsure']).sum()):,} |"
        )
    good = usable(e)
    timely = good[good["buy"].notna()]
    lines += ["", f'Not sure because of "taxes open": {int(timely["tax_open"].sum()):,} of {len(timely):,}.']
    return lines


def sample(folder: Path, seed: int = 20261224, n: int = 30) -> None:
    e = usable(event_list(folder)).sample(n, random_state=seed)
    for r in e.to_dict("records"):
        number, file = r["id"].split(":")
        print(f"\n{r['name']} | {r['kind']} {r['how']} | filed {r['filed']} | right ends {r['end']}")
        print(
            f"  sell {r['sell']} | {r['symbol']} | {r['value']} since {r['since']}"
            f" | trust / shares {r['ratio']}"
            f"{' | BEFORE TAX' if r['before_tax'] else ' | UNSURE' if r['unsure'] else ''}"
        )
        print(f"  {ARCHIVE}/{r['cik']}/{number.replace('-', '')}/{file}")
        print(f"  END: {r['words'][:350]}\n  VALUE: {r['value_words']}")


def doubts(folder: Path) -> None:
    """For the eye: refused values, rises of more than 8% within a year, and values that trust money
    divided by public shares contradicts."""
    x = accepted(read_filings(folder))
    for _, mine in x.groupby("cik", sort=True):
        last = None
        for r in mine.to_dict("records"):
            off = r["ratio"] / r["value"] - 1 if pd.notna(r["ratio"]) else 0.0
            up = last is not None and r["value"] > 1.08 * last["value"]
            soon = last is not None and (r["filed"] - last["filed"]).days <= 365
            why = [
                w
                for w, yes in (("REFUSED", not r["good"]), ("RISE", up and soon), ("RATIO", abs(off) > 0.005))
                if yes
            ]
            if why:
                before = f"{last['value']} on {last['filed']}" if last else "nothing"
                print(
                    f"\n{' '.join(why)} {r['name']} {r['filed']}: {r['value']} after {before}, "
                    f"trust / shares {r['ratio']} | {r['id']}\n  {r['value_words']}"
                )
            last = r if r["good"] else last


# ---------------------------------------------------------------- quotes
def moments(calendar: MarketCalendar, day: date) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Open of the session, and ten minutes before its close."""
    opens, closes = calendar.open_close(day)
    return opens, closes - pd.Timedelta(minutes=10)


def wanted(e: pd.DataFrame, back: Back) -> pd.DataFrame:
    """Quotes to fetch: the sale, two sessions earlier, and the purchase."""
    rows = []
    for i, r in usable(e).iterrows():
        days = {"sell": r["sell"], "two_before": back(r["sell"], 2)}
        if r["buy"] is not None:
            days["buy"] = r["buy"]
        rows += [{"event": i, "what": w, "day": d, "symbol": r["symbol"]} for w, d in days.items()]
    return pd.DataFrame(rows)


def standing(got: list[dict[str, Any]], stop: pd.Timestamp) -> dict[str, Any]:
    """The quote that stands at `stop`; `got` starts with the newest. A share whose bid or ask is gone has no
    quote, even if an earlier one was complete. Only crossed quotes (bid above ask) are passed over."""
    row: dict[str, Any] = {"bid": None, "ask": None, "time": None, "age_s": None, "skipped": 0, "why": "none"}
    for n, q in enumerate(got):
        bid, ask = q["bp"], q["ap"]
        row |= {"time": q["t"], "age_s": (stop - pd.Timestamp(q["t"])).total_seconds(), "skipped": n}
        if bid <= 0 or ask <= 0:
            return row | {"why": "no bid" if bid <= 0 else "no ask"}
        if bid <= ask:
            return row | {"bid": bid, "ask": ask, "why": "quoted"}
        row["why"] = "crossed"
    return row


def quiet(now: pd.Timestamp, calendar: MarketCalendar) -> bool:
    """New York time: hours that belong to paper trading, the backups and the research agent."""
    minute = now.hour * 60 + now.minute
    if 105 <= minute < 150 or 1200 <= minute < 1320:  # 01:45 to 02:30, 20:00 to 22:00
        return True
    return 540 <= minute < 1065 and bool(calendar.sessions(now.date(), now.date()))  # 09:00 to 17:45


def whole_lines(path: Path) -> tuple[list[dict[str, Any]], int]:
    """The stored rows, and the length of the file without a last line that a stop cut off."""
    data = path.read_bytes() if path.exists() else b""
    size = data.rfind(b"\n") + 1
    return [json.loads(line) for line in data[:size].splitlines()], size


def alpaca() -> AlpacaHttp:
    keys = load_secrets()
    return AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60),  # type: ignore[arg-type]
        retries=6,
        timeout=60,
    )


def new_york() -> pd.Timestamp:
    return pd.Timestamp.now(tz=NY)


def fetch_quotes(
    e: pd.DataFrame,
    until: str,
    client: Callable[[], AlpacaHttp] = alpaca,
    clock: Callable[[], pd.Timestamp] = new_york,
) -> None:
    """The quote that stands ten minutes before the close. Prints counts, never a price. Stops at the next
    `until` and at the start of a quiet hour. A request refused for its share is left out, not stored, and
    named at the end: `study` refuses until it is settled (amendment, point 4)."""
    calendar, now = MarketCalendar(), clock()
    if quiet(now, calendar):
        raise SystemExit(
            "not now: 09:00 to 17:45 on trading days, 20:00 to 22:00 and 01:45 to 02:30 are taken"
        )
    end = pd.Timestamp(f"{now.date()} {until}", tz=NY)
    if end <= now:
        end = pd.Timestamp(f"{now.date() + timedelta(days=1)} {until}", tz=NY)
    path = OWN / "quotes.jsonl"
    rows, size = whole_lines(path)
    if path.exists() and path.stat().st_size > size:  # the cut line is asked for again
        with path.open("r+b") as f:
            f.truncate(size)
    done = {(r["symbol"], r["day"]) for r in rows}
    todo = wanted(e, sessions_back(calendar)).drop_duplicates(["symbol", "day"])
    todo = todo[[(s, str(d)) not in done for s, d in zip(todo["symbol"], todo["day"], strict=True)]]
    print(len(done), "stored,", len(todo), "to fetch", flush=True)
    http, refused = client(), 0
    with path.open("a", encoding="utf-8") as f:
        for n, r in enumerate(todo.to_dict("records"), 1):
            now = clock()
            if now >= end or quiet(now, calendar):
                print(f"stopped by the clock after {n - 1}; start it again to go on")
                break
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
                    refused += 1
                    if not str(error).startswith("Alpaca HTTP 4") or refused > MAX_REFUSED:
                        raise  # not about one share: a key, the network, the request itself
                    print(f"REFUSED, not stored: {r['symbol']} {r['day']}: {error}", flush=True)
                    continue
                got = []
            f.write(json.dumps({"symbol": r["symbol"], "day": str(r["day"]), **standing(got, stop)}) + "\n")
            f.flush()
            if n % 100 == 0:
                print(f"{now:%H:%M:%S} {n} of {len(todo)}", flush=True)
    if refused:
        print(f"{refused} requests REFUSED (named above): see the amendment, point 4")


# ---------------------------------------------------------------- study
def grown(value: float, since: date | None, day: date, rate: float) -> float:
    """Trust value on `day`: the stated one plus bill interest less tax since the day it belongs to."""
    if since is None:
        return value
    return value * (1 + KEEP * rate * max((day - since).days, 0) / 365)


def tables(e: pd.DataFrame, q: pd.DataFrame, bills: pd.Series, back: Back) -> pd.DataFrame:
    """By event: trust value, gaps (positive: the price is below the trust value) and the trade."""
    q = q.dropna(subset=["bid", "ask"])
    quote = {(r["symbol"], r["day"]): (r["bid"], r["ask"]) for r in q.to_dict("records")}
    old = {(r["symbol"], r["day"]) for r in q.to_dict("records") if r["age_s"] > 60 * OLD_QUOTE}
    rows = []
    for r in usable(e).to_dict("records"):
        added: list[float] = []  # interest of our own in the trust value, as a part of it

        def at(
            day: date | None, r: dict[Any, Any] = r, added: list[float] = added
        ) -> tuple[float, float, float]:
            """Trust value known on `day`, bid and ask; no quote if it can't be this share's."""
            if day is None:
                return math.nan, math.nan, math.nan
            rate = float(bills[bills.index < str(day)].iloc[-1]) / 100
            # a filing after the purchase can state a newer value; the sale is judged against that one
            newer = day == r["sell"] and pd.notna(r["sale_value"]) and not r["sale_before_tax"]
            value, since = (r["sale_value"], r["sale_since"]) if newer else (r["value"], r["since"])
            v = grown(value, since or None, day, rate)
            added.append(v / value - 1)
            bid, ask = quote.get((r["symbol"], str(day)), (None, None))
            if bid is None or ask is None or not SANE[0] <= (bid + ask) / 2 / v <= SANE[1]:
                return v, math.nan, math.nan
            return v, float(bid), float(ask)

        (v, bid, ask), (v0, bid0, ask0) = at(r["sell"]), at(r["buy"])
        v2, bid2, _ = at(back(r["sell"], 2))
        rate = float(bills[bills.index < str(r["sell"])].iloc[-1]) / 100
        days = (r["sell"] - r["buy"]).days if r["buy"] else 0
        extra = (ask0 - bid0) / 2 + (ask - bid) / 2
        # quotes at the purchase and at the sale: how many there are, and how many are old
        used = [(r["symbol"], str(d)) for d, b in ((r["buy"], bid0), (r["sell"], bid)) if not math.isnan(b)]
        rows.append(
            {
                "cik": r["cik"],
                "name": r["name"],
                "kind": r["kind"],
                "sell": str(r["sell"]),
                "trust_value": v,  # at the sale
                "gap": v / bid - 1,
                "gap_two_before": v2 / bid2 - 1,
                "gap_buy": v0 / ask0 - 1,
                "unsure": bool(r["unsure"]),
                "much_added": max(added) > MUCH_ADDED,
                "quotes": len(used),
                "old_quotes": sum(k in old for k in used),
                "never": all(math.isnan(b) for b in (bid, bid0, bid2)),
                "spread": ask / bid - 1,
                "1x": bid / ask0 - 1 - rate * days / 365,
                "2x": (bid - extra) / ask0 - 1 - rate * days / 365,
            }
        )
    t = pd.DataFrame(rows)
    t["bought"] = (t["gap_buy"] >= MIN_GAP) & ~t["unsure"]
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
        # a sample can happen to miss the rare share that can't be sold: one more of them must not decide
        "after_one_more_loss_pct": 100 * (d["2x"].sum() + min(WORST, d["2x"].min())) / (n + 1),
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
    solid = bought[~bought["much_added"]]
    fresh = bought[bought["old_quotes"] == 0]
    extra: dict[str, Any] = {
        "events": len(t),
        "never_quoted_share": float(t["never"].mean()),
        "no_bid_at_sale": int(t["gap"].isna().sum()),
        "judged_events": len(bought),
        "median_gap_pct": 100 * median_gap(bought["gap"]),
        "median_gap_quoted_only_pct": 100 * float(bought["gap"].median()),
        "median_gap_votes_pct": 100 * median_gap(parts["votes"]["gap"]),
        "median_gap_payouts_pct": 100 * median_gap(parts["payouts"]["gap"]),
        "all_events_median_gap_pct": 100 * median_gap(t["gap"]),
        "all_events_median_gap_quoted_only_pct": 100 * float(t["gap"].median()),
        "value_unsure": int(t["unsure"].sum()),
        "without_much_added_interest": {**describe(solid), "median_gap_pct": 100 * median_gap(solid["gap"])},
        "old_quotes_share": float(t["old_quotes"].sum() / max(t["quotes"].sum(), 1)),
        "without_old_quotes": {**describe(fresh), "median_gap_pct": 100 * median_gap(fresh["gap"])},
        "median_gap_two_before_pct": 100 * median_gap(t["gap_two_before"]),
        "median_gap_at_purchase_pct": 100 * float(t["gap_buy"].median()),
        "share_sold_within_stop_line": float((bought["gap"] <= MAX_MEDIAN).mean()),
        "median_spread_pct": 100 * float(t["spread"].median()),
        "median_gap_by_year_pct": {
            y: 100 * median_gap(g["gap"]) for y, g in bought.groupby(bought["sell"].str[:4])
        },
        "bought_by_year": {str(y): int(n) for y, n in bought.groupby(bought["sell"].str[:4]).size().items()},
    }
    return rows, daily, extra


def judge(rows: dict[str, dict[str, float]], extra: dict[str, Any]) -> dict[str, bool]:
    return limits(rows["all"], extra)


def limits(trades: dict[str, float], extra: dict[str, Any]) -> dict[str, bool]:
    r = {
        **dict.fromkeys(
            (
                "net_t",
                "net2_pct",
                "without_best_pct",
                "first_half_pct",
                "second_half_pct",
                "after_one_more_loss_pct",
            ),
            -1.0,
        ),
        **trades,
    }
    checks = {
        "usable": extra["never_quoted_share"] <= MAX_NEVER,
        GAP_CLOSES: extra["median_gap_pct"] <= 100 * MAX_MEDIAN,
        # false if the median is too wide only because of shares without a quote, or nothing can be judged
        "missing_quotes_dont_decide": extra["median_gap_pct"] <= 100 * MAX_MEDIAN
        or extra["median_gap_quoted_only_pct"] > 100 * MAX_MEDIAN,
        "at_least_100_trades": r["trades"] >= MIN_TRADES,
        "net_t_at_least_2.5": r["net_t"] >= MIN_T,
        "cost_stress": r["net2_pct"] > 0,
        "both_halves": r["first_half_pct"] > 0 and r["second_half_pct"] > 0,
        "without_best_5%": r["without_best_pct"] > 0,
        "one_more_loss": r["after_one_more_loss_pct"] > 0,
    }
    return {name: bool(good) for name, good in checks.items()}


def for_a_lead(checks: dict[str, bool]) -> dict[str, bool]:
    """What a lead needs. The median isn't part of it: it answers whether the gap closes, while the trades
    are paid from real quotes, so a trust value read too high can widen the median but can't earn anything."""
    return {name: good for name, good in checks.items() if name != GAP_CLOSES}


def verdict(checks: dict[str, bool], *, median_first: bool = False) -> str:
    """With `median_first` in the order before the second amendment, for the report alone."""
    if not checks["usable"]:
        return "UNUSABLE: TOO MANY EVENTS WITHOUT ANY QUOTE"
    if not checks["missing_quotes_dont_decide"]:
        return "UNDECIDED: MISSING QUOTES DECIDE"
    if all((checks if median_first else for_a_lead(checks)).values()):
        return "LEAD"
    return "THE GAP CLOSES, NO SHORT TRADE" if checks[GAP_CLOSES] else "CLOSED: THE GAP STAYS OPEN"


# ---------------------------------------------------------------- the reading check
def values_at_sale(e: pd.DataFrame, bills: pd.Series, back: Back) -> pd.DataFrame:
    """Every event that could be bought, with the trust value that `study` will use at its sale. No quote."""
    none = pd.DataFrame(columns=["symbol", "day", "bid", "ask", "age_s"])
    good = usable(e).reset_index(drop=True)
    good["at_sale"] = tables(e, none, bills, back)["trust_value"].to_numpy()
    return good[good["buy"].notna() & ~good["unsure"]].reset_index(drop=True)


def paid(text: str, sell: date, end: date) -> list[tuple[float, str]]:
    """Prices a share that a later filing says were paid at the redemption around `end`, with their words."""
    found = []
    for m in re.finditer(r"\$\s?(\d{1,2}\.\d{1,6})(?![\d,]|\s?[mb]illion)", text):
        before, after = text[max(0, m.start() - 700) : m.start()], text[m.end() : m.end() + 200]
        days = [d for d in map(day_of, DATE.finditer(before + after)) if d]
        if (
            VALUE[0] <= float(m[1]) <= VALUE[1]
            and REDEEMED.search(before[-400:] + after)
            and re.search(
                r"(?i)per[- ](?:\w+ ){0,5}share|price of (?:approximately )?$", before[-80:] + after[:60]
            )
            and any(sell <= d <= end + timedelta(days=NEAR_END) for d in days)
        ):
            found.append((float(m[1]), f"{before[-420:]}[[${m[1]}]]{after[:120]}"))
    return found


def sums(text: str, sell: date, end: date) -> list[str]:
    """Passages of a later filing with a number of shares and the money paid for them, without a price."""
    out = []
    for m in REDEEMED.finditer(text):
        words = text[max(0, m.start() - 350) : m.end() + 350]
        after = text[m.start() : m.end() + 350]
        days = [d for d in map(day_of, DATE.finditer(words)) if d]
        if (
            re.search(r"\$\s?[\d,.]{4,}", after)
            and re.search(r"[\d,]{6,}", text[max(0, m.start() - 150) : m.end() + 350])
            and any(sell <= d <= end + timedelta(days=NEAR_END) for d in days)
        ):
            out.append(words)
    return out


def event_key(cik: int, end: date) -> str:
    return hashlib.sha256(f"{cik}:{end}".encode()).hexdigest()[:10]


def value_hash() -> str:
    """SHA-256 of all that decides a trust value: the functions as they stand, and their constants. A reading
    check holds for this version alone."""
    parts = (
        read_one,
        calendars,
        bank_holiday,
        sessions_back,
        read_filings,
        number,
        settlement,
        last_covered,
        events,
        fits,
        accepted,
        known_value,
        one_per_symbol,
        tax_open,
        leave_out_open_taxes,
        event_list,
        usable,
        grown,
        tables,
        values_at_sale,
        trust_value,
    )
    constants = [READ, MISREAD, UNSURE, FALL, AGREE, RISE, KEEP, OLD_VALUE, SAME_VOTE, HOLD, START, END, SANE]
    constants += [STILL_INSIDE.pattern, TAX_SETTLED.pattern]
    text = "\n".join([parser_hash(), *(inspect.getsource(part) for part in parts), repr(constants)])
    return hashlib.sha256(text.replace("\r\n", "\n").encode()).hexdigest()


def to_check(e: pd.DataFrame) -> pd.DataFrame:
    """The events of the reading check in the drawn order: can be bought, value sure, not read before."""
    good = e[e["buy"].notna() & ~e["unsure"].astype(bool)]
    fresh = [event_key(c, d) not in READ_BEFORE for c, d in zip(good["cik"], good["end"], strict=True)]
    good = good[np.array(fresh, dtype=bool)]
    return good.iloc[np.random.default_rng(CHECK_SEED).permutation(len(good))]


def draw_hash(e: pd.DataFrame) -> str:
    """SHA-256 of the keys in the drawn order, for the line of the entry."""
    d = to_check(usable(e))
    keys = [event_key(c, day) for c, day in zip(d["cik"], d["end"], strict=True)]
    return hashlib.sha256(" ".join(keys).encode()).hexdigest()


def check_line(e: pd.DataFrame, compared: str, high: str) -> str:
    """The line for the entry: it names the draw and the version it was made with."""
    return (
        f"Reading check done (seed {CHECK_SEED}, draw {draw_hash(e)[:12]}, values {value_hash()[:12]}): "
        f"{compared} values compared, {high} more than 0.3% too high."
    )


def reading_fault(e: pd.DataFrame, entry: str) -> str:
    """Why the entry's line with the result of the reading check isn't accepted; nothing if it is. It must
    stand there once, for this draw and this version, with enough values and few enough too high. A second
    result in any form refuses it, and so does a comment or a code block around it."""
    results = len(re.findall(r"(?i)reading[\s*_`]+check[\s*_`]+done(?:.|\n){0,80}?\d", entry))
    if results != 1:
        return (
            f"{results} results stand in the entry, one is needed" if results else "no line in the entry yet"
        )
    said = re.sub(r"(?s)<!--.*?(?:-->|\Z)|<(pre|code)\b.*?(?:</\1>|\Z)", "", entry)
    said = re.sub(r"(?ms)^ {0,3}(```|~~~).*?(?:^ {0,3}\1|\Z)", "", said)
    m = re.search(
        r"(?m)^Reading check done \(seed (\d+), draw (\w+), values (\w+)\): "
        r"(\d+) values compared, (\d+) more than 0\.3% too high\.\s*$",
        said,
    )
    if not m:
        return "the line stands in a comment, in a code block or not in the form that `redemption` prints"
    faults = {
        "it is for another seed": m[1] != str(CHECK_SEED),
        "it is for another draw: the events or the list of those read before have changed": m[2]
        != draw_hash(e)[:12],
        "it was made with another version of the rules that decide a value": m[3] != value_hash()[:12],
        f"only {int(m[4])} values compared, {CHECK_EVENTS} are needed": int(m[4]) < CHECK_EVENTS,
        f"{int(m[5])} values too high, at most {MAX_TOO_HIGH} may be": int(m[5]) > MAX_TOO_HIGH,
    }
    return next((why for why, wrong in faults.items() if wrong), "")


def drawn(folder: Path, first: int, n: int) -> tuple[pd.DataFrame, int]:
    """The events of the reading check from place `first` on, and how many it is drawn from."""
    bills = pd.read_parquet(BILLS)["bill_13w"].rename(index=str)
    e = to_check(values_at_sale(event_list(folder), bills, calendars()[0]))
    return e.iloc[first : first + n], len(e)


def later_filings(folder: Path) -> pd.DataFrame:
    """Every filing whose text is stored with its company number: the collected ones and the fetched ones."""
    x = pd.read_parquet(folder / "filings.parquet")[["cik", "id", "filed"]]
    rows = [
        {"cik": r["cik"], "id": i, "filed": day}
        for r in whole_lines(folder / "later.jsonl")[0]
        for i, day in r["reports"]
    ]
    if rows:
        x = pd.concat([x, pd.DataFrame(rows)]).drop_duplicates("id")
    x["filed"] = [date.fromisoformat(str(d)[:10]) for d in x["filed"]]
    return x.sort_values(["filed", "id"])


def passages(folder: Path, later: pd.DataFrame, r: dict[Any, Any]) -> tuple[dict[float, str], list[str]]:
    """What the company's later stored filings say was paid at this event: prices, and shares with money."""
    prices: dict[float, str] = {}
    without: list[str] = []
    mine = later[
        (later["cik"] == r["cik"])
        & (later["filed"] > r["sell"])
        & (later["filed"] <= r["sell"] + timedelta(days=PAID_WITHIN))
    ]
    for f in mine.to_dict("records"):
        path = folder / "text" / (f["id"].replace(":", "_") + ".gz")
        if path.exists():
            text, source = gzip.decompress(path.read_bytes()).decode("utf-8"), f"{f['filed']} {f['id']}"
            for price, words in paid(text, r["sell"], r["end"]):
                prices.setdefault(price, f"{source}: {words}")
            without += [f"{source}: {words}" for words in sums(text, r["sell"], r["end"])]
    return prices, without


def redemption(folder: Path, first: int = 0, n: int = CHECK_EVENTS) -> None:
    """Reading check: trust values at the sale against what was paid later, from stored filings only. The
    order is drawn once; whoever checks reads the words, since a passage can speak about another vote."""
    events_, size = drawn(folder, first, n)
    later, have = later_filings(folder), 0
    for place, r in enumerate(events_.to_dict("records"), first + 1):
        prices, without = passages(folder, later, r)
        have += bool(prices or without)
        print(
            f"\n{place}. {r['name']} | cik {r['cik']} | {r['kind']} | right ends {r['end']}, sale {r['sell']}"
            f" | value {r['at_sale']:.4f}"
        )
        for price, words in prices.items():
            print(f"  {100 * (r['at_sale'] / price - 1):+.2f}% against ${price}: {words}")
        for words in without[:3]:
            print(f"  shares and money, to be divided by hand: {words}")
    asked = {(int(r["cik"]), r["end"]): r["reports"] for r in whole_lines(folder / "later.jsonl")[0]}
    here = [asked.get((c, str(d))) for c, d in zip(events_["cik"], events_["end"], strict=True)]
    print(f"\n{have} of {len(events_)} with a passage in a stored filing, to be read; drawn from {size}")
    print(f"{sum(a is not None for a in here)} asked before, {here.count([])} of them without a report")
    print(
        "when 100 are compared, the entry gets this line, once: "
        + check_line(event_list(folder), "<n>", "<n>")
    )


def fetch_later(folder: Path, sec: Sec, compared: set[int], first: int = 0, n: int = CHECK_EVENTS) -> None:
    """For the events of the reading check that aren't compared yet (by their place): one search and at most
    three reports of the company from the weeks after the vote. SEC only, no price. Stops at the clock time
    of `sec`, and at the first refusal. An event is stored in one line after its last report, also if there
    was none, and isn't asked for again; one that was cut off is."""
    path, calls = folder / "later.jsonl", 0
    fetched, size = whole_lines(path)
    if path.exists() and path.stat().st_size > size:  # the cut line is asked for again
        with path.open("r+b") as f:
            f.truncate(size)
    have = {(int(r["cik"]), r["end"]) for r in fetched}
    try:
        for place, r in enumerate(drawn(folder, first, n)[0].to_dict("records"), first + 1):
            if place in compared or (r["cik"], str(r["end"])) in have:
                continue
            ask = {
                "q": '"trust account"',
                "ciks": f"{r['cik']:010d}",
                "forms": "8-K,10-Q,10-K",
                "startdt": str(r["sell"] + timedelta(days=1)),
                "enddt": str(r["end"] + timedelta(days=LATER_FILED)),
            }
            hits = sorted(sec.search(ask)["hits"], key=lambda h: str(h["_source"]["file_date"]))
            calls += 1
            reports = []
            for h in [h for h in hits if h["_source"].get("file_type") in {"8-K", "10-Q", "10-K"}][:3]:
                calls += 1
                if stored_text(sec, folder, r["cik"], h["_id"]) is not None:
                    reports.append([h["_id"], h["_source"]["file_date"]])
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"cik": r["cik"], "end": str(r["end"]), "reports": reports}) + "\n")
    except OutOfTimeError:
        print("stopped by the clock; start it again to go on")
    print(calls, "calls")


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
    """Stops unless this version read the filings, and the entry holds their coverage table and the result
    of the reading check."""
    if set(x["parser"]) != {parser_hash()}:
        raise SystemExit("the filings were read by another version of this script")
    written = {line.strip() for line in entry.splitlines()}
    if not all(line in written for line in coverage(e, x)):
        raise SystemExit("the entry doesn't hold the coverage table: add it and commit")
    if fault := reading_fault(e, entry):
        raise SystemExit(f"the reading check isn't accepted: {fault}")


def checked_events() -> tuple[str, pd.DataFrame]:
    commit = committed()
    if (OWN / "ran.txt").exists():
        raise SystemExit("this study has already run: see `report`")
    if research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    e, x = event_list(OWN), read_filings(OWN)
    ready(e, x, Path(__file__).resolve().parents[1].joinpath(f"{ENTRY}.md").read_text(encoding="utf-8"))
    return commit, e


def read_quotes(e: pd.DataFrame, back: Back) -> pd.DataFrame:
    rows, _ = whole_lines(OWN / "quotes.jsonl")
    if not rows:
        raise SystemExit("run quotes first")
    q = pd.DataFrame(rows)
    have = set(zip(q["symbol"], q["day"], strict=True))
    w = wanted(e, back)
    if not all((s, str(d)) in have for s, d in zip(w["symbol"], w["day"], strict=True)):
        raise SystemExit("quotes are incomplete: run quotes again")
    return q


def study() -> None:
    commit, e = checked_events()
    back = sessions_back(MarketCalendar())
    gamma = load("dealer_gamma", "2026-12-23-dealer-gamma.py")
    # everything is worked out first: a fault up to `start_once` prints no result and doesn't use up the run
    t = tables(e, read_quotes(e, back), pd.read_parquet(BILLS)["bill_13w"].rename(index=str), back)
    rows, daily, extra = experiment(t)
    text = result(commit, rows, extra)
    gamma.start_once(OWN, commit)
    t.to_parquet(OWN / "table.parquet")
    save(OWN, daily, text)
    try:
        finish(OWN)
    finally:
        report(OWN)


def write(path: Path, text: str) -> None:
    """Whole or not at all."""
    part = path.with_suffix(".tmp")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def save(folder: Path, daily: pd.DataFrame, text: str) -> None:
    daily.to_parquet(folder / "daily.parquet")
    write(folder / "result.json", text)


def result(commit: str, rows: dict[str, dict[str, float]], extra: dict[str, Any]) -> str:
    """The content of result.json: everything the registration needs, with the run's id."""
    config = {
        "journal": ENTRY,
        "start": str(START),
        "end": str(END),
        "hold": HOLD,
        "min_gap": MIN_GAP,
        "max_median": MAX_MEDIAN,
        "keep": KEEP,
        "old_value": OLD_VALUE,
        "rise": RISE,
        "min_t": MIN_T,
        "min_trades": MIN_TRADES,
        "worst": WORST,
        "script": script_hash(),
    }
    checks = judge(rows, extra)
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()
    content = {
        "run_id": new_run_id(digest),
        "registered": False,
        "commit": commit,
        "config": config,
        "verdict": verdict(checks),
        "old_order": verdict(checks, median_first=True),
        "rows": rows,
        # what the registry judges a lead by; the median stands beside it
        "checks": for_a_lead(checks),
        GAP_CLOSES: checks[GAP_CLOSES],
        "extra": extra,
    }
    return json.dumps(content, indent=1, default=float)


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
    names = {f"{MAIN}_votes": daily["votes"], f"{MAIN}_payouts": daily["payouts"]}
    for attempt in range(1, ATTEMPTS + 1):
        try:
            runs = Registry(system.research.registry).runs()
            if runs.empty or r["run_id"] not in set(runs["run_id"]):
                options.register(
                    MAIN,
                    "spac:trust_value",
                    r["config"],
                    {"rows": r["rows"], "verdict": r["verdict"], "old_order": r["old_order"], **r["extra"]},
                    r["checks"],
                    daily[["1x", "2x"]],
                    names,
                    {},
                    daily,
                    r["run_id"],
                )
            break
        except sqlite3.OperationalError as error:
            print(f"registry: {error} (attempt {attempt} of {ATTEMPTS})", flush=True)
            if attempt == ATTEMPTS:
                raise
            time.sleep(PAUSE)
    write(path, json.dumps({**r, "registered": True}, indent=1))


def report(folder: Path) -> None:
    path = folder / "result.json"
    if not path.exists():
        started = (folder / "ran.txt").exists()
        raise SystemExit("the run was started but has no result" if started else "no result yet")
    r = json.loads(path.read_text(encoding="utf-8"))
    if r["verdict"] == "LEAD":
        only = (
            ""
            if r["old_order"] == "LEAD"
            else " ONLY BY THE NEW ORDER (median first: " + r["old_order"] + ")"
        )
        print(f"LEAD{only}. {NO_PROOF}")
    print(pd.DataFrame(r["rows"]).T.round(3).to_string())
    print(json.dumps(r["extra"], indent=1))
    for name, good in r["checks"].items():
        print(f"{'holds' if good else 'FAILS':6} {name}")
    print(f"{'yes' if r[GAP_CLOSES] else 'NO':6} {GAP_CLOSES} (no part of a lead)")
    print(f"in the old order (median first): {r['old_order']}")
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


def stated(
    text: str, filed: date = date(2023, 3, 2), meeting: date | None = None
) -> tuple[float, date | None, bool] | None:
    m = trust_value(text, filed, meeting)
    return (m.value, m.since, m.before_tax) if m else None


def check_values() -> None:
    """The kinds of misreading that the audit of 2026-12-23 found, with made-up numbers."""
    filed, march = date(2023, 3, 2), date(2023, 3, 1)
    asof = "As of March 1, 2023, the pro rata portion of the Trust Account was approximately "
    assert stated(asof + "$10.30 per share.") == (10.30, march, False)
    # taxes still to be paid: the number counts only if the filing names none after taxes
    gross = asof + "$10.50 per share (before taking into account the removal of interest to pay our taxes). "
    assert stated(gross) == (10.50, march, True)
    assert stated(gross + "The trust account holds approximately $10.50 per share.") == (10.50, march, True)
    assert stated(gross + asof + "$10.40 per share.") == (10.40, march, False)
    assert stated(gross + asof + "$9.95 per share.") == (10.50, march, True)  # too far off
    assert stated(asof + "$10.50 per share, less any owed but unpaid taxes.") == (10.50, march, True)
    assert stated(asof.replace("was", "less taxes payable was") + "$10.40 per share.") == (
        10.40,
        march,
        False,
    )
    two = "$10.50 per share before deducting taxes, and approximately $10.40 per share after deducting taxes."
    assert stated(asof + two) == (10.40, march, False)
    assert stated(asof + "$10.50 per share, subject to adjustment for taxes payable.") == (10.50, march, True)
    part = "$10.50 per share, which includes up to $0.3 of interest income available to us to pay taxes."
    assert stated(asof + part) == (10.50, march, True)
    # the remark stands behind the number, often in the next sentence
    for remark in (
        "Such amount, less any owed but unpaid taxes on the funds, will be paid promptly.",
        "The Redemption Amount is after $100,000 of expenses, but before the payment of taxes.",
        "It includes interest to be distributed to us in the future to pay taxes.",
        "The price, minus taxes payable, is paid at once.",
        "This is the price, which amount includes interest not previously released to us to pay taxes.",
        "This is prior to giving effect to the use of interest for the payment of taxes.",
        "This is prior to the deduction of amounts not previously released to us to pay taxes.",
        "This is subject to the release of funds not previously released to us to pay our taxes.",
        "This is subject to any interest that may be released to us to pay income taxes.",
        "Not taking into account the removal of interest that we may use to pay our taxes.",
        "Not taking into account any subsequent withdrawal for our taxes payable.",
        "Without taking into account any interest, tax estimates and other factors.",
        "This is before taking into account (i) the removal of interest to pay taxes.",
        "The Company expects to retain interest earned to pay its tax obligations.",
    ):
        assert stated(asof + "$10.50 per share. " + remark) == (10.50, march, True), remark
    owed = "$10.50 per share. Such amount, less any owed but unpaid taxes on the funds, will be paid. "
    none = "There are currently no owed but unpaid income taxes on the funds."
    assert stated(asof + owed + none) == (10.50, march, False)
    spent = "$10.50 per share, which amount includes interest but excludes funds to be used to pay taxes."
    assert stated(asof + spent) == (10.50, march, False)
    assert stated(asof + "$10.40 per share. " + asof + owed) == (10.40, march, False)  # not its remark
    unpaid = "On March 1, 2023, assuming no additional tax payments are made out of the Trust Account, the "
    unpaid += "estimated per share redemption price is approximately $10.50."
    assert stated(unpaid) == (10.50, march, True)
    # a price for converting preferred shares, a forecast for a later day, a deposit, an old number
    assert stated("convertible at a conversion price of approximately $11.50 per share.") is None
    trust = "Based on funds in the trust account on March 1, 2023, the estimated per share conversion price "
    assert stated(trust + "would be approximately $10.30.") == (10.30, march, False)
    assert (
        stated("with a liquidation preference of approximately $10.50 per share held in trust account")
        is None
    )
    ahead = "the price per share from the Trust Account would be approximately $11.00 on November 1, 2023"
    assert stated(ahead, filed, date(2023, 3, 22)) is None
    assert stated(ahead.replace("November 1", "March 22"), filed, date(2023, 3, 22)) is not None
    assert stated("the Trust Account (initially anticipated to be $10.10 per share)") is None
    assert stated("redemption price of approximately $10.20 per share as of June 30, 2022.") is None
    assert (
        stated("we would redeem from the trust account a total of approximately $12.10 million per share")
        is None
    )
    # the newest day in the sentence counts, the record date included
    record = "The close of business on February 20, 2023 is the record date. "
    both = (
        "On the record date, after September 30, 2022, the per-share price was approximately $10.30 in the "
    )
    assert stated(record + both + "trust account.") == (10.30, date(2023, 2, 20), False)
    # a newer number beats the one named most often, and a pro forma one never beats a plain one
    old = "As of December 31, 2022, the redemption price was approximately $10.20 per share. "
    assert stated(old + old + asof + "$10.30 per share.") == (10.30, march, False)
    forma = "Pro forma, the redemption price is approximately $10.10 per share. "
    assert stated(forma + forma + old) == (10.20, date(2022, 12, 31), False)
    # trust money over public shares: 41.2 million / 4 million
    pair = (
        "4,000,000 public shares are outstanding. The Trust Account holds $41,200,000, approximately $10.30"
    )
    assert np.isclose(trust_ratio(pair, 10.30, pair.index("$10.30")), 10.30)
    assert trust_ratio(pair.replace("4,000,000", "5,000,000"), 10.30, 60) is None  # 8.24 is another pair
    for words in (
        "The last quoted price was $9.87.",
        "The quoted price of a share was $9.87.",
        "Shares cost between $9.87 and $9.99 in the public market.",
        "It traded at $9.87 then.",
    ):
        assert "9.87" not in plain(f"One. {words} Two. ")
    assert "trading at the close" in plain("Shares cease trading at the close of business.")


def check_reading() -> None:
    (back, bank), filed = calendars(), date(2023, 3, 2)
    text = plain(VOTE)
    assert "9.99" not in text  # a market price is never kept
    assert "10.25" in text
    r = read_one("vote", filed, text, back, bank)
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
    r = read_one("end", date(2022, 12, 7), plain(NOTICE), back, bank)
    assert (r["end"], r["how"], r["value"], r["since"]) == (date(2022, 12, 19), "trading", 10.07, None)
    r = read_notice(NOTICE.partition(" The Company anticipates")[0], date(2022, 12, 7), back)
    assert (r["end"], r["how"]) == (date(2022, 12, 19), "payment")  # the session before the payout
    assert stated("from the trust account approximately $10.00 per share") == (10.0, filed, False)
    later = (
        "from the trust account, the redemption price per share at the meeting for the merger or the "
        "subsequent liquidation will be approximately $10.20 per share, "
    )
    assert stated(later) is None
    now = later + "in comparison to the current redemption price of approximately $10.00 per share"
    assert stated(now) == (10.0, filed, False)
    assert stated("trust account; estimated redemption price of S$13.60 per share") is None
    paid = "redeemed 1,098,178 shares at a redemption price of approximately $10.15 per share"
    assert stated(paid) is None
    assert value_date("will be approximately $10.25 at the time of the meeting", "", filed, None)[0] is None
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
        name="x",
        id=[f"{i}" for i in range(len(x))],
        how="both",
        words="",
        value_words="",
        meeting=None,
        before_tax=False,
        ratio=None,
    )


def check_corrected_values() -> None:
    """The kinds of misreading found on 2026-12-24 by comparing 25 values with what was paid later."""
    filed, march = date(2023, 3, 2), date(2023, 3, 1)
    asof = "As of March 1, 2023, the pro rata portion of the Trust Account was approximately "
    # money not yet paid in: the number doesn't count, whatever word says so, and "before" isn't such a word
    now = asof + "$10.30 per share"
    for remark in (
        " (assuming one three-month extension).",
        ", including the contributions for the first month.",
        ", after giving effect to the deposit of $0.05 per share.",
    ):
        assert stated(now + remark) is None, remark
        assert stated(now + remark + " " + asof + "$10.25 per share.") == (10.25, march, False)
    full = "If the sponsor makes monthly contributions totaling $2,000,000, the trust account will pay "
    assert stated(full + "approximately $10.40 per share at the time of the meeting.") is None
    for remark in (", before giving effect to any deposits.", ", without taking into account any extension."):
        assert stated(now + remark) == (10.30, march, False), remark
    # two numbers for the same day: the lower one, even if the other is named more often
    assert stated(now + ". " + now + ". " + asof + "$10.28 per share.") == (10.28, march, False)
    assert stated(now + ". " + now + ". " + asof + "$10.15 per share.") == (10.30, march, False)
    assert stated(asof.replace("March 1", "February 1") + "$10.28 per share. " + now + ".") == (
        10.30,
        march,
        False,
    )
    # a forecast for the meeting that repeats the trust money of a past day grows from that day
    ask = "we estimate that the per-share price will be approximately $10.30 at the time of the meeting"
    held = ", based on the $42.8 million held in the trust account as of March 1, 2023"
    assert stated(ask + " from the trust account" + held + ".") == (10.30, march, False)
    assert stated("Based on the current amount in the trust account, " + ask + ".") == (10.30, filed, False)
    # a forecast stays one: the first deposit, forecast without a day, doesn't push it aside
    first = " The per-share liquidation price from the trust account will be approximately $10.10."
    assert stated(ask + " from the trust account" + held + "." + first) == (10.30, march, False)
    twice = now + ". " + now + ". " + asof
    assert stated(twice + "$11.30 per share.") == (10.30, march, False)  # and never a higher one
    assert stated(asof + "$10.26 per share. " + asof + "$10.2 per share.") == (10.26, march, False)
    assert stated(ask + " from the trust account.") == (10.30, None, False)
    assert stated(ask + held + " and including anticipated interest.") == (10.30, None, False)


def check_coming_interest() -> None:
    """A number that holds the interest still to come, or is for a later day, doesn't grow (2026-12-24)."""
    filed, march = date(2023, 3, 2), date(2023, 3, 1)

    def read(text: str) -> tuple[float, date | None, bool] | None:
        m = trust_value(text, filed, date(2023, 3, 20))
        return (m.value, m.since, m.before_tax) if m else None

    asof = "As of March 1, 2023, the pro rata portion of the Trust Account was approximately $10.30 per share"
    ask = "we estimate that the per-share price will be approximately $10.30 at the time of the meeting"
    held = "Based on the amount in the Trust Account as of March 1, 2023, which was $42,800,000"
    for remark in (
        " (including estimated interest income)",
        ", including interest earned through the date of the meeting",
        ", including interest earned through March 20, 2023",
        " and interest through the special meeting",
        ", together with projected interest income",
    ):
        assert read(asof + remark + ".") == (10.30, None, False), remark
    for remark in (
        " and estimated interest income and taxes post-March 1, 2023, ",
        ", and taking into account estimated interest income and taxes following that date, ",
        " and interest earned through the meeting, ",
    ):
        assert read(held + remark + ask + ".") == (10.30, None, False), remark
    # "that date" is the last one named: here the meeting's, there a past one
    until = ", including interest earned through that date"
    assert read("At the meeting on March 20, 2023, " + ask + until + ".") == (10.30, None, False)
    assert read(asof + until + ".") == (10.30, march, False)
    # a past day is named, but the meeting stands closer to "that date"
    assert read(held + ", " + ask + until + ".") == (10.30, None, False)
    assert read(asof + " at the time of the special meeting, including interest through that date.") == (
        10.30,
        None,
        False,
    )
    # interest that isn't in the number, or was earned already: it grows as before
    for remark in (
        " (without taking into account any additional interest)",
        ", excluding additional interest earned on the funds",
        " (net of any additional interest that may accrue)",
        ", including interest earned through March 1, 2023",
        ", including interest earned on the funds held in the Trust Account",
    ):
        assert read(asof + remark + ".") == (10.30, march, False), remark
    assert read(held + ", without estimated interest, " + ask + ".") == (10.30, march, False)
    # "current" price: only the words next to the number count
    ours = ", in comparison to the current redemption price of approximately $10.30 per share"
    other = "The Trust Account at the liquidation will be approximately $10.40 per share"
    inside = " (including estimated interest income)"
    assert read(other + inside + ours + inside + ".") == (10.30, None, False)
    assert read(other + inside + ours + ".") == (10.30, filed, False)
    # a day after the filing: the money of that day
    for words in (
        "The redemption price from the Trust Account is approximately $10.30 per share as of March 10, 2023.",
        "We expect to redeem the public shares from the Trust Account on or around March 10, 2023 at a "
        "per-share redemption price of approximately $10.30.",
        "The redemption price from the Trust Account as of March 10, 2023 of approximately $10.30 per share.",
    ):
        assert read("As of March 1, 2023, there was cash. " + words) == (10.30, None, False), words
    later = " to be held on March 20, 2023"
    assert read(held + ", " + ask + later + ".") == (10.30, march, False)


def check_chain() -> None:
    """Which stated values are accepted: against the last accepted one, on both sides."""
    d = date
    assert fits(11.20, d(2024, 1, 1), 10.00, d(2023, 1, 1))  # 2% and 10% for the year: at most 11.20
    assert not fits(11.21, d(2024, 1, 1), 10.00, d(2023, 1, 1))
    assert fits(9.90, d(2023, 1, 2), 10.00, d(2023, 1, 1))
    assert not fits(9.89, d(2023, 1, 2), 10.00, d(2023, 1, 1))
    assert fits(10.00, d(2023, 1, 1), 10.50, d(2023, 7, 1))  # older news, lower: 10.70 would still fit

    def chain(*values: float) -> list[bool]:
        x = pd.DataFrame(
            {"cik": 1, "value": values, "since": None, "id": [str(i) for i in range(len(values))]}
        )
        return list(accepted(x.assign(filed=[d(2023, 1 + i, 1) for i in range(len(x))]))["good"])

    assert chain(10.00, 10.10, 10.20) == [True, True, True]
    assert chain(10.00, 11.50, 10.10) == [True, False, True]  # one misread number is left out
    assert chain(11.50, 10.00, 10.10, 10.20) == [True, False, True, True]  # a wrong start doesn't last
    # one still valid reading must not be used against a newer doubt
    x = made_up_filings().head(2).assign(value=[10.20, 11.90])
    assert known_value(accepted(x), 1, d(2023, 3, 9))["value"] == 10.20
    assert "value" not in known_value(accepted(x), 1, d(2023, 3, 10))


def check_events() -> None:
    back, bank = calendars()
    assert back(date(2023, 3, 20), 0) == date(2023, 3, 20)
    assert back(date(2023, 3, 19), 0) == back(date(2023, 3, 20), 1) == date(2023, 3, 17)
    # delivery took three sessions, then two, then one
    assert last_covered(date(2017, 6, 15), back, bank) == date(2017, 6, 12)
    assert last_covered(date(2023, 3, 20), back, bank) == date(2023, 3, 16)
    assert last_covered(date(2023, 3, 19), back, bank) == date(2023, 3, 15)  # a Sunday: delivered by Friday
    assert last_covered(date(2024, 6, 13), back, bank) == date(2024, 6, 12)
    # banks are closed on Columbus Day and Veterans Day: no delivery, but the exchange is open
    assert last_covered(date(2023, 10, 9), back, bank) == date(2023, 10, 4)
    assert last_covered(date(2022, 10, 11), back, bank) == date(2022, 10, 6)
    assert last_covered(date(2021, 11, 12), back, bank) == date(2021, 11, 9)
    assert last_covered(date(2018, 11, 13), back, bank) == date(2018, 11, 8)  # kept on Monday the 12th
    assert last_covered(date(2023, 10, 11), back, bank) == date(2023, 10, 9)
    assert last_covered(date(2023, 10, 12), back, bank) == date(2023, 10, 10)
    assert bank(date(2023, 10, 11), 2) == date(2023, 10, 6)  # two business days before a meeting
    x = made_up_filings()
    e = one_per_symbol(events(x, back, bank)).set_index("cik")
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
    # at the sale the filing of March 15 is known, but 10.90 is more than 2% above 10.25
    assert pd.isna(e.loc[1, "sale_value"])
    newer = one_per_symbol(events(x.drop(index=2), back, bank)).set_index("cik")
    assert (newer.loc[1, "value"], newer.loc[1, "sale_value"]) == (10.20, 10.25)
    # a symbol that only a filing between the purchase and the sale names isn't known at the purchase
    late = x.assign(symbol=x["symbol"].mask(x.index < 2))
    assert pd.isna(one_per_symbol(events(late, back, bank)).set_index("cik").loc[1, "symbol"])
    # truncation: filings from the day of the purchase on change nothing about the event
    early = np.array([f < date(2023, 3, 9) for f in x["filed"]])
    later = x[(x["cik"] != 1).to_numpy() | early]
    cut = one_per_symbol(events(later, back, bank)).set_index("cik")
    assert list(cut.loc[1, ["end", "sell", "buy", "value"]]) == list(
        e.loc[1, ["end", "sell", "buy", "value"]]
    )


def check_trades() -> None:
    back, bank = calendars()
    e = one_per_symbol(events(made_up_filings(), back, bank))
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
    ).assign(age_s=3600.0)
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
    # by hand: 0.79 x 4% x 15 / 365 = 0.13% of our own interest
    assert not t.loc[1, "much_added"]
    aged = e.assign(since=date(2023, 1, 10))  # 65 days up to the sale: 0.56%
    assert tables(aged, q, bills, back).set_index("cik").loc[1, "much_added"]
    # an old quote counts like a new one, and is marked
    assert (t["old_quotes"] == 0).all()
    assert t["quotes"].to_dict() == {1: 2, 2: 1}  # nobody bids for the second at the sale
    aging = tables(e, q.assign(age_s=np.where(q["day"] == "2023-03-16", 3601.0, 0.0)), bills, back)
    assert aging.set_index("cik")["old_quotes"].to_dict() == {1: 1, 2: 0}
    assert aging.drop(columns="old_quotes").equals(t.reset_index()[aging.columns.drop("old_quotes")])
    # trust money over public shares says 10.10, the filing 10.20: unsure, 10.16 would be near enough
    low = made_up_filings().assign(ratio=[10.10, *[10.16] * 6])
    assert one_per_symbol(events(low, back, bank)).set_index("cik")["unsure"].to_dict()[1]
    assert not one_per_symbol(events(low.assign(ratio=10.16), back, bank)).set_index("cik")["unsure"][1]
    # the sale is judged against the value known then: 10.25 x (1 + 0.79 x 4% x 8 / 365)
    newer = one_per_symbol(events(made_up_filings().drop(index=2), back, bank))
    n = tables(newer, q, bills, back).set_index("cik")
    assert np.isclose(n.loc[1, "gap"], 10.25 * (1 + 0.79 * 0.04 * 8 / 365) / 10.18 - 1)
    assert n.loc[1, "gap_buy"] == t.loc[1, "gap_buy"]
    # a value before taxes: the discount may be the tax, so there is no purchase
    taxed = tables(e.assign(unsure=True), q, bills, back)
    assert not taxed["bought"].any()
    # a price that can't belong to this share counts as missing
    odd = q.assign(bid=q["bid"] * 10, ask=q["ask"] * 10)
    assert tables(e, odd, bills, back)["never"].all()

    r, m = pd.Series([1.0, 2.0, -1.0, 4.0]), pd.Series(["a", "a", "b", "c"])
    # mean 1.5; groups -0.5+0.5=0, -2.5, 2.5; variance 12.5 x 3/2 / 16
    assert np.isclose(month_t(r, m), 1.5 / math.sqrt(12.5 * 1.5 / 16))


def check_open_taxes() -> None:
    back, bank = calendars()
    bills = pd.Series([4.0, 5.0], index=["2022-01-03", "2023-03-16"])
    q = pd.DataFrame(
        [
            ("ABCD", "2023-03-09", 10.10, 10.12),
            ("ABCD", "2023-03-14", 10.15, 10.17),
            ("ABCD", "2023-03-16", 10.18, 10.20),
        ],
        columns=["symbol", "day", "bid", "ask"],
    ).assign(age_s=0.0)
    # interest not yet released for taxes: no purchase on such a value, and at the sale it isn't used
    inside = "The Trust Account, including interest not previously released to us to pay taxes, is $10.30 "
    assert tax_open(inside + "per share.", 10.30)
    assert not tax_open(inside + "per share.", 10.40)
    assert not tax_open(inside + "per share, net of taxes payable.", 10.30)
    assert not tax_open("The Trust Account is $10.30 per share.", 10.30)
    newer = one_per_symbol(events(made_up_filings().drop(index=2), back, bank))
    bought_on, sold_on = map(str, newer.set_index("cik").loc[1, ["value_id", "sale_value_id"]])
    assert bought_on != sold_on
    with tempfile.TemporaryDirectory() as name:
        (Path(name) / "text").mkdir()

        def left(open_one: str) -> pd.DataFrame:
            for n in {i for i in (*newer["value_id"], *newer["sale_value_id"]) if isinstance(i, str)}:
                v = {bought_on: 10.20, sold_on: 10.25}.get(n, 10.0)
                words = (inside if n == open_one else "The Trust Account is $10.30 ") + "per share."
                path = Path(name) / "text" / (n.replace(":", "_") + ".gz")
                path.write_bytes(gzip.compress(words.replace("10.30", f"{v:.2f}").encode()))
            return tables(leave_out_open_taxes(newer, Path(name)), q, bills, back).set_index("cik")

        assert left("none").loc[1, "bought"]
        assert np.isclose(left("none").loc[1, "trust_value"], 10.25 * (1 + 0.79 * 0.04 * 8 / 365))
        assert not left(bought_on).loc[1, "bought"]
        # only known after the purchase: it stays, and the older value grows on
        assert left(sold_on).loc[1, "bought"]
        assert np.isclose(left(sold_on).loc[1, "trust_value"], 10.213246, atol=1e-6)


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
            "quotes": 2,
            "old_quotes": np.where(np.arange(n) % 8 == 0, 1, 0),
            "never": False,
            "unsure": False,
            "much_added": np.arange(n) % 5 == 0,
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
    assert said(made_up_table(0.004, 0.004)) == "LEAD"  # the trades decide, not the median
    assert said(made_up_table(0.004, 0.0)) == "CLOSED: THE GAP STAYS OPEN"
    assert said(made_up_table(0.001, 0.0)) == "THE GAP CLOSES, NO SHORT TRADE"
    assert said(good.assign(never=np.arange(600) % 4 == 0)).startswith("UNUSABLE")
    assert said(good.assign(bought=np.arange(600) < 99)) == "THE GAP CLOSES, NO SHORT TRADE"
    assert said(good.assign(bought=False)) == "UNDECIDED: MISSING QUOTES DECIDE"  # nothing to judge
    # only the shares bought below their trust value are judged: the others' gaps change nothing
    wide = good.assign(gap=np.where(good["bought"], good["gap"], 0.05))
    assert said(wide) == "LEAD"
    assert experiment(wide)[2]["all_events_median_gap_pct"] > 0.3 > experiment(wide)[2]["median_gap_pct"]
    # 60% of the purchases without a quote at the sale: they alone can't close the study
    lost = np.arange(600) % 10 < 6
    assert said(good.assign(gap=good["gap"].mask(lost))) == "UNDECIDED: MISSING QUOTES DECIDE"
    open_too = made_up_table(0.004, 0.0)
    assert said(open_too.assign(gap=open_too["gap"].mask(lost))) == "CLOSED: THE GAP STAYS OPEN"
    # of 300 purchases every fifth carries much of our own interest
    assert experiment(good)[2]["without_much_added_interest"]["trades"] == 240
    # every fourth purchase has an old quote: 1 of 2 in every eighth event. Information only
    assert experiment(good)[2]["without_old_quotes"]["trades"] == 225
    assert experiment(good)[2]["old_quotes_share"] == 75 / 1200
    aged = good.assign(old_quotes=2)
    assert experiment(aged)[2]["without_old_quotes"]["trades"] == 0
    assert said(aged) == "LEAD"
    # by hand: 300 trades with 0.03% each at 2x are 9%, less than the 10% of one further loss; 0.04% are 12%
    for gain, enough in ((0.0003, False), (0.0004, True)):
        steady = good.copy()
        steady["1x"], steady["2x"] = gain + 0.001 + 0.0001 * (np.arange(600) % 4 - 1), gain
        rows, _, extra = experiment(steady)
        assert np.isclose(rows["all"]["after_one_more_loss_pct"], 100 * (300 * gain - 0.10) / 301)
        lead = judge(rows, extra)
        assert [k for k, fine in lead.items() if not fine] == ([] if enough else ["one_more_loss"])
        assert said(steady) == ("LEAD" if enough else "THE GAP CLOSES, NO SHORT TRADE")
    # the worst trade counts if it is worse than -10%: 300 x 0.04% + 0.04% x 250 more, less 15% twice
    bad = pd.Series(0.0012, index=range(300))
    bad.iloc[0] = -0.15
    one = pd.DataFrame({"sell": "2023-01-02", "cik": range(300), "stuck": False, "1x": bad, "2x": bad})
    assert np.isclose(describe(one)["after_one_more_loss_pct"], 100 * (299 * 0.0012 - 0.30) / 301)
    few = good.copy()
    few["1x"] = np.where(np.arange(600) % 100 == 0, 0.5, -0.0001)  # a few jumps carry everything
    assert said(few) == "THE GAP CLOSES, NO SHORT TRADE"


def check_redemption() -> None:
    sell, end = date(2023, 3, 16), date(2023, 3, 20)
    old = "On May 3, 2022, holders of 100,000 shares exercised their right to redeem at $10.05 per share. "
    vote = "On March 22, 2023, the holders of 1,000,000 public shares exercised their right to redeem "
    text = old + "x" * 700 + vote + "at a redemption price of approximately $10.31 per share."
    assert [price for price, _ in paid(text, sell, end)] == [10.31]
    assert not paid(text.replace("March 22, 2023", "May 22, 2023"), sell, end)  # another vote
    assert not paid("On March 22, 2023, we signed a merger at $10.31 per share.", sell, end)
    whole = vote + "their shares for $10,310,000 in cash."
    assert not paid(whole, sell, end)
    assert sums(whole, sell, end) == [whole]
    assert not sums(whole.replace("2023", "2022"), sell, end)
    # the value the study uses at the sale, by hand as in check_trades
    back, bank = calendars()
    e = one_per_symbol(events(made_up_filings(), back, bank))
    bills = pd.Series([4.0, 5.0], index=["2022-01-03", "2023-03-16"])
    v = values_at_sale(e, bills, back).set_index("cik")
    assert np.isclose(v.loc[1, "at_sale"], 10.213246, atol=1e-6)
    assert 1 not in values_at_sale(e.assign(unsure=True), bills, back)["cik"].tolist()


def check_later() -> None:
    """The whole way with a made-up SEC: one search and one report for each event without a passage."""
    back, bank = calendars()
    end = date(2023, 3, 20)
    e = one_per_symbol(events(made_up_filings(), back, bank))
    bills = pd.Series([4.0, 5.0], index=["2022-01-03", "2023-03-16"])
    v = values_at_sale(e, bills, back)
    vote = "On March 22, 2023, the holders of 1,000,000 public shares exercised their right to redeem "

    class MadeUp:
        asked = 0

        def search(self, ask: dict[str, Any]) -> dict[str, Any]:
            MadeUp.asked += 1
            cik = int(ask["ciks"])
            source = {"file_type": "8-K", "file_date": ask["enddt"]}
            return {"hits": [{"_id": f"{cik}-1:a.htm", "_source": source}]}

        def document(self, cik: int, _: str) -> str:
            MadeUp.asked += 1
            return vote + "at $10.31 per share. The closing price was $9.99." if cik == 1 else "nothing"

    with tempfile.TemporaryDirectory() as name:
        folder, sec, said = Path(name), cast("Sec", MadeUp()), io.StringIO()
        pd.DataFrame({"bill_13w": bills}).to_parquet(folder / "bills.parquet")
        pd.DataFrame({"cik": [], "id": [], "filed": []}).to_parquet(folder / "filings.parquet")
        world = {"BILLS": folder / "bills.parquet", "event_list": lambda _: e}
        with patch.dict(globals(), world), contextlib.redirect_stdout(said):
            fetch_later(folder, sec, {1})
            assert MadeUp.asked == 2 * (len(v) - 1)
            path = folder / "later.jsonl"
            path.write_bytes(
                path.read_bytes() + b'{"cik": 1, "end": "2023-'
            )  # a stop in the middle of a line
            assert len(later_filings(folder)) == len(v) - 1  # `redemption` reads past it
            fetch_later(folder, sec, set())
            assert MadeUp.asked == 2 * len(v)
            fetch_later(folder, sec, set())
            redemption(folder)
            assert MadeUp.asked == 2 * len(v)
            stored = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            assert len(stored) == len(v)  # the cut line is gone, and each event has one

            # an event without a report is remembered as well, one that a refusal cut off isn't
            path.write_bytes(b"")
            asked = MadeUp.asked
            with patch.object(MadeUp, "search", lambda *_: {"hits": []}):
                fetch_later(folder, sec, set())
            fetch_later(folder, sec, set())
            redemption(folder)
            assert MadeUp.asked == asked
            assert later_filings(folder).empty
            path.write_bytes(b"")

            def refuse(*_: Any) -> str:
                raise SystemExit("the SEC refuses")

            with patch.dict(globals(), {"stored_text": refuse}):
                assert "refuses" in refusal(lambda: fetch_later(folder, sec, set()))
            assert not path.read_bytes()
            assert f"{len(v)} asked before, {len(v)} of them without a report" in said.getvalue()
            assert check_line(e, "<n>", "<n>") in said.getvalue()
        assert f"{100 * (10.213246 / 10.31 - 1):+.2f}% against $10.31" in said.getvalue()
        assert f"1 of {len(v)} with a passage" in said.getvalue()
        assert "9.99" not in gzip.decompress((folder / "text" / "1-1_a.htm.gz").read_bytes()).decode("utf-8")
        with patch.dict(globals(), {**world, "READ_BEFORE": {event_key(1, end)}}):
            assert 1 not in drawn(folder, 0, 100)[0]["cik"].tolist()


def check_sec() -> None:
    """A refusal by the SEC ends everything after one request, and never looks like "nothing found"."""
    asked: list[str] = []
    answers: list[httpx.Response | Exception] = []

    def server(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer.status_code, content=answer.content)

    def sec() -> Sec:
        made = Sec(pd.Timestamp.now(tz=NY) + pd.Timedelta(hours=1), 1e6)
        made.client = httpx.Client(transport=httpx.MockTransport(server))
        return made

    def tried(answer: list[httpx.Response | Exception], action: Callable[[Sec], object]) -> tuple[str, int]:
        asked.clear()
        answers[:] = answer
        return refusal(lambda: action(sec())), len(asked)

    search, document = lambda x: x.search({"q": "a"}), lambda x: x.document(1, "1-1:a.htm")
    block = httpx.Response(200, content=b"<title>SEC.gov | Request Rate Threshold Exceeded</title>")
    down, lost = httpx.Response(503), httpx.ConnectError("no network")
    found = httpx.Response(200, json={"hits": {"hits": []}, "timed_out": False, "_shards": {"failed": 0}})
    with tempfile.TemporaryDirectory() as name, patch.object(time, "sleep", lambda _: None):
        folder = Path(name)

        def store(x: Sec) -> str | None:
            return stored_text(x, folder, 1, "1-1:a.htm")

        for action in (search, document, store):
            for no in (httpx.Response(403), httpx.Response(429), block):
                said, n = tried([no, found], action)
                assert "refuses" in said
                assert n == 1
            for error in (down, lost):
                said, n = tried([error], action)
                assert "doesn't answer" in said
                assert n == 2
        assert not list(folder.iterdir())  # nothing is stored
        assert tried([down, found], search) == ("", 2)
        for part in ({"timed_out": True}, {"_shards": {"failed": 1}}):  # a list that isn't whole
            cut_short = httpx.Response(200, json={"hits": {"hits": []}, **part})
            assert "not whole" in tried([cut_short], search)[0]
        for page in (b"text", b"<title>SEC.gov | File Unavailable</title> Trust", b""):
            assert "isn't a filing" in tried([httpx.Response(200, content=page)], store)[0]
        assert not list(folder.iterdir())
        assert tried([lost, httpx.Response(200, content=b"the trust account")], document) == ("", 2)
        assert tried([httpx.Response(404)], document) == ("", 1)
        answers[:] = [httpx.Response(404)]
        assert sec().document(1, "1-1:a.htm") is None  # the one case in which there is no document

        # through the threads of `collect`: one request in all, and no filing counts as read
        x = [{"id": f"{i}-1:a.htm", "cik": i, "kind": "vote", "filed": "2023-03-02"} for i in range(40)]
        pd.DataFrame(x).to_parquet(folder / "filings.parquet")
        made = sec()
        asked.clear()
        answers[:] = [httpx.Response(403)]
        with (
            patch.dict(globals(), {"OWN": folder, "Sec": lambda _: made}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            assert "refuses" in refusal(lambda: collect("23:59"))
        assert len(asked) == 1
        assert not (folder / "read.jsonl").read_text(encoding="utf-8")
        assert not (folder / "text").exists()


def check_symbols() -> None:
    """Shares without a symbol are asked for once more, each once; a refusal leaves them to be asked again."""
    back, bank = calendars()
    x = made_up_filings().assign(symbol=None)
    e = events(x, back, bank)
    keys = sorted(f"{c}:{d}" for c, d in zip(e["cik"], e["end"], strict=True))

    class MadeUp:
        asked = 0
        found: str | None = None

        def search(self, _: dict[str, Any]) -> dict[str, Any]:
            MadeUp.asked += 1
            return {
                "hits": [{"_id": "1-1:a.htm", "_source": {"file_type": "8-K", "file_date": "2023-01-01"}}]
            }

    with tempfile.TemporaryDirectory() as name:
        world = {
            "OWN": Path(name),
            "read_filings": lambda _: x,
            "stored_text": lambda *_: "text",
            "share_symbol": lambda _: MadeUp.found,
        }
        path, sec = Path(name) / "symbols.json", cast("Sec", MadeUp())

        def refuse(*_: Any) -> str:
            raise SystemExit("the SEC refuses")

        with patch.dict(globals(), world), contextlib.redirect_stdout(io.StringIO()):
            fill_symbols(sec)
            fill_symbols(sec)
            assert MadeUp.asked == len(keys)  # what was looked up before isn't asked for by `collect`
            assert json.loads(path.read_text(encoding="utf-8")) == dict.fromkeys(keys)
            with patch.dict(globals(), {"stored_text": refuse}):
                assert "refuses" in refusal(lambda: fill_symbols(sec, again=True))
            assert json.loads(path.read_text(encoding="utf-8")) == dict.fromkeys(keys)
            MadeUp.found, MadeUp.asked = "ABCD", 0
            fill_symbols(sec, again=True)
            assert json.loads(path.read_text(encoding="utf-8")) == dict.fromkeys(keys, "ABCD")
            path.write_text(json.dumps(dict.fromkeys(keys)), encoding="utf-8")
            fill_symbols(sec, again=True)  # each was asked again once: that was all
            assert MadeUp.asked == len(keys)


def check_every_combination() -> None:
    """Every answer of the nine checks, against the verdicts as the entry words them."""
    trades = (
        "at_least_100_trades",
        "net_t_at_least_2.5",
        "cost_stress",
        "both_halves",
        "without_best_5%",
        "one_more_loss",
    )
    quoted = "missing_quotes_dont_decide"
    names = ("usable", quoted, GAP_CLOSES, *trades)
    rows, _, extra = experiment(made_up_table(0.001, 0.004))
    assert set(judge(rows, extra)) == set(names)
    seen: dict[str, int] = {}
    for answers in itertools.product((True, False), repeat=len(names)):
        c = dict(zip(names, answers, strict=True))
        earns = all(c[name] for name in trades)
        said = verdict(c)
        seen[said] = seen.get(said, 0) + 1
        assert said.startswith("UNUSABLE") == (not c["usable"])
        assert (said == "UNDECIDED: MISSING QUOTES DECIDE") == (c["usable"] and not c[quoted])
        settled = c["usable"] and c[quoted]
        # the median changes nothing about a lead, and only the name of what is none
        assert (said == "LEAD") == (settled and earns) == all(for_a_lead(c).values())
        assert (said == "CLOSED: THE GAP STAYS OPEN") == (settled and not earns and not c[GAP_CLOSES])
        assert (said == "THE GAP CLOSES, NO SHORT TRADE") == (settled and not earns and c[GAP_CLOSES])
        # the old order: the same but for an open gap, which came before the trades
        old = verdict(c, median_first=True)
        assert (old != said) == (said == "LEAD" and not c[GAP_CLOSES])
        assert old in (said, "CLOSED: THE GAP STAYS OPEN")
    assert sorted(seen.values()) == [1 + 1, 63, 63, 128, 256]

    # the same with real tables: gap closed, open, or open through missing quotes only; trades that earn
    # or not
    lost = np.arange(600) % 10 < 6
    for gain, median in itertools.product((0.004, 0.0), ("closed", "open", "missing")):
        t = made_up_table(0.004 if median == "open" else 0.001, gain)
        if median == "missing":
            t["gap"] = t["gap"].mask(lost)
        rows, _, extra = experiment(t)
        said = verdict(judge(rows, extra))
        if median == "missing":
            assert said == "UNDECIDED: MISSING QUOTES DECIDE"
        elif gain:
            assert said == "LEAD"
        else:
            name = "CLOSED: THE GAP STAYS OPEN" if median == "open" else "THE GAP CLOSES, NO SHORT TRADE"
            assert said == name


def check_limits() -> None:
    """Each limit alone is enough to stop a lead; and the registration."""
    good = made_up_table(0.001, 0.004)

    def fails(t: pd.DataFrame) -> list[str]:
        rows, _, extra = experiment(t)
        return [name for name, fine in judge(rows, extra).items() if not fine]

    assert not fails(good)
    dear = good.assign(**{"2x": good["1x"] - 0.006})
    assert fails(dear) == ["cost_stress", "one_more_loss"]  # a mean below zero fails both
    late = good.assign(**{k: good[k] + np.where(np.arange(600) < 300, -0.006, 0.008) for k in ("1x", "2x")})
    assert fails(late) == ["both_halves"]
    for t in (dear, late):
        rows, _, extra = experiment(t)
        assert verdict(judge(rows, extra)) == "THE GAP CLOSES, NO SHORT TRADE"

    # an open gap alone fails nothing that the registry judges
    rows, daily, extra = experiment(made_up_table(0.004, 0.004))
    stored = json.loads(result("abc", rows, extra))
    assert stored["verdict"] == "LEAD"
    assert all(stored["checks"].values())
    assert GAP_CLOSES not in stored["checks"]
    assert not stored[GAP_CLOSES]
    # and the report says in its first line that the old order would have given none
    first = {}
    for gap in (0.004, 0.001):
        rows_, daily_, extra_ = experiment(made_up_table(gap, 0.004))
        with tempfile.TemporaryDirectory() as name, contextlib.redirect_stdout(io.StringIO()) as shown:
            save(Path(name), daily_, result("abc", rows_, extra_))
            report(Path(name))
        first[gap] = shown.getvalue()
    assert first[0.004].startswith("LEAD ONLY BY THE NEW ORDER")
    assert "in the old order (median first): CLOSED: THE GAP STAYS OPEN" in first[0.004]
    assert first[0.001].startswith("LEAD. No proof")
    assert all(NO_PROOF in text.splitlines()[0] for text in first.values())
    assert "in the old order (median first): LEAD" in first[0.001]

    rows, daily, extra = experiment(good)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        save(folder, daily, result("abc", rows, extra))
        real, locked = Registry, [sqlite3.OperationalError("database is locked")] * 2

        def busy(path: Path) -> Registry:
            if locked:
                raise locked.pop()
            return real(path)

        waited: list[float] = []
        with (
            patch.dict(globals(), {"Registry": busy}),
            patch.object(time, "sleep", waited.append),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            finish(folder, folder)
        assert waited == [PAUSE] * 2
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


def check_moments() -> None:
    """The hour asked for, the quote that stands, and the quiet hours."""
    calendar = MarketCalendar()

    def utc(words: str) -> pd.Timestamp:
        return pd.Timestamp(words, tz="UTC")

    # from 09:30 to ten to four in winter and in summer time, to ten to one on the day after Thanksgiving
    assert moments(calendar, date(2023, 3, 9)) == (utc("2023-03-09 14:30"), utc("2023-03-09 20:50"))
    assert moments(calendar, date(2023, 3, 16)) == (utc("2023-03-16 13:30"), utc("2023-03-16 19:50"))
    assert moments(calendar, date(2023, 11, 24)) == (utc("2023-11-24 14:30"), utc("2023-11-24 17:50"))

    stop = utc("2023-03-09 20:50")
    good, no_bid, no_ask, crossed = (
        {"t": "2023-03-09T20:20:00.5Z", "bp": bid, "ap": ask}
        for bid, ask in ((10.0, 10.1), (0, 10.1), (10.0, 0), (10.2, 10.1))
    )
    first = standing([good, no_bid], stop)
    assert (first["bid"], first["ask"], first["skipped"], first["age_s"]) == (10.0, 10.1, 0, 1799.5)
    morning = {"t": "2023-03-09T14:30:00Z", "bp": 10.0, "ap": 10.1}
    assert (standing([morning], stop)["bid"], standing([morning], stop)["age_s"]) == (10.0, 22800)
    # the bid is gone: an earlier one doesn't count
    assert (standing([no_bid, good], stop)["bid"], standing([no_bid, good], stop)["why"]) == (None, "no bid")
    assert (standing([no_ask, good], stop)["ask"], standing([no_ask, good], stop)["why"]) == (None, "no ask")
    assert (standing([crossed, good], stop)["bid"], standing([crossed, good], stop)["skipped"]) == (10.0, 1)
    assert standing([crossed, no_bid, good], stop)["bid"] is None
    assert standing([crossed] * 100, stop)["why"] == "crossed"
    assert standing([], stop)["why"] == "none"

    def ny(words: str) -> pd.Timestamp:
        return pd.Timestamp(words, tz=NY)

    for words, taken in (
        ("2026-12-22 08:59", False),
        ("2026-12-22 09:00", True),
        ("2026-12-22 17:44", True),
        ("2026-12-22 17:45", False),
        ("2026-12-22 20:00", True),
        ("2026-12-22 22:00", False),
        ("2026-12-26 01:45", True),  # a Saturday
        ("2026-12-26 02:30", False),
        ("2026-12-26 12:00", False),
        ("2026-12-25 12:00", False),  # no trading
    ):
        assert quiet(ny(words), calendar) == taken, words


def check_quotes() -> None:
    """The fetch against a made-up server: request, order, resume, unknown symbol, clock."""
    calendar = MarketCalendar()

    def ny(words: str) -> pd.Timestamp:
        return pd.Timestamp(words, tz=NY)

    e = pd.DataFrame(
        {
            "symbol": ["ABCD", "ZZZZ"],
            "value": 10.2,
            "sell": [date(2023, 11, 24), date(2023, 3, 16)],
            "buy": [date(2023, 11, 16), None],
        }
    )
    asked: list[dict[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        ask = dict(request.url.params)
        asked.append(ask)
        if ask["symbols"] == "ZZZZ":
            return httpx.Response(400, json={"message": "invalid symbol: ZZZZ"})
        quote = {"t": ask["end"], "bp": 10.0, "ap": 10.1}
        return httpx.Response(200, json={"quotes": {"ABCD": [quote]}})

    def client(reply: Callable[[httpx.Request], httpx.Response] = answer) -> AlpacaHttp:
        limiter: Any = IntervalLimiter(1e6)
        return AlpacaHttp("key", "secret", limiter=limiter, transport=httpx.MockTransport(reply))

    saturday = ny("2026-12-26 11:00")
    with tempfile.TemporaryDirectory() as name, patch.dict(globals(), {"OWN": Path(name)}):
        path = Path(name) / "quotes.jsonl"

        def fetch(times: list[pd.Timestamp], until: str = "12:00") -> str:
            left, said = iter(times), io.StringIO()
            with contextlib.redirect_stdout(said):
                fetch_quotes(e, until, client, lambda: next(left, times[-1]))
            assert "10.1" not in said.getvalue()  # counts only
            return said.getvalue()

        assert "not now" in refusal(lambda: fetch_quotes(e, "12:00", client, lambda: ny("2026-12-22 10:00")))
        assert not path.exists()
        # the clock strikes after two requests
        assert "stopped by the clock after 2" in fetch([saturday] * 3 + [ny("2026-12-26 12:00")])
        assert [(a["symbols"], a["asof"]) for a in asked] == [("ABCD", "2023-11-24"), ("ABCD", "2023-11-21")]
        assert asked[0] == {
            "symbols": "ABCD",
            "start": "2023-11-24T14:30:00+00:00",
            "end": "2023-11-24T17:50:00+00:00",
            "feed": "sip",
            "sort": "desc",
            "limit": "100",
            "asof": "2023-11-24",
        }
        # a kill cuts the second line: it is asked for again, the first isn't
        path.write_bytes(path.read_bytes()[:-20])
        assert "incomplete" in refusal(lambda: read_quotes(e, sessions_back(calendar)))
        asked.clear()
        assert "stopped" not in fetch([saturday])
        assert [(a["symbols"], a["asof"]) for a in asked] == [
            ("ABCD", "2023-11-21"),
            ("ABCD", "2023-11-16"),
            ("ZZZZ", "2023-03-16"),
            ("ZZZZ", "2023-03-14"),
        ]
        q = read_quotes(e, sessions_back(calendar))
        assert next(zip(q["symbol"], q["day"], strict=True)) == ("ABCD", "2023-11-24")
        assert q["why"].tolist() == ["quoted"] * 3 + ["none"] * 2
        asked.clear()
        assert "0 to fetch" in fetch([saturday])
        assert not asked
        # a stop time earlier in the day means the next day; a quiet hour stops the run too
        path.unlink()
        night = [ny("2026-12-26 22:30"), ny("2026-12-26 23:59"), ny("2026-12-27 01:45")]
        assert "stopped by the clock after 1" in fetch(night, "08:30")


def check_refused() -> None:
    """A share refused by the server is left out and named, the rest is fetched, and `study` still refuses."""
    calendar, saturday = MarketCalendar(), pd.Timestamp("2026-12-26 11:00", tz=NY)
    days = {"sell": [date(2023, 11, 24), date(2023, 3, 16)], "buy": [date(2023, 11, 16), None]}
    e = pd.DataFrame({"symbol": ["ABCD", "ZZZZ"], "value": 10.2, **days})

    def picky(request: httpx.Request) -> httpx.Response:
        if request.url.params["symbols"] == "ABCD":
            return httpx.Response(422, json={"message": "no such thing"})
        return httpx.Response(200, json={"quotes": {}})

    def fetch(reply: Callable[[httpx.Request], httpx.Response]) -> str:
        limiter: Any = IntervalLimiter(1e6)
        http = AlpacaHttp("key", "secret", limiter=limiter, transport=httpx.MockTransport(reply))
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            fetch_quotes(e, "12:00", lambda: http, lambda: saturday)
        return said.getvalue()

    def stops(reply: Callable[[httpx.Request], httpx.Response]) -> bool:
        try:
            fetch(reply)
        except SourceError:
            return True
        return False

    with tempfile.TemporaryDirectory() as name, patch.dict(globals(), {"OWN": Path(name)}):
        path = Path(name) / "quotes.jsonl"
        said = fetch(picky)
        assert "3 requests REFUSED" in said
        assert "ABCD 2023-11-24" in said
        assert [r["symbol"] for r in whole_lines(path)[0]] == ["ZZZZ"] * 2
        assert "incomplete" in refusal(lambda: read_quotes(e, sessions_back(calendar)))
        # too many of them, or a refused key, stop the run and store nothing
        path.unlink()
        with patch.dict(globals(), {"MAX_REFUSED": 2}):
            assert stops(picky)
        assert not path.read_bytes()
        assert stops(lambda _: httpx.Response(403))
        assert not path.read_bytes()


def check_one_run() -> None:
    """A fault before the end of the arithmetic prints nothing and leaves the run unused."""
    t, said = made_up_table(0.001, 0.004), io.StringIO()

    def broken(_: pd.DataFrame) -> None:
        raise ArithmeticError

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        pd.DataFrame({"bill_13w": [4.0]}, index=["2022-01-03"]).to_parquet(folder / "bills.parquet")
        world = {
            "OWN": folder,
            "BILLS": folder / "bills.parquet",
            "checked_events": lambda: ("abc", pd.DataFrame()),
            "read_quotes": lambda _e, _back: pd.DataFrame(),
            "tables": lambda *_: t,
            "finish": lambda _: None,
        }
        with patch.dict(globals(), world), contextlib.redirect_stdout(said):
            with patch.dict(globals(), {"experiment": broken}):
                try:
                    study()
                    raise AssertionError("the fault must come through")
                except ArithmeticError:
                    pass
            assert not said.getvalue()
            assert [f.name for f in folder.iterdir()] == ["bills.parquet"]
            study()
            assert (folder / "ran.txt").exists()
            assert json.loads((folder / "result.json").read_text(encoding="utf-8"))["verdict"] == "LEAD"
            (folder / "result.json").unlink()
            assert "has no result" in refusal(lambda: report(folder))


def check_order() -> None:
    back, bank = calendars()
    x = made_up_filings().assign(parser=parser_hash())
    e = one_per_symbol(events(x, back, bank))
    lines = coverage(e, x)
    assert lines[7:] == ["", 'Not sure because of "taxes open": 0 of 2.']
    assert lines[4:7] == [
        "| 2022 | 0 | 1 | 1 | 1 | 1 |",
        "| 2023 | 2 | 0 | 1 | 1 | 1 |",
        "| All | 2 | 1 | 2 | 2 | 2 |",
    ]
    passed = check_line(e, "100", "5")
    assert passed == (
        f"Reading check done (seed {CHECK_SEED}, draw {draw_hash(e)[:12]}, values {value_hash()[:12]}): "
        "100 values compared, 5 more than 0.3% too high."
    )
    entry = "text\n" + "\n".join([*lines, "", passed, ""])
    assert not refusal(lambda: ready(e, x, entry))
    assert "coverage table" in refusal(lambda: ready(e, x, entry.replace("| 2022 | 0 | 1 | 1 | 1 | 1 |", "")))
    hidden = "in a comment, in a code block or not in the form"
    for other, why in (
        ("", "no line"),
        (passed.replace("100 values", "99 values"), "99 values compared"),
        (passed.replace("5 more", "6 more"), "6 values too high"),
        (passed.replace("5 more", "N more"), hidden),
        ("- " + passed, hidden),
        (passed + "\n" + passed, "2 results"),
        (passed.replace(str(CHECK_SEED), str(CHECK_SEED + 1)), "another seed"),
        (passed.replace(draw_hash(e)[:12], "0" * 12), "another draw"),
        (passed.replace(value_hash()[:12], "0" * 12), "another version of the rules"),
        ("Reading check done: 100 values compared, 5 more than 0.3% too high.", hidden),
        # a second result in any form
        (passed + "\n\n- **Reading check** *done:* 100 values compared, 9 more than 0.3% high.", "2 results"),
        (passed + "\n\nReading\ncheck done, first try: 31 values", "2 results"),
        # not said, only shown or hidden
        ("```\n" + passed + "\n```", hidden),
        ("~~~text\n" + passed + "\n~~~", hidden),
        ("```\n" + passed, hidden),
        ("    " + passed, hidden),
        ("`" + passed + "`", hidden),
        ("<!--\n" + passed + "\n-->", hidden),
        ("<!-- " + "\n" + passed, hidden),
        ("<pre>\n" + passed + "\n</pre>", hidden),
    ):
        assert why in reading_fault(e, entry.replace(passed, other)), other
    assert reading_fault(e, entry) == ""
    assert "reading check" in refusal(lambda: ready(e, x, entry.replace(passed, "")))
    # another list to draw from needs a new line: an event read before, or one that came or left
    with patch.dict(globals(), {"READ_BEFORE": {event_key(1, date(2023, 3, 20))}}):
        assert "another draw" in reading_fault(e, entry)
    assert "another draw" in reading_fault(e[e["cik"] != 1], entry)
    # everything that decides a value is in the fingerprint, and nothing about the draw or the trades
    before = value_hash()
    changes: tuple[dict[str, Any], ...] = (
        {"READ": {}},
        {"MISREAD": {}},
        {"UNSURE": {}},
        {"FALL": 0.5},
        {"AGREE": 0.5},
        {"RISE": (0.1, 0.1)},
        {"KEEP": 1.0},
        {"OLD_VALUE": 1},
        {"SAME_VOTE": 1},
        {"HOLD": 1},
        {"STATED": 1},
        {"VALUE": (1.0, 2.0)},
        {"STILL_INSIDE": re.compile("x")},
        {"TAX_SETTLED": re.compile("x")},
        {"accepted": events},
        {"known_value": events},
        {"grown": events},
        {"tables": events},
        {"tax_open": events},
        {"leave_out_open_taxes": events},
        {"values_at_sale": events},
        {"trust_value": events},
        {"read_one": events},
    )
    for changed in changes:
        with patch.dict(globals(), changed):
            assert value_hash() != before, changed
    with patch.dict(globals(), {"CHECK_SEED": 1, "MIN_T": 9.0, "MIN_GAP": 0.1, "READ_BEFORE": set()}):
        assert value_hash() == before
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


def check_lock() -> None:
    """Before the first day the two commands stop at once, whatever else is there."""

    class Today(date):
        now = date(2027, 1, 8)

        @classmethod
        def today(cls) -> "Today":
            return cls(cls.now.year, cls.now.month, cls.now.day)

    def never(*_: Any) -> Any:
        raise AssertionError

    for command in ("quotes", "study"):
        with (
            patch.dict(globals(), {"date": Today, "checked_events": never, "study": never}),
            patch.object(sys, "argv", ["x", command]),
        ):
            assert "on hold until 2027-01-09" in refusal(main)
            with patch.object(Today, "now", date(2027, 1, 9)):
                try:
                    main()
                except AssertionError:
                    continue
                raise AssertionError(command)


def check() -> None:
    check_reading()
    check_values()
    check_corrected_values()
    check_coming_interest()
    check_chain()
    check_events()
    check_trades()
    check_open_taxes()
    check_verdicts()
    check_sec()
    check_symbols()
    check_every_combination()
    check_redemption()
    check_later()
    check_limits()
    check_moments()
    check_quotes()
    check_refused()
    check_one_run()
    check_order()
    check_lock()


def show_coverage(folder: Path) -> None:
    e, x = event_list(folder), read_filings(folder)
    print("This table goes into the entry, word for word:\n\n" + "\n".join(coverage(e, x)))
    fault = reading_fault(e, Path(__file__).resolve().parents[1].joinpath(f"{ENTRY}.md").read_text("utf-8"))
    print(f"\nReading check: {'NOT accepted: ' + fault if fault else 'the line in the entry is accepted'}")


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check()
        print("ok")
    elif command == "collect":
        collect(sys.argv[2] if len(sys.argv) > 2 else "08:30")
    elif command in ("sample", "doubts", "coverage"):
        {"sample": sample, "doubts": doubts, "coverage": show_coverage}[command](OWN)
    elif command == "symbols":  # one request a second, for at most half an hour
        fill_symbols(Sec(new_york() + pd.Timedelta(minutes=30), 1), again=True)
    elif command == "redemption":
        redemption(OWN, int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif command == "later":  # one request a second, for at most half an hour
        places = {int(n) for n in sys.argv[2].split(",")} if len(sys.argv) > 2 else set()
        fetch_later(OWN, Sec(new_york() + pd.Timedelta(minutes=30), 1), places, *map(int, sys.argv[3:4]))
    elif command in ("quotes", "study") and date.today() < FIRST_DAY:
        raise SystemExit(f"on hold until {FIRST_DAY} (entry, HOLD)")
    elif command == "quotes":
        fetch_quotes(checked_events()[1], sys.argv[2] if len(sys.argv) > 2 else "08:30")
    elif command == "study":
        study()
    elif command in ("register", "report"):
        if command == "register":
            finish(OWN)
        report(OWN)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
