"""One reading of the two frozen models on 2028-01-10 (2026-12-25-model-shadows-second-reading.md). Started by
2026-12-25-shadow-reading.sh, inside a container, with the code of the frozen commit:

- `rows OUT`: each counted session, or with `--test` each test session, as the evening job calculated it
  (`ForwardModel.update` with this session as the last one); only its own rows are kept. One file a session
  and model, so a stopped run goes on where it was. At most ten sessions a call, because memory grows with
  each: exit code 3 means "more to do".
- `batch OUT`: the evening of the last test session, with all sessions that the job wrote then.
- `compare OUT STORED`: both against the rows that the job stored. Equality and largest differences only.
- `read OUT`: the figure. Refuses before the look.

Nothing here gives a figure before the look: `rows` refuses the counted sessions, `read` refuses altogether,
and the calculation itself refuses rows of any day since the shadows began.
"""

import argparse
import hashlib
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.models.forward import PACKAGE, ForwardModel, code_hash
from walkforward.models.train import daily_ic
from walkforward.research.walk_forward import WalkForwardResult

NY = "America/New_York"
START = date(2026, 12, 29)  # the first counted session; moves only by the entry's rule, before it opens
COUNT = 252
LOOK = date(2028, 1, 10)
LIVE_SINCE = date(2026, 12, 17)  # the first day a shadow ran: no figure on any day from here before the look
TESTED = (date(2026, 12, 18), date(2026, 12, 24))
CODE = "576bf3add6e050ab"  # how the frozen commit's `code_hash` begins
LIBRARIES = {
    "numpy": "2.5.5",
    "pandas": "3.1.2",
    "scikit-learn": "1.10.0",
    "scipy": "1.18.1",
    "pyarrow": "26.0.1",
}
MIN_NAMES = 90  # ranked names a bar needs
MIN_BARS = 0.9  # share of a session's bars that must be left
MIN_SESSIONS = 240
LAGS = 5  # Newey-West
BAR = 2.0  # t, one-sided
GRID = 15  # minutes between bars
AT_ONCE = 10  # sessions a call of `rows`
MORE = 3  # its exit code while sessions are left


@dataclass(frozen=True)
class Shadow:
    name: str
    version: str
    minutes: int  # the label's horizon
    began: date  # its first day as a shadow
    research: float


SHADOWS = (
    Shadow(
        "ridge_15m_lean_shadow", "ridge_15m_lean-20261221-010552-15cc7844", 15, date(2026, 12, 17), 0.0192
    ),
    Shadow(
        "ridge_30m_lean_shadow", "ridge_30m_lean-20261221-012334-2b7b429c", 30, date(2026, 12, 18), 0.0118
    ),
)


class Refused(SystemExit):
    pass


def today() -> date:
    return datetime.now(ZoneInfo(NY)).date()


def days_of(frame: pd.DataFrame) -> np.ndarray:
    return np.asarray(pd.DatetimeIndex(frame.index.get_level_values("timestamp")).tz_convert(NY).date)


# ---------------------------------------------------------------- the rows
def counted_sessions(calendar: Any) -> list[date]:
    found: list[date] = calendar.sessions(START, LOOK)[:COUNT]
    if len(found) != COUNT or found[-1] >= LOOK:
        raise SystemExit(f"the {COUNT} sessions from {START} don't end before {LOOK}")
    return found


def refuse_before_the_look() -> None:
    if today() < LOOK:
        raise Refused(f"refused: the reading is on {LOOK}, not before")


def peak_mb() -> int:
    [line] = [x for x in Path("/proc/self/status").read_text().splitlines() if x.startswith("VmHWM")]
    return int(line.split()[1]) // 1024


def open_all() -> tuple[Any, Any]:
    if Path.cwd() / "walkforward" != PACKAGE:
        raise SystemExit(f"wrong code: {PACKAGE}")
    if not code_hash().startswith(CODE):
        raise SystemExit(f"wrong code: hash {code_hash()[:16]}, not {CODE}")
    found = {name: version(name) for name in LIBRARIES}
    if found != LIBRARIES:
        raise SystemExit(f"wrong libraries: {found}")
    system = load_system_config()
    named = {(c.name, c.model_version) for c in system.paper.model_shadows}
    if named != {(s.name, s.version) for s in SHADOWS}:
        raise SystemExit("the frozen configuration names other models")
    ctx = service.open_data(system, None, offline=True, whatever_added=True)
    if ctx.added_problem:  # the services go on without the unreadable table, a reading must not
        ctx.close()
        raise SystemExit(f"the added corporate actions can't all be read: {ctx.added_problem}")
    return system, ctx


