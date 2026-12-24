"""Model challengers on forward data: nightly features with the training code, predictions, scoring."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from tests.features.conftest import CAL, noisy_bars
from walkforward.config import ModelShadowConfig, load_system_config
from walkforward.data.bars import Timeframe
from walkforward.features import store as store_mod
from walkforward.features.registry import load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models import forward as forward_mod
from walkforward.models.forward import ForwardModel, code_hash, label_cost, sessions_of
from walkforward.models.linear import RidgeModel
from walkforward.models.registry import ModelConfig, resolve_version, save_model

REPO = Path(__file__).resolve().parents[2]
DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 3, 31))[:30]
FEATURES = ["ret_15m", "rv_30m", "rank_ret_60m", "ret_60m_vs_spy", "minute_of_session"]


def ctx(data: dict[str, pd.DataFrame]) -> SimpleNamespace:
    calls: list[tuple[str, Timeframe | None]] = []

    def get_bars(
        syms: list[str], start: date, end: date, timeframe: Timeframe, *, feed: Any, offline: bool = False
    ) -> pd.DataFrame:
        calls.append(("bars", timeframe))
        parts = []
        for s in syms:
            df = data[s].drop(columns=["adj_factor"]).copy()
            days = pd.DatetimeIndex(df.index).tz_convert("America/New_York").date
            df = df[(days >= start) & (days <= end)]  # like the cache: only the asked range
            df["symbol"] = s
            parts.append(df.set_index("symbol", append=True))
        return pd.concat(parts)

    def ensure(syms: list[str], start: date, end: date, timeframe: Timeframe, feed: Any) -> None:
        calls.append(("ensure", timeframe))

    cache = SimpleNamespace(get_bars=get_bars, ensure=ensure, snapshot_hash=lambda *a: "d" * 64)
    actions = SimpleNamespace(
        read=lambda syms: pd.DataFrame(), ensure=lambda *a: calls.append(("actions", None))
    )
    return SimpleNamespace(cache=cache, actions=actions, calendar=CAL, calls=calls)


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(store_mod, "adjustment_factor", lambda c, bars, *a: np.ones(len(bars)))
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(
        update={
            "universe": system.universe.model_copy(update={"core": ["SPY", "AAA", "BBB"]}),
            "data": system.data.model_copy(update={"root": tmp_path / "data"}),
            "paper": system.paper.model_copy(update={"state_dir": tmp_path / "live", "model_shadows": []}),
        }
    )
    data = {"SPY": noisy_bars(1, 30), "AAA": noisy_bars(2, 30), "BBB": noisy_bars(3, 30)}
    context = ctx(data)
    set_path = tmp_path / "fs.yaml"
    set_path.write_text(
        yaml.safe_dump(
            {
                "name": "fs",
                "kind": "intraday",
                "symbols": "core",
                "start": DAYS[0].isoformat(),
                "features": FEATURES,
            }
        )
    )
    # the "training" dataset: the full history, built once
    fset = load_feature_set(set_path)
    full_store = FeatureStore(tmp_path / "train")
    DatasetBuilder(context, system, fset, full_store, end=DAYS[-1]).build()  # type: ignore[arg-type]
    full = pd.read_parquet(full_store.panel_path(fset))
    train = full.dropna(subset=["label_15m"])
    model = RidgeModel({"alpha": 1.0}, seed=1).fit(train[FEATURES], train["label_15m"])
    folder = tmp_path / "models" / "v1"
    save_model(model, folder)
    cfg = ModelConfig.model_validate({"name": "m", "feature_set": str(set_path), "label": "15m"})
    (folder / "config.json").write_text(cfg.model_dump_json(), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"label_cost": 0.0008}), encoding="utf-8")
    shadow = ModelShadowConfig(name="ms", model_version="v1", start=DAYS[22], lookback_sessions=10)
    fm = ForwardModel(context, system, shadow, models_dir=tmp_path / "models")  # type: ignore[arg-type]
    return fm, model, full, context


def test_forward_predictions_match_the_training_pipeline(setup) -> None:  # type: ignore[no-untyped-def]
    fm, model, full, _ = setup
    assert fm.summary().line() == "ms (model shadow): no forward sessions yet"
    assert fm.update(DAYS[21]) == 0  # before the start
    rows = fm.update(DAYS[25])
    p = fm.predictions()
    days = set(sessions_of(p.index))
    assert days == set(DAYS[22:26])  # from the start, within the recompute window
    assert rows == len(p)
    # parity: the nightly window computes the same features (and predictions) as the full build
    expected = model.predict(full.loc[p.index, FEATURES])
    assert np.allclose(p["pred"].to_numpy(), expected)
    assert np.allclose(p["label"].to_numpy(), full.loc[p.index, "label_15m"].to_numpy(), equal_nan=True)
    assert not (fm.dir / "work").exists()  # the scratch store is discarded


def test_forward_trades_pay_the_system_cost(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[25])
    always = fm.config.trades.model_copy(update={"edge_cost_multiple": 0.0})
    fm.config = fm.config.model_copy(update={"trades": always})
    before = fm.summary()
    costs = fm.system.costs.model_copy(update={"multiplier": 2.0})  # 16 bps; the labels stay net of 8
    fm.system = fm.system.model_copy(update={"costs": costs})
    after = fm.summary()
    assert after.trades == before.trades > 0
    assert after.total_return[1.0] < before.total_return[1.0]


def test_upsert_and_summary(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[25])
    fm.update(DAYS[26])
    p = fm.predictions()
    assert not p.index.duplicated().any()
    assert set(sessions_of(p.index)) == set(DAYS[22:27])
    s = fm.summary()
    assert s.sessions == 5
    assert s.decisions == len(p.dropna(subset=["label"]))
    assert np.isfinite(s.ic)
    assert s.total_return[2.0] <= s.total_return[1.0]
    assert len(s.daily) == 5
    assert "ms (model shadow): 5 sessions, IC" in s.line()


def test_refresh_fetches_minutes_daily_and_actions(setup) -> None:  # type: ignore[no-untyped-def]
    fm, _, _, context = setup
    context.calls.clear()
    fm.refresh(DAYS[25])  # fetches only: no bars are read back
    assert context.calls == [("ensure", Timeframe.MIN1), ("ensure", Timeframe.DAY1), ("actions", None)]


def test_missing_version_and_label_cost_fallback(  # type: ignore[no-untyped-def]
    setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fm, *_ = setup
    shadow = ModelShadowConfig(name="x", model_version="nope", start=DAYS[0])
    with pytest.raises(FileNotFoundError, match="nope"):
        ForwardModel(fm.ctx, fm.system, shadow, models_dir=tmp_path / "models")
    folder = tmp_path / "models" / "v1"
    (folder / "summary.json").write_text("{}", encoding="utf-8")

    class Store:
        def __init__(self, root: Path) -> None: ...

        def manifest(self, fset: object) -> dict[str, object]:
            return {"label_cost": 0.0006}

    monkeypatch.setattr(forward_mod, "FeatureStore", Store)
    assert label_cost(folder, fm.system) == pytest.approx(0.0006)


def test_resolve_latest_version(tmp_path: Path) -> None:
    for name in (
        "m-20270104-090000-aaaaaaaa",
        "m-20270201-090000-bbbbbbbb",
        "m_lean-20270301-090000-cccccccc",  # another config whose name starts the same
        "m-noa-20270301-090000-dddddddd",  # an ablation run
    ):
        (tmp_path / name).mkdir()
    assert resolve_version(tmp_path, "latest:m") == "m-20270201-090000-bbbbbbbb"
    assert resolve_version(tmp_path, "m-20270104-090000-aaaaaaaa") == "m-20270104-090000-aaaaaaaa"
    with pytest.raises(FileNotFoundError, match="no version of model 'x'"):
        resolve_version(tmp_path, "latest:x")


# ---------------------------------------------------------------- where the rows come from
T0 = datetime(2027, 2, 10, 22, 0, tzinfo=UTC)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lines_of(fm: ForwardModel) -> list[dict[str, Any]]:
    return [json.loads(line) for line in fm.log_path.read_text(encoding="utf-8").splitlines()]


def other_version(fm: ForwardModel, tmp_path: Path, warned: list[str]) -> ForwardModel:
    """The same shadow, now naming model version v2, which predicts something else."""
    folder = tmp_path / "models" / "v2"
    shutil.copytree(tmp_path / "models" / "v1", folder)
    fm.model.model.coef_ = -fm.model.model.coef_  # type: ignore[attr-defined]
    save_model(fm.model, folder)
    cfg = fm.cfg.model_copy(update={"model_version": "v2"})
    return ForwardModel(fm.ctx, fm.system, cfg, models_dir=tmp_path / "models", warn=warned.append)


def test_every_update_adds_a_line_that_chains_to_the_last(  # type: ignore[no-untyped-def]
    setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    fm, *_ = setup
    warned: list[str] = []
    fm.warn, fm.now = warned.append, lambda: T0
    monkeypatch.setattr(forward_mod, "git_commit", lambda: "unknown")  # as in the image, which has no git
    rows = fm.update(DAYS[25])
    first_file = sha(fm.path)
    again = fm.update(DAYS[28])
    one, two = lines_of(fm)
    assert one == {
        "at": "2027-02-10T22:00:00+00:00",
        "session": DAYS[25].isoformat(),
        "sessions": [d.isoformat() for d in DAYS[22:26]],
        "kept": [],
        "rows": rows,
        "version": "v1",
        "features": fm.fset.hash,
        "code": code_hash(),
        "commit": "unknown",
        "before": None,
        "after": first_file,
    }
    assert two["sessions"] == [d.isoformat() for d in DAYS[23:29]]  # the last six are written again
    assert (two["rows"], two["before"], two["after"]) == (again, first_file, sha(fm.path))
    assert warned == []
    assert not list(fm.dir.glob("*.tmp"))


def test_nothing_is_logged_before_the_start(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    assert fm.update(DAYS[21]) == 0
    assert not fm.log_path.exists()


def test_a_new_version_never_rewrites_the_old_ones_sessions(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[25])
    old = fm.predictions()
    warned: list[str] = []
    new = other_version(fm, tmp_path, warned)
    rows = new.update(DAYS[26])
    p = new.predictions()
    days = sessions_of(p.index)
    pd.testing.assert_frame_equal(p[days < DAYS[26]], old)  # untouched, though in the recompute window
    assert set(days) == set(DAYS[22:27])
    assert rows == int((days == DAYS[26]).sum()) > 0
    line = lines_of(new)[-1]
    assert (line["version"], line["sessions"]) == ("v2", [DAYS[26].isoformat()])
    assert line["kept"] == [d.isoformat() for d in DAYS[22:26]]
    assert len(warned) == 1
    assert "v1" in warned[0]
    assert "v2" in warned[0]
    # later nights: no second alert, its own session is written again, the old ones never
    new.update(DAYS[27])
    assert len(warned) == 1
    assert lines_of(new)[-1]["sessions"] == [d.isoformat() for d in DAYS[26:28]]
    p = new.predictions()
    pd.testing.assert_frame_equal(p[sessions_of(p.index) < DAYS[26]], old)


def test_back_to_the_first_version(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[24])
    first = ForwardModel(fm.ctx, fm.system, fm.cfg, models_dir=tmp_path / "models")
    new = other_version(fm, tmp_path, [])
    new.update(DAYS[25])
    second = new.predictions()
    first.update(DAYS[26])
    p = first.predictions()
    kept = sessions_of(p.index) == DAYS[25]
    pd.testing.assert_frame_equal(p[kept], second[sessions_of(second.index) == DAYS[25]])
    assert lines_of(first)[-1]["sessions"] == [d.isoformat() for d in [*DAYS[22:25], DAYS[26]]]


def test_a_change_between_two_nights_is_reported(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    warned: list[str] = []
    fm.warn = warned.append
    fm.update(DAYS[25])
    edited = fm.predictions()
    edited["pred"] = 0.0
    edited.to_parquet(fm.path)
    changed = sha(fm.path)
    fm.update(DAYS[26])
    one, two = lines_of(fm)
    assert one["after"] != two["before"] == changed
    assert len(warned) == 1
    assert "changed since" in warned[0]
    fm.update(DAYS[27])
    assert len(warned) == 1


def test_interrupted_between_file_and_log(setup, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    warned: list[str] = []
    fm.warn = warned.append
    fm.update(DAYS[25])
    with monkeypatch.context() as m:

        def killed(line: dict[str, object]) -> None:
            raise KeyboardInterrupt

        m.setattr(fm, "_append", killed)
        with pytest.raises(KeyboardInterrupt):
            fm.update(DAYS[26])
    unlogged = sha(fm.path)
    with fm.log_path.open("a", encoding="utf-8") as fh:
        fh.write('{"at": "2027-02')  # and a line cut off half way
    fm.update(DAYS[27])
    text = fm.log_path.read_text(encoding="utf-8").splitlines()
    assert len(text) == 3
    assert text[1] == '{"at": "2027-02'
    last = json.loads(text[2])
    assert last["before"] == unlogged  # the gap shows...
    assert len(warned) == 1
    assert "changed since" in warned[0]
    assert DAYS[26].isoformat() in last["sessions"]  # ...and the session has its line now


def test_a_failing_log_does_not_stop_the_predictions(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    warned: list[str] = []
    fm.warn = warned.append
    fm.log_path.mkdir(parents=True)  # neither readable nor writable as a file
    assert fm.update(DAYS[25]) > 0
    assert set(sessions_of(fm.predictions().index)) == set(DAYS[22:26])
    before = fm.predictions()
    fm.update(DAYS[26])  # who wrote the earlier sessions is unknown: only new ones are written
    p = fm.predictions()
    pd.testing.assert_frame_equal(p[sessions_of(p.index) < DAYS[26]], before)
    assert set(sessions_of(p.index)) == set(DAYS[22:27])
    assert any("can't be read" in w for w in warned)
    assert any("not written" in w for w in warned)


def test_lines_without_the_needed_fields_are_skipped(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.dir.mkdir(parents=True)
    fm.log_path.write_text(
        '5\n{"version": "v9"}\n\n{"version": 1, "sessions": 2, "after": 3}\n', encoding="utf-8"
    )
    fm.update(DAYS[25])
    assert set(sessions_of(fm.predictions().index)) == set(DAYS[22:26])


def test_an_older_session_does_not_delete_newer_ones(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[28])
    fm.update(DAYS[25])  # `wf paper eod --date` of a past day
    assert set(sessions_of(fm.predictions().index)) == set(DAYS[22:29])


def test_code_hash_sees_features_labels_and_models(tmp_path: Path) -> None:
    for folder in ("features", "labels", "models", "research", "live"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.py").write_bytes(b"x = 1\ny = 2\n")
    start = code_hash(tmp_path)
    (tmp_path / "live" / "a.py").write_bytes(b"x = 2\n")
    (tmp_path / "research" / "a.py").write_bytes(b"x = 2\n")
    (tmp_path / "labels" / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")  # a Windows checkout
    assert code_hash(tmp_path) == start
    seen = {start}
    for folder in ("features", "labels", "models"):
        (tmp_path / folder / "a.py").write_bytes(b"x = 3\n")
        seen.add(code_hash(tmp_path))
    (tmp_path / "labels" / "a.py").rename(tmp_path / "labels" / "b.py")
    seen.add(code_hash(tmp_path))
    (tmp_path / "research" / "walk_forward.py").write_bytes(b"x = 1\n")  # the rank correlation
    seen.add(code_hash(tmp_path))
    (tmp_path / "research" / "walk_forward.py").write_bytes(b"x = 2\n")
    seen.add(code_hash(tmp_path))
    assert len(seen) == 7


def forget(fm: ForwardModel, sessions: set[date]) -> None:
    """Take `sessions` out of the log's lines, as if they had been written before the log existed."""
    gone = {d.isoformat() for d in sessions}
    lines = [{**line, "sessions": [s for s in line["sessions"] if s not in gone]} for line in lines_of(fm)]
    fm.log_path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def test_sessions_without_a_line_belong_to_the_version_logged_around_them(  # type: ignore[no-untyped-def]
    setup, tmp_path: Path
) -> None:
    fm, *_ = setup
    fm.update(DAYS[25])
    fm.update(DAYS[26])
    forget(fm, {DAYS[23], DAYS[26]})  # one from before the log, one whose line was lost
    old = fm.predictions()
    new = other_version(fm, tmp_path, [])
    for i in (27, 28):  # the second night the log's last line is already the new version's
        new.update(DAYS[i])
        p = new.predictions()
        pd.testing.assert_frame_equal(p[sessions_of(p.index) < DAYS[27]], old)
        assert {DAYS[23].isoformat(), DAYS[26].isoformat()} <= set(lines_of(new)[-1]["kept"])


