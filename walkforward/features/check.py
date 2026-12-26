"""Does today's code still compute the features that a model was trained on (SPEC §6.5)?

A feature set's hash covers the text of its feature functions. It can't answer that: it misses the code they
share (the minute grid, `SymbolFrame`, the panel), and it changes with a comment and even with the order in
which a program imports the feature modules. So values are compared: the set is computed on small made-up
bars, and the numbers are kept

- in the folder of a model when it is trained (`feature_check.json`);
- for models from before, in `configs/features/checks/<set>-<hash12>.json`, by the hash stored with them.

A model with neither can't be checked and trades as before. The comparison allows `TOLERANCE`, so that
another computer, a library version or a rounding is no alarm; a smaller change isn't noticed. Nor are a
branch that the made-up bars don't reach, prices and corporate actions, or the model's own code.
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.data.bars import Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.features.base import Kind
from walkforward.features.compute import live_panel
from walkforward.features.registry import FeatureSet
from walkforward.strategies.base import ADJ_FACTOR

FILE = "feature_check.json"
CHECKS = Path("configs/features/checks")
TOLERANCE = 1e-4  # of the value, or of the column's largest one
# real tickers for the sector map; the prices are made up
SYMBOLS = ("SPY", "XLK", "AAPL", "MSFT")
FIRST, LAST = date(2026, 10, 26), date(2026, 12, 1)  # 26 sessions, with a half-day and the turn of a month
SHOWN = 2  # the last sessions, whose rows are kept
EVERY = 5  # one decision time in so many


def made_up_bars(calendar: MarketCalendar) -> pd.DataFrame:
    """Minute bars that are the same on every computer: whole numbers from a fixed recursion. With gaps,
    different volumes and a dividend (one step of the adjustment factor)."""
    days = calendar.sessions(FIRST, LAST)
    times = [calendar.bar_starts(d, Timeframe.MIN1) for d in days]
    stamps = pd.DatetimeIndex(np.concatenate([t.asi8 for t in times]), tz="UTC").as_unit("ns")
    early = np.arange(len(stamps)) < len(stamps) - 1000  # before the dividend, inside the longest lookback
    parts = []
    for n, symbol in enumerate(SYMBOLS):
        state, noise = 7919 * (n + 1), []
        for _ in range(3 * len(stamps)):
            state = (state * 1103515245 + 12345) % 2**31
            noise.append(state // 65536 % 1001)
        move, size, other = np.array(noise, dtype=float).reshape(3, -1)
        close = (40 + 25 * n) * (1 + np.cumsum(move - 500) / 1e6)
        frame = pd.DataFrame(
            {
                "open": close * (1 + (other - 500) / 4e6), "high": close * (1 + (size + 600) / 2e6),
                "low": close * (1 - (other + 600) / 2e6), "close": close, "volume": 100 + 5 * size,
                "vwap": close * (1 + (size - 500) / 4e6), "trade_count": 1 + other // 25,
                ADJ_FACTOR: np.where(early, 0.99, 1.0),
            },
            index=stamps,
        )  # fmt: skip
        frame["symbol"] = symbol
        parts.append(frame[other > 100 * n].set_index("symbol", append=True))
    bars = pd.concat(parts).sort_index()
    bars.index.names = ["timestamp", "symbol"]
    return bars


def values(fset: FeatureSet) -> pd.DataFrame:
    """The set's features on a few decision rows of the made-up bars, computed as `live_model` does."""
    calendar = MarketCalendar()
    panel = live_panel(made_up_bars(calendar), fset, calendar)
    first = pd.Timestamp(calendar.sessions(FIRST, LAST)[-SHOWN], tz="America/New_York")
    stamps = panel.index.get_level_values("timestamp")
    shown = sorted(set(stamps[stamps >= first]))[::EVERY]
    return panel.loc[stamps.isin(shown), fset.names].sort_index()


def save(fset: FeatureSet, path: Path) -> None:
    """Keep the numbers of an intraday set; a daily one can't be traded by `live_model`."""
    if fset.kind is not Kind.INTRADAY:
        return
    panel = values(fset)
    rows = [f"{t.isoformat()} {s}" for t, s in panel.index]
    kept = {c: [None if np.isnan(v) else float(f"{v:.8g}") for v in panel[c].astype(float)] for c in panel}
    lines = ",\n".join(f"{json.dumps(c)}: {json.dumps(v)}" for c, v in sorted(kept.items()))
    text = f'{{"rows": {json.dumps(rows)},\n"values": {{\n{lines}\n}}}}\n'
    path.write_text(text, encoding="utf-8", newline="\n")


def problem(folder: Path, stored_hash: str | None, fset: FeatureSet, used: list[str]) -> str:
    """What is wrong with the features `used` by the model in `folder`; "" if they are the same as at its
    training, or if nothing was kept to compare with. Never raises: a check that fails is a problem too, but
    only until the next call, as `_compared` remembers no error (a file can be locked for a moment)."""
    try:
        path = folder / FILE
        if not path.exists() and stored_hash:
            found = sorted(CHECKS.glob(f"*-{stored_hash[:12]}.json"))
            path = found[0] if found else path
        if not path.exists():
            return ""
        return _compared(path, path.stat().st_mtime_ns, _Same(fset), tuple(used))
    except Exception as exc:
        return f"the check failed ({type(exc).__name__}: {exc})"


class _Same:
    """A feature set as a key of the cache: a sleeve asks again at each poll."""

    def __init__(self, fset: FeatureSet) -> None:
        self.fset = fset
        self.key = (fset.hash, fset.config.model_dump_json())

    def __hash__(self) -> int:
        return hash(self.key)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Same) and self.key == other.key


@lru_cache(maxsize=8)
def _compared(path: Path, _changed: int, same: _Same, used: tuple[str, ...]) -> str:
    kept = json.loads(path.read_text(encoding="utf-8"))
    if gone := [c for c in used if c not in same.fset.names or c not in kept["values"]]:
        return f"features missing: {', '.join(gone)}"
    now = values(same.fset)
    if [f"{t.isoformat()} {s}" for t, s in now.index] != kept["rows"]:
        return "the decision times have changed"
    other = [c for c in used if not _equal(now[c].to_numpy(float), np.array(kept["values"][c], float))]
    return f"other values than at the training: {', '.join(other)}" if other else ""


def _equal(now: np.ndarray, then: np.ndarray) -> bool:
    size = np.nanmax(np.abs(then)) if (~np.isnan(then)).any() else 0.0
    return bool(np.allclose(now, then, rtol=TOLERANCE, atol=TOLERANCE * size, equal_nan=True))