def evening(system: Any, ctx: Any, out: Path, last: date, counted: bool) -> None:
    """The evening job of session `last` for both models, written below `out`. They share their features, so
    these are calculated once."""
    paper = system.paper.model_copy(update={"state_dir": out})
    system = system.model_copy(update={"paper": paper})
    configs = {c.name: c for c in system.paper.model_shadows}
    panels: dict[str, pd.DataFrame] = {}
    for shadow in SHADOWS:
        start = START if counted else shadow.began
        fm = ForwardModel(ctx, system, configs[shadow.name].model_copy(update={"start": start}))
        compute, key = fm.features, fm.fset.hash

        def features(session: date, compute: Any = compute, key: str = key) -> pd.DataFrame:
            if key not in panels:
                panels[key] = compute(session)
            return panels[key]

        fm.features = features  # type: ignore[method-assign]
        fm.update(last)


def write_rows(out: Path, test: bool) -> int:
    if not test:
        refuse_before_the_look()
    system, ctx = open_all()
    sessions = ctx.calendar.sessions(*TESTED) if test else counted_sessions(ctx.calendar)
    out.mkdir(parents=True, exist_ok=True)
    wanted = {d: {s.name: out / f"{d}-{s.name}.parquet" for s in SHADOWS} for d in sessions}
    left = [d for d in sessions if not all(f.exists() for f in wanted[d].values())]
    for day in left[:AT_ONCE]:
        files = wanted[day]
        began = time.perf_counter()
        scratch = out / f"evening-{day}"
        evening(system, ctx, scratch, day, not test)
        for name, file in files.items():
            rows = pd.read_parquet(scratch / "models" / name / "predictions.parquet")
            tmp = file.with_suffix(".tmp")
            rows[days_of(rows) == day].to_parquet(tmp)
            tmp.replace(file)
        shutil.rmtree(scratch)
        took = time.perf_counter() - began
        print(f"{day}: {took:.0f} s, highest memory of this call {peak_mb()} MB", flush=True)
    ctx.close()
    return MORE if len(left) > AT_ONCE else 0


# ---------------------------------------------------------------- the test
def digest(frame: pd.DataFrame) -> str:
    """Of the index and the raw bytes of every column: a change in the last bit shows."""
    h = hashlib.sha256()
    for name in map(str, frame.index.names):
        h.update("|".join(frame.index.get_level_values(name).astype(str)).encode())
    for c in frame.columns:
        v = frame[c]
        h.update(f"{c}:{v.dtype}".encode())
        if v.dtype.kind in "fiub":
            h.update(v.to_numpy().tobytes())
        else:
            h.update("|".join("" if pd.isna(x) else str(x) for x in v).encode())
    return h.hexdigest()


def largest(a: pd.Series, b: pd.Series) -> float:
    """The largest absolute difference; infinite if only one side has a value."""
    x, y = a.to_numpy(float), b.to_numpy(float)
    if (np.isnan(x) != np.isnan(y)).any():
        return float("inf")
    both = ~np.isnan(x)
    return float(np.abs(x[both] - y[both]).max()) if both.any() else 0.0


def rows_line(a: pd.DataFrame, b: pd.DataFrame) -> tuple[bool, str]:
    if not a.index.equals(b.index):
        return False, f"UNEQUAL: other rows ({len(a)} and {len(b)})"
    same = digest(a) == digest(b)
    return same, (
        f"{'EQUAL' if same else 'UNEQUAL'}: rows {len(a)}, predictions differ by at most "
        f"{largest(a['pred'], b['pred']):g}, labels by at most {largest(a['label'], b['label']):g}, "
        f"end times {'EQUAL' if a['label_end'].equals(b['label_end']) else 'UNEQUAL'}, "
        f"sha256 {digest(a)[:16]}"
    )


def compare(out: Path, stored: Path) -> int:
    """The batch must equal the stored rows to the last bit. A session calculated alone must do so for the
    last one; the earlier ones were rewritten by later evenings, in a matrix product of another size."""
    ok = True
    for s in SHADOWS:
        kept = pd.read_parquet(stored / s.name / "predictions.parquet").sort_index()
        batch = pd.read_parquet(out / "batch" / "models" / s.name / "predictions.parquet").sort_index()
        same, text = rows_line(batch, kept)
        print(f"{s.name}\n  the evening of {TESTED[1]}, all its sessions: {text}")
        ok &= same
        for file in sorted((out / "rows").glob(f"*-{s.name}.parquet")):
            alone, day = pd.read_parquet(file).sort_index(), date.fromisoformat(file.name[:10])
            same, text = rows_line(alone, kept[days_of(kept) == day])
            print(f"  {day} alone: {text}")
            ok &= same or day != TESTED[1]
    print(f"STORED ROWS REPRODUCED: {ok}")
    return 0 if ok else 1


