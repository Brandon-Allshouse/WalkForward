"""Every dashboard page renders from fixture data (Streamlit's AppTest), with its states and URL filters."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.monitoring.conftest import NOW
from walkforward.config import SystemConfig, load_system_config
from walkforward.monitoring import dashboard
from walkforward.research.registry import Registry

SCRIPT = """
from datetime import datetime
from walkforward.monitoring import dashboard
saved = dict(vars(dashboard))  # the module is shared by every test in the process: undo patches after
try:
    dashboard.now = lambda: datetime.fromisoformat({now!r})
    {setup}
    dashboard.render({page!r})
finally:
    for name, value in saved.items():
        setattr(dashboard, name, value)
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
    assert len(at.dataframe) == 3  # positions, alerts, pipelines
    assert "Pipelines" in body
    jobs = at.dataframe[2].value
    assert jobs.loc[jobs["pipeline"] == "Daily review", "detail"].tolist() == ["status warn"]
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
    assert at.dataframe[2].value["at"].str.endswith(" ET").all()  # state history in Eastern time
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
    assert at.dataframe[0].value["run_at"].str.endswith(" ET").all()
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
    assert "Forward shadows" in texts(at)
    shadows = at.dataframe[1].value
    assert shadows["shadow"].tolist() == ["ridge_15m_lean_shadow", "ridge_30m_lean_shadow"]
    setup = "dashboard.system = lambda: __import__('tests.monitoring.test_dashboard', fromlist=['x']).no_challengers()"
    alone = page("models", wf_root, monkeypatch, setup=setup)
    assert [i.value for i in alone.info] == ["No model shadows configured (paper.model_shadows)."]
    import shutil

    shutil.rmtree(wf_root / "experiments" / "models")
    assert [i.value for i in page("models", wf_root, monkeypatch).info] == ["No saved models yet."]


def test_agent(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = page("agent", wf_root, monkeypatch, now=datetime.fromisoformat("2027-01-31T20:00:00+00:00"))
    assert not at.exception
    assert [m.value for m in at.metric] == ["$0.15", "$80.00", "0.2%"]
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


def test_champions(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(wf_root)
    at = page("champions", wf_root, monkeypatch)
    assert not at.exception
    assert [m.value for m in at.metric] == [
        "xs_reversal_long",
        "in place",
        "2 of 10",
    ]  # three sessions: two returns
    board = at.dataframe[0].value
    assert board["challenger"].tolist() == [
        "overnight_shadow",
        "ridge_15m_lean_shadow",
        "ridge_30m_lean_shadow",
    ]
    assert set(board["status"]) == {"⏳ not yet"}
    assert [i.value for i in at.info] == ["No promotions or demotions yet."]
    Registry(wf_root / "experiments" / "registry.db").record_promotion("promote", "run-a")
    assert len(page("champions", wf_root, monkeypatch).dataframe) == 2


def test_champions_judged_and_missing(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(wf_root)
    rows = [
        {"session": f"2027-01-{d:02d}", "equity": 100_000.0 - d}
        for d in range(4, 30)
        if date(2027, 1, d).weekday() < 5
    ]
    path = wf_root / "data" / "live" / "xs_reversal_long" / "equity.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    at = page("champions", wf_root, monkeypatch)
    assert not at.exception
    assert at.metric[1].value in ("keeps its place", "DEMOTE")
    assert "Drawdown" in texts(at)
    setup = "dashboard.system = lambda: __import__('tests.monitoring.test_dashboard', fromlist=['x']).no_champion()"
    gone = page("champions", wf_root, monkeypatch, setup=setup)
    assert "is not configured" in gone.info[0].value
    setup = "dashboard.system = lambda: __import__('tests.monitoring.test_dashboard', fromlist=['x']).no_challengers()"
    alone = page("champions", wf_root, monkeypatch, setup=setup)
    assert "No challengers configured" in alone.info[0].value


def _system() -> SystemConfig:
    return load_system_config(Path("configs/system.yaml"))


def no_champion() -> SystemConfig:
    s = _system()
    promotion = s.paper.promotion.model_copy(update={"champion_sleeve": "nope"})
    return s.model_copy(update={"paper": s.paper.model_copy(update={"promotion": promotion})})


def no_challengers() -> SystemConfig:
    s = _system()
    return s.model_copy(update={"paper": s.paper.model_copy(update={"shadows": [], "model_shadows": []})})


def test_costs(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (wf_root / "reports" / "costs").mkdir(parents=True)
    (wf_root / "reports" / "costs" / "2027-02-02.md").write_text("# Cost report\n", encoding="utf-8")
    at = page("costs", wf_root, monkeypatch)
    assert not at.exception
    assert [m.value for m in at.metric] == ["2 of 200", "0", "4 bps per side"]
    assert "Cost report" in texts(at)
    assert len(at.get("plotly_chart")) == 3  # by time of day, by size, paper vs simulated
    import shutil

    shutil.rmtree(wf_root / "data" / "live" / "xs_reversal_long")
    empty = page("costs", wf_root, monkeypatch)
    assert [i.value for i in empty.info] == [
        "No marketable fills yet.",
        "No tracking yet (written by the 16:30 end-of-day job).",
    ]
