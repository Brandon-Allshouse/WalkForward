"""The dashboard's visual system: fixed colors per entity, both modes, and each figure's anatomy."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from walkforward.monitoring import dashboard_charts as ch

LIGHT, DARK = ch.Theme(), ch.Theme(dark=True)


def test_themes() -> None:
    assert (LIGHT.surface, DARK.surface) == ("#ffffff", "#191919")
    assert LIGHT.ink != DARK.ink
    assert LIGHT.ink2 != DARK.ink2
    assert LIGHT.grid != DARK.grid
    assert LIGHT.axis != DARK.axis
    assert LIGHT.gain != DARK.gain
    assert LIGHT.loss != DARK.loss
    assert LIGHT.pick(("a", "b")) == "a"
    assert DARK.pick(("a", "b")) == "b"


def test_colors_follow_the_entity() -> None:
    three = ch.series_colors(["a", "b", "c"], LIGHT)
    assert three["a"] == "#257de0"
    assert three["SPY"] == ch.BENCHMARK[0]
    assert ch.series_colors(["a", "b", "c"], DARK)["a"] == "#338ced"
    many = ch.series_colors([f"s{i}" for i in range(10)], LIGHT)
    assert many["s8"] == many["s9"] == ch.OTHER[0]  # never a generated ninth hue


def _curves() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "sleeve": ["a", "a", "b"],
            "session": [date(2027, 2, 1), date(2027, 2, 2), date(2027, 2, 2)],
            "equity": [100_000.0, 101_000.0, 50_000.0],
        }
    )


def test_equity_chart() -> None:
    spy = pd.Series({date(2027, 2, 1): 100.0, date(2027, 2, 2): 102.0})
    fig = ch.equity_chart(_curves(), spy, ["a", "b", "c"], LIGHT)
    names = [t.name for t in fig.data]
    assert names == ["a", "b", "SPY"]  # c has no data: no trace
    assert list(fig.data[0].y) == [100.0, 101.0]  # indexed to 100 at the first session
    assert list(fig.data[2].y) == [100.0, 102.0]
    assert fig.data[2].line.dash == "dash"
    assert "indexed" in fig.layout.title.text
    assert fig.layout.yaxis.title.text == "Index"
    empty = ch.equity_chart(_curves().iloc[:0], pd.Series(dtype=float), ["a"], DARK)
    assert len(empty.data) == 0
    assert empty.layout.paper_bgcolor == DARK.surface


def test_gap_slippage_spend() -> None:
    track = pd.DataFrame({"session": ["2027-02-01", "2027-02-02"], "gap": [100.0, -50.0]})
    gap = ch.gap_chart(track, "a", LIGHT)
    assert list(gap.data[0].marker.color) == [LIGHT.gain, LIGHT.loss]
    assert gap.layout.yaxis.title.text == "Gap (USD)"
    assert len(ch.gap_chart(track.iloc[:0], "a", LIGHT).data) == 0

    fills = pd.DataFrame(
        {
            "sleeve": ["a", "b"],
            "at": pd.to_datetime(["2027-02-02 15:00", "2027-02-02 15:01"], utc=True),
            "slippage_bps": [3.0, -1.0],
            "symbol": ["SPY", "QQQ"],
            "side": ["buy", "sell"],
        }
    )
    slip = ch.slippage_chart(fills, ["a", "b", "c"], DARK)
    assert [t.name for t in slip.data] == ["a", "b"]
    assert slip.data[0].marker.color == "#338ced"
    assert slip.layout.hovermode == "closest"
    assert pd.Timestamp(slip.data[0].x[0]) == pd.Timestamp("2027-02-02 10:00")  # 15:00 UTC shown in ET
    assert slip.layout.xaxis.title.text == "Fill time (ET)"

    assert "+ = cost" in slip.layout.title.text
    overnight = ch.slippage_chart(fills, ["a", "b", "c"], DARK, overnight=True)
    labels = f"{overnight.layout.title.text} {overnight.layout.yaxis.title.text}".lower()
    assert "includes the overnight move" in labels
    assert "cost" not in labels
    assert "slippage" not in labels

    runs = pd.DataFrame(
        {"started_at": ["2027-01-31T13:00:00+00:00", "2027-02-01T13:00:00+00:00", "2027-02-07T13:00:00+00:00"],
         "cost_usd": [0.15, 0.05, 0.25]}
    )  # fmt: skip
    spend = ch.spend_chart(runs, LIGHT)
    assert list(spend.data[0].x) == ["2027-01", "2027-02"]
    assert spend.layout.xaxis.type == "category"
    assert list(spend.data[0].y) == [0.15, 0.30]
    assert len(ch.spend_chart(pd.DataFrame(), LIGHT).data) == 0


def test_forward_and_cost_charts() -> None:
    forward = pd.DataFrame(
        {"name": ["champ", "champ", "ch"], "session": [date(2027, 2, 1), date(2027, 2, 2), date(2027, 2, 2)],
         "ret": [0.01, -0.01, 0.02]}
    )  # fmt: skip
    fig = ch.forward_chart(forward, ["champ", "ch", "none"], LIGHT)
    assert [t.name for t in fig.data] == ["champ", "ch"]
    assert list(fig.data[0].y) == pytest.approx([101.0, 99.99])
    assert fig.data[1].line.color == "#f47230"  # second entity, second slot

    buckets = pd.DataFrame(
        {"sleeve": ["a", "b", "a"], "bucket": ["10:00", "09:30", "09:30"], "order": [30, 0, 0],
         "fills": [3, 1, 2], "mean_bps": [1.0, 2.0, 3.0]}
    )  # fmt: skip
    bars = ch.bucket_chart(buckets, ["a", "b"], DARK, "Slippage by time of day", "Fill time")
    assert [t.name for t in bars.data] == ["a", "b"]
    assert list(bars.layout.xaxis.categoryarray) == ["09:30", "10:00"]  # in session order, not text order
    assert bars.layout.barmode == "group"
    assert len(ch.bucket_chart(buckets.iloc[:0], ["a"], LIGHT, "t", "x").data) == 0

    gaps = pd.DataFrame(
        {"sleeve": ["a", "a"], "session": ["2027-02-01", "2027-02-02"], "gap_pct": [0.001, -0.002]}
    )
    lines = ch.gap_pct_chart(gaps, ["a", "b"], LIGHT)
    assert list(lines.data[0].y) == pytest.approx([0.1, -0.2])
    assert lines.layout.yaxis.title.text == "Gap (%)"
