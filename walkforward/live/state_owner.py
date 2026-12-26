"""Which strategy a sleeve's saved variables (`strategy_state.pkl`) belong to.

A change of champion sets the old strategy's file aside. A crash before that, or another strategy written into
a config by hand, left it there, and the new strategy took over variables that mean nothing to it: a last
rebalance that isn't its own delays its first decision.

So the file ends with a mark: `MARK` and one line of JSON, behind the pickle. A pickle says itself where it
ends, so versions without this module read the file as before. When they save, the mark is gone, and with it
any claim about the owner: a file without a mark is loaded, as it always was.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from walkforward.config import RunConfig, config_hash

log = logging.getLogger(__name__)

MARK = b"\nwalkforward-state-of:"


@dataclass(frozen=True)
class Owner:
    name: str  # of the strategy config
    strategy: str  # the code it runs
    version: str
    settings: str  # hash of the config without its name
    decided: str = ""  # the newest bar whose decision the file includes

    def same_strategy(self, other: Owner) -> bool:
        """Another version of the same strategy is still the same: its variables say what the account holds
        and since when. Without them it would trade at once, outside its rhythm. So is one that only got a
        new name."""
        return (self.name, self.strategy) == (other.name, other.strategy) or self.settings == other.settings


def owner_of(run: RunConfig, version: str) -> Owner:
    return Owner(run.name, run.strategy, version, config_hash(run.model_copy(update={"name": ""})))


def marked(pickled: bytes, owner: Owner) -> bytes:
    return pickled + MARK + json.dumps(asdict(owner)).encode()


def read_mark(content: bytes) -> Owner | None:
    """None: no mark (written by an older version) or one that can't be read. Never raises."""
    _, found, mark = content.rpartition(MARK)
    if not found:
        return None
    try:
        owner = Owner(**json.loads(mark))
        if not all(isinstance(v, str) for v in asdict(owner).values()):
            raise TypeError("not text")
        pd.Timestamp(owner.decided)
    except (ValueError, TypeError) as exc:
        log.warning("whose strategy state it is can't be read (%s): loaded as before", exc)
        return None
    return owner


def aside(path: Path, version: str) -> Path:
    """A name beside `path` for the state of `version`: nothing set aside earlier is replaced, but the same
    content (after a crash) isn't kept twice."""
    stem = f"{path.stem}.{re.sub(r'[^A-Za-z0-9_.-]', '-', version)}"
    out, n = path.with_name(f"{stem}{path.suffix}"), 1
    while out.exists() and out.read_bytes() != path.read_bytes():
        n += 1
        out = path.with_name(f"{stem}.{n}{path.suffix}")
    return out


def set_aside(path: Path, owner: Owner, now: Owner) -> str:
    """Keep a copy of another strategy's state file, just before the new one's replaces it. Copied, not
    renamed: after a crash in between the file is still there, and the next try finds and tells the same.
    Returns what to tell; a failure is told, not raised, because the variables aren't used either way."""
    text = f"The saved variables belong to {owner.version}, but the sleeve runs {now.version} now. "
    try:
        kept = aside(path, owner.version)
        shutil.copyfile(path, tmp := kept.with_suffix(".tmp"))
        tmp.replace(kept)
        text += f"They were not loaded; the file is kept as {kept.name}. "
    except OSError as exc:
        text += f"They were not loaded and not kept: {path.name} can't be copied ({type(exc).__name__}). "
    return text + (
        f"{now.name} started afresh, as after a normal change of champion, and has made its first decision. "
        "If nobody changed the strategy, look at its config and at the champion file."
    )
