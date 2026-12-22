"""Wrong vendor closes are corrected on read, and only those."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.data.conftest import daily_bars, empty_close_fixes
from tests.data.mock_api import REPO_ROOT
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.cache import BarCache
from walkforward.data.calendar import MarketCalendar
from walkforward.data.close_fixes import CLOSE_FIXES, FIX_COLUMNS, fix_closes, load_close_fixes
from walkforward.data.manifest import Manifest

DAYS = [date(2020, 3, 11), date(2020, 3, 12), date(2020, 3, 13)]
BARS = daily_bars("SPY", dict(zip(DAYS, [274.25, 255.24, 270.20], strict=True)))


def table(symbol: str = "SPY", vendor: float = 255.24, close: float = 248.11) -> pd.DataFrame:
    return pd.DataFrame([(symbol, DAYS[1], vendor, close)], columns=FIX_COLUMNS)


def test_only_the_named_close_changes() -> None:
    bars = pd.concat([BARS, daily_bars("QQQ", dict.fromkeys(DAYS, 255.24))])
    before = bars.copy()
    fixed = fix_closes(bars, table())
    assert fixed["close"].tolist() == [274.25, 248.11, 270.20, 255.24, 255.24, 255.24]
    assert (fixed["low"] <= fixed["close"]).all()
    assert (fixed["high"] >= fixed["close"]).all()
    pd.testing.assert_frame_equal(fixed.drop(fixed.index[1]), before.drop(before.index[1]))
    pd.testing.assert_series_equal(fixed["open"], before["open"])
    pd.testing.assert_frame_equal(bars, before)  # the caller's frame is untouched


def test_the_high_is_widened_for_a_close_above_it() -> None:
    fixed = fix_closes(BARS, table(close=400.0))
    assert fixed["high"].iloc[1] == fixed["close"].iloc[1] == 400.0


@pytest.mark.parametrize("fixes", [table(vendor=248.11), table(symbol="IWM")])
def test_a_close_the_vendor_corrected_or_another_symbol_is_left_alone(fixes: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(fix_closes(BARS, fixes), BARS)


def test_the_cache_corrects_daily_sip_bars_and_keeps_its_files_raw(tmp_path: Path) -> None:
    def closes(feed: Feed, fixes: pd.DataFrame | None) -> list[float]:
        cache = BarCache(tmp_path, MarketCalendar(), Manifest(tmp_path / "m.sqlite"), close_fixes=fixes)
        cache._write(feed, Timeframe.DAY1, BARS)
        out: list[float] = cache.read(["SPY"], DAYS[0], DAYS[2], Timeframe.DAY1, feed)["close"].tolist()
        return out

    assert closes(Feed.SIP, table())[1] == 248.11
    assert closes(Feed.IEX, table())[1] == 255.24
    assert closes(Feed.SIP, None)[1] == 255.24


def test_loading(tmp_path: Path) -> None:
    empty_close_fixes(tmp_path)
    assert load_close_fixes(tmp_path / CLOSE_FIXES).empty
    with pytest.raises(FileNotFoundError):
        load_close_fixes(tmp_path / "none.csv")
    path = tmp_path / "fixes.csv"
    pd.concat([table(), table()]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="one positive close"):
        load_close_fixes(path)


def test_the_repository_table() -> None:
    fixes = load_close_fixes(REPO_ROOT / CLOSE_FIXES)
    spy = fixes[(fixes["symbol"] == "SPY") & (fixes["session"] == DAYS[1])]
    assert spy[["vendor_close", "close"]].to_numpy().tolist() == [[255.24, 248.11]]
    assert ((fixes["vendor_close"] / fixes["close"] - 1).abs() > 0.003).all()
