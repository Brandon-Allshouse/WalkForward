"""A fake of every HTTP API the data layer calls, served through httpx.MockTransport."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from walkforward.config import SystemConfig, load_system_config
from walkforward.data.bars import daily_timestamp
from walkforward.data.calendar import MarketCalendar
from walkforward.data.service import DataContext, open_data
from walkforward.secrets import Secrets

REPO_ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2016, 7, 1, 12, tzinfo=UTC)
CAL = MarketCalendar()

# symbol -> (price, volume) for daily bars over 2016 H1.
PRICES: dict[str, tuple[float, float]] = {
    "SPY": (200.0, 1e8),
    "QQQ": (100.0, 5e7),
    "AAPL": (100.0, 4e7),
    "MSFT": (50.0, 3e7),
    "TWTR": (20.0, 2e7),
    "PENNY": (2.0, 1e9),
}

ASSETS = {
    "active": [
        {"symbol": "AAPL", "name": "Apple Inc", "exchange": "NASDAQ", "status": "active", "tradable": True},
        {
            "symbol": "MSFT",
            "name": "Microsoft Corp",
            "exchange": "NASDAQ",
            "status": "active",
            "tradable": True,
        },
        {"symbol": "PENNY", "name": "Penny Co", "exchange": "NYSE", "status": "active", "tradable": True},
        {
            "symbol": "SPY",
            "name": "SPDR S&P 500 ETF Trust",
            "exchange": "ARCA",
            "status": "active",
            "tradable": True,
        },
    ],
    "inactive": [
        {"symbol": "OLD", "name": "Old Co", "exchange": "OTC", "status": "inactive", "tradable": False}
    ],
}

CHANGES_HTML = """<table id="changes">
<tr><th>Effective Date</th><th colspan="2">Added</th><th colspan="2">Removed</th><th>Reason</th><th>Refs</th></tr>
<tr><td>October 28, 2022</td><td>NEW</td><td>New</td><td>TWTR</td><td>Twitter</td><td>Acquired</td><td></td></tr>
<tr><td>June 1, 2010</td><td>X</td><td>X</td><td>ANCIENT</td><td>Ancient</td><td>Old</td><td></td></tr>
</table>"""

NASDAQ_LISTED = (
    "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
)
NASDAQ_LISTED += "QQQ|Invesco QQQ Trust|G|N|N|100|Y|N\nAAPL|Apple Inc.|Q|N|N|100|N|N\n"
OTHER_LISTED = "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol\n"
OTHER_LISTED += "SPY|SPDR S&P 500 ETF Trust|P|SPY|Y|100|N|SPY\n"


class MockApi:
    """Counts requests per endpoint; `fail_with` forces an HTTP status on bar requests."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.fail_with: int | None = None
        self.fail_actions: int | None = None
        self.actions: dict[str, list[dict[str, Any]]] = {}

    def count(self, path: str) -> int:
        return sum(1 for r in self.requests if r.url.path == path)

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        host, path = req.url.host, req.url.path
        if host == "data.alpaca.markets" and path == "/v2/stocks/bars":
            if self.fail_with:
                return httpx.Response(self.fail_with)
            return httpx.Response(200, json={"bars": self._bars(req), "next_page_token": None})
        if host == "data.alpaca.markets" and path == "/v1/corporate-actions":
            if self.fail_actions:
                return httpx.Response(self.fail_actions)
            return httpx.Response(200, json={"corporate_actions": self.actions, "next_page_token": None})
        if host == "paper-api.alpaca.markets" and path == "/v2/assets":
            return httpx.Response(200, json=ASSETS[req.url.params["status"]])
        if host == "en.wikipedia.org":
            return httpx.Response(200, json={"parse": {"text": CHANGES_HTML}})
        if path.endswith("nasdaqlisted.txt"):
            return httpx.Response(200, text=NASDAQ_LISTED)
        if path.endswith("otherlisted.txt"):
            return httpx.Response(200, text=OTHER_LISTED)
        return httpx.Response(404)

    def _bars(self, req: httpx.Request) -> dict[str, list[dict[str, Any]]]:
        p = req.url.params
        if p["timeframe"] != "1Day":
            return {}
        start = datetime.fromisoformat(p["start"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(p["end"].replace("Z", "+00:00"))
        out: dict[str, list[dict[str, Any]]] = {}
        for symbol in p["symbols"].split(","):
            if symbol not in PRICES:
                continue
            price, volume = PRICES[symbol]
            rows = []
            for d in CAL.sessions(date(2016, 1, 1), date(2016, 6, 30)):
                ts = daily_timestamp(d)
                if start <= ts <= end:
                    rows.append(
                        {
                            "t": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "o": price,
                            "h": price,
                            "l": price,
                            "c": price,
                            "v": volume,
                            "n": 1,
                            "vw": price,
                        }
                    )
            out[symbol] = rows
        return out


def config_for(root: Path) -> SystemConfig:
    cfg = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    quality = cfg.data.quality.model_copy(update={"allowlist": root / "allow.yaml"})
    data = cfg.data.model_copy(update={"root": root, "quality": quality})
    return cfg.model_copy(update={"data": data})


SECRETS = Secrets.model_validate({"alpaca_api_key": "k", "alpaca_secret_key": "s"})


def make_context(
    root: Path,
    api: MockApi,
    *,
    offline: bool = False,
    now: Callable[[], datetime] = lambda: NOW,
    whatever_lost: bool = False,
) -> DataContext:
    return open_data(
        config_for(root),
        None if offline else SECRETS,
        offline=offline,
        transport=httpx.MockTransport(api),
        now=now,
        whatever_lost=whatever_lost,
    )


def article(
    id: int, created_at: str, symbols: list[str], headline: str = "", updated_at: str | None = None
) -> dict[str, Any]:
    """One `/v1beta1/news` record, as the API sends it."""
    return {
        "id": id,
        "created_at": created_at,
        "updated_at": updated_at or created_at,
        "symbols": symbols,
        "headline": headline or f"headline {id}",
        "summary": f"summary {id}",
        "source": "benzinga",
        "author": "A. Writer",
        "url": f"https://example.com/{id}",
        "content": "<p>body</p>",
        "images": [],
    }


class MockNewsApi:
    """A fake `/v1beta1/news`: filters by symbols and an inclusive [start, end], pages by `limit`.

    `fail_with` forces an HTTP status (once per status listed, in order).
    """

    def __init__(self, articles: list[dict[str, Any]]) -> None:
        self.articles = articles
        self.requests: list[httpx.Request] = []
        self.fail_with: list[int] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.path != "/v1beta1/news":
            return httpx.Response(404)
        if self.fail_with:
            return httpx.Response(self.fail_with.pop(0))
        p = req.url.params
        wanted = set(p["symbols"].split(","))
        start = datetime.fromisoformat(p["start"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(p["end"].replace("Z", "+00:00"))
        hits = [
            a
            for a in sorted(self.articles, key=lambda a: (a["created_at"], a["id"]))
            if wanted.intersection(a["symbols"])
            and start <= datetime.fromisoformat(a["created_at"].replace("Z", "+00:00")) <= end
        ]
        offset = int(p.get("page_token") or 0)
        limit = int(p["limit"])
        page = hits[offset : offset + limit]
        token = str(offset + limit) if offset + limit < len(hits) else None
        return httpx.Response(200, json={"news": page, "next_page_token": token})


# ---------------------------------------------------------------- SEC EDGAR
def filing(
    accession: str,
    form: str,
    filing_date: str,
    acceptance: str,
    items: str = "2.02,9.01",
    report_date: str = "",
    doc: str = "",
) -> dict[str, str]:
    """One filing of a submissions index (a row of its parallel arrays)."""
    return {
        "accessionNumber": accession,
        "form": form,
        "filingDate": filing_date,
        "reportDate": report_date or filing_date,
        "acceptanceDateTime": acceptance,
        "items": items,
        "primaryDocument": doc,
    }


def _columns(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    keys = ("accessionNumber", "form", "filingDate", "reportDate", "acceptanceDateTime", "items")
    out = {k: [r[k] for r in rows] for k in keys}
    out["primaryDocument"] = [r["primaryDocument"] or f"doc{i}.htm" for i, r in enumerate(rows)]
    return out


Company = tuple[str, list[str], list[dict[str, str]], list[list[dict[str, str]]]]


class MockSecApi:
    """A fake EDGAR: submissions indexes (recent + older pages), company_tickers.json and company search.

    `companies` maps a 10-digit CIK to (name, current tickers, recent filings, older pages); each older
    page is a list of filings. `fail_with` forces an HTTP status (once per status listed, in order).
    """

    def __init__(
        self,
        companies: dict[str, Company],
        *,
        bulk_status: int = 200,
    ) -> None:
        self.companies = companies
        self.bulk_status = bulk_status
        self.requests: list[httpx.Request] = []
        self.fail_with: list[int] = []
        self.full_text: dict[str, list[tuple[str, str, int]]] = {}  # ticker -> (cik, shown name, matches)
        self.former_names: dict[str, list[str]] = {}

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if self.fail_with:
            return httpx.Response(self.fail_with.pop(0))
        host, path = req.url.host, req.url.path
        if host == "www.sec.gov" and path == "/files/company_tickers.json":
            if self.bulk_status != 200:
                return httpx.Response(self.bulk_status, text="<html>Request Rate Threshold Exceeded</html>")
            body = {
                str(i): {"cik_str": int(cik), "ticker": t, "title": name}
                for i, (cik, (name, tickers, _, _)) in enumerate(self.companies.items())
                for t in tickers[:1]
            }
            return httpx.Response(200, json=body)
        if host == "efts.sec.gov" and path == "/LATEST/search-index":
            if "q" in req.url.params:
                found = [v for t, v in self.full_text.items() if f'"NYSE: {t}"' in req.url.params["q"]]
                buckets = [
                    {"key": f"{name}  (CIK {cik})", "doc_count": n} for v in found for cik, name, n in v
                ]
                body = {"hits": {"hits": []}, "aggregations": {"entity_filter": {"buckets": buckets}}}
                return httpx.Response(200, json=body)
            q = req.url.params["keysTyped"].upper()
            hits = [
                {
                    "_id": str(int(cik)),
                    "_source": {
                        "entity": f"{name} ({', '.join(tickers)})" if tickers else name,
                        "tickers": ", ".join(tickers),
                    },
                }
                for cik, (name, tickers, _, _) in self.companies.items()
                if q in name.upper() or any(q in t for t in tickers)
            ]
            return httpx.Response(200, json={"hits": {"hits": hits}})
        if host == "data.sec.gov" and path.startswith("/submissions/CIK"):
            stem = path.removeprefix("/submissions/CIK").removesuffix(".json")
            cik, _, page = stem.partition("-submissions-")
            if cik not in self.companies:
                return httpx.Response(404)
            name, tickers, recent, older = self.companies[cik]
            if page:
                i = int(page) - 1
                return httpx.Response(200, json=_columns(older[i])) if i < len(older) else httpx.Response(404)
            files = [
                {
                    "name": f"CIK{cik}-submissions-{i + 1:03d}.json",
                    "filingCount": len(rows),
                    "filingFrom": min(r["filingDate"] for r in rows),
                    "filingTo": max(r["filingDate"] for r in rows),
                }
                for i, rows in enumerate(older)
            ]
            index: dict[str, Any] = {
                "cik": cik,
                "name": name,
                "tickers": tickers,
                "formerNames": [{"name": n} for n in self.former_names.get(cik, [])],
                "filings": {"recent": _columns(recent), "files": files},
            }
            return httpx.Response(200, json=index)
        return httpx.Response(404)
