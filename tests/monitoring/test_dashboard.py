"""Every dashboard page renders from fixture data (Streamlit's AppTest), with its states and URL filters."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.monitoring.conftest import NOW
from walkforward.monitoring import dashboard

SCRIPT = """
from datetime import datetime
from walkforward.monitoring import dashboard
dashboard.now = lambda: datetime.fromisoformat({now!r})
{setup}
dashboard.render({page!r})
"""


def page(
    name: str, root: Path, monkeypatch: pytest.MonkeyPatch, now: datetime = NOW, setup: str = "", **query: str
) -> AppTest:
    monkeypatch.setenv("WF_ROOT", str(root))
    at = AppTest.from_string(SCRIPT.format(now=now.isoformat(), page=name, setup=setup), default_timeout=60)
    for k, v in query.items():
        at.query_params[k] = v
    return at.run()


def texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [s.value for s in at.subheader]
    return "\n".join(str(p) for p in parts)


def test_overview(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("overview", wf_root, monkeypatch)
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert labels == [
        "xs_reversal_long · running",
        "orb_probe · halted (daily loss limit)",
        "model_sleeve · no state yet",
    ]
    assert at.metric[0].value == "$100,250"
    assert at.metric[0].delta == "-$250 (-0.25%)"
    body = texts(at)
    assert "Session 2027-02-02" in body
    assert "vs SPY today +1.75%" in body  # -0.25% against SPY's -2.00%
    assert "Latest daily review: 2027-02-02, status **warn**" in body
    assert "collector: no heartbeat" in at.warning[0].value  # stale data is flagged, not silently shown
    assert len(at.dataframe) == 2  # positions, alerts
    assert not at.error


def test_overview_states(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (wf_root / "data" / "live" / "STOP").write_text("", encoding="utf-8")
    for p in (wf_root / "data" / "live").glob("*/equity.jsonl"):
        p.unlink()
    (wf_root / "logs" / "alerts.log").unlink()
    for p in (wf_root / "reports" / "review").glob("*.md"):
        p.unlink()
    at = page("overview", wf_root, monkeypatch)
    assert not at.exception
    assert "Kill switch is ON" in at.error[0].value
    assert [i.value for i in at.info] == ["No paper sessions yet."]
    assert "No warnings or critical alerts" in at.success[0].value


def test_overview_all_flat(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil

    shutil.rmtree(wf_root / "data" / "live" / "xs_reversal_long")
    at = page("overview", wf_root, monkeypatch)
    assert "All sleeves are flat." in [i.value for i in at.info]


def test_trading(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("trading", wf_root, monkeypatch)
    assert not at.exception
    assert at.selectbox[0].value == "xs_reversal_long"
    assert at.query_params["sleeve"] == "xs_reversal_long"  # the view lives in the URL
    assert at.metric[1].value == "$100,250"
    assert "mean slippage of marketable fills" in texts(at)
    assert len(at.dataframe) == 5  # positions, orders, one order's history, fills, tracking
    assert len(at.get("download_button")) == 5
    halted = page("trading", wf_root, monkeypatch, sleeve="orb_probe")
    assert halted.selectbox[0].value == "orb_probe"
    assert halted.metric[0].value == "halted (daily loss limit)"
    infos = [i.value for i in halted.info]
    assert infos == [
        "Flat.",
        "No orders yet.",
        "No fills yet.",
        "No tracking yet (written by the 16:30 end-of-day job).",
    ]
    unknown = page("trading", wf_root, monkeypatch, sleeve="nope")
    assert unknown.selectbox[0].value == "xs_reversal_long"


def test_trading_without_sleeves(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("trading", wf_root, monkeypatch, setup="dashboard.sleeve_names = list")
    assert not at.exception
    assert [i.value for i in at.info] == ["No sleeves are configured."]
    assert not at.selectbox


def test_leaderboard(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("leaderboard", wf_root, monkeypatch)
    assert not at.exception
    assert "Global trial count: 0" in texts(at)
    assert len(at.dataframe[0].value) == 2
    assert "wf reproduce run-a" in texts(at)
    only = page("leaderboard", wf_root, monkeypatch, kind="walk_forward", run="run-b")
    assert len(only.dataframe[0].value) == 1
    assert "**model** (walk_forward" in texts(only)
    (wf_root / "experiments" / "registry.db").unlink()
    empty = page("leaderboard", wf_root, monkeypatch)
    assert [i.value for i in empty.info] == ["No research runs in the registry yet."]


def test_models(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("models", wf_root, monkeypatch)
    assert not at.exception
    assert len(at.dataframe[0].value) == 2
    assert "Forward shadows:" in texts(at)
    import shutil

    shutil.rmtree(wf_root / "experiments" / "models")
    assert [i.value for i in page("models", wf_root, monkeypatch).info] == ["No saved models yet."]


def test_agent(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("agent", wf_root, monkeypatch, now=datetime.fromisoformat("2027-01-31T20:00:00+00:00"))
    assert not at.exception
    assert [m.value for m in at.metric] == ["$0.15", "$15.00", "1.0%"]
    assert len(at.dataframe[0].value) == 2
    (wf_root / "experiments" / "registry.db").unlink()
    assert [i.value for i in page("agent", wf_root, monkeypatch).info] == ["No agent runs yet."]


def test_journal(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("journal", wf_root, monkeypatch)
    assert not at.exception
    assert at.selectbox[0].options[:2] == ["Review 2027-02-02 (warn)", "Review 2027-02-01 (unknown)"]
    assert "Daily review 2027-02-02" in texts(at)
    idea = page("journal", wf_root, monkeypatch, doc="Research: 2027-01-31-idea")
    assert "An idea" in texts(idea)
    import shutil

    shutil.rmtree(wf_root / "reports")
    shutil.rmtree(wf_root / "docs")
    (wf_root / "data" / "live" / "journal.md").unlink()
    assert [i.value for i in page("journal", wf_root, monkeypatch).info] == [
        "No reviews or journal entries yet."
    ]


def test_main_builds_navigation(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WF_ROOT", str(wf_root))
    at = AppTest.from_file(str(Path(dashboard.__file__)), default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value == "Overview"
    assert "Read-only" in at.sidebar.caption[0].value
