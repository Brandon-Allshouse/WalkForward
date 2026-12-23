"""3-month Treasury bill rates from the US Treasury's own daily tables (SPEC §3.1), free, no key.

The rate is `13 WEEKS BANK DISCOUNT`: percent a year on a discount basis, set from the day's market prices and
published that evening. One CSV file per calendar year, since 2002, newest day first. Main tests against cash
read the stored file (`study_budget.bill_yields`, `bill_returns` in `research/runner.py`), so a doubtful
answer is an error and leaves the file as it was: a wrong rate would move results without a trace. Only blank
rates are accepted, as days without one.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable
from datetime import date, datetime
from functools import partial
from pathlib import Path

import httpx
import pandas as pd

from walkforward.data.ratelimit import IntervalLimiter, RetryableError, with_retries
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.reference import USER_AGENT

URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
)
KIND = "daily_treasury_bill_rates"
DATE, RATE = "Date", "13 WEEKS BANK DISCOUNT"  # columns of the CSV
COLUMN = "bill_13w"
FIRST_YEAR = 2002
RATE_RANGE = (-1.0, 20.0)  # percent: anything outside is a changed format, not a rate
NEW_YEAR_DAYS = 7  # until this day of January the new year's file may not exist yet
REQUESTS_PER_SECOND = 1.0
RETRIES = 3
TIMEOUT_SECONDS = 60.0


def open_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
        transport=transport,
        follow_redirects=True,
    )


def parse(text: str, year: int, today: date) -> pd.Series:
    """One year's rates by date, oldest first, days without a rate left out."""
    reader = csv.DictReader(io.StringIO(text))
    if not {DATE, RATE} <= set(reader.fieldnames or []):
        raise SourceError(f"Treasury bill rates {year}: no columns {DATE!r} and {RATE!r}")
    rates: dict[date, float | None] = {}
    for row in reader:
        try:
            day = datetime.strptime(row[DATE], "%m/%d/%Y").date()
            raw = row[RATE].strip()
            rate = float(raw) if raw else None
        except (ValueError, TypeError, AttributeError) as exc:  # a short row holds None
            raise SourceError(f"Treasury bill rates {year}: unreadable row {row}") from exc
        if day.year != year or day > today or day.weekday() > 4 or day in rates:
            raise SourceError(f"Treasury bill rates {year}: unexpected or repeated date {day}")
        if rate is not None and not (math.isfinite(rate) and RATE_RANGE[0] <= rate <= RATE_RANGE[1]):
            raise SourceError(f"Treasury bill rates {year}: odd rate {raw} on {day}")
        rates[day] = rate
    found = {d: r for d, r in sorted(rates.items()) if r is not None}
    if not found:
        raise SourceError(f"Treasury bill rates {year}: no rates")
    return pd.Series(found.values(), index=pd.DatetimeIndex(list(found), name="session"), name=COLUMN)


def fetch_year(
    client: httpx.Client, year: int, today: date, sleep: Callable[[float], None] | None = None
) -> pd.Series | None:
    """One year's rates; None if the year is so young that its file doesn't exist yet."""

    def attempt() -> httpx.Response:
        params = {"type": KIND, "field_tdr_date_value": str(year), "page": "", "_format": "csv"}
        try:
            resp = client.get(URL.format(year=year), params=params)
        except httpx.TransportError as exc:
            raise RetryableError(f"network error: {type(exc).__name__}") from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise RetryableError(f"Treasury HTTP {resp.status_code}")
        return resp

    retry = partial(with_retries, attempt, retries=RETRIES)
    resp = retry(sleep=sleep) if sleep is not None else retry()
    if resp.status_code == 404 and year == today.year and today <= date(year, 1, NEW_YEAR_DAYS):
        return None
    if resp.status_code != 200:
        raise SourceError(f"Treasury bill rates {year}: HTTP {resp.status_code}")
    return parse(resp.text, year, today)


def update_bill_rates(
    path: Path,
    client: httpx.Client,
    today: date,
    max_age_days: int,
    *,
    full: bool = False,
    limiter: IntervalLimiter | None = None,
    sleep: Callable[[float], None] | None = None,
) -> str:
    """Fetch the current and the previous year (every year since 2002 if there is no file, or `full`) and
    merge them into `path`: a fetched rate replaces a stored one, no stored day is lost. Nothing is written
    unless every year was read. Raises, after writing, if the newest rate is older than `max_age_days`."""
    old = pd.read_parquet(path)[COLUMN] if path.exists() else None
    limiter = limiter or IntervalLimiter(REQUESTS_PER_SECOND)
    parts = []
    for year in range(FIRST_YEAR if full or old is None else today.year - 1, today.year + 1):
        limiter.acquire()
        part = fetch_year(client, year, today, sleep)
        if part is not None:
            parts.append(part)
    new = pd.concat(parts)
    merged = new if old is None else new.combine_first(old)
    added = len(merged) - (0 if old is None else len(old))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    merged.sort_index().rename_axis("session").to_frame(COLUMN).to_parquet(tmp)
    tmp.replace(path)
    newest = merged.index.max()
    last = newest.date()
    if (today - last).days > max_age_days:
        raise SourceError(f"the newest Treasury bill rate is from {last}")
    changed = 0 if old is None else int((merged.reindex(old.index) != old).sum())
    text = f"bills: {added} new days, {len(merged):,} in all, newest {last}: {merged[newest]:.2f}%"
    return text + (f", {changed} stored rates changed" if changed else "")
