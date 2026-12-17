"""The weekly digest: every section, the model-version filter, the word cap."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.monitoring.test_review import DAY, day_on_disk  # noqa: F401  (fixture)
from tests.research.test_registry import run as research_run
from walkforward.data.calendar import MarketCalendar
from walkforward.monitoring import digest as dg
from walkforward.monitoring.digest import WeeklyDigest
from walkforward.research.registry import ModelVersionRecord, Registry


def version(reg: Registry, name: str, ic: float) -> None:
    reg.record_model_version(
        ModelVersionRecord(
            version=name,
            model="ridge",
            feature_set_hash="f",
            train_start="2021-01-04",
            train_end="2022-01-03",
            data_hash="d",
            git_commit="c",
            params={},
            path="p",
            metrics={"ic_mean": ic, "ic_tstat": 3.0, "sharpe": {"1.0": 0.4}, "trades": 12},
        )
    )


@pytest.fixture
def digest(day_on_disk, tmp_path: Path) -> WeeklyDigest:  # type: ignore[no-untyped-def]  # noqa: F811
    system, _ = day_on_disk
    reg = Registry(tmp_path / "registry.db")
    reg.record_run(research_run("20270101-000000-aaaaaaaa", name="xs", sharpe=0.5))
    version(reg, "m-20270101-090000-aaaaaaaa", 0.01)
    version(reg, "m-20270102-090000-bbbbbbbb", 0.02)
    version(reg, "m-nob-20270102-100000-cccccccc", 0.03)  # an ablation run: left out
    return WeeklyDigest(system, reg, MarketCalendar(), models_dir=tmp_path / "models")


def test_sections(digest: WeeklyDigest, tmp_path: Path) -> None:
    text = digest.build(DAY)
    assert text.startswith("# Weekly digest 2026-12-29 to 2027-01-04")
    for section in ("## Research leaderboard", "## Model versions", "## Paper trading this week",
                    "## Promotion gates", "## Costs from our own fills", "## Anomalies the daily reviews raised"):  # fmt: skip
        assert section in text
    assert "m-20270102-090000-bbbbbbbb: IC +0.0200" in text
    assert "m-20270101-090000-aaaaaaaa" not in text  # only the latest version of a config
    assert "-nob-" not in text
    assert "probe: equity 101,000, week +1.00%" in text
    assert "probe this week: 1 fills" in text
    assert "probe parity failed" in text
    assert "No champion sleeve configured." in text  # the fixture's sleeve isn't the champion
    path = digest.write(DAY, tmp_path / "context" / "weekly_digest.md")
    assert path.read_text(encoding="utf-8") == text


def test_model_shadow_and_empty_registry(digest: WeeklyDigest, tmp_path: Path) -> None:
    folder = digest.paper.state_dir / "models" / "ms"
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text(json.dumps({"sessions": 3, "ic": 0.01, "trades": 2}))
    assert "ms (model shadow): 3 forward sessions, IC +0.0100, 2 trades" in "\n".join(
        digest.forward(DAY, [DAY])
    )
    empty = WeeklyDigest(digest.system, Registry(tmp_path / "empty.db"), MarketCalendar())
    assert empty.models()[-1] == "None yet."
    no_fills = WeeklyDigest(
        digest.system.model_copy(update={"paper": digest.paper.model_copy(update={"state_dir": tmp_path / "none"})}),
        digest.registry, MarketCalendar(),
    )  # fmt: skip
    assert no_fills.costs([DAY])[-1] == "- No fills yet."


def test_champion_section(digest: WeeklyDigest) -> None:
    promotion = digest.paper.promotion.model_copy(update={"champion_sleeve": "probe"})
    digest.paper = digest.paper.model_copy(update={"promotion": promotion, "model_shadows": []})
    digest.system = digest.system.model_copy(update={"paper": digest.paper})
    lines = digest.promotion()
    assert lines[3].startswith("- champion probe:")


def test_word_cap(digest: WeeklyDigest, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dg, "MAX_WORDS", 20)
    text = digest.build(DAY)
    assert text.endswith("(digest truncated)\n")
    assert len(text.split()) <= 23
    assert isinstance(pd.Timestamp(date(2027, 1, 4)), pd.Timestamp)