# ---------------------------------------------------------------- the figure
def refuse_early(days: np.ndarray) -> None:
    if today() < LOOK and len(days) and max(days) >= LIVE_SINCE:
        raise Refused(f"refused: no ranking figure of a day since {LIVE_SINCE} before {LOOK}")


def minutes_open(calendar: Any, day: date) -> int:
    opened, closed = calendar.open_close(day)
    return round((closed - opened).total_seconds() / 60)


def bars_due(length: int, horizon: int) -> int:
    """Bars every 15 minutes from 15 minutes after the open, as long as the horizon ends by the close, in a
    session of `length` minutes."""
    return int((length - GRID - horizon) // GRID) + 1


def daily_values(rows: pd.DataFrame, due: dict[date, int]) -> tuple[pd.Series, dict[date, int]]:
    """Steps 1 to 4 of the entry: (the mean rank correlation of each valid session, bars left in the invalid
    ones). `due` holds every session that counts and the bars it should have."""
    refuse_early(days_of(rows))
    p = rows[np.isin(days_of(rows), list(due))].dropna(subset=["pred", "label"])
    p = p[p.groupby(level="timestamp")["pred"].transform("size") >= MIN_NAMES]
    stamps = pd.Series(days_of(p), index=p.index.get_level_values("timestamp"))
    left = stamps[~stamps.index.duplicated()].value_counts()
    bars = {d: int(left.get(d, 0)) for d in due}
    invalid = {d: n for d, n in bars.items() if n < MIN_BARS * due[d]}
    p = p[~np.isin(days_of(p), list(invalid))]
    if p.empty:
        return pd.Series(dtype=float), invalid
    return daily_ic(WalkForwardResult(windows=[], predictions=p)), invalid


def errors(values: np.ndarray) -> tuple[float, float]:
    """Standard errors of the mean: the simple one, and Newey-West with 5 lags."""
    n, x = len(values), values - values.mean()
    total = float(x @ x) / n
    for lag in range(1, LAGS + 1):
        total += 2 * (1 - lag / (LAGS + 1)) * float(x[lag:] @ x[:-lag]) / n
    return float(values.std(ddof=1) / np.sqrt(n)), float(np.sqrt(max(total, 0.0) / n))


def outcome(mean: float, t: float, research: float) -> str:
    if not t >= BAR:
        return "decayed"
    return "alive before costs" if mean >= research / 2 else "alive, but weak"


def read(out: Path) -> int:
    refuse_before_the_look()
    _, ctx = open_all()
    counted = counted_sessions(ctx.calendar)
    frames, due, missing = {}, {}, []
    for s in SHADOWS:
        files = [out / f"{d}-{s.name}.parquet" for d in counted]
        missing += [f.name for f in files if not f.exists()]
        frames[s.name] = [f for f in files if f.exists()]
        due[s.name] = {d: bars_due(minutes_open(ctx.calendar, d), s.minutes) for d in counted}
    ctx.close()
    if missing:
        raise SystemExit(f"{len(missing)} session files are missing, first {missing[0]}: call `rows` again")
    results = {}
    for s in SHADOWS:  # counts first, for both models, before any figure is printed
        rows = pd.concat([pd.read_parquet(f) for f in frames[s.name]]).sort_index()
        values, invalid = daily_values(rows, due[s.name])
        results[s.name] = values
        print(f"{s.name}: {len(rows)} rows, {len(values)} valid sessions of {COUNT}, sha256 {digest(rows)}")
        for d, n in invalid.items():
            print(f"  invalid: {d}, {n} of {due[s.name][d]} bars")
    if any(len(v) < MIN_SESSIONS for v in results.values()):
        print(f"fewer than {MIN_SESSIONS} valid sessions: no figure. The entry says which outcome applies.")
        return 1
    for s in SHADOWS:
        daily = results[s.name].to_numpy(float)
        simple, linked = errors(daily)
        mean, error = float(daily.mean()), max(simple, linked)
        print(
            f"{s.name}: mean {mean:+.4f}, standard error {error:.4f} (simple {simple:.4f}, Newey-West "
            f"{linked:.4f}), t {mean / error:.2f}, research {s.research:+.4f}: "
            f"{outcome(mean, mean / error, s.research)}"
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["rows", "batch", "compare", "read"])
    parser.add_argument("out", type=Path)
    parser.add_argument("stored", type=Path, nargs="?")
    parser.add_argument("--test", action="store_true", help="rows: the test sessions")
    a = parser.parse_args(argv)
    if a.what == "rows":
        return write_rows(a.out, a.test)
    if a.what == "batch":
        system, ctx = open_all()
        evening(system, ctx, a.out, TESTED[1], counted=False)
        ctx.close()
        return 0
    if a.what == "compare":
        if a.stored is None:
            parser.error("compare OUT STORED")
        return compare(a.out, a.stored)
    return read(a.out)


if __name__ == "__main__":
    raise SystemExit(main())
