"""Tests for the data service: wiring, fetch, quality, reference data and the universe pipeline."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from tests.data.mock_api import NOW, MockApi, config_for, make_context
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.sources.alpaca import AlpacaBarSource
from walkforward.data.sources.yfinance import YFinanceBarSource
from walkforward.secrets import MissingSecretError, Secrets

JAN_START, JAN_END = date(2016, 1, 1), date(2016, 1, 31)


def test_open_data_online_and_offline(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    assert isinstance(ctx.cache.sources[Feed.SIP], AlpacaBarSource)
    assert isinstance(ctx.cache.sources[Feed.YFINANCE], YFinanceBarSource)
    assert ctx.cache.history_start[Feed.IEX] == date(2018, 11, 1)
    ctx.close()
    off = make_context(tmp_path, api, offline=True)
    assert off.cache.sources == {}
    assert off.actions.source is None
    off.close()


def test_open_data_requires_keys(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="secrets"):
        service.open_data(config_for(tmp_path), None)
    with pytest.raises(MissingSecretError, match="ALPACA_API_KEY"):
        service.open_data(config_for(tmp_path), Secrets())


def test_resolve_symbols(tmp_path: Path) -> None:
    ctx = make_context(tmp_path, MockApi(), offline=True)
    assert service.resolve_symbols(ctx, "core")[:2] == ["SPY", "QQQ"]
    assert service.resolve_symbols(ctx, " aapl, msft ,") == ["AAPL", "MSFT"]
    with pytest.raises(ValueError, match="no symbols"):
        service.resolve_symbols(ctx, " , ")
    with pytest.raises(FileNotFoundError, match="universe build"):
        service.resolve_symbols(ctx, "universe")
    with pytest.raises(FileNotFoundError, match="universe build"):
        service.resolve_symbols(ctx, "members+core")
    path = service.universe_path(ctx)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {"effective_date": [date(2024, 1, 2), date(2024, 1, 2), date(2024, 2, 1)], "symbol": ["B", "A", "B"]}
    ).to_parquet(path)
    assert service.resolve_symbols(ctx, "universe") == ["A", "B"]
    latest = service.resolve_symbols(ctx, "members+core")  # February's members only, plus core
    assert latest == sorted({"B", *ctx.config.universe.core})
    both = service.resolve_symbols(ctx, "Universe+Core")
    assert both == sorted({"A", "B", *ctx.config.universe.core})


def test_fetch_then_rerun_hits_only_cache(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    first = service.fetch(ctx, ["SPY", "QQQ"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    assert first.bars.calls == 1
    assert first.bars.rows == 2 * 19
    assert first.action_calls == 1
    second = service.fetch(ctx, ["SPY", "QQQ"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    assert (second.bars.calls, second.action_calls) == (0, 0)
    assert api.count("/v2/stocks/bars") == 1


def test_fetch_yfinance_skips_corporate_actions(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    ctx.cache.sources[Feed.YFINANCE] = YFinanceBarSource(lambda **kw: pd.DataFrame())
    summary = service.fetch(ctx, ["SPY"], JAN_START, JAN_END, Timeframe.DAY1, Feed.YFINANCE)
    assert summary.action_calls == 0
    assert api.count("/v1/corporate-actions") == 0


def test_quality_over_cache_and_report_files(tmp_path: Path) -> None:
    api = MockApi()
    service.fetch(make_context(tmp_path, api), ["SPY"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    offline = make_context(tmp_path, api, offline=True)
    report = service.quality(offline, ["SPY"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    assert report.clean
    assert report.bars == 19
    md, js = service.write_quality_report(report, tmp_path / "reports")
    assert md.name == "quality_sip_1Day_2016-01-01_2016-01-31.md"
    assert json.loads(js.read_text())["clean"] is True
    with pytest.raises(CacheMissError):
        service.quality(offline, ["QQQ"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)


def test_reference_cache_age_and_refresh(tmp_path: Path) -> None:
    clock = {"now": NOW}
    ctx = make_context(tmp_path, MockApi(), now=lambda: clock["now"])
    calls = {"n": 0}

    def fetcher() -> pd.DataFrame:
        calls["n"] += 1
        return pd.DataFrame({"x": [calls["n"]]})

    assert service.load_reference(ctx, "t", fetcher, refresh=False, source="s")["x"].tolist() == [1]
    assert service.load_reference(ctx, "t", fetcher, refresh=False, source="s")["x"].tolist() == [1]
    assert service.load_reference(ctx, "t", fetcher, refresh=True, source="s")["x"].tolist() == [2]
    clock["now"] = NOW + timedelta(days=31)
    assert service.load_reference(ctx, "t", fetcher, refresh=False, source="s")["x"].tolist() == [3]
    meta = json.loads((tmp_path / "reference" / "t.meta.json").read_text())
    assert meta["source"] == "s"


def test_candidates_need_network_first_time(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="network"):
        service.candidate_symbols(make_context(tmp_path, MockApi(), offline=True), refresh=False)


def test_universe_pipeline_online_then_offline(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    result = service.build_universe_pipeline(ctx, end=date(2016, 6, 30))
    # Candidates: AAPL, MSFT, PENNY (Alpaca) + TWTR (S&P 500 removal); not SPY/QQQ (ETFs), OLD (OTC),
    # ANCIENT (removed before 2016).
    assert result.candidates == 4
    uni = result.universe
    assert set(uni["symbol"]) == {"AAPL", "MSFT", "TWTR"}  # PENNY fails the $10 filter
    assert uni["effective_date"].min() == date(2016, 4, 1)  # first month with 60 sessions of history
    assert (tmp_path / "universe" / "universe.md").read_text().startswith("# Point-in-time stock universe")
    assert result.fetch is not None
    assert result.fetch.bars.calls == 1
    calls = len(api.requests)
    offline = make_context(tmp_path, api, offline=True)
    again = service.build_universe_pipeline(offline, end=date(2016, 6, 30), offline=True)
    pd.testing.assert_frame_equal(again.universe, uni)
    assert len(api.requests) == calls
    assert again.fetch is None


def test_universe_summary_empty() -> None:
    assert "Empty" in service.universe_summary(pd.DataFrame(), 0)
