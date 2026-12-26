"""Which champion the runner had when it last started, so that a change nobody announced is noticed.

A promotion or a demotion alerts by itself (`PaperService._change_champion`). These changes don't: an edited
`champion.yaml`, another `strategy_config` for the champion's sleeve, a changed strategy config under the
same name, and a crash between saving a new champion and its alert. So the start compares the champion with
`<state_dir>/FILE` and warns if it differs. It only reads, records and alerts: nothing here decides what is
traded.

The record is written after the alert was handed over, so a crash in between reports twice, never not at all.
Changed code of a strategy isn't noticed: the version is a hash of its config. Nor is an edited `since` or
`previous` in `champion.yaml`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from walkforward.config import load_run_config
from walkforward.live.driver import strategy_version
from walkforward.live.promotion import ChampionState

log = logging.getLogger(__name__)

FILE = "champion_seen.json"
TITLE = "champion differs from the last start"


@dataclass(frozen=True)
class Seen:
    name: str
    config: str
    version: str
    since: str  # the session it became champion, or the sleeve's start
    at: str = ""  # when this was recorded

    def differs(self, other: Seen) -> list[str]:
        return [k for k in ("name", "config", "version") if getattr(self, k) != getattr(other, k)]

    def line(self) -> str:
        return f"{self.name}, champion since {self.since} ({self.config}, version {self.version})"


def seen_now(state: ChampionState, at: datetime) -> Seen:
    run = load_run_config(state.strategy_config)
    return Seen(
        state.name, state.strategy_config.as_posix(), strategy_version(run), state.since.isoformat(),
        at.isoformat(timespec="seconds"),
    )  # fmt: skip


def read(path: Path) -> Seen | None:
    """None: no record yet, or a damaged one, which the next `write` replaces. A file that can't be opened
    raises: it may be readable at the next start."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        seen = Seen(**data)
        if not all(isinstance(v, str) for v in asdict(seen).values()):
            raise TypeError("not text")
    except FileNotFoundError:
        return None
    except (ValueError, TypeError) as exc:
        log.warning("%s is damaged (%s): recorded anew, a change since then isn't noticed", path, exc)
        return None
    return seen


def write(path: Path, seen: Seen) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(seen)), encoding="utf-8")
    tmp.replace(path)


def text(old: Seen, new: Seen, source: str) -> str:
    return (
        f"Different: {', '.join(old.differs(new))}.\n"
        f"Before: {old.line()}, recorded {old.at}\n"
        f"Now: {new.line()}\n"
        f"It is set by {source}. This check stopped nothing and changed nothing.\n"
        "The version alone also changes after a deployment that touched this strategy's config or the form "
        "of all configs. If nobody changed the champion, look at the runbook."
    )


def check(path: Path, new: Seen, source: str, warn: Callable[[str, str], object]) -> None:
    """Warn if the champion isn't the recorded one, then record it. The first time only recorded."""
    old = read(path)
    if old is not None and old.differs(new):
        warn(TITLE, text(old, new, source))
    write(path, new)
