"""Do two versions write the same model-shadow rows? (2026-12-23-model-shadows-reading.md, "Code or data
change"). Started by 2026-12-24-shadow-comparison.sh, inside containers:

- `write OUT`: the evening job's own `ForwardModel.update` with the code on PYTHONPATH, offline, into OUT.
- `compare DIR LIVE`: the versions listed in DIR/versions.txt, each with the next, and the first with its own
  repetition and with the rows the job stored (LIVE).
- `stored OLD NEW`: two copies of data/live/models, on the host: were rows of earlier sessions changed?

It prints equality, counts, the largest difference and hashes only. No correlation, return or other result,
and no company: the reading is registered, and corporate actions can name reserved companies.
"""

import argparse
import hashlib
import json
from datetime import date
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.features import store
from walkforward.models.forward import PACKAGE, ForwardModel, code_hash

SESSIONS = 5  # the entry's number; the job itself writes the last six
NY = "America/New_York"
KEY = ["symbol", "ex_date", "kind"]
PRICED = ("split", "dividend")  # the kinds that change an adjustment factor
LIBRARIES = ("numpy", "pandas", "scikit-learn", "scipy", "pyarrow")


# ---------------------------------------------------------------- write
def write(out: Path, last: date, own_start: bool) -> None:
    if Path.cwd() / "walkforward" != PACKAGE:
        raise SystemExit(f"wrong code: {PACKAGE}")
    system = load_system_config()
    paper = system.paper.model_copy(update={"state_dir": out})
    system = system.model_copy(update={"paper": paper})
    # the runner's way of opening the data, where the version has it
    new = "whatever_added" in service.open_data.__annotations__
    ctx = service.open_data(system, None, offline=True, **({"whatever_added": True} if new else {}))
    first = ctx.calendar.offset_sessions(last, -(SESSIONS - 1))
    factors: dict[str, str] = {}
    adjustment = store.adjustment_factor

    def noted(ctx: Any, bars: pd.DataFrame, *args: Any) -> Any:
        found = adjustment(ctx, bars, *args)
        [symbol] = bars.index.get_level_values("symbol").unique()
        factors[symbol] = hashlib.sha256(found.tobytes()).hexdigest()
        return found

    store.adjustment_factor = noted
    models = {}
    for cfg in system.paper.model_shadows:
        start = cfg.start if own_start else first
        fm = ForwardModel(ctx, system, cfg.model_copy(update={"start": start}))
        compute, seen = fm.features, {}

        def features(session: date, compute: Any = compute, seen: Any = seen) -> pd.DataFrame:
            panel = compute(session)
            seen["panel"] = panel[days_of(panel) >= first]
            return panel

        fm.features = features
        factors.clear()
        fm.update(last)
        begin = ctx.calendar.offset_sessions(last, -cfg.lookback_sessions)
        actions = ctx.actions.read(factors)
        actions["counts"] = (actions["ex_date"] > begin) & (actions["ex_date"] <= last)
        actions.to_parquet(fm.dir / "actions.parquet")
        models[cfg.name] = {
            "version": fm.version,
            "feature_set": fm.fset.hash,
            "inputs": digest(seen["panel"][list(fm.model.features)]),
            "factors": dict(factors),
        }
    ctx.close()
    note = {
        "code": code_hash(),
        "added_problem": getattr(ctx, "added_problem", None),
        "libraries": {name: version(name) for name in LIBRARIES},
        "models": models,
    }
    (out / "note.json").write_text(json.dumps(note))


# ---------------------------------------------------------------- compare
def days_of(frame: pd.DataFrame) -> np.ndarray:
    return np.asarray(pd.DatetimeIndex(frame.index.get_level_values("timestamp")).tz_convert(NY).date)


def digest(frame: pd.DataFrame) -> str:
    """Of the index and the raw bytes of every column: a change in the last bit shows."""
    h = hashlib.sha256()
    for name in frame.index.names:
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
    x, y = digest(a), digest(b)
    ends = a["label_end"].equals(b["label_end"])
    return x == y, (
        f"{word(x == y)}: rows {len(a)}, predictions differ by at most {largest(a['pred'], b['pred']):g}, "
        f"labels by at most {largest(a['label'], b['label']):g}, end times {word(ends)}, "
        f"sha256 {x[:16]} and {y[:16]}"
    )


def word(same: bool) -> str:
    return "EQUAL" if same else "UNEQUAL"


def actions_line(a: pd.DataFrame, b: pd.DataFrame) -> str:
    """How the corporate actions of the same symbols differ: numbers, never a name. Only the last number can
    change a factor: a priced action on a session of the calculation after its first."""
    both = a.merge(b, on=[*KEY, "id"], how="outer", suffixes=("", "_b"), indicator="side")
    gone, new = both["side"] == "left_only", both["side"] == "right_only"
    size = ~gone & ~new & ((both["ratio"] != both["ratio_b"]) | (both["amount"] != both["amount_b"]))
    text = ~gone & ~new & ~size & (both["detail"].fillna("") != both["detail_b"].fillna(""))
    counts = both["counts"].eq(True) | both["counts_b"].eq(True)
    priced = (gone | new | size) & both["kind"].isin(PRICED) & counts
    return (
        f"corporate actions {len(a)} and {len(b)}: {new.sum()} added, {gone.sum()} removed, "
        f"{size.sum()} with another size, {text.sum()} with another text; "
        f"{priced.sum()} of these can change a factor"
    )


def load(folder: Path, name: str) -> pd.DataFrame:
    return pd.read_parquet(folder / "models" / name / "predictions.parquet").sort_index()


