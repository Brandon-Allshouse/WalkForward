"""Datasets that the manifest lists although all their files are gone: after a restore (backups hold the
manifest but no prices), or when `data/bars` or `data/actions` was moved.

The cache trusts the manifest and skips files that aren't there. Nothing would be fetched again, reads would
give empty tables, and a sleeve would decide on the few stocks and days fetched since. So `open_data` looks at
each dataset's folder and refuses. The services start all the same, because stops, loss limits and
`paper flatten` need no bars, but every use of such a dataset raises (`block`).

Nothing here deletes by itself: only a person's `wf data forget-lost --write` does (`forget_lost`). Data lost
in part goes unnoticed: single files aren't looked at, there are tens of thousands.
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from walkforward.data.cache import no_bar_name
from walkforward.data.corporate_actions import DATASET as ACTIONS
from walkforward.data.manifest import Manifest

LOST_FILES = "stored prices are missing"  # the alert's title


class LostFilesError(ValueError):
    """The manifest lists stored files of a dataset, and none are there (a user error for the commands)."""


def _stored(root: Path, dataset: str) -> bool:
    if dataset == ACTIONS:
        return (root / ACTIONS / "actions.parquet").exists()
    try:
        with os.scandir(root / "bars" / dataset) as entries:
            return next(entries, None) is not None
    except (FileNotFoundError, NotADirectoryError):
        return False


def lost_datasets(root: Path, manifest: Manifest) -> list[str]:
    """Datasets with stored files in the manifest and none on the disk, at this moment."""
    return [d for d in manifest.stored_datasets() if not _stored(root, d)]


def lost_for_good(root: Path, manifest: Manifest, looks: int, seconds: float) -> list[str]:
    """The datasets still lost after `looks` more looks, `seconds` apart: a folder can be away briefly."""
    lost = lost_datasets(root, manifest)
    for _ in range(looks):
        if not lost:
            break
        time.sleep(seconds)
        lost = lost_datasets(root, manifest)
    return lost


def explain(datasets: Sequence[str]) -> str:
    return (
        f"{', '.join(datasets)}: data/manifest.sqlite lists stored files, but there are none. Was a folder "
        "only moved (data/bars, data/actions)? Then put it back. If the files are really gone: "
        "`docker compose run --rm cli data forget-lost`, then fetch them again (docs/runbook.md)"
    )


def block(root: Path, manifest: Manifest, datasets: Sequence[str]) -> None:
    """Every later use of these datasets through `manifest` raises, until the files are back or forgotten."""
    blocked = set(datasets)

    def guard(dataset: str) -> None:
        if dataset not in blocked:
            return
        if dataset in lost_datasets(root, manifest):
            raise LostFilesError(explain([dataset]))
        blocked.discard(dataset)

    manifest.guard = guard


def forget_lost(root: Path, manifest: Manifest, now: datetime) -> tuple[list[str], Path]:
    """Drop the lost datasets from the manifest after saving a copy beside it: their names, the copy.

    If the copy fails, nothing is dropped. The folders are looked at again under the write lock, so nothing is
    dropped that another program has fetched meanwhile."""
    copy = manifest.path.with_name(f"manifest.before-forget-{now:%Y%m%d-%H%M%S}.sqlite")
    manifest.copy_to(copy)
    return manifest.forget(lambda: lost_datasets(root, manifest), no_bar_name), copy
