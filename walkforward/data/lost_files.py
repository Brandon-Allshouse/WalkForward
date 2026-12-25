"""Datasets that the manifest lists although all their files are gone: after a restore (backups hold the
manifest but no prices), or when `data/bars` or `data/actions` was moved.

The cache trusts the manifest and skips files that aren't there. Nothing would be fetched again, reads would
give empty tables, and a sleeve would decide on the few stocks and days fetched since. So `open_data` looks
at each dataset's folder for one file and refuses if there is none. The services start all the same, because
stops, loss limits and `paper flatten` need no bars, but every use of such a dataset raises (`block`). If
files go while a program runs, the next download refuses (`refuse_lost`): its new files would hide the loss
for good.

A read of the corporate actions refuses too; a read of bars that needs no download doesn't notice.

Nothing here deletes by itself: only a person's `wf data forget-lost --write` does (`forget_lost`). Data lost
in part goes unnoticed: single files are looked at only before a block is lifted, there are tens of
thousands.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from walkforward.data.manifest import ACTIONS, Manifest, no_bar_name, stored_path

LOST_FILES = "stored prices are missing"  # the alert's title


class LostFilesError(ValueError):
    """The manifest lists stored files of a dataset, and none are there (a user error for the commands)."""


def _stored(root: Path, dataset: str) -> bool:
    if dataset == ACTIONS:
        return stored_path(root, ACTIONS, "*", "all").exists()
    # stops at the first file: empty folders and `.tmp` files of a cut-off write don't count
    return next((root / "bars" / dataset).glob("symbol=*/*.parquet"), None) is not None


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


def refuse_lost(root: Path, manifest: Manifest, dataset: str) -> None:
    """Before a download, and when the file of the corporate actions isn't there: if the dataset's files have
    gone since the program started, blocks it and raises."""
    # the list first: a file is written before it is listed, so another process's first file can't look lost
    if dataset in manifest.stored_datasets() and not _stored(root, dataset):
        block(root, manifest, [dataset])
        raise LostFilesError(explain([dataset]))


def block(root: Path, manifest: Manifest, datasets: Sequence[str]) -> None:
    """Every later use of these datasets through `manifest` raises, until every file it lists is back or the
    dataset is forgotten. After that the files aren't looked at again."""
    absent: dict[str, Path | None] = dict.fromkeys(datasets)  # with the file last found missing
    earlier = manifest.guard  # of the datasets blocked before

    def guard(dataset: str) -> None:
        earlier(dataset)
        if dataset not in absent:
            return
        files = [stored_path(root, dataset, p.symbol, p.period) for p in manifest.partitions(dataset)]
        known = absent[dataset]
        if known in files:  # looked at first: usually still missing, and then no other look is needed
            files.insert(0, known)
        gone = next((f for f in files if not f.exists()), None)
        if gone is None:
            absent.pop(dataset, None)
            return
        absent[dataset] = gone
        if not _stored(root, dataset):
            raise LostFilesError(explain([dataset]))
        raise LostFilesError(
            f"{dataset}: only a part of the files that data/manifest.sqlite lists is back, for example not "
            f"{gone}. It goes on by itself once all are there. Don't restart before that: a start doesn't "
            "notice a part that is missing (docs/runbook.md)"
        )

    manifest.guard = guard


def forget_lost(root: Path, manifest: Manifest, now: datetime) -> tuple[list[str], Path]:
    """Drop the lost datasets from the manifest after saving a copy beside it: their names, the copy.

    If the copy fails, nothing is dropped. The folders are looked at again under the write lock, so nothing is
    dropped that another program has fetched meanwhile."""
    copy = manifest.path.with_name(f"manifest.before-forget-{now:%Y%m%d-%H%M%S}.sqlite")
    manifest.copy_to(copy)
    return manifest.forget(lambda: lost_datasets(root, manifest), no_bar_name), copy