def test_unlogged_sessions_are_the_running_versions_while_the_log_agrees(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[25])
    forget(fm, {DAYS[24], DAYS[25]})
    fm.update(DAYS[26])
    assert lines_of(fm)[-1]["sessions"] == [d.isoformat() for d in DAYS[22:27]]
    fm.log_path.unlink()  # no line at all: written again too
    fm.update(DAYS[27])
    assert lines_of(fm)[-1]["sessions"] == [d.isoformat() for d in DAYS[22:28]]


def busy(monkeypatch: pytest.MonkeyPatch, times: int) -> list[float]:
    """The first `times` swaps fail, as when another program has the file open on Windows."""
    real = Path.replace
    failed: list[int] = []
    waits: list[float] = []

    def replace(self: Path, target: Path) -> Path:
        if len(failed) < times:
            failed.append(1)
            raise PermissionError("in use")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    # only this module's own waits: `subprocess` (git) sleeps too when the computer is busy
    monkeypatch.setattr(forward_mod, "time", SimpleNamespace(time=time.time, sleep=waits.append))
    return waits


def test_the_swap_is_tried_again_while_the_file_is_in_use(setup, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    waits = busy(monkeypatch, 2)
    fm.update(DAYS[25])
    assert waits == list(forward_mod.SWAP_WAITS[:2])
    assert lines_of(fm)[-1]["after"] == sha(fm.path)


def test_a_file_that_stays_in_use_keeps_the_old_record(setup, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[25])
    before = sha(fm.path)
    waits = busy(monkeypatch, 99)
    with pytest.raises(PermissionError):
        fm.update(DAYS[26])
    assert waits == list(forward_mod.SWAP_WAITS)
    assert sha(fm.path) == before
    assert len(lines_of(fm)) == 1
    assert not list(fm.dir.glob("*.tmp"))


def test_stale_temporary_files_are_removed_by_age(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.dir.mkdir(parents=True)
    old, recent = fm.dir / "predictions.parquet.old.tmp", fm.dir / "predictions.parquet.new.tmp"
    for path in (old, recent):
        path.write_text("cut off")
    two_days_ago = old.stat().st_mtime - 2 * 86_400
    os.utime(old, (two_days_ago, two_days_ago))
    fm.update(DAYS[25])
    assert list(fm.dir.glob("*.tmp")) == [recent]  # perhaps another process is still writing it
