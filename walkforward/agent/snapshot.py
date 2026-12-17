"""The research agent's data: everything in `data/` cut at the research cutoff (SPEC §9.4).

The agent container mounts only `data/research/`, so it cannot see the holdout (the last
`evaluator.research_cutoff_months`) or anything forward. This module materializes that folder
from the main data folder, nightly, including derived artifacts:

    bars/<feed>/<timeframe>/symbol=<S>/<period>.parquet   sessions <= cutoff
    manifest.sqlite                                        partitions (hashes of the copies) and
                                                           coverage clipped at the cutoff
    actions/actions.parquet                                ex_date <= cutoff
    universe/universe.parquet                              decision and effective date <= cutoff
    reference/sp500_changes.parquet                        date <= cutoff
    reference/alpaca_assets, symbol_directory              copied as they are: current listings,
                                                           no dates to cut by (names and flags only)
    features/<set>-<hash>/                                 stores built through the cutoff at most
                                                           (later ones are left out); a label that
                                                           ends after the cutoff is blanked

Incremental: a minute-bar month wholly before the cutoff is copied once (and again only if its
hash changes); the cutoff's own month and the daily files are rewritten truncated. A feature store
is copied again only when it is rebuilt. `context/` (the weekly digest) is left
alone: other jobs write it.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from walkforward.config import SystemConfig
from walkforward.data.bars import NY
from walkforward.data.manifest import Manifest, Partition, file_sha256
from walkforward.research.splits import research_cutoff

LABEL_PREFIX = "label_"
LABEL_END_PREFIX = "label_end_"
LABEL_TB_PREFIX = "label_tb_"
# Dated tables and the column each is cut by.
TABLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("actions/actions.parquet", ("ex_date",)),
    ("universe/universe.parquet", ("decision_date", "effective_date")),
    ("reference/sp500_changes.parquet", ("date",)),
)
# Undated reference tables, copied whole (with any `.meta.json` beside them).
UNDATED: tuple[str, ...] = ("reference/alpaca_assets.parquet", "reference/symbol_directory.parquet")
STORE_MANIFEST = "manifest.json"


@dataclass
class SnapshotReport:
    cutoff: date
    copied: int = 0  # partitions copied whole
    truncated: int = 0  # partitions rewritten cut at the cutoff
    unchanged: int = 0  # already current
    skipped: int = 0  # wholly after the cutoff
    tables: int = 0
    feature_sets: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)  # feature stores built past the cutoff
    seconds: float = 0.0

    def line(self) -> str:
        return (
            f"research snapshot through {self.cutoff}: {self.copied} partitions copied, "
            f"{self.truncated} truncated, {self.unchanged} unchanged, {self.skipped} after the cutoff; "
            f"{self.tables} tables; feature sets rewritten: {', '.join(self.feature_sets) or 'none'}"
            + (f"; left out (built past the cutoff): {', '.join(self.left_out)}" if self.left_out else "")
            + f" ({self.seconds:.0f} s)"
        )


def _sessions(timestamps: pd.DatetimeIndex) -> pd.Index:
    return pd.Index(timestamps.tz_convert(NY).date, dtype=object)


def _first_instant_after(cutoff: date) -> pd.Timestamp:
    """Midnight New York time after the cutoff day: nothing at or after it may be seen."""
    return pd.Timestamp(cutoff + timedelta(days=1), tz=NY)


def _write(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp)
    tmp.replace(path)


def _copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(dest)


def _label_end_column(label: str, columns: pd.Index) -> str:
    """The column holding when `label` resolves: `label_end_<h>` for `label_<h>`; a triple-barrier
    label `label_tb_<h>` resolves within the same horizon `<h>`."""
    horizon = label.removeprefix(LABEL_TB_PREFIX) if label.startswith(LABEL_TB_PREFIX) else None
    for name in (LABEL_END_PREFIX + label.removeprefix(LABEL_PREFIX), LABEL_END_PREFIX + (horizon or "")):
        if name in columns:
            return name
    raise ValueError(f"label {label} has no end column: cannot tell whether it looks past the cutoff")


def _timestamps(frame: pd.DataFrame) -> pd.DatetimeIndex:
    """The rows' times: the `timestamp` level of a panel, or a per-symbol file's own time index
    (named in the daily stores, unnamed in the intraday ones)."""
    if isinstance(frame.index, pd.MultiIndex) or frame.index.name == "timestamp":
        return pd.DatetimeIndex(frame.index.get_level_values("timestamp"))
    if isinstance(frame.index, pd.DatetimeIndex):
        return frame.index
    raise ValueError("a feature frame needs a time index")


def cut_features(frame: pd.DataFrame, cutoff: date) -> pd.DataFrame:
    """Rows on or before the cutoff; labels that resolve after it blanked (they would leak it)."""
    ts = _timestamps(frame)
    out = frame[(_sessions(ts) <= cutoff)].copy()
    limit = _first_instant_after(cutoff)
    labels = [c for c in out.columns if c.startswith(LABEL_PREFIX) and not c.startswith(LABEL_END_PREFIX)]
    for label in labels:
        end = pd.to_datetime(out[_label_end_column(label, out.columns)], utc=True)
        late = (end >= limit).to_numpy()
        out.loc[late, label] = float("nan")
    for end_col in [c for c in out.columns if c.startswith(LABEL_END_PREFIX)]:
        end = pd.to_datetime(out[end_col], utc=True)
        out.loc[(end >= limit).to_numpy(), end_col] = pd.NaT
    return out


class ResearchSnapshot:
    """Materialize `dest` (data/research) from `src` (data) as of `cutoff`."""

    def __init__(self, src: Path, dest: Path, cutoff: date) -> None:
        if dest.resolve() == src.resolve():
            raise ValueError("the research snapshot must not be written over the main data folder")
        self.src = src
        self.dest = dest
        self.cutoff = cutoff

    def run(self) -> SnapshotReport:
        started = time.perf_counter()
        report = SnapshotReport(self.cutoff)
        self.dest.mkdir(parents=True, exist_ok=True)
        self._bars(report)
        self._tables(report)
        self._features(report)
        (self.dest / "SNAPSHOT.json").write_text(
            json.dumps({"cutoff": self.cutoff.isoformat()}, indent=2), encoding="utf-8"
        )
        report.seconds = time.perf_counter() - started
        return report

    # ---------------------------------------------------------------- bars
    def _bars(self, report: SnapshotReport) -> None:
        src_manifest = Manifest(self.src / "manifest.sqlite")
        dest_manifest = Manifest(self.dest / "manifest.sqlite")
        cutoff_period = f"{self.cutoff.year:04d}-{self.cutoff.month:02d}"
        for dataset in src_manifest.datasets():
            have = {(p.symbol, p.period): p.sha256 for p in dest_manifest.partitions(dataset)}
            for part in src_manifest.partitions(dataset):
                rel = Path("bars") / dataset / f"symbol={part.symbol}" / f"{part.period}.parquet"
                src, dest = self.src / rel, self.dest / rel
                if not src.exists():
                    continue
                if part.period != "all" and part.period > cutoff_period:
                    report.skipped += 1
                    dest.unlink(missing_ok=True)
                    self._forget(dataset, part)
                    continue
                if part.period != "all" and part.period < cutoff_period:
                    if have.get((part.symbol, part.period)) == part.sha256 and dest.exists():
                        report.unchanged += 1
                        continue
                    _copy(src, dest)
                    rows = part.rows
                    report.copied += 1
                else:  # the cutoff's month, or a daily file spanning all years
                    bars = pd.read_parquet(src)
                    keep = (
                        _sessions(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))) <= self.cutoff
                    )
                    _write(bars[keep], dest)
                    rows = int(keep.sum())
                    report.truncated += 1
                dest_manifest.record_partition(
                    Partition(dataset, part.symbol, part.period, file_sha256(dest), rows, dest.stat().st_size)
                )
            self._coverage(src_manifest, dataset)

    def _forget(self, dataset: str, part: Partition) -> None:
        with sqlite3.connect(self.dest / "manifest.sqlite") as con:
            con.execute(
                "DELETE FROM partitions WHERE dataset=? AND symbol=? AND period=?",
                (dataset, part.symbol, part.period),
            )

    def _coverage(self, src_manifest: Manifest, dataset: str) -> None:
        """The source's coverage, clipped at the cutoff (what the copies actually hold)."""
        rows = []
        for symbol in {p.symbol for p in src_manifest.partitions(dataset)}:
            for start, end in src_manifest.coverage(dataset, symbol):
                if start <= self.cutoff:
                    rows.append((dataset, symbol, start.isoformat(), min(end, self.cutoff).isoformat()))
        with sqlite3.connect(self.dest / "manifest.sqlite") as con:
            con.execute("DELETE FROM coverage WHERE dataset=?", (dataset,))
            con.executemany("INSERT INTO coverage VALUES (?,?,?,?)", rows)

    # ---------------------------------------------------------------- tables
    def _tables(self, report: SnapshotReport) -> None:
        for rel, columns in TABLES:
            src = self.src / rel
            if not src.exists():
                continue
            table = pd.read_parquet(src)
            keep = pd.Series(True, index=table.index)
            for col in columns:
                keep &= pd.to_datetime(table[col]).dt.date <= self.cutoff
            _write(table[keep.to_numpy()], self.dest / rel)
            report.tables += 1
        for rel in UNDATED:
            for src in (self.src / rel, (self.src / rel).with_suffix(".meta.json")):
                if src.exists():
                    _copy(src, self.dest / src.relative_to(self.src))
            report.tables += int((self.src / rel).exists())

    # ---------------------------------------------------------------- feature stores
    def _features(self, report: SnapshotReport) -> None:
        root = self.src / "features"
        if not root.exists():
            return
        for store in sorted(p for p in root.iterdir() if (p / STORE_MANIFEST).exists()):
            manifest = json.loads((store / STORE_MANIFEST).read_text(encoding="utf-8"))
            dest = self.dest / "features" / store.name
            if date.fromisoformat(str(manifest["end"])) > self.cutoff:
                # its prices were adjusted as of its end: a split after the cutoff rescales earlier
                # rows, so even cut rows would hint at it. The agent rebuilds it from cut bars.
                report.left_out.append(store.name)
                continue
            if self._store_current(manifest, dest):
                continue
            self._cut_store(store, dest, manifest)
            report.feature_sets.append(store.name)

    @staticmethod
    def _store_current(manifest: dict[str, object], dest: Path) -> bool:
        """Copied already, from this build (a store ending by the cutoff never changes after)."""
        path = dest / STORE_MANIFEST
        if not path.exists():
            return False
        done = json.loads(path.read_text(encoding="utf-8"))
        return bool(done.get("source_built_at") == manifest.get("built_at"))

    def _cut_store(self, store: Path, dest: Path, manifest: dict[str, object]) -> None:
        if dest.exists():
            shutil.rmtree(dest)
        (dest / "symbols").mkdir(parents=True)
        for src in sorted((store / "symbols").glob("*.parquet")):
            _write(cut_features(pd.read_parquet(src), self.cutoff), dest / "symbols" / src.name)
        panel = cut_features(pd.read_parquet(store / "panel.parquet"), self.cutoff)
        _write(panel, dest / "panel.parquet")
        end = min(date.fromisoformat(str(manifest["end"])), self.cutoff)
        data_hash = hashlib.sha256(f"{manifest.get('data_hash')}|{self.cutoff}".encode()).hexdigest()
        out = {
            **manifest,
            "end": end.isoformat(),
            "rows": len(panel),
            "data_hash": data_hash,
            "source_built_at": manifest.get("built_at"),
            "snapshot_cutoff": self.cutoff.isoformat(),
        }
        (dest / STORE_MANIFEST).write_text(json.dumps(out, indent=2), encoding="utf-8")


def snapshot_now(system: SystemConfig, today: date) -> SnapshotReport:
    """Refresh `agent.research_dir` from `data.root`, cut at today's research cutoff."""
    cutoff = research_cutoff(today, system.evaluator.research_cutoff_months)
    return ResearchSnapshot(system.data.root, system.agent.research_dir, cutoff).run()
