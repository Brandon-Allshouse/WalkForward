"""The script of the one reading in 2028 (docs/research_journal/2026-12-25-model-shadows-second-reading.md): it
refuses to run early, and its figure is right by hand on made-up data. No live row is read here."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import date
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from walkforward.config import load_run_config, load_system_config
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.calendar import MarketCalendar

REPO = Path(__file__).resolve().parents[2]
JOURNAL = REPO / "docs/research_journal"
SCRIPT = JOURNAL / "scripts/2026-12-25-shadow-reading.py"
CAL = MarketCalendar()
needs_docs = pytest.mark.skipif(not SCRIPT.exists(), reason="docs/ is not in the Docker test image")
MONDAY, TUESDAY = date(2024, 3, 4), date(2024, 3, 5)
NAMES = [f"S{i:03d}" for i in range(100)]


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    if not SCRIPT.exists():
        pytest.skip("docs/ is not in the Docker test image")
    spec = importlib.util.spec_from_file_location("shadow_reading", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "shadow_reading", module)  # its dataclass looks itself up
    spec.loader.exec_module(module)
    return module


def bars(day: date, count: int, names: int = 100, flip: int = 0) -> pd.DataFrame:
    """`count` bars: the prediction ranks the stocks exactly as the result does, in the first `flip` bars
    exactly the other way round."""
    first = pd.Timestamp(f"{day} 09:44", tz="America/New_York").tz_convert("UTC")
    parts = []
    for i in range(count):
        label = np.arange(names, dtype=float)
        index = pd.MultiIndex.from_product(
            [[first + pd.Timedelta(minutes=15 * i)], NAMES[:names]], names=["timestamp", "symbol"]
        )
        parts.append(pd.DataFrame({"pred": -label if i < flip else label, "label": label}, index=index))
    return pd.concat(parts)


def test_nothing_runs_before_the_look(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(script, "open_all", lambda: pytest.fail("opened the data"))
    monkeypatch.setattr(script, "daily_ic", lambda _: pytest.fail("calculated a figure"))
    monkeypatch.setattr(script, "today", lambda: date(2028, 1, 9))
    for call in (["read", str(tmp_path)], ["rows", str(tmp_path)]):
        with pytest.raises(SystemExit, match="refused: the reading is on 2028-01-10"):
            script.main(call)
    # whoever calls the calculation itself gets nothing either, not even on the days before the count began
    for day in (date(2026, 12, 17), date(2026, 12, 29)):
        with pytest.raises(SystemExit, match="refused: no ranking figure"):
            script.daily_values(bars(day, 25), {day: 25})
    monkeypatch.setattr(script, "today", lambda: date(2028, 1, 10))
    for call in (["read", str(tmp_path)], ["rows", str(tmp_path)]):
        with pytest.raises(pytest.fail.Exception, match="opened the data"):
            script.main(call)


@pytest.mark.parametrize("problem", [None, "added_actions.yaml: row 3: unknown field"])
def test_unreadable_added_actions_stop_it(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, problem: str | None
) -> None:
    """The services go on with fewer added actions; the reading would silently calculate something else."""
    shadows = [SimpleNamespace(name=s.name, model_version=s.version) for s in script.SHADOWS]
    system = SimpleNamespace(paper=SimpleNamespace(model_shadows=shadows))
    closed: list[bool] = []
    ctx = SimpleNamespace(added_problem=problem, close=lambda: closed.append(True))
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(script, "PACKAGE", Path.cwd() / "walkforward")
    monkeypatch.setattr(script, "code_hash", lambda: script.CODE + "0" * 48)
    monkeypatch.setattr(script, "version", script.LIBRARIES.get)
    monkeypatch.setattr(script, "load_system_config", lambda: system)
    monkeypatch.setattr(script.service, "open_data", lambda *_, **__: ctx)
    if problem is None:
        assert script.open_all() == (system, ctx)
        assert closed == []
        monkeypatch.setattr(script, "code_hash", lambda: "0" * 64)
        with pytest.raises(SystemExit, match="wrong code"):
            script.open_all()
        return
    with pytest.raises(SystemExit, match="can't all be read: added_actions"):
        script.open_all()
    assert closed == [True]


def test_the_sessions_and_their_bars(script: ModuleType) -> None:
    days = script.counted_sessions(CAL)
    assert (len(days), days[0], days[-1]) == (252, date(2026, 12, 29), date(2027, 12, 29))
    assert CAL.is_session(script.LOOK)
    full, half = date(2027, 1, 4), date(2027, 11, 26)
    assert [d for d in days if CAL.is_half_day(d)] == [half]
    due = {(d, h): script.bars_due(script.minutes_open(CAL, d), h) for d in (full, half) for h in (15, 30)}
    assert due == {(full, 15): 25, (full, 30): 24, (half, 15): 13, (half, 30): 12}
    late = SimpleNamespace(sessions=lambda a, b: CAL.sessions(date(2027, 1, 11), b))
    with pytest.raises(SystemExit, match="don't end before 2028-01-10"):
        script.counted_sessions(late)


def test_the_daily_values_by_hand(script: ModuleType) -> None:
    due = {MONDAY: 25, TUESDAY: 25}
    # Monday: 5 of 25 bars the wrong way round = (20 - 5) / 25; Tuesday: 25 bars, 3 of them too thin
    rows = pd.concat([bars(MONDAY, 25, flip=5), bars(TUESDAY, 25)])
    thin = rows.index.get_level_values("timestamp").unique()[-3:]
    late = rows.index.get_level_values("timestamp").isin(thin)
    rows.loc[late & rows.index.get_level_values("symbol").isin(NAMES[:11]), "label"] = np.nan
    values, invalid = script.daily_values(rows, due)
    assert values.to_dict() == pytest.approx({MONDAY: 0.6})
    assert invalid == {TUESDAY: 22}  # 22 of 25 is under 90%
    two = rows.index.get_level_values("timestamp").isin(thin[:2])
    rows["label"] = np.where(two, rows["pred"], rows["label"])  # two of the bars are whole again
    values, invalid = script.daily_values(rows, due)
    assert values.to_dict() == pytest.approx({MONDAY: 0.6, TUESDAY: 1.0})
    assert invalid == {}
    values, invalid = script.daily_values(rows, {MONDAY: 25, date(2024, 3, 6): 25})  # a session without rows
    assert list(values.index) == [MONDAY]
    assert invalid == {date(2024, 3, 6): 0}
    values, invalid = script.daily_values(bars(MONDAY, 25, names=89), {MONDAY: 25})
    assert values.empty
    assert invalid == {MONDAY: 0}


def test_errors_and_outcomes_by_hand(script: ModuleType) -> None:
    # 1, -1, 1, -1 ...: variance 1 (n) and 8/7 (n - 1); autocovariances -7/8, 6/8, -5/8, 4/8, -3/8
    simple, linked = script.errors(np.array([1.0, -1.0] * 4))
    assert simple == pytest.approx((8 / 7 / 8) ** 0.5)
    total = 1 + 2 * (-7 / 8 * 5 / 6 + 6 / 8 * 4 / 6 - 5 / 8 * 3 / 6 + 4 / 8 * 2 / 6 - 3 / 8 * 1 / 6)
    assert linked == pytest.approx((max(total, 0) / 8) ** 0.5)
    # 1, 1, 1, 1, -1, -1, -1, -1: days that hang together have the larger error
    simple, linked = script.errors(np.array([1.0] * 4 + [-1.0] * 4))
    assert linked > simple
    assert script.outcome(0.010, 2.0, 0.0192) == "alive before costs"
    assert script.outcome(0.009, 2.5, 0.0192) == "alive, but weak"
    assert script.outcome(0.010, 1.99, 0.0192) == "decayed"
    assert script.outcome(0.010, float("nan"), 0.0192) == "decayed"


@pytest.mark.parametrize("good", [240, 239])
def test_read_needs_enough_sessions(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
    good: int,
) -> None:  # fmt: skip
    """On made-up rows of past days, with the clock on the day of the look."""
    monkeypatch.setattr(script, "today", lambda: date(2028, 1, 10))
    days = CAL.sessions(date(2024, 1, 2), date(2025, 1, 31))[:252]
    monkeypatch.setattr(script, "counted_sessions", lambda _: days)
    monkeypatch.setattr(script, "open_all", lambda: (None, SimpleNamespace(calendar=CAL, close=lambda: None)))
    monkeypatch.setattr(script, "minutes_open", lambda *_: 60)  # 3 and 2 bars a day keep the test small
    for i, day in enumerate(days):
        for s, count in zip(script.SHADOWS, (3, 2), strict=True):
            rows = bars(day, count if i < good else 1, flip=i % 2)
            rows.to_parquet(tmp_path / f"{day}-{s.name}.parquet")
    assert script.main(["read", str(tmp_path)]) == (0 if good == 240 else 1)
    out = capsys.readouterr().out
    assert f"ridge_15m_lean_shadow: {(good * 3 + 252 - good) * 100} rows, {good} valid sessions of 252" in out
    # half the days 1, the others 1/3: the mean is 2/3; 30 minutes: 1 and 0
    assert ("ridge_15m_lean_shadow: mean +0.6667" in out) is (good == 240)
    assert ("ridge_30m_lean_shadow: mean +0.5000" in out) is (good == 240)
    assert ("alive before costs" in out) is (good == 240)
    assert ("no figure" in out) is (good == 239)
    (tmp_path / f"{days[0]}-ridge_15m_lean_shadow.parquet").unlink()
    with pytest.raises(SystemExit, match="1 session files are missing"):
        script.main(["read", str(tmp_path)])


def test_rows_are_made_in_portions(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ctx = SimpleNamespace(calendar=CAL, close=lambda: None)
    monkeypatch.setattr(script, "open_all", lambda: (None, ctx))
    monkeypatch.setattr(script, "peak_mb", lambda: 1)
    monkeypatch.setattr(script, "AT_ONCE", 3)
    evenings: list[date] = []

    def evening(_system: object, _ctx: object, out: Path, last: date, counted: bool) -> None:
        assert not counted
        evenings.append(last)
        before = CAL.previous_session(last)
        for s in script.SHADOWS:
            folder = out / "models" / s.name
            folder.mkdir(parents=True)
            pd.concat([bars(before, 1), bars(last, 2)]).to_parquet(folder / "predictions.parquet")

    monkeypatch.setattr(script, "evening", evening)
    assert script.main(["rows", str(tmp_path), "--test"]) == 3  # more to do
    assert script.main(["rows", str(tmp_path), "--test"]) == 0
    assert evenings == CAL.sessions(date(2026, 12, 18), date(2026, 12, 24))  # each once
    files = sorted(tmp_path.iterdir())
    assert len(files) == 10  # two models, and no evening's folder is left
    for file in files:
        rows = pd.read_parquet(file)
        assert set(script.days_of(rows)) == {date.fromisoformat(file.name[:10])}


def test_compare_notices_the_last_bit(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "rows").mkdir()
    for s in script.SHADOWS:
        days = [date(2026, 12, 23), date(2026, 12, 24)]
        rows = pd.concat([bars(d, 2) for d in days])
        rows["label_end"] = rows.index.get_level_values("timestamp")
        for folder in (tmp_path / "stored" / s.name, tmp_path / "batch" / "models" / s.name):
            folder.mkdir(parents=True)
            rows.to_parquet(folder / "predictions.parquet")
        for d in days:
            rows[script.days_of(rows) == d].to_parquet(tmp_path / "rows" / f"{d}-{s.name}.parquet")

    def verdict() -> bool:
        code = script.main(["compare", str(tmp_path), str(tmp_path / "stored")])
        assert f"STORED ROWS REPRODUCED: {code == 0}" in capsys.readouterr().out
        return bool(code == 0)

    assert verdict()
    for day, still in ((date(2026, 12, 23), True), (date(2026, 12, 24), False)):
        file = tmp_path / "rows" / f"{day}-ridge_15m_lean_shadow.parquet"
        rows = pd.read_parquet(file)
        rows.iloc[5, 0] = np.nextafter(rows.iloc[5, 0], np.inf)
        rows.to_parquet(file)
        assert verdict() is still


@needs_docs
def test_the_entry_names_the_scripts_checksums() -> None:
    entry = (JOURNAL / "2026-12-25-model-shadows-second-reading.md").read_text(encoding="utf-8")
    for file in (SCRIPT, SCRIPT.with_suffix(".sh")):
        source = file.read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(source).hexdigest() in entry, f"{file.name} changed: see the entry's rules"


def test_a_paper_account_still_fetches_what_the_reading_needs() -> None:
    """The reading needs the IEX minute bars of each month's members and the core funds, with 25 sessions before
    each day. `model_sleeve` fetches them before every open. If it goes, or asks for less, another monthly fetch
    is needed until 2027-12-29 (the entry, "The bars")."""
    paper = load_system_config(REPO / "configs/system.yaml").paper
    [sleeve] = [s for s in paper.sleeves if s.name == "model_sleeve"]
    run = load_run_config(REPO / sleeve.strategy_config)
    assert sleeve.enabled
    assert run.symbols == "members+core"
    assert sleeve.feed is Feed.IEX
    assert run.timeframe is Timeframe.MIN1
    assert run.warmup_sessions >= 25