def against_stored(ours: Path, live: Path, name: str, code: str, last: date) -> tuple[bool | None, str]:
    """This script's rows against those the evening job itself stored: does the comparison repeat the job?
    `ours` holds the job's own sessions, not the five compared: it predicts all its rows in one matrix
    product, whose last bit depends on the number of rows."""
    lines = (live / name / "predictions.log.jsonl").read_text().splitlines()
    line = json.loads(lines[-1])
    if line["code"] != code or line["session"] != last.isoformat():
        return None, "not possible: the last evening is another session, or other code wrote it"
    sessions = [date.fromisoformat(d) for d in line["sessions"]]
    stored = pd.read_parquet(live / name / "predictions.parquet").sort_index()
    frames = [f[np.isin(days_of(f), sessions)] for f in (load(ours, name), stored)]
    same, text = rows_line(*frames)
    return same, f"{len(sessions)} sessions, {text}"


def stored(old: Path, new: Path) -> int:
    """Two copies of data/live/models: did a later evening write the same rows for the sessions in both?"""
    files = sorted(old.glob("*/predictions.parquet"))
    if not files:
        print(f"no shadow's rows in {old}")
    ok = bool(files)
    for path in files:
        name = path.parent.name
        if not (new / name / path.name).exists():
            print(f"{name}: UNEQUAL: no rows in {new}")
            ok = False
            continue
        a, b = (pd.read_parquet(d / name / "predictions.parquet").sort_index() for d in (old, new))
        common = sorted(set(days_of(a)) & set(days_of(b)))
        same, text = rows_line(*(f[np.isin(days_of(f), common)] for f in (a, b)))
        ok &= same and 0 < len(common) == len(set(days_of(a)))
        print(f"{name}: {len(common)} of {len(set(days_of(a)))} earlier sessions, {text}")
    print(f"ALL EQUAL: {ok}")
    return 0 if ok else 1


def compare(base: Path, live: Path, last: date) -> int:
    versions = (base / "versions.txt").read_text().splitlines()
    folders = [base / str(i) for i in range(len(versions))]
    notes = [json.loads((f / "note.json").read_text()) for f in folders]
    for name, n in zip(versions, notes, strict=True):
        libraries = ", ".join(f"{k} {v}" for k, v in n["libraries"].items())
        problem = "yes" if n["added_problem"] else "none"  # its text is for the log, not for a public page
        print(f"{name}: code hash {n['code'][:16]}, problem with added actions: {problem}; {libraries}")
    pairs = [(i, j, f"{versions[i]} against {versions[j]}") for i, j in pairwise(range(len(versions)))]
    again = json.loads((base / "again" / "note.json").read_text())
    names = list(dict.fromkeys(name for n in notes for name in n["models"]))
    if not names:
        print("no version has a model shadow")
    ok, against_job = bool(names), True
    for name in names:
        if name not in notes[0]["models"]:
            print(f"\n{name}: UNEQUAL: {versions[0]} lacks this shadow")
            ok = False
            continue
        model = notes[0]["models"][name]
        one = load(folders[0], name)
        days = sorted(set(days_of(one)))
        print(f"\n{name}, version {model['version']}")
        print(f"  {len(days)} sessions, {days[0]} to {days[-1]}; {len(model['factors'])} symbols")
        ok &= len(days) == SESSIONS and days[-1] == last
        touched = one.copy()
        touched.iloc[0, 0] = np.nextafter(touched.iloc[0, 0], np.inf)
        caught = not rows_line(one, touched)[0]
        same, text = rows_line(one, load(base / "again", name))
        same &= again["models"][name] == model
        print(f"  control: a change in the last bit of one prediction is noticed: {caught}")
        print(f"  control: {versions[0]} a second time: {text}")
        repeated, text = against_stored(base / "as-stored", live, name, notes[0]["code"], last)
        print(f"  control: {versions[0]} against the job's stored rows: {text}")
        ok &= caught and same and repeated is not False
        against_job &= repeated is not None
        for i, j, title in pairs:
            x, y = notes[i]["models"].get(name), notes[j]["models"].get(name)
            if x is None or y is None:
                print(f"  {title}: UNEQUAL: one version lacks this shadow")
                ok = False
                continue
            same, text = rows_line(load(folders[i], name), load(folders[j], name))
            print(f"  {title}: {text}")
            model_same = (x["version"], x["feature_set"]) == (y["version"], y["feature_set"])
            symbols = x["factors"].keys() | y["factors"].keys()
            other = sum(x["factors"].get(s) != y["factors"].get(s) for s in symbols)
            print(
                f"    model inputs {word(x['inputs'] == y['inputs'])}, model and feature set "
                f"{word(model_same)}, adjustment factors of {len(symbols)} symbols: {other} unequal"
            )
            actions = [pd.read_parquet(folders[k] / "models" / name / "actions.parquet") for k in (i, j)]
            print(f"    {actions_line(*actions)}")
            ok &= same and x["inputs"] == y["inputs"] and model_same and not other
    print(f"\nALL EQUAL: {ok}" + ("" if against_job or not ok else ", without the control against the job"))
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["write", "compare", "stored"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("live", type=Path, nargs="?")
    parser.add_argument("--last", type=date.fromisoformat, help="the fifth session")
    parser.add_argument("--own-start", action="store_true", help="write the job's own sessions")
    a = parser.parse_args()
    if (a.what == "write") == (a.live is not None) or (a.what != "stored" and a.last is None):
        parser.error("write OUT --last DATE | compare DIR LIVE --last DATE | stored OLD NEW")
    if a.what == "write":
        write(a.folder, a.last, a.own_start)
    elif a.what == "stored":
        raise SystemExit(stored(a.folder, a.live))
    else:
        raise SystemExit(compare(a.folder, a.live, a.last))
